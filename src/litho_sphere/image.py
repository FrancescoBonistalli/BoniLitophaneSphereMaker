"""Photo loading and tone processing.

Output of this module is always a float32 brightness array in [0, 1]
(0 = black, 1 = white), shape (rows, cols), row 0 = top of the photo.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

from litho_sphere.config import SphereConfig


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


def fit_to_region(brightness: np.ndarray, cfg: SphereConfig) -> np.ndarray:
    """Centre-crop the photo to the region's aspect ratio (if cfg.fit == 'crop')."""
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


def adjust_tone(brightness: np.ndarray, cfg: SphereConfig) -> np.ndarray:
    """Apply contrast, gamma and optional inversion."""
    b = (brightness - 0.5) * cfg.contrast + 0.5
    b = np.clip(b, 0.0, 1.0)
    b = b**cfg.gamma
    if cfg.invert:
        b = 1.0 - b
    return b.astype(np.float32)


def prepare_image(path: str | Path, cfg: SphereConfig) -> np.ndarray:
    """Full image pipeline: load -> fit -> tone."""
    return adjust_tone(fit_to_region(load_grayscale(path), cfg), cfg)
