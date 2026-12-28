"""A table as tall as its rows (``fit_rows``) has room for the note of the selected row.

The note was drawn below the last row and the height did not count it, so it lay over the button
that follows the table.
"""

from __future__ import annotations

import pytest
from emtk import im
from emtk.testing import RecordingPainter
from emtk.view_form import FormState, draw_form

W, H = 420, 400


class _Uploads:
    def __init__(self, *states):
        self.rows = [{"name": f"set {i}", "state": state} for i, state in enumerate(states)]
        self.selected = []

    def sheet(self):
        return self.rows

    def upload(self):
        pass


def _spec(**options):
    return {"sections": [
        {"type": "custom", "key": "data_table",
         "options": {"source": "sheet", "fit_rows": True, "tooltip_key": "state",
                     "columns": [{"key": "name", "title": "Name"}], **options}},
        {"type": "button_row", "buttons": [{"label": "Upload", "action": "upload"}]}]}


class _Placed(RecordingPainter):
    """Remembers where each text was drawn."""

    def __init__(self):
        super().__init__()
        self.at = {}

    def text(self, x, y, w, h, flags, text, colour, *args, **kwargs):
        self.at[text] = (y, y + h)
        return super().text(x, y, w, h, flags, text, colour, *args, **kwargs)


def _draw(spec, model, state):
    painter = None
    for _ in range(3):
        painter = _Placed()
        with im.frame(painter, (0, 0, W, H)):
            im.begin("form", (0, 0, W, H))
            draw_form(spec, model, state)
            im.end()
    return painter


def _table(state):
    return next(binding.control for binding in state.tables.values())


@pytest.mark.parametrize("status", [False, True])
def test_the_note_of_the_selected_row_ends_above_the_button_that_follows(status):
    spec, model, state = _spec(status=status), _Uploads("no package built", "uploaded"), FormState()
    before = _draw(spec, model, state)
    button, rows = state.rects["upload"], _table(state)._body_box
    assert "no package built" not in before.at

    assert _table(state).select_key(_table(state).key_of(0))
    after = _draw(spec, model, state)
    top, bottom = after.at["no package built"]
    assert top >= rows[1] + rows[3], "the note lies over the rows"
    assert bottom <= button[1], "the note lies over the button"
    assert state.rects["upload"] == button, "the form jumped when a row was selected"
    assert _table(state)._body_box == rows, "the frame of the rows moved when one was selected"


def test_a_table_without_notes_leaves_no_gap():
    noted, plain = FormState(), FormState()
    _draw(_spec(), _Uploads("", "", ""), noted)
    _draw(_spec(tooltip_key=""), _Uploads("", "", ""), plain)
    assert noted.rects["upload"] == plain.rects["upload"]
