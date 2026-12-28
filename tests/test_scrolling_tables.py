"""A table with ``SCROLL_Y`` scrolls inside its height.

The flag was accepted and ignored: such a table ran over everything below it, and the rows beyond the
edge of the window could not be reached.
"""
from __future__ import annotations

import pytest

from emtk import im, style
from emtk.im_core import IO
from emtk.testing import MetricPainter

BOX = (0.0, 0.0, 400.0, 400.0)
HEIGHT = 140.0
SCROLL = im.TableFlags.SCROLL_Y | im.TableFlags.ROW_BG | im.TableFlags.BORDERS


class _Painter(MetricPainter):
    """Also keeps where each text stands and what of it is not clipped away."""

    def __init__(self):
        super().__init__()
        self.clip, self.seen, self.fills_at = [], {}, []

    def push_clip(self, x, y, w, h):
        if self.clip:
            a, b, c, d = self.clip[-1]
            x, y, w, h = max(x, a), max(y, b), min(x + w, a + c) - max(x, a), min(y + h, b + d) - max(y, b)
        self.clip.append((x, y, w, h))
        super().push_clip(x, y, w, h)

    def pop_clip(self):
        self.clip.pop()
        super().pop_clip()

    def text(self, x, y, w, h, align, string, colour, bold=False):
        cx, cy, cw, ch = self.clip[-1] if self.clip else BOX
        if ch > 0 and y + 7 >= cy and y + 7 <= cy + ch:
            self.seen[string] = y
        super().text(x, y, w, h, align, string, colour, bold)

    def fill_rect(self, x, y, w, h, colour):
        self.fills_at.append((y, tuple(colour)))
        super().fill_rect(x, y, w, h, colour)


class _App:
    def __init__(self, rows=30, height=HEIGHT, frozen=1, clipper=False, flags=SCROLL):
        self.rows, self.height, self.frozen, self.clipper, self.flags = rows, height, frozen, clipper, flags
        self.io, self.storage, self.clicked, self.submitted = IO(), {}, [], 0
        for _ in range(3):
            self.frame()

    def row(self, i):
        im.table_next_row()
        im.table_next_column()
        if im.selectable(f"row {i}"):
            self.clicked.append(i)
        im.table_next_column()
        im.text(f"{i * 2}")
        self.submitted += 1

    def frame(self, wheel=0.0):
        self.io.mouse_wheel, self.submitted = wheel, 0
        self.painter = _Painter()
        with im.frame(self.painter, BOX, io=self.io, storage=self.storage):
            im.begin("w", BOX)
            im.text("above")
            if im.begin_table("t", 2, self.flags, (0.0, self.height)):
                im.table_setup_scroll_freeze(0, self.frozen)
                im.table_setup_column("Name")
                im.table_setup_column("Number")
                im.table_headers_row()
                if self.clipper:
                    clip = im.ListClipper()
                    clip.begin(self.rows)
                    while clip.step():
                        for i in range(clip.display_start, clip.display_end):
                            self.row(i)
                else:
                    for i in range(self.rows):
                        self.row(i)
                im.end_table()
            im.text("below")
            im.end()
        return [int(s.split()[1]) for s in self.painter.seen if s.startswith("row ")]

    def scroll(self, notches):
        self.io.mouse_pos = (60.0, 80.0)
        self.frame()
        for _ in range(notches):
            rows = self.frame(-1.0)
        return rows


@pytest.mark.parametrize("clipper", [False, True])
def test_the_rows_scroll_and_the_header_stays(clipper):
    app = _App(clipper=clipper)
    first = app.frame()
    top = app.painter.seen["Name"]
    assert first[0] == 0 and 4 <= len(first) < 10
    assert app.painter.seen["below"] == pytest.approx(app.painter.seen["above"] + HEIGHT, abs=25)
    middle = app.scroll(4)
    assert middle[0] > 3 and app.painter.seen["Name"] == top
    last = app.scroll(40)
    assert last[-1] == 29, "the last row can be reached"
    assert app.painter.seen["below"] > app.painter.seen["row 29"]


def test_without_a_frozen_row_the_header_scrolls_away():
    app = _App(frozen=0)
    app.scroll(10)
    assert "Name" not in app.painter.seen


@pytest.mark.parametrize("flags, height", [(SCROLL & ~im.TableFlags.SCROLL_Y, HEIGHT), (SCROLL, 0.0)])
def test_a_table_that_is_not_to_scroll_is_as_high_as_its_rows(flags, height):
    app = _App(rows=9, flags=flags, height=height)
    assert app.frame() == list(range(9)) and app.painter.seen["below"] > app.painter.seen["row 8"]


def test_a_negative_height_leaves_room_below():
    app = _App(height=-30.0)
    assert BOX[3] - 35 < app.painter.seen["below"] < BOX[3]


def test_a_row_under_the_header_cannot_be_clicked():
    app = _App()
    app.scroll(4)
    y = app.painter.seen["Name"] + 6
    for down in (True, False):
        app.io.mouse_pos = (60.0, y)
        app.io.mouse_down[0], app.io.mouse_clicked[0], app.io.mouse_released[0] = down, down, not down
        app.frame()
    assert not app.clicked


def test_a_million_rows_cost_what_is_seen():
    app = _App(rows=1_000_000, clipper=True)
    app.scroll(3)
    assert app.submitted < 20
    key = next(k for k, v in app.storage.items() if isinstance(v, dict) and "content_height" in v)
    app.storage[key]["scroll_y"] = 1e12
    rows = app.frame()
    assert rows[-1] == 999_999 and app.submitted < 20


@pytest.mark.parametrize("clipper", [False, True])
def test_every_second_row_is_shaded_and_the_shade_moves_with_the_row(clipper):
    app = _App(clipper=clipper)

    def shaded():
        app.frame()
        tops = {y for y, colour in app.painter.fills_at if colour == tuple(style.TABLE_ROW_BG_ALT)}
        return {row for row, y in ((s, y) for s, y in app.painter.seen.items() if s.startswith("row "))
                if any(abs(y - top) < 6 for top in tops)}

    assert {"row 1", "row 3"} <= shaded() and "row 2" not in shaded()
    app.scroll(3)
    assert all(int(row.split()[1]) % 2 for row in shaded()) and shaded()


def test_a_frozen_row_without_a_cell():
    io, storage = IO(), {}
    for _ in range(2):
        with im.frame(MetricPainter(), BOX, io=io, storage=storage):
            im.begin("w", BOX)
            im.begin_table("t", 2, SCROLL, (0.0, HEIGHT))
            im.table_setup_scroll_freeze(0, 1)
            for _row in range(20):
                im.table_next_row()
            im.end_table()
            im.end()


def test_an_error_in_a_cell_leaves_nothing_open():
    app = _App()

    def broken(i):
        _App.row(app, i)
        if i == 3:
            raise RuntimeError("in a cell")

    app.row = broken
    with pytest.raises(RuntimeError):
        app.frame()
    del app.row
    assert app.frame()[0] == 0 and not app.painter.clip
