"""Standard decorations (decorations.py), the tracked decorations/ folder and
the decoration between the photos (mapping.DecoratedField, --decoration)."""

from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from litho_sphere import SphereConfig, decorations
from litho_sphere.export import check_mesh
from litho_sphere.sphere.config import photo_configs
from litho_sphere.sphere.image import deco_fit_radius, decoration_canvas
from litho_sphere.sphere.mapping import DecoratedField, prepare_field
from litho_sphere.sphere.mesh import build_mesh

REPO = Path(__file__).resolve().parents[1]


def test_snowflake_drawing():
    img = decorations.snowflake(400)
    a = np.asarray(img, dtype=float) / 255
    assert img.mode == "L" and img.size == (400, 400)
    assert a[0, 0] == 0 and a[200, 200] == 1  # black background, white centre
    assert 0.1 < a.mean() < 0.35  # thin white lines, mostly background
    # Six-fold: mirror image and 60 deg turn look the same.
    assert np.abs(a - a[:, ::-1]).mean() < 0.01
    turned = np.asarray(img.rotate(60, resample=Image.Resampling.BICUBIC), float) / 255
    assert np.abs(a - turned).mean() < 0.03


def test_decorations_written_and_tracked(tmp_path):
    written = decorations.write_all(tmp_path)
    assert [p.name for p in written] == list(decorations.DECORATIONS)
    for p in written:  # the repo copy exists (regenerate it when a drawing changes)
        tracked = REPO / decorations.DECORATIONS_DIR / p.name
        assert tracked.is_file()
        assert Image.open(tracked).size == Image.open(p).size


def _disc(size: int = 200, radius: float = 0.4) -> np.ndarray:
    """White disc (radius x size) on black: a round drawing for the tests."""
    y, x = np.mgrid[0:size, 0:size] - (size - 1) / 2
    return (np.hypot(x, y) <= radius * size).astype(np.float32)


def _at(field, lon, lat):
    t, inside = field.sample(np.radians(90.0 - np.asarray(lat, float)),
                             np.radians(np.asarray(lon, float)) % (2 * np.pi))
    return t, inside


PLAIN = {"deco_invert": False, "deco_contrast": 1.0}  # disc white = thin, background thick


def test_decoration_between_the_copies():
    """One photo on 2 faces, 120 deg wide: the decoration fills the 60 deg
    left between the copies (on both sides), drawing centred, scaled to
    deco_size % of the circle that fits; the photo and the rest unchanged."""
    cfg = SphereConfig(faces=2, lon_span=120, resolution=0.5, **PLAIN)
    photo = np.full((90, 120), 0.5, np.float32)
    field, eff = prepare_field(photo, cfg, _disc())
    assert isinstance(field, DecoratedField) and eff == field.photo.cfg
    assert field.gaps == [(90.0, 60.0, -45.0, 45.0)]
    r = 0.9 * 30  # 90 % of the circle that fits (60 deg wide room, at the equator)
    for c in (90, 270):  # both rooms
        t, inside = _at(field, [c, c + r - 3, c - r + 3, c, c + r + 1.5], [0, 0, 0, r - 3, 0])
        assert inside.all()
        assert t[:4] == pytest.approx(cfg.min_thickness, abs=0.05)  # the disc
        assert t[4] == pytest.approx(cfg.max_thickness, abs=0.05)  # its background
        # Background up to the photo band (lower at the top: the top edge ramp).
        t, _ = _at(field, [c - 29, c + 29, c], [30, -44, 44])
        assert t[:2] == pytest.approx(cfg.max_thickness, abs=0.05)
        assert cfg.base_thickness < t[2] < cfg.base_thickness + 0.4
    t, inside = _at(field, [0, 180, 90, 90], [0, 10, 60, -60])
    assert t[:2] == pytest.approx(cfg.max_thickness - 0.5 * 2.1, abs=0.02)  # photo
    assert t[2:] == pytest.approx(cfg.base_thickness) and not inside[2:].any()
    # Default tone (contrast 0.4, invert): disc dark, background lighter than the base.
    field, _ = prepare_field(photo, SphereConfig(faces=2, lon_span=120, resolution=0.5),
                             _disc())
    t, _ = _at(field, [90, 90 + r + 1.5], [0, 0])
    assert t[0] == pytest.approx(2.7 - 0.3 * 2.1, abs=0.05)
    assert t[1] == pytest.approx(2.7 - 0.7 * 2.1, abs=0.05)


def test_decoration_round_on_the_ball_and_fits():
    """Away from the equator the room narrows (its sides are meridians): the
    circle is fitted to it, and columns scale by cos(lat), so the drawing is
    round on the ball and stays between the photos."""
    w, lat_min, lat_max = 60.0, 0.0, 60.0
    r = deco_fit_radius(w, lat_min, lat_max)
    assert 20 < r < 30
    lat_c = 30.0
    y = np.linspace(-r, r, 201)
    assert np.all(np.sqrt(r * r - y * y) <= w / 2 * np.cos(np.radians(lat_c + y)) + 1e-6)
    assert deco_fit_radius(60, -10, 10) == pytest.approx(10)  # band-limited
    canvas = decoration_canvas(_disc(), w, lat_min, lat_max,
                               SphereConfig(deco_size=100, **PLAIN))
    h, wc = canvas.shape
    rows, cols = np.nonzero(canvas > 0.5)
    lat = lat_max - rows / (h - 1) * (lat_max - lat_min)
    lon = -w / 2 + cols / (wc - 1) * w
    x = lon * np.cos(np.radians(lat))  # arc degrees on the ball
    assert np.all(np.abs(lon) <= w / 2)  # inside the room
    d = np.hypot(x, lat - lat_c)
    assert d.max() == pytest.approx(r, abs=0.6)  # round, the fitted size
    assert abs(x.min() + x.max()) < 0.6 and abs(lat.min() + lat.max() - 2 * lat_c) < 0.6


def test_decoration_between_several_photos():
    """With "Più foto" every room between two neighbours gets it, sized to
    that room; no room (photos as wide as their sector) = no decoration."""
    base = SphereConfig(resolution=0.5, **PLAIN)
    cfgs = photo_configs(base, [{"lon_span": 120}, {"lon_span": 90, "lat_max": 30}])
    photos = [np.full((60, 80), 0.5, np.float32)] * 2
    field, _ = prepare_field(photos, cfgs, _disc())
    assert field.gaps == [(97.5, 75.0, -45.0, 45.0), (262.5, 75.0, -45.0, 45.0)]
    for c in (97.5, 262.5):
        t, inside = _at(field, [c, c + 0.9 * 37.5 + 1.5], [0, 0])
        assert inside.all() and t == pytest.approx([0.6, 2.7], abs=0.05)
    t, _ = _at(field, [0, 180], [0, 0])
    assert t == pytest.approx(2.7 - 0.5 * 2.1, abs=0.02)
    mesh = build_mesh(*prepare_field(photos, photo_configs(
        SphereConfig(resolution=1.0), [{"lon_span": 120}, {"lon_span": 90}]), _disc()))
    assert check_mesh(mesh).printable
    full = SphereConfig(resolution=1.0)  # 180 deg on 2 faces: the photo fills the ball
    field, _ = prepare_field(photos[0], full, _disc())
    plain, _ = prepare_field(photos[0], full)
    assert field.gaps == []
    theta, phi = np.radians(np.linspace(10, 170, 50)), np.radians(np.linspace(0, 359, 50))
    assert np.array_equal(field.sample(theta, phi)[0], plain.sample(theta, phi)[0])


def test_decoration_blend():
    """deco_blend: the room's background starts from the photo's real edge
    (no step, following its tone along the edge) and turns into the
    decoration's background further in; the drawing stays; deco_edge_fade is
    ignored and the photos lose their own fade on the sides facing a room
    (not at the top / bottom); the field passed in is left as it is."""
    photo = np.repeat(np.linspace(0.2, 0.8, 90, dtype=np.float32)[:, None], 120, axis=1)
    cfg = SphereConfig(faces=2, lon_span=120, resolution=0.5, deco_blend=True, **PLAIN)
    field, _ = prepare_field(photo, cfg, _disc())
    lats = [-30, 0, 30]
    for c in (90, 270):
        for sign in (-1, 1):  # the room's two sides: photo side, room side
            edge = c + sign * 30
            p, ins_p = _at(field, [edge + sign * 0.2] * 3, lats)
            r, ins_r = _at(field, [edge - sign * 0.2] * 3, lats)
            assert ins_p.all() and ins_r.all()
            assert r == pytest.approx(p, abs=0.08)  # no step (a slope: 0.4 deg apart)
            assert p[2] > p[1] + 0.3 > p[0] + 0.6  # follows the edge's tone
        t, _ = _at(field, [c, c - 29.4, c], [0, 40, 40])
        assert t[0] == pytest.approx(cfg.min_thickness, abs=0.05)  # the disc
        side = _at(field, [c - 30.6], [40])[0][0]
        # middle (~2 x the reach from both sides): mostly the background
        assert abs(t[2] - cfg.max_thickness) < 0.4 * abs(side - cfg.max_thickness)
    plain, _ = prepare_field(photo, replace(cfg, deco_blend=False), _disc())
    p, r = _at(plain, [59.4, 60.6], [0, 0])[0]
    assert r - p > 1.0  # without: a step to the decoration's background
    faded, _ = prepare_field(photo, replace(cfg, deco_edge_fade=5), _disc())
    theta, phi = np.radians(np.linspace(46, 134, 60)), np.radians(np.linspace(60, 120, 60))
    assert np.array_equal(faded(theta, phi), field(theta, phi))
    # The photo's own fade: off on the sides facing the room, kept at the top.
    vign = replace(cfg, edge_fade=5)
    blended, _ = prepare_field(photo, vign, _disc())
    no_fade, _ = prepare_field(photo, replace(cfg, edge_fade=0), _disc())
    assert _at(blended, [59.7], [0])[0] == pytest.approx(_at(no_fade, [59.7], [0])[0])
    t, _ = _at(blended, [0], [44.8])
    assert t[0] < _at(no_fade, [0], [44.8])[0][0] - 0.5
    single, _ = prepare_field(photo, vign)
    deco = DecoratedField(single, _disc())
    assert single.fade_sides == (True, True) and deco.photo.fade_sides == (False, False)
    # Several photos: only the sides next to a room (photo 2 and 0 touch).
    cfgs = photo_configs(replace(cfg, resolution=1.0),
                         [{"lon_span": 120}, {"lon_span": 100}, {"lon_span": 120}])
    field, eff = prepare_field([photo] * 3, cfgs, _disc())
    assert [g[1] for g in field.gaps] == [10, 10]
    assert [f.fade_sides for f in field.photo.fields] == [(True, False), (False, False),
                                                           (False, True)]
    assert check_mesh(build_mesh(field, eff)).printable


def test_decorated_ball_printable():
    cfg = SphereConfig(faces=3, lon_span=80, resolution=1.0, lat_max=50)
    field, eff = prepare_field(np.full((60, 80), 0.3, np.float32), cfg,
                               np.asarray(decorations.snowflake(300), np.float32) / 255)
    assert len(field.gaps) == 1 and field.gaps[0][1] == pytest.approx(40)
    assert check_mesh(build_mesh(field, eff)).printable


def test_cli_decoration(tmp_path, capsys):
    from litho_sphere.sphere.cli import main

    a, deco = tmp_path / "a.png", tmp_path / "d.png"
    Image.fromarray(np.full((40, 60), 128, np.uint8)).save(a)
    Image.fromarray((_disc() * 255).astype(np.uint8)).save(deco)
    out = tmp_path / "x.stl"
    args = [str(a), "--resolution", "2", "-o", str(out), "--decoration", str(deco)]
    assert main([*args, "--lon-span", "120", "--deco-size", "70", "--no-deco-invert"]) == 0
    text = capsys.readouterr().out
    assert out.is_file() and "between the photos (60.0 deg wide), size 70 %\n" in text
    assert main([*args, "--lon-span", "120", "--deco-blend"]) == 0
    assert "size 90 %, blended into the photos" in capsys.readouterr().out
    assert main(args) == 0  # no room: made anyway, with a warning
    assert "decoration not used" in capsys.readouterr().err
    assert main([*args[:-1], str(tmp_path / "none.png")]) == 2
    assert main([*args, "--deco-size", "0"]) == 2
