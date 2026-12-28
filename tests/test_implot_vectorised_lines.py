"""Vectorised plot lines draw what the per-point renderers drew, primitive for primitive.

``implot_items`` transformed, culled and clipped every sample of a line in Python and the test
painters filled each segment's quad through ``fill_triangle`` -- 80-100 ms a frame in a fit
window of 2000-channel decays. The numpy renderers and the painters' batched ``polyline`` /
``fill_triangles`` replace that; these pin that nothing they draw changed: the same triangles
(``RecordingPainter``), the same bytes (``PixelPainter``), on linear and log axes, across NaN
gaps, dashes, per-segment colours, loops, stairs, markers, thick lines and clipped segments.
"""
from __future__ import annotations

import math

import numpy as np
import pytest

import emtk
from emtk import implot, implot_items
from emtk.painter import line, polyline_triangles, stroke_segments
from emtk.testing import PixelPainter, RecordingPainter

W, H = 420, 300


@pytest.fixture(autouse=True)
def _clean():
    yield
    implot._cur.plot = None
    implot._cur.pending_popups = []


DASHED = (146, 117, 102, 255)


def _signal(n=400, seed=3):
    rng = np.random.default_rng(seed)
    x = np.linspace(-1.0, 11.0, n)
    y = 5.0 + 4.0 * np.sin(x * 1.7) + rng.normal(0, 0.4, n)
    return x, y


def _scene(kind):
    x, y = _signal()
    gaps = y.copy()
    gaps[50:58] = np.nan
    gaps[0] = np.nan
    gaps[200] = np.nan
    pos = np.abs(y) + 1e-3
    pos[::37] = 0.0  # zero on a log axis: log10(DBL_MIN), far below the frame

    def gui():
        implot.begin_plot("##v", (W - 20, H - 20), implot.FLAGS_NO_LEGEND | implot.FLAGS_NO_TITLE)
        implot.setup_axes(None, None, implot.AXIS_FLAGS_NO_DECORATIONS,
                          implot.AXIS_FLAGS_NO_DECORATIONS)
        if kind == "log":
            implot.setup_axis_scale(implot.AXIS_Y1, implot.SCALE_LOG10)
            implot.setup_axes_limits(0.0, 10.0, 0.05, 20.0, implot.COND_ALWAYS)
        elif kind == "symlog":
            implot.setup_axis_scale(implot.AXIS_X1, implot.SCALE_SYMLOG)
            implot.setup_axes_limits(0.0, 10.0, 0.0, 10.0, implot.COND_ALWAYS)
        else:
            # x range narrower than the data: segments leave the frame on both sides
            implot.setup_axes_limits(0.5, 9.5, 1.0, 9.0, implot.COND_ALWAYS)
        if kind in ("linear", "log", "symlog"):
            implot.plot_line("plain", x, pos if kind == "log" else y, line_weight=1.5)
            implot.plot_line("gaps", x, gaps, line_weight=2.5)
            implot.plot_line("skip", x, gaps + 1.0, flags=implot.LINE_FLAGS_SKIP_NAN)
            implot.plot_line("loop", x[:40], y[:40] - 2.0, flags=implot.LINE_FLAGS_LOOP)
            implot.plot_line("segments", x, y - 1.0, flags=implot.LINE_FLAGS_SEGMENTS)
            implot.plot_line("dashed", x, y + 2.0, dash=(6.0, 3.0), line_color=DASHED)
            implot.plot_line("colours", x[:60], y[:60],
                             line_colors=[(k * 4, 255 - k * 4, 90, 255) for k in range(60)])
            implot.plot_line("translucent", x, y + 0.5, line_color=(255, 200, 0, 120),
                             line_weight=4.0)
            implot.plot_line("markers", x[::9], y[::9] - 3.0, marker=implot.MARKER_CIRCLE,
                             marker_size=3.0)
            implot.plot_scatter("scatter", x[::5], gaps[::5], marker_size=1.8)
            implot.plot_scatter("sized", x[::11], y[::11], marker=implot.MARKER_SQUARE,
                                marker_sizes=np.linspace(1.0, 5.0, len(x[::11])))
            implot.set_next_line_style((250, 250, 250, 255), 3.0)  # the residual zero line
            implot.plot_inf_lines("##zero", np.array([5.0]), flags=implot.INF_LINES_HORIZONTAL)
            implot.plot_inf_lines("##divider", np.array([4.5]), dash=(4.0, 2.0))
        elif kind == "shaded":
            implot.plot_shaded("band", x, y - 1.0, y + 1.5)
            implot.plot_shaded("to zero", x, np.sin(x) * 3.0 + 4.0, yref=2.0,
                               fill_color=(90, 200, 120, 255), fill_alpha=0.4)
            implot.plot_shaded("crossing", x, np.sin(x * 2.0) + 5.0, np.cos(x * 2.0) + 5.0)
            implot.plot_stairs("shaded post", x, y - 3.0, flags=implot.STAIRS_FLAGS_SHADED,
                               fill_alpha=0.5)
            implot.plot_stairs("shaded pre", x, gaps + 2.0,
                               flags=implot.STAIRS_FLAGS_SHADED | implot.STAIRS_FLAGS_PRE_STEP)
            implot.plot_line("shaded line", x, y - 2.0, flags=implot.LINE_FLAGS_SHADED)
        else:
            implot.plot_stairs("post", x, gaps, line_weight=2.0)
            implot.plot_stairs("pre", x, y - 2.0, flags=implot.STAIRS_FLAGS_PRE_STEP)
            implot.plot_stairs("coloured", x[:30], y[:30] + 1.0,
                               line_colors=[(200, k * 8, 30, 255) for k in range(30)])
        implot.end_plot()
    return gui


def _draw(gui, painter):
    with emtk.frame(painter, (0, 0, W, H), io=emtk.IO(), storage={}):
        emtk.begin("w")
        gui()
        emtk.end()
    return painter


def _both(monkeypatch, kind, make):
    vectorised = _draw(_scene(kind), make())
    with monkeypatch.context() as m:
        m.setattr(implot_items, "np", None)  # the per-point renderers, as without numpy
        scalar = _draw(_scene(kind), make())
    return vectorised, scalar


@pytest.mark.parametrize("kind", ["linear", "log", "symlog", "stairs", "shaded"])
def test_the_recorded_primitives_are_the_per_point_renderers(monkeypatch, kind):
    vec, ref = _both(monkeypatch, kind, RecordingPainter)
    assert len(ref.triangles) + len(ref.fills) > 100
    assert vec.triangles == ref.triangles
    assert vec.fills == ref.fills
    assert vec.calls == ref.calls


@pytest.mark.parametrize("kind", ["linear", "log", "symlog", "stairs", "shaded"])
def test_the_pixels_are_the_per_point_renderers(monkeypatch, kind):
    vec, ref = _both(monkeypatch, kind, lambda: PixelPainter(W, H))
    assert bytes(vec.px) == bytes(ref.px)


class _SegmentWatcher(RecordingPainter):
    """A recorder that watches ``fill_triangle``: it must keep seeing every segment."""

    def __init__(self):
        super().__init__()
        self.watched = 0

    def fill_triangle(self, p0, p1, p2, colour):
        self.watched += 1
        super().fill_triangle(p0, p1, p2, colour)


def test_a_subclass_watching_fill_triangle_still_sees_each_segment():
    p = _SegmentWatcher()
    pts = [(0.0, 0.0), (10.0, 5.0), (20.0, 0.0)]
    p.polyline(pts, 2.0, (255, 0, 0, 255))
    ref = RecordingPainter()
    stroke_segments(ref, pts, 2.0, (255, 0, 0, 255))
    assert p.watched == 4 and p.triangles == ref.triangles


def _random_strip(rng, n=300, spread=200.0):
    pts = np.cumsum(rng.normal(0.0, spread / 20.0, (n, 2)), axis=0) + spread
    pts[7] = pts[6]  # a zero-length segment draws nothing
    return pts


@pytest.mark.parametrize("closed", [False, True])
@pytest.mark.parametrize("width", [1.0, 1.5, 3.0, 7.25])
def test_polyline_triangles_are_line_bit_for_bit(closed, width):
    pts = _random_strip(np.random.default_rng(int(width * 4) + closed))
    ref = RecordingPainter()
    stroke_segments(ref, pts, width, (1, 2, 3, 255), closed)
    got = [tuple(map(tuple, t)) for t in polyline_triangles(pts, width, closed).tolist()]
    assert got == [t[:3] for t in ref.triangles]
    rec = RecordingPainter()
    rec.polyline(pts, width, (1, 2, 3, 255), closed)
    assert rec.triangles == ref.triangles and rec.calls == ref.calls


@pytest.mark.parametrize("colour", [(255, 40, 40, 255), (40, 200, 255, 120), (0, 255, 0, 1)])
@pytest.mark.parametrize("clip", [None, (37, 21, 150, 90)])
def test_pixel_painter_batched_triangles_are_its_single_triangles(colour, clip):
    rng = np.random.default_rng(11)
    tris = rng.uniform(-60.0, 260.0, (120, 3, 2))
    tris[:5] *= 0.05  # slivers
    tris[5] = [[10.0, 10.0], [20.0, 20.0], [30.0, 30.0]]  # degenerate: den == 0
    tris[6] = [[-500.0, -500.0], [900.0, -400.0], [100.0, 900.0]]  # bigger than the canvas
    batch, single = PixelPainter(220, 180), PixelPainter(220, 180)
    for p in (batch, single):
        p.fill_rect(0, 0, 220, 90, (30, 60, 90, 255))
        if clip:
            p.push_clip(*clip)
    batch.fill_triangles(tris, colour)
    for p0, p1, p2 in tris.tolist():
        single.fill_triangle(p0, p1, p2, colour)
    assert bytes(batch.px) == bytes(single.px)


def test_a_huge_triangle_is_rasterised_in_bounded_chunks(monkeypatch):
    monkeypatch.setattr(PixelPainter, "_RASTER_CHUNK", 1000)
    tri = [[(-5.0, 3.0), (310.0, 40.0), (120.0, 230.0)]]
    batch, single = PixelPainter(300, 220), PixelPainter(300, 220)
    batch.fill_triangles(tri, (200, 100, 50, 160))
    single.fill_triangle(*tri[0], (200, 100, 50, 160))
    assert bytes(batch.px) == bytes(single.px)


def test_an_upright_or_level_pixel_painter_polyline_is_one_rectangle_per_segment():
    """A path without a slope is drawn on whole pixels (where: test_soft_edges)."""
    from emtk.soft_edges import hard_rects, segments_of

    rng = np.random.default_rng(5)
    steps = rng.uniform(-20.0, 20.0, 40)
    pts = np.array([(110.0, 100.0)] + [(d, 0.0) if k % 2 else (0.0, d) for k, d in enumerate(steps)])
    pts = np.cumsum(pts, axis=0)
    for colour in ((255, 255, 255, 255), (255, 128, 0, 100)):
        batch, ref = PixelPainter(260, 240), PixelPainter(260, 240)
        batch.polyline(pts, 2.5, colour)
        for x, y, w, h in hard_rects(*segments_of(pts), 1.25).tolist():
            ref.fill_rect(x, y, w, h, colour)
        assert bytes(batch.px) == bytes(ref.px)


def test_a_non_finite_triangle_is_skipped_not_raised():
    p = PixelPainter(40, 40)
    p.fill_triangles([[(0.0, 0.0), (math.inf, 5.0), (5.0, 5.0)],
                      [(1.0, 1.0), (30.0, 2.0), (2.0, 30.0)]], (255, 0, 0, 255))
    ref = PixelPainter(40, 40)
    ref.fill_triangle((1.0, 1.0), (30.0, 2.0), (2.0, 30.0), (255, 0, 0, 255))
    assert bytes(p.px) == bytes(ref.px)


def test_runs_break_at_nan_and_skip_nan_steps_over_it():
    class Runs(RecordingPainter):
        def __init__(self):
            super().__init__()
            self.runs = []

        def polyline(self, points, width, colour, closed=False):
            if isinstance(points, np.ndarray):  # the trace; the frame's own marks are lists
                self.runs.append(len(points))

    xs = np.arange(10.0)
    ys = np.array([1, 2, np.nan, 4, 5, 6, np.nan, np.nan, 9, 8], dtype=float)

    def gui(flags):
        def draw():
            implot.begin_plot("##r", (300, 200))
            implot.setup_axes_limits(-1, 10, 0, 10, implot.COND_ALWAYS)
            implot.plot_line("l", xs, ys, flags=flags)
            implot.end_plot()
        return draw

    assert _draw(gui(0), Runs()).runs == [2, 3, 2]
    # skipping: each gap is bridged from the last sample before it, and the run breaks where
    # the scalar renderer's did (at the NaN itself)
    assert _draw(gui(implot.LINE_FLAGS_SKIP_NAN), Runs()).runs == [2, 4, 3]


def test_axis_transform_array_is_the_scalar_one():
    from emtk import implot_internal as I

    ax = I.Axis()
    ax.pixel_min, ax.scale_to_pixel = 12.5, -3.25
    ax.range_min, ax.range_max = 1e-3, 1e4
    values = np.concatenate(([0.0, -1.0, np.nan, np.inf], np.geomspace(1e-5, 1e6, 97)))
    for forward in (None, I.transform_forward_log10, I.transform_forward_symlog,
                    I.transform_forward_logit):
        ax.transform_forward = forward
        ax.scale_min, ax.scale_max = (-3.0, 4.0) if forward else (0.0, 0.0)
        got = ax.plot_to_pixels_array(values)
        want = np.array([ax.plot_to_pixels(v) for v in values.tolist()])
        assert np.array_equal(got, want, equal_nan=True)


@pytest.mark.parametrize("wrap", ["offset", "scaled"])
def test_wrapping_painters_move_an_array_as_they_move_the_tuples(wrap):
    from emtk.offset_painter import OffsetPainter
    from emtk.scaled_painter import ScaledPainter

    pts = _random_strip(np.random.default_rng(9), n=60, spread=50.0)
    tris = polyline_triangles(pts, 2.0)
    outs = []
    for vertices, triangles in ((pts, tris), (pts.tolist(), tris.tolist())):
        inner = PixelPainter(140, 140)
        p = OffsetPainter(inner, 3.25, -7.5) if wrap == "offset" else ScaledPainter(inner, 1.75)
        p.polyline(vertices, 2.0, (200, 9, 9, 255))
        p.fill_triangles(triangles[::3], (8, 200, 8, 128))
        outs.append(bytes(inner.px))
    assert outs[0] == outs[1]


def _same_strokes(got, want):
    """The same vertices. A small shape is kept to a thousandth of a pixel, and where one run
    of a trace goes on from the end of another the batch closes the corner between them."""
    assert got.shape == want.shape
    off = np.abs(got - want).max(axis=1)
    assert (off < 0.005).mean() > 0.96
    assert off.max() < 1.0


@pytest.mark.parametrize("kind", ["linear", "log", "stairs", "shaded"])
@pytest.mark.parametrize("scale", [1.0, 1.25])
def test_the_gpu_vertices_are_the_per_point_renderers(monkeypatch, kind, scale):
    from emtk.quad_painter import QuadPainter

    vec, ref = _both(monkeypatch, kind, lambda: QuadPainter(scale=scale))
    got, want = vec.vertices(), ref.vertices()
    dashed = np.zeros(len(want), dtype=bool)
    if kind in ("linear", "log"):
        dashed = (np.abs(want[:, 4:8] - np.array(DASHED) / 255.0) < 0.003).all(axis=1)
        assert dashed.sum() > 1000
        # a dash that goes round a bend of the curve is one stroke with a closed corner
        off = np.abs(got[dashed, :2] - want[dashed, :2]).max(axis=1)
        assert (off < 0.005).mean() > 0.65 and off.max() < 3.0
    _same_strokes(got[~dashed], want[~dashed])


@pytest.mark.parametrize("colour", [(255, 40, 40, 255), (40, 200, 255, 120), (3, 3, 3, 0)])
@pytest.mark.parametrize("clip", [None, (37, 21, 150, 90)])
def test_batched_rects_are_single_rects(colour, clip):
    from emtk.quad_painter import QuadPainter

    rng = np.random.default_rng(4)
    rects = np.column_stack((rng.uniform(-40, 220, 300), rng.uniform(-40, 200, 300),
                             rng.uniform(-3, 60, 300), rng.uniform(-3, 40, 300)))
    rects[:4, 2:] = rng.uniform(0.0, 0.9, (4, 2))  # thinner than a pixel
    batch, single = PixelPainter(220, 180), PixelPainter(220, 180)
    rec_b, rec_s = RecordingPainter(), RecordingPainter()
    quad_b, quad_s = QuadPainter(scale=1.5), QuadPainter(scale=1.5)
    for p in (batch, single):
        p.fill_rect(0, 0, 220, 90, (30, 60, 90, 255))
    for p in (batch, single, quad_b, quad_s):
        if clip:
            p.push_clip(*clip)
    for p in (batch, rec_b, quad_b):
        p.fill_rects(rects, colour)
    for p in (single, rec_s, quad_s):
        for x, y, w, h in rects.tolist():
            p.fill_rect(x, y, w, h, colour)
    assert bytes(batch.px) == bytes(single.px)
    assert rec_b.fills == rec_s.fills and rec_b.calls == rec_s.calls
    assert np.array_equal(quad_b.vertices(), quad_s.vertices())


def test_gpu_triangle_batch_is_its_single_triangles_at_any_scale():
    from emtk.quad_painter import QuadPainter

    tris = np.random.default_rng(2).uniform(0, 300, (50, 3, 2))
    batch, single = QuadPainter(scale=1.25), QuadPainter(scale=1.25)
    batch.fill_triangles(tris, (1, 2, 3, 255))
    for p0, p1, p2 in tris.tolist():
        single.fill_triangle(tuple(p0), tuple(p1), tuple(p2), (1, 2, 3, 255))
    assert np.array_equal(batch.vertices(), single.vertices())


def test_a_trace_broken_into_many_runs_is_one_vertex_block():
    """An anisotropy curve over sparse bins breaks into hundreds of runs: the GPU painter
    takes them in one call, and draws the triangles a polyline per run draws."""
    from emtk.quad_painter import QuadPainter

    x = np.linspace(0.0, 10.0, 2000)
    y = np.sin(x * 3.0) * 4.0 + 5.0
    y[::4] = np.nan                       # ~500 runs of three points

    def gui():
        implot.begin_plot("##runs", (W - 20, H - 20), implot.FLAGS_NO_LEGEND | implot.FLAGS_NO_TITLE)
        implot.setup_axes_limits(0.0, 10.0, 0.0, 10.0, implot.COND_ALWAYS)
        implot.plot_line("r(t)", x, y)
        implot.end_plot()

    class Counting(QuadPainter):
        def __init__(self, **kw):
            super().__init__(**kw)
            self.single = self.batched = 0

        def polyline(self, points, *a, **k):
            self.single += len(points) > 2  # a line of the frame has two
            return super().polyline(points, *a, **k)

        def polylines(self, runs, *a, **k):
            self.batched += 1
            return super().polylines(runs, *a, **k)

    batched = _draw(gui, Counting())
    assert batched.batched == 1 and batched.single == 0

    class PerRun(QuadPainter):
        polylines = None

    per_run = _draw(gui, PerRun())
    _same_strokes(batched.vertices(), per_run.vertices())
