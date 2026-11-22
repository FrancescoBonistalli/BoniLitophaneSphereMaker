# BoniLitophaneSphereMaker

A home-made lithophane sphere maker: turns a photo into a hollow Christmas ball
with the photo in low relief, exported as an STL ready for 3D printing.

See [HOW_TO_USE.md](HOW_TO_USE.md) for the short version.

## Quick start

```bash
uv sync
uv run litho-sphere util/photo.jpg -o output/ball.stl --top-opening 25
```

Main options (`uv run litho-sphere --help` for all; every default value is in
[`src/litho_sphere/defaults.toml`](src/litho_sphere/defaults.toml)):

| Option | Default | Meaning |
|---|---|---|
| `--diameter` | 80 | outer ball diameter (mm) |
| `--base-thickness` | 1.6 | plain ball wall (mm); `--diameter` is measured on it |
| `--min-thickness` / `--max-thickness` | 0.6 / 2.7 | wall for white / black pixels (mm) |
| `--lat-min` / `--lat-max` | -45 / 45 | vertical extent of the photo (deg) |
| `--faces` | 2 | copies of the photo around the ball (front + back) |
| `--lon-span` | 180 | photo width per face (deg, max 360 / faces) |
| `--zoom` | 1 | zoom into the photo centre (1.5 = 150%), trims borders |
| `--fit` | crop | `crop` / `stretch` / `contain` (whole photo, white around) |
| `--relief-side` | outer | relief on the outside or inside |
| `--gamma`, `--contrast`, `--invert` | | tone adjustments |
| `--top-opening`, `--bottom-opening` | 0 | hole diameters for the light (mm) |
| `--resolution` | 0.1 | mesh vertex spacing on the relief (mm) |
| `--smooth-resolution` | 4 × resolution | mesh edge length on smooth areas (mm) |

## Printing tips

White PLA, 100% infill (or enough walls to fill the max thickness), 0.4 mm
nozzle, light from inside with an LED (not incandescent).

## Development

```bash
uv run pytest -q
```

See `CLAUDE.md` for architecture and conventions, and `docs/light-fitting.md`
for the open study on the light holder.
