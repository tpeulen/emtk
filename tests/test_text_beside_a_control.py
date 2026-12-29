"""Text beside a control stands on the line of the control's own text (``CurrLineTextBaseOffset``)."""

from __future__ import annotations

import pytest

import emtk
from emtk import im
from emtk.testing import RecordingPainter

BOX = (0.0, 0.0, 400.0, 300.0)


def _tops(gui) -> dict:
    painter = RecordingPainter()
    with emtk.frame(painter, BOX, io=im.IO(), storage={}):
        im.begin("w", BOX)
        gui()
        im.end()
    return {t[5]: t[1] for t in painter.texts}


CONTROLS = {
    "button": lambda: im.button("control"),
    "check box": lambda: im.checkbox("control", True),
    "field": lambda: (im.set_next_item_width(80.0), im.input_text("control", "x")),
}


@pytest.mark.parametrize("control", CONTROLS)
@pytest.mark.parametrize("beside", [im.text, im.text_disabled, im.text_wrapped, im.small_button, im.text_link])
def test_what_is_one_line_tall_is_level_with_the_control(control, beside):
    def gui():
        CONTROLS[control]()
        im.same_line()
        beside("beside")
        im.text("below")

    tops = _tops(gui)
    assert tops["beside"] == pytest.approx(tops["control"], abs=0.51)
    assert tops["below"] > tops["beside"] + 16.0


def test_the_first_line_of_a_longer_text_is_level_with_the_control():
    def gui():
        im.button("control")
        im.same_line()
        im.text("first\nsecond")
        im.text("below")

    tops = _tops(gui)
    assert tops["first"] == tops["control"]
    assert tops["below"] >= tops["second"] + 16.0


def test_all_texts_and_controls_of_a_line_are_level():
    def gui():
        im.button("a")
        for name in ("b", "c"):
            im.same_line()
            im.text(name)
        im.same_line()
        im.button("d")
        im.same_line()
        im.begin_group()
        im.text("e")
        im.end_group()
        im.same_line()
        im.text("f")

    assert len(set(_tops(gui).values())) == 1


def test_text_at_the_start_of_a_line_and_below_a_high_picture_is_not_moved():
    def gui():
        im.text("start")
        im.button("control")
        im.text("next")
        im.dummy(40.0, 120.0)
        im.same_line()
        im.text("beside a picture")

    tops = _tops(gui)
    assert tops["start"] == 0.0 or tops["start"] < tops["control"]
    plain = _tops(lambda: (im.text("start"), im.button("control"), im.text("next")))
    assert {k: tops[k] for k in plain} == plain
    assert tops["beside a picture"] == pytest.approx(tops["next"] + 16.0 + 4.0, abs=2.0)


def test_a_cursor_that_was_moved_is_where_it_was_put():
    def gui():
        im.button("control")
        im.same_line()
        x, y = im.get_cursor_screen_pos()
        im.set_cursor_screen_pos((x, y + 40.0))
        im.text("moved")
        placed.append(y + 40.0)

    placed: list = []
    assert _tops(gui)["moved"] == placed[-1]


def test_text_moved_along_the_line_stays_level_and_the_line_keeps_its_height():
    def gui(move):
        im.button("control")
        im.same_line()
        if move:
            im.set_cursor_pos_x(im.get_cursor_pos()[0] + 60.0)
        im.text("right")
        im.text("next")

    moved, still = _tops(lambda: gui(True)), _tops(lambda: gui(False))
    assert moved == still


def test_text_at_the_right_of_a_menu_bar_is_level_with_the_titles():
    def gui():
        im.begin_menu_bar()
        if im.begin_menu("File"):
            im.end_menu()
        im.same_line()
        im.set_cursor_pos_x(120.0)
        im.text("project")
        im.end_menu_bar()

    tops = _tops(gui)
    assert tops["project"] == tops["File"]


def test_text_beside_a_group_is_level_with_the_first_line_of_the_group():
    def gui(first, second):
        im.begin_group()
        first("a")
        second("b")
        im.end_group()
        im.same_line()
        im.text("beside")

    tops = _tops(lambda: gui(im.text, im.button))
    assert tops["beside"] == tops["a"]
    tops = _tops(lambda: gui(im.button, im.text))
    assert tops["beside"] == tops["a"]
