"""A double click counts as the host reports it, also when a frame takes longer than a double click may."""
from __future__ import annotations

import pytest

from emtk import im, im_core, keys
from emtk.app import ImApp
from emtk.events import LEFT_BUTTON
from emtk.testing import Driver


class SlowClock:
    """The clock of the frames: each look at it is 0.6 s later."""

    def __init__(self):
        self.now = 1000.0

    def monotonic(self):
        self.now += 0.6
        return self.now


def _double_click(driver, at):
    driver.hover(at)
    for double in (False, True):
        driver.surface.on_pointer_press(*at, LEFT_BUTTON, 0, double=double)
        driver.frame()
        driver.surface.on_pointer_release(*at, LEFT_BUTTON, 0)
        driver.frame()


@pytest.mark.parametrize("field", [im.drag_float, im.drag_int, im.input_float, im.input_int, im.slider_float,
                                   im.slider_int], ids=lambda f: f.__name__)
def test_a_double_click_opens_a_number_for_typing(field, monkeypatch):
    monkeypatch.setattr(im_core, "time", SlowClock())
    kind = float if field.__name__.endswith("float") else int
    state = {"value": kind(3)}

    def gui():
        im.set_next_item_width(160.0)
        args = (0, 10) if "slider" in field.__name__ else ()
        _, state["value"] = field("size", state["value"], *args)
        state["rect"] = im.get_item_rect()

    driver = Driver(ImApp(gui), (400, 100))
    driver.frame(2)
    x, y, w, h = state["rect"]
    _double_click(driver, (x + 60.0, y + h / 2))
    driver.type("7")
    driver.press(keys.KEY_RETURN)
    assert state["value"] == 7


def test_a_double_click_selects_the_word(monkeypatch):
    monkeypatch.setattr(im_core, "time", SlowClock())
    state = {"text": "alpha beta"}

    def gui():
        im.set_next_item_width(200.0)
        _, state["text"] = im.input_text("name", state["text"])
        state["rect"] = im.get_item_rect()

    driver = Driver(ImApp(gui), (400, 100))
    driver.frame(2)
    x, y, w, h = state["rect"]
    _double_click(driver, (x + 12.0, y + h / 2))
    driver.type("x")
    assert state["text"] == "x beta"
