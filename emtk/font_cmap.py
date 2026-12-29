"""Which characters a font file covers: its ``cmap`` table, read with the standard library.

The one thing emtk asks of a font's tables (Pillow rasterises the glyphs), so it is
read here rather than through fontTools: emtk has no dependencies, and a lazy import
that happened to resolve in a development environment was missing from an installed one.
Only the ``cmap`` table is read from disk, not the whole font.
"""
from __future__ import annotations

import struct
import sys
from array import array

__all__ = ["codepoints", "face_count", "open_font"]

#: ``(platform, encoding)`` of the Unicode subtables, the widest first.
_UNICODE = ((3, 10), (0, 6), (0, 4), (3, 1), (0, 3), (0, 2), (0, 1), (0, 0))
_LAST = 0x10FFFF


def _read(stream, offset: int, length: int) -> bytes:
    stream.seek(offset)
    data = stream.read(length)
    if len(data) != length:
        raise ValueError("truncated font file")
    return data


def _faces(stream) -> list[int]:
    """File offsets of the faces: one, or a collection's."""
    tag, _version, count = struct.unpack(">4sII", _read(stream, 0, 12))
    if tag != b"ttcf":
        return [0]
    return list(struct.unpack(f">{count}I", _read(stream, 12, 4 * count)))


def _cmap_table(stream, face: int) -> bytes:
    (tables,) = struct.unpack(">H", _read(stream, face + 4, 2))
    directory = _read(stream, face + 12, 16 * tables)
    for tag, _checksum, offset, length in struct.iter_unpack(">4sIII", directory):
        if tag == b"cmap":
            return _read(stream, offset, length)
    raise ValueError("the font has no cmap table")


def _u16(data: bytes) -> array:
    """Big-endian 16-bit values; a trailing odd byte is dropped."""
    values = array("H", data[: len(data) & ~1])
    if sys.byteorder == "little":
        values.byteswap()
    return values


def _segments(table: bytes, at: int) -> set[int]:
    """Format 4: 16-bit segments, a glyph id of 0 meaning *not covered*."""
    (length, _language, twice) = struct.unpack_from(">HHH", table, at + 2)
    n = twice // 2
    # A table too long for its 16-bit length field stores it wrapped: read on to the end.
    words = _u16(table[at + 14:] if length < 16 + 8 * n else table[at + 14:at + length])
    ends, starts = words[:n], words[n + 1:2 * n + 1]
    deltas, offsets = words[2 * n + 1:3 * n + 1], words[3 * n + 1:4 * n + 1]
    covered: set[int] = set()
    for i, (start, end, delta, offset) in enumerate(zip(starts, ends, deltas, offsets)):
        if start == 0xFFFF:
            continue
        if offset in (0, 0xFFFF):
            covered.update(range(start, end + 1))
            notdef = -delta & 0xFFFF  # the one code the delta sends to glyph 0
            if start <= notdef <= end:
                covered.discard(notdef)
            continue
        first = 3 * n + 1 + i + offset // 2
        for code in range(start, end + 1):
            where = first + code - start
            if where < len(words) and words[where] and (words[where] + delta) & 0xFFFF:
                covered.add(code)
    covered.discard(0xFFFF)
    return covered


def _subtable(table: bytes, at: int) -> set[int]:
    (kind,) = struct.unpack_from(">H", table, at)
    if kind == 4:
        return _segments(table, at)
    if kind == 0:
        return {code for code, glyph in enumerate(table[at + 6:at + 262]) if glyph}
    if kind == 6:
        first, count = struct.unpack_from(">HH", table, at + 6)
        glyphs = _u16(table[at + 10:at + 10 + 2 * count])
        return {first + i for i, glyph in enumerate(glyphs) if glyph}
    if kind == 10:
        first, count = struct.unpack_from(">II", table, at + 12)
        glyphs = _u16(table[at + 20:at + 20 + 2 * count])
        return {first + i for i, glyph in enumerate(glyphs) if glyph}
    if kind in (12, 13):
        (count,) = struct.unpack_from(">I", table, at + 12)
        covered: set[int] = set()
        for start, end, glyph in struct.iter_unpack(">III", table[at + 16:at + 16 + 12 * count]):
            if glyph == 0:  # .notdef: the first code of a 12 group, all of a 13 group
                start = start + 1 if kind == 12 else end + 1
            covered.update(range(start, min(end, _LAST) + 1))
        return covered
    raise ValueError(f"cmap format {kind} is not read")


def face_count(path) -> int:
    """How many faces the file holds: 1, or a ``.ttc`` collection's number."""
    with open(path, "rb") as stream:
        return len(_faces(stream))


def open_font(path: str, size: float, index: int = 0):
    """The font file *path* in *size* pixels, for PIL to draw with.

    Always with PIL's basic layout. The other one, Raqm, exists where the computer has its libraries
    and sets the same characters a little differently; a window would look different from one computer
    to the next. emtk places the characters itself and needs no layout of a line.
    """
    from PIL import ImageFont  # noqa: PLC0415

    return ImageFont.truetype(str(path), size, index=index, layout_engine=ImageFont.Layout.BASIC)


def codepoints(path, index: int = 0) -> frozenset[int]:
    """The Unicode codepoints face *index* of the font file *path* covers.

    Raises
    ------
    OSError, ValueError
        The file cannot be read, or it has no Unicode ``cmap`` (a symbol font).
    """
    with open(path, "rb") as stream:
        faces = _faces(stream)
        if not 0 <= index < len(faces):
            raise ValueError(f"{path} has no face {index}")
        try:
            table = _cmap_table(stream, faces[index])
            (count,) = struct.unpack_from(">H", table, 2)
            records = {(platform, encoding): at for platform, encoding, at
                       in struct.iter_unpack(">HHI", table[4:4 + 8 * count])}
            for key in _UNICODE:
                if key in records:
                    return frozenset(_subtable(table, records[key]))
        except struct.error as error:
            raise ValueError(f"unreadable cmap in {path}: {error}") from None
    raise ValueError(f"{path} has no Unicode cmap")
