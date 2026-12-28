"""A dialog or menu that raises is closed and reported; what lies beside it is drawn as ever."""
from __future__ import annotations

import pytest

from emtk import frame_errors, im
from emtk.im_core import IO
from emtk.testing import MetricPainter

BOX = (0.0, 0.0, 400.0, 300.0)


@pytest.fixture
def reported():
    records = []
    frame_errors.add_frame_error_handler(records.append)
    yield records
    frame_errors.remove_frame_error_handler(records.append)


def _broken(ctx, number):
    im.push_id("dialog")
    im.push_style_color(im.Col.TEXT, (255, 0, 0, 255))
    im.begin("dialog", (20.0, 20.0, 60.0, 40.0))
    im.push_clip_rect((25.0, 25.0), (30.0, 30.0), True)
    im.begin_group()
    raise ValueError(f"no such file {number}")


def _good(seen):
    def draw(ctx):
        seen.append((ctx.clip_rect, ctx.get_id("x"), ctx.current_window))
        im.text("still here")
        return True

    return draw


def _frame(storage, io, overlays):
    painter = MetricPainter()
    with im.frame(painter, BOX, io=io, storage=storage):
        im.text("under")
        for key, draw in overlays:
            im.get_current_context().add_overlay(key, draw)
    return painter


def test_a_broken_overlay_is_reported_and_leaves_no_trace_in_the_next_one(reported, caplog):
    alone, after = [], []
    _frame({}, IO(), [("good", _good(alone))])
    storage, io = {}, IO()
    with caplog.at_level("ERROR"):
        painter = _frame(storage, io, [("bad", lambda ctx: _broken(ctx, 1)), ("good", _good(after))])
    assert "still here" in painter.strings
    assert after == alone, "the clip, the ids or the window of the broken overlay are still open"
    assert [str(record.error) for record in reported] == ["no such file 1"]
    assert "'bad' failed to draw and was closed" in caplog.text
    assert storage["__overlays_open__"] == ["good"], "a dialog that failed must not hold the input"


def test_an_overlay_that_fails_in_every_frame_is_reported_once(reported):
    storage, io = {}, IO()
    for _ in range(5):
        painter = _frame(storage, io, [("bad", lambda ctx: _broken(ctx, 2))])
        assert "under" in painter.strings
    assert len(reported) == 1
