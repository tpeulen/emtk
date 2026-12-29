"""``window_padding``: room between a window's outline and its content, none unless asked for."""

from __future__ import annotations

import pytest

import emtk
from emtk.testing import RecordingPainter


def _draw(gui, padding=None, box=(10.0, 20.0, 200.0, 100.0), frames=2, **kwargs):
    io, storage, seen = emtk.IO(), {}, {}
    for _ in range(frames):
        painter = RecordingPainter()
        with emtk.frame(painter, (0, 0, 400, 300), io=io, storage=storage):
            if padding is not None:
                emtk.push_style_var("window_padding", padding)
            emtk.begin("w", box, **kwargs)
            if padding is not None:
                emtk.pop_style_var()
            seen["cursor"] = emtk.get_cursor_screen_pos()
            seen["avail"] = emtk.get_content_region_avail()[:2]
            gui()
            seen["after"] = emtk.get_cursor_screen_pos()
            seen["box"] = emtk.get_current_context().current_window.box
            emtk.end()
            seen["end_box"] = emtk.get_current_context().windows[0].box
    return painter, seen


def test_by_default_the_box_is_the_content():
    _p, seen = _draw(lambda: emtk.text("a"))
    assert tuple(seen["cursor"]) == (10.0, 20.0) and tuple(seen["avail"]) == (200.0, 100.0)


def test_the_content_is_set_in_on_all_sides_and_the_window_is_not():
    painter, seen = _draw(lambda: emtk.text("a"), padding=(8.0, 6.0))
    assert tuple(seen["cursor"]) == (18.0, 26.0) and tuple(seen["avail"]) == (184.0, 88.0)
    assert tuple(seen["box"]) == (10.0, 20.0, 200.0, 100.0)
    assert painter.texts[0][0] == 18.0


def test_a_window_smaller_than_its_padding_has_no_room_and_no_error():
    _p, seen = _draw(lambda: emtk.text("a"), padding=(80.0, 60.0), box=(0.0, 0.0, 30.0, 10.0))
    assert seen["avail"][0] == 0.0 and seen["avail"][1] == 0.0


def test_a_window_that_follows_its_content_keeps_the_padding_on_both_sides():
    def gui():
        emtk.dummy((50.0, 30.0))

    _p, tight = _draw(gui, auto_resize=True)
    _p, padded = _draw(gui, padding=(8.0, 6.0), auto_resize=True)
    assert padded["end_box"][2] == pytest.approx(tight["end_box"][2] + 16.0)
    assert padded["end_box"][3] == pytest.approx(tight["end_box"][3] + 12.0)


def test_the_menu_bar_runs_from_edge_to_edge():
    def gui():
        emtk.begin_menu_bar()
        if emtk.begin_menu("File"):
            emtk.end_menu()
        emtk.end_menu_bar()

    plain, a = _draw(gui)
    painter, b = _draw(gui, padding=(8.0, 6.0))
    bar = [f for f in painter.fills if f[2] == 200.0 and f[3] < 30.0]
    assert bar and bar[0][:2] == (10.0, 20.0)
    title = next(t for t in painter.texts if t[5] == "File")
    assert title[0] == next(t for t in plain.texts if t[5] == "File")[0] + 8.0
    # The rule touches the bar; the content begins one gap below it, or as far as the window keeps its content.
    gap = emtk.Style().item_spacing[1]
    assert a["after"] == (10.0, 20.0 + bar[0][3] + 1.0 + gap)
    assert b["after"] == (18.0, 20.0 + bar[0][3] + 1.0 + 6.0)
