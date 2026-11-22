"""End-to-end: image (path or array) -> watertight mesh."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import trimesh

from litho_sphere.config import SphereConfig
from litho_sphere.image import prepare_image
from litho_sphere.mapping import ThicknessField
from litho_sphere.mesh import build_mesh


def build_sphere_with_config(
    image: str | Path | np.ndarray, cfg: SphereConfig
) -> tuple[trimesh.Trimesh, SphereConfig]:
    """Build the ball; also return the effective config (see prepare_image)."""
    brightness, cfg = prepare_image(image, cfg)
    return build_mesh(ThicknessField(brightness, cfg), cfg), cfg


def build_sphere(image: str | Path | np.ndarray, cfg: SphereConfig) -> trimesh.Trimesh:
    """Build the lithophane ball.

    `image` is a file path, or a brightness array in [0, 1] (rows, cols).
    """
    return build_sphere_with_config(image, cfg)[0]
