"""The boxes a look is made of: fields, buttons, rows, cards, menus and their shadows.

Every control that draws a box with a painter draws it here, so that the corners, the outline and
the shadow are the theme's (:data:`emtk.style.METRICS`, :mod:`emtk.theme`) in all of them. With
square corners the calls are the painter's plain rectangles.

The corner arguments are :class:`emtk.flags.DrawFlags`.
"""
from __future__ import annotations

import math
from functools import lru_cache

from . import style as _style
from .painter import fill_convex, line, polyline

__all__ = ["ALL", "BOTTOM", "LEFT", "RIGHT", "TOP", "area", "corner", "fill", "frame", "grip", "outline", "part",
           "popup", "row", "rounded_points", "scroll_bar", "shadow"]

#: How near the pointer comes to a scroll bar before it has its full width, in pixels.
SCROLL_NEAR = 14.0

_TL, _TR, _BL, _BR, _NONE = 1 << 4, 1 << 5, 1 << 6, 1 << 7, 1 << 8
TOP, BOTTOM, LEFT, RIGHT = _TL | _TR, _BL | _BR, _TL | _BL, _TR | _BR
ALL = TOP | BOTTOM


def corner(most: float, measure: str = "frame_rounding") -> float:
    """The corner radius of a small thing drawn on another -- the ground of inline code, a button
    in a title bar, a note on a plot: that of the theme, *most* at the most. A theme with square
    corners leaves such a thing its *most*."""
    rounding = _style.METRICS[measure]
    return min(most, rounding) if rounding > 0.0 else most


@lru_cache(maxsize=64)
def _arc(steps: int) -> tuple[tuple[float, float], ...]:
    """A quarter turn from the left to the top, as unit offsets from the arc's centre."""
    return tuple((-math.cos(0.5 * math.pi * i / steps), -math.sin(0.5 * math.pi * i / steps))
                 for i in range(steps + 1))


def rounded_points(x: float, y: float, w: float, h: float, rounding: float,
                   corners: int = ALL) -> list[tuple[float, float]]:
    """The outline of a box with round corners, clockwise from the left end of the top-left one."""
    r = max(0.0, min(float(rounding), w * 0.5, h * 0.5))
    x1, y1 = x + w, y + h
    if r <= 0.0:
        return [(x, y), (x1, y), (x1, y1), (x, y1)]
    arc = _arc(max(3, min(12, int(r) + 1)))
    points: list[tuple[float, float]] = []
    points += [(x + r + a * r, y + r + b * r) for a, b in arc] if corners & _TL else [(x, y)]
    points += [(x1 - r - b * r, y + r + a * r) for a, b in arc] if corners & _TR else [(x1, y)]
    points += [(x1 - r - a * r, y1 - r - b * r) for a, b in arc] if corners & _BR else [(x1, y1)]
    points += [(x + r + b * r, y1 - r - a * r) for a, b in arc] if corners & _BL else [(x, y1)]
    return points


def _square(p, x, y, w, h, edge, inside, width: float) -> None:
    """The painter's outlined rectangle; *width* is named only when it is not the usual one."""
    if width == 1.0:
        p.stroke_rect(x, y, w, h, edge, inside)
    else:
        p.stroke_rect(x, y, w, h, edge, inside, width=width)


def fill(p, x, y, w, h, colour, rounding: float | str = 0.0, corners: int = ALL) -> None:
    """A filled box. *rounding* is a radius or the name of one in :data:`emtk.style.METRICS`."""
    if isinstance(rounding, str):
        rounding = _style.METRICS[rounding]
    if rounding <= 0.0 or not corners & ALL:
        p.fill_rect(x, y, w, h, colour)
    elif w > 0.0 and h > 0.0:
        fill_convex(p, rounded_points(x, y, w, h, rounding, corners), colour)


def outline(p, x, y, w, h, colour, rounding: float | str = 0.0, width: float = 1.0,
            corners: int = ALL) -> None:
    """The outline of a box, *width* wide, inside its bounds."""
    if isinstance(rounding, str):
        rounding = _style.METRICS[rounding]
    if rounding <= 0.0 or not corners & ALL:
        if width == 1.0:
            p.stroke_rect(x, y, w, h, colour)
        else:
            p.stroke_rect(x, y, w, h, colour, width=width)
    elif w > width and h > width:
        half = width * 0.5
        polyline(p, rounded_points(x + half, y + half, w - width, h - width,
                                   max(rounding - half, 0.5), corners), width, colour, True)


def frame(p, x, y, w, h, edge, inside=None, *, rounding: float | str = "frame_rounding",
          width: float = 1.0, corners: int = ALL) -> None:
    """A field, a button or a list: a box with the outline the theme gives to fields.

    A theme with square corners outlines every such box; one with round corners only when it has
    an outline (``frame_border_size``), or when *edge* is not the plain ``BORDER`` -- the outline
    of the field that has the keyboard, say.
    """
    if isinstance(rounding, str):
        rounding = _style.METRICS[rounding]
    if rounding <= 0.0:
        if inside is None:
            outline(p, x, y, w, h, edge, 0.0, width)
        else:
            _square(p, x, y, w, h, edge, inside, width)
        return
    if inside is not None:
        fill(p, x, y, w, h, inside, rounding, corners)
    if _style.FRAME_BORDER_SIZE > 0.0 or tuple(edge) != tuple(_style.BORDER):
        outline(p, x, y, w, h, edge, rounding, width, corners)


def area(p, x, y, w, h, edge, inside=None) -> None:
    """What lies in another surface: a list, a table, a tool bar. Its tone sets it off; it has an outline
    only in a theme with ``area_border``."""
    width = _style.METRICS["area_border"]
    if width <= 0.0:
        if inside is not None:
            p.fill_rect(x, y, w, h, inside)
    elif inside is None:
        outline(p, x, y, w, h, edge, 0.0, width)
    else:
        _square(p, x, y, w, h, edge, inside, width)


def scroll_bar(p, x, y, w, h, start: float, span: float, held: bool, thumb, hot, track,
               across: bool = False) -> None:
    """A scroll bar in the box: its thumb from *start*, *span* long, along the box.

    It is ``scrollbar_rest`` wide and has no track until the pointer is near or it is *held*.
    """
    from . import im_core  # noqa: PLC0415 - this module is below it

    context = im_core._CURRENT
    near, over = True, False
    if context is not None:
        mx, my = context.io.mouse_pos
        near = x - SCROLL_NEAR <= mx <= x + w + SCROLL_NEAR and y - SCROLL_NEAR <= my <= y + h + SCROLL_NEAR
        along = mx - x if across else my - y
        over = x <= mx <= x + w and y <= my <= y + h and start <= along <= start + span
    side = h if across else w
    if near or held:
        if len(track) < 4 or track[3] > 0:
            fill(p, x, y, w, h, track, "frame_rounding")
        width = max(side - 2.0, 1.0)
    else:
        width = min(_style.METRICS["scrollbar_rest"], max(side - 2.0, 1.0))
    colour = hot if held or over else thumb
    at = side - 1.0 - width         # it stays at the outer edge
    if across:
        fill(p, x + start, y + at, span, width, colour, "frame_rounding")
    else:
        fill(p, x + at, y + start, width, span, colour, "frame_rounding")


def row(p, x, y, w, h, colour) -> None:
    """The bar behind a selected or hovered row."""
    rounding = _style.METRICS["row_rounding"]
    if rounding > 0.0 and h > 4.0:
        fill(p, x, y, w, h, colour, rounding)
    else:
        p.fill_rect(x, y, w, h, colour)


def shadow(p, x, y, w, h, rounding: float = 0.0, size: float | None = None, colour=None) -> None:
    """The shadow of a box that lies over others; draw it before the box."""
    size = _style.METRICS["window_shadow_size"] if size is None else size
    colour = _style.SHADOW if colour is None else colour
    if size <= 0.0:
        return
    if not _style.METRICS["soft_shadow"]:
        p.fill_rect(x + size, y + size, w, h, colour)
        return
    r, g, b = colour[:3]
    alpha = (colour[3] if len(colour) > 3 else 255) / 255.0
    # A layer for each pixel, the outer ones the thinnest, so that no step is seen at the edge. Each
    # lets through what the ones before let through; together they reach *alpha*.
    steps = max(4, min(math.ceil(size), 12))
    light = 1.0         # what the layers so far let through
    for layer in range(1, steps + 1):
        share = layer * (layer + 1) / (steps * (steps + 1.0))
        each = max(round(255.0 * (1.0 - (1.0 - alpha) ** share / light)), 0)
        light *= 1.0 - each / 255.0
        out = size * (steps - layer + 0.5) / steps
        fill(p, x - out, y - out + size * 0.3, w + 2.0 * out, h + 2.0 * out, (r, g, b, each),
             rounding + out)


def part(p, x, y, w, h, start: float, end: float, colour,
         rounding: float | str = "frame_rounding") -> None:
    """The part of a field from *start* to *end* (shares of its width) filled: a bar's value.

    Drawn as the whole field and cut, so that its ends have the corners of the field."""
    if end <= start or w <= 0.0:
        return
    if isinstance(rounding, str):
        rounding = _style.METRICS[rounding]
    if rounding <= 0.0:
        p.fill_rect(x + w * start, y, w * (end - start), h, colour)
        return
    p.push_clip(x + w * start, y, w * (end - start), h)
    fill(p, x, y, w, h, colour, rounding)
    p.pop_clip()


def grip(p, right: float, bottom: float, size: float, colour) -> None:
    """The handle in the lower right corner of a window that can be resized."""
    if _style.METRICS["window_rounding"] <= 0.0:
        p.fill_triangle((right, bottom - size), (right, bottom), (right - size, bottom), colour)
        return
    x, y = right - 0.25 * size, bottom - 0.25 * size
    for reach in (0.3, 0.65):
        line(p, x - reach * size, y, x, y - reach * size, 1.0, colour)


def popup(p, x, y, w, h, edge, inside) -> None:
    """A menu, a list that opens or a tooltip: the same shadow, corners and outline for all."""
    rounding = _style.METRICS["window_rounding"]
    if rounding <= 0.0:
        p.stroke_rect(x, y, w, h, edge, inside)
        return
    shadow(p, x, y, w, h, rounding)
    fill(p, x, y, w, h, inside, rounding)
    outline(p, x, y, w, h, edge, rounding)
