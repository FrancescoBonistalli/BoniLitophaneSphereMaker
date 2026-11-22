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
    r_in = cfg.radius - cfg.max_thickness
    outer = r[r > r_in + 1e-6]
    assert outer.min() >= r_in + cfg.min_thickness - 1e-6
    assert outer.max() <= cfg.radius + 1e-6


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


def test_full_wrap_seam_blends():
    """At 360 deg the left and right image edges meet without a jump."""
    from litho_sphere.mapping import ThicknessField

    img = np.full((20, 100), 0.5, dtype=np.float32)
    img[:, 0] = 0.0
    img[:, -1] = 1.0
    cfg = SphereConfig(diameter=60, resolution=1.0)
    field = ThicknessField(img, cfg)
    seam_phi = np.radians(cfg.lon_center + 180.0)  # image edges meet here
    t = field(np.array([np.pi / 2]), np.array([seam_phi]))
    mid = (cfg.min_thickness + cfg.max_thickness) / 2
    assert t[0] == pytest.approx(mid, abs=0.05)


def test_transparent_png_is_white(tmp_path):
    from PIL import Image

    from litho_sphere.image import load_grayscale

    p = tmp_path / "a.png"
    Image.new("RGBA", (4, 4), (0, 0, 0, 0)).save(p)
    assert load_grayscale(p).min() == pytest.approx(1.0)
