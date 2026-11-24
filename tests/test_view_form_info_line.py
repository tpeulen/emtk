"""An info section is one line on a form; its whole text is the tooltip.

A paragraph of explanation in the middle of a form buried the controls around it (PhAcq's run
panel: three lines on a backend's limits under the duration field). The line is the first
sentence, marked with an ellipsis; ``"wrap": true`` keeps the whole text. A container whose
children are all hidden draws no title over nothing.
"""

from __future__ import annotations

from emtk import im
from emtk import im_core as core
from emtk.testing import RecordingPainter
from emtk.view_form import FormState, draw_sections

LONG = ("Up to 100 h per run. An unchecked run uses that maximum; it is not unlimited. "
        "No timer restarts or timestamp splices are performed.")
BOX = (0.0, 0.0, 420.0, 300.0)


class Model:
    info = LONG
    hide = True
    value = 1.0


def _frame(sections, mouse=None, now=1.0, state=None, io=None, storage=None):
    painter = RecordingPainter()
    rect = {}
    io = io or core.IO()
    if mouse is not None:
        io.mouse_pos = mouse

    def gui():
        im.begin("form", BOX)
        draw_sections(sections, Model(), state or FormState())
        (x0, y0), (x1, y1) = im.get_item_rect_min(), im.get_item_rect_max()
        rect["last"] = (x0, y0, x1, y1)
        im.end()

    with core.frame(painter, BOX, io=io, storage=storage if storage is not None else {},
                    now=now) as ctx:
        gui()
    return painter, ctx, rect["last"]


def _strings(painter):
    return " ".join(painter.strings)


def test_a_long_info_is_its_first_sentence_and_the_rest_is_the_tooltip():
    sections = [{"type": "info", "source": "info"}]
    painter, _ctx, (x0, y0, x1, y1) = _frame(sections)
    shown = _strings(painter)
    assert "Up to 100 h per run." in shown and "…" in shown
    assert "timestamp splices" not in shown
    io, storage, state = core.IO(), {}, FormState()
    centre = ((x0 + x1) / 2, (y0 + y1) / 2)
    _frame(sections, centre, 1.0, state, io, storage)
    _p, ctx, _r = _frame(sections, centre, 2.0, state, io, storage)
    assert ctx.tooltip == LONG


def test_wrap_keeps_the_whole_text_on_the_form():
    painter, _ctx, _r = _frame([{"type": "info", "source": "info", "wrap": True}])
    assert "timestamp splices" in _strings(painter)


def test_a_short_info_is_drawn_as_it_is():
    painter, _ctx, _r = _frame([{"type": "info", "text": "Connected."}])
    assert "Connected." in _strings(painter) and "…" not in _strings(painter)


def test_a_panel_whose_children_are_all_hidden_has_no_title():
    hidden = {"attr": "hide", "equals": True}
    sections = [{"type": "panel", "title": "Simulated molecules", "sections": [
        {"type": "value", "label": "Seed", "attr": "value", "hidden_when": hidden}]},
        {"type": "panel", "title": "Run", "sections": [
            {"type": "value", "label": "Duration", "attr": "value"}]}]
    shown = _strings(_frame(sections)[0])
    assert "Simulated molecules" not in shown and "Run" in shown


def test_a_control_can_take_its_tooltip_from_the_model():
    """``tooltip_source`` on any control: the model's text, then the description."""

    class M:
        value = 1.0
        note = "Runs up to 100 h."

    sections = [{"type": "value", "label": "Duration", "attr": "value",
                 "tooltip_source": "note", "description": "The run's length."}]
    io, storage, state = core.IO(), {}, FormState()

    def frame(mouse, now):
        io.mouse_pos = mouse
        painter = RecordingPainter()
        with core.frame(painter, BOX, io=io, storage=storage, now=now) as ctx:
            im.begin("form", BOX)
            draw_sections(sections, M(), state)
            im.end()
        return ctx

    frame((-10.0, -10.0), 1.0)
    x, y, w, h = state.rects["value"]
    frame((x + 3, y + h / 2), 2.0)
    ctx = frame((x + 3, y + h / 2), 3.0)
    assert ctx.tooltip == "Runs up to 100 h.\n\nThe run's length."
