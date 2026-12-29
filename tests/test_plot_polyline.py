"""Solid plot traces use optional native strokes without losing samples/gaps."""
from __future__ import annotations

import math

from emtk.testing import RecordingPainter
from emtk.widgets.plot import Plot


class StrokeRecorder(RecordingPainter):
    def __init__(self):
        super().__init__()
        self.paths = []

    def polyline(self, points, width, colour, closed=False):
        self.paths.append((list(points), width, colour, closed))


def test_solid_trace_batches_every_sample_into_one_native_stroke():
    painter = StrokeRecorder()
    plot = Plot(0.0, 0.0, 100.0, 50.0, x_range=(0.0, 3.0), y_range=(0.0, 10.0))
    colour = (180, 200, 220, 255)
    plot.line("", [0.0, 1.0, 2.0, 3.0], [1.0, 3.0, 2.0, 8.0], colour=colour, width=2.0)
    plot.draw(painter)
    expected = [(plot._x_axis.to_pixels(x), plot._y_axis.to_pixels(y))
                for x, y in zip([0.0, 1.0, 2.0, 3.0], [1.0, 3.0, 2.0, 8.0])]
    assert len(painter.paths) == 1
    points, width, got_colour, closed = painter.paths[0]
    # every sample of a sparse trace is a vertex (only a trace denser than the
    # pixel columns is thinned, see test_plot_line_speed.py)
    assert [tuple(map(float, p)) for p in points] == expected
    assert (width, got_colour, closed) == (2.0, colour, False)
    assert painter.triangles == []


def test_native_strokes_never_bridge_nonfinite_samples():
    painter = StrokeRecorder()
    plot = Plot(0.0, 0.0, 100.0, 50.0)
    xs = [0.0, 1.0, 2.0, 3.0, 4.0, math.inf, 6.0, 7.0]
    ys = [0.0, 1.0, math.nan, 3.0, 4.0, 5.0, 6.0, 7.0]
    plot.line("", xs, ys)
    plot.draw(painter)
    assert [len(path[0]) for path in painter.paths] == [2, 2, 2]
    assert sum(len(path[0]) for path in painter.paths) == 6
    assert all(math.isfinite(v) for path in painter.paths for point in path[0] for v in point)
    assert painter.triangles == []


def test_scalar_painter_retains_identical_triangle_fallback():
    painter = RecordingPainter()
    plot = Plot(0.0, 0.0, 100.0, 50.0)
    plot.line("", [0.0, 1.0, 2.0, 3.0, 4.0], [1.0, 2.0, math.nan, 4.0, 5.0])
    plot.draw(painter)
    assert len(painter.triangles) == 4


def test_dashed_traces_keep_scalar_phase_path():
    painter = StrokeRecorder()
    plot = Plot(0.0, 0.0, 100.0, 50.0)
    plot.line("", [0.0, 1.0, 2.0], [1.0, 2.0, 3.0], dash=(4.0, 3.0))
    plot.draw(painter)
    assert len(painter.paths) > 5, "one stroke per dash"
    assert all(len(path[0]) == 2 for path in painter.paths)
