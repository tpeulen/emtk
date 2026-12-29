"""Boxes in the look of the theme: square ones are the painter's own, round ones keep their bounds."""
from __future__ import annotations

import numpy as np
import pytest

from emtk import boxes, style, theme
from emtk.testing import PixelPainter, RecordingPainter

INK, PAPER = (255, 255, 255, 255), (0, 0, 0, 255)


@pytest.fixture(params=["dark", "light"])
def round_look(request):
    theme.apply_theme(request.param)


def _drawn(draw, size=60):
    painter = PixelPainter(size, size, background=PAPER)
    draw(painter)
    return np.frombuffer(bytes(painter.px), np.uint8).reshape(size, size, 4)[..., 0].astype(int)


def test_a_square_look_draws_as_the_painter_does():
    ours, plain = RecordingPainter(), RecordingPainter()
    boxes.fill(ours, 1, 2, 30, 10, INK, "frame_rounding")
    boxes.frame(ours, 1, 2, 30, 10, INK, PAPER)
    boxes.row(ours, 1, 2, 30, 10, INK)
    boxes.popup(ours, 1, 2, 30, 10, INK, PAPER)
    boxes.part(ours, 0, 0, 40, 10, 0.25, 0.5, INK)
    plain.fill_rect(1, 2, 30, 10, INK)
    plain.stroke_rect(1, 2, 30, 10, INK, PAPER)
    plain.fill_rect(1, 2, 30, 10, INK)
    plain.stroke_rect(1, 2, 30, 10, INK, PAPER)
    plain.fill_rect(10, 0, 10, 10, INK)
    assert ours.calls == plain.calls


def test_a_round_box_stays_in_its_bounds_and_loses_only_its_corners():
    ink = _drawn(lambda p: boxes.fill(p, 10, 10, 40, 30, INK, 8.0))
    rows, columns = np.nonzero(ink > 128)
    assert (columns.min(), columns.max(), rows.min(), rows.max()) == (10, 49, 10, 39)
    for y, x in ((10, 10), (10, 49), (39, 10), (39, 49)):
        assert ink[y, x] < 40, "the corner is cut"
    assert ink[25, 10] > 200 and ink[10, 30] > 200, "the sides reach the edge"
    missing = 40 * 30 - ink[10:40, 10:50].sum() / 255.0
    assert missing == pytest.approx((4.0 - np.pi) * 8.0**2, abs=6.0)


@pytest.mark.parametrize("corners, cut", [(boxes.TOP, {(10, 10), (10, 49)}), (boxes.BOTTOM, {(39, 10), (39, 49)}),
                                          (boxes.LEFT, {(10, 10), (39, 10)}), (boxes.RIGHT, {(10, 49), (39, 49)})])
def test_only_the_named_corners_are_round(corners, cut):
    ink = _drawn(lambda p: boxes.fill(p, 10, 10, 40, 30, INK, 8.0, corners))
    assert {(y, x) for y in (10, 39) for x in (10, 49) if ink[y, x] < 40} == cut


def test_a_radius_larger_than_the_box_gives_a_pill():
    points = np.array(boxes.rounded_points(0.0, 0.0, 40.0, 10.0, 99.0))
    assert points.min() == 0.0 and tuple(points.max(axis=0)) == (40.0, 10.0)


def test_an_outline_lies_inside_the_box():
    ink = _drawn(lambda p: boxes.outline(p, 10, 10, 40, 30, INK, 6.0, 2.0))
    rows, columns = np.nonzero(ink > 60)
    assert (columns.min(), columns.max(), rows.min(), rows.max()) == (10, 49, 10, 39)
    assert ink[25, 30] == 0, "hollow"


def test_the_filled_share_of_a_bar_has_the_corners_of_the_field(round_look):
    def ink(share):
        return _drawn(lambda p: boxes.part(p, 10, 10, 40, 20, 0.0, share, INK))

    half, full = ink(0.5), ink(1.0)
    assert half[10, 10] < 100 and full[10, 10] < 100 and full[10, 49] < 100, "a corner of two pixels"
    assert half[10, 29] > 200 and half[20, 31] == 0, "a straight end inside the field"
    assert not ink(0.0).any()


def test_the_soft_shadow_adds_up_to_the_colour_of_the_theme(round_look):
    painter = PixelPainter(80, 80, background=(255, 255, 255, 255))
    boxes.shadow(painter, 20, 20, 40, 40, 6.0)
    seen = np.frombuffer(bytes(painter.px), np.uint8).reshape(80, 80, 4)[..., 0].astype(int)
    alpha = style.SHADOW[3] / 255.0
    assert seen[40, 40] == pytest.approx(255 * (1.0 - alpha), abs=6)
    beside = seen[40, 60:75]
    assert (np.diff(beside) >= 0).all() and beside[-1] == 255, "it fades to nothing"
    fades = beside[beside > beside[0] + 1]
    assert 255 - fades.min() > 10 and 255 - beside[beside < 255].max() <= 4, "no step where it ends"


def test_a_field_is_outlined_when_the_theme_says_so_or_the_colour_does():
    def strokes(edge):
        painter = PixelPainter(60, 60, background=PAPER)
        plain = PixelPainter(60, 60, background=PAPER)
        boxes.fill(plain, 5, 5, 40, 20, style.FRAME_BG, "frame_rounding")
        boxes.frame(painter, 5, 5, 40, 20, edge, style.FRAME_BG)
        return bytes(painter.px) != bytes(plain.px)

    theme.apply_theme("dark")
    assert not strokes(style.BORDER), "quiet: a dark field needs no edge"
    assert strokes(style.NAV_CURSOR), "the field with the keyboard has one"
    theme.apply_theme("light")
    assert strokes(style.BORDER)
