"""Standard decorations: images drawn in code, ready to use as "photos".

They are written to `decorations/` (tracked, unlike `photos/`) and listed by
the GUI next to the photos as `decorations/<name>`. Regenerate with

    uv run python -m litho_sphere.decorations [folder]

Lithophane reminder: dark = thick (stands out, little light), light = thin
(glows). The pictures are square: no crop with 4 copies of 90 deg and the
photo band at -45..45 deg, or as one photo of "Più foto" with 4 sectors.

They are also the "decoration between the photos" (litho-sphere --decoration,
GUI panel "Decorazione", image.decoration_canvas): there the border colour
is the background filling the room between the photos and the drawing is
centred and sized by its enclosing circle, so draw it centred on a plain
background.
"""

from __future__ import annotations

import math
import sys
from collections.abc import Callable
from itertools import pairwise
from pathlib import Path

from PIL import Image, ImageDraw

DECORATIONS_DIR = "decorations"
SIZE = 1200  # px; on an 80 mm ball a 90 deg square is ~63 mm -> ~0.05 mm/px
_SS = 4  # supersampling for smooth (anti-aliased) edges


def snowflake(size: int = SIZE) -> Image.Image:
    """A classic six-armed snowflake, white on black (it glows on the ball).

    Lines are >= ~1.4 mm wide on an 80 mm ball (90 deg wide square), so they
    survive the 0.1 mm mesh and the print."""
    s = size * _SS
    img = Image.new("L", (s, s), 0)
    d = ImageDraw.Draw(img)
    c = s / 2
    r = 0.44 * s  # arm length

    def line(p, q, w) -> None:
        """Bar of width w (fraction of r) with round ends."""
        h = w * r / 2
        dx, dy = q[0] - p[0], q[1] - p[1]
        n = math.hypot(dx, dy) or 1.0
        ox, oy = -dy / n * h, dx / n * h
        d.polygon([(p[0] + ox, p[1] + oy), (q[0] + ox, q[1] + oy),
                   (q[0] - ox, q[1] - oy), (p[0] - ox, p[1] - oy)], fill=255)
        for x, y in (p, q):
            d.ellipse([x - h, y - h, x + h, y + h], fill=255)

    def at(t, ang) -> tuple[float, float]:
        return c + t * r * math.cos(ang), c - t * r * math.sin(ang)

    for k in range(6):
        a = math.radians(90 + 60 * k)  # first arm points up
        line(at(0, a), at(1.0, a), 0.065)
        for t, length in ((0.42, 0.16), (0.64, 0.24), (0.86, 0.12)):
            base = at(t, a)
            for side in (-1, 1):
                b = a + side * math.radians(60)
                tip = (base[0] + length * r * math.cos(b), base[1] - length * r * math.sin(b))
                line(base, tip, 0.05)
    # Hexagon ring around the centre, corners on the arms.
    hexagon = [at(0.2, math.radians(90 + 60 * k)) for k in range(7)]
    for p, q in pairwise(hexagon):
        line(p, q, 0.05)
    return img.resize((size, size), Image.Resampling.LANCZOS)


DECORATIONS: dict[str, Callable[[], Image.Image]] = {
    "fiocco_di_neve.png": snowflake,
}


def write_all(folder: Path) -> list[Path]:
    folder.mkdir(parents=True, exist_ok=True)
    out = []
    for name, make in DECORATIONS.items():
        p = folder / name
        make().save(p, optimize=True)
        out.append(p)
    return out


def main() -> None:
    folder = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(DECORATIONS_DIR)
    for p in write_all(folder):
        print(p)


if __name__ == "__main__":
    main()
