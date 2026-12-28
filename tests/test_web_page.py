"""The page's Python half: DOM values in, emtk values out.

``boot.js`` hands :class:`emtk.web.page.WebPage` the browser's own numbers --
``MouseEvent.button`` (0 left, 1 middle, 2 right), ``MouseEvent.buttons`` (a
mask), ``KeyboardEvent.key``, four modifier flags, ``WheelEvent.deltaY`` -- and
every one of them is translated here, through :mod:`emtk.events` and
:mod:`emtk.keys`, before the surface sees it. Replayed without a browser
against a recording surface and a stand-in canvas.
"""
from __future__ import annotations

import sys
from types import ModuleType, SimpleNamespace

import pytest

from emtk.app import Surface
from emtk.events import (
    ALT_MODIFIER,
    CONTROL_MODIFIER,
    LEFT_BUTTON,
    META_MODIFIER,
    MIDDLE_BUTTON,
    RIGHT_BUTTON,
    SHIFT_MODIFIER,
)
from emtk.keys import KEY_ESCAPE, KEY_LEFT, KEY_RETURN, KEY_RIGHT
from emtk.web.page import DROP_DIR, MOUNT_DIR, WebPage, mount, wheel_steps_from_dom


@pytest.fixture(autouse=True)
def _pc_modifiers():
    """These tests speak the Windows/Linux spelling of the modifiers; the Mac's
    Command-is-Control swap is tests/test_text_shortcuts.py's."""
    from emtk import keys as _keys

    _keys.set_mac_behaviors(False)
    yield
    _keys.set_mac_behaviors(None)


class _Recorder(Surface):
    def __init__(self):
        self.calls = []
        self.attached = None
        self.rendered = []

    def attach(self, device, format, width, height, ratio):
        self.attached = (device, format, width, height, ratio)

    def render(self, view):
        self.rendered.append(view)

    def _log(self, name, *args, **kwargs):
        self.calls.append((name, args, kwargs))
        return True

    def on_pointer_press(self, *a, **k):
        return self._log("press", *a, **k)

    def on_pointer_move(self, *a, **k):
        return self._log("move", *a, **k)

    def on_pointer_release(self, *a, **k):
        return self._log("release", *a, **k)

    def on_wheel(self, *a, **k):
        return self._log("wheel", *a, **k)

    def on_key_press(self, key, text, modifiers):
        self.calls.append(("key", (key, text, modifiers), {}))
        return key == KEY_ESCAPE      # consumes one key only

    def on_key_release(self, key, text, modifiers):
        return self._log("key_release", key, text, modifiers)

    def on_resize(self, *a):
        return self._log("resize", *a)

    def on_files_dropped(self, paths):
        return self._log("drop", list(paths))


class _Context:
    class _Texture:
        def createView(self):  # noqa: N802 - the DOM's spelling
            return "the-view"

    def getCurrentTexture(self):  # noqa: N802
        return self._Texture()


class _Canvas:
    def __init__(self, width=1600, height=1000, client_width=800):
        self.width, self.height, self.clientWidth = width, height, client_width

    def getContext(self, kind):  # noqa: N802
        assert kind == "webgpu"
        return _Context()


@pytest.fixture
def page():
    surface = _Recorder()
    return WebPage(_Canvas(), surface, device="dev", format="bgra8unorm"), surface


def test_attach_gets_device_pixels_and_the_ratio(page):
    web, surface = page
    assert surface.attached == ("dev", "bgra8unorm", 1600, 1000, 2.0)


def test_dom_buttons_are_translated(page):
    """The DOM numbers 0/1/2 as left/middle/right; emtk's constants differ."""
    web, surface = page
    web.press(10, 20, 0)
    web.press(10, 20, 1)
    web.press(10, 20, 2, False, True, False, False, True)
    assert [c[1][2] for c in surface.calls] == [LEFT_BUTTON, MIDDLE_BUTTON, RIGHT_BUTTON]
    assert surface.calls[2] == ("press", (10.0, 20.0, RIGHT_BUTTON, SHIFT_MODIFIER),
                                {"double": True})


def test_a_move_carries_the_held_mask(page):
    """``buttons`` on a move is what is *held* -- 1 left, 2 right, 4 middle."""
    web, surface = page
    web.move(1, 2, 1 | 4, True, False, False, True)
    assert surface.calls == [("move", (1.0, 2.0, LEFT_BUTTON | MIDDLE_BUTTON,
                                       CONTROL_MODIFIER | META_MODIFIER), {})]


def test_release_translates_too(page):
    web, surface = page
    web.release(3, 4, 2, False, False, True, False)
    assert surface.calls == [("release", (3.0, 4.0, RIGHT_BUTTON, ALT_MODIFIER), {})]


@pytest.mark.parametrize("delta, steps", [(100, -1), (3, -1), (-53, 1), (0, 0)])
def test_the_wheel_is_flipped_to_positive_away(delta, steps):
    """``deltaY`` is positive *toward* the user; emtk's steps are positive away.
    The page once passed it through and zoomed backwards against every
    desktop host.
    """
    assert wheel_steps_from_dom(delta) == steps


def test_the_wheel_reaches_the_surface_with_its_position(page):
    web, surface = page
    assert web.wheel(120, 5, 6) is True
    assert web.wheel(0, 5, 6) is False
    assert surface.calls == [("wheel", (5.0, 6.0, -1, 0), {})]


def test_keys_are_named_through_emtk_and_consumption_is_honest(page):
    web, surface = page
    assert web.key("ArrowLeft", "") is False
    assert web.key("Enter", "", True) is False
    assert web.key("z", "z") is False
    assert web.key("Escape", "") is True
    keys = [c[1] for c in surface.calls]
    assert keys[0] == (KEY_LEFT, "", 0)
    assert keys[1] == (KEY_RETURN, "", CONTROL_MODIFIER)
    assert keys[2] == (0, "z", 0), "a printable key is text, not a key code"


def test_key_up_and_window_blur_release_held_controls(page):
    web, surface = page
    web.key("ArrowLeft")
    web.key("ArrowRight")
    web.key_up("ArrowLeft")
    assert surface.calls[-1] == ("key_release", (KEY_LEFT, "", 0), {})
    web.key("ArrowLeft")
    assert web.clear_keys() is True
    assert [call[1][0] for call in surface.calls if call[0] == "key_release"] == [
        KEY_LEFT, KEY_RIGHT, KEY_LEFT
    ]


def test_resize_moves_the_backing_store_and_tells_the_surface(page):
    web, surface = page
    assert web.resize(800, 500, 2.0) is False, "nothing changed"
    assert web.resize(640, 480, 1.5) is True
    assert (web.canvas.width, web.canvas.height) == (960, 720)
    assert surface.calls[-1] == ("resize", (960, 720, 1.5), {})


def test_draw_renders_into_the_current_texture(page):
    web, surface = page
    web.draw()
    assert surface.rendered == ["the-view"] and web.frames == 1


def test_a_dropped_path_reaches_the_surface(page):
    web, surface = page
    assert web.open_path(DROP_DIR + "/x.pdb") is True
    assert surface.calls == [("drop", ([DROP_DIR + "/x.pdb"],), {})]
    assert web.DROP_DIR == DROP_DIR and web.MOUNT_DIR == MOUNT_DIR


def test_a_control_is_lifted_and_a_spec_is_mounted(monkeypatch):
    """``mount(canvas, "pkg.mod:make_app")`` is what ``boot.js`` runs."""
    import types
    import sys

    class _Control:
        def draw(self, painter, x, y, w, h):
            pass

    module = types.ModuleType("_emtk_test_webapp")
    module.make_app = _Control
    monkeypatch.setitem(sys.modules, "_emtk_test_webapp", module)
    monkeypatch.setattr("emtk.app.ControlSurface.attach",
                        lambda self, *a: setattr(self, "attached", a))
    web = mount(_Canvas(), "_emtk_test_webapp:make_app", device="d", format="rgba8unorm")
    assert isinstance(web.app, _Control)
    assert web.surface.control is web.app
    assert web.surface.attached == ("d", "rgba8unorm", 1600, 1000, 2.0)


def test_download_hands_the_bytes_to_an_anchor_and_lets_the_url_go():
    """``download`` builds a Blob of the bytes, clicks a hidden ``<a download>``
    with the name, removes it, and revokes the object URL."""
    from types import SimpleNamespace

    from emtk.web.page import download, in_browser

    log = []

    class _Anchor(SimpleNamespace):
        def click(self):
            log.append(("click", self.href, self.download))

    class _Blob:
        @staticmethod
        def new(parts, options):
            log.append(("blob", bytes(parts[0]), options))
            return "blob-object"

    body = SimpleNamespace(appendChild=lambda a: log.append(("append", a.download)),
                           removeChild=lambda a: log.append(("remove", a.download)))
    fake = SimpleNamespace(
        Object=SimpleNamespace(fromEntries=dict),
        Blob=_Blob,
        URL=SimpleNamespace(createObjectURL=lambda blob: "blob:1",
                            revokeObjectURL=lambda url: log.append(("revoke", url))),
        document=SimpleNamespace(body=body,
                                 createElement=lambda tag: _Anchor(style=SimpleNamespace())),
    )
    download("shot.png", b"\x89PNG", "image/png", js=fake)
    assert log[0] == ("blob", b"\x89PNG", {"type": "image/png"})
    assert ("click", "blob:1", "shot.png") in log
    assert log[-1] == ("revoke", "blob:1")
    assert ("remove", "shot.png") in log
    assert in_browser() is False


# -- a frame error the page can always show --------------------------- #

class _Document:
    """The DOM's ``document`` as far as the mirror needs it."""

    def __init__(self):
        self.created = []
        self.by_id = {}

    def createElement(self, tag):  # noqa: N802 - the DOM's spelling
        element = SimpleNamespace(
            tag=tag, textContent="", id="",
            style=SimpleNamespace(setProperty=lambda name, value: None),
        )
        self.created.append(element)
        return element

    def getElementById(self, element_id):  # noqa: N802
        return self.by_id.get(element_id)

    @property
    def body(self):
        return SimpleNamespace(appendChild=lambda element: self.by_id.setdefault(element.id, element))


def test_a_failing_frame_puts_its_traceback_on_the_page(page, monkeypatch):
    web, surface = page
    document = _Document()
    js = ModuleType("js")
    js.document = document  # type: ignore[attr-defined] - a stand-in module
    monkeypatch.setitem(sys.modules, "js", js)

    def boom(view):
        raise RuntimeError("the panel died too")

    surface.render = boom
    with pytest.raises(RuntimeError, match="the panel died too"):
        web.draw()

    element = document.by_id[WebPage._ERROR_ELEMENT_ID]
    assert "RuntimeError" in element.textContent and "the panel died too" in element.textContent
    assert web.frames == 0  # the failing frame does not count

    # a frame that draws again takes the mirrored text down
    surface.render = lambda view: None
    web.draw()
    assert element.textContent == "" and web.frames == 1


def test_a_failing_frame_never_raises_from_the_mirroring(page, monkeypatch):
    web, surface = page
    js = ModuleType("js")
    js.document = None  # type: ignore[attr-defined] - a broken bridge: mirroring must swallow this
    monkeypatch.setitem(sys.modules, "js", js)

    def boom(view):
        raise RuntimeError("still reported")

    surface.render = boom
    with pytest.raises(RuntimeError, match="still reported"):
        web.draw()


@pytest.mark.parametrize("asked", [True, None])
def test_a_failing_frame_is_posted_only_where_the_development_server_asks(page, monkeypatch, asked):
    """A traceback can name the user's files: a public page sends nothing."""
    web, surface = page
    posts = []

    class _Window:
        emtkReportErrors = asked

        @staticmethod
        def fetch(url, options):
            posts.append((url, options))

    js = ModuleType("js")
    js.document = _Document()  # type: ignore[attr-defined] - a stand-in module
    js.window = _Window()  # type: ignore[attr-defined] - same
    monkeypatch.setitem(sys.modules, "js", js)
    pyodide = ModuleType("pyodide")
    pyodide_ffi = ModuleType("pyodide.ffi")
    pyodide_ffi.to_js = lambda value: value
    monkeypatch.setitem(sys.modules, "pyodide", pyodide)
    monkeypatch.setitem(sys.modules, "pyodide.ffi", pyodide_ffi)

    def boom(view):
        raise RuntimeError("posted up")

    surface.render = boom
    with pytest.raises(RuntimeError, match="posted up"):
        web.draw()

    if not asked:
        assert not posts
        return
    assert posts and posts[0][0] == "/emtk-frame-error"
    assert "RuntimeError" in posts[0][1]["body"] and "posted up" in posts[0][1]["body"]


def test_a_panel_drawn_frame_error_still_reaches_the_page(page, monkeypatch):
    """The control's own pass catches the error and draws its panel; the page
    mirrors that record too (and does not count the frame as drawn-clean)."""
    import emtk.frame_errors as fe

    web, surface = page
    document = _Document()
    js = ModuleType("js")
    js.document = document  # type: ignore[attr-defined] - a stand-in module
    monkeypatch.setitem(sys.modules, "js", js)
    fe._seen.clear()
    seen = []
    fe.add_frame_error_handler(lambda record: seen.append(record))
    try:
        def boom(view):
            raise RuntimeError("caught by the control pass")

        surface.render = boom
        with pytest.raises(RuntimeError, match="caught by the control pass"):
            web.draw()
        element = document.by_id[WebPage._ERROR_ELEMENT_ID]
        assert "caught by the control pass" in element.textContent
        assert web._frame_failed is True

        # a clean frame after it takes the mirrored text down
        surface.render = lambda view: None
        web.draw()
        assert element.textContent == ""
    finally:
        fe._seen.clear()
