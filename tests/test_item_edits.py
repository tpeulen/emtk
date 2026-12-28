"""When an item is active, and when an edit is finished: the moment at which a program uses the value.

A text field used to be "active" only while the mouse button was down in it. The end of an edit was
therefore reported on the click into the field, and not when the field was left.
"""
from __future__ import annotations

import pytest

from emtk import im
from emtk.im_core import IO
from emtk.keys import KEY_ESCAPE, KEY_RETURN, KEY_TAB
from emtk.testing import MetricPainter

BOX = (0.0, 0.0, 400.0, 300.0)


class _App:
    """One control and a button below it; what the control reports in each frame."""

    def __init__(self, widget, value):
        self.widget, self.value = widget, value
        self.io, self.storage = IO(), {}
        self.log = []
        self.frame()

    def frame(self):
        with im.frame(MetricPainter(), BOX, io=self.io, storage=self.storage):
            im.begin("w", BOX)
            changed, self.value = self.widget(self.value)
            self.rect = im.get_item_rect()
            self.now = {name: getattr(im, f"is_item_{name}")() for name in (
                "active", "activated", "deactivated", "edited", "deactivated_after_edit")}
            self.any = im.is_any_item_active()
            im.button("elsewhere")
            self.other = im.get_item_rect()
            im.end()
        self.log.append({name for name, is_so in self.now.items() if is_so})

    def click(self, rect, at=0.5, double=False):
        self.io.mouse_pos = (rect[0] + rect[2] * at, rect[1] + rect[3] / 2)
        self.io.mouse_down[0] = self.io.mouse_clicked[0] = True
        self.io.mouse_double_clicked[0] = double
        self.frame()
        self.io.mouse_down[0] = self.io.mouse_clicked[0] = self.io.mouse_double_clicked[0] = False
        self.io.mouse_released[0] = True
        self.frame()
        self.io.mouse_released[0] = False
        self.frame()

    def key(self, key=0, text=""):
        self.io.key, self.io.text, self.io.key_events[:] = key, text, [(key, text, 0)]
        self.frame()
        self.io.key, self.io.text, self.io.key_events[:] = 0, "", []
        self.frame()

    def finished(self) -> int:
        """How often an edit was reported as finished since the last question."""
        count = sum("deactivated_after_edit" in frame for frame in self.log)
        self.log.clear()
        return count


FIELDS = {
    "text": (lambda v: im.input_text("##f", v), "abc"),
    "wrapped": (lambda v: im.input_text_wrapped("##f", v)[:2], "abc"),
}


@pytest.mark.parametrize("name", list(FIELDS))
def test_a_field_is_active_until_it_is_left(name):
    app = _App(*FIELDS[name])
    app.click(app.rect)
    assert app.log[1] == {"active", "activated"} and all(frame == {"active"} for frame in app.log[2:])
    assert app.any and not app.finished(), "a click into the field is no edit"
    app.click(app.other)
    assert app.log[0] == {"deactivated"} and not app.log[-1] and not app.any
    assert not app.finished(), "nothing was changed"


@pytest.mark.parametrize("name", list(FIELDS))
def test_an_edit_is_finished_when_the_field_is_left(name):
    app = _App(*FIELDS[name])
    app.click(app.rect)
    app.key(text="x")
    app.key(text="y")
    assert "edited" in app.log[-2] and "edited" not in app.log[-1]
    assert not app.finished()
    app.click(app.other)
    assert app.finished() == 1 and "xy" in app.value


def test_enter_finishes_an_edit_and_leaving_afterwards_does_not_again():
    app = _App(*FIELDS["text"])
    app.click(app.rect)
    app.key(KEY_RETURN)
    assert not app.finished(), "nothing was changed yet"
    app.key(text="x")
    assert not app.finished(), "the Enter before does not count for this edit"
    app.key(KEY_RETURN)
    assert app.finished() == 1 and app.now["active"]
    app.click(app.other)
    assert not app.finished()


def test_tab_finishes_an_edit():
    app = _App(*FIELDS["text"])
    app.io.config_flags |= im.ConfigFlags.NAV_ENABLE_KEYBOARD
    app.click(app.rect)
    app.key(text="x")
    app.finished()
    app.key(KEY_TAB)
    assert app.finished() == 1


NUMBERS = {
    "drag": (lambda v: im.drag_float("##f", v), 1.0),
    "slider": (lambda v: im.slider_float("##f", v, 0.0, 9.0), 1.0),
    "input": (lambda v: im.input_int("##f", v, 0, 0), 1),
}


@pytest.mark.parametrize("name", list(NUMBERS))
def test_a_typed_number_is_finished_by_enter_and_dropped_by_escape(name):
    for key, times, value in ((KEY_RETURN, 1, 7), (KEY_ESCAPE, 0, 1)):
        app = _App(*NUMBERS[name])
        app.click(app.rect, at=0.3)
        app.value = NUMBERS[name][1]
        app.click(app.rect, at=0.3, double=True)
        app.value = NUMBERS[name][1]
        assert app.now["active"], "the field is open for typing"
        app.finished()
        app.key(text="7")
        assert not app.finished()
        app.key(key)
        assert app.finished() == times and app.value == value and not app.now["active"]


def test_a_scrub_is_one_edit_and_a_click_is_none():
    app = _App(*NUMBERS["drag"])
    app.click(app.rect, at=0.3)
    assert not app.finished()
    app = _App(*NUMBERS["drag"])
    x, y = app.rect[0] + 20, app.rect[1] + 5
    app.io.mouse_pos, app.io.mouse_down[0], app.io.mouse_clicked[0] = (x, y), True, True
    app.frame()
    app.io.mouse_clicked[0] = False
    for step in (10, 20, 30):
        app.io.mouse_pos = (x + step, y)
        app.frame()
    assert "edited" in app.log[-1] and not app.finished()
    app.io.mouse_down[0], app.io.mouse_released[0] = False, True
    app.frame()
    app.frame()
    assert app.finished() == 1


def test_a_check_box_and_a_header():
    app = _App(lambda v: im.checkbox("c", v), False)
    app.click(app.rect)
    assert app.value and app.finished() == 1
    toggled = []

    def header(value):
        is_open = im.collapsing_header("more")
        toggled.append(im.is_item_toggled_open())
        return False, is_open

    app = _App(header, False)
    app.click(app.rect)
    assert app.value and sum(toggled) == 1 and not toggled[-1]
