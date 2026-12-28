"""A plot survives every range a zoom, a fit or a bad file can give it, and its axes keep numbers on them."""
from __future__ import annotations

import itertools
import warnings

import numpy as np
import pytest

from emtk import im, implot
from emtk import implot_internal as I
from emtk.im_core import IO
from emtk.wgpu_host import WgpuRenderer

RANGES = [(0, 1), (0, 0), (5, 5), (1, 0), (0, 1e-300), (0, 5e-324), (1, 1 + 1e-16), (1e15, 1e15 + 1), (-1e308, 1e308),
          (1e300, 1e308), (0, float("inf")), (float("-inf"), float("inf")), (float("nan"), 1), (-1e-12, 1e-12), (-5, -1),
          (1e-320, 1e308), (1e-9, 1e9), (123456789.0, 123456789.1)]
DATA = [np.linspace(0, 1, 50), np.full(50, np.nan), np.array([1e308, -1e308, np.inf, 0.0, 5e-324]), np.array([])]
SCALES = {"linear": I.SCALE_LINEAR, "time": I.SCALE_TIME, "log": I.SCALE_LOG10, "symlog": I.SCALE_SYMLOG}


def _draw(renderer, limits, scale, data, frames=2):
    """The plot after *frames* frames, the pointer over it (its position is written in the corner)."""
    io, storage = IO(), {}
    io.mouse_pos = (200.0, 120.0)
    for _ in range(frames):
        painter = renderer.painter(scale=2.0)
        with im.frame(painter, (0, 0, 400, 300), io=io, storage=storage):
            im.begin("w")
            assert implot.begin_plot("P", (380, 260))
            for axis in (I.AXIS_X1, I.AXIS_Y1):
                implot.setup_axis_scale(axis, scale)
            implot.setup_axes_limits(*limits, *limits, im.Cond.ALWAYS)
            implot.plot_line("line", data, data)
            implot.plot_scatter("points", data, data)
            plot = implot.gp.current_plot
            implot.end_plot()
            im.end()
        vertices = painter.vertices()
        assert np.isfinite(vertices).all()
        assert len(vertices) > 200
    return plot


@pytest.mark.parametrize("scale", SCALES)
def test_no_range_and_no_data_break_a_plot(scale):
    renderer = WgpuRenderer()
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        for limits, data in itertools.product(RANGES, DATA):
            _draw(renderer, limits, SCALES[scale], data)


@pytest.mark.parametrize("limits", [(2.2, 2.9), (5.1, 5.4), (0.9, 1.1), (1e-9, 1.0002e-9), (3000000, 3000010), (5, 5), (1, 3), (0.5, 5)])
def test_a_log_axis_zoomed_in_between_two_powers_still_has_numbers(limits):
    axis = _draw(WgpuRenderer(), limits, I.SCALE_LOG10, DATA[0]).axes[I.AXIS_X1]
    labels = [tick.text for tick in axis.ticker.ticks if tick.show_label]
    assert len(labels) >= 2
    assert len(set(labels)) == len(labels), "two marks with the same number"


@pytest.mark.parametrize("limits", [(5, 5), (1, 1 + 1e-16), (1e15, 1e15 + 1), (100.0001, 100.0005), (1e-9, 1.00001e-9), (-1e308, 1e308)])
def test_the_numbers_of_a_linear_axis_differ_at_every_zoom(limits):
    axis = _draw(WgpuRenderer(), limits, I.SCALE_LINEAR, DATA[0]).axes[I.AXIS_X1]
    labels = [tick.text for tick in axis.ticker.ticks if tick.show_label]
    assert len(labels) >= 2
    assert len(set(labels)) == len(labels), "two marks with the same number"
