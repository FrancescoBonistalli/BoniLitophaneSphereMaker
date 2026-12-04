"""Applications-menu entry for the GUI on Linux (freedesktop: GNOME, KDE, ...).

`install` writes ~/.local/share/applications/litho-sphere.desktop and the
icon (drawn by preview.icon) for the current user; `uninstall` removes them.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

APP_ID = "litho-sphere"
WM_CLASS = "Litho-sphere"  # Tk capitalises the className given in ui.py


def _data_home(home: Path | None) -> Path:
    if home is not None:
        return home / ".local" / "share"
    return Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))


def paths(home: Path | None = None) -> tuple[Path, Path]:
    """(desktop file, icon file)."""
    data = _data_home(home)
    return (data / "applications" / f"{APP_ID}.desktop",
            data / "icons" / "hicolor" / "256x256" / "apps" / f"{APP_ID}.png")


def _exec_arg(arg: str) -> str:
    """Quote one Exec argument (Desktop Entry spec: quoting, then string escaping)."""
    quoted = '"' + re.sub(r'([\\"`$])', r"\\\1", arg) + '"'
    return quoted.replace("\\", "\\\\")


def desktop_entry(exe: Path, workdir: Path, icon: Path) -> str:
    return "\n".join([
        "[Desktop Entry]",
        "Type=Application",
        "Name=Litho Sphere",
        "GenericName=Lithophane Christmas balls",
        "Comment=Foto -> pallina litofania con tappo per la lucina (STL da stampare)",
        f"Exec={_exec_arg(str(exe))} --workdir {_exec_arg(str(workdir))}",
        f"Path={workdir}",
        f"Icon={icon}",
        "Terminal=false",
        "Categories=Graphics;3DGraphics;",
        "Keywords=lithophane;litofania;STL;3D;print;stampa;",
        f"StartupWMClass={WM_CLASS}",
        "",
    ])


def install(exe: Path, workdir: Path, home: Path | None = None) -> list[Path]:
    from litho_sphere.preview import icon

    desktop, icon_file = paths(home)
    icon_file.parent.mkdir(parents=True, exist_ok=True)
    icon(256).save(icon_file)
    desktop.parent.mkdir(parents=True, exist_ok=True)
    desktop.write_text(desktop_entry(exe, workdir, icon_file), encoding="utf-8")
    desktop.chmod(0o755)
    _refresh(desktop.parent)
    return [desktop, icon_file]


def uninstall(home: Path | None = None) -> list[Path]:
    removed = []
    for f in paths(home):
        if f.exists():
            f.unlink()
            removed.append(f)
    _refresh(paths(home)[0].parent)
    return removed


def _refresh(apps_dir: Path) -> None:
    """Let the menu notice now (optional tool, ignored if missing)."""
    tool = shutil.which("update-desktop-database")
    if tool and apps_dir.is_dir():
        subprocess.run([tool, str(apps_dir)], check=False, capture_output=True)
