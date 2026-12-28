"""What is no whole number, typed or pasted into a number, leaves the value as it was."""
from __future__ import annotations

import pytest

from emtk import clipboard, im, keys
from emtk.app import CONTROL_MODIFIER, ImApp
from emtk.events import LEFT_BUTTON
from emtk.testing import Driver
from emtk.widgets.inputs import InputScalar

NOT_WHOLE = ["1e999", "-1e999", "9" * 5000, "nan", "inf", "", "-", "1e", "²", "\x00", "\ud800"]


def _enter(field, text, start, monkeypatch, paste):
    monkeypatch.setattr(clipboard, "paste", lambda *_a, **_k: text)
    state = {"value": start}

    def gui():
        im.set_next_item_width(200.0)
        args = (0, 10) if "slider" in field.__name__ else ()
        place = im.get_cursor_screen_pos()
        _, state["value"] = field("n", state["value"], *args)
        state["rect"] = (*place, 200.0, im.get_item_rect()[3])

    driver = Driver(ImApp(gui), (400, 100))
    driver.frame(2)
    x, y, _w, h = state["rect"]
    at = (x + 40.0, y + h / 2)
    driver.hover(at)
    driver.surface.on_pointer_press(*at, LEFT_BUTTON, CONTROL_MODIFIER)
    driver.frame()
    driver.surface.on_pointer_release(*at, LEFT_BUTTON, CONTROL_MODIFIER)
    driver.frame()
    if paste:
        driver.key(ord("V"), "", CONTROL_MODIFIER)
    else:
        driver.key(0, text)
    driver.press(keys.KEY_RETURN)
    driver.frame(2)
    return state["value"]


def lower_end(label, value):
    """The first of the two numbers of ``drag_int_range2``."""
    im.set_next_item_width(200.0)
    changed, low, _high = im.drag_int_range2(label, value, 9)
    return changed, low


@pytest.mark.parametrize("paste", [False, True], ids=["typed", "pasted"])
@pytest.mark.parametrize("field", [im.input_int, im.drag_int, im.slider_int], ids=lambda f: f.__name__)
def test_a_whole_number_stays_when_the_text_is_none(field, paste, monkeypatch):
    for text in NOT_WHOLE:
        assert _enter(field, text, 3, monkeypatch, paste) == 3, repr(text[:12])
    assert _enter(field, "7", 3, monkeypatch, paste) == 7


def test_the_lower_end_of_a_range_stays_a_whole_number(monkeypatch):
    for text in NOT_WHOLE:      # more than the upper end stops there, as any large number does
        expected = 9 if text in ("1e999", "9" * 5000, "inf") else 3
        assert _enter(lower_end, text, 3, monkeypatch, True) == expected, repr(text[:12])


@pytest.mark.parametrize("field", [im.input_float, im.drag_float, im.slider_float], ids=lambda f: f.__name__)
def test_a_number_field_is_drawn_after_any_text(field, monkeypatch):
    for text in NOT_WHOLE:
        for paste in (False, True):
            assert isinstance(_enter(field, text, 3.0, monkeypatch, paste), float), repr(text[:12])


def test_the_box_for_whole_numbers_keeps_its_value():
    # it reads as far as the text is a number, as its reference does: "1e999" is 1 there
    for text in NOT_WHOLE:
        box = InputScalar("n", 3, integer=True)
        box.begin_edit()
        box.field.set_text(text)
        assert box.commit() == {"1": 1, "-1": -1}.get(text.split("e")[0], 3), repr(text[:12])
