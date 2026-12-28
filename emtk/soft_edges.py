"""Smooth edges for strokes, convex fills and round markers.

A triangle covers a pixel or it does not, so a sloping line drawn as plain triangles is a
staircase. Here a shape is drawn half a pixel wider than it is and carries, at every vertex,
where that vertex lies relative to the true edge. The fragment stage (``ui.wgsl``) turns this
into the part of the pixel that the shape covers. No multisampled target is needed, the vertex
format is unchanged, and an application that draws emtk's vertices in its own render pass gets
the smooth edges with the shader.

The position travels in the texture coordinate. A glyph or a filled rectangle has ``v >= 0`` and
an image has ``u < 0``, so ``u >= 0`` with a negative ``v`` was free:

======================  ===========================================  =========================
shape                   ``u``                                        ``v``
======================  ===========================================  =========================
stroke, fringe          half width ``hw`` in pixels                  ``-(8.5 + hw + d)``
disc, ring              ``4 k + 2 + x``                              ``-(3 + y)``
======================  ===========================================  =========================

``d`` is the signed distance from the centre line in pixels. ``x, y`` is the position in units of
the outer radius and ``k`` the width of the ring in 1/128 of the radius (0 is a full disc).

Everything here works in device pixels and needs numpy.
:class:`~emtk.quad_painter.QuadPainter` sends the vertices to the graphics card;
:class:`~emtk.testing.PixelPainter` evaluates :func:`coverage` itself, so a picture made without
a graphics card shows the same edges.
"""
from __future__ import annotations

import numpy as np

__all__ = [
    "FEATHER", "axis_aligned", "convex", "coverage", "disc_quads", "disc_uv", "hard_rects", "marker_quads",
    "segments_of", "snap_box", "stroke_quads",
]

#: Half the width of the ramp from covered to uncovered, in pixels.
FEATHER = 0.5
#: A turn sharper than this (cosine of the angle between two segments) is not mitred: the corner
#: would stick out by more than the line is wide.
_MITRE_COS = -0.5
#: Above this many segments the joints are not computed: the segments are then shorter than a
#: pixel and no joint is visible.
_JOIN_LIMIT = 8192
#: Steps of the ring width in units of the outer radius.
_RING_STEPS = 128.0
#: The two triangles of a quad ``a, b, c, d``.
TRIANGLES = np.array([0, 1, 2, 0, 2, 3], dtype=np.intp)


def segments_of(points, closed: bool = False):
    """Start and end points ``(n, 2)`` of the segments of one path, zero-length ones left out."""
    pts = np.asarray(points, dtype=np.float64).reshape(-1, 2)
    if closed and len(pts) > 2:
        pts = np.concatenate((pts, pts[:1]))
    return pts[:-1], pts[1:]


def axis_aligned(a, b) -> bool:
    """Whether every segment ``a[k] -> b[k]`` is horizontal or vertical."""
    return bool(((a[:, 0] == b[:, 0]) | (a[:, 1] == b[:, 1])).all())


def hard_rects(a, b, half_width: float):
    """The horizontal and vertical segments ``a[k] -> b[k]`` as rectangles ``(n, 4)`` of whole
    pixels, ``x, y, w, h``.

    A line one pixel wide on a whole coordinate covers half of two rows of pixels. Which of the
    two is drawn is then a matter of rounding, pixel by pixel, and the line had a dashed twin
    beside it. Here a line has the same thickness wherever it lies, at least one pixel, and of
    two rows that are as good it takes the upper (the left) one. Zero-length segments and
    segments with a value that is not finite are left out.
    """
    keep = np.isfinite(a).all(axis=1) & np.isfinite(b).all(axis=1) & (a != b).any(axis=1)
    if not keep.all():
        a, b = a[keep], b[keep]
    n = len(a)
    rects = np.empty((n, 4))
    if not n:
        return rects
    thick = max(np.floor(2.0 * float(half_width) + 0.5), 1.0)
    # a hair less than half a pixel, so that 57.9999 and 58.0001 are the same line
    lo = np.ceil(np.minimum(a, b) - 0.501)
    hi = np.ceil(np.maximum(a, b) - 0.501)
    flat = a[:, 1] == b[:, 1]
    row = np.ceil(np.where(flat, a[:, 1], a[:, 0]) - 0.5 * thick - 0.501)
    rects[:, 0] = np.where(flat, lo[:, 0], row)
    rects[:, 1] = np.where(flat, row, lo[:, 1])
    rects[:, 2] = np.where(flat, hi[:, 0] - lo[:, 0], thick)
    rects[:, 3] = np.where(flat, thick, hi[:, 1] - lo[:, 1])
    return rects


def stroke_quads(a, b, half_width: float):
    """The quads of the segments ``a[k] -> b[k]``: corners ``(n, 4, 2)`` and ``uv`` ``(n, 4, 2)``.

    Segments that follow each other (the end of one is the start of the next, also from the last
    to the first) share a mitred corner, so a corner has no notch and a translucent stroke is not
    darker there. Zero-length segments and segments with a value that is not finite are left out.
    """
    d = b - a
    with np.errstate(invalid="ignore", over="ignore"):
        length = np.hypot(d[:, 0], d[:, 1])
        keep = (length > 0.0) & np.isfinite(length)
    if not keep.all():
        a, b, d, length = a[keep], b[keep], d[keep], length[keep]
    n = len(length)
    hw = float(half_width)
    reach = hw + FEATHER
    if not n:
        return np.empty((0, 4, 2)), np.empty((0, 4, 2))
    normal = np.empty((n, 2))
    normal[:, 0] = -d[:, 1] / length
    normal[:, 1] = d[:, 0] / length
    start = end = normal
    if 1 < n <= _JOIN_LIMIT:
        after = np.roll(normal, -1, axis=0)
        dot = (normal * after).sum(axis=1)
        joined = (b == np.roll(a, -1, axis=0)).all(axis=1) & (dot > _MITRE_COS)
        if joined.any():
            safe = np.where(joined, 1.0 + dot, 1.0)
            # a mitre reaches back along both segments; longer than one of them it would cross over
            back = reach * np.sqrt(np.maximum(1.0 - dot, 0.0) / safe)
            joined &= back <= np.minimum(length, np.roll(length, -1))
            mitre = np.where(joined[:, None], (normal + after) / safe[:, None], 0.0)
            end = np.where(joined[:, None], mitre, normal)
            start = np.where(np.roll(joined, 1)[:, None], np.roll(mitre, 1, axis=0), normal)
    corners = np.empty((n, 4, 2))
    corners[:, 0] = a + start * reach
    corners[:, 1] = b + end * reach
    corners[:, 2] = b - end * reach
    corners[:, 3] = a - start * reach
    uv = np.empty((n, 4, 2))
    uv[:, :, 0] = hw
    uv[:, :2, 1] = -(8.5 + hw + reach)
    uv[:, 2:, 1] = -(8.5 + hw - reach)
    return corners, uv


def snap_box(points, inset: float = 0.0):
    """*points* moved so that the straight sides of their box lie on whole pixels.

    A rounded rectangle at a fractional position would have four blurred sides. Only sides that
    the outline really has (two neighbouring points on the side of the box) are moved, by at most
    half a pixel. *inset* is the half width of a stroke that runs along the outline: then its outer
    edge, not its centre line, lies on the pixel.
    """
    pts = np.array(points, dtype=np.float64).reshape(-1, 2)
    if len(pts) < 3 or not np.isfinite(pts).all():
        return pts
    after = np.roll(pts, -1, axis=0)
    for axis in (0, 1):
        lo, hi = pts[:, axis].min(), pts[:, axis].max()
        if not hi > lo:
            continue
        flat = np.abs(pts[:, axis] - after[:, axis]) < 1e-3
        flat &= np.abs(pts[:, 1 - axis] - after[:, 1 - axis]) > 1.5
        at = pts[flat, axis]
        new_lo, new_hi = lo, hi
        if (np.abs(at - lo) < 1e-3).any():
            new_lo = np.ceil(lo - inset - 0.5) + inset
        if (np.abs(at - hi) < 1e-3).any():
            new_hi = np.ceil(hi + inset - 0.5) - inset
        if new_hi > new_lo and (new_lo != lo or new_hi != hi):
            pts[:, axis] = new_lo + (pts[:, axis] - lo) * ((new_hi - new_lo) / (hi - lo))
    return pts


def convex(points, snap: bool = True):
    """A convex polygon as ``(core, corners, uv)``, or ``None`` when it has no inside to shrink.

    *core* is the polygon half a pixel smaller, as a fan ``(n - 2, 3, 2)``; *corners* and *uv* are
    the fringe quads ``(n, 4, 2)`` that carry the edge from covered to uncovered. ``None`` for a
    polygon thinner than a pixel: the caller fills it as it is. *snap* puts its straight sides on
    whole pixels (:func:`snap_box`).
    """
    pts = snap_box(points) if snap else np.array(points, dtype=np.float64).reshape(-1, 2)
    if len(pts) < 3 or not np.isfinite(pts).all():
        return None
    step = np.roll(pts, -1, axis=0) - pts
    length = np.hypot(step[:, 0], step[:, 1])
    keep = length > 1e-4
    if not keep.all():
        pts = pts[keep]
        if len(pts) < 3:
            return None
        step = np.roll(pts, -1, axis=0) - pts
        length = np.hypot(step[:, 0], step[:, 1])
    x, y = pts[:, 0], pts[:, 1]
    after = np.roll(pts, -1, axis=0)
    area = float((x * after[:, 1] - after[:, 0] * y).sum()) * 0.5
    if abs(area) < 0.5:
        return None
    sign = 1.0 if area > 0.0 else -1.0
    normal = np.empty_like(pts)
    normal[:, 0] = step[:, 1] / length * sign
    normal[:, 1] = -step[:, 0] / length * sign
    before = np.roll(normal, 1, axis=0)
    dot = (normal * before).sum(axis=1)
    out = (normal + before) / np.maximum(1.0 + dot, 0.2)[:, None] * FEATHER
    inner = pts - out
    after = np.roll(inner, -1, axis=0)
    left = float((inner[:, 0] * after[:, 1] - after[:, 0] * inner[:, 1]).sum()) * 0.5 * sign
    if left <= 0.0:
        return None
    outer = pts + out
    core = np.stack((np.repeat(inner[:1], len(inner) - 2, axis=0), inner[1:-1], inner[2:]), axis=1)
    corners = np.stack((inner, after, np.roll(outer, -1, axis=0), outer), axis=1)
    uv = np.empty((len(pts), 4, 2))
    # the outer half of a stroke one pixel wide: covered at its centre line, uncovered at d = 1
    uv[:, :, 0] = FEATHER
    uv[:, :2, 1] = -(8.5 + FEATHER)
    uv[:, 2:, 1] = -(8.5 + FEATHER + 1.0)
    return core, corners, uv


def disc_quads(centres, radius, ring: float = 0.0):
    """Discs (or rings *ring* px wide, inside *radius*): corners ``(n, 4, 2)``, ``uv`` ``(n, 4, 2)``.

    *radius* is the outer radius, one number or one per centre. A disc is two triangles whatever
    its size; its edge is computed, not approximated by a polygon.
    """
    c = np.asarray(centres, dtype=np.float64).reshape(-1, 2)
    r = np.maximum(np.broadcast_to(np.asarray(radius, dtype=np.float64), (len(c),)), 0.55)
    reach = r + FEATHER
    k = np.zeros(len(c))
    if ring > 0.0:
        k = np.clip(np.rint(float(ring) / r * _RING_STEPS), 1.0, _RING_STEPS)
    unit = np.array(((-1.0, -1.0), (1.0, -1.0), (1.0, 1.0), (-1.0, 1.0)))
    corners = c[:, None, :] + unit[None] * reach[:, None, None]
    at = unit[None] * (reach / r)[:, None, None]
    uv = np.empty_like(corners)
    uv[:, :, 0] = 4.0 * k[:, None] + 2.0 + at[:, :, 0]
    uv[:, :, 1] = -(3.0 + at[:, :, 1])
    return corners, uv


def disc_uv(radius: float, ring: float = 0.0):
    """One disc without numpy: ``((u0, u1), (v0, v1), reach)`` of its square, as
    :func:`disc_quads` gives it for many."""
    r = max(float(radius), 0.55)
    k = min(max(round(ring / r * _RING_STEPS), 1), _RING_STEPS) if ring > 0.0 else 0.0
    at = (r + FEATHER) / r
    return (4.0 * k + 2.0 - at, 4.0 * k + 2.0 + at), (at - 3.0, -at - 3.0), r + FEATHER


def marker_quads(centres, fill_shape, line_shape, filled: bool, outlined: bool, radius,
                 weight: float, same: bool = False):
    """The quads of one marker at every centre, as ``[(corners, uv, role), ...]``.

    *corners* and *uv* are ``(n, m, 4, 2)``; *role* is ``"fill"`` or ``"line"``. The shapes are
    ImPlot's: *fill_shape* a polygon and *line_shape* pairs of points, both in units of the radius.
    A polygon of more than eight corners is a circle. *same* says that fill and outline have one
    opaque colour: then one shape of the outer size does for both. A ``uv`` with ``v >= 0`` marks a
    corner inside the shape.
    """
    n = len(centres)
    radius = np.broadcast_to(np.asarray(radius, dtype=np.float64), (n,))
    filled = filled and fill_shape is not None and len(fill_shape) >= 3
    outlined = outlined and line_shape is not None and len(line_shape) >= 2 and weight > 0.0
    half = weight * 0.5
    parts = []
    if not (radius > 0.0).all():  # no size, or none that is a number: nothing to see
        seen = radius > 0.0
        centres = np.where(seen[:, None], centres, np.nan)
        radius = np.where(seen, radius, 1.0)
    if fill_shape is not None and len(fill_shape) > 8:
        if filled:
            quads, uv = disc_quads(centres, radius + (half if same and outlined else 0.0))
            parts.append((quads[:, None], uv[:, None], "fill"))
        if outlined and not (filled and same):
            quads, uv = disc_quads(centres, radius + half, weight)
            parts.append((quads[:, None], uv[:, None], "line"))
        return parts
    sizes, which = np.unique(radius, return_inverse=True)
    if len(sizes) > 64:  # a size per point: near sizes share a shape, less than a tenth of a pixel off
        sizes, which = np.unique(np.rint(radius * 8.0) / 8.0, return_inverse=True)
    which = which.reshape(-1)
    for role, wanted in (("fill", filled), ("line", outlined)):
        if not wanted:
            continue
        shapes = [_marker_shape(role, fill_shape, line_shape, float(r), weight) for r in sizes]
        corners = np.stack([shape[0] for shape in shapes])[which]
        uv = np.stack([shape[1] for shape in shapes])[which]
        parts.append((corners + centres[:, None, None, :], uv, role))
    return parts


def _marker_shape(role: str, fill_shape, line_shape, radius: float, weight: float):
    """One marker shape about the origin: quads ``(m, 4, 2)`` and their ``uv``."""
    if role == "line":
        line = np.asarray(line_shape, dtype=np.float64).reshape(-1, 2) * radius
        corners, uv = stroke_quads(line[0::2], line[1::2], weight * 0.5)
        m = len(line) // 2
        if len(corners) == m:
            return corners, uv
        return np.zeros((m, 4, 2)), np.zeros((m, 4, 2))  # no size, nothing to see
    pts = np.asarray(fill_shape, dtype=np.float64) * radius
    n = len(pts)
    # a fan of n - 2 triangles as quads with a repeated corner, then the n quads of the rim
    corners = np.zeros((2 * n - 2, 4, 2))
    uv = np.zeros((2 * n - 2, 4, 2))
    # the shape is not moved onto pixels: every point stands where its data is
    mesh = convex(pts, snap=False) if radius > 0.75 else None
    core = mesh[0] if mesh is not None else \
        np.stack((np.repeat(pts[:1], n - 2, axis=0), pts[1:-1], pts[2:]), axis=1)
    corners[:n - 2, :3] = core
    corners[:n - 2, 3] = core[:, 2]
    if mesh is not None:
        corners[n - 2:] = mesh[1]
        uv[n - 2:] = mesh[2]
    return corners, uv


def coverage(u, v, radius=None):
    """The covered part of a pixel at ``uv``: ``ui.wgsl``'s ``soft_coverage``, in numpy.

    *radius* is the outer radius in pixels where ``uv`` is a disc's; the shader takes it from the
    derivative of ``u``.
    """
    u = np.asarray(u, dtype=np.float64)
    v = np.asarray(v, dtype=np.float64)
    if radius is None:
        d = np.abs(-v - 8.5 - u)
        return np.clip(np.minimum(u + FEATHER - d, 2.0 * u), 0.0, 1.0)
    k = np.floor(u * 0.25)
    d = np.hypot(u - 4.0 * k - 2.0, -v - 3.0) * radius
    outer = np.clip(radius + FEATHER - d, 0.0, 1.0)
    inner = np.clip(d - radius * (1.0 - k / _RING_STEPS) + FEATHER, 0.0, 1.0)
    return np.where(k < 0.5, outer, outer * inner)
