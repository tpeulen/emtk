"""A mistake in a view.json is named with its section and key; a table that stays empty says why."""
from __future__ import annotations

import pytest

from emtk import im, view_form
from emtk.im_core import IO
from emtk.testing import MetricPainter


class Model:
    gain = 1.5
    mode = "a"
    on = True

    def rows(self):
        return [{"a": 1}]

    def broken(self):
        raise RuntimeError("the file is gone")


def _draw(*sections, frames=1):
    io, storage, state = IO(), {}, view_form.FormState()
    for _ in range(frames):
        painter = MetricPainter()
        with im.frame(painter, (0, 0, 300, 200), io=io, storage=storage):
            im.begin("w")
            view_form.draw_form({"sections": list(sections)}, Model(), state)
            im.end()
    return painter


GAIN = {"type": "value", "attr": "gain"}
MODE = {"type": "choice", "attr": "mode", "choices": ["a", "b"]}
ROWS = {"type": "table", "source": "rows", "columns": [{"key": "a"}]}


@pytest.mark.parametrize("section, message", [
    ({**GAIN, "width": "wide"}, r"value 'gain': 'width' must be a number, not 'wide'"),
    ({**GAIN, "min_width": [40]}, r"value 'gain': 'min_width' must be a number, not \[40\]"),
    ({**GAIN, "weight": float("nan")}, r"value 'gain': 'weight' must be a finite number"),
    ({**GAIN, "min_chars": "x"}, r"value 'gain': 'min_chars' must be a number"),
    ({**GAIN, "hidden_when": "mode"}, r"value 'gain': 'hidden_when' must be a condition like"),
    ({**GAIN, "tooltip_source": 3}, r"value 'gain': 'tooltip_source' must be a text, not 3"),
    ({**MODE, "choices": "a, b"}, r"choice 'mode': 'choices' must be a list, not 'a, b'"),
    ({"type": "button_row", "buttons": ["Run"]}, r"'button_row' section: 'buttons' must be a list of objects, not \['Run'\]"),
    ({"type": "panel", "title": "Setup", "n_col": "two", "sections": [GAIN]}, r"panel 'Setup': 'n_col' must be a number, not 'two'"),
    ({"type": "tabs", "title": "Pages", "sections": 5}, r"tabs 'Pages': 'sections' must be a list of pages"),
    ({**ROWS, "height": "tall"}, r"table 'rows': 'height' must be a number, not 'tall'"),
    ({**ROWS, "columns": [{"key": "a", "width": "wide"}]}, r"entry 'a': 'width' must be a number, not 'wide'"),
])
def test_the_error_names_the_section_and_the_key(section, message):
    with pytest.raises(ValueError, match=message):
        _draw(section)


def test_choices_without_a_label_show_their_value():
    assert "b" in "".join(_draw({**MODE, "labels": ["first"], "style": "radio"}).strings)


def test_a_table_whose_source_raises_says_so_once(caplog):
    painter = _draw({**ROWS, "source": "broken"}, {**GAIN, "label": "Gain"}, frames=5)
    assert any("Gain" in text for text in painter.strings), "the rest of the form is there"
    assert caplog.text.count("table 'broken' is empty: broken raised") == 1
    assert "the file is gone" in caplog.text
