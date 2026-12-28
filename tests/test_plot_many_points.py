"""Long data: every kind of plot is drawn in one go, and what lies on one place is drawn once.

An error bar plot of 2000 points took 1.5 s for its first frame and 43 ms for every other one, one of
200 000 minutes.
"""
from __future__ import annotations

import numpy as np
import pytest

from emtk import im, implot, implot_items
from emtk.im_core import IO
from emtk.implot_internal import gp
from emtk.testing import PixelPainter
from emtk.wgpu_host import WgpuRenderer

W, H = 420, 300


def _data(n, seed=5):
    rng = np.random.default_rng(seed)
    x = np.sort(rng.uniform(0.0, 10.0, n))
    return x, 20.0 + 8.0 * np.sin(x) + rng.normal(0.0, 1.5, n)


KINDS = {
    "error bars": lambda x, y, **kw: implot.plot_error_bars("a", x, y, [0.2 + 0.1 * abs(v) for v in y], **kw),
    "error bars across": lambda x, y, **kw: implot.plot_error_bars(
        "a", x, y, [0.05 * abs(v) for v in y], [0.02 * abs(v) for v in y], flags=implot.ERROR_BARS_FLAGS_HORIZONTAL, **kw),
    "stems": lambda x, y, **kw: implot.plot_stems("a", x, y, ref=15.0, **kw),
    "stems across": lambda x, y, **kw: implot.plot_stems("a", x, y, ref=5.0, flags=implot.STEMS_FLAGS_HORIZONTAL, **kw),
    "bars": lambda x, y, **kw: implot.plot_bars("a", x, y, bar_size=0.02, **kw),
    "bars across": lambda x, y, **kw: implot.plot_bars("a", y, x, bar_size=0.02, flags=implot.BARS_FLAGS_HORIZONTAL, **kw),
    "endless lines": lambda x, y, **kw: implot.plot_inf_lines("a", x[::20], **kw),
    "states": lambda x, y, **kw: implot.plot_digital("a", x, [float(v > 24.0) for v in y], **kw),
    "stairs": lambda x, y, **kw: implot.plot_stairs("a", x, y, **kw),
    "filled stairs": lambda x, y, **kw: implot.plot_stairs("a", x, y, flags=implot.STAIRS_FLAGS_SHADED, **kw),
    "area": lambda x, y, **kw: implot.plot_shaded("a", x, y, **kw),
    "band": lambda x, y, **kw: implot.plot_shaded("a", x, y, [v + 2.0 for v in y], **kw),
    "points": lambda x, y, **kw: implot.plot_scatter("a", x, y, **kw),
}


def _draw(painter, draw):
    with im.frame(painter, (0, 0, W, H), io=IO(), storage={}):
        im.begin("w", (0, 0, W, H))
        if implot.begin_plot("##x", (W - 20, H - 20), implot.FLAGS_NO_LEGEND):
            implot.setup_axes_limits(0.5, 9.5, 2.0, 32.0, implot.COND_ALWAYS)   # some of it lies outside
            draw()
            implot.end_plot()
        im.end()
    return painter


def _picture(draw) -> np.ndarray:
    return np.frombuffer(bytes(_draw(PixelPainter(W, H), draw).px), np.uint8).reshape(H, W, 4)[..., :3].astype(int)


@pytest.mark.parametrize("kind", KINDS)
def test_one_call_draws_what_one_call_per_point_drew(monkeypatch, kind):
    x, y = _data(150)
    y[40:44] = np.nan
    at_once = _picture(lambda: KINDS[kind](x, y))
    monkeypatch.setattr(implot_items, "np", None)     # the renderers that go from point to point
    one_by_one = _picture(lambda: KINDS[kind](x.tolist(), y.tolist()))
    assert (one_by_one.max(axis=2) > 90).sum() > 300, "the plot is empty"
    assert np.array_equal(at_once, one_by_one)


@pytest.mark.parametrize("kind", [kind for kind in KINDS if kind not in ("area", "band")])
def test_what_lies_on_one_place_is_drawn_once_and_the_picture_stays(monkeypatch, kind):
    x, y = _data(30_000)
    few_renderer, all_renderer = WgpuRenderer(), WgpuRenderer()
    few = _draw(few_renderer.painter(scale=1.0), lambda: KINDS[kind](x, y)).vertices()
    thin = _picture(lambda: KINDS[kind](x, y))
    monkeypatch.setattr(implot_items, "_THIN_FROM", 10**9)
    every = _draw(all_renderer.painter(scale=1.0), lambda: KINDS[kind](x, y)).vertices()
    full = _picture(lambda: KINDS[kind](x, y))
    # points with a place of their own are all there; so are lines, and bars that were joined before
    least = {"points": 1.0, "error bars": 0.7, "error bars across": 1.0, "endless lines": 1.0}
    assert len(few) <= least.get(kind, 0.6) * len(every), (len(few), len(every))
    assert (np.abs(thin - full).max(axis=2) > 60).mean() < 0.01


@pytest.mark.parametrize("kind", ["area", "band"])
def test_a_dense_area_shows_all_of_its_samples_in_every_column(kind):
    """Pieces narrower than a pixel were seen or not by chance: a band looked torn."""
    x, y = _data(60_000)
    y = np.round(y)
    plot = {}

    def draw():
        KINDS[kind](x, y)
        plot["x"], plot["y"] = (gp.current_plot.axes[a] for a in (implot.AXIS_X1, implot.AXIS_Y1))

    picture = _picture(draw)
    filled = picture[..., 2] > 120
    columns = np.floor(plot["x"].plot_to_pixels_array(x)).astype(int)
    for column in range(60, 380, 7):
        here = y[columns == column]
        top = plot["y"].plot_to_pixels(here.max() + (2.0 if kind == "band" else 0.0))
        low = plot["y"].plot_to_pixels(here.min() if kind == "band" else 2.0)
        inside = filled[max(int(top) + 2, 12):int(low) - 2, column]
        assert len(inside) > 5 and inside.all(), column


def test_states_are_stacked_alike_when_most_samples_lie_beside_the_plot():
    x = np.linspace(0.0, 1000.0, 50_000)
    states = (np.sin(x * 40.0) > 0).astype(float)
    states[-5] = 3.0                                  # far away, and three times as high

    def both():
        implot.plot_digital("low", x, states)
        implot.plot_digital("upper", x, 1.0 - states)

    painter = _draw(WgpuRenderer().painter(scale=1.0), both)
    assert len(painter.vertices()) < 6000
    few = _picture(both)
    original = implot_items._state_changes
    try:
        implot_items._state_changes = lambda points: points
        assert np.array_equal(few, _picture(both))
    finally:
        implot_items._state_changes = original


def test_translucent_points_and_bars_are_all_drawn():
    """How dark a cloud is says how many points lie there."""
    x, y = _data(20_000)
    for kind in ("points", "error bars"):
        name = "marker_fill_color" if kind == "points" else "line_color"
        renderer = WgpuRenderer()
        extra = {"marker_line_color": (0, 0, 0, 0)} if kind == "points" else {}
        painter = _draw(renderer.painter(scale=1.0), lambda: KINDS[kind](x, y, **{name: (90, 160, 255, 40)}, **extra))
        inside = ((x > 0.5) & (x < 9.5) & (y > 2.0) & (y < 32.0)).sum()
        assert len(painter.vertices()) >= 6 * inside


def test_a_width_in_the_place_of_the_count_is_an_error():
    """``plot_bars(label, x, y, 0.5)`` drew nothing and said nothing."""
    x, y = _data(10)
    with pytest.raises(ValueError, match="count is a number of samples, not 0.5"):
        _picture(lambda: implot.plot_bars("a", x, y, 0.5))
    implot._cur.plot = None
    assert _picture(lambda: implot.plot_bars("a", x, y, 10.0, 0.5)).any()


def test_the_shape_cache_does_not_copy_what_was_drawn_before():
    """The cost of a new small shape grew with everything the frame already held."""
    painter = WgpuRenderer().painter(scale=1.0)
    for k in range(4000):
        painter.fill_rect(k, 0, 1, 1, (255, 255, 255, 255))
        painter.fill_triangle((k, 0), (k + 1, 0), (k, 1), (255, 255, 255, 255))
    runs = painter._runs
    painter.polyline([(3.21, 4.0), (10.87, 90.3)], 1.0, (255, 0, 0, 255))
    assert painter._runs is runs and all(count > 0 for _kind, count in runs)
    assert sum(count for _kind, count in runs) > 8000
