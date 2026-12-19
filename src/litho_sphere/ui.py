"""Desktop GUI (Tkinter): `litho-ui`.

Left: live preview of the ball (photo + light cap, preview.py), redrawn on
every parameter change. Right: photo (from photos/), parameters (defaults
from sphere/defaults.toml / the cap model's toml, caps/models.py), and Generate, which runs the same
commands as the CLI (litho-sphere, litho-cap, litho-lid) one after the other
in a subprocess, with their output in the log. Files go to output/.

Named settings ("Impostazioni"): every parameter + the cap options saved as
presets/<name>.toml in the work folder, to reuse them for other balls. With
"Più foto" on, presets also hold each photo's settings ([photo.1], …) and
only those presets are listed. Once one is loaded or saved, any change to
what it holds turns its name orange with "● modificate" (dirty_items).

"Più foto" (advanced tab): different photos around the ball, one equal
sector each, every photo with its own position / crop / tone settings
(config.PHOTO_KEYS); Generate passes them as `--photo-param N KEY=VALUE`.

"Decorazione" (panel under the tabs): a picture (decorations/…, e.g. the
snowflake) between the photos, scaled to the room they leave free, with its
own size and tone (SphereConfig deco_*); Generate passes `--decoration FILE`.

"Sfumatura bordi" (edge_fade per photo, deco_edge_fade for the decoration):
white vignette inside the edges; "Scurezza sfumatura" (edge_fade_tone,
deco_edge_fade_tone) = the grey it fades to (0 = pure white); "☆" next to
them makes the shown value the one the window opens with (ui.json,
`load_start_fade`).

`litho-ui --install-desktop` / `--uninstall-desktop`: applications-menu
entry (desktop.py). Labels are in Italian (the user's language).
"""

from __future__ import annotations

import argparse
import json
import os
import queue
import subprocess
import sys
import threading
import traceback
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path

from litho_sphere.caps.models import CAP_MODELS, DEFAULT_CAP_MODEL, LID_DIR, CapModel
from litho_sphere.decorations import DECORATIONS, DECORATIONS_DIR
from litho_sphere.sphere.config import (
    PHOTO_KEYS,
    SphereConfig,
    load_defaults,
    photo_configs,
)

WM_CLASS = "litho-sphere"  # Tk window class: the menu entry matches "Litho-sphere"
VIEW_LON, VIEW_ELEV = 0.0, 0.0  # start view: front face, at the equator height (deg)
VIEW_SNAP = 4.0  # view sliders snap to the start view within this (deg)
PAN_STEP = 10  # arrow buttons move the photo by this much (% of the margin)
UI_SCALES = (0.75, 1.0, 1.25)  # "Interfaccia" zoom choices (fonts, text width, preview)
# Wheel / touchpad events (X11 before Tk 9 sends Button-4/5; TouchpadScroll is Tk 9).
WHEEL_EVENTS = tuple(f"<{m}{e}>" for m in ("", "Shift-", "Alt-", "Shift-Alt-", "Control-")
                     for e in ("MouseWheel", "Button-4", "Button-5")) + ("<TouchpadScroll>",)
WRAP = 520  # wrap width of the long texts on the right at 100 % (px)
CAP_PICTURE_W, CAP_PICTURE_RATIO = 440, 0.6  # cap model picture at 100 % (px), height/width
PARAM_PICTURE = (300, 170)  # CapModel.pictures at 100 % (px)
TOOLTIP_MS = 400  # pointer still on a symbol button this long: its name pops up
TONE_KEYS = ("gamma", "contrast", "shadows", "invert")  # PHOTO_KEYS in the "Tono" box
PRESETS_DIR = "presets"  # named settings, in the work folder
PRESET_OPTIONS = ("use_cap", "flip", "keep_ball", "use_deco")  # GUI checkboxes saved with a preset
# "Sfumatura bordi" + "Scurezza sfumatura": ☆ = value at startup.
FADE_KEYS = ("edge_fade", "edge_fade_tone", "deco_edge_fade", "deco_edge_fade_tone")
# Their names in the list of unsaved changes ("● modificate").
DIRTY_OPTIONS = {"use_cap": "tappo", "flip": "capovolta",
                 "keep_ball": "tieni anche la palla senza tappo",
                 "use_deco": "decorazione", "decoration": "immagine decorazione"}
DEFAULT_DECORATION = f"{DECORATIONS_DIR}/{next(iter(DECORATIONS))}"  # the snowflake
PHOTO_EXT = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff", ".gif"}


@dataclass
class Spec:
    """One parameter in the form."""

    name: str
    label: str
    hint: str
    kind: str = "float"  # float | int | choice | bool
    rng: tuple[float, float, float] = (0.0, 100.0, 0.1)  # from, to, step
    choices: tuple[str, ...] = ()
    slider: bool = False


SPHERE_SECTIONS: list[tuple[str, list[Spec]]] = [
    ("Posizione della foto", [
        Spec("lat_max", "Bordo alto (°)", "Latitudine del bordo alto della foto "
             "(90 = polo in alto). Sopra ~55° la copre il tappo.", rng=(-89, 90, 1),
             slider=True),
        Spec("lat_min", "Bordo basso (°)", "Latitudine del bordo basso della foto "
             "(-90 = polo in basso).", rng=(-90, 89, 1), slider=True),
        Spec("faces", "Copie intorno", "Quante copie della foto intorno alla palla "
             "(2 = davanti e dietro).", kind="int", rng=(1, 8, 1)),
        Spec("lon_span", "Larghezza (°)", "Larghezza della foto su ogni copia, al massimo "
             "360 / copie.", rng=(1, 360, 1), slider=True),
        Spec("lon_center", "Rotazione (°)", "Dove sta il centro della prima copia.",
             rng=(-180, 180, 1), slider=True),
        Spec("fit", "Adatta", "crop = riempie l'area tagliando i bordi; stretch = "
             "riempie deformando; contain = foto intera, bianco intorno.",
             kind="choice", choices=("crop", "stretch", "contain")),
        Spec("zoom", "Zoom", "Ingrandisce il centro della foto (1.5 = 150%): toglie i "
             "bordi, stessa dimensione sulla palla.", rng=(1, 4, 0.05), slider=True),
        Spec("pan_x", "Sposta ← → (%)", "Sposta la foto nel suo riquadro quando zoom o "
             "ritaglio ne tagliano una parte: % del margine, + = a destra, 0 = centrata. "
             "Senza margine orizzontale non fa niente.", rng=(-100, 100, 1), slider=True),
        Spec("pan_y", "Sposta ↓ ↑ (%)", "Come sopra, in verticale: + = in alto.",
             rng=(-100, 100, 1), slider=True),
        Spec("edge_fade", "Sfumatura bordi (mm)", "Vignetta bianca: per questa larghezza, "
             "dentro i 4 bordi, la foto sfuma verso il bianco (parete sottile; un grigio "
             "con «Scurezza sfumatura»), così non "
             "finisce con un taglio netto. 0 = spenta. I lati che toccano la copia "
             "successiva (foto larga quanto tutta la copia) restano uniti, senza "
             "sfumatura. Nella scheda «Palla e foto», ☆ accanto al campo = apri sempre il "
             "programma con il valore mostrato (★ = è già quello di apertura).",
             rng=(0, 20, 0.5)),
        Spec("edge_fade_tone", "Scurezza sfumatura (%)", "Il tono a cui arriva la "
             "«Sfumatura bordi» sul bordo: 0 = bianco assoluto (la parete scende fino allo "
             "spessore del bianco), più alto = un grigio più scuro, 100 = nero. Con gli "
             "spessori predefiniti circa 48 = come la parete liscia: nessun avvallamento "
             "lungo il bordo. Conta solo con la sfumatura accesa. ☆ = apri sempre il "
             "programma con il valore mostrato.", rng=(0, 100, 1), slider=True),
    ]),
    ("Palla", [
        Spec("diameter", "Diametro (mm)", "Diametro esterno della palla liscia.",
             rng=(30, 150, 1)),
        Spec("base_thickness", "Parete liscia (mm)",
             "Spessore della palla fuori dalla foto; il rilievo parte da qui.",
             rng=(0.4, 5, 0.1)),
        Spec("min_thickness", "Spessore bianco (mm)",
             "Parete dove la foto è bianca: più sottile = più luce.", rng=(0.2, 5, 0.1)),
        Spec("max_thickness", "Spessore nero (mm)",
             "Parete dove la foto è nera: più spessa = meno luce.", rng=(0.4, 6, 0.1)),
        Spec("relief_side", "Rilievo", "outer = rilievo fuori, liscia dentro; "
             "inner = liscia fuori, rilievo dentro.", kind="choice",
             choices=("outer", "inner")),
    ]),
    ("Tono", [
        Spec("gamma", "Gamma", "< 1 schiarisce, > 1 scurisce.", rng=(0.2, 3, 0.05)),
        Spec("contrast", "Contrasto", "> 1 più contrasto, < 1 meno.", rng=(0.2, 3, 0.05)),
        Spec("shadows", "Ombre (%)", "Cambia solo le zone scure: + = più chiare (per "
             "esempio gli occhi troppo neri), - = più scure, 0 = spento. Il resto della "
             "foto non cambia. Più ci si allontana da 0, più l'effetto è forte e tocca "
             "anche toni meno scuri: a 50 o a -50 cambia solo ciò che è più scuro del "
             "grigio medio.", rng=(-100, 100, 5), slider=True),
        Spec("invert", "Negativo", "Inverte chiari e scuri.", kind="bool"),
    ]),
    ("Mesh", [
        Spec("resolution", "Risoluzione (mm)", "Distanza tra i vertici sulla foto: più "
             "piccola = più dettaglio, file più grande (0.1 ≈ 3.6 M triangoli).",
             rng=(0.05, 1, 0.05)),
        Spec("smooth_resolution", "Risoluzione liscia (mm)", "Lato dei triangoli fuori "
             "dalla foto; 0 = automatica (4 × risoluzione).", rng=(0, 3, 0.1)),
        Spec("top_edge_angle", "Rampa bordo alto (°)", "Il rilievo scuro sul bordo alto "
             "della foto (lato tappo) sale a rampa invece che a gradino, così stampando a "
             "testa in giù non sporge nel vuoto. Angolo della rampa sopra l'orizzontale, in "
             "stampa: 0 = gradino orizzontale (più corto), 30 = come la palla al taglio del "
             "tappo, più alto = rampa più lunga. Solo con rilievo outer.", rng=(0, 80, 5)),
    ]),
]

# "Decorazione" panel: shown when the decoration is on (SphereConfig deco_*).
DECO_SPECS: list[Spec] = [
    Spec("deco_size", "Dimensione (%)", "Grandezza del disegno della decorazione (per "
         "esempio il fiocco), in % del cerchio più grande che entra tra le foto: 100 = "
         "tocca i bordi delle foto.", rng=(10, 100, 5)),
    Spec("deco_invert", "Negativo", "Inverte chiari e scuri della decorazione. Acceso "
         "(predefinito): il fiocco bianco su nero viene scuro, in rilievo, su uno sfondo "
         "chiaro.", kind="bool"),
    Spec("deco_edge_fade", "Sfumatura bordi (mm)", "Come la sfumatura della foto, per lo "
         "spazio della decorazione: per questa larghezza, dentro i suoi 4 bordi, "
         "decorazione e sfondo sfumano verso il bianco. Con la stessa sfumatura sulla "
         "foto il passaggio foto → decorazione diventa una striscia chiara continua. "
         "0 = spenta. ☆ = apri sempre il programma con il valore mostrato (★ = è già "
         "quello di apertura).", rng=(0, 20, 0.5)),
    Spec("deco_edge_fade_tone", "Scurezza sfumatura (%)", "Come la scurezza della "
         "sfumatura della foto, per la decorazione: 0 = sfuma fino al bianco assoluto, "
         "più alto = fino a un grigio più scuro, 100 = nero. ☆ = apri sempre il programma "
         "con il valore mostrato.", rng=(0, 100, 1)),
    Spec("deco_contrast", "Contrasto", "Come il contrasto della foto, solo per la "
         "decorazione (sfondo compreso): < 1 avvicina disegno e sfondo al grigio medio.",
         rng=(0.1, 3, 0.05)),
    Spec("deco_gamma", "Gamma", "Come il gamma della foto, solo per la decorazione: < 1 "
         "schiarisce, > 1 scurisce.", rng=(0.2, 3, 0.05)),
    Spec("deco_shadows", "Ombre (%)", "Come «Ombre» della foto, solo per la decorazione: + "
         "schiarisce le zone scure, - le scurisce, 0 = spento.", rng=(-100, 100, 5)),
    Spec("deco_blend", "Raccordo con le foto", "Acceso: il passaggio da foto a decorazione "
         "diventa graduale. Lo sfondo della decorazione parte dal bordo vero di ogni foto "
         "(i suoi toni e, per poco, i suoi dettagli) e sfuma, entro circa un quinto della "
         "larghezza dello spazio, nello sfondo della decorazione; il disegno resta sopra, "
         "com'è. Viene calcolato apposta per le foto e le misure attuali (una "
         "frazione di secondo). Sostituisce la sfumatura bordi della decorazione (che "
         "intanto è spenta) e, sui lati verso la decorazione, quella delle foto; in alto e "
         "in basso la sfumatura delle foto resta.", kind="bool"),
]
DECO_KEYS = tuple(s.name for s in DECO_SPECS)


# ---------------------------------------------------------------- commands
def _py(module: str, func: str) -> list[str]:
    return [sys.executable, "-c", f"import sys; from {module} import {func}; sys.exit({func}())"]


def _opts(values: dict, defaults: dict) -> list[str]:
    """--options for the values that differ from the defaults."""
    out: list[str] = []
    for k, v in values.items():
        if v == defaults[k]:
            continue
        opt = "--" + k.replace("_", "-")
        if isinstance(v, bool):  # default true: --no-<option>
            out += [opt] if v else [f"--no-{opt[2:]}"]
        else:
            out += [opt, f"{v:g}" if isinstance(v, float) else str(v)]
    return out


@dataclass
class Job:
    title: str
    argv: list[str]
    output: Path


def _photo_opts(per_photo: list[dict], defaults: dict) -> list[str]:
    """--photo-param N KEY=VALUE for the per-photo values that differ from
    the defaults."""
    out: list[str] = []
    for i, values in enumerate(per_photo, 1):
        for k, v in values.items():
            if v != defaults[k]:
                text = ("true" if v else "false") if isinstance(v, bool) else (
                    f"{v:g}" if isinstance(v, float) else str(v))
                out += ["--photo-param", str(i), f"{k}={text}"]
    return out


def lid_job(name: str, cap: dict, out_dir: Path,
            cap_model: str = DEFAULT_CAP_MODEL) -> Job | None:
    """The litho-lid command for the cap model `cap_model` with the parameters
    `cap`, None if the model has no lid. The lid goes to out_dir/LID_DIR/
    <model's lid_file, lid.stl>, or <name>_<lid_file> if its parameters differ
    from the defaults."""
    model = CAP_MODELS[cap_model]
    if model.make_lid is None:
        return None
    params = model.lid_params()
    lid_opts = _opts({k: v for k, v in cap.items() if k in params}, model.defaults())
    model_opt = [] if cap_model == DEFAULT_CAP_MODEL else ["--model", cap_model]
    lid = out_dir / LID_DIR / (model.lid_file if not lid_opts
                               else f"{name}_{model.lid_file}")
    return Job("Coperchio", _py("litho_sphere.caps.cli", "lid_main")
               + ["-o", str(lid)] + model_opt + lid_opts, lid)


def build_jobs(photo: Path | list[Path], name: str, sphere: dict, cap: dict | None,
               flip: bool, out_dir: Path, per_photo: list[dict] | None = None,
               cap_model: str = DEFAULT_CAP_MODEL,
               decoration: Path | None = None) -> list[Job]:
    """The CLI commands Generate runs: ball, then (with the cap) cap and lid.
    `cap` = the parameters of the cap model `cap_model` (caps/models.py); lid:
    see lid_job. Several photos: a list of paths + per_photo (their own
    PHOTO_KEYS values; the sphere dict's ones are then unused). `decoration`:
    picture between the photos (its deco_* settings are passed only then)."""
    ball = out_dir / f"{name}.stl"
    defaults = load_defaults()
    if decoration is None:
        sphere = {k: v for k, v in sphere.items() if k not in DECO_KEYS}
    if per_photo is None:
        argv = [str(photo)] + _opts(sphere, defaults)
    else:
        shared = {k: v for k, v in sphere.items() if k not in PHOTO_KEYS and k != "faces"}
        argv = ([str(p) for p in photo] + _opts(shared, defaults)
                + _photo_opts(per_photo, defaults))
    n_photos = 1 if per_photo is None else len(photo)
    if decoration is not None:
        argv[n_photos:n_photos] = ["--decoration", str(decoration)]
    jobs = [Job("Palla", _py("litho_sphere.sphere.cli", "main") + argv[:n_photos]
                + ["-o", str(ball)] + argv[n_photos:], ball)]
    if cap is None:
        return jobs
    model = CAP_MODELS[cap_model]
    d = model.defaults()
    model_opt = [] if cap_model == DEFAULT_CAP_MODEL else ["--model", cap_model]
    capped = out_dir / f"{name}_cap.stl"
    params = model.cap_params()
    jobs.append(Job("Tappo", _py("litho_sphere.caps.cli", "main")
                    + [str(ball), "-o", str(capped)] + (["--flip"] if flip else []) + model_opt
                    + _opts({k: v for k, v in cap.items() if k in params}, d), capped))
    lid = lid_job(name, cap, out_dir, cap_model)
    return jobs if lid is None else [*jobs, lid]


def housing_job(name: str, sphere: dict, cap: dict, out_dir: Path,
                cap_model: str = DEFAULT_CAP_MODEL) -> Job | None:
    """The litho-housing command: the light housing of `cap_model` alone, for
    a ball with the `sphere` diameter and plain wall (base_thickness); None if
    the model can't make it. Goes to out_dir/<model's housing_file>, or
    <name>_<housing_file> if anything differs from the defaults."""
    model = CAP_MODELS[cap_model]
    if model.make_housing is None:
        return None
    d = SphereConfig()
    ball = {"diameter": sphere.get("diameter", d.diameter),
            "wall": sphere.get("base_thickness", d.base_thickness)}
    params = model.cap_params()
    opts = (_opts(ball, {"diameter": d.diameter, "wall": d.base_thickness})
            + _opts({k: v for k, v in cap.items() if k in params}, model.defaults()))
    model_opt = [] if cap_model == DEFAULT_CAP_MODEL else ["--model", cap_model]
    out = out_dir / (model.housing_file if not opts else f"{name}_{model.housing_file}")
    return Job("Alloggio luce", _py("litho_sphere.caps.cli", "housing_main")
               + ["-o", str(out)] + model_opt + opts, out)


def list_photos(folder: Path) -> list[Path]:
    if not folder.is_dir():
        return []
    return sorted((p for p in folder.iterdir() if p.suffix.lower() in PHOTO_EXT),
                  key=lambda p: p.name.lower())


# ---------------------------------------------------------------- presets
def preset_path(folder: Path, name: str) -> Path:
    """File of the named settings `name`; ValueError for an unusable name."""
    name = name.strip()
    if not name:
        raise ValueError("serve un nome")
    if "/" in name or "\\" in name or name.startswith("."):
        raise ValueError("il nome non può contenere «/» o «\\» né iniziare con «.»")
    return folder / f"{name}.toml"


def list_presets(folder: Path, multi: bool | None = None) -> list[str]:
    """Preset names; `multi` True / False = only the "Più foto" ones (with
    [photo.N] sections) / only the others (None = all)."""
    if not folder.is_dir():
        return []
    names = []
    for p in folder.glob("*.toml"):
        if multi is not None:
            try:
                is_multi = bool(load_preset(p)["photos"])
            except (OSError, ValueError):
                is_multi = False  # broken file: listed with the normal ones
            if is_multi != multi:
                continue
        names.append(p.stem)
    return sorted(names, key=str.lower)


def _toml_value(v) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return repr(v)
    return json.dumps(str(v), ensure_ascii=False)  # a valid TOML basic string


def save_preset(path: Path, sphere: dict, cap: dict, options: dict,
                photos: list[dict] | None = None) -> None:
    """Write the settings as TOML: [sphere] = SphereConfig fields, [cap] =
    `model` (cap model key) + that model's parameters (all of them, so a
    preset doesn't change if the defaults do),
    [options] = the GUI checkboxes. "Più foto" presets add, in order,
    [photo.1], [photo.2], … = each photo's PHOTO_KEYS + `file` (its name when
    saved, shown to tell which photos to add, in which order)."""
    lines = [f"# Litho Sphere settings ({path.stem}), written by litho-ui."]
    sections = [("sphere", sphere), ("cap", cap), ("options", options)]
    sections += [(f"photo.{i}", ph) for i, ph in enumerate(photos or [], start=1)]
    for sec, values in sections:
        lines += ["", f"[{sec}]"] + [f"{k} = {_toml_value(v)}" for k, v in values.items()]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def load_preset(path: Path) -> dict:
    """{"sphere": {...}, "cap": {...}, "options": {...}, "photos": [{...}, …]}
    (missing sections empty; photos in [photo.N] order, [] for a one-photo
    preset). ValueError if the file is not valid TOML."""
    import tomllib

    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as e:
        raise ValueError(f"{path.name}: file non valido ({e})") from None
    out = {sec: dict(data.get(sec, {})) for sec in ("sphere", "cap", "options")}
    photos = data.get("photo", {})
    if not isinstance(photos, dict) or not all(
            k.isdigit() and isinstance(v, dict) for k, v in photos.items()):
        raise ValueError(f"{path.name}: sezioni [photo.N] non valide")
    out["photos"] = [dict(photos[k]) for k in sorted(photos, key=int)]
    return out


# ---------------------------------------------------------------- GUI
def run_gui(workdir: Path) -> None:
    import tkinter as tk
    from tkinter import filedialog, messagebox, simpledialog, ttk
    from tkinter import font as tkfont

    import numpy as np
    from PIL import ImageTk

    from litho_sphere.preview import BACKGROUND, PreviewRenderer, icon, shrink
    from litho_sphere.sphere.image import load_grayscale, pan_room

    no_photo = np.ones((2, 2), dtype=np.float32)  # placeholder ball (same object: cached)

    class Param:
        def __init__(self, spec: Spec, default) -> None:
            self.spec, self.default = spec, default
            if spec.kind == "bool":
                self.var: tk.Variable = tk.BooleanVar(value=bool(default))
            else:
                self.var = tk.StringVar(value=self.fmt(default))

        @staticmethod
        def fmt(v) -> str:
            return f"{v:g}" if isinstance(v, float) else str(v)

        def get(self):
            return self.parse(self.spec, self.var.get())

        @staticmethod
        def parse(s: Spec, v):
            """Value of a field's raw content (the var's value), checked."""
            if s.kind == "bool":
                return bool(v)
            if s.kind == "choice":
                return v
            try:
                x = float(str(v).replace(",", "."))
            except ValueError:
                raise ValueError(f"{s.label}: «{v}» non è un numero") from None
            if s.kind == "int":
                if x != int(x):
                    raise ValueError(f"{s.label}: serve un numero intero")
                return int(x)
            return x

        def reset(self) -> None:
            self.var.set(self.default if self.spec.kind == "bool" else self.fmt(self.default))

    class ScrollFrame(ttk.Frame):
        """A vertically scrollable frame (mouse wheel while the pointer is on it)."""

        def __init__(self, parent) -> None:
            super().__init__(parent)
            self.canvas = tk.Canvas(self, highlightthickness=0, borderwidth=0)
            bar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
            self.inner = ttk.Frame(self.canvas)
            self.inner.bind("<Configure>", lambda e: self.canvas.configure(
                scrollregion=self.canvas.bbox("all")))
            win = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
            self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(
                win, width=e.width))
            self.canvas.configure(yscrollcommand=bar.set)
            self.canvas.pack(side="left", fill="both", expand=True)
            bar.pack(side="right", fill="y")
            self.bind("<Enter>", self._bind_wheel)
            self.bind("<Leave>", self._unbind_wheel)

        def _wheel(self, event) -> None:
            if event.num == 4 or getattr(event, "delta", 0) > 0:
                self.canvas.yview_scroll(-2, "units")
            else:
                self.canvas.yview_scroll(2, "units")

        def _bind_wheel(self, _e) -> None:
            for seq in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
                self.bind_all(seq, self._wheel)

        def _unbind_wheel(self, _e) -> None:
            for seq in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
                self.unbind_all(seq)

    class App:
        def __init__(self, root: tk.Tk) -> None:
            self.root = root
            self.workdir = workdir
            self.photos_dir = workdir / "photos"
            self.decor_dir = workdir / DECORATIONS_DIR  # standard pictures (snowflake…)
            self.out_dir = workdir / "output"
            self.presets_dir = workdir / PRESETS_DIR
            self.params: dict[str, Param] = {}
            self.cap_params: dict[str, Param] = {}  # of the selected cap model
            self._photo_cache: dict[Path, np.ndarray] = {}
            self._photo_px: dict[Path, tuple[int, int]] = {}  # full size (w, h)
            # "Più foto": [{"path": Path, "raw": {key: field content}, "sector": deg,
            # "saved": its [photo.N] in the active preset, None if it has none}]
            self.slots: list[dict] = []
            self.slot_sel: int | None = None
            self.slot_params: dict[str, Param] = {}
            self._pending = None
            self._tkimg = None
            self.renderer = PreviewRenderer()  # keeps the work between frames
            self.proc: subprocess.Popen | None = None
            self.cancelled = False
            self.q: queue.Queue = queue.Queue()

            root.title("Litho Sphere — palline litofania")
            self._icon = ImageTk.PhotoImage(icon(64))
            root.iconphoto(True, self._icon)
            self.full_size = max(360, min(640, root.winfo_screenheight() - 260))
            self.size = self.full_size
            # Named fonts at 100 % (+ the log's), scaled by set_ui_scale().
            self.log_font = tkfont.Font(
                root, family=tkfont.nametofont("TkFixedFont").actual("family"), size=9)
            self._fonts = [(f, int(f.cget("size")))
                           for f in [*(tkfont.nametofont(n) for n in tkfont.names(root)
                                       if n.startswith("Tk")), self.log_font]]
            self._wrapped: list[tuple[ttk.Label, str]] = []  # (label, "preview" | "right")
            self.ui_scale = tk.StringVar()
            self._build()
            self.refresh_photos()
            self.set_ui_scale(load_ui_scale(), save=False)
            self.schedule_preview()
            root.protocol("WM_DELETE_WINDOW", self.on_close)
            root.after(100, self._poll)

        # ------------------------------------------------------------ layout
        def _build(self) -> None:
            root = self.root
            # Explanations: a small "ⓘ" opens a popup (show_info); any click,
            # wheel, Esc or window move/resize closes it.
            self._info_pop: tk.Toplevel | None = None
            # Loaded / saved "Più foto" preset: {"name", "photos": [{file, PHOTO_KEYS}]}.
            self.multi_preset: dict | None = None
            self.showing_original = False  # list box shows the preset's file list
            # Loaded / saved preset: {"name", "sphere", "model", "cap"}; the
            # fields' "↺" go back to its values (else to the defaults).
            self.active_preset: dict | None = None
            self._resets: list[tuple[ttk.Label, Callable[[], str]]] = []
            self._section_heads: list[Callable[[], None]] = []  # foldable sections' titles
            self._info_anchor = None
            # The wheel only scrolls: Tk's own bindings that change a number
            # (spinbox), a drop-down choice (combobox) or the tab (notebook) are
            # removed, so the event goes on to the panel's scrolling (bind_all).
            for cls in ("TSpinbox", "TCombobox", "TNotebook", "TScale", "Spinbox", "Scale"):
                for seq in WHEEL_EVENTS:
                    try:
                        root.bind_class(cls, seq, "")
                    except tk.TclError:  # event unknown to this Tk version
                        pass
            for seq in ("<Button-1>", "<Button-4>", "<Button-5>", "<MouseWheel>",
                        "<Escape>"):
                root.bind(seq, lambda e: self.close_info(), add="+")
            root.bind("<Configure>", lambda e: e.widget is root and self.close_info(),
                      add="+")
            root.bind("<FocusOut>", lambda e: root.after(
                50, lambda: self._focus_elsewhere() and self.close_info()), add="+")
            self.pan_info = tk.StringVar()
            main = ttk.Frame(root, padding=8)
            main.pack(fill="both", expand=True)
            left = ttk.Frame(main)
            left.pack(side="left", fill="y")
            right = ttk.Frame(main, padding=(10, 0, 0, 0))
            right.pack(side="left", fill="both", expand=True)

            # Left: preview + view controls + info.
            self.preview = ttk.Label(left, anchor="center")
            self.preview.pack()
            view = ttk.Frame(left)
            view.pack(fill="x", pady=(6, 0))
            self.view_lon = tk.DoubleVar(value=VIEW_LON)
            self.view_elev = tk.DoubleVar(value=VIEW_ELEV)
            self.show_outline = tk.BooleanVar(value=True)
            self._view_slider(view, 0, "Gira la vista", self.view_lon, -180, 180, VIEW_LON)
            self._view_slider(view, 1, "Inclina la vista", self.view_elev, -60, 60,
                              VIEW_ELEV)
            ttk.Button(view, text="Vista iniziale", command=self.reset_view).grid(
                row=0, column=3, sticky="ew")
            ttk.Checkbutton(view, text="Contorno foto", variable=self.show_outline,
                            command=self.schedule_preview).grid(row=1, column=3, sticky="w")
            view.columnconfigure(1, weight=1)
            self.info = tk.StringVar()
            self.warn = tk.StringVar()
            for lab, pad in (
                    (ttk.Label(left, textvariable=self.info, justify="left"), (6, 0)),
                    (ttk.Label(left, textvariable=self.warn, justify="left",
                               foreground="#c25a00"), 0),
                    (ttk.Label(left, text="Blu: bordo della foto. Scuro sotto il coperchio: "
                               "la base interna del tappo, lì non passa luce (arancione se "
                               "c'è foto).", foreground="#666", justify="left"), (4, 0))):
                lab.pack(fill="x", pady=pad)
                self._wrapped.append((lab, "preview"))

            # Right: named settings + photo chooser.
            top = ttk.Frame(right)
            top.pack(fill="x")
            ttk.Label(top, text="Impostazioni").grid(row=0, column=0, sticky="w",
                                                     padx=(0, 4), pady=(0, 4))
            self.preset_var = tk.StringVar()
            cell = ttk.Frame(top)
            cell.grid(row=0, column=1, sticky="ew", padx=4, pady=(0, 4))
            self.preset_box = ttk.Combobox(cell, textvariable=self.preset_var,
                                           state="readonly")
            self.preset_box.pack(side="left", fill="x", expand=True)
            # Shown while the values differ from the active preset (_update_dirty).
            self.saved_state: dict | None = None
            self.dirty_mark = ttk.Label(cell, text="", foreground="#c25a00", cursor="hand2")
            self.dirty_mark.pack(side="left", padx=(4, 0))
            self._tooltip(self.dirty_mark, lambda: (
                "Modificate rispetto alle impostazioni salvate: "
                + ", ".join(self.dirty_items()) + ". Salva… per tenerle."
                if self.dirty_items() else ""))
            style = ttk.Style(root)
            style.map("Dirty.TCombobox", foreground=[("readonly", "#c25a00")])
            self.preset_box.bind("<<ComboboxSelected>>", lambda e: self.load_preset())
            ttk.Button(top, text="Salva…", command=self.save_preset).grid(
                row=0, column=2, pady=(0, 4))
            ttk.Button(top, text="Elimina", command=self.delete_preset).grid(
                row=0, column=3, padx=(4, 0), pady=(0, 4))
            self._info(top, (
                "Impostazioni: salva con un nome tutti i parametri (palla, foto, tappo) "
                f"in {PRESETS_DIR}/ per riusarli con altre palle; sceglile dall'elenco "
                "per ricaricarle. La foto non fa parte delle impostazioni.\n\n"
                "Con «Più foto» attivo l'elenco mostra solo le impostazioni salvate con "
                "più foto, e Salva… salva anche quelle di ogni foto, in ordine (foto 1, "
                "2, 3…); caricandole valgono per le foto dell'elenco nello stesso ordine.")).grid(
                    row=0, column=4, pady=(0, 4))
            self.refresh_presets()
            photo_lab = ttk.Label(top, text="Foto")
            photo_lab.grid(row=1, column=0, sticky="w")
            self.photo_var = tk.StringVar()
            self.photo_box = ttk.Combobox(top, textvariable=self.photo_var, width=34)
            self.photo_box.grid(row=1, column=1, sticky="ew", padx=4)
            self.photo_box.bind("<<ComboboxSelected>>", lambda e: self.on_photo())
            browse = ttk.Button(top, text="Sfoglia…", command=self.browse)
            browse.grid(row=1, column=2)
            reload = ttk.Button(top, text="↻", width=3, command=self.refresh_photos)
            reload.grid(row=1, column=3, padx=(4, 0))
            self._tooltip(reload, "Aggiorna l'elenco delle foto")
            # The whole row is greyed out while "Più foto" is on (on_multi).
            self._main_photo_widgets = [photo_lab, self.photo_box, browse, reload]
            top.columnconfigure(1, weight=1)
            # Disabled comboboxes: grey text too, not only the arrow.
            style = ttk.Style(root)
            style.map("TCombobox", foreground=[
                ("disabled", "#8c8c8c"), *style.map("TCombobox", "foreground")])
            # Shown under the row only while "Più foto" is on.
            self.multi_banner = ttk.Label(
                right, foreground="#c25a00", justify="left",
                text="⚠ «Più foto» è attivo: la foto qui sopra non si può scegliere e non "
                     "viene usata. Le foto della palla si scelgono in Avanzate → scheda "
                     "«Più foto».")
            self._wrapped.append((self.multi_banner, "right"))
            self._banner_after = top
            self.photo_info = tk.StringVar()
            bar = ttk.Frame(right)
            bar.pack(fill="x")
            ttk.Label(bar, textvariable=self.photo_info, foreground="#666").pack(
                side="left")
            # Last session's choice; off on the very first start.
            self.advanced = tk.BooleanVar(value=load_ui_setting("advanced", False) is True)
            self._info(bar, (
                "Avanzate: mostra le schede «Tono e mesh», «Più foto» e «Tappo luce». "
                "Nascoste, i loro valori valgono lo stesso (predefiniti, o quelli delle "
                "impostazioni caricate).")).pack(side="right")
            adv = ttk.Checkbutton(bar, text="Avanzate", variable=self.advanced,
                                  command=self.show_advanced)
            adv.pack(side="right")
            self._info(bar, (
                "Interfaccia: ingrandisce o rimpicciolisce testi e finestra (a 75 % "
                "anche l'anteprima, per gli schermi piccoli). Resta salvata per le "
                "prossime volte.")).pack(side="right", padx=(0, 12))
            zoom = ttk.Combobox(bar, textvariable=self.ui_scale, state="readonly", width=6,
                                values=[f"{s:.0%}" for s in UI_SCALES])
            zoom.pack(side="right")
            zoom.bind("<<ComboboxSelected>>", lambda e: self.set_ui_scale(
                float(self.ui_scale.get().rstrip("%")) / 100))
            ttk.Label(bar, text="Interfaccia").pack(side="right", padx=(0, 4))
            self.adv_note = tk.StringVar()
            # Click on the note = which advanced settings differ.
            note = ttk.Label(bar, textvariable=self.adv_note, foreground="#c25a00",
                             cursor="hand2")
            note.pack(side="right", padx=(0, 6))
            note.bind("<Button-1>", lambda e: self.toggle_info(note, lambda: (
                "Impostazioni avanzate diverse dai predefiniti: "
                + ", ".join(self._adv_changed) + ".")))
            self._adv_changed: list[str] = []

            nb = ttk.Notebook(right)
            nb.pack(fill="both", expand=True, pady=(6, 6))
            self.notebook, self.adv_pages = nb, []
            d = SphereConfig()
            raw = load_defaults()
            self.multi_note = tk.StringVar()
            for title, secs in (("Palla e foto", SPHERE_SECTIONS[:2]),
                                ("Tono e mesh", SPHERE_SECTIONS[2:])):
                page = ScrollFrame(nb)
                nb.add(page, text=title)
                lab = ttk.Label(page.inner, textvariable=self.multi_note, foreground="#c25a00",
                                justify="left")
                lab.pack(fill="x", padx=6)
                self._wrapped.append((lab, "right"))
                for sec, specs in secs:
                    self._section(page.inner, sec, specs,
                                  {s.name: raw.get(s.name, getattr(d, s.name)) for s in specs},
                                  self.params, self._main_ref)
                    if sec == "Posizione della foto":
                        self._main_photo_widgets += self._pan_pad(
                            page.inner, self.params, self.pan_info)
                if title != "Palla e foto":
                    self.adv_pages.append(page)
                else:
                    row = ttk.Frame(page.inner)
                    row.pack(fill="x", padx=6, pady=(0, 6))
                    b = ttk.Button(row, text="Larghezza senza ritaglio",
                                   command=self.no_crop_width)
                    b.pack(side="left")
                    self._main_photo_widgets.append(b)
                    self._nocrop_btn = b
                    ttk.Button(row, text="Valori predefiniti",
                               command=self.reset).pack(side="right")
            self._main_photo_widgets += [w for k in (*PHOTO_KEYS, "faces")
                                         for w in self.params[k].widgets]
            self._multi_page(nb, raw)
            page = ScrollFrame(nb)
            nb.add(page, text="Tappo luce")
            self.adv_pages.append(page)
            self.cap_page = page
            self._cap_page(page.inner)
            nb.bind("<<NotebookTabChanged>>", lambda e: self._show_cap_picture(), add="+")

            # Sections under the tabs that can be reduced to one row (_panel).
            self.panels: dict[str, dict] = {}
            saved = load_ui_setting("collapsed", [])
            self.collapsed: set[str] = set(saved) if isinstance(saved, list) else set()
            self._deco_options(right, raw)
            self._cap_options(right)
            self._fade_stars()
            self.params["deco_blend"].var.trace_add("write", lambda *a: self._show_deco_blend())
            self._show_deco_blend()

            # Generate.
            gen = self._panel(right, "gen", "Genera", padding=(0, 2, 0, 0))
            ttk.Label(gen, text="Nome file").grid(row=0, column=0, sticky="w")
            self.name_var = tk.StringVar()
            ttk.Entry(gen, textvariable=self.name_var).grid(row=0, column=1, sticky="ew",
                                                            padx=4)
            self.keep_ball = tk.BooleanVar(value=False)
            ttk.Checkbutton(gen, text="Tieni anche la palla senza tappo",
                            variable=self.keep_ball).grid(row=1, column=0, columnspan=2,
                                                          sticky="w")
            self.gen_btn = ttk.Button(gen, text="Genera", command=self.generate)
            self.gen_btn.grid(row=0, column=2, padx=(4, 0))
            self.stop_btn = ttk.Button(gen, text="Annulla", command=self.cancel,
                                       state="disabled")
            self.stop_btn.grid(row=0, column=3, padx=(4, 0))
            ttk.Button(gen, text="Apri output", command=self.open_output).grid(
                row=1, column=2, columnspan=2, sticky="ew", padx=(4, 0))
            gen.columnconfigure(1, weight=1)
            self.progress = ttk.Progressbar(gen, mode="indeterminate")
            self.progress.grid(row=2, column=0, columnspan=4, sticky="ew", pady=(6, 0))
            self.status = tk.StringVar(value=f"Cartella di lavoro: {self.workdir}")
            lab = ttk.Label(gen, textvariable=self.status, justify="left")
            lab.grid(row=3, column=0, columnspan=4, sticky="w")
            self._wrapped.append((lab, "right"))
            logf = ttk.Frame(gen)
            logf.grid(row=4, column=0, columnspan=4, sticky="nsew", pady=(4, 0))
            self.log = tk.Text(logf, height=9, width=64, wrap="none",
                               font=self.log_font, state="disabled")
            sb = ttk.Scrollbar(logf, orient="vertical", command=self.log.yview)
            self.log.configure(yscrollcommand=sb.set)
            self.log.pack(side="left", fill="both", expand=True)
            sb.pack(side="right", fill="y")
            self.collapsed &= set(self.panels)
            self._layout_panels()
            # Saved with a preset but not redrawing the preview: check them too
            # (after_idle: once the other traces, e.g. the model's fields, ran).
            for var in (*(getattr(self, k) for k in PRESET_OPTIONS), self.deco_var,
                        self.cap_model_var):
                var.trace_add("write", lambda *a: self._queue_dirty())
            self._built = True
            self._refresh_resets()
            self.show_advanced(save=False)

        def set_ui_scale(self, scale: float, save: bool = True) -> None:
            """Interface zoom: fonts, wrap widths and (below 100 %) the preview."""
            for f, size in self._fonts:
                # Tk sizes: > 0 points, < 0 pixels; keep the sign, never 0.
                new = round(abs(size) * scale) or 1
                f.configure(size=new if size > 0 else -new)
            self.size = round(self.full_size * min(scale, 1.0))
            for lab, kind in self._wrapped:
                lab.configure(wraplength=self.size if kind == "preview" else round(WRAP * scale))
            self._tkimg = None  # preview size may have changed: new Tk image
            self.ui_scale.set(f"{scale:.0%}")
            self.schedule_preview()
            if getattr(self, "_built", False):
                self._show_cap_picture()  # new size
                for _lab, redraw in self.cap_param_pics.values():
                    redraw()
            if save:
                try:
                    save_ui_setting("ui_scale", scale)
                except OSError as e:
                    self.status.set(f"Zoom interfaccia non salvato: {e}")

        def ui_scale_value(self) -> float:
            return float(self.ui_scale.get().rstrip("%") or 100) / 100

        def _pan_pad(self, parent, store: dict[str, Param], info: tk.StringVar) -> list:
            """Arrow buttons that move the photo inside its area (pan_x / pan_y
            of `store`); returns the buttons."""
            row = ttk.Frame(parent)
            row.pack(fill="x", padx=6, pady=(0, 4))
            ttk.Label(row, text="Sposta la foto").pack(side="left", padx=(0, 6))
            buttons = []
            for text, key, step in (("←", "pan_x", -PAN_STEP), ("→", "pan_x", PAN_STEP),
                                    ("↑", "pan_y", PAN_STEP), ("↓", "pan_y", -PAN_STEP)):
                b = ttk.Button(row, text=text, width=3,
                               command=lambda k=key, d=step: self.nudge(k, d, store))
                b.pack(side="left", padx=1)
                buttons.append(b)
            b = ttk.Button(row, text="Centra", command=lambda: self.center_photo(store))
            b.pack(side="left", padx=(6, 0))
            buttons.append(b)
            # The margin text changes length: the ⓘ goes on the far right.
            self._info(row, (
                f"Sposta la foto nel suo riquadro sulla palla ({PAN_STEP} % per clic). "
                "Funziona solo dove zoom o ritaglio (Adatta = crop) tagliano via una "
                "parte della foto: il margine disponibile è scritto qui accanto.")).pack(
                    side="right")
            ttk.Label(row, textvariable=info, foreground="#666").pack(
                side="left", padx=(8, 0))
            return buttons

        def nudge(self, key: str, delta: float, store: dict[str, Param] | None = None) -> None:
            p = (self.params if store is None else store)[key]
            try:
                v = p.get()
            except ValueError:
                v = 0.0
            p.var.set(Param.fmt(float(max(-100, min(100, v + delta)))))

        def center_photo(self, store: dict[str, Param] | None = None) -> None:
            for k in ("pan_x", "pan_y"):
                (self.params if store is None else store)[k].reset()

        # ------------------------------------------------------------ explanations
        def _info(self, parent, text) -> ttk.Label:
            """Small "ⓘ" that shows `text` (or `text()`) in a popup when clicked."""
            w = ttk.Label(parent, text="ⓘ", foreground="#1f6fb2", cursor="hand2",
                          padding=(4, 0))
            w.bind("<Button-1>", lambda e: self.toggle_info(w, text))
            return w

        def toggle_info(self, anchor, text) -> str:
            """Click on an ⓘ: open its popup, or close it if already open."""
            if self._info_pop is not None and self._info_anchor is anchor:
                self.close_info()
            else:
                self.show_info(anchor, text() if callable(text) else text)
            return "break"  # not the window's click-closes-the-popup binding

        def show_info(self, anchor, text: str) -> None:
            """Popup with `text` under `anchor` (above it near the screen bottom);
            it floats over the window, so nothing else moves."""
            self.close_info()
            pop = tk.Toplevel(self.root)
            pop.wm_overrideredirect(True)
            lab = tk.Label(pop, text=text, justify="left",
                           wraplength=round(WRAP * 0.75 * self.ui_scale_value()),
                           background="#fffbe6", foreground="#222", relief="solid",
                           borderwidth=1, padx=8, pady=6, font="TkDefaultFont")
            lab.pack()
            lab.bind("<Button-1>", lambda e: self.close_info())
            pop.update_idletasks()
            w, h = pop.winfo_reqwidth(), pop.winfo_reqheight()
            sw, sh = pop.winfo_screenwidth(), pop.winfo_screenheight()
            x = anchor.winfo_rootx() + anchor.winfo_width() - w  # right edges aligned
            y = anchor.winfo_rooty() + anchor.winfo_height() + 2
            if y + h > sh:
                y = anchor.winfo_rooty() - h - 2
            pop.geometry(f"+{max(0, min(x, sw - w))}+{max(0, y)}")
            self._info_pop, self._info_anchor = pop, anchor

        def _tooltip(self, w, text) -> None:
            """Show `text` (or `text()`) while the pointer rests on `w`: for
            buttons with only a symbol. Same floating popup as the ⓘ."""
            timer: list[str] = []

            def stop(_e=None) -> None:
                while timer:
                    self.root.after_cancel(timer.pop())
                if self._info_anchor is w:
                    self.close_info()

            def start(_e) -> None:
                stop()
                timer.append(self.root.after(TOOLTIP_MS, show))

            def show() -> None:
                t = text() if callable(text) else text
                if t:  # "" = nothing to say now (e.g. a hidden "↺")
                    self.show_info(w, t)

            w.bind("<Enter>", start, add="+")
            for seq in ("<Leave>", "<Button-1>", "<Destroy>"):
                w.bind(seq, stop, add="+")

        def _focus_elsewhere(self) -> bool:
            """The keyboard focus left the app (another window was chosen)."""
            try:
                return self.root.focus_displayof() is None
            except (KeyError, tk.TclError):
                return False

        def close_info(self) -> None:
            if self._info_pop is not None:
                self._info_pop.destroy()
                self._info_pop = self._info_anchor = None

        # ------------------------------------------------------------ several photos
        def _multi_page(self, nb, raw: dict) -> None:
            """Advanced tab "Più foto": the photo list and the settings of the
            selected photo."""
            page = ScrollFrame(nb)
            nb.add(page, text="Più foto")
            self.adv_pages.append(page)
            inner = page.inner
            self.multi = tk.BooleanVar(value=False)
            head = ttk.Frame(inner)
            head.pack(fill="x", padx=6, pady=(6, 2))
            ttk.Checkbutton(head, text="Foto diverse intorno alla palla",
                            variable=self.multi, command=self.on_multi).pack(side="left")
            self._info(head, (
                "Foto diverse: al posto delle copie della stessa foto, ogni foto "
                "dell'elenco ha il suo spicchio (360° / numero di foto).")).pack(side="left")
            lab = ttk.Label(inner, foreground="#666", justify="left", text=(
                "La palla è divisa in spicchi uguali, uno per foto, nell'ordine dell'elenco "
                "(da sinistra a destra vista da fuori; la prima è al centro della vista "
                "iniziale). Ogni foto ha posizione, ritaglio e tono suoi; diametro, "
                "spessori, rotazione e mesh sono comuni (schede «Palla e foto» e «Tono e "
                "mesh»)."))
            lab.pack(fill="x", padx=6)
            self._wrapped.append((lab, "right"))

            box = ttk.Frame(inner)
            box.pack(fill="x", padx=6, pady=(6, 2))
            self.slot_list = tk.Listbox(box, height=5, exportselection=False,
                                        activestyle="none")
            self.slot_list.grid(row=0, column=0, rowspan=3, sticky="nsew")
            self.slot_list.bind("<<ListboxSelect>>", lambda e: self._on_slot_click())
            for r, (text, cmd) in enumerate((("Su", lambda: self.move_slot(-1)),
                                             ("Giù", lambda: self.move_slot(1)),
                                             ("Rimuovi", self.remove_slot))):
                ttk.Button(box, text=text, command=cmd).grid(row=r, column=1, sticky="ew",
                                                             padx=(4, 0))
            self.add_var = tk.StringVar()
            self.add_box = ttk.Combobox(box, textvariable=self.add_var, state="readonly",
                                        postcommand=self.refresh_photos)  # new files too
            self.add_box.grid(row=3, column=0, sticky="ew", pady=(4, 0))
            add = ttk.Frame(box)
            add.grid(row=3, column=1, sticky="ew", padx=(4, 0), pady=(4, 0))
            ttk.Button(add, text="Aggiungi", command=self.add_chosen).pack(side="left")
            ttk.Button(add, text="Sfoglia…", command=self.browse_slots).pack(
                side="left", padx=(4, 0))
            self._info(add, (
                "Aggiungi: mette in fondo all'elenco la foto scelta (da photos/) o quelle "
                "scelte con Sfoglia…, con le impostazioni della scheda «Palla e foto». "
                "La stessa foto si può aggiungere più volte.")).pack(side="left")
            orig = ttk.Frame(box)
            orig.grid(row=4, column=0, columnspan=2, sticky="ew", pady=(4, 0))
            self.orig_btn = ttk.Button(orig, text="Mostra lista file originale",
                                       command=self.toggle_original, state="disabled")
            self.orig_btn.pack(side="left")
            self.apply_orig_btn = ttk.Button(orig, text="Applica lista originale",
                                             command=self.apply_original, state="disabled")
            self.apply_orig_btn.pack(side="left", padx=(4, 0))
            self._info(orig, (
                "Si attivano scegliendo in alto delle impostazioni salvate con più foto.\n\n"
                "«Mostra lista file originale»: mostra nel riquadro i file usati al "
                "salvataggio, nell'ordine, e accanto le foto già nell'elenco in quella "
                "posizione: così sai quante foto aggiungere e in che ordine (premi di "
                "nuovo per tornare all'elenco vero).\n\n«Applica lista originale»: cerca "
                "quei file tra le foto (photos/) e le decorazioni e, se li trova tutti "
                "con lo stesso nome, li mette nell'elenco al posto di quelle presenti; "
                "se ne manca anche uno solo non cambia nulla e dice quali mancano.\n\n"
                "Le impostazioni di foto 1, 2, 3… vanno alla 1ª, 2ª, 3ª foto "
                "dell'elenco, anche a quelle aggiunte dopo; con meno foto valgono solo "
                "le prime.")).pack(side="left")
            self.orig_note = tk.StringVar()
            lab = ttk.Label(box, textvariable=self.orig_note, foreground="#666",
                            justify="left")
            lab.grid(row=5, column=0, columnspan=2, sticky="w")
            self._wrapped.append((lab, "right"))
            box.columnconfigure(0, weight=1)

            self.slot_title = tk.StringVar()
            row = ttk.Frame(inner)
            row.pack(fill="x", padx=6, pady=(8, 0))
            ttk.Label(row, textvariable=self.slot_title, font="TkHeadingFont").pack(
                side="left")
            spec = {s.name: s for _, specs in SPHERE_SECTIONS for s in specs}
            pos = [spec[k] for k in PHOTO_KEYS if k not in TONE_KEYS]
            tone = [spec[k] for k in TONE_KEYS]
            self._section(inner, "Posizione e ritaglio di questa foto", pos,
                          {s.name: raw[s.name] for s in pos}, self.slot_params,
                          self._slot_ref)
            self.slot_pan_info = tk.StringVar()
            self._slot_widgets = self._pan_pad(inner, self.slot_params, self.slot_pan_info)
            row = ttk.Frame(inner)
            row.pack(fill="x", padx=6, pady=(0, 4))
            b = ttk.Button(row, text="Larghezza senza ritaglio",
                           command=lambda: self.no_crop_width(slot=True))
            b.pack(side="left")
            self._slot_widgets.append(b)
            self._slot_nocrop_btn = b
            self._section(inner, "Tono di questa foto", tone,
                          {s.name: raw[s.name] for s in tone}, self.slot_params,
                          self._slot_ref)
            for k, p in self.slot_params.items():
                self._slot_widgets += p.widgets
                p.var.trace_add("write", lambda *a, k=k: self._slot_store(k))
            self._show_slots()

        @staticmethod
        def _enable(widgets, on: bool) -> None:
            for w in widgets:
                w.state(["!disabled"] if on else ["disabled"])

        def on_multi(self) -> None:
            """"Foto diverse" switched: the single photo (row at the top, its
            settings) is greyed out and no longer used, also not in the preview;
            the ball's photos are only the ones in the list."""
            on = self.multi.get()
            self._enable(self._main_photo_widgets, not on)
            if on:
                self.multi_banner.pack(fill="x", after=self._banner_after, pady=(2, 0))
                self.photo_info.set("")
            else:
                self.multi_banner.pack_forget()
                self.refresh_photos()
                p = self.photo_path()
                if p is not None:
                    self.name_var.set(p.stem)
            self.multi_note.set(
                "Foto diverse attive (scheda avanzata «Più foto»): posizione, ritaglio, "
                "tono e numero di copie si regolano lì, foto per foto." if on else "")
            self.refresh_presets()  # the presets of this mode
            self._slots_changed()

        def _show_slots(self) -> None:
            """Refresh the list and the editor of the selected photo."""
            n = len(self.slots)
            mp = self.multi_preset
            original = self.showing_original and mp is not None
            self.slot_list.configure(state="normal")
            self.slot_list.delete(0, "end")
            if original:  # read-only view of the files used when the preset was saved
                for i, ph in enumerate(mp["photos"]):
                    f = Path(str(ph.get("file", "?")))
                    row = f"{i + 1}. {f.name if f.is_absolute() else f}"
                    if i < n:  # the photo already in that place, next to it
                        cur = self.slots[i]["path"]
                        row += ("  ✓ già in elenco" if self.photo_name(cur) == str(f)
                                else f"  ← ora: {cur.name}")
                    self.slot_list.insert("end", row)
                self.slot_list.configure(state="disabled")
                self.orig_note.set(
                    f"File di «{mp['name']}» quando è stato salvato: aggiungi "
                    f"{len(mp['photos'])} foto in quest'ordine (ora nell'elenco: {n}).")
            else:
                for i, sl in enumerate(self.slots):
                    self.slot_list.insert("end", f"{i + 1}. {sl['path'].name}")
                self.orig_note.set("")
            self.orig_btn.configure(text="Torna all'elenco delle foto" if original
                                    else "Mostra lista file originale")
            self.orig_btn.state(["!disabled"] if mp else ["disabled"])
            self.apply_orig_btn.state(["!disabled"] if mp else ["disabled"])
            sel = self.slot_sel
            if sel is not None and not original:
                self.slot_list.selection_set(sel)
                self.slot_list.see(sel)
                self._slot_loading = True
                for k, p in self.slot_params.items():
                    p.var.set(self.slots[sel]["raw"][k])
                self._slot_loading = False
                name = self.slots[sel]["path"].name
                px = self._photo_px.get(self.slots[sel]["path"])
                size = f" ({px[0]} × {px[1]} px)" if px else ""
                self.slot_title.set(f"Foto {sel + 1} di {n}: {name}{size}")
            else:
                self.slot_title.set(
                    "Lista originale: torna all'elenco delle foto per regolarle." if original
                    else "Aggiungi le foto, poi sceglile dall'elenco per regolarle." if not n
                    else "Scegli una foto dall'elenco.")
                self.slot_pan_info.set("")
            self._enable(self._slot_widgets, sel is not None and not original)
            self._refresh_resets()  # their reference: this photo's saved settings

        def _slots_changed(self) -> None:
            self.showing_original = False  # back to the real list
            self._show_slots()
            if self.multi.get() and self.slots:
                first = self.slots[0]["path"].stem
                self.name_var.set(first if len(self.slots) < 2 else
                                  f"{first}_{len(self.slots)}foto")
            self.update_adv_note()
            self.schedule_preview()

        def toggle_original(self) -> None:
            """Show / hide the file list of the loaded "Più foto" preset."""
            self.showing_original = not self.showing_original and bool(self.multi_preset)
            self._show_slots()

        def original_files(self) -> tuple[list[Path], list[str]]:
            """The loaded "Più foto" preset's files found as saved (photos/,
            decorations/, or the same absolute path) and the names not found."""
            found, missing = [], []
            for i, ph in enumerate(self.multi_preset["photos"] if self.multi_preset else []):
                name = str(ph.get("file", "")).strip()
                p = self.resolve_photo(name) if name else None
                if p is not None and p.is_file():
                    found.append(p)
                else:
                    missing.append(f"foto {i + 1}: {name or '(nome non salvato)'}")
            return found, missing

        def apply_original(self) -> None:
            """Put the preset's original files in the list, all or nothing."""
            mp = self.multi_preset
            if not mp:
                return
            found, missing = self.original_files()
            if missing:
                messagebox.showwarning("Lista originale", (
                    f"Non ho trovato questi file di «{mp['name']}» tra le foto "
                    f"({self.photos_dir}) e le decorazioni:\n\n" + "\n".join(missing)
                    + "\n\nL'elenco non è cambiato: aggiungi le foto a mano (vedi «Mostra "
                    "lista file originale») o rimetti i file con lo stesso nome."))
                return
            if self.slots and not messagebox.askyesno("Lista originale", (
                    f"Sostituire le {len(self.slots)} foto dell'elenco con le "
                    f"{len(found)} della lista originale di «{mp['name']}»?")):
                return
            sector = 360.0 / len(found)
            self.slots = [{"path": p, "raw": self._preset_raw(ph), "sector": sector,
                           "saved": ph}
                          for p, ph in zip(found, mp["photos"], strict=True)]
            self.slot_sel = 0
            self._slots_changed()
            self.status.set(f"✔ Lista originale di «{mp['name']}»: {len(found)} foto "
                            "aggiunte con le loro impostazioni")

        def _set_multi_preset(self, preset: dict | None) -> None:
            self.multi_preset = preset
            self.showing_original = False
            if hasattr(self, "slot_list"):
                self._show_slots()

        def _preset_raw(self, ph: dict, unknown: list | None = None, i: int = 0) -> dict:
            """A photo section of a preset -> raw field contents (missing keys:
            default value, like the other presets)."""
            raw = {}
            for k in PHOTO_KEYS:
                p = self.slot_params[k]
                v = ph.get(k, p.default)
                raw[k] = bool(v) if p.spec.kind == "bool" else Param.fmt(v)
            if unknown is not None:
                unknown += [f"foto {i + 1}: {k}" for k in ph if k not in (*PHOTO_KEYS, "file")]
            return raw

        def _slot_store(self, key: str) -> None:
            if not getattr(self, "_slot_loading", False) and self.slot_sel is not None:
                self.slots[self.slot_sel]["raw"][key] = self.slot_params[key].var.get()

        def _on_slot_click(self) -> None:
            cur = self.slot_list.curselection()
            if cur:
                self.slot_sel = cur[0]
                self._show_slots()
                self.schedule_preview()

        def _resector(self) -> None:
            """New number of photos: a photo that filled its sector (or no longer
            fits) gets the new sector's width."""
            new = 360.0 / max(1, len(self.slots))
            for sl in self.slots:
                try:
                    span = float(str(sl["raw"]["lon_span"]).replace(",", "."))
                except ValueError:
                    span = new
                if span >= sl["sector"] - 1e-6 or span > new:
                    sl["raw"]["lon_span"] = Param.fmt(new)
                sl["sector"] = new

        def add_slot(self, path: Path) -> None:
            """Append a photo with the settings of the same photo of the loaded
            "Più foto" preset, else with the main tab's ones."""
            mp, i = self.multi_preset, len(self.slots)
            saved = None
            if mp and i < len(mp["photos"]):
                saved = mp["photos"][i]
                raw = self._preset_raw(saved)
                sector = 360.0 / len(mp["photos"])  # its width then: _resector adapts it
            else:
                raw = {k: self.params[k].var.get() for k in PHOTO_KEYS}
                try:
                    sector = SphereConfig(**self.sphere_values()).sector
                except ValueError:
                    sector = 360.0
            self.slots.append({"path": path, "raw": raw, "sector": sector, "saved": saved})
            self._resector()
            self.slot_sel = len(self.slots) - 1
            self._slots_changed()

        def _slot_saved(self) -> dict | None:
            """Saved settings of the selected photo in the active "Più foto"
            preset (they follow the photo when it is moved), None = not in it."""
            return (self.slots[self.slot_sel].get("saved")
                    if self.multi_preset and self.slot_sel is not None else None)

        def add_chosen(self) -> None:
            name = self.add_var.get()
            if name:
                self.add_slot(self.resolve_photo(name))

        def browse_slots(self) -> None:
            files = filedialog.askopenfilenames(
                title="Aggiungi foto", initialdir=self.photos_dir if
                self.photos_dir.is_dir() else self.workdir,
                filetypes=[("Immagini", " ".join("*" + e for e in sorted(PHOTO_EXT))),
                           ("Tutti i file", "*")])
            for f in files:
                self.add_slot(Path(f))

        def move_slot(self, step: int) -> None:
            i = self.slot_sel
            if i is None or not 0 <= i + step < len(self.slots):
                return
            self.slots[i], self.slots[i + step] = self.slots[i + step], self.slots[i]
            self.slot_sel = i + step
            self._slots_changed()

        def remove_slot(self) -> None:
            i = self.slot_sel
            if i is None:
                return
            del self.slots[i]
            self._resector()
            self.slot_sel = min(i, len(self.slots) - 1) if self.slots else None
            self._slots_changed()

        def slot_values(self) -> list[dict]:
            """Each photo's own settings, checked (ValueError names the photo)."""
            out = []
            for i, sl in enumerate(self.slots):
                try:
                    out.append({k: Param.parse(self.slot_params[k].spec, sl["raw"][k])
                                for k in PHOTO_KEYS})
                except ValueError as e:
                    raise ValueError(f"foto {i + 1} ({sl['path'].name}): {e}") from None
            return out

        def multi_active(self) -> bool:
            """Several photos in use (the switch is on and there are >= 2)."""
            return self.multi.get() and len(self.slots) >= 2

        def _cap_page(self, parent) -> None:
            """"Tappo luce" tab: the cap model list, then the selected model's
            parameters. Every model has its own (cap_stores), kept while
            another model is shown."""
            row = ttk.Frame(parent)
            row.pack(fill="x", padx=6, pady=(6, 2))
            ttk.Label(row, text="Modello").pack(side="left")
            self.start_model = load_start_model()
            self.cap_model_var = tk.StringVar(value=CAP_MODELS[self.start_model].title)
            ttk.Combobox(row, textvariable=self.cap_model_var, state="readonly",
                         values=[m.title for m in CAP_MODELS.values()]).pack(
                side="left", fill="x", expand=True, padx=4)
            self._info(row, lambda: (
                f"{self.cap_model().title}: {self.cap_model().hint}\n\nOgni modello di "
                "tappo con alloggio luce va bene per qualsiasi palla e ha le sue misure, "
                "qui sotto.\n\n★ = il modello già scelto quando apri il programma; clic "
                "sulla ☆ per aprire sempre con quello mostrato.")).pack(side="right")
            self.star = ttk.Label(row, width=2, anchor="center", foreground="#c79100",
                                  cursor="hand2")
            self.star.bind("<Button-1>", lambda e: self.set_start_model(), add="+")
            self._tooltip(self.star, lambda: (
                "Il programma si apre con questo modello"
                if self.cap_model().key == self.start_model else
                "Apri sempre con questo modello"))
            self.star.pack(side="right")
            self._reset_button(row, self._model_reset_text, self.reset_cap_model).pack(
                side="right")
            # Static section of the model (CapModel.picture), drawn the first
            # time it is seen (~0.3 s: not at startup).
            self.cap_pic = ttk.Label(parent, anchor="center")
            self.cap_pic.pack(fill="x", padx=6, pady=(2, 4))
            self._cap_pics: dict[tuple[str, int], ImageTk.PhotoImage | None] = {}
            self.cap_stores: dict[str, dict[str, Param]] = {}
            self.cap_frames: dict[str, ttk.Frame] = {}
            self.cap_readouts: dict[tuple[str, str], ttk.Label] = {}  # (model, param)
            self.cap_folds: dict[tuple[str, str], Callable] = {}  # (model, section title)
            # (model, param) -> label + its redraw (CapModel.pictures)
            self.cap_param_pics: dict[tuple[str, str], tuple[ttk.Label, Callable]] = {}
            for key, m in CAP_MODELS.items():
                frame, store, d = ttk.Frame(parent), {}, m.defaults()
                for title, names in m.sections():
                    specs = [Spec(n, *m.labels[n], rng=m.ranges.get(n, (0, 60, 0.1)),
                                  kind="choice" if n in m.choices else "float",
                                  choices=m.choices.get(n, ()))
                             for n in names]
                    self.cap_folds[key, title] = self._section(
                        frame, title, specs, d, store,
                        lambda p, k=key: self._cap_ref(k, p), foldable=True)
                self.cap_stores[key], self.cap_frames[key] = store, frame
                self._cap_readouts(m, store)
                self._cap_param_pictures(m, store)
            self.cap_model_var.trace_add("write", lambda *a: self._show_cap_model())
            self._show_cap_model()

        def _cap_readouts(self, m: CapModel, store: dict[str, Param]) -> None:
            """The model's read-only texts (CapModel.readouts), each next to
            its parameter's field, updated when any parameter changes."""
            if not m.readouts:
                return
            labels = {}
            for name in m.readouts:
                w = store[name].widgets[0]
                labels[name] = ttk.Label(w.master, foreground="#555")
                labels[name].grid(row=w.grid_info()["row"], column=3, sticky="w", padx=4)

            def update(*_) -> None:
                try:
                    cfg = m.config(**{n: p.get() for n, p in store.items()})
                except (ValueError, TypeError):
                    cfg = None
                for name, text in m.readouts.items():
                    labels[name].configure(text=text(cfg))

            for p in store.values():
                p.var.trace_add("write", update)
            update()
            self.cap_readouts.update({(m.key, n): lab for n, lab in labels.items()})

        def _cap_param_pictures(self, m: CapModel, store: dict[str, Param]) -> None:
            """The model's pictures of the current parameters
            (CapModel.pictures), each at the bottom of its parameter's
            section; redrawn shortly after a change, only while shown (and
            when it appears: unfolded, tab or model shown)."""
            for name, draw in m.pictures.items():
                box = store[name].widgets[0].master
                lab = ttk.Label(box, anchor="center")
                lab.grid(row=box.grid_size()[1], column=0, columnspan=5, pady=(4, 2))
                pending: list[str] = []

                def redraw(lab=lab, draw=draw, pending=pending) -> None:
                    pending.clear()
                    if not lab.winfo_ismapped():
                        return
                    try:
                        cfg = m.config(**{n: p.get() for n, p in store.items()})
                    except (ValueError, TypeError):
                        cfg = None
                    w, h = (round(v * self.ui_scale_value()) for v in PARAM_PICTURE)
                    lab.image = ImageTk.PhotoImage(draw(cfg, w, h, BACKGROUND))
                    lab.configure(image=lab.image)

                def later(*_a, lab=lab, redraw=redraw, pending=pending) -> None:
                    if pending:
                        lab.after_cancel(pending.pop())
                    pending.append(lab.after(150, redraw))

                for p in store.values():
                    p.var.trace_add("write", later)
                lab.bind("<Map>", lambda e, later=later: later(), add="+")
                self.cap_param_pics[m.key, name] = (lab, redraw)

        def cap_model(self) -> CapModel:
            title = self.cap_model_var.get()
            return next(m for m in CAP_MODELS.values() if m.title == title)

        def set_cap_model(self, key: str) -> None:
            self.cap_model_var.set(CAP_MODELS[key].title)

        def set_start_model(self) -> None:
            """The shown model becomes the one selected at startup (ui.json);
            it is also the reference of "Modello"'s ↺ and of "⚙ avanzate"."""
            self.start_model = self.cap_model().key
            save_ui_setting("cap_model", self.start_model)
            self._show_star()
            self._refresh_resets()
            self.update_adv_note()

        def _fade_stars(self) -> None:
            """"☆" after the "Sfumatura bordi" / "Scurezza sfumatura" fields
            (photo, decoration, FADE_KEYS): the value at startup (ui.json) is the default of that field (and of the
            photos' one in "Più foto"), of "Valori predefiniti" and of "↺"."""
            self.start_fade, self.fade_stars = {}, {}
            for key in FADE_KEYS:
                p = self.params[key]
                self.start_fade[key] = load_start_fade(key)
                for store in self._fade_stores(key):
                    store[key].default = self.start_fade[key]
                    store[key].reset()
                w = p.widgets[0]
                star = ttk.Label(w.master, width=2, anchor="center", foreground="#c79100",
                                 cursor="hand2")
                star.grid(row=w.grid_info()["row"], column=w.grid_info()["column"] + 2,
                          sticky="w")
                if p.spec.slider:  # the star goes before the slider, in its cell
                    p.widgets[1].grid_configure(padx=(26, 0))
                star.bind("<Button-1>", lambda e, k=key: self.set_start_fade(k), add="+")
                what = f"questo valore di «{p.spec.label.split(' (')[0]}»"
                self._tooltip(star, lambda k=key, what=what: (
                    f"Il programma si apre con {what}" if self._fade_is_start(k)
                    else f"Apri sempre il programma con {what}"))
                self.fade_stars[key] = star
                p.var.trace_add("write", lambda *a, k=key: self._show_fade_star(k))
                self._show_fade_star(key)
                if key in PHOTO_KEYS:
                    self._main_photo_widgets.append(star)

        def _fade_stores(self, key: str) -> list[dict[str, Param]]:
            return [self.params, self.slot_params] if key in PHOTO_KEYS else [self.params]

        def _fade_is_start(self, key: str) -> bool:
            return self._same(self.params[key], self.start_fade[key])

        def _show_fade_star(self, key: str) -> None:
            self.fade_stars[key].configure(text="★" if self._fade_is_start(key) else "☆")

        def set_start_fade(self, key: str = "edge_fade") -> None:
            """The shown "Sfumatura bordi" (photo or decoration) becomes the
            value at startup."""
            if "disabled" in self.fade_stars[key].state():  # "Più foto" on
                return
            try:
                v = float(self.params[key].get())
                SphereConfig(**{key: v})  # checked
            except ValueError as e:
                self.warn.set(str(e))
                return
            self.start_fade[key] = v
            save_ui_setting(key, v)
            for store in self._fade_stores(key):
                store[key].default = v
            self._show_fade_star(key)
            self._refresh_resets()

        def _default_src(self, p: Param) -> str:
            """Where a field's default comes from (for its "↺")."""
            key = p.spec.name
            if key in FADE_KEYS and self.start_fade[key] != load_defaults()[key]:
                return "valore di apertura"
            return "valore predefinito"

        def _show_star(self) -> None:
            self.star.configure(text="★" if self.cap_model().key == self.start_model else "☆")

        def _show_cap_model(self) -> None:
            """Only the selected model's parameters in the tab (and in use)."""
            key = self.cap_model().key
            for k, frame in self.cap_frames.items():
                if k != key:
                    frame.pack_forget()
            self.cap_frames[key].pack(fill="x")
            self.cap_params = self.cap_stores[key]
            self._show_star()
            self._refresh_resets()
            self._show_cap_picture()
            self.schedule_preview()
            self.update_adv_note()

        def _show_cap_picture(self) -> None:
            """The selected model's picture, if the "Tappo luce" tab is shown."""
            if self.notebook.select() != str(self.cap_page):
                return
            m = self.cap_model()
            w = round(CAP_PICTURE_W * self.ui_scale_value())
            key = (m.key, w)
            if key not in self._cap_pics:
                img = None if m.picture is None else m.picture(
                    w, round(w * CAP_PICTURE_RATIO), BACKGROUND)
                self._cap_pics[key] = img and ImageTk.PhotoImage(img)
            pic = self._cap_pics[key]
            self.cap_pic.configure(image=pic or "")
            if pic is None:
                self.cap_pic.pack_forget()
            elif not self.cap_pic.winfo_manager():
                self.cap_pic.pack(fill="x", padx=6, pady=(2, 4),
                                  before=self.cap_frames[m.key])

        def _deco_options(self, parent, raw: dict) -> None:
            """Panel "Decorazione": checkbox + which picture; while it is on,
            its size and tone (DECO_SPECS, in self.params like the other
            SphereConfig fields, so presets and "↺" work the same)."""
            box = self._panel(parent, "deco", "Decorazione")
            self.use_deco = tk.BooleanVar(value=False)
            self.deco_var = tk.StringVar(value=DEFAULT_DECORATION)
            row = ttk.Frame(box)
            row.pack(fill="x")
            ttk.Checkbutton(row, text="Decorazione tra le foto",
                            variable=self.use_deco).pack(side="left")
            self.deco_box = ttk.Combobox(row, textvariable=self.deco_var, state="readonly",
                                         width=30)
            self.deco_box.pack(side="left", padx=4, fill="x", expand=True)
            self._info(row, (
                "Decorazione tra le foto: mette l'immagine scelta (per esempio il fiocco "
                f"di neve di {DECORATIONS_DIR}/) nello spazio che le foto lasciano libero "
                "tra loro, su ogni lato: serve una Larghezza della foto minore di 360 / "
                "copie (con «Più foto»: minore dello spicchio). Lo sfondo della "
                "decorazione riempie tutto lo spazio, alto quanto la foto; il disegno sta "
                "al centro, grande quanto il cerchio che ci entra (Dimensione). "
                "Contrasto, gamma, ombre e negativo valgono solo per la decorazione.")).pack(
                    side="right")
            self.deco_fields = ttk.Frame(box)
            self._section(self.deco_fields, "Dimensione e tono della decorazione",
                          DECO_SPECS, {s.name: raw[s.name] for s in DECO_SPECS},
                          self.params, self._main_ref, cols=2)

            def deco_toggled(*_a) -> None:  # also when a preset sets it
                if self.use_deco.get():
                    self.deco_fields.pack(fill="x")
                else:
                    self.deco_fields.pack_forget()
                self.schedule_preview()

            self.use_deco.trace_add("write", deco_toggled)
            self.deco_var.trace_add("write", lambda *a: self.schedule_preview())

        def _show_deco_blend(self) -> None:
            """"Raccordo con le foto" on: the decoration's own fade (its fields
            and their "☆") doesn't apply, so it is greyed out."""
            try:
                on = bool(self.params["deco_blend"].get())
            except (ValueError, tk.TclError):
                on = False
            for key in ("deco_edge_fade", "deco_edge_fade_tone"):
                self._enable([*self.params[key].widgets, self.fade_stars[key]], not on)

        def decoration_path(self) -> Path | None:
            """The chosen decoration's file, None when the decoration is off."""
            v = self.deco_var.get().strip()
            return self.resolve_photo(v) if self.use_deco.get() and v else None

        def _cap_options(self, parent) -> None:
            """The cap checkboxes, always visible under the tabs (the cap
            measures are in the advanced "Tappo luce" tab). "Solo tappo" =
            Generate makes only the lid: the other two then don't apply."""
            box = self._panel(parent, "cap", "Tappo luce")
            self.use_cap = tk.BooleanVar(value=True)
            self.flip = tk.BooleanVar(value=True)
            self.lid_only = tk.BooleanVar(value=False)
            self.housing_only = tk.BooleanVar(value=False)
            hints = {"cap": "Taglia la cima della palla e aggiunge il tappo con l'alloggio "
                            "per la lucina; Genera fa anche il coperchio, se il modello ne "
                            "ha uno (modello e misure nelle Avanzate, scheda «Tappo "
                            "luce»).",
                     "flip": "Salva la palla con il tappo in basso, già orientata per la "
                             "stampa (tappo appoggiato sul piatto).",
                     "lid": "Genera fa solo il tappo da avvitare (il coperchio) del modello "
                            "scelto, con le sue misure: niente palla, la foto non serve. "
                            "Le altre caselle intanto non contano.",
                     "housing": "Genera fa solo il corpo dell'alloggio luce del modello "
                                "scelto, senza la palla: disco filettato, base interna e "
                                "alloggio della lucina (o tubo della pila), per le misure "
                                "di diametro e parete della palla attuali. Capovolto come "
                                "la palla. Serve per provare lucina e coperchio con una "
                                "stampa piccola; la foto non serve. Le altre caselle "
                                "intanto non contano. Solo con «Avanzate»."}
            # Each checkbox + its "ⓘ" is one block; the blocks fill rows as wide
            # as the panel and wrap to the next row (reflow_cap_options).
            flow = ttk.Frame(box)
            flow.pack(fill="x")
            self.cap_flow_rows = [ttk.Frame(flow) for _ in hints]
            blocks = {}
            for key, text, var in (("cap", "Aggiungi il tappo (+ coperchio)", self.use_cap),
                                   ("flip", "Capovolta, pronta da stampare", self.flip),
                                   ("lid", "Solo tappo", self.lid_only),
                                   ("housing", "Solo alloggio luce", self.housing_only)):
                block = blocks[key] = ttk.Frame(flow)
                check = ttk.Checkbutton(block, text=text, variable=var)
                check.pack(side="left")
                self._info(block, hints[key]).pack(side="left", padx=(0, 16))
                setattr(self, f"{key}_check", check)
            self.cap_blocks = list(blocks.values())
            # Shown only with "Avanzate" (show_advanced).
            self.housing_block = blocks["housing"]
            self.cap_flow = flow
            self._cap_layout = None
            flow.bind("<Configure>", lambda _e: self.reflow_cap_options())

            def cap_toggled(*_a) -> None:  # also when a preset sets it
                lid, housing = self.lid_only.get(), self.housing_only.get()
                only = lid or housing
                self.cap_check.configure(state="disabled" if only else "normal")
                self.flip_check.configure(
                    state="normal" if self.use_cap.get() and not only else "disabled")
                self.lid_check.configure(state="disabled" if housing else "normal")
                self.housing_check.configure(state="disabled" if lid else "normal")
                self.schedule_preview()

            for var in (self.use_cap, self.lid_only, self.housing_only):
                var.trace_add("write", cap_toggled)

        def reflow_cap_options(self, width: int | None = None) -> None:
            """Lay the cap checkbox blocks out in rows: as many per row as fit
            in the panel's width (`width`, default the current one), in order;
            "Solo alloggio luce" only with "Avanzate". Before the window is
            shown (width unknown) the first three share a row."""
            shown = [b for b in self.cap_blocks
                     if b is not self.housing_block or self.advanced.get()]
            if width is None:
                width = self.cap_flow.winfo_width()
            if width <= 1:
                width = sum(b.winfo_reqwidth() for b in self.cap_blocks[:3])
            rows, used = [[]], 0
            for b in shown:
                w = b.winfo_reqwidth()
                if rows[-1] and used + w > width:
                    rows.append([])
                    used = 0
                rows[-1].append(b)
                used += w
            layout = [tuple(r) for r in rows]
            if layout == self._cap_layout:
                return  # nothing moves: no repacking at every resize
            self._cap_layout = layout
            for b in self.cap_blocks:
                b.pack_forget()
            for i, frame in enumerate(self.cap_flow_rows):
                frame.pack_forget()
                if i < len(rows):
                    frame.pack(fill="x", pady=(2 if i else 0, 0))
                    for b in rows[i]:
                        b.pack(in_=frame, side="left")
                        b.lift(frame)  # created after the rows, but keep it sure

        def _panel(self, parent, key: str, title: str, padding=0) -> ttk.Frame:
            """Section under the tabs with a title row: "–" reduces it to that
            row, "□" expands it again. The sections stay stacked at the bottom
            of the window in their order, reduced or not (the tabs get the room
            freed). Returns the frame for its contents; _layout_panels() packs."""
            frame = ttk.Frame(parent, relief="groove", borderwidth=2, padding=(6, 0, 6, 4))
            head = ttk.Frame(frame)
            head.pack(fill="x")
            ttk.Label(head, text=title).pack(side="left", pady=(2, 0))
            mx = ttk.Button(head, text="□", style="Toolbutton",
                            command=lambda: self.collapse(key, False))
            mn = ttk.Button(head, text="–", style="Toolbutton",
                            command=lambda: self.collapse(key, True))
            mx.pack(side="right")
            mn.pack(side="right")
            self._tooltip(mn, f"Riduci «{title}» a una riga")
            self._tooltip(mx, f"Espandi «{title}»")
            body = ttk.Frame(frame, padding=padding)
            self.panels[key] = {"frame": frame, "body": body, "min": mn, "max": mx}
            return body

        def collapse(self, key: str, on: bool, save: bool = True) -> None:
            """Reduce a section to its title row (on) or expand it again; the
            choice is remembered for the next start."""
            (self.collapsed.add if on else self.collapsed.discard)(key)
            self._layout_panels()
            if save:
                try:
                    save_ui_setting("collapsed", [k for k in self.panels
                                                  if k in self.collapsed])
                except OSError as e:
                    self.status.set(f"Sezioni ridotte non salvate: {e}")

        def _layout_panels(self) -> None:
            """Sections under the tabs, always in their order (the tabs expand,
            so they sit at the bottom); reduced ones show only the title row."""
            prev = self.notebook
            for k, p in self.panels.items():
                if not p["frame"].winfo_manager():
                    p["frame"].pack(fill="x", pady=(0, 6), after=prev)
                prev = p["frame"]
                small = k in self.collapsed
                if small:
                    p["body"].pack_forget()
                else:
                    p["body"].pack(fill="x")
                p["min"].state(["disabled"] if small else ["!disabled"])
                p["max"].state(["!disabled"] if small else ["disabled"])

        def show_advanced(self, save: bool = True) -> None:
            """Show / hide the advanced tabs (their values apply either way);
            the choice is remembered for the next start."""
            for page in self.adv_pages:
                if self.advanced.get():
                    self.notebook.add(page)  # back in its original place
                else:
                    self.notebook.hide(page)
            if not self.advanced.get():  # "Solo alloggio luce": advanced only
                self.housing_only.set(False)
            self.reflow_cap_options()
            self.update_adv_note()
            if save:
                try:
                    save_ui_setting("advanced", bool(self.advanced.get()))
                except OSError as e:
                    self.status.set(f"Scelta «Avanzate» non salvata: {e}")

        def advanced_changed(self) -> list[str]:
            """Advanced settings that differ from the defaults (labels)."""
            out = []
            adv = {s.name for _, specs in SPHERE_SECTIONS[2:] for s in specs}
            for p in [*(self.params[k] for k in adv), *self.cap_params.values()]:
                try:
                    if p.get() != p.default:
                        out.append(p.spec.label)
                except ValueError:
                    out.append(p.spec.label)
            if self.cap_model().key != self.start_model:
                out.append("Modello tappo")
            if self.multi.get():
                out.append("Più foto")
            return out

        def update_adv_note(self) -> None:
            """Outside advanced mode, say that hidden settings are not the defaults."""
            if not getattr(self, "_built", False):
                return
            changed = [] if self.advanced.get() else self.advanced_changed()
            self.adv_note.set("⚙ avanzate modificate" if changed else "")
            self._adv_changed = changed

        def _view_slider(self, parent, row: int, label: str, var: tk.DoubleVar,
                         lo: float, hi: float, home: float) -> None:
            """View slider with its value, a snap to the start position (within
            VIEW_SNAP degrees) and double click = back to it."""
            ttk.Label(parent, text=label).grid(row=row, column=0, sticky="w")
            shown = tk.StringVar()

            def moved(_v=None) -> None:
                if abs(var.get() - home) < VIEW_SNAP:
                    var.set(home)
                shown.set(f"{var.get():+.0f}°" if lo < 0 else f"{var.get():.0f}°")
                self.schedule_preview(1, throttle=True)

            sc = ttk.Scale(parent, from_=lo, to=hi, variable=var, command=moved)
            sc.grid(row=row, column=1, sticky="ew", padx=6)
            sc.bind("<Double-Button-1>", lambda e: self.root.after_idle(
                lambda: (var.set(home), moved())))
            ttk.Label(parent, textvariable=shown, width=5, anchor="e").grid(
                row=row, column=2, padx=(0, 6))
            self._view_refresh = [*getattr(self, "_view_refresh", []), moved]
            moved()

        def reset_view(self) -> None:
            self.view_lon.set(VIEW_LON)
            self.view_elev.set(VIEW_ELEV)
            for f in self._view_refresh:
                f()

        def _section(self, parent, title: str, specs: list[Spec], defaults: dict,
                     store: dict[str, Param], ref: Callable,
                     foldable: bool = False, cols: int = 1) -> Callable[[], None] | None:
            """A box of parameters: label, field, "↺" (back to `ref(p)`
            = (value, where it comes from), None = nothing to go back to), slider, ⓘ.
            `foldable`: a click on the title shows / hides the fields (starts
            hidden; "↺" after the title = a hidden field differs). `cols`:
            parameters side by side per row (no sliders then). Returns the
            function that shows / hides them (None if not foldable)."""
            frame = ttk.LabelFrame(parent, text=title, padding=(6, 2))
            frame.pack(fill="x", padx=6, pady=4)
            box = frame
            if foldable:
                box = ttk.Frame(frame)
                # Folded, this keeps the frame tall enough for its title (an
                # empty LabelFrame shrinks to a line and clips it).
                shut_pad = ttk.Frame(frame, height=1)
                shut_pad.pack(fill="x")
                params: list[Param] = []
                head = ttk.Label(frame, cursor="hand2")
                frame.configure(labelwidget=head)

                def show_head() -> None:
                    shut = not box.winfo_manager()
                    changed = shut and any(p.reset_text() for p in params)
                    head.configure(text=f"{'▸' if shut else '▾'} {title}"
                                   + ("  ↺" if changed else ""))

                def fold(_e=None) -> None:
                    if box.winfo_manager():
                        box.pack_forget()
                        shut_pad.pack(fill="x")
                    else:
                        shut_pad.pack_forget()
                        box.pack(fill="x")
                    show_head()

                head.bind("<Button-1>", fold, add="+")
                self._tooltip(head, lambda: (
                    f"Nascondi «{title}»" if box.winfo_manager() else
                    f"Mostra «{title}»" + ("; ↺ = qualche misura è cambiata"
                                           if any(p.reset_text() for p in params) else "")))
                self._section_heads.append(show_head)
            for c in range(cols):  # the slider columns take the free room
                box.columnconfigure(5 * c + 3, weight=1)
            for n, s in enumerate(specs):
                i, c = divmod(n, cols)  # grid row, parameter column
                c *= 5
                p = Param(s, defaults[s.name])
                store[s.name] = p
                p.widgets = []
                lab = ttk.Label(box, text=s.label)
                lab.grid(row=i, column=c, sticky="w", pady=1, padx=(12 if c else 0, 0))
                if s.kind == "bool":
                    w = ttk.Checkbutton(box, variable=p.var)
                elif s.kind == "choice":
                    w = ttk.Combobox(box, textvariable=p.var, values=s.choices, width=9,
                                     state="readonly")
                else:
                    lo, hi, step = s.rng
                    w = ttk.Spinbox(box, textvariable=p.var, from_=lo, to=hi, increment=step,
                                    width=8)
                w.grid(row=i, column=c + 1, sticky="w", padx=4)
                p.widgets.append(w)
                if s.slider:
                    sc = self._slider(box, p)
                    sc.grid(row=i, column=c + 3, sticky="ew")
                    p.widgets.append(sc)
                p.ref = ref
                p.reset_text = lambda p=p: self._reset_text(p)
                p.reset_w = self._reset_button(box, p.reset_text, lambda p=p: self.reset_field(p))
                p.reset_w.grid(row=i, column=c + 2, sticky="w", padx=(0, 4))
                self._info(box, f"{s.label}: {s.hint}").grid(row=i, column=c + 4, sticky="e")
                p.var.trace_add("write", lambda *a, p=p: (
                    self.schedule_preview(), self.update_adv_note(),
                    self._show_reset(p.reset_w, p.reset_text)))
                if foldable:
                    params.append(p)
                    p.var.trace_add("write", lambda *a: show_head())
            if foldable:
                show_head()
                return fold
            return None

        # ------------------------------------------------------------ "↺" per field
        def _reset_button(self, parent, text: Callable[[], str],
                          command: Callable[[], None]) -> ttk.Label:
            """"↺" that puts one field back to its reference value; shown only
            when `text()` (the hover explanation) is not "" = the value differs."""
            w = ttk.Label(parent, text="", width=2, anchor="center", foreground="#c25a00")
            w.bind("<Button-1>", lambda e: command() if text() else None, add="+")
            self._tooltip(w, text)
            self._resets.append((w, text))
            return w

        @staticmethod
        def _show_reset(w: ttk.Label, text: Callable[[], str]) -> None:
            on = bool(text())
            w.configure(text="↺" if on else "", cursor="hand2" if on else "")

        def _refresh_resets(self) -> None:
            """Show / hide every "↺" (their reference changed: preset loaded,
            saved or dropped, another photo selected, …)."""
            if getattr(self, "_built", False):
                for w, text in self._resets:
                    self._show_reset(w, text)
                for show_head in self._section_heads:
                    show_head()

        def _preset_src(self) -> str:
            return f"come nelle impostazioni «{self.active_preset['name']}»"

        def _main_ref(self, p: Param) -> tuple:
            """Reference of a shared parameter: the active preset's value
            (missing there = default, as when it is loaded), else the default."""
            ap = self.active_preset
            if ap:
                return ap["sphere"].get(p.spec.name, p.default), self._preset_src()
            return p.default, self._default_src(p)

        def _cap_ref(self, key: str, p: Param) -> tuple:
            """Reference of a cap model's parameter: the active preset's if it
            was saved with that model, else the default."""
            ap = self.active_preset
            if ap and ap["model"] == key:
                return ap["cap"].get(p.spec.name, p.default), self._preset_src()
            return p.default, "valore predefinito"

        def _slot_ref(self, p: Param) -> tuple | None:
            """Reference of the selected photo's parameter: as saved for it in
            the active "Più foto" preset (follows the photo when moved), else
            the default; a photo as wide as its sector then is as wide as its
            sector now (like _resector). None = no photo selected."""
            if self.slot_sel is None or self.showing_original or not self.slots:
                return None
            saved, mp = self._slot_saved(), self.multi_preset
            v = (saved or {}).get(p.spec.name, p.default)
            if p.spec.name == "lon_span":
                then = (360.0 / len(mp["photos"]) if saved is not None
                        else SphereConfig().sector)
                now = 360.0 / len(self.slots)
                if v >= then - 1e-6 or v > now:
                    v = now
            if saved is not None:
                return v, f"come salvato per questa foto in «{mp['name']}»"
            return v, self._default_src(p) + (
                f" (questa foto non fa parte di «{mp['name']}»)" if mp else "")

        @staticmethod
        def _same(p: Param, v) -> bool:
            try:
                cur = p.get()
            except ValueError:
                return False  # not a valid value: different
            if p.spec.kind == "bool":
                return cur == bool(v)
            if p.spec.kind == "choice":
                return cur == str(v)
            return abs(float(cur) - float(v)) < 1e-9

        def _reset_text(self, p: Param) -> str:
            """Hover text of a field's "↺"; "" = already at its reference."""
            ref = p.ref(p)
            if ref is None or self._same(p, ref[0]):
                return ""
            v, src = ref
            shown = ("sì" if v else "no") if p.spec.kind == "bool" else Param.fmt(v)
            return f"Ripristina {p.spec.label}: {shown} ({src})"

        def reset_field(self, p: Param) -> None:
            """"↺" of one field: back to its reference (preset, else default)."""
            ref = p.ref(p)
            if ref is not None:
                p.var.set(bool(ref[0]) if p.spec.kind == "bool" else Param.fmt(ref[0]))

        def _model_ref(self) -> tuple[str, str]:
            ap = self.active_preset
            if ap:
                return ap["model"], self._preset_src()
            if self.start_model != DEFAULT_CAP_MODEL:
                return self.start_model, "quello di apertura"
            return DEFAULT_CAP_MODEL, "predefinito"

        def _model_reset_text(self) -> str:
            key, src = self._model_ref()
            if self.cap_model().key == key:
                return ""
            return f"Ripristina il modello: {CAP_MODELS[key].title} ({src})"

        def reset_cap_model(self) -> None:
            self.set_cap_model(self._model_ref()[0])

        def _set_active_preset(self, preset: dict | None) -> None:
            self.active_preset = preset
            self.saved_state = self._state() if preset else None
            self._refresh_resets()
            self._update_dirty()

        # ------------------------------------------------------------ unsaved changes
        def _state(self) -> dict:
            """Everything a preset saves, as values (an invalid field: its text),
            to tell whether the window still matches the active preset."""
            def val(s: Spec, raw):
                try:
                    return Param.parse(s, raw)
                except ValueError:
                    return ("?", raw)

            state = {
                "sphere": {k: val(p.spec, p.var.get()) for k, p in self.params.items()},
                "model": self.cap_model().key,
                "cap": {k: val(p.spec, p.var.get()) for k, p in self.cap_params.items()},
                "options": self.options(),
            }
            if self.multi.get():
                state["photos"] = [
                    (sl["path"], {k: val(self.slot_params[k].spec, v)
                                  for k, v in sl["raw"].items()}) for sl in self.slots]
            return state

        def dirty_items(self) -> list[str]:
            """What differs from the active preset as loaded / saved ([] = nothing
            or no preset)."""
            if self.saved_state is None:
                return []
            old, new = self.saved_state, self._state()
            out = [self.params[k].spec.label for k in new["sphere"]
                   if new["sphere"][k] != old["sphere"].get(k)]
            if new["model"] != old["model"]:
                out.append("modello del tappo")
            else:
                out += [self.cap_params[k].spec.label for k in new["cap"]
                        if new["cap"][k] != old["cap"].get(k)]
            out += [DIRTY_OPTIONS.get(k, k) for k in new["options"]
                    if new["options"][k] != old["options"].get(k)]
            photos_old, photos_new = old.get("photos"), new.get("photos")
            if photos_old is not None or photos_new is not None:
                if [p for p, _ in photos_old or []] != [p for p, _ in photos_new or []]:
                    out.append("elenco foto")
                else:
                    for i, ((_, a), (_, b)) in enumerate(zip(photos_old, photos_new), 1):
                        out += [f"foto {i}: {self.slot_params[k].spec.label}"
                                for k in b if a.get(k) != b[k]]
            return out

        def _queue_dirty(self) -> None:
            """_update_dirty once the change is complete (the other traces of the
            same change ran: a photo's field stored, the model's fields shown)."""
            if not getattr(self, "_dirty_queued", False):
                self._dirty_queued = True
                self.root.after_idle(self._update_dirty)

        def _update_dirty(self) -> None:
            """Preset name in orange + "● modificate" while the values differ
            from the active preset (so it needs saving)."""
            self._dirty_queued = False
            if not hasattr(self, "dirty_mark"):
                return
            dirty = bool(self.dirty_items())
            self.dirty_mark.configure(text="● modificate" if dirty else "")
            self.preset_box.configure(style="Dirty.TCombobox" if dirty else "TCombobox")

        def _slider(self, parent, p: Param):
            lo, hi, step = p.spec.rng
            sc = ttk.Scale(parent, from_=lo, to=hi)
            busy = [False]

            def from_scale(v) -> None:
                if busy[0]:
                    return
                x = round(float(v) / step) * step
                busy[0] = True
                p.var.set(Param.fmt(round(x, 6)))
                busy[0] = False

            def from_var(*_a) -> None:
                if busy[0]:
                    return
                try:
                    busy[0] = True
                    sc.set(float(str(p.var.get()).replace(",", ".")))
                except ValueError:
                    pass
                finally:
                    busy[0] = False

            sc.configure(command=from_scale)
            p.var.trace_add("write", from_var)
            from_var()
            return sc

        # ------------------------------------------------------------ photo
        def refresh_photos(self) -> None:
            photos = list_photos(self.photos_dir)
            # The user's photos, then the standard decorations as "decorations/<name>".
            names = [p.name for p in photos] + [
                f"{DECORATIONS_DIR}/{p.name}" for p in list_photos(self.decor_dir)]
            self.photo_box["values"] = names
            self.add_box["values"] = names
            self.deco_box["values"] = [n for n in names if n.startswith(DECORATIONS_DIR)] + [
                n for n in names if not n.startswith(DECORATIONS_DIR)]
            if names and not self.add_var.get():
                self.add_var.set(names[0])
            # No photo chosen at startup (like "Più foto"): the user picks one.
            if self.multi.get() or self.photo_var.get().strip():
                return
            if photos:
                self.photo_info.set("Nessuna foto scelta: sceglila dall'elenco o con Sfoglia…")
            else:
                self.photo_info.set(f"Nessuna foto in {self.photos_dir}: usa Sfoglia…")

        def photo_path(self) -> Path | None:
            v = self.photo_var.get().strip()
            return self.resolve_photo(v) if v else None

        def resolve_photo(self, name: str) -> Path:
            """Name shown in the lists -> file: "x.jpg" in photos/,
            "decorations/x.png" in the work folder, or an absolute path."""
            p = Path(name)
            if p.is_absolute():
                return p
            return self.workdir / p if p.parts[0] == DECORATIONS_DIR else self.photos_dir / p

        def photo_name(self, p: Path) -> str:
            if p.parent == self.photos_dir:
                return p.name
            if p.parent == self.decor_dir:
                return f"{DECORATIONS_DIR}/{p.name}"
            return str(p)

        def browse(self) -> None:
            f = filedialog.askopenfilename(
                title="Scegli una foto", initialdir=self.photos_dir if
                self.photos_dir.is_dir() else self.workdir,
                filetypes=[("Immagini", " ".join("*" + e for e in sorted(PHOTO_EXT))),
                           ("Tutti i file", "*")])
            if f:
                p = Path(f)
                self.photo_var.set(self.photo_name(p))
                self.on_photo()

        def on_photo(self) -> None:
            p = self.photo_path()
            if p is not None and not self.multi.get():  # else: named after the list
                self.name_var.set(p.stem)
            self.schedule_preview()

        def brightness(self):
            p = self.photo_path()
            if p is None:
                return None
            b = self._load(p)
            self.photo_info.set(f"{p.name}: {self._photo_px[p][0]} × {self._photo_px[p][1]} px")
            return b

        def _load(self, p: Path) -> np.ndarray:
            """Photo brightness, shrunk for the preview (cached)."""
            if p not in self._photo_cache:
                if not p.is_file():
                    raise ValueError(f"foto non trovata: {p}")
                full = load_grayscale(p)
                self._photo_cache[p] = shrink(full)
                self._photo_px[p] = (full.shape[1], full.shape[0])
            return self._photo_cache[p]

        # ------------------------------------------------------------ values
        def sphere_values(self) -> dict:
            return {k: p.get() for k, p in self.params.items()}

        def cap_values(self) -> dict | None:
            if not self.use_cap.get():
                return None
            return {k: p.get() for k, p in self.cap_params.items()}

        def configs(self) -> tuple[SphereConfig, object | None]:
            """Shared ball config + the cap model's parameters, None without
            cap (several photos: see photo_cfgs)."""
            cap = self.cap_values()
            return (SphereConfig(**self.sphere_values()),
                    self.cap_model().config(**cap) if cap else None)

        def photo_cfgs(self, cfg: SphereConfig) -> list[SphereConfig]:
            return photo_configs(cfg, self.slot_values())

        def reset(self) -> None:
            """"Valori predefiniti": the tabs' fields (not the decoration's)."""
            for k, p in self.params.items():
                if k not in DECO_KEYS:
                    p.reset()

        def no_crop_width(self, slot: bool = False) -> None:
            """Width that shows the whole photo (main photo, or the selected one
            of "Più foto")."""
            try:
                if slot:
                    if self.slot_sel is None:
                        return
                    store, b = self.slot_params, self._load(self.slots[self.slot_sel]["path"])
                    lat_min, lat_max = store["lat_min"].get(), store["lat_max"].get()
                    sector = 360.0 / max(1, len(self.slots))
                    why = f"con {len(self.slots)} foto"
                else:
                    store, b = self.params, self.brightness()
                    cfg = SphereConfig(**{**self.sphere_values(), "lon_span": 1.0})
                    lat_min, lat_max, sector = cfg.lat_min, cfg.lat_max, cfg.sector
                    why = f"con {cfg.faces} copie"
            except ValueError as e:
                self.warn.set(str(e))
                return
            if b is None:
                return
            h, w = b.shape
            span = (lat_max - lat_min) * w / h
            if span > sector:
                self.show_info(
                    self._slot_nocrop_btn if slot else self._nocrop_btn,
                    f"Senza ritaglio servirebbero {span:.0f}°, ma {why} il massimo "
                    f"è {sector:g}°: abbassa l'altezza della foto o usa Adatta = "
                    "contain" + (", o meno copie." if not slot else "."))
                span = sector
            store["lon_span"].var.set(f"{round(span, 1):g}")

        # ------------------------------------------------------------ presets
        def options(self) -> dict:
            return {**{k: getattr(self, k).get() for k in PRESET_OPTIONS},
                    "decoration": self.deco_var.get()}

        def refresh_presets(self) -> None:
            """Presets of the current mode: with "Più foto" on only the ones
            saved with several photos, else only the others."""
            multi = hasattr(self, "multi") and self.multi.get()
            names = list_presets(self.presets_dir, multi=multi)
            self.preset_box["values"] = names
            if self.preset_var.get() not in names:
                self.preset_var.set("")
                self._set_multi_preset(None)
                self._set_active_preset(None)

        def save_preset(self) -> None:
            try:
                sphere = self.sphere_values()
                model = self.cap_model()
                cap = {k: p.get() for k, p in self.cap_params.items()}
                SphereConfig(**sphere)
                model.config(**cap)
                photos = None
                if self.multi.get():  # + each photo's own settings, in order
                    if not self.slots:
                        raise ValueError("Più foto: aggiungi le foto all'elenco prima di "
                                         "salvare.")
                    photos = [{"file": self.photo_name(sl["path"]), **v}
                              for sl, v in zip(self.slots, self.slot_values(), strict=True)]
            except ValueError as e:
                messagebox.showerror("Parametri non validi", str(e))
                return
            name = simpledialog.askstring(
                "Salva impostazioni",
                f"Nome delle impostazioni per {len(photos)} foto (es. «palla 80 tre foto»):"
                if photos else "Nome delle impostazioni (es. «palla 80 due foto»):",
                initialvalue=self.preset_var.get(), parent=self.root)
            if name is None:
                return
            try:
                path = preset_path(self.presets_dir, name)
            except ValueError as e:
                messagebox.showerror("Nome", str(e))
                return
            if path.exists() and not messagebox.askyesno(
                    "Sovrascrivere?", f"Le impostazioni «{path.stem}» esistono già: "
                    "sostituirle con quelle attuali?"):
                return
            save_preset(path, sphere, {"model": model.key, **cap}, self.options(), photos)
            self.preset_var.set(path.stem)
            self.refresh_presets()
            for sl, ph in zip(self.slots, photos or []):
                sl["saved"] = ph
            self._set_multi_preset({"name": path.stem, "photos": photos} if photos else None)
            self._set_active_preset({"name": path.stem, "sphere": sphere, "model": model.key,
                                     "cap": cap})
            self.status.set(f"✔ Impostazioni «{path.stem}» salvate in {PRESETS_DIR}/"
                            + (f" ({len(photos)} foto)" if photos else ""))

        def load_preset(self, name: str | None = None) -> None:
            name = name or self.preset_var.get()
            try:
                data = load_preset(preset_path(self.presets_dir, name))
            except (OSError, ValueError) as e:
                messagebox.showerror("Impostazioni", str(e))
                return
            unknown = []
            cap = dict(data["cap"])
            key = cap.pop("model", DEFAULT_CAP_MODEL)  # no model: saved before there were more
            if key not in CAP_MODELS:  # e.g. saved by a newer version
                unknown.append(f"modello tappo «{key}» e le sue misure")
                key, cap = DEFAULT_CAP_MODEL, {}
            self.set_cap_model(key)
            for values, store in ((data["sphere"], self.params), (cap, self.cap_params)):
                for p in store.values():  # missing keys: default value
                    p.reset()
                for k, v in values.items():
                    if k in store:
                        store[k].var.set(v if store[k].spec.kind == "bool" else Param.fmt(v))
                    else:
                        unknown.append(k)
            self.use_deco.set(False)  # saved before there were decorations: none
            for k, v in data["options"].items():
                if k in PRESET_OPTIONS:
                    getattr(self, k).set(bool(v))
                elif k == "decoration":
                    self.deco_var.set(str(v))
                else:
                    unknown.append(k)
            self.preset_var.set(name)
            msg = f"✔ Caricate le impostazioni «{name}»"
            photos = data["photos"]
            if photos:  # each photo's settings to the photo in the same place
                n_set, n = len(photos), len(self.slots)
                for i, sl in enumerate(self.slots):
                    sl["saved"] = photos[i] if i < n_set else None
                    if i < n_set:
                        sl["raw"] = self._preset_raw(photos[i], unknown, i)
                        sl["sector"] = 360.0 / n_set
                self._resector()
                self._set_multi_preset({"name": name, "photos": photos})
                self._slots_changed()
                msg += f" per {n_set} foto"
                if n < n_set:
                    msg += (f": applicate alle {n} foto dell'elenco, le altre andranno alle "
                            "prossime che aggiungi" if n else
                            ": si applicano alle foto che aggiungi, in ordine")
                elif n > n_set:
                    msg += f" (dalla foto {n_set + 1} in poi nulla cambia)"
            else:
                self._set_multi_preset(None)
            if unknown:  # e.g. a parameter renamed or removed since it was saved
                msg += " (ignorati: " + ", ".join(unknown) + ")"
            self._set_active_preset({"name": name, "sphere": data["sphere"], "model": key,
                                     "cap": cap})
            self.status.set(msg)
            self.schedule_preview()

        def delete_preset(self) -> None:
            name = self.preset_var.get()
            if not name:
                messagebox.showinfo("Elimina", "Scegli prima le impostazioni dall'elenco.")
                return
            if not messagebox.askyesno("Elimina", f"Eliminare le impostazioni «{name}»?"):
                return
            preset_path(self.presets_dir, name).unlink(missing_ok=True)
            self.preset_var.set("")
            self._set_multi_preset(None)
            self._set_active_preset(None)
            self.refresh_presets()
            self.status.set(f"Impostazioni «{name}» eliminate.")

        # ------------------------------------------------------------ preview
        def schedule_preview(self, delay: int = 80, throttle: bool = False) -> None:
            """Redraw after `delay` ms. Parameters debounce (typing "80" doesn't
            draw "8" first); view sliders throttle: a frame as soon as the
            previous one is done, also while the mouse keeps moving."""
            if not throttle:  # a value changed (view sliders: never)
                self._queue_dirty()
            if self._pending is not None:
                if throttle:
                    return
                self.root.after_cancel(self._pending)
            self._pending = self.root.after(delay, self.update_preview)

        def update_preview(self) -> None:
            self._pending = None
            try:
                cfg, cap = self.configs()
                multi = self.multi_active()
                if multi:
                    cfgs = self.photo_cfgs(cfg)
                    photos = [self._load(sl["path"]) for sl in self.slots]
                    self._show_slots_info(photos, cfgs)
                elif self.multi.get():
                    # "Più foto" with < 2 photos: only the list counts (never the
                    # photo chosen at the top); one photo alone in its place.
                    b = no_photo
                    if self.slots:
                        b = self._load(self.slots[0]["path"])
                        cfg = replace(cfg, **self.slot_values()[0], faces=1)
                        self._show_slots_info([b], [cfg])
                else:
                    b = self.brightness()
                    if b is None:
                        b = no_photo
                deco = self.decoration_path()
                img, info = self.renderer.render(
                    photos if multi else b, cfgs if multi else cfg, cap, size=self.size,
                    view_lon=cfg.lon_center + self.view_lon.get(),
                    view_elev=self.view_elev.get(), outline=self.show_outline.get(),
                    decoration=None if deco is None else self._load(deco))
            except ValueError as e:
                self.warn.set(f"⚠ {e}")
                return
            if self._tkimg is None:
                self._tkimg = ImageTk.PhotoImage(img)
                self.preview.configure(image=self._tkimg)
            else:
                self._tkimg.paste(img)  # same Tk image, no re-creation
            eff = info.cfg
            if multi:
                parts = [f"{len(cfgs)} foto in spicchi da {eff.sector:.0f}°, "
                         f"{eff.lat_min:.0f}° … {eff.lat_max:.0f}°"]
            elif self.multi.get() and b is no_photo:
                parts = ["Più foto: nessuna foto nell'elenco"]
            elif b is no_photo:
                parts = ["Nessuna foto: palla liscia"]
            else:
                parts = [f"Foto: {eff.lat_min:.0f}° … {eff.lat_max:.0f}°, larghezza "
                         f"{eff.lon_span:.0f}° × {eff.faces} copie"]
            if info.deco_gaps:
                parts.append("decorazione in " + ", ".join(
                    f"{g:.0f}°" for g in sorted(set(info.deco_gaps))))
            if info.cut_lat is not None:
                parts.append(f"taglio a {info.cut_lat:.0f}°")
            parts.append(f"~{info.triangles / 1e6:.1f} M triangoli "
                         f"(~{info.triangles * 50 / 1e6:.0f} MB)")
            self.info.set(" · ".join(parts))
            if multi or b is no_photo:
                self.pan_info.set("")
            else:
                rx, ry = pan_room(*b.shape, cfg)
                self.pan_info.set(f"margine ↔ {rx:.0%} · ↕ {ry:.0%}" if max(rx, ry) >= 0.005
                                  else "foto intera: niente da spostare")
            warnings = list(info.warnings)
            if self.multi.get() and not multi:
                warnings.insert(0, "Più foto: aggiungi almeno 2 foto all'elenco (scheda "
                                   f"«Più foto»; ora {len(self.slots)}).")
            self.warn.set("\n".join(f"⚠ {w}" for w in warnings))

        def _show_slots_info(self, photos: list, cfgs: list[SphereConfig]) -> None:
            """Pan margin of the selected photo of "Più foto"."""
            i = self.slot_sel
            if i is None:
                return
            rx, ry = pan_room(*photos[i].shape, cfgs[i])
            self.slot_pan_info.set(f"margine ↔ {rx:.0%} · ↕ {ry:.0%}" if max(rx, ry) >= 0.005
                                   else "foto intera: niente da spostare")

        # ------------------------------------------------------------ generate
        def generate(self) -> None:
            if self.lid_only.get():
                self.generate_lid()
                return
            if self.housing_only.get():
                self.generate_housing()
                return
            multi = self.multi.get()
            try:
                cfg, _ = self.configs()  # validate
                sphere, cap = self.sphere_values(), self.cap_values()
                per_photo = None
                if multi:
                    if len(self.slots) < 2:
                        raise ValueError("Più foto: servono almeno 2 foto nell'elenco "
                                         "(o togli «Foto diverse intorno alla palla»).")
                    self.photo_cfgs(cfg)  # validate
                    per_photo = self.slot_values()
            except ValueError as e:
                messagebox.showerror("Parametri non validi", str(e))
                return
            if multi:
                photo = [sl["path"] for sl in self.slots]
                missing = [p for p in photo if not p.is_file()]
                if missing:
                    messagebox.showerror("Foto", "Foto non trovata: " + str(missing[0]))
                    return
                stem = photo[0].stem
            else:
                photo = self.photo_path()
                if photo is None or not photo.is_file():
                    messagebox.showerror("Foto", "Scegli una foto.")
                    return
                stem = photo.stem
            deco = self.decoration_path()
            if deco is not None and not deco.is_file():
                messagebox.showerror("Decorazione", f"Decorazione non trovata: {deco}")
                return
            name = self.name_var.get().strip() or stem
            if "/" in name:
                messagebox.showerror("Nome file", "Il nome non può contenere «/».")
                return
            jobs = build_jobs(photo, name, sphere, cap, self.flip.get(), self.out_dir,
                              per_photo, self.cap_model().key, deco)
            exist = [j.output.name for j in jobs if j.output.exists() and j.title != "Coperchio"]
            if exist and not messagebox.askyesno(
                    "Sovrascrivere?", "Esistono già in output/:\n" + "\n".join(exist)
                    + "\n\nSovrascriverli?"):
                return
            self._start(jobs, cap is not None and not self.keep_ball.get())

        def generate_lid(self) -> None:
            """"Solo tappo": only the selected model's lid, no ball (no photo
            needed; the name is used only if the lid isn't the standard one)."""
            m = self.cap_model()
            if m.make_lid is None:
                messagebox.showerror("Solo tappo", f"Il modello «{m.title}» non ha un "
                                     "coperchio da stampare a parte.")
                return
            try:
                cap = {k: p.get() for k, p in self.cap_params.items()}
                m.config(**cap)  # validate
            except (ValueError, TypeError) as e:
                messagebox.showerror("Parametri non validi", str(e))
                return
            photo = None if self.multi.get() else self.photo_path()
            name = self.name_var.get().strip() or (photo.stem if photo else "tappo")
            if "/" in name:
                messagebox.showerror("Nome file", "Il nome non può contenere «/».")
                return
            self._start([lid_job(name, cap, self.out_dir, m.key)], False)

        def generate_housing(self) -> None:
            """"Solo alloggio luce": only the selected model's light housing,
            no ball (no photo needed), for the ball's diameter and wall."""
            m = self.cap_model()
            if m.make_housing is None:
                messagebox.showerror("Solo alloggio luce", f"Il modello «{m.title}» non sa "
                                     "fare l'alloggio luce da solo.")
                return
            try:
                cap = {k: p.get() for k, p in self.cap_params.items()}
                m.config(**cap)  # validate
                sphere = self.sphere_values()
                SphereConfig(**sphere)  # validate
            except (ValueError, TypeError) as e:
                messagebox.showerror("Parametri non validi", str(e))
                return
            photo = None if self.multi.get() else self.photo_path()
            name = self.name_var.get().strip() or (photo.stem if photo else "alloggio")
            if "/" in name:
                messagebox.showerror("Nome file", "Il nome non può contenere «/».")
                return
            self._start([housing_job(name, sphere, cap, self.out_dir, m.key)], False)

        def _start(self, jobs: list[Job], drop_ball: bool) -> None:
            self.cancelled = False
            self.gen_btn.configure(state="disabled")
            self.stop_btn.configure(state="normal")
            self.progress.start(12)
            self.status.set("Generazione in corso…")
            self._log_clear()
            threading.Thread(target=self._worker, args=(jobs, drop_ball), daemon=True).start()

        def _worker(self, jobs: list[Job], drop_ball: bool) -> None:
            env = dict(os.environ, PYTHONUNBUFFERED="1")
            for job in jobs:
                self.q.put(("log", f"\n=== {job.title} ===\n"))
                try:
                    self.proc = subprocess.Popen(
                        job.argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                        text=True, bufsize=1, env=env, cwd=self.workdir)
                except OSError as e:
                    self.q.put(("done", (False, f"{job.title}: {e}")))
                    return
                for line in self.proc.stdout:
                    self.q.put(("log", line))
                rc = self.proc.wait()
                self.proc = None
                if self.cancelled:
                    self.q.put(("done", (False, "Annullato.")))
                    return
                if rc != 0:
                    self.q.put(("done", (False, f"{job.title}: errore (vedi log).")))
                    return
            if drop_ball:
                jobs[0].output.unlink(missing_ok=True)
                self.q.put(("log", f"\n(rimossa la palla senza tappo {jobs[0].output.name})\n"))
            made = [j.output.name for j in jobs if j.output.exists()]
            self.q.put(("done", (True, "Fatto: " + ", ".join(made) + " in output/")))

        def _poll(self) -> None:
            try:
                while True:
                    kind, data = self.q.get_nowait()
                    if kind == "log":
                        self._log_add(data)
                    else:
                        ok, msg = data
                        self.progress.stop()
                        self.gen_btn.configure(state="normal")
                        self.stop_btn.configure(state="disabled")
                        self.status.set(("✔ " if ok else "✘ ") + msg)
            except queue.Empty:
                pass
            self.root.after(100, self._poll)

        def _log_add(self, text: str) -> None:
            self.log.configure(state="normal")
            self.log.insert("end", text)
            self.log.see("end")
            self.log.configure(state="disabled")

        def _log_clear(self) -> None:
            self.log.configure(state="normal")
            self.log.delete("1.0", "end")
            self.log.configure(state="disabled")

        def cancel(self) -> None:
            self.cancelled = True
            if self.proc is not None:
                self.proc.terminate()

        def open_output(self) -> None:
            self.out_dir.mkdir(parents=True, exist_ok=True)
            subprocess.Popen(["xdg-open", str(self.out_dir)])

        def on_close(self) -> None:
            if self.proc is not None:
                if not messagebox.askyesno("Esci", "Generazione in corso: interrompere?"):
                    return
                self.cancel()
            self.root.destroy()

    root = tk.Tk(className=WM_CLASS)
    # X input methods (XIM, e.g. ibus on GNOME) cost Tk ~40 ms for every
    # widget window: seconds at startup. Only needed for composed input
    # (CJK, dead keys); the Italian keyboard's accented keys work without.
    # LITHO_XIM=1 keeps them.
    if os.environ.get("LITHO_XIM") != "1":
        root.tk.call("tk", "useinputmethods", 0)

    def report(exc, val, tb) -> None:
        text = "".join(traceback.format_exception(exc, val, tb))
        print(text, file=sys.stderr, flush=True)
        messagebox.showerror("Errore", f"{val}\n\n(dettagli nel log: {_log_file()})")

    root.report_callback_exception = report
    if "clam" in ttk.Style(root).theme_names():
        ttk.Style(root).theme_use("clam")
    root.app = App(root)  # reachable for scripted checks
    root.mainloop()


def _settings_file() -> Path:
    base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    return base / "litho-sphere" / "ui.json"


def _load_ui_settings() -> dict:
    try:
        data = json.loads(_settings_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def load_ui_setting(key: str, default):
    """A GUI choice saved by the last session (default if none / unreadable)."""
    return _load_ui_settings().get(key, default)


def save_ui_setting(key: str, value) -> None:
    data = _load_ui_settings()
    data[key] = value
    f = _settings_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8")


def load_start_model() -> str:
    """The cap model selected at startup (★ in the "Tappo luce" tab; an
    unknown one, e.g. a model removed since, = the default)."""
    key = load_ui_setting("cap_model", DEFAULT_CAP_MODEL)
    return key if isinstance(key, str) and key in CAP_MODELS else DEFAULT_CAP_MODEL


def load_start_fade(key: str = "edge_fade") -> float:
    """A "Sfumatura bordi" / "Scurezza sfumatura" at startup (FADE_KEYS; ☆
    next to it; none / invalid = the default)."""
    default = load_defaults()[key]
    v = load_ui_setting(key, default)
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return default
    try:
        SphereConfig(**{key: float(v)})  # in range
    except ValueError:
        return default
    return float(v)


def load_ui_scale() -> float:
    """Interface zoom saved by the last session (1.0 if none / unreadable)."""
    try:
        v = float(load_ui_setting("ui_scale", 1.0))
    except (ValueError, TypeError):
        return 1.0
    return v if v in UI_SCALES else 1.0


def _log_file() -> Path:
    base = Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local" / "state"))
    return base / "litho-sphere" / "ui.log"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        prog="litho-ui",
        description="Desktop window to make lithophane balls: live preview, parameters, "
                    "Generate (ball + light cap + lid into output/).")
    p.add_argument("--workdir", type=Path, default=Path.cwd(),
                   help="folder with photos/ and output/ (default: current folder)")
    p.add_argument("--install-desktop", action="store_true",
                   help="add 'Litho Sphere' to the applications menu (this user) and exit")
    p.add_argument("--uninstall-desktop", action="store_true",
                   help="remove it from the applications menu and exit")
    args = p.parse_args(argv)
    workdir = args.workdir.expanduser().resolve()

    from litho_sphere import desktop

    if args.install_desktop:
        for f in desktop.install(Path(sys.argv[0]).absolute(), workdir):
            print(f"written {f}")
        print("'Litho Sphere' is in the applications menu "
              f"(photos in {workdir / 'photos'}, results in {workdir / 'output'}).")
        return 0
    if args.uninstall_desktop:
        for f in desktop.uninstall():
            print(f"removed {f}")
        return 0

    if not workdir.is_dir():
        print(f"error: not a folder: {workdir}", file=sys.stderr)
        return 2
    os.chdir(workdir)
    if not sys.stderr.isatty():  # started from the menu: keep errors in a log file
        log = _log_file()
        log.parent.mkdir(parents=True, exist_ok=True)
        sys.stdout = sys.stderr = open(log, "a", buffering=1, encoding="utf-8")  # noqa: SIM115
    try:
        import tkinter  # noqa: F401
    except ImportError:
        print("error: tkinter is missing (Fedora: sudo dnf install python3-tkinter; "
              "Debian/Ubuntu: sudo apt install python3-tk)", file=sys.stderr)
        return 1
    run_gui(workdir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
