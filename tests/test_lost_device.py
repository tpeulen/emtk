"""The graphics device goes away (a driver reset, a laptop taken from its dock): the windows go on."""
from __future__ import annotations

import numpy as np
import pytest

from emtk import im, wgpu_host
from emtk.app import ImApp
from emtk.im_core import IO

pytest.importorskip("wgpu")


@pytest.fixture(autouse=True)
def own_device(monkeypatch):
    """A shared device of this test's own: the others go on with theirs."""
    monkeypatch.setattr(wgpu_host, "_DEVICE", None)
    try:
        wgpu_host.default_device()
    except Exception as error:  # noqa: BLE001 - whatever the machine lacks
        pytest.skip(f"no graphics device: {error}")


def _picture(renderer) -> np.ndarray:
    painter = renderer.painter(scale=1.0)
    with im.frame(painter, (0, 0, 160, 80), io=IO(), storage={}):
        im.begin("w")
        im.text("still here")
        im.button("Go")
        im.end()
    return renderer.grab(painter, 160, 80)


def test_a_renderer_draws_the_same_picture_with_a_new_device():
    renderer = wgpu_host.WgpuRenderer()
    before, old = _picture(renderer), renderer.device
    old.destroy()
    after = _picture(renderer)
    assert np.array_equal(before, after)
    assert renderer.device is not old
    assert renderer.device is wgpu_host.default_device(), "the next window must not get the lost one"
    assert np.array_equal(before, _picture(wgpu_host.WgpuRenderer()))


def test_a_renderer_with_a_device_of_the_program_leaves_it_to_the_program():
    renderer = wgpu_host.WgpuRenderer(device=wgpu_host.default_device())
    _picture(renderer)
    renderer.device.destroy()
    with pytest.raises(Exception, match="(?i)lost"):
        _picture(renderer)


def test_a_program_that_asks_each_time_gets_a_device_that_works():
    """A viewer that computes on the shared device asks before each picture; no renderer has failed yet."""
    old = wgpu_host.default_device()
    assert not wgpu_host.is_lost(old) and wgpu_host.default_device() is old
    old.destroy()
    assert wgpu_host.is_lost(old)
    new = wgpu_host.default_device()
    assert new is not old and not wgpu_host.is_lost(new)
    assert wgpu_host.default_device() is new and wgpu_host.replace_device(old) is new


def test_an_error_that_is_not_a_loss_keeps_the_device():
    class Full:
        def create_buffer(self, **_kw):
            raise RuntimeError("Validation Error: Not enough memory left")

    assert not wgpu_host.is_lost(Full())


@pytest.mark.parametrize("offered, refused, asked", [
    ({"timestamp-query", "shader-f16"}, False, [["timestamp-query"]]),
    ({"timestamp-query"}, True, [["timestamp-query"], None]),
    ({"shader-f16"}, False, [None])], ids=["offered", "offered but refused", "not there"])
def test_time_stamps_are_asked_for_and_never_needed(offered, refused, asked):
    calls = []

    class Adapter:
        features = offered

        def request_device_sync(self, required_features=None):
            calls.append(required_features)
            if required_features and refused:
                raise RuntimeError("unsupported features")
            return "device"

    assert wgpu_host._request_device(Adapter()) == "device"
    assert calls == asked


def test_the_shared_device_has_time_stamps_where_the_adapter_has_them():
    device = wgpu_host.default_device()
    for name in wgpu_host.OPTIONAL_FEATURES:
        assert (name in device.features) == (name in device.adapter.features)


@pytest.mark.parametrize("found", ["error", None])
def test_a_machine_without_a_graphics_device_says_what_helps(monkeypatch, found):
    """The bare message was "Request adapter failed (3): Validation Error ... noop support not compiled in"."""
    class Gpu:
        @staticmethod
        def request_adapter_sync(**_kw):
            if found:
                raise RuntimeError("Request adapter failed (3): Validation Error\n\nCaused by:\n  No suitable adapter")

    monkeypatch.setattr(wgpu_host, "_DEVICE", None)
    monkeypatch.setattr(wgpu_host, "_wgpu", lambda: type("Backend", (), {"gpu": Gpu}))
    with pytest.raises(wgpu_host.NoGraphicsDevice) as caught:
        wgpu_host.default_device()
    text = str(caught.value)
    assert text.startswith("No graphics device was found on this computer.") and "\n" not in text
    assert ("No suitable adapter" in text) == bool(found)
    assert isinstance(caught.value, RuntimeError)


def test_closing_the_last_window_keeps_the_device():
    window = _window(lambda: im.text("x"))
    window.draw_frame()
    device = window.device
    window.canvas.close()
    del window
    assert wgpu_host.default_device() is device and not wgpu_host.is_lost(device)


def _window(gui):
    pytest.importorskip("rendercanvas")
    from emtk.native import NativeHost

    return NativeHost(ImApp(gui), size=(200, 100), backend="offscreen")


def test_a_window_goes_on_and_keeps_what_it_shows():
    state = {"clicks": 7}
    window = _window(lambda: im.text(f"clicked {state['clicks']} times"))
    before = np.asarray(window.draw_frame())
    old = window.device
    old.destroy()
    window.draw_frame()                             # this frame is lost with the device
    after = np.asarray(window.draw_frame())
    assert window.device is not old
    assert np.array_equal(before, after)


def test_two_windows_share_the_new_device():
    first, second = _window(lambda: im.text("one")), _window(lambda: im.text("two"))
    assert first.device is second.device
    first.device.destroy()
    for _ in range(2):
        first.draw_frame()
        second.draw_frame()
    assert first.device is second.device


def test_a_device_that_is_lost_at_once_every_time_ends_in_an_error_not_in_a_loop(monkeypatch):
    window = _window(lambda: im.text("x"))
    window.draw_frame()
    asked = []
    monkeypatch.setattr(window.canvas, "request_draw", lambda *a: asked.append(1))

    def lost(view):
        raise RuntimeError("Validation Error: Parent device is lost")

    monkeypatch.setattr(type(window.surface), "render", lambda self, view: lost(view))
    shown = []
    monkeypatch.setattr(window, "_render_error_panel", lambda view, record: shown.append(record))
    for _ in range(10):
        window.draw_frame()
    assert len(asked) == wgpu_host.MAX_LOSSES
    assert len(shown) == 10 - wgpu_host.MAX_LOSSES


@pytest.mark.parametrize("text, lost", [
    ("Validation Error Caused by: In wgpuQueueSubmit Parent device is lost", True), ("VK_ERROR_DEVICE_LOST", True),
    ("Texture dimensions exceed the limit", False), ("the connection was lost", False)])
def test_only_a_lost_device_counts(text, lost):
    assert wgpu_host.device_is_lost(RuntimeError(text)) is lost
