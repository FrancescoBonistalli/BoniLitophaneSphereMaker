"""All user-tunable parameters, in one place.

Units: millimetres for lengths, degrees for angles.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal


@dataclass
class SphereConfig:
    # --- Ball geometry -------------------------------------------------------
    diameter: float = 80.0
    """Outer diameter of the ball (mm)."""

    min_thickness: float = 0.8
    """Wall thickness for pure white pixels (most light passes)."""

    max_thickness: float = 3.0
    """Wall thickness for pure black pixels (least light passes)."""

    base_thickness: float | None = None
    """Wall thickness outside the image area. None -> min_thickness."""

    relief_side: Literal["outer", "inner"] = "outer"
    """Which surface carries the relief. 'outer': smooth inside, outer diameter
    equals `diameter` at max thickness. 'inner': smooth outside of exactly
    `diameter`, relief carved on the inside."""

    # --- Image placement on the sphere ---------------------------------------
    lat_min: float = -45.0
    """Lower latitude edge of the image (deg, -90 = bottom pole)."""

    lat_max: float = 45.0
    """Upper latitude edge of the image (deg, +90 = top pole)."""

    faces: int = 2
    """How many copies of the photo go around the ball. The ball is split into
    `faces` equal sectors (2 -> front and back, 180 deg each) and the photo is
    centred in each one. Every copy reads correctly from outside."""

    lon_span: float = 180.0
    """Horizontal angular extent of the photo on EACH face (deg), at most
    360 / faces. For no crop: lon_span = (lat_max - lat_min) * width / height."""

    lon_center: float = 0.0
    """Longitude where the centre of the first copy sits (deg)."""

    fit: Literal["crop", "stretch", "contain"] = "crop"
    """How the photo fills the area lon_span x (lat_max - lat_min):
    'crop': fill it, centre-cropping the photo to the area's aspect.
    'stretch': fill it with the whole photo, distorting it.
    'contain': whole photo, undistorted, as large as fits; the area shrinks
    (narrower lon_span, or a lower band centred in lat_min..lat_max) and the
    rest stays at base thickness (white)."""

    # --- Image tone ----------------------------------------------------------
    gamma: float = 1.0
    """Gamma applied to brightness before mapping to thickness."""

    contrast: float = 1.0
    """Contrast multiplier around mid-grey."""

    invert: bool = False
    """Invert brightness (negative lithophane)."""

    # --- Openings (light fitting) --------------------------------------------
    # TODO: final values depend on the LED/light fitting chosen; see
    # docs/light-fitting.md. For now these are plain circular holes.
    top_opening_diameter: float = 0.0
    """Diameter of the hole at the top pole (mm). 0 = closed."""

    bottom_opening_diameter: float = 0.0
    """Diameter of the hole at the bottom pole (mm). 0 = closed."""

    # --- Mesh ----------------------------------------------------------------
    resolution: float = 0.3
    """Target edge length on the outer surface (mm). Smaller = finer detail,
    bigger STL. ~nozzle diameter / 1.5 is a good starting point."""

    smooth_resolution: float | None = None
    """Target edge length where there is no relief (the smooth wall and the
    area outside the image). None -> 4 x resolution. Coarser keeps the STL
    small; at 1.2 mm the deviation from a perfect sphere is ~0.005 mm."""

    def __post_init__(self) -> None:
        if self.base_thickness is None:
            self.base_thickness = self.min_thickness
        if self.smooth_resolution is None:
            self.smooth_resolution = 4 * self.resolution
        self.validate()

    @property
    def radius(self) -> float:
        return self.diameter / 2.0

    @property
    def sector(self) -> float:
        """Angular width of one face (deg)."""
        return 360.0 / self.faces

    def validate(self) -> None:
        if self.diameter <= 0:
            raise ValueError("diameter must be > 0")
        if not 0 < self.min_thickness <= self.max_thickness:
            raise ValueError("need 0 < min_thickness <= max_thickness")
        if self.max_thickness >= self.radius:
            raise ValueError("max_thickness must be smaller than the radius")
        assert self.base_thickness is not None
        if not self.min_thickness <= self.base_thickness <= self.max_thickness:
            raise ValueError("base_thickness must lie in [min_thickness, max_thickness]")
        if not -90.0 <= self.lat_min < self.lat_max <= 90.0:
            raise ValueError("need -90 <= lat_min < lat_max <= 90")
        if not isinstance(self.faces, int) or self.faces < 1:
            raise ValueError("faces must be an integer >= 1")
        if not 0 < self.lon_span <= self.sector:
            raise ValueError(
                f"lon_span must be in (0, {self.sector:g}] with {self.faces} face(s)"
            )
        if self.resolution <= 0:
            raise ValueError("resolution must be > 0")
        if self.smooth_resolution < self.resolution:
            raise ValueError("smooth_resolution must be >= resolution")
        for name in ("top_opening_diameter", "bottom_opening_diameter"):
            d = getattr(self, name)
            if not 0 <= d < self.diameter - 2 * self.max_thickness:
                raise ValueError(f"{name} must be in [0, inner diameter)")
        if self.gamma <= 0 or self.contrast <= 0:
            raise ValueError("gamma and contrast must be > 0")
