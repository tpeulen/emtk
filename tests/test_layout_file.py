"""The saved layout survives a program that ends, or a disk that is full, while it is written."""
from __future__ import annotations

import json
import os
import pathlib

import pytest

from emtk import docking

OLD, NEW = {"main": {"open": True}}, {"main": {"open": False}}


@pytest.mark.parametrize("broken", ["write", "replace", "value"])
def test_a_failed_save_keeps_the_old_layout_and_leaves_no_rest(tmp_path, monkeypatch, broken):
    path = tmp_path / "layout.json"
    assert docking.save_states(OLD, path)
    states = NEW

    def full(*_args, **_kw):
        raise OSError(28, "No space left on device")

    if broken == "write":
        def half(self, text, **kw):
            with open(self, "w", encoding="utf-8") as file:
                file.write(text[: len(text) // 2])
            full()

        monkeypatch.setattr(pathlib.Path, "write_text", half)
    elif broken == "replace":
        monkeypatch.setattr(os, "replace", full)
    else:
        states = {"main": object()}
    assert docking.save_states(states, path) is False
    monkeypatch.undo()
    assert docking.load_states(path) == OLD
    assert [p.name for p in tmp_path.iterdir()] == ["layout.json"]


def test_a_layout_is_replaced(tmp_path):
    path = tmp_path / "new folder" / "layout.json"
    assert docking.save_states(OLD, path) and docking.save_states(NEW, path)
    assert json.loads(path.read_text(encoding="utf-8")) == NEW


@pytest.mark.parametrize("text", ["", "{", "[1, 2]", "null", '{"main": 3}', '{"main": {"box": "x", "open": null}}', "\x00\xff"])
def test_a_spoilt_layout_file_is_a_fresh_start(tmp_path, text):
    path = tmp_path / "layout.json"
    path.write_text(text, encoding="latin-1")
    assert isinstance(docking.load_states(path), dict)
    assert isinstance(docking.load_states(path, fields=("box", "open")), dict)


JUNK = [None, "", "x", -1, 1e30, float("nan"), [], {}, [None], True, "left", {"a": 1}, [1, 2, 3, 4], [1e9, 1e9, -5, 0]]


def _manager():
    from emtk import im
    from emtk.docking import DockManager, Region, Split

    docks = DockManager(Split("h", 0.3, Region("left"), Split("v", 0.66, Region("center"), Region("bottom"))))
    for i, key in enumerate("abcde"):
        docks.add_window(key, key.upper(), lambda _box, key=key: im.text(f"inside {key}"), dock=("left", "center", "bottom")[i % 3])
    docks.add_window("f", "F", lambda _box: im.text("inside f"), box=(40.0, 60.0, 130.0, 130.0))
    return docks


def _draw(docks) -> list:
    from emtk import im
    from emtk.im_core import IO
    from emtk.testing import MetricPainter

    painter = MetricPainter()
    with im.frame(painter, (0, 0, 500, 400), io=IO(), storage={}):
        docks.draw((0, 0, 500, 400))
    return painter.strings


def _places(value, at=()):
    if at:
        yield at
    for key, inner in (value.items() if isinstance(value, dict) else enumerate(value) if isinstance(value, list) else ()):
        yield from _places(inner, (*at, key))


def test_nonsense_anywhere_in_a_layout_costs_that_part_and_not_the_window():
    """A file by an older version, or edited by hand, ended the program at every start."""
    good = _manager().state()
    for place in _places(good):
        for junk in JUNK:
            state = json.loads(json.dumps(good))
            inner = state
            for key in place[:-1]:
                inner = inner[key]
            inner[place[-1]] = junk
            docks = _manager()
            try:
                docks.restore(state)
                strings = _draw(docks)
            except Exception as error:
                raise AssertionError(f"{place} = {junk!r}: {type(error).__name__}: {error}") from error
            assert any("inside" in text for text in strings), f"{place} = {junk!r}: no window is left"
            json.dumps(docks.state())


def test_a_good_layout_is_restored_as_it_was():
    docks = _manager()
    docks.set_ratio("root", 0.45)
    docks.undock("a")
    state = docks.state()
    again = _manager()
    again.restore(state)
    assert again.state() == state
