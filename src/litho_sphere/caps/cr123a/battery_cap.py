"""Battery cap: a litho-sphere ball for a CR123A battery + 5 mm LED light.

The light is Batte's (his notes and code, kept to his measurements):

- the battery stands in a tube hanging inside the ball, + down: its + nub
  rests on the LED's + leg (cut short); the battery's shoulder rests on a
  45 deg cone at the bottom of the bore;
- the LED sits in a seat at the bottom of the tube, off the axis by
  `led_offset` so that its + leg is on the axis; its body pokes out of the
  tube floor; its - leg is bent into a slot and soldered, in a pocket at the
  bore wall, to a thin strip running up the battery's side and folded over
  the battery's - top;
- the screw lid has a smooth dome under its ceiling: screwed tight (ceiling
  on the disc top) the dome presses the strip on the battery (light on);
  loosened, it lets go (off). The light has no cord: the lid's head is
  solid, with Batte's hook on top to hang the ball.

Batte's ball has a narrow neck (24.65 mm lid) sticking out; here the outside
is the screw-lid model's (light_cap.py): the ball is cut flat at
`cut_diameter`, an integral threaded disc on the cut, same thread, a lid as
wide as the cut. Everything that touches the light is placed from the disc
top (where the lid bears), exactly as Batte places it from his neck top, so
the contact works the same.

Built like light_cap: (ball + inner base + tube) trimmed at the cut, +
threaded disc, - (bore, cone, LED seat/hole, slot, pocket). Ball + cap print
as one piece upside down (cap on the bed; Batte: supports only inside the
battery tube); the lid prints upright like Batte's (skirt rim on the bed,
hook up), with support only inside the skirt, under the ceiling and dome.
Coordinates: the ball's (centre at the origin, z up).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, fields
from importlib.resources import files

import manifold3d as mf
import numpy as np
import trimesh

from litho_sphere.caps.cr123a import decoration
from litho_sphere.caps.screw_lid.light_cap import (
    _SEGMENTS,
    _helical,
    _ridge,
    _to_manifold,
    _to_trimesh,
    _wall_vertices,
    flip_for_printing,
    inner_base,
    join_wall,
    measure_ball,
)
from litho_sphere.sphere.config import load_defaults

DEFAULTS_FILE = files(__package__) / "defaults.toml"
_D = load_defaults(DEFAULTS_FILE)

# Fixed details of Batte's design (not parameters).
COUNTERSINK = 0.7  # 45 deg countersink under the LED hole
POCKET_DEEPER = 0.5  # solder pocket bottom below the LED flange top
POCKET_INTO_WALL = 0.2  # solder pocket reaches this far into the tube wall
NUB_DIAMETER = 5.0  # battery + nub (drawing and interference check only)
HOOK_BASE = 1.2  # height of the round base the hook's legs stand on (Batte's button)
HOOK_BASE_MARGIN = 0.5  # base radius beyond the legs' outer side
FILLET_SINK = 0.03  # hook fillet starts this far under the base (revolve facets)
BED_CHAMFER = 0.4  # 45 deg chamfer on the skirt rim, on the bed (elephant foot)
TURNS_MIN, TURNS_MAX = 2.0, 4.0  # thread_turns range (the lid comes off after ~turns - 0.3)
_ROUND = 192  # segments of the round parts of the tube and lid


@dataclass
class BatteryCapConfig:
    """Battery cap parameters (mm). Meaning and defaults: defaults.toml (next to this file)."""

    cut_diameter: float = _D["cut_diameter"]
    battery_diameter: float = _D["battery_diameter"]
    battery_length: float = _D["battery_length"]
    nub_height: float = _D["nub_height"]
    led_diameter: float = _D["led_diameter"]
    led_flange_diameter: float = _D["led_flange_diameter"]
    led_flange_height: float = _D["led_flange_height"]
    led_length: float = _D["led_length"]
    battery_top_gap: float = _D["battery_top_gap"]
    battery_clearance: float = _D["battery_clearance"]
    strip_thickness: float = _D["strip_thickness"]
    tube_wall: float = _D["tube_wall"]
    mouth_chamfer: float = _D["mouth_chamfer"]
    cone_flat_diameter: float = _D["cone_flat_diameter"]
    led_drop: float = _D["led_drop"]
    led_clearance: float = _D["led_clearance"]
    led_floor: float = _D["led_floor"]
    led_offset: float = _D["led_offset"]
    leg_slot_width: float = _D["leg_slot_width"]
    solder_pocket_width: float = _D["solder_pocket_width"]
    base_thickness_cap: float = _D["base_thickness_cap"]
    thread_turns: float = _D["thread_turns"]
    thread_pitch: float = _D["thread_pitch"]
    thread_depth: float = _D["thread_depth"]
    thread_root: float = _D["thread_root"]
    thread_tip: float = _D["thread_tip"]
    thread_clearance: float = _D["thread_clearance"]
    lid_wall: float = _D["lid_wall"]
    axial_clearance: float = _D["axial_clearance"]
    lid_head: float = _D["lid_head"]
    dome_diameter: float = _D["dome_diameter"]
    dome_height: float = _D["dome_height"]
    hook_rod_diameter: float = _D["hook_rod_diameter"]
    hook_width: float = _D["hook_width"]
    hook_height: float = _D["hook_height"]
    hook_fillet: float = _D["hook_fillet"]
    lid_fillet: float = _D["lid_fillet"]
    lid_pattern: str = _D["lid_pattern"]

    def __post_init__(self) -> None:
        if self.lid_pattern not in decoration.PATTERNS:
            raise ValueError(f"lid_pattern must be one of: {', '.join(decoration.PATTERNS)}")
        for f in fields(self):
            v = getattr(self, f.name)
            if isinstance(v, str):
                continue
            if v < 0 or (v == 0 and f.name not in ("lid_fillet", "hook_fillet", "led_offset",
                                                     "strip_thickness", "mouth_chamfer")):
                raise ValueError(f"{f.name} must be > 0")
        if not TURNS_MIN <= self.thread_turns <= TURNS_MAX:
            raise ValueError(f"thread_turns must be between {TURNS_MIN:g} and {TURNS_MAX:g}")
        if not self.thread_tip < self.thread_root < self.thread_pitch:
            raise ValueError("need thread_tip < thread_root < thread_pitch")
        if self.lid_fillet > self.lid_head:
            raise ValueError("lid_fillet must be <= lid_head")
        if self.led_diameter >= self.led_flange_diameter:
            raise ValueError("led_flange_diameter must be larger than led_diameter")
        bore = self.bore_radius
        if self.cone_flat_diameter / 2 >= bore:
            raise ValueError("cone_flat_diameter must be smaller than the battery bore")
        seat = self.led_flange_diameter / 2 + self.led_clearance
        if self.led_offset + seat > self.cone_flat_diameter / 2 + 1e-9:
            raise ValueError("the LED seat must fit in the cone's flat bottom "
                             "(cone_flat_diameter, led_offset)")
        if self.solder_pocket_width / 2 >= seat:
            raise ValueError("solder_pocket_width must be smaller than the LED seat")
        if self.leg_slot_width >= self.solder_pocket_width:
            raise ValueError("leg_slot_width must be smaller than solder_pocket_width")
        if self.dome_height >= self.battery_top_gap:
            raise ValueError("dome_height must be smaller than battery_top_gap "
                             "(room for the strip between the dome and the battery)")
        if self.dome_diameter / 2 >= bore:
            raise ValueError("dome_diameter must be smaller than the battery bore")
        if self.battery_top_gap - self.mouth_chamfer < 0:
            raise ValueError("mouth_chamfer must be <= battery_top_gap")
        if self.hook_height - self.hook_rod_diameter - HOOK_BASE < 2.0:
            raise ValueError("hook_height too small: the hook's opening must stand >= 2 mm "
                             "above its base")
        legs = self.hook_height - self.hook_width / 2 - self.hook_rod_diameter
        if self.hook_fillet > 0 and HOOK_BASE + self.hook_fillet + 0.3 > legs:
            raise ValueError("hook_fillet too large: it must end below the hook's half "
                             "circle")
        if (self.hook_width / 2 + self.hook_rod_diameter
                + max(HOOK_BASE_MARGIN, self.hook_fillet) + self.lid_fillet
                > self.cut_diameter / 2):
            raise ValueError("hook_width too large for the lid")

    @property
    def cap_height(self) -> float:
        """Threaded disc above the cut: thread_turns turns of the thread."""
        return self.thread_turns * self.thread_pitch

    @property
    def lid_height(self) -> float:
        """Lid outside height without the hook: skirt (rim to disc top) + head."""
        return self.cap_height - self.axial_clearance + self.lid_head

    @property
    def wall_height(self) -> float:
        """Lid's straight outer wall, rim to fillet (the decoration's height)."""
        return self.lid_height - self.lid_fillet

    @property
    def bore_radius(self) -> float:
        """Battery bore: battery + clearance per side + strip."""
        return (self.battery_diameter + 2 * self.battery_clearance + self.strip_thickness) / 2


_missing = {f.name for f in fields(BatteryCapConfig)} ^ set(_D)
if _missing:
    raise RuntimeError(f"cr123a/defaults.toml out of sync: {sorted(_missing)}")

# Parameters that shape only the lid (litho-lid), and those shared by lid and cap.
LID_ONLY = ("lid_head", "dome_diameter", "dome_height", "hook_rod_diameter", "hook_width",
            "hook_height", "hook_fillet", "lid_fillet", "lid_pattern")
LID_SHARED = ("cut_diameter", "thread_turns", "thread_pitch", "thread_depth", "thread_root",
              "thread_tip", "thread_clearance", "lid_wall", "axial_clearance",
              "battery_top_gap", "battery_diameter", "battery_clearance", "strip_thickness")


@dataclass
class BatteryGeometry:
    """Derived heights (z above the ball centre) and radii. Names after
    Batte's l2_quote(): top, battery top, shoulder, cone, flat, flange, seat,
    tube floor."""

    radius: float  # outer ball radius (measured)
    inner_radius: float  # inner radius of the plain wall (measured)
    cut_z: float
    top_z: float  # disc top: the lid's ceiling bears here
    base_z: float  # underside of the flat inner base
    battery_top_z: float  # battery - end
    shoulder_z: float  # battery shoulder (the + nub is below it), on the cone
    cone_z: float  # top of the 45 deg cone
    flat_z: float  # flat bottom of the cone
    flange_top_z: float  # LED flange top (the - leg is bent here)
    seat_z: float  # LED flange rests here
    floor_z: float  # underside of the tube
    led_tip_z: float
    bore_radius: float
    tube_radius: float
    lid_radius: float
    lid_thread_radius: float  # lid skirt inner radius (thread root)
    cap_thread_root: float
    strip_gap: float  # lid tight: dome tip above the battery top
    base_radius: float = 0.0  # sphere through the wall where the base joins it (measured)

    @classmethod
    def compute(cls, cfg: BatteryCapConfig, radius: float,
                inner_radius: float) -> BatteryGeometry:
        rc = cfg.cut_diameter / 2
        if rc >= inner_radius:
            raise ValueError("cut_diameter must be smaller than the ball's inner diameter")
        cut_z = math.sqrt(radius**2 - rc**2)
        top_z = cut_z + cfg.cap_height
        bore = cfg.bore_radius
        battery_top = top_z - cfg.battery_top_gap
        shoulder = battery_top - cfg.battery_length + cfg.nub_height
        cone = shoulder + (bore - cfg.battery_diameter / 2)  # the cone meets the battery's edge
        flange_top = shoulder - cfg.led_drop
        seat = flange_top - cfg.led_flange_height
        lid_thread_radius = rc - cfg.lid_wall
        g = cls(
            radius=radius, inner_radius=inner_radius, cut_z=cut_z, top_z=top_z,
            base_z=cut_z - cfg.base_thickness_cap,
            battery_top_z=battery_top, shoulder_z=shoulder, cone_z=cone,
            flat_z=cone - (bore - cfg.cone_flat_diameter / 2),
            flange_top_z=flange_top, seat_z=seat, floor_z=seat - cfg.led_floor,
            led_tip_z=seat - cfg.led_length,
            bore_radius=bore, tube_radius=bore + cfg.tube_wall,
            lid_radius=rc, lid_thread_radius=lid_thread_radius,
            cap_thread_root=lid_thread_radius - cfg.thread_clearance - cfg.thread_depth,
            strip_gap=cfg.battery_top_gap - cfg.dome_height,
        )
        g.validate(cfg)
        return g

    def validate(self, cfg: BatteryCapConfig) -> None:
        if self.cap_thread_root - self.bore_radius - cfg.mouth_chamfer < 1.0:
            raise ValueError("the battery bore is too close to the thread: use a larger "
                             "cut_diameter")
        if self.flange_top_z > self.flat_z:
            raise ValueError("led_drop too small: the LED flange is above the cone's flat bottom")
        bottom = math.hypot(self.tube_radius, self.floor_z)
        if bottom > self.inner_radius - 1 or self.led_tip_z < -self.inner_radius + 1:
            raise ValueError("the battery tube reaches the bottom of the ball: ball too "
                             "small for the battery")


# ---------------------------------------------------------------- parts
def _frustum(r0: float, r1: float, z0: float, z1: float, x: float = 0.0,
             n: int = _ROUND) -> mf.Manifold:
    return mf.Manifold.cylinder(z1 - z0, r0, r1, n).translate((x, 0, z0))


def _box(x0: float, x1: float, y0: float, y1: float, z0: float, z1: float) -> mf.Manifold:
    return mf.Manifold.cube((x1 - x0, y1 - y0, z1 - z0)).translate((x0, y0, z0))


def tube_voids(cfg: BatteryCapConfig, g: BatteryGeometry) -> mf.Manifold:
    """Battery bore (chamfered mouth), cone + flat bottom, LED seat and hole
    (countersunk), - leg slot, solder pocket: Batte's tubo_cr123a()."""
    x_led = -cfg.led_offset
    seat_r = cfg.led_flange_diameter / 2 + cfg.led_clearance
    hole_r = cfg.led_diameter / 2 + cfg.led_clearance
    bore, flat_r = g.bore_radius, cfg.cone_flat_diameter / 2
    c = cfg.mouth_chamfer
    pocket_in = cfg.led_offset + math.sqrt(seat_r**2 - (cfg.solder_pocket_width / 2) ** 2)
    rp = bore + POCKET_INTO_WALL
    w, s = cfg.solder_pocket_width / 2, cfg.leg_slot_width / 2
    voids = [
        _frustum(bore, bore, g.cone_z - 0.01, g.top_z - c + 0.01),  # battery
        _frustum(bore, bore + c + 1, g.top_z - c, g.top_z + 1),  # mouth chamfer
        _frustum(flat_r, bore, g.flat_z, g.cone_z),  # cone + flat bottom
        _frustum(seat_r, seat_r, g.seat_z, g.cone_z, x_led, 96),  # LED seat
        _frustum(hole_r, hole_r, g.floor_z - 1, g.seat_z + 0.1, x_led, 96),  # LED hole
        _frustum(hole_r + COUNTERSINK + 0.1, hole_r, g.floor_z - 0.1,
                 g.floor_z + COUNTERSINK, x_led, 96),  # countersink
        _box(-(flat_r + 0.5), x_led, -s, s, g.flange_top_z, g.cone_z + 0.1),  # - leg slot
        _box(-rp, -pocket_in, -w, w, g.flange_top_z - POCKET_DEEPER, g.cone_z + 0.1),  # pocket
    ]
    return mf.Manifold.batch_boolean(voids, mf.OpType.Add)


def light_parts(cfg: BatteryCapConfig, g: BatteryGeometry) -> dict[str, mf.Manifold]:
    """The reference battery (with its + nub) and LED, in place."""
    rb = cfg.battery_diameter / 2
    battery = (_frustum(rb, rb, g.shoulder_z, g.battery_top_z)
               + _frustum(NUB_DIAMETER / 2, NUB_DIAMETER / 2, g.shoulder_z - cfg.nub_height,
                          g.shoulder_z + 0.1))
    x, r = -cfg.led_offset, cfg.led_diameter / 2
    led = (_frustum(cfg.led_flange_diameter / 2, cfg.led_flange_diameter / 2, g.seat_z,
                    g.flange_top_z, x, 96)
           + _frustum(r, r, g.led_tip_z + r, g.seat_z + 0.1, x, 96)
           + mf.Manifold.sphere(r, 96).translate((x, 0, g.led_tip_z + r)))
    return {"battery": battery, "led": led}


def cap_parts(cfg: BatteryCapConfig, g: BatteryGeometry) -> dict[str, mf.Manifold]:
    """The pieces added to / removed from the ball, the lid and the light."""
    disc = _helical(lambda u: g.cap_thread_root + _ridge(u, cfg),
                    g.cut_z - 0.5, g.top_z, g.cut_z, cfg.thread_pitch)
    tube = _frustum(g.tube_radius, g.tube_radius, g.floor_z, g.cut_z + 1)
    return {"disc": disc, "base": inner_base(g), "tube": tube, "voids": tube_voids(cfg, g),
            "lid": _lid(cfg, g.cut_z), **light_parts(cfg, g)}


def _hook(cfg: BatteryCapConfig, lid_top: float) -> mf.Manifold:
    """Batte's hanging hook (his "archetto tondo"): a round rod along two
    straight legs and a half circle, in the y = 0 plane, standing on a low
    round base (his button) that joins it to the head. Printed upright:
    the legs are vertical, the half circle closes at the top. The rod is one
    swept tube (rings of vertices along the path, flat ends inside the
    head), not a union of sphere hulls: those overlap on the same sphere
    surfaces and leave slivers that break the lid's mesh."""
    rr = cfg.hook_rod_diameter / 2
    path, a = hook_path(cfg, lid_top)
    tangent = np.vstack([[0, 1], np.column_stack([np.sin(a), -np.cos(a)]), [0, -1]])
    normal = np.column_stack([tangent[:, 1], -tangent[:, 0]])  # in the plane
    t = np.linspace(0, 2 * math.pi, 48, endpoint=False)
    c, s = np.cos(t)[None, :, None], np.sin(t)[None, :, None]
    p3 = np.column_stack([path[:, 0], np.zeros(len(path)), path[:, 1]])[:, None, :]
    n3 = np.column_stack([normal[:, 0], np.zeros(len(path)), normal[:, 1]])[:, None, :]
    around = c * n3 + s * np.array([0.0, 1.0, 0.0])  # unit vectors round the axis
    rings = p3 + rr * around  # (points, 48, 3)
    f = cfg.hook_fillet
    if f > 0:
        # Each leg flares out at its foot: a quarter circle of radius f from
        # the base surface (r = rr + f) up to the rod (r = rr), started
        # FILLET_SINK under the base at each point round the leg; below it a
        # straight piece down to the foot inside the head.
        beta = np.linspace(0, math.pi / 2, 13)
        lean = rr + f - f * np.sin(beta)
        rise = f - f * np.cos(beta)

        def flare(i: int) -> np.ndarray:
            out = p3[i, 0] + (rr + f) * around[i]  # foot of the fillet, round the leg
            h = lid_top + hook_base_height(cfg, np.hypot(out[:, 0], out[:, 1])) - FILLET_SINK
            ring = p3[i, 0][None, None, :] + lean[:, None, None] * around[i][None]
            ring[..., 2] = h[None, :] + rise[:, None]
            foot = p3[i] + (rr + f) * around[i]
            return np.concatenate([foot[None], ring])  # foot -> rod

        rings = np.concatenate([flare(0), rings[1:-1], flare(-1)[::-1]])
    k, m = rings.shape[:2]
    verts = np.vstack([rings.reshape(-1, 3), path[[0, -1]] @ [[1, 0, 0], [0, 0, 1]]])
    i, j = np.meshgrid(np.arange(k - 1), np.arange(m), indexing="ij")
    v00, v01 = i * m + j, i * m + (j + 1) % m
    v10, v11 = v00 + m, v01 + m
    side = np.concatenate([np.stack([v00, v10, v11], -1).reshape(-1, 3),
                           np.stack([v00, v11, v01], -1).reshape(-1, 3)])
    jj = np.arange(m)
    ends = np.concatenate([np.column_stack([np.full(m, k * m), jj, (jj + 1) % m]),
                           np.column_stack([np.full(m, k * m + 1), (k - 1) * m + (jj + 1) % m,
                                            (k - 1) * m + jj])])
    faces = np.concatenate([side, ends])
    rod = mf.Manifold(mf.Mesh64(vert_properties=np.ascontiguousarray(verts, dtype=np.float64),
                                tri_verts=np.ascontiguousarray(faces, dtype=np.uint32)))
    if rod.volume() < 0:  # rings turned the other way round: flip the faces
        rod = mf.Manifold(mf.Mesh64(
            vert_properties=np.ascontiguousarray(verts, dtype=np.float64),
            tri_verts=np.ascontiguousarray(faces[:, ::-1], dtype=np.uint32)))
    if rod.status() != mf.Error.NoError:
        raise RuntimeError(f"hook rod: {rod.status().name}")
    r, z = _hook_base_profile(cfg)
    prof = ([(0.0, lid_top - 0.3), (r[0], lid_top - 0.3)]
            + [(ri, lid_top + zi) for ri, zi in zip(r, z, strict=True)]
            + [(0.0, lid_top + HOOK_BASE)])
    base = mf.Manifold.revolve(mf.CrossSection([np.array(prof, dtype=float)]), 96)
    return rod + base


def hook_path(cfg: BatteryCapConfig, lid_top: float) -> tuple[np.ndarray, np.ndarray]:
    """Axis of the hook's rod, (x, z) in the y = 0 plane: up the -x leg (from
    inside the head), over the half circle, down the +x leg; and the half
    circle's angles (pi -> 0)."""
    rr = cfg.hook_rod_diameter / 2
    xa = cfg.hook_width / 2 + rr  # legs' axis
    knee = lid_top + cfg.hook_height - xa - rr  # end of the straight legs
    foot = lid_top - 0.5  # rod ends inside the head
    a = np.linspace(math.pi, 0, 49)  # half circle, from the -x leg over to the +x one
    path = np.vstack([[-xa, foot], np.column_stack([xa * np.cos(a), knee + xa * np.sin(a)]),
                      [xa, foot]])
    return path, a


def _hook_base_profile(cfg: BatteryCapConfig) -> tuple[np.ndarray, np.ndarray]:
    """(r, z above the head) of the hook's round base, edge -> top: a low
    dome like Batte's button, r = rb * sqrt(1 - 0.75 u^2), z = HOOK_BASE * u."""
    u = np.linspace(0, 1, 9)
    return hook_base_radius(cfg) * np.sqrt(1 - 0.75 * u * u), HOOK_BASE * u


def hook_base_height(cfg: BatteryCapConfig, r: np.ndarray) -> np.ndarray:
    """Height of the hook's round base above the head at radius r (0 off
    the base), on its polygon profile (what _hook revolves)."""
    pr, pz = _hook_base_profile(cfg)
    return np.interp(np.asarray(r, dtype=float), pr[::-1], pz[::-1], left=HOOK_BASE, right=0.0)


def hook_fillet_radius(cfg: BatteryCapConfig, dz: np.ndarray) -> np.ndarray:
    """Radius of a hook leg dz mm above the start of its fillet: rr + f at
    the start (and below), back to rr after f mm (quarter circle)."""
    rr, f = cfg.hook_rod_diameter / 2, cfg.hook_fillet
    if f <= 0:
        return np.full(np.shape(dz), rr)
    d = np.clip(np.asarray(dz, dtype=float), 0, f)
    return rr + f - np.sqrt(np.maximum(f * f - (f - d) ** 2, 0))


def hook_base_radius(cfg: BatteryCapConfig) -> float:
    """Radius of the hook's round base (z = lid top .. + HOOK_BASE)."""
    return cfg.hook_width / 2 + cfg.hook_rod_diameter + HOOK_BASE_MARGIN


def _fillet(cfg: BatteryCapConfig, lid_top: float) -> list[tuple[float, float]]:
    """(r, z) of the fillet on the head's outer top edge, after its start."""
    rl, f = cfg.cut_diameter / 2, cfg.lid_fillet
    a = np.radians(np.linspace(0, 90, 16))
    return [(rl - f + f * np.cos(t), lid_top - f + f * np.sin(t)) for t in a[1:]] if f > 0 else []


def outline(cfg: BatteryCapConfig, z: np.ndarray) -> np.ndarray:
    """Outer radius of the plain lid (no decoration, no hook) at z mm above
    the rim; 0 above the top."""
    rl, f, c, top = cfg.cut_diameter / 2, cfg.lid_fillet, BED_CHAMFER, cfg.lid_height
    z = np.asarray(z, float)
    r = rl - np.maximum(c - z, 0)
    dz = np.maximum(z - (top - f), 0)
    r = np.where(dz > 0, rl - f + np.sqrt(np.maximum(f * f - dz * dz, 0)), r)
    return np.where((z < 0) | (z > top), 0.0, r)


def _decorated(cfg: BatteryCapConfig, skirt_z: float, lid_top: float) -> mf.Manifold:
    """The lid's outer solid (as the revolved profile of _lid) with the
    `lid_pattern` relief on its straight wall: rings of vertices, rim to
    fillet, closed by a centre vertex at the bottom and at the top."""
    rl, c = cfg.cut_diameter / 2, BED_CHAMFER
    lay = decoration.Layout(rl, cfg.wall_height)
    per = math.ceil(2 * math.pi * rl / lay.lilies / 0.11)  # ~0.11 mm around
    zs = np.union1d(np.linspace(0, cfg.wall_height, math.ceil(cfg.wall_height / 0.06) + 1), [c])
    h = lay.grid(per, zs)
    naz = h.shape[1]
    az = np.arange(naz) * (2 * math.pi / naz)
    rr = rl + h - np.maximum(c - zs, 0)[:, None]
    fil = _fillet(cfg, lid_top)
    if fil:
        rr = np.vstack([rr, np.repeat([[r] for r, _ in fil], naz, axis=1)])
        zs = np.concatenate([zs, [z - skirt_z for _, z in fil]])
    k = len(zs)
    rings = np.stack([rr * np.cos(az), rr * np.sin(az),
                      np.broadcast_to((zs + skirt_z)[:, None], rr.shape)], -1)
    verts = np.vstack([rings.reshape(-1, 3), [[0, 0, skirt_z], [0, 0, lid_top]]])
    idx = np.arange(k * naz).reshape(k, naz)
    a, b = idx[:-1], np.roll(idx[:-1], -1, 1)
    cc, d = idx[1:], np.roll(idx[1:], -1, 1)
    c0, c1 = k * naz, k * naz + 1
    faces = np.vstack([np.stack([a, b, d], -1).reshape(-1, 3),
                       np.stack([a, d, cc], -1).reshape(-1, 3),
                       np.stack([np.full(naz, c0), np.roll(idx[0], -1), idx[0]], -1),
                       np.stack([np.full(naz, c1), idx[-1], np.roll(idx[-1], -1)], -1)])
    v = np.ascontiguousarray(verts, dtype=np.float64)
    solid = mf.Manifold(mf.Mesh64(vert_properties=v,
                                  tri_verts=np.ascontiguousarray(faces, dtype=np.uint32)))
    if solid.volume() < 0 or solid.status() != mf.Error.NoError:
        solid = mf.Manifold(mf.Mesh64(
            vert_properties=v, tri_verts=np.ascontiguousarray(faces[:, ::-1], dtype=np.uint32)))
    if solid.status() != mf.Error.NoError or solid.is_empty():
        raise RuntimeError(f"decorated lid: {solid.status().name}")
    return solid


def _lid(cfg: BatteryCapConfig, cut_z: float) -> mf.Manifold:
    """The lid screwed on a cap cut at cut_z: revolved solid head + skirt
    (outer top edge filleted, rim chamfered; with `lid_pattern` the
    decoration on that wall) minus the threaded bore (ridges half a pitch
    from the cap's), + the dome under the ceiling, + the hook on top. Its
    shape does not depend on the ball."""
    top_z = cut_z + cfg.cap_height
    skirt_z = cut_z + cfg.axial_clearance
    lid_top = top_z + cfg.lid_head
    rl, f = cfg.cut_diameter / 2, cfg.lid_fillet
    c = BED_CHAMFER
    if cfg.lid_pattern == "none":
        prof = [(0.0, skirt_z), (rl - c, skirt_z), (rl, skirt_z + c), (rl, lid_top - f)]
        prof += _fillet(cfg, lid_top) + [(0.0, lid_top)]
        solid = mf.Manifold.revolve(mf.CrossSection([np.array(prof, dtype=float)]), _SEGMENTS)
    else:
        solid = _decorated(cfg, skirt_z, lid_top)
    bore = _helical(lambda u: rl - cfg.lid_wall - _ridge(u, cfg),
                    skirt_z - 1, top_z, cut_z - cfg.thread_pitch / 2, cfg.thread_pitch)
    rd = cfg.dome_diameter / 2
    dome = (mf.Manifold.sphere(1.0, _ROUND).scale((rd, rd, cfg.dome_height))
            .translate((0, 0, top_z)))
    return solid - bore + dome + _hook(cfg, lid_top)


def _check_tube_clears_wall(mesh: trimesh.Trimesh, cfg: BatteryCapConfig,
                            g: BatteryGeometry) -> None:
    v = mesh.vertices
    _, vi = _wall_vertices(mesh, g.led_tip_z - 1, g.base_z)
    vi = vi[(v[vi, 2] >= g.led_tip_z - 1) & (v[vi, 2] <= g.base_z)]
    if not vi.size:
        return
    rxy = np.hypot(v[vi, 0], v[vi, 1])
    near_tube = (v[vi, 2] >= g.floor_z - 0.5) & (rxy < g.tube_radius + 0.5)
    near_led = rxy < cfg.led_offset + cfg.led_diameter / 2 + 1
    if np.any(near_tube | near_led):
        raise ValueError("the battery tube touches the inner wall: ball too small for "
                         "the battery")


@dataclass
class BatteryCapResult:
    ball: trimesh.Trimesh
    lid: trimesh.Trimesh
    geometry: BatteryGeometry
    interference_mm3: dict[str, float]
    warnings: list[str]
    summary: list[str] = field(default_factory=list)  # report lines (litho-cap prints them)


def add_battery_cap(ball: trimesh.Trimesh,
                    cfg: BatteryCapConfig | None = None) -> BatteryCapResult:
    """Cut the ball, add the threaded disc + battery tube, make the lid."""
    cfg = cfg or BatteryCapConfig()
    radius, inner, note = measure_ball(ball)
    g = BatteryGeometry.compute(cfg, radius, inner)
    warnings = ([note] if note else []) + join_wall(ball, g)
    _check_tube_clears_wall(ball, cfg, g)
    p = cap_parts(cfg, g)

    added = p["base"] + p["tube"]
    body = (_to_manifold(ball) + added).trim_by_plane((0, 0, -1), -g.cut_z)  # keep z <= cut
    body = body + p["disc"] - p["voids"]

    cap_only = cap_body(p, g)
    interference = {
        "lid/cap": (p["lid"] ^ cap_only).volume(),
        "lid/battery": (p["lid"] ^ p["battery"]).volume(),
        "battery/cap": (p["battery"] ^ cap_only).volume(),
        "led/cap": (p["led"] ^ cap_only).volume(),
    }
    summary = [
        f"ball diameter {2 * g.radius:.2f} mm, wall {g.radius - g.inner_radius:.2f} mm",
        (f"cut at z {g.cut_z:.2f} (diameter {cfg.cut_diameter:g}), cap top {g.top_z:.2f}, "
         f"battery {g.shoulder_z:.2f}..{g.battery_top_z:.2f}, LED tip {g.led_tip_z:.2f} "
         "mm above the centre"),
        (f"thread {2 * (g.cap_thread_root + cfg.thread_depth):.2f} mm, battery bore "
         f"{2 * g.bore_radius:.2f}, tube {2 * g.tube_radius:.2f} mm; lid tight: dome "
         f"{g.strip_gap:.2f} mm above the battery (strip)"),
    ]
    return BatteryCapResult(_to_trimesh(body), _to_trimesh(p["lid"]), g, interference,
                            warnings, summary)


def cap_body(p: dict[str, mf.Manifold], g: BatteryGeometry) -> mf.Manifold:
    """What the cap adds to the ball, alone: threaded disc + inner base +
    battery tube, minus the bore, LED seat, slot and pocket (no ball wall)."""
    added = (p["base"] + p["tube"]).trim_by_plane((0, 0, -1), -g.cut_z)
    return added + p["disc"] - p["voids"]


def make_housing(cfg: BatteryCapConfig | None, radius: float,
                 inner_radius: float) -> tuple[trimesh.Trimesh, dict[str, float]]:
    """The light housing alone, as litho-cap adds it to a ball with these
    outer / inner radii (plain wall), without the ball's wall: threaded disc,
    inner base (out to the middle of the wall), battery tube with the LED
    seat. Upside down like the ball (disc top on the bed; Batte: supports
    only inside the tube), for test prints of battery, LED and lid. Also its
    interference with the battery and the LED in mm3 (0 expected)."""
    cfg = cfg or BatteryCapConfig()
    g = BatteryGeometry.compute(cfg, radius, inner_radius)
    g.base_radius = (radius + inner_radius) / 2
    p = cap_parts(cfg, g)
    body = cap_body(p, g)
    return flip_for_printing(_to_trimesh(body)), {
        "battery/cap": (p["battery"] ^ body).volume(), "led/cap": (p["led"] ^ body).volume()}


def make_lid(cfg: BatteryCapConfig | None = None) -> tuple[trimesh.Trimesh, float]:
    """The lid alone, upright as Batte prints his: skirt rim on the bed
    (z = 0), hook up; only the ceiling + dome inside the skirt need support.
    Also its interference with the battery in mm3 (0 expected). The same lid
    fits every ball made with the same shared parameters (LID_SHARED)."""
    cfg = cfg or BatteryCapConfig()
    lid = _lid(cfg, 0.0)
    rb = cfg.battery_diameter / 2
    top = cfg.cap_height - cfg.battery_top_gap
    battery = _frustum(rb, rb, top - cfg.battery_length + cfg.nub_height, top)
    upright = lid.translate((0, 0, -cfg.axial_clearance))  # rim on the bed
    return _to_trimesh(upright), (lid ^ battery).volume()
