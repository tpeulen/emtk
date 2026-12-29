"""The enums of Qt become numbers with every binding: PySide6 and PyQt6 give an ``enum.Flag``, which
``int()`` refuses. No Qt is needed here; stand-ins take its place."""
from __future__ import annotations

import enum
import pathlib
import re
from types import SimpleNamespace

import pytest

import emtk
from emtk.events import (CONTROL_MODIFIER, LEFT_BUTTON, MIDDLE_BUTTON, SHIFT_MODIFIER, flag_value)

KEYPAD = 0x20000000


class KeyboardModifier(enum.Flag):
    """As PySide6 spells it."""

    NoModifier = 0
    ShiftModifier = SHIFT_MODIFIER
    ControlModifier = CONTROL_MODIFIER
    KeypadModifier = KEYPAD


class MouseButton(enum.Flag):
    LeftButton = LEFT_BUTTON
    MiddleButton = MIDDLE_BUTTON


class OldFlags:
    """As PyQt5 and PySide2 spell them: a class that has a number and no ``value``."""

    def __init__(self, number: int) -> None:
        self.number = number

    def __int__(self) -> int:
        return self.number


def test_the_stand_in_refuses_int_as_the_binding_does():
    with pytest.raises(TypeError):
        int(KeyboardModifier.ShiftModifier)


@pytest.mark.parametrize("flag, number", [
    (KeyboardModifier.NoModifier, 0),
    (KeyboardModifier.ShiftModifier | KeyboardModifier.ControlModifier, SHIFT_MODIFIER | CONTROL_MODIFIER),
    (MouseButton.LeftButton | MouseButton.MiddleButton, LEFT_BUTTON | MIDDLE_BUTTON),
    (enum.IntEnum("Key", {"Tab": 0x01000001}).Tab, 0x01000001),
    (OldFlags(SHIFT_MODIFIER), SHIFT_MODIFIER),
    (7, 7),
])
def test_an_enum_of_every_binding_has_its_number(flag, number):
    assert flag_value(flag) == number and type(flag_value(flag)) is int


@pytest.mark.parametrize("wrap", [lambda flag: flag, lambda flag: OldFlags(flag.value)])
def test_the_qt_host_reads_the_modifiers_of_every_binding(wrap):
    from emtk.qt_host import _mods

    held = wrap(KeyboardModifier.ShiftModifier | KeyboardModifier.KeypadModifier)
    assert _mods(SimpleNamespace(modifiers=lambda: held)) == SHIFT_MODIFIER, "the keypad is no modifier"


@pytest.mark.parametrize("module", ["qt_host.py", "qt_painter.py", "wgpu_host.py"])
def test_no_enum_of_qt_goes_through_int(module):
    source = (pathlib.Path(emtk.__file__).parent / module).read_text(encoding="utf-8")
    wrong = re.compile(r"\bint\((?:event\.(?:modifiers|buttons?|key)\(|QtCore\.Qt\.|self\._p\.\w+\()")
    assert not wrong.findall(source)
