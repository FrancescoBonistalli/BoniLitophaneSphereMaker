# CLAUDE.md

Guidance for Claude Code when working in this repository.

## What this project is

A home-made lithophane sphere maker: it turns a photo into a hollow 3D-printable
Christmas ball whose wall thickness varies with image brightness (dark = thick,
light = thin), so the photo appears when the ball is lit from inside.
Target result: similar to https://lithophanemaker.com/Lithophane%20Sphere.html.
Output format: binary **STL**.

## Stack and commands

Python ≥ 3.11, managed with **uv**. Dependencies: numpy, Pillow, trimesh. Tests: pytest.

```bash
uv sync                                   # install / update the venv
uv run pytest -q                          # run tests
uv run litho-sphere photo.jpg -o output/ball.stl --top-opening 25
uv run litho-sphere --help                # all parameters
```

## Layout

```
src/litho_sphere/
  defaults.toml  ALL default values (single source; commented, site equivalents)
  config.py    SphereConfig: parameters + docstrings + validation; defaults read from defaults.toml
  image.py     load photo -> grayscale [0,1], crop to target aspect, gamma/contrast/invert
  mapping.py   RingLayout (fine relief / coarse smooth) + ThicknessField (image -> mm at theta,phi)
  mesh.py      ring stitching -> watertight trimesh (outer + inner surface, apex or opening wall)
  export.py    mesh validation (MeshReport) and STL export
  pipeline.py  build_sphere(image, cfg): glue of the above
  cli.py       argparse CLI (entry point `litho-sphere`)
tests/         pytest; mesh validity across configs, orientation, thickness range
docs/          design notes (light-fitting.md: open study on the LED/holder)
util/          input photos go here (git-ignored)
output/        generated STLs (git-ignored)
```

## Conventions and geometry

- Units: **mm** for lengths, **degrees** in config/CLI (radians internally).
- Sphere coordinates: z up; `theta` = polar angle (0 = top pole, π = bottom),
  `phi` = azimuth in [0, 2π), no duplicated seam column (indices wrap).
- Image placement is equirectangular: longitude → column, latitude → row.
- **Faces**: the ball is split into `faces` sectors of `360/faces` deg
  (default 2 → front + back, 180 deg each); the photo is repeated, centred,
  on every face (first one at `lon_center`). `lon_span` is the photo width
  per face (≤ sector). No-crop formula:
  `lon_span = (lat_max - lat_min) * width / height` (table in HOW_TO_USE.md).
- `fit`: crop | stretch | contain. `contain` is resolved in
  `image.contain_config()` once the photo size is known: it returns an
  effective config (smaller lon_span or lat band) — use
  `build_sphere_with_config()` / `prepare_image()` to get it.
- Seen from outside, image left→right = increasing phi on every face
  (do not mirror; covered by `test_image_not_mirrored_from_outside`).
- Thickness: the plain ball has `base_thickness` (default 1.6) and its outer
  surface is exactly `diameter`. In the photo: white → `min_thickness`
  (carved below the base), black → `max_thickness` (stands out above it).
- `relief_side="outer"`: inside is a smooth sphere of radius `R - base`.
  `"inner"`: outside is a smooth sphere of radius `R`, relief carved inside.
- Surfaces are stacks of rings (constant theta). Ring vertex counts are
  `base_count >> s` (base_count multiple of 64), so neighbouring rings always
  have a power-of-two ratio and `stitch()` joins them gap-free. Counts shrink
  near the poles (no slivers) and where there is no relief.
- The relief surface uses `resolution` inside the image band and
  `smooth_resolution` (default 4 x resolution) elsewhere; the smooth surface
  is coarse everywhere.
- Every vertex is created once; faces index directly (`process=False`, no
  merge). Closed pole = one apex vertex + fan; opening = `stitch()` between
  the outer and inner rim rings.
- Anti-aliasing (`ThicknessField.__init__`): photo shrunk to ~3 px per vertex,
  then a Lanczos-3 low-pass sized to the vertex spacing, then bilinear
  sampling at the vertices. Don't shrink to 1 px/vertex (double blur) and
  don't skip the low-pass (moire) — `test_detail_kept_and_no_moire`.
  When the photo fills its face, x sampling/filtering wraps so seams blend.

## Rules

- Every generated mesh **must be watertight, winding-consistent, positive volume**.
  Any change to `mesh.py` or `mapping.py` must keep `uv run pytest` green; add a
  test case for new geometry (e.g. new opening/neck types).
- Keep heavy work vectorised in NumPy — no per-vertex Python loops (loops
  over rings are fine). Default 80 mm ball (0.1 mm) ≈ 3.6M triangles, ~180 MB, ~4 s, ~1.2 GB RAM.
  Mesh check uses `export.closed_and_consistent` + `signed_volume` (trimesh's
  is_watertight / volume are 5-20x slower at this size).
- New parameters: default value in `defaults.toml` (with a comment), field in
  `SphereConfig` as `= _D["name"]` (with docstring + validation), option in
  `cli.py`. Import fails if the toml and the dataclass get out of sync.
- Don't commit photos or STLs.

## Open topics / roadmap

- **Light fitting (to be studied)**: the top/bottom opening, neck, collar or
  thread depend on which LED lights are available on the market.
  Currently only plain circular holes. See `docs/light-fitting.md`.
- Hanger loop / cap for the Christmas-ball hook.
- Optional cos(latitude) compensation for the equirectangular stretch near poles.
- Smooth blend between image area and base thickness.
- Optional non-linear brightness -> thickness curve (light transmission is
  roughly exponential in thickness, not linear).
- Preview (render or small web UI, e.g. Gradio) — later.
