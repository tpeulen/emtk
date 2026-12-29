"""The settings list: one text cursor, a whole frame, values in the text's colour, a number clear
of its buttons."""

from __future__ import annotations

import pytest

from emtk import style, theme
from emtk.testing import RecordingPainter
from emtk.widgets.basic import InputInt, TextInput
from emtk.widgets.circle import CirclePlot
from emtk.widgets.settings_editor import SettingsEditor, SettingsModel

BOX = (0.0, 0.0, 420.0, 240.0)


@pytest.fixture(autouse=True)
def _theme_back():
    before = theme.current_theme()
    yield
    theme.apply_theme(before)


def _editor():
    return SettingsEditor(SettingsModel.from_mapping(
        {"view": {"title": "k", "name": "auto", "size": 64, "count": 123456, "mode": "a"}}))


def _drawn(editor):
    painter = RecordingPainter()
    editor.draw(painter, *BOX)
    return painter


def test_only_the_filter_shows_a_text_cursor():
    theme.apply_theme("dark")
    painter = _drawn(_editor())
    cursors = [f for f in painter.fills if tuple(f[4]) == tuple(style.GOLD)]
    assert len(cursors) == 1
    assert cursors[0][1] < painter.line_height() * 1.6, "in the filter, above the list"


def test_a_text_field_without_the_keyboard_has_no_cursor():
    for text in ("", "auto"):
        field = TextInput("", text=text)
        shown = []
        for field.focused in (True, False):
            painter = RecordingPainter()
            field.draw(painter, 0.0, 0.0, 100.0, 20.0)
            shown.append(sum(tuple(f[4]) == tuple(style.GOLD) for f in painter.fills))
        assert shown == [1, 0]


def test_the_frame_of_the_list_is_drawn_after_its_rows():
    calls = _drawn(_editor()).calls
    frame = max(i for i, c in enumerate(calls) if c[0] == "stroke_rect")
    rows = [i for i, c in enumerate(calls)
            if c[0] == "fill_rect" and c[3] > 300 and c[-1] in (style.TABLE_ROW_BG_ALT, style.ROW_SEL)]
    assert rows and max(rows) < frame


@pytest.mark.parametrize("number", [0, 64, -1234567])
def test_a_number_does_not_touch_its_buttons(number):
    control = InputInt("", number, -10**9, 10**9)
    painter = RecordingPainter()
    control.draw(painter, 0.0, 0.0, 200.0, 20.0)
    (x, _y, w, _h) = next(t for t in painter.visible_texts if str(number) in map(str, t))[:4]
    minus = next(t for t in painter.texts if "-" in t)[0]
    assert x >= minus + 20.0 + 1.0
    assert x + w <= 200.0 - 20.0 - 1.0


def test_only_the_buttons_change_a_number():
    editor = _editor()
    _drawn(editor)
    box = next(box for setting, box in editor._boxes if setting.key.endswith("size"))
    x, y, w, h = box
    middle = y + h * 0.5
    assert editor.press(x + 2.0, middle) is None
    assert editor.model.get("view.size") == 64
    assert editor.selected().key.endswith("size"), "the press still chooses the row"
    editor.press(x + w - 2.0, middle)
    more = editor.model.get("view.size")
    assert more > 64
    painter = _drawn(editor)
    minus = next(t for t in painter.texts if "-" in t and y <= t[1] <= y + h)
    editor.press(minus[0] + minus[2] * 0.5, middle)
    assert editor.model.get("view.size") < more


@pytest.mark.parametrize("bounds", [{"min": 0}, {"max": 10**6}, {}])
def test_a_number_without_a_limit_is_shown_as_it_is_and_can_grow(bounds):
    model = SettingsModel.from_mapping({"view": {"count": 5000, "zoom": 7.5}},
                                       meta={"view.count": dict(bounds), "view.zoom": dict(bounds)})
    for setting in model.settings:
        value = model.get(setting.key)
        assert model.control(setting).value == value
        assert model.adjust(setting, 1) > value


@pytest.mark.parametrize("name", ["dark", "light"])
def test_values_are_readable_on_every_ground_they_stand_on(name):
    theme.apply_theme(name)
    for ground in (style.BTN_BG, style.ROW_SEL, style.TABLE_ROW_BG, style.POPUP_BG):
        assert style.contrast_ratio(style.VALUE[:3], ground[:3]) >= 4.5


@pytest.mark.parametrize("name", ["dark", "light"])
def test_the_circle_writes_in_the_colours_of_the_theme(name):
    circle = CirclePlot(0.0, 0.0, 200.0, 200.0)
    circle.sector("A", 10)
    circle.text("A", 5, 50, "site")
    circle.ticks("A", [2], 90, labels=["2"])
    theme.apply_theme(name)  # after it was built: the colour is asked for while drawing
    painter = RecordingPainter()
    circle.draw(painter)
    colours = {t[5]: tuple(t[6]) for t in painter.texts}
    assert colours == {"A": tuple(style.TEXT), "site": tuple(style.TEXT), "2": tuple(style.DIM)}
