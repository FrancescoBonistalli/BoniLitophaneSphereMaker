import numpy as np
import pytest

from litho_sphere import SphereConfig, build_sphere
from litho_sphere.export import check_mesh


def gradient(h: int = 40, w: int = 160) -> np.ndarray:
    return np.tile(np.linspace(0, 1, w, dtype=np.float32), (h, 1))


@pytest.mark.parametrize("relief_side", ["outer", "inner"])
@pytest.mark.parametrize(
    "top,bottom", [(0.0, 0.0), (20.0, 0.0), (0.0, 20.0), (20.0, 30.0)]
)
def test_mesh_is_printable(relief_side, top, bottom):
    cfg = SphereConfig(
        diameter=60,
        resolution=2.0,
        relief_side=relief_side,
        top_opening_diameter=top,
        bottom_opening_diameter=bottom,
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
    from litho_sphere.mapping import ThicknessField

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


def test_invalid_config_rejected():
    with pytest.raises(ValueError):
        SphereConfig(min_thickness=3, max_thickness=1)
    with pytest.raises(ValueError):
        SphereConfig(lat_min=30, lat_max=10)


def test_image_not_mirrored_from_outside():
    """Left half black, right half white: seen from outside at lon_center (+x,
    looking towards -x with z up) the viewer's right is +y and must be thin."""
    from litho_sphere.mapping import ThicknessField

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


@pytest.mark.parametrize(
    "kw",
    [
        dict(lon_span=120, lon_center=45),  # partial wrap
        dict(faces=1, lon_span=360),  # single full-wrap copy
        dict(faces=3, lon_span=90, lon_center=30),
        dict(lat_min=-90, lat_max=90, fit="stretch"),  # image reaches the poles
        dict(lat_min=-10, lat_max=80, top_opening_diameter=15),  # band next to hole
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
    from litho_sphere.mapping import ThicknessField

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

    from litho_sphere.image import load_grayscale

    p = tmp_path / "a.png"
    Image.new("RGBA", (4, 4), (0, 0, 0, 0)).save(p)
    assert load_grayscale(p).min() == pytest.approx(1.0)


@pytest.mark.parametrize("faces", [2, 3])
def test_photo_repeated_on_every_face(faces):
    """Each face carries an identical copy, readable from outside."""
    from litho_sphere.mapping import ThicknessField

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
    from litho_sphere.image import prepare_image

    img = np.random.default_rng(0).random(shape, dtype=np.float32)
    cfg = SphereConfig(fit="contain")
    out, eff = prepare_image(img, cfg)
    assert eff.lon_span == pytest.approx(lon_span)
    assert (eff.lat_min, eff.lat_max) == pytest.approx(lat)
    assert out.shape == shape  # nothing cropped
    assert cfg.lon_span == 180.0  # caller's config untouched


def test_fit_contain_builds_printable_mesh():
    from litho_sphere.pipeline import build_sphere_with_config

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

    from litho_sphere.image import prepare_image
    from litho_sphere.mapping import ThicknessField, base_count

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

    from litho_sphere.config import load_defaults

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

    cfg = SphereConfig(diameter=60, resolution=2.0, top_opening_diameter=20)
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
    from litho_sphere.image import apply_zoom, prepare_image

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
