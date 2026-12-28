"""A window that runs for days: what is no longer shown is not kept for ever, what the user set is."""
from __future__ import annotations

import gc
import tracemalloc

import numpy as np
import pytest

from emtk import im, implot, implot3d
from emtk import im_core, implot_internal
from emtk.im_core import IO
from emtk.wgpu_host import WgpuRenderer

X = np.linspace(0.0, 1.0, 20)


class Window:
    def __init__(self) -> None:
        self.renderer, self.io, self.storage = WgpuRenderer(), IO(), {}

    def draw(self, body) -> None:
        painter = self.renderer.painter(scale=1.0)
        with im.frame(painter, (0, 0, 500, 400), io=self.io, storage=self.storage):
            im.begin("w")
            body()
            im.end()
        painter.vertices()


def _plot(title: str, series: str = "s", plots=implot) -> None:
    if plots.begin_plot(title, (200, 150)):
        if plots is implot:
            plots.plot_line(series, X, X)
        else:
            plots.plot_line(series, X, X, X)
        plots.end_plot()


def test_a_button_whose_label_counts_leaves_nothing_behind(monkeypatch):
    monkeypatch.setattr(im_core, "STORE_FLOOR", 100)
    window = Window()
    for i in range(1000):
        window.draw(lambda: im.button(f"Run {i}"))
    assert len(window.storage) < 250


def test_what_an_item_remembers_is_kept(monkeypatch):
    monkeypatch.setattr(im_core, "STORE_FLOOR", 20)
    window, seen = Window(), []

    def body():
        im.get_current_context().get_storage("mine").setdefault("open", True)
        im.button(f"Run {i}")
        seen.append(im.get_current_context().get_storage("mine").get("open"))

    for i in range(100):
        window.draw(body)
    window.draw(lambda: seen.append(im.get_current_context().get_storage("mine").get("open")))
    assert seen[-1] is True


@pytest.mark.parametrize("plots", [implot, implot3d], ids=["2d", "3d"])
def test_plots_and_series_with_a_running_number_do_not_pile_up(monkeypatch, plots):
    for module in (implot_internal, implot3d):
        monkeypatch.setattr(module, "KEPT_IDLE", 40)
    monkeypatch.setattr(implot_internal.Pool, "limit", 40)
    pools = []
    real = implot_internal.Pool.trim
    monkeypatch.setattr(implot_internal.Pool, "trim", lambda self, frame: (pools.append(self), real(self, frame))[1])
    window = Window()
    for i in range(300):
        window.draw(lambda: (_plot(f"Plot {i}", plots=plots), _plot("Same", f"series {i}", plots=plots)))
    pool = pools[-1]
    assert len(pool) <= 81
    same = next(p for key, p in pool.items() if key[-1] == "Same")
    group = same.items
    kept = group.items if plots is implot else group.order
    assert len(kept) <= 81
    assert [item.index for item in kept] == list(range(len(kept)))


def test_the_zoom_of_a_hidden_plot_is_kept_and_all_shown_plots_too(monkeypatch):
    monkeypatch.setattr(implot_internal, "KEPT_IDLE", 10)
    monkeypatch.setattr(implot_internal.Pool, "limit", 10)
    window = Window()

    def zoomed():
        if implot.begin_plot("zoomed", (200, 150)):
            implot.setup_axis_limits(implot.AXIS_X1, 0.25, 0.5, implot.COND_ONCE)
            implot.plot_line("s", X, X)
            limits.append(implot.get_plot_limits())
            implot.end_plot()

    limits = []
    window.draw(zoomed)
    for i in range(8):
        window.draw(lambda: _plot(f"Other {i}"))
    window.draw(zoomed)
    assert (limits[-1].x_min, limits[-1].x_max) == (0.25, 0.5)
    for _ in range(3):                      # more plots at once than are kept idle
        window.draw(lambda: [_plot(f"Shown {k}") for k in range(30)])
    with_plots = [p for p in window.storage.values() if isinstance(p, dict) and "plots" in p]
    assert sum(key[-1].startswith("Shown") for key in with_plots[0]["plots"]) == 30


def test_a_hidden_series_stays_hidden_and_a_plot_of_many_series_is_whole(monkeypatch):
    monkeypatch.setattr(implot_internal, "KEPT_IDLE", 10)
    window, counts = Window(), []

    def body():
        if implot.begin_plot("P", (400, 300)):
            for k in range(60):
                implot.plot_line(f"s{k}", X, X * k)
                if k == 7:
                    implot_internal.gp.current_items.items[7].show = False
            counts.append(len(implot_internal.gp.current_items.items))
            implot.end_plot()

    for _ in range(5):
        window.draw(body)
    assert counts == [60] * 5


@pytest.mark.parametrize("name", ["text", "button", "plot", "series"])
def test_memory_settles(name):
    """Eight hundred frames, once the caches of the 400 different labels are full."""
    bodies = {"text": lambda i: im.text("frame %d" % (i % 400)), "button": lambda i: im.button("Run %d" % (i % 400)),
              "plot": lambda i: _plot("P"), "series": lambda i: _plot("P", "s%d" % (i % 400))}
    window = Window()
    for i in range(1200):
        window.draw(lambda: bodies[name](i))
    gc.collect()
    tracemalloc.start()
    try:
        for i in range(1200, 1300):
            window.draw(lambda: bodies[name](i))
        gc.collect()
        before = tracemalloc.get_traced_memory()[0]
        for i in range(1300, 2100):
            window.draw(lambda: bodies[name](i))
        gc.collect()
        grown = tracemalloc.get_traced_memory()[0] - before
    finally:
        tracemalloc.stop()
    assert grown < 400_000, f"{grown / 800:.0f} bytes a frame"
