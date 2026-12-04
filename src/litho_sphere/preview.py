"""Fast 2D preview of a ball: the photo as it lands on the sphere, with the
light cap on top. Pure NumPy + Pillow (no Tk), used by the GUI (ui.py).

The ball is drawn as seen from outside (orthographic camera at longitude
`view_lon`, `view_elev` degrees above the equator), lit from inside: the
brightness of each point follows the wall thickness the real mesh will have
there (white = thin = bright), using the very same mapping as the mesh
(`ThicknessField`), so faces, crop, zoom and orientation match the STL.
Above the cut the ball is gone and the lid is drawn instead; the band the
cap's inner base covers is tinted.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
from PIL import Image, ImageDraw

from litho_sphere.config import SphereConfig
from litho_sphere.image import prepare_image
from litho_sphere.light_cap import CapConfig, CapGeometry
from litho_sphere.mapping import ThicknessField, relief_layout, smooth_layout

PREVIEW_MAX_PX = 700  # the photo is shrunk to this for the preview (speed)

BACKGROUND = (38, 40, 46)
WARM = np.array([255, 214, 150], dtype=np.float32)  # LED-lit PLA
OUTLINE = (80, 170, 255)  # edge of the photo area
COVERED = np.array([255, 140, 40], dtype=np.float32)  # photo behind the cap base
LID = (215, 220, 228)
LID_TOP = (238, 241, 246)
LID_EDGE = (120, 125, 135)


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


def render(
    brightness: np.ndarray,
    cfg: SphereConfig,
    cap: CapConfig | None = None,
    size: int = 560,
    view_lon: float | None = None,
    view_elev: float = 15.0,
    outline: bool = True,
) -> tuple[Image.Image, PreviewInfo]:
    """Preview image (size x size) and info for a photo brightness array.

    `brightness` is the raw photo (rows, cols, [0, 1]); zoom, fit and tone
    are applied here like in the real pipeline. Raises ValueError for an
    invalid config (as SphereConfig / CapGeometry would).
    """
    prepared, eff = prepare_image(shrink(brightness), cfg)
    info = analyse(cfg, eff, cap)
    field_ = ThicknessField(prepared, eff)

    R = cfg.radius
    top_extra = (cap.cap_height + cap.lid_thickness + 2) if cap else 0.0
    margin = 1.06
    # Fit sphere + lid: world units per pixel.
    span = 2 * R * margin + top_extra
    scale = size / span
    cx = size / 2
    cy = size / 2 + top_extra * scale / 2  # sphere centre (image y grows downwards)

    r_vec, u_vec, d_vec = _camera(eff.lon_center if view_lon is None else view_lon, view_elev)
    ys, xs = np.mgrid[0:size, 0:size].astype(np.float32)
    sx = (xs + 0.5 - cx) / scale
    sy = (cy - ys - 0.5) / scale
    rr = sx * sx + sy * sy
    disc = rr < R * R
    sz = np.sqrt(np.clip(R * R - rr, 0, None))
    P = (sx[..., None] * r_vec + sy[..., None] * u_vec + sz[..., None] * d_vec)[disc]
    px, py, pz = P[:, 0], P[:, 1], P[:, 2]
    theta = np.arccos(np.clip(pz / R, -1, 1))
    phi = np.arctan2(py, px) % (2 * np.pi)

    t = field_(theta, phi)
    light = (cfg.max_thickness - t) / (cfg.max_thickness - cfg.min_thickness)
    # Lit from inside: a bit darker towards the rim (longer path in the wall).
    cos_view = sz[disc] / R
    shade = 0.55 + 0.45 * np.sqrt(np.clip(cos_view, 0, 1))
    rgb = WARM * (0.18 + 0.82 * np.clip(light, 0, 1))[:, None] * shade[:, None]

    lat = 90.0 - np.degrees(theta)
    lon = (np.degrees(phi) - eff.lon_center + eff.sector / 2) % eff.sector - eff.sector / 2
    inside = (lat >= eff.lat_min) & (lat <= eff.lat_max) & (np.abs(lon) <= eff.lon_span / 2)
    if cap is not None and info.base_lat is not None:
        # The cap's inner base backs the wall here: no light gets through.
        covered = (lat > info.base_lat) & (lat <= info.cut_lat)
        rgb[covered] *= 0.35
        lost = covered & inside  # photo there: shown in orange (a warning)
        rgb[lost] = 0.4 * rgb[lost] + 0.6 * COVERED

    img = np.empty((size, size, 3), dtype=np.float32)
    img[:] = BACKGROUND
    img[disc] = rgb

    if outline:
        mask = np.zeros((size, size), dtype=bool)
        mask[disc] = inside
        edge = mask & ~(np.roll(mask, 1, 0) & np.roll(mask, -1, 0)
                        & np.roll(mask, 1, 1) & np.roll(mask, -1, 1))
        img[edge & disc] = OUTLINE

    if cap is not None:  # above the cut the ball is gone (the lid is drawn there)
        g = cap_geometry(cfg, cap)
        cut = np.zeros((size, size), dtype=bool)
        cut[disc] = pz > g.cut_z
        img[cut] = BACKGROUND

    out = Image.fromarray(np.clip(img, 0, 255).astype(np.uint8), "RGB")
    if cap is not None:
        _draw_lid(out, g, cap, scale, cx, cy, view_elev)
    return out, info


def _draw_lid(img: Image.Image, g: CapGeometry, cap: CapConfig, scale: float,
              cx: float, cy: float, view_elev: float) -> None:
    """The screw lid (cylinder) on the cut, with the neck hole and the cord."""
    draw = ImageDraw.Draw(img)
    e = math.radians(view_elev)
    rc = cap.cut_diameter / 2 * scale
    k = max(math.sin(e), 0.004)  # ellipse flattening

    def y_of(z: float) -> float:
        return cy - z * math.cos(e) * scale

    z0, z1 = g.cut_z + cap.axial_clearance, g.top_z + cap.lid_thickness
    y0, y1 = y_of(z0), y_of(z1)
    draw.ellipse((cx - rc, y0 - rc * k, cx + rc, y0 + rc * k), fill=LID, outline=LID_EDGE)
    draw.rectangle((cx - rc, y1, cx + rc, y0), fill=LID)
    draw.line((cx - rc, y1, cx - rc, y0), fill=LID_EDGE)
    draw.line((cx + rc, y1, cx + rc, y0), fill=LID_EDGE)
    draw.ellipse((cx - rc, y1 - rc * k, cx + rc, y1 + rc * k), fill=LID_TOP, outline=LID_EDGE)
    rh = cap.neck_hole_diameter / 2 * scale
    rn = cap.neck_diameter / 2 * scale
    draw.ellipse((cx - rh, y1 - rh * k, cx + rh, y1 + rh * k), fill=(70, 72, 80))
    # The light's neck sticking out of the hole, and the cord (= hanger).
    yn = y_of(g.top_z + 9)
    draw.rectangle((cx - rn, yn, cx + rn, y1), fill=(245, 245, 245), outline=LID_EDGE)
    draw.ellipse((cx - rn, yn - rn * k, cx + rn, yn + rn * k), fill=(250, 250, 250),
                 outline=LID_EDGE)
    top = max(4.0, yn - 4 * scale)
    draw.line((cx, yn, cx, top), fill=(200, 60, 60), width=max(1, round(0.8 * scale)))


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
