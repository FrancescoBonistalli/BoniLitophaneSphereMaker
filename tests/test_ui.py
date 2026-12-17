import os
import subprocess
from pathlib import Path

import numpy as np
import pytest

from litho_sphere import SphereConfig
from litho_sphere.config import load_defaults
from litho_sphere.light_cap import CapConfig
from litho_sphere.preview import BACKGROUND, LID_TOP, PreviewRenderer, analyse, icon, render
from litho_sphere.ui import (build_jobs, list_photos, list_presets, load_preset, preset_path,
                             save_preset)


def test_preview_orientation_and_cap():
    """Photo dark on the left, light on the right: the front view shows it the
    same way (not mirrored, like the mesh); the lid sits on top."""
    photo = np.tile(np.linspace(0, 1, 200, dtype=np.float32), (100, 1))
    cfg = SphereConfig(faces=1, lon_span=120, lat_min=-30, lat_max=30, fit="stretch")
    img, info = render(photo, cfg, CapConfig(), size=300, view_elev=0)
    a = np.asarray(img).astype(float)
    row = a[150, :, 0]  # equator
    assert row[110] < row[190]  # left darker than right
    assert tuple(a[2, 2]) == BACKGROUND
    assert info.cut_lat == pytest.approx(60, abs=0.1) and info.warnings == []
    assert info.triangles > 0
    # Seen from the side the top of the lid is a line; seen from above, a lid
    # coloured ellipse sits above the ball.
    img, _ = render(photo, cfg, CapConfig(), size=300, view_elev=40)
    a = np.asarray(img)
    assert (np.all(a[:110] == LID_TOP, axis=-1)).sum() > 500


def test_preview_cache_matches_fresh_render():
    """Frames from a reused renderer (cached texture / per-pixel geometry)
    equal a render from scratch, also after changing view and parameters."""
    rng = np.random.default_rng(1)
    photo = rng.random((80, 120)).astype(np.float32)
    r = PreviewRenderer()
    cfg, cap = SphereConfig(faces=3, lon_span=100, lat_max=58), CapConfig()
    for cfg_, lon, elev in [(cfg, 0, 15), (cfg, 47, 15), (cfg, -130, 33),
                            (SphereConfig(lat_min=-20), 10, 33), (cfg, 10, 0),
                            (cfg, 80, -30), (cfg, 80, -60)]:
        a, ia = r.render(photo, cfg_, cap, size=200, view_lon=lon, view_elev=elev)
        b, ib = render(photo, cfg_, cap, size=200, view_lon=lon, view_elev=elev)
        assert np.array_equal(np.asarray(a), np.asarray(b)) and ia.warnings == ib.warnings


def test_preview_without_cap_and_errors():
    photo = np.ones((10, 10), dtype=np.float32)
    img, info = render(photo, SphereConfig(), None, size=120)
    assert img.size == (120, 120) and info.cut_lat is None
    with pytest.raises(ValueError):
        render(photo, SphereConfig(), CapConfig(cut_diameter=79), size=120)
    assert icon(64).mode == "RGBA"


def test_preview_warnings_match_cap_rules():
    cfg = SphereConfig(lat_max=70)
    w = analyse(cfg, cfg, CapConfig()).warnings
    assert len(w) == 1 and "tagliata via" in w[0]
    cfg = SphereConfig(lat_max=57)
    w = analyse(cfg, cfg, CapConfig()).warnings
    assert len(w) == 1 and "tagliata" not in w[0] and "coperta" in w[0]


def test_jobs_options(tmp_path):
    defaults = load_defaults()
    cap = {f: getattr(CapConfig(), f) for f in CapConfig.__dataclass_fields__}
    jobs = build_jobs(Path("p.jpg"), "x", dict(defaults), cap, True, tmp_path)
    assert [j.title for j in jobs] == ["Palla", "Tappo", "Coperchio"]
    assert jobs[0].argv[-3:] == ["p.jpg", "-o", str(tmp_path / "x.stl")]  # only defaults
    assert jobs[1].argv[-1] == "--flip"
    assert jobs[2].output == tmp_path / "lid.stl"  # standard lid

    jobs = build_jobs(Path("p.jpg"), "x", {**defaults, "lat_max": 60.0, "invert": True},
                      {**cap, "cut_diameter": 42.0, "neck_hole_diameter": 14.0}, False,
                      tmp_path)
    assert jobs[0].argv[-3:] == ["--lat-max", "60", "--invert"]
    assert "--cut-diameter" in jobs[1].argv and "--neck-hole-diameter" not in jobs[1].argv
    assert "--flip" not in jobs[1].argv
    assert jobs[2].argv[-6:] == ["-o", str(tmp_path / "x_lid.stl"), "--cut-diameter", "42",
                                 "--neck-hole-diameter", "14"]
    assert len(build_jobs(Path("p.jpg"), "x", defaults, None, False, tmp_path)) == 1
    jobs = build_jobs(Path("p.jpg"), "x", {**defaults, "pan_y": -30.0}, None, False, tmp_path)
    assert jobs[0].argv[-2:] == ["--pan-y", "-30"]


def test_jobs_run(tmp_path):
    """The commands Generate runs work (coarse ball)."""
    from PIL import Image

    photo = tmp_path / "photos" / "a b.png"
    photo.parent.mkdir()
    Image.fromarray((np.random.default_rng(0).random((40, 60)) * 255).astype(np.uint8)).save(photo)
    assert list_photos(photo.parent) == [photo]
    cap = {f: getattr(CapConfig(), f) for f in CapConfig.__dataclass_fields__}
    jobs = build_jobs(photo, "a b", {**load_defaults(), "resolution": 1.0}, cap, True,
                      tmp_path / "output")
    for job in jobs:
        r = subprocess.run(job.argv, capture_output=True, text=True, cwd=tmp_path)
        assert r.returncode == 0, r.stdout + r.stderr
        assert job.output.is_file()


def test_presets_roundtrip(tmp_path):
    sphere = {**load_defaults(), "lat_max": 50.0, "faces": 3, "lon_span": 100.0, "fit": "contain", "invert": True}
    cap = {f: getattr(CapConfig(), f) for f in CapConfig.__dataclass_fields__}
    path = preset_path(tmp_path / "presets", ' palla "80" ')
    assert path.name == 'palla "80".toml'
    save_preset(path, sphere, cap, {"use_cap": False, "flip": True, "keep_ball": False})
    assert list_presets(tmp_path / "presets") == ['palla "80"']
    data = load_preset(path)
    assert data["sphere"] == sphere and data["cap"] == cap
    assert data["options"] == {"use_cap": False, "flip": True, "keep_ball": False}
    SphereConfig(**data["sphere"]), CapConfig(**data["cap"])  # loads back as configs
    for bad in ("", "a/b", ".x"):
        with pytest.raises(ValueError):
            preset_path(tmp_path, bad)
    path.write_text("not = [toml")
    with pytest.raises(ValueError):
        load_preset(path)
    assert list_presets(tmp_path / "nothing") == []


def test_desktop_entry(tmp_path):
    from litho_sphere import desktop

    exe, work = Path("/opt/my apps/litho-ui"), tmp_path / "my balls"
    files = desktop.install(exe, work, home=tmp_path)
    entry, icon_file = desktop.paths(tmp_path)
    assert files == [entry, icon_file] and icon_file.stat().st_size > 1000
    text = entry.read_text()
    assert f'Exec="/opt/my apps/litho-ui" --workdir "{work}"' in text
    assert f"Icon={icon_file}" in text and "Terminal=false" in text
    assert desktop.uninstall(home=tmp_path) == [entry, icon_file]
    assert not entry.exists() and not icon_file.exists()


@pytest.mark.skipif(not os.environ.get("DISPLAY") and not os.environ.get("WAYLAND_DISPLAY"),
                    reason="no display")
def test_window_opens(tmp_path, monkeypatch):
    tk = pytest.importorskip("tkinter")
    from tkinter import font as tkfont
    from tkinter import simpledialog as ui_simpledialog

    from litho_sphere import ui

    seen = {}

    def mainloop(self, n=0):
        app = self.app
        app.update_preview()
        seen["image"] = app._tkimg is not None
        app.params["lat_max"].var.set("70")
        app.update_preview()
        seen["warn"] = app.warn.get()
        # Named settings: save, change things, load back.
        monkeypatch.setattr(ui_simpledialog, "askstring", lambda *a, **k: "prova")
        app.cap_params["cut_diameter"].var.set("42")
        app.save_preset()
        app.reset()
        app.cap_params["cut_diameter"].var.set("40")
        app.use_cap.set(False)
        seen["flip_off"] = str(app.flip_check["state"])
        app.load_preset("prova")
        seen["flip_on"] = str(app.flip_check["state"])
        seen["hidden"] = [str(t) for t in app.notebook.tabs()
                          if app.notebook.tab(t, "state") == "hidden"] == [
            str(w) for w in app.adv_pages]
        seen["note"] = app.adv_note.get()  # cut_diameter 42 loaded while hidden
        app.advanced.set(True)
        app.show_advanced()
        seen["shown"] = all(app.notebook.tab(t, "state") == "normal"
                            for t in app.notebook.tabs()) and app.adv_note.get() == ""
        seen["preset"] = (app.params["lat_max"].var.get(), app.cap_params["cut_diameter"].var.get(),
                          app.use_cap.get(), list(app.preset_box["values"]))
        app.params["diameter"].var.set("abc")
        app.update_preview()
        seen["bad"] = app.warn.get()
        app.nudge("pan_x", ui.PAN_STEP)
        app.nudge("pan_y", -ui.PAN_STEP)
        seen["pan"] = (app.params["pan_x"].get(), app.params["pan_y"].get())
        app.center_photo()
        seen["pan"] += (app.params["pan_x"].get(),)
        app.params["diameter"].reset()
        before = tkfont.nametofont("TkDefaultFont").cget("size")
        app.set_ui_scale(1.25)
        seen["scale"] = (abs(tkfont.nametofont("TkDefaultFont").cget("size")) /
                         abs(before), ui.load_ui_scale())
        app.set_ui_scale(0.75)
        app.update_preview()
        seen["small"] = (app._tkimg.width(), app.full_size, app.ui_scale.get())
        app.set_ui_scale(1.0)
        app.view_lon.set(100)
        app.view_elev.set(50)
        app.reset_view()
        seen["view"] = (app.view_lon.get(), app.view_elev.get())
        self.destroy()

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setattr(tk.Tk, "mainloop", mainloop)
    try:
        ui.run_gui(tmp_path)  # no photos/: placeholder ball
    except tk.TclError as e:
        pytest.skip(f"no usable display: {e}")
    assert seen["image"] and "tagliata via" in seen["warn"] and "non è un numero" in seen["bad"]
    assert seen["view"] == (ui.VIEW_LON, ui.VIEW_ELEV)
    assert seen["scale"][0] == pytest.approx(1.25, abs=0.1) and seen["scale"][1] == 1.25
    w, full, label = seen["small"]
    assert w == round(full * 0.75) and label == "75%"
    assert ui.load_ui_scale() == 1.0  # last choice saved
    assert seen["pan"] == (ui.PAN_STEP, -ui.PAN_STEP, 0.0)
    assert (seen["flip_off"], seen["flip_on"]) == ("disabled", "normal")
    assert seen["hidden"] and seen["note"] and seen["shown"]
    assert seen["preset"] == ("70", "42", True, ["prova"])
    assert (tmp_path / "presets" / "prova.toml").is_file()
    assert ui.load_ui_setting("advanced", False) is True  # last choice saved

    def mainloop_again(self):  # next start: "Avanzate" restored, tabs shown
        app = self.app
        seen["restart"] = (app.advanced.get(),
                           all(app.notebook.tab(t, "state") == "normal"
                               for t in app.notebook.tabs()))
        self.destroy()

    monkeypatch.setattr(tk.Tk, "mainloop", mainloop_again)
    ui.run_gui(tmp_path)
    assert seen["restart"] == (True, True)
