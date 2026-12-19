# BoniLitophaneSphereMaker

A home-made lithophane sphere maker: turns a photo into a hollow Christmas ball
with the photo in low relief, exported as an STL ready for 3D printing.

See [HOW_TO_USE.md](HOW_TO_USE.md) for the short version.

## Desktop app (Linux)

```bash
./install.sh            # once: "Litho Sphere" appears in the applications menu
```

Left: live preview of the ball with the photo and the light cap; right: photo
(from `photos/`) and parameters; **Genera** writes the ball with the cap and the
lid to `output/`. Parameter sets can be saved by name (**Impostazioni**,
`presets/`) and reloaded for other balls. Without installing: `uv run litho-ui`. Remove:
`./install.sh --uninstall`.

## Quick start (command line)

```bash
uv sync
uv run litho-sphere photos/photo.jpg -o output/ball.stl   # closed ball, no holes
uv run litho-cap output/ball.stl      # cut top + threaded cap for the light
uv run litho-lid                      # screw lid, once: the same for every ball
```

Folders: `photos/` your photos (input), `output/` the balls and lid to print,
`output/test/` test/prototype parts (e.g. the FreeCAD cap prototype). Photos
and STLs are never committed.

Main options (`uv run litho-sphere --help` for all; every default value is in
[`src/litho_sphere/sphere/defaults.toml`](src/litho_sphere/sphere/defaults.toml)):

| Option | Default | Meaning |
|---|---|---|
| `--diameter` | 80 | outer ball diameter (mm) |
| `--base-thickness` | 1.6 | plain ball wall (mm); `--diameter` is measured on it |
| `--min-thickness` / `--max-thickness` | 0.6 / 2.7 | wall for white / black pixels (mm) |
| `--lat-min` / `--lat-max` | -45 / 45 | vertical extent of the photo (deg) |
| `--faces` | 2 | copies of the photo around the ball (front + back) |
| `--lon-span` | 180 | photo width per face (deg, max 360 / faces) |
| `--zoom` | 1 | zoom into the photo centre (1.5 = 150%), trims borders |
| `--pan-x` / `--pan-y` | 0 / 0 | move the photo inside its area where zoom/crop leave a margin (%, + = right / up) |
| `--edge-fade` | 0 | white vignette: the photo fades to white over this width inside its edges (mm, 0 = off) |
| `--edge-fade-tone` | 0 | grey the vignette fades to (%, 0 = pure white, 100 = black; ~48 = the plain wall, no groove) |
| `--fit` | crop | `crop` / `stretch` / `contain` (whole photo, white around) |
| `--relief-side` | outer | relief on the outside or inside |
| `--gamma`, `--contrast`, `--shadows`, `--invert` | | tone adjustments |
| `--decoration` | none | picture (e.g. `decorations/fiocco_di_neve.png`) in the room between the photos, sized to fit; `--deco-size`, `--deco-contrast`, `--deco-blend` (photos blend into it), … (HOW_TO_USE.md) |
| `--resolution` | 0.1 | mesh vertex spacing on the relief (mm) |
| `--smooth-resolution` | 4 × resolution | mesh edge length on smooth areas (mm) |

## Light cap

`uv run litho-cap output/ball.stl` cuts the top of a ball and adds an integral
threaded cap with a housing for a small battery LED light:
`output/ball_cap.stl` (`--flip` = print orientation). The screw lid does not
depend on the ball: `uv run litho-lid` makes it once, `output/lids/lid.stl`, plate
on the bed. If you change cut, thread or cap height for litho-cap, litho-cap
prints the matching litho-lid command. Defaults in
[`src/litho_sphere/caps/screw_lid/defaults.toml`](src/litho_sphere/caps/screw_lid/defaults.toml),
options with `--help` on each command. This is the cap model `screw-lid`
(the default); `--model KEY` picks another one, with its own options
(models: `src/litho_sphere/caps/models.py`): `--model cr123a` = a CR123A
battery + 5 mm LED in a tube hanging inside, the lid presses the contact
(tight = on), lid `output/lids/lid_cr123a.stl` (solid, with a hook on top;
`--lid-pattern batte` adds the relief of Batte's decorated lid).
`litho-housing [--model KEY]` makes the light housing alone (no ball), to
test-print the light and the lid.

## Printing tips

White PLA, 100% infill (or enough walls to fill the max thickness), 0.4 mm
nozzle, light from inside with an LED (not incandescent).

With the light cap the ball prints upside down (cap on the bed): the outside
of the upper half then faces down (an overhang, 60° at the cut) and comes out
slightly rough, while the inside is smooth. Slicer: walls inner then outer,
slow down + full fan on overhangs, slower outer wall (40-50 mm/s). A full ball
with the cap has not been test-printed yet (only the top part + lid).

## Development

```bash
uv run pytest -q
```

See `CLAUDE.md` for architecture and conventions, and `docs/light-fitting.md`
for the background study on the light holder.
