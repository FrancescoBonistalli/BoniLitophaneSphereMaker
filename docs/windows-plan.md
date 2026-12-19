# Windows version — plan

Status: **planned, not started** (agreed with the user 2026-12-04: wait before
changing code). Linux keeps working as it is (`install.sh`, editable install).

## What the user gets

A `LithoSphere-Setup.exe` to download and double click:

- Unsigned, so Windows SmartScreen warns ("Windows protected your PC" ->
  "More info" -> "Run anyway"). A code-signing certificate (~100-300 EUR/year)
  removes the warning; not worth it for family/friends use.
- Per-user install, no admin rights: `%LOCALAPPDATA%\Programs\Litho Sphere`,
  "Litho Sphere" in the Start menu, optional desktop icon.
- Listed in Settings -> "Installed apps", uninstall from there.
- Update = download the new Setup and run it over the old one (no git pull).

## How it is built

- **PyInstaller**, `onedir` mode (faster start, fewer antivirus false
  positives than `onefile`): Python + numpy + trimesh + manifold3d + Pillow +
  Tkinter + our package in one folder with `litho-ui.exe` (~100 MB). Nothing
  else to install.
- **Inno Setup** script turns that folder into the Setup.exe (Start menu
  shortcut, uninstaller, per-user install).
- PyInstaller can't cross-compile from Linux: build on Windows. Preferred: a
  **GitHub Actions** workflow on `windows-latest` that builds the Setup on
  every release/tag and attaches it to the GitHub release. Needs the repo on
  GitHub (open question: is it published?). Alternative: a Windows PC/VM.

## Code changes needed (Linux behaviour unchanged)

1. **Generate (most important).** `ui.build_jobs` runs
   `sys.executable -c "from ... import main"`; in a frozen exe
   `sys.executable` is `litho-ui.exe` and `-c` doesn't exist. Make the exe
   dispatch hidden subcommands, e.g. `litho-ui.exe --run sphere|cap|lid ARGS`
   -> `sphere.cli.main` / `caps.cli.main` / `caps.cli.lid_main`, and have `_py()` use
   that when `sys.frozen`. Keep subprocesses (cancel = terminate, memory
   freed after each step, ~2.6 GB peak for the cap).
2. **Folders.** The install folder is not writable: work folder =
   `Documents\Litho Sphere\` with `photos\`, `output\`, `presets\` (created on
   first start). Log in `%LOCALAPPDATA%\litho-sphere\ui.log` (now
   `_log_file()` uses `~/.local/state`).
3. **"Apri output"** uses `xdg-open` (Linux only): `os.startfile` on Windows.
4. **DPI awareness** before creating the Tk window, else blurry on HiDPI:
   `ctypes.windll.shcore.SetProcessDpiAwareness(1)` (try/except on older
   Windows); check preview size / fonts after it.
5. **Data files**: bundle `sphere/defaults.toml` and every `caps/<model>/defaults.toml`
   (`--collect-data litho_sphere`), they are read from the package folder.
6. **Icon**: `.ico` from `preview.icon()` (multi-size) for the exe and the
   shortcut.
7. `desktop.py` (freedesktop menu entry) is not used on Windows: the
   installer makes the shortcuts.

## Test (needs a real Windows PC, can't be done from Linux)

Install -> open from the Start menu -> preview, presets, Avanzate ->
Generate ball + cap + lid -> "Apri output" -> uninstall (program gone, user
files in Documents kept).

## Alternative for technical users

A PowerShell script like `install.sh`: installs uv, `uv tool install
--editable` from a git clone, creates a Start menu shortcut (`.lnk`).
No build infrastructure, updates with `git pull`, but needs git and a
terminal: not for an ordinary user. Needs changes 3-4 above too.

## Not included

The FreeCAD prototype script (`cad/`) stays Linux-only (flatpak); the GUI
doesn't need it.
