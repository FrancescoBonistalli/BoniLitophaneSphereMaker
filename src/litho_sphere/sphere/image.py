"""Photo loading and tone processing.

Output of this module is always a float32 brightness array in [0, 1]
(0 = black, 1 = white), shape (rows, cols), row 0 = top of the photo.
"""

from __future__ import annotations

import math
from dataclasses import replace
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

from litho_sphere.sphere.config import SphereConfig


def load_grayscale(path: str | Path) -> np.ndarray:
    """Load an image file as brightness in [0, 1], honouring EXIF rotation.

    Transparent areas are treated as white (thinnest wall).
    """
    with Image.open(path) as img:
        img = ImageOps.exif_transpose(img)
        if img.mode in ("RGBA", "LA", "PA") or "transparency" in img.info:
            rgba = img.convert("RGBA")
            white = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
            img = Image.alpha_composite(white, rgba)
        gray = img.convert("L")
        return np.asarray(gray, dtype=np.float32) / 255.0


def target_aspect(cfg: SphereConfig) -> float:
    """Width/height ratio the image region has on the sphere (at the equator)."""
    return cfg.lon_span / (cfg.lat_max - cfg.lat_min)


def apply_zoom(brightness: np.ndarray, zoom: float) -> np.ndarray:
    """Keep the central 1/zoom of the photo (same aspect ratio)."""
    if zoom <= 1.0:
        return brightness
    h, w = brightness.shape
    new_h, new_w = max(1, round(h / zoom)), max(1, round(w / zoom))
    y0, x0 = (h - new_h) // 2, (w - new_w) // 2
    return brightness[y0 : y0 + new_h, x0 : x0 + new_w]


def contain_config(cfg: SphereConfig, height: int, width: int) -> SphereConfig:
    """Config whose photo area has the photo's aspect and fits inside cfg's area.

    lon_span = (lat_max - lat_min) * width / height if that fits, otherwise the
    full lon_span is used and the latitude band shrinks around its centre.
    """
    lat_span = cfg.lat_max - cfg.lat_min
    aspect = width / height
    if lat_span * aspect <= cfg.lon_span:
        new = replace(cfg, lon_span=lat_span * aspect)
    else:
        mid = (cfg.lat_max + cfg.lat_min) / 2
        half = cfg.lon_span / aspect / 2
        new = replace(cfg, lat_min=mid - half, lat_max=mid + half)
    # The area now matches the photo exactly: nothing left to crop.
    return replace(new, fit="stretch")


def crop_window(h: int, w: int, cfg: SphereConfig) -> tuple[int, int, int, int]:
    """Part of an h x w photo that zoom + fit keep: (y0, x0, rows, cols).

    Its size is what apply_zoom() then fit_to_region() would keep; pan_x /
    pan_y place it in the photo instead of centring it (percent of the free
    margin: +100 x = photo moved fully right on the ball, i.e. its left edge
    kept; +100 y = moved fully up, its bottom edge kept).
    """
    rows, cols = h, w
    if cfg.zoom > 1.0:
        rows, cols = max(1, round(h / cfg.zoom)), max(1, round(w / cfg.zoom))
    if cfg.fit == "crop":
        want = target_aspect(cfg)
        if cols / rows > want:
            cols = max(1, round(rows * want))
        else:
            rows = max(1, round(cols / want))
    # pan 0 = the centre crop of apply_zoom + fit_to_region (within 1 px)
    x0 = int((1 - cfg.pan_x / 100) / 2 * (w - cols))
    y0 = int((1 + cfg.pan_y / 100) / 2 * (h - rows))
    return y0, x0, rows, cols


def pan_room(h: int, w: int, cfg: SphereConfig) -> tuple[float, float]:
    """Fraction of the photo's width and height left out by zoom + fit: how
    far pan_x / pan_y can move it (0 = they have no effect)."""
    _, _, rows, cols = crop_window(h, w, cfg)
    return 1 - cols / w, 1 - rows / h


def fit_to_region(brightness: np.ndarray, cfg: SphereConfig) -> np.ndarray:
    """Centre-crop the photo to the region's aspect ratio (if cfg.fit == 'crop')."""
    if cfg.fit == "contain":
        raise ValueError("resolve fit='contain' with contain_config() first")
    if cfg.fit == "stretch":
        return brightness
    h, w = brightness.shape
    want = target_aspect(cfg)
    if w / h > want:  # too wide -> crop width
        new_w = max(1, round(h * want))
        x0 = (w - new_w) // 2
        return brightness[:, x0 : x0 + new_w]
    new_h = max(1, round(w / want))  # too tall -> crop height
    y0 = (h - new_h) // 2
    return brightness[y0 : y0 + new_h, :]


def adjust_shadows(b: np.ndarray, amount: float) -> np.ndarray:
    """Lighten (amount > 0) or darken (< 0) only the tones darker than
    s = |amount| / 100; with d = 1 - b/s (0 from s up):
    lighter: b + 0.4 s d^2 (black becomes 0.4 s), darker: b - b d^2 (black
    stays black). No step or kink at s and always increasing, so the order of
    the tones and some detail inside the dark areas are kept."""
    s = abs(amount) / 100.0
    if s == 0:
        return b
    d2 = np.clip(1.0 - b / s, 0.0, None) ** 2
    return b + 0.4 * s * d2 if amount > 0 else b - b * d2


def adjust_tone(brightness: np.ndarray, cfg: SphereConfig) -> np.ndarray:
    """Apply contrast, gamma, optional inversion and shadows (last: they
    act on what comes out dark on the ball)."""
    b = (brightness - 0.5) * cfg.contrast + 0.5
    b = np.clip(b, 0.0, 1.0)
    b = b**cfg.gamma
    if cfg.invert:
        b = 1.0 - b
    b = adjust_shadows(b, cfg.shadows)
    return b.astype(np.float32)


def prepare_image(
    source: str | Path | np.ndarray, cfg: SphereConfig
) -> tuple[np.ndarray, SphereConfig]:
    """Full image pipeline: load -> zoom + fit + pan (crop_window) -> tone.

    `source` is a file path or a brightness array in [0, 1] (rows, cols).
    Returns the processed brightness and the effective config (differs from
    `cfg` only for fit='contain', where the photo area is resized).
    """
    if isinstance(source, np.ndarray):
        brightness = source.astype(np.float32)
    else:
        brightness = load_grayscale(source)
    y0, x0, rows, cols = crop_window(*brightness.shape, cfg)
    brightness = brightness[y0 : y0 + rows, x0 : x0 + cols]
    if cfg.fit == "contain":
        cfg = contain_config(cfg, rows, cols)
    return adjust_tone(brightness, cfg), cfg


# --------------------------------------------------------------------------
# Decoration between the photos (mapping.DecoratedField)
# --------------------------------------------------------------------------

DECO_INK = 0.25  # brightness difference from the background that counts as drawing
DECO_PX_PER_DEG = 25.0  # decoration canvas resolution cap (~3 px per 0.1 mm vertex at R 40)


def deco_fit_radius(width: float, lat_min: float, lat_max: float) -> float:
    """Radius (deg of arc) of the largest circle, centred in the room
    width x lat_min..lat_max between two photos, that stays inside it as seen
    on the ball: the room's sides are meridians, so at latitude lat its
    half-width is width / 2 * cos(lat)."""
    lat_c = (lat_min + lat_max) / 2
    y = np.linspace(-1.0, 1.0, 401)

    def fits(r: float) -> bool:
        half = width / 2 * np.cos(np.radians(lat_c + r * y))
        return bool(np.all(r * r * (1 - y * y) <= half * half + 1e-12))

    lo, hi = 0.0, (lat_max - lat_min) / 2
    if fits(hi):
        return hi
    for _ in range(40):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if fits(mid) else (lo, mid)
    return lo


def decoration_canvas(brightness: np.ndarray, width: float, lat_min: float,
                      lat_max: float, cfg: SphereConfig,
                      with_background: bool = False) -> np.ndarray | tuple[np.ndarray, float]:
    """The picture that fills one room between photos, ready for a
    ThicknessField with lon_span = width, lat_min..lat_max, fit = stretch
    (equirectangular: columns = longitude, row 0 = lat_max), toned with the
    deco_* settings (`cfg.deco_tone()`).

    The decoration's background (median of its border pixels) fills the
    whole room. Its drawing (pixels that differ from the background by more
    than DECO_INK) is centred in the room and scaled so the smallest circle
    around the picture's centre holding it is `cfg.deco_size` % of the
    largest circle that fits (`deco_fit_radius`). Columns are scaled by
    cos(latitude) (sinusoidal projection), so a round drawing stays round on
    the ball also away from the equator. `with_background`: also return the
    background's brightness after the tone.
    """
    img = np.asarray(brightness, dtype=np.float32)
    h, w = img.shape
    border = np.concatenate([img[0], img[-1], img[:, 0], img[:, -1]])
    bg = float(np.median(border))
    ys, xs = np.nonzero(np.abs(img - bg) > DECO_INK)
    cy, cx = (h - 1) / 2, (w - 1) / 2
    r_px = (float(np.sqrt(((ys - cy) ** 2 + (xs - cx) ** 2).max())) + 1.0
            if len(ys) else min(h, w) / 2)
    r_deg = cfg.deco_size / 100.0 * deco_fit_radius(width, lat_min, lat_max)
    # Never more picture pixels per degree than DECO_PX_PER_DEG: shrink a big
    # picture first (LANCZOS, no aliasing), the bilinear sampling then is fine.
    s = DECO_PX_PER_DEG * r_deg / r_px
    if s < 1.0:
        size = (max(2, round(w * s)), max(2, round(h * s)))
        img = np.asarray(Image.fromarray(img).resize(size, Image.Resampling.LANCZOS),
                         dtype=np.float32)
        r_px *= size[0] / w
        h, w = img.shape
        cy, cx = (h - 1) / 2, (w - 1) / 2
    px_per_deg = min(DECO_PX_PER_DEG, r_px / r_deg) if r_deg > 0 else 1.0
    lon = np.linspace(-width / 2, width / 2, max(2, math.ceil(width * px_per_deg) + 1))
    lat = np.linspace(lat_max, lat_min, max(2, math.ceil((lat_max - lat_min) * px_per_deg) + 1))
    lat_c = (lat_min + lat_max) / 2
    k = r_px / r_deg if r_deg > 0 else 0.0  # picture pixels per degree of arc
    u = cx + (lon[None, :] * np.cos(np.radians(lat))[:, None]) * k
    v = np.broadcast_to(cy - (lat - lat_c)[:, None] * k, u.shape)
    ok = (u >= 0) & (u <= w - 1) & (v >= 0) & (v <= h - 1)
    u, v = np.clip(u, 0, w - 1), np.clip(v, 0, h - 1)
    x0, y0 = np.minimum(u.astype(np.intp), w - 2), np.minimum(v.astype(np.intp), h - 2)
    fx, fy = (u - x0).astype(np.float32), (v - y0).astype(np.float32)
    val = ((img[y0, x0] * (1 - fx) + img[y0, x0 + 1] * fx) * (1 - fy)
           + (img[y0 + 1, x0] * (1 - fx) + img[y0 + 1, x0 + 1] * fx) * fy)
    canvas = np.where(ok, val, np.float32(bg)).astype(np.float32)
    tone = cfg.deco_tone()
    if with_background:
        bg_t = float(adjust_tone(np.full((1, 1), bg, dtype=np.float32), tone)[0, 0])
        return adjust_tone(canvas, tone), bg_t
    return adjust_tone(canvas, tone)
