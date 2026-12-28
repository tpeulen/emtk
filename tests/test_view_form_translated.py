"""Every text a view spec carries is drawn in the language of the program.

The language of these tests puts marks around each string it translates, so that a text that was
drawn as it stands in the ``view.json`` has none.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

import emtk
from emtk import i18n, im_widgets, view_form
from emtk.i18n.testing import isolated
from emtk.testing import RecordingPainter
from emtk.view_form import FormState, draw_form, format_value, parse_value

LONG = "Select the columns to use for clustering. The names are those of the burst table."

#: Every section type, with a text at every place where one can stand.
SPEC = {"sections": [
    {"type": "panel", "title": "Panel title", "sections": [
        {"type": "value", "kind": "float", "attr": "rate", "label": "Value label", "decimals": 1,
         "suffix": " counts", "description": "Value description"},
        {"type": "value", "kind": "float", "attr": "part", "label": "Slider label", "style": "slider",
         "minimum": 0, "maximum": 1, "decimals": 1, "suffix": " parts", "field": False},
        {"type": "value", "kind": "int", "attr": "cores", "label": "Special label", "minimum": -1,
         "special_text": "All cores"},
        {"type": "value", "attr": "empty", "label": "Text label", "placeholder": "Value placeholder"},
        {"type": "choice", "attr": "mode", "label": "Choice label", "options": ["fast", "slow"],
         "labels": ["Fast label", "Slow label"], "style": "radio_list",
         "descriptions": ["Fast description", "Slow description"]},
        {"type": "choice", "attr": "mode", "label": "Pair label", "style": "radio_list",
         "options": [["fast", "Fast pair"], ["slow", "Slow pair"]]},
        {"type": "choice", "attr": "word", "label": "Words label", "options": ["First word", "Second word"]},
        {"type": "choice", "attr": "empty", "label": "Editable label", "editable": True, "options": ["Third word"],
         "placeholder": "Choice placeholder"},
        {"type": "toggle", "attr": "on", "label": "Toggle label", "description": "Toggle description"},
        {"type": "toggle_row", "items": [
            {"attr": "on", "label": "Item label", "description": "Item description"}]},
        {"type": "button_row", "buttons": [
            {"label": "Button label", "action": "go", "description": "Button description"}]},
    ]},
    {"type": "info", "text": "Plain info", "description": "Info description"},
    {"type": "info", "text": LONG},
    {"type": "info", "text": "Wrapped info. Its second sentence.", "wrap": True},
    {"type": "info", "text": "Info with <b>tags</b>", "is_html": True},
    {"type": "info", "text": "Info in *markdown*", "is_markdown": True},
    {"type": "tabs", "title": "Tabs title", "sections": [
        {"type": "tab", "title": "Tab title", "description": "Tab description", "sections": []}]},
    {"type": "table", "source": "rows", "height": 90, "columns": [
        {"key": "a", "title": "Column title", "units": "counts per bin", "tooltip": "Column tooltip"},
        {"key": "b", "label": "Column label", "description": "Column description",
         "choices": [{"value": "x", "label": "Cell choice"}]}]},
    {"type": "custom", "key": "data_table", "title": "Custom title",
     "options": {"source": "none", "height": 90, "placeholder": "Table placeholder",
                 "columns": [{"key": "a", "title": "Another column"}]}},
]}

#: Texts that belong to what is chosen or typed in a place the test does not open.
UNSEEN = {"Second word", "Third word"}


def _texts(node):
    """Every translatable text of *node*, as :data:`view_form.TEXT_KEYS` declares them."""
    if isinstance(node, dict):
        for key, value in node.items():
            # the options of a choice are values where labels name them, and a table's are a mapping
            shown = key in view_form.TEXT_KEYS and not (key == "options" and "labels" in node)
            if shown and isinstance(value, str):
                yield value
            elif shown and isinstance(value, list) and not isinstance(value[0], dict):
                yield from (entry[-1] if isinstance(entry, list) else entry for entry in value)
            else:
                yield from _texts(value)
    elif isinstance(node, list):
        for entry in node:
            yield from _texts(entry)


def _model():
    return SimpleNamespace(
        rate=2.5, part=0.5, cores=-1, empty="", mode="fast", word="First word", on=True, go=lambda: None,
        rows=lambda: [{"a": 1.0, "b": "x"}], none=lambda: [], note=lambda: "Text of the model")


@pytest.fixture
def marked():
    """A language in which each text of the spec stands between marks."""
    with isolated():
        i18n.add_translations("de", {text: f"«{text.strip()}»" for text in _texts(SPEC)})
        i18n.set_language("de")
        yield


def _draw(spec, model=None, monkeypatch=None, width=900.0):
    """What a form shows: the texts drawn, and every tooltip it offers (as if hovered)."""
    tips = []
    if monkeypatch is not None:
        tooltip = im_widgets.set_item_tooltip
        monkeypatch.setattr(im_widgets, "set_item_tooltip", lambda text: (tips.append(i18n.tr(text)), tooltip(text)))
        monkeypatch.setattr(im_widgets, "is_item_hovered", lambda *_args, **_flags: True)
    model, state, io, storage = model or _model(), FormState(), emtk.IO(), {}
    for _ in range(3):
        painter = RecordingPainter()
        with emtk.frame(painter, (0, 0, width, 1400), io=io, storage=storage):
            emtk.begin("form", (0, 0, width, 1400))
            draw_form(spec, model, state)
            emtk.end()
    for table in state.tables.values():
        control = getattr(table, "control", table)
        for column in control.columns:
            if column.tooltip:
                tips.append(i18n.tr(column.tooltip))
    return painter.strings, tips


def test_every_text_of_a_spec_is_drawn_translated(marked, monkeypatch):
    drawn, tips = _draw(SPEC, monkeypatch=monkeypatch)
    everything = " ".join(" ".join([*drawn, *tips]).split())
    missing, raw = [], []
    for text in sorted(set(_texts(SPEC)) - UNSEEN):
        words = view_form._plain_text(text) if "<b>" in text else text.strip().replace("*", "")
        if words not in everything:
            missing.append(text)
        elif everything.count(words) != everything.count("«" + words):
            raw.append(text)
    assert not any(text.startswith("Select the columns") for text in drawn), "the line a long text is cut to"
    assert not raw, f"drawn as they stand in the spec: {raw}"
    assert not missing, f"drawn nowhere, so not tested: {missing}"


def test_the_menu_of_a_row_is_translated(marked):
    menu = [{"label": "Menu label", "call": "go", "description": "Menu description"}]
    spec = {"sections": [{"type": "custom", "key": "data_table", "options": {
        "source": "rows", "height": 200, "columns": [{"key": "a", "title": "Column title"}], "context_menu": menu}}]}
    i18n.add_translations("de", {text: f"«{text}»" for text in _texts(menu)})
    model, state, io, storage = _model(), FormState(), emtk.IO(), {}
    model.go = lambda _record: None

    def frame():
        painter = RecordingPainter()
        with emtk.frame(painter, (0, 0, 480, 360), io=io, storage=storage):
            emtk.begin("form", (0, 0, 480, 360))
            draw_form(spec, model, state)
            emtk.end()
        io.mouse_clicked[1] = io.mouse_released[1] = False
        return painter.strings

    frame()
    control = next(iter(state.tables.values())).control
    x, y, _w, _h = control._body_box
    io.mouse_pos, io.mouse_clicked[1], io.mouse_down[1] = (x + 200.0, y + control._row_h / 2), True, True
    frame()
    io.mouse_down[1], io.mouse_released[1] = False, True
    frame()
    drawn = frame()
    assert "«Menu label»" in drawn and "Menu label" not in drawn
    left, top, width, height = next(iter(state.tables.values())).menu_panel._rows[0][1]
    io.mouse_pos = (left + width / 2, top + height / 2)
    frame()
    drawn = frame()
    assert "«Menu description»" in drawn and "Menu description" not in drawn


def test_a_number_is_read_back_with_either_spelling_of_its_suffix():
    with isolated():
        i18n.add_translations("de", {" counts": "Zählungen", " %": " Prozent"})
        for kind, value in (("float", 2.5), ("int", 3)):
            section = {"kind": kind, "suffix": " counts"}
            english = format_value(value, section)
            i18n.set_language("de")
            assert format_value(value, section) == f"{value} Zählungen", "the space is the spec's"
            assert parse_value(format_value(value, section), section) == value
            assert parse_value(english, section) == parse_value(str(value), section) == value
            i18n.set_language("en")
        i18n.set_language("de")
        assert view_form._slider_format({"suffix": " %"}, "float") == "%g Prozent"
    assert view_form._slider_format({"suffix": " %"}, "float") == "%g %%"


def test_only_the_text_of_the_spec_is_translated_and_twice_does_no_harm(marked):
    source = {"type": "info", "source": "note", "text": "Plain info"}
    model = _model()
    assert "Text of the model" in _draw({"sections": [source]}, model)[0]
    model.note = lambda: None
    assert "«Plain info»" in _draw({"sections": [source]}, model)[0], "the spec's text where the model has none"
    model.note = lambda: i18n.tr("Plain info")
    assert "«Plain info»" in _draw({"sections": [source]}, model)[0]
    ready = {"sections": [{"type": "info", "text": i18n.tr(LONG)}, {"type": "value", "kind": "float", "attr": "rate",
                          "label": i18n.tr("Value label"), "suffix": f" {i18n.tr(' counts')}"}]}
    drawn = _draw(ready)[0]
    assert "«Value label»" in drawn and "2.5 «counts»" in drawn and not any("««" in text for text in drawn)


def test_the_description_of_an_entry_in_a_menu_bar_is_translated():
    from emtk.widgets.menus import Menu, MenuBar, MenuItem

    menu = Menu("File", [MenuItem("Open", tooltip="Open a measurement")])
    bar, io, storage = MenuBar([menu]), emtk.IO(), {}
    with isolated():
        i18n.add_translations("de", {"Open a measurement": "Eine Messung öffnen"})
        i18n.set_language("de")
        for _ in range(3):
            with emtk.frame(RecordingPainter(), (0, 0, 400, 300), io=io, storage=storage) as ctx:
                bar.draw(ctx.p, 0.0, 0.0, 400.0, 20.0)
                menu.open = True
                tip = ctx.tooltip
            if menu._rows:
                x, y, w, h = menu._rows[0][1]
                io.mouse_pos = (x + w / 2, y + h / 2)
    assert tip == "Eine Messung öffnen"
