"""How close the themes set things, and that it can still be read and hit.

The measures are one table (:data:`emtk.theme.METRICS`); here is what they promise on the screen:
rows as close as Blender's or closer, every pixel of a column of fields a target, text whole.
"""

from __future__ import annotations

import pytest

from emtk import im, implot, implot3d, style, theme
from emtk.app import ImApp
from emtk.docking import DockManager, Region, Split
from emtk.events import LEFT_BUTTON
from emtk.testing import Driver
from emtk.widgets import menus

ROUND = ("dark", "light")
#: The measures of density. Every theme of the round look has the same ones.
DENSITY = ("frame_padding", "item_spacing", "item_inner_spacing", "touch_extra_padding", "indent",
           "group_spacing", "rule_padding", "window_padding", "dock_padding", "dock_gap",
           "scrollbar_size", "menu_padding", "tooltip_padding", "cell_padding", "plot_padding",
           "plot_label_padding", "legend_padding", "legend_inner_padding")


@pytest.fixture(params=ROUND + ("classic_dark", "classic_light"))
def every(request):
    theme.apply_theme(request.param)
    return request.param


@pytest.fixture(params=ROUND)
def round_look(request):
    theme.apply_theme(request.param)
    return request.param


@pytest.fixture
def dark():
    theme.apply_theme("dark")


def test_all_round_themes_and_their_tints_are_equally_dense():
    wanted = {name: theme.METRICS[name] for name in DENSITY}
    for name in ROUND:
        theme.apply_theme(name)
        assert {k: style.METRICS[k] for k in DENSITY} == wanted, name
    for name in theme.available_stylesheets():
        theme.apply_stylesheet(name)
        assert {k: style.METRICS[k] for k in DENSITY} == wanted, name


# --------------------------------------------------------------------------- #
# Rows
# --------------------------------------------------------------------------- #
class Rows(ImApp):
    """Eight controls of different kinds, one below the other."""

    def __init__(self):
        self.boxes: list = []
        self.hovered: list = []
        super().__init__(self.gui)
        self.io.wall_clock = False

    def _done(self):
        self.boxes.append(im.get_item_rect())
        if im.is_item_hovered():
            self.hovered.append(len(self.boxes) - 1)

    def gui(self):
        self.boxes, self.hovered = [], []
        im.begin("rows")
        im.input_text("name", "Rhodamine")
        self._done()
        im.drag_float("tau", 4.0)
        self._done()
        im.button("Run")
        self._done()
        im.checkbox("free", True)
        self._done()
        im.begin_combo("model", "one")
        self._done()
        im.radio_button("donor", True)
        self._done()
        im.slider_float("x", 0.5, 0.0, 1.0)
        self._done()
        im.collapsing_header("More")
        self._done()
        im.end()


def test_a_row_of_a_form_takes_eighteen_pixels(every):
    app = Rows()
    Driver(app, (300, 240)).frame(3)
    tops = [box[1] for box in app.boxes]
    assert [b - a for a, b in zip(tops, tops[1:])] == [18.0] * 7


def test_no_line_between_two_rows_is_dead(round_look):
    """A target is 18 pixels high with nothing between it and the next."""
    app = Rows()
    driver = Driver(app, (300, 240))
    driver.frame(3)
    boxes = list(app.boxes)
    hits: dict = {}
    for step in range(int(boxes[0][1]) * 2, int(boxes[-1][1] + boxes[-1][3]) * 2):
        driver.hover((boxes[0][0] + 6.0, step / 2.0 + 0.25))
        assert len(app.hovered) <= 1, (step / 2.0, app.hovered)
        for index in app.hovered:
            hits[index] = hits.get(index, 0.0) + 0.5
        if step / 2.0 >= boxes[0][1]:
            assert app.hovered, f"y = {step / 2.0} hits nothing"
    assert set(hits) == set(range(8))
    assert all(height >= 17.0 for height in hits.values()), hits
    assert all(hits[i] >= 18.0 for i in range(1, 7)), hits


def test_a_field_is_higher_than_the_line_of_text_in_it(every):
    app = Rows()
    driver = Driver(app, (300, 240))
    painter = driver.frame(3)
    line = painter.line_height()
    for box in app.boxes:
        assert box[3] >= line + 2.0
    for _x, y, _w, h, _align, string, *_rest in painter.texts:
        if string in ("Rhodamine", "Run", "one"):
            box = next(b for b in app.boxes if b[1] <= y + h / 2.0 < b[1] + b[3])
            assert box[1] <= y + (h - line) / 2.0 and y + (h + line) / 2.0 <= box[1] + box[3] + 0.1


@pytest.mark.parametrize("draw", [lambda: im.checkbox("Logarithmic", True),
                                  lambda: im.radio_button("Logarithmic", True)])
def test_the_label_of_a_check_box_stands_beside_its_box(round_look, draw):
    def gui():
        im.begin("w")
        draw()
        im.end()

    painter = Driver(gui, size=(200, 60)).frame(2)
    label = next(t for t in painter.texts if t[5] == "Logarithmic")
    height = painter.line_height() + 2.0 * style.METRICS["frame_padding"][1]
    side = height * style.METRICS["check_size"]
    left = style.METRICS["window_padding"][0]
    gap = label[0] - left - side
    assert 3.0 <= gap <= 6.0


def test_a_rule_stands_in_the_middle_of_its_gap(round_look):
    boxes = []

    def gui():
        boxes.clear()
        im.begin("w")
        im.button("above")
        boxes.append(im.get_item_rect())
        im.separator()
        im.button("below")
        boxes.append(im.get_item_rect())
        im.end()

    painter = Driver(gui, size=(200, 80)).frame(2)
    above, below = boxes[0][1] + boxes[0][3], boxes[1][1]
    corners = [point for triangle in painter.triangles for point in triangle[:3]
               if above < point[1] < below]
    assert max(x for x, _y in corners) - min(x for x, _y in corners) > 150.0
    before, after = min(y for _x, y in corners) - above, below - max(y for _x, y in corners)
    assert abs(before - after) <= 1.0
    assert 4.0 <= below - above <= 8.0


def test_spacing_keeps_two_groups_apart(round_look):
    tops = []

    def gui():
        tops.clear()
        im.begin("w")
        for gap in (False, True, False):
            if gap:
                im.spacing()
            im.button(f"b{len(tops)}")
            tops.append(im.get_item_rect()[1])
        im.end()

    Driver(gui, size=(200, 80)).frame(2)
    assert tops[2] - tops[1] == 18.0
    assert tops[1] - tops[0] >= 21.0


# --------------------------------------------------------------------------- #
# Windows and docks
# --------------------------------------------------------------------------- #
class TwoDocks(ImApp):
    def __init__(self, **window):
        self.docks = DockManager(Split("h", 0.5, Region("left"), Region("right")))
        self.at: dict = {}
        for key, dock in (("a", "left"), ("b", "right")):
            self.docks.add_window(key, key.upper(), lambda box, k=key: self.content(k, box), dock=dock,
                                  **window)
        super().__init__(self.gui)
        self.io.wall_clock = False

    def content(self, key, box):
        self.at[key] = im.get_cursor_screen_pos()

    def gui(self):
        self.docks.draw(im.get_current_context().box)


def test_docks_stand_as_close_as_the_theme_says(every):
    app = TwoDocks()
    Driver(app, (400, 200)).frame(3)
    left, right = (app.docks.windows[k].frame for k in "ab")
    assert right[0] - left[0] - left[2] == pytest.approx(style.METRICS["dock_gap"], abs=1.0)
    x, y = app.at["a"]
    content = app.docks.windows["a"].content
    assert x - left[0] == pytest.approx(style.METRICS["dock_padding"])
    assert y >= content[1]


def test_a_dock_keeps_a_padding_of_its_own(dark):
    app = TwoDocks(padding=11.0)
    Driver(app, (400, 200)).frame(3)
    assert app.at["a"][0] - app.docks.windows["a"].frame[0] == pytest.approx(11.0)


def test_the_bar_between_two_docks_is_taken_from_beside_it(dark):
    app = TwoDocks()
    driver = Driver(app, (400, 200))
    driver.frame(3)
    left = app.docks.windows["a"].frame
    edge, y = left[0] + left[2], 120.0
    app.pointer_press(edge - 1.5, y, LEFT_BUTTON)
    driver.frame(2)
    app.pointer_move(edge + 38.5, y, LEFT_BUTTON)
    driver.frame(2)
    app.pointer_release(edge + 38.5, y, LEFT_BUTTON)
    driver.frame(2)
    moved = app.docks.windows["a"].frame
    assert moved[2] - left[2] == pytest.approx(40.0, abs=1.0)


def test_a_window_keeps_its_content_off_its_edge(every):
    where = []

    def gui():
        im.begin("one", (0.0, 0.0, 200.0, 60.0))
        where.append(im.get_cursor_screen_pos())
        im.end()
        im.push_style_var("window_padding", (0.0, 0.0))
        im.begin("two", (0.0, 60.0, 200.0, 60.0))
        where.append(im.get_cursor_screen_pos())
        im.end()
        im.pop_style_var()

    Driver(gui, size=(200, 120)).frame(1)
    pad = style.METRICS["window_padding"]
    assert where[-2] == pytest.approx(pad)
    assert where[-1] == pytest.approx((0.0, 60.0))


# --------------------------------------------------------------------------- #
# What has no style of its own follows the theme
# --------------------------------------------------------------------------- #
@pytest.fixture
def plots3d_context():
    """A context of 3D plots for one test; left behind, every later test would share its plots."""
    context = implot3d.create_context()
    yield context
    implot3d.destroy_context(context)


def test_plots_have_the_room_the_theme_gives_and_keep_what_a_program_set(dark, plots3d_context):
    fields = {"plot_padding": "plot_padding", "label_padding": "plot_label_padding",
              "legend_padding": "legend_padding", "legend_inner_padding": "legend_inner_padding"}
    for module in (implot, implot3d):
        plots = module.get_style()
        try:
            for name in ("classic_light", "light", "dark"):
                theme.apply_theme(name)
                for field, measure in fields.items():
                    assert tuple(getattr(plots, field)) == style.METRICS[measure], (module.__name__, name)
            plots.legend_padding = (1.0, 2.0)
            theme.apply_theme("classic_dark")
            assert tuple(plots.legend_padding) == (1.0, 2.0)
            assert tuple(plots.plot_padding) == style.METRICS["plot_padding"]
        finally:
            plots.legend_padding = style.METRICS["legend_padding"]      # the theme's again


def test_a_sheet_sets_every_measure(dark):
    theme.apply_stylesheet(":root { --window-bg: #202020; --dock-padding: 9px; --menu-padding: 2px; "
                           "--window-padding: 7px 5px; --scrollbar-size: 12px; }", name="roomy")
    assert style.METRICS["dock_padding"] == 9.0
    assert style.METRICS["window_padding"] == (7.0, 5.0)
    assert menus.PAD == 2.0 and menus.SCROLLBAR_W == 12.0


def test_a_tiny_plot_has_no_legend_over_it(dark):
    def gui():
        im.begin("w")
        for index, size in enumerate(((90.0, 70.0), (300.0, 200.0))):
            if implot.begin_plot(f"##p{index}", size):
                implot.plot_line(f"curve {index}", [0.0, 1.0, 2.0], [1.0, 3.0, 2.0])
                implot.end_plot()
        im.end()

    strings = [t[5] for t in Driver(gui, size=(320, 300)).frame(4).texts]
    assert "curve 1" in strings and "curve 0" not in strings


def test_a_theme_applied_before_the_plots_are_imported_reaches_them():
    """An axis needs `emtk.implot_internal` only; `emtk.implot` came later, with the measures of the first theme."""
    import subprocess
    import sys

    code = ("from emtk import implot_internal, style, theme; theme.apply_theme('classic_dark'); "
            "theme.apply_theme('dark'); from emtk import implot; "
            "print(implot.gp.style.plot_padding == style.METRICS['plot_padding'])")
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert done.stdout.strip() == "True"
