"""End-to-end: image (path or array) -> watertight mesh."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

import numpy as np
import trimesh

from litho_sphere.sphere.config import SphereConfig
from litho_sphere.sphere.mapping import prepare_field
from litho_sphere.sphere.mesh import build_mesh


def build_sphere_with_config(
    image: str | Path | np.ndarray | Sequence[str | Path | np.ndarray],
    cfg: SphereConfig | Sequence[SphereConfig],
) -> tuple[trimesh.Trimesh, SphereConfig]:
    """Build the ball; also return the effective config (see prepare_image).
    Several photos: lists of images and configs (config.photo_configs)."""
    field, eff = prepare_field(image, cfg)
    return build_mesh(field, eff), eff


def build_sphere(
    image: str | Path | np.ndarray | Sequence[str | Path | np.ndarray],
    cfg: SphereConfig | Sequence[SphereConfig],
) -> trimesh.Trimesh:
    """Build the lithophane ball.

    `image` is a file path, or a brightness array in [0, 1] (rows, cols);
    several photos: a list of them + the list of their configs.
    """
    return build_sphere_with_config(image, cfg)[0]
