"""A sample of a theme before it is chosen: drawn by the real controls, inert, and without a trace
in the theme that is in force."""
from __future__ import annotations

import pytest

from emtk import fonts, im
from emtk import style as st
from emtk import theme
from emtk.font_render import font_spec
from emtk.im_core import Col
from emtk.stylesheet import apply_stylesheet, read_stylesheet
from emtk.testing import Driver
from emtk.theme_preview import CARD_SIZE, theme_card


@pytest.fixture(autouse=True)
def _theme_and_back():
    known = dict(theme.THEMES)
    before = theme.current_theme()
    theme.apply_theme("dark")
    yield
    theme.THEMES.clear()
    theme.THEMES.update(known)
    theme.apply_theme(before)


def _state():
    style = im.get_style()
    return (
        {name: getattr(st, name) for name in theme.palette_names()},
        dict(st.METRICS),
        dict(st.BUTTON_ROLES),
        dict(style.colors),
        {key: getattr(style, key) for key in st.METRICS if hasattr(style, key)},
        im.get_current_context().layout.style,
        theme.current_theme(),
    )


@pytest.mark.parametrize("name", sorted(theme.THEMES))
def test_a_look_holds_inside_and_leaves_no_trace(name):
    seen = {}

    def gui():
        seen["before"] = _state()
        with theme.look(name) as made:
            seen["window"] = (st.WINDOW_BG, im.get_style().color(Col.WINDOW_BG))
            seen["rounding"] = im.get_style().frame_rounding
            seen["made"] = made
        seen["after"] = _state()

    heard = []
    stop = theme.on_change(heard.append)
    try:
        Driver(gui, size=(300, 200)).frame(1)
    finally:
        stop()
    made = theme.THEMES[name]
    assert seen["made"] is made
    assert seen["window"][0] == made.palette["WINDOW_BG"]
    assert tuple(seen["window"][1][:3]) == tuple(st.parse_colour(made.palette["WINDOW_BG"])[:3])
    assert seen["rounding"] == made.metrics["frame_rounding"]
    assert seen["before"] == seen["after"]
    assert heard == []


@pytest.mark.parametrize("name, bold", [("dark", True), ("light", True), ("classic_dark", False)])
def test_a_look_has_the_weight_of_its_theme_unless_the_user_chose_one(name, bold):
    seen = []

    def gui():
        with theme.look(name):
            seen.append(font_spec(im.get_font()).bold)
        seen.append(font_spec(im.get_font()).bold)

    for outside in ("classic_light", "dark"):
        theme.apply_theme(outside)
        Driver(gui, size=(300, 200)).frame(1)
        assert seen[-2:] == [bold, outside == "dark"], outside
    try:
        fonts.update(ui={"bold": not bold})
        Driver(gui, size=(300, 200)).frame(1)
        assert seen[-2] is not bold
    finally:
        fonts.reset()


def test_an_error_inside_a_look_leaves_the_theme_alone():
    seen = {}

    def gui():
        before = _state()
        with pytest.raises(ValueError, match="inside"), theme.look("light"):
            raise ValueError("inside")
        seen["same"] = before == _state()

    Driver(gui, size=(300, 200)).frame(1)
    assert seen["same"]


def test_a_measure_an_application_set_itself_is_back_afterwards():
    seen = {}

    def gui():
        im.push_style_var("frame_rounding", 11.0)
        with theme.look("classic_dark"):
            seen["inside"] = im.get_style().frame_rounding
        seen["after"] = im.get_style().frame_rounding
        im.pop_style_var()

    Driver(gui, size=(300, 200)).frame(1)
    assert seen == {"inside": theme.CLASSIC_METRICS["frame_rounding"], "after": 11.0}


@pytest.mark.parametrize("name", theme.available_stylesheets())
def test_a_sheet_that_is_read_is_the_theme_it_applies(name):
    made = read_stylesheet(name)
    assert theme.current_theme() == "dark"
    apply_stylesheet(name)
    for key, colour in made.palette.items():
        assert getattr(st, key) == tuple(colour), key
    assert {key: st.METRICS[key] for key in made.metrics} == made.metrics
    assert {role: st.BUTTON_ROLES[role] for role in made.roles} == made.roles


def test_reading_a_sheet_registers_nothing(tmp_path):
    names = set(theme.THEMES)
    path = tmp_path / "mine.css"
    path.write_text(":root { --window-bg: #101820; --frame-rounding: 9px; }", encoding="utf-8")
    made = read_stylesheet(path)
    assert made.palette["WINDOW_BG"][:3] == (0x10, 0x18, 0x20)
    assert made.metrics["frame_rounding"] == 9.0
    assert set(theme.THEMES) == names and theme.current_theme() == "dark"
    assert read_stylesheet(path.read_text(encoding="utf-8")).palette == made.palette


class _Cards:
    def __init__(self):
        self.pressed, self.boxes, self.after, self.hovered = [], {}, None, None

    def __call__(self):
        for name in ("dark", "light"):
            if theme_card(f"{name}##card_{name}", name, selected=name == "dark"):
                self.pressed.append(name)
            self.boxes[name] = im.get_item_rect()
            if im.is_item_hovered():
                self.hovered = name
            im.same_line()
        im.new_line()
        self.after = im.get_cursor_screen_pos()


def test_a_card_is_one_button_and_its_sample_does_nothing():
    cards = _Cards()
    driver = Driver(cards, size=(520, 200))
    driver.frame(2)
    dark, light = cards.boxes["dark"], cards.boxes["light"]
    assert dark[2:] == light[2:] == CARD_SIZE
    assert light[1] == dark[1] and light[0] >= dark[0] + dark[2]
    assert cards.after[1] >= dark[1] + dark[3]
    # every part of the sample, its buttons, check box and field too, belongs to the card
    count = 0
    for x in (0.2, 0.7):
        for y in (0.08, 0.28, 0.42, 0.56, 0.85):
            driver.click((light[0] + x * light[2], light[1] + y * light[3]))
            count += 1
            assert cards.pressed == ["light"] * count
    assert cards.hovered == "light"
    assert theme.current_theme() == "dark"


def test_both_themes_are_in_one_picture():
    cards = _Cards()
    driver = Driver(cards, size=(520, 200))
    driver.frame(2)
    drawn = {tuple(arg[:3]) for call in driver.painter.calls for arg in call[1:]
             if isinstance(arg, tuple) and len(arg) in (3, 4)}
    for name in ("dark", "light"):
        assert tuple(theme.THEMES[name].palette["WINDOW_BG"][:3]) in drawn, name
        assert tuple(theme.THEMES[name].palette["BUTTON"][:3]) in drawn, name


def test_the_keyboard_stops_once_at_a_card():
    from emtk import keys

    cards = _Cards()
    driver = Driver(cards, size=(520, 200))
    driver.frame(2)
    driver.press(keys.KEY_TAB)
    driver.press(keys.KEY_TAB)
    driver.press(keys.KEY_RETURN)
    driver.frame(2)
    assert cards.pressed == ["light"]
