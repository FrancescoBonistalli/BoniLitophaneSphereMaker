"""Build a watertight shell mesh.

The solid is bounded by:
  - the relief surface (fine RingLayout, radius varies with thickness)
  - the smooth surface (coarse RingLayout, constant radius)
  - at each pole: an apex vertex per surface (closed) or a ring wall joining
    the outer and inner rims (opening).

All vertices are generated exactly once and faces index them directly, so no
vertex merging is needed.
"""

from __future__ import annotations

from collections.abc import Callable

import numpy as np
import trimesh

from litho_sphere.config import SphereConfig
from litho_sphere.mapping import RingLayout, ThicknessField, relief_layout, smooth_layout

RadiusFn = Callable[[np.ndarray, np.ndarray], np.ndarray]


def stitch(top: int, n_top: int, bot: int, n_bot: int) -> np.ndarray:
    """Triangles joining ring `top` (smaller theta) to ring `bot`.

    `top`/`bot` are the first vertex index of each ring; counts must have an
    integer ratio. Winding gives normals pointing away from the sphere centre.
    """
    if n_top >= n_bot:
        m = n_top // n_bot
        i = np.arange(n_top)  # one triangle per top edge
        j = np.arange(n_bot)  # one triangle per bottom edge
        t_edges = np.stack(
            [top + i, bot + ((i // m) + 1) % n_bot, top + (i + 1) % n_top], axis=-1
        )
        b_edges = np.stack([top + j * m, bot + j, bot + (j + 1) % n_bot], axis=-1)
    else:
        m = n_bot // n_top
        i = np.arange(n_bot)
        j = np.arange(n_top)
        b_edges = np.stack([top + i // m, bot + i, bot + (i + 1) % n_bot], axis=-1)
        t_edges = np.stack(
            [top + j, bot + ((j + 1) * m) % n_bot, top + (j + 1) % n_top], axis=-1
        )
    return np.concatenate([t_edges, b_edges])


def _fan(apex: int, ring: int, n: int, top: bool) -> np.ndarray:
    i = np.arange(n)
    a = np.full(n, apex)
    r0, r1 = ring + i, ring + (i + 1) % n
    return np.stack([a, r0, r1] if top else [r0, a, r1], axis=-1)


class _Surface:
    """Vertices + outward faces of one ring surface."""

    def __init__(self, layout: RingLayout, radius_fn: RadiusFn, offset: int):
        theta, phi = layout.flat_angles()
        r = radius_fn(theta, phi)
        st = np.sin(theta)
        pts = [np.stack([r * st * np.cos(phi), r * st * np.sin(phi), r * np.cos(theta)], -1)]

        offs = offset + layout.offsets
        counts = layout.counts
        faces = [
            stitch(offs[k], counts[k], offs[k + 1], counts[k + 1])
            for k in range(len(counts) - 1)
        ]
        n = offset + layout.n_vertices
        if layout.top_closed:
            # Apex radius = mean of the field at the pole, so the cap is smooth.
            p = phi[: counts[0]]
            r_apex = float(np.mean(radius_fn(np.zeros_like(p), p)))
            pts.append(np.array([[0.0, 0.0, r_apex]]))
            faces.append(_fan(n, offs[0], counts[0], top=True))
            n += 1
        if layout.bottom_closed:
            p = phi[-counts[-1] :]
            r_apex = float(np.mean(radius_fn(np.full_like(p, np.pi), p)))
            pts.append(np.array([[0.0, 0.0, -r_apex]]))
            faces.append(_fan(n, offs[-1], counts[-1], top=False))

        self.vertices = np.concatenate(pts)
        self.faces = np.concatenate(faces)
        self.top_ring = (int(offs[0]), int(counts[0]))
        self.bottom_ring = (int(offs[-1]), int(counts[-1]))


def build_mesh(field: ThicknessField, cfg: SphereConfig) -> trimesh.Trimesh:
    # Outer relief: the inside is a smooth sphere set so that base-thickness
    # areas land exactly on `diameter`.
    r_fixed_in = cfg.radius - cfg.base_thickness

    def relief_out(t, p):
        return r_fixed_in + field(t, p)

    def relief_in(t, p):
        return cfg.radius - field(t, p)

    def const(r):
        return lambda t, p: np.full_like(t, r)

    if cfg.relief_side == "outer":
        outer = _Surface(relief_layout(cfg), relief_out, 0)
        inner = _Surface(smooth_layout(cfg), const(r_fixed_in), len(outer.vertices))
    else:
        outer = _Surface(smooth_layout(cfg), const(cfg.radius), 0)
        inner = _Surface(relief_layout(cfg), relief_in, len(outer.vertices))

    faces = [outer.faces, inner.faces[:, ::-1]]  # inner normals point inwards
    # Openings: a ring wall joins the outer and inner rims (same theta).
    # TODO(light-fitting): neck / collar / thread geometry goes here,
    # see docs/light-fitting.md.
    if cfg.top_opening_diameter > 0:
        faces.append(stitch(*inner.top_ring, *outer.top_ring))
    if cfg.bottom_opening_diameter > 0:
        faces.append(stitch(*outer.bottom_ring, *inner.bottom_ring))

    return trimesh.Trimesh(
        vertices=np.concatenate([outer.vertices, inner.vertices]),
        faces=np.concatenate(faces),
        process=False,
    )
