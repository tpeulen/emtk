"""Which layout the text is set with."""
from __future__ import annotations


def test_fonts_are_always_opened_with_the_basic_layout():
    """Raqm sets text a little differently and exists on some computers only."""
    import pathlib
    import re

    import emtk

    folder = pathlib.Path(emtk.__file__).parent
    opened = [path.name for path in folder.rglob("*.py") if re.search(r"\.truetype\(", path.read_text(encoding="utf-8"))]
    assert opened == ["font_cmap.py"], "open fonts with emtk.font_cmap.open_font"
    assert "layout_engine=ImageFont.Layout.BASIC" in (folder / "font_cmap.py").read_text(encoding="utf-8")
