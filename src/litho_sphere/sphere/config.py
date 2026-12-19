"""All user-tunable parameters.

Default VALUES live in `defaults.toml` (next to this file) — read that file
for a quick overview. This module defines the parameters, their meaning
(docstrings) and validation.

Units: millimetres for lengths, degrees for angles.
"""

from __future__ import annotations

import re
import tomllib
from collections.abc import Sequence
from dataclasses import dataclass, fields, replace
from importlib.resources import files
from typing import Any, Literal

DEFAULTS_FILE = files(__package__) / "defaults.toml"


def load_defaults(source=DEFAULTS_FILE) -> dict[str, Any]:
    """A defaults toml (default: defaults.toml), flattened (sections are only
    for readability)."""
    data = tomllib.loads(source.read_text(encoding="utf-8"))
    flat: dict[str, Any] = {}
    for section in data.values():
        for key, value in section.items():
            if key in flat:
                raise ValueError(f"defaults.toml: duplicate key {key!r}")
            flat[key] = value
    return flat


def toml_comments(source=DEFAULTS_FILE) -> dict[str, str]:
    """Inline comment of each key in a defaults toml (help text for the CLI
    and the GUI); `[site: ...]` notes are dropped."""
    out = {}
    for line in source.read_text(encoding="utf-8").splitlines():
        m = re.match(r"\s*(\w+)\s*=\s*[^#]+#\s*(.+)", line)
        if m:
            out[m.group(1)] = re.sub(r"\s*\[site:.*", "", m.group(2)).strip()
    return out


_D = load_defaults()


@dataclass
class SphereConfig:
    # --- Ball geometry -------------------------------------------------------
    diameter: float = _D["diameter"]
    """Outer diameter of the plain ball (the base wall, outside the photo)."""

    base_thickness: float = _D["base_thickness"]
    """Wall of the plain ball. The photo relief starts from this level:
    light pixels go thinner (down to min_thickness), dark pixels thicker
    (up to max_thickness)."""

    min_thickness: float = _D["min_thickness"]
    """Wall thickness for pure white pixels (most light passes)."""

    max_thickness: float = _D["max_thickness"]
    """Wall thickness for pure black pixels (least light passes)."""

    relief_side: Literal["outer", "inner"] = _D["relief_side"]
    """Which surface carries the relief; the other one is a smooth sphere.
    'outer': relief on the outside — light areas are carved below the base
    surface, dark areas stand out by up to max - base thickness.
    'inner': smooth outside of exactly `diameter`, relief inside."""

    top_edge_angle: float = _D["top_edge_angle"]
    """Outer relief only: dark relief at the photo's top edge (cap side) rises
    from the plain wall as a ramp instead of a step. Printed upside down, a
    step there would point down into the air (its tip lower than its root) and
    print as loose strands. The ramp surface makes at least this angle above
    horizontal in the print orientation: 0 = horizontal ledge (shortest
    ramp), 30 = as steep as the plain ball at the cap cut (60 deg latitude),
    higher = longer, gentler ramp (the photo's top dark areas fade over a few
    mm). See `mapping.top_edge_slope`."""

    # --- Image placement on the sphere ---------------------------------------
    lat_min: float = _D["lat_min"]
    """Lower latitude edge of the image (deg, -90 = bottom pole)."""

    lat_max: float = _D["lat_max"]
    """Upper latitude edge of the image (deg, +90 = top pole)."""

    faces: int = _D["faces"]
    """How many copies of the photo go around the ball. The ball is split into
    `faces` equal sectors (2 -> front and back, 180 deg each) and the photo is
    centred in each one. Every copy reads correctly from outside."""

    lon_span: float = _D["lon_span"]
    """Horizontal angular extent of the photo on EACH face (deg), at most
    360 / faces. For no crop: lon_span = (lat_max - lat_min) * width / height."""

    lon_center: float = _D["lon_center"]
    """Longitude where the centre of the first copy sits (deg)."""

    fit: Literal["crop", "stretch", "contain"] = _D["fit"]
    """How the photo fills the area lon_span x (lat_max - lat_min):
    'crop': fill it, centre-cropping the photo to the area's aspect.
    'stretch': fill it with the whole photo, distorting it.
    'contain': whole photo, undistorted, as large as fits; the area shrinks
    (narrower lon_span, or a lower band centred in lat_min..lat_max) and the
    rest stays at base thickness (white)."""

    zoom: float = _D["zoom"]
    """Zoom into the photo before placing it: keep the central 1/zoom of its
    width and height (1.5 -> central 67%). The aspect ratio is unchanged, so
    the photo keeps its size on the ball; it's a quick way to trim borders.
    1 = no zoom."""

    pan_x: float = _D["pan_x"]
    """Horizontal position of the kept part of the photo when zoom or crop
    cut some of it away, in percent of that margin: 0 = centred, +100 = photo
    moved fully right on the ball (its left edge is kept), -100 = fully left.
    No effect when nothing is cut horizontally."""

    pan_y: float = _D["pan_y"]
    """Like pan_x, vertically: +100 = photo moved fully up (its bottom edge is
    kept), -100 = fully down."""

    edge_fade: float = _D["edge_fade"]
    """White vignette (mm, 0 = off): over this width inside the photo's four
    edges the wall fades to min_thickness (white; a grey with
    edge_fade_tone), so the photo has no hard cut. Sides that meet the next copy of the photo (it fills its face) are
    left alone. See `ThicknessField.sample`."""

    edge_fade_tone: float = _D["edge_fade_tone"]
    """How dark the vignette's edge is (percent, 0..100): 0 = pure white
    (min_thickness), 100 = black (max_thickness), linear in between like a
    grey pixel. With the default thicknesses ~48 % is the plain wall
    (base_thickness): no groove along the edge."""

    # --- Image tone ----------------------------------------------------------
    gamma: float = _D["gamma"]
    """Gamma applied to brightness before mapping to thickness."""

    contrast: float = _D["contrast"]
    """Contrast multiplier around mid-grey."""

    shadows: float = _D["shadows"]
    """Change only the dark areas (percent, -100..100, 0 = off). > 0 lightens
    them, so that e.g. the eyes don't come out as black spots in an otherwise
    even photo (black -> 0.4 * shadows %); < 0 darkens them (black stays
    black). Only tones darker than |shadows| % change. Applied last, so > 0
    limits how dark the ball gets also after contrast, gamma and invert. See
    `image.adjust_shadows`."""

    invert: bool = _D["invert"]
    """Invert brightness (negative lithophane)."""

    # --- Decoration between the photos ---------------------------------------
    # Used only when a decoration picture is given (litho-sphere --decoration,
    # mapping.DecoratedField): it goes in the room left between neighbouring
    # photos (lon_span < sector), its background filling that room.
    deco_size: float = _D["deco_size"]
    """Size of the decoration's drawing (the pixels that differ from its
    background), in percent of the largest circle that fits in the room
    between the photos as seen on the ball (`image.decoration_canvas`)."""

    deco_gamma: float = _D["deco_gamma"]
    """Like gamma, for the decoration only."""

    deco_contrast: float = _D["deco_contrast"]
    """Like contrast, for the decoration only (its background included)."""

    deco_shadows: float = _D["deco_shadows"]
    """Like shadows, for the decoration only."""

    deco_edge_fade: float = _D["deco_edge_fade"]
    """Like edge_fade, for the decoration: white vignette inside the four
    edges of the room between the photos (mm, 0 = off)."""

    deco_edge_fade_tone: float = _D["deco_edge_fade_tone"]
    """Like edge_fade_tone, for the decoration's vignette."""

    deco_invert: bool = _D["deco_invert"]
    """Like invert, for the decoration only. On by default: the standard
    pictures are white on black, and dark (raised) on light reads best."""

    deco_blend: bool = _D["deco_blend"]
    """Blend the photos into the decoration: the room's background becomes a
    smooth surface that starts from each neighbouring photo's edge and turns
    into the decoration's background further in, the drawing on top
    (`mapping.blend_room`). The decoration's vignette (deco_edge_fade) and the
    photos' own vignette on the sides facing a room are left out."""

    # No openings: the ball is closed at both poles. The light cap (cut +
    # threaded cap + housing) is added afterwards by `litho-cap` (light_cap.py).

    # --- Mesh ----------------------------------------------------------------
    resolution: float = _D["resolution"]
    """Vertex spacing where the relief is (mm); details down to ~4x this are
    reproduced at full contrast. Cost scales with 1/resolution^2 (80 mm
    ball: 0.1 -> ~3.6M triangles, ~180 MB STL; 0.2 -> ~0.9M, ~46 MB)."""

    smooth_resolution: float | None = _D["smooth_resolution"]
    """Target edge length where there is no relief (the smooth wall and the
    area outside the image). None or 0 -> 4 x resolution. Coarser keeps the STL
    small; at 1.2 mm the deviation from a perfect sphere is ~0.005 mm."""

    def __post_init__(self) -> None:
        if not self.smooth_resolution:  # None or 0 = auto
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
        if self.zoom < 1.0:
            raise ValueError("zoom must be >= 1 (1 = no zoom, 1.5 = 150%)")
        if not (-100.0 <= self.pan_x <= 100.0 and -100.0 <= self.pan_y <= 100.0):
            raise ValueError("pan_x and pan_y must be in [-100, 100]")
        if not 0.0 <= self.edge_fade <= 50.0:
            raise ValueError("edge_fade must be in [0, 50] mm")
        if not 0.0 <= self.edge_fade_tone <= 100.0:
            raise ValueError("edge_fade_tone must be in [0, 100]")
        if not 0.0 <= self.top_edge_angle <= 80.0:
            raise ValueError("top_edge_angle must be in [0, 80]")
        if self.gamma <= 0 or self.contrast <= 0:
            raise ValueError("gamma and contrast must be > 0")
        if not -100.0 <= self.shadows <= 100.0:
            raise ValueError("shadows must be in [-100, 100]")
        if not 0.0 < self.deco_size <= 100.0:
            raise ValueError("deco_size must be in (0, 100]")
        if self.deco_gamma <= 0 or self.deco_contrast <= 0:
            raise ValueError("deco_gamma and deco_contrast must be > 0")
        if not 0.0 <= self.deco_edge_fade <= 50.0:
            raise ValueError("deco_edge_fade must be in [0, 50] mm")
        if not 0.0 <= self.deco_edge_fade_tone <= 100.0:
            raise ValueError("deco_edge_fade_tone must be in [0, 100]")
        if not -100.0 <= self.deco_shadows <= 100.0:
            raise ValueError("deco_shadows must be in [-100, 100]")

    def deco_tone(self) -> SphereConfig:
        """This config with the decoration's tone in place of the photo's
        (for image.adjust_tone)."""
        return replace(self, gamma=self.deco_gamma, contrast=self.deco_contrast,
                       shadows=self.deco_shadows, invert=self.deco_invert)


# defaults.toml and SphereConfig must list exactly the same parameters.
_missing = {f.name for f in fields(SphereConfig)} ^ set(_D)
if _missing:
    raise RuntimeError(f"defaults.toml out of sync with SphereConfig: {sorted(_missing)}")


# Several photos around the ball (`photo_configs`): these settings can differ
# from photo to photo; all the others (ball, mesh, lon_center) are shared.
PHOTO_KEYS = ("lat_min", "lat_max", "lon_span", "fit", "zoom", "pan_x", "pan_y",
              "edge_fade", "edge_fade_tone", "gamma", "contrast", "shadows", "invert")


def photo_configs(cfg: SphereConfig, per_photo: Sequence[dict[str, Any]]) -> list[SphereConfig]:
    """One config per photo when different photos go around the ball.

    The 360 deg are split into len(per_photo) equal sectors (>= 2), photo i
    centred at lon_center + i * 360 / n (so left to right seen from outside,
    like the copies of a single photo). per_photo[i] holds that photo's own
    values of PHOTO_KEYS; a missing key takes cfg's value (lon_span capped at
    the sector). `faces` is ignored: it becomes the number of photos.
    """
    n = len(per_photo)
    if n < 2:
        raise ValueError("several photos: need at least 2")
    sector = 360.0 / n
    out = []
    for i, own in enumerate(per_photo):
        bad = sorted(set(own) - set(PHOTO_KEYS))
        if bad:
            raise ValueError(f"photo {i + 1}: not a per-photo setting: {', '.join(bad)}")
        values = {"lon_span": min(cfg.lon_span, sector), **own}
        try:
            out.append(replace(cfg, **values, faces=n, lon_center=cfg.lon_center + i * sector))
        except ValueError as e:
            raise ValueError(f"photo {i + 1}: {e}") from None
    return out
