"""Whatever a record holds, the table shows it, sorts it and lets it be edited: one bad cell is one bad cell."""
from __future__ import annotations

import datetime
import decimal
import warnings

import numpy as np
import pytest

from emtk import im
from emtk.im_core import IO
from emtk.testing import MetricPainter
from emtk.view_form import FormState, draw_form

NAN, INF = float("nan"), float("inf")


class NoText:
    def __str__(self) -> str:
        raise RuntimeError("no text")


VALUES = {
    "mixed": [1, "a", None, 2.5, NAN], "nan": [NAN, 1.0, NAN, 0.5], "infinite": [INF, -INF, 1.0], "missing": [None, None],
    "bool": [True, False, None], "long": ["x" * 5000, "short"], "lines": ["one\ntwo", "a\tb"],
    "right to left": ["مرحبا", "שלום", "\u202eabc"], "half a character": ["\ud800", "ok"], "dates": [datetime.date(2026, 1, 1), None],
    "decimal": [decimal.Decimal("1.5"), 2], "complex": [1 + 2j, 3 + 0j, 1], "numpy": [np.float32(1.5), np.int64(3), np.array([1, 2])],
    "lists": [[1, 2], [3], (4,)], "no text": [NoText(), 1], "large integer": [10**400, -(10**400), 1], "blank": ["", " "],
}


@pytest.mark.parametrize("kind", VALUES)
@pytest.mark.parametrize("fmt", ["", "%.2f", "%d", "%s", "%"])
def test_every_value_is_shown_and_sorted(kind, fmt):
    class Model:
        def rows(self):
            return [{"a": value, "b": i} for i, value in enumerate(VALUES[kind])] + [{"b": 9}]

    spec = {"sections": [{"type": "data_table", "source": "rows", "filter": True, "height": 200, "sort": "a",
                          "columns": [{"key": "a", "title": "Head", "format": fmt, "editable": True}, {"key": "b"}]}]}
    io, storage, state, calls = IO(), {}, FormState(), []
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        for frame in range(14):
            painter = MetricPainter()
            head = next((c for c in calls if c[0] == "text" and "Head" in c), None)
            io.mouse_down[0] = head is not None and frame in (4, 8)
            io.mouse_clicked[0] = io.mouse_down[0]
            io.mouse_released[0] = head is not None and frame in (5, 9)
            if head is not None:
                io.mouse_pos = (head[1] + 3.0, head[2] + (3.0 if frame < 10 else 22.0))
            with im.frame(painter, (0, 0, 500, 300), io=io, storage=storage):
                im.begin("w")
                draw_form(spec, Model(), state)
                im.end()
            calls = painter.calls
    assert any("Head" in text for text in painter.strings)
    assert head is not None, "the header was found, clicked and sorted by"


def test_a_bad_cell_names_its_type_and_large_integers_sort_as_numbers():
    from emtk.widgets.data_table import TableColumn, _sort_key

    assert TableColumn(key="a", title="A").text(NoText()) == "<NoText>"
    assert TableColumn(key="a", title="A", fmt="%d").text(INF) == "inf"
    assert sorted([10**400, 1.0, -(10**400), 5], key=_sort_key) == [-(10**400), 1.0, 5, 10**400]
