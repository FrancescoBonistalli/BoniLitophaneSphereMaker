"""Mesh validation and STL export."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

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


def check_mesh(mesh: trimesh.Trimesh) -> MeshReport:
    return MeshReport(
        watertight=bool(mesh.is_watertight),
        winding_consistent=bool(mesh.is_winding_consistent),
        volume_mm3=float(mesh.volume),
        faces=len(mesh.faces),
        vertices=len(mesh.vertices),
        extents_mm=tuple(float(e) for e in mesh.extents),
    )


def export_stl(mesh: trimesh.Trimesh, path: str | Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    mesh.export(path, file_type="stl")  # binary STL
    return path
