"""End-to-end: image (path or array) -> watertight mesh."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import trimesh

from litho_sphere.config import SphereConfig
from litho_sphere.image import adjust_tone, fit_to_region, prepare_image
from litho_sphere.mapping import ThicknessField
from litho_sphere.mesh import build_mesh


def build_sphere(image: str | Path | np.ndarray, cfg: SphereConfig) -> trimesh.Trimesh:
    """Build the lithophane ball.

    `image` is a file path, or a brightness array in [0, 1] (rows, cols).
    """
    if isinstance(image, np.ndarray):
        brightness = adjust_tone(fit_to_region(image.astype(np.float32), cfg), cfg)
    else:
        brightness = prepare_image(image, cfg)
    return build_mesh(ThicknessField(brightness, cfg), cfg)
