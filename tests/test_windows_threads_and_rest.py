"""Windows come, go and draw side by side; what is not touched comes to rest."""
from __future__ import annotations

import gc
import random
import sys
import threading
import weakref

import numpy as np
import pytest

from emtk import gallery, im
from emtk.app import ImApp
from emtk.im_core import IO

pytest.importorskip("wgpu")
from emtk.wgpu_host import WgpuRenderer, default_device  # noqa: E402

SIZE = (500, 360)


@pytest.fixture(scope="module")
def device():
    try:
        return default_device()
    except Exception as error:  # noqa: BLE001 - whatever the machine lacks
        pytest.skip(f"no graphics device: {error}")


def _window(gui, size=(200, 100)):
    pytest.importorskip("rendercanvas")
    from emtk.native import NativeHost

    return NativeHost(ImApp(gui), size=size, backend="offscreen")


def _pictures(out: dict) -> None:
    renderer = WgpuRenderer()
    for page in gallery.Pages().pages:
        storage, io = {}, IO()
        for _ in range(2):
            painter = renderer.painter(scale=1.0)
            with im.frame(painter, (0, 0, *SIZE), io=io, storage=storage):
                page.draw((0, 0, *SIZE))
        out[page.title] = renderer.grab(painter, *SIZE)


def test_threads_that_draw_at_the_same_time_draw_what_one_draws(device):
    alone: dict = {}
    _pictures(alone)
    together = [{} for _ in range(3)]
    threads = [threading.Thread(target=_pictures, args=(out,)) for out in together]
    interval = sys.getswitchinterval()
    sys.setswitchinterval(1e-5)                      # the threads take turns inside every widget
    try:
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
    finally:
        sys.setswitchinterval(interval)
    for out in together:
        assert out.keys() == alone.keys()
        for title, picture in alone.items():
            assert np.array_equal(out[title], picture), title


def test_a_job_may_go_on_after_its_window_was_closed(device):
    state, stop, errors = {"rows": []}, threading.Event(), []
    window = _window(lambda: [im.text(str(row)) for row in state["rows"]])

    def job():
        n = 0
        try:
            while not stop.is_set():
                n += 1
                state["rows"] = list(range(n % 7))
                window.canvas.request_draw()
        except Exception as error:  # noqa: BLE001 - told by the test
            errors.append(error)

    thread = threading.Thread(target=job)
    thread.start()
    try:
        for _ in range(5):
            window.draw_frame()
        window.canvas.close()
    finally:
        stop.set()
        thread.join()
    assert not errors


def test_closed_windows_are_freed_with_everything_on_the_device(device):
    import wgpu

    def open_and_close(n: int) -> list:
        refs = []
        for _ in range(n):
            window = _window(lambda: im.text("x"))
            window.draw_frame()
            window.canvas.close()
            refs.append(weakref.ref(window))
        del window
        gc.collect()
        return refs

    def objects() -> dict:
        found = wgpu.diagnostics.object_counts.get_dict()
        return {name: entry["count"] for name, entry in found.items() if entry.get("count") and name != "total"}

    open_and_close(3)
    before = objects()
    assert not any(ref() for ref in open_and_close(15))
    after = objects()
    assert all(after[name] <= before.get(name, 0) + 1 for name in after), (before, after)


@pytest.mark.parametrize("size, scale", [((640, 480), 1.0), ((641.3, 477.7), 1.25), ((333.3, 211.1), 1.5), ((90, 700), 2.0),
                                         ((1200.5, 90.5), 3.0)])
def test_every_page_comes_to_rest(size, scale):
    """A window that asks for another frame for ever takes a processor core and the battery."""
    renderer = WgpuRenderer()
    for page in gallery.Pages().pages:
        app = ImApp(lambda page=page: page.draw((0.0, 0.0, *size)))
        assert _frames_until_rest(renderer, app, size, scale) <= 5, page.title


def test_a_dialog_comes_to_rest_at_any_place_and_size():
    """Half pixels once moved a dialog to and fro between two places."""
    from emtk.dialog_window import DialogWindow

    renderer, rng = WgpuRenderer(), random.Random(3)
    for _ in range(40):
        size, scale = (rng.uniform(150, 1400), rng.uniform(100, 900)), rng.choice((1.0, 1.25, 1.5, 1.75, 2.0, 3.0))
        dialog = DialogWindow("Title", size=(rng.uniform(60, 900), rng.uniform(40, 700)), fit_height=rng.random() < 0.5)
        dialog.show()
        text = "word " * rng.randrange(1, 200)

        def draw(ctx):
            dialog.begin(ctx.box)
            im.text_wrapped(text)
            im.button("OK")
            dialog.end()
            return True

        app = ImApp(lambda: im.get_current_context().add_overlay("dialog", draw))
        assert _frames_until_rest(renderer, app, size, scale) <= 5, (size, scale)


def _frames_until_rest(renderer, app, size, scale) -> int:
    for frame in range(1, 40):
        app.draw(renderer.painter(scale=scale), 0.0, 0.0, *size)
        if not app.animating():
            return frame
    return frame
