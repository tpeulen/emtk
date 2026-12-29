"""What the plot's menu saves is the plot on the screen: scales, bars, error bars, maps, every text."""
from __future__ import annotations

import io
import re
import xml.etree.ElementTree as ET

import numpy as np
import pytest

from emtk import im, implot, implot_internal
from emtk.im_core import IO
from emtk.testing import PixelPainter

T = np.linspace(0.0, 25.0, 200)
DECAY = 1e4 * np.exp(-T / 4.0) + 5.0


def _setup_log():
    implot.setup_axes("t / ns", "counts <raw> & sum")
    implot.setup_axis_scale(implot.AXIS_Y1, implot.SCALE_LOG10)


def _decay():
    _setup_log()
    implot.plot_line("IRF & decay <1>", T, DECAY)
    implot.plot_error_bars("noise", T[::20], DECAY[::20], np.sqrt(DECAY[::20]))


def _run(body, frames=3, capture=True, mouse=(-1.0, -1.0), title="A < B & C"):
    window, storage, got = IO(), {}, []
    plot = None
    for frame in range(frames):
        painter = PixelPainter(420, 320)
        window.mouse_pos = mouse
        with im.frame(painter, (0, 0, 420, 320), io=window, storage=storage):
            im.begin("w")
            if implot.begin_plot(title, (400, 300)):
                plot = implot_internal.gp.current_plot
                body()
                if capture and frame == frames - 1:
                    implot.capture_plot(got.append)
                implot.end_plot()
            im.end()
    return painter, plot, (got[0] if got else None)


def _shapes(svg: str, name: str) -> list:
    return [node for node in ET.fromstring(svg.encode("utf-8")).iter() if node.tag.endswith("}" + name)]


def test_the_svg_is_the_plot_on_a_log_axis_with_error_bars():
    _painter, plot, drawing = _run(_decay)
    svg = drawing.svg()
    texts = "".join("".join(node.itertext()) for node in _shapes(svg, "text"))
    assert "A < B & C" in texts and "counts <raw> & sum" in texts and "IRF & decay <1>" in texts
    x0, y0 = plot.frame_rect[:2]
    points = np.array(max((node.get("points") or node.get("d") for node in ET.fromstring(svg.encode("utf-8")).iter()
                           if node.get("points") or node.get("d")), key=len).replace("M", " ").replace("L", " ")
                      .replace("Z", " ").replace(",", " ").split(), dtype=float).reshape(-1, 2)
    axis = plot.axes[implot.AXIS_Y1]
    # half way in time the curve is half way in height, not at the bottom as on a linear axis
    near = points[np.argmin(np.abs(points[:, 0] - (plot.axes[implot.AXIS_X1].plot_to_pixels(12.5) - x0)))]
    assert near[1] == pytest.approx(axis.plot_to_pixels(np.interp(12.5, T, DECAY)) - y0, abs=2.0)


def test_the_picture_is_the_window_s_picture():
    painter, plot, drawing = _run(_decay)
    window = np.frombuffer(bytes(painter.px), np.uint8).reshape(320, 420, 4)
    x0, y0, x1, y1 = (round(v) for v in plot.frame_rect)
    again = PixelPainter(x1 - x0, y1 - y0, background=drawing.background)
    drawing.draw(again)
    copy = np.frombuffer(bytes(again.px), np.uint8).reshape(y1 - y0, x1 - x0, 4)
    off = np.abs(window[y0:y1, x0:x1, :3].astype(int) - copy[..., :3]).max(axis=2) > 40
    off[:40, -40:] = off[-40:, :40] = False             # the button for the automatic range is no part of the plot
    assert off.mean() < 0.01, f"{off.mean():.1%} of the pixels differ"


@pytest.mark.parametrize("draw, least", [
    (lambda: implot.plot_bars("b", [3.0, 1.0, 2.0]), 3),
    (lambda: implot.plot_heatmap("m", np.arange(12.0), 3, 4, label_fmt=None), 1),
    (lambda: implot.plot_pie_chart(["a", "b"], [1.0, 2.0]), 2),
    (lambda: implot.plot_shaded("s", T, DECAY), 1)], ids=["bars", "map", "pie", "shaded"])
def test_every_kind_of_plot_is_exported(draw, least):
    def nothing():
        implot.setup_axes_limits(0, 4, 0, 4)

    def something():
        nothing()
        draw()

    def count(body):
        svg = _run(body)[2].svg()
        return sum(len(_shapes(svg, name)) for name in ("path", "polygon", "rect", "image", "polyline"))

    assert count(something) >= count(nothing) + least


def test_the_png_has_twice_the_pixels():
    Image = pytest.importorskip("PIL.Image")
    _painter, plot, drawing = _run(_decay)
    width, height = drawing.size
    assert Image.open(io.BytesIO(drawing.png())).size == (round(2 * width), round(2 * height))


def test_the_pointer_is_not_in_the_picture():
    away = _run(_decay)[2].svg()
    over = _run(_decay, mouse=(200.0, 150.0))[2].svg()
    assert len(_shapes(over, "text")) == len(_shapes(away, "text"))


def test_a_plot_is_drawn_the_same_while_it_is_recorded():
    recorded, plain = _run(_decay)[0], _run(_decay, capture=False)[0]
    a, b = (np.frombuffer(bytes(p.px), np.uint8).astype(int) for p in (recorded, plain))
    assert (np.abs(a - b) > 40).mean() < 0.005


def test_the_simple_export_knows_the_log_axis_and_any_text():
    _painter, plot, _drawing = _run(_decay, capture=False)
    svg = implot.export_plot_svg(plot)
    ET.fromstring(svg)                                   # "<raw> & sum" was no XML
    line = np.array([[float(v) for v in pair.split(",")] for pair in re.search(r'points="([^"]+)"', svg).group(1).split()])
    slopes = np.diff(line[:60, 1]) / np.diff(line[:60, 0])
    assert np.ptp(slopes) < 0.4 * abs(slopes.mean()), "an exponential is a straight line on a log axis"


@pytest.mark.parametrize("flags, lines", [(0, 2), (implot.LINE_FLAGS_SKIP_NAN, 1)], ids=["gap", "skipped"])
def test_a_missing_value_ends_a_line_in_the_file_as_on_the_screen(flags, lines):
    y = np.array([1.0, 2.0, np.nan, 2.0, 3.0])
    plot = _run(lambda: implot.plot_line("a", np.arange(5.0), y, flags=flags))[1]
    drawn = [node.get("points").split() for node in _shapes(implot.export_plot_svg(plot), "polyline")]
    assert len(drawn) == lines and sum(map(len, drawn)) == 4
