"""Plots that explain themselves: numbers in one notation, a legend beside the data, no title cut.

Each rule here stood out as broken when the plots were drawn side by side: an axis that read
500000, 1e+06, 1.5e+06; a legend over the peak it named; axis titles of small plots running into
their neighbours.
"""

from __future__ import annotations

import math

import pytest

import emtk
from emtk import implot
from emtk import implot_internal as I
from emtk.testing import RecordingPainter


@pytest.fixture(autouse=True)
def _clean():
    yield
    implot._cur.plot = None
    implot._cur.pending_popups = []


def _draw(plot, size=(400.0, 300.0), frames=3, storage=None, io=None, setup=lambda: None):
    """``(painter, plot)`` after *frames* frames of a plot filled by ``plot()``."""
    io, storage = io or emtk.IO(), {} if storage is None else storage
    seen = rec = None
    for _ in range(frames):
        rec = RecordingPainter()
        with emtk.frame(rec, (0, 0, 800, 600), io=io, storage=storage):
            emtk.begin("w")
            if implot.begin_plot("##p", size):
                setup()
                plot()
                seen = implot._cur.plot
                implot.end_plot()
            emtk.end()
    return rec, seen


def _labels(plot, axis=I.AXIS_Y1):
    return [t.text for t in plot.axes[axis].ticker.ticks if t.show_label and t.text]


# --------------------------------------------------------------------------------- numbers
def test_a_power_of_ten_is_written_as_one():
    assert I.formatter_default(3e-9) == "3×10⁻⁹"
    assert I.formatter_default(1e6) == "10⁶"
    assert I.formatter_default(-2.5e12) == "-2.5×10¹²"
    assert I.formatter_default(0.25) == "0.25"
    assert I.formatter_default(3e-9, "%.1e") == "3.0e-09", "a format of the caller's own is left alone"


@pytest.mark.parametrize("low, high", [(0.0, 2.1e6), (-3e-9, 9e-9), (0.0, 7e15), (2e5, 1.4e6)])
def test_all_numbers_of_an_axis_share_one_power(low, high):
    _rec, plot = _draw(lambda: implot.plot_line("a", [0.0, 1.0], [low, high]))
    labels = [text for text in _labels(plot) if text != "0"]
    assert len(labels) >= 2
    powers = {text.partition("×")[2] for text in labels}
    assert len(powers) == 1, labels


def test_a_deep_zoom_tells_its_ticks_apart():
    """At 1000001 to 1000005 every tick read 1e+06."""
    _rec, plot = _draw(lambda: implot.plot_line("a", [0.0, 1.0], [1000001.0, 1000005.0]))
    labels = _labels(plot)
    assert len(labels) >= 3 and len(set(labels)) == len(labels), labels
    assert "1000003" in labels


def test_a_log_axis_over_many_decades_is_all_powers():
    def draw():
        implot.plot_line("a", [0.0, 1.0], [1e-4, 1e7])

    _rec, plot = _draw(draw, setup=lambda: implot.setup_axis_scale(I.AXIS_Y1, I.SCALE_LOG10))
    labels = _labels(plot)
    assert len(labels) >= 3 and all(text.startswith("10") and text[-1] in "⁰¹²³⁴⁵⁶⁷⁸⁹" for text in labels), labels


@pytest.mark.parametrize("values", [[math.nan, math.nan], [math.inf, -math.inf], [0.0, 0.0], [1e308, -1e308],
                                    [5e-324, 0.0]])
def test_labels_of_impossible_ranges_do_not_raise(values):
    _draw(lambda: implot.plot_line("a", [0.0, 1.0], values))


# ---------------------------------------------------------------------------------- legend
def _corner(plot) -> str:
    x0, y0, x1, y1 = plot.items.legend.rect_clamped
    px0, py0, px1, py1 = plot.plot_rect
    return ("N" if y0 + y1 < py0 + py1 else "S") + ("W" if x0 + x1 < px0 + px1 else "E")


@pytest.mark.parametrize("xs, ys, corner", [
    ([0, 1, 2, 3], [9, 3, 1, 0], "NE"),        # a decay: the peak is at the upper left
    ([0, 1, 2, 3], [0, 1, 3, 9], "NW"),
    ([0, 0.5, 2.5, 3], [0, 9, 9, 8.5], "SE"),
])
def test_the_legend_keeps_clear_of_the_data(xs, ys, corner):
    _rec, plot = _draw(lambda: implot.plot_line("curve", xs, ys))
    assert _corner(plot) == corner


def test_bars_and_long_lines_count_for_the_legend_too():
    """A bar fills the corner above its foot; a line of two points covers what lies between."""
    _rec, plot = _draw(lambda: implot.plot_bars("low", [0.0, 1.0, 2.0, 3.0], [9.0, 8.0, 1.0, 1.0]))
    assert _corner(plot) == "NE"
    _rec, plot = _draw(lambda: implot.plot_line("fall", [0.0, 1.0], [1.0, 0.0]))
    assert _corner(plot) == "NE"


def test_a_legend_that_was_given_a_place_stays_there():
    _rec, plot = _draw(lambda: implot.plot_line("curve", [0, 1, 2, 3], [9, 3, 1, 0]),
                       setup=lambda: implot.setup_legend(I.LOCATION_NORTH_WEST))
    assert _corner(plot) == "NW"


def test_the_legend_does_not_jump_about_with_live_data():
    """It moves away from data, not between two corners that are as good."""
    phase = {"k": 0}
    corners = []
    io, storage = emtk.IO(), {}
    io.wall_clock, io.delta_time = False, 0.3
    for k in range(40):
        phase["k"] = k

        def draw():
            xs = [i / 50 for i in range(200)]
            implot.plot_line("live", xs, [math.sin(4 * x + 0.7 * phase["k"]) for x in xs])

        _rec, plot = _draw(draw, frames=1, storage=storage, io=io)
        corners.append(_corner(plot))
    moves = sum(a != b for a, b in zip(corners, corners[1:]))
    assert moves <= 3, corners


def test_a_narrow_plot_shortens_the_legend_and_names_the_swatch():
    def draw():
        implot.plot_line("a curve with a long name", [0, 1, 2, 3], [0, 120, 40, 90])

    rec, _plot = _draw(draw, size=(220.0, 220.0))
    assert any(s.startswith("a c") and s.endswith("…") for s in rec.strings)
    rec, plot = _draw(draw, size=(150.0, 200.0))
    x0, _y0, x1, _y1 = plot.items.legend.rect_clamped
    assert x1 - x0 < 0.67 * (plot.plot_rect[2] - plot.plot_rect[0]) + 1.0
    rec, _plot = _draw(draw, size=(70.0, 60.0))
    assert not any("a c" in s for s in rec.strings)


# ----------------------------------------------------------------------------- small plots
@pytest.mark.parametrize("size", [(60, 60), (90, 90), (120, 120), (160, 200), (220, 90), (90, 220), (20, 20),
                                  (1, 1), (400, 300)])
def test_texts_of_a_small_plot_stay_in_it_and_off_each_other(size):
    def draw():
        implot.plot_line("curve", [0, 1, 2, 3], [0, 120, 40, 90])

    rec, plot = _draw(draw, size=tuple(map(float, size)),
                      setup=lambda: implot.setup_axes("Number of photons (red)", "Transfer efficiency"))
    x0, y0, x1, y1 = plot.frame_rect
    placed = [(t[0], t[1], t[2], t[3], t[5]) for t in rec.texts if t[5].strip()]
    for x, y, w, h, text in placed:
        if any(c.isalpha() for c in text) and size[0] >= 60 and size[1] >= 60:
            assert x >= x0 - 0.5 and x + w <= x1 + 0.5, (text, x, w, plot.frame_rect)
    if min(size) >= 60:     # the data keep a part of the plot, whatever its size
        px0, py0, px1, py1 = plot.plot_rect
        assert px1 - px0 >= 0.25 * size[0] and py1 - py0 >= 0.2 * size[1]
    numbers = sorted((x, w) for x, y, w, h, text in placed if text.replace(".", "").isdigit()
                     and y > plot.plot_rect[3])
    for (a, w, *_), (b, *_rest) in zip(numbers, numbers[1:]):
        assert a + w + 2.0 <= b, "numbers side by side run together"
