"""A colour emoji is drawn as a one-colour pictogram, never as a solid block.

Apple Color Emoji loads only at a fixed 160 px bitmap strike. The glyph cache
used to draw that strike into a cell-sized canvas and keep the alpha channel,
which cropped it to the strike's top-left corner and produced an opaque
rectangle: every ``"📁 Open"`` button in an app began with a white box.
"""

from __future__ import annotations

import numpy as np
import pytest

from emtk.font import load_atlas

EMOJI = ["🚀", "📁", "🗑", "💾", "🎯"]


def _cache_or_skip():
    cache = load_atlas().cache
    if cache is None:
        pytest.skip("no glyph rasteriser on this machine")
    return cache


@pytest.mark.parametrize("char", EMOJI)
def test_an_emoji_is_a_shape_not_a_filled_cell(char):
    cache = _cache_or_skip()
    if cache._font_for(char) is None:
        pytest.skip("no font on this machine covers this emoji")
    cell = cache.cell_of(char)
    assert cell is not None
    x, y, w, h = cell
    alpha = cache.image[y:y + h, x:x + w, 3]
    columns = np.nonzero(alpha.max(axis=0) > 32)[0]
    assert cache.pad <= columns[0] and columns[-1] < cache.pad + cache.advance, "it lies on its neighbours"
    square = alpha[:, cache.pad:cache.pad + cache.advance]
    lit = float(np.count_nonzero(square > 32)) / cache.advance ** 2
    solid = float(np.count_nonzero(square > 220)) / cache.advance ** 2
    assert lit > 0.2, f"{char!r} covers {lit:.0%} of its square"
    assert solid < 0.8, f"{char!r} is a block: {solid:.0%} of its square is solid"
    assert alpha[0].max() == 0 and alpha[-1].max() == 0, "glyph reaches the cell edge"


def test_a_glyph_without_colour_is_left_to_the_text_path():
    """Segoe UI Emoji's ✕ and ◐ are plain outlines: they are set on the baseline like text."""
    from PIL import ImageFont

    from emtk import font_render, type_scale

    cache = _cache_or_skip()
    path = font_render._face(font_render.font_spec(type_scale.text_font("body"))).path
    font = ImageFont.truetype(str(path), 40)
    assert cache._rasterise_strike("S", font, outlines=False) is None
    assert cache._rasterise_strike("S", font) is not None
