"""Scale painter geometry *and* text: lay out in logical pixels, draw at k times.

A print figure is laid out once, in logical pixels, and written at whatever
resolution the page needs: 300 dpi is the same layout drawn at 3.125 times
96 dpi. Scaling the canvas alone would leave the text at its screen size --
small, thin labels on a large picture -- so this also scales the font, through
the optional ``set_font_scale`` of the painter underneath, and reports metrics
back in logical pixels so the layout never sees the factor.
"""

from __future__ import annotations

__all__ = ["ScaledPainter"]


class ScaledPainter:
    """Draw on *painter* at *k* device pixels per logical pixel.

    Parameters
    ----------
    painter : Painter
        Must offer ``set_font_scale`` for the text to scale with the geometry;
        without it the text stays at the device size.
    k : float
        Device pixels per logical pixel.
    """

    def __init__(self, painter, k: float) -> None:
        self.painter = painter
        self.k = float(k)
        self._font_scale = 1.0
        self._apply_font()

    def _apply_font(self) -> None:
        op = getattr(self.painter, "set_font_scale", None)
        if callable(op):
            op(self._font_scale * self.k)

    def _point(self, point):
        return point[0] * self.k, point[1] * self.k

    def _points(self, vertices):
        """Every vertex scaled at once when *vertices* is an array (``None`` otherwise): the
        same multiplications as :meth:`_point`, one numpy operation."""
        if hasattr(vertices, "ndim") and hasattr(vertices, "shape") and vertices.shape[-1:] == (2,):
            return vertices.astype(float) * self.k
        return None

    # -- metrics come back in logical pixels -------------------------------
    def text_width(self, string) -> float:
        return self.painter.text_width(string) / self.k

    def line_height(self) -> float:
        return self.painter.line_height() / self.k

    def set_font_scale(self, scale: float) -> None:
        self._font_scale = float(scale)
        self._apply_font()

    # -- geometry goes out in device pixels --------------------------------
    def stroke_rect(self, x, y, w, h, edge, fill=None, *, width=1.0):
        """Scale the outline width along with its rectangle."""
        return self.painter.stroke_rect(x * self.k, y * self.k, w * self.k, h * self.k,
                                        edge, fill, width=width * self.k)

    def backdrop(self, x, y, w, h, colour, radius=0.0):
        """Scale the blur's reach along with its rectangle; a painter without one tints."""
        operation = getattr(self.painter, "backdrop", None)
        k = self.k
        if not callable(operation):
            return self.painter.fill_rect(x * k, y * k, w * k, h * k, colour)
        return operation(x * k, y * k, w * k, h * k, colour, radius * k)

    def __getattr__(self, name):
        operation = getattr(self.painter, name)
        k = self.k
        if name in {"fill_rect", "push_clip", "box_has_colour"}:
            def box(x, y, w, h, *args, **kwargs):
                return operation(x * k, y * k, w * k, h * k, *args, **kwargs)
            return box
        if name in {"stroke_rect", "gradient_rect", "image"}:
            def box(x, y, w, h, *args, **kwargs):
                return operation(x * k, y * k, w * k, h * k, *args, **kwargs)
            return box
        if name == "text":
            def text(x, y, w, h, *args, **kwargs):
                return operation(x * k, y * k, w * k, h * k, *args, **kwargs)
            return text
        if name in {"fill_triangle", "gradient_triangle", "image_triangle"}:
            def triangle(p0, p1, p2, *args, **kwargs):
                return operation(self._point(p0), self._point(p1), self._point(p2),
                                 *args, **kwargs)
            return triangle
        if name == "polyline":
            def polyline(vertices, width, *args, **kwargs):
                moved = self._points(vertices)
                if moved is None:
                    moved = [self._point(p) for p in vertices]
                return operation(moved, width * k, *args, **kwargs)
            return polyline
        if name == "polylines":
            def polylines(runs, width, *args, **kwargs):
                moved = [self._points(run) for run in runs]
                return operation([[self._point(p) for p in run] if new is None else new
                                  for run, new in zip(runs, moved)], width * k, *args, **kwargs)
            return polylines
        if name == "segments":
            def segments(a, b, width, *args, **kwargs):
                return operation(self._points(a), self._points(b), width * k, *args, **kwargs)
            return segments
        if name == "marker":
            def marker(x, y, fill_shape, line_shape, fill, outline, radius, weight):
                return operation(x * k, y * k, fill_shape, line_shape, fill, outline, radius * k, weight * k)
            return marker
        if name == "fill_convex":
            def convex(vertices, *args, **kwargs):
                return operation([self._point(p) for p in vertices], *args, **kwargs)
            return convex
        if name == "fill_rects":
            def rects(boxes, *args, **kwargs):
                if hasattr(boxes, "shape") and boxes.shape[-1:] == (4,):
                    moved = boxes.astype(float) * k
                else:
                    moved = [(x * k, y * k, w * k, h * k) for x, y, w, h in boxes]
                return operation(moved, *args, **kwargs)
            return rects
        if name == "fill_triangles":
            def triangles(vertices, *args, **kwargs):
                moved = self._points(vertices)
                if moved is None:
                    moved = [[self._point(p) for p in tri] for tri in vertices]
                return operation(moved, *args, **kwargs)
            return triangles
        if name == "markers":
            def markers_scaled(points, marker, fill_shape, line_shape, fill, outline, radius, weight):
                return operation([self._point(p) for p in points], marker, fill_shape, line_shape,
                                 fill, outline, radius * k, weight * k)
            return markers_scaled
        return operation

    def text_rotated(self, x, y, w, h, align, string, colour, degrees=0.0):
        operation = getattr(self.painter, "text_rotated", None)
        k = self.k
        if callable(operation):
            return operation(x * k, y * k, w * k, h * k, align, string, colour, degrees)
        return self.painter.text(x * k, y * k, w * k, h * k, align, string, colour)
