"""After ``end_plot`` the last item is the plot, whatever its legend holds."""
from __future__ import annotations

import pytest

from emtk import im, implot, implot3d
from emtk.app import ImApp
from emtk.testing import Driver

SIZE = (360.0, 240.0)


def _one(_seen):
    if implot.begin_plot("decay", SIZE):
        implot.plot_line("donor", [0.0, 1.0, 2.0], [3.0, 2.0, 1.0])
        implot.plot_line("acceptor", [0.0, 1.0, 2.0], [1.0, 2.0, 3.0])
        implot.end_plot()


def _cells(seen):
    if implot.begin_subplots("both", 1, 2, SIZE):
        for name in ("left", "right"):
            if implot.begin_plot(name):
                implot.plot_line("donor", [0.0, 1.0, 2.0], [3.0, 2.0, 1.0])
                implot.end_plot()
                seen[name] = (im.get_item_rect(), im.is_item_hovered())
        implot.end_subplots()


def _solid(_seen):
    if implot3d.begin_plot("solid", SIZE):
        implot3d.plot_line("donor", [0.0, 1.0], [0.0, 1.0], [0.0, 1.0])
        implot3d.end_plot()


@pytest.mark.parametrize("draw", [_one, _cells, _solid], ids=lambda f: f.__name__[1:])
def test_the_last_item_is_the_plot(draw):
    seen = {}

    def gui():
        seen["at"] = im.get_cursor_screen_pos()
        draw(seen)
        seen["rect"], seen["hovered"] = im.get_item_rect(), im.is_item_hovered()
        im.set_item_tooltip("what the plot shows")
        im.button("below")

    driver = Driver(ImApp(gui), (420, 320))
    driver.frame(2)
    x, y = seen["at"]
    assert seen["rect"] == pytest.approx((x, y, *SIZE))
    for px, py in ((0.5, 0.5), (0.3, 0.7), (0.02, 0.5), (0.85, 0.12), (0.12, 0.15)):       # also over legends and axes
        driver.hover((x + px * SIZE[0], y + py * SIZE[1]))
        driver.frame(2)
        assert seen["hovered"], (px, py)
    driver.hover((x + 20.0, y + SIZE[1] + 12.0))
    driver.frame(2)
    assert not seen["hovered"]


def test_a_cell_of_subplots_is_the_last_item_after_its_plot():
    seen = {}
    driver = Driver(ImApp(lambda: _cells(seen)), (420, 320))
    driver.frame(2)
    (lx, ly, lw, lh), (rx, _ry, rw, _rh) = seen["left"][0], seen["right"][0]
    assert lw > 150 and rw > 150 and rx >= lx + lw
    driver.hover((lx + lw / 2, ly + lh / 2))
    driver.frame(2)
    assert seen["left"][1] and not seen["right"][1]


def test_the_tooltip_of_a_plot_shows_over_its_data():
    def gui():
        im.get_style().tooltip_delay = 0.0
        _one({})
        im.set_item_tooltip("what the plot shows")

    driver = Driver(ImApp(gui), (420, 320))
    driver.frame(2)
    driver.hover((180.0, 160.0))
    driver.frame(3)
    assert "what the plot shows" in " ".join(driver.painter.strings)
