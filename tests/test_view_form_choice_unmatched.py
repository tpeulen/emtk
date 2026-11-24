"""A choice whose value is none of its options shows the first one -- and picking that one
sets it (a settings file naming a device that is not attached must not lock the chooser)."""

from __future__ import annotations

from emtk import view_form
from emtk.testing import Driver
from emtk.view_form import FormState, draw_sections


class Model:
    def __init__(self):
        self.device = "picoquant:1032692"     # named by a settings file, not attached
        self.calls = []

    def device_options(self):
        return [("picoquant:0000000", "MultiHarp 150"), ("bh:1", "SPC-150")]

    def device_chosen(self, value=None):
        self.calls.append(value)


SECTIONS = [{"type": "choice", "attr": "device", "label": "Device",
             "options_source": "device_options", "call": "device_chosen"}]
RADIO = [dict(SECTIONS[0], style="radio")]


def _app(sections, model, state):
    from emtk.app import ImApp

    return ImApp(lambda: draw_sections(sections, model, state))


def test_picking_the_shown_first_option_commits_it(monkeypatch):
    model, state = Model(), FormState()
    drv = Driver(_app(SECTIONS, model, state), (400, 200))
    drv.draw(2)
    picks = iter([0])                       # the user picks the first (shown) option once
    monkeypatch.setattr(view_form._overlays, "take_choice", lambda key: next(picks, None))
    drv.draw(2)
    assert model.device == "picoquant:0000000"
    assert model.calls == ["picoquant:0000000"]


def test_a_matched_value_is_not_recommitted(monkeypatch):
    model, state = Model(), FormState()
    model.device = "picoquant:0000000"
    drv = Driver(_app(SECTIONS, model, state), (400, 200))
    monkeypatch.setattr(view_form._overlays, "take_choice", lambda key: 0)
    drv.draw(2)
    assert model.calls == []


def test_radio_with_an_unmatched_value_selects_nothing_and_takes_a_click():
    model, state = Model(), FormState()
    drv = Driver(_app(RADIO, model, state), (400, 200))
    drv.draw(2)
    drv.click("MultiHarp 150")
    drv.draw(2)
    assert model.device == "picoquant:0000000"
