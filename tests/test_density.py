"""How close the themes set things, and that it can still be read and hit.

The measures are one table (:data:`emtk.theme.METRICS`); here is what they promise on the screen:
rows as close as Blender's or closer, every pixel of a column of fields a target, text whole.
"""

from __future__ import annotations

import ast
import pathlib
import re
from types import SimpleNamespace

import pytest

from emtk import boxes, im, implot, implot3d, style, theme, view_form
from emtk.app import ImApp
from emtk.docking import DockManager, Region, Split
from emtk.events import LEFT_BUTTON
from emtk.testing import Driver, png_decode
from emtk.widgets import menus

ROUND = ("dark", "light")
#: The measures of density. Every theme of the round look has the same ones.
DENSITY = ("frame_padding", "item_spacing", "item_inner_spacing", "touch_extra_padding", "indent",
           "column_spacing", "form_columns", "number_digits", "group_spacing", "rule_padding", "window_padding",
           "dock_padding", "dock_gap", "scrollbar_size", "dialog_padding", "menu_padding",
           "tooltip_padding", "cell_padding", "plot_padding", "plot_label_padding", "legend_padding",
           "legend_inner_padding", "section_spacing", "scrollbar_rest", "area_border", "table_lines",
           "accent_line")
CORNERS = ("frame_rounding", "grab_rounding", "tab_rounding", "row_rounding", "window_rounding",
           "area_rounding")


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
# Corners
# --------------------------------------------------------------------------- #
def test_corners_are_a_pixel_or_two_and_three_for_what_lies_over_others(round_look):
    small = [style.METRICS[name] for name in CORNERS[:4]]
    large = [style.METRICS[name] for name in CORNERS[4:]]
    assert 0.0 < min(small) and max(small) <= 2.0 < min(large) and max(large) <= 3.0


def test_the_classic_themes_are_square():
    theme.apply_theme("classic_light")
    assert not any(style.METRICS[name] for name in CORNERS)


def test_a_small_mark_has_the_corners_of_the_theme_or_its_own_in_a_square_one(round_look):
    assert boxes.corner(8.0) == style.METRICS["frame_rounding"]
    assert boxes.corner(8.0, "window_rounding") == style.METRICS["window_rounding"]
    assert boxes.corner(1.0) == 1.0, "never rounder than it asks for"
    theme.apply_theme("classic_dark")
    assert boxes.corner(3.0) == 3.0


#: Where the radius of a box stands in a call.
RADIUS = {"add_rect": 3, "add_rect_filled": 3, "fill": 6, "outline": 6}


def test_no_box_is_drawn_with_a_corner_of_its_own():
    """A radius over two pixels written into the drawing code escapes the theme."""
    found = []
    root = pathlib.Path(style.__file__).parent
    for path in sorted(root.rglob("*.py")):
        if "demo" in path.name:
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(node, ast.Call):
                continue
            name = getattr(node.func, "attr", "")
            if name not in RADIUS:
                continue
            radius = next((k.value for k in node.keywords if k.arg == "rounding"), None)
            if radius is None and len(node.args) > RADIUS[name]:
                radius = node.args[RADIUS[name]]
            if isinstance(radius, ast.Constant) and isinstance(radius.value, (int, float)) \
                    and radius.value > 2.0:
                found.append(f"{path.relative_to(root)}:{node.lineno}")
    assert not found


# --------------------------------------------------------------------------- #
# Forms
# --------------------------------------------------------------------------- #
def test_the_manual_names_the_measures_as_they_are():
    text = (pathlib.Path(__file__).parents[1] / "docs" / "themes.rst").read_text(encoding="utf-8")
    table = re.findall(r"\* - ``(\w+)``\n     - ([\d., ]+)\n", text)
    assert {"frame_padding", "form_columns", "dock_padding"} <= {name for name, _ in table}
    for name, value in table:
        measure = theme.METRICS[name]
        measure = measure if isinstance(measure, tuple) else (measure,)
        assert tuple(float(number) for number in value.split(",")) == measure, name


class Form(ImApp):
    """A form of short numbers, a path and some check boxes, one to a line in its spec."""

    SPEC = {"sections": [
        *({"type": "value", "attr": name, "label": name.title(), "kind": "float", "width": 80}
          for name in ("start", "stop", "step", "offset")),
        {"type": "value", "attr": "path", "label": "Path", "kind": "str"},
        *({"type": "toggle", "attr": name, "label": name.title()} for name in ("log", "grid", "fit")),
    ]}

    def __init__(self, sections=None, **values):
        self.model = SimpleNamespace(**{**dict(start=0.0, stop=1.0, step=0.1, offset=0.0, path="a",
                                               log=True, grid=False, fit=True), **values})
        self.spec = {"sections": sections} if sections else self.SPEC
        self.form = view_form.FormState()
        #: The width of a text in the face of the form: put a text in, draw, and read it.
        self.widths: dict = {}
        super().__init__(self.gui)
        self.io.wall_clock = False

    def gui(self):
        im.begin("form")
        self.widths = {text: im.calc_text_size(text)[0] for text in self.widths}
        view_form.draw_form(self.spec, self.model, self.form)
        im.end()

    def rows(self, driver) -> list:
        """The names in each line, from above, and from the left in a line."""
        driver.frame(3)
        lines: dict = {}
        for name, box in self.form.rects.items():
            if "." not in name:
                lines.setdefault(round(box[1]), []).append((box[0], name))
        return [[name for _, name in sorted(line)] for _, line in sorted(lines.items())]


def test_short_fields_fill_a_wide_form_and_keep_their_order(round_look):
    app = Form()
    assert app.rows(Driver(app, (460, 300))) == [
        ["start", "stop", "step"], ["offset"], ["path"], ["log", "grid", "fit"]]
    assert app.rows(Driver(app, (300, 300))) == [
        ["start", "stop"], ["step", "offset"], ["path"], ["log", "grid", "fit"]]
    assert app.rows(Driver(app, (150, 300)))[:5] == [["start"], ["stop"], ["step"], ["offset"], ["path"]]


def test_the_columns_of_a_form_stand_under_each_other(round_look):
    app = Form()
    for width in (300, 460):
        app.rows(Driver(app, (width, 300)))
        at = app.form.rects
        names = ("start", "step", "path") if width == 300 else ("start", "offset", "path")
        assert len({at[name][0] for name in names}) == 1, "the fields begin at one place"
        assert len({at[name][0] + at[name][2] for name in ("stop", "offset")}) == (1 if width == 300 else 2)
    ends = [at[name][0] + at[name][2] for name in ("step.stepper", "path")]
    assert max(ends) - min(ends) <= 3.0, "and the last ends where a field over the whole line ends"


def test_fields_beside_each_other_do_not_overlap_and_stay_in_the_form(round_look):
    for width in range(140, 700, 40):
        app = Form()
        driver = Driver(app, (width, 300))
        app.rows(driver)
        boxes_ = [box for name, box in app.form.rects.items() if "." not in name]
        for i, one in enumerate(boxes_):
            assert one[0] + one[2] <= width, width
            for other in boxes_[i + 1:]:
                assert (one[0] + one[2] <= other[0] + 0.1 or other[0] + other[2] <= one[0] + 0.1
                        or one[1] + one[3] <= other[1] + 0.1 or other[1] + other[3] <= one[1] + 0.1)


def _number(name, **more):
    return {"type": "value", "attr": name, "label": name.title(), "kind": "float", **more}


def _width_of(app, name) -> float:
    """What a number takes, its arrows included."""
    return sum(app.form.rects[key][2] for key in (name, f"{name}.stepper") if key in app.form.rects)


def test_a_number_that_names_no_width_takes_a_column_and_not_the_line(round_look):
    app = Form([_number(name) for name in ("start", "stop", "step", "offset")])
    assert app.rows(Driver(app, (460, 200))) == [["start", "stop", "step"], ["offset"]]
    app = Form([_number("start"), {"type": "value", "attr": "path", "label": "Path", "kind": "str"}])
    digits = "0" * style.METRICS["number_digits"]
    app.widths = {digits: 0.0}
    assert app.rows(Driver(app, (700, 200))) == [["start"], ["path"]]
    assert app.widths[digits] < _width_of(app, "start") < 0.3 * 700.0, "alone it is still no wider than a number"
    assert app.form.rects["path"][2] > 600.0
    assert app.form.rects["start"][0] == app.form.rects["path"][0], "its caption stays beside it"
    app = Form([{"type": "value", "attr": "path", "label": "A caption", "kind": "str"}, _number("start")])
    assert app.rows(Driver(app, (420, 200))) == [["path"], ["start"]]
    assert app.form.rects["start"][0] == app.form.rects["path"][0], "under the fields around it"


@pytest.mark.parametrize("more, value, shown", [
    ({"decimals": 3, "maximum": 123456789.0}, 0.0, "123456789.000"),
    ({"decimals": 12}, 0.123456789012, "0.123456789012"),
    ({"suffix": " photons / s", "maximum": 1000000.0}, 1.0, "1e+06 photons / s"),
    ({"minimum": -1.0, "special_text": "All cores of this computer"}, -1.0, "All cores of this computer"),
])
def test_a_number_field_shows_its_limits_its_unit_and_its_value_whole(round_look, more, value, shown):
    app = Form([_number(name, **more) for name in ("start", "stop", "step")], start=value, stop=value,
               step=value)
    app.widths = {shown: 0.0}
    for width in (300, 520, 900):
        app.rows(Driver(app, (width, 200)))
        room = app.form.rects["start"][2] - 2.0 * style.METRICS["frame_padding"][0]
        assert app.widths[shown] <= room, width


def test_short_limits_make_a_short_field(round_look):
    app = Form([_number(name, kind="int", minimum=0, maximum=9999) for name in ("start", "stop", "step")])
    assert app.rows(Driver(app, (330, 200))) == [["start", "stop", "step"]]
    app = Form([_number(name, kind="int", minimum=0) for name in ("start", "stop", "step")])
    assert app.rows(Driver(app, (330, 200))) == [["start", "stop"], ["step"]], "no upper limit: more digits"


def test_a_limit_nobody_can_read_does_not_widen_a_field(dark):
    app = Form([_number("start", decimals=2, maximum=1.8e308), _number("stop")])
    assert app.rows(Driver(app, (400, 200))) == [["start", "stop"]]


def test_a_weight_and_a_wrap_of_the_spec_win(round_look):
    app = Form([_number("start", weight=1), _number("stop", weight=1)])
    assert app.rows(Driver(app, (700, 200))) == [["start"], ["stop"]]
    assert _width_of(app, "start") > 600.0
    app = Form([_number("start"), _number("stop", wrap_before=True)])
    assert app.rows(Driver(app, (700, 200))) == [["start"], ["stop"]]


def test_a_sheet_says_how_wide_a_number_is():
    theme.apply_stylesheet(":root { --number-digits: 24; }", name="wide_numbers")
    app = Form([_number(name) for name in ("start", "stop", "step")])
    assert app.rows(Driver(app, (460, 200))) == [["start", "stop"], ["step"]]
    theme.apply_stylesheet(":root { --number-digits: 0; }", name="long_numbers")
    app = Form([_number(name) for name in ("start", "stop", "step")])
    assert app.rows(Driver(app, (460, 200))) == [["start"], ["stop"], ["step"]]


def test_fields_of_two_parts_end_where_the_others_end(round_look):
    app = Form([{"type": "value", "attr": "path", "label": "Path", "kind": "str"},
                _number("start", minimum=0.0, maximum=1.0, style="slider"),
                {"type": "value", "attr": "colour", "label": "Colour", "kind": "color"}], colour="#ff8800")
    Driver(app, (420, 200)).frame(3)
    ends = [box[0] + box[2] for box in (app.form.rects[name] for name in ("path", "start.slider", "colour"))]
    assert max(ends) - min(ends) < 0.6, ends


def test_the_border_of_a_field_is_inside_a_child_of_fractional_width():
    """Drawn half outside the clip, the right border was gone."""
    theme.apply_theme("light")
    app = Form([{"type": "value", "attr": "path", "label": "Path", "kind": "str"}])

    def gui():
        im.set_next_window_pos((0.0, 0.0))
        im.set_next_window_size((420.0, 200.0))
        im.begin("window")
        im.begin_child("child", (301.8, 90.4))
        view_form.draw_form(app.spec, app.model, app.form)
        im.end_child()
        im.end()

    app.gui = gui
    driver = Driver(app, (420, 200))
    driver.frame(3)
    x, y, w, h = app.form.rects["path"]
    width, _, pixels = png_decode(driver.screenshot(scale=2))
    row = [bytes(pixels[4 * (width * round(2 * y + h) + i):][:3]) for i in range(round(2 * x), round(2 * (x + w)) + 4)]
    field, ground = row[len(row) // 2], row[-1]
    darkest = min(range(len(row) // 2, len(row)), key=lambda i: sum(row[i]))
    assert sum(row[darkest]) < min(sum(field), sum(ground)) - 60, "a border between the field and the window"


def _choice(name, options, **more):
    return {"type": "choice", "attr": name, "label": name.title(), "options": options, **more}


def test_short_choices_stand_beside_the_numbers_in_a_wide_form_and_alone_in_a_narrow_one(round_look):
    sections = [_choice("model", ["Gauss", "Lorentz"]), _number("start"), _choice("axis", ["x", "y"]),
                _number("stop"), {"type": "value", "attr": "path", "label": "Path", "kind": "str"}]
    app = Form(sections, model="Gauss", axis="x")
    assert app.rows(Driver(app, (560, 200))) == [["model", "start", "axis"], ["stop"], ["path"]]
    assert app.rows(Driver(app, (320, 200))) == [["model", "start"], ["axis", "stop"], ["path"]]
    assert app.rows(Driver(app, (160, 200))) == [["model"], ["start"], ["axis"], ["stop"], ["path"]]
    ends = {round(box[0] + box[2]) for name, box in app.form.rects.items() if name in ("model", "axis", "path")}
    assert len(ends) == 1, "one to a line it has the whole line"


def test_a_choice_shows_its_longest_option_and_keeps_its_width_when_another_is_chosen(round_look):
    options = ["a", "Lorentzian and a line"]
    app = Form([_choice("model", options), _number("start"), _number("stop")], model="a")
    app.widths = {options[1]: 0.0}
    boxes_ = []
    for chosen in options:
        app.model.model = chosen
        app.rows(Driver(app, (760, 200)))
        boxes_.append((app.form.rects["model"], app.form.rects["start"]))
        assert options[1] not in app.widths or app.form.rects["model"][2] > app.widths[options[1]] + 8.0
    assert boxes_[0] == boxes_[1]
    texts = [entry[5] for entry in Driver(app, (760, 200)).frame(3).texts]
    assert options[1] in texts, "whole"


@pytest.mark.parametrize("more", [
    {"options": ["none", "the intensity-weighted mean lifetime"]},      # a sentence
    {"options": ["x", "y"], "weight": 1},                               # the spec says so
    {"options": ["x", "y"], "editable": True},                          # any text may be typed
])
def test_a_long_choice_keeps_its_line(round_look, more):
    app = Form([_number("start"), {**_choice("model", []), **more}, _number("stop")], model="x")
    assert app.rows(Driver(app, (760, 200))) == [["start"], ["model"], ["stop"]]
    assert app.form.rects["model"][2] > 600.0


def test_a_choice_wider_than_a_column_keeps_its_line(round_look):
    options = ["none", "twenty-six characters long"]
    sections = [_number("start"), _number("stop"), _choice("model", options)]
    app = Form(sections, model="none")
    assert app.rows(Driver(app, (760, 200))) == [["start", "stop", "model"]]
    assert app.rows(Driver(app, (320, 200))) == [["start", "stop"], ["model"]]


def test_a_choice_that_only_its_own_caption_leaves_room_for_does_not_stop_the_columns(round_look):
    """The choice fits a column beside its caption and not beside the longest one of the panel."""
    sections = [_choice("mode", ["Fast EM (float32)", "Exact EM (float64)"]),
                _number("start"), {**_number("stop"), "label": "Min photons / burst"}, _number("step")]
    app = Form(sections, mode="Fast EM (float32)", step=1.0)
    rows = [app.rows(Driver(app, (width, 200))) for width in range(300, 700, 20)]
    assert [["mode"], ["start", "stop"], ["step"]] in rows
    assert max(map(len, rows[4:])) <= 3, "from 380 pixels on no number has a line of its own"


def test_a_choice_does_not_cost_the_numbers_beside_it_a_line(round_look):
    names = ("start", "stop", "step", "offset", "low", "high")
    sections = [*map(_number, names), _choice("model", ["none", "twenty-six characters long"])]
    app = Form(sections, model="none", low=0.0, high=1.0)
    for width in range(300, 900, 60):
        rows = app.rows(Driver(app, (width, 260)))
        app.spec = {"sections": sections[:-1]}
        app.form = view_form.FormState()
        numbers = app.rows(Driver(app, (width, 260)))
        app.spec, app.form = {"sections": sections}, view_form.FormState()
        assert len(rows) <= len(numbers) + 1, width


def test_options_from_a_call_are_asked_once_for_the_layout_and_measured_when_they_change(round_look, monkeypatch):
    view_form._widest.cache_clear()
    asked, measured = [], []
    lists = {"now": ["one", "two"]}
    app = Form([_choice("model", None, options_source="models"), _number("start"), _number("stop")], model="one")
    app.model.models = lambda: (asked.append(1), lists["now"])[1]
    driver = Driver(app, (760, 200))
    driver.frame(3)
    before = dict(app.form.rects)
    whole = view_form._w.calc_text_size
    monkeypatch.setattr(view_form._w, "calc_text_size", lambda text, *a, **k: (measured.append(text),
                                                                               whole(text, *a, **k))[1])
    asked.clear()
    driver.frame()
    assert len(asked) <= 2, "once for the layout and once where it is drawn"
    assert "two" not in measured
    lists["now"] = ["one", "two and another one"]
    driver.frame()
    assert "two and another one" in measured
    measured.clear()
    driver.frame(2)
    assert "two and another one" not in measured
    assert app.form.rects["model"][0] == before["model"][0]


def test_a_choice_whose_options_cannot_be_read_does_not_stop_the_layout(round_look):
    app = Form([_choice("model", None, options_source="models"), _number("start")], model="one")
    app.model.models = lambda: []
    driver = Driver(app, (760, 200))
    assert app.rows(driver) == [["model", "start"]]


class Host(Form):
    """A form with a section that the host draws: two rows of buttons."""

    def __init__(self, *sections, n_col=1, **values):
        super().__init__(list(sections), **values)
        self.spec["n_col"] = n_col
        self.given: list = []
        self.form.custom["swatches"] = self.swatches

    def swatches(self, section, model, state, width):
        self.given.append(width)
        im.button("first", (width, 0.0))
        self.first = im.get_item_rect()
        im.button("second", (width, 0.0))
        self.second = im.get_item_rect()


SWATCHES = {"type": "custom", "key": "swatches", "label": "Colours", "description": "One for each curve."}


@pytest.mark.parametrize("width", [180, 620])
def test_a_custom_section_with_a_label_is_a_row_of_the_form(every, width):
    path = {"type": "value", "attr": "path", "label": "Name of the file", "kind": "str"}
    app = Host(path, SWATCHES)
    painter = Driver(app, (width, 260)).frame(3)
    field, own = app.form.rects["path"], app.first
    caption = next(text for text in painter.texts if text[5] == "Colours")
    assert own[0] == pytest.approx(field[0], abs=0.6), "it begins where the fields begin"
    assert own[0] + own[2] == pytest.approx(field[0] + field[2], abs=1.0), "and ends where they end"
    assert app.second[0] == own[0], "all its rows do"
    assert app.given[-1] == pytest.approx(own[2])
    assert caption[0] + caption[2] <= own[0] and own[1] <= caption[1] + caption[3] / 2.0 < own[1] + own[3]
    assert app.form.rects["swatches"][3] > 1.9 * own[3]


@pytest.mark.parametrize("width", [180, 620, 621.5])
def test_the_rows_after_it_begin_where_those_before_it_begin(every, width):
    path = {"type": "value", "attr": "path", "label": "Name of the file", "kind": "str"}
    app = Host(path, SWATCHES, {**path, "attr": "other", "label": "Another"},
               {"type": "button_row", "buttons": [{"label": "Go", "action": "go"}]}, other="", go=lambda: None)
    painter = Driver(app, (width, 300)).frame(3)
    captions = {text[5]: text[0] for text in painter.texts}
    assert captions["Another"] == pytest.approx(captions["Name of the file"], abs=0.6)
    before, after = app.form.rects["path"], app.form.rects["other"]
    assert (after[0], after[2]) == pytest.approx((before[0], before[2]), abs=0.6)
    # buttons begin with the captions in a theme of columns, and with the fields in the classic ones
    start = captions["Name of the file"] if style.METRICS["form_columns"] > 1 else before[0]
    assert app.form.rects["go"][0] == pytest.approx(start, abs=1.0)


def test_in_a_very_narrow_form_its_caption_stands_above_it(every):
    app = Host({**SWATCHES, "min_width": 90})
    painter = Driver(app, (120, 200)).frame(3)
    caption = next(text for text in painter.texts if text[5] == "Colours")
    assert caption[1] + caption[3] <= app.first[1] + 1.0
    assert app.first[2] >= 90.0


def test_a_row_of_the_host_has_a_line_of_its_own_in_a_form_with_columns(every):
    app = Host(_number("start"), _number("stop"), SWATCHES, _number("step"), _number("offset"), n_col=2)
    rows = app.rows(Driver(app, (620, 260)))
    assert rows == [["start", "stop"], ["swatches"], ["step", "offset"]]
    assert app.first[0] == pytest.approx(app.form.rects["start"][0], abs=0.6)


def test_without_a_label_the_host_has_the_whole_line(every):
    app = Host(_number("start"), {"type": "custom", "key": "swatches"}, _number("stop"))
    Driver(app, (620, 260)).frame(3)
    pad = style.METRICS["window_padding"][0]
    assert app.given[-1] == pytest.approx(620.0 - 2.0 * pad, abs=0.6)
    assert app.first[0] == pytest.approx(pad, abs=0.6)


def test_what_has_no_caption_begins_where_the_captions_begin(round_look):
    app = Form([_number("start", label="A long caption"), {"type": "toggle", "attr": "log", "label": "Log"},
                {"type": "info", "attr": "note"},
                {"type": "button_row", "buttons": [{"label": "Go", "call": "go"}]}],
               note="A line of text under the fields.", go=lambda: None)
    app.rows(Driver(app, (200, 200)))
    at = app.form.rects
    left = min(box[0] for box in at.values())
    assert left <= 5.0
    assert at["log"][0] == left and at["start"][0] > left + 60.0, "a check box, at the caption's edge"


def test_a_wide_check_box_does_not_push_a_caption_over_its_field(round_look):
    app = Form([_number("start"), {"type": "toggle", "attr": "log", "label": "Take the thresholds of Costes"}])
    app.rows(Driver(app, (200, 200)))
    assert app.form.rects["start"][0] > 30.0, "the caption stands beside the field"


def test_a_declared_width_gives_way_before_the_caption_does(round_look):
    path = {"type": "value", "attr": "path", "label": "Labelling file", "kind": "str", "width": 320}
    app = Form([path])
    for width, beside in ((600, True), (300, True), (150, False)):
        app.rows(Driver(app, (width, 200)))
        box = app.form.rects["path"]
        assert (box[0] > 60.0) is beside, width
        assert box[0] + box[2] <= width
        # where the line has more room, the field ends where the other lines of the form end
        assert box[2] > 320.0 if width == 600 else box[2] < 320.0
        assert box[0] + box[2] == pytest.approx(width - style.METRICS["window_padding"][0], abs=1.0)


def test_a_grid_that_wraps_to_one_field_a_line_has_one_caption_column(round_look):
    app = Form([{"type": "panel", "title": "Histogram", "n_col": 2, "sections": [
        _number("start", width=110), _number("offset", width=110, label="A longer caption"),
        _number("stop", width=110), _number("step", width=110)]}])
    assert app.rows(Driver(app, (240, 300))) == [["start"], ["offset"], ["stop"], ["step"]]
    assert len({box[0] for name, box in app.form.rects.items() if "." not in name}) == 1


def test_a_classic_form_has_the_lines_of_its_spec():
    app = Form([_number("start"), _number("stop")])
    assert app.rows(Driver(app, (700, 300))) == [["start"], ["stop"]]
    assert _width_of(app, "start") > 600.0
    app = Form()
    assert all(len(row) == 1 for row in app.rows(Driver(app, (700, 300))))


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


def test_a_row_of_a_form_takes_nineteen_pixels(every):
    app = Rows()
    Driver(app, (300, 240)).frame(3)
    tops = [box[1] for box in app.boxes]
    pitch = 18.0 if every.startswith("classic") else 19.0
    # the last is the header of a section, which stands off the rows before it
    assert [b - a for a, b in zip(tops, tops[1:])] == [pitch] * 6 + [pitch + style.METRICS["section_spacing"]]


def test_no_line_between_two_rows_is_dead(round_look):
    """A target is at least 18 pixels high with nothing between it and the next; only the room a
    section keeps from the rows before it belongs to none."""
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
        above_the_section = 0.0 < boxes[-1][1] - step / 2.0 <= style.METRICS["section_spacing"]
        if step / 2.0 >= boxes[0][1] and not above_the_section:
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
    assert tops[2] - tops[1] == 19.0
    assert tops[1] - tops[0] >= 22.0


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


def test_3d_plots_of_a_host_follow_a_change_of_theme():
    seen, set_by_program = [], []

    def gui():
        plots = implot3d.get_style()
        if set_by_program:
            plots.legend_padding = set_by_program.pop()
        if implot3d.begin_plot("Surface"):
            implot3d.end_plot()
        seen.append((plots.plot_padding, plots.legend_padding,
                     tuple(implot3d.get_style_color_vec4(implot3d.COL_INLAY_TEXT))))

    hosts = [Driver(gui, (300, 200)) for _ in range(2)]
    for name in ("dark", "light", "classic_dark"):
        theme.apply_theme(name)
        for host in hosts:
            host.frame(2)
            padding, legend, _ink = seen[-1]
            assert padding == style.METRICS["plot_padding"], (name, "the measure of the theme")
            assert legend == style.METRICS["legend_padding"]
    inks = {ink for _, _, ink in seen}
    assert len(inks) == 3, "dark, light and classic text"
    set_by_program.append((17.0, 19.0))
    hosts[0].frame(1)
    theme.apply_theme("light")
    hosts[0].frame(1)
    assert seen[-1][0] == style.METRICS["plot_padding"] and seen[-1][1] == (17.0, 19.0)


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
