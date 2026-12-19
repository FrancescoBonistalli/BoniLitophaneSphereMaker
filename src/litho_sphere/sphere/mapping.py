"""Image -> sphere mapping and ring layout.

Angles: theta = polar angle (0 = top pole, pi = bottom pole), phi = azimuth.

A surface is a stack of rings (constant theta). Ring k has `counts[k]`
vertices at phi = 2*pi*i/counts[k]. Every count is `base_count >> s` for some
s, so adjacent rings always have a power-of-two ratio and can be stitched
without gaps. Rings get fewer vertices near the poles (where they are small)
and in areas without relief, keeping edges close to the target length.

The image is placed equirectangularly (longitude -> column, latitude -> row)
and `ThicknessField` turns (theta, phi) into wall thickness in mm;
`MultiField` does it for different photos around the ball, one per sector;
`DecoratedField` adds a decoration in the room between the photos.
`prepare_field` builds them from the photo(s).
"""

from __future__ import annotations

import copy
import math
from collections.abc import Sequence
from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np
from PIL import Image

from litho_sphere.sphere.config import SphereConfig
from litho_sphere.sphere.image import decoration_canvas, load_grayscale, prepare_image

MAX_HALVINGS = 6  # base_count is a multiple of 2**MAX_HALVINGS
MIN_RING = 8  # never fewer vertices than this on a ring
MIN_GAP = 2.0  # deg: narrower room between two photos gets no decoration


# --------------------------------------------------------------------------
# Layout
# --------------------------------------------------------------------------


@dataclass
class RingLayout:
    theta: np.ndarray  # (n_rings,) increasing
    counts: np.ndarray  # (n_rings,) vertices per ring
    top_closed: bool  # True -> an apex vertex closes the top pole
    bottom_closed: bool

    @property
    def offsets(self) -> np.ndarray:
        return np.concatenate([[0], np.cumsum(self.counts)[:-1]])

    @property
    def n_vertices(self) -> int:
        return int(self.counts.sum())

    def flat_angles(self) -> tuple[np.ndarray, np.ndarray]:
        """(theta, phi) of every ring vertex, flattened ring by ring."""
        theta = np.repeat(self.theta, self.counts)
        ring_start = np.repeat(self.offsets, self.counts)
        idx = np.arange(self.n_vertices) - ring_start
        phi = 2 * np.pi * idx / np.repeat(self.counts, self.counts)
        return theta, phi


def theta_limits(cfg: SphereConfig) -> tuple[float, float]:
    # Both poles closed (no openings; the light cap is cut later by litho-cap).
    return 0.0, math.pi


def base_count(cfg: SphereConfig) -> int:
    """Vertices on the equator ring at full resolution."""
    step = 2**MAX_HALVINGS
    n = math.ceil(2 * math.pi * cfg.radius / cfg.resolution)
    return max(step, math.ceil(n / step) * step)


def _ring_counts(theta: np.ndarray, base: int, edge: float, radius: float) -> np.ndarray:
    ideal = 2 * np.pi * radius * np.sin(theta) / edge
    need = np.maximum(MIN_RING, ideal)
    s = np.floor(np.log2(base / need)).astype(int)
    s = np.clip(s, 0, MAX_HALVINGS)
    return base >> s


def _linspace_step(a: float, b: float, step: float) -> np.ndarray:
    n = max(2, math.ceil((b - a) / step) + 1)
    return np.linspace(a, b, n)


def _finalize(theta: np.ndarray, base: int, edge: float, cfg: SphereConfig) -> RingLayout:
    top_closed = theta[0] <= 1e-12
    bottom_closed = theta[-1] >= math.pi - 1e-12
    # Pole points become apex vertices, not rings.
    theta = theta[int(top_closed) : len(theta) - int(bottom_closed)]
    if isinstance(edge, np.ndarray):
        edge = edge[int(top_closed) : len(edge) - int(bottom_closed)]
    counts = _ring_counts(theta, base, edge, cfg.radius)
    return RingLayout(theta, counts, top_closed, bottom_closed)


def smooth_layout(cfg: SphereConfig) -> RingLayout:
    """Coarse layout for the surface without relief."""
    t_top, t_bot = theta_limits(cfg)
    theta = _linspace_step(t_top, t_bot, cfg.smooth_resolution / cfg.radius)
    return _finalize(theta, base_count(cfg), cfg.smooth_resolution, cfg)


def relief_layout(cfg: SphereConfig) -> RingLayout:
    """Fine rows inside the image band, coarse rows above and below it."""
    t_top, t_bot = theta_limits(cfg)
    fine = cfg.resolution / cfg.radius
    coarse = cfg.smooth_resolution / cfg.radius
    # Image band in theta, widened by one fine row so its edge is crisp.
    b_top = min(max(math.radians(90 - cfg.lat_max) - fine, t_top), t_bot)
    b_bot = max(min(math.radians(90 - cfg.lat_min) + fine, t_bot), t_top)

    parts, edges = [], []
    for a, b, step, e in (
        (t_top, b_top, coarse, cfg.smooth_resolution),
        (b_top, b_bot, fine, cfg.resolution),
        (b_bot, t_bot, coarse, cfg.smooth_resolution),
    ):
        if b - a > 1e-9:
            seg = _linspace_step(a, b, step)
            if parts:  # shared endpoint with previous segment
                seg = seg[1:]
            parts.append(seg)
            edges.append(np.full(len(seg), e))
    theta = np.concatenate(parts)
    edge = np.concatenate(edges)
    # Rings on a segment boundary keep the fine edge length.
    fine_mask = (theta >= b_top - 1e-12) & (theta <= b_bot + 1e-12)
    edge[fine_mask] = cfg.resolution
    return _finalize(theta, base_count(cfg), edge, cfg)


# --------------------------------------------------------------------------
# Thickness field
# --------------------------------------------------------------------------


def brightness_to_thickness(b: np.ndarray, cfg: SphereConfig) -> np.ndarray:
    """White -> min_thickness, black -> max_thickness (linear)."""
    return cfg.max_thickness - b * (cfg.max_thickness - cfg.min_thickness)


def _downsample(img: np.ndarray, max_w: int, max_h: int) -> np.ndarray:
    """Shrink the image (LANCZOS) to at most (max_w, max_h); never enlarges."""
    h, w = img.shape
    new_w, new_h = min(w, max(2, max_w)), min(h, max(2, max_h))
    if (new_w, new_h) == (w, h):
        return img
    pil = Image.fromarray(img.astype(np.float32))
    return np.asarray(pil.resize((new_w, new_h), Image.Resampling.LANCZOS), dtype=np.float32)


def _lanczos_lowpass(img: np.ndarray, scale: float, axis: int, wrap: bool) -> np.ndarray:
    """Low-pass `img` along `axis` with a Lanczos-3 kernel `scale` pixels wide.

    Removes detail finer than `scale` pixels (the mesh vertex spacing) while
    keeping the image on its finer pixel grid.
    """
    if scale <= 1.0:
        return img
    r = math.ceil(3 * scale)
    n = np.arange(-r, r + 1)
    kernel = np.sinc(n / scale) * np.sinc(n / (3 * scale))
    kernel /= kernel.sum()
    pad = [(0, 0), (0, 0)]
    pad[axis] = (r, r)
    padded = np.pad(img, pad, mode="wrap" if wrap else "edge")
    out = np.zeros_like(img)
    size = img.shape[axis]
    for i, k in enumerate(kernel):  # 2r+1 vectorised shifted adds
        out += k * padded.take(np.arange(i, i + size), axis=axis)
    return out


class ThicknessField:
    """Wall thickness (mm) as a function of (theta, phi)."""

    OVERSAMPLE = 3  # stored image pixels per mesh vertex spacing

    def __init__(self, brightness: np.ndarray, cfg: SphereConfig, wrap: bool = True):
        """`wrap=False`: the neighbouring sectors hold other photos (MultiField),
        so the photo's edges never blend into its own opposite edge."""
        self.cfg = cfg
        # Photo fills its whole face -> its edges meet the next copy's edges.
        self.wrap = wrap and cfg.lon_span >= cfg.sector - 1e-9

        # Anti-aliasing, done once: keep the photo at ~OVERSAMPLE pixels per
        # vertex, then low-pass it to the vertex spacing. Shrinking straight
        # to 1 pixel per vertex would blur twice (vertices don't line up with
        # pixels): measured 1.2 mm detail at 0.3 mm resolution kept 75%
        # contrast that way; oversampling alone keeps detail but turns
        # too-fine texture into moire. This keeps both right.
        verts_x = base_count(cfg) * cfg.lon_span / 360.0
        verts_y = math.radians(cfg.lat_max - cfg.lat_min) * cfg.radius / cfg.resolution
        k = self.OVERSAMPLE
        img = _downsample(brightness, math.ceil(k * verts_x), math.ceil(k * verts_y))
        img = _lanczos_lowpass(img, img.shape[1] / verts_x, axis=1, wrap=self.wrap)
        img = _lanczos_lowpass(img, img.shape[0] / verts_y, axis=0, wrap=False)
        self.img = np.clip(img, 0.0, 1.0)
        # Vignette on the (left, right) side; DecoratedField with deco_blend
        # turns off the sides that flow into a decoration room.
        self.fade_sides = (True, True)

    def __call__(self, theta: np.ndarray, phi: np.ndarray) -> np.ndarray:
        return self.sample(theta, phi)[0]

    def sample(self, theta: np.ndarray, phi: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Thickness (mm) and whether each point lies on the photo."""
        cfg = self.cfg
        h, w = self.img.shape
        lat = 90.0 - np.degrees(theta)
        # Longitude relative to the centre of the nearest face, in
        # [-sector/2, sector/2): every face gets its own copy of the photo.
        sector = cfg.sector
        lon = (np.degrees(phi) - cfg.lon_center + sector / 2) % sector - sector / 2
        half = cfg.lon_span / 2.0
        inside = (lat >= cfg.lat_min) & (lat <= cfg.lat_max) & (np.abs(lon) <= half)

        # Seen from outside (z up), increasing longitude runs to the viewer's
        # right, so image left->right maps to increasing phi (no mirroring).
        u = (lon + half) / cfg.lon_span
        v = (cfg.lat_max - lat) / (cfg.lat_max - cfg.lat_min)
        y = np.clip(v * (h - 1), 0, h - 1)
        if self.wrap:
            # Pixel-centre space, wrapping so the seam between faces blends.
            x = u * w - 0.5
            x0 = np.floor(x)
            fx = x - x0
            x0 = x0.astype(np.int64) % w
            x1 = (x0 + 1) % w
        else:
            x = np.clip(u * (w - 1), 0, w - 1)
            x0 = np.floor(x).astype(np.int64)
            fx = x - x0
            x1 = np.minimum(x0 + 1, w - 1)
        y0 = np.floor(y).astype(np.int64)
        fy = y - y0
        y1 = np.minimum(y0 + 1, h - 1)
        img = self.img
        b = (img[y0, x0] * (1 - fx) + img[y0, x1] * fx) * (1 - fy) + (
            img[y1, x0] * (1 - fx) + img[y1, x1] * fx
        ) * fy
        # TODO: optional cos(lat) compensation for the equirectangular stretch
        # towards the poles.
        t = brightness_to_thickness(b, cfg)
        if cfg.edge_fade > 0:  # vignette: fade to white (or a grey) near the edges
            edge = brightness_to_thickness(1.0 - cfg.edge_fade_tone / 100.0, cfg)
            t = edge + self._fade(lat, lon) * (t - edge)
        t = np.where(inside, t, cfg.base_thickness)
        k = top_edge_slope(cfg)
        if k is not None:  # ramp up from the top edge instead of a step
            d = cfg.radius * np.radians(np.maximum(cfg.lat_max - lat, 0.0))
            t = np.minimum(t, cfg.base_thickness + k * d)
        return t, inside

    def _fade(self, lat: np.ndarray, lon: np.ndarray) -> np.ndarray:
        """Vignette weight: 0 on the photo's edges, rising smoothly (smoothstep,
        no crease) to 1 at `edge_fade` mm inside them, measured on the ball.
        Sides that meet the next copy (wrap) have no edge there, nor the ones
        turned off in `fade_sides`."""
        cfg = self.cfg
        d = np.minimum(cfg.lat_max - lat, lat - cfg.lat_min)
        d = cfg.radius * np.radians(d)
        if not self.wrap:
            half = cfg.lon_span / 2.0
            for on, side in zip(self.fade_sides, (half + lon, half - lon)):
                if on:
                    d = np.minimum(d, cfg.radius * np.radians(side) * np.cos(np.radians(lat)))
        s = np.clip(d / cfg.edge_fade, 0.0, 1.0)
        return s * s * (3.0 - 2.0 * s)


class MultiField:
    """Different photos around the ball: field i (config from
    `config.photo_configs`) covers sector i only. Same interface as
    ThicknessField; `cfg` is the shared config with the latitude band
    widened to hold every photo (for the mesh layout and the cap checks)."""

    def __init__(self, fields: Sequence[ThicknessField]):
        self.fields = list(fields)
        c0 = self.fields[0].cfg
        self.n = len(self.fields)
        if self.n < 2 or any(f.cfg.faces != self.n for f in self.fields):
            raise ValueError("MultiField: need >= 2 fields made with photo_configs()")
        self.cfg = replace(c0, lat_min=min(f.cfg.lat_min for f in self.fields),
                           lat_max=max(f.cfg.lat_max for f in self.fields),
                           lon_span=c0.sector)

    def sector_of(self, phi: np.ndarray) -> np.ndarray:
        """Index of the photo whose sector holds azimuth phi (radians)."""
        sector = self.cfg.sector
        lon = (np.degrees(phi) - self.cfg.lon_center + sector / 2) % 360.0
        return np.minimum((lon // sector).astype(np.intp), self.n - 1)

    def __call__(self, theta: np.ndarray, phi: np.ndarray) -> np.ndarray:
        return self.sample(theta, phi)[0]

    def sample(self, theta: np.ndarray, phi: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        theta, phi = np.broadcast_arrays(theta, phi)
        s = self.sector_of(phi)
        t = np.empty(theta.shape)
        inside = np.zeros(theta.shape, dtype=bool)
        for i, f in enumerate(self.fields):
            m = s == i
            if m.any():
                t[m], inside[m] = f.sample(theta[m], phi[m])
        return t, inside


def photo_gaps(field: ThicknessField | MultiField) -> list[tuple[float, float, float, float]]:
    """The room left between neighbouring photos: (centre longitude, width,
    lat_min, lat_max) in deg, one per pair of neighbours (the latitudes span
    both). One photo on `faces` faces: one entry (half a sector after
    lon_center), repeated on every face like the photo. Width 0 = the photos
    touch."""
    if isinstance(field, MultiField):
        cfgs = [f.cfg for f in field.fields]
        sector = field.cfg.sector
        out = []
        for c, nxt in zip(cfgs, cfgs[1:] + cfgs[:1]):
            left = c.lon_center + c.lon_span / 2
            right = c.lon_center + sector - nxt.lon_span / 2
            out.append(((left + right) / 2, max(0.0, right - left),
                        min(c.lat_min, nxt.lat_min), max(c.lat_max, nxt.lat_max)))
        return out
    c = field.cfg
    return [(c.lon_center + c.sector / 2, max(0.0, c.sector - c.lon_span), c.lat_min, c.lat_max)]


BLEND_PX_PER_DEG = 8.0  # grid of the photo -> decoration blend (a smooth surface) ...
BLEND_MAX_CELLS = 400_000  # ... made coarser in wide rooms (time ~ cells)
BLEND_REACH = 0.2  # how far the photos reach into the room, x its width
BLEND_ITERS = 60  # relaxation sweeps per grid level


def _resize(a: np.ndarray, h: int, w: int) -> np.ndarray:
    """Bilinear resize of a 2-D float array."""
    if a.shape == (h, w):
        return a
    pil = Image.fromarray(a.astype(np.float32))
    return np.asarray(pil.resize((w, h), Image.Resampling.BILINEAR), dtype=np.float32)


def _membrane(left: np.ndarray, right: np.ndarray, h: int, w: int, target: float,
              lam: float, wx: np.ndarray) -> np.ndarray:
    """Smoothest surface over a (h, w) grid equal to `left` / `right` (one
    value per row) just outside the first / last column, pulled towards
    `target` with strength `lam` (per pixel^2: the sides reach ~1/sqrt(lam)
    pixels in), free (zero slope) at the top and bottom rows. `wx` (per row)
    = coupling along the rows, 1 / cos^2(lat): a degree of longitude is
    shorter on the ball. Screened membrane solved by Jacobi sweeps, started
    from the same problem on a grid half the size (coarse to fine: a few
    sweeps per level instead of thousands)."""
    if min(h, w) > 12:
        h2, w2 = (h + 1) // 2, (w + 1) // 2

        def col(c):
            return _resize(c[:, None], h2, 1)[:, 0]

        u = _resize(_membrane(col(left), col(right), h2, w2, target, lam * 4.0, col(wx)), h, w)
    else:
        u = np.full((h, w), target, dtype=np.float32)
    p = np.empty((h + 2, w + 2), dtype=np.float32)
    p[1:-1, 0], p[1:-1, -1] = left, right
    wxc = wx[:, None].astype(np.float32)
    norm = 1.0 / (2.0 * wxc + 2.0 + lam)
    for _ in range(BLEND_ITERS):
        p[1:-1, 1:-1] = u
        p[0, 1:-1], p[-1, 1:-1] = u[0], u[-1]
        u = (wxc * (p[1:-1, :-2] + p[1:-1, 2:]) + p[:-2, 1:-1] + p[2:, 1:-1]
             + lam * target) * norm
    return u


def blend_room(canvas: np.ndarray, background: float, left: np.ndarray,
               right: np.ndarray, width: float, lat_min: float, lat_max: float) -> np.ndarray:
    """The decoration canvas of one room (image.decoration_canvas: columns
    -width/2..width/2 deg, rows lat_max..lat_min) with its background replaced
    by a smooth surface that starts from the photos' edges and turns into
    the decoration's background further in (`_membrane` on a grid of
    BLEND_PX_PER_DEG, at most BLEND_MAX_CELLS; reach BLEND_REACH x width; the
    photo's detail fades out faster than its average tone).
    `left` / `right`: brightness along the room's sides, one value per canvas
    row (the neighbouring photo's edge, or the plain wall where it has no
    photo). The drawing goes on top: weight = how far each pixel is from the
    background, relative to the drawing's strongest pixel."""
    h, w = canvas.shape
    ink = np.abs(canvas - background)
    top = float(ink.max())
    alpha = np.clip(ink / top, 0.0, 1.0) if top > 1e-3 else np.zeros_like(canvas)
    per_deg = min(BLEND_PX_PER_DEG,
                  math.sqrt(BLEND_MAX_CELLS / max(width * (lat_max - lat_min), 1e-6)))
    hb = max(2, math.ceil((lat_max - lat_min) * per_deg) + 1)
    wb = max(2, math.ceil(width * per_deg) + 1)
    lat = np.linspace(lat_max, lat_min, hb)
    wx = 1.0 / np.maximum(np.cos(np.radians(lat)), 0.2) ** 2
    reach = max(BLEND_REACH * width * per_deg, 1.0)

    def col(c):
        return _resize(np.asarray(c, dtype=np.float32)[:, None], hb, 1)[:, 0]

    base = _resize(_membrane(col(left), col(right), hb, wb, background, 1.0 / reach**2, wx),
                   h, w)
    return (alpha * canvas + (1.0 - alpha) * base).astype(np.float32)


class DecoratedField:
    """A photo field (ThicknessField or MultiField) + a decoration picture in
    every room between neighbouring photos (`photo_gaps`, the ones at least
    MIN_GAP wide): `image.decoration_canvas` (background filling the room,
    drawing centred and scaled to fit, deco_* tone) on its own
    ThicknessField. Same interface; `cfg` = the photo field's, `gaps` = the
    rooms that got the decoration (empty: no room, the photos fill the ball).

    `cfg.deco_blend`: each room is `blend_room`ed into its neighbouring
    photos (no deco_edge_fade); the photos (copies, `photo` is left as it
    is) lose their own vignette on the sides facing a room, so the blend
    starts from the real photo."""

    def __init__(self, photo: ThicknessField | MultiField, decoration: np.ndarray):
        self.cfg = photo.cfg
        multi = isinstance(photo, MultiField)
        all_gaps = photo_gaps(photo)
        blend = self.cfg.deco_blend
        if blend:
            photo = _open_sides(photo, [g[1] >= MIN_GAP for g in all_gaps])
        self.photo = photo
        self.gaps = [g for g in all_gaps if g[1] >= MIN_GAP]
        self.fields = []
        for lon_c, width, lat_min, lat_max in self.gaps:
            # One photo: the room repeats on every face like the photo (faces
            # copies); several photos: each room on its own (faces = 1).
            c = replace(self.cfg, faces=1 if multi else self.cfg.faces, lon_center=lon_c,
                        lon_span=width, lat_min=lat_min, lat_max=lat_max, fit="stretch",
                        zoom=1.0, pan_x=0.0, pan_y=0.0,
                        edge_fade=0.0 if blend else self.cfg.deco_edge_fade,
                        edge_fade_tone=self.cfg.deco_edge_fade_tone)
            if blend:
                canvas, bg = decoration_canvas(decoration, width, lat_min, lat_max, self.cfg,
                                               with_background=True)
                left, right = self._photo_edges(lon_c, width, lat_min, lat_max,
                                                canvas.shape[0])
                canvas = blend_room(canvas, bg, left, right, width, lat_min, lat_max)
            else:
                canvas = decoration_canvas(decoration, width, lat_min, lat_max, self.cfg)
            self.fields.append(ThicknessField(canvas, c, wrap=False))

    def _photo_edges(self, lon_c: float, width: float, lat_min: float, lat_max: float,
                     rows: int) -> tuple[np.ndarray, np.ndarray]:
        """Brightness of the photos just outside the room's left and right
        sides, `rows` values from lat_max to lat_min; the plain wall's where
        there is no photo."""
        cfg = self.cfg
        theta = np.radians(90.0 - np.linspace(lat_max, lat_min, rows))
        eps = 1e-6 * max(width, 1.0)
        out = []
        for lon in (lon_c - width / 2 - eps, lon_c + width / 2 + eps):
            phi = np.full(rows, np.radians(lon) % (2 * np.pi))
            t, inside = self.photo.sample(theta, phi)
            t = np.where(inside, t, cfg.base_thickness)
            out.append(((cfg.max_thickness - t) / (cfg.max_thickness - cfg.min_thickness))
                       .astype(np.float32))
        return out[0], out[1]

    def __call__(self, theta: np.ndarray, phi: np.ndarray) -> np.ndarray:
        return self.sample(theta, phi)[0]

    def sample(self, theta: np.ndarray, phi: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        theta, phi = np.broadcast_arrays(theta, phi)
        t, inside = self.photo.sample(theta, phi)
        rest = ~inside  # the photos win on their edges
        if self.fields and rest.any():
            th, ph = theta[rest], phi[rest]
            tr, ir = t[rest], inside[rest]
            for f in self.fields:
                ft, fin = f.sample(th, ph)
                m = fin & ~ir
                tr[m] = ft[m]
                ir |= fin
            t[rest], inside[rest] = tr, ir
        return t, inside


def _open_sides(photo: ThicknessField | MultiField,
                room: list[bool]) -> ThicknessField | MultiField:
    """A copy of `photo` without the vignette on the sides that meet a room
    (`room[i]`: photo_gaps(photo)[i] gets the decoration)."""
    if isinstance(photo, MultiField):
        out = copy.copy(photo)
        out.fields = [copy.copy(f) for f in photo.fields]
        n = len(out.fields)
        for i, f in enumerate(out.fields):  # room i lies right of photo i
            f.fade_sides = (f.fade_sides[0] and not room[(i - 1) % n],
                            f.fade_sides[1] and not room[i])
        return out
    out = copy.copy(photo)
    if room[0]:
        out.fade_sides = (False, False)
    return out


def prepare_field(
    source: str | Path | np.ndarray | Sequence[str | Path | np.ndarray],
    cfg: SphereConfig | Sequence[SphereConfig],
    decoration: str | Path | np.ndarray | None = None,
) -> tuple[ThicknessField | MultiField | DecoratedField, SphereConfig]:
    """Photo(s) -> thickness field + effective config (see prepare_image).

    One photo: `source` + its config (repeated on cfg.faces faces). Several
    photos: a list of sources + the matching list from
    `config.photo_configs`; the effective config is MultiField.cfg.
    `decoration` (file or brightness array): a DecoratedField with it between
    the photos (sized after the effective photo areas, so after fit=contain).
    """
    if isinstance(cfg, SphereConfig):
        brightness, eff = prepare_image(source, cfg)
        field: ThicknessField | MultiField | DecoratedField = ThicknessField(brightness, eff)
    else:
        if len(source) != len(cfg):
            raise ValueError("one config per photo needed")
        field = MultiField([ThicknessField(*prepare_image(src, c), wrap=False)
                            for src, c in zip(source, cfg)])
        eff = field.cfg
    if decoration is not None:
        deco = (decoration.astype(np.float32) if isinstance(decoration, np.ndarray)
                else load_grayscale(decoration))
        field = DecoratedField(field, deco)
    return field, eff


def top_edge_slope(cfg: SphereConfig) -> float | None:
    """Max rise (mm of extra thickness per mm along the surface) of the outer
    relief below the photo's top edge, or None when no limit is needed.

    The ball is printed upside down (cap on the bed). There, at latitude phi
    > 0 the outward radial direction points down, so relief standing out of
    the wall right at the top edge (a radial step) has its tip lower than its
    root: it starts in the air and prints as strands. Going from the edge
    towards the equator (= upwards when printing), a surface rising by k mm
    per mm runs at `top_edge_angle` above horizontal when
    k = cot(phi + top_edge_angle). Using phi = lat_max is safe: further from
    the edge the latitude is lower, so the ramp only gets steeper.
    Carved (light) areas and the 'inner' relief step the other way: no limit.
    """
    if cfg.relief_side != "outer":
        return None
    a = cfg.lat_max + cfg.top_edge_angle
    if a <= 0:  # edge in the lower half: relief there rises upwards already
        return None
    return 1.0 / math.tan(math.radians(min(a, 85.0)))
