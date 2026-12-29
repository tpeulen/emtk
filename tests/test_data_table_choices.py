"""An editable column with ``choices`` is a selector: a click opens the list, a pick writes it.

A file table wants a "Sample" cell per row (measurement, buffer, IRF, reference dye): a typed
cell lets the user type anything, and a context menu hides the choice behind a right click.
"""

from __future__ import annotations

from emtk import im
from emtk.app import ImApp
from emtk.testing import Driver
from emtk.widgets.data_table import TableBinding, TableColumn, draw_table

CHOICES = [
    {"value": "measurement", "label": "Measurement"},
    {"value": "buffer", "label": "Buffer"},
    {"value": "irf", "label": "IRF"},
]


class TableApp(ImApp):
    def __init__(self):
        self.rows = [
            {"id": "a.ptu", "kind": "measurement"},
            {"id": "b.ptu", "kind": "buffer"},
            {"id": "group", "kind": "mixed"},
        ]
        self.edits = []
        self.binding = TableBinding({
            "type": "custom", "key": "data_table",
            "options": {
                "source": "rows", "row_key": "id", "height": 200, "edited_call": "edited",
                "columns": [
                    {"key": "id", "title": "File"},
                    {"key": "kind", "title": "Sample", "editable": True, "choices": CHOICES,
                     "width": 140},
                ],
            },
        }, self)
        super().__init__(self.gui)
        self.io.wall_clock = False

    def edited(self, record, key, value):
        self.edits.append((record["id"], key, value))

    def gui(self):
        im.begin("Files", (0, 0, 420, 260))
        draw_table(self.binding, "files")
        im.end()


def test_a_spec_reads_values_and_labels():
    column = TableColumn.from_spec({"key": "k", "choices": ["x", {"value": 2, "label": "Two"}]})
    assert column.choices == (("x", "x"), (2, "Two"))
    assert column.text(2) == "Two"
    assert column.text("other") == "other"  # not a choice: shown as it is


def test_the_cell_shows_the_label_and_a_click_opens_the_list():
    app = TableApp()
    ui = Driver(app, (420, 260))
    ui.frame(2)
    assert ui.rect("Buffer") is not None  # the label, not the stored "buffer"
    ui.click("Buffer")
    ui.frame(2)
    control = app.binding.control
    assert control.choice_panel is not None
    ui.click("IRF")
    ui.frame(2)
    assert app.edits == [("b.ptu", "kind", "irf")]
    assert app.rows[1]["kind"] == "irf"
    assert control.choice_panel is None


def test_a_value_outside_the_choices_is_shown_and_can_be_replaced():
    app = TableApp()
    ui = Driver(app, (420, 260))
    ui.frame(2)
    ui.click("mixed")
    ui.frame(2)
    ui.click("Measurement")
    ui.frame(2)
    assert ("group", "kind", "measurement") in app.edits


def test_enter_opens_the_list_not_a_typing_field():
    app = TableApp()
    ui = Driver(app, (420, 260))
    ui.frame(2)
    control = app.binding.control
    control.selected_key = "a.ptu"
    control.selected_column = "kind"
    control.begin_edit(0, "kind")
    assert control.editing is None
    assert control.choice_at is not None


def test_filtered_choice_popup_preserves_selected_value():
    from dataclasses import replace
    from emtk import keys

    app = TableApp()
    app.binding.control.columns = [replace(c, filter_choices=True) if c.key == "kind" else c
                                   for c in app.binding.control.columns]
    ui = Driver(app, (420, 260))
    ui.frame(2)
    ui.click("Buffer")
    ui.frame(2)
    panel = app.binding.control.choice_panel
    assert panel.filterable
    ui.type("IRF")
    ui.frame(2)
    ui.press(keys.KEY_RETURN)
    ui.frame(2)
    assert app.edits == [("b.ptu", "kind", "irf")]


class ColourApp(ImApp):
    """A colour column: choices with a ``background`` fill per value (a palette)."""

    def __init__(self):
        self.rows = [{"id": "G", "colour": "blue"}]
        self.binding = TableBinding({
            "type": "custom", "key": "data_table",
            "options": {
                "source": "rows", "row_key": "id", "height": 120, "edited_call": "edited",
                "columns": [
                    {"key": "id", "title": "Curve"},
                    {"key": "colour", "title": "Colour", "editable": True, "width": 140,
                     "choices": ["blue", "amber"],
                     "background": {"blue": "#2050e0", "amber": "#f2b134"}},
                ],
            },
        }, self)
        super().__init__(self.gui)
        self.io.wall_clock = False

    def edited(self, record, key, value):
        record[key] = value

    def gui(self):
        im.begin("Colours", (0, 0, 420, 160))
        draw_table(self.binding, "colours")
        im.end()


def test_a_colour_choice_cell_shows_its_colour_at_full_strength():
    """The selector's frame is not filled over a cell's ``background``: the cell is its colour
    (not a dimmed one under ink chosen for the undimmed colour)."""
    from emtk import testing

    app = ColourApp()
    ui = Driver(app, (420, 160))
    ui.draw(2)
    x, y, w, h = ui.rect("blue")
    painter = testing.PixelPainter(420, 160)
    app.draw(painter, 0, 0, 420, 160)
    # a point in the cell beside the text, left of the arrow
    px = int(x + w * 0.6), int(y + h / 2)
    i = (px[1] * painter.width + px[0]) * 4
    assert tuple(painter.px[i:i + 3]) == (0x20, 0x50, 0xE0)


def test_a_choice_of_numbers_stands_clear_of_its_arrow():
    """Numbers stand at the right of a column: the label of a choice of numbers lay under the arrow."""

    class Edges(ImApp):
        rows = [{"edge": 0, "level": 1.5}]

        def __init__(self):
            edge = [{"value": 0, "label": "Falling"}, {"value": 1, "label": "Rising"}]
            self.binding = TableBinding({"type": "custom", "key": "data_table", "options": {
                "source": "rows", "height": 100, "columns": [
                    {"key": "edge", "title": "Edge", "editable": True, "choices": edge, "width": 150},
                    {"key": "level", "title": "Level", "width": 150}]}}, self)
            super().__init__(self.gui)
            self.io.wall_clock = False

        def gui(self):
            im.begin("Edges", (0, 0, 420, 160))
            draw_table(self.binding, "edges")
            im.end()

    ui = Driver(Edges(), (420, 160))
    ui.frame(2)
    assert ui.rect("Falling")[0] < 40 and ui.rect("1.5")[0] > 200
