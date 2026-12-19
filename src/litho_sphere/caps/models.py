"""Light-cap models: the cap + light housing (+ lid) generators to choose from.

A model turns a closed ball made by litho-sphere into a ball for a light:
it cuts the ball, adds its cap with the light's housing and, if it has one,
makes the separate lid. It measures the ball on its mesh, so every model
fits every ball. Each model has its own parameters: a dataclass whose
defaults come from its own toml (sections = groups in the GUI, inline
comments = CLI help), kept in sync like CapConfig / screw_lid/defaults.toml.

`litho-cap --model KEY`, `litho-lid --model KEY` and the GUI ("Tappo luce"
tab) use CAP_MODELS; the first one is the default.

Adding a model: a subpackage of caps/ with its geometry module (like
screw_lid/light_cap.py) and its defaults.toml
+ a CapModel entry in CAP_MODELS below, with the Italian GUI labels, a
`preview` function (what the GUI preview draws of it) and, optionally, a
`picture` (static section drawing in the "Tappo luce" tab: section_picture).
"""

from __future__ import annotations

import math
import tomllib
from collections.abc import Callable
from dataclasses import dataclass, field, fields
from importlib.resources.abc import Traversable
from itertools import pairwise
from typing import Any

import manifold3d as mf
import numpy as np
import trimesh
from PIL import Image, ImageDraw, ImageFont

from litho_sphere.caps.cr123a import battery_cap, decoration
from litho_sphere.caps.screw_lid import light_cap
from litho_sphere.sphere.config import load_defaults, toml_comments


@dataclass
class CapPreview:
    """What the GUI preview shows of a cap on a ball (mm, ball centre at the
    origin, z up)."""

    cut_z: float  # the ball is gone above this
    base_z: float  # from here up to the cut the wall is backed inside: no light
    top_extra: float  # how far the parts stick out above the ball's top (view fit)
    # Drawn on the preview: (image, px per mm, centre x, centre y, view elevation
    # in deg) -> the parts above the cut. Seen from below (elevation < 0) it is
    # called before the ball is drawn, which then covers what it hides.
    draw: Callable[[Image.Image, float, float, float, float], None]
    warnings: list[str] = field(default_factory=list)  # in Italian (GUI)


@dataclass
class LidResult:
    lid: trimesh.Trimesh  # print orientation
    interference_mm3: dict[str, float]  # with the light (0 expected)
    summary: list[str]  # report lines (litho-lid prints them)


@dataclass
class HousingResult:
    housing: trimesh.Trimesh  # print orientation (upside down, like the ball)
    interference_mm3: dict[str, float]  # with the light (0 expected)
    summary: list[str]  # report lines (litho-housing prints them)


@dataclass(frozen=True)
class CapModel:
    """One cap generator.

    `add_cap(ball, cfg)` returns an object with `ball` (the ball with the cap,
    assembled orientation), `warnings`, `interference_mm3` (part name ->
    volume, 0 expected) and `summary` (report lines); ValueError when the
    ball doesn't suit the parameters. `make_lid(cfg)` makes the lid alone
    (None: the model has no separate lid). `preview(cfg, radius, inner_radius)`
    -> CapPreview for a ball with those radii (ValueError if it doesn't fit).
    """

    key: str  # --model, presets
    title: str  # GUI list (Italian)
    hint: str  # GUI explanation (Italian)
    about: str  # CLI help (English)
    config: type  # parameter dataclass
    defaults_file: Traversable  # its defaults toml
    labels: dict[str, tuple[str, str]]  # parameter -> (GUI label, GUI explanation)
    section_titles: dict[str, str]  # toml section -> GUI group title
    add_cap: Callable[[trimesh.Trimesh, Any], Any]
    preview: Callable[[Any, float, float], CapPreview]
    make_lid: Callable[[Any], LidResult] | None = None
    # The light housing alone (what add_cap adds, no ball wall) for a ball
    # of (outer, inner) radius: (cfg, radius, inner_radius) -> HousingResult.
    # None = the model can't make it.
    make_housing: Callable[[Any, float, float], HousingResult] | None = None
    housing_file: str = "housing.stl"  # its standard name, in output/
    lid_only: tuple[str, ...] = ()  # parameters that shape only the lid (litho-lid)
    lid_shared: tuple[str, ...] = ()  # needed by both: the lid fits only with the same values
    lid_file: str = "lid.stl"  # the standard lid, in output/
    # Static picture of the model (default parameters): (width, height,
    # background RGB) -> image, shown under the model list. None = no picture.
    picture: Callable[[int, int, tuple], Image.Image] | None = None
    # GUI field range (from, to, step) of some parameters (others: 0..60 by 0.1).
    ranges: dict[str, tuple[float, float, float]] = field(default_factory=dict)
    # Read-only text shown next to a parameter's field, from the current
    # parameters (config instance; None = some value is not valid).
    readouts: dict[str, Callable[[Any], str]] = field(default_factory=dict)
    # Text parameters: their allowed values (GUI list, CLI choices).
    choices: dict[str, tuple[str, ...]] = field(default_factory=dict)
    # Picture of the current parameters under a parameter's section:
    # (config instance or None if some value is not valid, width, height,
    # background RGB) -> image.
    pictures: dict[str, Callable[[Any, int, int, tuple], Image.Image]] = field(
        default_factory=dict)

    def help(self) -> dict[str, str]:
        """CLI help of each parameter (inline comments of the toml)."""
        return toml_comments(self.defaults_file)

    def sections(self) -> list[tuple[str, list[str]]]:
        """Parameters grouped like the toml: [(GUI group title, names)]."""
        data = tomllib.loads(self.defaults_file.read_text(encoding="utf-8"))
        return [(self.section_titles.get(sec, sec), list(keys)) for sec, keys in data.items()]

    def defaults(self) -> dict[str, Any]:
        d = self.config()
        return {f.name: getattr(d, f.name) for f in fields(self.config)}

    def cap_params(self) -> list[str]:
        """litho-cap options."""
        return [n for n in self.defaults() if n not in self.lid_only]

    def lid_params(self) -> list[str]:
        """litho-lid options."""
        return [n for n in self.defaults() if n in self.lid_only or n in self.lid_shared]


# ------------------------------------------------- screw lid (light_cap.py)
LID = (215, 220, 228)
LID_TOP = (238, 241, 246)
LID_EDGE = (120, 125, 135)
LID_UNDER = (176, 180, 188)  # underside of the lid, seen from below


def _screw_lid_preview(cap: light_cap.CapConfig, radius: float,
                       inner_radius: float) -> CapPreview:
    g = light_cap.CapGeometry.compute(cap, radius, inner_radius)
    warnings = []
    # Same rule as litho-cap: the housing must clear the plain inner wall.
    hd = math.hypot(cap.body_width / 2 + g.housing_ext, cap.light_thickness / 2 + g.housing_ext)
    z = max(abs(g.floor_z), abs(g.base_z))
    if g.inner_radius**2 - z**2 < (hd + 0.5) ** 2:
        warnings.append("palla troppo piccola per la lucina: l'alloggio tocca la "
                        "parete (il tappo darebbe errore)")
    return CapPreview(
        cut_z=g.cut_z, base_z=g.base_z,
        top_extra=cap.cap_height + cap.lid_thickness + 2,
        draw=lambda img, scale, cx, cy, elev: _draw_screw_lid(img, g, cap, scale, cx, cy, elev),
        warnings=warnings)


def _draw_screw_lid(img: Image.Image, g: light_cap.CapGeometry, cap: light_cap.CapConfig,
                    scale: float, cx: float, cy: float, view_elev: float) -> None:
    """The screw lid (cylinder) on the cut, with the neck and the cord. From
    above: top face with the neck hole; from below (view_elev < 0): the
    underside, and the neck / cord behind the lid (the ball, drawn after,
    covers what it hides)."""
    draw = ImageDraw.Draw(img)
    e = math.radians(view_elev)
    rc = cap.cut_diameter / 2 * scale
    k = max(abs(math.sin(e)), 0.004)  # ellipse flattening
    below = view_elev < 0

    def y_of(z: float) -> float:
        return cy - z * math.cos(e) * scale

    def ellipse(y: float, r: float, **kw) -> None:
        draw.ellipse((cx - r, y - r * k, cx + r, y + r * k), **kw)

    z0, z1 = g.cut_z + cap.axial_clearance, g.top_z + cap.lid_thickness
    y0, y1 = y_of(z0), y_of(z1)
    rn = cap.neck_diameter / 2 * scale
    yn = y_of(g.top_z + 9)

    def neck() -> None:  # the light's neck sticking out of the hole, and the cord (= hanger)
        draw.rectangle((cx - rn, yn, cx + rn, y1), fill=(245, 245, 245), outline=LID_EDGE)
        ellipse(yn, rn, fill=(250, 250, 250), outline=LID_EDGE)
        top = max(4.0, yn - 4 * scale)
        draw.line((cx, yn, cx, top), fill=(200, 60, 60), width=max(1, round(0.8 * scale)))

    if below:
        neck()
        ellipse(y1, rc, fill=LID, outline=LID_EDGE)  # top face: only its rim shows
    else:
        ellipse(y0, rc, fill=LID, outline=LID_EDGE)
    draw.rectangle((cx - rc, y1, cx + rc, y0), fill=LID)
    draw.line((cx - rc, y1, cx - rc, y0), fill=LID_EDGE)
    draw.line((cx + rc, y1, cx + rc, y0), fill=LID_EDGE)
    if below:
        ellipse(y0, rc, fill=LID_UNDER, outline=LID_EDGE)
    else:
        ellipse(y1, rc, fill=LID_TOP, outline=LID_EDGE)
        ellipse(y1, cap.neck_hole_diameter / 2 * scale, fill=(70, 72, 80))
        neck()


# ------------------------------------------------- static pictures
@dataclass
class SectionPart:
    shape: mf.Manifold  # assembled position, mm
    fill: tuple
    outline: tuple


def _area(pts: np.ndarray) -> float:
    x, y = pts[:, 0], pts[:, 1]
    return 0.5 * float((x * np.roll(y, -1) - np.roll(x, -1) * y).sum())


def section_picture(parts: list[SectionPart], window: tuple[float, float, float, float],
                    labels: list[tuple[str, tuple[float, float], tuple[float, float]]],
                    width: int, height: int, background: tuple,
                    caption: str = "") -> Image.Image:
    """Section of the parts through the plane y = 0 (x to the right, z up),
    drawn in order (later on top). window = (x0, x1, z0, z1) in mm, fitted
    into the image; labels = (text, point (x, z), text position (x, z)): the
    text there with a line to the point; caption: bottom left, dimmer."""
    img = Image.new("RGB", (width, height), background)
    draw = ImageDraw.Draw(img)
    size = max(11, round(height / 22))
    try:
        font = ImageFont.load_default(size=size)
    except TypeError:  # Pillow < 10.1: fixed-size bitmap font
        font = ImageFont.load_default()
    strip = size + 8 if caption else 0  # caption line under the drawing
    x0, x1, z0, z1 = window
    k = min(width / (x1 - x0), (height - strip) / (z1 - z0))
    ox, oz = (width - k * (x1 - x0)) / 2, (height - strip - k * (z1 - z0)) / 2

    def px(x: float, z: float) -> tuple[float, float]:
        return ox + (x - x0) * k, height - strip - oz - (z - z0) * k

    for part in parts:
        # Rotating +90 deg about x maps (x, y, z) to (x, -z, y): the slice at
        # the new z = 0 is the y = 0 plane, with -z as its second coordinate.
        polys = part.shape.rotate((90, 0, 0)).slice(0).to_polygons()
        # Holes (clockwise contours, negative area): drawn with the
        # background after the filled outlines.
        for hole in (False, True):
            for pts in polys:
                if (_area(pts) < 0) != hole:
                    continue
                xy = [px(x, -mz) for x, mz in pts]
                draw.polygon(xy, fill=background if hole else part.fill,
                             outline=part.outline)
    if strip:
        draw.rectangle((0, height - strip, width, height), fill=background)
    for text, point, at in labels:
        tx, ty = px(*at)
        draw.line((px(*point), (tx, ty)), fill=(200, 200, 205), width=1)
        draw.ellipse((*(c - 2 for c in px(*point)), *(c + 2 for c in px(*point))),
                     fill=(200, 200, 205))
        box = draw.textbbox((tx, ty), text, font=font, anchor="lm")
        draw.rectangle((box[0] - 3, box[1] - 2, box[2] + 3, box[3] + 2), fill=background)
        draw.text((tx, ty), text, fill=(235, 235, 240), font=font, anchor="lm")
    if caption:
        draw.text((6, height - 5), caption, fill=(150, 152, 160), font=font, anchor="ld")
    return img


LIFT = 9.0  # mm: the lid drawn lifted off the cap, to show both


def _screw_lid_picture(width: int, height: int, background: tuple) -> Image.Image:
    """Section of the top of a default ball with the screw-lid cap: ball
    wall + cap + housing, the light in it, the lid lifted above."""
    cfg, d = light_cap.CapConfig(), load_defaults()
    r = d["diameter"] / 2
    r_in = r - d["base_thickness"]
    g = light_cap.CapGeometry.compute(cfg, r, r_in)
    g.base_radius = (r + r_in) / 2
    p = light_cap.cap_parts(cfg, g)
    shell = mf.Manifold.sphere(r, 180) - mf.Manifold.sphere(r_in, 180)
    body = ((shell + p["base"] + p["housing"]).trim_by_plane((0, 0, -1), -g.cut_z)
            + p["disc"] - (p["pocket"] + p["led_hole"]))
    lid = p["lid"].translate((0, 0, LIFT))
    parts = [SectionPart(body, (226, 186, 120), (120, 90, 50)),
             SectionPart(p["light"], (120, 124, 134), (230, 230, 235)),
             SectionPart(lid, LID, LID_EDGE)]
    top = g.top_z + cfg.lid_thickness + LIFT
    xr = cfg.cut_diameter / 2
    hx = cfg.body_width / 2 + g.housing_ext
    labels = [
        ("coperchio a vite", (xr - cfg.lid_wall / 2, top - 1), (xr + 6, top + 3)),
        ("tappo filettato", (xr - cfg.lid_wall - cfg.thread_clearance - 0.5, g.top_z - 1.5),
         (xr + 6, g.top_z + 1)),
        ("palla", (math.sqrt(r**2 - (g.cut_z - 8) ** 2) - 0.8, g.cut_z - 8),
         (r - 4, g.cut_z - 3)),
        ("alloggio", (hx - g.housing_ext / 2, g.taper_z - 4), (r - 12, g.taper_z - 12)),
        ("lucina", (-cfg.body_width / 4, g.taper_z), (-r + 2, g.taper_z + 6)),
    ]
    window = (-r - 1, r + 13, g.led_tip_z - 3, top + 12)
    return section_picture(parts, window, labels, width, height, background,
                           "sezione, coperchio sollevato, misure predefinite")


def _screw_lid_lid(cfg: light_cap.CapConfig) -> LidResult:
    lid, neck_mm3 = light_cap.make_lid(cfg)
    gap = (cfg.neck_hole_diameter - cfg.neck_diameter) / 2
    return LidResult(lid, {"lid/neck": neck_mm3}, [
        (f"diameter {cfg.cut_diameter:g}, neck hole {cfg.neck_hole_diameter:g} (neck "
         f"{cfg.neck_diameter:g}: gap {gap:.2f} mm per side)")])


def _screw_lid_housing(cfg: light_cap.CapConfig, radius: float,
                       inner_radius: float) -> HousingResult:
    mesh, light_mm3 = light_cap.make_housing(cfg, radius, inner_radius)
    return HousingResult(mesh, {"light/cap": light_mm3}, [
        (f"for a ball of diameter {2 * radius:g}, wall {radius - inner_radius:g} mm: "
         f"cut diameter {cfg.cut_diameter:g}, cap {cfg.cap_height:g} mm high"),
        "print it like the ball: upside down, disc on the bed"])


SCREW_LID = CapModel(
    key="screw-lid",
    title="Lucina a batteria, coperchio a vite",
    hint="Per la lucina LED a batteria (CR2032) con il cordino dell'interruttore: la "
         "palla viene tagliata in cima e stampata insieme al tappo filettato, con "
         "l'alloggio che pende dentro e il LED che sporge dal fondo. Il coperchio a vite "
         "è a parte e ha il foro per il collo della lucina e il cordino, che fa anche da "
         "gancio. Il coperchio è uguale per tutte le palle: Genera lo rifà solo se ne "
         "cambi le misure.",
    about="integral threaded cap with a hanging housing for a battery LED light "
          "(CR2032, pull cord) + separate screw lid with the cord hole",
    config=light_cap.CapConfig,
    defaults_file=light_cap.CAP_DEFAULTS_FILE,
    labels={
        "cut_diameter": ("Diametro taglio (mm)", ("Diametro del taglio in cima = diametro "
                         "del coperchio.")),
        "led_diameter": ("Diametro LED", "Diametro del LED della lucina."),
        "led_height": ("Sporgenza LED", "Quanto sporge il LED sotto la parte piatta."),
        "flat_width": ("Larghezza parte piatta", ("Larghezza della parte piatta intorno "
                       "al LED.")),
        "taper_height": ("Altezza raccordo", ("Altezza della parte che si allarga dalla "
                         "parte piatta al corpo.")),
        "body_width": ("Larghezza corpo", "Larghezza massima del corpo della lucina."),
        "body_height": ("Altezza corpo", ("Altezza del corpo, dalla parte piatta alla "
                        "spalla.")),
        "neck_diameter": ("Diametro collo", "Collo sopra la spalla (linguetta e cordino)."),
        "light_thickness": ("Spessore lucina", "Spessore costante della lucina (piatta)."),
        "cap_height": ("Altezza disco filettato", "Disco filettato sopra il taglio."),
        "light_clearance": ("Gioco lucina", "Gioco tra lucina e alloggio, per lato."),
        "housing_wall": ("Parete alloggio", "Parete dell'alloggio."),
        "housing_floor": ("Fondo alloggio", "Fondo dell'alloggio, sotto la parte piatta."),
        "led_hole_clearance": ("Gioco foro LED", ("Gioco radiale del foro da cui esce il "
                               "LED.")),
        "base_thickness_cap": ("Base interna", ("Base piatta sotto il taglio che unisce "
                               "alloggio, tappo e parete.")),
        "thread_pitch": ("Passo filetto", "Passo del filetto."),
        "thread_depth": ("Profondità filetto", "Profondità del filetto (fianchi a 45°)."),
        "thread_root": ("Filetto alla base", "Larghezza del filetto alla base."),
        "thread_tip": ("Filetto in cima", "Larghezza del filetto in cima."),
        "thread_clearance": ("Gioco filetto", ("Gioco radiale tra filetto del tappo e del "
                             "coperchio.")),
        "lid_thickness": ("Piatto coperchio", "Spessore del piatto del coperchio."),
        "lid_wall": ("Parete coperchio", "Parete della gonna del coperchio."),
        "axial_clearance": ("Gioco assiale", ("Gioco tra gonna del coperchio e piano di "
                            "taglio.")),
        "neck_hole_diameter": ("Foro collo", ("Foro del coperchio per collo e cordino "
                               "(prova 1: stretto apposta).")),
        "lid_fillet": ("Raccordo coperchio", ("Raccordo sul bordo esterno del piatto (lato "
                       "piano di stampa, contro l'elephant foot); 0 = nessuno.")),
    },
    section_titles={"cut": "Taglio", "light": "Lucina (misure)", "cap": "Tappo e alloggio",
                    "thread": "Filetto", "lid": "Coperchio (uguale per tutte le palle)"},
    add_cap=light_cap.add_light_cap,
    preview=_screw_lid_preview,
    make_lid=_screw_lid_lid,
    make_housing=_screw_lid_housing,
    picture=_screw_lid_picture,
    lid_only=light_cap.LID_ONLY,
    lid_shared=light_cap.LID_SHARED,
)

# ------------------------------------------------- CR123A battery (battery_cap.py)
BATTERY = (70, 74, 84)
LED = (222, 186, 70)
STRIP = (230, 120, 40)


def _battery_preview(cap: battery_cap.BatteryCapConfig, radius: float,
                     inner_radius: float) -> CapPreview:
    g = battery_cap.BatteryGeometry.compute(cap, radius, inner_radius)
    return CapPreview(
        cut_z=g.cut_z, base_z=g.base_z, top_extra=cap.cap_height + cap.lid_head + cap.hook_height + 2,
        draw=lambda img, scale, cx, cy, elev: _draw_battery_lid(img, g, cap, scale, cx, cy,
                                                                elev))


def _draw_battery_lid(img: Image.Image, g: battery_cap.BatteryGeometry,
                      cap: battery_cap.BatteryCapConfig, scale: float, cx: float, cy: float,
                      view_elev: float) -> None:
    """The lid (cylinder) on the cut with the hook on top (Batte's round
    rod: two legs and a half circle, drawn facing the viewer)."""
    draw = ImageDraw.Draw(img)
    e = math.radians(view_elev)
    rc = cap.cut_diameter / 2 * scale
    k = max(abs(math.sin(e)), 0.004)
    below = view_elev < 0

    def y_of(z: float) -> float:
        return cy - z * math.cos(e) * scale

    def ellipse(x: float, y: float, r: float, **kw) -> None:
        draw.ellipse((x - r, y - r * k, x + r, y + r * k), **kw)

    y0, y1 = y_of(g.cut_z + cap.axial_clearance), y_of(g.top_z + cap.lid_head)
    ellipse(cx, y1 if below else y0, rc, fill=LID, outline=LID_EDGE)
    draw.rectangle((cx - rc, y1, cx + rc, y0), fill=LID)
    draw.line((cx - rc, y1, cx - rc, y0), fill=LID_EDGE)
    draw.line((cx + rc, y1, cx + rc, y0), fill=LID_EDGE)
    if below:
        ellipse(cx, y0, rc, fill=LID_UNDER, outline=LID_EDGE)
        return
    ellipse(cx, y1, rc, fill=LID_TOP, outline=LID_EDGE)
    top = g.top_z + cap.lid_head
    rr = cap.hook_rod_diameter / 2
    xa = cap.hook_width / 2 + rr
    knee = top + cap.hook_height - xa - rr
    rb = (xa + rr + battery_cap.HOOK_BASE_MARGIN) * scale
    yb = y_of(top + battery_cap.HOOK_BASE)
    draw.polygon([(cx - rb, y1), (cx - rb * 0.5, yb), (cx + rb * 0.5, yb), (cx + rb, y1)],
                 fill=LID, outline=LID_EDGE)  # the hook's low round base
    pts = [(xa, top), (xa, knee)]
    pts += [(xa * math.cos(a), knee + xa * math.sin(a)) for a in np.linspace(0, math.pi, 25)]
    pts += [(-xa, top)]
    line = [(cx + x * scale, y_of(z)) for x, z in pts]
    w = max(2, round(2 * rr * scale))
    draw.line(line, fill=LID_EDGE, width=w + 2, joint="curve")
    draw.line(line, fill=LID, width=w, joint="curve")


def _battery_picture(width: int, height: int, background: tuple) -> Image.Image:
    """Section of the top of a default ball with the CR123A cap: ball wall +
    cap + battery tube, battery, LED and contact strip, the lid lifted."""
    cfg, d = battery_cap.BatteryCapConfig(), load_defaults()
    r = d["diameter"] / 2
    r_in = r - d["base_thickness"]
    g = battery_cap.BatteryGeometry.compute(cfg, r, r_in)
    g.base_radius = (r + r_in) / 2
    p = battery_cap.cap_parts(cfg, g)
    shell = mf.Manifold.sphere(r, 180) - mf.Manifold.sphere(r_in, 180)
    body = ((shell + p["base"] + p["tube"]).trim_by_plane((0, 0, -1), -g.cut_z)
            + p["disc"] - p["voids"])
    xs = -(g.bore_radius - 0.02)  # strip: up the battery's side (drawn thicker), over its top
    t = 0.3
    strip = (battery_cap._box(xs, xs + t, -1, 1, g.flange_top_z, g.battery_top_z + t)
             + battery_cap._box(xs, 3, -1, 1, g.battery_top_z, g.battery_top_z + t)
             + battery_cap._box(xs, -cfg.led_offset, -1, 1, g.flange_top_z,
                                g.flange_top_z + t))
    leg = battery_cap._box(-0.2, 0.2, -1, 1, g.flange_top_z, g.shoulder_z - cfg.nub_height)
    lid = p["lid"].translate((0, 0, LIFT))
    parts = [SectionPart(body, (226, 186, 120), (120, 90, 50)),
             SectionPart(p["battery"], BATTERY, (230, 230, 235)),
             SectionPart(p["led"] + leg, LED, (120, 95, 30)),
             SectionPart(strip, STRIP, STRIP),
             SectionPart(lid, LID, LID_EDGE)]
    top = g.top_z + cfg.lid_head + LIFT
    hook_top = top + cfg.hook_height
    xr = cfg.cut_diameter / 2
    mid = (g.shoulder_z + g.battery_top_z) / 2
    labels = [
        ("gancio", (-cfg.hook_width / 2 - cfg.hook_rod_diameter / 2, hook_top - 4),
         (-r + 6, hook_top - 1)),
        ("coperchio a vite", (xr - cfg.lid_wall / 2, top - 2), (xr + 4, top + 3)),
        ("cupolina", (cfg.dome_diameter / 4, g.top_z + LIFT - cfg.dome_height / 2),
         (xr + 4, g.top_z + LIFT - 3)),
        ("tappo filettato", (xr - cfg.lid_wall - cfg.thread_clearance - 0.5, g.top_z - 1.5),
         (xr + 4, g.top_z - 7)),
        ("palla", (math.sqrt(r**2 - (g.cut_z - 12) ** 2) - 0.8, g.cut_z - 12),
         (r - 4, g.cut_z - 17)),
        ("pila CR123A", (cfg.battery_diameter / 4, mid), (r - 14, mid - 8)),
        ("lamierina", (xs, mid + 6), (-r + 1, mid + 12)),
        ("LED", (-cfg.led_offset, g.led_tip_z + 2), (-r + 8, g.led_tip_z - 1)),
    ]
    window = (-r - 1, r + 13, g.led_tip_z - 4, hook_top + 3)
    return section_picture(parts, window, labels, width, height, background,
                           "sezione, coperchio sollevato, misure predefinite")


def _battery_lid_side(cfg: battery_cap.BatteryCapConfig | None, width: int, height: int,
                      background: tuple) -> Image.Image:
    """The lid alone seen from the side (upright, hook up, no perspective),
    with its decoration (lid_pattern), lit from the upper left. Drawn per
    pixel at 2x and shrunk: wall + head + hook base are a solid of
    revolution (outline + relief, sampled from a relief texture), the hook a
    round rod along its axis; a depth buffer keeps the nearest."""
    img = Image.new("RGB", (width, height), background)
    if cfg is None:
        return img
    ss = 2
    w, h = width * ss, height * ss
    size = max(11, round(height / 14))
    try:
        font = ImageFont.load_default(size=size * ss)
    except TypeError:  # Pillow < 10.1
        font = ImageFont.load_default()
    strip = (size + 8) * ss
    rl, lid_h = cfg.cut_diameter / 2, cfg.lid_height
    rb = battery_cap.hook_base_radius(cfg)
    top = lid_h + cfg.hook_height
    margin = 1.0
    k = min(w / (2 * (rl + 1) + 2 * margin), (h - strip) / (top + 2 * margin))
    xs = (np.arange(w) + 0.5 - w / 2) / k
    pad = (h - strip - k * (top + 2 * margin)) / 2 / k  # spare room above and below (mm)
    zs = top + margin + pad - (np.arange(h - strip) + 0.5) / k
    x, z = np.meshgrid(xs, zs)
    depth = np.full(x.shape, -np.inf)
    normal = np.zeros((*x.shape, 3))
    # Solid of revolution: lid outline, then the hook's round base on top.
    t = np.clip((zs - lid_h) / battery_cap.HOOK_BASE, 0, 1)
    r_row = np.where(zs <= lid_h, battery_cap.outline(cfg, zs),
                     np.where(zs <= lid_h + battery_cap.HOOK_BASE,
                              rb * np.sqrt(1 - 0.75 * t * t), 0.0))
    r = np.broadcast_to(r_row[:, None], x.shape)
    inside = np.abs(x) < r
    phi = np.arcsin(np.clip(x / np.where(r > 0, r, 1), -1, 1))
    dr_dz = np.gradient(r_row, zs)[:, None] * np.ones_like(x)
    dh_du = np.zeros_like(x)
    if cfg.lid_pattern != "none":
        lay = decoration.Layout(rl, cfg.wall_height)
        per = 48
        tz = np.linspace(0, cfg.wall_height, max(2, round(cfg.wall_height * 12)))
        tex = lay.grid(per, tz)
        naz = tex.shape[1]
        g_u = np.gradient(tex, axis=1) / (2 * math.pi * rl / naz)
        g_z = np.gradient(tex, tz, axis=0)
        on = inside & (z >= 0) & (z <= cfg.wall_height)
        fi = (phi[on] % (2 * math.pi)) / (2 * math.pi) * naz
        fz = np.clip(z[on] / cfg.wall_height * (len(tz) - 1), 0, len(tz) - 1.001)
        i0, j0 = fz.astype(int), np.floor(fi).astype(int)
        a, b = fz - i0, fi - j0
        j1 = (j0 + 1) % naz
        j0 %= naz

        def sample(m):
            return ((1 - a) * ((1 - b) * m[i0, j0] + b * m[i0, j1])
                    + a * ((1 - b) * m[i0 + 1, j0] + b * m[i0 + 1, j1]))

        dh_du[on] = sample(g_u)
        dr_dz[on] += sample(g_z)
    cp, sp = np.cos(phi), np.sin(phi)
    # outward normal ~ e_r - dh/du e_phi - dr/dz e_z (view: x right, y to the viewer, z up)
    n = np.stack([sp - dh_du * cp, cp + dh_du * sp, -dr_dz], -1)
    depth[inside] = (r * cp)[inside]
    normal[inside] = n[inside]
    # Hook rod: distance from its axis.
    path, _ = battery_cap.hook_path(cfg, lid_h)
    rr = cfg.hook_rod_diameter / 2
    box = ((x > path[:, 0].min() - rr) & (x < path[:, 0].max() + rr)
           & (z > lid_h) & (z < top + rr))
    px, pz = x[box], z[box]
    best = np.full(px.shape, np.inf)
    cx, cz = np.zeros_like(px), np.zeros_like(pz)
    for (ax, az), (bx, bz) in pairwise(path):
        ux, uz = bx - ax, bz - az
        tt = np.clip(((px - ax) * ux + (pz - az) * uz) / (ux * ux + uz * uz), 0, 1)
        qx, qz = ax + tt * ux, az + tt * uz
        d = np.hypot(px - qx, pz - qz)
        closer = d < best
        best, cx, cz = np.where(closer, d, best), np.where(closer, qx, cx), np.where(closer, qz, cz)
    rod = best < rr
    dy = np.sqrt(np.maximum(rr * rr - best * best, 0))
    sub_depth, sub_n = depth[box], normal[box]
    front = rod & (dy > sub_depth)
    sub_depth[front] = dy[front]
    sub_n[front] = np.stack([px - cx, dy, pz - cz], -1)[front]
    depth[box], normal[box] = sub_depth, sub_n
    # Fillet at the foot of each leg: a surface of revolution round the
    # leg's axis, radius hook_fillet_radius above the base under it.
    f = cfg.hook_fillet
    xa = cfg.hook_width / 2 + rr
    for x0 in (-xa, xa) if f > 0 else ():
        sel = ((np.abs(x - x0) < rr + f) & (z > lid_h - 0.2)
               & (z < lid_h + battery_cap.HOOK_BASE + f + 0.1))
        px, pz = x[sel], z[sel]
        dx = px - x0
        y0 = np.sqrt(np.maximum((rr + f / 2) ** 2 - dx * dx, 0))  # ~ where it starts
        hb = lid_h + battery_cap.hook_base_height(cfg, np.hypot(px, y0)) - battery_cap.FILLET_SINK
        rho = battery_cap.hook_fillet_radius(cfg, pz - hb)
        slope = (battery_cap.hook_fillet_radius(cfg, pz - hb + 0.01)
                 - battery_cap.hook_fillet_radius(cfg, pz - hb - 0.01)) / 0.02
        dy = np.sqrt(np.maximum(rho * rho - dx * dx, 0))
        sub_depth, sub_n = depth[sel], normal[sel]
        front = (np.abs(dx) < rho) & (pz >= hb) & (dy > sub_depth)
        sub_depth[front] = dy[front]
        sub_n[front] = np.stack([dx, dy, -slope * rho], -1)[front]
        depth[sel], normal[sel] = sub_depth, sub_n
    # Light.
    drawn = np.isfinite(depth)
    nn = normal / np.maximum(np.linalg.norm(normal, axis=-1, keepdims=True), 1e-9)
    light = np.array([-0.45, 0.75, 0.5])
    light /= np.linalg.norm(light)
    diff = np.clip(nn @ light, 0, 1)
    half = light + np.array([0, 1.0, 0])
    spec = np.clip(nn @ (half / np.linalg.norm(half)), 0, 1) ** 30
    col = (np.array(LID, float) * (0.35 + 0.65 * diff)[..., None]
           + 70 * spec[..., None])
    rgb = np.empty((h, w, 3))
    rgb[:] = background
    rgb[: h - strip][drawn] = col[drawn]
    big = Image.fromarray(np.clip(rgb, 0, 255).astype(np.uint8))
    ImageDraw.Draw(big).text(
        (6 * ss, h - 5 * ss), "coperchio di lato, misure attuali", fill=(150, 152, 160), font=font, anchor="ld")
    return big.resize((width, height), Image.LANCZOS)


def _battery_lid(cfg: battery_cap.BatteryCapConfig) -> LidResult:
    lid, battery_mm3 = battery_cap.make_lid(cfg)
    gap = cfg.battery_top_gap - cfg.dome_height
    deco = "" if cfg.lid_pattern == "none" else f", decoration {cfg.lid_pattern}"
    return LidResult(lid, {"lid/battery": battery_mm3}, [
        (f"diameter {cfg.cut_diameter:g}, dome {cfg.dome_diameter:g} x {cfg.dome_height:g} "
         f"({gap:.2f} mm above the battery when tight), hook {cfg.hook_width:g} mm wide, "
         f"{cfg.hook_height:g} high{deco}"),
        (f"{cfg.thread_turns:g} turns of thread, {cfg.lid_height:.2f} mm high without the "
         "hook"),
        ("print it upright (skirt on the bed, hook up) with support only inside the "
         "skirt, under the ceiling and the dome")])


def _battery_housing(cfg: battery_cap.BatteryCapConfig, radius: float,
                     inner_radius: float) -> HousingResult:
    mesh, inter = battery_cap.make_housing(cfg, radius, inner_radius)
    return HousingResult(mesh, inter, [
        (f"for a ball of diameter {2 * radius:g}, wall {radius - inner_radius:g} mm: "
         f"cut diameter {cfg.cut_diameter:g}, {cfg.thread_turns:g} turns of thread"),
        ("print it like the ball: upside down, disc on the bed, supports only inside "
         "the battery tube")])


CR123A = CapModel(
    key="cr123a",
    title="Pila CR123A e LED (luce di Batte), coperchio interruttore",
    hint="Per la luce di Batte: pila CR123A con il + in basso, LED da 5 mm in fondo e "
         "lamierina che sale lungo la pila. La palla viene tagliata in cima e stampata "
         "insieme al tappo filettato, con il tubo della pila che pende dentro e il LED che "
         "esce dal fondo. Il coperchio a vite fa da interruttore: avvitato a fondo, la "
         "cupolina sotto preme la lamierina sul − della pila (acceso); allentato, spento. "
         "Il coperchio è pieno, col gancio di Batte sopra per appendere la palla; si "
         "stampa dritto (gonna sul piatto) col supporto solo dentro. Dentro, le misure sono "
         "quelle di Batte; fuori, taglio e filetto sono larghi come nel modello con la "
         "lucina a vite. Il coperchio è uguale per tutte le palle.",
    about="CR123A battery + 5 mm LED (Batte's light): battery tube hanging inside, "
          "integral threaded cap as wide as screw-lid's + screw lid whose dome presses the "
          "contact strip (tight = on), hook on top",
    config=battery_cap.BatteryCapConfig,
    defaults_file=battery_cap.DEFAULTS_FILE,
    labels={
        "cut_diameter": ("Diametro taglio (mm)", ("Diametro del taglio in cima = diametro "
                         "del coperchio.")),
        "battery_diameter": ("Diametro pila", "Diametro della pila CR123A."),
        "battery_length": ("Lunghezza pila", "Lunghezza della pila, bottoncino + compreso."),
        "nub_height": ("Bottoncino +", "Quanto sporge il bottoncino + della pila."),
        "led_diameter": ("Diametro LED", "Diametro del corpo del LED (tondo da 5 mm)."),
        "led_flange_diameter": ("Diametro tesa LED", ("Diametro della tesa, il bordino alla "
                                "base del LED.")),
        "led_flange_height": ("Altezza tesa LED", "Altezza della tesa del LED."),
        "led_length": ("Lunghezza LED", "Corpo del LED sotto la tesa (cupola compresa)."),
        "battery_top_gap": ("Pila sotto la cima", ("Quanto sta la cima della pila sotto la "
                            "cima del disco: spazio per le pieghe della lamierina e la "
                            "cupolina.")),
        "battery_clearance": ("Gioco pila", "Gioco intorno alla pila, per lato."),
        "strip_thickness": ("Spessore lamierina", ("Lamierina che sale lungo la pila: il "
                            "foro è più largo di tanto.")),
        "tube_wall": ("Parete tubo", "Parete del tubo della pila."),
        "mouth_chamfer": ("Smusso imbocco", "Smusso a 45° all'imbocco del foro della pila."),
        "cone_flat_diameter": ("Fondo del cono", ("Fondo piatto del cono a 45° sotto la "
                               "pila, dove sta la sede del LED.")),
        "led_drop": ("LED sotto la pila", ("Distanza tra la spalla della pila e la cima della "
                     "tesa del LED (lì si piega la gamba −).")),
        "led_clearance": ("Gioco LED", "Gioco radiale della sede (tesa) e del foro (corpo)."),
        "led_floor": ("Fondo sotto il LED", ("Fondo del tubo sotto la tesa, col foro da cui "
                      "esce il LED.")),
        "led_offset": ("Spostamento LED", ("LED spostato dall'asse così che la gamba + stia "
                       "sotto il bottoncino + della pila.")),
        "leg_slot_width": ("Fessura gamba −", "Larghezza della fessura della gamba − piegata."),
        "solder_pocket_width": ("Tasca saldatura", ("Larghezza della tasca alla parete per la "
                                "saldatura tra gamba − e lamierina.")),
        "base_thickness_cap": ("Base interna", ("Base piatta sotto il taglio che unisce tubo, "
                               "tappo e parete.")),
        "thread_turns": ("Giri filetto", ("Giri di filetto sul disco sopra il taglio (sulla "
                         "sua cima batte il coperchio), da 2 a 4. Il coperchio si allenta per "
                         "spegnere e deve tenere la palla appesa: si sfila dopo circa 0,3 giri "
                         "meno di questi. Ogni giro alza il disco e il coperchio di un passo; "
                         "accanto, l'altezza esterna del coperchio senza gancio.")),
        "thread_pitch": ("Passo filetto", "Passo del filetto."),
        "thread_depth": ("Profondità filetto", "Profondità del filetto (fianchi a 45°)."),
        "thread_root": ("Filetto alla base", "Larghezza del filetto alla base."),
        "thread_tip": ("Filetto in cima", "Larghezza del filetto in cima."),
        "thread_clearance": ("Gioco filetto", ("Gioco radiale tra filetto del tappo e del "
                             "coperchio.")),
        "lid_wall": ("Parete coperchio", "Parete della gonna del coperchio."),
        "axial_clearance": ("Gioco assiale", ("Gioco tra gonna del coperchio e piano di "
                            "taglio.")),
        "lid_head": ("Testa coperchio", ("Spessore della testa piena del coperchio, su cui "
                     "sta il gancio.")),
        "dome_diameter": ("Diametro cupolina", ("Cupolina liscia sotto il coperchio che "
                          "preme la lamierina sulla pila.")),
        "dome_height": ("Altezza cupolina", ("Altezza della cupolina: a coperchio stretto "
                        "resta (pila sotto la cima − questa) sopra la pila.")),
        "hook_rod_diameter": ("Spessore gancio", ("Diametro del tondino del gancio per "
                              "appendere la palla.")),
        "hook_width": ("Larghezza foro gancio", "Larghezza dell'apertura tra le gambe del gancio."),
        "hook_height": ("Altezza gancio", ("Altezza del gancio sopra la testa del coperchio "
                        "(base compresa).")),
        "hook_fillet": ("Raccordo gancio", ("Raccordo alla base delle gambe del gancio, "
                        "dove si attaccano alla base tonda: il gancio stampato è più "
                        "robusto. 0 = nessuno.")),
        "lid_fillet": ("Raccordo coperchio", ("Raccordo sul bordo esterno in cima alla testa; "
                       "0 = nessuno.")),
        "lid_pattern": ("Decoro coperchio", ("Disegno in rilievo sulla parete esterna del "
                        "coperchio. none = liscio; batte = quello del tappo decorato di "
                        "Batte: festone sul bordo, due file di perline, gigli e stelline a 4 "
                        "punte, ridimensionato all'altezza del coperchio (più giri di "
                        "filetto = coperchio più alto = disegno più grande); i rilievi si "
                        "stampano senza supporti. Sotto, il coperchio visto di lato.")),
    },
    section_titles={"cut": "Taglio", "battery": "Pila e LED (misure)",
                    "tube": "Tappo e tubo della pila", "thread": "Filetto",
                    "lid": "Coperchio (uguale per tutte le palle)",
                    "decoration": "Decorazione del coperchio"},
    add_cap=battery_cap.add_battery_cap,
    preview=_battery_preview,
    make_lid=_battery_lid,
    make_housing=_battery_housing,
    picture=_battery_picture,
    ranges={"thread_turns": (battery_cap.TURNS_MIN, battery_cap.TURNS_MAX, 0.25)},
    readouts={"thread_turns": lambda c: (
        "coperchio: —" if c is None else f"coperchio alto {c.lid_height:.2f} mm senza gancio")},
    choices={"lid_pattern": decoration.PATTERNS},
    pictures={"lid_pattern": _battery_lid_side},
    lid_only=battery_cap.LID_ONLY,
    lid_shared=battery_cap.LID_SHARED,
    lid_file="lid_cr123a.stl",
    housing_file="housing_cr123a.stl",
)

CAP_MODELS: dict[str, CapModel] = {m.key: m for m in (SCREW_LID, CR123A)}
DEFAULT_CAP_MODEL = next(iter(CAP_MODELS))
# Lids go to their own folder inside the output one (litho-lid, GUI).
LID_DIR = "lids"


def model_of(cfg) -> CapModel:
    """The model a parameter object belongs to."""
    for m in CAP_MODELS.values():
        if type(cfg) is m.config:
            return m
    raise TypeError(f"not a cap model's parameters: {type(cfg).__name__}")


def _check(m: CapModel) -> None:
    names = set(m.defaults())
    toml = {n for _, keys in m.sections() for n in keys}
    bad = (names ^ set(m.labels)) | (names ^ toml) | (set(m.lid_only + m.lid_shared) - names)
    if bad:
        raise RuntimeError(f"cap model {m.key}: parameters out of sync: {sorted(bad)}")
    if (set(m.ranges) | set(m.readouts) | set(m.choices) | set(m.pictures)) - names:
        raise RuntimeError(f"cap model {m.key}: ranges/readouts/choices/pictures of "
                           "unknown parameters")
    texts = {n for n, v in m.defaults().items() if isinstance(v, str)}
    if texts != set(m.choices):
        raise RuntimeError(f"cap model {m.key}: text parameters need choices: "
                           f"{sorted(texts ^ set(m.choices))}")
    if m.make_lid is None and m.lid_params():
        raise RuntimeError(f"cap model {m.key}: lid parameters but no lid")


for _m in CAP_MODELS.values():
    _check(_m)
