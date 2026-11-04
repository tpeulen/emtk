"""``highlight_attr`` draws one row as a drop target while the model names it.

A row dragged out of one table onto another needs the row it will land on shown before the
button comes up: the source table owns the drag, so the target table is told by its model.
"""

from __future__ import annotations

from emtk import im
from emtk import style as _style
from emtk.app import ImApp
from emtk.testing import Driver, PixelPainter
from emtk.widgets.data_table import TableBinding, draw_table


class TableApp(ImApp):
    def __init__(self):
        self.rows = [{"id": "measurement"}, {"id": "buffer"}, {"id": "irf"}]
        self.target = None
        self.binding = TableBinding({
            "type": "table", "source": "rows", "row_key": "id", "height": 160,
            "highlight_attr": "target", "columns": [{"key": "id", "label": "Role"}],
        }, self)
        super().__init__(self.gui)
        self.io.wall_clock = False

    def gui(self):
        im.begin("Roles", (0, 0, 300, 200))
        draw_table(self.binding, "roles")
        im.end()


def test_the_named_row_is_the_drop_target_and_only_while_named():
    app = TableApp()
    ui = Driver(app, (300, 200))
    ui.frame(2)
    assert app.binding.control.highlight_key is None
    app.target = "buffer"
    ui.frame(1)
    assert app.binding.control.highlight_key == "buffer"
    app.target = None
    ui.frame(1)
    assert app.binding.control.highlight_key is None


def test_the_target_row_is_filled_in_the_selection_colour():
    app = TableApp()
    app.target = "irf"
    ui = Driver(app, (300, 200))
    ui.frame(2)
    x, y, w, h = ui.rect("irf")
    painter = PixelPainter(300, 200)
    app.draw(painter, 0.0, 0.0, 300.0, 200.0)
    at = (int(y + h / 2) * 300 + int(x + w + 40)) * 4
    lit = tuple(painter.px[at:at + 3])
    app.target = None
    painter = PixelPainter(300, 200)
    app.draw(painter, 0.0, 0.0, 300.0, 200.0)
    plain = tuple(painter.px[at:at + 3])
    assert lit != plain
    # the selection fill (blended): the colour leans the way ROW_SEL does
    sel = _style.ROW_SEL
    assert (lit[2] - lit[0]) * (sel[2] - sel[0]) > 0 and abs(lit[2] - lit[0]) > abs(plain[2] - plain[0])
