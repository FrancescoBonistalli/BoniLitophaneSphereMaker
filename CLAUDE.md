# CLAUDE.md

Guidance for Claude Code when working in this repository.

## What this project is

A home-made lithophane sphere maker: it turns a photo into a hollow 3D-printable
Christmas ball whose wall thickness varies with image brightness (dark = thick,
light = thin), so the photo appears when the ball is lit from inside.
Target result: similar to https://lithophanemaker.com/Lithophane%20Sphere.html.
Output format: binary **STL**.

## Source layout (`src/litho_sphere/`)

- `sphere/`: the ball — `config.py` + `defaults.toml` (SphereConfig; also the
  toml helpers `load_defaults`/`toml_comments` the caps use), `image.py`,
  `mapping.py`, `mesh.py`, `pipeline.py`, `cli.py` (litho-sphere).
- `caps/`: `models.py` (CAP_MODELS, CapModel, GUI labels, previews),
  `cli.py` (litho-cap, litho-lid) and one subpackage per cap model, named
  after its key, with its geometry module and its own `defaults.toml`:
  `screw_lid/light_cap.py` (also the helpers other models share),
  `cr123a/battery_cap.py`. Loaders use `files(__package__) / "defaults.toml"`.
- Top level: shared `export.py` (STL I/O, mesh checks) and the app —
  `ui.py`, `preview.py`, `desktop.py`, `decorations.py`; `__init__` re-exports
  SphereConfig and build_sphere.
- Files were moved with `git mv` (Dec 2026): `git log --follow <file>` shows
  the history from before.

## Conventions and geometry

- Units: **mm** for lengths, **degrees** in config/CLI (radians internally).
- Sphere coordinates: z up; `theta` = polar angle (0 = top pole, π = bottom),
  `phi` = azimuth in [0, 2π), no duplicated seam column (indices wrap).
- In the STL, phi = 0 (lon_center's face, the GUI's start view) points to -y
  (`mesh.FRONT_AZIMUTH`): the front view of slicers/viewers. `flip_for_printing`
  turns 180 deg about y, so the flipped ball keeps it in front —
  `test_photo_faces_the_front_in_the_stl`.
- Image placement is equirectangular: longitude → column, latitude → row.
- **Faces**: the ball is split into `faces` sectors of `360/faces` deg
  (default 2 → front + back, 180 deg each); the photo is repeated, centred,
  on every face (first one at `lon_center`). `lon_span` is the photo width
  per face (≤ sector). No-crop formula:
  `lon_span = (lat_max - lat_min) * width / height` (table in HOW_TO_USE.md).
- **Several photos** (`litho-sphere a.jpg b.jpg …`, GUI tab "Più foto"):
  one equal sector per photo, photo i centred at `lon_center + i*360/n`;
  `config.photo_configs()` gives one SphereConfig per photo (faces = n, own
  values of `PHOTO_KEYS` = placement + crop + tone; the rest shared; CLI
  `--photo-param N KEY=VALUE`). `mapping.MultiField` picks field i in sector i
  (fields built with `wrap=False`: no blending into the photo's own opposite
  edge); its `cfg` = shared config with the lat band of all photos (mesh
  layout, cap checks). `mapping.prepare_field()` builds either kind; fields
  have `sample()` -> (thickness, on-photo mask). Tests: `test_several_photos_*`,
  `test_cli_several_photos`, `test_preview_several_photos`, `test_multi_photo_tab`.
- **Decoration between the photos** (`--decoration FILE`, GUI panel
  "Decorazione", SphereConfig `deco_*`): `mapping.DecoratedField` wraps the
  photo field (one photo or MultiField) and fills each room between
  neighbouring photos (`photo_gaps`: one per pair, repeated on every face
  with one photo; >= `MIN_GAP` wide) with `image.decoration_canvas`: the
  picture's border colour fills the room (photo band, union of the two with
  several photos), its drawing (pixels off that colour) centred and scaled to
  `deco_size` % of the largest circle that fits between the meridian sides
  (`deco_fit_radius`), columns scaled by cos(lat) so it is round on the
  ball; own tone (`cfg.deco_tone()`; defaults contrast 0.4 + invert = the
  user's snowflake settings). Built after `prepare_image`, so it follows
  fit=contain. On-photo mask = photo or decoration. `deco_blend` (GUI
  "Raccordo con le foto", last of DECO_SPECS, greys out the deco fade
  fields + "☆", `_show_deco_blend`): `mapping.blend_room` replaces the
  room's background with a screened membrane (`_membrane`: Jacobi, coarse
  to fine, on a BLEND_PX_PER_DEG grid; Dirichlet = the photos' edge
  brightness sampled just outside the sides (`_photo_edges`, plain wall
  where no photo), free top/bottom, pulled to the decoration's background
  with reach BLEND_REACH x width), drawing composited on top by its
  distance from the background; <= ~0.15 s per ball (grid capped at
  BLEND_MAX_CELLS), so no busy indicator.
  deco_edge_fade ignored; the photos are copied (`_open_sides`) with
  `ThicknessField.fade_sides` off on the sides facing a room. Tests:
  `tests/test_decorations.py` (`test_decoration_blend`), `test_decoration_panel`.
- `fit`: crop | stretch | contain. `contain` is resolved in
  `image.contain_config()` once the photo size is known: it returns an
  effective config (smaller lon_span or lat band) — use
  `build_sphere_with_config()` / `prepare_image()` to get it.
- `zoom` + `fit=crop` + `pan_x`/`pan_y` are one crop: `image.crop_window()`
  (pan = % of the margin left over, + = photo moves right / up on the ball;
  `pan_room()` = that margin, shown next to the GUI arrow buttons).
- `edge_fade` (mm, 0 = off; PHOTO_KEYS): white vignette —
  `ThicknessField._fade` = smoothstep of the distance on the ball to the
  nearest of the 4 edges (sides skipped when `wrap`), the photo's thickness
  blended towards the thickness of grey `edge_fade_tone` % (0 = white =
  `min_thickness`, PHOTO_KEYS) before the top-edge ramp; decoration rooms
  get `deco_edge_fade` / `deco_edge_fade_tone` instead (shared, "Decorazione"
  panel). GUI "Sfumatura bordi" + "Scurezza sfumatura" (`FADE_KEYS`): "☆"
  (`_fade_stars`, before the slider when there is one,
  `set_start_fade(key)`, ui.json key = field name, `load_start_fade(key)`)
  = value at startup, used as the field's default (main + slot editor,
  "Valori predefiniti", "↺" "valore di apertura", missing preset key). Tests:
  `test_edge_fade_white_vignette`, `test_edge_fade_start_value`.
- Tone (`image.adjust_tone`): contrast, gamma, invert, then `shadows`
  (`adjust_shadows`: -100..100, > 0 lightens / < 0 darkens only tones darker
  than |shadows| %; last, so > 0 limits how dark the ball gets). Per pixel on purpose: the shrunk preview matches
  the STL. Test: `test_shadows_change_only_the_dark`.
- Seen from outside, image left→right = increasing phi on every face
  (do not mirror; covered by `test_image_not_mirrored_from_outside`).
- Thickness: the plain ball has `base_thickness` (default 1.6) and its outer
  surface is exactly `diameter`. In the photo: white → `min_thickness`
  (carved below the base), black → `max_thickness` (stands out above it).
- `relief_side="outer"`: inside is a smooth sphere of radius `R - base`.
  `"inner"`: outside is a smooth sphere of radius `R`, relief carved inside.
- Top edge ramp (outer relief): printed upside down, relief standing out
  right at the photo's top edge would be a radial step pointing down into the
  air (strands). `ThicknessField` caps it at `base + k * distance from the
  edge`, k = `mapping.top_edge_slope` = cot(lat_max + top_edge_angle), so the
  surface rises at >= `top_edge_angle` above horizontal in print (default 30
  = the plain wall's slope at the cap cut). Carved areas, inner relief, a top
  edge in the lower half: no ramp. Test: `test_top_edge_ramp_*`.
- Surfaces are stacks of rings (constant theta). Ring vertex counts are
  `base_count >> s` (base_count multiple of 64), so neighbouring rings always
  have a power-of-two ratio and `stitch()` joins them gap-free. Counts shrink
  near the poles (no slivers) and where there is no relief.
- The relief surface uses `resolution` inside the image band and
  `smooth_resolution` (default 4 x resolution) elsewhere; the smooth surface
  is coarse everywhere.
- Every vertex is created once; faces index directly (`process=False`, no
  merge). Both poles are always closed: one apex vertex + fan per surface
  (`--top-opening`/`--bottom-opening` were removed; `litho-cap` cuts the top).
- Anti-aliasing (`ThicknessField.__init__`): photo shrunk to ~3 px per vertex,
  then a Lanczos-3 low-pass sized to the vertex spacing, then bilinear
  sampling at the vertices. Don't shrink to 1 px/vertex (double blur) and
  don't skip the low-pass (moire) — `test_detail_kept_and_no_moire`.
  When the photo fills its face, x sampling/filtering wraps so seams blend.

## Rules

- Every generated mesh **must be watertight, winding-consistent, positive volume**.
  Any change to `sphere/mesh.py` or `sphere/mapping.py` must keep `uv run pytest` green; add a
  test case for new geometry (e.g. new pole or cap geometry; the caps have their own tests).
- Keep heavy work vectorised in NumPy — no per-vertex Python loops (loops
  over rings are fine). Default 80 mm ball (0.1 mm) ≈ 3.6M triangles, ~180 MB, ~4 s, ~1.2 GB RAM.
  Mesh check uses `export.closed_and_consistent` + `signed_volume` (trimesh's
  is_watertight / volume are 5-20x slower at this size).
- New parameters: default value in `sphere/defaults.toml` (with a comment), field in
  `SphereConfig` as `= _D["name"]` (with docstring + validation), option in
  `sphere/cli.py`. Import fails if the toml and the dataclass get out of sync.
- Don't commit photos, STLs or presets.
- Commits: only when the user asks; one commit per request. Title = short
  English imperative, like the existing log ("Add option to generate only the
  lid"), no body needed, **no Co-Authored-By / Claude attribution line**.
- Folders: `photos/` = input photos, `output/` = production (balls, caps;
  lids in `output/lids/`, `LID_DIR`, made when needed), `output/test/` =
  test/prototype outputs, `presets/` = GUI named settings (small TOML). Their content is gitignored; each holds a tracked
  `.gitkeep` so a clone has the empty folders. Tests write to pytest's
  `tmp_path`, never to `output/`.
- `decorations/` = standard pictures (snowflake, …) drawn in code by
  `decorations.py` (`DECORATIONS` name -> function; regenerate with
  `uv run python -m litho_sphere.decorations`): tracked, unlike photos. Square,
  printable line widths (>= ~1.4 mm on an 80 mm ball, 90 deg wide). The GUI
  lists them after the photos as `decorations/<name>` (`resolve_photo` /
  `photo_name`). Tests: `tests/test_decorations.py`.

## Open topics / roadmap

- **Light fitting**: done as the `litho-cap` post-processing command (see
  "Light cap models" and "Light cap" below); a full ball with the cap has not been test-printed yet.
  Possible follow-ups: a `--light-cap` option in litho-sphere (skips the STL
  round trip, ~10 s of the ~20 s), lead-in chamfer on the thread. Background:
  `docs/light-fitting.md`. The lid hole + light cord are the hanger for now.
- Optional cos(latitude) compensation for the equirectangular stretch near poles.
- Optional non-linear brightness -> thickness curve (light transmission is
  roughly exponential in thickness, not linear).
- **GUI**: done for Linux (see "GUI" below). Possible follow-ups: a 3D
  preview, restoring the last session's parameters at startup, a one-line remote install (curl
  from GitHub, `docs/local-ui-plan.md`).
- **Windows version** (TODO, plan agreed, don't start without a request):
  `docs/windows-plan.md` — PyInstaller (onedir) + Inno Setup per-user
  installer, built by GitHub Actions on Windows; code changes needed first
  (Generate via exe subcommands when frozen, Documents work folder, os.startfile,
  DPI awareness, bundled toml); test on a real Windows PC.

## GUI (`litho-ui`, `ui.py`, `preview.py`, `desktop.py`)

Tkinter desktop window (labels in Italian). Left: live preview from
`preview.PreviewRenderer` (pure NumPy + Pillow; `render()` = one-shot): orthographic view of the ball
lit from inside, colour from the wall thickness via the real
`ThicknessField` (so faces/crop/zoom/orientation match the STL), ball removed
above the cut and the lid drawn there; the band covered by the cap's inner
base is dark, orange where the photo is; same warnings as litho-cap
(`preview.analyse`). Speed (640 px, Tk included): the renderer caches a
lat/lon texture of the field per parameter set (`_Scene`, ~60 ms) and
per-pixel lat/azimuth/shading per elevation (`_View`, ~25 ms); turning the
view is only a longitude shift + lookups (~14 ms, ~70 fps). The texture (+ an
on-photo mask for the outline) covers one period: one face, or 360 deg with
several photos (~150 ms for 3). Keep it that way
(no trigonometry / field sampling per rotation frame);
`test_preview_cache_matches_fresh_render` checks the cache. View sliders
throttle redraws (`schedule_preview(throttle=True)`), parameters debounce. View sliders (turn -180..180, tilt -60..60; from below the lid is drawn
before the ball, `_View.backdrop`): value shown, snap to the start view
(`VIEW_LON`/`VIEW_ELEV`, within `VIEW_SNAP`), double click or "Vista iniziale"
resets. Right: photo from `photos/` (none chosen at startup, like "Più foto": plain
ball, `refresh_photos` never picks one), parameters (tabs "Tono e mesh" and
"Tappo luce" hidden unless the "Avanzate" checkbox, `adv_pages`; hidden values
still apply, "⚙ avanzate modificate" shows when they differ from the defaults;
the cap on/off + "capovolta" + "Solo tappo" checkboxes are always visible,
`_cap_options`; "Solo tappo" (`lid_only`, not saved in presets) greys out the
other two and Generate runs only `lid_job` (`generate_lid`, no photo needed)
— `test_lid_only`; "Solo alloggio luce" (`housing_only`, block
`housing_block` shown only with "Avanzate", cleared when it is turned off;
the four checkbox blocks wrap to the panel width, `reflow_cap_options`)
greys out the other three ("Solo tappo" greys it out too) and Generate runs
only `housing_job` (`generate_housing`: litho-housing for the ball's
diameter + base_thickness) — `test_housing_only`, `test_housing_job`;
"Più foto" tab `_multi_page`: `slots` = [{path, raw field contents, sector}],
one editor (`slot_params`) loaded with the selected slot, `_resector` gives
full-width photos the new sector when photos are added/removed, the main
tab's PHOTO_KEYS/faces widgets and the whole photo row at the top are
disabled while it is on, with `multi_banner` under the row; the list starts
empty and the top photo is never used (preview: plain ball with 0 photos, the
photo alone with 1, + warning; presets: see below);
explanations: a small "ⓘ" per parameter/option (`_info`) opens a floating
popup (`show_info`; click/wheel/Esc/move closes it) — no hover text area, so
the window never changes height; the wheel never changes values: Tk's
wheel bindings of TSpinbox/TCombobox/TNotebook/… are removed in `_build`
(`WHEEL_EVENTS`), so it scrolls the page (`ScrollFrame`, bind_all) —
`test_wheel_does_not_change_values`; `Spec.hint` is the text; `Spec` lists in
ui.py; cap ones from the model's `defaults.toml` sections), Generate = `build_jobs`:
the CLI commands (litho-sphere, litho-cap, litho-lid) in subprocesses, only
non-default options, output streamed to the log; the plain ball is deleted
unless "Tieni anche la palla senza tappo". Named settings ("Impostazioni"):
`save_preset`/`load_preset` -> `<workdir>/presets/<name>.toml`, sections
[sphere]/[cap] (all fields, so defaults changing later don't alter a preset)
+ [options] (`PRESET_OPTIONS` checkboxes); on load missing keys = default,
unknown keys ignored and listed in the status. "Più foto" presets add
[photo.1], [photo.2], … (PHOTO_KEYS + `file` = name when saved); the preset
list shows only them with the switch on, only the others with it off
(`list_presets(multi=)`); unsaved changes: `_set_active_preset` snapshots
`_state()` (every saved value, model, options, "Più foto" paths + raw
settings) as `saved_state`; `dirty_items()` = what differs, shown as the
preset name in orange (`Dirty.TCombobox`) + "● modificate" (hover: the
list), updated on idle (`_queue_dirty`, from `schedule_preview` and the
option vars' traces) — `test_preset_dirty_mark`; loaded ones go to the slots by position, also to
slots added later (`multi_preset`, `add_slot`), sector = 360/N saved so
`_resector` adapts full-width photos; "Mostra lista file originale"
(`toggle_original`) shows the saved file list read-only in the list box, each
next to the slot in that place; "Applica lista originale" (`apply_original`,
`original_files`) replaces the slots with those files only if all are found
(`resolve_photo`), else a popup lists the missing ones. "↺" per field
(`_section` column 2, `_reset_button`, `reset_field`): only that field back
to its reference `p.ref(p)` -> (value, source) | None, shown (orange) only
when the value differs (`_refresh_resets` when the reference changes):
`_main_ref` = the `active_preset` (loaded/saved, cleared on delete or when
the preset list no longer shows it; missing key = default) else default;
`_cap_ref` = the preset's only if saved with that model; `_slot_ref` = the
selected photo's `saved` (its [photo.N], follows the photo when moved), else
default, lon_span adapted like `_resector`; "Modello" has one too
(`reset_cap_model`). "Valori predefiniti" still resets the main tabs to the
defaults. Test: `test_field_reset_arrows`.
Symbol-only buttons get a hover name with `_tooltip` (floating, same popup).
"Tappo luce" tab (`_cap_page`): "Modello" list of the cap models (combobox of
titles, `cap_model()` / `set_cap_model(key)`), then the selected model's
parameters: one frame + Param store per model (`cap_frames`, `cap_stores`),
its toml sections folded at start (`_section(foldable=True)`: click the title,
"↺" after a folded title = a field differs; `cap_folds[model, title]` —
`test_cap_sections_fold`),
`cap_params` = the selected one's (`_show_cap_model`), the others keep their
values; presets: [cap] `model = KEY` + that model's parameters (no model =
default, an unknown one = ignored, listed); a model other than the startup
one counts as "⚙ avanzate modificate" — `test_cap_model_choice` (with the
`ring_model` fixture of `tests/conftest.py`: a fake lidless second model).
Startup model: "☆"/"★" next to the list (`set_start_model`, `start_model`,
ui.json `cap_model`, `load_start_model`: unknown = default); it replaces the
default as the reference of "Modello"'s ↺ (no preset loaded) and of
"⚙ avanzate modificate" — `test_start_cap_model`.
"Decorazione" panel (`_deco_options`, above "Tappo luce"): checkbox `use_deco`
(in PRESET_OPTIONS; a preset without it = off) + picture `deco_var`
(decorations first; preset [options] `decoration`), `decoration_path()`;
the `DECO_SPECS` fields (in `self.params`, `_section(cols=2)`) are shown only
while it is on; Generate adds `--decoration` and the deco_* options
(`build_jobs(decoration=)`, dropped without it); "Valori predefiniti" leaves
them. `_opts` writes `--no-x` for a default-true bool turned off.
"Decorazione", "Tappo luce" (`_cap_options`) and "Genera" are `_panel`s: "–" reduces one to
its title row, "□" expands it; they always stay stacked in that order
under the tabs (`_layout_panels`), so at the bottom; `collapsed` is
remembered in ui.json — `test_collapsible_panels`.
Startup: `run_gui` turns off X input methods (`tk useinputmethods 0`;
`LITHO_XIM=1` keeps them): with ibus Tk spent ~40 ms per widget window
(seconds to open the window).
Started from the menu, stdout/err
go to `~/.local/state/litho-sphere/ui.log`. "Interfaccia" zoom (`UI_SCALES` 75/100/125 %,
`set_ui_scale`): scales the Tk named fonts + the log font, wrap widths, and
the preview below 100 %. It and the "Avanzate" checkbox (off on the first
start) are remembered in `$XDG_CONFIG_HOME/litho-sphere/ui.json`
(`load_ui_setting`/`save_ui_setting`; tests point XDG_CONFIG_HOME to tmp_path). `root.app` exposes the App for
scripted checks (tests monkeypatch `Tk.mainloop`). New SphereConfig fields
need a `Spec`; new cap model parameters a `labels` entry of their CapModel.

Linux install: `./install.sh` (uv tool install --editable, system Python if it
has tkinter else uv-managed) + `litho-ui --install-desktop --workdir <repo>`
-> `~/.local/share/applications/litho-sphere.desktop` + icon (drawn by
`preview.icon`), `StartupWMClass=Litho-sphere` (Tk className). Uninstall:
`./install.sh --uninstall`. Tests: `tests/test_ui.py`.

## Light cap models (`caps/models.py`)

The cap + light housing (+ lid) is a choice of models: `CAP_MODELS` (key ->
`CapModel`), the first = default (`screw-lid`, the one below). A model has its
own parameter dataclass + defaults toml (sections = GUI groups, inline
comments = CLI help), Italian GUI `labels`/`section_titles`/`title`/`hint`,
`add_cap(ball, cfg)` (-> object with ball, warnings, interference_mm3,
summary), optional `make_lid(cfg)` -> `LidResult` (None = no lid; `lid_only` /
`lid_shared` / `lid_file`), optional `make_housing(cfg, radius, inner_radius)`
-> `HousingResult` (the cap body alone, `cap_body()` of the geometry module =
what add_cap adds, no ball wall, inner base out to mid-wall, flipped like the
ball; `litho-housing [--diameter --wall]`, `housing_file`; test
`test_housing_alone`), and `preview(cfg, radius, inner_radius)` ->
`CapPreview` (cut_z, base_z, top_extra, `draw` of the parts above the cut,
Italian warnings): preview.py only uses that; optional `picture(w, h, bg)`:
static image under the GUI model list (screw-lid: `section_picture` = the
y = 0 section of the manifold parts, default parameters, lid lifted `LIFT`,
labels; ~0.3 s, so the GUI draws it only when the tab is shown,
`_show_cap_picture`, cached per model and size — `test_cap_model_picture`);
optional `ranges` (GUI field from/to/step, default 0..60 by 0.1) and
`readouts` (param -> function(config or None) -> read-only text next to its
field, `_cap_readouts`, updated on every change — `test_cap_readout`),
`choices` (text parameter -> allowed values: GUI list, CLI choices; every str
field needs one, `_check`) and `pictures` (param -> function(config or None,
w, h, bg) -> image at the bottom of its section, `_cap_param_pictures`,
`cap_param_pics`: redrawn 150 ms after a change, only while shown, on `<Map>`
— `test_lid_pattern`)
(`model_of(cfg)` finds the model from the parameter object). Models measure the ball on its mesh, so any model
fits any ball. `litho-cap/litho-lid --model KEY` (options parsed in two
passes: the model's own), GUI list in the "Tappo luce" tab, presets
`[cap] model`. `_check` at import: labels, toml and dataclass in sync.
Adding a model: a `caps/<key>/` subpackage with its geometry module (like
`screw_lid/light_cap.py`) + `defaults.toml`, a CapModel entry
+ tests (watertight cap, CLI). Tests: `test_cap_models`,
`test_cli_other_model`, `test_jobs_and_preview_other_model`.
Models: `screw-lid` and `cr123a` (sections below).

## CR123A battery cap (`--model cr123a`, `caps/cr123a/battery_cap.py`)

Batte's light (a friend's design; his notes, code and STLs were given in
`tappo con luce Batte/`, gitignored: only local copies, not part of the package): CR123A battery + down in a
tube hanging inside the ball, 5 mm LED in a seat at the tube bottom
(`led_offset` 1.27 so its + leg is under the battery's +), - leg in a slot,
soldered in a pocket to a 0.05 strip up the battery's side, over its - top.
The lid's dome (16.8 x 1.5) presses the strip: tight = on. The light has
no cord: solid lid (`lid_head` 3) with his hook on top (`_hook`, his
"archetto tondo": rod 2.5, opening 6.3, 8.55 high, on a low round base;
`hook_fillet` (default 1, 0 = none) flares each leg's foot into the base with
a quarter-circle fillet: extra rings at the start of the swept tube, started
`FILLET_SINK` under the base (`hook_base_height` = its polygon profile), so
no extra boolean — `test_hook_fillet`; the side picture draws it too),
printed upright like his (`make_lid`: skirt rim on the bed, support only
inside under the ceiling + dome; 45 deg `BED_CHAMFER` on the rim). **Inside = his
measurements, placed from the disc top** (where the lid bears) exactly as he
places them from his neck top (`test_light_placed_like_batte`; tube and lid
centre (with the old cord tunnel) checked against his STLs: same volume to 0.01 mm3). **Outside =
screw-lid's** (cut 40, same thread, lid as wide as the cut): the user asked
for that instead of his 24.65 mm neck; but the disc height is a number of
turns, `thread_turns` 2..4 (default 3; `cap_height` = turns x pitch, a
property): the lid is loosened to switch off and must still hold the hanging
ball (it comes off after cap_height - 0.65 mm of lift, ~turns - 0.3 turns;
`test_thread_turns`); GUI readout = `lid_height` (outside, no hook).
`lid_pattern` (none | batte, `cr123a/decoration.py`): Batte's decorated-lid
relief (his tappo_decorato.py, 04/12 drawing: festoon, beads, fleurs-de-lis,
stars) on the straight outer wall, rim to fillet (`wall_height`), scaled as a
whole (heights too: his slopes stay printable) by wall_height / 10.4
(`Layout`; lilies/beads/scallops = closest count to his spacing, 12 lilies
at 40 mm); the outer solid is then rings of vertices (`_decorated`, lily
band computed for one lily and tiled, ~1 s) instead of the revolve; "none"
keeps the revolve (same lid as before). GUI: side view of the lid alone
(`_battery_lid_side` in models.py: per-pixel shading from `outline` + a
relief texture + the hook rod, depth buffer, ~0.1 s) — `test_decorated_lid`,
`test_lid_pattern`. Shares light_cap's helpers
(`measure_ball`, `join_wall`, `inner_base`, `_helical`, `_ridge`). The hook
rod is one swept tube (rings along the path), not a union of sphere hulls:
those overlap on the same sphere surfaces and left slivers whose vertices
merge in float32 (non-watertight lid). Lid file
`lid_cr123a.stl`. Tests: `tests/test_battery_cap.py`.

## Light cap (`litho-cap`, `caps/screw_lid/light_cap.py`)

Model `screw-lid` (default). `uv run litho-cap ball.stl [--flip]` -> `ball_cap.stl`; `uv run litho-lid`
-> `output/lids/lid.stl` (plate down). The lid doesn't depend on the ball (`_lid(cfg,
cut_z)` / `make_lid`; test checks it equals the one add_light_cap screws on),
so it is made once; `LID_ONLY` params are litho-lid options only, `LID_SHARED`
ones are on both and litho-cap prints the litho-lid command when they differ
from the defaults. Python
port of the FreeCAD prototype below (same geometry; checked against it: volume
difference ~0.7 %, same thread phase and hand), manifold3d booleans:
(ball + base + housing) trimmed at the cut, + threaded disc, - (pocket + LED
hole); lid = revolved profile (with fillet) - threaded bore. Threads are
twisted extrusions (`_helical`, positive twist = right hand); cap and lid
ridges are half a pitch apart. Parts overlap by construction (disc starts
0.5 mm under the cut, base/housing go 1 mm above it, then one trim) so no
coplanar booleans. Ball diameter/wall are measured at a photo-free pole (top,
else bottom; photo on both -> smooth side + default base, warning). Surfaces
are told apart by face normals (outer = pointing away from the centre). The
inner base is a solid of revolution bounded by a sphere halfway between the
max inner and min outer radius measured near the cut, so it joins the wall
even with relief there. Photo in the cap area = warning, not error. Input
must be closed (apex vertices on the axis above the cut; a _cap.stl or an old
STL with a top hole -> error).
Full 0.1 mm ball: ~20 s (half is loading the STL), ~2.6 GB RAM.

Parameters: `CapConfig` + `caps/screw_lid/defaults.toml` (kept in sync like SphereConfig;
the toml inline comment of each key is the CLI help, options are generated from
the dataclass fields); GUI labels and the preview drawing (`_draw_screw_lid`)
are in its `SCREW_LID` entry of caps/models.py. Tests: `tests/test_light_cap.py` (watertight, zero
interference, thread hand/phase, rejected inputs, CLI).

## Light cap prototype (`cad/`)

Target light: small battery LED (CR2032) with a pull-cord switch tab opposite
the LED, flat body 12 mm thick; measured sketch in `cad/lucina_quote.FCStd`
(spreadsheet "Note" + dimensioned sketches — the user's measurements, read them,
don't overwrite). `cad/lucina.FCStd` also holds user objects: don't overwrite.

Design (80 mm ball): planar cut at the top (outer cut diameter 40 mm); integral
cap = threaded disc flush with the cut edge, flat 2 mm inner base at the junction
height, housing hanging inside with the LED poking out of its bottom; separate
thin screw lid with a hole for the cord, which is also the hanger. Ball + cap
print as one piece, upside down (cap on the bed). Thread: pitch 2, depth 0.8,
45 deg flanks, radial clearance 0.3.

Test print 1 (0.08 mm layers, 0.4 nozzle): good overall. Applied after it: 1 mm
fillet on the lid's outer bed edge (elephant foot), neck hole radius -2 mm for a
tight grip. The reference light's neck is modelled as a cylinder of diameter
`Collo_w` (11): radial clearance to the lid hole 1.14 mm, no interference. Printed upside down, the outer surface between the cut and the equator
faces down (overhang = latitude: 60 deg at the cut) and comes out slightly rough,
the inner one is smooth — the STL is equally fine on both sides; it's orientation
+ slicer (wall order, overhang speed/cooling), not mesh.

`cad/genera_tappo_prototipo.py` is a FreeCAD script (needs FreeCAD's own Python —
`uv run`/plain python can't import `FreeCAD`, `Part`, ...). FreeCAD is a flatpak;
the repo must be under $HOME (flatpak can't see /tmp). Run from the repo root:

    flatpak run --command=FreeCADCmd org.freecad.FreeCAD cad/genera_tappo_prototipo.py | tr '\r\t' '\n\n' | grep RES

It rebuilds `cad/tappo_prototipo.FCStd` from scratch (parameters in the script's
`inputs` list → spreadsheet "Parametri", all geometry expression-driven), prints
`RES` checks (valid solids, volumes, zero interferences) and writes
`output/test/prova_calotta.stl` + `output/test/prova_coperchio.stl` (assembled
orientation — flip in the slicer). To view: `flatpak run org.freecad.FreeCAD
cad/tappo_prototipo.FCStd` (File → Revert after a headless rebuild).
