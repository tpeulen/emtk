"""`im.scroll_to_rect` brings an item into sight that its scrolling region hides."""

from __future__ import annotations

from emtk import im
from emtk.app import ImApp
from emtk.testing import RecordingPainter


class _App:
    """Draws *body* in a window, one frame per call, and gives what it returned."""

    def __init__(self):
        self.body = self.answer = None
        self.app = ImApp(self._gui)

    def _gui(self):
        im.begin("W", (0, 0, 300, 300))
        self.answer = self.body()
        im.end()

    def __call__(self, body):
        self.body = body
        self.app.draw(RecordingPainter(), 0, 0, 300, 300)
        return self.answer


def _rows(count, rects):
    for index in range(count):
        im.button(f"row {index}", (100.0, 20.0))
        rects[index] = im.get_item_rect()


def test_an_item_below_the_visible_part_is_in_sight_in_the_next_frame():
    frame, rects = _App(), {}

    def body(wanted=None):
        rects["top"] = im.get_cursor_screen_pos()[1]
        im.begin_child("list", (200.0, 100.0))
        _rows(30, rects)
        im.end_child()
        return wanted is not None and im.scroll_to_rect(rects[wanted])

    assert frame(lambda: body(20)) is True
    assert frame(lambda: body(20)) is False
    top = rects["top"]
    x, y, w, h = rects[20]
    assert abs(y + h / 2.0 - top - 50.0) < 1.0
    assert frame(lambda: body(0)) is True        # and back up
    assert frame(lambda: body(0)) is False
    assert rects[0][1] >= top
    assert frame(lambda: body(29)) is True       # the last one: as far as it scrolls
    assert frame(lambda: body(29)) is False
    assert rects[29][1] + rects[29][3] <= top + 100.5


def test_an_item_in_a_region_inside_a_region():
    frame, rects = _App(), {}

    def body(wanted=None):
        im.begin_child("outer", (200.0, 100.0))
        im.dummy(10.0, 300.0)
        im.begin_child("inner", (150.0, 80.0))
        _rows(30, rects)
        im.end_child()
        im.end_child()
        return wanted is not None and im.scroll_to_rect(rects[wanted])

    frame(body)
    calls = 0
    while frame(lambda: body(20)):
        calls += 1
        assert calls < 5
    assert calls == 2 and frame(lambda: body(20)) is False


def test_what_is_in_sight_or_unknown_scrolls_nothing():
    frame, rects = _App(), {}

    def body():
        im.begin_child("list", (200.0, 100.0))
        _rows(30, rects)
        im.end_child()
        return im.scroll_to_rect(rects[0]), im.scroll_to_rect((5.0, 900.0, 10.0, 10.0))

    frame(body)
    assert frame(body) == (False, False)
