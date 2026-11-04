"""A radio choice greys the options the model says are not available; their tooltip says why."""

from __future__ import annotations

from emtk.testing import Driver
from emtk.view_form import FormState, draw_sections


class Model:
    def __init__(self):
        self.source = "auto"

    def source_choices(self):
        return [("auto", "Auto"), ("dye", "Reference dye"), ("water", "IRF measurement")]

    def source_enabled(self):
        return [True, True, False]

    def source_notes(self):
        return ["The best there is.", "A dye of known lifetime.", "No IRF measurement loaded."]


SECTIONS = [{"type": "choice", "attr": "source", "label": "IRF from", "style": "radio_list",
             "options_source": "source_choices", "enabled_source": "source_enabled",
             "descriptions_source": "source_notes"}]


def _app(model, state):
    from emtk.app import ImApp

    return ImApp(lambda: draw_sections(SECTIONS, model, state))


def test_a_disabled_option_is_not_taken_and_an_enabled_one_is():
    model, state = Model(), FormState()
    drv = Driver(_app(model, state), (400, 200))
    drv.draw(2)
    drv.click("IRF measurement")
    drv.draw(2)
    assert model.source == "auto", "a greyed option cannot be picked"
    drv.click("Reference dye")
    drv.draw(2)
    assert model.source == "dye"


def test_each_option_gets_its_tooltip_from_the_model_also_when_greyed():
    from emtk import im_widgets

    tips, buttons, greyed = [], [], []
    real_tip, real_radio = im_widgets.set_item_tooltip, im_widgets.radio_button

    def tip(text, *a, **k):
        tips.append((len(buttons), text))
        return real_tip(text, *a, **k)

    def radio(label, *a, **k):
        from emtk.im_core import get_current_context

        buttons.append(label)
        from emtk.im_core import ItemFlags

        greyed.append(bool(get_current_context().item_flags & ItemFlags.DISABLED))
        return real_radio(label, *a, **k)

    im_widgets.set_item_tooltip, im_widgets.radio_button = tip, radio
    try:
        model, state = Model(), FormState()
        Driver(_app(model, state), (400, 200)).draw(1)
    finally:
        im_widgets.set_item_tooltip, im_widgets.radio_button = real_tip, real_radio
    assert greyed[:3] == [False, False, True]
    assert (3, "No IRF measurement loaded.") in tips and (2, "A dye of known lifetime.") in tips


def test_stacked_options_line_up_under_the_first_not_under_the_label():
    """A labelled ``radio_list``: every option starts in the field column."""
    model, state = Model(), FormState()
    drv = Driver(_app(model, state), (400, 200))
    drv.draw(2)
    xs = [state.rects[f"source.{i}"][0] for i in range(3)]
    assert xs[1] == xs[0] and xs[2] == xs[0], xs
