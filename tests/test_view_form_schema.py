"""The form dialect declares every section key its renderers consume."""

import ast
from pathlib import Path

from emtk import view_form


def test_every_literal_renderer_key_is_declared():
    """Adding a read without its dialect entry must fail close to the owner."""
    package = Path(view_form.__file__).parent
    declared = view_form.COMMON_KEYS | frozenset().union(*view_form.SECTION_KEYS.values())
    read = set()
    for file in ("view_form.py", "widgets/view_spec.py"):
        for node in ast.walk(ast.parse((package / file).read_text())):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                owner = node.func.value
                if (
                    isinstance(owner, ast.Name)
                    and owner.id == "section"
                    and node.func.attr == "get"
                    and node.args
                    and isinstance(node.args[0], ast.Constant)
                    and isinstance(node.args[0].value, str)
                ):
                    read.add(node.args[0].value)
            elif (
                isinstance(node, ast.Subscript)
                and isinstance(node.value, ast.Name)
                and node.value.id == "section"
                and isinstance(node.slice, ast.Constant)
                and isinstance(node.slice.value, str)
            ):
                read.add(node.slice.value)
    assert read <= declared, f"undeclared renderer keys: {sorted(read - declared)}"


def test_type_specific_controls_do_not_make_typos_universally_valid():
    """Declarations remain scoped to their reader rather than all section types."""
    assert "kind" in view_form.SECTION_KEYS["value"]
    assert "kind" not in view_form.COMMON_KEYS | view_form.SECTION_KEYS["choice"]
    assert "n_col" not in view_form.COMMON_KEYS | view_form.SECTION_KEYS["info"]
    assert "rebuild_on_change" not in view_form.COMMON_KEYS | view_form.SECTION_KEYS["value"]
    assert "special_text" in view_form.SECTION_KEYS["value"]
    assert "lines" in view_form.SECTION_KEYS["value"]
    assert "columns_source" in view_form.SECTION_KEYS["table"]


def test_a_key_that_nothing_reads_is_named():
    """A form ignores an unknown key: ``enabled_when`` on a button did nothing for months and said nothing."""
    spec = {"title": "T", "sections": [
        {"type": "panel", "title": "P", "sections": [
            {"type": "value", "attr": "x", "minimun": 0},
            {"type": "button_row", "buttons": [{"label": "Go", "action": "go", "enable_when": "ready"}]},
            {"type": "data_table", "source": "rows", "columns": [{"key": "a", "titel": "A"}],
             "context_menu": [{"label": "Copy", "call": "copy", "tooltip": "Copy the row"}]}]},
        {"type": "custom", "key": "t", "options": {"columns": [{"key": "a"}, {"key": "b", "wdth": 40}]}},
        {"type": "sldier", "attr": "y"}]}
    assert view_form.unread_keys(spec) == [
        "sections[0] panel.sections[0] value: nothing reads 'minimun'; is it 'minimum'?",
        "sections[0] panel.sections[1] button_row.buttons[0]: nothing reads 'enable_when'; is it 'enabled_when'?",
        "sections[0] panel.sections[2] data_table.columns[0]: nothing reads 'titel'; is it 'title'?",
        "sections[0] panel.sections[2] data_table.context_menu[0]: nothing reads 'tooltip'",
        "sections[1] custom.options.columns[1]: nothing reads 'wdth'; is it 'width'?",
        "sections[2] sldier: unknown section type",
    ]


def test_an_application_names_the_keys_it_reads_itself():
    spec = [{"type": "dock_area", "layout": 1}, {"type": "value", "attr": "x", "dock": "left"},
            {"type": "table", "columns": [{"key": "a", "advanced": True}]}]
    assert len(view_form.unread_keys(spec)) == 3
    assert view_form.unread_keys(spec, {"dock_area": {"layout"}, "*": {"dock"}, "columns": {"advanced"}}) == []


def test_every_key_read_from_an_item_is_declared():
    """The readers of buttons, columns and menu entries, against :data:`emtk.view_form.ITEM_KEYS`."""
    package = Path(view_form.__file__).parent
    readers = {"buttons": ("view_form.py", "item", ("_button_label", "_button_role", "_draw_buttons")),
               "columns": ("widgets/data_table.py", "spec", ("from_spec",)),
               "context_menu": ("widgets/table_menu.py", "spec", ("_entries",))}
    for name, (file, variable, functions) in readers.items():
        read = set()
        for function in ast.walk(ast.parse((package / file).read_text(encoding="utf-8"))):
            if not isinstance(function, ast.FunctionDef) or function.name not in functions:
                continue
            for node in ast.walk(function):
                key = None
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "get" and node.args:
                    owner, key = node.func.value, node.args[0]
                elif isinstance(node, ast.Subscript):
                    owner, key = node.value, node.slice
                if isinstance(key, ast.Constant) and isinstance(key.value, str) and isinstance(owner, ast.Name) \
                        and owner.id == variable:
                    read.add(key.value)
        assert len(read) > 3, f"{name}: the reader was not found"
        assert read <= view_form.ITEM_KEYS[name], f"{name}: undeclared {sorted(read - view_form.ITEM_KEYS[name])}"


def test_a_table_may_be_called_a_data_table_and_an_unknown_type_is_said_once(caplog):
    """Both were drawn as nothing, without a word."""
    from emtk import im
    from emtk.im_core import IO
    from emtk.testing import MetricPainter

    class Model:
        def rows(self):
            return [{"a": "first cell"}]

    spec = {"sections": [{"type": "data_table", "source": "rows", "columns": [{"key": "a", "title": "Head"}]},
                         {"type": "sldier", "attr": "gain"}]}
    io, storage, state = IO(), {}, view_form.FormState()
    for _ in range(3):
        painter = MetricPainter()
        with im.frame(painter, (0, 0, 300, 200), io=io, storage=storage):
            im.begin("w")
            view_form.draw_form(spec, Model(), state)
            im.end()
    assert "Head" in painter.strings
    assert "first cell" in painter.strings
    assert caplog.text.count("'sldier' (gain) is not known") == 1
