"""``chrome_coverage.png`` and ``chrome_icons.png`` are exactly the parts of ``chrome.png``."""
from __future__ import annotations

import numpy as np
import pytest

from emtk import font, icons

Image = pytest.importorskip("PIL.Image")


def test_the_committed_parts_match_the_atlas():
    with Image.open(font.ATLAS_DIR / "chrome.png") as image:
        whole = np.asarray(image.convert("RGBA"))
    with Image.open(font.ATLAS_DIR / "chrome_coverage.png") as image:
        assert image.mode == "L"
        np.testing.assert_array_equal(np.asarray(image), whole[..., 3])
    band, top = icons._atlas_image()
    assert band.height < whole.shape[0] / 4, "the whole atlas is kept in memory"
    for x, y, w, h in font.load_atlas()._meta["icons"].values():
        np.testing.assert_array_equal(
            np.asarray(band.crop((x, y - top, x + w, y - top + h))), whole[y:y + h, x:x + w])
