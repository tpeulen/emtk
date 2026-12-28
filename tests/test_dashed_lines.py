"""A dashed curve costs what its plot can show, however many samples it has and however far it is zoomed in."""
from __future__ import annotations

import math
import time

import numpy as np
import pytest

import emtk
from emtk import implot, painter
from emtk.quad_painter import QuadPainter
from emtk.widgets.plot import Plot

BOX = (10.0, 20.0, 210.0, 120.0)
RED = (255, 0, 0, 255)


class Strokes:
    """Keeps the lines it is asked to draw."""

    def __init__(self):
        self.lines = []

    def segments(self, a, b, width, colour):
        self.lines += np.hstack((a, b)).tolist()

    def polyline(self, points, width, colour, closed=False):
        self.lines.append([v for point in points for v in point])


def _both(path, dash, width=1.5, box=BOX):
    """The strokes of a path in one pass, and segment by segment."""
    batch, single = Strokes(), Strokes()
    assert painter._dashed_paths(batch, [path], width, RED, dash, box)
    start = 0.0
    for a, b in zip(path[:-1].tolist(), path[1:].tolist()):
        start = painter._dashed_segment(single, a, b, width, RED, dash, start, box)
    return np.array(batch.lines).reshape(-1, 4), np.array(single.lines).reshape(-1, 4)


@pytest.mark.parametrize("dash", [(6.0, 3.0), (5, 3), (1.5, 3.0), (4.0, 0.0), (0.1, 0.2)])
@pytest.mark.parametrize("spread", [3.0, 60.0, 4000.0])
def test_one_pass_draws_the_dashes_of_every_segment(dash, spread):
    rng = np.random.default_rng(3)
    path = np.column_stack((np.linspace(0.0, 220.0, 150), 70.0 + rng.normal(0.0, spread, 150)))
    path[7] = path[6]                                    # no length
    path[20:23, 1] = path[20, 1]                         # level
    batch, single = _both(path, dash)
    assert len(batch) > 100 and batch.tolist() == single.tolist()


def test_the_pattern_runs_on_round_the_bends_of_a_curve():
    """Dash, gap and the way between are measured along the curve, not from each sample."""
    path = np.array([(20.0, 30.0), (30.0, 30.0), (30.0, 45.0), (60.0, 45.0)])
    lines, _ = _both(path, (6.0, 3.0))
    drawn = np.hypot(lines[:, 2] - lines[:, 0], lines[:, 3] - lines[:, 1])
    assert drawn.sum() == pytest.approx(6 * 6.0 + 1.0)   # 55 px: six periods of nine and one more
    assert lines[:2].tolist() == [[20.0, 30.0, 26.0, 30.0], [29.0, 30.0, 30.0, 30.0]]


@pytest.mark.parametrize("far", [1e4, 1e7, 1e12, 1e150, math.inf, math.nan])
def test_what_is_outside_the_plot_costs_nothing(far):
    """Zoomed in, a segment that crosses the plot can be millions of pixels long."""
    path = np.array([(100.0, -far), (101.0, far), (102.0, -far), (103.0, 70.0), (104.0, 70.0)])
    for lines in _both(path, (5.0, 3.0)):
        assert len(lines) < 60
        assert not len(lines) or (lines[:, 1::2].min() > BOX[1] - 2.0 and lines[:, 1::2].max() < BOX[3] + 2.0)
        assert len(lines) or not math.isfinite(far)


def _frames(n, zoom, dash, count=2):
    """The painter of the last frame and the time a frame took, of a curve with *n* noisy samples."""
    y = np.random.default_rng(1).normal(100.0, 10.0, n)
    io, storage, took = emtk.IO(), {}, []
    for _ in range(count):
        p, start = QuadPainter(), time.process_time()
        with emtk.frame(p, (0, 0, 620, 320), io=io, storage=storage):
            emtk.begin("w")
            if implot.begin_plot("p", (600, 300)):
                implot.setup_axes_limits(0, n / zoom, 100 - 40 / zoom, 100 + 40 / zoom, implot.COND_ALWAYS)
                implot.plot_line("a", np.arange(n), y, line_color=RED, dash=dash)
                implot.end_plot()
            emtk.end()
        took.append(time.process_time() - start)
    return p, min(took)


@pytest.mark.parametrize("zoom", [1.0, 100.0, 1e5])
def test_a_dashed_curve_of_many_samples_does_not_hold_the_program(zoom):
    """65536 channels took more than ten seconds a frame."""
    _p, took = _frames(65536, zoom, (5, 3))
    assert took < 1.0


def test_a_curve_of_very_short_steps_is_still_dashed():
    """A spiral of a million samples: every step is far shorter than a dash, and than a pixel."""
    turn = np.linspace(0.0, 6.0 * math.pi, 1_000_000)
    path = np.column_stack((110.0 + 2.5 * turn * np.cos(turn), 70.0 + 2.5 * turn * np.sin(turn)))
    strokes = Strokes()
    assert painter._dashed_paths(strokes, [path[::4]], 1.0, RED, (6.0, 3.0), BOX) is False   # too many pieces
    assert painter._dashed_paths(strokes, [path[::40]], 1.0, RED, (6.0, 3.0), BOX)
    lines, length = np.array(strokes.lines), np.hypot(*np.diff(path[::40], axis=0).T).sum()
    assert np.hypot(lines[:, 2] - lines[:, 0], lines[:, 3] - lines[:, 1]).sum() == pytest.approx(length * 2 / 3, rel=0.02)


def test_dashes_beyond_counting_are_a_solid_line():
    strokes = Strokes()
    path = np.column_stack((np.arange(60000.0) % 200.0 + 10.0, np.tile((20.0, 120.0), 30000)))
    assert painter._dashed_paths(strokes, [path], 1.0, RED, (1.0, 1.0), BOX) is False
    assert not strokes.lines


def test_the_small_plot_draws_a_long_dashed_curve_as_quickly():
    y = np.random.default_rng(1).normal(100.0, 10.0, 65536)
    plot = Plot(0.0, 0.0, 600.0, 300.0)
    plot.line("raw", np.arange(65536.0), y, dash=(5.0, 3.0))
    p, start = QuadPainter(), time.process_time()
    plot.draw(p)
    assert time.process_time() - start < 1.0
    assert len(p.vertices()) > 1000


def test_a_gap_in_the_data_stays_a_gap_in_a_dashed_curve():
    plot = Plot(0.0, 0.0, 100.0, 50.0, x_range=(0.0, 10.0), y_range=(0.0, 10.0))
    y = np.full(11, 5.0)
    y[4:7] = np.nan
    strokes = Strokes()
    plot.line("", np.arange(11.0), y, dash=(4.0, 1.0))
    for name in ("fill_rect", "push_clip", "pop_clip", "stroke_rect", "text"):
        setattr(strokes, name, lambda *_a, **_k: None)
    plot.draw(strokes)
    xs = np.array(strokes.lines)[:, 0::2]
    assert xs.size and not ((xs > 30.1) & (xs < 69.9)).any()
