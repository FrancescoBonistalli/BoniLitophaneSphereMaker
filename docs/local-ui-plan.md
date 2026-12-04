# Local UI + easy Linux install — plan (option 2)

Status: **superseded for now** by the Tkinter desktop window (`litho-ui`,
done 2026-12, see CLAUDE.md "GUI"): no server, instant preview; Linux install
with `./install.sh` + applications-menu entry. This browser/Gradio plan stays
as an option for a future web version (e.g. a Hugging Face Space).

Goal: a non-expert Linux user installs with one pasted line. Then they click
"Litho Sphere" in the apps menu, drop a photo in the page that opens in their
browser, click **Generate** and download the STL. They never see a terminal,
Python or a "server".

## What the user experiences

1. They paste one line in a terminal, once:
   ```bash
   curl -LsSf https://raw.githubusercontent.com/FrancescoBonistalli/BoniLitophaneSphereMaker/main/install.sh | sh
   ```
2. They click **Litho Sphere** in the apps menu.
3. The browser opens on the page, where they:
   - drag the photo in
   - adjust a few controls, or keep the defaults
   - click **Generate**
   - see the preview and download the STL
4. They click **Quit**, or just close the tab: the server stops by itself after an idle timeout.

## Pipeline: steps in order

### 0. Prerequisites for publishing
- Add a `LICENSE` (MIT) and `license = "MIT"` and project URLs in `pyproject.toml`.
- Add an install section to the README.

### 1. Gradio UI: `src/litho_sphere/ui.py`
- **Optional extra** in `pyproject.toml`, so the plain command-line install stays light:
  ```toml
  [project.optional-dependencies]
  ui = ["gradio>=5"]
  ```
- **Entry point:** `litho-sphere-ui = "litho_sphere.ui:main"`.
- **Page layout:**
  - **Input:** a drag-and-drop image box.
  - **Controls:** diameter, faces, fit, zoom, min/max thickness, resolution (plus an optional light cap step = litho-cap), with defaults read from `defaults.toml` via `SphereConfig()`. Advanced controls go in a collapsed "Advanced" section.
  - **Generate button:** calls the existing pipeline (`prepare_image` → `build_mesh` → `check_mesh` → `export_stl`).
  - **Outputs:**
    - a status line: triangles, size, watertight OK, time
    - a **3D preview**
    - the **STL download**
- **Preview:** a separate quick low-resolution mesh (about 0.4 mm, a few MB), because a 180 MB STL is too heavy for the browser. Shown in `gr.Model3D`; try STL vs GLB and use whichever loads faster.
- **Errors:** a `ValueError` from `SphereConfig` shows as a readable message on the page, not as a crash.
- **One generation at a time:** queue with `default_concurrency_limit=1`, because one generation needs ~1.2 GB of RAM.
- **Temp files:** use Gradio's cache cleanup (`delete_cache`), so old STLs don't fill the disk.

### 2. Launcher behaviour (`main()` in `ui.py`)
- `launch(inbrowser=True)`: open the browser automatically.
- `server_name="127.0.0.1"`: local only, never `share=True`.
- **Free port:** let Gradio find one, or pick one with a socket bind to port 0.
- **Turn off analytics:** `GRADIO_ANALYTICS_ENABLED=False`, set before importing gradio.
- **Single instance:** write the URL and PID to `~/.local/state/litho-sphere/ui.json`. A second click finds the running server, if it's alive, and just reopens the browser on it.
- **Stopping:**
  - a **Quit** button on the page, which shuts down cleanly
  - an **idle timeout**: stop after ~30 min with no requests
- **Log file** at `~/.local/state/litho-sphere/ui.log`. Started from the menu, there is no terminal to see errors; the page shows where the log is.

### 3. Desktop entry, written by Python (so it's testable)
- `litho-sphere-ui --install-desktop` writes:
  - `~/.local/share/applications/litho-sphere.desktop`:
    ```ini
    [Desktop Entry]
    Type=Application
    Name=Litho Sphere
    Comment=Turn a photo into a lithophane Christmas ball (STL)
    Exec=<absolute path of litho-sphere-ui>
    Icon=<path of the installed icon>
    Terminal=false
    Categories=Graphics;3DGraphics;
    ```
  - the icon (a package resource, e.g. `litho_sphere/assets/icon.png`) copied to `~/.local/share/icons/hicolor/256x256/apps/litho-sphere.png`
- `litho-sphere-ui --uninstall-desktop` removes both.

### 4. `install.sh` (in the repo root, short and readable)
1. `set -eu`, so it stops on any error.
2. If `uv` is missing, install it with `curl -LsSf https://astral.sh/uv/install.sh | sh`. uv downloads its own Python, so it doesn't depend on the system Python.
3. Install the app:
   - **before PyPI:** `uv tool install "litho-sphere[ui] @ git+https://github.com/FrancescoBonistalli/BoniLitophaneSphereMaker"`
   - **after PyPI:** `uv tool install "litho-sphere[ui]"`
   - re-running the script upgrades the app: add `--upgrade` / `--reinstall`.
4. Run `litho-sphere-ui --install-desktop`.
5. Print "Done: open *Litho Sphere* from your apps menu".

Uninstall, documented in the README:
```bash
litho-sphere-ui --uninstall-desktop && uv tool uninstall litho-sphere
```

### 5. Tests
- Test the generate function from `ui.py` directly, at a coarse resolution, without starting the server. Check that it produces a watertight STL and a preview file.
- Skip it with `pytest.importorskip("gradio")` when the extra isn't installed.
- Test `--install-desktop` / `--uninstall-desktop` with `HOME` pointed to a temporary directory.

### 6. Manual check on a clean machine
Use a fresh VM or container (Fedora and Ubuntu):
1. Run `install.sh`.
2. Open the app from the menu, generate, download, Quit.
3. Click the icon twice: there should be only one server.
4. Uninstall: nothing should be left behind.

## Estimated effort

| Part | Time |
|---|---|
| Gradio UI + preview | ~half a day |
| Launcher (port, single instance, Quit, timeout, log) | 2–3 h |
| Desktop entry + `install.sh` + README | 1–2 h |
| Tests + clean-machine check | 1–2 h |

## Windows version (TODO)

Not started. The same Python code runs on Windows (numpy, trimesh, manifold3d,
Pillow and Tkinter all work there); only the packaging differs:
- `.exe` built with PyInstaller (or uv + a desktop shortcut);
- wrapped in an installer (e.g. Inno Setup): Start menu entry, listed in
  "Installed apps", with uninstall;
- Tkinter: enable DPI awareness, or the window is blurry on HiDPI screens;
- check on a real Windows PC: install, run, generate, uninstall.
Estimate: ~2 h plus the Windows test. The FreeCAD prototype script is
Linux-only (flatpak) and not needed by the GUI.

## Open questions

- Which controls are visible by default, and which go in "Advanced"?
- Also save a copy of the STL to `~/Documents/LithoSphere/`, or only the browser download?
- The icon: draw a simple one (a ball with a photo band)?
- Later: a Hugging Face Space with the same `ui.py`, for people who don't want to install anything.
