"""emtk's own test doubles: a Painter that records, and fixed metrics.

The chisurf test dir carried :class:`RecordingPainter` (and ten earlier copies
of it); a widget library that ships without its own recorder makes every port's
first test start by writing one. It lives here now, importable from anywhere
emtk is -- ``emtk.testing.RecordingPainter`` -- and the tests import it
from here.

The metrics are deliberately round -- seven pixels a character, sixteen a line
-- so an expected position in a test is arithmetic a reader can do in their
head rather than a number that had to be measured.
"""
from __future__ import annotations

from itertools import repeat

from .grapheme import count as _cluster_count  # noqa: E402
from .grapheme import display  # noqa: E402
from .icons import caption_width, draw_caption, pictogram_runs  # noqa: E402
from .painter import ALIGN_HCENTER, ALIGN_RIGHT, ALIGN_VCENTER, adopt_interface_font  # noqa: E402

__all__ = [
    "RecordingPainter", "MetricPainter", "Driver", "FIXED_GLYPH_W", "FIXED_LINE_H",
    "PixelPainter", "png_encode", "png_decode", "render",
    "screenshot", "save_png", "assert_images_equal",
]

FIXED_GLYPH_W = 7.0
FIXED_LINE_H = 16.0


class RecordingPainter:
    """Records the painter operations instead of performing them."""

    #: Advance width of one character, in pixels.
    GLYPH_W = 7.0
    #: Height of one line of text, in pixels.
    LINE_H = 16.0

    def __init__(self) -> None:
        self._font_spec = None
        self._font_scale = 1.0
        self._font_size_ratio = 1.0
        self.fills: list[tuple] = []
        self.strokes: list[tuple] = []
        self.stroke_widths: list[float] = []
        self.strings: list[str] = []
        self.texts: list[tuple] = []
        #: Parallel to texts, with the same eight fields. Bounds describe the
        #: aligned glyph advances intersected with every active clip; fully
        #: hidden/blank text has zero width and height. A submitted text box
        #: controls alignment, not clipping: overflowing glyphs stay visible.
        #: These are logical font bounds, not rasterized antialiased ink.
        self.visible_texts: list[tuple] = []
        #: Per-text metrics and clip snapshots, retained even after font/clip
        #: state changes. Original texts, strings and calls remain unchanged.
        self.text_metadata: list[dict] = []
        self.clips: list[tuple] = []
        self.triangles: list[tuple] = []
        #: ``gradient_triangle`` and ``image_triangle``, the optional
        #: operations ImPlot3D's surfaces, meshes and images draw with.
        self.gradient_triangles: list[tuple] = []
        self.image_triangles: list[tuple] = []
        #: Every operation, in call order, as ``(kind, *args)`` -- the
        #: per-kind lists above lose draw order *across* kinds (a fill and a
        #: triangle interleaved land in two separate lists with no shared
        #: index), which is exactly what "is X drawn over Y" needs. Kept
        #: alongside them rather than instead of them: most tests want "how
        #: many of this kind" and this list makes that a `len(x for ... if
        #: kind == ...)` instead of a plain `len`.
        self.calls: list[tuple] = []
        #: ``image`` operations, as ``(x, y, w, h, handle, tint)``.
        self.images: list[tuple] = []
        #: Pictograms drawn as images (:mod:`emtk.icons`), as ``(icon, x, y, w, h)``:
        #: an icon is no longer a string, so this is where a test finds it.
        self.icons: list[tuple] = []

    def image(self, x, y, w, h, handle, uv0=(0.0, 0.0), uv1=(1.0, 1.0),
              tint=(255, 255, 255, 255)) -> None:
        """Record an image, and the pictogram it shows when it is an icon."""
        self.images.append((x, y, w, h, handle, tint))
        self.calls.append(("image", x, y, w, h, handle, tint))
        icon = getattr(handle, "icon", None)
        if icon:
            self.icons.append((icon, x, y, w, h))

    def fill_rect(self, x, y, w, h, colour) -> None:
        """Record a filled rectangle."""
        self.fills.append((x, y, w, h, colour))
        self.calls.append(("fill_rect", x, y, w, h, colour))

    def fill_rects(self, rects, colour) -> None:
        """Record ``(n, 4)`` rectangles as the :meth:`fill_rect` calls they stand for -- the same
        tuples in ``fills`` and ``calls``, in order. A subclass overriding :meth:`fill_rect`
        gets each through it."""
        if type(self).fill_rect is not RecordingPainter.fill_rect:
            tolist = getattr(rects, "tolist", None)
            for x, y, w, h in (tolist() if callable(tolist) else rects):
                self.fill_rect(x, y, w, h, colour)
            return
        self._record_rects(rects, colour)

    def _record_rects(self, rects, colour) -> None:
        if _np is not None:
            cols = _np.asarray(rects, dtype=float).reshape(-1, 4).T.tolist()
        else:
            cols = [list(c) for c in zip(*rects)] or [[], [], [], []]
        n = len(cols[0])
        self.fills.extend(zip(*cols, repeat(colour, n)))
        self.calls.extend(zip(repeat("fill_rect", n), *cols, repeat(colour, n)))

    def stroke_rect(self, x, y, w, h, edge, fill=None, *, width=1.0) -> None:
        """Record an outlined rectangle."""
        self.strokes.append((x, y, w, h, edge, fill))
        self.stroke_widths.append(float(width))
        self.calls.append(("stroke_rect", x, y, w, h, edge, fill))

    def gradient_rect(self, x, y, w, h, stops, edge=None) -> None:
        """Record a gradient as its first stop, which is what a test asserts on."""
        self.fills.append((x, y, w, h, stops[0] if stops else None))
        self.calls.append(("gradient_rect", x, y, w, h, stops, edge))

    def text(self, x, y, w, h, align, string, colour, bold=False) -> None:
        """Record a string and, separately, everything about where it went."""
        self.strings.append(string)
        self.texts.append((x, y, w, h, align, string, colour, bold))
        self.calls.append(("text", x, y, w, h, align, string, colour, bold))
        self._record_visible_text(x, y, w, h, align, string, colour, bold)

    def _record_visible_text(self, x, y, w, h, align, string, colour, bold) -> None:
        """Measure glyph advances now, before subsequent draws change font or clip state."""
        actual_font = self._font_spec
        measure = self.text_width
        line_height = self.line_height()
        if actual_font is not None:
            from .font_render import FontSpec, text_width
            from .font_render import line_height as font_height

            actual_font = FontSpec(
                actual_font.family, actual_font.size, actual_font.bold or bold, actual_font.italic
            )

            def selected_width(text):
                """Measure the selected face, including this draw's bold style."""
                return text_width(actual_font, text, self._font_scale)

            measure = selected_width
            line_height = font_height(actual_font, self._font_scale)
        lines = string.split("\n")
        block_height = line_height * len(lines)
        top = y + (h - block_height) * 0.5 if align & ALIGN_VCENTER else y
        bounds = []
        for index, line in enumerate(lines):
            span = measure(line)
            left = (
                x + w - span
                if align & ALIGN_RIGHT
                else x + (w - span) * 0.5
                if align & ALIGN_HCENTER
                else x
            )
            shown = line.strip()
            if shown:
                prefix = line[: len(line) - len(line.lstrip())]
                # No prefix measures as nothing: the baked atlas answers ``advance("")``
                # with one cell, which shifted every inline-code run a character
                # right of where it was drawn, onto the text after it.
                indent = measure(prefix) if prefix else 0.0
                bounds.append(
                    (left + indent, top + index * line_height, measure(shown), line_height)
                )
        if bounds:
            left = min(box[0] for box in bounds)
            upper = min(box[1] for box in bounds)
            right = max(box[0] + box[2] for box in bounds)
            lower = max(box[1] + box[3] for box in bounds)
            measured = (left, upper, right - left, lower - upper)
        else:
            measured = (x, top, 0.0, 0.0)
            left, upper, right, lower = x, top, x, top
        for cx, cy, cw, ch in self.clips:
            left, upper = max(left, cx), max(upper, cy)
            right, lower = min(right, cx + max(cw, 0)), min(lower, cy + max(ch, 0))
        hidden = right <= left or lower <= upper or (len(colour) > 3 and colour[3] == 0)
        visible = (left, upper, 0.0, 0.0) if hidden else (left, upper, right - left, lower - upper)
        self.visible_texts.append((*visible, align, string, colour, bold))
        self.text_metadata.append(
            {
                "measured_bounds": measured,
                "visible_bounds": visible,
                "text_box": (x, y, w, h),
                "clips": tuple(self.clips),
                "font_spec": actual_font,
                "font_scale": self._font_scale,
                "font_size_ratio": self._font_size_ratio,
                "line_height": line_height,
            }
        )

    def fill_triangle(self, p0, p1, p2, colour) -> None:
        """Record a filled triangle."""
        self.triangles.append((p0, p1, p2, colour))
        self.calls.append(("fill_triangle", p0, p1, p2, colour))

    def polyline(self, points, width, colour, closed=False) -> None:
        """Record a stroked path as the triangles the per-segment path fills, in one pass.

        :func:`emtk.painter.stroke_segments` -- a :func:`~emtk.painter.line` quad per segment
        -- is what this painter drew a plot trace with, one Python call per triangle. The
        same triangles, bit for bit and in the same order, are recorded here from one numpy
        pass (:func:`~emtk.painter.polyline_triangles`), so ``triangles`` and ``calls`` read
        as they did. A subclass that overrides :meth:`fill_triangle` to watch it still gets
        every triangle through it.
        """
        from .painter import polyline_triangles, stroke_segments  # noqa: PLC0415

        if _np is None or type(self).fill_triangle is not RecordingPainter.fill_triangle:
            stroke_segments(self, points, width, colour, closed)
            return
        cols = polyline_triangles(points, width, closed).reshape(-1, 6).T.tolist()
        if not cols[0]:
            return
        corners = [list(zip(cols[k], cols[k + 1])) for k in (0, 2, 4)]
        n = len(cols[0])
        self.triangles.extend(zip(*corners, repeat(colour, n)))
        self.calls.extend(zip(repeat("fill_triangle", n), *corners, repeat(colour, n)))

    def markers(self, points, marker, fill_shape, line_shape, fill, outline, radius, weight) -> None:
        """Record dense markers efficiently."""
        self.calls.append(("markers", len(points), marker, fill, outline, radius, weight))
        if len(points) <= 500:
            from .implot_items import _get_marker_triangles
            f_tris, l_tris = _get_marker_triangles(marker, fill_shape, line_shape, radius, weight)
            if fill is not None and f_tris:
                for px, py in points:
                    for p0, p1, p2 in f_tris:
                        self.triangles.append(((px + p0[0], py + p0[1]), (px + p1[0], py + p1[1]), (px + p2[0], py + p2[1]), fill))
            if outline is not None and l_tris:
                for px, py in points:
                    for p0, p1, p2 in l_tris:
                        self.triangles.append(((px + p0[0], py + p0[1]), (px + p1[0], py + p1[1]), (px + p2[0], py + p2[1]), outline))

    def gradient_triangle(self, p0, p1, p2, c0, c1, c2) -> None:
        """Record a triangle with per-corner colours."""
        self.gradient_triangles.append((p0, p1, p2, c0, c1, c2))
        self.calls.append(("gradient_triangle", p0, p1, p2, c0, c1, c2))

    def image_triangle(self, p0, p1, p2, handle, uv0=(0.0, 0.0),
                       uv1=(1.0, 0.0), uv2=(1.0, 1.0),
                       tint=(255, 255, 255, 255)) -> None:
        """Record a textured triangle."""
        self.image_triangles.append((p0, p1, p2, handle, uv0, uv1, uv2, tint))
        self.calls.append(("image_triangle", p0, p1, p2, handle, uv0, uv1, uv2, tint))

    def push_clip(self, x, y, w, h) -> None:
        """Record a clip rectangle."""
        self.clips.append((x, y, w, h))
        self.calls.append(("push_clip", x, y, w, h))

    def pop_clip(self) -> None:
        """Drop the most recent clip rectangle."""
        if self.clips:
            self.clips.pop()

    def text_width(self, string) -> float:
        """Monospaced advance width."""
        if self._font_spec is not None:
            from .font_render import text_width
            return text_width(self._font_spec, string, self._font_scale)
        return _cluster_count(string) * self.GLYPH_W * self._font_size_ratio

    def line_height(self) -> float:
        """Height of one line."""
        if self._font_spec is not None:
            from .font_render import line_height
            return line_height(self._font_spec, self._font_scale)
        return self.LINE_H * self._font_size_ratio

    def set_font(self, value=None, size=0.0) -> None:
        from .font import DEFAULT_FONT_PT
        from .font_render import font_spec
        spec = font_spec(value, size)
        self._font_spec = spec if spec.family != "monospace" else None
        self._font_size_ratio = spec.size / DEFAULT_FONT_PT if self._font_spec is None else 1.0

    def set_font_scale(self, scale: float) -> None:
        """Scale the glyph cell, so tests can exercise scaled text.

        Instance attributes shadow the class constants, so one painter's
        metrics change without touching every other test's.
        """
        self._font_scale = float(scale)
        self.GLYPH_W = type(self).GLYPH_W * float(scale)
        self.LINE_H = type(self).LINE_H * float(scale)


# --------------------------------------------------------------------------- #
# The screenshot painter: the six operations, rasterised in pure Python
# --------------------------------------------------------------------------- #
import struct as _struct
import zlib as _zlib

from .font import load_atlas as _load_atlas  # noqa: E402

_ATLAS_PIXELS: dict = {}


def _atlas_pixels():
    """The baked atlas, decoded once: ``(width, height, rgba)``.

    Through Pillow when it is installed: :func:`png_decode` unfilters the 640x2795 atlas
    a byte at a time in Python, which is ~3.4 s -- paid by every fresh process that draws
    text through this painter (a test run, and every "draws without Qt" subprocess a
    test spawns). The two decoders give the same bytes; the pure one stays the fallback,
    so this module still needs nothing outside the standard library.
    """
    if "px" not in _ATLAS_PIXELS:
        data = _load_atlas().image_path.read_bytes()
        try:
            import io  # noqa: PLC0415

            from PIL import Image  # noqa: PLC0415
        except ImportError:
            w, h, px = png_decode(data)
        else:
            with Image.open(io.BytesIO(data)) as image:
                rgba = image.convert("RGBA")
                w, h, px = rgba.width, rgba.height, rgba.tobytes()
        _ATLAS_PIXELS["px"] = (w, h, px)
    return _ATLAS_PIXELS["px"]


#: The dynamic glyph cache's rows, flattened like the baked atlas and keyed
#: on the cache's ``version`` -- which it bumps for every glyph it stores, so
#: a character rasterised since the last call is present and the flattening
#: is paid once per new glyph rather than once per draw.
_CACHE_PIXELS: dict = {}


#: Per-glyph summed-area tables of the atlas alpha, keyed on where the glyph's
#: texels come from. See :func:`_glyph_integral`.
_GLYPH_INTEGRALS: dict = {}


def _glyph_integral(key, src, src_w, u, v, gw, gh):
    """The summed-area table of one glyph cell's alpha: ``(gw + 1) * (gh + 1)`` ints.

    ``table[j * (gw + 1) + i]`` is the alpha summed over the cell's first ``j`` rows and
    ``i`` columns, so the box a destination pixel covers costs four lookups instead of a
    loop over every texel under it. The sums are the integers that loop added, so the
    pixels are bit-identical.
    """
    table = _GLYPH_INTEGRALS.get(key)
    if table is not None:
        return table
    if len(_GLYPH_INTEGRALS) > 8192:
        _GLYPH_INTEGRALS.clear()
    row_len = gw + 1
    table = [0] * (row_len * (gh + 1))
    for j in range(gh):
        base = (v + j) * src_w * 4 + u * 4 + 3
        alphas = src[base:base + gw * 4:4]
        above = j * row_len
        here = above + row_len
        run = 0
        for i in range(gw):
            run += alphas[i]
            table[here + i + 1] = table[above + i + 1] + run
    _GLYPH_INTEGRALS[key] = table
    return table


#: Where one placed glyph covers the canvas. See :func:`_glyph_coverage`.
_GLYPH_COVERAGE: dict = {}


def _glyph_coverage(key, src, src_w, u, v, gw, gh, x0, top, shrink, texels):
    """``[(x, y, alpha), ...]``: the pixels a glyph placed at ``(x0, top)`` covers, unclipped.

    Each destination pixel averages the texels it covers (four lookups in the
    summed-area table) and a pixel under half coverage is dropped. The result depends
    only on the glyph, the scale and the exact placement, so it is memoised on them: a
    frame redrawn with the same layout -- every frame a test draws between two clicks --
    blits from the cache instead of resampling the atlas.

    Both exist because the per-texel downsample loop was nearly all of a frame: an
    800x600 tool frame took 3.7 s, so a test that clicks through a few PixelPainter
    frames cost tens of seconds, and the chisurf burst plugin family alone spent minutes
    in it.
    """
    ckey = (key, x0, top, shrink)
    got = _GLYPH_COVERAGE.get(ckey)
    if got is not None:
        return got
    if len(_GLYPH_COVERAGE) > 65536:
        _GLYPH_COVERAGE.clear()
    table = _glyph_integral(key, src, src_w, u, v, gw, gh)
    row_len = gw + 1
    got = []
    gx0, gx1 = int(x0), int(x0 + gw * shrink) + 1
    for yy in range(int(top), int(top + gh * shrink) + 1):
        # Cell-relative texel rows [sy0, sy1) under this pixel row.
        fy = (yy - top) * texels
        sy0 = int(fy) if fy > 0.0 else 0
        fy += texels
        sy1 = gh if fy >= gh else int(fy) + 1
        if sy1 <= sy0:
            continue
        top_row, bottom_row = sy0 * row_len, sy1 * row_len
        for xx in range(gx0, gx1):
            fx = (xx - x0) * texels
            sx0 = int(fx) if fx > 0.0 else 0
            fx += texels
            sx1 = gw if fx >= gw else int(fx) + 1
            if sx1 <= sx0:
                continue
            total = (table[bottom_row + sx1] - table[top_row + sx1]
                     - table[bottom_row + sx0] + table[top_row + sx0])
            alpha = total / ((sy1 - sy0) * (sx1 - sx0))
            if alpha >= 0.5:
                got.append((xx, yy, alpha))
    _GLYPH_COVERAGE[ckey] = got
    return got


_GLYPH_NP: dict[tuple, tuple] = {}


def _glyph_coverage_np(ckey, got, stride: int):
    np_key = (ckey, stride)
    entry = _GLYPH_NP.get(np_key)
    if entry is None:
        if len(_GLYPH_NP) > 65536:
            _GLYPH_NP.clear()
        if got:
            xs = _np.array([xx for xx, _, _ in got], dtype=_np.int32)
            ys = _np.array([yy for _, yy, _ in got], dtype=_np.int32)
            coords = ys.astype(_np.intp) * stride + xs.astype(_np.intp) * 4
            alphas = _np.array([al for _, _, al in got], dtype=_np.float64)
            min_x = int(xs.min())
            max_x = int(xs.max())
            min_y = int(ys.min())
            max_y = int(ys.max())
        else:
            xs = ys = coords = _np.zeros(0, dtype=_np.intp)
            alphas = _np.zeros(0, dtype=_np.float32)
            min_x = max_x = min_y = max_y = 0
        entry = (xs, ys, coords, alphas, min_x, max_x, min_y, max_y)
        _GLYPH_NP[np_key] = entry
    return entry


def _cache_pixels(cache):
    """``(rgba, width)`` for the runtime glyph cache, or ``None``.

    ``None`` when there is no cache -- rasterising needs a font library emtk
    does not depend on, so a checkout without one draws the atlas's visible
    placeholder instead, which is the same thing every other painter does.
    """
    if cache is None:
        return None
    key = id(cache)
    got = _CACHE_PIXELS.get(key)
    if got is None or got[0] != cache.version:
        image = cache.image
        got = (cache.version, bytes(image.tobytes()), int(image.shape[1]))
        _CACHE_PIXELS[key] = got
    return got[1], got[2]


def png_encode(width: int, height: int, rgba) -> bytes:
    """Pack an RGBA buffer as a PNG (colour type 6, no filter)."""
    def chunk(kind: bytes, payload: bytes) -> bytes:
        return (_struct.pack(">I", len(payload)) + kind + payload
                + _struct.pack(">I", _zlib.crc32(kind + payload) & 0xFFFFFFFF))

    raw = b"".join(
        b"\x00" + bytes(rgba[y * width * 4:(y + 1) * width * 4])
        for y in range(height))
    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", _struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", _zlib.compress(raw, 9))
            + chunk(b"IEND", b""))


def png_decode(data: bytes):
    """Unpack a simple PNG (8-bit RGBA, all filter types) -> ``(w, h, rgba)``."""
    assert data[:8] == b"\x89PNG\r\n\x1a\n", "not a PNG"
    pos = 8
    width = height = None
    idat = b""
    while pos < len(data):
        (length,), kind = _struct.unpack(">I", data[pos:pos + 4]), data[pos + 4:pos + 8]
        payload = data[pos + 8:pos + 8 + length]
        if kind == b"IHDR":
            width, height, depth, colour, _, _, interlace = _struct.unpack(
                ">IIBBBBB", payload)
            assert (depth, colour, interlace) == (8, 6, 0), "expected 8-bit RGBA"
        elif kind == b"IDAT":
            idat += payload
        pos += 12 + length
    if width is None or height is None:
        raise ValueError("PNG has no image header")
    raw = _zlib.decompress(idat)
    stride = width * 4
    out = bytearray(height * stride)
    prev = bytearray(stride)
    pos = 0
    for y in range(height):
        ft = raw[pos]
        pos += 1
        row = bytearray(raw[pos:pos + stride])
        pos += stride
        if ft == 1:      # Sub
            for i in range(4, stride):
                row[i] = (row[i] + row[i - 4]) & 255
        elif ft == 2:    # Up
            for i in range(stride):
                row[i] = (row[i] + prev[i]) & 255
        elif ft == 3:    # Average
            for i in range(stride):
                left = row[i - 4] if i >= 4 else 0
                row[i] = (row[i] + ((left + prev[i]) >> 1)) & 255
        elif ft == 4:    # Paeth
            for i in range(stride):
                a = row[i - 4] if i >= 4 else 0
                b = prev[i]
                c = prev[i - 4] if i >= 4 else 0
                pa, pb, pc = abs(b - c), abs(a - c), abs(a + b - 2 * c)
                pr = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                row[i] = (row[i] + pr) & 255
        out[y * stride:(y + 1) * stride] = row
        prev = row
    return width, height, out


def save_png(path, width: int, height: int, rgba) -> None:
    """Write pixels as a PNG file; folders that are missing are made."""
    path = _pathlib.Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(png_encode(width, height, rgba))


def _box_blur(np, image, half: int, axis: int):
    """Mean over ``2 * half + 1`` pixels along *axis*, the edge pixel repeated beyond it."""
    pad = [(0, 0)] * image.ndim
    pad[axis] = (half + 1, half)
    padded = np.pad(image, pad, mode="edge")
    total = np.cumsum(padded, axis=axis)
    n = image.shape[axis]
    upper = np.take(total, np.arange(2 * half + 1, 2 * half + 1 + n), axis=axis)
    lower = np.take(total, np.arange(0, n), axis=axis)
    return (upper - lower) / float(2 * half + 1)


def _paste(np, buffer, region, x0: int, y0: int):
    """*buffer* with *region* (float, RGBA) written back at ``x0, y0``."""
    out = buffer.copy()
    h, w = region.shape[:2]
    out[y0:y0 + h, x0:x0 + w] = np.clip(region + 0.5, 0, 255).astype(np.uint8)
    return out


try:
    import numpy as _np
except ImportError:
    _np = None

_BLEND_TABLES: dict[tuple[int, int, int, int], tuple[bytes, bytes, bytes, bytes]] = {}
_ROTATED_SCRATCH: dict[tuple, tuple[int, int, bytearray]] = {}


def _get_blend_tables(r: int, g: int, b: int, a: int) -> tuple[bytes, bytes, bytes, bytes]:
    key = (r, g, b, a)
    tables = _BLEND_TABLES.get(key)
    if tables is None:
        sa = a / 255.0
        inv_sa = 1.0 - sa
        tables = (
            bytes(int(r * sa + v * inv_sa) for v in range(256)),
            bytes(int(g * sa + v * inv_sa) for v in range(256)),
            bytes(int(b * sa + v * inv_sa) for v in range(256)),
            bytes(max(v, a) for v in range(256)),
        )
        if len(_BLEND_TABLES) < 512:
            _BLEND_TABLES[key] = tables
    return tables


class PixelPainter:
    """The painter contract, rasterised onto an RGBA buffer.

    What the two shipped painters could not do -- draw in a test with no
    toolkit and no window -- this one does: it draws into memory a test can
    hash, diff or write out as a PNG. Pure standard library, so a screenshot
    pipeline needs no numpy and no Qt.

    Colours are RGBA tuples as everywhere in emtk. Text is blitted from the
    baked atlas, so screenshots render real glyphs and are identical on every
    machine that runs the same commit.
    """

    #: A circle is computed, not approximated by a polygon (:func:`emtk.painter.fill_circle`).
    smooth_discs = _np is not None

    def __init__(self, width: int, height: int,
                 background=(0, 0, 0, 255), scale: float = 1.0):
        self.width = int(width)
        self.height = int(height)
        self.px = bytearray(self.width * self.height * 4)
        self.scale = float(scale)
        # Before the fill, not after: `_fill` clips, so a background that is
        # not the all-zero fast path below reaches a painter with no clip
        # stack at all.
        self._clips = [(0, 0, self.width, self.height)]
        if tuple(background[:3]) != (0, 0, 0):
            self._fill(0, 0, self.width, self.height, background)
        else:
            self.px[3::4] = bytes((int(background[3]),)) * (self.width * self.height)
        if _np is not None:
            self._np_buf = _np.frombuffer(self.px, dtype=_np.uint8).reshape((self.height, self.width, 4))
            self._np_buf_1d = _np.frombuffer(self.px, dtype=_np.uint8)
        else:
            self._np_buf = None
            self._np_buf_1d = None
        self._atlas = _load_atlas()
        #: Text size, as a multiple of the baked one. See :meth:`set_font_scale`.
        self._font_scale = 1.0
        self._font_spec = None
        self._font_size_ratio = 1.0
        self._font_bold = False

    # -- plumbing ---------------------------------------------------------- #

    def _clip(self):
        return self._clips[-1]

    @staticmethod
    def _rgba(colour):
        """RGB or RGBA tuples both arrive; RGBA leaves, alpha defaults on."""
        if len(colour) == 3:
            return (colour[0], colour[1], colour[2], 255)
        return tuple(colour)

    def push_clip(self, x, y, w, h) -> None:
        """Intersect with the current clip. Stored as whole pixels.

        Widget boxes arrive as floats; a clip is a range of pixels to write,
        and every consumer below indexes the buffer with it. Rounding once
        here beats each of them coercing -- and beats the bug that was: a
        float clip made ``range()`` raise from inside the glyph loop, but only
        once something had pushed a clip that was not the full canvas.
        """
        cx, cy, cw, ch = self._clip()
        x0, y0 = max(int(x), cx), max(int(y), cy)
        x1 = min(int(x + w), cx + cw)
        y1 = min(int(y + h), cy + ch)
        self._clips.append((x0, y0, max(0, x1 - x0), max(0, y1 - y0)))

    def pop_clip(self) -> None:
        if len(self._clips) > 1:
            self._clips.pop()

    def _fill(self, x, y, w, h, colour):
        cx, cy, cw, ch = self._clip()
        x0 = max(int(x), cx)
        y0 = max(int(y), cy)
        x1 = min(int(x + w), cx + cw)
        y1 = min(int(y + h), cy + ch)
        if x1 <= x0 or y1 <= y0:
            return
        r, g, b, a = self._rgba(colour)
        stride = self.width * 4
        if a <= 0:
            return  # blends to the pixel it covers, alpha included: max(alpha, 0)
        if a >= 255:
            # Opaque: the blend below is the colour itself, so a whole row is one slice write.
            # A window background on a tall canvas was ~0.1 s per fill pixel by pixel.
            row = bytes((int(r), int(g), int(b), 255)) * (x1 - x0)
            for yy in range(y0, y1):
                base = yy * stride + x0 * 4
                self.px[base : base + len(row)] = row
            return
        if _np is not None:
            sa = a / 255.0
            inv_sa = 1.0 - sa
            buf = self._np_buf if hasattr(self, "_np_buf") and self._np_buf is not None else _np.frombuffer(self.px, dtype=_np.uint8).reshape((self.height, self.width, 4))
            sub = buf[y0:y1, x0:x1]
            r_sa = int(r) * sa
            g_sa = int(g) * sa
            b_sa = int(b) * sa
            sub[:, :, 0] = (r_sa + sub[:, :, 0] * inv_sa).astype(_np.uint8)
            sub[:, :, 1] = (g_sa + sub[:, :, 1] * inv_sa).astype(_np.uint8)
            sub[:, :, 2] = (b_sa + sub[:, :, 2] * inv_sa).astype(_np.uint8)
            sub[:, :, 3] = _np.maximum(sub[:, :, 3], int(a))
            return
        # Translucent: every channel value v of the rectangle becomes one fixed
        # function of v, so it is a 256-entry table applied with bytes.translate
        # to each channel's strided slice of a row -- the same arithmetic as the
        # per-pixel blend, done in C. Per pixel, a modal backdrop over a
        # 1500x4000 screenshot took tens of seconds.
        tables = _get_blend_tables(int(r), int(g), int(b), int(a))
        span = (x1 - x0) * 4
        px = self.px
        for yy in range(y0, y1):
            base = yy * stride + x0 * 4
            for k, table in enumerate(tables):
                lane = slice(base + k, base + span, 4)
                px[lane] = bytes(px[lane]).translate(table)

    # -- the six required operations --------------------------------------- #

    def fill_rect(self, x, y, w, h, colour) -> None:
        self._fill(x, y, w, h, colour)

    def backdrop(self, x, y, w, h, colour, radius=0.0) -> None:
        """Blur what is drawn under *x, y, w, h* by *radius* (sigma, px), then tint it.

        The screenshot twin of the GPU painter's frosted backdrop
        (:meth:`emtk.quad_painter.QuadPainter.backdrop`): three box blurs, which make a
        Gaussian of that sigma. Needs numpy; without it the backdrop is the tint alone.
        """
        cx, cy, cw, ch = self._clip()
        x0, y0 = max(int(x), cx), max(int(y), cy)
        x1, y1 = min(int(x + w), cx + cw), min(int(y + h), cy + ch)
        sigma = float(radius)
        if x1 > x0 and y1 > y0 and sigma > 0.0:
            try:
                import numpy as np  # noqa: PLC0415
            except ImportError:  # pragma: no cover - numpy ships wherever emtk draws
                np = None
            if np is not None:
                buffer = np.frombuffer(self.px, np.uint8).reshape(self.height, self.width, 4)
                region = buffer[y0:y1, x0:x1].astype(np.float32)
                half = max(1, int(round((np.sqrt(4.0 * sigma * sigma + 1.0) - 1.0) / 2.0)))
                for axis in (0, 1, 0, 1, 0, 1):
                    region = _box_blur(np, region, half, axis)
                self.px[:] = _paste(np, buffer, region, x0, y0).tobytes()
        self._fill(x, y, w, h, colour)

    def stroke_rect(self, x, y, w, h, edge, fill=None, *, width=1.0) -> None:
        edge = self._rgba(edge)
        if fill is not None:
            self._fill(x, y, w, h, fill)
        t = max(0.0, min(float(width), w / 2, h / 2))
        self._fill(x, y, w, t, edge)
        self._fill(x, y + h - t, w, t, edge)
        self._fill(x, y, t, h, edge)
        self._fill(x + w - t, y, t, h, edge)

    def gradient_rect(self, x, y, w, h, stops, edge=None) -> None:
        cx, cy, cw, ch = self._clip()
        x0, x1 = max(int(x), cx), min(int(x + w), cx + cw)
        if x1 <= x0:
            return
        # The protocol's stops are colours, evenly spaced; ``(t, colour)``
        # pairs are accepted as well, which is what this painter took first.
        # Unpacking a bare RGBA tuple as a pair raised, so every
        # ``add_rect_filled_multi_color`` through this painter did.
        if stops and not (len(stops[0]) == 2
                          and isinstance(stops[0][1], (tuple, list))):
            n = max(len(stops) - 1, 1)
            stops = [(k / n, c) for k, c in enumerate(stops)]
        pts = [(float(t), self._rgba(c)) for t, c in stops]
        span = max(1.0, float(w))
        for xx in range(x0, x1):
            t = (xx - x) / span
            lo = pts[0]
            hi = pts[-1]
            for k in range(len(pts) - 1):
                if pts[k][0] <= t <= pts[k + 1][0]:
                    lo, hi = pts[k], pts[k + 1]
                    break
            span2 = (hi[0] - lo[0]) or 1.0
            f = max(0.0, min(1.0, (t - lo[0]) / span2))
            colour = tuple(int(lo[1][i] + (hi[1][i] - lo[1][i]) * f)
                           for i in range(4))
            self._fill(xx, y, 1, h, colour)

    def box_has_colour(self, x, y, w, h, colour) -> bool:
        """Whether every possibly touched pixel in a box is already opaque *colour*."""
        import math

        rgba = self._rgba(colour)
        if rgba[3] != 255:
            return False
        cx, cy, cw, ch = self._clip()
        left = max(0, cx, math.floor(x))
        right = min(self.width, cx + cw, math.floor(x + w) + 1)
        top = max(0, cy, math.floor(y))
        bottom = min(self.height, cy + ch, math.floor(y + h) + 1)
        if right <= left or bottom <= top:
            return True
        row = bytes(rgba) * (right - left)
        for yy in range(top, bottom):
            offset = (yy * self.width + left) * 4
            if self.px[offset:offset + len(row)] != row:
                return False
        return True

    def fill_convex(self, points, colour) -> None:
        """Fill a convex polygon with a smooth rim, as :class:`~emtk.quad_painter.QuadPainter`.

        One too thin to have an inside, and any without numpy, is filled hard-edged.
        """
        import math

        vertices = [(float(x), float(y)) for x, y in points]
        if len(vertices) < 3 or not all(abs(v) < 1e7 for xy in vertices for v in xy):
            return
        if _np is not None and type(self).fill_triangle is PixelPainter.fill_triangle:
            from . import soft_edges  # noqa: PLC0415

            mesh = soft_edges.convex(vertices)
            if mesh is not None:
                core, corners, uv = mesh
                inside = _np.zeros((len(core) + 2 * len(corners), 3, 2))
                inside[len(core):] = uv[:, soft_edges.TRIANGLES].reshape(-1, 3, 2)
                self._fill_soft(_np.concatenate((core, corners[:, soft_edges.TRIANGLES]
                                                 .reshape(-1, 3, 2))), inside, colour)
                return
        if self._rgba(colour)[3] != 255:
            for index in range(1, len(vertices) - 1):
                self.fill_triangle(vertices[0], vertices[index], vertices[index + 1], colour)
            return
        cx, cy, cw, ch = self._clip()
        top = max(cy, math.floor(min(y for x, y in vertices)))
        bottom = min(cy + ch, math.floor(max(y for x, y in vertices)) + 1)
        edges = list(zip(vertices, vertices[1:] + vertices[:1]))
        ox, oy = vertices[0]
        area = sum((ax - ox) * (by - oy) - (ay - oy) * (bx - ox)
                   for (ax, ay), (bx, by) in edges)
        if area == 0.0:
            return
        for yy in range(top, bottom):
            scan = yy + 0.5
            cuts: list[float] = []
            for (ax, ay), (bx, by) in edges:
                if ay == by:
                    if scan == ay:
                        cuts.extend((ax, bx))
                elif min(ay, by) <= scan <= max(ay, by):
                    cuts.append(ax + (scan - ay) * (bx - ax) / (by - ay))
            if len(cuts) >= 2:
                left = max(cx, math.ceil(min(cuts) - 0.5))
                right = min(cx + cw, math.floor(max(cuts) - 0.5) + 1)
                if right > left:
                    self._fill(left, yy, right - left, 1, colour)

    def fill_triangle(self, p0, p1, p2, colour) -> None:
        (x0, y0), (x1, y1), (x2, y2) = p0, p1, p2
        minx = max(int(min(x0, x1, x2)), self._clip()[0])
        maxx = min(int(max(x0, x1, x2)) + 1, self._clip()[0] + self._clip()[2])
        miny = max(int(min(y0, y1, y2)), self._clip()[1])
        maxy = min(int(max(y0, y1, y2)) + 1, self._clip()[1] + self._clip()[3])
        if maxx <= minx or maxy <= miny:
            return
        den = (y1 - y2) * (x0 - x2) + (x2 - x1) * (y0 - y2)
        if den == 0:
            return
        r, g, b, a = self._rgba(colour)
        stride = self.width * 4
        sa = a / 255.0
        inv_sa = 1.0 - sa
        r_sa = r * sa
        g_sa = g * sa
        b_sa = b * sa
        px = self.px
        a01, a02 = y1 - y2, x2 - x1
        b01, b02 = y2 - y0, x0 - x2
        for yy in range(miny, maxy):
            fy = yy + 0.5
            ry0 = a02 * (fy - y2)
            ry1 = b02 * (fy - y2)
            o = yy * stride + minx * 4
            for xx in range(minx, maxx):
                fx = xx + 0.5
                w0 = (a01 * (fx - x2) + ry0) / den
                w1 = (b01 * (fx - x2) + ry1) / den
                if w0 >= 0 and w1 >= 0 and 1.0 - w0 - w1 >= 0:
                    px[o] = int(r_sa + px[o] * inv_sa)
                    px[o + 1] = int(g_sa + px[o + 1] * inv_sa)
                    px[o + 2] = int(b_sa + px[o + 2] * inv_sa)
                    px[o + 3] = max(px[o + 3], a)
                o += 4

    #: Candidate pixels rasterised per numpy pass in :meth:`fill_triangles`: bounds the
    #: temporaries (a dozen arrays this long) whatever the triangles cover.
    _RASTER_CHUNK = 1 << 18

    def fill_rects(self, rects, colour) -> None:
        """Fill ``(n, 4)`` rectangles (``x, y, w, h``) in one colour: :meth:`fill_rect`'s pixels,
        byte for byte, in one numpy pass.

        Each rectangle covers the whole pixels :meth:`_fill` would (``int()`` truncation, the
        clip); the covers are counted on the rectangles' joint box and each covered pixel gets
        the one blend once per cover -- for one colour the order does not matter.
        """
        np = _np
        if (np is None or type(self).fill_rect is not PixelPainter.fill_rect
                or type(self)._fill is not PixelPainter._fill):
            tolist = getattr(rects, "tolist", None)
            for x, y, w, h in (tolist() if callable(tolist) else rects):
                self.fill_rect(x, y, w, h, colour)
            return
        R = np.asarray(rects, dtype=float).reshape(-1, 4)
        if not len(R):
            return
        r, g, b, a = self._rgba(colour)
        if a <= 0:
            return
        R = R[np.isfinite(R).all(axis=1)]
        x, y, w, h = R[:, 0], R[:, 1], R[:, 2], R[:, 3]
        cx, cy, cw, ch = self._clip()
        x0 = np.maximum(np.trunc(x), cx)
        y0 = np.maximum(np.trunc(y), cy)
        x1 = np.minimum(np.trunc(x + w), cx + cw)
        y1 = np.minimum(np.trunc(y + h), cy + ch)
        keep = (x1 > x0) & (y1 > y0)
        if not keep.any():
            return
        x0, y0 = x0[keep].astype(np.int64), y0[keep].astype(np.int64)
        x1, y1 = x1[keep].astype(np.int64), y1[keep].astype(np.int64)
        bx0, by0 = int(x0.min()), int(y0.min())
        bw, bh = int(x1.max()) - bx0, int(y1.max()) - by0
        cover = np.zeros((bh + 1, bw + 1), dtype=np.int32)
        np.add.at(cover, (y0 - by0, x0 - bx0), 1)
        np.add.at(cover, (y0 - by0, x1 - bx0), -1)
        np.add.at(cover, (y1 - by0, x0 - bx0), -1)
        np.add.at(cover, (y1 - by0, x1 - bx0), 1)
        cover = cover.cumsum(axis=0).cumsum(axis=1)[:bh, :bw]
        sub = self._np_buf[by0:by0 + bh, bx0:bx0 + bw]
        if a >= 255:
            hit = cover > 0
            sub[hit] = (int(r), int(g), int(b), 255)
            return
        sa = a / 255.0
        inv_sa = 1.0 - sa
        for k in range(1, int(cover.max()) + 1):
            hit = cover >= k
            for lane, value in ((0, int(r) * sa), (1, int(g) * sa), (2, int(b) * sa)):
                sub[..., lane][hit] = (value + sub[..., lane][hit] * inv_sa).astype(np.uint8)
            sub[..., 3][hit] = np.maximum(sub[..., 3][hit], int(a))

    def polyline(self, points, width, colour, closed=False) -> None:
        """Stroke a path as :class:`~emtk.quad_painter.QuadPainter` does: smooth edges, and hard
        ones on whole pixels for a path of only horizontal and vertical segments."""
        from .painter import stroke_segments  # noqa: PLC0415

        if _np is None or type(self).fill_triangle is not PixelPainter.fill_triangle:
            stroke_segments(self, points, width, colour, closed)
            return
        from . import soft_edges  # noqa: PLC0415

        a, b = soft_edges.segments_of(points, closed)
        if not len(a) or not width > 0.0:
            return
        if soft_edges.axis_aligned(a, b):
            self.fill_rects(soft_edges.hard_rects(a, b, width * 0.5), colour)
            return
        if closed and len(a) > 2:
            a = soft_edges.snap_box(a, width * 0.5)
            b = _np.roll(a, -1, axis=0)
        corners, uv = soft_edges.stroke_quads(a, b, width * 0.5)
        self._fill_soft(corners[:, soft_edges.TRIANGLES].reshape(-1, 3, 2),
                        uv[:, soft_edges.TRIANGLES].reshape(-1, 3, 2), colour)

    def _fill_soft(self, triangles, uv, colour) -> None:
        """Fill triangles whose *uv* carries the distance to the shape's edge: what ``ui.wgsl``
        does with them, one colour, blended once per cover."""
        np = _np
        from .soft_edges import coverage  # noqa: PLC0415

        a = self._rgba(colour)[3] / 255.0
        if a <= 0.0:
            return
        seen = np.zeros(0)
        lowest = 0
        for pixel, weights, t in self._raster(triangles):
            at = np.einsum("ij,ijk->ik", weights, uv[t])
            part = np.where(at[:, 1] < -0.5, coverage(at[:, 0], at[:, 1]), 1.0) * a
            with np.errstate(divide="ignore"):
                clear = np.log1p(-np.minimum(part, 1.0))
            low = int(pixel.min())
            high = int(pixel.max()) + 1
            if not seen.size:
                lowest, seen = low, np.zeros(high - low)
            elif low < lowest or high > lowest + seen.size:
                grown = np.zeros(max(high, lowest + seen.size) - min(low, lowest))
                grown[lowest - min(low, lowest):][:seen.size] = seen
                lowest, seen = min(low, lowest), grown
            seen[low - lowest:high - lowest] += np.bincount(pixel - low, weights=clear,
                                                            minlength=high - low)
        self._blend_parts(np.flatnonzero(seen) + lowest, seen[seen != 0.0], colour)

    def _blend_parts(self, pixel, clear, colour) -> None:
        """Blend *colour* over the pixels, ``exp(clear)`` of what was there showing through."""
        if not len(pixel):
            return
        np = _np
        keep = np.exp(clear)
        r, g, b, _a = self._rgba(colour)
        buf = self._np_buf_1d
        base = pixel * 4
        for lane, value in ((0, r), (1, g), (2, b)):
            buf[base + lane] = np.rint(value * (1.0 - keep) + buf[base + lane] * keep).astype(np.uint8)
        buf[base + 3] = np.rint(255.0 * (1.0 - keep) + buf[base + 3] * keep).astype(np.uint8)

    def _raster(self, triangles):
        """The pixel centres each triangle covers: yields ``(pixel, weights (n, 3), triangle)``.

        A centre on the edge that two triangles share belongs to one of them (the centres are
        moved by a ten-thousandth of a pixel), as on the graphics card.
        """
        np = _np
        tri = np.asarray(triangles, dtype=float).reshape(-1, 3, 2)
        number = np.arange(len(tri))
        fine = (np.abs(tri) < 1e7).all(axis=(1, 2))  # as QuadPainter: neither NaN nor far out
        tri, number = tri[fine], number[fine]
        if not len(tri):
            return
        x, y = tri[:, :, 0], tri[:, :, 1]
        cx, cy, cw, ch = self._clip()
        minx = np.clip(np.floor(x.min(axis=1)), cx, cx + cw)
        maxx = np.clip(np.ceil(x.max(axis=1)), cx, cx + cw)
        miny = np.clip(np.floor(y.min(axis=1)), cy, cy + ch)
        maxy = np.clip(np.ceil(y.max(axis=1)), cy, cy + ch)
        den = (y[:, 1] - y[:, 2]) * (x[:, 0] - x[:, 2]) + (x[:, 2] - x[:, 1]) * (y[:, 0] - y[:, 2])
        keep = (maxx > minx) & (maxy > miny) & (den != 0)
        if not keep.any():
            return
        x, y, den, number = x[keep], y[keep], den[keep], number[keep]
        minx, miny = minx[keep].astype(np.int64), miny[keep].astype(np.int64)
        wide = maxx[keep].astype(np.int64) - minx
        # each row of a triangle's box is one run, clipped to the triangle: a long thin segment
        # has a box a hundred times its size
        rows = maxy[keep].astype(np.int64) - miny
        t = np.repeat(np.arange(len(rows)), rows)
        yy = miny[t] + np.arange(len(t)) - np.repeat(np.cumsum(rows) - rows, rows)
        fy = yy + 0.5 + 0.7e-4
        lo = np.full(len(t), np.inf)
        hi = np.full(len(t), -np.inf)
        for k in range(3):
            x0, y0, x1, y1 = x[t, k], y[t, k], x[t, k - 2], y[t, k - 2]
            cut = ((y0 <= fy) & (fy < y1)) | ((y1 <= fy) & (fy < y0))
            with np.errstate(divide="ignore", invalid="ignore"):
                at = np.where(cut, x0 + (fy - y0) * (x1 - x0) / (y1 - y0), np.nan)
            lo, hi = np.fmin(lo, at), np.fmax(hi, at)
        with np.errstate(invalid="ignore"):
            first = np.where(hi > lo, np.maximum(np.ceil(lo - 0.5 - 1e-4), minx[t]), 0)
            last = np.where(hi > lo, np.minimum(np.ceil(hi - 0.5 - 1e-4), minx[t] + wide[t]), 0)
        first = first.astype(np.int64)
        count = np.maximum(last.astype(np.int64) - first, 0)
        used = count > 0
        t, yy, fy, first, count = t[used], yy[used], fy[used], first[used], count[used]
        ends = np.cumsum(count)
        start = 0
        while start < len(t):
            done = int(ends[start - 1]) if start else 0
            stop = max(int(np.searchsorted(ends, done + self._RASTER_CHUNK, side="right")), start + 1)
            sel = slice(start, stop)
            n = count[sel]
            tt = np.repeat(t[sel], n)
            xx = np.repeat(first[sel], n) + np.arange(int(n.sum())) - np.repeat(np.cumsum(n) - n, n)
            row = np.repeat(yy[sel], n)
            fx = xx + 0.5 + 1e-4
            ry = np.repeat(fy[sel], n) - y[tt, 2]
            rx = fx - x[tt, 2]
            w0 = ((y[tt, 1] - y[tt, 2]) * rx + (x[tt, 2] - x[tt, 1]) * ry) / den[tt]
            w1 = ((y[tt, 2] - y[tt, 0]) * rx + (x[tt, 0] - x[tt, 2]) * ry) / den[tt]
            yield (row * self.width + xx, np.stack((w0, w1, 1.0 - w0 - w1), axis=1), number[tt])
            start = stop

    def fill_triangles(self, triangles, colour) -> None:
        """Fill an ``(n, 3, 2)`` block of triangles in one colour: :meth:`fill_triangle`'s
        pixels, byte for byte, without a Python loop per pixel.

        Every candidate pixel of every triangle's box is tested with :meth:`fill_triangle`'s
        own barycentric arithmetic (the same float operations in the same order), so the
        covered set is the same. One colour blended onto a pixel *k* times is the same blend
        applied *k* times whatever the order the triangles came in, so the covered pixels are
        counted and blended once per cover. A triangle with a non-finite corner is skipped:
        the per-triangle path raises on it.
        """
        np = _np
        if np is None or type(self).fill_triangle is not PixelPainter.fill_triangle:
            for p0, p1, p2 in triangles:
                self.fill_triangle(p0, p1, p2, colour)
            return
        tri = np.asarray(triangles, dtype=float).reshape(-1, 3, 2)
        if not len(tri):
            return
        tri = tri[np.isfinite(tri).all(axis=(1, 2))]
        x0, y0 = tri[:, 0, 0], tri[:, 0, 1]
        x1, y1 = tri[:, 1, 0], tri[:, 1, 1]
        x2, y2 = tri[:, 2, 0], tri[:, 2, 1]
        cx, cy, cw, ch = self._clip()
        # int() truncates towards zero; the clip bounds are whole pixels
        minx = np.maximum(np.trunc(np.minimum(np.minimum(x0, x1), x2)), cx)
        maxx = np.minimum(np.trunc(np.maximum(np.maximum(x0, x1), x2)) + 1, cx + cw)
        miny = np.maximum(np.trunc(np.minimum(np.minimum(y0, y1), y2)), cy)
        maxy = np.minimum(np.trunc(np.maximum(np.maximum(y0, y1), y2)) + 1, cy + ch)
        den = (y1 - y2) * (x0 - x2) + (x2 - x1) * (y0 - y2)
        keep = (maxx > minx) & (maxy > miny) & (den != 0)
        if not keep.any():
            return
        x0, y0, x1, y1, x2, y2, den = (v[keep] for v in (x0, y0, x1, y1, x2, y2, den))
        minx, maxx = minx[keep].astype(np.int64), maxx[keep].astype(np.int64)
        miny, maxy = miny[keep].astype(np.int64), maxy[keep].astype(np.int64)
        a01, a02 = y1 - y2, x2 - x1
        b01, b02 = y2 - y0, x0 - x2
        # each triangle's box as bands of rows, none over the chunk size
        bw = maxx - minx
        rows = np.maximum(1, self._RASTER_CHUNK // bw)
        bands = -(-(maxy - miny) // rows)
        band_tri = np.repeat(np.arange(len(bw)), bands)
        band_k = np.arange(len(band_tri)) - np.repeat(np.cumsum(bands) - bands, bands)
        band_y0 = miny[band_tri] + band_k * rows[band_tri]
        band_h = np.minimum(rows[band_tri], maxy[band_tri] - band_y0)
        band_n = bw[band_tri] * band_h
        hits = []
        start = 0
        ends = np.cumsum(band_n)
        while start < len(band_tri):
            # as many bands as fit in a chunk, at least one
            stop = int(np.searchsorted(ends, (ends[start - 1] if start else 0) + self._RASTER_CHUNK,
                                       side="right"))
            stop = max(stop, start + 1)
            sel = slice(start, stop)
            t = np.repeat(band_tri[sel], band_n[sel])
            local = np.arange(len(t)) - np.repeat(np.cumsum(band_n[sel]) - band_n[sel], band_n[sel])
            w = bw[t]
            xx = minx[t] + local % w
            yy = np.repeat(band_y0[sel], band_n[sel]) + local // w
            fx = xx + 0.5
            fy = yy + 0.5
            ty2, tx2 = y2[t], x2[t]
            ry0 = a02[t] * (fy - ty2)
            ry1 = b02[t] * (fy - ty2)
            w0 = (a01[t] * (fx - tx2) + ry0) / den[t]
            w1 = (b01[t] * (fx - tx2) + ry1) / den[t]
            inside = (w0 >= 0) & (w1 >= 0) & (1.0 - w0 - w1 >= 0)
            hits.append(yy[inside] * self.width + xx[inside])
            start = stop
        covered = np.concatenate(hits)
        if not covered.size:
            return
        pixel, times = np.unique(covered, return_counts=True)
        r, g, b, a = self._rgba(colour)
        sa = a / 255.0
        inv_sa = 1.0 - sa
        buf = self._np_buf_1d
        for k in range(1, int(times.max()) + 1):
            base = (pixel if k == 1 else pixel[times >= k]) * 4
            for lane, value in ((0, r * sa), (1, g * sa), (2, b * sa)):
                buf[base + lane] = (value + buf[base + lane] * inv_sa).astype(np.uint8)
            buf[base + 3] = np.maximum(buf[base + 3], a)

    def markers(self, points, marker, fill_shape, line_shape, fill, outline, radius, weight) -> None:
        """One marker shape at every point, with the smooth edges of the shader."""
        if not len(points):
            return
        if _np is None or type(self).fill_triangle is not PixelPainter.fill_triangle:
            from .implot_items import _get_marker_triangles  # noqa: PLC0415

            f_tris, l_tris = _get_marker_triangles(marker, fill_shape, line_shape, radius, weight)
            for px, py in points:
                for tris, colour in ((f_tris, fill), (l_tris, outline)):
                    for tri in tris if colour is not None else ():
                        self.fill_triangle(*((px + x, py + y) for x, y in tri), colour)
            return
        centres = _np.asarray(points, dtype=float).reshape(-1, 2)
        centres = centres[_np.isfinite(centres).all(axis=1)]
        both = fill is not None and outline is not None
        varies = any(isinstance(v, (list, _np.ndarray)) for v in (fill, outline, radius))
        same = both and not varies and self._rgba(fill) == self._rgba(outline) \
            and self._rgba(fill)[3] >= 255
        if not varies and (same or not both):  # one colour: the order of the points does not show
            self._marker_block(centres, fill_shape, line_shape, fill, outline, radius, weight, same)
            return
        for k, centre in enumerate(centres):  # a point's fill covers the outline of the one before
            one = [v[k] if isinstance(v, (list, _np.ndarray)) else v for v in (fill, outline, radius)]
            for f, o in ((one[0], None), (None, one[1])):
                if f is not None or o is not None:
                    self._marker_block(centre[None], fill_shape, line_shape, f, o, one[2], weight, False)

    def _marker_block(self, centres, fill_shape, line_shape, fill, outline, radius, weight,
                      same) -> None:
        """Markers of one colour, blended together."""
        from . import soft_edges  # noqa: PLC0415

        np = _np
        colour = fill if fill is not None else outline
        radius = float(radius)
        # one shape rasterised about every centre: the pixels of its box, the offsets of the centre
        cx, cy, cw, ch = self._clip()
        reach = radius + float(weight) + 1.5
        near = ((centres[:, 0] > cx - reach) & (centres[:, 0] < cx + cw + reach)
                & (centres[:, 1] > cy - reach) & (centres[:, 1] < cy + ch + reach))
        centres = centres[near]
        for quads, uv, _role in soft_edges.marker_quads(
                centres, fill_shape, line_shape, fill is not None, outline is not None,
                radius, float(weight), same) if len(centres) else ():
            corners = quads.reshape(-1, 4, 2)
            at = uv.reshape(-1, 4, 2)
            if fill_shape is not None and len(fill_shape) > 8:
                self._fill_discs(corners, at, colour)
            else:
                self._fill_soft(corners[:, soft_edges.TRIANGLES].reshape(-1, 3, 2),
                                at[:, soft_edges.TRIANGLES].reshape(-1, 3, 2), colour)

    def _fill_discs(self, corners, uv, colour) -> None:
        """Discs or rings, given as the quads of :func:`emtk.soft_edges.disc_quads`."""
        from .soft_edges import coverage  # noqa: PLC0415

        np = _np
        a = self._rgba(colour)[3] / 255.0
        sound = (np.abs(corners) < 1e7).all(axis=(1, 2))
        corners, uv = corners[sound], uv[sound]
        if not len(corners):
            return
        x0, y0 = corners[:, 0, 0], corners[:, 0, 1]
        size = corners[:, 2, 0] - x0
        across = (uv[:, 1, 0] - uv[:, 0, 0]) / size  # u per pixel: one over the radius
        side = int(np.ceil(size.max())) + 1
        cx, cy, cw, ch = self._clip()
        # the part of the canvas that the discs touch
        left = max(int(np.floor(x0.min())), cx)
        top = max(int(np.floor(y0.min())), cy)
        wide = min(int(np.ceil((x0 + size).max())), cx + cw) - left
        high = min(int(np.ceil((y0 + size).max())), cy + ch) - top
        if wide <= 0 or high <= 0:
            return
        grid = np.arange(side)
        clear = np.zeros(wide * high)
        step = max(self._RASTER_CHUNK // (side * side), 1)
        for k in range(0, len(corners), step):
            part = slice(k, k + step)
            ox, oy = x0[part][:, None], y0[part][:, None]
            px = np.floor(ox) + grid[None, :]
            py = np.floor(oy) + grid[None, :]
            dx, dy = px + 0.5 - ox, py + 0.5 - oy
            per, far = across[part][:, None], size[part][:, None]
            in_x = (dx > 0.0) & (dx < far) & (px >= left) & (px < left + wide)
            in_y = (dy > 0.0) & (dy < far) & (py >= top) & (py < top + high)
            inside = in_y[:, :, None] & in_x[:, None, :]
            disc, row, column = np.nonzero(inside)
            covered = coverage(uv[part, 0, 0][disc] + (dx * per)[disc, column],
                               uv[part, 0, 1][disc] - (dy * per)[disc, row],
                               1.0 / across[part][disc]) * a
            pixel = (py[disc, row] - top) * wide + px[disc, column] - left
            with np.errstate(divide="ignore"):
                clear += np.bincount(pixel.astype(np.int64),
                                     weights=np.log1p(-np.minimum(covered, 1.0)),
                                     minlength=clear.size)
        hit = np.flatnonzero(clear)
        self._blend_parts((hit // wide + top) * self.width + hit % wide + left, clear[hit], colour)

    def gradient_triangle(self, p0, p1, p2, c0, c1, c2) -> None:
        """Fill a triangle, the colour interpolated from its corners.

        The same pixel-centre coverage rule as :meth:`fill_triangle`, so a
        mesh drawn with gradients and one drawn flat cover the same pixels;
        only the colour differs, and it is the barycentric mix, alpha
        included.
        """
        (x0, y0), (x1, y1), (x2, y2) = p0, p1, p2
        cx, cy, cw, ch = self._clip()
        minx = max(int(min(x0, x1, x2)), cx)
        maxx = min(int(max(x0, x1, x2)) + 1, cx + cw)
        miny = max(int(min(y0, y1, y2)), cy)
        maxy = min(int(max(y0, y1, y2)) + 1, cy + ch)
        den = (y1 - y2) * (x0 - x2) + (x2 - x1) * (y0 - y2)
        if den == 0:
            return
        a, b, c = self._rgba(c0), self._rgba(c1), self._rgba(c2)
        stride = self.width * 4
        px = self.px
        for yy in range(miny, maxy):
            fy = yy + 0.5
            for xx in range(minx, maxx):
                fx = xx + 0.5
                w0 = ((y1 - y2) * (fx - x2) + (x2 - x1) * (fy - y2)) / den
                w1 = ((y2 - y0) * (fx - x2) + (x0 - x2) * (fy - y2)) / den
                w2 = 1.0 - w0 - w1
                if w0 < 0 or w1 < 0 or w2 < 0:
                    continue
                r = a[0] * w0 + b[0] * w1 + c[0] * w2
                g = a[1] * w0 + b[1] * w1 + c[1] * w2
                bl = a[2] * w0 + b[2] * w1 + c[2] * w2
                al = a[3] * w0 + b[3] * w1 + c[3] * w2
                o = yy * stride + xx * 4
                sa = al / 255.0
                px[o] = int(r * sa + px[o] * (1 - sa))
                px[o + 1] = int(g * sa + px[o + 1] * (1 - sa))
                px[o + 2] = int(bl * sa + px[o + 2] * (1 - sa))
                px[o + 3] = max(px[o + 3], int(al))

    def image_triangle(self, p0, p1, p2, handle, uv0=(0.0, 0.0),
                       uv1=(1.0, 0.0), uv2=(1.0, 1.0),
                       tint=(255, 255, 255, 255)) -> None:
        """Map the ``uv`` triangle of a :class:`~emtk.texture.Texture` onto a
        screen triangle, nearest texel, tinted.

        Any other handle is opaque and fills the triangle with *tint*, the
        fallback every painter gives an image it cannot read.
        """
        from .texture import Texture
        if not isinstance(handle, Texture):
            self.fill_triangle(p0, p1, p2, tint)
            return
        (x0, y0), (x1, y1), (x2, y2) = p0, p1, p2
        cx, cy, cw, ch = self._clip()
        minx = max(int(min(x0, x1, x2)), cx)
        maxx = min(int(max(x0, x1, x2)) + 1, cx + cw)
        miny = max(int(min(y0, y1, y2)), cy)
        maxy = min(int(max(y0, y1, y2)) + 1, cy + ch)
        den = (y1 - y2) * (x0 - x2) + (x2 - x1) * (y0 - y2)
        if den == 0:
            return
        tr, tg, tb, ta = self._rgba(tint)
        tw, th, tpx = handle.width, handle.height, handle.px
        stride = self.width * 4
        px = self.px
        for yy in range(miny, maxy):
            fy = yy + 0.5
            for xx in range(minx, maxx):
                fx = xx + 0.5
                w0 = ((y1 - y2) * (fx - x2) + (x2 - x1) * (fy - y2)) / den
                w1 = ((y2 - y0) * (fx - x2) + (x0 - x2) * (fy - y2)) / den
                w2 = 1.0 - w0 - w1
                if w0 < 0 or w1 < 0 or w2 < 0:
                    continue
                u = uv0[0] * w0 + uv1[0] * w1 + uv2[0] * w2
                v = uv0[1] * w0 + uv1[1] * w1 + uv2[1] * w2
                sx = min(max(int(u * tw), 0), tw - 1)
                sy = min(max(int(v * th), 0), th - 1)
                si = (sy * tw + sx) * 4
                sr, sg, sb, sa_ = tpx[si], tpx[si + 1], tpx[si + 2], tpx[si + 3]
                al = (sa_ * ta) // 255
                if not al:
                    continue
                o = yy * stride + xx * 4
                s = al / 255.0
                px[o] = int((sr * tr) // 255 * s + px[o] * (1 - s))
                px[o + 1] = int((sg * tg) // 255 * s + px[o + 1] * (1 - s))
                px[o + 2] = int((sb * tb) // 255 * s + px[o + 2] * (1 - s))
                px[o + 3] = max(px[o + 3], al)

    def text(self, x, y, w, h, align, string, colour, bold=False) -> None:
        """Draw *string* aligned inside the box; a colour pictogram in it as an image.

        The runs and their layout are :func:`emtk.icons.draw_caption`'s, measured
        exactly as :meth:`text_width` measures them.
        """
        runs = pictogram_runs(string)
        if runs is None:
            self._text_run(x, y, w, h, align, string, colour, bold)
            return
        draw_caption(self, runs, x, y, w, h, align, colour, bold, self._text_run,
                     self._text_run_width, self.line_height())

    def _text_run(self, x, y, w, h, align, string, colour, bold=False) -> None:
        """Blit *string* from the baked atlas, one glyph cell per character.

        Two things here are easy to get backwards, and getting either wrong
        gives text a screenshot is no use with.

        The first is the direction of :attr:`~emtk.font.Atlas.render_scale`:
        it is logical pixels *per baked texel*, so texel measurements are
        multiplied by it, never divided. Dividing gives glyphs roughly four
        times too big, which is text that swallows the window.

        The second is the downsample. The atlas is baked at four times the
        point size precisely so a glyph can be filtered down to a screen
        pixel; taking the single nearest texel throws that away and gives the
        jagged edges the supersampling was paid for to avoid. So each
        destination pixel averages the texels it actually covers -- more
        arithmetic than a nearest lookup, but this painter draws documentation
        screenshots and golden images, not frames.
        """
        if not string:
            return
        if self._font_spec is not None:
            from .font_render import draw_text
            draw_text(self, self._font_spec, self.scale * self._font_scale,
                      x, y, w, h, align, string, colour, bold)
            return
        bold = bold or self._font_bold
        atlas = self._atlas
        text_scale = self.scale * self._font_scale * self._font_size_ratio
        shrink = atlas.render_scale * text_scale
        if shrink <= 0.0:
            return
        string = display(string)    # one glyph cell per grapheme cluster
        advance = atlas.advance() * text_scale
        span = advance * len(string)
        pen_x = (x + w - span if align & ALIGN_RIGHT
                 else x + (w - span) * 0.5 if align & ALIGN_HCENTER else x)
        ascent, pad, cell_h = atlas.ascent, atlas.pad, atlas.cell[1]
        baseline = (y + h * 0.5 + (ascent - (cell_h - 2 * pad) * 0.5) * shrink
                    if align & ALIGN_VCENTER else y + ascent * shrink)
        # The pen sits a fixed (pad, pad + ascent) inside every cell, so a
        # glyph's quad is the whole cell placed relative to the baseline and
        # no per-glyph bearing is needed -- the baker guarantees that, and
        # `quad_painter` places its quads the same way.
        top = baseline - (ascent + pad) * shrink
        left = pen_x - pad * shrink
        cx, cy, cw, ch = self._clip()
        r, g, b, a = self._rgba(colour)
        baked_w, _baked_h, baked = _atlas_pixels()
        stride = self.width * 4
        sa = a / 255.0
        texels = 1.0 / shrink          # baked texels covered by one pixel
        px = self.px
        x_end, y_end = cx + cw, cy + ch
        buf = self._np_buf_1d if hasattr(self, "_np_buf_1d") and self._np_buf_1d is not None else (_np.frombuffer(self.px, dtype=_np.uint8) if _np is not None else None)
        if buf is not None:
            for index, char in enumerate(string):
                cell = atlas.cell_of(char, bold=bold)
                if cell is None:
                    continue
                u, v, gw, gh = cell
                if v < atlas.baked_height:
                    src, src_w = baked, baked_w
                    key = ("baked", u, v, gw, gh)
                else:
                    half = _cache_pixels(atlas.cache)
                    if half is None:
                        continue
                    src, src_w = half
                    v -= atlas.baked_height
                    key = ("cache", id(atlas.cache), atlas.cache.version, u, v, gw, gh)
                x0 = left + index * advance
                coverage = _glyph_coverage(key, src, src_w, u, v, gw, gh, x0, top, shrink, texels)
                xs, ys, coords, alphas, min_x, max_x, min_y, max_y = _glyph_coverage_np((key, x0, top, shrink), coverage, stride)
                if len(coords):
                    if min_x >= cx and max_x < x_end and min_y >= cy and max_y < y_end:
                        c, al = coords, alphas
                    else:
                        mask = (xs >= cx) & (xs < x_end) & (ys >= cy) & (ys < y_end)
                        if not mask.any():
                            continue
                        c, al = coords[mask], alphas[mask]
                    s = (sa * al / 255.0)
                    inv = 1.0 - s
                    buf[c] = (r * s + buf[c] * inv).astype(_np.uint8)
                    buf[c + 1] = (g * s + buf[c + 1] * inv).astype(_np.uint8)
                    buf[c + 2] = (b * s + buf[c + 2] * inv).astype(_np.uint8)
                    buf[c + 3] = _np.maximum(buf[c + 3], (a * al / 255.0).astype(_np.uint8))
            return

        table = []
        for al in range(256):
            s_al = sa * al / 255.0
            table.append((r * s_al, g * s_al, b * s_al, 1 - s_al, int(a * al / 255)))
        for index, char in enumerate(string):
            cell = atlas.cell_of(char, bold=bold)
            if cell is None:
                continue
            u, v, gw, gh = cell
            if v < atlas.baked_height:
                src, src_w = baked, baked_w
                key = ("baked", u, v, gw, gh)
            else:
                half = _cache_pixels(atlas.cache)
                if half is None:
                    continue
                src, src_w = half
                v -= atlas.baked_height
                key = ("cache", id(atlas.cache), atlas.cache.version, u, v, gw, gh)
            x0 = left + index * advance
            coverage = _glyph_coverage(key, src, src_w, u, v, gw, gh, x0, top, shrink, texels)
            for xx, yy, alpha in coverage:
                if xx < cx or xx >= x_end or yy < cy or yy >= y_end:
                    continue
                o = yy * stride + xx * 4
                rs, gs, bs, inv_s, a_val = table[int(alpha)]
                px[o] = int(rs + px[o] * inv_s)
                px[o + 1] = int(gs + px[o + 1] * inv_s)
                px[o + 2] = int(bs + px[o + 2] * inv_s)
                px[o + 3] = max(px[o + 3], a_val)

    def text_width(self, string) -> float:
        """Advance width of *string*; a colour pictogram counts one small icon box."""
        runs = pictogram_runs(string)
        if runs is None:
            return self._text_run_width(string)
        return caption_width(runs, self._text_run_width, self.line_height())

    def _text_run_width(self, string) -> float:
        if self._font_spec is not None:
            from .font_render import text_width
            return text_width(self._font_spec, string, self.scale * self._font_scale)
        return self._atlas.advance(string) * self.scale * self._font_scale * self._font_size_ratio

    def line_height(self) -> float:
        if self._font_spec is not None:
            from .font_render import line_height
            return line_height(self._font_spec, self.scale * self._font_scale)
        return self._atlas.line_height * self.scale * self._font_scale * self._font_size_ratio

    def set_font_scale(self, scale: float) -> None:
        """Scale the glyph cell on top of the device scale."""
        self._font_scale = float(scale)

    # -- optional operations ----------------------------------------------- #

    def image(self, x, y, w, h, handle, uv0=(0.0, 0.0), uv1=(1.0, 1.0),
              tint=(255, 255, 255, 255)) -> None:
        """Draw *handle* into the box.

        The signature is the ``Painter.image`` protocol's -- ``(x, y, w, h,
        handle, ...)``. It used to be ``(handle, p_min, p_max, ...)``, which
        ``emtk.painter.image`` calls positionally, so ``handle`` bound to the
        *x coordinate* and every image drew a rectangle at the wrong place.

        A :class:`~emtk.texture.Texture` is rasterised here, nearest
        neighbour: this painter owns its pixels, so it needs no upload and no
        graphics API, which is the point of drawing pictures through a
        painter at all. Any other handle is opaque and degrades to a tinted
        box, as it did before.
        """
        from .texture import Texture
        if isinstance(handle, Texture):
            self._blit_texture(x, y, w, h, handle, uv0, uv1, tint)
            return
        self._fill(x, y, w, h, tint)

    def _blit_texture(self, x, y, w, h, tex, uv0, uv1, tint) -> None:
        """Nearest-neighbour blit of *tex* into the box, tinted and clipped.

        Nearest rather than bilinear on purpose: a scientific image scaled up
        should show its pixels, not a smooth guess between them.
        """
        x0, y0 = int(x), int(y)
        x1, y1 = int(x + w), int(y + h)
        if x1 <= x0 or y1 <= y0:
            return
        tr, tg, tb, ta = (list(tint) + [255])[:4]
        u0, v0 = uv0
        du, dv = (uv1[0] - u0), (uv1[1] - v0)
        span_x, span_y = max(x1 - x0, 1), max(y1 - y0, 1)
        cx, cy, cw, ch = self._clip()
        for py in range(max(y0, cy), min(y1, cy + ch)):
            v = v0 + dv * ((py - y0) + 0.5) / span_y
            sy = min(max(int(v * tex.height), 0), tex.height - 1)
            row = sy * tex.width
            for px in range(max(x0, cx), min(x1, cx + cw)):
                u = u0 + du * ((px - x0) + 0.5) / span_x
                sx = min(max(int(u * tex.width), 0), tex.width - 1)
                si = (row + sx) * 4
                sr, sg, sb, sa = tex.px[si:si + 4]
                a = (sa * ta) // 255
                if not a:
                    continue
                di = (py * self.width + px) * 4
                if a == 255:
                    self.px[di:di + 4] = bytes(((sr * tr) // 255, (sg * tg) // 255,
                                                (sb * tb) // 255, 255))
                    continue
                inv = 255 - a
                for k, s in enumerate(((sr * tr) // 255, (sg * tg) // 255,
                                       (sb * tb) // 255)):
                    self.px[di + k] = (s * a + self.px[di + k] * inv) // 255
                self.px[di + 3] = min(255, a + self.px[di + 3] * inv // 255)

    def set_font(self, value=None, size=0.0) -> None:
        """Select an actual family/style, with size in points."""
        from .font_render import font_spec
        spec = font_spec(value, size)
        self._font_spec = spec if spec.family != "monospace" else None
        self._font_bold = spec.bold
        self._font_size_ratio = spec.size / self._atlas.font_pt if self._font_spec is None else 1.0

    def text_rotated(self, x, y, w, h, align, string, colour,
                     degrees: float = 0.0) -> None:
        """Draw *string* in the box, turned by *degrees* about its centre.

        The protocol's signature (``Painter.text_rotated``), which this
        painter did not have: it took ``(x, y, string, colour, angle,
        pivot)``, ignored the angle, and so answered "yes" to
        ``painter_capabilities`` for an operation it could not be called
        with. The text is laid out unrotated into a scratch buffer by
        :meth:`text`, and every destination pixel samples it through the
        inverse rotation -- nearest texel, which at label sizes is what a
        rotated bitmap glyph looks like anyway.
        """
        import math
        if not string:
            return
        if self._font_spec is not None:
            from .font_render import draw_text
            draw_text(self, self._font_spec, self.scale * self._font_scale,
                      x, y, w, h, align, string, colour, degrees=degrees)
            return
        cache_key = (string, align, int(round(w)), int(round(h)), self.scale, self._font_scale, self._font_size_ratio, self._font_bold)
        cached = _ROTATED_SCRATCH.get(cache_key)
        if cached is None:
            if len(_ROTATED_SCRATCH) > 512:
                _ROTATED_SCRATCH.clear()
            bw, bh = max(int(math.ceil(w)) + 2, 1), max(int(math.ceil(h)) + 2, 1)
            scratch = PixelPainter.__new__(PixelPainter)
            scratch.width, scratch.height = bw, bh
            scratch.px = bytearray(bw * bh * 4)
            scratch.scale = self.scale
            scratch._clips = [(0, 0, bw, bh)]
            scratch._atlas = self._atlas
            scratch._font_scale = self._font_scale
            scratch._font_spec = self._font_spec
            scratch._font_size_ratio = self._font_size_ratio
            scratch._font_bold = self._font_bold
            scratch.text(1.0, 1.0, w, h, align, string, (255, 255, 255, 255))
            cached = (bw, bh, scratch.px)
            _ROTATED_SCRATCH[cache_key] = cached
        bw, bh, src = cached
        r, g, b, a = self._rgba(colour)
        ccx, ccy = x + w * 0.5, y + h * 0.5          # rotation centre, screen
        scx, scy = 1.0 + w * 0.5, 1.0 + h * 0.5      # the same, in the scratch
        rad = math.radians(float(degrees))
        cos_a, sin_a = math.cos(rad), math.sin(rad)
        half = 0.5 * math.hypot(bw, bh) + 1.0
        cx, cy, cw, ch = self._clip()
        x0, x1 = max(int(ccx - half), cx), min(int(ccx + half) + 1, cx + cw)
        y0, y1 = max(int(ccy - half), cy), min(int(ccy + half) + 1, cy + ch)
        stride = self.width * 4
        px = self.px
        sa = a / 255.0
        table = []
        for al in range(256):
            s_al = (a / 255.0) * (al / 255.0)
            table.append((r * s_al, g * s_al, b * s_al, 1 - s_al, int(a * al / 255)))
        for yy in range(y0, y1):
            dy = yy + 0.5 - ccy
            row_ux = dy * sin_a + scx
            row_uy = dy * cos_a + scy
            for xx in range(x0, x1):
                dx = xx + 0.5 - ccx
                # inverse rotation: screen offset back into the text's frame
                ux = dx * cos_a + row_ux
                uy = -dx * sin_a + row_uy
                ix, iy = int(ux), int(uy)
                if ux < 0 or uy < 0 or ix >= bw or iy >= bh:
                    continue
                alpha = src[(iy * bw + ix) * 4 + 3]
                if not alpha:
                    continue
                o = yy * stride + xx * 4
                rs, gs, bs, inv_s, a_val = table[alpha]
                px[o] = int(rs + px[o] * inv_s)
                px[o + 1] = int(gs + px[o + 1] * inv_s)
                px[o + 2] = int(bs + px[o + 2] * inv_s)
                px[o + 3] = max(px[o + 3], a_val)


# --------------------------------------------------------------------------- #
# Driving a frame and comparing screenshots
# --------------------------------------------------------------------------- #
import pathlib as _pathlib

import emtk as _emtk


def render(gui, size=(0.0, 0.0, 320.0, 200.0), io=None, frames: int = 2):
    """Draw *gui* into a :class:`PixelPainter` through ``im.frame``.

    Two frames by default: the first one opens windows and settles layout,
    the second draws the settled interface, which is the one a screenshot
    means.
    """
    io = io if io is not None else _emtk.im.IO()
    painter = None
    for _ in range(max(1, frames)):
        painter = PixelPainter(int(size[2]), int(size[3]))
        with _emtk.im.frame(painter, size, io=io):
            gui()
    return painter


def screenshot(gui, size=(0.0, 0.0, 320.0, 200.0), io=None, frames: int = 2):
    """``render``, then pack the buffer as PNG bytes."""
    painter = render(gui, size, io, frames)
    return png_encode(painter.width, painter.height, painter.px)


def assert_images_equal(actual: bytes, expected_path, max_different: int = 0):
    """Decode two PNGs and compare pixel for pixel.

    ``max_different`` is the number of differing pixels tolerated -- zero,
    unless a test explicitly says otherwise.
    """
    w1, h1, p1 = png_decode(actual)
    expected = _pathlib.Path(expected_path).read_bytes()
    w2, h2, p2 = png_decode(expected)
    assert (w1, h1) == (w2, h2), f"size differs: {(w1, h1)} != {(w2, h2)}"
    different = [i for i in range(len(p1)) if p1[i] != p2[i]]
    pixels = len({i // 4 for i in different})
    assert pixels <= max_different, (
        f"{pixels} differing pixels (tolerated {max_different}); "
        f"first at byte {different[0] if different else None}")


class MetricPainter(RecordingPainter):
    """Record a frame using the screenshot painter's font metrics.

    Each instance owns its metrics so one app's font and zoom do not alter
    another app's hit targets. The face is that of the interface (the theme's, or the one
    chosen in :mod:`emtk.fonts`), as in a window, so what fits here fits there.
    """

    def __init__(self):
        super().__init__()
        self._metrics = PixelPainter(1, 1)
        adopt_interface_font(self)

    def text_width(self, string):
        """Measure text with the same font as a screenshot."""
        return self._metrics.text_width(string)

    def line_height(self):
        """Measure the active font's line height."""
        return self._metrics.line_height()

    def set_font(self, value=None, size=0.0):
        """Apply the font to both recording and measuring painters."""
        super().set_font(value, size)
        self._metrics.set_font(value, size)

    def set_font_scale(self, scale):
        """Apply zoom to both recording and measuring painters."""
        super().set_font_scale(scale)
        self._metrics.set_font_scale(scale)


class _ScreenshotPainter(PixelPainter):
    """Rasterize and record text so screenshot targets are the latest frame."""

    def __init__(self, width, height):
        # Cleared as a real host clears its surface (the theme's HOST_BG), so a screenshot
        # shows the gaps between docks in the colour the window shows them.
        from . import style as _style  # noqa: PLC0415

        super().__init__(width, height, background=tuple(_style.HOST_BG))
        self.texts = []
        self.strings = []
        self.icons = []
        adopt_interface_font(self)

    def image(self, x, y, w, h, handle, uv0=(0.0, 0.0), uv1=(1.0, 1.0),
              tint=(255, 255, 255, 255)):
        icon = getattr(handle, "icon", None)
        if icon:
            self.icons.append((icon, x, y, w, h))
        super().image(x, y, w, h, handle, uv0, uv1, tint)

    def text(self, x, y, w, h, align, string, colour, bold=False):
        self.texts.append((x, y, w, h, align, string, colour, bold))
        self.strings.append(string)
        super().text(x, y, w, h, align, string, colour, bold)


class Driver:
    """Drive a control through the host event contract, without a window.

    Parameters
    ----------
    app : control or callable
        An app with ``draw`` and input hooks, or an immediate-mode GUI callback.
    size : tuple of int, optional
        Logical canvas width and height. Named targets come from the app's
        ``item_rects`` (or ``remember``) and ``form.rects``; captions resolve
        through the last frame's recorded text. Coordinates and rectangles
        are accepted too. Unknown targets raise ``LookupError``.
    """

    def __init__(self, app, size=(1000, 700)):
        from .app import ControlSurface, ImApp

        self.app = app if hasattr(app, "draw") else ImApp(app)
        self.size = tuple(map(int, size))
        if len(self.size) != 2 or min(self.size) <= 0:
            raise ValueError("size must be a positive (width, height) pair")
        # Zoom 1: this driver draws at its own size with the screenshot painter, so
        # the interface zoom (emtk.fonts) must not shrink the box under it.
        self.surface = ControlSurface(self.app, zoom=1.0)
        self.surface.on_resize(*self.size, 1.0)
        self.painter = None
        self._rects = {}
        self._pointer = (0.0, 0.0)

    def _registries(self):
        """Return the control's named per-frame rectangle registries."""
        from collections.abc import MutableMapping

        for owner, name in ((self.app, "item_rects"), (self.app, "_item_rects"),
                            (getattr(self.app, "form", None), "rects")):
            registry = getattr(owner, name, None)
            if isinstance(registry, MutableMapping):
                yield registry

    def _draw_frame(self, painter):
        """Refresh the painter and named targets for one complete frame."""
        for registry in self._registries():
            registry.clear()
        self.painter = painter
        self.app.draw(painter, 0, 0, *self.size)
        self._rects = {key: tuple(box) for registry in self._registries()
                       for key, box in registry.items() if box is not None}

    def frame(self, n=1):
        """Draw *n* fresh frames and return the last recording painter."""
        if n < 1:
            raise ValueError("frame count must be positive")
        for _ in range(n):
            self._draw_frame(MetricPainter())
        return self.painter

    def draw(self, frames=2, size=None):
        """Draw frames, optionally resizing the logical canvas first."""
        if size is not None:
            size = tuple(map(int, size))
            if len(size) != 2 or min(size) <= 0:
                raise ValueError("size must be a positive (width, height) pair")
            self.size = size
            self.surface.on_resize(*size, 1.0)
        return self.frame(frames)

    def ids(self):
        """Return the named controls drawn in the last frame."""
        if self.painter is None:
            self.frame(2)
        return list(self._rects)

    def rect(self, target):
        """Resolve a named control or caption to its drawn rectangle.

        A caption drawn more than once resolves to the one drawn last -- the one on top,
        which is where a click lands: an open menu's row over a list row of the same name.
        """
        if self.painter is None:
            self.frame(2)
        if target in self._rects:
            return self._rects[target]
        hits = [entry[:4] for entry in self.painter.texts if entry[5] == target]
        if hits:
            return hits[-1]
        raise LookupError(f"{target!r} was not drawn; ids: {self.ids()!r}")

    def _point(self, target):
        """Resolve a target to a point in logical canvas coordinates."""
        if isinstance(target, (str, int)):
            target = self.rect(target)
        if len(target) == 2:
            return tuple(map(float, target))
        if len(target) == 4:
            x, y, w, h = target
            return x + w / 2, y + h / 2
        raise ValueError("target must be an id, caption, point or rectangle")

    def hover(self, target):
        """Move the pointer onto a control and draw the hover frame."""
        self._pointer = self._point(target)
        self.surface.on_pointer_move(*self._pointer, 0, 0)
        return self.frame()

    def click(self, target):
        """Hover, press and release inside a target, drawing each edge."""
        from .events import LEFT_BUTTON

        self.hover(target)
        self.surface.on_pointer_press(*self._pointer, LEFT_BUTTON, 0)
        self.frame()
        self.surface.on_pointer_release(*self._pointer, LEFT_BUTTON, 0)
        return self.frame()

    def press(self, key, mods=0):
        """Press and release a key with optional emtk modifier bits."""
        self.key(key, modifiers=mods)
        self.surface.on_key_release(key, "", mods)
        return self.frame()

    def key(self, code, text="", modifiers=0):
        """Deliver a key-press event and draw the frame that consumes it."""
        self.surface.on_key_press(code, text, modifiers)
        return self.frame()

    def type(self, text):
        """Type Unicode text one character event at a time."""
        for char in text:
            self.key(ord(char), char)
        return self.painter

    def compose(self, text, cursor=None):
        """Show *text* as the input method's provisional composition (``""`` ends it).

        What a dead key or an IME does before it commits (:mod:`emtk.ime`):
        the focused field draws *text* at its caret without typing it.
        """
        text = str(text or "")
        self.surface.on_text_compose(text, len(text) if cursor is None else int(cursor))
        return self.frame()

    def commit(self, text):
        """End a composition by committing *text*, as an input method does.

        The preedit is cleared and *text* arrives as one typed text event --
        the way glfw's char callback and Qt's commit string deliver it.
        """
        self.surface.on_text_compose("", 0)
        self.surface.on_key_press(0, str(text), 0)
        return self.frame()

    def wheel(self, dy, at=None, *, dx=0.0):
        """Deliver wheel notches at a target (positive *dy* scrolls up)."""
        self.hover(self._pointer if at is None else at)
        wheel = getattr(self.app, "wheel", None)
        if callable(wheel):
            wheel(*self._pointer, dy, 0)
        else:
            self.surface.on_wheel(*self._pointer, dy, 0)
        if dx:
            self.app.io.mouse_wheel_h += float(dx)
        return self.frame()

    def escape(self):
        """Press Escape to dismiss an overlay."""
        from .keys import KEY_ESCAPE

        return self.press(KEY_ESCAPE)

    def settle(self, timeout=30.0, extra=2):
        """Draw until optional workers stop, or raise ``TimeoutError``.

        Apps may expose ``running``, ``job.busy`` or ``model.busy``. No
        application-specific worker or model is required by this driver.
        """
        import time

        deadline = time.monotonic() + timeout
        self.frame()
        while (bool(getattr(self.app, "running", False))
               or bool(getattr(self.app, "busy", False))
               or bool(getattr(getattr(self.app, "job", None), "busy", False))
               or bool(getattr(getattr(self.app, "model", None), "busy", False))):
            if time.monotonic() >= deadline:
                raise TimeoutError("app did not settle before the timeout")
            time.sleep(0.01)
            self.frame()
        return self.frame(extra)

    def screenshot(self, path=None, scale=1):
        """Render PNG bytes; optionally write them to *path*.

        With *scale* 2 the picture has twice the pixels, as on a sharp screen; places on the
        canvas stay the same.
        """
        scale = int(scale)
        size = (self.size[0] * scale, self.size[1] * scale)
        painter = _ScreenshotPainter(*size)
        if scale == 1:
            self._draw_frame(painter)
        else:
            from .scaled_painter import ScaledPainter  # noqa: PLC0415

            if self.painter is None:
                self.frame()
            last = self.painter
            scaled = ScaledPainter(painter, float(scale))
            adopt_interface_font(scaled)
            self._draw_frame(scaled)
            self.painter = last  # captions are looked up in canvas coordinates
        png = png_encode(*size, painter.px)
        if path is not None:
            path = _pathlib.Path(path)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(png)
        return png
