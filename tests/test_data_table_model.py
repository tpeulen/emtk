"""A table over a :class:`TableModel` (rows served on demand) and a filter that scales.

The model half: a source returning a ``TableModel`` is shown through it, the table never copies
its rows, and cells are asked for as they are drawn. The filter half: each row's search text is
built once per change of the rows, and typing on narrows the last matches instead of formatting
every cell of every row on each keystroke.
"""

from __future__ import annotations

import time

from emtk.widgets.data_table import DataTable, TableBinding, TableColumn, TableModel


class Counting(TableModel):
    """``n`` rows ``("row i", i * 10)``; counts the cells asked for."""

    def __init__(self, n: int, vectorised: bool = False) -> None:
        self.n = n
        self.asked = 0
        self.vectorised = vectorised

    def keys(self):
        return ["name", "value"]

    def row_count(self) -> int:
        return self.n

    def value(self, index, key):
        self.asked += 1
        return f"row {index}" if key == "name" else index * 10

    def column_text(self, key):
        if not self.vectorised:
            return None
        return [f"row {i}" for i in range(self.n)] if key == "name" else \
            [str(i * 10) for i in range(self.n)]


def _table(model):
    table = DataTable([TableColumn("name"), TableColumn("value")], filter_box=True)
    table.set_model(model)
    return table


def test_a_model_serves_the_rows_without_being_copied():
    model = Counting(1_000_000)
    table = _table(model)
    assert table.row_count() == 1_000_000
    assert table.value(123_456, "name") == "row 123456"
    assert len(table.order()) == 1_000_000
    assert model.asked == 1, "no cell is read until one is shown or filtered"


def test_a_binding_shows_a_model_source_with_its_keys_as_columns():
    model = Counting(5)

    class Owner:
        rows = model

    binding = TableBinding({"type": "table", "source": "rows"}, Owner())
    assert binding.control.model is model
    assert [c.key for c in binding.control.columns] == ["name", "value"]
    assert binding.control.row_count() == 5


def test_the_filter_matches_any_cell_and_never_across_two_cells():
    table = _table(Counting(30))
    table.filter.set_text("row 2")
    assert table.order() == [2, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29]
    table.filter.set_text("290")  # the value of row 29
    assert table.order() == [29]
    table.filter.set_text("9 2")  # "row 29" then "290" would only match across the cells
    assert table.order() == []


def test_typing_on_narrows_and_a_change_of_rows_refreshes_the_text():
    model = Counting(200_000)
    table = _table(model)
    table.filter.set_text("row 1")
    table.order()
    built = model.asked
    assert built == 400_000, "every cell formatted once for the search text"
    table.filter.set_text("row 19")
    table.order()
    table.filter.set_text("row 1")
    table.order()
    assert model.asked == built, "keystrokes reuse the search text"
    model.n = 10
    model.revision += 1
    table.filter.set_text("row 9")
    assert table.order() == [9]


def test_a_keystroke_on_half_a_million_rows_is_fast():
    model = Counting(500_000, vectorised=True)
    table = _table(model)
    table.filter.set_text("row")
    table.order()  # builds the search text once
    times = []
    for needle in ("row 4", "row 49", "row 499", "row 4999"):
        start = time.process_time()
        table.filter.set_text(needle)
        order = table.order()
        times.append(time.process_time() - start)
    assert order == [4999, *range(49_990, 50_000), *range(499_900, 500_000)]
    table.filter.set_text("ro")  # a shorter needle: a full pass over the cached text
    start = time.process_time()
    table.order()
    times.append(time.process_time() - start)
    assert max(times) < 0.25, times


def test_records_and_arrays_still_filter():
    table = DataTable([TableColumn("a"), TableColumn("b", fmt="%.1f")], filter_box=True)
    table.set_records([{"a": "x", "b": 1.0}, {"a": "y", "b": 2.25}])
    table.filter.set_text("2.2")
    assert table.order() == [1], "numbers match as they are shown (%.1f)"
    table.set_arrays({"a": ["p", "q"], "b": [3.0, 4.0]})
    table.filter.set_text("q")
    assert table.order() == [1]


class _Files(TableModel):
    """Names with an icon beside them, and an order of the model's own."""

    names = ("run10", "run2", "run1")

    def keys(self):
        return ("name",)

    def row_count(self):
        return len(self.names)

    def value(self, index, key):
        return "📄" if key == "icon" else self.names[index]

    def sorted_rows(self, indices, key, descending):
        return sorted(indices, key=lambda i: int(self.names[i][3:]), reverse=descending)


def test_a_model_may_order_its_rows_itself():
    table = DataTable([TableColumn("name")])
    table.set_model(_Files())
    assert table.order() == [0, 1, 2]
    table.sort_by("name")
    assert table.order() == [2, 1, 0]
    table.sort_by("name")
    assert table.order() == [0, 1, 2]


def test_an_icon_stands_before_the_text_and_is_no_part_of_it():
    from emtk.testing import RecordingPainter

    table = DataTable([TableColumn.from_spec({"key": "name", "icon_key": "icon"})])
    table.set_model(_Files())
    painter = RecordingPainter()
    table.draw(painter, 0.0, 0.0, 200.0, 120.0)
    at = {text: x for x, _y, _w, _h, _align, text, *_rest in painter.texts}
    assert at["run10"] >= at["📄"] + painter.line_height(), "the text starts after the icon"
    table.filter.field.text = "📄"
    assert table.order() == [], "the filter looks at the text"
