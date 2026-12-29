"""How a form uses its room: button rows that end, fields that start at one line, single buttons
that can be switched off from the spec."""

from __future__ import annotations

import logging

import pytest

import emtk
from emtk import view_form
from emtk.testing import RecordingPainter
from emtk.view_form import FormState, draw_sections


class Model:
    tau = 1.0
    long_name = 2.0
    offset = 0.0
    mode = "auto"
    ready = False

    def __init__(self):
        self.pressed = []

    def has_rows(self):
        return self.ready

    def __getattr__(self, name):
        if name.startswith("go"):
            return lambda: self.pressed.append(name)
        raise AttributeError(name)


def _draw(sections, model=None, width=400.0, frames=2):
    model, state, io, storage = model or Model(), FormState(), emtk.IO(), {}
    for _ in range(frames):
        painter = RecordingPainter()
        with emtk.frame(painter, (0, 0, width, 600), io=io, storage=storage):
            emtk.begin("w", (0, 0, width, 600))
            draw_sections(sections, model, state)
            emtk.end()
    return painter, state


def _buttons(*labels, **row):
    return {"type": "button_row", "buttons": [{"label": t, "action": f"go_{i}"} for i, t in enumerate(labels)], **row}


def test_a_button_row_does_not_stretch_across_a_wide_window():
    most = view_form.BUTTON_MAX_CHARS * RecordingPainter.GLYPH_W
    _p, state = _draw([_buttons("Run", "Reset")], width=1200.0)
    for name in ("go_0", "go_1"):
        assert state.rects[name][2] == pytest.approx(most)
    # in a panel the row ends where the fields end
    _p, state = _draw([_buttons("Run", "Reset")], width=300.0)
    x, _y, w, _h = state.rects["go_1"]
    assert x + w == pytest.approx(300.0, abs=1.0)


def test_a_row_given_exactly_its_own_width_draws_every_button_at_its_width(monkeypatch):
    """73.8125 + 73.5208333 + 104.7708333 is more than the same sum taken in another order, by one
    last digit: each of the three buttons was then as wide as the row, and the third was cut."""
    natural = {"HMM Matrix": 73.8125, "Dwell Times": 73.52083333333333, "FRET Distributions": 104.77083333333333}
    monkeypatch.setattr(view_form, "_button_natural", lambda label: natural[label])
    row, state = _buttons(*natural), FormState()
    with emtk.frame(RecordingPainter(), (0, 0, 800, 100)):
        gaps = emtk.get_style().item_inner_spacing[0] * 2
        for last_digit in (0.0, 5e-14):
            view_form._draw_buttons(row, Model(), state, sum(natural.values()) + gaps - last_digit)
            assert [state.rects[f"go_{i}"][2] for i in range(3)] == pytest.approx(list(natural.values()), abs=0.01)


def test_a_long_label_still_shows_whole_and_a_row_can_ask_for_the_width():
    label = "Export every selected measurement as one table"
    _p, state = _draw([_buttons(label)], width=1200.0)
    assert state.rects["go_0"][2] >= len(label) * RecordingPainter.GLYPH_W
    for asked in ({"stretch": True}, {"weight": 1}, {"width": 900}):
        _p, state = _draw([_buttons("Run", "Reset", **asked)], width=1200.0)
        x, _y, w, _h = state.rects["go_1"]
        assert x + w >= 899.0, asked


@pytest.mark.parametrize("gate, model_says", [("ready", {"ready": True}), ("has_rows", {"ready": True}),
                                              ({"attr": "mode", "equals": "manual"}, {"mode": "manual"})])
def test_the_spec_switches_one_button_off(gate, model_says):
    row = _buttons("Run", "Remove")
    row["buttons"][1]["enabled_when"] = gate

    def click(model):
        state, io, storage = FormState(), emtk.IO(), {}

        def frame():
            with emtk.frame(RecordingPainter(), (0, 0, 400, 300), io=io, storage=storage):
                emtk.begin("w", (0, 0, 400, 300))
                draw_sections([row], model, state)
                emtk.end()

        frame()
        for name in ("go_0", "go_1"):
            x, y, w, h = state.rects[name]
            io.mouse_pos = io.mouse_clicked_pos[0] = (x + w / 2, y + h / 2)
            io.mouse_down[0] = io.mouse_clicked[0] = True
            frame()
            io.mouse_down[0] = io.mouse_clicked[0] = False
            io.mouse_released[0] = True
            frame()
            io.mouse_released[0] = False
        return model.pressed

    model = Model()
    assert click(model) == ["go_0"]
    for name, value in model_says.items():
        setattr(model, name, value)
    model.pressed.clear()
    assert click(model) == ["go_0", "go_1"]


def test_both_the_model_and_the_spec_can_say_no():
    model = Model()
    model.enabled = lambda name: name != "tau"
    model.ready = True
    assert not view_form._enabled(model, "tau", {"enabled_when": "ready"})
    model.enabled = lambda name: True
    assert view_form._enabled(model, "tau", {"enabled_when": "ready"})
    model.ready = False
    assert not view_form._enabled(model, "tau", {"enabled_when": "ready"})


def test_a_condition_that_does_not_exist_is_reported_once(caplog):
    view_form._say_once.cache_clear()
    model = Model()
    with caplog.at_level(logging.WARNING, logger="emtk"):
        for _ in range(5):
            assert view_form._enabled(model, "tau", {"enabled_when": "raedy"})
    assert len(caplog.records) == 1 and "raedy" in caplog.text


def _panel(title, *fields, **more):
    return {"type": "panel", "title": title, "sections": [
        {"type": "value", "attr": attr, "label": label, "kind": "float"} for attr, label in fields], **more}


def test_fields_of_stacked_panels_start_at_the_same_place():
    sections = [_panel("Decay", ("tau", "τ")), _panel("Instrument", ("long_name", "Background rate"), ("offset", "Shift"))]
    _p, state = _draw(sections)
    lefts = {state.rects[name][0] for name in ("tau", "long_name", "offset")}
    assert len(lefts) == 1, lefts


def test_one_long_label_does_not_push_all_fields_away():
    sections = [_panel("Decay", ("tau", "τ")),
                _panel("Instrument", ("long_name", "Background count rate of the green detector"))]
    _p, state = _draw(sections)
    assert state.rects["tau"][0] < 60.0


@pytest.mark.parametrize("style", ["spin", "", "slider"])
@pytest.mark.parametrize("bounds, longest", [((0.0, 1.1), "1.1000"), ((None, None), "-1000.0000")])
def test_aligning_leaves_a_number_the_room_for_its_digits(style, bounds, longest):
    number = {"type": "value", "kind": "float", "decimals": 4, "style": style,
              "minimum": bounds[0], "maximum": bounds[1]}
    pair = {"type": "panel", "title": "Points", "n_col": 2, "sections": [
        dict(number, attr="tau", label="g1"), dict(number, attr="offset", label="s1")]}
    other = _panel("Cursor", ("long_name", "Radius of g"), ("mode", "Radius of s"), n_col=2)
    aligned = 0
    for width in range(150, 640, 6):
        (_p, alone), (_q, both) = _draw([pair], width=float(width)), _draw([pair, other], width=float(width))
        names = ("tau.edit", "offset.edit") if style == "slider" else ("tau", "offset")
        aligned += both.rects[names[0]][0] > alone.rects[names[0]][0]
        for name in names:
            need = len(longest) * 7.0 + 8.0
            assert both.rects[name][2] >= min(alone.rects[name][2], need) - 0.5, (width, name)
    assert aligned > 20, "in a wide window the fields still start at the same place"


def test_a_switch_beside_a_number_stays_on_its_line():
    """A column that holds switches and a number needs the room of one of them, not of both."""
    def number(name, label):
        return {"type": "value", "kind": "float", "decimals": 3, "attr": name, "label": label}

    fit = {"type": "panel", "title": "Fit", "n_col": 2, "sections": [
        number("tau", "τ (ns)"), {"type": "toggle", "attr": "fix_tau", "label": "fix τ"},
        number("l1", "l1"), number("l2", "l2"),
        {"type": "toggle", "attr": "sum", "label": "2I* (P+2S)"},
        {"type": "toggle", "attr": "scatter", "label": "BIFL scatter"}]}
    rects = _draw([fit], width=350.0)[1].rects
    assert rects["tau"][1] == rects["fix_tau"][1] and rects["l1"][1] == rects["l2"][1]


def test_aligning_never_wraps_a_line_or_leaves_the_window():
    wide = _panel("Two to a line", ("tau", "τ"), ("offset", "Δ"), n_col=2)
    other = _panel("Instrument", ("long_name", "Background rate"))
    for width in range(90, 420, 15):
        _p, alone = _draw([wide], width=float(width))
        _p, both = _draw([wide, other], width=float(width))
        same_line = alone.rects["tau"][1] == alone.rects["offset"][1]
        assert (both.rects["tau"][1] == both.rects["offset"][1]) == same_line, width
        for name in ("tau", "offset", "long_name"):
            x, _y, w, _h = both.rects[name]
            assert x + w <= width + 1.0 or width < 120, (width, name)
