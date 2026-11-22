# How to use

1. **Install** (once): `uv sync`
2. **Put your photo** in `util/` (jpg/png; any size; transparent = white).
3. **Generate**:
   ```bash
   uv run litho-sphere util/photo.jpg --top-opening 25
   ```
   → STL saved in `output/photo.stl` (or choose with `-o path.stl`).
4. **Slice & print**: white PLA, 100% infill, LED light only.

## Most useful options

| Option | Default | Effect |
|---|---|---|
| `--diameter` | 80 | ball size (mm) |
| `--min-thickness` `--max-thickness` | 0.8 / 3.0 | wall for white / black (mm) |
| `--faces` | 2 | copies of the photo (2 = front + back, 180° each) |
| `--lat-min` `--lat-max` | -45 / 45 | photo height on the ball (deg) |
| `--lon-span` | 180 | photo width **per face** (deg, max 360 / faces) |
| `--lon-center` | 0 | rotate the photos around the ball (deg) |
| `--top-opening` `--bottom-opening` | 0 | hole for the light (mm) |
| `--fit` | crop | `crop` / `stretch` / `contain` (see below) |
| `--contrast` `--gamma` `--invert` | 1 / 1 / off | tone tweaks |
| `--resolution` | 0.3 | detail (mm); lower = finer, bigger file |

All options: `uv run litho-sphere --help`

## Two faces

The ball has 2 faces of 180° (front and back); the same photo is printed,
centred, on each. `--faces 1` = single photo, `--faces 3` = three copies, etc.

## Whole photo, no crop, white around it

Easiest: **`--fit contain`** → the photo is made as large as fits in
`lon-span × (lat-max - lat-min)` without cropping or distortion:

```bash
uv run litho-sphere util/photo.jpg --fit contain --top-opening 25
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

- Low-contrast photo → `--contrast 1.3`. Too dark → `--gamma 0.8`.
