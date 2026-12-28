"""An error in one window stays there: its neighbours, the next frames and the style are as before it."""
from __future__ import annotations

import logging

import pytest

from emtk import frame_errors, gallery, im, im_core, implot, nodes
from emtk.docking import DockManager, Region, Split
from emtk.im_core import IO, Col
from emtk.painter import clip_depth
from emtk.testing import MetricPainter

OPS = ("fill_rect", "text", "line", "push_clip", "fill_triangle", "text_width")


class Bomb(Exception):
    """What a drawing call raises."""


class Painter(MetricPainter):
    """Raises at the drawing call number ``fuse``; lists the calls while ``calls_seen`` is a list."""

    fuse = None
    calls_seen = None

    def _tick(self, name, args) -> None:
        if self.calls_seen is not None:
            self.calls_seen.append((name, tuple(round(a, 2) if isinstance(a, float) else a for a in args
                                                if isinstance(a, (int, float, str, tuple)))))
        if self.fuse is not None:
            self.fuse -= 1
            if self.fuse < 0:
                self.fuse = None
                raise Bomb(name)


def _counted(name):
    real = getattr(MetricPainter, name)

    def op(self, *args, **kwargs):
        self._tick(name, args)
        return real(self, *args, **kwargs)

    return op


for _name in OPS:
    if hasattr(MetricPainter, _name):
        setattr(Painter, _name, _counted(_name))


def _node_editor():
    editor = nodes.EditorContext()
    editor.canvas.zoom = 0.6

    def draw(box):
        nodes.begin_node_editor(editor, box)
        nodes.push_color_style("NODE_BACKGROUND", (9, 9, 9, 255))
        for i in range(3):
            nodes.begin_node(i)
            nodes.begin_node_title_bar()
            im.text(f"Node {i}")
            nodes.end_node_title_bar()
            nodes.begin_input_attribute(10 * i)
            im.button("press")
            nodes.end_input_attribute()
            nodes.end_node()
        nodes.pop_color_style()
        nodes.end_node_editor()

    return draw


def _pushes(box):
    im.push_font({"family": "sans-serif", "bold": True})
    im.push_font_scale(1.7)
    im.push_style_var("item_spacing", (30.0, 30.0))
    im.push_style_color(Col.TEXT, (1, 2, 3, 255))
    im.push_item_width(7.0)
    im.push_text_wrap_pos(40.0)
    im.begin_child(box, child_id="inner")
    if im.begin_table("t", 3):
        im.table_next_row()
        im.table_next_column()
        implot.push_style_var(implot.STYLE_VAR_MARKER_SIZE if hasattr(implot, "STYLE_VAR_MARKER_SIZE") else 0, 9.0)
        im.text("cell")
        implot.pop_style_var()
        im.end_table()
    im.end_child()
    im.pop_text_wrap_pos()
    im.pop_item_width()
    im.pop_style_color()
    im.pop_style_var()
    im.pop_font_scale()
    im.pop_font()


def _drawings():
    pages = gallery.Pages()
    out = {page.title: page.draw for page in pages.pages}
    return dict(out, **{"Node editor": _node_editor(), "Pushes": _pushes})


def _two_windows(draw, fuse):
    """Three frames of a window that raises beside one that does not: what the good one drew, and the clips left."""
    docks = DockManager(Split("h", 0.5, Region("left"), Region("right")))
    painter, seen = None, {}

    def bad(box):
        painter.fuse = fuse
        try:
            draw(box)
        finally:
            seen["raised"], painter.fuse = fuse is not None and painter.fuse is None, None

    other = gallery.Pages().page("Small plots")

    def good(box):
        painter.calls_seen = []
        other.draw(box)
        _node_editor()(box)
        seen["calls"], painter.calls_seen = painter.calls_seen, None

    docks.add_window("bad", "Bad", bad, dock="left")
    docks.add_window("good", "Good", good, dock="right")
    io, storage = IO(), {}
    for _ in range(2):
        painter = Painter()
        seen.pop("calls", None)
        with im.frame(painter, (0, 0, 1200, 700), io=io, storage=storage):
            docks.draw((0, 0, 1200, 700))
        assert clip_depth(painter) == 0
    return seen


class SteadyClock:
    """Sixty frames a second, however long they take: a legend looks for a better corner after 0.5 s."""

    now = 0.0

    def monotonic(self):
        self.now += 1.0 / 60.0
        return self.now


@pytest.mark.parametrize("title", list(_drawings()))
def test_the_next_window_is_drawn_as_ever_wherever_the_first_one_raises(title, caplog, monkeypatch):
    monkeypatch.setattr(im_core, "time", SteadyClock())
    caplog.set_level(logging.CRITICAL)
    draw = _drawings()[title]
    expected = _two_windows(draw, None)["calls"]
    fuse, tried = 0, 0
    while True:
        seen = _two_windows(draw, fuse)
        if not seen["raised"]:
            break
        assert seen.get("calls") == expected, f"after an error at drawing call {fuse}"
        fuse, tried = fuse + 1 + fuse // 5, tried + 1
    assert tried >= 4


def test_what_a_failed_frame_pushed_is_gone_in_the_next():
    """The style object, the fonts and the node editor's scope outlive the frame."""
    from emtk.im_core import Style

    style, storage, io = Style(), {}, IO()

    def frame(draw):
        painter = Painter()
        with im.frame(painter, (0, 0, 600, 400), io=io, storage=storage, style=style):
            draw((0, 0, 600, 400))
        return painter.calls

    def both(box):
        _pushes(box)
        _node_editor()(box)

    def failing(box):
        im.push_font_scale(1.7)
        im.push_style_var("item_spacing", (30.0, 30.0))
        im.push_style_color(Col.TEXT, (1, 2, 3, 255))
        im.push_item_width(7.0)
        im.push_text_wrap_pos(40.0)
        editor = nodes.EditorContext()
        editor.canvas.zoom = 0.6
        nodes.begin_node_editor(editor, box)
        nodes.begin_node(1)
        raise Bomb("in a node")

    before = frame(both)
    for _ in range(3):
        with pytest.raises(Bomb):
            frame(failing)
    assert frame(both) == before


def test_the_window_says_what_failed_and_the_log_says_it_once(caplog):
    docks = DockManager(Region("all"))
    records = []

    def broken(_box):
        raise ValueError("no decay in this file")

    docks.add_window("w", "Decay", broken, dock="all")
    frame_errors.add_frame_error_handler(records.append)
    try:
        for _ in range(5):
            painter = MetricPainter()
            with im.frame(painter, (0, 0, 600, 400), io=IO(), storage={}):
                docks.draw((0, 0, 600, 400))
    finally:
        frame_errors.remove_frame_error_handler(records.append)
    assert "This window failed to draw." in painter.strings
    assert "ValueError: no decay in this file" in painter.strings
    assert len(records) == 1, "an application is told once, for its crash log"
    assert caplog.text.count("Traceback") == 1
    assert "window 'w' failed to draw" in caplog.text
