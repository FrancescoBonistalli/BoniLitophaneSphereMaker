import numpy as np
import pytest
import trimesh

from litho_sphere import SphereConfig, build_sphere
from litho_sphere.caps.screw_lid.light_cap import (
    CapConfig,
    add_light_cap,
    flip_for_printing,
)
from litho_sphere.export import check_mesh


def gradient(h: int = 40, w: int = 160) -> np.ndarray:
    return np.tile(np.linspace(0, 1, w, dtype=np.float32), (h, 1))


def ball(**kw) -> trimesh.Trimesh:
    return build_sphere(gradient(), SphereConfig(resolution=2.0, **kw))


@pytest.mark.parametrize("kw", [
    {}, {"relief_side": "inner"},
    {"lat_max": 70.0}, {"lat_max": 70.0, "relief_side": "inner"},  # photo in the cap area
    {"lat_min": -90.0, "lat_max": 90.0},  # photo on both poles
    {"lat_min": -90.0, "lat_max": 90.0, "relief_side": "inner"},
])
def test_cap_and_lid_printable(kw):
    res = add_light_cap(ball(**kw))
    assert bool(res.warnings) == ("lat_max" in kw)
    for mesh in (res.ball, res.lid, flip_for_printing(res.ball)):
        rep = check_mesh(mesh)
        assert rep.watertight and rep.winding_consistent and rep.volume_mm3 > 0
    assert all(v < 1e-3 for v in res.interference_mm3.values()), res.interference_mm3
    g = res.geometry
    # Ball cut flush, disc on top; the lid is flush with the cut edge.
    assert res.ball.vertices[:, 2].max() == pytest.approx(g.top_z, abs=1e-3)
    r_lid = np.hypot(res.lid.vertices[:, 0], res.lid.vertices[:, 1]).max()
    assert r_lid == pytest.approx(g.lid_radius, abs=1e-3)


def test_thread_right_hand_and_lid_half_pitch_apart():
    cfg = CapConfig()
    res = add_light_cap(ball(), cfg)
    g, p = res.geometry, cfg.thread_pitch

    def crest_phase(v, r_crest, z0, z1):
        r = np.hypot(v[:, 0], v[:, 1])
        s = (np.abs(r - r_crest) < 1e-3) & (v[:, 2] > z0) & (v[:, 2] < z1)
        assert s.sum() > 100
        phi = np.arctan2(v[s, 1], v[s, 0])
        return (v[s, 2] - g.cut_z - p * phi / (2 * np.pi)) % p

    tip = cfg.thread_tip / 2 + 0.02
    u = crest_phase(res.ball.vertices, g.cap_thread_root + cfg.thread_depth, g.cut_z, g.top_z)
    assert np.all(np.minimum(u, p - u) < tip)  # right hand, crest at u = 0
    u = crest_phase(res.lid.vertices, g.lid_thread_radius - cfg.thread_depth,
                    g.cut_z + cfg.axial_clearance, g.top_z)
    assert np.all(np.abs(u - p / 2) < tip)  # lid crest half a pitch away


@pytest.mark.parametrize("relief_side", ["outer", "inner"])
def test_photo_in_cap_area_warns_and_joins(relief_side):
    """The photo is cut away above the cut; the base still joins the real
    (relief) wall: one solid, nothing loose, and a warning."""
    res = add_light_cap(ball(lat_max=80.0, relief_side=relief_side))
    assert any("cut away" in w for w in res.warnings)
    from litho_sphere.caps.screw_lid.light_cap import _to_manifold

    assert len(_to_manifold(res.ball).decompose()) == 1
    g = res.geometry
    v = res.ball.vertices
    r = np.linalg.norm(v[v[:, 2] > g.base_z - 0.5], axis=1)
    assert r.min() < g.base_radius < r.max()


def test_measured_size_with_photo_on_both_poles():
    res = add_light_cap(ball(lat_min=-90.0, lat_max=90.0))
    assert 2 * res.geometry.radius == pytest.approx(80, abs=0.01)
    assert res.geometry.radius - res.geometry.inner_radius == pytest.approx(1.6, abs=0.01)


def test_already_cut_ball_rejected():
    res = add_light_cap(ball())
    with pytest.raises(ValueError, match="already cut"):
        add_light_cap(res.ball)


@pytest.mark.parametrize("opt", ["--top-opening", "--bottom-opening"])
def test_opening_options_removed(opt):
    from litho_sphere.sphere.cli import build_parser

    with pytest.raises(SystemExit):
        build_parser().parse_args(["x.jpg", opt, "25"])


def test_ball_too_small_rejected():
    with pytest.raises(ValueError):
        add_light_cap(build_sphere(gradient(), SphereConfig(diameter=40, resolution=2.0)))


def test_invalid_cap_config_rejected():
    with pytest.raises(ValueError):
        CapConfig(thread_tip=2.0)
    with pytest.raises(ValueError):
        CapConfig(neck_hole_diameter=10.0)


def test_cap_defaults_file_is_the_source():
    from dataclasses import fields

    from litho_sphere.caps.screw_lid.light_cap import CAP_DEFAULTS_FILE, cap_help
    from litho_sphere.sphere.config import load_defaults

    d = load_defaults(CAP_DEFAULTS_FILE)
    assert set(d) == {f.name for f in fields(CapConfig)}
    assert set(cap_help()) == set(d)  # every parameter has a comment = CLI help
    cfg = CapConfig()
    for name, value in d.items():
        assert getattr(cfg, name) == value, name


def test_lid_independent_of_ball():
    """make_lid (litho-lid) is the lid add_light_cap screws on, for any ball:
    same shape, only moved to the print position."""
    from litho_sphere.caps.screw_lid.light_cap import _to_manifold, make_lid

    lid, neck_mm3 = make_lid()
    assert neck_mm3 < 1e-3
    rep = check_mesh(lid)
    assert rep.watertight and rep.winding_consistent
    assert lid.bounds[0, 2] == pytest.approx(0, abs=1e-6)
    for d in (80, 70):
        ref = flip_for_printing(add_light_cap(
            build_sphere(gradient(), SphereConfig(diameter=d, resolution=2.0))).lid)
        a, b = _to_manifold(lid), _to_manifold(ref)
        assert np.allclose(ref.bounds, lid.bounds, atol=1e-4)
        assert (a - b).volume() + (b - a).volume() < 1.0  # tessellation only (of ~2475)


def test_cli(tmp_path, capsys):
    from litho_sphere.caps.cli import lid_main, main
    from litho_sphere.export import export_stl

    src = export_stl(ball(), tmp_path / "b.stl")
    assert main([str(src), "--flip", "--cut-diameter", "42"]) == 0
    assert "litho-lid --cut-diameter 42" in capsys.readouterr().out
    assert not (tmp_path / "b_lid.stl").exists()  # the lid is litho-lid's job
    assert lid_main(["-o", str(tmp_path / "lid.stl"), "--cut-diameter", "42"]) == 0
    for name in ("b_cap.stl", "lid.stl"):
        mesh = trimesh.load(tmp_path / name, force="mesh")
        assert mesh.is_watertight and mesh.bounds[0, 2] == pytest.approx(0, abs=1e-4)
    with pytest.raises(SystemExit):  # lid-only option not on litho-cap
        main([str(src), "--neck-hole-diameter", "14"])


def test_cap_models():
    """The current cap is the default model; its parameters are CapConfig's."""
    from dataclasses import fields

    from litho_sphere.caps.models import (
        CAP_MODELS,
        DEFAULT_CAP_MODEL,
        SCREW_LID,
        model_of,
    )
    from litho_sphere.caps.screw_lid.light_cap import LID_ONLY, LID_SHARED

    assert DEFAULT_CAP_MODEL == "screw-lid" and CAP_MODELS[DEFAULT_CAP_MODEL] is SCREW_LID
    assert model_of(CapConfig(cut_diameter=42)) is SCREW_LID
    names = [f.name for f in fields(CapConfig)]
    assert [n for _, keys in SCREW_LID.sections() for n in keys] == names
    assert SCREW_LID.cap_params() == [n for n in names if n not in LID_ONLY]
    assert set(SCREW_LID.lid_params()) == set(LID_ONLY + LID_SHARED)
    res = SCREW_LID.make_lid(CapConfig())
    assert check_mesh(res.lid).printable and res.interference_mm3 == {"lid/neck": 0.0}


def test_cli_other_model(tmp_path, capsys, ring_model):
    """--model picks the generator and its own options."""
    from litho_sphere.caps.cli import lid_main, main
    from litho_sphere.export import export_stl

    src = export_stl(ball(), tmp_path / "b.stl")
    assert main([str(src), "--model", "ring", "--ring-height", "5"]) == 0
    out = capsys.readouterr().out
    assert "model ring" in out and "ring 5 mm" in out and "Lid:" not in out  # no lid
    assert (tmp_path / "b_cap.stl").is_file()
    with pytest.raises(SystemExit):  # the other model's option
        main([str(src), "--model", "ring", "--cut-diameter", "42"])
    with pytest.raises(SystemExit):
        main([str(src), "--model", "nope"])
    assert lid_main(["--model", "ring", "-o", str(tmp_path / "l.stl")]) == 2
    assert "no separate lid" in capsys.readouterr().err


@pytest.mark.parametrize("key", ["screw-lid", "cr123a"])
def test_housing_alone(key, tmp_path, capsys):
    """litho-housing: the cap's housing without the ball (disc + inner base +
    housing / battery tube), the same solid litho-cap adds, upside down on
    z = 0, closed, nothing touching the light; for any ball size."""
    from litho_sphere.caps.cli import housing_main
    from litho_sphere.caps.models import CAP_MODELS

    m = CAP_MODELS[key]
    res = m.make_housing(m.config(), 40.0, 38.4)
    rep = check_mesh(res.housing)
    assert rep.printable and all(v < 1e-3 for v in res.interference_mm3.values())
    v = res.housing.vertices
    assert v[:, 2].min() == pytest.approx(0, abs=1e-6)
    # Upside down: the disc on the bed is the cut, as wide as the thread.
    bed = v[v[:, 2] < 1e-6]
    assert np.hypot(bed[:, 0], bed[:, 1]).max() < m.config().cut_diameter / 2
    out = tmp_path / "h.stl"
    assert housing_main(["--model", key, "--diameter", "100", "-o", str(out)]) == 0
    assert "interference: none" in capsys.readouterr().out and out.is_file()
    assert housing_main(["--model", key, "--wall", "0"]) == 2
