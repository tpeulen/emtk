"""Surfaces are told apart by their tone, not by frames: the round themes and their tints.

One line at most between two surfaces, one filled button in a group, one accent line on a strip of tabs,
captions dimmer than their values -- and all of it still read and found.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from emtk import boxes, im, style, theme, view_form
from emtk.app import ImApp
from emtk.docking import DockManager, Region, Split
from emtk.painter import ALIGN_HCENTER, ALIGN_RIGHT
from emtk.style import Accent
from emtk.testing import Driver, PixelPainter, png_decode
from emtk.widgets.data_table import DataTable, TableColumn

ROUND = ("dark", "light")
LOOKS = ROUND + tuple(name for name in theme.available_stylesheets() if name not in ROUND)


@pytest.fixture(params=ROUND)
def round_look(request):
    theme.apply_theme(request.param)
    return request.param


@pytest.fixture(params=LOOKS)
def look(request):
    if request.param in theme.THEMES:
        theme.apply_theme(request.param)
    else:
        theme.apply_stylesheet(request.param)
    return request.param


def _contrast(ink: str, ground: str) -> float:
    base = getattr(style, "WINDOW_BG")
    return style.contrast_ratio(style.composite(getattr(style, ground), base), getattr(style, ink))


# --------------------------------------------------------------------------- #
# Tones
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("ink, ground", [
    ("LABEL", "WINDOW_BG"), ("LABEL", "POPUP_BG"), ("LABEL", "CARD_BG"), ("TEXT", "ROW_HOVERED"),
    ("DIM", "TABLE_ROW_BG"), ("DIM", "TABLE_ROW_BG_ALT"), ("DIM", "ROW_HOVERED"), ("DIM", "WINDOW_BG"),
    ("TABLE_HEADER_TEXT", "TABLE_HEADER_BG"), ("TEXT", "PANEL_HEADER_HOVERED"),
    ("TEXT", "PANEL_HEADER_ACTIVE")])
def test_quieter_text_still_reads(look, ink, ground):
    assert _contrast(ink, ground) >= 4.5, f"{look}: {ink} on {ground}"


def test_a_caption_is_dimmer_than_its_value(look):
    assert _contrast("LABEL", "WINDOW_BG") < _contrast("TEXT", "WINDOW_BG")


def test_an_empty_check_box_is_found_on_a_window(look):
    assert _contrast("CHECK_BORDER", "WINDOW_BG") >= 3.0


def test_the_surfaces_have_an_order_of_tones(look):
    gap, strip, window, field = (style.relative_luminance(getattr(style, name))
                                 for name in ("AREA_GAP", "TITLE_BG", "WINDOW_BG", "FRAME_BG"))
    assert gap < strip < window
    assert field != window and abs(field - window) > 0.01


def test_the_header_of_a_table_has_the_ground_of_its_rows(look):
    assert style.HEADER_BG == style.TABLE_HEADER_BG == style.TABLE_ROW_BG
    stripes = style.contrast_ratio(style.TABLE_ROW_BG, style.TABLE_ROW_BG_ALT)
    assert 1.0 < stripes < 1.1


# --------------------------------------------------------------------------- #
# One line between two surfaces
# --------------------------------------------------------------------------- #
class Workbench(ImApp):
    """A tool bar without a title over two docks, one with a table and a field, one with a list."""

    def __init__(self):
        self.docks = DockManager(Split("h", 0.5, Region("left"), Region("right")))
        self.docks.add_window("table", "Table", self.table, dock="left", accent=Accent((60, 140, 220, 255)))
        self.docks.add_window("log", "Log", self.table, dock="left", accent=Accent((220, 90, 60, 255)))
        self.docks.add_window("list", "List", self.table, dock="right", accent=Accent((90, 180, 90, 255)))
        self.tables = {key: DataTable([TableColumn("a", "A"), TableColumn("b", "B")])
                       for key in ("left", "right")}
        for table in self.tables.values():
            table.set_records([{"a": i, "b": i * i} for i in range(40)])
        super().__init__(self.gui)
        self.io.wall_clock = False

    def table(self, box):
        key = "left" if box[0] < 200.0 else "right"
        self.tables[key].draw(im.get_window_draw_list().p, *box)

    def gui(self):
        im.begin("bar", (0.0, 0.0, 400.0, 24.0), im.WindowFlags.NO_TITLE_BAR | im.WindowFlags.NO_RESIZE)
        im.button("Run")
        im.end()
        self.docks.draw((0.0, 24.0, 400.0, 256.0))
        im.begin("status", (0.0, 280.0, 400.0, 20.0), im.WindowFlags.NO_TITLE_BAR)
        im.text("Ready")
        im.end()


def _edges(outlines) -> list[tuple]:
    """Every side of the outlined boxes: ``(is it upright, where, from, to)``."""
    sides = []
    for x, y, w, h in outlines:
        sides += [(True, x, y, y + h), (True, x + w, y, y + h), (False, y, x, x + w), (False, y + h, x, x + w)]
    return sides


def _doubled(outlines) -> list[tuple]:
    """The pairs of sides of different boxes that run side by side, less than three pixels apart."""
    found = []
    boxes_ = [(_edges([box]), box) for box in outlines]
    for i, (one, a) in enumerate(boxes_):
        for other, b in boxes_[i + 1:]:
            found += [(a, b) for u, at, lo, hi in one for v, there, low, high in other
                      if u == v and abs(at - there) < 3.0 and min(hi, high) - max(lo, low) > 8.0]
    return found


def test_no_dock_tool_bar_or_table_draws_a_second_outline_on_an_edge(round_look, monkeypatch):
    drawn: list[tuple] = []
    whole = boxes.outline
    monkeypatch.setattr(boxes, "outline", lambda p, x, y, w, h, *rest, **more: (
        drawn.append((x, y, w, h)), whole(p, x, y, w, h, *rest, **more))[1])
    driver = Driver(Workbench(), (400, 300))
    driver.frame(3)
    drawn.clear()
    painter = driver.frame(1)
    drawn += [stroke[:4] for stroke in painter.strokes]
    assert not _doubled(drawn)
    # nor does one of the surfaces themselves have an outline: fields and buttons only, where the theme has it
    assert all(h <= 24.0 for _x, _y, _w, h in drawn), drawn
    if round_look == "dark":
        assert not drawn


def test_a_floating_window_and_a_popup_keep_their_outline(round_look, monkeypatch):
    drawn = []
    whole = boxes.outline
    monkeypatch.setattr(boxes, "outline", lambda p, x, y, w, h, *rest, **more: (
        drawn.append((x, y, w, h)), whole(p, x, y, w, h, *rest, **more))[1])

    def gui():
        im.begin("Floats", (40.0, 40.0, 120.0, 80.0))
        im.end()

    Driver(gui, (300, 200)).frame(2)
    assert (40.0, 40.0, 120.0, 80.0) in drawn


def test_a_rule_above_a_title_is_the_only_line_there(round_look):
    def lines(rule: bool) -> int:
        def gui():
            im.begin("w", (0.0, 0.0, 300.0, 200.0))
            im.text("above")
            if rule:
                im.separator()
            im.separator_text("Title")
            im.end()

        painter = Driver(gui, (300, 200)).frame(2)
        ink = tuple(style.parse_colour(style.SEPARATOR))
        fills = [f for f in painter.fills if tuple(f[4]) == ink]
        polygons = {round(min(p[1] for p in t[:3])) for t in painter.triangles if tuple(t[3]) == ink}
        return len(fills) + len(polygons)

    assert lines(False) == lines(True) == 1


# --------------------------------------------------------------------------- #
# Accents, buttons
# --------------------------------------------------------------------------- #
def _accent_fills(painter, tab, height: float) -> list:
    x, y, w, _h = tab
    return [f for f in painter.fills if abs(f[1] - y) < 0.5 and abs(f[3] - height) < 0.5
            and x - 0.5 <= f[0] and f[0] + f[2] <= x + w + 0.5]


def test_every_tab_has_the_line_of_its_zone_in_the_full_colour(round_look):
    app = Workbench()
    painter = Driver(app, (400, 300)).frame(3)
    tabs = dict(app.docks._tab_rects["left"])
    shown = app.docks.active_tab("left")
    hidden = next(key for key in tabs if key != shown)
    assert _accent_fills(painter, tabs[hidden], 2.0), "a line on the tab behind"
    full = tuple(app.docks.windows[shown].accent.fill[:3])
    assert any(tuple(f[4][:3]) == full for f in _accent_fills(painter, tabs[shown], 2.0))


def test_the_close_mark_of_a_tab_reads_as_well_as_its_title(look):
    app = Workbench()
    painter = Driver(app, (400, 300)).frame(3)
    inks = {}
    for key, tab in dict(app.docks._tab_rects["left"]).items():
        x, y, w, h = tab
        drawn = {t[5]: tuple(t[6][:3]) for t in painter.texts
                 if x <= t[0] <= x + w and y - 1.0 <= t[1] <= y + h}
        inks[key] = drawn
    shown = app.docks.active_tab("left")
    assert inks[shown]["×"] == inks[shown][app.docks.windows[shown].title]


def test_classic_tabs_that_are_not_shown_keep_their_line():
    app = Workbench()
    painter = Driver(app, (400, 300)).frame(3)
    tabs = dict(app.docks._tab_rects["left"])
    hidden = next(key for key in tabs if key != app.docks.active_tab("left"))
    assert _accent_fills(painter, tabs[hidden], 2.0)


@pytest.mark.parametrize("role", ["danger", "warning"])
def test_a_quiet_button_is_filled_only_under_the_pointer_and_with_the_focus(look, role):
    colours = style.button_role(role, style.WINDOW_BG)
    assert style.contrast_ratio(style.BUTTON, colours.quiet) >= 4.5
    boxes_ = {}

    def gui():
        im.begin("w", (0.0, 0.0, 200.0, 60.0))
        im.button("Delete", role=role)
        boxes_["button"] = im.get_item_rect()
        im.end()

    def fill_and_ink(painter):
        x, y, w, h = boxes_["button"]
        inside = [t for t in painter.triangles if all(x - 1 <= p[0] <= x + w + 1 and y - 1 <= p[1] <= y + h + 1
                                                      for p in t[:3])]
        ink = next(t[6] for t in painter.texts if t[5] == "Delete")
        return tuple(inside[0][3][:3]), tuple(ink[:3])

    driver = Driver(gui, (200, 60))
    assert fill_and_ink(driver.frame(2)) == (tuple(style.BUTTON[:3]), tuple(colours.quiet[:3]))
    x, y, w, h = boxes_["button"]
    driver.hover((x + w / 2.0, y + h / 2.0))
    assert fill_and_ink(driver.frame(1)) == (tuple(colours.hovered[:3]), tuple(colours.text[:3]))


def test_a_question_fills_one_button(round_look):
    from emtk.message_dialog import _themed_role

    assert [_themed_role(role) for role in ("yes", "no", "cancel")] == ["success", "danger", "default"]
    assert style.button_role("success", style.WINDOW_BG).quiet is None
    theme.apply_theme("classic_dark")
    assert _themed_role("cancel") is None


def test_a_sheet_fills_the_quiet_button_again():
    theme.apply_stylesheet(":root { --window-bg: #303030; --danger-quiet: none; --warning-quiet: #ffd080; }")
    assert style.button_role("danger", style.WINDOW_BG).quiet is None
    assert style.button_role("warning", style.WINDOW_BG).quiet == (255, 208, 128, 255)


def test_a_text_field_of_several_lines_looks_like_the_other_fields():
    theme.apply_theme("light")
    boxes_ = {}

    def gui():
        im.begin("w", (0.0, 0.0, 200.0, 120.0))
        im.input_text_multiline("##notes", "a\nb", (150.0, 60.0))
        boxes_["notes"] = im.get_item_rect_min(), im.get_item_rect_size()
        im.end()

    driver = Driver(ImApp(gui), (200, 120))
    driver.frame(2)
    (x, y), (w, h) = boxes_["notes"]

    def colours(*places):
        width, _, pixels = png_decode(driver.screenshot())
        return [sum(pixels[4 * (width * int(py) + int(px)):][:3]) for px, py in places]

    ground, edge, inside = colours((x + w + 3.0, y + h / 2.0), (x + w - 0.5, y + h / 2.0), (x + w - 4.0, y + h / 2.0))
    assert edge < min(ground, inside) - 60, "an outline"
    first, last = colours((x + w - 20.0, y + 6.0), (x + w - 20.0, y + h - 6.0))
    assert first == last, "no tint while nobody types there"
    driver.click((x + 20.0, y + 6.0))
    driver.frame(2)
    first, last = colours((x + w - 20.0, y + 6.0), (x + w - 20.0, y + h - 6.0))
    assert first < last


def test_the_numbers_at_the_corner_of_a_plot_stand_apart(round_look):
    from emtk import implot

    def gui():
        im.begin("w", (0.0, 0.0, 300.0, 200.0))
        if implot.begin_plot("##p", (-1.0, -1.0)):
            implot.setup_axes_limits(1000.0, 2000.0, 0.0, 1.0)
            implot.plot_line("a", [1000.0, 2000.0], [0.0, 1.0])
            implot.end_plot()
        im.end()

    texts = {entry[5]: entry for entry in Driver(ImApp(gui), (300, 200)).frame(3).visible_texts}
    beside, under = texts["0"], texts["1000"]
    assert under[0] < beside[0] + beside[2] + 2.0, "they meet at the corner"
    line = beside[3]
    assert beside[1] + line * 5.0 / 6.0 <= under[1] + under[3] / 6.0 - 1.9
    assert texts["1"][1] < beside[1] - line, "the others stay where they are"


# --------------------------------------------------------------------------- #
# Tables
# --------------------------------------------------------------------------- #
def _table(**more) -> DataTable:
    table = DataTable([TableColumn("n", "Name", width=60), TableColumn("v", "Value", width=60)], **more)
    table.set_records([{"n": f"p{i}", "v": 1.5 * i} for i in range(6)])
    return table


def test_the_chosen_row_and_the_one_under_the_pointer_reach_from_edge_to_edge(round_look):
    from emtk.testing import MetricPainter

    table = _table()
    table.selected_key = table.key_of(1)
    table.hovered = 3
    painter = MetricPainter()
    table.draw(painter, 10.0, 0.0, 400.0, 200.0)
    for colour in (style.ROW_SEL, style.ROW_HOVERED):
        rows = [f for f in painter.fills if tuple(f[4]) == tuple(colour)]
        assert len(rows) == 1 and rows[0][0] == 10.0 and rows[0][2] == 400.0


def test_a_table_has_one_hair_line_and_none_that_stands_upright(round_look):
    from emtk.testing import MetricPainter

    painter = MetricPainter()
    _table().draw(painter, 10.0, 0.0, 400.0, 200.0)
    assert not painter.strokes
    assert not [f for f in painter.fills if f[2] <= 1.5 and f[3] > 4.0]
    lines = [f for f in painter.fills if f[3] <= 1.5]
    assert len(lines) == 1 and tuple(lines[0][4]) == tuple(style.TABLE_BORDER_STRONG)


def test_a_fixed_row_is_lighter_and_dimmer_than_one_that_can_change(round_look):
    from emtk.testing import MetricPainter

    class Fonts(MetricPainter):
        def __init__(self):
            self.bold = {}
            super().__init__()

        def text(self, x, y, w, h, align, string, colour, *rest, **more):
            self.bold[string] = (bool(getattr(self._font_spec, "bold", False)), tuple(colour[:3]))
            super().text(x, y, w, h, align, string, colour, *rest, **more)

    table = _table()
    table.muted = lambda index: index == 2
    painter = Fonts()
    table.draw(painter, 0.0, 0.0, 300.0, 200.0)
    assert painter.bold["p1"] == (True, tuple(style.TEXT[:3]))
    assert painter.bold["p2"] == (False, tuple(style.DIM[:3]))
    assert painter.bold["p3"][0], "the font comes back"


def test_the_caption_of_a_check_column_stands_over_its_boxes(round_look):
    from emtk.testing import MetricPainter

    class Places(MetricPainter):
        def __init__(self):
            self.places = {}
            super().__init__()

        def text(self, x, y, w, h, align, string, colour, *rest, **more):
            self.places[string] = (x + w / 2.0, align)
            super().text(x, y, w, h, align, string, colour, *rest, **more)

    table = DataTable([TableColumn("n", "Name", width=60), TableColumn("f", "Fixed", width=90),
                       TableColumn("v", "Value", width=60)])
    table.set_records([{"n": "a", "f": False, "v": 1.0}, {"n": "b", "f": True, "v": 2.0}])
    painter = Places()
    table.draw(painter, 0.0, 0.0, 300.0, 120.0)
    middle, align = painter.places["Fixed"]
    assert align & ALIGN_HCENTER and painter.places["Value"][1] & ALIGN_RIGHT
    assert middle == pytest.approx(table._widths[0] + table._widths[1] / 2.0), "the box is centred in its cell"


@pytest.mark.parametrize("bold", [False, True])
def test_digits_are_equally_wide_in_both_weights(bold):
    painter = PixelPainter(8, 8)
    painter.set_font({"family": "Inter", "bold": bold})
    assert len({round(painter.text_width(digit * 8), 3) for digit in "0123456789"}) == 1


# --------------------------------------------------------------------------- #
# Scroll bars and splitters
# --------------------------------------------------------------------------- #
def _thumbs(painter) -> list[tuple]:
    colours = {tuple(style.SCROLL_THUMB), tuple(style.SCROLL_THUMB_HOT)}
    corners = [p for t in painter.triangles if tuple(t[3]) in colours for p in t[:3]]
    corners += [q for f in painter.fills if tuple(f[4]) in colours
                for q in ((f[0], f[1]), (f[0] + f[2], f[1] + f[3]))]
    xs = [p[0] for p in corners]
    return (min(xs), max(xs))


def test_a_scroll_bar_is_thin_and_has_no_track_until_the_pointer_is_near(round_look):
    def gui():
        im.begin("w", (0.0, 0.0, 200.0, 100.0))
        im.begin_child("long", (190.0, 80.0))
        for i in range(40):
            im.text(str(i))
        im.end_child()
        im.end()

    driver = Driver(gui, (200, 100))
    driver.hover((20.0, 40.0))
    painter = driver.frame(3)
    left, right = _thumbs(painter)
    assert right - left == pytest.approx(style.METRICS["scrollbar_rest"], abs=0.1)
    tracked = [t for t in painter.triangles if tuple(t[3]) == tuple(style.SCROLL_TRACK)]
    assert not tracked
    driver.hover((right - 1.0, 40.0))
    painter = driver.frame(2)
    near = _thumbs(painter)
    assert near[1] == right and near[1] - near[0] == pytest.approx(style.METRICS["scrollbar_size"] - 2.0, abs=0.1)
    assert [t for t in painter.triangles if tuple(t[3]) == tuple(style.SCROLL_TRACK)]


def test_a_bar_between_panes_shows_under_the_pointer_only(round_look):
    at = {}

    def gui():
        im.begin("w", (0.0, 0.0, 200.0, 100.0))
        im.splitter("bar", "y", 6.0, 180.0, 40.0, 40.0)
        at["bar"] = im.get_item_rect()
        im.end()

    driver = Driver(gui, (200, 100))
    driver.hover((-20.0, -20.0))
    seen = [f for f in driver.frame(2).fills if f[4][3] > 0 and f[3] < 6.0]
    assert not seen


# --------------------------------------------------------------------------- #
# Groups and edges
# --------------------------------------------------------------------------- #
def test_groups_stand_further_apart_than_rows(round_look):
    tops = {}

    def gui():
        im.begin("w", (0.0, 0.0, 300.0, 300.0))
        im.collapsing_header("First")
        tops["first"] = im.get_item_rect()
        im.collapsing_header("Second")
        tops["second"] = im.get_item_rect()
        im.text("chi2 = 1.05")
        tops["text"] = im.get_item_rect()
        im.collapsing_header("Third")
        tops["third"] = im.get_item_rect()
        im.end()

    def gap(above: str, below: str) -> float:
        return tops[below][1] - tops[above][1] - tops[above][3]

    Driver(gui, (300, 300)).frame(2)
    assert tops["first"][1] == style.METRICS["window_padding"][1], "none at the top of a window"
    assert gap("first", "second") == pytest.approx(2.0, abs=0.5), "closed sections stand close"
    assert 4.0 <= gap("text", "third") <= 6.5


def test_a_field_that_takes_most_of_the_line_ends_at_the_edge_of_the_form(round_look):
    model = SimpleNamespace(path="a", folder="b", bins=4)
    spec = {"sections": [{"type": "value", "attr": "path", "label": "File", "kind": "str", "width": 320},
                         {"type": "value", "attr": "folder", "label": "Folder", "kind": "str"}]}
    form = view_form.FormState()

    def gui():
        im.begin("w", (0.0, 0.0, 480.0, 200.0))
        view_form.draw_form(spec, model, form)
        im.end()

    Driver(gui, (480, 200)).frame(3)
    ends = {round(box[0] + box[2]) for name, box in form.rects.items() if name in ("path", "folder")}
    assert ends == {480 - round(style.METRICS["window_padding"][0])}


def test_what_opens_has_one_padding(round_look):
    assert style.METRICS["menu_padding"] == style.METRICS["tooltip_padding"]
