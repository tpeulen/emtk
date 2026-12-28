"""Translate painter geometry while preserving optional backend capabilities."""
from __future__ import annotations


class OffsetPainter:
    """A local coordinate view of any EMTK painter, without native transforms.

    Only geometry is translated. Text/font metrics, texture handles, UVs,
    colours, and optional capability absence are preserved.
    """

    def __init__(self, painter, x: float, y: float) -> None:
        self.painter = painter
        self.x, self.y = float(x), float(y)

    def _point(self, point):
        return point[0] + self.x, point[1] + self.y

    def _points(self, vertices):
        """Every vertex translated: one array operation for an array (a plot trace, a block
        of triangles), the same float additions as :meth:`_point` per vertex."""
        if hasattr(vertices, "ndim") and hasattr(vertices, "shape") and vertices.shape[-1:] == (2,):
            moved = vertices.astype(float, copy=True)
            moved[..., 0] += self.x
            moved[..., 1] += self.y
            return moved
        return None

    def __getattr__(self, name):
        operation = getattr(self.painter, name)
        if name in {"fill_rect", "stroke_rect", "gradient_rect", "text",
                    "push_clip", "image", "marker", "box_has_colour", "backdrop"}:
            def rectangle(x, y, *args, **kwargs):
                return operation(x + self.x, y + self.y, *args, **kwargs)
            return rectangle
        if name in {"fill_triangle", "gradient_triangle", "image_triangle"}:
            def triangle(p0, p1, p2, *args, **kwargs):
                return operation(self._point(p0), self._point(p1), self._point(p2),
                                 *args, **kwargs)
            return triangle
        if name in {"polyline", "fill_convex"}:
            def points(vertices, *args, **kwargs):
                moved = self._points(vertices)
                if moved is None:
                    moved = [self._point(point) for point in vertices]
                return operation(moved, *args, **kwargs)
            return points
        if name == "polylines":
            # Several runs of one stroke (a trace split at NaNs, a culled line): each run moves.
            def runs(strokes, *args, **kwargs):
                moved = []
                for run in strokes:
                    shifted = self._points(run)
                    moved.append(shifted if shifted is not None
                                 else [self._point(point) for point in run])
                return operation(moved, *args, **kwargs)
            return runs
        if name == "segments":
            def segments(a, b, *args, **kwargs):
                return operation(self._points(a), self._points(b), *args, **kwargs)
            return segments
        if name == "fill_rects":
            def rects(boxes, *args, **kwargs):
                if hasattr(boxes, "shape") and boxes.shape[-1:] == (4,):
                    moved = boxes.astype(float, copy=True)
                    moved[:, 0] += self.x
                    moved[:, 1] += self.y
                else:
                    moved = [(x + self.x, y + self.y, w, h) for x, y, w, h in boxes]
                return operation(moved, *args, **kwargs)
            return rects
        if name == "fill_triangles":
            def triangles(vertices, *args, **kwargs):
                moved = self._points(vertices)
                if moved is None:
                    moved = [[self._point(point) for point in triangle] for triangle in vertices]
                return operation(moved, *args, **kwargs)
            return triangles
        if name == "markers":
            def markers_offset(points, *args, **kwargs):
                return operation([self._point(point) for point in points], *args, **kwargs)
            return markers_offset
        return operation

    def text_rotated(self, x, y, w, h, align, string, colour, degrees=0.0):
        """Translate a rotated text box while preserving the painter capability."""
        operation = getattr(self.painter, "text_rotated", None)
        if callable(operation):
            return operation(x + self.x, y + self.y, w, h, align, string, colour, degrees)
        return self.painter.text(x + self.x, y + self.y, w, h, align, string, colour)
