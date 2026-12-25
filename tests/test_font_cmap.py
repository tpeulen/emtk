"""The in-tree ``cmap`` reader: synthetic tables anywhere, fontTools as the oracle where it is."""
from __future__ import annotations

import struct

import pytest

from emtk.font_cmap import codepoints, face_count


def _font(subtable: bytes, platform: int = 3, encoding: int = 10) -> bytes:
    cmap = struct.pack(">HHHHI", 0, 1, platform, encoding, 12) + subtable
    return struct.pack(">IHHHH", 0x10000, 1, 0, 0, 0) + struct.pack(
        ">4sIII", b"cmap", 0, 28, len(cmap)) + cmap


def _format4(segments) -> bytes:
    """``(start, end, delta)`` segments with no glyph array, closed by the 0xFFFF one."""
    segments = [*segments, (0xFFFF, 0xFFFF, 1)]
    n = len(segments)
    starts, ends, deltas = zip(*segments)
    body = struct.pack(f">{n}HH{n}H{n}H{n}H", *ends, 0, *starts, *deltas, *[0] * n)
    return struct.pack(">7H", 4, 14 + len(body), 0, 2 * n, 0, 0, 0) + body


@pytest.mark.parametrize("subtable, expected", [
    (_format4([(65, 70, 0), (0x400, 0x402, 0)]), {*range(65, 71), 0x400, 0x401, 0x402}),
    (_format4([(65, 67, 0x10000 - 66)]), {65, 67}),            # 66 lands on .notdef
    (struct.pack(">HHIII", 12, 0, 28, 0, 1) + struct.pack(">III", 0x1F600, 0x1F602, 5),
     {0x1F600, 0x1F601, 0x1F602}),
    (struct.pack(">HHHHH", 6, 16, 0, 48, 3) + struct.pack(">HHH", 1, 0, 2), {48, 50}),
])
def test_synthetic_tables(tmp_path, subtable, expected):
    path = tmp_path / "f.ttf"
    path.write_bytes(_font(subtable))
    assert face_count(path) == 1
    assert codepoints(path) == expected


def test_what_cannot_be_read_is_a_value_error(tmp_path):
    path = tmp_path / "f.ttf"
    for data in (b"", b"not a font at all", _font(_format4([]), 3, 0), _font(b"\x00\x0c")):
        path.write_bytes(data)
        with pytest.raises(ValueError):
            codepoints(path)


def test_installed_fonts_agree_with_fonttools():
    tt = pytest.importorskip("fontTools.ttLib")
    from emtk.font_render import _faces

    faces = {(f.path, f.index) for styles in _faces().values() for f in styles}
    checked = 0
    for path, index in sorted(faces)[:60]:
        try:
            font = tt.TTFont(path, fontNumber=index, lazy=True)
            best = font.getBestCmap()
        except Exception:  # noqa: BLE001 - not a font fontTools opens
            continue
        if best is None:
            continue
        assert codepoints(path, index) == {c for c, name in best.items() if font.getGlyphID(name)}
        checked += 1
    if not checked:
        pytest.skip("no installed fonts")
