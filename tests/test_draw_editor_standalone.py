"""The public draw_editor works standalone: with no box given it lays out, draws and edits.

Regression: the no-box path deferred-imported ``im_widgets`` from ``emtk.widgets`` (one level
too deep), so every caller without its own layout box -- e.g. chisurf's Settings-dock JSON
source editor -- failed to draw at all while the boxed path (view_form) stayed green.
"""

from __future__ import annotations

from emtk import im
from emtk.app import ImApp
from emtk.testing import Driver
from emtk.widgets.text_editor import draw_editor

SOURCE = '{"mode": "T3", "sync": {"divider": 8}}'


class StandaloneApp(ImApp):
    """A window that draws one code editor the way a caller without a layout box does."""

    def __init__(self):
        self.text = SOURCE
        self.picked: tuple | None = None
        super().__init__(self.gui)
        self.io.wall_clock = False

    def gui(self):
        im.begin("Source", (0, 0, 640, 360))
        editor, text = draw_editor("##StandaloneSource", self.text, height=200.0, language="json")
        im.end()
        self.picked = (editor, text)


def test_a_standalone_editor_draws_and_takes_its_own_focus_and_edits():
    """Without a box the editor still renders its content and edits like the boxed one."""
    app = StandaloneApp()
    ui = Driver(app, (640, 360))
    ui.frame(2)
    editor, text = app.picked
    assert editor is not None
    assert text == SOURCE
    # the content is actually on screen (the deferred import ran, the editor painted)
    assert "divider" in " ".join(ui.painter.strings)

    # clicking into the editor's region takes the focus and the typing lands
    ui.click((120.0, 120.0))
    ui.type("9")
    ui.frame(2)
    _, text = app.picked
    assert "9" in text
