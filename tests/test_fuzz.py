"""Random input on every page of the gallery (``tests/fuzz.py``): no error, no stray coordinate, and rest afterwards.

The short form takes a few seconds; ``-m slow`` runs hundreds of times as many events, and
``python tests/fuzz.py --seconds 3600`` as many as you like.
"""
from __future__ import annotations

import importlib.util
import pathlib

import pytest

from emtk import gallery, theme
from emtk.wgpu_host import WgpuRenderer

_spec = importlib.util.spec_from_file_location("emtk_fuzz", pathlib.Path(__file__).with_name("fuzz.py"))
fuzz = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(fuzz)

PAGES = [page.title for page in gallery.Pages().pages]


@pytest.fixture(autouse=True)
def _stay_inside(monkeypatch):
    """Clicks on links open no browser (the clipboard is closed by ``conftest``), and the theme comes back."""
    import webbrowser

    for name in ("open", "open_new", "open_new_tab"):
        monkeypatch.setattr(webbrowser, name, lambda *_a, **_k: False)
    light = theme.is_light()
    yield
    theme.apply_theme("light" if light else "dark")


@pytest.fixture(scope="module")
def renderer():
    return WgpuRenderer()


@pytest.mark.parametrize("title", PAGES)
def test_random_input_breaks_no_page(title, renderer):
    for seed in (1, 2):
        fuzz.Monkey(fuzz.page_app(title), seed, renderer, scale=fuzz.SCALES[seed]).run(60).rest()


@pytest.mark.slow
@pytest.mark.skipif("not config.option.markexpr.startswith('slow')", reason="twenty minutes: ask for it with -m slow")
@pytest.mark.parametrize("title", PAGES)
def test_a_lot_of_random_input_breaks_no_page(title, renderer):
    for seed in range(100, 130):
        fuzz.Monkey(fuzz.page_app(title), seed, renderer, scale=fuzz.SCALES[seed % len(fuzz.SCALES)]).run(400).rest()
