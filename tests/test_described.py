"""Every public function and class of emtk says what it does."""
from __future__ import annotations

import importlib
import inspect
import pkgutil

import pytest

import emtk

#: Ports whose functions keep the names and the meaning of the library they come from, and stand-ins for tests.
PORTS = ("emtk.implot3d", "emtk.implot_internal", "emtk.implot_demo", "emtk.cpp_compat", "emtk.gpu", "emtk.web",
         "emtk.testing_realistic")
MODULES = [m.name for m in pkgutil.walk_packages(emtk.__path__, "emtk.")
           if not any(part.startswith("_") for part in m.name.split(".")) and not m.name.startswith(PORTS)]


def _painter_protocol() -> set:
    from emtk.painter import Painter

    return {name for name in dir(Painter) if not name.startswith("_")}


def _bare(module) -> list:
    """The public functions, classes and methods of *module* without a word about them."""
    out, painter = [], _painter_protocol()
    names = getattr(module, "__all__", None) or [name for name in vars(module) if not name.startswith("_")]
    for name in names:
        thing = getattr(module, name, None)
        if getattr(thing, "__module__", None) != module.__name__:
            continue
        if inspect.isfunction(thing) and not inspect.getdoc(thing):
            out.append(name)
        if inspect.isclass(thing):
            if not thing.__doc__:
                out.append(name)
            is_painter = "Painter" in name or name == "Recorder"
            out += [f"{name}.{key}" for key, value in vars(thing).items()
                    if not key.startswith("_") and inspect.isfunction(value)
                    and not inspect.getdoc(getattr(thing, key))
                    and not (is_painter and (key in painter or key in {
                        "gradient_rect", "gradient_triangle", "image", "image_triangle", "polyline", "fill_convex",
                        "fill_triangles", "text_rotated", "set_font", "set_font_scale"}))]
    return out


@pytest.mark.parametrize("name", MODULES)
def test_public_functions_are_described(name):
    try:
        module = importlib.import_module(name)
    except ImportError as error:
        pytest.skip(f"{name} needs {error.name}")
    assert not _bare(module)


def test_a_dock_window_that_does_not_exist_is_named():
    from emtk.docking import DockManager

    dock = DockManager()
    with pytest.raises(KeyError, match="no dock window 'plots'"):
        dock.show("plots")
    with pytest.raises(KeyError, match="no split 'main'"):
        dock.set_ratio("main", 0.5)


def test_the_router_forgets_old_events():
    from emtk.router import Event, OverlayStack, Router

    router = Router(OverlayStack())
    for i in range(1000):
        router.dispatch(Event("move", float(i), 0.0))
    assert 0 < len(router.log) <= 200
