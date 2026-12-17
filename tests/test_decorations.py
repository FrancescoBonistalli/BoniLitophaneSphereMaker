"""Standard decorations (decorations.py) and the tracked decorations/ folder."""

from pathlib import Path

import numpy as np
from PIL import Image

from litho_sphere import decorations

REPO = Path(__file__).resolve().parents[1]


def test_snowflake_drawing():
    img = decorations.snowflake(400)
    a = np.asarray(img, dtype=float) / 255
    assert img.mode == "L" and img.size == (400, 400)
    assert a[0, 0] == 0 and a[200, 200] == 1  # black background, white centre
    assert 0.1 < a.mean() < 0.35  # thin white lines, mostly background
    # Six-fold: mirror image and 60 deg turn look the same.
    assert np.abs(a - a[:, ::-1]).mean() < 0.01
    turned = np.asarray(img.rotate(60, resample=Image.Resampling.BICUBIC), float) / 255
    assert np.abs(a - turned).mean() < 0.03


def test_decorations_written_and_tracked(tmp_path):
    written = decorations.write_all(tmp_path)
    assert [p.name for p in written] == list(decorations.DECORATIONS)
    for p in written:  # the repo copy exists (regenerate it when a drawing changes)
        tracked = REPO / decorations.DECORATIONS_DIR / p.name
        assert tracked.is_file()
        assert Image.open(tracked).size == Image.open(p).size
