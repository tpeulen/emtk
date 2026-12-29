"""Shared fixtures: English texts, the plain look, no system clipboard."""
from __future__ import annotations

import os

import pytest

# The `slow` mark fences the tests that bake, benchmark or otherwise take
# minutes: a fast batch is `-m 'not slow'`, the full suite runs everything.
def pytest_configure(config):
    config.addinivalue_line("markers", "slow: minutes-long; excluded by `-m 'not slow'`")


# The suite asserts English text: the language a test run starts in must not
# depend on the machine's locale or an EMTK_LANG left in the shell.
from emtk import i18n as _i18n

_i18n.set_language("en")


#: The theme the tests run in, unless the command line names another in ``$EMTK_THEME``. Positions
#: and pictures are written down for the plain look; ``tests/test_theme.py``,
#: ``tests/test_boxes.py`` and the gallery draw the others.
_LOOK = os.environ.setdefault("EMTK_THEME", "classic_dark")
from emtk import theme as _theme

_theme.apply_theme(_LOOK)


@pytest.fixture(autouse=True)
def _the_look_stays():
    """A test that puts on another theme, or registers one, leaves the next test the usual one."""
    known = dict(_theme.THEMES)
    yield
    _theme.THEMES.clear()
    _theme.THEMES.update(known)
    if _theme.current_theme() != _LOOK:
        _theme.apply_theme(_LOOK)


@pytest.fixture(autouse=True)
def _no_system_clipboard(monkeypatch):
    """No test reaches the real clipboard: a copy in a text-field test would
    otherwise pbcopy over whatever the person running the suite had copied.
    What is copied stays in process (``emtk.clipboard.last_copied``), and a
    test that wants the command path patches ``commands`` itself. The same
    holds for pictures: the toolbar of a plot copies one."""
    from emtk import clipboard

    monkeypatch.setattr(clipboard, "commands", lambda: [])
    monkeypatch.setattr(clipboard, "paste_commands", lambda: [])
    monkeypatch.setattr(clipboard, "image_commands", lambda path: [])
    monkeypatch.setattr(clipboard, "_received", None)
    # A host built by an earlier test (Tk) routes the clipboard through
    # itself for good; each test starts without one.
    monkeypatch.setattr(clipboard, "_hook", None)
    monkeypatch.setattr(clipboard, "_paste_hook", None)
    monkeypatch.setattr(clipboard, "_image_hook", None)
