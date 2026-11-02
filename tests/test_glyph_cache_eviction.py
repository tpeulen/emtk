"""The runtime glyph cache grows before it evicts, and then evicts the glyph used longest ago.

It evicted the oldest *stored* glyph once 256 were in it, into the same cell: a glyph the frame had
already placed showed the new glyph's pixels -- wrong text for a frame, and frame after frame once
more than 256 runtime glyphs were in use (units, Greek, arrows, file names): flicker.
"""

from __future__ import annotations

import numpy as np
import pytest

from emtk import dynamic_font
from emtk.dynamic_font import GlyphCache


def _cache(monkeypatch, rows=2):
    cache = GlyphCache((8, 10), ascent=8, columns=4, rows=rows)
    # every character "rasterises" to a cell filled with its own code, so a cell says whose it is
    monkeypatch.setattr(
        cache, "_rasterise", lambda ch: np.full((10, 8, 4), ord(ch) % 251, dtype=np.uint8)
    )
    return cache


def _owner(cache, rect):
    x, y, w, h = rect
    return int(cache.image[y, x, 0])


def test_a_full_cache_grows_and_keeps_every_cell(monkeypatch):
    cache = _cache(monkeypatch)
    chars = [chr(0x3B1 + i) for i in range(cache.capacity)]  # 8 Greek letters fill 2 rows x 4
    cells = {c: cache.cell_of(c) for c in chars}
    version = cache.version
    extra = cache.cell_of("Ω")
    assert cache.rows == 4 and cache.image.shape[0] == 40
    assert cache.version > version
    for c, rect in cells.items():  # nothing moved, nothing overwritten
        assert cache.cell_of(c) == rect and _owner(cache, rect) == ord(c) % 251
    assert extra not in cells.values()


def test_at_the_limit_the_glyph_used_longest_ago_goes(monkeypatch):
    monkeypatch.setattr(dynamic_font, "MAX_ROWS", 2)
    cache = _cache(monkeypatch)
    chars = [chr(0x3B1 + i) for i in range(cache.capacity)]
    for c in chars:
        cache.cell_of(c)
    cache.cell_of(chars[0])  # in use again: the oldest stored, but not the least recently used
    cache.cell_of("Ω")
    assert chars[0] in cache._cells and chars[1] not in cache._cells
    assert cache.rows == 2


def test_the_gpu_texture_follows_a_grown_cache():
    pytest.importorskip("wgpu", reason="the GPU host needs the wgpu binding")
    from emtk.quad_painter import QuadPainter
    from emtk.wgpu_host import WgpuRenderer

    try:
        renderer = WgpuRenderer()
        _ = renderer.device
    except Exception as exc:  # pragma: no cover - a machine with no GPU
        pytest.skip(f"no usable wgpu adapter here: {exc}")
    painter = QuadPainter(atlas=renderer.atlas)
    painter.text(4, 4, 200, 20, 0, "Ω µ → ✓", (255, 255, 255, 255))
    renderer.grab(painter, 220, 40)
    cache = renderer.atlas.cache
    if cache is None:
        pytest.skip("no runtime glyph cache on this atlas")
    before = renderer._atlas_size[1]
    if cache.rows >= dynamic_font.MAX_ROWS:
        pytest.skip("the shared cache is already at its limit")
    cache._grow()
    painter = QuadPainter(atlas=renderer.atlas)
    painter.text(4, 4, 200, 20, 0, "Ω µ → ✓", (255, 255, 255, 255))
    renderer.grab(painter, 220, 40)
    assert renderer._atlas_size[1] == renderer.atlas.texture_height > before
