"""One axis control in every plot: what the user does to an axis outlives the code's setup.

A live plot's code asks for its ranges every frame (``COND_ALWAYS``) and sets its scale every
frame; both used to undo a pan, a zoom, a limit typed into the axis menu or the menu's Log
Scale on the next frame. Now an axis the user moved stays where the user put it until the "A"
button or a double-click hands it back to its data, and a scale picked in the axis menu stays.
"""

from __future__ import annotations

import numpy as np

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
