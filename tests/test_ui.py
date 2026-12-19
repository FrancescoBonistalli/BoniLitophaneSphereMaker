import itertools
import os
import subprocess
from pathlib import Path

import numpy as np
import pytest

from litho_sphere import SphereConfig
from litho_sphere.caps.models import LID_TOP
from litho_sphere.caps.screw_lid.light_cap import CapConfig
from litho_sphere.preview import BACKGROUND, PreviewRenderer, analyse, icon, render
from litho_sphere.sphere.config import load_defaults
from litho_sphere.ui import (
    build_jobs,
    lid_job,
    list_photos,
    list_presets,
    load_preset,
    preset_path,
    save_preset,
)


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
    # With a decoration between the copies, and after it is taken away.
    deco = np.zeros((50, 50), np.float32)
    deco[20:30, 20:30] = 1
    for d in (deco, None, deco):
        a, ia = r.render(photo, cfg, cap, size=200, view_lon=60, decoration=d)
        b, ib = render(photo, cfg, cap, size=200, view_lon=60, decoration=d)
        assert np.array_equal(np.asarray(a), np.asarray(b))
        assert ia.deco_gaps == ib.deco_gaps == (None if d is None else [20.0])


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
    assert jobs[2].output == tmp_path / "lids" / "lid.stl"  # standard lid, own folder

    jobs = build_jobs(Path("p.jpg"), "x", {**defaults, "lat_max": 60.0, "invert": True},
                      {**cap, "cut_diameter": 42.0, "neck_hole_diameter": 14.0}, False,
                      tmp_path)
    assert jobs[0].argv[-3:] == ["--lat-max", "60", "--invert"]
    assert "--cut-diameter" in jobs[1].argv and "--neck-hole-diameter" not in jobs[1].argv
    assert "--flip" not in jobs[1].argv
    assert jobs[2].argv[-6:] == ["-o", str(tmp_path / "lids" / "x_lid.stl"),
                                 "--cut-diameter", "42", "--neck-hole-diameter", "14"]
    assert len(build_jobs(Path("p.jpg"), "x", defaults, None, False, tmp_path)) == 1
    jobs = build_jobs(Path("p.jpg"), "x", {**defaults, "pan_y": -30.0}, None, False, tmp_path)
    assert jobs[0].argv[-2:] == ["--pan-y", "-30"]
    # "Solo tappo": the lid job alone, the same as the third one above.
    assert lid_job("x", cap, tmp_path).output == tmp_path / "lids" / "lid.stl"
    big = {**cap, "cut_diameter": 42.0}
    jobs = build_jobs(Path("p.jpg"), "x", dict(defaults), big, True, tmp_path)
    assert lid_job("x", big, tmp_path) == jobs[2]
    # Decoration: --decoration after the photo, its deco_* options only then
    # (default-true deco_invert off = --no-deco-invert).
    deco = {**defaults, "deco_size": 70.0, "deco_invert": False}
    jobs = build_jobs(Path("p.jpg"), "x", deco, None, False, tmp_path,
                      decoration=Path("decorations/f.png"))
    assert jobs[0].argv[-8:] == ["p.jpg", "-o", str(tmp_path / "x.stl"), "--decoration",
                                 "decorations/f.png", "--deco-size", "70", "--no-deco-invert"]
    jobs = build_jobs(Path("p.jpg"), "x", deco, None, False, tmp_path)
    assert jobs[0].argv[-3:] == ["p.jpg", "-o", str(tmp_path / "x.stl")]
    jobs = build_jobs([Path("a.jpg"), Path("b.jpg")], "x", defaults, None, False, tmp_path,
                      [{}, {}], decoration=Path("d.png"))
    assert jobs[0].argv[-6:] == ["a.jpg", "b.jpg", "-o", str(tmp_path / "x.stl"),
                                 "--decoration", "d.png"]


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


def test_cap_model_picture():
    """Static section of the screw-lid model: ball + cap, light, lifted lid."""
    from litho_sphere.caps.models import LID, SCREW_LID

    img = SCREW_LID.picture(300, 180, BACKGROUND)
    a = np.asarray(img)
    assert img.size == (300, 180)
    for colour in (LID, (226, 186, 120), (120, 124, 134)):  # lid, ball + cap, light
        assert np.all(a == colour, axis=-1).sum() > 100, colour


def test_jobs_and_preview_other_model(tmp_path, ring_model):
    """Another cap model: litho-cap gets --model and its options; no lid job
    for a model without a lid; the preview cuts where the model says."""
    from conftest import RingConfig

    defaults = load_defaults()
    jobs = build_jobs(Path("p.jpg"), "x", dict(defaults), {"ring_height": 5.0}, True,
                      tmp_path, cap_model="ring")
    assert [j.title for j in jobs] == ["Palla", "Tappo"]
    assert jobs[1].argv[-5:] == ["--flip", "--model", "ring", "--ring-height", "5"]
    cfg = SphereConfig(lat_max=30)
    _, info = render(np.ones((40, 80), dtype=np.float32), cfg, RingConfig(10.0), size=120)
    assert info.cut_lat == pytest.approx(np.degrees(np.arcsin(30 / 40)))
    assert info.warnings == []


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
    assert data["photos"] == []
    # "Più foto" presets: [photo.1] … in order (10 after 9), listed apart.
    photos = [{"file": f"f{i}.jpg", "zoom": 1.0 + i / 10, "invert": i % 2 == 0}
              for i in range(1, 12)]
    multi = preset_path(tmp_path / "presets", "tante")
    save_preset(multi, sphere, cap, {}, photos)
    assert "[photo.1]\nfile = \"f1.jpg\"" in multi.read_text()
    assert load_preset(multi)["photos"] == photos
    assert list_presets(tmp_path / "presets", multi=True) == ["tante"]
    assert list_presets(tmp_path / "presets", multi=False) == ['palla "80"']
    assert list_presets(tmp_path / "presets") == ['palla "80"', "tante"]
    path.write_text("not = [toml")
    with pytest.raises(ValueError):
        load_preset(path)
    assert list_presets(tmp_path / "presets", multi=False) == ['palla "80"']  # still listed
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
        # spinbox arrows: 1 % per click (the big arrow buttons: PAN_STEP)
        seen["pan_inc"] = [float(app.params[k].widgets[0].cget("increment"))
                           for k in ("pan_x", "pan_y")]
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
    assert seen["pan_inc"] == [1.0, 1.0]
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


@pytest.mark.skipif(not os.environ.get("DISPLAY") and not os.environ.get("WAYLAND_DISPLAY"),
                    reason="no display")
def test_wheel_does_not_change_values(tmp_path, monkeypatch):
    """The mouse wheel never changes a number, a drop-down choice or the tab
    (only scrolls), so scrolling the panel can't alter settings by mistake."""
    tk = pytest.importorskip("tkinter")
    from PIL import Image

    from litho_sphere import ui

    photos = tmp_path / "photos"
    photos.mkdir()
    for name in ("a.png", "b.png", "c.png"):
        Image.fromarray(np.full((40, 60), 100, np.uint8)).save(photos / name)
    seen = {}

    def mainloop(self, n=0):
        app = self.app
        self.update_idletasks()
        spin = app.params["zoom"].widgets[0]
        before = (app.params["zoom"].var.get(), app.photo_var.get(), app.add_var.get(),
                  app.notebook.index("current"))
        for w in (spin, app.photo_box, app.add_box, app.notebook):
            for delta in (-120, 120, -120):
                w.event_generate("<MouseWheel>", delta=delta)
            for seq in ("<Button-4>", "<Button-5>"):
                w.event_generate(seq)
        self.update_idletasks()
        # ... and goes on to the panel instead: the page scrolls.
        page = spin
        while not hasattr(page, "canvas"):
            page = page.master
        page.event_generate("<Enter>")  # the wheel now scrolls this page
        page.canvas.yview_moveto(0)
        spin.event_generate("<MouseWheel>", delta=-120)
        seen["scrolled"] = page.canvas.yview()[0] > 0
        self.update_idletasks()
        seen["values"] = before, (app.params["zoom"].var.get(), app.photo_var.get(),
                                  app.add_var.get(), app.notebook.index("current"))
        self.destroy()

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setattr(tk.Tk, "mainloop", mainloop)
    try:
        ui.run_gui(tmp_path)
    except tk.TclError as e:
        pytest.skip(f"no usable display: {e}")
    before, after = seen["values"]
    assert after == before and seen["scrolled"]


def test_collapsible_panels(tmp_path, monkeypatch):
    """"Decorazione", "Tappo luce" and "Genera" reduce to their title row ("–") and expand
    again ("□"), always stacked in that order at the bottom; remembered."""
    tk = pytest.importorskip("tkinter")

    from litho_sphere import ui

    seen = {}

    def layout(app):
        """(key, shown body, – disabled, □ disabled) top to bottom; the panels
        are packed right after the tabs, which take the free room."""
        app.root.update_idletasks()
        slaves = app.notebook.master.pack_slaves()
        frames = [p["frame"] for p in app.panels.values()]
        assert slaves[slaves.index(app.notebook) + 1:] == frames
        assert all(f.winfo_y() < g.winfo_y() for f, g in itertools.pairwise(frames))
        return [(k, p["body"].winfo_manager() == "pack", p["min"].instate(["disabled"]),
                 p["max"].instate(["disabled"])) for k, p in app.panels.items()]

    def mainloop(self, n=0):
        app = self.app
        seen["start"] = layout(app)
        app.panels["cap"]["min"].invoke()
        seen["cap"] = layout(app)
        app.panels["gen"]["min"].invoke()
        seen["both"] = layout(app)
        app.panels["cap"]["max"].invoke()
        seen["gen"] = layout(app)
        self.destroy()

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setattr(tk.Tk, "mainloop", mainloop)
    try:
        ui.run_gui(tmp_path)
    except tk.TclError as e:
        pytest.skip(f"no usable display: {e}")
    open_, small = (True, False, True), (False, True, False)
    deco = ("deco", *open_)  # "Decorazione", above them, untouched
    assert seen["start"] == [deco, ("cap", *open_), ("gen", *open_)]
    assert seen["cap"] == [deco, ("cap", *small), ("gen", *open_)]  # still above Genera
    assert seen["both"] == [deco, ("cap", *small), ("gen", *small)]
    assert seen["gen"] == [deco, ("cap", *open_), ("gen", *small)]
    assert ui.load_ui_setting("collapsed", None) == ["gen"]

    def mainloop_again(self):  # next start: still reduced
        seen["restart"] = layout(self.app)
        self.destroy()

    monkeypatch.setattr(tk.Tk, "mainloop", mainloop_again)
    ui.run_gui(tmp_path)
    assert seen["restart"] == [deco, ("cap", *open_), ("gen", *small)]


@pytest.mark.skipif(not os.environ.get("DISPLAY") and not os.environ.get("WAYLAND_DISPLAY"),
                    reason="no display")
def test_decoration_panel(tmp_path, monkeypatch):
    """"Decorazione": off at start (its size / tone fields hidden); on, the
    preview puts it between the copies and Generate passes --decoration +
    its settings; "Raccordo con le foto" greys out its fade; saved and
    loaded with the presets; "Valori predefiniti" leaves it alone."""
    tk = pytest.importorskip("tkinter")
    from tkinter import simpledialog

    from PIL import Image

    from litho_sphere import decorations, ui

    (tmp_path / "photos").mkdir()
    Image.fromarray(np.full((60, 80), 128, np.uint8)).save(tmp_path / "photos" / "p.png")
    decorations.write_all(tmp_path / "decorations")
    seen, ran = {}, []

    def mainloop(self, n=0):
        app = self.app
        app._start = lambda jobs, drop: ran.append(jobs)
        app.root.update_idletasks()
        seen["start"] = (app.use_deco.get(), app.deco_fields.winfo_manager(),
                         app.deco_var.get(), list(app.deco_box["values"]))
        app.photo_var.set("p.png")
        app.on_photo()
        app.params["lon_span"].var.set("120")
        app.use_deco.set(True)
        app.params["deco_size"].var.set("70")
        app.update_preview()
        seen["on"] = (app.deco_fields.winfo_manager(), app.info.get(), app.warn.get())

        def faded_off():
            return [w.instate(["disabled"]) for k in ("deco_edge_fade", "deco_edge_fade_tone")
                    for w in (*app.params[k].widgets, app.fade_stars[k])]

        seen["blend_off"] = faded_off()
        app.params["deco_blend"].var.set(True)
        app.update_preview()
        seen["blend_on"] = (faded_off(), app.warn.get())
        app.params["lon_span"].var.set("180")
        app.update_preview()
        seen["full"] = app.warn.get()
        app.params["lon_span"].var.set("120")
        app.generate()
        app.reset()
        seen["reset"] = (app.params["lon_span"].get(), app.params["deco_size"].get())
        monkeypatch.setattr(simpledialog, "askstring", lambda *a, **k: "deco")
        app.save_preset()
        app.use_deco.set(False)
        app.params["deco_size"].var.set("50")
        app.load_preset("deco")
        seen["loaded"] = (app.use_deco.get(), app.params["deco_size"].get(),
                          app.deco_var.get())
        (tmp_path / "presets" / "old.toml").write_text("[sphere]\nfaces = 3\n")
        app.load_preset("old")  # saved before decorations: none
        seen["old"] = (app.use_deco.get(), app.deco_fields.winfo_manager(),
                       app.params["deco_size"].get(), app.params["deco_blend"].get(),
                       any(faded_off()))
        self.destroy()

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setattr(tk.Tk, "mainloop", mainloop)
    try:
        ui.run_gui(tmp_path)
    except tk.TclError as e:
        pytest.skip(f"no usable display: {e}")
    snow = "decorations/fiocco_di_neve.png"
    assert seen["start"] == (False, "", snow, [snow, "p.png"])
    manager, info, warn = seen["on"]
    assert manager == "pack" and "decorazione in 60°" in info and not warn
    assert "non c'è spazio tra le foto" in seen["full"]
    (jobs,) = ran
    argv = jobs[0].argv
    i = argv.index("--decoration")
    assert argv[i + 1] == str(tmp_path / snow)
    j = argv.index("--deco-size")
    assert argv[j + 1] == "70" and "--deco-invert" not in argv and "--deco-blend" in argv
    assert seen["blend_off"] == [False] * 4  # 2 fields + their "☆"
    assert seen["blend_on"] == ([True] * 4, "")
    assert seen["reset"] == (180.0, 70.0)
    preset = (tmp_path / "presets" / "deco.toml").read_text()
    assert "use_deco = true" in preset and f'decoration = "{snow}"' in preset
    assert "deco_size = 70.0" in preset and "deco_blend = true" in preset
    assert seen["loaded"] == (True, 70.0, snow)
    assert seen["old"] == (False, "", 90.0, False, False)


def test_cap_model_choice(tmp_path, monkeypatch, ring_model):
    """"Tappo luce" tab: a list of cap models, each with its own parameters
    (only the selected one's shown and used); presets keep the model; old
    presets (no model) load the default one."""
    tk = pytest.importorskip("tkinter")
    from tkinter import simpledialog as ui_simpledialog

    from conftest import RingConfig

    from litho_sphere import ui
    from litho_sphere.caps.models import SCREW_LID

    seen = {}

    def shown(app):
        return {k for k, f in app.cap_frames.items() if f.winfo_manager()}

    def mainloop(self, n=0):
        app = self.app
        seen["start"] = (app.cap_model().key, shown(app), app.adv_note.get())
        seen["no_pic"] = not app._cap_pics  # only drawn once the tab is seen
        app.advanced.set(True)
        app.show_advanced(save=False)
        app.notebook.select(app.cap_page)
        app.root.update()
        seen["pic"] = (bool(str(app.cap_pic["image"])), app.cap_pic.winfo_manager())
        app.cap_params["cut_diameter"].var.set("42")
        app.cap_model_var.set("Anello (prova)")  # as the list does
        app.cap_params["ring_height"].var.set("5")
        app.update_preview()
        seen["ring_pic"] = (str(app.cap_pic["image"]), app.cap_pic.winfo_manager())
        seen["ring"] = (shown(app), set(app.cap_params), app.configs()[1], app.warn.get(),
                        app.advanced_changed())
        monkeypatch.setattr(ui_simpledialog, "askstring", lambda *a, **k: "anello")
        app.save_preset()
        app.set_cap_model("screw-lid")
        seen["kept"] = app.cap_params["cut_diameter"].var.get()  # its own values stay
        app.load_preset("anello")
        seen["loaded"] = (app.cap_model().key, app.cap_params["ring_height"].var.get())
        (tmp_path / "presets" / "vecchio.toml").write_text("[cap]\ncut_diameter = 44.0\n")
        app.load_preset("vecchio")
        seen["old"] = (app.cap_model().key, app.cap_params["cut_diameter"].var.get())
        (tmp_path / "presets" / "futuro.toml").write_text('[cap]\nmodel = "x"\nfoo = 1\n')
        app.load_preset("futuro")
        seen["future"] = (app.cap_model().key, app.status.get())
        self.destroy()

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setattr(tk.Tk, "mainloop", mainloop)
    try:
        ui.run_gui(tmp_path)
    except tk.TclError as e:
        pytest.skip(f"no usable display: {e}")
    assert seen["start"] == ("screw-lid", {"screw-lid"}, "")
    assert seen["no_pic"] and seen["pic"] == (True, "pack")
    assert seen["ring_pic"] == ("", "")  # a model without a picture: none
    frames, params, cap, warn, changed = seen["ring"]
    assert frames == {"ring"} and params == {"ring_height"} and cap == RingConfig(5.0)
    assert warn == "" and "Modello tappo" in changed and "Altezza anello" in changed
    text = (tmp_path / "presets" / "anello.toml").read_text()
    assert '[cap]\nmodel = "ring"\nring_height = 5.0\n' in text
    assert seen["kept"] == "42"
    assert seen["loaded"] == ("ring", "5")
    assert seen["old"] == ("screw-lid", "44")
    assert seen["future"][0] == SCREW_LID.key and "modello tappo «x»" in seen["future"][1]


def test_lid_only(tmp_path, monkeypatch, ring_model):
    """"Solo tappo": the other two cap checkboxes are read-only and Generate
    runs only the selected model's lid (no photo needed)."""
    tk = pytest.importorskip("tkinter")
    from tkinter import messagebox

    from litho_sphere import ui

    seen, ran, errors = {}, [], []

    def states(app):
        return str(app.cap_check["state"]), str(app.flip_check["state"])

    def mainloop(self, n=0):
        app = self.app
        app._worker = lambda jobs, drop: ran.append(([j.title for j in jobs],
                                                     [j.output.name for j in jobs], drop))
        seen["off"] = states(app)
        app.lid_only.set(True)
        seen["on"] = states(app)
        app.use_cap.set(False)  # e.g. a preset loaded meanwhile
        seen["on_nocap"] = states(app)
        app.generate()  # no photo chosen: fine
        app.set_cap_model("cr123a")
        app.cap_params["thread_turns"].var.set("4")
        app.name_var.set("rosso")
        app.generate()
        app.set_cap_model("ring")  # no lid
        app.generate()
        app.set_cap_model("screw-lid")
        app.lid_only.set(False)
        seen["back"] = states(app)
        self.destroy()

    monkeypatch.setattr(messagebox, "showerror", lambda *a: errors.append(a))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setattr(tk.Tk, "mainloop", mainloop)
    try:
        ui.run_gui(tmp_path)
    except tk.TclError as e:
        pytest.skip(f"no usable display: {e}")
    assert seen["off"] == ("normal", "normal")
    assert seen["on"] == seen["on_nocap"] == ("disabled", "disabled")
    assert seen["back"] == ("normal", "disabled")  # the cap is still off
    assert ran == [(["Coperchio"], ["lid.stl"], False),
                   (["Coperchio"], ["rosso_lid_cr123a.stl"], False)]
    assert len(errors) == 1 and "non ha un coperchio" in errors[0][1]


def test_housing_only(tmp_path, monkeypatch, ring_model):
    """"Solo alloggio luce": shown only with "Avanzate" (turned off with
    it); the other cap checkboxes ("Solo tappo" too) are read-only, and
    "Solo tappo" makes it read-only; Generate runs only the model's housing
    for the ball's diameter and wall (no photo needed)."""
    tk = pytest.importorskip("tkinter")
    from tkinter import messagebox

    from litho_sphere import ui

    seen, ran, errors = {}, [], []

    def states(app):
        return tuple(str(w["state"]) for w in (app.cap_check, app.flip_check,
                                                app.lid_check, app.housing_check))

    def mainloop(self, n=0):
        app = self.app
        app._worker = lambda jobs, drop: ran.append(([j.title for j in jobs],
                                                     [j.output.name for j in jobs], drop))
        seen["hidden"] = app.housing_block.winfo_manager()
        app.advanced.set(True)
        app.show_advanced(save=False)
        seen["shown"] = app.housing_block.winfo_manager()
        # The blocks wrap to the panel's width: all on one row when wide,
        # one per row when narrow.
        self.update()  # sizes computed
        full = sum(b.winfo_reqwidth() for b in app.cap_blocks)
        for width in (full, full - 1, 2):
            app.reflow_cap_options(width)
            seen.setdefault("rows", []).append(
                [len({str(b.pack_info()["in"]) for b in app.cap_blocks})])
        app._cap_layout = None
        app.reflow_cap_options()
        seen["off"] = states(app)
        app.housing_only.set(True)
        seen["on"] = states(app)
        app.generate()  # no photo chosen: fine
        app.set_cap_model("cr123a")
        app.params["diameter"].var.set("100")
        app.name_var.set("rosso")
        app.generate()
        app.set_cap_model("ring")  # can't make it
        app.generate()
        app.housing_only.set(False)
        app.lid_only.set(True)
        seen["lid"] = states(app)
        app.lid_only.set(False)
        app.housing_only.set(True)
        app.advanced.set(False)
        app.show_advanced(save=False)
        seen["off_again"] = (app.housing_block.winfo_manager(), app.housing_only.get())
        self.destroy()

    monkeypatch.setattr(messagebox, "showerror", lambda *a: errors.append(a))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setattr(tk.Tk, "mainloop", mainloop)
    try:
        ui.run_gui(tmp_path)
    except tk.TclError as e:
        pytest.skip(f"no usable display: {e}")
    assert seen["hidden"] == "" and seen["shown"] == "pack"
    assert seen["rows"] == [[1], [2], [4]]
    assert seen["off"] == ("normal", "normal", "normal", "normal")
    assert seen["on"] == ("disabled", "disabled", "disabled", "normal")
    assert seen["lid"] == ("disabled", "disabled", "normal", "disabled")
    assert seen["off_again"] == ("", False)
    assert ran == [(["Alloggio luce"], ["housing.stl"], False),
                   (["Alloggio luce"], ["rosso_housing_cr123a.stl"], False)]
    assert len(errors) == 1 and "alloggio luce da solo" in errors[0][1]


def test_housing_job(tmp_path):
    """litho-housing command: only the options that differ (ball diameter /
    wall, cap parameters), the standard name when none does."""
    from litho_sphere import ui
    from litho_sphere.caps.cli import housing_main
    from litho_sphere.caps.models import CAP_MODELS

    cap = CAP_MODELS["cr123a"].defaults()
    sphere = {"diameter": 80.0, "base_thickness": 1.6}
    job = ui.housing_job("x", sphere, cap, tmp_path, "cr123a")
    assert job.output == tmp_path / "housing_cr123a.stl"
    assert job.argv[-4:] == ["-o", str(job.output), "--model", "cr123a"]
    job = ui.housing_job("x", {**sphere, "base_thickness": 2.0},
                         {**cap, "thread_turns": 2.5, "dome_height": 1.2}, tmp_path, "cr123a")
    assert job.output == tmp_path / "x_housing_cr123a.stl"
    i = job.argv.index("--model")
    assert job.argv[i:] == ["--model", "cr123a", "--wall", "2", "--thread-turns", "2.5"]
    assert housing_main(job.argv[job.argv.index("-o"):]) == 0  # dome_height: lid only
    assert job.output.is_file()


def test_start_cap_model(tmp_path, monkeypatch):
    """★ next to "Modello": the shown model becomes the one selected at the
    next startup (ui.json); it is then the reference of the model's ↺ and of
    "⚙ avanzate modificate"; an unknown saved model = the default."""
    tk = pytest.importorskip("tkinter")

    from litho_sphere import ui

    runs = []

    def mainloop(self, n=0):
        app, seen = self.app, {}
        seen["start"] = (app.cap_model().key, app.star["text"], app.adv_note.get(),
                         app._model_reset_text())
        if len(runs) == 0:
            app.set_cap_model("cr123a")
            seen["other"] = (app.star["text"], app.adv_note.get())
            app.set_start_model()
            seen["chosen"] = (app.star["text"], app.adv_note.get(), app._model_reset_text())
        elif len(runs) == 1:
            app.set_cap_model("screw-lid")
            seen["back"] = (app.star["text"], app.adv_note.get(), app._model_reset_text())
            app.reset_cap_model()
            seen["reset"] = app.cap_model().key
        runs.append(seen)
        self.destroy()

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setattr(tk.Tk, "mainloop", mainloop)
    try:
        ui.run_gui(tmp_path)
    except tk.TclError as e:
        pytest.skip(f"no usable display: {e}")
    first = runs[0]
    assert first["start"] == ("screw-lid", "★", "", "")
    assert first["other"] == ("☆", "⚙ avanzate modificate")
    assert first["chosen"] == ("★", "", "")
    assert ui.load_ui_setting("cap_model", None) == "cr123a"
    ui.run_gui(tmp_path)
    second = runs[1]
    assert second["start"] == ("cr123a", "★", "", "")
    star, note, reset = second["back"]
    assert star == "☆" and note == "⚙ avanzate modificate"
    assert "Pila CR123A" in reset and "quello di apertura" in reset
    assert second["reset"] == "cr123a"
    ui.save_ui_setting("cap_model", "sparito")
    ui.run_gui(tmp_path)
    assert runs[2]["start"][0] == "screw-lid"


def test_edge_fade_start_value(tmp_path, monkeypatch):
    """"Sfumatura bordi" (+ "Scurezza sfumatura"): ☆ next to it makes the shown value the one the
    window opens with (ui.json), also for the photos of "Più foto", for
    "Valori predefiniti" and for its ↺; Generate passes it only when it
    differs from the toml default; an invalid saved value = the default."""
    tk = pytest.importorskip("tkinter")

    from litho_sphere import ui

    runs = []

    def mainloop(self, n=0):
        app, seen = self.app, {}
        p = app.params["edge_fade"]
        dp, stars = app.params["deco_edge_fade"], app.fade_stars
        tp, dtp = app.params["edge_fade_tone"], app.params["deco_edge_fade_tone"]
        seen["start"] = (p.get(), stars["edge_fade"]["text"],
                         app.slot_params["edge_fade"].get(), dp.get(),
                         stars["deco_edge_fade"]["text"])
        seen["tones"] = (tp.get(), app.slot_params["edge_fade_tone"].get(), dtp.get(),
                         stars["edge_fade_tone"]["text"],
                         stars["deco_edge_fade_tone"]["text"])
        if len(runs) == 0:
            p.var.set("3")
            seen["changed"] = (stars["edge_fade"]["text"], app._reset_text(p))
            app.set_start_fade()
            seen["chosen"] = (stars["edge_fade"]["text"], app._reset_text(p))
            dp.var.set("2")
            app.set_start_fade("deco_edge_fade")
            seen["deco_chosen"] = stars["deco_edge_fade"]["text"]
            tp.var.set("48")
            seen["tone_changed"] = stars["edge_fade_tone"]["text"]
            app.set_start_fade("edge_fade_tone")
            dtp.var.set("30")
            app.set_start_fade("deco_edge_fade_tone")
            seen["tone_chosen"] = (stars["edge_fade_tone"]["text"],
                                   stars["deco_edge_fade_tone"]["text"])
            jobs = ui.build_jobs(Path("a.png"), "a", app.sphere_values(), None, False,
                                 tmp_path, decoration=Path("d.png"))
            seen["argv"] = jobs[0].argv
        elif len(runs) == 1:
            p.var.set("1")
            seen["reset_text"] = app._reset_text(p)
            app.reset()
            seen["reset"] = p.get()
            dp.var.set("1")
            seen["deco_reset_text"] = app._reset_text(dp)
        runs.append(seen)
        self.destroy()

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setattr(tk.Tk, "mainloop", mainloop)
    try:
        ui.run_gui(tmp_path)
    except tk.TclError as e:
        pytest.skip(f"no usable display: {e}")
    first = runs[0]
    assert first["start"] == (0.0, "★", 0.0, 0.0, "★")
    star, text = first["changed"]
    assert star == "☆" and "valore predefinito" in text
    assert first["chosen"] == ("★", "")
    assert first["deco_chosen"] == "★"
    assert first["tones"] == (0.0, 0.0, 0.0, "★", "★")
    assert first["tone_changed"] == "☆" and first["tone_chosen"] == ("★", "★")
    for opt, v in (("--edge-fade", "3"), ("--deco-edge-fade", "2"),
                   ("--edge-fade-tone", "48"), ("--deco-edge-fade-tone", "30")):
        assert first["argv"][first["argv"].index(opt) + 1] == v
    assert ui.load_ui_setting("edge_fade", None) == 3.0
    assert ui.load_ui_setting("deco_edge_fade", None) == 2.0
    ui.run_gui(tmp_path)
    second = runs[1]
    assert second["start"] == (3.0, "★", 3.0, 2.0, "★")
    assert second["tones"] == (48.0, 48.0, 30.0, "★", "★")
    assert "2" in second["deco_reset_text"] and "apertura" in second["deco_reset_text"]
    assert "3" in second["reset_text"] and "valore di apertura" in second["reset_text"]
    assert second["reset"] == 3.0
    for bad in (-2, "x", True, 99):
        ui.save_ui_setting("edge_fade", bad)
        assert ui.load_start_fade() == 0.0
    ui.save_ui_setting("deco_edge_fade", "x")
    assert ui.load_start_fade("deco_edge_fade") == 0.0
    ui.save_ui_setting("edge_fade_tone", 101)
    assert ui.load_start_fade("edge_fade_tone") == 0.0


def test_cap_readout(tmp_path, monkeypatch):
    """CR123A "Giri filetto": 2..4 by 1/4 turn, with the lid's outside height
    (no hook) shown read-only next to it, following the parameters."""
    tk = pytest.importorskip("tkinter")

    from litho_sphere import ui

    seen = {}

    def mainloop(self, n=0):
        app = self.app
        app.set_cap_model("cr123a")
        p = app.cap_params["thread_turns"]
        lab = app.cap_readouts[("cr123a", "thread_turns")]
        seen["range"] = tuple(float(p.widgets[0].cget(k)) for k in ("from", "to", "increment"))
        seen["texts"] = [lab.cget("text")]
        for v in ("4", "2.5", "5"):
            p.var.set(v)
            seen["texts"].append(lab.cget("text"))
        p.var.set("3")
        app.cap_params["lid_head"].var.set("4")
        seen["texts"].append(lab.cget("text"))
        self.destroy()

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setattr(tk.Tk, "mainloop", mainloop)
    try:
        ui.run_gui(tmp_path)
    except tk.TclError as e:
        pytest.skip(f"no usable display: {e}")
    assert seen["range"] == (2.0, 4.0, 0.25)
    assert seen["texts"] == [f"coperchio alto {h} mm senza gancio" if h else "coperchio: —"
                             for h in ("8.70", "10.70", "7.70", None, "9.70")]


def test_cap_sections_fold(tmp_path, monkeypatch):
    """"Tappo luce" tab: every model's sections start folded (title only);
    a click on the title shows / hides the fields; folded, "↺" after the
    title says a field inside differs."""
    tk = pytest.importorskip("tkinter")

    from litho_sphere import ui
    from litho_sphere.caps.models import CAP_MODELS

    seen = {}

    def mainloop(self, n=0):
        app = self.app
        heads = {}
        for key, m in CAP_MODELS.items():
            for title, names in m.sections():
                field_box = app.cap_stores[key][names[0]].widgets[0].master
                head = self.nametowidget(field_box.master.cget("labelwidget"))
                heads[key, title] = (field_box, head)
        seen["start"] = {k: (bool(b.winfo_manager()), h.cget("text"))
                         for k, (b, h) in heads.items()}
        app.set_cap_model("cr123a")
        box, head = heads["cr123a", "Filetto"]
        texts = []
        head.event_generate("<Button-1>")
        texts.append((bool(box.winfo_manager()), head.cget("text")))
        app.cap_params["thread_turns"].var.set("4")
        texts.append(head.cget("text"))
        app.cap_folds["cr123a", "Filetto"]()
        texts.append((bool(box.winfo_manager()), head.cget("text")))
        app.cap_params["thread_turns"].var.set("3")
        texts.append(head.cget("text"))
        seen["texts"] = texts
        self.destroy()

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setattr(tk.Tk, "mainloop", mainloop)
    try:
        ui.run_gui(tmp_path)
    except tk.TclError as e:
        pytest.skip(f"no usable display: {e}")
    assert len(seen["start"]) == sum(len(m.sections()) for m in CAP_MODELS.values())
    assert all(v == (False, f"▸ {t}") for (_, t), v in seen["start"].items())
    assert seen["texts"] == [(True, "▾ Filetto"), "▾ Filetto", (False, "▸ Filetto  ↺"),
                             "▸ Filetto"]


def test_lid_pattern(tmp_path, monkeypatch):
    """CR123A "Decoro coperchio": a list of the patterns, the lid seen from
    the side drawn under it (only while shown, again after a change), the
    choice passed to litho-lid."""
    tk = pytest.importorskip("tkinter")

    from litho_sphere import ui

    seen = {}

    def mainloop(self, n=0):
        app = self.app
        app.advanced.set(True)
        app.set_cap_model("cr123a")
        app.notebook.select(app.cap_page)
        p = app.cap_params["lid_pattern"]
        lab, redraw = app.cap_param_pics["cr123a", "lid_pattern"]
        seen["values"] = tuple(p.widgets[0].cget("values"))
        self.update()
        redraw()
        seen["folded"] = str(lab.cget("image"))  # section folded: not drawn
        app.cap_folds["cr123a", "Decorazione del coperchio"]()
        self.update()
        redraw()
        first = str(lab.cget("image"))
        p.var.set("batte")
        redraw()
        seen["images"] = (first, str(lab.cget("image")), lab.image.width())
        seen["job"] = ui.lid_job("rosso", app.cap_values(), tmp_path, "cr123a")
        self.destroy()

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setattr(tk.Tk, "mainloop", mainloop)
    try:
        ui.run_gui(tmp_path)
    except tk.TclError as e:
        pytest.skip(f"no usable display: {e}")
    assert seen["values"] == ("none", "batte")
    assert seen["folded"] == ""
    first, second, width = seen["images"]
    assert first and second and first != second and width == ui.PARAM_PICTURE[0]
    job = seen["job"]
    assert job.argv[-2:] == ["--lid-pattern", "batte"]
    assert job.output == tmp_path / "lids" / "rosso_lid_cr123a.stl"


def test_info_popups(tmp_path, monkeypatch):
    """Explanations: each parameter has an "ⓘ" that opens a floating popup
    (click again, click elsewhere or Esc closes it)."""
    tk = pytest.importorskip("tkinter")

    from litho_sphere import ui

    seen = {}

    def mainloop(self, n=0):
        app = self.app
        self.update()

        def infos(w):
            for c in w.winfo_children():
                if isinstance(c, tk.ttk.Label) and str(c.cget("text")) == "ⓘ":
                    yield c
                yield from infos(c)

        icons = list(infos(self))
        seen["count"] = len(icons) >= len(app.params) + len(app.cap_params)
        zoom_box = app.params["zoom"].widgets[0].master
        icon = next(i for i in icons if i.master is zoom_box
                    and int(i.grid_info()["row"]) == int(
                        app.params["zoom"].widgets[0].grid_info()["row"]))

        def popup_text():
            pop = app._info_pop
            return None if pop is None else pop.winfo_children()[0].cget("text")

        height = self.winfo_height()
        icon.event_generate("<Button-1>")
        seen["open"] = popup_text()
        seen["same_height"] = self.winfo_height() == height
        icon.event_generate("<Button-1>")
        seen["toggled"] = popup_text()
        icon.event_generate("<Button-1>")
        app.preview.event_generate("<Button-1>")
        seen["elsewhere"] = popup_text()
        icon.event_generate("<Button-1>")
        self.event_generate("<Escape>")
        seen["esc"] = popup_text()
        self.destroy()

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setattr(tk.Tk, "mainloop", mainloop)
    try:
        ui.run_gui(tmp_path)
    except tk.TclError as e:
        pytest.skip(f"no usable display: {e}")
    zoom = next(s for _, specs in ui.SPHERE_SECTIONS for s in specs if s.name == "zoom")
    assert seen["count"] and seen["same_height"]
    assert seen["open"] == f"{zoom.label}: {zoom.hint}"
    assert seen["toggled"] is seen["elsewhere"] is seen["esc"] is None


def test_multi_photo_tab(tmp_path, monkeypatch):
    """"Più foto": the list (add / move / remove), each photo's own settings,
    the greyed single-photo fields, the preview and the Generate commands."""
    tk = pytest.importorskip("tkinter")
    from PIL import Image

    from litho_sphere import ui

    photos = tmp_path / "photos"
    photos.mkdir()
    for name, grey in (("a.png", 0), ("b.png", 255), ("c.png", 128)):
        Image.fromarray(np.full((40, 60), grey, np.uint8)).save(photos / name)
    from litho_sphere.decorations import write_all

    snow = write_all(tmp_path / "decorations")[0]
    seen = {}

    def mainloop(self, n=0):
        app = self.app
        seen["lists"] = list(app.add_box["values"])
        drawn = []  # photo(s) given to the preview renderer
        render = app.renderer.render
        app.renderer.render = lambda photo, *a, **k: (drawn.append(photo),
                                                     render(photo, *a, **k))[1]
        app.update_preview()  # no photo chosen at startup: plain ball
        seen["none"] = (app.photo_var.get(), drawn[-1].shape, app.photo_info.get(),
                        app.info.get())
        app.photo_var.set("a.png")
        app.update_preview()
        seen["single"] = drawn[-1].shape  # the photo at the top
        app.multi.set(True)
        app.on_multi()  # the list starts empty: the photo at the top is not used
        seen["start"] = [sl["path"].name for sl in app.slots]
        app.update_preview()
        seen["empty"] = (app.warn.get(), app.info.get(), drawn[-1].shape)
        seen["row_off"] = [w.instate(["disabled"]) for w in app._main_photo_widgets[:4]]
        seen["banner"] = app.multi_banner.winfo_manager() == "pack"
        seen["main_off"] = app.params["zoom"].widgets[0].instate(["disabled"])
        app.add_var.set("a.png")
        app.add_chosen()
        app.update_preview()
        seen["one"] = app.warn.get()
        app.add_var.set("b.png")
        app.add_chosen()
        app.add_slot(photos / "c.png")
        seen["spans"] = [sl["raw"]["lon_span"] for sl in app.slots]  # 180 -> 120 each
        app.slot_params["invert"].var.set(True)  # photo 3 (selected)
        app.slot_params["zoom"].var.set("1.5")
        app.slot_list.selection_clear(0, "end")
        app.slot_list.selection_set(0)
        app._on_slot_click()
        seen["sel0"] = (app.slot_params["zoom"].var.get(), app.slot_params["invert"].var.get())
        app.move_slot(1)  # a.png second
        seen["order"] = [sl["path"].name for sl in app.slots]
        app.update_preview()
        seen["multi"] = (app.warn.get(), app.info.get(), app._tkimg is not None)
        seen["note"] = app.advanced_changed()
        per = app.slot_values()
        cfg, _ = app.configs()
        seen["jobs"] = ui.build_jobs([sl["path"] for sl in app.slots], app.name_var.get(),
                                     app.sphere_values(), None, False, app.out_dir, per)
        app.remove_slot()  # a.png
        seen["after"] = ([sl["path"].name for sl in app.slots],
                         [sl["raw"]["lon_span"] for sl in app.slots])
        app.add_var.set(f"decorations/{snow.name}")
        app.add_chosen()
        seen["decor"] = (app.slots[-1]["path"], app.photo_name(snow))
        app.multi.set(False)
        app.on_multi()
        seen["main_on"] = not app.params["zoom"].widgets[0].instate(["disabled"])
        seen["row_on"] = [w.instate(["disabled"]) for w in app._main_photo_widgets[:4]]
        seen["banner_off"] = app.multi_banner.winfo_manager()
        self.destroy()

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setattr(tk.Tk, "mainloop", mainloop)
    try:
        ui.run_gui(tmp_path)
    except tk.TclError as e:
        pytest.skip(f"no usable display: {e}")
    chosen, shape, hint, info = seen["none"]
    assert chosen == "" and shape == (2, 2) and "Nessuna foto scelta" in hint
    assert info.startswith("Nessuna foto: palla liscia")
    warn, info, shape = seen["empty"]
    assert seen["start"] == [] and "almeno 2 foto" in warn and "nessuna foto" in info
    assert seen["single"] == (40, 60) and shape == (2, 2)  # photo gone: plain ball
    assert "almeno 2 foto" in seen["one"] and "ora 1" in seen["one"]
    assert seen["row_off"] == [True] * 4 and seen["banner"]  # label, name, Sfoglia, ↻
    assert seen["row_on"] == [False] * 4 and seen["banner_off"] == ""
    assert seen["main_off"] and seen["main_on"]
    assert seen["spans"] == ["120", "120", "120"]
    assert seen["sel0"] == ("1", False)
    assert seen["order"] == ["b.png", "a.png", "c.png"]
    warn, info, image = seen["multi"]
    assert image and "almeno" not in warn and info.startswith("3 foto in spicchi da 120°")
    assert seen["note"] == ["Più foto"]
    argv = seen["jobs"][0].argv
    i = argv.index("-o")
    assert [Path(a).name for a in argv[i - 3:i]] == ["b.png", "a.png", "c.png"]
    assert argv[i + 1].endswith("b_3foto.stl")  # name from the first photo of the list
    rest = argv[i + 2:]
    assert "--lon-span" not in rest and "--faces" not in rest
    assert " ".join(rest).count("--photo-param") == 3 * 1 + 2  # lon_span x3, zoom+invert on 3
    assert "3 invert=true" in " ".join(rest) and "3 zoom=1.5" in " ".join(rest)
    assert seen["after"] == (["b.png", "c.png"], ["180", "180"])
    # Standard decorations are listed after the photos and resolve to decorations/.
    assert seen["lists"] == ["a.png", "b.png", "c.png", f"decorations/{snow.name}"]
    assert seen["decor"] == (snow, f"decorations/{snow.name}")


@pytest.mark.skipif(not os.environ.get("DISPLAY") and not os.environ.get("WAYLAND_DISPLAY"),
                    reason="no display")
def test_multi_photo_presets(tmp_path, monkeypatch):
    """"Più foto" presets: saved per photo, listed only in that mode, the
    original file list, applied to the first photos when there are fewer."""
    tk = pytest.importorskip("tkinter")
    from tkinter import messagebox, simpledialog

    from PIL import Image

    from litho_sphere import ui

    photos = tmp_path / "photos"
    photos.mkdir()
    for name in ("a.png", "b.png", "c.png", "d.png"):
        Image.fromarray(np.full((40, 60), 100, np.uint8)).save(photos / name)
    seen = {}

    def mainloop(self, n=0):
        app = self.app
        names = iter(["uno", "quattro"])
        monkeypatch.setattr(simpledialog, "askstring", lambda *a, **k: next(names))
        app.save_preset()  # one photo
        app.multi.set(True)
        app.on_multi()
        seen["list_multi_empty"] = (list(app.preset_box["values"]), app.preset_var.get())
        for name in ("a.png", "b.png", "c.png", "d.png"):
            app.add_slot(photos / name)
        for i, sl in enumerate(app.slots):
            sl["raw"]["zoom"] = f"1.{i + 1}"
        app.slots[2]["raw"]["invert"] = True
        app.save_preset()
        text = (tmp_path / "presets" / "quattro.toml").read_text()
        seen["file"] = [f"[photo.{i}]" in text for i in range(1, 6)] + ['"d.png"' in text]
        seen["list_multi"] = list(app.preset_box["values"])
        seen["btn_after_save"] = app.orig_btn.instate(["!disabled"])

        def clear():
            while app.slots:
                app.slot_sel = 0
                app.remove_slot()

        # Fewer photos already in the list: the first 3 settings apply to them.
        clear()
        app._set_multi_preset(None)
        app.preset_var.set("")
        seen["btn_off"] = app.orig_btn.instate(["disabled"])
        for name in ("d.png", "b.png", "c.png"):
            app.add_slot(photos / name)  # main tab settings (zoom 1)
        app.load_preset("quattro")
        seen["applied"] = ([sl["raw"]["zoom"] for sl in app.slots],
                           [sl["raw"]["invert"] for sl in app.slots],
                           [sl["raw"]["lon_span"] for sl in app.slots], app.status.get())
        # The original list, read-only, and back.
        app.toggle_original()
        seen["original"] = (list(app.slot_list.get(0, "end")),
                            str(app.slot_list["state"]), app.orig_note.get())
        app.toggle_original()
        seen["back"] = list(app.slot_list.get(0, "end"))
        # "Applica lista originale": all or nothing.
        popups = []
        monkeypatch.setattr(messagebox, "showwarning", lambda *a, **k: popups.append(a[1]))
        monkeypatch.setattr(messagebox, "askyesno", lambda *a, **k: popups.append(a[1]) or True)
        (photos / "d.png").rename(photos / "d_moved.png")
        app.apply_original()
        seen["apply_missing"] = (popups[:], [sl["path"].name for sl in app.slots])
        (photos / "d_moved.png").rename(photos / "d.png")
        popups.clear()
        app.apply_original()
        seen["apply_ok"] = (popups[:], [sl["path"].name for sl in app.slots],
                            [sl["raw"]["zoom"] for sl in app.slots],
                            [sl["raw"]["lon_span"] for sl in app.slots], app.status.get())
        # Empty list: the photos added later get the settings of their place.
        clear()
        app.load_preset("quattro")
        seen["status_empty"] = app.status.get()
        app.add_slot(photos / "b.png")
        app.add_slot(photos / "a.png")
        seen["added"] = [sl["raw"]["zoom"] for sl in app.slots]
        app.multi.set(False)
        app.on_multi()
        seen["list_single"] = (list(app.preset_box["values"]), app.multi_preset,
                               app.orig_btn.instate(["disabled"]))
        self.destroy()

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setattr(tk.Tk, "mainloop", mainloop)
    try:
        ui.run_gui(tmp_path)
    except tk.TclError as e:
        pytest.skip(f"no usable display: {e}")
    assert seen["list_multi_empty"] == ([], "")
    assert seen["file"] == [True, True, True, True, False, True]
    assert seen["list_multi"] == ["quattro"] and seen["btn_after_save"] and seen["btn_off"]
    zooms, inverts, spans, status = seen["applied"]
    assert zooms == ["1.1", "1.2", "1.3"] and inverts == [False, False, True]
    assert spans == ["120", "120", "120"]  # full width for 4 -> full width for 3
    assert "per 4 foto" in status and "dalla foto" not in status
    items, state, note = seen["original"]
    assert items == ["1. a.png  ← ora: d.png", "2. b.png  ✓ già in elenco",
                     "3. c.png  ✓ già in elenco", "4. d.png"] and state == "disabled"
    assert "4 foto in quest'ordine" in note and "ora nell'elenco: 3" in note
    assert seen["back"] == ["1. d.png", "2. b.png", "3. c.png"]
    popups, names = seen["apply_missing"]
    assert len(popups) == 1 and "foto 4: d.png" in popups[0] and "foto 1" not in popups[0]
    assert names == ["d.png", "b.png", "c.png"]  # unchanged
    popups, names, zooms, spans, status = seen["apply_ok"]
    assert len(popups) == 1 and "Sostituire le 3 foto" in popups[0]  # the confirmation
    assert names == ["a.png", "b.png", "c.png", "d.png"]
    assert zooms == ["1.1", "1.2", "1.3", "1.4"] and spans == ["90"] * 4
    assert "4 foto aggiunte" in status
    assert "si applicano alle foto che aggiungi" in seen["status_empty"]
    assert seen["added"] == ["1.1", "1.2"]
    assert seen["list_single"] == (["uno"], None, True)


def test_preset_dirty_mark(tmp_path, monkeypatch, ring_model):
    """Once a preset is loaded or saved, any change to what it saves (fields,
    cap model and its fields, options, decoration, "Più foto" photos and their
    settings) turns its name orange with "● modificate" (hover: what); undoing
    the change or saving / loading clears it."""
    tk = pytest.importorskip("tkinter")
    from tkinter import simpledialog

    from PIL import Image

    from litho_sphere import ui

    photos = tmp_path / "photos"
    photos.mkdir()
    for name in ("a.png", "b.png", "c.png"):
        Image.fromarray(np.full((40, 60), 100, np.uint8)).save(photos / name)
    seen = {}

    def mainloop(self, n=0):
        app = self.app

        def mark():
            self.update_idletasks()
            return (app.dirty_mark["text"], str(app.preset_box["style"]),
                    app.dirty_items())

        dia = app.params["diameter"]
        dia.var.set("70")
        seen["no_preset"] = mark()
        monkeypatch.setattr(simpledialog, "askstring", lambda *a, **k: "uno")
        app.save_preset()
        seen["saved"] = mark()
        dia.var.set("75")
        app.params["edge_fade"].var.set("2")
        seen["field"] = mark()
        dia.var.set("70.0")
        app.params["edge_fade"].var.set("0")
        seen["undone"] = mark()
        app.flip.set(False)
        app.use_deco.set(True)
        seen["options"] = mark()[2]
        app.flip.set(True)
        app.use_deco.set(False)
        app.set_cap_model(ring_model.key)
        seen["model"] = mark()[2]
        app.set_cap_model("screw-lid")
        seen["model_back"] = mark()[0]
        app.cap_params["cut_diameter"].var.set("41")
        seen["cap"] = mark()[2]
        app.reset()
        app.load_preset("uno")
        seen["loaded"] = mark()

        # "Più foto": the photos and their own settings.
        app.multi.set(True)
        app.on_multi()
        for name in ("a.png", "b.png"):
            app.add_slot(photos / name)
        monkeypatch.setattr(simpledialog, "askstring", lambda *a, **k: "due")
        app.save_preset()
        seen["multi_saved"] = mark()[0]
        app.slot_sel = 1
        app._show_slots()
        app.slot_params["shadows"].var.set("30")
        seen["slot"] = mark()[2]
        app.slot_params["shadows"].var.set("0")
        seen["slot_back"] = mark()[0]
        app.add_slot(photos / "c.png")
        seen["photos"] = mark()[2]
        self.destroy()

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setattr(tk.Tk, "mainloop", mainloop)
    try:
        ui.run_gui(tmp_path)
    except tk.TclError as e:
        pytest.skip(f"no usable display: {e}")
    clean = ("", "TCombobox", [])
    assert seen["no_preset"] == clean and seen["saved"] == clean
    assert seen["field"] == ("● modificate", "Dirty.TCombobox",
                             ["Sfumatura bordi (mm)", "Diametro (mm)"])
    assert seen["undone"] == clean
    assert seen["options"] == ["capovolta", "decorazione"]
    assert seen["model"] == ["modello del tappo"]
    assert seen["model_back"] == ""
    assert seen["cap"] == ["Diametro taglio (mm)"]
    assert seen["loaded"] == clean
    assert seen["multi_saved"] == ""
    assert seen["slot"] == ["foto 2: Ombre (%)"]
    assert seen["slot_back"] == ""
    assert seen["photos"] == ["elenco foto"]


def test_field_reset_arrows(tmp_path, monkeypatch, ring_model):
    """"↺" next to each field: shown only when the value differs from its
    reference (the active preset's value, else the default), puts back only
    that field. "Più foto": the selected photo's settings as saved in the
    preset (they follow the photo when moved), else the defaults."""
    tk = pytest.importorskip("tkinter")
    from tkinter import messagebox, simpledialog

    from PIL import Image

    from litho_sphere import ui

    photos = tmp_path / "photos"
    photos.mkdir()
    for name in ("a.png", "b.png", "c.png"):
        Image.fromarray(np.full((40, 60), 100, np.uint8)).save(photos / name)
    seen = {}

    def mainloop(self, n=0):
        app = self.app

        def shown(p) -> bool:
            return p.reset_w.cget("text") == "↺"

        dia, cut = app.params["diameter"], app.cap_params["cut_diameter"]
        # No preset: the defaults.
        seen["start"] = [w.cget("text") for w, _ in app._resets]
        dia.var.set("70")
        app.params["lat_max"].var.set("50")
        seen["default"] = (shown(dia), dia.reset_text())
        app.reset_field(dia)
        seen["default_done"] = (dia.var.get(), shown(dia), app.params["lat_max"].var.get())
        # Saved preset = the new reference; cap fields too.
        dia.var.set("70")
        cut.var.set("42")
        monkeypatch.setattr(simpledialog, "askstring", lambda *a, **k: "uno")
        app.save_preset()
        seen["saved"] = (shown(dia), shown(cut))
        dia.var.set("75")
        cut.var.set("40")
        seen["preset_text"] = dia.reset_text()
        app.reset_field(dia)
        app.reset_field(cut)
        seen["preset"] = (dia.var.get(), cut.var.get(), shown(dia), shown(cut))
        # Cap model: back to the preset's; another model's fields: defaults.
        app.set_cap_model(ring_model.key)
        seen["model_text"] = app._model_reset_text()
        ring = app.cap_params["ring_height"]
        ring.var.set("5")
        seen["ring_text"] = ring.reset_text()
        app.reset_cap_model()
        seen["model"] = (app.cap_model().key, app._model_reset_text())
        # Preset deleted: the defaults again.
        monkeypatch.setattr(messagebox, "askyesno", lambda *a, **k: True)
        app.delete_preset()
        seen["deleted"] = (shown(dia), "predefinito" in dia.reset_text())

        # "Più foto".
        def edit(i, **values):
            app.slot_sel = i
            app._show_slots()
            for k, v in values.items():
                app.slot_params[k].var.set(v)

        def raw(i, *keys):
            return [app.slots[i]["raw"][k] for k in keys]

        sp = app.slot_params
        app.multi.set(True)
        app.on_multi()
        seen["no_photo"] = sp["shadows"].reset_text()
        for name in ("a.png", "b.png"):
            app.add_slot(photos / name)
        edit(0, shadows="20")
        edit(1, shadows="40", zoom="2", lon_span="90")
        seen["slot_text"] = sp["shadows"].reset_text()
        app.reset_field(sp["shadows"])
        app.reset_field(sp["lon_span"])
        seen["slot_default"] = (raw(1, "shadows", "zoom", "lon_span"), raw(0, "shadows"),
                                shown(sp["zoom"]), shown(sp["shadows"]))
        edit(1, shadows="60")
        monkeypatch.setattr(simpledialog, "askstring", lambda *a, **k: "due")
        app.save_preset()
        edit(0, shadows="5", invert=True)
        app.move_slot(1)  # a.png is now photo 2, selected
        seen["slot_preset_text"] = sp["shadows"].reset_text()
        app.reset_field(sp["shadows"])
        seen["slot_preset"] = raw(1, "shadows", "invert")
        app.reset_field(sp["invert"])
        seen["slot_preset"] += raw(1, "invert")
        # A photo that isn't in the preset: the defaults (full sector width).
        app.add_slot(photos / "c.png")
        edit(2, shadows="70")
        seen["extra_text"] = sp["shadows"].reset_text()
        app.reset_field(sp["shadows"])
        seen["extra"] = raw(2, "shadows", "lon_span") + [sp["lon_span"].reset_text()]
        self.destroy()

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setattr(tk.Tk, "mainloop", mainloop)
    try:
        ui.run_gui(tmp_path)
    except tk.TclError as e:
        pytest.skip(f"no usable display: {e}")
    assert set(seen["start"]) == {""}  # all at their defaults: no arrow
    assert seen["default"][0] and "80" in seen["default"][1]
    assert "predefinito" in seen["default"][1]
    assert seen["default_done"] == ("80", False, "50")  # only that field
    assert seen["saved"] == (False, False)
    assert "70" in seen["preset_text"] and "«uno»" in seen["preset_text"]
    assert seen["preset"] == ("70", "42", False, False)
    assert "Lucina" in seen["model_text"] and "«uno»" in seen["model_text"]
    assert "3" in seen["ring_text"] and "predefinito" in seen["ring_text"]
    assert seen["model"] == ("screw-lid", "")
    assert seen["deleted"] == (True, True)
    assert seen["no_photo"] == ""
    assert "predefinito" in seen["slot_text"] and "«" not in seen["slot_text"]
    assert seen["slot_default"] == (["0", "2", "180"], ["20"], True, False)
    assert "«due»" in seen["slot_preset_text"] and "questa foto" in seen["slot_preset_text"]
    assert seen["slot_preset"] == ["20", True, False]
    assert "non fa parte" in seen["extra_text"]
    assert seen["extra"] == ["0", "120", ""]


def test_preview_several_photos():
    """Each photo shows in its own sector (first one facing the start view),
    and the cached renderer agrees with a fresh render."""
    from litho_sphere.sphere.config import photo_configs

    black, white = np.zeros((40, 60), np.float32), np.ones((40, 60), np.float32)
    cfgs = photo_configs(SphereConfig(lon_center=20), [{}, {"lat_max": 10}])
    photos = [black, white]
    centre = lambda img: np.asarray(img).astype(float)[150, 150].sum()  # noqa: E731
    front, info = render(photos, cfgs, None, size=300, view_elev=0)
    back, _ = render(photos, cfgs, None, size=300, view_lon=200, view_elev=0)
    assert centre(front) < centre(back)  # black photo in front, white behind
    assert info.cfg.lat_max == 45 and info.cfg.faces == 2
    r = PreviewRenderer()
    for lon, elev in [(0, 15), (130, 15), (130, -40)]:
        a, _ = r.render(photos, cfgs, CapConfig(), size=200, view_lon=lon, view_elev=elev)
        b, _ = render(photos, cfgs, CapConfig(), size=200, view_lon=lon, view_elev=elev)
        assert np.array_equal(np.asarray(a), np.asarray(b))
