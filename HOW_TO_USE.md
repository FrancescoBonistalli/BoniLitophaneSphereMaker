# How to use

**Easiest: the desktop app.** Run `./install.sh` once, then open
*Litho Sphere* from the applications menu (or `uv run litho-ui`). Choose the
photo (none is chosen at startup: the preview shows a plain ball), move the
sliders while watching the preview (orange = photo hidden by
the cap, warnings below the ball; tone, mesh and cap settings appear with
**Avanzate**), click **Genera**: `output/<name>_cap.stl`
(ball + cap, already upside down for printing) and `output/lids/lid.stl`.
**Impostazioni → Salva…** stores all the parameters under a name
(`presets/<name>.toml`); pick it from the list next time to reuse them for
another ball (the photo is not part of it). An orange **↺** next to a field
means it differs from its reference value: click it to put back only that
field, as in the settings picked from the list or, with none picked, the
default (the pointer resting on it says which value). Once settings are
picked or saved, any change makes their name orange with **● modificate**
next to it (the pointer on it lists what changed): save again to keep it.
Different photos around the
same ball: **Avanzate → Più foto** (see "Different photos" below). The
mouse wheel only scrolls the panel: it never changes a number, a drop-down
choice or the tab under the pointer (use the arrows, the keyboard or a click).
The **–** / **□** buttons on the right of *Tappo luce* and *Genera* reduce
that section to its title row (it stays in its place, at the bottom; the
tabs get the room) or expand it again; the choice is remembered.
**Solo tappo** (in *Tappo luce*): **Genera** makes only the lid of the chosen
model (`output/lids/lid.stl`, or `<name>_lid…` with non-default measurements), no
ball and no photo needed; the other two boxes are greyed out meanwhile.
**Solo alloggio luce** (next to them or on the row below, depending on the window width; only with *Avanzate*): **Genera** makes only
the light housing of the chosen model, without the ball — threaded disc,
inner base and light housing / battery tube, for the current ball diameter
and wall, upside down like the ball (`output/housing….stl`) — a small print
to try the light and the lid; the other boxes are greyed out meanwhile.
Command line: `uv run litho-housing [--model KEY] [--diameter 80] [--wall 1.6]`.
**Avanzate → Tappo luce** starts with **Modello**, the list of cap +
light-housing models (*Lucina a batteria, coperchio a vite* and *Pila CR123A e
LED (luce di Batte), coperchio interruttore*, see below);
every model fits every ball and has its own measurements, shown under the
list after a picture of the model (a section with the default measurements:
ball, cap, light housing, the light, the lid lifted). The measurements are
grouped in sections (*Taglio*, *Pila e LED*, …) that start folded: click a
title to show / hide its fields (**↺** after a folded title = something in it
differs). The chosen model is saved with the settings. Click the **☆** next to the list to open the app
always with the model shown (**★** = the startup one).
Uninstall: `./install.sh --uninstall`.

The same from the command line:

1. **Install** (once): `uv sync`
2. **Put your photo** in `photos/` (jpg/png; any size; transparent = white).
3. **Generate**:
   ```bash
   uv run litho-sphere photos/photo.jpg
   ```
   → STL saved in `output/photo.stl` (or choose with `-o path.stl`).
   `output/` holds what you print; test/prototype parts go in `output/test/`.
4. **Slice & print**: white PLA, 100% infill, LED light only.

## Light cap for the battery LED light (optional)

A second command turns the ball into one with a threaded cap and a housing for
the small battery LED light; the screw lid (its hole lets the cord out, which
is also the hanger) is the same for every ball, so it has its own command:

```bash
uv run litho-cap output/photo.stl   # every ball
uv run litho-lid                    # once
```
→ `output/photo_cap.stl` (ball + cap, one piece) and `output/lids/lid.stl`.
Print the ball **upside down** (cap on the bed), or add `--flip` to get it
already in that orientation; the lid is written plate down, ready to print.
If you pass cut/thread/cap-height options to litho-cap, it prints the
litho-lid command with the same values. The ball from litho-sphere is always closed
(no holes): the cap replaces the top. If the photo reaches the cap area
(above ~55° latitude) it still works, with a warning: above 60° the photo is
cut away and from 55° it is backed by the cap's inner base (default
`--lat-max 45` stays clear). Options (cut size, light measurements, clearances, thread):
`uv run litho-cap --help`, `uv run litho-lid --help`; defaults in
[`src/litho_sphere/caps/screw_lid/defaults.toml`](src/litho_sphere/caps/screw_lid/defaults.toml).
This is the cap model `screw-lid`, the default; `--model KEY` on both
commands picks another one (the list is in `--help`), each with its own
options: `uv run litho-cap --model KEY --help`.

### CR123A battery + LED (Batte's light): `--model cr123a`

For Batte's light: a CR123A battery (+ down), a 5 mm LED at the bottom and a
thin metal strip soldered to the LED's − leg, running up the battery's side
and folded over its − top. The ball gets a tube for the battery hanging inside
(the LED pokes out of its bottom); the screw lid is the switch: screwed tight,
the small dome under it presses the strip on the battery (on), loosened, off.
The light has no cord: the lid is solid, with Batte's hook on top to hang
the ball.

```bash
uv run litho-cap output/photo.stl --model cr123a   # every ball
uv run litho-lid --model cr123a                     # once -> output/lids/lid_cr123a.stl
```
Inside (battery, cone, LED seat, slot, solder pocket, dome) and the hook the
measurements are Batte's, placed from the disc top where the lid bears, as he
places them from his neck top; outside it is as wide as the screw-lid model
(cut 40 mm, same thread), not his narrow neck, so the ball starts from a
wider cut. The thread is set in turns (*Giri filetto*, 2 to 4, default 3;
next to it the GUI shows the lid's height without the hook): you loosen the
lid to switch off and it must still hold the hanging ball; it comes off
after about 0.3 turns less than that (2.7 with 3). Print the ball upside down like the other model (Batte: supports
only inside the battery tube); the lid upright like Batte's (skirt on the
bed, hook up), with support only inside the skirt, under the ceiling and
the dome. *Raccordo gancio* (`--hook-fillet`, default 1 mm, 0 = none): the
hook's legs flare into its round base with a rounded fillet, so the printed
hook is stronger where it would break (up to about 1.4 mm with the default
hook). *Decorazione del coperchio* (`--lid-pattern`): `none` (plain) or
`batte`, the pattern of Batte's decorated lid (scalloped rim, two rows of
beads, fleurs-de-lis and 4-point stars) in relief on the lid's outer wall,
scaled to the lid's height (more thread turns = taller lid = bigger pattern;
12 lilies around the 40 mm lid), printable without supports like his; the
GUI shows the lid seen from the side under the list. Defaults in
[`src/litho_sphere/caps/cr123a/defaults.toml`](src/litho_sphere/caps/cr123a/defaults.toml).

The photo's top edge (cap side) doesn't end with a step: dark relief there
rises as a ramp, at `--top-edge-angle` (default 30°) above horizontal when
printed upside down, so nothing hangs in the air (dark areas right at that
edge fade over ~4 mm; 0 = horizontal ledge, shortest).
Printed upside down, the outside of the upper half faces down and comes out
slightly rough (the inside is smooth; the STL is fine). In the slicer: walls
inner then outer, slow down + full fan on overhangs, outer wall 40-50 mm/s.
Not yet verified on a full ball: so far only the top part + lid were printed.

## Most useful options

| Option | Default | Effect |
|---|---|---|
| `--diameter` | 80 | ball size (mm) |
| `--base-thickness` | 1.6 | plain ball wall (mm) |
| `--min-thickness` `--max-thickness` | 0.6 / 2.7 | photo: white thinner, black thicker (mm) |
| `--faces` | 2 | copies of the photo (2 = front + back, 180° each) |
| `--lat-min` `--lat-max` | -45 / 45 | photo height on the ball (deg) |
| `--lon-span` | 180 | photo width **per face** (deg, max 360 / faces) |
| `--lon-center` | 0 | rotate the photos around the ball (deg) |
| `--fit` | crop | `crop` / `stretch` / `contain` (see below) |
| `--zoom` | 1 | zoom into the photo centre (1.5 = 150%): trims borders, same size on the ball |
| `--pan-x` `--pan-y` | 0 / 0 | move the photo inside its area when zoom/crop cut part of it (% of the margin, -100..100, + = right / up) |
| `--edge-fade` | 0 | white vignette: over this width (mm) inside its 4 edges the photo fades to white, no hard cut (0 = off) |
| `--edge-fade-tone` | 0 | grey the vignette fades to instead of pure white (%, 0 = white, 100 = black) |
| `--contrast` `--gamma` `--invert` | 1 / 1 / off | tone tweaks |
| `--shadows` | 0 | change only the dark areas (−100 to 100 %): + = lighter, e.g. eyes that come out black, − = darker |
| `--resolution` | 0.1 | detail (mm); 0.1 ≈ 180 MB / 4 s, 0.2 ≈ 46 MB / 1.5 s |

All options: `uv run litho-sphere --help`
All default values in one file: [`src/litho_sphere/sphere/defaults.toml`](src/litho_sphere/sphere/defaults.toml)

## Two faces

The ball has 2 faces of 180° (front and back); the same photo is printed,
centred, on each. `--faces 1` = single photo, `--faces 3` = three copies, etc.
The first face (`--lon-center`, the one the GUI preview shows at start) is
the front of the STL (towards -Y): a slicer or viewer shows it from the front,
upside down with `--flip`.

## Different photos

Give several photos: the ball is split into equal sectors, one per photo, in
the order given (left to right seen from outside; the first one is centred at
`--lon-center`). `--faces` is then the number of photos.

```bash
uv run litho-sphere photos/a.jpg photos/b.jpg photos/c.jpg \
    --photo-param 2 zoom=1.5 --photo-param 3 lat_max=40 --photo-param 3 invert=true
```

Every photo can have its own `lat_min`, `lat_max`, `lon_span` (max 360 /
photos), `fit`, `zoom`, `pan_x`, `pan_y`, `edge_fade`, `edge_fade_tone`, `gamma`, `contrast`,
`shadows`, `invert`:
`--photo-param N KEY=VALUE` (N = 1 for the first photo, repeat as needed);
the normal options are the value for the photos without their own. Not given,
`lon_span` is capped at the sector (3 photos → 120°). Ball, thickness, mesh
and `--lon-center` are shared.

In the app: **Avanzate → Più foto**, tick *Foto diverse intorno alla palla*,
add the photos (each one starts with the settings of *Palla e foto*), pick one
in the list to adjust its own position, crop and tone; **Su / Giù** change the
order. The photo row at the top and the single-photo settings are greyed out
meanwhile (the list starts empty; the preview shows only its photos).

Settings for several photos: with *Foto diverse* ticked, **Impostazioni →
Salva…** also stores each photo's own settings, in order (`[photo.1]`,
`[photo.2]`, … in the file, with the photo's file name), and the list shows
only these presets (untick to see the others). Loading one gives photo 1's
settings to the first photo of the list, photo 2's to the second, and so on,
also to photos added afterwards; with fewer photos only the first settings
are used. **Mostra lista file originale** shows the files used when it was
saved (greyed, read-only), each one next to the photo now in that place
("✓ già in elenco" if it is the same file, "← ora: x.png" if not), so you know
how many photos to add and in which order; press it again to get your list
back. **Applica lista originale** looks for those files in `photos/` and
`decorations/` (or at the same full path, for photos picked elsewhere) and, if
it finds every one with the same name, puts them in the list with their
settings, replacing the photos there (it asks first). If even one is missing
it changes nothing and a popup lists the missing files. The photos themselves
are not stored.

The **↺** next to a field of the selected photo puts back only that field:
as saved for that photo in the chosen preset (also after moving it in the
list), otherwise the default; a photo that was as wide as its sector gets
the width of its sector now.

## Standard decorations

`decorations/` holds ready-made pictures drawn by the program (for now
`fiocco_di_neve.png`, a white snowflake on black: the flake glows, the black
background is the thick part). In the app they are listed after your photos
as `decorations/…`, also in *Più foto*, so you can mix them with photos.
They are square: no crop with a 90° width and the photo band at -45…45°,
for example four snowflakes:

```bash
uv run litho-sphere decorations/fiocco_di_neve.png --faces 4 --lon-span 90
```

or, in *Più foto*, give the snowflake `Larghezza (°)` 90 (or press
*Larghezza senza ritaglio*). *Negativo* gives a dark snowflake on a light
ball. To redraw them: `uv run python -m litho_sphere.decorations`
(`src/litho_sphere/decorations.py`, where new ones are added).

## Decoration between the photos

When the photo is narrower than its face (`--lon-span` less than 360 /
`--faces`; with *Più foto*, less than its sector) there is plain ball between
the copies. `--decoration` fills that room with a picture, for example the
snowflake:

```bash
uv run litho-sphere photos/a.jpg --lon-span 120 --decoration decorations/fiocco_di_neve.png
```

On every room between two photos: the picture's background (the colour of
its border) fills the room, as tall as the photo; its drawing sits in the
middle, as big as `--deco-size` % (default 90) of the largest circle that fits
between the two photos — seen on the ball, so it stays round also away from
the equator and never touches the photos at 100 or less. It follows the photo:
change the width, the number of copies or the height and the decoration is
resized. With *Più foto* each room is sized on its two neighbours.

Its tone is its own: `--deco-contrast` (default 0.4), `--deco-gamma`,
`--deco-shadows` and `--deco-invert` (on by default; `--no-deco-invert`
turns it off). The defaults give the snowflake dark and raised on a light
background. The photo's tone options don't touch it.
`--deco-edge-fade 4` fades its room to white over 4 mm inside its four edges,
like `--edge-fade` does for the photo (with both, the photo and the decoration
meet in a continuous light strip); `--deco-edge-fade-tone` is its grey, like
`--edge-fade-tone`.

`--deco-blend` joins the photos and the decoration instead: the room's
background starts from the real edge of each photo (its tones, and for a
short way its details) and turns smoothly into the decoration's background,
within about a fifth of the room's width; the drawing stays on top as it is.
It is computed for the current photos and sizes every time (a fraction of a
second). It replaces `--deco-edge-fade` (ignored), and the photos'
`--edge-fade` is left out on the sides that meet a decoration (kept at the
top and bottom), so the blend starts from the photo itself.

In the app: the **Decorazione** panel under the tabs. Tick *Decorazione tra le
foto*, pick the picture (the `decorations/` ones first, then your photos);
while it is ticked the panel shows *Dimensione* and the decoration's own
*Sfumatura bordi* and *Scurezza sfumatura* (☆ = value the app opens with),
*Contrasto*, *Gamma*,
*Ombre*, *Negativo* and, last, *Raccordo con le foto* (`--deco-blend`: while
it is ticked the decoration's two fade fields are greyed out). The preview shows it at once
(turn the view by 90° to see it from the front); if the photo fills its face
a warning says there is no room. Presets save the choice and the settings.

## Whole photo, no crop, white around it

Easiest: **`--fit contain`** → the photo is made as large as fits in
`lon-span × (lat-max - lat-min)` without cropping or distortion:

```bash
uv run litho-sphere photos/photo.jpg --fit contain
```

- tall photo (e.g. phone 3:4) → full height, width computed for you
- wide photo (e.g. 4:1) → full width, lower band centred on the equator
- the command prints the placement used, e.g.
  `photo: 2 face(s), lon-span 67.5 deg, lat -45.0..45.0 deg`

### Lon-span formula (to set it by hand, with the default `--fit crop`)

```
lon-span = (lat-max - lat-min) × width / height        (max 360 / faces)
```

| Photo | Default height 90° (±45) | Height 70° (±35) |
|---|---|---|
| 3:4 portrait (phone) | `--lon-span 67.5` | `--lon-span 52.5` |
| 9:16 portrait | `--lon-span 50.6` | `--lon-span 39.4` |
| 1:1 square | `--lon-span 90` | `--lon-span 70` |
| 4:3 landscape | `--lon-span 120` | `--lon-span 93.3` |
| 2:1 panorama | `--lon-span 180` (default) | `--lon-span 140` |

If the aspect doesn't match, `crop` cuts the excess, `stretch` distorts the
photo to fill, `contain` shrinks the area instead. The photo narrows slightly towards its top and
bottom edge (sphere geometry); a smaller height (±35) reduces this.

## Tips

- Too much background around the subject → `--zoom 1.3` (or 1.5, 2 ...).
- Subject not centred → after zoom (or with `crop`) move it with `--pan-x` / `--pan-y`
  (e.g. `--pan-x 60` keeps more of the left side, so the photo moves right).
- Hard cut where the photo ends → `--edge-fade 4` (*Sfumatura bordi* in the
  app, also per photo in *Più foto*): over 4 mm inside its four edges the
  photo fades to white (thin wall), measured on the ball. Sides that meet the
  next copy (a photo as wide as its face) stay joined. In the app, ☆ next to
  the field makes the value shown the one the window opens with (★ = it is).
- The fade to pure white leaves a groove along the edge (the wall goes down
  to the white thickness, thinner than the plain ball) → raise
  `--edge-fade-tone` (*Scurezza sfumatura*, slider under *Sfumatura bordi*):
  the edge fades to a grey instead; with the default thicknesses ~48 % is the
  plain wall, so photo and ball meet without a groove; 100 = black.
- Low-contrast photo → `--contrast 1.3`. Too dark → `--gamma 0.8`.
- Eyes or other small areas much blacker than the rest → `--shadows 40`
  (*Ombre* in the app, also per photo in *Più foto*); negative values make the
  dark areas darker instead. Tones lighter than that percentage don't change;
  high values make dark photos flat.
