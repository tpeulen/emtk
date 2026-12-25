"""One axis control in every plot: what the user does to an axis outlives the code's setup.

A live plot's code asks for its ranges every frame (``COND_ALWAYS``) and sets its scale every
frame; both used to undo a pan, a zoom, a limit typed into the axis menu or the menu's Log
Scale on the next frame. Now an axis the user moved stays where the user put it until the "A"
button or a double-click hands it back to its data, and a scale picked in the axis menu stays.
"""

from __future__ import annotations

import numpy as np
import pytest

from emtk import im, implot
from emtk.implot_internal import gp
from emtk.testing import RecordingPainter

SIZE = (400, 300)


class _Plot:
    def __init__(self):
        self.storage, self.io = {}, im.IO()
        self.axes = None

    def frame(self, limits=(0.0, 10.0), scale=None):
        with im.frame(RecordingPainter(), (0, 0, *SIZE), io=self.io, storage=self.storage):
            im.begin("P")
            if implot.begin_plot("T", (SIZE[0] - 20, SIZE[1] - 20)):
                implot.setup_axes("x", "y")
                implot.setup_axis_limits(implot.AXIS_X1, *limits, implot.COND_ALWAYS)
                if scale is not None:
                    implot.setup_axis_scale(implot.AXIS_Y1, scale)
                implot.plot_line("s", np.linspace(1, 9, 20), np.linspace(1, 100, 20))
                self.axes = gp.current_plot.axes
                implot.end_plot()
            im.end()
        return implot.get_plot_limits()


def test_an_always_range_does_not_undo_the_user_s_axis():
    plot = _Plot()
    assert plot.frame().x_max == 10.0
    x = plot.axes[implot.AXIS_X1]
    x.follow = False                       # the user zoomed or typed a limit
    x.set_range(2.0, 5.0)
    assert plot.frame()[:2] == (2.0, 5.0)
    x.follow = True                        # "A" button / double-click
    assert plot.frame()[:2] == (0.0, 10.0)


def test_a_scale_picked_in_the_axis_menu_stays():
    plot = _Plot()
    plot.frame(scale=implot.SCALE_LOG10)
    y = plot.axes[implot.AXIS_Y1]
    assert y.scale == implot.SCALE_LOG10
    y.user_scale = implot.SCALE_LINEAR     # what the menu's Log Scale checkbox stores
    plot.frame(scale=implot.SCALE_LOG10)
    assert plot.axes[implot.AXIS_Y1].scale == implot.SCALE_LINEAR


def test_axis_is_log_reports_the_user_s_pick():
    seen = []
    plot = _Plot()

    from emtk import implot as ip
    real = ip.plot_line

    def spy(*a, **k):
        seen.append(ip.axis_is_log(ip.AXIS_Y1))
        return real(*a, **k)

    ip.plot_line = spy
    try:
        plot.frame()
        plot.axes[ip.AXIS_Y1].user_scale = ip.SCALE_LOG10    # the menu's Log Scale
        plot.frame()
    finally:
        ip.plot_line = real
    assert seen == [False, True]


# -- the same with the mouse: an ALWAYS axis takes the user's input ------------------------


def _driver(flags=0):
    from test_implot_interaction import Driver

    def gui(out):
        implot.begin_plot("##live", (500, 300), implot.FLAGS_NO_LEGEND)
        implot.setup_axes("x", "y", 0, flags)
        implot.setup_axis_limits(implot.AXIS_X1, 0, 10, implot.COND_ALWAYS)
        implot.setup_axis_limits(implot.AXIS_Y1, -140, 20, implot.COND_ALWAYS)
        implot.plot_line("line", [0, 10], [-5, 5])
        out["rect"] = implot.get_plot_pos() + implot.get_plot_size()
        out["y"] = gp.current_plot.axes[implot.AXIS_Y1]
        implot.end_plot()
        lim = implot.get_plot_limits()
        out["ylim"] = (lim.y_min, lim.y_max)

    d = Driver(gui)
    d.move(-10, -10)
    assert d.out["ylim"] == pytest.approx((-140, 20))
    return d


def _y_axis_point(d):
    x0, y0, x1, y1 = d.out["y"].hover_rect
    return (x0 + x1) / 2, (y0 + y1) / 2


def test_wheel_and_drag_move_an_always_axis_and_a_double_click_hands_it_back():
    d = _driver()
    px, py = _y_axis_point(d)
    d.wheel(px, py, 1.0)
    d.move(-10, -10)
    zoomed = d.out["ylim"]
    assert zoomed[1] - zoomed[0] < 160
    d.press(px, py)
    d.move(px, py + 30)
    d.release(px, py + 30)
    d.move(-10, -10)
    moved = d.out["ylim"]
    assert moved[0] > zoomed[0] and moved[1] - moved[0] == pytest.approx(zoomed[1] - zoomed[0])
    d.frame()
    assert d.out["ylim"] == pytest.approx(moved)                 # it stays, frame after frame
    d.press(px, py, double=True)
    d.release(px, py)
    d.move(-10, -10)
    assert d.out["ylim"] == pytest.approx((-140, 20))            # the code's range again


def test_a_box_zooms_an_always_plot():
    d = _driver()
    x, y, w, h = d.out["rect"]
    d.press(x + w * 0.2, y + h * 0.25, button=1)
    d.move(x + w * 0.6, y + h * 0.75)
    d.release(x + w * 0.6, y + h * 0.75, button=1)
    d.move(-10, -10)
    assert d.out["ylim"] == pytest.approx((-100, -20), abs=1.5)


def _open_menu(d):
    px, py = _y_axis_point(d)
    d.press(px, py, button=1)
    d.release(px, py, button=1)
    d.frame()


def test_the_axis_menu_edits_and_locks_an_always_range(monkeypatch):
    """Min and Max take a value, and the box beside one holds it (both were greyed out)."""
    from emtk import im_widgets as w

    d = _driver()
    disabled, typed, ticked = [], {}, set()
    real_begin, real_drag, real_flags = w.begin_disabled, w.drag_float, w.checkbox_flags

    def drag(label, value, *a, **k):
        real_drag(label, value, *a, **k)
        return (True, typed.pop(label)) if label in typed else (False, value)

    def flags(label, value, flag):
        real_flags(label, value, flag)
        return (True, value ^ flag) if label in ticked and not ticked.discard(label) else (False, value)

    monkeypatch.setattr(w, "begin_disabled", lambda on=True: (disabled.append(bool(on)), real_begin(on))[1])
    monkeypatch.setattr(w, "drag_float", drag)
    monkeypatch.setattr(w, "checkbox_flags", flags)
    _open_menu(d)
    assert implot._cur.last_plot.context_menu["kind"] == "y"
    assert disabled and not any(disabled)
    typed["Max"] = 60.0
    d.frame()
    d.frame()
    assert d.out["ylim"] == pytest.approx((-140, 60))
    typed["Min"] = -30.0
    d.frame()
    ticked.add("##LockMin")
    d.frame()
    d.frame()
    assert d.out["ylim"] == pytest.approx((-30, 60))
    assert d.out["y"].is_input_locked_min() and not d.out["y"].is_input_locked_max()


def test_ticking_a_lock_holds_the_range_as_it_is():
    d = _driver()
    y = d.out["y"]
    y.follow = False                       # what the menu's lock box does
    y.flags |= implot.AXIS_FLAGS_LOCK_MIN
    px, py = _y_axis_point(d)
    d.wheel(px, py, 1.0)
    d.move(-10, -10)
    assert d.out["ylim"][0] == -140 and d.out["ylim"][1] < 20


def test_a_lock_flag_still_locks_an_always_axis():
    d = _driver(implot.AXIS_FLAGS_LOCK)
    px, py = _y_axis_point(d)
    d.wheel(px, py, 1.0)
    d.move(-10, -10)
    assert d.out["ylim"] == (-140, 20)
