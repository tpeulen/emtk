"""The Qt implementation of :class:`~.painter.Painter` -- the reference half.

This is what the chrome has always drawn with, repackaged behind the interface
rather than reimplemented: the same ``QPainter``, the same ``QFont("Menlo")``,
the same alignment flags. That is deliberate. Introducing the interface and
changing the pixels in one step would make the port unreviewable, because
"different" would no longer distinguish a wiring mistake from an intended
change. The images this produces must be **byte-identical** to the ones the
direct ``QPainter`` calls produced, and a test asserts it.

It stays after the GPU painter lands. It is the reference the glyph atlas is
baked from, and the thing a parity test compares against.
"""
from __future__ import annotations

from typing import Any

from collections.abc import Sequence

from .events import flag_value
from .font import DEFAULT_FONT_PT
from .painter import (
    ALIGN_HCENTER,
    ALIGN_LEFT,
    ALIGN_RIGHT,
    ALIGN_VCENTER,
    Colour,
)

__all__ = ["QtPainter", "png_decode", "image_bytes"]

#: The faces of the interface and of code, the first one that is installed: macOS, Windows, Linux.
_MONOSPACE_FACES = ("Menlo", "Consolas", "DejaVu Sans Mono", "Noto Sans Mono", "Liberation Mono", "Courier New")


def qt_point_size(font_pt: float, device=None) -> float:
    """The Qt point size that draws emtk's *font_pt* at emtk's pixel size.

    An emtk point is ``PX_PER_PT`` logical pixels on every host -- the size
    the glyph atlas was baked at. Qt converts points through the paint
    device's logical DPI instead, which is 96 on Linux and Windows but 72 on
    macOS and on every ``QImage``, so the same ``font_pt`` drew three
    quarters the size there: the Qt host's text disagreed with the GPU hosts'
    beside it. Asking for ``font_pt * 96 / dpi`` points pins the pixel size.
    The device pixel ratio is not in this: Qt applies it once, below.
    """
    from .font import PX_PER_PT  # noqa: PLC0415

    dpi = 0.0
    if device is not None:
        try:
            dpi = float(device.logicalDpiY())
        except Exception:  # noqa: BLE001 - a device without DPI
            dpi = 0.0
    if dpi <= 0.0:
        return float(font_pt)
    return float(font_pt) * PX_PER_PT * 72.0 / dpi


# --------------------------------------------------------------------------- #
# Decoding, which is Qt's other useful trick
# --------------------------------------------------------------------------- #
def png_decode(data: bytes):
    """``(width, height, rgba bytes)`` from PNG *data*, using Qt's decoder.

    Parameters
    ----------
    data : bytes

    Returns
    -------
    tuple

    Raises
    ------
    ValueError
        If Qt will not read *data*. Raised rather than returning an empty
        image, which a caller would upload as a fully transparent atlas and
        read as a layout bug.

    Notes
    -----
    Here because this is the module that already depends on a toolkit, and
    because the caller is :func:`emtk.gpu_atlas.png_decode`, which wants
    this when it is available and the pure-Python decoder in :mod:`.testing`
    when it is not. The difference on emtk's own 640x2795 atlas is about
    **2 seconds**: the fallback unfilters it one byte at a time.
    """
    from qtpy import QtGui

    image = QtGui.QImage()
    if not image.loadFromData(data):
        raise ValueError("Qt could not decode this image")
    return image_bytes(image)


def image_bytes(image):
    """``(width, height, rgba bytes)`` from a ``QImage``, tightly packed.

    Parameters
    ----------
    image : QtGui.QImage

    Returns
    -------
    tuple

    Notes
    -----
    ``constBits`` is a ``memoryview`` on PySide and a ``sip.voidptr`` on
    PyQt, and a scanline may be padded, so neither the type nor the stride
    can be assumed. Both cases are handled below; a host that assumed
    either one works on one binding and returns sheared pixels on the
    other.
    """
    from qtpy import QtGui

    image = image.convertToFormat(QtGui.QImage.Format_RGBA8888)
    width, height = image.width(), image.height()
    stride = image.bytesPerLine()
    bits = image.constBits()
    try:
        raw = bytes(bits)
    except (TypeError, IndexError, ValueError):
        # PyQt hands back a `sip.voidptr` of unknown size, which refuses to
        # be read until it is told how long it is. PySide hands back a
        # `memoryview`, which does not have `setsize` at all.
        bits.setsize(stride * height)
        raw = bytes(bits)
    if stride == width * 4:
        return width, height, raw
    packed = bytearray(width * height * 4)
    for row in range(height):
        start = row * stride
        packed[row * width * 4:(row + 1) * width * 4] = raw[start:start + width * 4]
    return width, height, bytes(packed)


def _polygon(points, closed: bool = False):
    """A ``QPolygonF`` of *points*, filled from a numpy buffer when it can be.

    Building one ``QPointF`` per vertex in Python was the larger part of
    stroking a dense trace; a polygon of the right size whose memory is written
    as one float64 array is not. Anything else takes the plain path. ``None``
    for fewer than two vertices.
    """
    from qtpy import QtCore, QtGui

    try:
        import numpy as np  # noqa: PLC0415

        array = np.asarray(points, dtype=np.float64).reshape(-1, 2)
        if closed and len(array) > 2:
            array = np.vstack((array, array[:1]))
        n = len(array)
        if n < 2:
            return None
        polygon = QtGui.QPolygonF()
        polygon.fill(QtCore.QPointF(), n)
        pointer = polygon.data()
        pointer.setsize(16 * n)
        np.frombuffer(pointer, dtype=np.float64, count=2 * n)[:] = array.ravel()
        return polygon
    except Exception:
        vertices = [QtCore.QPointF(float(x), float(y)) for x, y in points]
        if len(vertices) < 2:
            return None
        if closed and len(vertices) > 2:
            vertices.append(vertices[0])
        return QtGui.QPolygonF(vertices)


#: Runs shorter than this many vertices are batched into one ``drawLines``.
SHORT_RUN = 64


class QtPainter:
    """Draw the chrome with a ``QPainter``.

    Parameters
    ----------
    painter : QtGui.QPainter
        An open painter. Not closed here -- whoever opened it owns it.
    font_pt : float, optional
        Point size for the monospaced chrome font. Fractional, because the
        chrome scale is fractional and rounding it here would draw text of a
        size the layout did not budget for.
    """

    def __init__(self, painter, font_pt: float = DEFAULT_FONT_PT) -> None:
        self._p = painter
        #: The size everything is measured and drawn at when no font scale is
        #: in force. :meth:`set_font_scale` multiplies it; it never changes.
        self.font_pt = float(font_pt)
        self._font_scale: float = 1.0
        self._font_family: str = "Menlo"
        self._font_bold: bool = False
        self._font_italic: bool = False
        self._custom_font_size: float | None = None
        self._apply_font()
        self._clips: list = []

    def _apply_font(self) -> None:
        """Build the face at effective point size and hand it to the painter."""
        from qtpy import QtGui

        from .font import PX_PER_PT  # noqa: PLC0415

        effective_pt = (
            self._custom_font_size if self._custom_font_size is not None else self.font_pt
        ) * self._font_scale

        import sys

        from .font_render import GENERIC_FAMILIES  # noqa: PLC0415

        family = self._font_family
        sans = GENERIC_FAMILIES["sans-serif"]
        font = QtGui.QFont()
        emoji_fallbacks = ["Apple Color Emoji", "Segoe UI Emoji", "Noto Color Emoji", "Segoe UI Symbol"]

        if family in ("sans-serif", "sans", "system-ui", "proportional"):
            font.setStyleHint(QtGui.QFont.SansSerif)
            default_fam = QtGui.QFont().defaultFamily()
            main_fam = default_fam if default_fam else ("Helvetica Neue" if sys.platform == "darwin" else "Segoe UI")
            families = [main_fam, "Helvetica Neue", *sans, *emoji_fallbacks]
        elif family == "prose":
            font.setStyleHint(QtGui.QFont.SansSerif)
            families = [*GENERIC_FAMILIES["prose"], *emoji_fallbacks]
        elif family in ("serif", "times"):
            font.setStyleHint(QtGui.QFont.Serif)
            families = [*GENERIC_FAMILIES["serif"], *emoji_fallbacks]
        elif family in ("monospace", "mono", "code"):
            font.setStyleHint(QtGui.QFont.Monospace)
            families = [*_MONOSPACE_FACES, *emoji_fallbacks]
        else:
            # An emoji face has digits and letters too: Qt takes it for all text where no face before it is there.
            others = _MONOSPACE_FACES if family in _MONOSPACE_FACES else sans
            families = [family, *(f for f in others if f != family), *emoji_fallbacks]

        if hasattr(font, "setFamilies"):
            font.setFamilies(families)
        else:
            font.setFamily(families[0])

        font.setStyleStrategy(QtGui.QFont.PreferAntialias)

        if self._font_bold:
            font.setBold(True)
        if self._font_italic:
            font.setItalic(True)

        # Pixel size, not point size: Qt converts points through the
        # device's logical DPI, which is 72 on macOS and doubles under some
        # HiDPI configurations, so the same emtk font drew wildly different
        # sizes per platform. An emtk point is PX_PER_PT logical pixels on
        # every host (the atlas bake size); setPixelSize pins that and Qt's
        # device pixel ratio scales the rendering exactly once.
        font.setPixelSize(max(1, round(float(effective_pt) * PX_PER_PT)))
        self._p.setFont(font)
        # The *float* metrics, deliberately. The integer flavour rounds every
        # advance down, and the error is per character: a node title measured
        # at a scaled-down size loses a fraction of a pixel per glyph and the
        # accumulated shortfall crops the last characters off -- visible only
        # under the node editor's zoom, and unreadable as anything but a bug.
        try:
            self._metrics = QtGui.QFontMetricsF(font, self._p.device())
        except TypeError:  # a binding without the device overload
            self._metrics = QtGui.QFontMetricsF(font)

    def set_font_scale(self, scale: float) -> None:
        """Draw and measure subsequent text `scale` times :attr:`font_pt`."""
        self._font_scale = float(scale)
        self._apply_font()

    def set_font(self, font: Any = None, size: float = 0.0) -> None:
        """Draw subsequent text in *font*.

        Parameters
        ----------
        font : str, dict, QFont, or None
            Font specifier:
            - String: family name ("sans-serif", "monospace", "Arial", etc.)
            - Dict: {"family": str, "bold": bool, "italic": bool, "size": float}
            - None: restores default Menlo interface font.
        size : float, optional
            Explicit point size (overrides font_pt). 0.0 uses current base size.
        """
        from qtpy import QtGui

        if size > 0.0:
            self._custom_font_size = float(size)
        else:
            self._custom_font_size = None

        if font is None:
            self._font_family = "Menlo"
            self._font_bold = False
            self._font_italic = False
            self._apply_font()
            return

        if isinstance(font, str):
            self._font_family = font
            self._font_bold = False
            self._font_italic = False
            self._apply_font()
            return

        if isinstance(font, dict):
            if "family" in font:
                self._font_family = str(font["family"])
            self._font_bold = bool(font.get("bold", False))
            self._font_italic = bool(font.get("italic", False))
            if "size" in font and float(font["size"]) > 0:
                self._custom_font_size = float(font["size"])
            self._apply_font()
            return

        if isinstance(font, QtGui.QFont):
            self._font_family = font.family()
            self._font_bold = font.bold()
            self._font_italic = font.italic()
            if font.pointSizeF() > 0:
                self._custom_font_size = font.pointSizeF()
            self._apply_font()
            return


    # -- helpers -----------------------------------------------------------

    @staticmethod
    def _colour(value: Colour):
        """Return *value* as a ``QColor``.

        Parameters
        ----------
        value : tuple
            ``(r, g, b)`` or ``(r, g, b, a)``, 0-255.

        Returns
        -------
        QtGui.QColor
        """
        from qtpy import QtGui

        if isinstance(value, QtGui.QColor):
            return value
        if isinstance(value, str):
            return QtGui.QColor(value)
        if isinstance(value, (tuple, list)):
            vals = list(value)
            if any(isinstance(c, float) and c <= 1.0 for c in vals):
                vals = [int(round(c * 255)) for c in vals]
            else:
                vals = [int(round(c)) for c in vals]
            return QtGui.QColor(*vals)
        return QtGui.QColor(value)

    @staticmethod
    def _rect(x: float, y: float, w: float, h: float):
        """Return a ``QRectF``."""
        from qtpy import QtCore

        return QtCore.QRectF(x, y, w, h)

    @staticmethod
    def _flags(align: int) -> int:
        """Translate this module's alignment bits into Qt's.

        Parameters
        ----------
        align : int
            A combination of the ``ALIGN_*`` constants.

        Returns
        -------
        int
            The corresponding ``Qt.Alignment`` value.

        Notes
        -----
        Translated rather than reused. The constants happen to share Qt's
        values today, and relying on that would make the GPU painter's
        behaviour depend on a Qt header.
        """
        from qtpy import QtCore

        flags = 0
        if align & ALIGN_LEFT:
            flags |= flag_value(QtCore.Qt.AlignLeft)
        if align & ALIGN_RIGHT:
            flags |= flag_value(QtCore.Qt.AlignRight)
        if align & ALIGN_HCENTER:
            flags |= flag_value(QtCore.Qt.AlignHCenter)
        if align & ALIGN_VCENTER:
            flags |= flag_value(QtCore.Qt.AlignVCenter)
        return flags

    # -- the interface -----------------------------------------------------

    #: ``id(texture) -> (ref, revision, QImage)``. A live frame is re-uploaded
    #: every frame and a colour map almost never, so the QImage is rebuilt
    #: only when the revision moves. Class-level, because a QtPainter is
    #: constructed per paint event and a per-instance cache would never hit.
    #: *ref* is a weak reference: an id is reused as soon as its texture
    #: dies, and a new texture at revision 0 would otherwise be drawn as
    #: the dead one's picture. Dead entries are dropped as new ones come.
    _image_cache: dict = {}

    @classmethod
    def _qimage(cls, handle, width: int, height: int):
        """*handle*'s pixels as a ``QImage``, rebuilt only when its revision moves."""
        import weakref

        from qtpy import QtGui

        key = id(handle)
        hit = cls._image_cache.get(key)
        if hit is not None and hit[0]() is handle and hit[1] == handle.revision:
            return hit[2]
        # bytes(), not a view: QImage does not own the buffer it is given,
        # and a bytearray that the application keeps writing would be
        # repainted mid-frame -- or freed under Qt entirely.
        img = QtGui.QImage(bytes(handle.px), width, height, width * 4,
                           QtGui.QImage.Format_RGBA8888)
        for dead in [k for k, v in cls._image_cache.items() if v[0]() is None]:
            del cls._image_cache[dead]
        cls._image_cache[key] = (weakref.ref(handle), handle.revision, img)
        return img

    def image(self, x: float, y: float, w: float, h: float, handle,
              uv0=(0.0, 0.0), uv1=(1.0, 1.0),
              tint: Colour = (255, 255, 255, 255)) -> None:
        """Draw *handle* into the box.

        A :class:`~emtk.texture.Texture` is wrapped in a ``QImage`` over the
        same bytes -- no graphics API in the application, which is the point.
        Anything else is opaque to emtk and degrades to a tinted box, the
        same fallback every painter gives.
        """
        from qtpy import QtCore, QtGui

        from .texture import Texture

        if not isinstance(handle, Texture):
            self.fill_rect(x, y, w, h, tint)
            return

        img = self._qimage(handle, handle.width, handle.height)
        colour = (list(tint) + [255])[:4]
        if tuple(colour[:3]) != (255, 255, 255):
            pixels = bytearray(handle.px)
            for channel, factor in enumerate(colour[:3]):
                pixels[channel::4] = pixels[channel::4].translate(
                    bytes(value * factor // 255 for value in range(256)))
            img = QtGui.QImage(bytes(pixels), handle.width, handle.height,
                              handle.width * 4, QtGui.QImage.Format_RGBA8888)
        flip_x, flip_y = uv1[0] < uv0[0], uv1[1] < uv0[1]
        # QPainter does not interpret a negative source extent as a UV flip.
        # Keep its source positive and reverse the destination transform.
        src = QtCore.QRectF(min(uv0[0], uv1[0]) * handle.width,
                           min(uv0[1], uv1[1]) * handle.height,
                           abs(uv1[0] - uv0[0]) * handle.width,
                           abs(uv1[1] - uv0[1]) * handle.height)
        painter = self._p
        painter.save()
        try:
            painter.setOpacity(painter.opacity() * colour[3] / 255.0)
            painter.translate(x + (w if flip_x else 0), y + (h if flip_y else 0))
            painter.scale(-1 if flip_x else 1, -1 if flip_y else 1)
            # nearest neighbour: a scientific image scaled up should show its
            # pixels rather than a smooth guess between them
            painter.setRenderHint(QtGui.QPainter.SmoothPixmapTransform, False)
            painter.drawImage(self._rect(0, 0, w, h), img, src)
        finally:
            painter.restore()

    def fill_rect(self, x: float, y: float, w: float, h: float, colour: Colour) -> None:
        """Fill a rectangle. No outline."""
        from qtpy import QtCore

        self._p.setPen(QtCore.Qt.NoPen)
        self._p.setBrush(self._colour(colour))
        self._p.drawRect(self._rect(x, y, w, h))

    def stroke_rect(
        self,
        x: float,
        y: float,
        w: float,
        h: float,
        edge: Colour,
        fill: Colour | None = None,
        *,
        width: float = 1.0,
    ) -> None:
        """Draw an outline of *width* logical pixels, optionally over a fill."""
        from qtpy import QtCore, QtGui

        if fill is not None:
            self.fill_rect(x, y, w, h, fill)
        self._p.setBrush(QtCore.Qt.NoBrush)
        width = max(0.0, min(float(width), w / 2, h / 2))
        pen = QtGui.QPen(self._colour(edge))
        pen.setWidthF(width)
        pen.setJoinStyle(QtCore.Qt.MiterJoin)
        self._p.setPen(pen if width > 0 else QtCore.Qt.NoPen)
        self._p.drawRect(self._rect(x + width / 2, y + width / 2, w - width, h - width))

    def gradient_rect(
        self,
        x: float,
        y: float,
        w: float,
        h: float,
        stops: Sequence[Colour],
        edge: Colour | None = None,
    ) -> None:
        """Fill a rectangle with a left-to-right gradient through *stops*."""
        from qtpy import QtCore, QtGui

        box = self._rect(x, y, w, h)
        gradient = QtGui.QLinearGradient(box.left(), 0.0, box.right(), 0.0)
        count = max(len(stops) - 1, 1)
        for index, stop in enumerate(stops):
            gradient.setColorAt(index / count, self._colour(stop))
        self._p.setBrush(QtGui.QBrush(gradient))
        self._p.setPen(
            self._colour(edge) if edge is not None else QtCore.Qt.NoPen
        )
        self._p.drawRect(box)

    def text(
        self,
        x: float,
        y: float,
        w: float,
        h: float,
        align: int,
        string: str,
        colour: Colour,
        bold: bool = False,
    ) -> None:
        """Draw *string* aligned inside the box."""
        if bold:
            font = self._p.font()
            font.setBold(True)
            self._p.setFont(font)
        self._p.setPen(self._colour(colour))
        self._p.drawText(self._rect(x, y, w, h), self._flags(align), string)
        if bold:
            font.setBold(False)
            self._p.setFont(font)

    def text_rotated(
        self,
        x: float,
        y: float,
        w: float,
        h: float,
        align: int,
        string: str,
        colour: Colour,
        degrees: float = 0.0,
    ) -> None:
        """Draw *string* turned by *degrees* about the centre of the box.

        The box is the text's own, unrotated: a y-axis title asks for a box
        as tall as the axis and one line wide, turned by -90 degrees.
        """
        cx, cy = x + w * 0.5, y + h * 0.5
        self._p.save()
        try:
            self._p.translate(cx, cy)
            self._p.rotate(float(degrees))
            self._p.setPen(self._colour(colour))
            self._p.drawText(self._rect(-w * 0.5, -h * 0.5, w, h), self._flags(align), string)
        finally:
            self._p.restore()

    def _hairline_offsets(self, width: float, qcolour):
        """Device-pixel offsets that sweep a 1 px pen into a stroke *width* wide.

        ``None`` when the wide pen must be used instead: an antialiased
        painter, or a translucent colour (overlapping hairlines would stack its
        alpha). Qt strokes a wide non-antialiased polyline as an outline it then
        fills -- 24 ms for four 4096-channel decays at 2x -- while 1 px pens take
        Qt's line path: nine of them, offset across and along, 9 ms; every pixel
        either paints is within one logical pixel of the other's.
        """
        from qtpy import QtGui

        if qcolour.alpha() != 255 or self._p.testRenderHint(QtGui.QPainter.Antialiasing):
            return None
        device = self._p.device()
        ratio = float(device.devicePixelRatioF()) if device is not None else 1.0
        pixels = max(1, int(round(width * ratio)))
        if pixels < 2:
            return None
        unit = 1.0 / ratio
        half = pixels // 2
        steps = [k - half for k in range(pixels)]
        offsets = [(0.0, k * unit) for k in steps] + [(k * unit, 0.0) for k in steps if k]
        return offsets

    def _sweep(self, polygon, offsets, qcolour) -> None:
        from qtpy import QtCore, QtGui

        pen = QtGui.QPen(qcolour, 0)
        pen.setCosmetic(True)
        self._p.setPen(pen)
        for dx, dy in offsets:
            self._p.drawPolyline(polygon.translated(QtCore.QPointF(dx, dy)))

    def polylines(self, runs, width: float, colour: Colour) -> None:
        """Stroke several open paths in one colour and width (one series' runs).

        A trace broken into many short runs -- a prompt on a log axis, whose
        background is zero -- paid Qt's stroke setup per run: 364 calls, most of
        a frame. Long runs are stroked as joined polylines; the short ones go
        to Qt together, as one batch of segments with square caps (which cover
        their joints).
        """
        from qtpy import QtCore, QtGui

        if width <= 0.0:
            return
        import numpy as np  # noqa: PLC0415

        long_runs, pairs = [], []
        for points in runs:
            array = np.asarray(points, dtype=np.float64).reshape(-1, 2)
            if len(array) < 2:
                continue
            if len(array) >= SHORT_RUN:
                long_runs.append(array)
            else:
                segment = np.empty((2 * (len(array) - 1), 2))
                segment[0::2], segment[1::2] = array[:-1], array[1:]
                pairs.append(segment)
        colour = self._colour(colour)
        self._p.save()
        try:
            self._p.setBrush(QtCore.Qt.NoBrush)
            if long_runs:
                offsets = self._hairline_offsets(float(width) + 1.0, colour)
                if offsets is not None:
                    for array in long_runs:
                        self._sweep(_polygon(array), offsets, colour)
                else:
                    pen = QtGui.QPen(colour, float(width) + 1.0)
                    pen.setCapStyle(QtCore.Qt.FlatCap)
                    pen.setJoinStyle(QtCore.Qt.BevelJoin)
                    self._p.setPen(pen)
                    for array in long_runs:
                        self._p.drawPolyline(_polygon(array))
            if pairs:
                pen = QtGui.QPen(colour, float(width) + 1.0)
                pen.setCapStyle(QtCore.Qt.SquareCap)
                self._p.setPen(pen)
                self._p.drawLines(_polygon(np.vstack(pairs)))
        finally:
            self._p.restore()

    def polyline(self, points, width: float, colour: Colour, closed: bool = False) -> None:
        """Stroke a complete path natively, without per-segment triangle paths.

        All vertices are retained. The plot layer splits missing data into
        separate finite paths before calling this optional acceleration seam.
        Existing clipping, transforms and painter state are preserved.
        """
        from qtpy import QtCore, QtGui

        polygon = _polygon(points, closed)
        if polygon is None or width <= 0.0:
            return
        # The legacy triangle stroke includes a one-pixel same-colour edge
        # (fill_triangle). Retain its effective thickness when batching.
        pen = QtGui.QPen(self._colour(colour), float(width) + 1.0)
        pen.setCapStyle(QtCore.Qt.FlatCap)
        pen.setJoinStyle(QtCore.Qt.BevelJoin)
        self._p.save()
        try:
            self._p.setPen(pen)
            self._p.setBrush(QtCore.Qt.NoBrush)
            self._p.drawPolyline(polygon)
        finally:
            self._p.restore()

    def marker(self, x, y, fill_shape, line_shape, fill, outline, radius, weight) -> None:
        """Replay the exact triangle glyph in Qt, avoiding per-sample Python paths.

        QPicture retains the original primitives and their order, including
        translucent overlaps. Position is never quantized or used as a cache key.
        """
        from qtpy import QtCore, QtGui

        from .painter import line

        cache = getattr(self, "_marker_cache", None)
        if cache is None:
            cache = self._marker_cache = {}
        key = (tuple(fill_shape or ()), tuple(line_shape or ()),
               tuple(fill) if fill is not None else None,
               tuple(outline) if outline is not None else None, radius, weight,
               flag_value(self._p.renderHints()), self._p.opacity(), flag_value(self._p.compositionMode()))
        picture = cache.get(key)
        if picture is None:
            picture = QtGui.QPicture()
            recorder = QtGui.QPainter(picture)
            recorder.setRenderHints(self._p.renderHints())
            recorder.setOpacity(self._p.opacity())
            recorder.setCompositionMode(self._p.compositionMode())
            target = QtPainter(recorder, font_pt=self.font_pt)
            try:
                if fill_shape:
                    points = [(mx * radius, my * radius) for mx, my in fill_shape]
                    for index in range(1, len(points) - 1):
                        target.fill_triangle(points[0], points[index], points[index + 1], fill)
                if line_shape:
                    for index in range(0, len(line_shape), 2):
                        a, b = line_shape[index], line_shape[index + 1]
                        line(target, a[0] * radius, a[1] * radius,
                             b[0] * radius, b[1] * radius, weight, outline)
            finally:
                recorder.end()
            if len(cache) >= 64:
                cache.pop(next(iter(cache)))
            cache[key] = picture
        self._p.save()
        try:
            # QPicture playback rescales for document DPI. These vertices already
            # use the caller's logical coordinates, so cancel only that correction.
            self._p.translate(x, y)
            device = self._p.device()
            self._p.scale(picture.logicalDpiX() / device.logicalDpiX(),
                          picture.logicalDpiY() / device.logicalDpiY())
            picture.play(self._p)
        finally:
            self._p.restore()

    def markers(self, points, marker, fill_shape, line_shape, fill, outline, radius, weight) -> None:
        """Render dense markers using a pre-rendered sprite or exact marker glyph."""
        if not points:
            return
        from qtpy import QtCore, QtGui

        if len(points) <= 10:
            for x, y in points:
                self.marker(x, y, fill_shape, line_shape, fill, outline, radius, weight)
            return

        import math
        cache = getattr(self, "_marker_image_cache", None)
        if cache is None:
            cache = self._marker_image_cache = {}
        key = (tuple(fill_shape or ()), tuple(line_shape or ()),
               tuple(fill) if fill is not None else None,
               tuple(outline) if outline is not None else None, radius, weight,
               flag_value(self._p.renderHints()), self._p.opacity(), flag_value(self._p.compositionMode()))
        sprite_info = cache.get(key)
        if sprite_info is None:
            pad = int(math.ceil(radius + weight + 2.0))
            diam = pad * 2
            img = QtGui.QImage(diam, diam, QtGui.QImage.Format_ARGB32_Premultiplied)
            img.fill(QtCore.Qt.transparent)
            recorder = QtGui.QPainter(img)
            recorder.setRenderHints(self._p.renderHints())
            recorder.setOpacity(self._p.opacity())
            recorder.setCompositionMode(self._p.compositionMode())
            target = QtPainter(recorder, font_pt=self.font_pt)
            try:
                if fill_shape:
                    pts = [(pad + mx * radius, pad + my * radius) for mx, my in fill_shape]
                    for index in range(1, len(pts) - 1):
                        target.fill_triangle(pts[0], pts[index], pts[index + 1], fill)
                if line_shape:
                    from .painter import line
                    for index in range(0, len(line_shape), 2):
                        a, b = line_shape[index], line_shape[index + 1]
                        line(target, pad + a[0] * radius, pad + a[1] * radius,
                             pad + b[0] * radius, pad + b[1] * radius, weight, outline)
            finally:
                recorder.end()
            if len(cache) >= 64:
                cache.pop(next(iter(cache)))
            sprite_info = (img, pad)
            cache[key] = sprite_info

        img, pad = sprite_info
        pt = QtCore.QPointF(0.0, 0.0)
        p = self._p
        for x, y in points:
            pt.setX(x - pad)
            pt.setY(y - pad)
            p.drawImage(pt, img)

    def fill_triangle(
        self,
        p0: tuple[float, float],
        p1: tuple[float, float],
        p2: tuple[float, float],
        colour: Colour,
    ) -> None:
        """Fill a triangle with three independent corners. No outline.

        Stroked with a hairline pen in the **same** colour as the fill,
        rather than ``NoPen`` -- two triangles sharing an edge (a quad
        drawn as two `fill_triangle` calls, which is every quad this
        primitive serves: `line`, a marker, a projected 3-D face) are two
        independent antialiased paths, and antialiasing a shared internal
        edge from both sides does not reliably sum to full coverage: the
        gap reads as a stray hairline bisecting what should be one flat
        shape. A same-colour stroke closes it without changing anything a
        caller can see on a triangle's own *outer* boundary, where the
        stroke and the fill are the same colour anyway.
        """
        from qtpy import QtCore, QtGui

        path = QtGui.QPainterPath()
        path.moveTo(QtCore.QPointF(*p0))
        path.lineTo(QtCore.QPointF(*p1))
        path.lineTo(QtCore.QPointF(*p2))
        path.closeSubpath()
        fill = self._colour(colour)
        if fill.alpha() == 255:
            self._p.setPen(QtGui.QPen(fill, 1.0))
        else:
            # On a translucent fill the seam-closing hairline is extra
            # coverage, not a closed seam: a 1 px alpha-20 line came out at
            # 71 (fill plus two hairlines). Antialiased translucent halves
            # sharing an edge sum to about the fill's own alpha anyway.
            self._p.setPen(QtCore.Qt.NoPen)
        self._p.setBrush(fill)
        self._p.drawPath(path)

    def gradient_triangle(self, p0, p1, p2, c0: Colour, c1: Colour,
                          c2: Colour) -> None:
        """Fill a triangle with per-corner colours.

        ``QPainter`` has no vertex colours, so the triangle is split at its
        edge midpoints until neighbouring corners differ by a few levels and
        each piece is filled flat (:func:`emtk.painter.subdivide_gradient`).
        The pieces are :meth:`fill_triangle`\\ s, whose same-colour hairline
        closes the seams antialiasing would otherwise leave between them.
        """
        from .painter import subdivide_gradient

        subdivide_gradient(self.fill_triangle, p0, p1, p2, c0, c1, c2)

    def image_triangle(self, p0, p1, p2, handle, uv0=(0.0, 0.0),
                       uv1=(1.0, 0.0), uv2=(1.0, 1.0),
                       tint: Colour = (255, 255, 255, 255)) -> None:
        """Map the ``uv`` triangle of a :class:`~emtk.texture.Texture` onto a
        screen triangle: the affine transform that takes the three texel
        corners to the three screen corners, clipped to the triangle.

        Any other handle degrades to a *tint*-filled triangle.
        """
        from qtpy import QtCore, QtGui

        from .texture import Texture

        if not isinstance(handle, Texture):
            self.fill_triangle(p0, p1, p2, tint)
            return
        tw, th = handle.width, handle.height
        (u0, v0), (u1, v1), (u2, v2) = ((uv0[0] * tw, uv0[1] * th),
                                        (uv1[0] * tw, uv1[1] * th),
                                        (uv2[0] * tw, uv2[1] * th))
        den = (u1 - u0) * (v2 - v0) - (u2 - u0) * (v1 - v0)
        if den == 0:
            return
        (x0, y0), (x1, y1), (x2, y2) = p0, p1, p2
        # Solve screen = M * (u, v, 1) from the three correspondences.
        m11 = ((x1 - x0) * (v2 - v0) - (x2 - x0) * (v1 - v0)) / den
        m21 = ((x2 - x0) * (u1 - u0) - (x1 - x0) * (u2 - u0)) / den
        m12 = ((y1 - y0) * (v2 - v0) - (y2 - y0) * (v1 - v0)) / den
        m22 = ((y2 - y0) * (u1 - u0) - (y1 - y0) * (u2 - u0)) / den
        dx = x0 - m11 * u0 - m21 * v0
        dy = y0 - m12 * u0 - m22 * v0
        img = self._qimage(handle, tw, th)
        path = QtGui.QPainterPath()
        path.moveTo(QtCore.QPointF(*p0))
        path.lineTo(QtCore.QPointF(*p1))
        path.lineTo(QtCore.QPointF(*p2))
        path.closeSubpath()
        painter = self._p
        painter.save()
        try:
            painter.setClipPath(path, QtCore.Qt.IntersectClip)
            painter.setTransform(QtGui.QTransform(m11, m12, m21, m22, dx, dy), True)
            painter.setRenderHint(QtGui.QPainter.SmoothPixmapTransform, False)
            if (list(tint) + [255])[3] < 255:
                painter.setOpacity((list(tint) + [255])[3] / 255.0)
            painter.drawImage(QtCore.QPointF(0.0, 0.0), img)
        finally:
            painter.restore()

    def push_clip(self, x: float, y: float, w: float, h: float) -> None:
        """Restrict drawing to a rectangle until :meth:`pop_clip`.

        Qt's ``setClipRect`` defaults to ``ReplaceClip``, which discards the
        enclosing clip -- a child scroller's clip then wiped its window's, and
        rows past the child's bottom drew over whatever sat under it. Clips
        must intersect: every push narrows, every pop widens back.
        """
        from qtpy import QtCore  # noqa: PLC0415

        self._p.save()
        self._clips.append(True)
        self._p.setClipRect(self._rect(x, y, w, h), QtCore.Qt.IntersectClip)

    def pop_clip(self) -> None:
        """Undo the most recent :meth:`push_clip`."""
        if self._clips:
            self._clips.pop()
            self._p.restore()

    def text_width(self, string: str) -> float:
        """Advance width of *string*, in pixels."""
        try:
            return float(self._metrics.horizontalAdvance(string))
        except AttributeError:  # Qt 5.10 and older
            return float(self._metrics.width(string))

    def line_height(self) -> float:
        """Height of one line of text, in pixels."""
        return float(self._metrics.height())
