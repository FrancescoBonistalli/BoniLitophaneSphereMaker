import numpy as np
import pytest

from litho_sphere import SphereConfig, build_sphere
from litho_sphere.export import check_mesh


def gradient(h: int = 40, w: int = 160) -> np.ndarray:
    return np.tile(np.linspace(0, 1, w, dtype=np.float32), (h, 1))


@pytest.mark.parametrize("relief_side", ["outer", "inner"])
def test_mesh_is_printable(relief_side):
    cfg = SphereConfig(
        diameter=60,
        resolution=2.0,
        relief_side=relief_side,
    )
    report = check_mesh(build_sphere(gradient(), cfg))
    assert report.watertight
    assert report.winding_consistent
    assert report.volume_mm3 > 0


def test_thickness_range_respected():
    cfg = SphereConfig(diameter=60, resolution=2.0, lat_min=-89, lat_max=89)
    mesh = build_sphere(gradient(), cfg)
    r = np.linalg.norm(mesh.vertices, axis=1)
    r_in = cfg.radius - cfg.base_thickness  # smooth inside
    outer = r[r > r_in + 1e-6]
    assert outer.min() >= r_in + cfg.min_thickness - 1e-6
    assert outer.max() <= r_in + cfg.max_thickness + 1e-6


@pytest.mark.parametrize("relief_side", ["outer", "inner"])
def test_relief_goes_both_ways_from_base(relief_side):
    """Plain ball = base wall at `diameter`; white is thinner, black thicker."""
    from litho_sphere.sphere.mapping import ThicknessField

    img = np.zeros((40, 160), dtype=np.float32)
    img[:, 80:] = 1.0  # left black, right white
    cfg = SphereConfig(diameter=60, resolution=1.0, lon_span=90, relief_side=relief_side)
    mesh = build_sphere(img, cfg)
    field = ThicknessField(img, cfg)
    eq = np.array([np.pi / 2] * 3)
    t_black, t_white, t_plain = field(eq, np.radians([-30.0, 30.0, 90.0]))
    assert t_white == pytest.approx(cfg.min_thickness)
    assert t_black == pytest.approx(cfg.max_thickness)
    assert t_plain == pytest.approx(cfg.base_thickness)
    assert t_white < t_plain < t_black
    # The plain ball surface sits exactly on the nominal diameter.
    r = np.linalg.norm(mesh.vertices, axis=1)
    assert np.isclose(r, cfg.radius, atol=1e-6).any()
    if relief_side == "outer":
        r_in = cfg.radius - cfg.base_thickness
        assert r.max() == pytest.approx(r_in + cfg.max_thickness, abs=0.01)


def _print_profile(cfg: SphereConfig, img: np.ndarray):
    """Outer surface along a meridian from lat 60 down to the equator, in the
    print orientation (upside down): angle of each step above horizontal."""
    from litho_sphere.sphere.mapping import ThicknessField

    lat = np.linspace(60, 0, 6001)
    t = ThicknessField(img, cfg)(np.radians(90 - lat), np.zeros_like(lat))
    r = cfg.radius - cfg.base_thickness + t
    x, z = r * np.cos(np.radians(lat)), -r * np.sin(np.radians(lat))
    return lat[1:], np.degrees(np.arctan2(np.diff(z), np.diff(x))), t


@pytest.mark.parametrize("lat_max,angle", [(45, 30), (45, 0), (30, 15), (55, 25)])
def test_top_edge_ramp_prints_upside_down(lat_max, angle, monkeypatch):
    """Black relief at the photo's top edge rises as a ramp: printed upside
    down the outer surface always goes up, at least `top_edge_angle` above
    horizontal (a step would point down into the air: strands)."""
    black = np.zeros((40, 80), dtype=np.float32)
    cfg = SphereConfig(lat_max=lat_max, lat_min=-30, top_edge_angle=angle)
    lat, ang, t = _print_profile(cfg, black)
    near = lat < lat_max + 2  # the plain wall above it is the ball's own slope
    assert ang[near].min() >= angle - 0.01
    assert t[np.argmin(abs(lat - lat_max))] == pytest.approx(cfg.base_thickness, abs=0.01)
    assert t[np.argmin(abs(lat - (lat_max - 10)))] == pytest.approx(cfg.max_thickness)
    # Without the ramp the relief steps out radially: downwards when printing.
    from litho_sphere.sphere import mapping

    monkeypatch.setattr(mapping, "top_edge_slope", lambda cfg: None)
    assert _print_profile(cfg, black)[1][near].min() < -lat_max + 1


def test_top_edge_ramp_only_where_needed():
    """White (carved) areas, the inner relief and a top edge in the lower
    half need no ramp: the photo is untouched there."""
    from litho_sphere.sphere.mapping import ThicknessField, top_edge_slope

    white = np.ones((40, 80), dtype=np.float32)
    edge = np.radians([90 - 44.9])
    cfg = SphereConfig(lat_max=45, lat_min=-30)
    assert ThicknessField(white, cfg)(edge, edge * 0)[0] == pytest.approx(cfg.min_thickness)
    assert top_edge_slope(SphereConfig(relief_side="inner")) is None
    assert top_edge_slope(SphereConfig(lat_min=-80, lat_max=-40, top_edge_angle=30)) is None
    assert top_edge_slope(SphereConfig(lat_max=45, top_edge_angle=0)) == pytest.approx(1.0)
    report = check_mesh(build_sphere(np.zeros((40, 160), np.float32),
                                     SphereConfig(diameter=60, resolution=1.0)))
    assert report.printable


def test_edge_fade_white_vignette():
    """edge_fade: inside the photo's 4 edges the wall fades smoothly to white
    (min_thickness) over edge_fade mm measured on the ball; deeper in, and
    with 0, the photo is untouched; sides meeting the next copy don't fade;
    edge_fade_tone = the grey it fades to instead of white; per photo with several photos; the mesh stays printable."""
    from dataclasses import replace

    from litho_sphere.sphere.config import photo_configs
    from litho_sphere.sphere.mapping import ThicknessField, prepare_field
    from litho_sphere.sphere.mesh import build_mesh

    black = np.zeros((40, 80), dtype=np.float32)
    cfg = SphereConfig(lon_span=120, lat_max=30, lat_min=-30, edge_fade=4,
                       top_edge_angle=0, resolution=0.5)
    f = ThicknessField(black, cfg)
    r = cfg.radius
    lo, hi = cfg.min_thickness, cfg.max_thickness

    def at(lat, lon):
        return f(np.radians(90 - np.asarray(lat, float)), np.radians(np.asarray(lon, float)))

    deg = np.degrees(4 / r)  # edge_fade in degrees at the equator
    np.testing.assert_allclose(at([0, 0], [60 - 1e-9, -60 + 1e-9]), lo, atol=1e-5)  # sides
    np.testing.assert_allclose(at([30 - 1e-9, -30 + 1e-9], [0, 0]), lo, atol=1e-5)  # top, bottom
    np.testing.assert_allclose(at([0, 0, 20], [60 - deg, 0, 0]), hi, atol=1e-6)
    mid = at([0], [60 - deg / 2])[0]
    assert mid == pytest.approx((lo + hi) / 2, abs=1e-6)  # smoothstep half way
    ramp = at(np.zeros(20), 60 - np.linspace(0, deg, 20))
    assert (np.diff(ramp) >= -1e-9).all()  # rises without steps
    # Measured on the ball: at lat 20 the sides are cos(20) closer in degrees.
    side = np.degrees(4 / (r * np.cos(np.radians(20))))
    assert at([20], [60 - side])[0] == pytest.approx(hi, abs=1e-3)
    # Off: same as before; the photo filling its face: no fade on the sides.
    plain = ThicknessField(black, SphereConfig(lon_span=120, lat_max=30, lat_min=-30))
    assert plain(np.radians([90]), np.radians([60]))[0] == pytest.approx(hi)
    full = ThicknessField(black, SphereConfig(lon_span=180, edge_fade=4))
    assert full(np.radians([90, 90]), np.radians([90, 89]))[0] == pytest.approx(hi)
    with pytest.raises(ValueError):
        SphereConfig(edge_fade=-1)
    # edge_fade_tone: the edge fades to that grey instead of pure white
    # (100 = black: a black photo stays flat; a white one darkens at the edge).
    for img, tone, edge, deep in ((black, 50, (lo + hi) / 2, hi), (black, 100, hi, hi),
                                  (black + 1, 50, (lo + hi) / 2, lo)):
        g = ThicknessField(img, replace(cfg, edge_fade_tone=tone))
        t = g(np.radians([90, 90, 70]), np.radians([60 - 1e-9, 60 - deg / 2, 0]))
        assert t[0] == pytest.approx(edge, abs=1e-5) and t[2] == pytest.approx(deep, abs=1e-6)
        assert t[1] == pytest.approx((edge + deep) / 2, abs=1e-5)
    for bad in (-1, 101):
        with pytest.raises(ValueError):
            SphereConfig(edge_fade_tone=bad)
        with pytest.raises(ValueError):
            SphereConfig(deco_edge_fade_tone=bad)

    # Several photos: each its own; the decoration between them never fades.
    cfgs = photo_configs(SphereConfig(diameter=60, resolution=1.0, lat_max=30),
                         [{"edge_fade": 3, "lon_span": 150}, {"lon_span": 150}])
    field, _ = prepare_field([black, black], cfgs)
    t = field(np.full(2, np.pi / 2), np.radians([74.99, 254.99]))  # right edges
    assert t[0] == pytest.approx(lo, abs=1e-3) and t[1] == pytest.approx(hi)
    deco, _ = prepare_field([black, black], cfgs, np.zeros((20, 20), np.float32))
    t, inside = deco.sample(np.full(2, np.pi / 2), np.radians([77, 90]))
    assert inside.all() and t[0] == pytest.approx(t[1])  # deco background flat
    # Its own fade (deco_edge_fade): white at the room's edges, flat inside.
    cfgs = [replace(c, deco_edge_fade=3) for c in cfgs]
    deco, eff = prepare_field([black, black], cfgs, np.zeros((20, 20), np.float32))
    t = deco(np.full(3, np.pi / 2), np.radians([75.01, 90, 104.99]))
    assert t[0] == pytest.approx(lo, abs=1e-2) and t[2] == pytest.approx(lo, abs=1e-2)
    assert t[1] > lo + 0.5
    # ... to its own grey (deco_edge_fade_tone), the photo keeps its own.
    gcfgs = [replace(c, deco_edge_fade_tone=100, edge_fade_tone=0) for c in cfgs]
    grey, _ = prepare_field([black, black], gcfgs, np.zeros((20, 20), np.float32))
    assert grey(np.full(1, np.pi / 2), np.radians([75.01]))[0] == pytest.approx(hi, abs=1e-2)
    assert check_mesh(build_mesh(deco, eff)).printable
    assert check_mesh(build_sphere([black, black], cfgs)).printable


def test_invalid_config_rejected():
    with pytest.raises(ValueError):
        SphereConfig(min_thickness=3, max_thickness=1)
    with pytest.raises(ValueError):
        SphereConfig(lat_min=30, lat_max=10)


def test_image_not_mirrored_from_outside():
    """Left half black, right half white: seen from outside at lon_center
    (phi = 0, looking at the centre with z up) the viewer's right is
    increasing phi and must be thin."""
    from litho_sphere.sphere.mapping import ThicknessField

    img = np.zeros((40, 160), dtype=np.float32)
    img[:, 80:] = 1.0
    cfg = SphereConfig(diameter=60, resolution=1.0, lon_span=90)
    field = ThicknessField(img, cfg)
    lon = np.arange(360.0)
    t = field(np.full_like(lon, np.pi / 2), np.radians(lon))
    right = t[(lon > 10) & (lon < 40)]  # +y side
    left = t[(lon > 320) & (lon < 350)]  # -y side
    assert right.max() == pytest.approx(cfg.min_thickness)
    assert left.min() == pytest.approx(cfg.max_thickness)


def test_photo_faces_the_front_in_the_stl():
    """The face at lon_center (the GUI's start view) points to -y, the front
    view of slicers/viewers, not mirrored (viewer's right = +x); the print
    orientation (flip, upside down) keeps it in front."""
    from litho_sphere.caps.screw_lid.light_cap import flip_for_printing

    img = np.zeros((40, 160), dtype=np.float32)
    img[:, 80:] = 1.0  # left half black = stands out
    cfg = SphereConfig(diameter=60, resolution=1.0, faces=1, lon_span=90)
    mesh = build_sphere(img, cfg)
    for m, right in ((mesh, 1.0), (flip_for_printing(mesh), -1.0)):
        v = m.vertices - [0.0, 0.0, m.vertices[:, 2].max() - cfg.radius
                          if m is not mesh else 0.0]
        black = v[np.linalg.norm(v, axis=1) > cfg.radius + 0.3]
        assert len(black) > 50
        assert (black[:, 1] < 0).all() and black[:, 1].mean() < -0.5 * cfg.radius  # front
        assert (black[:, 0] * right < 0.5).all()  # viewer's left (upright)
        assert black[:, 0].mean() * right < -3


@pytest.mark.parametrize(
    "kw",
    [
        dict(lon_span=120, lon_center=45),  # partial wrap
        dict(faces=1, lon_span=360),  # single full-wrap copy
        dict(faces=3, lon_span=90, lon_center=30),
        dict(lat_min=-90, lat_max=90, fit="stretch"),  # image reaches the poles
        dict(lat_min=-89, lat_max=10),  # band next to a pole
        dict(resolution=0.7, smooth_resolution=3.0),  # big fine/coarse ratio
    ],
)
def test_mesh_is_printable_more_layouts(kw):
    cfg = SphereConfig(**{"diameter": 60, "resolution": 1.5, **kw})
    report = check_mesh(build_sphere(gradient(), cfg))
    assert report.printable, report


def test_no_slivers_at_poles():
    """Ring vertex counts shrink near the poles, so edges never collapse."""
    cfg = SphereConfig(diameter=60, resolution=1.0)
    mesh = build_sphere(gradient(), cfg)
    assert mesh.edges_unique_length.min() > 0.2 * cfg.resolution


@pytest.mark.parametrize("faces", [1, 2, 3])
def test_full_wrap_seam_blends(faces):
    """When the photo fills its face, left and right edges meet without a jump."""
    from litho_sphere.sphere.mapping import ThicknessField

    img = np.full((20, 100), 0.5, dtype=np.float32)
    img[:, 0] = 0.0
    img[:, -1] = 1.0
    cfg = SphereConfig(diameter=60, resolution=1.0, faces=faces, lon_span=360 / faces)
    field = ThicknessField(img, cfg)
    seam_phi = np.radians(cfg.lon_center + cfg.sector / 2)  # edges meet here
    t = field(np.array([np.pi / 2]), np.array([seam_phi]))
    mid = (cfg.min_thickness + cfg.max_thickness) / 2
    assert t[0] == pytest.approx(mid, abs=0.05)


def test_transparent_png_is_white(tmp_path):
    from PIL import Image

    from litho_sphere.sphere.image import load_grayscale

    p = tmp_path / "a.png"
    Image.new("RGBA", (4, 4), (0, 0, 0, 0)).save(p)
    assert load_grayscale(p).min() == pytest.approx(1.0)


@pytest.mark.parametrize("faces", [2, 3])
def test_photo_repeated_on_every_face(faces):
    """Each face carries an identical copy, readable from outside."""
    from litho_sphere.sphere.mapping import ThicknessField

    rng = np.random.default_rng(0)
    img = rng.random((30, 60), dtype=np.float32)
    cfg = SphereConfig(diameter=60, resolution=1.0, faces=faces, lon_span=100)
    field = ThicknessField(img, cfg)
    theta = rng.uniform(np.pi / 4, 3 * np.pi / 4, 500)
    phi = rng.uniform(0, 2 * np.pi, 500)
    t0 = field(theta, phi)
    for k in range(1, faces):
        tk = field(theta, phi + k * 2 * np.pi / faces)
        np.testing.assert_allclose(tk, t0, atol=1e-6)
    assert t0.std() > 0.1  # the photo is actually there


def test_lon_span_limited_by_faces():
    with pytest.raises(ValueError):
        SphereConfig(faces=2, lon_span=200)


@pytest.mark.parametrize(
    "shape,lon_span,lat",
    [
        ((800, 600), 67.5, (-45, 45)),  # 3:4 portrait -> narrower, full height
        ((600, 600), 90.0, (-45, 45)),  # square
        ((100, 400), 180.0, (-22.5, 22.5)),  # 4:1 panorama -> lower band
    ],
)
def test_fit_contain(shape, lon_span, lat):
    from litho_sphere.sphere.image import prepare_image

    img = np.random.default_rng(0).random(shape, dtype=np.float32)
    cfg = SphereConfig(fit="contain")
    out, eff = prepare_image(img, cfg)
    assert eff.lon_span == pytest.approx(lon_span)
    assert (eff.lat_min, eff.lat_max) == pytest.approx(lat)
    assert out.shape == shape  # nothing cropped
    assert cfg.lon_span == 180.0  # caller's config untouched


def test_fit_contain_builds_printable_mesh():
    from litho_sphere.sphere.pipeline import build_sphere_with_config

    img = np.random.default_rng(0).random((80, 60), dtype=np.float32)
    cfg = SphereConfig(diameter=60, resolution=1.5, fit="contain")
    mesh, eff = build_sphere_with_config(img, cfg)
    assert eff.lon_span == pytest.approx(67.5)
    assert check_mesh(mesh).printable


def test_detail_kept_and_no_moire():
    """Photo detail the mesh can carry keeps its contrast at the vertices;
    detail finer than the vertex spacing is filtered out, not turned into
    moire (regression: double resampling used to lose ~25% at 1.2 mm)."""
    import math

    from litho_sphere.sphere.image import prepare_image
    from litho_sphere.sphere.mapping import ThicknessField, base_count

    cfg = SphereConfig(resolution=0.3)
    n = base_count(cfg)
    span = 2 * math.pi * cfg.radius * cfg.lon_span / 360
    xs = (np.arange(3000) + 0.5) / 3000 * span
    phi = 2 * np.pi * np.arange(n) / n
    phi = phi[(np.degrees(phi) < 40) | (np.degrees(phi) > 320)]

    def contrast(period_mm: float) -> float:
        img = np.tile(0.5 + 0.5 * np.cos(2 * np.pi * xs / period_mm), (1500, 1))
        b, eff = prepare_image(img.astype(np.float32), cfg)
        t = ThicknessField(b, eff)(np.full(len(phi), np.pi / 2), phi)
        return (t.max() - t.min()) / (cfg.max_thickness - cfg.min_thickness)

    assert contrast(1.2) > 0.9  # 4x vertex spacing: kept
    assert contrast(0.35) < 0.1  # finer than 2x vertex spacing: no moire


def test_defaults_file_is_the_source():
    """Every SphereConfig default comes from defaults.toml."""
    from dataclasses import fields

    from litho_sphere.sphere.config import load_defaults

    d = load_defaults()
    cfg = SphereConfig()
    assert set(d) == {f.name for f in fields(SphereConfig)}
    for name, value in d.items():
        if name == "smooth_resolution" and not value:
            assert cfg.smooth_resolution == 4 * cfg.resolution  # 0 = auto
        else:
            assert getattr(cfg, name) == value, name


def test_fast_check_agrees_with_trimesh():
    import trimesh

    from litho_sphere.export import closed_and_consistent

    cfg = SphereConfig(diameter=60, resolution=2.0)
    good = build_sphere(gradient(), cfg)
    assert closed_and_consistent(good.faces, len(good.vertices))
    assert good.is_watertight and good.is_winding_consistent
    from litho_sphere.export import signed_volume

    assert signed_volume(good.vertices, good.faces) == pytest.approx(good.volume, rel=1e-9)

    holed = trimesh.Trimesh(good.vertices, good.faces[1:], process=False)
    assert not closed_and_consistent(holed.faces, len(holed.vertices))
    assert not holed.is_watertight

    flipped_faces = good.faces.copy()
    flipped_faces[0] = flipped_faces[0, ::-1]
    flipped = trimesh.Trimesh(good.vertices, flipped_faces, process=False)
    assert not closed_and_consistent(flipped.faces, len(flipped.vertices))
    assert not flipped.is_winding_consistent


def test_zoom_trims_borders_keeps_shape():
    from litho_sphere.sphere.image import apply_zoom, prepare_image

    img = np.zeros((300, 400), dtype=np.float32)
    img[100:200, 133:267] = 1.0  # white centre, black border
    z = apply_zoom(img, 1.5)
    assert z.shape == (200, 267)  # central 1/1.5, same 3:4 shape
    assert apply_zoom(img, 3.0).min() == 1.0  # only the centre is left

    # Same placement on the ball with or without zoom (fit=contain).
    _, eff1 = prepare_image(img, SphereConfig(fit="contain"))
    _, eff2 = prepare_image(img, SphereConfig(fit="contain", zoom=1.5))
    assert eff2.lon_span == pytest.approx(eff1.lon_span, rel=0.01)
    with pytest.raises(ValueError):
        SphereConfig(zoom=0.5)


def test_shadows_change_only_the_dark():
    """shadows: > 0 black gets lighter, < 0 the dark tones get darker; tones
    lighter than the limit don't change, their order is kept; > 0 limits the darkest wall also after the other tone
    settings. Off by default; per-photo setting."""
    from litho_sphere.sphere.config import PHOTO_KEYS
    from litho_sphere.sphere.image import adjust_tone

    b = np.linspace(0, 1, 1001, dtype=np.float32)[None, :]
    assert np.allclose(adjust_tone(b, SphereConfig()), b, atol=1e-6)
    out = adjust_tone(b, SphereConfig(shadows=50))[0]
    assert out[0] == pytest.approx(0.2)
    assert np.allclose(out[500:], b[0, 500:], atol=1e-6)
    assert (np.diff(out) > 0).all()
    for kw in ({"contrast": 2.0}, {"gamma": 2.0}, {"invert": True}):
        assert adjust_tone(b, SphereConfig(shadows=50, **kw)).min() == pytest.approx(0.2)
    assert adjust_tone(b, SphereConfig(shadows=100)).max() == pytest.approx(1.0)
    for amount in (-50, -100):
        out = adjust_tone(b, SphereConfig(shadows=amount))[0]
        n = -amount * 10
        assert out[0] == 0 and (out[1:n] < b[0, 1:n]).all()
        assert np.allclose(out[n:], b[0, n:], atol=1e-6)
        assert (np.diff(out) > 0).all()
    assert "shadows" in PHOTO_KEYS
    for bad in (-101, 101):
        with pytest.raises(ValueError):
            SphereConfig(shadows=bad)


def test_pan_moves_kept_window():
    from litho_sphere.sphere.image import (
        apply_zoom,
        crop_window,
        fit_to_region,
        pan_room,
        prepare_image,
    )

    img = np.tile(np.linspace(0, 1, 400, dtype=np.float32), (300, 1))  # dark left
    # Centred by default: same as the old zoom + centre crop.
    out, _ = prepare_image(img, SphereConfig(zoom=1.5, fit="stretch"))
    assert np.allclose(out, apply_zoom(img, 1.5))
    for h, w in ((301, 400), (300, 401), (299, 777)):
        for fit in ("crop", "stretch"):
            cfg = SphereConfig(zoom=1.3, fit=fit)
            y0, x0, r, c = crop_window(h, w, cfg)
            ref = fit_to_region(apply_zoom(np.zeros((h, w)), 1.3), cfg).shape
            assert (r, c) == ref
            old_x = (w - round(w / 1.3)) // 2 + (round(w / 1.3) - c) // 2
            old_y = (h - round(h / 1.3)) // 2 + (round(h / 1.3) - r) // 2
            assert abs(x0 - old_x) <= 1 and abs(y0 - old_y) <= 1  # centred as before

    def kept(**kw):
        return crop_window(300, 400, SphereConfig(**kw))

    y0, x0, r, c = kept(zoom=2.0, fit="stretch", pan_x=100, pan_y=100)
    assert (x0, y0 + r) == (0, 300)  # left edge and bottom edge kept
    y0, x0, r, c = kept(zoom=2.0, fit="stretch", pan_x=-100, pan_y=-100)
    assert (x0 + c, y0) == (400, 0)  # right edge and top edge kept
    y0, x0, r, c = kept(zoom=2.0, fit="stretch", pan_x=50)
    assert x0 == 50  # (1 - 0.5) / 2 * margin 200

    # crop: 2:1 area on a 4:3 photo -> only vertical room; zoom adds both.
    assert pan_room(300, 400, SphereConfig()) == pytest.approx((0, 1 / 3), abs=0.01)
    rx, ry = pan_room(300, 400, SphereConfig(zoom=2.0))
    assert rx == pytest.approx(0.5, abs=0.01) and ry == pytest.approx(2 / 3, abs=0.01)
    # Moved right on the ball = the photo's left (dark) part is shown.
    left, _ = prepare_image(img, SphereConfig(zoom=2.0, pan_x=100))
    right, _ = prepare_image(img, SphereConfig(zoom=2.0, pan_x=-100))
    assert left.mean() < right.mean()
    with pytest.raises(ValueError):
        SphereConfig(pan_x=150)


def test_several_photos_one_sector_each():
    """Different photos around the ball: photo i fills sector i only, with its
    own settings; the mesh is printable and the top-edge ramp follows each
    photo's own top edge."""
    from litho_sphere.sphere.config import photo_configs
    from litho_sphere.sphere.mapping import MultiField, prepare_field

    black, white = np.zeros((30, 60), np.float32), np.ones((30, 60), np.float32)
    cfg = SphereConfig(diameter=60, resolution=1.0, lon_center=30)
    cfgs = photo_configs(cfg, [{}, {}, {"invert": True, "lat_max": 20}])
    assert [c.lon_center for c in cfgs] == [30, 150, 270]
    assert [c.lon_span for c in cfgs] == [120] * 3  # default 180 capped to the sector
    field, eff = prepare_field([black, white, white], cfgs)
    assert isinstance(field, MultiField)
    assert (eff.lat_min, eff.lat_max) == (-45, 45)  # band holding every photo

    eq = np.full(3, np.pi / 2)
    t, inside = field.sample(eq, np.radians([30, 150, 270]))  # sector centres
    # black -> max; white -> min; white inverted -> max
    np.testing.assert_allclose(t, [cfg.max_thickness, cfg.min_thickness, cfg.max_thickness],
                               atol=1e-3)
    assert inside.all()
    # Photo 3 ends at 20 deg: plain wall above it, photo 1 still there.
    t, inside = field.sample(np.radians([90 - 30] * 2), np.radians([30, 270]))
    assert list(inside) == [True, False] and t[1] == pytest.approx(cfg.base_thickness)
    # Sector edges: each photo's own, no wrap into itself (photo 1 is black
    # up to its right edge at 90 deg, photo 2 white right after it).
    t = field(np.full(2, np.pi / 2), np.radians([89.5, 90.5]))
    assert t[0] > t[1] + 1.5

    mesh = build_sphere([black, white, white], cfgs)
    assert check_mesh(mesh).printable


def test_several_photos_rejected():
    from litho_sphere.sphere.config import photo_configs

    with pytest.raises(ValueError, match="at least 2"):
        photo_configs(SphereConfig(), [{}])
    with pytest.raises(ValueError, match="photo 2: not a per-photo"):
        photo_configs(SphereConfig(), [{}, {"diameter": 50}])
    with pytest.raises(ValueError, match="photo 1: lon_span"):
        photo_configs(SphereConfig(), [{"lon_span": 150}, {}, {}])


def test_cli_several_photos(tmp_path, capsys):
    from PIL import Image

    from litho_sphere.sphere.cli import main

    a, b = tmp_path / "a.png", tmp_path / "b.png"
    Image.fromarray(np.zeros((40, 60), np.uint8)).save(a)
    Image.fromarray(np.full((40, 60), 255, np.uint8)).save(b)
    out = tmp_path / "x.stl"
    rc = main([str(a), str(b), "--resolution", "2", "-o", str(out),
               "--photo-param", "2", "invert=true", "--photo-param", "1", "lat-max=30",
               "--edge-fade", "2", "--photo-param", "2", "edge_fade=0"])
    text = capsys.readouterr().out
    assert rc == 0 and out.is_file()
    assert "1. " in text and "lat -45.0..30.0" in text and "2 sectors of 180 deg" in text
    for bad in (["--photo-param", "3", "zoom=2"], ["--photo-param", "1", "diameter=50"],
                ["--photo-param", "1", "invert=maybe"], ["--photo-param", "1", "zoom=x"]):
        assert main([str(a), str(b), "-o", str(out), *bad]) == 2
