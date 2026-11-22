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
| `--lat-min` `--lat-max` | -45 / 45 | photo height on the ball (deg) |
| `--lon-span` | 360 | photo width (deg; 360 = full wrap) |
| `--lon-center` | 0 | rotate the photo around the ball (deg) |
| `--top-opening` `--bottom-opening` | 0 | hole for the light (mm) |
| `--contrast` `--gamma` `--invert` | 1 / 1 / off | tone tweaks |
| `--resolution` | 0.3 | detail (mm); lower = finer, bigger file |

All options: `uv run litho-sphere --help`

## Tips

- Photo aspect should match `lon-span : (lat-max - lat-min)` (default 4:1);
  otherwise it is centre-cropped (`--fit stretch` to keep it whole).
- Low-contrast photo → `--contrast 1.3`. Too dark → `--gamma 0.8`.
- For a single photo on the front, try `--lon-span 120 --lat-min -40 --lat-max 40`.
