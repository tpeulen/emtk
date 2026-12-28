"""A window, a picture in the manual and a test see the same: every drawing path gives the same page."""
from __future__ import annotations

import numpy as np
import pytest

from emtk import gallery, im
from emtk.im_core import IO
from emtk.testing import PixelPainter

W, H = 640, 480
GROUND = (30, 32, 38, 255)
PAGES = [page.title for page in gallery.Pages().pages]


def _settled(painter, page) -> None:
    io, storage = IO(), {}
    for _ in range(4):
        clear = getattr(painter, "clear", None)
        if callable(clear):
            clear()
        painter.fill_rect(0, 0, W, H, GROUND)
        with im.frame(painter, (0, 0, W, H), io=io, storage=storage):
            page.draw((0, 0, W, H))


@pytest.mark.parametrize("title", PAGES)
def test_the_graphics_device_and_the_pixel_painter_draw_the_same_page(title):
    pytest.importorskip("wgpu")
    from emtk.wgpu_host import WgpuRenderer, default_device

    try:
        default_device()
    except Exception as error:  # noqa: BLE001 - whatever the machine lacks
        pytest.skip(f"no graphics device: {error}")
    renderer = WgpuRenderer()
    painter, pixels = renderer.painter(scale=1.0), PixelPainter(W, H)
    _settled(painter, next(page for page in gallery.Pages().pages if page.title == title))
    _settled(pixels, next(page for page in gallery.Pages().pages if page.title == title))
    device = renderer.grab(painter, W, H)[..., :3].astype(int)
    plain = np.frombuffer(bytes(pixels.px), np.uint8).reshape(H, W, 4)[..., :3].astype(int)
    off = np.abs(device - plain).max(axis=2)
    # The edges of lines and signs are smoothed differently; areas, places and texts are not.
    assert (off > 60).mean() < 0.01, f"{(off > 60).mean():.2%} of the pixels differ"
    assert off.mean() < 4.0
