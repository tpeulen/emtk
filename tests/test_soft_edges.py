"""Strokes, convex fills and round markers have smooth edges, the same ones on every backend.

A sloping line was a staircase and a round marker a ten-cornered polygon: the pipeline has no
multisampling, and a triangle covers a pixel or it does not. ``emtk.soft_edges`` gives the
vertices the distance to the true edge; ``ui.wgsl`` and ``PixelPainter`` turn it into coverage.
"""
from __future__ import annotations

import math

import numpy as np
import pytest

from emtk import soft_edges
from emtk.painter import fill_circle, fill_convex, line, polyline, stroke_circle
from emtk.quad_painter import QuadPainter
from emtk.testing import PixelPainter

WHITE = (255, 255, 255, 255)


def _picture(draw, w=60, h=60, background=(0, 0, 0, 255)):
    p = PixelPainter(w, h, background=background)
    draw(p)
    return np.frombuffer(bytes(p.px), np.uint8).reshape(h, w, 4)[:, :, 0].astype(float) / 255.0


@pytest.mark.parametrize("angle", [3.0, 17.0, 45.0, 71.0, 101.0])
@pytest.mark.parametrize("width", [1.0, 1.5, 3.0])
def test_a_sloping_line_covers_its_own_area(angle, width):
    c, s = math.cos(math.radians(angle)), math.sin(math.radians(angle))
    got = _picture(lambda p: line(p, 30 - 20 * c, 30 - 20 * s, 30 + 20 * c, 30 + 20 * s, width, WHITE))
    # a ramp of one pixel is not the exact area of a square pixel: at 45 degrees it is 12 % off
    assert got.sum() == pytest.approx(40.0 * width, rel=0.13)
    assert ((got > 0.1) & (got < 0.9)).sum() > 20, "no pixel is partly covered: a staircase"


def test_a_hairline_fades_instead_of_breaking_up():
    got = _picture(lambda p: line(p, 5, 7, 55, 31, 0.4, WHITE))
    columns = got[:, 8:52].sum(axis=0)
    assert columns.min() > 0.25, "the line has gaps"
    assert got.max() < 0.6


def test_upright_and_level_lines_stay_on_whole_pixels():
    """A ruler, a stairs plot and a cross are crisp: no grey pixel beside the line."""
    got = _picture(lambda p: polyline(p, [(5.3, 10.2), (30.3, 10.2), (30.3, 40.2)], 1.0, WHITE))
    assert set(np.unique(got)) <= {0.0, 1.0}


def test_a_corner_has_no_notch_and_is_not_darker():
    half = (255, 255, 255, 128)
    got = _picture(lambda p: polyline(p, [(10.0, 12.0), (30.0, 40.0), (50.0, 12.5)], 6.0, half))
    assert got.max() == pytest.approx(128 / 255.0, abs=0.01), "the segments overlap at the corner"
    # the outer side of the corner is filled out to the mitre
    assert got[42, 30] == pytest.approx(128 / 255.0, abs=0.02)


def test_a_circle_is_round():
    got = _picture(lambda p: fill_circle(p, 30.3, 29.6, 14.0, WHITE))
    assert got.sum() == pytest.approx(math.pi * 14.0 ** 2, rel=0.01)
    ys, xs = np.nonzero(got > 0.5)
    reach = np.hypot(xs + 0.5 - 30.3, ys + 0.5 - 29.6)
    assert reach.max() == pytest.approx(14.0, abs=0.8)


@pytest.mark.parametrize("radius", [4.0, 9.0, 21.0])
def test_a_ring_has_its_width(radius):
    got = _picture(lambda p: stroke_circle(p, 30.0, 30.0, radius, 2.0, WHITE))
    assert got.sum() == pytest.approx(2.0 * math.pi * radius * 2.0, rel=0.06)
    assert got[30, 30] == 0.0


def test_a_polygon_covers_its_area_and_translucent_ones_have_no_seam():
    pts = [(10.2, 12.1), (47.5, 18.3), (40.1, 49.7), (15.8, 44.0)]
    area = 0.5 * abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(pts, pts[1:] + pts[:1])))
    got = _picture(lambda p: fill_convex(p, pts, WHITE))
    assert got.sum() == pytest.approx(area, rel=0.01)
    thin = _picture(lambda p: fill_convex(p, pts, (255, 255, 255, 100)))
    assert thin.max() == pytest.approx(100 / 255.0, abs=0.01)


def test_the_straight_sides_of_a_rounded_box_are_crisp_at_any_position():
    from emtk.drawlist import DrawList

    p = PixelPainter(60, 60)
    DrawList(p).add_rect_filled((10.4, 12.7), (45.4, 40.7), WHITE, 5.0)
    got = np.frombuffer(bytes(p.px), np.uint8).reshape(60, 60, 4)[:, :, 0]
    assert set(np.unique(got[:, 28])) == {0, 255}
    assert set(np.unique(got[26, :])) == {0, 255}


@pytest.mark.parametrize("points", [
    [], [(1.0, 1.0)], [(1.0, 1.0), (1.0, 1.0)], [(float("nan"), 1.0), (3.0, 4.0)],
    [(1.0, 1.0), (float("inf"), 4.0), (5.0, 9.0)], [(1e30, 1e30), (-1e30, 4.0)],
    [(5.0, 5.0), (5.0, 5.0), (5.0, 5.0)], [(0.0, 0.0), (9.0, 9.0), (18.0, 18.0)],
])
@pytest.mark.parametrize("make", [lambda: QuadPainter(scale=1.5), lambda: PixelPainter(40, 40)])
def test_odd_paths_draw_nothing_wrong(points, make):
    for closed in (False, True):
        for width in (0.0, 1.0, 5.0):
            p = make()
            polyline(p, points, width, WHITE, closed)
            fill_convex(p, points, WHITE)
            if isinstance(p, QuadPainter):
                assert np.isfinite(p.vertices()).all()


def test_a_shape_kept_from_an_earlier_frame_is_the_shape_drawn_anew():
    from emtk import quad_painter

    pts = [(3.25, 4.5), (9.75, 11.0), (17.5, 2.25)]
    moved = [(x + 40.0, y + 7.0) for x, y in pts]
    quad_painter._SHAPES.clear()
    fresh = QuadPainter(scale=2.0)
    fresh.polyline(moved, 1.5, (9, 8, 7, 255))
    quad_painter._SHAPES.clear()
    first = QuadPainter(scale=2.0)
    first.polyline(pts, 1.5, WHITE)
    again = QuadPainter(scale=2.0)
    again.push_clip(1.0, 2.0, 90.0, 80.0)
    again.polyline(moved, 1.5, (9, 8, 7, 255))
    np.testing.assert_allclose(again.vertices()[:, :8], fresh.vertices()[:, :8], atol=2e-3)
    assert again.vertices()[0, 8:].tolist() == [2.0, 4.0, 182.0, 164.0]
    assert len(quad_painter._SHAPES) == 1


def test_the_kept_shapes_are_bounded():
    from emtk import quad_painter

    p = QuadPainter()
    for k in range(quad_painter._SHAPES_LIMIT + 50):
        p.polyline([(0.0, 0.0), (3.0 + k * 0.01, 7.0)], 1.0, WHITE)
        p.clear()
    assert len(quad_painter._SHAPES) <= quad_painter._SHAPES_LIMIT


def test_many_round_markers_are_two_triangles_each():
    from emtk import implot_internal as I
    from emtk.implot_items import _MARKER_FILL, _MARKER_LINE

    pts = [(float(k % 50), float(k // 50)) for k in range(1000)]
    p = QuadPainter()
    p.markers(pts, I.MARKER_CIRCLE, _MARKER_FILL[I.MARKER_CIRCLE], _MARKER_LINE[I.MARKER_CIRCLE],
              WHITE, WHITE, 4.0, 1.0)
    assert len(p.vertices()) == 6 * len(pts)


def test_the_shader_reads_what_the_encoder_writes():
    """``coverage`` is the shader's function; its constants are the ones in the WGSL."""
    from emtk.wgsl import load_wgsl

    source = load_wgsl("ui.wgsl")
    for text in ("-uv.y - 8.5 - uv.x", "uv.x - 4.0 * k - 2.0, -uv.y - 3.0", "k / 128.0"):
        assert text in source
    hw = 1.25
    corners, uv = soft_edges.stroke_quads(np.array([[0.0, 0.0]]), np.array([[10.0, 0.0]]), hw)
    d = np.linspace(-hw - 0.5, hw + 0.5, 9)
    v = np.interp(d, (-hw - 0.5, hw + 0.5), sorted((uv[0, 2, 1], uv[0, 0, 1]), reverse=True))
    np.testing.assert_allclose(soft_edges.coverage(np.full(9, hw), v), np.clip(hw + 0.5 - abs(d), 0, 1),
                               atol=1e-9)


def test_a_dense_trace_is_thinned_out_and_shows_the_same():
    from emtk.implot_items import _thin_out

    rng = np.random.default_rng(3)
    n = 200_000
    run = np.column_stack((np.linspace(4.0, 296.0, n), 60.0 + 12.0 * rng.standard_normal(n)))
    run[n // 3, 1] = 5.0  # one sample far off must stay
    thin = _thin_out(run)
    assert len(thin) < 5000
    a = _picture(lambda p: polyline(p, thin, 1.0, WHITE), 300, 120)
    b = _picture(lambda p: polyline(p, run[::1], 1.0, WHITE), 300, 120)
    assert a[5:12].max() > 0.3, "the outlier is gone"
    assert abs(a - b).mean() < 0.02
    back = run[::-1]
    assert _thin_out(back) is back  # a path that goes back is not a trace


@pytest.mark.parametrize("scale", [1.0, 1.25, 1.5, 2.0, 3.0])
def test_a_level_line_has_one_thickness_wherever_it_lies(scale):
    """On a whole coordinate a line covers half of two rows, and rounding drew the second one in
    dashes: under every tab bar and menu bar."""
    def rows(rects):
        return {(float(y), float(h)) for _x, y, _w, h in rects}

    for width in (0.5, 1.0, 2.0):
        thick = {h for at in np.arange(10.0, 12.0, 0.0625) for _y, h in rows(soft_edges.hard_rects(
            np.array([[3.0, at]]) * scale, np.array([[50.0, at]]) * scale, 0.5 * width * scale))}
        assert len(thick) == 1 and min(thick) >= 1.0 and all(h == int(h) for h in thick)
    # rounding of the coordinate does not move the line
    near = [rows(soft_edges.hard_rects(np.array([[3.0, y]]), np.array([[50.0, y]]), 0.5))
            for y in (58.0 - 1e-5, 58.0, 58.0 + 1e-5)]
    assert near[0] == near[1] == near[2]


@pytest.mark.parametrize("scale", [1.0, 1.5, 2.0])
def test_the_painters_put_a_level_line_on_the_same_pixels(scale):
    from emtk.scaled_painter import ScaledPainter

    for y in (20.0, 20.25, 20.5, 20.9):
        path = [(4.0, y), (40.0, y), (40.0, y + 12.0), (52.0, y + 12.0)]
        px = PixelPainter(int(60 * scale), int(60 * scale), background=(0, 0, 0, 255))
        polyline(ScaledPainter(px, scale), path, 1.0, WHITE)
        drawn = np.frombuffer(bytes(px.px), np.uint8).reshape(px.height, px.width, 4)[:, :, 0]
        assert set(np.unique(drawn)) == {0, 255}
        gpu = QuadPainter(scale=scale)
        polyline(gpu, path, 1.0, WHITE)
        v = np.asarray(gpu.vertices()).reshape(-1, 6, 12)[:, :, :2]
        want = np.zeros_like(drawn)
        for quad in v:
            (x0, y0), (x1, y1) = quad.min(axis=0), quad.max(axis=0)
            assert all(c == int(c) for c in (x0, y0, x1, y1)), "a corner between two pixels"
            want[int(y0):int(y1), int(x0):int(x1)] = 255
        assert (want == drawn).all()
