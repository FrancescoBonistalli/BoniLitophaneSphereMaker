"""Light cap: turn a litho-sphere ball into a ball for a battery LED light.

Python port of the FreeCAD prototype `cad/genera_tappo_prototipo.py` (same
geometry, same parameter meaning), built with manifold3d booleans:

- the ball is cut by a plane at the top (outer cut diameter `cut_diameter`);
- an integral cap is added: a disc with an external thread on the cut, a flat
  inner base just under the cut joining disc, wall and housing, and a housing
  hanging inside where the light sits with its LED poking out of the bottom;
- a separate thin screw lid, flush with the cut edge, holds the light in; its
  hole lets the pull cord out (the cord is also the hanger). The lid depends
  only on the parameters, not on the ball: `make_lid` / `litho-lid` makes it
  once for every ball.

Ball and cap print as one piece, upside down (cap on the bed); so does the lid
(plate on the bed). Coordinates: the ball's (centre at the origin, z up).
The ball's diameter and wall are measured on the input mesh; the cap area
(the plain wall at a pole: the photo may reach the cap area; then part
of it is cut away and a warning says so). The inner base is joined to the
wall at a radius measured on the actual wall, so relief there is fine.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, fields
from importlib.resources import files

import manifold3d as mf
import numpy as np
import trimesh

from litho_sphere.sphere.config import load_defaults, toml_comments

CAP_DEFAULTS_FILE = files(__package__) / "defaults.toml"
_D = load_defaults(CAP_DEFAULTS_FILE)


def cap_help() -> dict[str, str]:
    """Inline comment of each key in defaults.toml (CLI help text)."""
    return toml_comments(CAP_DEFAULTS_FILE)


@dataclass
class CapConfig:
    """Light cap parameters (mm). Meaning and defaults: defaults.toml (next to this file)."""

    cut_diameter: float = _D["cut_diameter"]
    led_diameter: float = _D["led_diameter"]
    led_height: float = _D["led_height"]
    flat_width: float = _D["flat_width"]
    taper_height: float = _D["taper_height"]
    body_width: float = _D["body_width"]
    body_height: float = _D["body_height"]
    neck_diameter: float = _D["neck_diameter"]
    light_thickness: float = _D["light_thickness"]
    cap_height: float = _D["cap_height"]
    light_clearance: float = _D["light_clearance"]
    housing_wall: float = _D["housing_wall"]
    housing_floor: float = _D["housing_floor"]
    led_hole_clearance: float = _D["led_hole_clearance"]
    base_thickness_cap: float = _D["base_thickness_cap"]
    thread_pitch: float = _D["thread_pitch"]
    thread_depth: float = _D["thread_depth"]
    thread_root: float = _D["thread_root"]
    thread_tip: float = _D["thread_tip"]
    thread_clearance: float = _D["thread_clearance"]
    lid_thickness: float = _D["lid_thickness"]
    lid_wall: float = _D["lid_wall"]
    axial_clearance: float = _D["axial_clearance"]
    neck_hole_diameter: float = _D["neck_hole_diameter"]
    lid_fillet: float = _D["lid_fillet"]

    def __post_init__(self) -> None:
        for f in fields(self):
            v = getattr(self, f.name)
            if v < 0 or (v == 0 and f.name != "lid_fillet"):
                raise ValueError(f"{f.name} must be > 0")
        if not self.thread_tip < self.thread_root < self.thread_pitch:
            raise ValueError("need thread_tip < thread_root < thread_pitch")
        if self.lid_fillet > self.lid_thickness:
            raise ValueError("lid_fillet must be <= lid_thickness")
        if self.flat_width > self.body_width:
            raise ValueError("flat_width must be <= body_width")
        if self.neck_diameter >= self.neck_hole_diameter:
            raise ValueError("neck_hole_diameter must be larger than neck_diameter")
        if self.neck_hole_diameter / 2 >= (self.cut_diameter / 2 - self.lid_wall
                                           - self.thread_depth - 1):
            raise ValueError("neck_hole_diameter too large for the lid")


_missing = {f.name for f in fields(CapConfig)} ^ set(_D)
if _missing:
    raise RuntimeError(f"screw_lid/defaults.toml out of sync with CapConfig: {sorted(_missing)}")

# Parameters that shape only the lid (litho-lid), and those shared by lid and
# cap (both commands need the same values or the lid won't fit).
LID_ONLY = ("lid_thickness", "neck_hole_diameter", "lid_fillet")
LID_SHARED = ("cut_diameter", "cap_height", "thread_pitch", "thread_depth",
              "thread_root", "thread_tip", "lid_wall", "axial_clearance", "neck_diameter")


@dataclass
class CapGeometry:
    """Derived heights and radii (names as in the FreeCAD prototype)."""

    radius: float  # outer ball radius (measured)
    inner_radius: float  # inner radius of the plain wall (measured)
    cut_z: float  # Taglio_z: cut plane
    top_z: float  # Tappo_top_z: top face of the threaded disc
    flat_z: float  # Piatto_z: the light's flat part around the LED
    taper_z: float  # Rastr_z: widest point of the light
    floor_z: float  # Fondo_z: underside of the housing
    led_tip_z: float  # LED_punta_z
    base_z: float  # Base_z: underside of the flat inner base
    lid_radius: float  # Coperchio_r
    lid_thread_radius: float  # Filetto_r_cop: lid skirt inner radius (thread root)
    cap_thread_root: float  # Filetto_r_fondo
    housing_ext: float  # Allog_ext
    pocket_margin: float  # Margine_tasca: wall between pocket and thread root
    neck_gap: float  # radial gap lid hole / neck
    base_radius: float = 0.0  # sphere through the wall where the base joins it (measured)

    @classmethod
    def compute(cls, cfg: CapConfig, radius: float, inner_radius: float) -> CapGeometry:
        rc = cfg.cut_diameter / 2
        if rc >= inner_radius:
            raise ValueError("cut_diameter must be smaller than the ball's inner diameter")
        cut_z = math.sqrt(radius**2 - rc**2)
        top_z = cut_z + cfg.cap_height
        flat_z = top_z - cfg.body_height
        lid_thread_radius = rc - cfg.lid_wall
        cap_thread_root = lid_thread_radius - cfg.thread_clearance - cfg.thread_depth
        g = cls(
            radius=radius,
            inner_radius=inner_radius,
            cut_z=cut_z,
            top_z=top_z,
            flat_z=flat_z,
            taper_z=flat_z + cfg.taper_height,
            floor_z=flat_z - cfg.housing_floor,
            led_tip_z=flat_z - cfg.led_height,
            base_z=cut_z - cfg.base_thickness_cap,
            lid_radius=rc,
            lid_thread_radius=lid_thread_radius,
            cap_thread_root=cap_thread_root,
            housing_ext=cfg.light_clearance + cfg.housing_wall,
            pocket_margin=cap_thread_root - math.hypot(
                cfg.body_width / 2 + cfg.light_clearance,
                cfg.light_thickness / 2 + cfg.light_clearance),
            neck_gap=(cfg.neck_hole_diameter - cfg.neck_diameter) / 2,
        )
        g.validate(cfg)
        return g

    def validate(self, cfg: CapConfig) -> None:
        if self.pocket_margin < 0.8:
            raise ValueError(
                f"only {self.pocket_margin:.2f} mm between the light pocket and the "
                "thread root: use a larger cut_diameter or a smaller light")
        if self.taper_z > self.base_z:
            raise ValueError("the light's widening part reaches the cut: body_height too small")
        if self.floor_z < -self.inner_radius + 3:
            raise ValueError("the housing reaches the bottom of the ball: ball too small")


# ---------------------------------------------------------------- primitives
_STEP_DEG = 2.0  # angular step of round parts and threads
_SEGMENTS = int(360 / _STEP_DEG)


def _ridge(u: np.ndarray, cfg: CapConfig) -> np.ndarray:
    """Thread ridge height (0..depth) at axial offset u from a ridge centre."""
    p = cfg.thread_pitch
    d = np.abs((u + p / 2) % p - p / 2)
    flank = (cfg.thread_root - cfg.thread_tip) / 2
    return np.clip((cfg.thread_root / 2 - d) / flank, 0.0, 1.0) * cfg.thread_depth


def _helical(radius_of_u, z0: float, z1: float, phase_z: float, pitch: float) -> mf.Manifold:
    """Right-hand single-start threaded solid between z0 and z1.

    Its radius at (phi, z) is radius_of_u(u) with u = z - phase_z - pitch * phi / 2pi:
    a ridge centred at u = 0 crosses phi = 0 at z = phase_z (mod pitch). Built as
    a twisted extrusion of the z0 cross-section (positive twist = counter-
    clockwise = right-hand helix).
    """
    phi = np.radians(np.arange(_SEGMENTS) * _STEP_DEG)
    r = radius_of_u((z0 - phase_z) - pitch * phi / (2 * np.pi))
    section = mf.CrossSection([np.stack([r * np.cos(phi), r * np.sin(phi)], -1)])
    h = z1 - z0
    twist = 360.0 * h / pitch
    solid = mf.Manifold.extrude(section, h, int(math.ceil(twist / _STEP_DEG)), twist)
    return solid.translate((0, 0, z0))


def _prism_xz(right: list[tuple[float, float]], width: float) -> mf.Manifold:
    """Polygon symmetric about z (right side given bottom -> top, as (x, z)),
    extruded symmetrically along y."""
    pts = right + [(-x, z) for x, z in reversed(right)]
    solid = mf.Manifold.extrude(mf.CrossSection([np.array(pts, dtype=float)]), width)
    return solid.rotate((90, 0, 0)).translate((0, width / 2, 0))  # 2D y -> z, extrusion -> y


def _cylinder(r: float, z0: float, z1: float) -> mf.Manifold:
    return mf.Manifold.cylinder(z1 - z0, r, r, _SEGMENTS).translate((0, 0, z0))


def _to_manifold(mesh: trimesh.Trimesh) -> mf.Manifold:
    m = mf.Manifold(mf.Mesh(
        vert_properties=np.ascontiguousarray(mesh.vertices, dtype=np.float32),
        tri_verts=np.ascontiguousarray(mesh.faces, dtype=np.uint32)))
    if m.status() != mf.Error.NoError:
        raise ValueError(f"the ball mesh is not a closed manifold ({m.status().name})")
    return m


def _to_trimesh(m: mf.Manifold) -> trimesh.Trimesh:
    mesh = m.to_mesh()
    return trimesh.Trimesh(np.asarray(mesh.vert_properties)[:, :3],
                           np.asarray(mesh.tri_verts), process=False)


# ---------------------------------------------------------------- parts
def inner_base(g) -> mf.Manifold:
    """Flat inner base g.base_z..cut: solid of revolution bounded by the
    sphere g.base_radius, which runs inside the wall (between its inner and
    outer surface, measured), up to 1 mm above the cut so the final trim
    makes one clean plane. g: any geometry with base_z, cut_z, base_radius."""
    z1 = g.cut_z + 1
    zs = np.linspace(g.base_z, z1, 41)
    arc = np.stack([np.sqrt(g.base_radius**2 - zs**2), zs], -1)
    prof = np.concatenate([[[0.0, g.base_z]], arc, [[0.0, z1]]])
    return mf.Manifold.revolve(mf.CrossSection([prof]), _SEGMENTS * 2)


def cap_parts(cfg: CapConfig, g: CapGeometry) -> dict[str, mf.Manifold]:
    """The pieces added to / removed from the ball, the lid and the reference light."""
    # Threaded disc; starts 0.5 mm under the cut, inside the base, so nothing is coplanar.
    disc = _helical(lambda u: g.cap_thread_root + _ridge(u, cfg),
                    g.cut_z - 0.5, g.top_z, g.cut_z, cfg.thread_pitch)

    base = inner_base(g)

    e = g.housing_ext
    housing = _prism_xz([(cfg.flat_width / 2 + e, g.floor_z),
                         (cfg.body_width / 2 + e, g.taper_z),
                         (cfg.body_width / 2 + e, g.cut_z + 1)], cfg.light_thickness + 2 * e)
    c = cfg.light_clearance
    pocket = _prism_xz([(cfg.flat_width / 2 + c, g.flat_z),
                        (cfg.body_width / 2 + c, g.taper_z),
                        (cfg.body_width / 2 + c, g.top_z + 5)], cfg.light_thickness + 2 * c)
    led_hole = _cylinder(cfg.led_diameter / 2 + cfg.led_hole_clearance,
                         g.floor_z - 1, g.flat_z + 1)

    light = (_prism_xz([(cfg.flat_width / 2, g.flat_z), (cfg.body_width / 2, g.taper_z),
                        (cfg.body_width / 2, g.top_z)], cfg.light_thickness)
             + _cylinder(cfg.neck_diameter / 2, g.top_z, g.top_z + 9)
             + _cylinder(cfg.led_diameter / 2, g.led_tip_z, g.flat_z))
    return dict(disc=disc, base=base, housing=housing, pocket=pocket,
                led_hole=led_hole, lid=_lid(cfg, g.cut_z), light=light)


def _lid(cfg: CapConfig, cut_z: float) -> mf.Manifold:
    """The screw lid, screwed on a cap cut at cut_z: revolved profile (plate +
    skirt, outer top edge filleted) minus the threaded bore; its ridges sit
    half a pitch from the cap's. Its shape does not depend on the ball."""
    top_z = cut_z + cfg.cap_height
    skirt_z = cut_z + cfg.axial_clearance
    lid_top = top_z + cfg.lid_thickness
    rh, rl, f = cfg.neck_hole_diameter / 2, cfg.cut_diameter / 2, cfg.lid_fillet
    prof = [(rh, skirt_z), (rl, skirt_z), (rl, lid_top - f)]
    a = np.radians(np.linspace(0, 90, 16))
    prof += [(rl - f + f * np.cos(t), lid_top - f + f * np.sin(t)) for t in a[1:]] if f > 0 else []
    prof += [(rh, lid_top)]
    solid = mf.Manifold.revolve(mf.CrossSection([np.array(prof, dtype=float)]), _SEGMENTS)
    bore = _helical(lambda u: rl - cfg.lid_wall - _ridge(u, cfg),
                    skirt_z - 1, top_z, cut_z - cfg.thread_pitch / 2, cfg.thread_pitch)
    return solid - bore


_TOL = 0.02  # mm: vertices this close to a nominal radius are plain wall


def _wall_vertices(mesh: trimesh.Trimesh, z_lo: float, z_hi: float
                   ) -> tuple[np.ndarray, np.ndarray]:
    """Vertex indices of the outer and the inner surface, for the faces whose
    z extent overlaps z_lo..z_hi. A face is on the outer surface when its
    normal points away from the centre."""
    v, f = mesh.vertices, mesh.faces
    z = v[f, 2]
    sel = f[(z.min(axis=1) <= z_hi) & (z.max(axis=1) >= z_lo)]
    a, b, c = v[sel[:, 0]], v[sel[:, 1]], v[sel[:, 2]]
    out = np.einsum("ij,ij->i", np.cross(b - a, c - a), a + b + c) > 0
    return np.unique(sel[out]), np.unique(sel[~out])


def measure_ball(mesh: trimesh.Trimesh) -> tuple[float, float, str | None]:
    """Outer and inner radius of the plain wall, plus a warning if guessed.

    Measured at a pole where there is no photo (both surfaces at one radius
    each): the top, else the bottom. With the photo on both poles only the
    smooth surface is exact; the other one is taken base_thickness away
    (litho-sphere default).
    """
    v = mesh.vertices
    r = np.linalg.norm(v, axis=1)
    top, bot = v[:, 2].max(), v[:, 2].min()
    for lo, hi in ((0.8 * top, top), (bot, 0.8 * bot)):
        vo, vi = _wall_vertices(mesh, lo, hi)
        if vo.size and vi.size and np.ptp(r[vo]) < _TOL and np.ptp(r[vi]) < _TOL:
            return float(r[vo].mean()), float(r[vi].mean()), None
    base = load_defaults()["base_thickness"]
    vo, vi = _wall_vertices(mesh, 0.8 * top, top)
    note = (f"photo on both poles: wall measured on the smooth side, the other "
            f"assumed {base:g} mm away (litho-sphere default base thickness)")
    if vo.size and np.ptp(r[vo]) < _TOL:
        return float(r[vo].mean()), float(r[vo].mean()) - base, note
    if vi.size and np.ptp(r[vi]) < _TOL:
        return float(r[vi].mean()) + base, float(r[vi].mean()), note
    raise ValueError("no smooth wall found: is this a ball made by litho-sphere?")


def join_wall(mesh: trimesh.Trimesh, g) -> list[str]:
    """Check the ball is closed above the cut, measure where the inner base
    joins the wall (sets g.base_radius) and warn if the photo reaches the cap
    area. g: any geometry with radius, inner_radius, cut_z, base_z."""
    v = mesh.vertices
    r = np.linalg.norm(v, axis=1)
    # A litho-sphere ball is closed: an apex vertex on the axis for the outer
    # and for the inner surface, above the cut.
    on_axis = np.hypot(v[:, 0], v[:, 1]) < 1e-6
    if np.count_nonzero(on_axis & (v[:, 2] > g.cut_z)) < 2:
        raise ValueError("the ball is open or already cut above the cut plane "
                         "(is it a _cap.stl?): use a ball made by litho-sphere")
    vo, vi = _wall_vertices(mesh, g.base_z - 0.5, g.cut_z)
    r_in, r_out = r[vi].max(), r[vo].min()
    if r_out - r_in < 0.2:
        raise ValueError(f"the wall near the cut is only {r_out - r_in:.2f} mm thick")
    g.base_radius = float((r_in + r_out) / 2)

    up = v[:, 2] > g.base_z
    relief = up.copy()
    relief[up] = ~((np.abs(r[up] - g.radius) < _TOL) | (np.abs(r[up] - g.inner_radius) < _TOL))
    if not relief.any():
        return []
    lat = lambda z: math.degrees(math.asin(min(1.0, z / g.radius)))  # noqa: E731
    z_photo = v[relief, 2].max()
    msg = f"the photo reaches {lat(z_photo):.0f} deg latitude: "
    if z_photo > g.cut_z:
        msg += f"above {lat(g.cut_z):.0f} deg it is cut away, "
    msg += (f"from {lat(g.base_z):.0f} deg up it is covered inside by the cap base "
            "(no light through it); a lower --lat-max for the ball avoids this")
    return [msg]


def _join_and_check(mesh: trimesh.Trimesh, cfg: CapConfig, g: CapGeometry) -> list[str]:
    """join_wall, then check the housing clears the inner wall below the base."""
    warnings = join_wall(mesh, g)
    v = mesh.vertices
    hd = math.hypot(cfg.body_width / 2 + g.housing_ext, cfg.light_thickness / 2 + g.housing_ext)
    _, vi = _wall_vertices(mesh, g.floor_z, g.base_z)
    vi = vi[(v[vi, 2] >= g.floor_z) & (v[vi, 2] <= g.base_z)]
    if vi.size and np.hypot(v[vi, 0], v[vi, 1]).min() < hd + 0.5:
        raise ValueError("the housing touches the inner wall: ball too small for the light")
    return warnings


@dataclass
class CapResult:
    ball: trimesh.Trimesh
    lid: trimesh.Trimesh
    geometry: CapGeometry
    interference_mm3: dict[str, float]
    warnings: list[str]
    summary: list[str] = field(default_factory=list)  # report lines (litho-cap prints them)


def add_light_cap(ball: trimesh.Trimesh, cfg: CapConfig | None = None) -> CapResult:
    """Cut the ball, add the integral threaded cap + housing, make the lid."""
    cfg = cfg or CapConfig()
    radius, inner, note = measure_ball(ball)
    g = CapGeometry.compute(cfg, radius, inner)
    warnings = ([note] if note else []) + _join_and_check(ball, cfg, g)
    p = cap_parts(cfg, g)

    added = p["base"] + p["housing"]
    body = (_to_manifold(ball) + added).trim_by_plane((0, 0, -1), -g.cut_z)  # keep z <= cut
    voids = p["pocket"] + p["led_hole"]
    body = body + p["disc"] - voids

    cap_only = cap_body(p, g)
    interference = {
        "lid/cap": (p["lid"] ^ p["disc"]).volume(),
        "lid/light": (p["lid"] ^ p["light"]).volume(),
        "light/cap": (p["light"] ^ cap_only).volume(),
    }
    summary = [
        f"ball diameter {2 * g.radius:.2f} mm, wall {g.radius - g.inner_radius:.2f} mm",
        (f"cut at z {g.cut_z:.2f} (diameter {cfg.cut_diameter:g}), cap top {g.top_z:.2f}, "
         f"LED tip {g.led_tip_z:.2f} mm above the centre"),
        (f"thread {2 * (g.cap_thread_root + cfg.thread_depth):.2f} mm, pocket margin "
         f"{g.pocket_margin:.2f}, neck gap {g.neck_gap:.2f} mm"),
    ]
    return CapResult(_to_trimesh(body), _to_trimesh(p["lid"]), g, interference, warnings,
                     summary)


def cap_body(p: dict[str, mf.Manifold], g: CapGeometry) -> mf.Manifold:
    """What the cap adds to the ball, alone: threaded disc + inner base +
    housing, minus the pocket and LED hole (no ball wall)."""
    added = (p["base"] + p["housing"]).trim_by_plane((0, 0, -1), -g.cut_z)
    return added + p["disc"] - (p["pocket"] + p["led_hole"])


def make_housing(cfg: CapConfig | None, radius: float,
                 inner_radius: float) -> tuple[trimesh.Trimesh, float]:
    """The light housing alone, as litho-cap adds it to a ball with these
    outer / inner radii (plain wall), without the ball's wall: threaded disc,
    inner base (out to the middle of the wall), housing. Upside down like
    the ball (disc top on the bed), for test prints of the light and lid.
    Also its interference with the light in mm3 (0 expected)."""
    cfg = cfg or CapConfig()
    g = CapGeometry.compute(cfg, radius, inner_radius)
    g.base_radius = (radius + inner_radius) / 2
    p = cap_parts(cfg, g)
    body = cap_body(p, g)
    return flip_for_printing(_to_trimesh(body)), (p["light"] ^ body).volume()


def make_lid(cfg: CapConfig | None = None) -> tuple[trimesh.Trimesh, float]:
    """The lid alone, plate on the bed (print orientation), and its
    interference with the light's neck in mm3 (0 expected). The same lid fits
    every ball made with the same cap parameters (LID_SHARED)."""
    cfg = cfg or CapConfig()
    lid = _lid(cfg, 0.0)
    neck = _cylinder(cfg.neck_diameter / 2, cfg.cap_height, cfg.cap_height + 9)
    return flip_for_printing(_to_trimesh(lid)), (lid ^ neck).volume()


def flip_for_printing(mesh: trimesh.Trimesh) -> trimesh.Trimesh:
    """Upside down (180 deg about y, so the ball's front, -y, stays in front),
    resting on z = 0."""
    v = mesh.vertices * np.array([-1.0, 1.0, -1.0])
    v[:, 2] -= v[:, 2].min()
    return trimesh.Trimesh(v, mesh.faces, process=False)
