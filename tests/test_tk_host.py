"""The tkinter host: Qt's key vocabulary, and a real Tk window that presents frames.

The translation tests need no Tk at all. The window tests build a real ``Tk``
root, withdrawn -- presenting a frame does not need the window on screen, and
a test that pops windows is one nobody runs twice -- and skip where there is
no Tk or no display.
"""
from __future__ import annotations

import subprocess
import sys
from types import SimpleNamespace

import pytest

from emtk import keys
from emtk.events import ALT_MODIFIER, CONTROL_MODIFIER, META_MODIFIER, SHIFT_MODIFIER
from emtk.tk_host import TkHost, key_from_tk, modifiers_from_tk, tk_can_start


@pytest.mark.parametrize("keysym, char, code", [
    ("Return", "\r", keys.KEY_RETURN),
    ("KP_Enter", "\r", keys.KEY_ENTER),
    ("Escape", "\x1b", keys.KEY_ESCAPE),
    ("BackSpace", "\x08", keys.KEY_BACKSPACE),
    ("Delete", "\x7f", keys.KEY_DELETE),
    ("Left", "", keys.KEY_LEFT),
    ("Prior", "", keys.KEY_PAGE_UP),
    ("F2", "", keys.KEY_F2),
    ("F12", "", keys.KEY_F12),
    ("ISO_Left_Tab", "", keys.KEY_TAB),
    # Qt reports a letter key as its *uppercase* ordinal whatever Shift says,
    # and controls written against the Qt host test for exactly that
    ("o", "o", ord("O")),
    ("O", "O", ord("O")),
    ("5", "5", ord("5")),
    ("space", " ", ord(" ")),
    ("comma", ",", ord(",")),
    ("Shift_L", "", 0),
    ("Meta_L", "", 0),
])
def test_keys_are_qt_codes(keysym, char, code):
    assert key_from_tk(keysym, char) == code


def test_command_is_control_on_macos_as_in_qt():
    assert modifiers_from_tk(0x8, "darwin") == CONTROL_MODIFIER        # Command
    assert modifiers_from_tk(0x4, "darwin") == META_MODIFIER           # Control
    assert modifiers_from_tk(0x10 | 0x1, "darwin") == ALT_MODIFIER | SHIFT_MODIFIER


def test_windows_alt_is_its_own_bit():
    assert modifiers_from_tk(0x4, "win32") == CONTROL_MODIFIER
    assert modifiers_from_tk(0x20000, "win32") == ALT_MODIFIER
    assert modifiers_from_tk(0x8, "win32") == 0                        # Num Lock, not a modifier


def test_x11():
    assert modifiers_from_tk(0x4 | 0x8, "linux") == CONTROL_MODIFIER | ALT_MODIFIER
    assert modifiers_from_tk(0x40, "linux") == META_MODIFIER


class Recorder:
    """A control that draws a marker and records what the host sent it."""

    def __init__(self):
        self.calls = []

    def draw(self, painter, x, y, w, h):
        painter.fill_rect(x, y, w, h, (10, 20, 30, 255))
        painter.fill_rect(5, 5, 20, 10, (250, 120, 0, 255))
        painter.text(30, 2, 100, 16, 0, "hello", (255, 255, 255, 255))

    def press(self, *args):
        self.calls.append(("press",) + args)

    def drag(self, *args):
        self.calls.append(("drag",) + args[:2])

    def hover(self, *args):
        self.calls.append(("hover",) + args[:2])

    def release(self):
        self.calls.append(("release",))

    def scroll(self, rows):
        self.calls.append(("scroll", rows))

    def key(self, code, text, modifiers):
        self.calls.append(("key", code, text, modifiers))
        return True


@pytest.fixture
def host():
    pytest.importorskip("PIL.ImageTk", reason="the Tk host presents through Pillow's ImageTk")
    tk = pytest.importorskip("tkinter")
    if not tk_can_start():
        pytest.skip("an earlier test opened a glfw window; run this file on its own")
    try:
        root = tk.Tk()
    except tk.TclError as e:
        pytest.skip("no display for Tk: %s" % e)
    root.withdraw()

    closed = []
    h = TkHost(Recorder(), size=(160, 40), root=root, on_close=lambda: closed.append(True))
    h.closed = closed
    try:
        yield h
    finally:
        h.close()


def test_a_painted_frame_is_presented(host):
    frame = host.paint()
    assert frame.size == (160, 40)
    assert frame.getpixel((10, 10)) == (250, 120, 0)
    assert frame.getpixel((150, 35)) == (10, 20, 30)
    assert host.frames == 1
    again = host.paint()
    assert again is frame, "same size: the frame is repainted in place"
    assert host.grab() is not frame and host.grab().getpixel((10, 10)) == (250, 120, 0)


def test_events_reach_the_control_translated(host):
    from emtk.tk_host import tk_wheel_unit

    rec = host.control
    # one notch, as this platform's Tk reports it (lines on macOS before Tk 9, else 120)
    ev = SimpleNamespace(x=12, y=7, state=0x1, keysym="a", char="A", delta=tk_wheel_unit(),
                         width=160, height=40)
    host._on_press(ev, 1)
    host._on_motion(ev)
    host._on_release(ev)
    host._on_motion(ev)
    host._on_wheel(ev)
    host._on_key(ev)
    host._on_key(SimpleNamespace(keysym="Shift_L", char="", state=0))   # a modifier alone: nothing
    names = [c[0] for c in rec.calls]
    assert names == ["press", "drag", "release", "hover", "scroll", "key"]
    assert rec.calls[0] == ("press", 12.0, 7.0, 0.0, 0.0, 160.0, 40.0, SHIFT_MODIFIER, 1)
    assert rec.calls[4] == ("scroll", -3)
    assert rec.calls[5] == ("key", ord("A"), "A", SHIFT_MODIFIER)


def test_a_resize_repaints_at_the_new_size(host):
    host._on_configure(SimpleNamespace(width=200, height=60))
    host.root.update()
    assert host.grab().size == (200, 60)


def test_clipboard_round_trips(host):
    host.clipboard_set("P21 sample 7")
    assert host.clipboard_get() == "P21 sample 7"


@pytest.mark.skipif(sys.platform != "darwin", reason="only macOS has one application object a process")
def test_a_tk_window_beside_a_glfw_window_is_refused_and_does_not_abort():
    """In a process of its own: a failure ends the interpreter."""
    pytest.importorskip("glfw")
    code = ("import glfw\n"
            "from emtk.tk_host import TkHost, tk_can_start\n"
            "assert tk_can_start()\n"
            "assert glfw.init()\n"
            "assert not tk_can_start()\n"
            "try:\n"
            "    TkHost(object())\n"
            "except RuntimeError as error:\n"
            "    print(error)\n")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr[-2000:]
    assert "NativeHost" in out.stdout


def test_close_runs_on_close_once(host):
    host.close()
    host.close()
    assert host.closed == [True]


def test_the_window_takes_the_controls_title(host):
    host.control.window_title = "ndX -- m000.bur"
    host.paint()
    assert host.root.title() == "ndX -- m000.bur"


def test_an_idle_app_gets_one_paint_when_its_tooltip_is_due():
    """``next_frame_in`` becomes one ``after`` -- replaced, never stacked."""
    pytest.importorskip("PIL.ImageTk", reason="the Tk host presents through Pillow's ImageTk")
    tk = pytest.importorskip("tkinter")
    if not tk_can_start():
        pytest.skip("an earlier test opened a glfw window; run this file on its own")
    try:
        root = tk.Tk()
    except tk.TclError as e:
        pytest.skip("no display for Tk: %s" % e)
    root.withdraw()
    from emtk import im
    from emtk.app import ImApp

    def gui():
        im.button("Hover me")
        im.set_item_tooltip("a tooltip")

    app = ImApp(gui)
    host = TkHost(app, size=(200, 80), root=root)
    try:
        host.paint()
        assert host._wake is None
        app.hover(20.0, 12.0)
        host.paint()
        first = host._wake
        assert first is not None
        host.paint()
        assert host._wake is not None and host._wake != first
        assert root.tk.call("after", "info").count(host._wake) == 1
        assert first not in root.tk.call("after", "info"), "the older one was cancelled"
    finally:
        host.close()


def test_the_wheel_notch_follows_platform_and_tk_version():
    from emtk.tk_host import tk_wheel_unit

    assert tk_wheel_unit("win32", 8.6) == 120.0
    assert tk_wheel_unit("linux", 8.6) == 120.0
    assert tk_wheel_unit("darwin", 8.6) == 1.0, "Tk 8.6 on macOS reports lines"
    assert tk_wheel_unit("darwin", 9.0) == 120.0, "Tk 9 reports 120 a notch everywhere (TIP 684)"
