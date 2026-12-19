"""CR123A battery cap model (battery_cap.py, Batte's light)."""

import numpy as np
import pytest
import trimesh

from litho_sphere import SphereConfig, build_sphere
from litho_sphere.caps.cr123a.battery_cap import (
    BED_CHAMFER,
    FILLET_SINK,
    HOOK_BASE,
    BatteryCapConfig,
    BatteryGeometry,
    add_battery_cap,
    hook_fillet_radius,
    make_lid,
)
from litho_sphere.caps.screw_lid.light_cap import _to_manifold, flip_for_printing
from litho_sphere.export import check_mesh


def gradient(h: int = 40, w: int = 160) -> np.ndarray:
    return np.tile(np.linspace(0, 1, w, dtype=np.float32), (h, 1))


def ball(**kw) -> trimesh.Trimesh:
    return build_sphere(gradient(), SphereConfig(resolution=2.0, **kw))


@pytest.mark.parametrize("kw", [
    {}, {"relief_side": "inner"}, {"diameter": 60.0},
    {"lat_max": 70.0},  # photo in the cap area
    {"lat_min": -90.0, "lat_max": 90.0},  # photo on both poles
])
def test_cap_and_lid_printable(kw):
    res = add_battery_cap(ball(**kw))
    assert bool(res.warnings) == ("lat_max" in kw)
    for mesh in (res.ball, res.lid, flip_for_printing(res.ball)):
        rep = check_mesh(mesh)
        assert rep.watertight and rep.winding_consistent and rep.volume_mm3 > 0
    assert len(_to_manifold(res.ball).decompose()) == 1  # ball, cap and tube: one solid
    assert all(v < 1e-3 for v in res.interference_mm3.values()), res.interference_mm3
    g = res.geometry
    assert res.ball.vertices[:, 2].max() == pytest.approx(g.top_z, abs=1e-3)
    r_lid = np.hypot(res.lid.vertices[:, 0], res.lid.vertices[:, 1]).max()
    assert r_lid == pytest.approx(g.lid_radius, abs=1e-3)


def test_light_placed_like_batte():
    """Batte's heights, measured from where the lid bears (his neck top at
    44.75 above the centre of an 80 mm ball; here the disc top): battery,
    cone, LED seat, tube floor; the dome 0.6 above the battery."""
    cfg = BatteryCapConfig()
    g = BatteryGeometry.compute(cfg, 40.0, 38.4)
    batte = {"battery_top_z": 42.65, "shoulder_z": 9.35, "cone_z": 9.675, "flat_z": 5.55,
             "flange_top_z": 4.35, "seat_z": 3.35, "floor_z": 2.55}
    for name, z in batte.items():
        assert getattr(g, name) - g.top_z == pytest.approx(z - 44.75, abs=1e-9), name
    assert 2 * g.bore_radius == pytest.approx(17.25) and 2 * g.tube_radius == pytest.approx(20.05)
    assert g.strip_gap == pytest.approx(0.6)
    # The outside is the screw-lid model's: same cut and thread, but a
    # taller disc (thread_turns 3: the lid is loosened to switch off).
    from litho_sphere.caps.screw_lid.light_cap import CapConfig, CapGeometry

    s = CapGeometry.compute(CapConfig(), 40.0, 38.4)
    assert (g.cut_z, g.cap_thread_root) == pytest.approx((s.cut_z, s.cap_thread_root))
    assert g.top_z - g.cut_z == pytest.approx(3 * cfg.thread_pitch)


def test_thread_right_hand_and_lid_half_pitch_apart():
    cfg = BatteryCapConfig()
    res = add_battery_cap(ball(), cfg)
    g, p = res.geometry, cfg.thread_pitch

    def crest_phase(v, r_crest, z0, z1):
        r = np.hypot(v[:, 0], v[:, 1])
        s = (np.abs(r - r_crest) < 1e-3) & (v[:, 2] > z0) & (v[:, 2] < z1)
        assert s.sum() > 100
        phi = np.arctan2(v[s, 1], v[s, 0])
        return (v[s, 2] - g.cut_z - p * phi / (2 * np.pi)) % p

    tip = cfg.thread_tip / 2 + 0.02
    u = crest_phase(res.ball.vertices, g.cap_thread_root + cfg.thread_depth, g.cut_z, g.top_z)
    assert np.all(np.minimum(u, p - u) < tip)
    u = crest_phase(res.lid.vertices, g.lid_thread_radius - cfg.thread_depth,
                    g.cut_z + cfg.axial_clearance, g.top_z)
    assert np.all(np.abs(u - p / 2) < tip)


def test_lid_independent_of_ball():
    lid, battery_mm3 = make_lid()
    assert battery_mm3 < 1e-3
    assert check_mesh(lid).printable and lid.bounds[0, 2] == pytest.approx(0, abs=1e-6)
    cfg = BatteryCapConfig()
    assert lid.bounds[1, 2] == pytest.approx(cfg.cap_height + cfg.lid_head + cfg.hook_height
                                             - cfg.axial_clearance, abs=1e-4)
    for d in (80, 70):  # the lid on the ball, moved down to the bed: the same
        ref = add_battery_cap(ball(diameter=d)).lid
        ref.apply_translation((0, 0, -ref.bounds[0, 2]))
        a, b = _to_manifold(lid), _to_manifold(ref)
        assert np.allclose(ref.bounds, lid.bounds, atol=1e-4)
        assert (a - b).volume() + (b - a).volume() < 1.0


def test_solid_lid_with_hook():
    """Printed upright (skirt rim on the bed): a solid head (no holes) with
    Batte's hook on top, whose opening is the only hole through the lid."""
    cfg = BatteryCapConfig()
    lid, _ = make_lid(cfg)
    assert _to_manifold(lid).genus() == 1  # the hook's opening, nothing else
    v = lid.vertices
    rim = v[np.abs(v[:, 2]) < 1e-6]  # on the bed: the skirt rim, a ring
    r = np.hypot(rim[:, 0], rim[:, 1])
    rl = cfg.cut_diameter / 2
    assert r.min() > rl - cfg.lid_wall - cfg.thread_depth - 0.05  # thread crests
    assert r.max() == pytest.approx(rl - BED_CHAMFER, abs=0.01)  # chamfered rim
    head = cfg.cap_height - cfg.axial_clearance + cfg.lid_head
    # The hook stands in the y = 0 plane: its legs + half circle are rods of
    # the given diameter (above the fillets at their feet), the opening
    # between them is hook_width wide.
    above = v[v[:, 2] > head + HOOK_BASE + cfg.hook_fillet]
    assert np.abs(above[:, 1]).max() == pytest.approx(cfg.hook_rod_diameter / 2, abs=0.02)
    legs = above[above[:, 2] < head + 3]
    assert np.abs(legs[:, 0]).min() == pytest.approx(cfg.hook_width / 2, abs=0.05)
    assert np.abs(legs[:, 0]).max() == pytest.approx(cfg.hook_width / 2
                                                     + cfg.hook_rod_diameter, abs=0.05)


def test_hook_fillet():
    """hook_fillet flares each leg's foot into the base (stronger printed):
    the legs are hook_fillet wider at the base, back to the rod above it;
    0 = the plain hook; still one closed solid; too large is rejected."""
    plain, _ = make_lid(BatteryCapConfig(hook_fillet=0))
    for f in (0.5, 1.0, 1.4):
        cfg = BatteryCapConfig(hook_fillet=f)
        lid, battery_mm3 = make_lid(cfg)
        assert battery_mm3 == 0
        m = _to_manifold(lid)
        assert m.genus() == 1 and lid.volume > plain.volume + 0.5 * f
        head = cfg.lid_height
        v = lid.vertices
        xa = cfg.hook_width / 2 + cfg.hook_rod_diameter / 2
        near = np.hypot(np.abs(v[:, 0]) - xa, v[:, 1]) < cfg.hook_rod_diameter / 2 + f + 0.02
        foot = v[near & (v[:, 2] > head) & (v[:, 2] < head + 1.5)]
        # widest round the leg where the fillet comes out of the base (it
        # starts FILLET_SINK under it): inside the opening, on the flat top...
        out = hook_fillet_radius(cfg, FILLET_SINK)
        assert np.abs(foot[:, 0]).min() == pytest.approx(xa - out, abs=0.02)
        # ... and sideways, on the sloping base
        rr = cfg.hook_rod_diameter / 2
        assert rr + 0.6 * f < np.abs(foot[:, 1]).max() < rr + f + 0.02
        # the hook above it is unchanged
        assert lid.bounds[1, 2] == pytest.approx(plain.bounds[1, 2])
    lid, _ = make_lid(BatteryCapConfig(hook_fillet=0))
    assert lid.volume == pytest.approx(plain.volume)
    with pytest.raises(ValueError, match="hook_fillet"):
        BatteryCapConfig(hook_fillet=1.6)


def test_lid_stays_watertight_as_stl(tmp_path):
    """Written to STL (float32) and read back with vertices welded by
    position, as slicers do, the lid is still closed."""
    from litho_sphere.export import export_stl

    lid, _ = make_lid()
    back = trimesh.load(export_stl(lid, tmp_path / "lid.stl"), force="mesh")
    assert back.is_watertight and back.is_winding_consistent


@pytest.mark.parametrize("turns", [2.0, 4.0])
def test_decorated_lid(turns, tmp_path):
    """lid_pattern = batte: Batte's festoon, beads, lilies and stars on the
    straight outer wall, scaled to its height; the lid stays closed (also as
    STL), its inside and hook are unchanged, nothing touches the battery."""
    import manifold3d as mf

    from litho_sphere.caps.cr123a import decoration
    from litho_sphere.export import closed_and_consistent, export_stl, signed_volume

    cfg = BatteryCapConfig(thread_turns=turns, lid_pattern="batte")
    plain = BatteryCapConfig(thread_turns=turns)
    lid, battery_mm3 = make_lid(cfg)
    flat, _ = make_lid(plain)
    assert battery_mm3 == 0
    assert closed_and_consistent(lid.faces, len(lid.vertices))
    assert _to_manifold(lid).genus() == 1  # still only the hook's opening
    assert signed_volume(lid.vertices, lid.faces) > signed_volume(flat.vertices, flat.faces)
    lay = decoration.Layout(cfg.cut_diameter / 2, cfg.wall_height)
    assert lay.k == pytest.approx(cfg.wall_height / decoration.DESIGN_TOP)
    v = lid.vertices
    r = np.hypot(v[:, 0], v[:, 1])
    rl = cfg.cut_diameter / 2
    assert r.max() == pytest.approx(rl + lay.max_out, abs=0.02)  # the festoon
    assert r[v[:, 2] > cfg.wall_height + 1e-6].max() <= rl + 1e-6  # fillet + head: plain
    assert v[:, 2].max() == pytest.approx(flat.vertices[:, 2].max())  # same hook
    # Only added outside: the plain lid is inside the decorated one (up to
    # its coarser polygon) and what's added is all on the outer wall.
    deco, base = _to_manifold(lid), _to_manifold(flat)
    assert (base - deco).volume() < 0.5
    core = mf.Manifold.cylinder(50, rl - BED_CHAMFER, rl - BED_CHAMFER, 256).translate(
        (0, 0, -1))
    assert ((deco - base) ^ core).volume() < 0.05
    if turns == 2.0:
        back = trimesh.load(export_stl(lid, tmp_path / "lid.stl"), force="mesh")
        assert back.is_watertight and back.is_winding_consistent


def test_ball_too_small_rejected():
    with pytest.raises(ValueError, match="too small"):
        add_battery_cap(ball(diameter=50.0))


@pytest.mark.parametrize("turns", [2.0, 2.75, 4.0])
def test_thread_turns(turns):
    """thread_turns sets the disc (turns x pitch) and the lid height; the lid
    is watertight wherever it sits (no vertices merging in float32) and,
    loosened, holds until it has risen ~0.65 mm less than the disc."""
    import manifold3d as mf

    from litho_sphere.caps.cr123a.battery_cap import _lid
    from litho_sphere.caps.screw_lid.light_cap import _helical, _ridge, _to_trimesh

    cfg = BatteryCapConfig(thread_turns=turns)
    p = cfg.thread_pitch
    assert cfg.cap_height == pytest.approx(turns * p)
    lid, _ = make_lid(cfg)
    assert lid.bounds[1, 2] == pytest.approx(cfg.lid_height + cfg.hook_height)
    for cut_z in (0.0, 30.0, 34.641016151377546, 36.3):
        mesh = _to_trimesh(_lid(cfg, cut_z))  # float32, as in the STL
        rep = check_mesh(mesh)
        assert rep.watertight and rep.winding_consistent, cut_z
        assert len(np.unique(mesh.vertices, axis=0)) == len(mesh.vertices)  # none merge
    g = BatteryGeometry.compute(cfg, 40.0, 38.4)
    disc = _helical(lambda u: g.cap_thread_root + _ridge(u, cfg), g.cut_z - 0.5, g.top_z,
                    g.cut_z, p)
    ring = disc - mf.Manifold.cylinder(30, 17.0, 17.0, 96).translate((0, 0, g.cut_z - 5))
    on = _lid(cfg, g.cut_z)

    def caught(lift):  # unscrewed by `lift` mm, then pulled straight up
        m = on.rotate((0, 0, 360 * lift / p)).translate((0, 0, lift))
        return max((m.translate((0, 0, d)) ^ ring).volume() for d in (0.35, 0.5, 0.7, 1.0))

    assert (on ^ ring).volume() < 1e-3
    assert caught(cfg.cap_height - 0.8) > 0.05
    assert caught(cfg.cap_height - 0.5) < 1e-3


def test_invalid_config_rejected():
    for kw in ({"dome_height": 2.5}, {"thread_tip": 2.0}, {"cone_flat_diameter": 5.0},
               {"hook_height": 5.0}, {"hook_width": 36.0}, {"thread_turns": 1.75},
               {"thread_turns": 4.25}, {"lid_pattern": "stars"}):
        with pytest.raises(ValueError):
            BatteryCapConfig(**kw)


def test_defaults_file_is_the_source():
    from dataclasses import fields

    from litho_sphere.caps.cr123a.battery_cap import DEFAULTS_FILE
    from litho_sphere.sphere.config import load_defaults, toml_comments

    d = load_defaults(DEFAULTS_FILE)
    assert set(d) == {f.name for f in fields(BatteryCapConfig)}
    assert set(toml_comments(DEFAULTS_FILE)) == set(d)
    cfg = BatteryCapConfig()
    for name, value in d.items():
        assert getattr(cfg, name) == value, name


def test_cli(tmp_path, capsys):
    from litho_sphere.caps.cli import lid_main, main
    from litho_sphere.export import export_stl

    src = export_stl(ball(), tmp_path / "b.stl")
    assert main([str(src), "--model", "cr123a", "--flip"]) == 0
    out = capsys.readouterr().out
    assert "model cr123a" in out and "interference: none" in out
    assert "output/lids/lid_cr123a.stl" in out and "litho-lid --model cr123a" in out
    assert main([str(src), "--model", "cr123a", "--battery-top-gap", "2.3",
                 "-o", str(tmp_path / "b2.stl")]) == 0
    assert "litho-lid --model cr123a --battery-top-gap 2.3" in capsys.readouterr().out
    assert lid_main(["--model", "cr123a", "-o", str(tmp_path / "lid.stl")]) == 0
    assert "interference: none" in capsys.readouterr().out
    for name in ("b_cap.stl", "lid.stl"):
        mesh = trimesh.load(tmp_path / name, force="mesh")
        assert mesh.is_watertight and mesh.bounds[0, 2] == pytest.approx(0, abs=1e-4)
    with pytest.raises(SystemExit):  # lid-only option not on litho-cap
        main([str(src), "--model", "cr123a", "--dome-height", "1.2"])
    assert lid_main(["--model", "cr123a", "--lid-pattern", "batte",
                     "-o", str(tmp_path / "deco.stl")]) == 0
    assert "decoration batte" in capsys.readouterr().out
    with pytest.raises(SystemExit):  # not one of the patterns
        lid_main(["--model", "cr123a", "--lid-pattern", "stars"])


def test_model_registered_and_previewed():
    from litho_sphere.caps.models import CAP_MODELS, CR123A, model_of
    from litho_sphere.preview import render

    assert CAP_MODELS["cr123a"] is CR123A and model_of(BatteryCapConfig()) is CR123A
    assert CR123A.lid_file != CAP_MODELS["screw-lid"].lid_file  # the two lids don't clash
    _, info = render(np.ones((40, 80), dtype=np.float32), SphereConfig(),
                     BatteryCapConfig(), size=160)
    assert info.cut_lat == pytest.approx(60.0)
    assert info.warnings == []
    pic = np.asarray(CR123A.picture(300, 220, (43, 45, 52)))
    from litho_sphere.caps.models import BATTERY, LED

    for colour in (BATTERY, LED, (226, 186, 120)):
        assert np.all(pic == colour, axis=-1).sum() > 30, colour
    # Side view of the lid alone (GUI, under "Decorazione del coperchio").
    side = CR123A.pictures["lid_pattern"]
    bg = (43, 45, 52)
    plain = np.asarray(side(BatteryCapConfig(), 300, 170, bg)).astype(int)
    deco = np.asarray(side(BatteryCapConfig(lid_pattern="batte"), 300, 170, bg)).astype(int)
    assert plain.shape == (170, 300, 3)
    assert (np.abs(plain - bg).sum(-1) > 30).mean() > 0.3  # the lid fills the picture
    assert (np.abs(deco - plain).sum(-1) > 30).sum() > 1000  # relief shows
    assert np.all(np.asarray(side(None, 60, 40, bg)) == bg)  # invalid values: empty
