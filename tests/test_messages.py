"""What a program says besides its data: why a table is empty, and what went wrong."""
from __future__ import annotations

import pytest

from emtk import im
from emtk.frame_errors import FrameError, draw_error_panel
from emtk.im_core import IO
from emtk.testing import MetricPainter
from emtk.view_form import FormState, draw_form

BOX = (0.0, 0.0, 400.0, 300.0)
TEXT = "No decay is loaded yet. Load a photon file, or drop one here."


class _Model:
    def __init__(self, rows):
        self.rows = rows


def _table(rows, **extra) -> str:
    spec = {"sections": [{"type": "data_table", "key": "t", "source": "rows", "height": 140, "filter": True,
                          "columns": [{"key": "file", "title": "File"}], **extra}]}
    model, state, io, storage = _Model(rows), FormState(), IO(), {}
    for _ in range(2):
        painter = MetricPainter()
        with im.frame(painter, BOX, io=io, storage=storage):
            im.begin("w", BOX)
            draw_form(spec, model, state)
            im.end()
    return " ".join(painter.strings)


def test_an_empty_table_says_what_to_do():
    assert TEXT in _table([], placeholder=TEXT)
    assert TEXT not in _table([{"file": "a.ptu"}], placeholder=TEXT)
    assert "No decay" not in _table([])


class _Placed(MetricPainter):
    """Also keeps where each text ends."""

    def __init__(self):
        super().__init__()
        self.right = []

    def text(self, x, y, w, h, align, string, colour, bold=False):
        self.right.append((string, x + self.text_width(string)))
        super().text(x, y, w, h, align, string, colour, bold)


@pytest.mark.parametrize("width", [180.0, 400.0])
def test_a_long_error_is_read_in_full_inside_its_window(width):
    message = "the instrument response has 4096 channels and the decay 3125, load one with the same width"
    painter = _Placed()
    draw_error_panel(painter, 10.0, 10.0, width, 400.0, FrameError(ValueError(message), 1), whole_frame=False)
    assert f"ValueError: {message}" in " ".join(painter.strings)
    assert all(right <= 10.0 + width for string, right in painter.right), painter.right
    assert sum("ValueError" in string for string in painter.strings) == 1, "once is enough"
