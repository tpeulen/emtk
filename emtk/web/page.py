"""The Python half of a page: DOM events in, emtk events out, frames on WebGPU.

``boot.js`` hands every DOM event to a :class:`WebPage` with the browser's own
values -- ``MouseEvent.button``, ``KeyboardEvent.key``, the four modifier
flags, ``WheelEvent.deltaY`` -- and this module translates them through
:mod:`emtk.events` and :mod:`emtk.keys` into the vocabulary every emtk host
speaks, then calls the :class:`emtk.app.Surface`. Nothing in JavaScript decides
what an event means, and nothing in JavaScript draws: a frame is Python
calling WebGPU through :mod:`emtk.gpu.browser`.

Each handler returns whether a frame is due, and the page asks for one with
``requestAnimationFrame`` only then -- a page draws on demand, and keeps a
frame loop going only while :meth:`WebPage.animating` says so -- or one
timer, when :meth:`WebPage.wake_in` asks for a single frame later.

This module is importable anywhere (it names ``js`` only inside the calls a
page makes), which is what lets the translation be tested without a browser.
"""
from __future__ import annotations

import os
import pathlib

from ..events import button_from_dom, buttons_from_dom
from ..events import CONTROL_MODIFIER, META_MODIFIER
from ..keys import key_from_dom, letter_of, modifiers_from_dom

__all__ = [
    "DROP_DIR",
    "PICK_DIR",
    "MOUNT_DIR",
    "WebPage",
    "download",
    "dropped_by_reference",
    "in_browser",
    "mount",
    "wheel_steps_from_dom",
    "user_files_dir",
]

#: Where dropped files are written on Pyodide's filesystem before the surface
#: is told their paths. A browser cannot read the path a user dragged, so
#: ``boot.js`` writes the bytes here first.
DROP_DIR = "/mnt/dropped"

#: Where a local folder is mounted (Chrome's File System Access API, through
#: ``pyodide.mountNativeFS``) when the page's "Mount folder" button is used.
MOUNT_DIR = "/mnt/local"

#: Where the file dialog's "Load from computer…" writes what the user picks:
#: the browser's own file picker, copied into the filesystem by ``boot.js``
#: and reported through :func:`local_pick_result`.
PICK_DIR = "/mnt/user-files"


def wheel_steps_from_dom(delta_y: float) -> int:
    """Notches, positive away from the user, from ``WheelEvent.deltaY``.

    The DOM's ``deltaY`` is positive scrolling *down* (toward the user) and
    emtk's steps are positive *away* -- the sign every desktop host already
    flips. A page once passed it through unflipped and zoomed and scrolled
    backwards against every other host.
    """
    delta = float(delta_y or 0.0)
    if delta > 0:
        return -1
    if delta < 0:
        return 1
    return 0


def user_files_dir(fallback: str = "/") -> str:
    """Where a file dialog in a page should open: the mount, else drops, else *fallback*."""
    for candidate in (MOUNT_DIR, PICK_DIR, DROP_DIR):
        if pathlib.Path(candidate).is_dir():
            return candidate
    return fallback


def start_local_pick(accept: str | None = None) -> bool:
    """Open the browser's file picker; ``False`` off a page or without one.

    The picker itself is ``boot.js``'s: it writes what the user chooses into
    :data:`PICK_DIR` and reports it through :func:`local_pick_result`, which
    the file dialog polls each frame while the sheet is up.
    """
    if not running_on_page():
        return False
    import js  # noqa: PLC0415 - page-only import

    picker = getattr(js.window, "emtkPickLocalFiles", None)
    if picker is None:
        return False
    picker(accept or None)
    return True


def local_pick_result() -> tuple[str, list[str]] | str | None:
    """The pick's state: ``(dir, names)`` once chosen, ``"waiting"``,     ``"cancel"``, ``"error: message"``, or ``None`` off a page.

    ``"waiting"`` also covers the idle moment before a pick was started.
    """
    if not running_on_page():
        return None
    import js  # noqa: PLC0415 - page-only import

    state = getattr(js.window, "__emtkPicked", None)
    if state is None or not state:
        return None
    kind = str(state.state)
    if kind == "done":
        names = [str(n) for n in state.names.to_py()]
        return str(state.dir), names
    if kind == "error":
        return f"error: {state.message}"
    return kind


def dropped_by_reference(path: str, js=None):
    """The size of a dropped file kept only as a handle, else ``None``.

    With :attr:`emtk.web.serve.Bundle.drop_by_reference_above` a large dropped
    file is not copied into the page: its path holds an empty placeholder and
    a job reads the file itself (:mod:`emtk.jobs`). ``None`` off a page or for
    a file that was copied.
    """
    if js is None:
        if not in_browser():
            return None
        import js  # noqa: PLC0415
    table = getattr(js, "emtkDroppedByReference", None)
    if table is None:
        return None
    try:
        size = getattr(table, str(path), None)
    except Exception:  # noqa: BLE001 - a path JS cannot index by
        return None
    return None if size is None else int(size)


def in_browser() -> bool:
    """Whether this interpreter runs in a page (Pyodide), where files come and go
    through drops, the mounted folder and downloads."""
    import sys  # noqa: PLC0415

    return sys.platform == "emscripten"


def _on_the_disk(path: str) -> bool:
    """Whether *path* is in the mounted folder, and so on the user's own disk."""
    path, mounted = os.path.abspath(path), os.path.abspath(MOUNT_DIR)
    return path == mounted or path.startswith(mounted + os.sep)


def download(name: str, data: bytes, mime: str = "application/octet-stream", js=None) -> None:
    """Hand *data* to the browser as a download called *name*.

    A page has no file system of the user's: a file written to Pyodide's is
    gone when the tab closes, and one written into the mounted folder only
    exists where a folder was mounted. A download is the one way out that
    always works -- what "Save" means in a page.

    Parameters
    ----------
    name : str
        The file name the browser suggests.
    data : bytes
        The content.
    mime : str
        Its media type (``image/png``, ``application/json``, ...).
    js : module, optional
        The ``js`` namespace; Pyodide's by default. A test passes a stand-in.
    """
    if js is None:
        import js  # noqa: PLC0415 - only exists inside Pyodide
    try:
        from pyodide.ffi import to_js  # noqa: PLC0415
    except ImportError:  # a stand-in js namespace: pass Python values through
        def to_js(value, **_kw):
            return value
    buffer = to_js(memoryview(bytes(data)))
    options = to_js({"type": str(mime)}, dict_converter=js.Object.fromEntries)
    blob = js.Blob.new(to_js([buffer]), options)
    url = js.URL.createObjectURL(blob)
    try:
        anchor = js.document.createElement("a")
        anchor.href = url
        anchor.download = str(name)
        anchor.style.display = "none"
        js.document.body.appendChild(anchor)
        anchor.click()
        js.document.body.removeChild(anchor)
    finally:
        js.URL.revokeObjectURL(url)
    from .outbox import outbox  # noqa: PLC0415

    outbox.forget(str(name))          # the app did it itself: not a second time


class WebPage:
    """One app on one ``<canvas>``.

    Parameters
    ----------
    canvas : object
        A JavaScript ``HTMLCanvasElement`` (or a stand-in with ``width``,
        ``height``, ``clientWidth`` and ``getContext``).
    app : object
        What the factory returned: an :class:`emtk.app.Surface` or a control.
    device : object, optional
        A ``GPUDevice``; the one ``boot.js`` resolved through
        :mod:`emtk.gpu.browser` otherwise.
    format : str, optional
        The canvas format; configured through
        :func:`emtk.gpu.browser.configure_canvas` when a device is resolved
        here.

    Attributes
    ----------
    app : object
        The factory's object, untouched -- what a test driving the page reads
        (``globalThis.emtkApp``).
    surface : emtk.app.Surface
        The app, lifted.
    """

    DROP_DIR = DROP_DIR
    PICK_DIR = PICK_DIR
    MOUNT_DIR = MOUNT_DIR

    def __init__(self, canvas, app, device=None, format: str | None = None) -> None:
        from ..app import as_surface  # noqa: PLC0415

        self.canvas = canvas
        self.app = app
        self.surface = as_surface(app)
        self._pressed_keys = {}
        # Device pixels for the surface, CSS pixels for events and layout.
        self.width = max(int(canvas.width), 1)
        self.height = max(int(canvas.height), 1)
        try:
            self.dpr = float(canvas.width) / float(canvas.clientWidth)
        except Exception:  # noqa: BLE001 - clientWidth 0 or missing
            self.dpr = 1.0
        if not (self.dpr > 0.0):
            self.dpr = 1.0
        if device is None:
            from ..gpu import api, browser  # noqa: PLC0415

            api.use_backend(browser)
            device = browser.request_adapter_sync().request_device_sync()
            format = browser.configure_canvas(canvas, device, format)
        self.device = device
        self.format = str(format or "bgra8unorm")
        self.surface.attach(device, self.format, self.width, self.height, self.dpr)
        self.frames = 0
        # Every frame error on this page reaches the DOM and the server's log,
        # including one the control's own pass catches and draws as its error
        # panel -- a panel whose text is worth mirroring off the canvas anyway.
        from ..frame_errors import add_frame_error_handler  # noqa: PLC0415

        #: Whether the frame being drawn reported a frame error.
        self._frame_failed = False
        add_frame_error_handler(self._on_frame_error)

    # -- drawing --------------------------------------------------------- #
    def draw(self):
        """Render one frame into the canvas' current texture.

        Returns whatever the surface's ``render`` returned -- a statistic of
        the frame, if it reports one -- so a test driving the page can read it.

        A frame that raises is reported and drawn as an error panel (the
        control's own pass, :func:`emtk.frame_errors.draw_control`), and the
        traceback is mirrored into the page as ``#emtk-frame-error`` -- a
        ``<pre>`` the canvas cannot hide. When even the panel cannot be drawn
        (or drawing it fails the same way), the DOM text is the one place the
        failure is still readable, instead of a blank window and a traceback
        buried in the console.
        """
        from ..frame_errors import report_frame_error  # noqa: PLC0415

        context = self.canvas.getContext("webgpu")
        self._frame_failed = False
        try:
            result = self.surface.render(context.getCurrentTexture().createView())
        except Exception as error:  # noqa: BLE001 - reported, drawn, mirrored
            record = report_frame_error(error)
            self._frame_failed = True
            self._mirror_frame_error(record)
            raise
        self.frames += 1
        if not self._frame_failed:
            self._clear_mirrored_frame_error()
        return result

    def _on_frame_error(self, record) -> None:
        """A frame error the control's own pass reported (and panel-drew)."""
        self._frame_failed = True
        self._mirror_frame_error(record)

    # -- a frame error the page can always show -------------------------- #

    _ERROR_ELEMENT_ID = "emtk-frame-error"

    def _error_element(self):
        """The ``<pre>`` below the canvas, made on first use (or ``None``)."""
        try:
            from js import document  # noqa: PLC0415 - only exists on the page
        except Exception:  # noqa: BLE001 - a stand-in js namespace (a test)
            return None
        # JS ``null`` crosses into Pyodide as a falsy ``jsnull`` proxy, not
        # ``None``; truthiness is the test that holds on both sides.
        element = document.getElementById(self._ERROR_ELEMENT_ID)
        if not element:
            element = document.createElement("pre")
            element.id = self._ERROR_ELEMENT_ID
            style = element.style
            style.setProperty("white-space", "pre-wrap")
            style.setProperty("margin", "0.5em 1em")
            style.setProperty("color", "#ffb4b4")
            style.setProperty("font", "12px ui-monospace, monospace")
            body = getattr(document, "body", None)
            if not body:
                return None
            body.appendChild(element)
        return element

    def _mirror_frame_error(self, record) -> None:
        """Put *record*'s text on the page; never raises over the error.

        On a page served by :func:`emtk.web.serve.serve`, the development server, it is also
        posted to ``/emtk-frame-error``, and the server logs it. A page built for anywhere else
        sends nothing (:attr:`emtk.web.serve.Bundle.report_errors`): a traceback can name the
        user's files, and what leaves the page is the user's decision.
        """
        text = str(getattr(record, "text", record) or "")
        try:
            element = self._error_element()
            if element:
                element.textContent = text
        except Exception:  # noqa: BLE001 - mirroring must not mask the error
            pass
        try:
            from js import window  # noqa: PLC0415 - only exists on the page

            if getattr(window, "emtkReportErrors", None) is not True:
                return
            from pyodide.ffi import to_js  # noqa: PLC0415

            window.fetch(
                "/emtk-frame-error",
                to_js({"method": "POST", "body": text}),
            )
        except Exception:  # noqa: BLE001 - off the page, or a broken bridge
            pass

    def _clear_mirrored_frame_error(self) -> None:
        """Take the mirrored text down once a frame draws again."""
        try:
            element = self._error_element()
            if element and element.textContent:
                element.textContent = ""
        except Exception:  # noqa: BLE001 - same
            pass

    def title(self) -> str:
        """The app's :func:`~emtk.app.window_title`, or ``""``: ``boot.js``
        sets ``document.title`` from it after each frame."""
        from ..app import window_title  # noqa: PLC0415

        return window_title(self.app) or ""

    def cursor(self) -> str:
        """The app's :func:`~emtk.app.mouse_cursor` (a CSS name): ``boot.js`` sets the
        canvas' ``style.cursor`` from it after each frame."""
        from ..app import mouse_cursor  # noqa: PLC0415

        return mouse_cursor(self.app)

    def hand_over(self) -> str:
        """Hand files the app saved to the browser (:mod:`emtk.web.outbox`): the status line that says
        which, and which could not be; ``""`` when there was nothing.

        ``boot.js`` asks twice a second while Python is idle.
        """
        from .outbox import outbox  # noqa: PLC0415

        try:
            names = outbox.look()
        except Exception as exc:  # noqa: BLE001 - said in the status line; the page goes on
            return f"saved files could not be looked for: {exc}"
        said = [f"saved: {names} (in the browser's downloads)"] if names else []
        said += [f"NOT in the browser's downloads: {name} ({exc})" for name, exc in outbox.failed]
        return "; ".join(said)

    def animating(self) -> bool:
        """Whether ``boot.js`` should keep a frame loop going."""
        try:
            return bool(self.surface.animating())
        except Exception:  # noqa: BLE001 - a broken clock is not animating
            return False

    def wake_in(self) -> float:
        """Seconds until the app wants one frame without an event, else ``-1``.

        ``boot.js`` asks after every frame that is not :meth:`animating` and
        sets one ``setTimeout`` (see :func:`emtk.app.next_frame_in`). A number
        rather than ``None``, which crosses into JavaScript as ``undefined``.
        """
        from ..app import next_frame_in  # noqa: PLC0415

        delay = next_frame_in(self.surface)
        return -1.0 if delay is None else float(delay)

    def resize(self, css_width: float, css_height: float, dpr: float = 0.0) -> bool:
        """Take a new canvas size in CSS pixels; resize the backing store.

        Returns whether anything changed, so the page can skip a redraw.
        """
        ratio = float(dpr) if float(dpr or 0.0) > 0.0 else self.dpr
        width = max(int(round(float(css_width) * ratio)), 1)
        height = max(int(round(float(css_height) * ratio)), 1)
        if (width, height, ratio) == (self.width, self.height, self.dpr):
            return False
        self.width, self.height, self.dpr = width, height, ratio
        self.canvas.width = width
        self.canvas.height = height
        self.surface.on_resize(width, height, ratio)
        return True

    # -- pointer --------------------------------------------------------- #
    def press(self, x: float, y: float, button: int, ctrl: bool = False,
              shift: bool = False, alt: bool = False, meta: bool = False,
              double: bool = False) -> bool:
        """``pointerdown`` (or ``dblclick`` with *double*): ``MouseEvent.button``, CSS pixels."""
        return bool(self.surface.on_pointer_press(
            float(x), float(y), button_from_dom(button),
            modifiers_from_dom(bool(ctrl), bool(shift), bool(alt), bool(meta)),
            double=bool(double)))

    def move(self, x: float, y: float, buttons: int = 0, ctrl: bool = False,
             shift: bool = False, alt: bool = False, meta: bool = False) -> bool:
        """``pointermove``: ``MouseEvent.buttons`` -- held, which decides drag or hover."""
        return bool(self.surface.on_pointer_move(
            float(x), float(y), buttons_from_dom(buttons),
            modifiers_from_dom(bool(ctrl), bool(shift), bool(alt), bool(meta))))

    def release(self, x: float, y: float, button: int = 0, ctrl: bool = False,
                shift: bool = False, alt: bool = False, meta: bool = False) -> bool:
        """``pointerup`` / ``pointercancel``."""
        return bool(self.surface.on_pointer_release(
            float(x), float(y), button_from_dom(button),
            modifiers_from_dom(bool(ctrl), bool(shift), bool(alt), bool(meta))))

    def wheel(self, delta_y: float, x: float = 0.0, y: float = 0.0,
              ctrl: bool = False, shift: bool = False, alt: bool = False,
              meta: bool = False) -> bool:
        """``wheel``: the raw ``deltaY`` and where the pointer is.

        Whole notches in proportion to the deltas (:class:`emtk.events.WheelAccumulator`,
        a notch is 100 px): a trackpad's stream of small deltas was a notch *each*.
        """
        accumulator = getattr(self, "_wheel_accumulator", None)
        if accumulator is None:
            from ..events import WheelAccumulator  # noqa: PLC0415

            accumulator = self._wheel_accumulator = WheelAccumulator(100.0)
        # deltaY is positive toward the user; steps are positive away (wheel_steps_from_dom).
        steps = accumulator.feed(-float(delta_y or 0.0))
        if not steps:
            return False
        return bool(self.surface.on_wheel(
            float(x), float(y), steps,
            modifiers_from_dom(bool(ctrl), bool(shift), bool(alt), bool(meta))))

    # -- keys ------------------------------------------------------------ #
    def key(self, name: str, text: str = "", ctrl: bool = False,
            shift: bool = False, alt: bool = False, meta: bool = False) -> bool:
        """``keydown``: ``KeyboardEvent.key`` and the character it typed.

        Returns whether the surface *consumed* it, which ``boot.js`` turns
        into ``preventDefault``. ``KeyboardEvent.key`` is layout-aware and
        already shifted, so *text* passes through untouched.
        """
        modifiers = modifiers_from_dom(bool(ctrl), bool(shift), bool(alt), bool(meta))
        code = key_from_dom(name)
        # A shortcut names its letter; a DOM event has it only as ``key``.
        if not code and modifiers & (CONTROL_MODIFIER | META_MODIFIER) and letter_of(0, name):
            code = ord(letter_of(0, name))
        if name:
            self._pressed_keys.setdefault(
                str(name), (code, str(text or ""), modifiers)
            )
        return bool(self.surface.on_key_press(code, str(text or ""), modifiers))

    def key_up(self, name: str, ctrl: bool = False, shift: bool = False,
               alt: bool = False, meta: bool = False) -> bool:
        """Deliver a DOM ``keyup`` to the same surface that received keydown."""
        name = str(name or "")
        code, text, _pressed_modifiers = self._pressed_keys.pop(
            name, (key_from_dom(name), "", 0)
        )
        modifiers = modifiers_from_dom(bool(ctrl), bool(shift), bool(alt), bool(meta))
        return bool(self.surface.on_key_release(code, text, modifiers))

    def clear_keys(self) -> bool:
        """Release every key still held when the browser window loses focus."""
        pressed, self._pressed_keys = self._pressed_keys, {}
        consumed = False
        for code, text, modifiers in pressed.values():
            consumed = bool(self.surface.on_key_release(code, text, modifiers)) or consumed
        return consumed

    # -- the clipboard --------------------------------------------------- #
    def _shortcut(self, letter: str) -> bool:
        """Deliver Cmd/Ctrl+*letter* (already the primary modifier) and run the
        frame that spends it -- an immediate-mode app only acts in a frame, and
        the clipboard event wants its answer now."""
        consumed = bool(self.surface.on_key_press(ord(letter), "", CONTROL_MODIFIER))
        try:
            self.draw()
        except Exception:  # noqa: BLE001 - no canvas (a test's stand-in): the key stands
            pass
        return consumed

    def copy(self, cut: bool = False):
        """The DOM's ``copy`` (or ``cut``) event: the text the app copied, else ``None``.

        ``boot.js`` puts the text on the event's ``clipboardData`` and prevents
        the default only when there is one, so a copy the app does not take is
        still the browser's.
        """
        from .. import clipboard  # noqa: PLC0415

        before = clipboard.last_copied()[0]
        self._shortcut("x" if cut else "c")
        count, text = clipboard.last_copied()
        return text if count != before else None

    def paste(self, text: str) -> bool:
        """The DOM's ``paste`` event, with its ``text/plain``: held for the
        paste the delivered Cmd/Ctrl+V asks for. Returns whether it was taken."""
        from .. import clipboard  # noqa: PLC0415

        clipboard.receive(str(text or ""))
        self._shortcut("v")
        taken = not clipboard.holding()
        clipboard.receive(None)               # unclaimed: never a later paste's
        return taken

    # -- files ----------------------------------------------------------- #
    def open_path(self, path: str) -> bool:
        """A file ``boot.js`` wrote to Pyodide's filesystem (a drop)."""
        return bool(self.surface.on_files_dropped([str(path)]))

    def user_files_dir(self) -> str:
        """See :func:`user_files_dir`."""
        return user_files_dir()


#: True once :func:`mount` has run: this Python interpreter is a page's
#: runtime, not a desktop process that merely imports the module.
ON_PAGE = False


def running_on_page() -> bool:
    """Whether this Python runs as a mounted page's runtime."""
    return ON_PAGE


def mount(canvas, spec: str, **options) -> WebPage:
    """Build the app named by *spec* on *canvas* -- what ``boot.js`` calls.

    Parameters
    ----------
    canvas : object
        The page's ``<canvas>``.
    spec : str
        ``"pkg.module:make_app"``; see :func:`emtk.app.load_app`.
    **options
        Passed to :class:`WebPage`.
    """
    global ON_PAGE
    ON_PAGE = True
    from ..app import load_app  # noqa: PLC0415

    return WebPage(canvas, load_app(spec), **options)
