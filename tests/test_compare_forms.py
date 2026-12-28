"""tools/compare_forms.py: what it calls worse, and that it draws a folder of specs."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

TOOL = Path(__file__).resolve().parents[1] / "tools" / "compare_forms.py"
_spec = importlib.util.spec_from_file_location("compare_forms", TOOL)
compare_forms = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(compare_forms)


def test_a_field_is_worse_when_it_is_narrower_lower_or_gone():
    before = {"form at 300": {"a": [0, 0, 80, 19], "b": [0, 21, 80, 19], "c": [0, 42, 80, 19], "d": [0, 63, 80, 19],
                              "e": [0, 84, 80, 19]}}
    after = {"form at 300": {"a": [0, 0, 60, 19], "b": [0, 42, 80, 19], "d": [0, 63, 90, 19], "e": [0, 84, 80, 19]}}
    worse, other = compare_forms.changes(before, after)
    assert worse == ["form at 300: a is 60 px wide, was 80", "form at 300: b is on another line, +21 px",
                     "form at 300: c is gone"]
    assert other == 1


def test_the_fields_of_a_folder_are_found(tmp_path):
    spec = {"sections": [{"type": "value", "attr": "size", "label": "Size", "kind": "int"}]}
    (tmp_path / "size.view.json").write_text(json.dumps(spec), encoding="utf-8")
    boxes = compare_forms.boxes([str(tmp_path)])
    assert len(boxes) == len(compare_forms.WIDTHS) and all(form["size"][2] > 0 for form in boxes.values())
    assert compare_forms.changes(boxes, boxes) == ([], 0)
