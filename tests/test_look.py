"""What the look promises: every state can be read and told apart, text is cut in one way.

Pictures of all of it are compared in ``tests/test_gallery.py``; here are the rules that hold for
any palette, measured on what is drawn.
"""

from __future__ import annotations

import itertools
import time
import unicodedata

import pytest

from emtk import gallery, im, style, theme
from emtk.testing import PixelPainter, RecordingPainter


@pytest.fixture(params=["dark", "light"])
def palette(request):
    theme.apply_theme(request.param)
    yield request.param
    theme.apply_theme("dark")


def _cells(title: str) -> dict:
    """``{(row, state): pixels}`` of a page of states."""
    pages = gallery.Pages()
    page = pages.page(title)
    w, h = (int(v + 16) for v in page.size)
    painter = None
    for _ in range(4):
        painter = PixelPainter(w, h)
        gallery.draw_page(painter, page)
    np = pytest.importorskip("numpy")
    image = np.frombuffer(bytes(painter.px), dtype=np.uint8).reshape(h, w, -1)
    return {key: image[int(y):int(y + bh), int(x):int(x + bw)].copy()
            for key, (x, y, bw, bh) in gallery.state_boxes(title).items()}


@pytest.mark.parametrize("title", list(gallery.WIDGETS))
def test_every_widget_shows_the_pointer_and_the_focus(palette, title):
    np = pytest.importorskip("numpy")
    cells = _cells(title)
    rows = {row for row, _state in cells}
    assert len(rows) == len(gallery.WIDGETS[title])
    for row in sorted(rows):
        if row in ("progress",):       # shows a number, takes no input
            continue
        normal = cells[row, "normal"].astype(int)
        for state in ("hovered", "focused", "disabled"):
            if row in ("tab", "colour") and state == "disabled":
                continue
            if row == "tab" and state == "hovered":     # the open tab does nothing when pressed
                continue
            other = cells[row, state].astype(int)
            changed = int((np.abs(normal - other).max(axis=-1) > 20).sum())
            assert changed > 12, f"{palette}: {row} looks the same {state} ({changed} pixels)"


@pytest.mark.parametrize("name", ["check box", "radio"])
def test_the_mark_of_a_checked_box_is_seen_in_every_state(palette, name):
    """Under the pointer the box took the blue of its mark, and a checked box looked empty."""
    np = pytest.importorskip("numpy")
    on, off = {"check box": ("checked", "check box"), "radio": ("chosen", "radio")}[name]
    cells = _cells("Fields")
    for state in ("normal", "hovered", "pressed"):
        a, b = cells[on, state].astype(int), cells[off, state].astype(int)
        side = a.shape[0]
        marked = int((np.abs(a - b)[:, :side].max(axis=-1) > 60).sum())
        assert marked >= 12, f"{palette}, {state}: {marked} pixels tell on from off"


def test_series_colours_stay_apart_for_colour_blind_readers():
    np = pytest.importorskip("numpy")
    from emtk.implot_internal import SERIES_COLOURS

    # Machado, Oliveira and Fernandes (2009), full dichromacy, on linear light
    seen_by = {
        "all cones": np.eye(3),
        "no red cones": [[0.152286, 1.052583, -0.204868], [0.114503, 0.786281, 0.099216],
                         [-0.003882, -0.048116, 1.051998]],
        "no green cones": [[0.367322, 0.860646, -0.227968], [0.280085, 0.672501, 0.047413],
                           [-0.011820, 0.042940, 0.968881]],
        "no blue cones": [[1.255528, -0.076749, -0.178779], [-0.078411, 0.930809, 0.147602],
                          [0.004733, 0.691367, 0.303900]],
    }

    def oklab(rgb):
        lms = np.array([[0.4122214708, 0.5363325363, 0.0514459929],
                        [0.2119034982, 0.6806995451, 0.1073969566],
                        [0.0883024619, 0.2817188376, 0.6299787005]]) @ np.clip(rgb, 0, 1)
        return 100 * np.array([[0.2104542553, 0.7936177850, -0.0040720468],
                               [1.9779984951, -2.4285922050, 0.4505937099],
                               [0.0259040371, 0.7827717662, -0.8086757660]]) @ np.cbrt(lms)

    c = np.array(SERIES_COLOURS) / 255.0
    linear = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    for who, matrix in seen_by.items():
        lab = [oklab(np.asarray(matrix) @ rgb) for rgb in linear]
        for i, j in itertools.combinations(range(len(lab)), 2):
            least = 11.0 if j < 4 else 7.0 if j < 6 else 5.0
            apart = float(np.linalg.norm(lab[i] - lab[j]))
            assert apart >= least, f"{who}: colours {i} and {j} are {apart:.1f} apart"


# ------------------------------------------------------------------------- shortened text
def _measure(text: str) -> float:
    """Seven pixels a letter, nothing for what sits on the letter before."""
    return 7.0 * sum(1 for c in text if not (unicodedata.combining(c) or ord(c) in (0x200D, 0xFE0F)))


def test_text_is_cut_with_one_ellipsis_wherever_it_is_cut():
    assert style.elide(_measure, "photons", 49.0) == "photons"
    assert style.elide(_measure, "photons", 48.0) == "photo…"
    assert style.elide(_measure, "a long name", 3 * 7.0) == "a…"      # no space before the dots
    assert style.elide(_measure, "/data/run/m000.ptu", 9 * 7.0, start=True) == "…m000.ptu"
    assert style.elide(_measure, "photons", 7.0) == "…"
    for room in (5.0, 0.0, -3.0):
        assert style.elide(_measure, "photons", room) == ""
    assert style.fit_text(RecordingPainter(), "photons", 48.0) == "photo…"


@pytest.mark.parametrize("path", ["/data/2026/run/m000.ptu", "~/data/run/m000.ptu", "C:\\data\\run\\m000.ptu",
                                  "../data/run/m000.ptu", "/data/my long folder/m000.ptu"])
def test_of_a_path_the_file_name_stays(path):
    assert style.elide(_measure, path, 9 * 7.0) == "…m000.ptu"
    assert style.elide(_measure, path, 9 * 7.0, start=False).startswith(path[:4])
    assert style.elide(_measure, "Folder: " + path, 18 * 7.0).startswith("Folder: …")
    assert style.elide(_measure, "Folder: " + path, 18 * 7.0).endswith("m000.ptu")
    # no room for both: the words say what it is
    assert style.elide(_measure, "Folder: " + path, 9 * 7.0) == "Folder:…"


def test_a_slash_does_not_make_a_path():
    for text in ("counts / s in the green channel", "fitted / queued / empty rows", "N/A for all of these",
                 "mol/l of the dye in the buffer"):
        assert style.elide(_measure, text, 70.0).startswith(text[:5]), text


def test_a_cut_never_parts_a_letter_from_its_accent():
    word = "e\u0301" * 10
    for letters in range(2, 9):
        cut = style.elide(_measure, word, 7.0 * letters)
        assert cut.endswith("…") and len(cut[:-1]) % 2 == 0, ascii(cut)
        tail = style.elide(_measure, word, 7.0 * letters, start=True)
        assert not unicodedata.combining(tail[1]), ascii(tail)


def test_a_megabyte_of_text_costs_no_more_than_a_line_of_it():
    text = "wavelength " * 100_000
    seen = []
    start = time.process_time()
    cut = style.elide(lambda t: seen.append(len(t)) or _measure(t), text, 200.0)
    assert cut.startswith("wavelength ") and _measure(cut) <= 200.5
    assert max(seen) < 400 and time.process_time() - start < 0.1


def test_the_digits_over_a_slider_grab_can_be_read(palette):
    """Every colour a number is drawn in reads on what lies under it."""
    painter = RecordingPainter()
    with im.frame(painter, (0, 0, 400, 100)):
        im.set_next_item_width(200.0)
        im.slider_float("v", 0.5, 0.0, 1.0)
        grab = im.get_style().color(im.Col.SLIDER_GRAB)
        ground = style.composite(grab, (*style.WINDOW_BG[:3], 255))
    inks = {tuple(t[6]) for t in painter.texts if t[5] == "0.500"}
    assert len(inks) == 2 or style.contrast_ratio(next(iter(inks)), ground) >= 4.5
    assert max(style.contrast_ratio(ink, ground) for ink in inks) >= 4.5


# ------------------------------------------------------------------------------- markdown
def test_nested_items_and_quotes_are_set_in():
    from emtk.widgets.markdown import parse_markdown, render_markdown

    source = "1. one\n2. two\n   - under two\n   - and again\n3. three\n\n> quoted"
    items = [b for b in parse_markdown(source) if b.kind == "list_item"]
    assert [b.level for b in items] == [0, 0, 1, 1, 0]
    painter = RecordingPainter()
    with im.frame(painter, (0, 0, 400, 400)):
        render_markdown(source)
    at = {t[5]: t[0] for t in painter.texts}
    assert at["one"] == at["two"] == at["three"] < at["under two"] == at["and again"]
    assert at["quoted"] > min(at.values())
    assert not any("[]" in s for s in painter.strings)
