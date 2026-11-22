"""Mesh validation and STL export."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import trimesh


@dataclass
class MeshReport:
    watertight: bool
    winding_consistent: bool
    volume_mm3: float
    faces: int
    vertices: int
    extents_mm: tuple[float, float, float]

    @property
    def printable(self) -> bool:
        return self.watertight and self.winding_consistent and self.volume_mm3 > 0

    def __str__(self) -> str:
        ex = " x ".join(f"{e:.1f}" for e in self.extents_mm)
        return (
            f"faces={self.faces:,} vertices={self.vertices:,} "
            f"size={ex} mm volume={self.volume_mm3 / 1000:.1f} cm3 "
            f"watertight={self.watertight} winding_ok={self.winding_consistent}"
        )


def closed_and_consistent(faces: np.ndarray, n_vertices: int) -> bool:
    """True if every edge is shared by exactly two triangles, traversed in
    opposite directions: the mesh is closed (watertight) AND consistently
    oriented. Equivalent to trimesh's is_watertight + is_winding_consistent
    for our meshes (no duplicate vertices), but one sort instead of an edge
    graph: ~10x faster on millions of triangles.
    """
    f = faces.astype(np.int64)
    a = np.concatenate([f[:, 0], f[:, 1], f[:, 2]])
    b = np.concatenate([f[:, 1], f[:, 2], f[:, 0]])
    fwd = np.sort(a * n_vertices + b)
    if np.any(fwd[1:] == fwd[:-1]):  # same directed edge twice -> flipped face
        return False
    rev = np.sort(b * n_vertices + a)
    return bool(np.array_equal(fwd, rev))  # every edge has its opposite twin


def signed_volume(vertices: np.ndarray, faces: np.ndarray) -> float:
    """Enclosed volume (positive when normals point outwards).

    Sum of signed tetrahedra (origin, triangle). Same result as trimesh's
    `mesh.volume`, which computes full mass properties and is ~20x slower.
    """
    v0, v1, v2 = (vertices[faces[:, i]] for i in range(3))
    return float(np.einsum("ij,ij->", v0, np.cross(v1, v2)) / 6.0)


def check_mesh(mesh: trimesh.Trimesh) -> MeshReport:
    ok = closed_and_consistent(mesh.faces, len(mesh.vertices))
    return MeshReport(
        watertight=ok,
        winding_consistent=ok,
        volume_mm3=signed_volume(mesh.vertices, mesh.faces),
        faces=len(mesh.faces),
        vertices=len(mesh.vertices),
        extents_mm=tuple(float(e) for e in mesh.extents),
    )


def export_stl(mesh: trimesh.Trimesh, path: str | Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    mesh.export(path, file_type="stl")  # binary STL
    return path
