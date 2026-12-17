"""Fast 2D preview of a ball: the photo as it lands on the sphere, with the
light cap on top. Pure NumPy + Pillow (no Tk), used by the GUI (ui.py).

The ball is drawn as seen from outside (orthographic camera at longitude
`view_lon`, `view_elev` degrees above the equator), lit from inside: the
brightness of each point follows the wall thickness the real mesh will have
there (white = thin = bright), using the very same mapping as the mesh
(`mapping.prepare_field`), so faces, crop, zoom, orientation and several
photos match the STL.
Above the cut the ball is gone and the lid is drawn instead; the band the
cap's inner base covers is tinted.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, field

import numpy as np
from PIL import Image, ImageDraw

from litho_sphere.config import SphereConfig
from litho_sphere.light_cap import CapConfig, CapGeometry
from litho_sphere.mapping import prepare_field, relief_layout, smooth_layout

PREVIEW_MAX_PX = 700  # the photo is shrunk to this for the preview (speed)

BACKGROUND = (38, 40, 46)
WARM = np.array([255, 214, 150], dtype=np.float32)  # LED-lit PLA
OUTLINE = (80, 170, 255)  # edge of the photo area
COVERED = np.array([255, 140, 40], dtype=np.float32)  # photo behind the cap base
LID = (215, 220, 228)
LID_TOP = (238, 241, 246)
LID_EDGE = (120, 125, 135)
LID_UNDER = (176, 180, 188)  # underside of the lid, seen from below


@dataclass
class PreviewInfo:
    """Numbers and warnings shown next to the preview."""

    cfg: SphereConfig  # effective config (fit=contain resolved)
    cut_lat: float | None = None  # latitude of the cut (deg), None without cap
    base_lat: float | None = None  # latitude where the cap's inner base starts
    triangles: int = 0  # estimate for the ball STL
    warnings: list[str] = field(default_factory=list)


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


def cap_geometry(cfg: SphereConfig, cap: CapConfig) -> CapGeometry:
    """Cap geometry for a ball made with cfg (wall measured like litho-cap
    would: the plain wall is base_thickness). ValueError if it doesn't fit."""
    return CapGeometry.compute(cap, cfg.radius, cfg.radius - cfg.base_thickness)


def analyse(cfg: SphereConfig, eff: SphereConfig, cap: CapConfig | None) -> PreviewInfo:
    """Cut latitudes, triangle estimate and warnings (same rules as litho-cap)."""
    info = PreviewInfo(eff, triangles=estimate_triangles(eff))
    if cap is None:
        return info
    g = cap_geometry(cfg, cap)
    lat = lambda z: math.degrees(math.asin(max(-1.0, min(1.0, z / cfg.radius))))  # noqa: E731
    info.cut_lat, info.base_lat = lat(g.cut_z), lat(g.base_z)
    # Same rule as litho-cap: the housing must clear the plain inner wall.
    hd = math.hypot(cap.body_width / 2 + g.housing_ext, cap.light_thickness / 2 + g.housing_ext)
    z = max(abs(g.floor_z), abs(g.base_z))
    if g.inner_radius**2 - z**2 < (hd + 0.5) ** 2:
        info.warnings.append("palla troppo piccola per la lucina: l'alloggio tocca la "
                             "parete (il tappo darebbe errore)")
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
    cap: CapConfig | None
    g: CapGeometry | None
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
    def _scene_for(self, brightness, cfg, cap: CapConfig | None, size: int) -> _Scene:
        multi = not isinstance(cfg, SphereConfig)
        photos = list(brightness) if multi else [brightness]
        key = (tuple(id(b) for b in photos), tuple(b.shape for b in photos),
               tuple(cfg) if multi else cfg, cap, size)
        sc = self._scene
        if sc is not None and sc.key[0] == key[0] and sc.key[1:] == key[1:]:
            return sc
        small = [shrink(b) for b in photos]
        field_, eff = prepare_field(small if multi else small[0], cfg)
        cfg = cfg[0] if multi else cfg  # ball settings: the same for every photo
        info = analyse(cfg, eff, cap)
        g = cap_geometry(cfg, cap) if cap is not None else None

        R = cfg.radius
        top_extra = (cap.cap_height + cap.lid_thickness + 2) if cap else 0.0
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
        sc = _Scene(key, info, cfg, eff, cap, g, size, scale, cx, cy, level(t), on_photo,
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
        if sc.g is not None:  # above the cut the ball is gone
            cut = pz > sc.g.cut_z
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
        if sc.g is not None and elev < 0:
            _draw_lid(back, sc.g, sc.cap, sc.scale, sc.cx, sc.cy, elev)
        backdrop = np.asarray(back).reshape(-1, 3)
        self._view = _View(key, idx, phi0, band, row, shade_i, covered, hidden, visible,
                           backdrop)
        return self._view

    # ------------------------------------------------------------ frame
    def render(
        self,
        brightness: np.ndarray | Sequence[np.ndarray],
        cfg: SphereConfig | Sequence[SphereConfig],
        cap: CapConfig | None = None,
        size: int = 560,
        view_lon: float | None = None,
        view_elev: float = 15.0,
        outline: bool = True,
    ) -> tuple[Image.Image, PreviewInfo]:
        """See the module function `render`."""
        sc = self._scene_for(brightness, cfg, cap, size)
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
        if cap is not None and view_elev >= 0:
            _draw_lid(out, sc.g, cap, sc.scale, sc.cx, sc.cy, view_elev)
        return out, sc.info


def render(
    brightness: np.ndarray | Sequence[np.ndarray],
    cfg: SphereConfig | Sequence[SphereConfig],
    cap: CapConfig | None = None,
    size: int = 560,
    view_lon: float | None = None,
    view_elev: float = 15.0,
    outline: bool = True,
) -> tuple[Image.Image, PreviewInfo]:
    """Preview image (size x size) and info for a photo brightness array.

    `brightness` is the raw photo (rows, cols, [0, 1]); zoom, fit and tone
    are applied here like in the real pipeline. Several photos: a list of
    arrays + the list of their configs (config.photo_configs). Raises ValueError for an
    invalid config (as SphereConfig / CapGeometry would). For many frames
    (the GUI) keep a PreviewRenderer: it reuses the work between them.
    """
    return PreviewRenderer().render(brightness, cfg, cap, size, view_lon, view_elev, outline)


def _draw_lid(img: Image.Image, g: CapGeometry, cap: CapConfig, scale: float,
              cx: float, cy: float, view_elev: float) -> None:
    """The screw lid (cylinder) on the cut, with the neck and the cord. From
    above: top face with the neck hole; from below (view_elev < 0): the
    underside, and the neck / cord behind the lid (the ball, drawn after,
    covers what it hides)."""
    draw = ImageDraw.Draw(img)
    e = math.radians(view_elev)
    rc = cap.cut_diameter / 2 * scale
    k = max(abs(math.sin(e)), 0.004)  # ellipse flattening
    below = view_elev < 0

    def y_of(z: float) -> float:
        return cy - z * math.cos(e) * scale

    def ellipse(y: float, r: float, **kw) -> None:
        draw.ellipse((cx - r, y - r * k, cx + r, y + r * k), **kw)

    z0, z1 = g.cut_z + cap.axial_clearance, g.top_z + cap.lid_thickness
    y0, y1 = y_of(z0), y_of(z1)
    rn = cap.neck_diameter / 2 * scale
    yn = y_of(g.top_z + 9)

    def neck() -> None:  # the light's neck sticking out of the hole, and the cord (= hanger)
        draw.rectangle((cx - rn, yn, cx + rn, y1), fill=(245, 245, 245), outline=LID_EDGE)
        ellipse(yn, rn, fill=(250, 250, 250), outline=LID_EDGE)
        top = max(4.0, yn - 4 * scale)
        draw.line((cx, yn, cx, top), fill=(200, 60, 60), width=max(1, round(0.8 * scale)))

    if below:
        neck()
        ellipse(y1, rc, fill=LID, outline=LID_EDGE)  # top face: only its rim shows
    else:
        ellipse(y0, rc, fill=LID, outline=LID_EDGE)
    draw.rectangle((cx - rc, y1, cx + rc, y0), fill=LID)
    draw.line((cx - rc, y1, cx - rc, y0), fill=LID_EDGE)
    draw.line((cx + rc, y1, cx + rc, y0), fill=LID_EDGE)
    if below:
        ellipse(y0, rc, fill=LID_UNDER, outline=LID_EDGE)
    else:
        ellipse(y1, rc, fill=LID_TOP, outline=LID_EDGE)
        ellipse(y1, cap.neck_hole_diameter / 2 * scale, fill=(70, 72, 80))
        neck()


def icon(size: int = 256) -> Image.Image:
    """App icon: a lit ball with a photo-like band and the cap (RGBA)."""
    h, w = 60, 240
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    pattern = 0.5 + 0.5 * np.sin(xx / 9) * np.cos(yy / 7)  # stand-in for a photo
    cfg = SphereConfig(resolution=2.0, lat_min=-35, lat_max=35, fit="stretch")
    img, _ = render(pattern, cfg, CapConfig(), size=size, view_elev=20, outline=False)
    rgba = img.convert("RGBA")
    arr = np.asarray(rgba).copy()
    bg = np.all(arr[..., :3] == BACKGROUND, axis=-1)
    arr[bg, 3] = 0
    return Image.fromarray(arr, "RGBA")
