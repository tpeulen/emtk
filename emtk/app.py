"""What a host drives: the app contract shared by the browser and the desktop.

Two levels, and a factory
-------------------------
emtk already has one contract every host speaks -- the **control**:
``draw(painter, x, y, w, h)`` plus whichever of ``press``, ``drag``,
``hover``, ``release``, ``key`` and ``scroll`` it answers
(:class:`~.control.Control`, :mod:`.qt_host`, :mod:`.tk_host`,
:mod:`.wgpu_host`). An application that only draws an interface is a control
and nothing else, and it runs under every host unchanged.

The GPU hosts -- :mod:`emtk.web` in a page and :mod:`emtk.native` on a
desktop window -- drive one level lower, a :class:`Surface`: something that
is handed a device and a texture view each frame and is told about pointer,
wheel, key, resize and file-drop events in emtk's own vocabulary
(:mod:`emtk.events`, :mod:`emtk.keys`). A control is lifted onto that level by
:class:`ControlSurface`, which draws it with
:class:`~.wgpu_host.WgpuRenderer` in one draw call. An application that draws
more than an interface -- a 3-D viewer rendering its own scene -- subclasses :class:`Surface` directly and renders whatever it likes into the
view it is given.

Both hosts start an application the same way, from a **factory spec**::

    pkg.module:make_app

where ``make_app()`` takes no arguments and returns either a control or a
:class:`Surface`. :func:`load_app` resolves the spec and :func:`as_surface`
lifts the result, so ``python -m emtk.web.serve --app pkg.module:make_app``
and ``python -m emtk.native --app pkg.module:make_app`` open the same
application in a browser tab and in a desktop window.

Immediate mode
--------------
:class:`ImApp` turns a ``gui()`` callback written against :mod:`emtk.im` --
Dear ImGui's ``Begin ... End`` style -- into a control, feeding the host's
events into an :class:`~.im_core.IO` and running one frame per draw. It is
also a control under the classic hosts, so a ``gui()`` runs in a Tk or Qt
window as well.

Nothing here imports a GPU binding or a toolkit at module scope.
"""
from __future__ import annotations

import importlib
from collections.abc import Callable, Sequence
from typing import Any

from .events import (
    ALT_MODIFIER,
    CONTROL_MODIFIER,
    LEFT_BUTTON,
    META_MODIFIER,
    MIDDLE_BUTTON,
    RIGHT_BUTTON,
    SHIFT_MODIFIER,
)

__all__ = [
    "Surface",
    "ControlSurface",
    "ImApp",
    "load_app",
    "as_surface",
    "window_title",
    "next_frame_in",
    "WHEEL_ROWS",
]

#: Rows a wheel notch scrolls a classic control by -- the convention
#: :mod:`.qt_host` and :mod:`.tk_host` already use (``scroll(-3)`` per notch
#: away from the user).
WHEEL_ROWS = 3


def window_title(app) -> str | None:
    """The title *app* wants its window to carry now, or ``None`` for "leave it".

    An app says so with a ``window_title`` attribute or property (a string);
    a host reads it after each frame and retitles the window when it changed
    -- "ndX -- m000.bur" once a file is open. Hosts: :mod:`.native`
    (``canvas.set_title``), :mod:`.tk_host` (``root.title``), :mod:`.qt_host`
    (the top-level widget's title) and :mod:`.web` (``document.title``).
    """
    title = getattr(app, "window_title", None)
    if callable(title):
        title = title()
    return None if title is None else str(title)


#: :data:`emtk.flags.MouseCursor` values as CSS cursor names -- what a page's canvas and
#: ``rendercanvas`` take, and what the Qt and Tk hosts map onto their own shapes.
CURSOR_CSS = {
    -1: "none", 0: "default", 1: "text", 2: "move", 3: "ns-resize", 4: "ew-resize",
    5: "nesw-resize", 6: "nwse-resize", 7: "pointer", 8: "not-allowed",
}


def mouse_cursor(app) -> str:
    """The pointer shape *app* asked for in its last frame, as a CSS cursor name.

    An app says so with a ``mouse_cursor`` attribute (a :data:`~emtk.flags.MouseCursor`
    value or a callable returning one); an app with an ``io`` (:class:`ImApp`) is read
    from :attr:`emtk.im_core.IO.mouse_cursor`. ``"default"`` when it says nothing.
    Hosts read it after each frame, beside :func:`window_title`.
    """
    shape = getattr(app, "mouse_cursor", None)
    if callable(shape):
        shape = shape()
    if shape is None:
        shape = getattr(getattr(app, "io", None), "mouse_cursor", 0)
    if isinstance(shape, str):
        return shape
    try:
        return CURSOR_CSS.get(int(shape), "default")
    except (TypeError, ValueError):
        return "default"


def next_frame_in(app) -> float | None:
    """Seconds until *app* wants a frame although no event arrives, or ``None``.

    What a host asks after each frame that was not :meth:`~Surface.animating`
    -- a tooltip waiting out its delay says "in 0.4 s" -- and answers with
    **one** timer: an idle window sleeps until then, and then draws once.

    An app says so with a ``next_frame_in()`` method; an app that runs
    :func:`emtk.frame` over an :class:`~emtk.im_core.IO` it keeps as ``io``
    (:class:`ImApp`, and any control built the same way) is read from that,
    which :meth:`~emtk.im_core.Context.end_frame` fills in.

    Hosts: :mod:`.native` (the canvas loop's ``call_later``), :mod:`.web`
    (``setTimeout`` in ``boot.js``), :mod:`.tk_host` (``after``) and
    :mod:`.qt_host` (a single-shot ``QTimer``).
    """
    hook = getattr(app, "next_frame_in", None)
    try:
        if callable(hook):
            value = hook()
        else:
            io = getattr(app, "io", None)
            value = getattr(io, "next_frame_in", None) if io is not None else None
        return None if value is None else max(float(value), 0.0)
    except Exception:  # noqa: BLE001 - a broken clock asks for nothing
        return None


class Surface:
    """A GPU-drawn application surface, as :mod:`emtk.web` and :mod:`emtk.native` drive it.

    Coordinates in every event are **logical** pixels (CSS pixels in a page),
    the space an interface lays itself out in. Sizes handed to
    :meth:`attach` and :meth:`on_resize` are **device** pixels plus the ratio
    between the two, because that is what a surface is allocated in.

    Every ``on_*`` handler returns whether a frame is now due. A host redraws
    only when one is, so a press that changes no pixels costs no frame.
    Defaults do nothing and ask for no frame; a subclass implements what it
    answers.

    Buttons are :mod:`emtk.events`' ``*_BUTTON`` values, modifiers a mask of
    its ``*_MODIFIER`` values, keys :mod:`emtk.keys`' ``KEY_*`` values (``0``
    for a key that only types *text*). Wheel *steps* are notches, positive
    away from the user.
    """

    # -- lifecycle ------------------------------------------------------- #
    def attach(self, device, format: str, width: int, height: int,
               ratio: float) -> None:
        """Take the GPU device and the target's colour format: once, and again with a new
        device after the old one was lost (a driver reset, a graphics card that was unplugged).
        Nothing made on the old one can be used then.

        Parameters
        ----------
        device : object
            A ``GPUDevice`` from :mod:`emtk.gpu` -- ``wgpu-py``'s on the
            desktop, the browser shim's in a page. The same methods either way.
        format : str
            The colour format of the views :meth:`render` will draw into.
        width, height : int
            The target's size in device pixels.
        ratio : float
            Device pixels per logical pixel.
        """

    def on_resize(self, width: int, height: int, ratio: float) -> bool:
        """The target changed size (device pixels) or pixel ratio."""
        return True

    def render(self, view):
        """Draw one frame into *view*, a texture view of the attached format.

        May return a statistic of the frame (a quad count, say); hosts ignore
        it, and :meth:`emtk.web.page.WebPage.draw` hands it back to a caller.
        """
        raise NotImplementedError(f"{type(self).__name__} does not implement render()")

    def animating(self) -> bool:
        """Whether frames are wanted continuously (a movie, a live plot)."""
        return False

    def next_frame_in(self) -> float | None:
        """Seconds until one frame is due though no event arrives, or ``None``.

        See :func:`next_frame_in`. A host asks after a frame that was not
        :meth:`animating`, and wakes once then.
        """
        return None

    # -- input ----------------------------------------------------------- #
    def on_pointer_press(self, x: float, y: float, button: int, modifiers: int,
                         double: bool = False) -> bool:
        """A button went down; *double* for the second press of a double click."""
        return False

    def close(self) -> None:
        """Release application resources when the host's window closes."""

    def on_close_request(self) -> bool:
        """The window's close button was pressed: whether the window may close now.

        ``False`` keeps it open; the surface then asks the user (unsaved work, a
        running job) and closes itself later through the host. Default: yes.
        """
        return True

    def set_frame_request_callback(self, callback) -> None:
        """Call *callback* whenever the control wants another frame, for a host that draws only then."""
        self._frame_request_callback = callback

    def request_frame(self) -> None:
        """Wake the host after an external update, including from a worker."""
        callback = getattr(self, "_frame_request_callback", None)
        if callback is not None:
            callback()

    def on_pointer_move(self, x: float, y: float, buttons: int,
                        modifiers: int) -> bool:
        """The pointer moved; *buttons* is the mask of buttons held."""
        return False

    def on_pointer_release(self, x: float, y: float, button: int,
                           modifiers: int) -> bool:
        """A button came up."""
        return False

    def on_wheel(self, x: float, y: float, steps: int, modifiers: int) -> bool:
        """The wheel turned *steps* notches (positive away from the user)."""
        return False

    def on_key_press(self, key: int, text: str, modifiers: int) -> bool:
        """A key went down. Returns whether it was *consumed* -- see the note.

        Notes
        -----
        The browser host uses the answer to decide ``preventDefault``, so it
        must be honest: a surface that claims every key takes reload, find
        and the developer console away from the page.
        """
        return False

    def on_key_release(self, key: int, text: str, modifiers: int) -> bool:
        """A key came up. Hosts deliver this even when the surface ignored its press."""
        return False

    def on_text_compose(self, text: str, cursor: int) -> bool:
        """The OS input method's provisional text (*preedit*) changed.

        *text* is what is being composed -- a dead key's accent, an IME's
        unconverted reading -- with the input method's *cursor* in it; ``""``
        ends the composition. It is never typed: the committed text arrives
        separately as an ordinary :meth:`on_key_press` text (:mod:`emtk.ime`).
        """
        return False

    def on_files_dropped(self, paths: Sequence[str]) -> bool:
        """Files were dropped on the surface, as local paths.

        In a page the bytes have already been written to Pyodide's
        filesystem (under :data:`emtk.web.page.DROP_DIR`) and these are those
        paths -- a surface never learns the difference.
        """
        return False


class ControlSurface(Surface):
    """A control, drawn on the GPU in one draw call.

    Parameters
    ----------
    control : object
        Anything with the control contract (see the module docstring). Richer
        hooks are used when the control has them, because the classic
        contract cannot say which button went down or where the wheel was:

        ``pointer_press(x, y, button, modifiers, clicks)``,
        ``pointer_move(x, y, buttons, modifiers)``,
        ``pointer_release(x, y, button, modifiers)``,
        ``wheel(x, y, steps, modifiers)``, ``files_dropped(paths)`` and
        ``animating()``.
    font_pt : float, optional
        Point size of the interface font. By default the surface follows the
        user's setting, :func:`emtk.type_scale.ui_font_pt`, from frame to frame.
    background : tuple, optional
        0-255 RGB(A) cleared to before the control draws. By default the theme's
        ``HOST_BG`` (:mod:`emtk.theme`), read every frame.
    images : emtk.gpu_atlas.ImageAtlas, optional
        Where this surface's images are packed on the GPU; a 1024-texel atlas
        by default. A window showing one large picture -- a splash screen's art
        at device resolution -- passes a bigger one: an image that does not fit
        the atlas is declined and drawn as a blank rectangle.
    zoom : float, optional
        Interface magnification. By default the surface follows the user's
        setting, :func:`emtk.fonts.zoom`, from frame to frame: the control is laid
        out in a box ``zoom`` times smaller and drawn ``zoom`` times larger, and
        pointer positions are divided by it, so the whole interface scales
        together and every click still lands where it is drawn.
    """

    def __init__(self, control, font_pt: float | None = None,
                 background: tuple | None = None, images=None,
                 zoom: float | None = None) -> None:
        self.control = control
        self.images = images
        self._font_pt = None if font_pt is None else float(font_pt)
        self._zoom = None if zoom is None else float(zoom)
        self._background = None if background is None else tuple(background)
        self.renderer = None
        self.format: str | None = None
        self.size = (1, 1)
        self.ratio = 1.0
        self._painter = None
        self._painter_ratio: float | None = None
        self._painter_font_pt: float | None = None
        self._painter_generation: int | None = None
        self._pressed = False
        self._closed = False

    @property
    def background(self) -> tuple:
        """What the surface is cleared to: the colour given, else the theme's ``HOST_BG``."""
        if self._background is not None:
            return self._background
        from . import style as _style  # noqa: PLC0415

        return tuple(_style.HOST_BG)

    @background.setter
    def background(self, value) -> None:
        self._background = None if value is None else tuple(value)

    @property
    def font_pt(self) -> float:
        """The interface font size: the one given, else the user's setting."""
        if self._font_pt is not None:
            return self._font_pt
        from .type_scale import ui_font_pt  # noqa: PLC0415

        return ui_font_pt()

    @font_pt.setter
    def font_pt(self, value: float | None) -> None:
        self._font_pt = None if value is None else float(value)

    @property
    def zoom(self) -> float:
        """Interface magnification: the one given, else the user's setting."""
        if self._zoom is not None:
            return self._zoom
        from .fonts import zoom  # noqa: PLC0415

        return zoom()

    @zoom.setter
    def zoom(self, value: float | None) -> None:
        self._zoom = None if value is None else float(value)

    @property
    def scale(self) -> float:
        """Device pixels per interface pixel: the display's ratio times :attr:`zoom`."""
        return self.ratio * self.zoom

    # -- geometry -------------------------------------------------------- #
    def _box(self) -> tuple[float, float, float, float]:
        """The box the control is drawn in: the whole surface, in interface pixels."""
        scale = self.scale
        return (0.0, 0.0, self.size[0] / scale, self.size[1] / scale)

    def _at(self, x: float, y: float) -> tuple[float, float]:
        """A window position (logical pixels) in the control's interface pixels."""
        z = self.zoom
        return (float(x) / z, float(y) / z) if z != 1.0 else (float(x), float(y))

    def _hook(self, name: str):
        handler = getattr(self.control, name, None)
        return handler if callable(handler) else None

    # -- lifecycle ------------------------------------------------------- #
    def set_frame_request_callback(self, callback) -> None:
        """Call *callback* whenever the control wants another frame, for a host that draws only then."""
        setter = self._hook("set_frame_request_callback")
        if setter is not None:
            setter(callback)

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self.set_frame_request_callback(None)
        hook = self._hook("close")
        if hook is not None:
            hook()

    def on_close_request(self) -> bool:
        """Ask the control's ``close_request()`` hook; a control without one may close.

        A control that answers ``False`` keeps its window and is expected to
        call ``request_close()`` (:meth:`emtk.app.ImApp.request_close`) once the
        user has decided.
        """
        hook = self._hook("close_request")
        return True if hook is None else hook() is not False

    def attach(self, device, format, width, height, ratio) -> None:
        from .wgpu_host import WgpuRenderer  # noqa: PLC0415

        self.renderer = WgpuRenderer(device=device, format=format, images=self.images)
        self._painter = None
        self.format = str(format)
        self.on_resize(width, height, ratio)

    def on_resize(self, width, height, ratio) -> bool:
        self.size = (max(int(width), 1), max(int(height), 1))
        self.ratio = float(ratio) if float(ratio or 0.0) > 0.0 else 1.0
        resized = self._hook("window_resized")
        if resized is not None:
            resized(*self._box()[2:])
        return True

    def render(self, view) -> None:
        if self.renderer is None:
            raise RuntimeError("ControlSurface.render before attach()")
        # Rebuilt when the ratio changes (a window dragged to another
        # display); a stale scale draws at half size while hit tests answer
        # for full size, so every click misses by the ratio.
        # Also rebuilt when the zoom or the font settings changed (emtk.fonts).
        from .fonts import generation  # noqa: PLC0415

        font_pt = self.font_pt
        scale = self.scale
        if (self._painter is None or self._painter_ratio != scale
                or self._painter_font_pt != font_pt
                or self._painter_generation != generation()):
            self._painter = self.renderer.painter(font_pt=font_pt, scale=scale)
            self._painter_ratio = scale
            self._painter_font_pt = font_pt
            self._painter_generation = generation()
        painter = self._painter
        painter.clear()
        from .frame_errors import draw_control  # noqa: PLC0415

        draw_control(self.control, painter, *self._box())
        width, height = self.size
        self.renderer.render(painter, width, height, view,
                             background=self.background, format=self.format)

    def animating(self) -> bool:
        hook = self._hook("animating")
        return bool(hook()) if hook is not None else False

    def next_frame_in(self) -> float | None:
        return next_frame_in(self.control)

    # -- input ----------------------------------------------------------- #
    def on_pointer_press(self, x, y, button, modifiers, double=False) -> bool:
        clicks = 2 if double else 1
        x, y = self._at(x, y)
        rich = self._hook("pointer_press")
        if rich is not None:
            rich(float(x), float(y), int(button), int(modifiers), clicks)
            return True
        if button != LEFT_BUTTON:
            return False
        press = self._hook("press")
        self._pressed = True
        if press is not None:
            press(float(x), float(y), *self._box(), int(modifiers), clicks)
        return True

    def on_pointer_move(self, x, y, buttons, modifiers) -> bool:
        x, y = self._at(x, y)
        rich = self._hook("pointer_move")
        if rich is not None:
            rich(float(x), float(y), int(buttons), int(modifiers))
            return True
        name = "drag" if (self._pressed and int(buttons) & LEFT_BUTTON) else "hover"
        handler = self._hook(name)
        if handler is None:
            return False
        handler(float(x), float(y), *self._box())
        return True

    def on_pointer_release(self, x, y, button, modifiers) -> bool:
        x, y = self._at(x, y)
        rich = self._hook("pointer_release")
        if rich is not None:
            rich(float(x), float(y), int(button), int(modifiers))
            return True
        if button != LEFT_BUTTON:
            return False
        self._pressed = False
        release = self._hook("release")
        if release is not None:
            release()
        return True

    def on_wheel(self, x, y, steps, modifiers) -> bool:
        x, y = self._at(x, y)
        rich = self._hook("wheel")
        if rich is not None:
            rich(float(x), float(y), int(steps), int(modifiers))
            return True
        scroll = self._hook("scroll")
        if scroll is None or not steps:
            return False
        scroll(-WHEEL_ROWS * int(steps))
        return True

    def on_key_press(self, key, text, modifiers) -> bool:
        handler = self._hook("key")
        if handler is None:
            return False
        return bool(handler(int(key), str(text or ""), int(modifiers)))

    def on_key_release(self, key, text, modifiers) -> bool:
        handler = self._hook("key_release")
        if handler is None:
            return False
        handler(int(key), str(text or ""), int(modifiers))
        return True

    def on_text_compose(self, text, cursor) -> bool:
        handler = self._hook("compose")
        if handler is None:
            return False
        handler(str(text or ""), int(cursor))
        return True

    def on_files_dropped(self, paths) -> bool:
        # As the Qt host does: the rich hook, else the surface verb an ImApp answers for,
        # else the ``on_paths_dropped`` spelling many apps use (no flag returned).
        paths = [str(p) for p in paths]
        handler = self._hook("files_dropped")
        if handler is not None:
            return handler(paths) is not False
        handler = self._hook("on_files_dropped")
        if handler is not None:
            return bool(handler(paths))
        handler = self._hook("on_paths_dropped")
        if handler is None:
            return False
        handler(paths)
        return True


class ImApp:
    """An immediate-mode ``gui()`` as a control -- Dear ImGui's app loop, in emtk.

    Parameters
    ----------
    gui : callable
        Called with no arguments inside :func:`emtk.frame` once per drawn
        frame; it calls :mod:`emtk.im` / :mod:`emtk.implot` functions, exactly
        as ``examples/hello_world.py`` does.
    continuous : bool, optional
        Ask the host for frames continuously, as a render loop does. Off by
        default: a page or window then draws on events only, and a widget that
        animates asks for its own frames (``ctx.frame_requested``).
    style : emtk.im_core.Style, optional
        A look of this program alone; the theme's (:mod:`emtk.theme`) by default. The first
        program of a process applies the default theme, unless one was applied before.

    Notes
    -----
    Events only *record* into :attr:`io`; the next :meth:`draw` runs the
    frame that sees them, and ``end_frame`` spends the edges. That is how a
    Dear ImGui backend queues input, and it means a press and a release that
    arrive before one frame are both seen, as a click.
    """

    def __init__(self, gui: Callable[[], Any], continuous: bool = False,
                 style=None) -> None:
        from . import theme  # noqa: PLC0415
        from .im_core import IO  # noqa: PLC0415

        theme.apply_default()
        self.gui = gui
        self.continuous = bool(continuous)
        self.style = style
        self.io = IO()
        self.storage: dict = {}
        # Native ports use this lightweight registry for guided-tour targets
        # and named control rectangles.  Keep it private because some apps
        # already expose a read-only ``item_rects`` property.
        self._item_rects: dict[str, tuple[float, float, float, float]] = {}
        self.wants_frame = False
        self._frame_request_callback = None
        self.close_requested = False

    def set_frame_request_callback(self, callback) -> None:
        """Install the host's thread-safe redraw scheduler (or detach it)."""
        self._frame_request_callback = callback

    def request_frame(self) -> None:
        """Wake an idle host when queued work or data arrives outside a frame."""
        self.wants_frame = True
        if self._frame_request_callback is not None:
            self._frame_request_callback()

    def request_close(self) -> None:
        """Ask the host to close after the current frame has finished."""
        self.close_requested = True
        self.request_frame()

    def remember(self, name: str, rect=None) -> None:
        """Remember the current item's rectangle under *name*.

        Native EMTK ports use this for help tours and action targeting.  When
        no rectangle is supplied, the current immediate-mode item rectangle is
        used; an item that has not been drawn yet is simply ignored.
        """
        if rect is None:
            from . import im

            rect = im.get_item_rect()
        if rect is not None:
            target = getattr(self, "item_rects", None)
            if target is None:
                target = self._item_rects
            target[str(name)] = tuple(float(v) for v in rect)

    # -- drawing --------------------------------------------------------- #
    def draw(self, painter, x: float, y: float, w: float, h: float) -> None:
        """Draw one frame of the program into the box."""
        from .im_core import frame  # noqa: PLC0415

        input_changed = bool(any(self.io.mouse_clicked) or any(self.io.mouse_released)
                             or self.io.key_events or self.io.key or self.io.text
                             or self.io.mouse_wheel or self.io.mouse_wheel_h)
        self.io.ime_caret = None        # set again by the text widget that has the caret
        from .style import current_ambient  # noqa: PLC0415

        ambient = current_ambient()
        style, saved = self.style, {}
        if ambient:
            # A host drawing this app inside a tinted region (emtk.style.ambient_colours):
            # these colours for this frame, whatever the app's own style says.
            if style is None:
                from .im_core import Style  # noqa: PLC0415

                style = Style()
            saved = {role: style.colors.get(role) for role in ambient}
            style.colors.update(ambient)
        try:
            with frame(painter, (x, y, w, h), io=self.io, style=style,
                       storage=self.storage) as ctx:
                self.gui()
        finally:
            for role, colour in saved.items():
                if colour is None:
                    style.colors.pop(role, None)
                else:
                    style.colors[role] = colour
        # Changes made late in an input frame (closing a panel, changing a
        # tab) need one clean redraw even when the host otherwise sleeps.
        self.wants_frame = input_changed or bool(getattr(ctx, "frame_requested", False))

    def draw_child(self, painter, child, x: float, y: float, w: float, h: float,
                   *, local_coordinates: bool = False) -> None:
        """Draw another app's GUI inside a region of this app's canvas.

        The region becomes the child's main viewport, so a child that lays
        itself out against ``im.get_main_viewport()`` — a dock space, a
        filling window — fills exactly the region, and the clip keeps the
        child's overflow off the parent's chrome. Complements the child's
        ``pointer_*`` / ``wheel`` / ``key`` hooks, which the parent forwards
        with region-relative coordinates; :meth:`animating` and
        :meth:`next_frame_in` of the child should be aggregated by the parent
        so its host keeps repainting while the child animates.

        Unlike translating the host's painter (which only works where the
        painter *has* a transform — the Qt one does, the GPU one does not),
        this stays inside the painter contract: any :class:`~.painter.Painter`
        can host a child.

        With ``local_coordinates=True`` the child's viewport starts at (0, 0)
        and an OffsetPainter translates all its geometry into the region. The
        parent then forwards region-relative pointer coordinates. By default
        the viewport and forwarded pointer coordinates are in canvas space.
        """
        push = getattr(painter, "push_clip", None)
        if callable(push):
            painter.push_clip(x, y, w, h)
        try:
            if local_coordinates:
                from .offset_painter import OffsetPainter

                child.draw(OffsetPainter(painter, x, y), 0.0, 0.0, w, h)
            else:
                child.draw(painter, x, y, w, h)
        finally:
            pop = getattr(painter, "pop_clip", None)
            if callable(pop):
                painter.pop_clip()

    def animating(self) -> bool:
        """Whether another frame is wanted without any input, for instance while something moves."""
        return self.continuous or self.wants_frame

    def next_frame_in(self) -> float | None:
        """When the last frame asked to be drawn again (a tooltip's delay)."""
        return self.io.next_frame_in

    # -- the rich hooks (ControlSurface) --------------------------------- #
    @staticmethod
    def _index(button: int) -> int:
        return {LEFT_BUTTON: 0, RIGHT_BUTTON: 1, MIDDLE_BUTTON: 2}.get(int(button), -1)

    def _modifiers(self, modifiers: int) -> None:
        io = self.io
        io.key_ctrl = bool(modifiers & CONTROL_MODIFIER)
        io.key_shift = bool(modifiers & SHIFT_MODIFIER)
        io.key_alt = bool(modifiers & ALT_MODIFIER)
        io.key_super = bool(modifiers & META_MODIFIER)

    def pointer_press(self, x, y, button, modifiers=0, clicks=1) -> None:
        """The mouse *button* went down at ``(x, y)``; *clicks* is 2 for a double click."""
        i = self._index(button)
        self.io.mouse_pos = (float(x), float(y))
        self._modifiers(int(modifiers))
        if i < 0:
            return
        self.io.mouse_down[i] = True
        self.io._release_deferred[i] = False  # down again before the held-back release
        self.io.mouse_clicked[i] = True
        self.io.mouse_double_clicked[i] = int(clicks) >= 2
        self.io.mouse_clicked_pos[i] = (float(x), float(y))

    def pointer_move(self, x, y, buttons=0, modifiers=0) -> None:
        """The pointer moved to ``(x, y)`` with the *buttons* held."""
        self.io.mouse_pos = (float(x), float(y))
        self._modifiers(int(modifiers))

    def pointer_release(self, x, y, button, modifiers=0) -> None:
        """The mouse *button* was let go at ``(x, y)``."""
        i = self._index(button)
        self.io.mouse_pos = (float(x), float(y))
        self._modifiers(int(modifiers))
        if i < 0:
            return
        if self.io._release(i):
            self.request_frame()  # the release lands in the frame after the press's

    def wheel(self, x, y, steps, modifiers=0) -> None:
        """The wheel was turned by *steps* notches, positive away from the user."""
        self.io.mouse_pos = (float(x), float(y))
        # Accumulate: notches delivered between two frames all belong to the next
        # one, and the frame loop spends them when that frame ends (IO.end_event).
        self.io.mouse_wheel += float(steps)
        self._modifiers(int(modifiers))

    # -- the classic control contract (qt_host, tk_host, wgpu_host) ------ #
    def press(self, px, py, x=0.0, y=0.0, w=0.0, h=0.0, modifiers=0, clicks=1):
        """:meth:`pointer_press` of the left button. The box has no effect."""
        self.pointer_press(px, py, LEFT_BUTTON, modifiers, clicks)

    def drag(self, px, py, x=0.0, y=0.0, w=0.0, h=0.0):
        """:meth:`pointer_move` with the left button held. The box has no effect."""
        self.pointer_move(px, py, LEFT_BUTTON)

    def hover(self, px, py, x=0.0, y=0.0, w=0.0, h=0.0):
        """:meth:`pointer_move` with no button held. The box has no effect."""
        self.pointer_move(px, py, 0)

    def release(self) -> None:
        """:meth:`pointer_release` of the left button where the pointer is."""
        self.pointer_release(*self.io.mouse_pos, LEFT_BUTTON)

    def scroll(self, rows: int) -> int:
        """Turn the wheel by *rows* lines, positive down."""
        # Rows are sign-flipped notches (see WHEEL_ROWS); back to notches.
        self.io.mouse_wheel += -float(rows) / WHEEL_ROWS
        return 0

    def compose(self, text: str, cursor: int | None = None) -> bool:
        """The input method's preedit changed (:meth:`Surface.on_text_compose`).

        Kept in ``io.preedit`` / ``io.preedit_cursor`` until the next
        composition event, for the focused text widget to draw at its caret.
        A *cursor* of ``None`` is the end of the text.
        """
        text = str(text or "")
        self.io.preedit = text
        self.io.preedit_cursor = len(text) if cursor is None else max(0, min(int(cursor), len(text)))
        return bool(self.io.want_capture_keyboard)

    def ime_caret(self) -> tuple | None:
        """``(x, y, height)`` of the focused text caret last frame, else ``None`` (:mod:`emtk.ime`)."""
        return self.io.ime_caret

    def key(self, key: int, text: str = "", modifiers: int = 0) -> bool:
        """A *key* was pressed or a *text* typed. Returns whether the program uses the keyboard."""
        from .keys import typed_text  # noqa: PLC0415

        self.io.key = int(key)
        # Appended, not replaced: characters arrive one event each and a host
        # draws on demand, so several can land before the frame that spends
        # them (a page's frame takes a while in Pyodide) -- a replace kept
        # only the last and fast typing lost letters. A shortcut's letter
        # (Cmd+A arrives from a browser with text "a") types nothing.
        self.io.text += typed_text(text, modifiers)
        self.io.key_events.append((int(key), str(text or ""), int(modifiers)))
        self._modifiers(int(modifiers))
        # Honest about consumption: only while a widget holds the keyboard
        # (a focused text field), as ImGui's WantCaptureKeyboard says -- as of
        # the last frame, which is the one the user is looking at. The key is
        # recorded either way; the host draws a frame after every key.
        return bool(self.io.want_capture_keyboard)


def load_app(spec: str):
    """Resolve ``"pkg.module:factory"`` and call the factory.

    Parameters
    ----------
    spec : str
        A module path and a callable in it, joined by ``:``. The callable
        takes no arguments.

    Returns
    -------
    object
        Whatever the factory returned -- a control or a :class:`Surface`.

    Raises
    ------
    ValueError
        If *spec* is not ``module:attribute``.
    """
    module_name, sep, attribute = str(spec).partition(":")
    if not sep or not module_name or not attribute:
        raise ValueError(
            f"an app spec is 'package.module:factory', got {spec!r}"
        )
    target: Any = importlib.import_module(module_name)
    for part in attribute.split("."):
        target = getattr(target, part)
    if not callable(target):
        raise TypeError(f"{spec} is not callable")
    return target()


def as_surface(app, **options) -> Surface:
    """*app* as a :class:`Surface`: itself if it is one, else a :class:`ControlSurface`.

    Parameters
    ----------
    app : object
        A :class:`Surface`, or anything with ``draw(painter, x, y, w, h)``.
    **options
        Passed to :class:`ControlSurface` (``font_pt``, ``background``).

    Raises
    ------
    TypeError
        If *app* is neither.
    """
    if isinstance(app, Surface):
        return app
    if callable(getattr(app, "draw", None)):
        return ControlSurface(app, **options)
    raise TypeError(
        f"{type(app).__name__} is neither an emtk.app.Surface nor a control "
        "with draw(painter, x, y, w, h)"
    )
