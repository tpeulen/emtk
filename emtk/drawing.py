"""A drawing kept as its calls: what one part of a window drew, to be written as SVG, PDF or PNG.

A plot saved from its menu has to be the plot on the screen. :class:`Recorder` stands in front of
the window's painter for the moment the plot is drawn: every call goes to the window as before and
is kept. :class:`Drawing` then repeats the calls on another painter -- one that writes shapes, or
one with more pixels.
"""
from __future__ import annotations

from typing import Any

from . import painter as _painter

__all__ = ["Drawing", "Recorder"]

#: Drawing methods some painters have for speed. The recorder has none of them: a caller then uses
#: the plain call, which every painter can repeat.
_SHORT_CUTS = frozenset({"fill_rects", "polylines", "segments", "marker", "markers", "image_triangle", "box_has_colour",
                         "backdrop", "smooth_discs"})


def _kept(points: Any) -> Any:
    """*points* as they are now: an array may be written again before the drawing is used."""
    return points.copy() if hasattr(points, "copy") else [tuple(point) for point in points]


class Recorder:
    """A painter that draws on *painter* and keeps every call (:attr:`calls`).

    Everything that is not drawing -- metrics, fonts, the resolution -- is *painter*'s own.
    """

    def __init__(self, painter: Any) -> None:
        self.painter = painter
        #: ``(method, line height at that moment, arguments)`` in drawing order.
        self.calls: list[tuple[str, float, tuple]] = []

    def __getattr__(self, name: str) -> Any:
        if name in _SHORT_CUTS:
            raise AttributeError(name)
        return getattr(self.painter, name)

    def _keep(self, name: str, *args: Any) -> None:
        self.calls.append((name, float(self.painter.line_height()), args))

    def fill_rect(self, x, y, w, h, colour) -> None:
        self._keep("fill_rect", x, y, w, h, colour)
        self.painter.fill_rect(x, y, w, h, colour)

    def stroke_rect(self, x, y, w, h, edge, fill=None, *, width=1.0) -> None:
        if fill is not None:
            self._keep("fill_rect", x, y, w, h, fill)
        self._keep("polyline", [(x, y), (x + w, y), (x + w, y + h), (x, y + h)], width, edge, True)
        self.painter.stroke_rect(x, y, w, h, edge, fill, **({} if width == 1.0 else {"width": width}))

    def gradient_rect(self, x, y, w, h, stops, edge=None) -> None:
        self._keep("gradient_rect", x, y, w, h, stops, edge)
        self.painter.gradient_rect(x, y, w, h, stops, edge)

    def fill_triangle(self, p0, p1, p2, colour) -> None:
        self._keep("fill_triangle", p0, p1, p2, colour)
        self.painter.fill_triangle(p0, p1, p2, colour)

    def fill_triangles(self, triangles, colour) -> None:
        self._keep("fill_triangles", _kept(triangles), colour)
        _painter.fill_triangles(self.painter, triangles, colour)

    def fill_convex(self, points, colour) -> None:
        self._keep("fill_convex", _kept(points), colour)
        _painter.fill_convex(self.painter, points, colour)

    def polyline(self, points, width, colour, closed=False) -> None:
        self._keep("polyline", _kept(points), width, colour, closed)
        _painter.polyline(self.painter, points, width, colour, closed)

    def gradient_triangle(self, p0, p1, p2, c0, c1, c2) -> None:
        self._keep("gradient_triangle", p0, p1, p2, c0, c1, c2)
        _painter.gradient_triangle(self.painter, p0, p1, p2, c0, c1, c2)

    def image(self, x, y, w, h, handle, uv0=(0.0, 0.0), uv1=(1.0, 1.0), tint=(255, 255, 255, 255)) -> None:
        self._keep("image", x, y, w, h, handle, uv0, uv1, tint)
        _painter.image(self.painter, x, y, w, h, handle, uv0, uv1, tint)

    def text(self, x, y, w, h, align, string, colour, bold=False) -> None:
        self._keep("text", x, y, w, h, align, string, colour, bold)
        self.painter.text(x, y, w, h, align, string, colour, bold)

    def text_rotated(self, x, y, w, h, align, string, colour, degrees=0.0) -> None:
        self._keep("text_rotated", x, y, w, h, align, string, colour, degrees)
        _painter.text_rotated(self.painter, x, y, w, h, align, string, colour, degrees)

    def push_clip(self, x, y, w, h) -> None:
        self._keep("push_clip", x, y, w, h)
        self.painter.push_clip(x, y, w, h)

    def pop_clip(self) -> None:
        self._keep("pop_clip")
        self.painter.pop_clip()


class Drawing:
    """The *calls* of a :class:`Recorder` inside *box* ``(x0, y0, x1, y1)``, on *background*."""

    def __init__(self, calls: list, box: tuple, background: Any = None) -> None:
        self.calls = calls
        self.box = tuple(float(v) for v in box)
        self.background = background

    @property
    def size(self) -> tuple[float, float]:
        """Width and height in logical pixels."""
        x0, y0, x1, y1 = self.box
        return max(x1 - x0, 1.0), max(y1 - y0, 1.0)

    def draw(self, painter: Any) -> None:
        """Repeat the calls on *painter*, the box's corner at its origin."""
        from .offset_painter import OffsetPainter  # noqa: PLC0415

        moved = OffsetPainter(painter, -self.box[0], -self.box[1])
        plain, now = painter.line_height(), 1.0
        for name, height, args in self.calls:
            if name in ("text", "text_rotated"):
                # The same size of letters: the window's font was scaled, or was another one.
                scale = height / plain if plain > 0.0 else 1.0
                if abs(scale - now) > 1e-3:
                    painter.set_font_scale(scale)
                    now = scale
            operation = getattr(moved, name, None)
            if operation is not None:
                operation(*args)
            else:                                   # one of the calls a plain painter need not have
                getattr(_painter, name)(moved, *args)

    def svg(self) -> str:
        """The drawing as an SVG document: lines stay lines, text stays text."""
        from .vector_painter import SvgPainter  # noqa: PLC0415

        painter = SvgPainter(*self.size, background=self.background)
        self.draw(painter)
        return painter.svg_bytes().decode("utf-8")

    def png(self, scale: float = 2.0) -> bytes:
        """The drawing as a PNG with *scale* pixels per logical pixel."""
        from .scaled_painter import ScaledPainter  # noqa: PLC0415
        from .testing import PixelPainter, png_encode  # noqa: PLC0415

        make: Any = PixelPainter
        try:
            from .pil_painter import PilPainter  # noqa: PLC0415

            make = PilPainter
        except ImportError:                         # without Pillow: the same picture, plain edges
            pass
        width, height = (max(1, round(side * scale)) for side in self.size)
        canvas = make(width, height, background=self.background or (0, 0, 0, 0))
        self.draw(ScaledPainter(canvas, scale))
        return png_encode(width, height, bytes(canvas.px))
