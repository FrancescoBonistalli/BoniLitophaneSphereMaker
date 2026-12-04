#!/bin/sh
# Install Litho Sphere for this user (Linux): the commands (litho-ui,
# litho-sphere, litho-cap, litho-lid) in ~/.local/bin and "Litho Sphere" in
# the applications menu. No root needed.
#
#   ./install.sh               install / update (run it from the repository)
#   ./install.sh --uninstall   remove the menu entry and the commands
#
# The install is "editable": after a `git pull` the app uses the new code
# (re-run this script only if new commands or dependencies were added).
# Photos are read from <repository>/photos, results go to <repository>/output.
set -eu

REPO=$(cd "$(dirname "$0")" && pwd)
export PATH="$HOME/.local/bin:$PATH"

if [ "${1:-}" = "--uninstall" ]; then
    # Everything the install wrote outside the repository: menu entry + icon,
    # the app's log, the commands and their Python environment.
    if ! litho-ui --uninstall-desktop 2>/dev/null; then  # e.g. repository moved
        DATA="${XDG_DATA_HOME:-$HOME/.local/share}"
        rm -fv "$DATA/applications/litho-sphere.desktop" \
               "$DATA/icons/hicolor/256x256/apps/litho-sphere.png"
        if command -v update-desktop-database >/dev/null 2>&1; then
            update-desktop-database "$DATA/applications" 2>/dev/null || true
        fi
    fi
    rm -rfv "${XDG_STATE_HOME:-$HOME/.local/state}/litho-sphere"
    if uv tool list 2>/dev/null | grep -q "^litho-sphere "; then
        uv tool uninstall litho-sphere
    fi
    echo "Removed."
    exit 0
fi

if ! command -v uv >/dev/null 2>&1; then
    echo "Installing uv (Python package manager) in ~/.local/bin ..."
    curl -LsSf https://astral.sh/uv/install.sh | sh
fi

# The window needs Tkinter: use the system Python if it has it, otherwise a
# Python managed by uv (it always includes Tkinter).
if command -v python3 >/dev/null 2>&1 && python3 -c "import tkinter" 2>/dev/null; then
    PY="--python $(command -v python3)"
else
    PY="--managed-python"
fi

# shellcheck disable=SC2086  # $PY is two words on purpose
uv tool install --reinstall --editable $PY "$REPO"
"$(uv tool dir --bin)/litho-ui" --install-desktop --workdir "$REPO"
echo
echo "Done: open 'Litho Sphere' from the applications menu (or run: litho-ui)."
