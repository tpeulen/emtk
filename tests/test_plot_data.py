"""Missing, infinite and unusual samples in every kind of plot: a gap, or an error that says what is wrong."""
from __future__ import annotations

import warnings

import numpy as np
import pytest

from emtk import im, implot
from emtk.im_core import IO
from emtk.wgpu_host import WgpuRenderer

NAN, INF = float("nan"), float("inf")
RAMP = np.arange(20.0)
DATA = {
    "empty": [], "empty array": np.array([]), "one": [3.0], "one nan": [NAN], "all nan": np.full(20, NAN),
    "some nan": np.where(RAMP % 3, RAMP, NAN), "nan first": np.r_[NAN, RAMP], "inf": np.array([1.0, INF, 2.0, -INF, 3.0]),
    "huge": np.array([1e308, -1e308, 1e-308, 0.0]), "huge positive": np.array([1e308, 1e308, 5.0]), "constant": np.full(20, 7.0),
    "zeros": np.zeros(20), "negative": -np.arange(1.0, 20), "bool": RAMP % 2 == 0, "int8": np.arange(20, dtype=np.int8),
    "uint64": np.array([0, 2**64 - 1, 5], dtype=np.uint64), "tuple": (1, 2, 3), "strided": np.arange(40.0)[::2],
    "masked": np.ma.masked_greater(RAMP, 10), "None": [1.0, None, 2.0],
}
KINDS = {
    "line": lambda d: implot.plot_line("s", d, d), "scatter": lambda d: implot.plot_scatter("s", d, d),
    "stairs": lambda d: implot.plot_stairs("s", d, d), "shaded": lambda d: implot.plot_shaded("s", d, d),
    "bars": lambda d: implot.plot_bars("s", d, ys=d), "stems": lambda d: implot.plot_stems("s", d, d),
    "error bars": lambda d: implot.plot_error_bars("s", d, d, d), "inf lines": lambda d: implot.plot_inf_lines("s", d),
    "histogram": lambda d: implot.plot_histogram("s", d), "histogram 2d": lambda d: implot.plot_histogram_2d("s", d, d),
    "scott": lambda d: implot.plot_histogram("s", d, bins=implot.BIN_SCOTT),
    "heatmap": lambda d: implot.plot_heatmap("s", d, 1, len(d)), "digital": lambda d: implot.plot_digital("s", d, d),
    "pie": lambda d: implot.plot_pie_chart([str(i) for i in range(len(d))], d),
}


def _draw(renderer, plot, log=False, frames=2):
    io, storage = IO(), {}
    for _ in range(frames):
        painter = renderer.painter(scale=2.0)
        with im.frame(painter, (0, 0, 400, 300), io=io, storage=storage):
            im.begin("w")
            assert implot.begin_plot("P", (380, 260))
            if log:
                implot.setup_axis_scale(implot.AXIS_X1, implot.SCALE_LOG10)
                implot.setup_axis_scale(implot.AXIS_Y1, implot.SCALE_LOG10)
            plot()
            implot.end_plot()
            im.end()
        vertices = painter.vertices()
        assert np.isfinite(vertices).all()
    return vertices


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("log", [False, True], ids=["linear", "log"])
def test_no_data_break_a_plot(kind, log):
    renderer = WgpuRenderer()
    for name, data in DATA.items():
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            try:
                _draw(renderer, lambda data=data: KINDS[kind](data), log)
            except Exception as error:
                raise AssertionError(f"{kind} of {name!r}: {type(error).__name__}: {error}") from error


def test_what_is_no_row_of_numbers_is_named():
    with pytest.raises(ValueError, match=r"not an array of shape \(4, 5\)"):
        _draw(WgpuRenderer(), lambda: KINDS["line"](np.ones((4, 5))))
    with pytest.raises(ValueError, match="not str 'abc'"):
        _draw(WgpuRenderer(), lambda: KINDS["line"](["abc", "d"]))


def _colours(vertices) -> set:
    return {tuple(c) for c in np.round(vertices[:, 4:8], 3).tolist()}


def test_a_missing_first_cell_leaves_the_others_their_colours():
    """The scale was taken over NaN, and the whole map had one colour."""
    values = np.arange(16.0)
    seen = {}
    for name, data in (("whole", values), ("first missing", np.r_[NAN, values[1:]])):
        seen[name] = _colours(_draw(WgpuRenderer(), lambda data=data: implot.plot_heatmap("m", data, 4, 4, label_fmt=None)))
    assert len(seen["first missing"]) >= len(seen["whole"]) - 1


def test_a_map_with_many_cells_draws_no_numbers():
    """400 x 500 numbers over each other took three seconds of every frame."""
    small, large = (_draw(WgpuRenderer(), lambda n=n: implot.plot_heatmap("m", np.arange(float(n * n)), n, n, label_fmt="%.1f"))
                    for n in (4, 60))
    bare = _draw(WgpuRenderer(), lambda: implot.plot_heatmap("m", np.arange(3600.0), 60, 60, label_fmt=None))
    assert len(large) == len(bare), "numbers without room are not drawn"
    assert len(small) > len(_draw(WgpuRenderer(), lambda: implot.plot_heatmap("m", np.arange(16.0), 4, 4, label_fmt=None)))
