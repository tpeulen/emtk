"""Every widget looks as in the manual: the pages of :mod:`emtk.gallery` against the committed pictures.

A change to a colour, a size or a widget fails here. Look at the new pictures, and when they are
what was meant, write them with ``python docs/make_screenshots.py gallery`` and commit them too.
"""
from __future__ import annotations

import pathlib

import numpy as np
import pytest
from PIL import Image

from emtk import gallery, theme

FOLDER = pathlib.Path(__file__).resolve().parent.parent / "docs" / "_screenshots" / "gallery"
PAGES = [page.title for page in gallery.Pages().pages]
#: Drawn with the fonts of the computer, which differ from one to the next.
OWN_FONTS = {"Text"}
#: How far a colour may be off, and in which share of the pixels it may be off by more: a rounding
#: on another processor, not a widget that moved.
OFF, SHARE = 24, 0.001


def _committed(title: str, name: str) -> np.ndarray:
    path = FOLDER / f"{title.lower().replace(' ', '_')}_{name}.png"
    if not FOLDER.parent.is_dir():
        pytest.skip("the pictures of the manual are not part of this copy")
    with Image.open(path) as picture:
        return np.asarray(picture.convert("RGB")).astype(int)


def _drawn(title: str) -> np.ndarray:
    painter = gallery.picture(title)
    return np.frombuffer(bytes(painter.px), np.uint8).reshape(painter.height, painter.width, 4)[..., :3].astype(int)


@pytest.fixture(params=["dark", "light"])
def theme_name(request):
    before = "light" if theme.is_light() else "dark"
    theme.apply_theme(request.param)
    yield request.param
    theme.apply_theme(before)


@pytest.mark.parametrize("title", PAGES)
def test_the_page_looks_as_in_the_manual(title, theme_name, tmp_path):
    expected, drawn = _committed(title, theme_name), _drawn(title)
    assert drawn.shape == expected.shape
    if title in OWN_FONTS:
        return
    off = np.abs(drawn - expected).max(axis=2) > OFF
    if off.mean() > SHARE:
        both = np.concatenate((expected, drawn, np.repeat(off[..., None] * 255, 3, axis=2)), axis=1)
        path = tmp_path / f"{title}_{theme_name}.png"
        Image.fromarray(both.astype(np.uint8)).save(path)
        rows, columns = np.nonzero(off)
        pytest.fail(f"{off.mean():.2%} of {title!r} ({theme_name}) looks different, in x {columns.min()} to {columns.max()}, "
                    f"y {rows.min()} to {rows.max()}; before, now and the difference: {path}")


def test_a_menu_is_open_and_a_tooltip_is_up_in_the_pictures():
    from emtk.testing import MetricPainter

    def strings(title):
        return " ".join(gallery.picture(title, lambda _w, _h: MetricPainter()).strings)

    assert "Autosave" in strings("Menus")
    assert "Several files are added up." in strings("Messages").replace("  ", " ")


def test_no_picture_of_a_page_that_is_gone():
    if not FOLDER.parent.is_dir():
        pytest.skip("the pictures of the manual are not part of this copy")
    names = {f"{title.lower().replace(' ', '_')}_{name}.png" for title in PAGES for name in ("dark", "light")}
    assert {path.name for path in FOLDER.iterdir()} == names


def test_the_gallery_runs_as_a_program():
    from emtk.testing import MetricPainter

    app = gallery.make_app()
    for _ in range(2):
        painter = MetricPainter()
        app.draw(painter, 0.0, 0.0, 900.0, 640.0)
    assert {"Light theme", *PAGES} <= set(painter.strings)
