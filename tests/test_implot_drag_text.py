"""``implot.drag_text``: a text box pinned to the plot area that the user can drag.

A fit-quality box (chi2, Durbin-Watson) must stay put while the data pans under it, start in a
corner however the plot is sized, move when dragged -- and dragging it must not pan the plot.
"""
from __future__ import annotations

import pytest

import emtk
from emtk import implot
from emtk.testing import RecordingPainter


@pytest.fixture(autouse=True)
def _clean():
    yield
    implot._cur.plot = None
    implot._cur.pending_popups = []


class Driver:
    def __init__(self):
        self.io = emtk.IO()
        self.io.wall_clock = False
        self.storage: dict = {}
        self.out: dict = {"offset": (-8.0, 8.0)}

    def frame(self):
        with emtk.frame(RecordingPainter(), (0, 0, 600, 420), io=self.io, storage=self.storage):
            emtk.begin("w")
            implot.begin_plot("##p", (500, 300), implot.FLAGS_NO_LEGEND)
            implot.setup_axes_limits(0, 10, 0, 10)
            implot.plot_line("line", [0, 10], [0, 10])
            r = implot.drag_text(0, "chi2r=1.02\nDW=1.98", self.out["offset"])
            if r.modified:
                self.out["offset"] = r.offset
            self.out["result"] = r
            self.out["rect"] = implot.get_plot_pos() + implot.get_plot_size()
            implot.end_plot()
            self.out["limits"] = implot.get_plot_limits()
            emtk.end()
        for k in range(3):
            self.io.mouse_clicked[k] = False
            self.io.mouse_released[k] = False

    def move(self, x, y):
        self.io.mouse_pos = (float(x), float(y))
        self.frame()

    def press(self, x, y):
        self.move(x, y)
        self.io.mouse_down[0] = True
        self.io.mouse_clicked[0] = True
        self.io.mouse_clicked_pos[0] = (float(x), float(y))
        self.frame()

    def release(self, x, y):
        self.io.mouse_pos = (float(x), float(y))
        self.io.mouse_down[0] = False
        self.io.mouse_released[0] = True
        self.frame()


def test_the_box_starts_in_the_top_right_corner_and_drags_without_panning():
    d = Driver()
    d.move(-10, -10)
    px, py, w, h = d.out["rect"]
    # A point just inside the top-right corner is on the box.
    corner = (px + w - 14.0, py + 14.0)
    d.move(*corner)
    assert d.out["result"].hovered
    limits = d.out["limits"]
    d.press(*corner)
    assert d.out["result"].held
    d.move(corner[0] - 100.0, corner[1] + 50.0)
    assert d.out["result"].modified
    ox, oy = d.out["offset"]
    assert ox > 0 and oy == pytest.approx(58.0, abs=1.0), "after a drag the offset is from the top-left"
    d.release(corner[0] - 100.0, corner[1] + 50.0)
    assert d.out["limits"] == limits, "dragging the box panned the plot"
    # The box went with the pointer: the old corner is free, the new spot is on it.
    d.move(*corner)
    assert not d.out["result"].hovered
    d.move(corner[0] - 100.0, corner[1] + 50.0)
    assert d.out["result"].hovered


def test_the_box_never_leaves_the_plot_area():
    d = Driver()
    d.move(-10, -10)
    px, py, w, h = d.out["rect"]
    corner = (px + w - 14.0, py + 14.0)
    d.press(*corner)
    d.move(corner[0] + 400.0, corner[1] - 400.0)
    d.release(corner[0] + 400.0, corner[1] - 400.0)
    ox, oy = d.out["offset"]
    assert oy == pytest.approx(0.0, abs=0.5) and ox <= w
