"""A ``splitter`` section moves height between the two stretching tables around it.

The Datasets panel has the datasets above and the fits below, both stretching: dragging the grip
between them gives one more room and the other less, and the share is kept on the model.
"""

from __future__ import annotations

from emtk import im
from emtk.app import ImApp
from emtk.events import LEFT_BUTTON
from emtk.testing import Driver
from emtk.view_form import FormState, draw_form

SPEC = {"sections": [
    {"type": "table", "source": "top_rows", "row_key": "id", "stretch": 1, "height": 400,
     "min_height": 40, "columns": [{"key": "id", "label": "Top"}]},
    {"type": "splitter", "between": ["top_rows", "bottom_rows"], "attr": "split"},
    {"type": "table", "source": "bottom_rows", "row_key": "id", "stretch": 1, "height": 400,
     "min_height": 40, "columns": [{"key": "id", "label": "Bottom"}]},
    {"type": "info", "text": "below the tables"},
]}


class Form(ImApp):
    def __init__(self):
        self.top_rows = [{"id": f"t{i}"} for i in range(5)]
        self.bottom_rows = [{"id": f"b{i}"} for i in range(5)]
        self.split = None
        self.state = FormState()
        super().__init__(self.gui)
        self.io.wall_clock = False

    def gui(self):
        im.begin("Form", (0, 0, 320, 500))
        draw_form(SPEC, self, self.state)
        im.end()


def _heights(app):
    return app.state.rects["top_rows"][3], app.state.rects["bottom_rows"][3]


def _drag(ui, start, dy):
    x, y = start
    ui.hover((x, y))
    ui.surface.on_pointer_press(x, y, LEFT_BUTTON, 0)
    ui.frame()
    for k in range(1, 9):
        ui.surface.on_pointer_move(x, y + dy * k / 8, LEFT_BUTTON, 0)
        ui.frame()
    ui.surface.on_pointer_release(x, y + dy, LEFT_BUTTON, 0)
    ui.frame(3)


def test_dragging_the_grip_moves_height_between_the_tables_and_keeps_the_share():
    app = Form()
    ui = Driver(app, (320, 500))
    ui.frame(4)
    top, bottom = _heights(app)
    assert abs(top - bottom) < 2.0  # equal weights: equal halves
    tx, ty, tw, th = app.state.rects["top_rows"]
    grip = (tx + tw / 2, ty + th + 3.5)
    _drag(ui, grip, 80.0)
    top2, bottom2 = _heights(app)
    assert top2 > top + 50 and bottom2 < bottom - 50
    assert abs((top2 + bottom2) - (top + bottom)) < 3.0  # the room is shared, not grown
    assert 0.5 < app.split < 1.0
    # restored: a new form state with the model's share lays the tables out the same way
    app.state = FormState()
    ui.frame(4)
    assert abs(_heights(app)[0] - top2) < 3.0
