"""Fast 2D preview of a ball: the photo as it lands on the sphere, with the
light cap on top. Pure NumPy + Pillow (no Tk), used by the GUI (ui.py).

The ball is drawn as seen from outside (orthographic camera at longitude
`view_lon`, `view_elev` degrees above the equator), lit from inside: the
brightness of each point follows the wall thickness the real mesh will have
there (white = thin = bright), using the very same mapping as the mesh
(`mapping.prepare_field`), so faces, crop, zoom, orientation and several
photos match the STL.
Above the cut the ball is gone and the cap model draws its parts there
(caps.models.CapPreview: the screw lid, …); the band the cap's inner base
covers is tinted.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, field

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from litho_sphere.caps.models import CapPreview, model_of
from litho_sphere.sphere.config import SphereConfig
from litho_sphere.sphere.mapping import (
    MIN_GAP,
    DecoratedField,
    prepare_field,
    relief_layout,
    smooth_layout,
)

PREVIEW_MAX_PX = 700  # the photo is shrunk to this for the preview (speed)

BACKGROUND = (38, 40, 46)
WARM = np.array([255, 214, 150], dtype=np.float32)  # LED-lit PLA
OUTLINE = (80, 170, 255)  # edge of the photo area
COVERED = np.array([255, 140, 40], dtype=np.float32)  # photo behind the cap base


@dataclass
class PreviewInfo:
    """Numbers and warnings shown next to the preview."""

    cfg: SphereConfig  # effective config (fit=contain resolved)
    cut_lat: float | None = None  # latitude of the cut (deg), None without cap
    base_lat: float | None = None  # latitude where the cap's inner base starts
    triangles: int = 0  # estimate for the ball STL
    warnings: list[str] = field(default_factory=list)
    cap: CapPreview | None = None  # what the cap model draws, None without cap
    deco_gaps: list[float] | None = None  # widths (deg) of the decorated rooms; None = no decoration


def shrink(brightness: np.ndarray, max_px: int = PREVIEW_MAX_PX) -> np.ndarray:
    """Photo brightness shrunk for the preview (keeps the aspect ratio)."""
    h, w = brightness.shape
    s = max_px / max(h, w)
    if s >= 1:
        return brightness
    img = Image.fromarray(brightness.astype(np.float32))
    size = (max(2, round(w * s)), max(2, round(h * s)))
    return np.asarray(img.resize(size, Image.Resampling.BILINEAR), dtype=np.float32)


def estimate_triangles(cfg: SphereConfig) -> int:
    """Triangles of the ball mesh (each surface ~ 2 per vertex)."""
    return 2 * (relief_layout(cfg).n_vertices + smooth_layout(cfg).n_vertices)


def analyse(cfg: SphereConfig, eff: SphereConfig, cap=None) -> PreviewInfo:
    """Cut latitudes, triangle estimate and warnings (same rules as litho-cap).
    `cap`: the parameters of a cap model (caps/models.py), None = no cap. The
    plain wall is taken as base_thickness, like litho-cap would measure it."""
    info = PreviewInfo(eff, triangles=estimate_triangles(eff))
    if cap is None:
        return info
    cv = model_of(cap).preview(cap, cfg.radius, cfg.radius - cfg.base_thickness)
    info.cap = cv
    lat = lambda z: math.degrees(math.asin(max(-1.0, min(1.0, z / cfg.radius))))  # noqa: E731
    info.cut_lat, info.base_lat = lat(cv.cut_z), lat(cv.base_z)
    info.warnings += cv.warnings
    if eff.lat_max > info.base_lat:
        msg = f"la foto arriva a {eff.lat_max:.0f}°: "
        if eff.lat_max > info.cut_lat:
            msg += f"sopra {info.cut_lat:.0f}° viene tagliata via, "
        msg += (f"da {info.base_lat:.0f}° in su è coperta dentro dalla base del tappo "
                f"(lì non passa luce). Lat max ≤ {math.floor(info.base_lat)}° la evita.")
        info.warnings.append(msg)
    return info


def _camera(view_lon: float, view_elev: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Unit vectors: right, up, towards the camera (world coords, z up)."""
    a, e = math.radians(view_lon), math.radians(view_elev)
    d = np.array([math.cos(e) * math.cos(a), math.cos(e) * math.sin(a), math.sin(e)])
    r = np.array([-math.sin(a), math.cos(a), 0.0])  # increasing phi = to the right
    u = np.cross(d, r)
    return r, u, d


SHADES = 128  # quantised inner-light shading levels (colour lookup table)


def _colour_lut() -> np.ndarray:
    """RGB (uint8) for [shade level, light level]: WARM scaled by the light
    through the wall (0.18 .. 1) and by the shading."""
    shade = np.linspace(0, 1, SHADES, dtype=np.float32)[:, None, None]
    light = np.linspace(0, 1, 256, dtype=np.float32)[None, :, None]
    return np.clip(WARM * (0.18 + 0.82 * light) * shade, 0, 255).astype(np.uint8)


@dataclass(eq=False)
class _Scene:
    """Everything that depends on the parameters but not on the view."""

    key: tuple
    info: PreviewInfo
    cfg: SphereConfig
    eff: SphereConfig
    cap: CapPreview | None
    size: int
    scale: float
    cx: float
    cy: float
    tex: np.ndarray  # light level (uint8) over one period of the photo band, lat x lon
    on_photo: np.ndarray  # same grid, bool: there is photo there
    row_scale: float  # texture rows per degree of latitude
    col_scale: float  # texture columns per degree of longitude
    lon_start: float  # longitude of texture column 0 (deg)
    period: float  # longitude covered (deg): one face, or 360 with several photos
    base_level: int  # light level of the plain wall


@dataclass(eq=False)
class _View:
    """Per-pixel geometry for one elevation (camera at longitude 0)."""

    key: tuple
    idx: np.ndarray  # flat image index of every visible ball pixel
    phi0: np.ndarray  # its azimuth (deg) for a camera at longitude 0
    band: np.ndarray  # inside the photo's latitude band
    row: np.ndarray  # texture row (valid where band)
    shade: np.ndarray  # shading level (uint8), cap base darkening included
    covered: np.ndarray  # behind the cap's inner base
    hidden: np.ndarray  # (size, size) bool: ball pixels removed above the cut
    visible: np.ndarray  # (size, size) bool: idx as a mask
    backdrop: np.ndarray  # (size * size, 3) uint8: background (+ lid if seen from below)


class PreviewRenderer:
    """Renders previews, caching what doesn't change between frames.

    The ball is an orthographic view of a sphere (inverse orthographic
    projection, Snyder 1987, "Map Projections: A Working Manual", ch. 20):
    every screen pixel inside the disc maps to a point (lat, lon) of the
    sphere. Turning the ball about its axis only adds a constant to the
    longitude of every pixel, so the work is split in three:

    - parameters changed -> the thickness field (the real mesh mapping) is
      sampled once on a lat/lon grid as fine as the screen (`_Scene`);
    - elevation changed -> lat / azimuth / shading of every pixel (`_View`,
      the only trigonometry);
    - every frame -> longitude shift, modulo, two table lookups. A few ms,
      so dragging "Gira la vista" is smooth.
    """

    def __init__(self) -> None:
        self._scene: _Scene | None = None
        self._view: _View | None = None
        self._lut = _colour_lut()

    # ------------------------------------------------------------ caches
    def _scene_for(self, brightness, cfg, cap, size: int, decoration=None) -> _Scene:
        multi = not isinstance(cfg, SphereConfig)
        photos = list(brightness) if multi else [brightness]
        deco = () if decoration is None else (id(decoration), decoration.shape)
        key = (tuple(id(b) for b in photos), tuple(b.shape for b in photos),
               tuple(cfg) if multi else cfg, cap, size, deco)
        sc = self._scene
        if sc is not None and sc.key[0] == key[0] and sc.key[1:] == key[1:]:
            return sc
        small = [shrink(b) for b in photos]
        field_, eff = prepare_field(small if multi else small[0], cfg,
                                    None if decoration is None else shrink(decoration))
        cfg = cfg[0] if multi else cfg  # ball settings: the same for every photo
        info = analyse(cfg, eff, cap)
        if isinstance(field_, DecoratedField):
            info.deco_gaps = [g[1] for g in field_.gaps]
            if not field_.gaps:
                info.warnings.insert(0, (
                    "decorazione: non c'è spazio tra le foto (almeno "
                    f"{MIN_GAP:g}°): riduci la larghezza della foto per farle posto."))

        R = cfg.radius
        top_extra = info.cap.top_extra if info.cap else 0.0
        scale = size / (2 * R * 1.06 + top_extra)  # sphere + lid fit: px per mm
        cx, cy = size / 2, size / 2 + top_extra * scale / 2  # sphere centre

        # Texture over the photo band for one period of the pattern (one face;
        # all the way round with several photos), ~1 sample per screen pixel
        # where the ball faces the camera (finer than needed everywhere else).
        per_deg = max(1.0, R * scale * math.pi / 180)
        lat_span = eff.lat_max - eff.lat_min
        period = 360.0 if multi else eff.sector
        lon_start = eff.lon_center - eff.sector / 2
        nr = max(2, math.ceil(lat_span * per_deg) + 1)
        nc = max(2, math.ceil(period * per_deg) + 1)
        lat = np.linspace(eff.lat_max, eff.lat_min, nr)
        lon = np.linspace(lon_start, lon_start + period, nc)
        theta = np.radians(90.0 - lat)[:, None].repeat(nc, axis=1)
        phi = (np.radians(lon) % (2 * np.pi))[None, :].repeat(nr, axis=0)
        span = cfg.max_thickness - cfg.min_thickness

        def level(t):
            return np.rint(np.clip((cfg.max_thickness - t) / span, 0, 1) * 255).astype(np.uint8)

        t, on_photo = field_.sample(theta, phi)
        sc = _Scene(key, info, cfg, eff, info.cap, size, scale, cx, cy, level(t), on_photo,
                    (nr - 1) / lat_span, (nc - 1) / period, lon_start, period,
                    int(level(np.float64(cfg.base_thickness))))
        self._scene, self._view = sc, None
        return sc

    def _view_for(self, sc: _Scene, elev: float) -> _View:
        key = (elev,)
        if self._view is not None and self._view.key == key:
            return self._view
        size, R, eff = sc.size, sc.cfg.radius, sc.eff
        r, u, d = _camera(0.0, elev)
        ys, xs = np.mgrid[0:size, 0:size].astype(np.float32)
        sx = (xs + 0.5 - sc.cx) / sc.scale
        sy = (sc.cy - ys - 0.5) / sc.scale
        rr = sx * sx + sy * sy
        disc = rr < R * R
        sz = np.sqrt(np.clip(R * R - rr[disc], 0, None))
        sx, sy = sx[disc], sy[disc]
        px = sx * r[0] + sy * u[0] + sz * d[0]
        py = sx * r[1] + sy * u[1] + sz * d[1]
        pz = sx * r[2] + sy * u[2] + sz * d[2]
        hidden = np.zeros((size, size), dtype=bool)
        if sc.cap is not None:  # above the cut the ball is gone
            cut = pz > sc.cap.cut_z
            hidden[disc] = cut
            keep = ~cut
            px, py, pz, sz = px[keep], py[keep], pz[keep], sz[keep]
        visible = disc & ~hidden
        idx = np.flatnonzero(visible)

        lat = np.degrees(np.arcsin(np.clip(pz / R, -1, 1)))
        phi0 = np.degrees(np.arctan2(py, px)).astype(np.float32)
        # Lit from inside: a bit darker towards the rim (longer path in the wall).
        shade = 0.55 + 0.45 * np.sqrt(np.clip(sz / R, 0, 1))
        info = sc.info
        if info.base_lat is not None:
            # The cap's inner base backs the wall here: no light gets through.
            covered = (lat > info.base_lat) & (lat <= info.cut_lat)
            shade = np.where(covered, shade * 0.35, shade)
        else:
            covered = np.zeros(lat.shape, dtype=bool)
        band = (lat >= eff.lat_min) & (lat <= eff.lat_max)
        row = np.clip(np.rint((eff.lat_max - lat) * sc.row_scale), 0,
                      sc.tex.shape[0] - 1).astype(np.intp)
        shade_i = np.rint(shade * (SHADES - 1)).astype(np.uint8)
        # Seen from below the lid is behind the ball: drawn first, the ball
        # covers it (from above it is in front: drawn after, in render).
        back = Image.new("RGB", (size, size), BACKGROUND)
        if sc.cap is not None and elev < 0:
            sc.cap.draw(back, sc.scale, sc.cx, sc.cy, elev)
        backdrop = np.asarray(back).reshape(-1, 3)
        self._view = _View(key, idx, phi0, band, row, shade_i, covered, hidden, visible,
                           backdrop)
        return self._view

    # ------------------------------------------------------------ frame
    def render(
        self,
        brightness: np.ndarray | Sequence[np.ndarray],
        cfg: SphereConfig | Sequence[SphereConfig],
        cap=None,
        size: int = 560,
        view_lon: float | None = None,
        view_elev: float = 0.0,
        outline: bool = True,
        decoration: np.ndarray | None = None,
    ) -> tuple[Image.Image, PreviewInfo]:
        """See the module function `render`."""
        sc = self._scene_for(brightness, cfg, cap, size, decoration)
        v = self._view_for(sc, float(view_elev))
        a = sc.eff.lon_center if view_lon is None else view_lon

        # Camera at longitude a: every azimuth shifts by a (no trigonometry).
        lon = (v.phi0 + np.float32(a - sc.lon_start)) % np.float32(sc.period)
        band = v.band
        col = np.clip(np.rint(lon[band] * sc.col_scale), 0, sc.tex.shape[1] - 1).astype(np.intp)
        row = v.row[band]
        level = np.full(lon.shape, sc.base_level, dtype=np.uint8)
        level[band] = sc.tex[row, col]
        inside = np.zeros(lon.shape, dtype=bool)
        inside[band] = sc.on_photo[row, col]
        rgb = self._lut[v.shade, level]
        lost = v.covered & inside  # photo behind the cap base: orange (a warning)
        if lost.any():
            rgb[lost] = np.clip(0.4 * rgb[lost] + 0.6 * COVERED, 0, 255).astype(np.uint8)

        img = v.backdrop.copy()
        img[v.idx] = rgb
        img = img.reshape(size, size, 3)
        if outline:  # edge of the photo area (not along the cut)
            mask = v.hidden.copy()
            mask.reshape(-1)[v.idx] = inside
            edge = mask & ~(np.roll(mask, 1, 0) & np.roll(mask, -1, 0)
                            & np.roll(mask, 1, 1) & np.roll(mask, -1, 1))
            img[edge & v.visible] = OUTLINE

        out = Image.fromarray(img, "RGB")
        if sc.cap is not None and view_elev >= 0:
            sc.cap.draw(out, sc.scale, sc.cx, sc.cy, view_elev)
        return out, sc.info


def render(
    brightness: np.ndarray | Sequence[np.ndarray],
    cfg: SphereConfig | Sequence[SphereConfig],
    cap=None,
    size: int = 560,
    view_lon: float | None = None,
    view_elev: float = 0.0,
    outline: bool = True,
    decoration: np.ndarray | None = None,
) -> tuple[Image.Image, PreviewInfo]:
    """Preview image (size x size) and info for a photo brightness array.

    `brightness` is the raw photo (rows, cols, [0, 1]); zoom, fit and tone
    are applied here like in the real pipeline. Several photos: a list of
    arrays + the list of their configs (config.photo_configs). `cap`: the
    parameters of a cap model (caps/models.py; e.g. light_cap.CapConfig), None =
    no cap. `decoration`: a picture's brightness to put between the photos
    (mapping.DecoratedField), None = none. Raises ValueError for an invalid config (as SphereConfig / the
    cap model would). For many frames
    (the GUI) keep a PreviewRenderer: it reuses the work between them.
    """
    return PreviewRenderer().render(brightness, cfg, cap, size, view_lon, view_elev, outline,
                                    decoration)


def icon(size: int = 256) -> Image.Image:
    """App icon (RGBA): flat ball lit from inside, a sun-and-hills "photo"
    (darker = thicker wall), cap and hanger loop. Drawn 4x larger, then shrunk
    (anti-aliasing)."""
    n = size * 4

    def px(v: float) -> float:  # fraction of the icon -> pixels
        return v * n

    cx, cy, r = 0.5, 0.565, 0.37
    yy, xx = (np.mgrid[0:n, 0:n].astype(np.float32) + 0.5) / n
    # warm glow, brightest where the light sits (a little above the centre)
    t = np.clip(np.hypot(xx - 0.46, yy - 0.49) / (r * 1.25), 0, 1)[..., None] ** 1.4
    inner = np.array([255, 226, 160], np.float32)
    outer = np.array([239, 128, 52], np.float32)
    ball = Image.fromarray((inner + (outer - inner) * t).astype(np.uint8)).convert("RGBA")
    art = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    a = ImageDraw.Draw(art)
    a.ellipse([px(0.57), px(0.42), px(0.69), px(0.54)], fill=(255, 246, 222, 230))
    a.polygon([(px(0.06), px(0.98)), (px(0.38), px(0.58)), (px(0.62), px(0.86)),
               (px(0.62), px(0.98))], fill=(196, 92, 40, 200))
    a.polygon([(px(0.40), px(0.98)), (px(0.68), px(0.66)), (px(0.98), px(0.98))],
              fill=(214, 108, 46, 190))
    ball.alpha_composite(art)

    def disc(radius: float, value: int) -> Image.Image:
        m = Image.new("L", (n, n), 0)
        ImageDraw.Draw(m).ellipse([px(cx - radius), px(cy - radius),
                                   px(cx + radius), px(cy + radius)], fill=value)
        return m

    out = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    out.paste((255, 170, 80, 255), (0, 0),
              disc(r + 0.035, 90).filter(ImageFilter.GaussianBlur(px(0.03))))  # halo
    out.paste(ball, (0, 0), disc(r, 255))
    d = ImageDraw.Draw(out)
    slate = (92, 101, 122, 255)
    d.ellipse([px(0.447), px(0.07), px(0.553), px(0.176)], outline=slate,
              width=round(px(0.028)))
    d.rounded_rectangle([px(0.39), px(0.162), px(0.61), px(0.235)], radius=px(0.022),
                        fill=slate)
    return out.resize((size, size), Image.Resampling.LANCZOS)
