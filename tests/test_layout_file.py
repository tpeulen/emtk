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
