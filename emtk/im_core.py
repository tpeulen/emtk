"""``emtk.im_core``: the immediate-mode context -- the reference's `imgui.cpp`.

Every ImGui widget is written against a handful of ambient things: the draw
list, ``ImGuiIO`` (mouse position, buttons, clicks, modifiers, delta time), a
layout cursor (``ItemSize / SameLine / Indent``), an ID stack (``PushID``),
per-widget storage (``ImGuiStorage``), the style, popups and tooltips, and
``ButtonBehavior`` -- the one press primitive under every button, slider and
drag. emtk's controls are retained objects with explicit boxes and no ambient
state, on purpose. This module is the bridge:

* :class:`IO` -- the per-event / per-frame snapshot a port reads;
* :class:`Context` -- ``ctx.draw`` (a :class:`~.drawlist.DrawList`), ``ctx.io``,
  ``ctx.layout`` (a :class:`~.layout.Layout`), ``ctx.style``, ``ctx.storage``,
  ``push_id / pop_id / get_id``, ``item_size / item_add /
  is_item_hovered / is_item_active / is_item_clicked``, ``button_behavior``,
  ``begin_child / end_child``, ``open_popup / begin_popup / end_popup``,
  ``set_tooltip``, ``request_frame``;
* :class:`ImWidget` -- wraps ``def widget(ctx, ...)`` as a retained
  :class:`~.control.Control`: its ``draw`` fills the IO with the last known
  pointer state and replays the function; ``press / drag / release / key /
  scroll`` update the IO and replay it once more so the port sees the event
  the way ImGui would (hovered this frame, mouse down this frame...).

A port is therefore: transliterate the C++ body as ``def my_widget(ctx, label,
value)`` using ``ctx.draw.add_*``, ``ctx.io.*``, ``ctx.layout.*``, then
``MyWidget = ImWidget(my_widget)`` and use it like any emtk control. The
scaffolder ``tools/port_imgui_widget.py`` emits both shapes.
"""
from __future__ import annotations

import threading
import time
import weakref
from dataclasses import dataclass, field
from contextlib import contextmanager
from typing import Any, Callable, Optional

from .control import Control
from .drawlist import DrawList
from .events import LEFT_BUTTON, MIDDLE_BUTTON, RIGHT_BUTTON
from .keys import KEY_ENTER, KEY_RETURN, KEY_SPACE
from . import boxes
from . import style as _style
from .layout import Layout, LayoutStyle
from .painter import Painter, clip_depth
from .style import hit

__all__ = ["IO", "BackendFlags", "Col", "ConfigFlags", "Context", "ImWidget",
           "ItemFlags", "Style", "painter_capabilities", "split_label",
           "ButtonFlags", "create_context", "set_current_context",
           "get_current_context", "frame", "get_io", "get_style",
           "get_window_draw_list", "get_foreground_draw_list",
           "get_background_draw_list", "PLACE_FRAME", "PLACE_CASCADE",
           "CASCADE_SIZE", "CASCADE_STEP", "CASCADE_FRACTION"]

Rect = tuple[float, float, float, float]

#: Placement for a window opened with no box: it *is* the frame, and keeps
#: being the frame when the host is resized. The default, and what a single
#: full-window application wants -- one window, filling its host, following
#: it.
PLACE_FRAME = "frame"

#: Placement for a window opened with no box: it is placed **once**, at a
#: stepped offset inside the frame, and then keeps that box. What an
#: application with floating sub-windows wants: without it every one of them
#: takes the whole frame and they draw on top of each other and of the main
#: window, which is exactly one window's worth of visible interface no
#: matter how many were opened.
PLACE_CASCADE = "cascade"

#: The size a cascaded window is first given, in the frame's units. Big
#: enough to hold a handful of rows and a plot, small enough that several
#: fit on a modest frame; a window that wanted more says so with
#: ``set_next_window_size`` or ``auto_resize``.
CASCADE_SIZE = (360.0, 260.0)

#: The most of the frame a cascaded window takes on each axis.
#: :data:`CASCADE_SIZE` is a ceiling and this is the other bound: on a small
#: frame a fixed size leaves room for exactly one window, every window lands
#: in the only place that fits, and the cascade is back to the pile it
#: exists to avoid.
CASCADE_FRACTION = 0.6

#: How far each cascaded window is offset from the one before, and the
#: margin the first one starts at. Cascading rather than stacking is what
#: makes the window *underneath* reachable: identical boxes hide each other
#: completely, and a title bar's worth of offset is enough to grab.
CASCADE_STEP = 28.0


def _intersect_rects(a, b):
    """The overlap of two ``(x, y, w, h)`` rectangles (zero-sized when they do not meet)."""
    x0, y0 = max(a[0], b[0]), max(a[1], b[1])
    x1, y1 = min(a[0] + a[2], b[0] + b[2]), min(a[1] + a[3], b[1] + b[3])
    return (x0, y0, max(x1 - x0, 0.0), max(y1 - y0, 0.0))


class ButtonFlags:
    """How :meth:`Context.button_behavior` treats a press."""

    NONE = 0
    MOUSE_BUTTON_LEFT = 1 << 0
    MOUSE_BUTTON_RIGHT = 1 << 1
    MOUSE_BUTTON_MIDDLE = 1 << 2
    PRESSED_ON_CLICK = 1 << 4         # return pressed on the down edge
    PRESSED_ON_RELEASE = 1 << 5       # (default) on the up edge, if still inside
    REPEAT = 1 << 6                   # pressed again while held (needs ticks)
    ALLOW_OVERLAP = 1 << 7
    NO_HOLDING_ACTIVE_ID = 1 << 8
    #: Text fields own Enter and Space rather than activating as buttons.
    NO_NAV_ACTIVATE = 1 << 9


@dataclass
class IO:
    """What a port reads about the pointer, the keys and the clock."""

    mouse_pos: tuple[float, float] = (-1.0, -1.0)
    #: Buttons currently held: index 0 left, 1 right, 2 middle.
    mouse_down: list[bool] = field(default_factory=lambda: [False, False, False])
    #: Went down / came up in *this* delivery.
    mouse_clicked: list[bool] = field(default_factory=lambda: [False, False, False])
    mouse_released: list[bool] = field(default_factory=lambda: [False, False, False])
    mouse_double_clicked: list[bool] = field(default_factory=lambda: [False, False, False])
    mouse_clicked_pos: list[tuple[float, float]] = field(default_factory=lambda: [(-1.0, -1.0)] * 3)
    #: Releases held back one frame (:meth:`_release`): the press they end has not been seen yet.
    _release_deferred: list[bool] = field(default_factory=lambda: [False, False, False])
    #: ``io.MousePos`` last frame -- what makes ``MouseDelta`` a delta.
    mouse_pos_prev: tuple[float, float] = (-1.0, -1.0)
    #: Where the pointer was when this frame began; becomes
    #: :attr:`mouse_pos_prev` at the next :meth:`begin_frame`.
    mouse_pos_frame: tuple[float, float] = (-1.0, -1.0)
    #: ``io.FontGlobalScale``: the atlas is one bitmap face, so this stays 1.
    font_global_scale: float = 1.0
    mouse_wheel: float = 0.0
    mouse_wheel_h: float = 0.0
    key_ctrl: bool = False
    key_shift: bool = False
    key_alt: bool = False
    key_super: bool = False
    #: The key delivered this event (a ``emtk.keys`` constant or a character code), else 0.
    key: int = 0
    text: str = ""
    #: Every key since the last frame, in order, as ``(key, text, modifiers)``
    #: -- ImGui's input queue. :attr:`key` keeps only the last one, and a text
    #: field fed faster than it draws (a page in Pyodide) needs them all:
    #: Cmd+A then "x" is a replace, "x" then Cmd+A is not.
    key_events: list = field(default_factory=list)
    #: ``io.WantTextInput``: a text field had the keyboard last frame. A page
    #: reads it to decide whether Cmd+C/X/V are a field's or the browser's.
    want_text_input: bool = False
    #: The input method's provisional text and its cursor (:mod:`emtk.ime`).
    #: Not a per-event edge: it stays until the next composition event, and
    #: the focused text widget draws it at its caret without typing it.
    preedit: str = ""
    preedit_cursor: int = 0
    #: Where the focused text widget's caret was drawn last frame, as
    #: ``(x, y, height)`` in canvas coordinates, else ``None``: a host tells the
    #: OS so the input method's candidate window opens beside the text.
    ime_caret: Optional[tuple] = None
    delta_time: float = 1.0 / 60.0
    now: float = 0.0
    frame_count: int = 0
    #: Who owns the clock. Dear ImGui does not read one: the backend sets
    #: ``io.DeltaTime`` before ``NewFrame`` and the context accumulates it into
    #: ``g.Time``. Set this ``False`` and do the same -- which is what a test,
    #: a recorded session or a fixed-step renderer needs, and what a port of a
    #: timing-dependent widget (a repeating button, an animation) needs in
    #: order to be *testable* at all.
    wall_clock: bool = True
    #: ``io.ConfigFlags`` -- what the application asked for.
    config_flags: int = field(default_factory=lambda: ConfigFlags.NAV_ENABLE_KEYBOARD)
    #: ``io.BackendFlags`` -- what the painter in hand can do. Filled in by
    #: the context each frame, so it is never a stale promise.
    backend_flags: int = 0
    #: ``io.WantCaptureMouse`` / ``WantCaptureKeyboard``.
    want_capture_mouse: bool = False
    want_capture_keyboard: bool = False
    #: Seconds from this frame until the next one is due although no event
    #: arrives -- a tooltip whose delay runs out then -- or ``None``. Set by
    #: :meth:`Context.end_frame` from :meth:`Context.request_frame_at`; a host
    #: reads it (:func:`emtk.app.next_frame_in`) and schedules one wake-up.
    next_frame_in: Optional[float] = None
    #: ``ImGui::GetMouseCursor``: the pointer shape the frame asks for, one of
    #: :data:`emtk.flags.MouseCursor` (``0`` the arrow). Reset to the arrow when the
    #: outermost frame begins; a widget under the pointer (a splitter, a window
    #: edge) sets it; a host reads it after the frame (:func:`emtk.app.mouse_cursor`).
    mouse_cursor: int = 0
    #: Frames currently open on this IO. A frame drawn *inside* another one on the same IO
    #: (a child app sharing its parent's input) is part of the outer frame; the one-shot
    #: edges are spent when the outermost frame ends (:meth:`Context.end_frame`).
    frames_open: int = field(default=0, repr=False, compare=False)

    #: The one-shot inputs: delivered once, seen by exactly one frame, then spent by the
    #: frame loop -- never by the widget that reads them. A widget may still zero one to
    #: keep it from a widget drawn *later in the same frame* (a scroll area taking the
    #: wheel from the page around it); that is routing, not clearing.
    ONE_SHOT = ("mouse_clicked", "mouse_released", "mouse_double_clicked",
                "mouse_wheel", "mouse_wheel_h", "key", "text", "key_events")

    def begin_frame(self, now: Optional[float] = None) -> None:
        """Take the state of the pointer and the time for a new frame. *now* is the time in seconds, by
        default that of the system.
        """
        # ``NewFrame``: ``MouseDelta = MousePos - MousePosPrev``, then
        # ``MousePosPrev = MousePos``. Copying the *current* position into
        # ``mouse_pos_prev`` here -- what this did -- made the delta zero in
        # every frame whose pointer was moved by the host between frames,
        # which is every frame: a drag that pans or rotates by the delta
        # never moved. The previous frame's position is kept instead.
        self.mouse_pos_prev = tuple(self.mouse_pos_frame)
        self.mouse_pos_frame = tuple(self.mouse_pos)
        if now is not None:
            self.delta_time = max(1e-6, float(now) - self.now) if self.now else 1.0 / 60.0
            self.now = float(now)
        elif self.wall_clock:
            t = time.monotonic()
            self.delta_time = max(1e-6, t - self.now) if self.now else 1.0 / 60.0
            self.now = t
        else:
            self.now += self.delta_time
        self.frame_count += 1

    @property
    def mouse_delta(self) -> tuple[float, float]:
        """``io.MouseDelta``: this frame's pointer move, since last frame.

        Zero when either position is unknown (``(-1, -1)``), as ImGui gives
        zero for an invalid ``MousePos`` -- otherwise the first frame after
        the pointer enters would jump by its whole coordinate.
        """
        if (tuple(self.mouse_pos) == (-1.0, -1.0)
                or tuple(self.mouse_pos_prev) == (-1.0, -1.0)):
            return (0.0, 0.0)
        return (self.mouse_pos[0] - self.mouse_pos_prev[0],
                self.mouse_pos[1] - self.mouse_pos_prev[1])

    def end_event(self) -> None:
        """Spend every one-shot input (:attr:`ONE_SHOT`): the frame that saw them is over.

        The wheel included. It used to be kept "until a widget consumed it", and a widget
        that reads the wheel without zeroing it (a plot zooming, a spin field stepping)
        then applied the same notch again on every later frame -- while the app, seeing a
        wheel still set, asked the host for yet another frame. One notch zoomed until the
        pointer left the plot.
        """
        self.mouse_clicked = [False, False, False]
        self.mouse_released = [False, False, False]
        self.mouse_double_clicked = [False, False, False]
        for i, deferred in enumerate(self._release_deferred):
            if deferred:
                # The frame that just ended saw the press with the button held; the next one
                # sees the release.
                self._release_deferred[i] = False
                self.mouse_down[i] = False
                self.mouse_released[i] = True
        self.mouse_wheel = 0.0
        self.mouse_wheel_h = 0.0
        self.key = 0
        self.text = ""
        self.key_events = []

    def _release(self, button: int) -> bool:
        """The host saw *button* come up; returns whether the release waits for a frame.

        A press and its release that arrive between two frames (a trackpad tap, a fast
        click, a busy frame) must not reach the same frame: it would see the press with
        the button already up, and every widget that acts on the *held* button -- a
        slider set by a click, a drag, a text field taking focus -- did nothing. ImGui's
        input queue trickles them over two frames for the same reason; here the release
        is held back until the frame that saw the press has ended (:meth:`end_event`).
        """
        if self.mouse_clicked[button]:
            self._release_deferred[button] = True
            return True
        self.mouse_down[button] = False
        self.mouse_released[button] = True
        return False

    def one_shot_state(self) -> tuple:
        """The one-shot inputs as a comparable tuple (all spent equals ``IO().one_shot_state()``)."""
        return tuple(tuple(v) if isinstance(v, list) else v
                     for v in (getattr(self, name) for name in self.ONE_SHOT))

    def mouse_drag_delta(self, button: int = 0) -> tuple[float, float]:
        """How far the pointer has moved since the *button* went down, ``(x, y)``."""
        ox, oy = self.mouse_clicked_pos[button]
        return (self.mouse_pos[0] - ox, self.mouse_pos[1] - oy)


class Col:
    """``ImGuiCol_``: the style colour a widget draws itself with.

    Indices rather than names, as in the reference, so ``push_style_color``
    takes the same first argument a C++ port passes. The defaults come from
    :mod:`emtk.style`, which already carries Dear ImGui's own palette
    (``FRAME_BG``, ``BUTTON_HOVERED``, ``CHECK_MARK`` = 66,150,250).
    """

    TEXT = 0
    TEXT_DISABLED = 1
    WINDOW_BG = 2
    POPUP_BG = 3
    BORDER = 4
    FRAME_BG = 5
    FRAME_BG_HOVERED = 6
    FRAME_BG_ACTIVE = 7
    TITLE_BG = 8
    TITLE_BG_ACTIVE = 9
    MENU_BAR_BG = 10
    SCROLLBAR_BG = 11
    SCROLLBAR_GRAB = 12
    CHECK_MARK = 13
    SLIDER_GRAB = 14
    SLIDER_GRAB_ACTIVE = 15
    BUTTON = 16
    BUTTON_HOVERED = 17
    BUTTON_ACTIVE = 18
    HEADER = 19
    HEADER_HOVERED = 20
    HEADER_ACTIVE = 21
    SEPARATOR = 22
    SEPARATOR_HOVERED = 23
    SEPARATOR_ACTIVE = 24
    TAB = 25
    TAB_SELECTED = 26
    PLOT_LINES = 27
    PLOT_HISTOGRAM = 28
    NAV_HIGHLIGHT = 29
    COUNT = 30


def _metric(name: str):
    """A field of :class:`Style` that starts as the theme has it (:data:`emtk.style.METRICS`)."""
    def value():
        return _style.METRICS[name]

    return field(default_factory=value)


def _default_shadow() -> tuple:
    return tuple(_style.SHADOW)


def _default_colors() -> dict[int, tuple]:
    return {
        Col.TEXT: _style.TEXT,
        Col.TEXT_DISABLED: _style.TEXT_DISABLED,
        Col.WINDOW_BG: _style.WINDOW_BG,
        Col.POPUP_BG: _style.POPUP_BG,
        Col.BORDER: _style.BORDER,
        Col.FRAME_BG: _style.FRAME_BG,
        Col.FRAME_BG_HOVERED: _style.FRAME_BG_HOVERED,
        Col.FRAME_BG_ACTIVE: _style.FRAME_BG_ACTIVE,
        Col.TITLE_BG: _style.TITLE_BG,
        Col.TITLE_BG_ACTIVE: _style.TITLE_BG_ACTIVE,
        Col.MENU_BAR_BG: _style.MENU_BAR_BG,
        Col.SCROLLBAR_BG: _style.SCROLLBAR_BG,
        Col.SCROLLBAR_GRAB: _style.SCROLLBAR_GRAB,
        Col.CHECK_MARK: _style.CHECK_MARK,
        Col.SLIDER_GRAB: _style.SLIDER_GRAB,
        Col.SLIDER_GRAB_ACTIVE: _style.SLIDER_GRAB_ACTIVE,
        Col.BUTTON: _style.BUTTON,
        Col.BUTTON_HOVERED: _style.BUTTON_HOVERED,
        Col.BUTTON_ACTIVE: _style.BUTTON_ACTIVE,
        Col.HEADER: _style.HEADER,
        Col.HEADER_HOVERED: _style.HEADER_HOVERED,
        Col.HEADER_ACTIVE: _style.HEADER_ACTIVE,
        Col.SEPARATOR: _style.SEPARATOR,
        Col.SEPARATOR_HOVERED: _style.SEPARATOR_HOVERED,
        Col.SEPARATOR_ACTIVE: _style.SEPARATOR_ACTIVE,
        Col.TAB: _style.TAB,
        Col.TAB_SELECTED: _style.TAB_SELECTED,
        Col.PLOT_LINES: _style.PLOT_LINES,
        Col.PLOT_HISTOGRAM: _style.PLOT_HISTOGRAM,
        Col.NAV_HIGHLIGHT: _style.NAV_CURSOR,
    }


class ConfigFlags:
    """``ImGuiConfigFlags_``: what the *application* has turned on."""

    NONE = 0
    NAV_ENABLE_KEYBOARD = 1 << 0
    NAV_ENABLE_GAMEPAD = 1 << 1
    NO_MOUSE = 1 << 4
    NO_MOUSE_CURSOR_CHANGE = 1 << 5
    DOCKING_ENABLE = 1 << 6


class BackendFlags:
    """``ImGuiBackendFlags_``: what the backend can actually do.

    emtk has one backend -- the Painter -- and its optional operations are
    exactly what these say. They are filled in from the painter in hand, so a
    port can ask "can I draw an image here?" and get a true answer instead of
    finding out by the picture being wrong.
    """

    NONE = 0
    HAS_GAMEPAD = 1 << 0
    HAS_MOUSE_CURSORS = 1 << 1
    HAS_SET_MOUSE_POS = 1 << 2
    RENDERER_HAS_VTX_OFFSET = 1 << 3
    RENDERER_HAS_TEXTURES = 1 << 4
    #: emtk's own: the Painter's optional operations.
    RENDERER_HAS_IMAGES = 1 << 8
    RENDERER_HAS_FONTS = 1 << 9
    RENDERER_HAS_ROTATED_TEXT = 1 << 10


class ItemFlags:
    """``ImGuiItemFlags_``: what the *next* items behave like."""

    NONE = 0
    BUTTON_REPEAT = 1 << 0
    DISABLED = 1 << 1
    #: ``ImGuiItemFlags_LiveEditOnInput*``: report a change while the value is
    #: being dragged or typed, rather than only when the widget is let go.
    LIVE_EDIT_ON_INPUT = 1 << 2
    LIVE_EDIT_ON_INPUT_TEXT = 1 << 3
    LIVE_EDIT_ON_INPUT_SCALAR = 1 << 4
    NO_NAV = 1 << 5
    NO_TAB_STOP = 1 << 6


#: All active Style instances across the running process (updated by theme/stylesheet changes).
_ACTIVE_STYLES: weakref.WeakSet[Style] = weakref.WeakSet()


#: :func:`emtk.painter.colour_bytes`, bound by :meth:`Style.color` on first use.
_colour_bytes = None


@dataclass(eq=False)
class Style:
    """``ImGuiStyle``, in pixels and 0-255 colours.

    The colours are a stack, not constants: a widget that reads
    ``style.color(Col.BUTTON)`` can be recoloured around a call, which is what
    ``PushStyleColor``/``PopStyleColor`` are for and what the demo's row of
    seven coloured buttons needs.
    """

    #: The same defaults :class:`~emtk.layout.LayoutStyle` lays rows out with.
    frame_padding: tuple[float, float] = _metric("frame_padding")
    item_spacing: tuple[float, float] = _metric("item_spacing")
    item_inner_spacing: tuple[float, float] = _metric("item_inner_spacing")
    #: ``TouchExtraPadding``: how far beyond its box a control is still hit. Where two controls
    #: claim a place, the first one drawn has it.
    touch_extra_padding: tuple[float, float] = _metric("touch_extra_padding")
    frame_rounding: float = _metric("frame_rounding")
    #: ``WindowRounding``: the corners of floating windows, menus and tooltips.
    window_rounding: float = _metric("window_rounding")
    #: ``FrameBorderSize``: an outline in ``Col.BORDER`` around buttons, check
    #: boxes and fields. Zero (the dark theme) draws none; a light desktop
    #: theme needs it, since a white field on a pale window has no edge. A style made
    #: without one takes the theme's (:data:`emtk.style.METRICS`, :mod:`emtk.theme`).
    frame_border_size: float = _metric("frame_border_size")
    #: ``WindowPadding``: the room between the outline of a window and its content, left and
    #: right, above and below. ``push_style_var("window_padding", (0.0, 0.0))`` before ``begin``
    #: gives the content of one window its whole box. A menu bar runs from edge to edge anyway.
    window_padding: tuple[float, float] = _metric("window_padding")
    #: ``WindowBorderSize``: the outline of a window's box (1, as the reference).
    window_border_size: float = _metric("window_border_size")
    #: Offset of the shadow rectangle, in logical pixels.
    window_shadow_size: float = _metric("window_shadow_size")
    window_shadow_color: tuple = field(default_factory=lambda: _default_shadow())
    grab_min_size: float = 12.0
    grab_rounding: float = _metric("grab_rounding")
    #: What ``BeginDisabled`` multiplies colours by, as ``ImGuiStyle`` does.
    disabled_alpha: float = 0.6
    #: Seconds the pointer rests on an item before its tooltip shows.
    tooltip_delay: float = 0.5
    #: Seconds after a tooltip was last shown in which the next item's
    #: tooltip shows at once (the "warm" state of desktop toolkits).
    tooltip_grace: float = 0.6
    #: Widest a tooltip's text runs before it wraps, in logical pixels.
    tooltip_max_width: float = 360.0
    colors: dict = field(default_factory=_default_colors)

    def __post_init__(self) -> None:
        _ACTIVE_STYLES.add(self)

    def color(self, which, default=(200, 200, 200, 255)):
        """The colour of the role *which* (:class:`Col`), or *default* when the style has none."""
        global _colour_bytes
        if _colour_bytes is None:  # painter imports this module: bound on first use
            from .painter import colour_bytes as _colour_bytes
        return _colour_bytes(self.colors.get(which, default))



def split_label(label: str) -> tuple[str, str]:
    """``"Title###id"`` -> ``("Title", "id")``; ``"Title##x"`` -> ``("Title", "Title##x")``.

    Dear ImGui's two markers, and they mean different things: ``##`` hides the
    rest from the *label* while keeping it in the id, so two things can be
    called the same and still be told apart; ``###`` replaces the id outright,
    so a label that changes every frame keeps one identity. Without the second,
    the demo's animated title creates a new window sixty times a second.
    """
    if "###" in label:
        shown, _, key = label.partition("###")
        return (shown, key)
    if "##" in label:
        return (label.split("##", 1)[0], label)
    return (label, label)


def painter_capabilities(painter) -> int:
    """``io.BackendFlags`` for the painter in hand."""
    flags = BackendFlags.HAS_MOUSE_CURSORS
    if callable(getattr(painter, "image", None)):
        flags |= BackendFlags.RENDERER_HAS_IMAGES | BackendFlags.RENDERER_HAS_TEXTURES
    if callable(getattr(painter, "set_font", None)):
        flags |= BackendFlags.RENDERER_HAS_FONTS
    if callable(getattr(painter, "text_rotated", None)):
        flags |= BackendFlags.RENDERER_HAS_ROTATED_TEXT
    return flags


@dataclass
class _Window:
    """``ImGuiWindow``, cut down to what ordering and hit-testing need.

    One entry in the context's display list. ``no_mouse_inputs`` is
    ``ImGuiWindowFlags_NoMouseInputs``: drawn, never hit. Saying it with a flag
    on the entry rather than by leaving the window out of a second list is the
    whole point -- a second list is the thing that drifts out of step with the
    first, and then what you see is not what you can click.
    """

    name: str
    box: Rect
    #: True when the window was never given a box of its own, and so takes
    #: the frame's. Such a window has to *keep* taking it: the box is stored
    #: across frames, and a stored box does not follow a host that resized.
    #: Without this the first frame's size is the size forever -- the content
    #: stops at the old edge and the rest of a widened window is blank.
    follows_frame: bool = False
    #: True when the box was decided **once** and is the window's to keep --
    #: by a cascade placement, or by a ``SetNextWindowPos``/``Size`` under
    #: any condition but ``Always``.
    #:
    #: This sits *beside* :attr:`follows_frame` rather than replacing it,
    #: and the two are not each other's opposite. A window handed an
    #: explicit box on every ``begin`` follows neither the frame nor its own
    #: memory: the caller drives it, and it is not sticky. A single
    #: full-window application still wants the frame-following case, which is
    #: why that is the default and this is opt-in -- see
    #: :meth:`Context.set_window_placement`.
    sticky: bool = False
    #: What is *drawn* in the title bar. ``Begin("Animated title 3###Anim")``
    #: shows the left part and keeps its identity in the right, so a title that
    #: changes every frame does not make a new window every frame; and
    #: ``Begin("Same title##1")`` shows one title under two identities.
    title: str = ""
    active: bool = True
    #: Whether it was drawn on the *previous* frame. False for a window that
    #: has just been created, which is what makes `IsWindowAppearing` answer --
    #: defaulted to True, a window could never be new.
    was_active: bool = False
    hidden: bool = False
    no_mouse_inputs: bool = False
    #: What :attr:`Style.window_padding` left between the box and the content this frame.
    padding: tuple[float, float] = (0.0, 0.0)
    #: Where the next item goes, and how far the content reaches.
    scroll: tuple[float, float] = (0.0, 0.0)
    content_size: tuple[float, float] = (0.0, 0.0)
    #: ``ImGuiWindowFlags_AlwaysAutoResize``: the box follows the content.
    auto_resize: bool = False
    #: ``SetNextWindowSizeConstraints``: the bounds auto-resize stays inside.
    size_min: tuple[float, float] | None = None
    size_max: tuple[float, float] | None = None
    #: Which dock node this window is in, if any, and whether it is the tab on
    #: top of that node this frame.
    dock_id: int = 0
    dock_tab_active: bool = True


#: What other modules keep open between a begin and its end: ``(mark, unwind)`` pairs (:func:`hold_open`).
_HELD_OPEN: list[tuple[Callable, Callable]] = []


def hold_open(mark: Callable[["Context"], Any], unwind: Callable[["Context", Any], None]) -> None:
    """Register a stack of another module with :meth:`Context.unwind`.

    ``mark(ctx)`` returns how much is open now, ``unwind(ctx, before)`` closes what was opened
    since it returned *before*, and everything for ``None`` (the module was imported in between).
    Plots, node editors and the pushes of :mod:`emtk.im` do this.
    """
    _HELD_OPEN.append((mark, unwind))


#: So many entries of a context's storage are never looked through for empty ones.
STORE_FLOOR = 4096


class Context:
    """The ambient state an ImGui-style function reads, made explicit and per-call.

    Parameters
    ----------
    painter : Painter
        Where to draw; ``ctx.draw`` wraps it.
    box : (x, y, w, h)
        The region the widget lays out inside (the retained control's box).
    io, style, storage
        Shared across calls by :class:`ImWidget`; a bare ``Context`` makes fresh ones.
    """

    def __init__(self, painter: Painter, box: Rect, io: Optional[IO] = None,
                 style: Optional[Style] = None, storage: Optional[dict] = None,
                 layout_style: Optional[LayoutStyle] = None) -> None:
        self.p = painter
        self.draw = DrawList(painter)
        self.io = io if io is not None else IO()
        self.style = style if style is not None else Style()
        self.storage: dict = storage if storage is not None else {}
        self.box = box
        self.layout = Layout(painter, *box, style=layout_style)
        self._ids: list[Any] = []
        self._last_item: Optional[Rect] = None
        self._last_item_disabled = False
        self._last_item_hovered: Optional[bool] = None      #: for an item without an id
        self._last_id: Any = None
        self._child: list[tuple[Layout, Rect]] = []
        #: The items of this frame that are not wholly in sight, each with the regions it lies in.
        self._out_of_sight: dict = {}
        self.hovered_id: Any = None
        self.active_id: Any = self.storage.get("__active_id__")
        self.frame_requested = False
        #: The earliest :attr:`IO.now` a frame is due at without an event
        #: (:meth:`request_frame_at`), or ``None``.
        self.frame_due_at: Optional[float] = None
        self._popups: dict = self.storage.setdefault("__popups__", {})
        self._context_popup_stack: list[str] = []
        self._context_popup_builds: dict[str, list] = {}
        self._submenu_stack: list[dict] = []
        self._menu_entry_stack: list[list] = []
        #: The title box of each open menu, innermost last: ``end_menu`` makes
        #: it the last item again, as ``EndMenu`` does, so ``get_item_rect``
        #: after a menu names its title, not the last row inside it.
        self._menu_title_stack: list[tuple] = []
        self._context_popup_last_item = None
        self.tooltip: Optional[str] = None
        #: Optional ``(x, y)`` arrays drawn beneath the tooltip text.
        self.tooltip_plot: Any = None
        #: The item :attr:`tooltip` belongs to: what "the pointer rests on
        #: the same item" compares (:mod:`emtk.tooltip`).
        self.tooltip_owner: Any = None
        #: Where the tooltip was drawn this frame, or ``None``.
        self.box_tooltip: Optional[Rect] = None
        #: `g.HoveredId` from the frame before. ImGui answers "is this item
        #: hovered" from the id claimed *this* frame, but a widget submitted
        #: before the pointer moved needs last frame's answer; ImGui keeps both
        #: (`g.HoveredIdPreviousFrame`).
        self.item_flags = ItemFlags.NONE
        #: Keyboard navigation. `nav_id` is the focused item; the ring is the
        #: order items were submitted in, which *is* the tab order -- the
        #: reference derives it the same way rather than keeping a second list.
        self.nav_id: Any = self.storage.get("__nav_id__")
        self.nav_ring: list = []
        self._nav_windows: dict = {}
        self.nav_request = 0          # -1 back, +1 forward, 0 none
        #: Where the focused item was drawn this frame (``None`` until it is submitted): what a
        #: list that moves the focus with the arrow keys scrolls into view.
        self.nav_rect: Optional[Rect] = None
        self.nav_focus_next = False   # `SetKeyboardFocusHere`
        self.nav_visible = True
        self._style_stack: list = []
        self._item_flag_stack: list[int] = []
        self._next_item_width: Optional[float] = None
        self._align_text_to_frame = False
        #: How long a held repeating button waits, then how often it fires --
        #: ImGui's `KeyRepeatDelay` / `KeyRepeatRate`.
        self.key_repeat_delay = 0.275
        self.key_repeat_rate = 0.050
        self.hovered_id_previous_frame: Any = None
        #: `g.ActiveIdPreviousFrame`. Without it "did this item just become
        #: active" cannot be told from "is it active", and "did it just stop"
        #: cannot be told from "it is not active" -- which made
        #: `is_item_deactivated` true for every item that had never been
        #: touched.
        self.active_id_previous_frame: Any = None
        #: The fields typed into in this frame. Such a field stays the active item until its editing
        #: ends, not only while the mouse button is down in it.
        self._typed_into: set = set()
        self._edited: set = set()
        self._toggled: Any = None
        self.hovered_id_allow_overlap = False
        self.active_id_allow_overlap = False
        #: The window stack. One list in display order, exactly as ImGui's
        #: `g.Windows`: painting walks it forward and hit-testing walks it
        #: backward (`FindHoveredWindowEx`), so what is drawn last is what
        #: takes the click, and no second ordering can drift from it.
        self.windows: list[_Window] = self.storage.setdefault("__windows__", [])
        #: How a window with no box of its own is first placed -- see
        #: :meth:`set_window_placement`. In the storage rather than on the
        #: context because a context lives one frame and this has to outlive
        #: the frame that set it.
        self.storage.setdefault("__window_placement__", PLACE_FRAME)
        self.hovered_child: Any = None
        self.hovered_child_previous_frame: Any = self.storage.get("__hovered_child__")
        self.hovered_window: Optional[_Window] = None
        self._window_stack: list[_Window] = []
        self.current_window: Optional[_Window] = None
        self.clip_rect: Rect = box
        #: This frame's overlays: ``(key, draw)`` pairs run by
        #: :meth:`draw_overlays` after everything else -- see :meth:`add_overlay`.
        self._overlays: list[tuple[Any, Callable[["Context"], bool]]] = []
        #: The pointer and keys held back from the frame while an overlay is
        #: open, handed to the overlays when they run.
        self._overlay_input: Optional[dict] = None
        #: True while :meth:`draw_overlays` runs.
        self.in_overlay = False

    # -- the frame ------------------------------------------------------------ #
    def new_frame(self, now: Optional[float] = None) -> None:
        """``ImGui::NewFrame``: age the ids and find the hovered window."""
        self.io.frames_open += 1
        if self.io.frames_open == 1:
            self.io.begin_frame(now)
            self.io.mouse_cursor = 0
        self.io.backend_flags = painter_capabilities(self.p)
        self._out_of_sight.clear()
        self.hovered_id_previous_frame = self.hovered_id
        self.active_id_previous_frame = self.active_id
        self._typed_into, self._edited, self._toggled = set(), set(), None
        edited, entered = self.storage.get("__edited__"), self.storage.pop("__entered__", None)
        if edited:      # what was edited is known until the item lets go
            still = self.storage.get("__typed_into__", ())
            edited.intersection_update([i for i in edited if i != entered and (i == self.active_id or i in still)])
        self.hovered_id = None
        self.hovered_id_allow_overlap = False
        self._active_id_alive = False
        self.hovered_child_previous_frame = self.storage.get("__hovered_child__")
        self.hovered_child = None
        self.storage["__hovered_child__"] = None
        self.hold_input_for_overlays()
        self._replay_dismissed_click()
        for window in self.windows:
            window.was_active, window.active = window.active, False
        self.hovered_window = self.find_hovered_window(*self.io.mouse_pos)
        self.layout.reset(*self.box)
        # Navigation owns Tab before application code can spend the key.
        from .keys import KEY_TAB  # noqa: PLC0415
        # ... except while a text editor holds the keyboard: Tab is its indent key.
        tab_owned = self.storage.pop("__tab_owned__", False)
        # Ctrl+Tab is not the ring's either: it switches windows, as in Dear ImGui.
        if (self.io.config_flags & ConfigFlags.NAV_ENABLE_KEYBOARD and self.io.key == KEY_TAB
                and not tab_owned and not self.io.key_ctrl):
            self.nav_move(-1 if self.io.key_shift else 1)
            self.io.key = 0
            self.io.key_events[:] = [event for event in self.io.key_events if event[0] != KEY_TAB]
            self.io.text = self.io.text.replace("\t", "")
            self.request_frame()

    def end_frame(self) -> None:
        """``ImGui::EndFrame``: move the focus, then spend the edges.

        The move happens *after* submission because the ring is the order the
        items were submitted in -- Tab pressed on this frame lands on the next
        item of this frame's list, and the next frame draws it focused.

        The overlays (:meth:`add_overlay`) are drawn first: over everything
        the frame drew.
        """
        # Counted down first, so a frame whose overlays raise still closes.
        self.io.frames_open = max(self.io.frames_open - 1, 0)
        if len(self.storage) > self.storage.get("__store_limit__", STORE_FLOOR):
            self._drop_empty_stores()
        outermost = self.io.frames_open == 0
        # The root region is done: a fill (an expanding table) that learned what
        # follows it lays itself out again in the next frame.
        if self.layout.settle_fills():
            self.request_frame()
        self.draw_overlays()
        # Last, over everything -- the overlays included.
        from . import tooltip as _tooltip  # noqa: PLC0415
        _tooltip.update(self)
        self.io.next_frame_in = (None if self.frame_due_at is None
                                 else max(self.frame_due_at - self.io.now, 0.0))
        if self.nav_request and self.nav_ring:
            window = self._nav_windows.get(self.nav_id)
            if self.nav_id not in self.nav_ring:
                window = (self.hovered_window.name if self.hovered_window is not None
                          else self._nav_windows[self.nav_ring[0]])
            ring = [item for item in self.nav_ring if self._nav_windows[item] == window]
            if not ring:
                ring = self.nav_ring
            if self.nav_id in ring:
                at = ring.index(self.nav_id) + self.nav_request
            else:
                at = 0 if self.nav_request > 0 else len(ring) - 1
            self.nav_id = ring[at % len(ring)]
            self.storage["__nav_id__"] = self.nav_id
            # Mouse text focus must not survive a move to another control.
            self.state(("focus",)).pop("id", None)
        self.nav_request = 0
        if self._typed_into or "__typed_into__" in self.storage:
            self.storage["__typed_into__"] = self._typed_into
        # ImGui's ``ActiveIdIsAlive``: an active item that was not submitted
        # this frame is gone (a list entry that navigated away on its own
        # click). With no button held there is no drag it could be part of,
        # so it lets go -- otherwise it would hold the pointer and every other
        # item would refuse the next click.
        if (self.active_id is not None and not getattr(self, "_active_id_alive", True)
                and not any(self.io.mouse_down)):
            self.clear_active_id()
        overlay_open = bool(self.storage.get("__overlays_open__"))
        captured_kbd = bool(self.state(("capture",)).get("keyboard"))
        self.io.want_capture_keyboard = self.nav_id is not None or overlay_open or captured_kbd
        self.io.want_text_input = bool(getattr(self, "_want_text_input", False))
        self._want_text_input = False
        self.io.want_capture_mouse = self.hovered_window is not None or overlay_open
        # The frame loop -- not the widgets -- spends the one-shot inputs, once the
        # outermost frame on this IO is over: a frame nested on the same IO (a child
        # app sharing its parent's input) is part of the outer frame.
        if outermost:
            self.io.end_event()

    # -- keyboard navigation --------------------------------------------- #
    def nav_add(self, item_id: Any) -> None:
        """Put an item in the tab ring, and take focus if it was asked for."""
        if self.item_flags & (ItemFlags.NO_NAV | ItemFlags.NO_TAB_STOP | ItemFlags.DISABLED):
            return
        if item_id is None or item_id in self.nav_ring:
            return
        self.nav_ring.append(item_id)
        self._nav_windows[item_id] = (self.current_window.name
                                     if self.current_window is not None else None)
        if self.nav_focus_next:
            self.nav_focus_next = False
            self.nav_id = item_id
            self.storage["__nav_id__"] = item_id
        if item_id == self.nav_id:
            self.nav_rect = self._last_item

    def nav_move(self, direction: int) -> None:
        """Ask for the focus to move. ``Tab`` / ``Shift+Tab``."""
        self.nav_request = int(direction)

    def is_nav_focused(self, item_id: Any) -> bool:
        """Whether the item *item_id* has the keyboard, by the Tab key or a click."""
        return self.nav_id is not None and self.nav_id == item_id

    def set_keyboard_focus_here(self, offset: int = 0) -> None:
        """``SetKeyboardFocusHere``: 0 = the next item, -1 = the last one."""
        if offset < 0:
            self.nav_id = self._last_id
            self.storage["__nav_id__"] = self.nav_id
        else:
            self.nav_focus_next = True

    def find_hovered_window(self, x: float, y: float) -> Optional["_Window"]:
        """``FindHoveredWindowEx``: the display list, walked backwards.

        > for (int i = g.Windows.Size - 1; i >= 0; i--)

        A window that is drawn but takes no input says so with a flag
        (`ImGuiWindowFlags_NoMouseInputs`) rather than by being absent from a
        second list, because a second list is the thing that drifts.
        """
        for window in reversed(self.windows):
            # Active now or last frame: hit-testing runs at the start of a
            # frame, before this frame's windows have been submitted, but a
            # caller asking mid-frame means the window in front of it.
            if not (window.active or window.was_active):
                continue
            if window.hidden or window.no_mouse_inputs:
                continue
            if hit(x, y, *window.box):
                return window
        return None

    # -- style, item flags and the next-item stack ----------------------------- #
    def push_style_color(self, which, colour) -> None:
        """``PushStyleColor``: this colour until the matching pop."""
        self._style_stack.append((which, self.style.colors.get(which)))
        self.style.colors[which] = colour

    def pop_style_color(self, count: int = 1) -> None:
        """End the last *count* calls of :meth:`push_style_color`."""
        for _ in range(max(int(count), 0)):
            if not self._style_stack:
                return
            which, previous = self._style_stack.pop()
            if previous is None:
                self.style.colors.pop(which, None)
            else:
                self.style.colors[which] = previous

    def push_item_flag(self, flag: int, enabled: bool) -> None:
        """``PushItemFlag``: e.g. ``ItemFlags.BUTTON_REPEAT`` for a repeater."""
        self._item_flag_stack.append(self.item_flags)
        self.item_flags = (self.item_flags | flag) if enabled else (self.item_flags & ~flag)

    def pop_item_flag(self) -> None:
        """End the last :meth:`push_item_flag`."""
        if self._item_flag_stack:
            self.item_flags = self._item_flag_stack.pop()

    def set_next_item_width(self, width: float) -> None:
        """``SetNextItemWidth``: how wide the next framed widget is."""
        self._next_item_width = float(width)

    def take_next_item_width(self, default: Optional[float] = None) -> Optional[float]:
        """The width the next framed widget should get, and forget the one-shot.

        Parameters
        ----------
        default : float, optional
            What to use when nothing has asked for a width.

        Returns
        -------
        float or None
            ``None`` for either is "as wide as there is room for", which is
            what the layout means by a row with no width -- so it is a value
            here, not a missing one.

        Notes
        -----
        Two things ask, and only one of them is a one-shot.
        ``SetNextItemWidth`` applies to the **next** item and is consumed;
        ``PushItemWidth`` applies to **every** item until the matching pop.
        Treating the push as a one-shot -- which is what happened, because the
        push implemented itself by calling the setter -- means the first
        control in a group gets the width and every control after it falls back
        to "fill the row".

        In a panel that is invisible, because filling the row is what those
        controls would do anyway. In a **node**, where the row is the whole
        editor, the second control stretches the node across the viewport, the
        graph's fit-to-content then zooms out to frame it, and every node piles
        up in the corner. That is one missing fallback, and it presents as the
        editor being broken.
        """
        width = self._next_item_width
        self._next_item_width = None
        if width is None:
            stack = self.state(("item_width",)).get("stack") or []
            if stack:
                width = stack[-1]
        return default if width is None else width

    def align_text_to_frame_padding(self) -> None:
        """``AlignTextToFramePadding``: the next line is a frame tall.

        Without it a ``Text`` + ``SameLine`` + ``Button`` sequence puts the text
        a little too high, because the text row is shorter than the framed one.
        """
        self._align_text_to_frame = True

    # -- exception safety ----------------------------------------------------- #
    def stack_mark(self) -> tuple:
        """The depth of every push/pop stack, for :meth:`unwind` after a draw that raised."""
        return (
            len(self._child),
            len(self._window_stack),
            len(self._ids),
            len(self._style_stack),
            len(self._item_flag_stack),
            tuple(len(stack) for stack in self._menu_stacks()),
            clip_depth(self.p),
            tuple(mark(self) for mark, _unwind in _HELD_OPEN),
        )

    def _menu_stacks(self) -> tuple:
        return (self._context_popup_stack, self._submenu_stack, self._menu_entry_stack, self._menu_title_stack)

    def unwind(self, mark: tuple) -> None:
        """Close what a draw left open when it raised, back to *mark* (:meth:`stack_mark`).

        A host that catches an app's exception so one window cannot take the frame
        down must also close the children, windows, ids and style pushes that app
        opened before it raised; otherwise the host's own ``end_child``/``end`` pop
        the app's entries -- a window's ``end`` then unpacked a child's record.

        Clips, fonts, open plots and node editors are closed as well (:func:`hold_open`): a clip
        left behind hid everything drawn after it, an open plot made the next plot raise.
        """
        children, windows, ids, styles, flags, menus, clips, held = mark
        for i, (_mark, unwind) in enumerate(_HELD_OPEN):
            unwind(self, held[i] if i < len(held) else None)
        while len(self._child) > children:
            if len(self._child[-1]) > 2:
                self.end_child()
            elif len(self._window_stack) > windows:
                self.end()
            else:
                self.layout, self.clip_rect = self._child.pop()
        while len(self._window_stack) > windows:
            self._window_stack.pop()
        self.current_window = self._window_stack[-1] if self._window_stack else None
        del self._ids[ids:]
        self.pop_style_color(len(self._style_stack) - styles)
        while len(self._item_flag_stack) > flags:
            self.item_flags = self._item_flag_stack.pop()
        for stack, depth in zip(self._menu_stacks(), menus):
            del stack[depth:]
        self._next_item_width = None
        if clips is not None:
            for _ in range((clip_depth(self.p) or 0) - clips):
                self.p.pop_clip()

    # -- IDs and storage ----------------------------------------------------- #
    def push_id(self, key: Any) -> None:
        """Tell items of the same label apart until :meth:`pop_id`."""
        self._ids.append(key)

    def pop_id(self) -> None:
        """End the last :meth:`push_id`."""
        if self._ids:
            self._ids.pop()

    def get_id(self, label: str) -> tuple:
        """The identity of an item called *label* at this place: the keys of :meth:`push_id` and the label,
        or what stands behind ``##`` in it.
        """
        # ImGui's "label##id" and "##id" spellings: what follows ## is the id.
        key = label.split("##", 1)[1] if "##" in label else label
        return (*self._ids, key)

    def get_storage(self, key: Any = None) -> dict:
        """Per-**item** storage (``ImGuiStorage``): keyed by the id stack.

        This is what a widget remembers about *itself* -- whether a header is
        open, where a drag was last seen. Two widgets with the same label under
        different ``push_id`` scopes get different buckets, which is the whole
        point of the id stack.
        """
        k = ("__store__", *self._ids, key)
        return self.storage.setdefault(k, {})

    def _drop_empty_stores(self) -> None:
        """Forget the items that remember nothing. A button whose label counts up is a new item in
        every frame, and each left an empty bucket behind for good."""
        for key in [k for k, v in self.storage.items() if type(k) is tuple and k[:1] == ("__store__",) and not v]:
            del self.storage[key]
        self.storage["__store_limit__"] = max(STORE_FLOOR, 2 * len(self.storage))

    def state(self, key: Any) -> dict:
        """Context-wide state, keyed by *name alone*.

        The other half, and it has to be a separate door: a drag-and-drop
        payload, the clipboard, the log, which item has keyboard focus. Those
        belong to the *context*, and putting them in `get_storage` meant they
        inherited the id stack -- so a source inside ``push_id(0)`` wrote the
        payload to one bucket and a target inside ``push_id(2)`` read another,
        and a drop could never land.
        """
        return self.storage.setdefault(("__state__", key), {})

    # -- items ------------------------------------------------------------------ #
    def item_size(self, w: float, h: float) -> Rect:
        """Advance the layout by an item of ``(w, h)`` and return its box."""
        box = self.layout.row(height=h, width=w)
        return box

    def item_add(self, box: Rect, item_id: Any = None) -> bool:
        """``ItemAdd``: record the box just drawn, and say if it is hovered.

        This is the whole of ImGui's answer to "what is under the pointer", and
        the reason it needs no hit list: a widget registers the rectangle it is
        *drawing*, as it draws it, so a widget cannot be clickable somewhere it
        did not draw. Two lists -- one for painting, one for hit-testing --
        cannot say that, however carefully they are kept in step.
        """
        self._last_item = box
        self._last_id = item_id
        self._last_item_disabled = bool(self.item_flags & ItemFlags.DISABLED)
        if self._child:
            top, height = self.clip_rect[1], self.clip_rect[3]
            if box[1] < top or box[1] + box[3] > top + height:
                self._out_of_sight[box] = tuple(self._child)
        if item_id is None:
            # ImGui's ``ItemAdd(id=0)`` does not call ``ItemHoverable``: an item without an id
            # (text, a label, an image) never claims HoveredId. Claiming it with the box as key
            # made a long status text drawn first own the pointer over the buttons drawn after
            # it on the same line, which then took no clicks. It is still hovered for its own
            # tooltip, unless something with an id holds the pointer.
            self._last_item_hovered = self._pointer_on(box)
            return self._last_item_hovered and not self._last_item_disabled
        self._last_item_hovered = None
        self.nav_add(item_id)
        if item_id == self.active_id:
            self._active_id_alive = True
        return self.item_hoverable(box, item_id)

    def scroll_to_rect(self, box: Rect, centre: float = 0.5) -> bool:
        """Scroll the child region that hides the item *box* of this frame; whether there is one.

        *box* is what :meth:`get_item_rect` gave for the item. The next frame draws it at the
        fraction *centre* of the region's height, as far as the region scrolls. Where regions lie
        in each other, one call scrolls one of them, from the inside out: call it again in the next
        frame, until it answers ``False``.
        """
        for entry in reversed(self._out_of_sight.get(tuple(box), ())):
            if len(entry) < 7 or not entry[6]:
                continue  # a box of its own (a window, a table cell), or one that does not scroll
            region, state = entry[1], entry[2]
            if region[1] <= box[1] and box[1] + box[3] <= region[1] + region[3]:
                continue  # seen in this one; a region around it hides it
            old = float(state.get("scroll_y", 0.0))
            wanted = old + box[1] - region[1] - max(region[3] - box[3], 0.0) * centre
            last = max(float(state.get("content_height", region[3])) - region[3], 0.0)
            new = min(max(wanted, 0.0), last)
            if abs(new - old) < 0.5:
                continue  # it is higher than the region, or at its end
            state["scroll_y"] = new
            self.request_frame()
            return True
        return False

    def last_item(self) -> tuple:
        """The last item with what is known of it, for :meth:`set_last_item` after items drawn on top of it."""
        return (self._last_item, self._last_id, self._last_item_disabled, self._last_item_hovered)

    def set_last_item(self, item: tuple) -> None:
        """Make *item*, from :meth:`last_item` in this frame, the last item again."""
        self._last_item, self._last_id, self._last_item_disabled, self._last_item_hovered = item

    def _pointer_on(self, box: Rect) -> bool:
        """``item_hoverable``'s tests without claiming HoveredId (for items without an id)."""
        if self.current_window is not None and self.hovered_window not in (
            None, self.current_window,
        ):
            return False
        if self.io.mouse_pos == (-1.0, -1.0) or not hit(*self.io.mouse_pos, *box):
            return False
        if not self._overlaps_clip(box) or not hit(*self.io.mouse_pos, *self.clip_rect):
            return False
        if self.hovered_id is not None and not self.hovered_id_allow_overlap:
            return False
        return not (self.active_id is not None and not self.active_id_allow_overlap)

    def item_hoverable(self, box: Rect, item_id: Any = None) -> bool:
        """``ItemHoverable``: is the pointer on *box*, and is *box* on top?

        The order of the tests is ImGui's (`imgui.cpp`):

        > if (g.HoveredWindow != window) return false;
        > if (!IsMouseHoveringRect(bb.Min, bb.Max)) return false;
        > if (g.HoveredId != 0 && g.HoveredId != id && !g.HoveredIdAllowOverlap) return false;

        The third line is what makes overlap deterministic: the first item to
        claim the pointer keeps it, and an item that means to sit on top of
        another says so with ``set_next_item_allow_overlap``.
        """
        if self.current_window is not None and self.hovered_window not in (
            None, self.current_window,
        ):
            return False
        disabled = bool(self.item_flags & ItemFlags.DISABLED)
        out_x, out_y = self.style.touch_extra_padding if item_id is not None else (0.0, 0.0)
        x, y, w, h = box
        if self.io.mouse_pos == (-1.0, -1.0) or not hit(
                *self.io.mouse_pos, x - out_x, y - out_y, w + 2.0 * out_x, h + 2.0 * out_y):
            return False
        if not self._overlaps_clip(box):
            return False
        # ImGui's IsMouseHoveringRect clips the rectangle by the clip rect before it tests the
        # pointer: an item scrolled out of a child region keeps its box, and without this test it
        # was still hovered (and clicked) wherever the pointer was over that hidden box.
        if not hit(*self.io.mouse_pos, *self.clip_rect):
            return False
        key = item_id if item_id is not None else box
        if (self.hovered_id is not None and self.hovered_id != key
                and not self.hovered_id_allow_overlap):
            return False
        if (self.active_id is not None and self.active_id != key
                and not self.active_id_allow_overlap):
            return False
        self.hovered_id = key
        self.hovered_id_allow_overlap = False
        if disabled:
            # ImGui: "when disabled we'll return false but still set HoveredId",
            # so a disabled item can still say why it is disabled in its
            # tooltip (`IsItemHovered(ImGuiHoveredFlags_AllowWhenDisabled)`),
            # while it neither hovers, holds nor fires.
            return False
        return True

    def set_next_item_allow_overlap(self) -> None:
        """``SetNextItemAllowOverlap``: this item may sit over the last one."""
        self.hovered_id_allow_overlap = True
        self.active_id_allow_overlap = True

    def _overlaps_clip(self, box: Rect) -> bool:
        """ImGui's clipping test: `bb.Overlaps(window->ClipRect)`."""
        cx, cy, cw, ch = self.clip_rect
        x, y, w, h = box
        return not (x > cx + cw or x + w < cx or y > cy + ch or y + h < cy)

    def is_item_hovered(self, allow_when_disabled: bool = False) -> bool:
        """``IsItemHovered``: the pointer is on the last item.

        A disabled item is not hovered unless *allow_when_disabled*
        (``ImGuiHoveredFlags_AllowWhenDisabled``, which tooltips use).
        """
        if self._last_item_disabled and not allow_when_disabled:
            return False
        if self._last_id is None and self._last_item_hovered is not None:
            return bool(self._last_item_hovered)
        key = self._last_id if self._last_id is not None else self._last_item
        return key is not None and self.hovered_id == key

    def is_item_active(self) -> bool:
        """Whether the last item is held by the mouse or typed into."""
        item_id = self._last_id
        return item_id is not None and (self.active_id == item_id or item_id in self._typed_into)

    def was_item_active(self) -> bool:
        """Whether the last item was active in the frame before."""
        item_id = self._last_id
        return item_id is not None and (self.active_id_previous_frame == item_id
                                        or item_id in self.storage.get("__typed_into__", ()))

    def note_typing(self, item_id: Any, entered: bool = False) -> None:
        """The field *item_id* has the keyboard in this frame; *entered*: Enter ends the edit made so far."""
        self._typed_into.add(item_id)
        if entered:
            self.storage["__entered__"] = item_id

    def mark_item_edited(self, item_id: Any) -> None:
        """``MarkItemEdited``: the user has changed the value of the item *item_id* in this frame."""
        self._edited.add(item_id)
        self.storage.setdefault("__edited__", set()).add(item_id)

    def is_item_clicked(self, button: int = 0) -> bool:
        """Whether the mouse *button* went down on the last item in this frame."""
        return self.is_item_hovered() and bool(self.io.mouse_clicked[button])

    def get_item_rect(self) -> Optional[Rect]:
        """The box of the last item, ``(x, y, width, height)``, or ``None`` before the first one."""
        return self._last_item

    def set_active_id(self, item_id: Any) -> None:
        """The item *item_id* is held by the mouse from now on."""
        self.active_id = item_id
        self.storage["__active_id__"] = item_id

    def clear_active_id(self) -> None:
        """No item is held by the mouse any more."""
        self.set_active_id(None)

    def button_behavior(self, box: Rect, item_id: Any, flags: int = 0) -> tuple[bool, bool, bool]:
        """ImGui's ``ButtonBehavior``: ``(hovered, held, pressed)`` for *box*.

        Down inside makes the item active (held); the press fires on release
        inside by default (``PRESSED_ON_RELEASE``) or on the down edge with
        ``PRESSED_ON_CLICK``. Release anywhere clears the active id.
        """
        io = self.io
        if self.item_flags & ItemFlags.DISABLED:
            # `BeginDisabled` means the item is *inert*: it still takes up its
            # space and still registers its box, so the layout and
            # `GetItemRect` are unchanged, but it neither hovers, holds nor
            # fires. Setting the flag and leaving the behaviour alone made the
            # demo's disabled block fully clickable.
            self.item_add(box, item_id)
            if self.active_id == item_id:
                # A grab that was disabled while it was held (a worker started by its own change greys the
                # whole pane) must let go: no release will ever reach it, and while it stays active every
                # other item refuses the next click (ImGui clears the active id of a disabled item too).
                self.clear_active_id()
            return (False, False, False)
        button = 0
        if flags & ButtonFlags.MOUSE_BUTTON_RIGHT:
            button = 1
        elif flags & ButtonFlags.MOUSE_BUTTON_MIDDLE:
            button = 2
        hovered = self.item_add(box, item_id)
        pressed = False
        if (not flags & ButtonFlags.NO_NAV_ACTIVATE
                and io.config_flags & ConfigFlags.NAV_ENABLE_KEYBOARD
                and self.is_nav_focused(item_id)
                and io.key in (KEY_RETURN, KEY_ENTER, KEY_SPACE)):
            key = io.key
            pressed = True
            io.key = 0
            io.key_events[:] = [event for event in io.key_events if event[0] != key]
            io.text = ""
            self.request_frame()
        if hovered and io.mouse_clicked[button]:
            if flags & ButtonFlags.PRESSED_ON_CLICK:
                pressed = True
            self.set_active_id(item_id)
        held = self.active_id == item_id and io.mouse_down[button]
        if held and (flags & ButtonFlags.REPEAT or self.item_flags & ItemFlags.BUTTON_REPEAT):
            # `ButtonBehavior` with `ImGuiItemFlags_ButtonRepeat`: fires again
            # while held, after a delay and then at a rate. The demo's arrow
            # buttons are the reference use.
            store = self.get_storage(item_id)
            started = store.setdefault("repeat_t0", io.now)
            elapsed = io.now - started
            if elapsed >= self.key_repeat_delay:
                ticks = int((elapsed - self.key_repeat_delay) / self.key_repeat_rate)
                if ticks > store.get("repeat_n", 0):
                    store["repeat_n"] = ticks
                    pressed = True
            self.request_frame()
        elif not held:
            self.get_storage(item_id).pop("repeat_t0", None)
            self.get_storage(item_id).pop("repeat_n", None)
        if self.active_id == item_id and io.mouse_released[button]:
            if hovered and not (flags & ButtonFlags.PRESSED_ON_CLICK):
                pressed = True
            self.clear_active_id()
        return hovered, held, pressed

    # -- windows --------------------------------------------------------------- #
    @property
    def window_placement(self) -> str:
        """Where a window opened with **no box** goes: the frame, or a cascade.

        Returns
        -------
        str
            :data:`PLACE_FRAME` (the default) or :data:`PLACE_CASCADE`.

        See Also
        --------
        set_window_placement
        """
        return self.storage.get("__window_placement__", PLACE_FRAME)

    def set_window_placement(self, placement: str) -> None:
        """Choose how a box-less window is first placed.

        Parameters
        ----------
        placement : str
            :data:`PLACE_FRAME` -- the window *is* the frame and keeps being
            the frame when the host resizes. One window filling its host.

            :data:`PLACE_CASCADE` -- the window is placed once, at a stepped
            offset inside the frame, and then keeps that box across frames.

        Raises
        ------
        ValueError
            On anything else. A misspelt mode that silently meant "frame"
            would look exactly like the bug this setting exists to fix.

        Notes
        -----
        emtk has no window manager and no ``.ini``, so nothing outside this
        remembers where a window was. With the default, an application with
        several floating sub-windows draws every one of them over the whole
        frame and over each other: what is on screen is the last one
        submitted, and the rest are invisible under it. That reads as
        "the other windows do not open".

        This is a **mode**, not a per-window flag, because it is a property
        of the application: either it is one full-window interface or it is a
        desktop of small ones. A window that wants something else still says
        so directly, with a box or with ``set_next_window_pos``.

        Set once, before the first frame or in it; it lives in the storage,
        so it outlives the context that set it.

        Examples
        --------
        >>> import emtk.im as im
        >>> from emtk.testing import PixelPainter
        >>> painter = PixelPainter(400, 300)
        >>> storage = {}
        >>> for _ in range(2):
        ...     with im.frame(painter, (0, 0, 400, 300), storage=storage) as ctx:
        ...         ctx.set_window_placement(im.PLACE_CASCADE)
        ...         _ = im.begin("first"); im.text("a"); im.end()
        ...         _ = im.begin("second"); im.text("b"); im.end()
        >>> [w.box[:2] for w in storage["__windows__"]]
        [(28.0, 28.0), (56.0, 56.0)]
        """
        if placement not in (PLACE_FRAME, PLACE_CASCADE):
            raise ValueError(
                f"window placement is {PLACE_FRAME!r} or {PLACE_CASCADE!r}, "
                f"not {placement!r}")
        self.storage["__window_placement__"] = placement

    def _first_box(self, claim: bool = True) -> Rect:
        """Where a window opened with no box of its own goes, once.

        Parameters
        ----------
        claim : bool, optional
            Whether to take the next step of the cascade. ``False`` for a
            window that is about to be placed outright anyway.

        Returns
        -------
        tuple
            The frame under :data:`PLACE_FRAME`, and a cascaded
            :data:`CASCADE_SIZE` box under :data:`PLACE_CASCADE`.

        Notes
        -----
        The cascade counts *placements*, not windows, and lives in the
        storage beside them -- so the second window of a session is offset
        from the first even though it was created a hundred frames later.
        It wraps rather than marching off the edge: past the point where a
        whole window would no longer fit, it starts again at the margin,
        which is what every window manager does and for the same reason.
        """
        x, y, width, height = self.box
        if self.window_placement == PLACE_FRAME:
            return self.box
        # :data:`CASCADE_SIZE` is a *ceiling*, and the frame is the other
        # bound. Without the fraction a small frame gets one window's worth
        # of room, every window lands in the only spot that fits, and the
        # cascade is back to the pile it exists to avoid.
        w = max(min(CASCADE_SIZE[0], width * CASCADE_FRACTION), 1.0)
        h = max(min(CASCADE_SIZE[1], height * CASCADE_FRACTION), 1.0)
        index = int(self.storage.get("__cascade__", 0))
        if claim:
            self.storage["__cascade__"] = index + 1
        # Positions are `margin + k * step` for as many k as leave the whole
        # window inside the frame -- a window placed past the edge is a
        # window the user cannot reach.
        across = int((width - w - CASCADE_STEP) // CASCADE_STEP) + 1
        down = int((height - h - CASCADE_STEP) // CASCADE_STEP) + 1
        step = index % max(min(across, down), 1)
        offset = CASCADE_STEP * (step + 1)
        return (x + offset, y + offset, w, h)

    def _place_next(self, window: _Window, pending: dict, created: bool) -> None:
        """Apply a pending ``SetNextWindowPos`` / ``SetNextWindowSize``.

        Parameters
        ----------
        window : _Window
        pending : dict
            The ``next_window`` state; the keys used here are consumed.
        created : bool
            Whether *window* was made on this call.

        Notes
        -----
        These were accepted and **discarded** before this, which is the
        quiet half of the same bug as the placement above: a port that says
        ``SetNextWindowPos`` -- the way ImGui code places a floating window
        -- had its instruction dropped and got the whole frame instead.

        The condition is ImGui's. ``Always`` (and no condition at all)
        re-places every frame; ``Once`` and ``FirstUseEver`` place on the
        frame the window is created, and are the same thing here because
        there is no ``.ini`` for "ever" to mean anything against;
        ``Appearing`` places whenever the window was absent last frame,
        which is what a window closed and reopened wants.

        A placement under any condition but ``Always`` makes the window
        :attr:`~_Window.sticky`: it was told where to go once, and keeping it
        there is the whole request.
        """
        pos = pending.pop("pos", None)
        size = pending.pop("size", None)
        pos_cond = int(pending.pop("pos_cond", 0) or 0)
        size_cond = int(pending.pop("size_cond", 0) or 0)
        if pos is None and size is None:
            return

        from .flags import Cond as _Cond  # noqa: PLC0415

        def wanted(cond: int) -> bool:
            if cond in (0, _Cond.ALWAYS):
                return True
            if cond & _Cond.APPEARING:
                return not window.was_active
            return created           # Once, FirstUseEver

        x, y, w, h = window.box
        applied: list[bool] = []          # was each applied placement one-time?
        if pos is not None and wanted(pos_cond):
            x, y = float(pos[0]), float(pos[1])
            applied.append(pos_cond not in (0, _Cond.ALWAYS))
        if size is not None and wanted(size_cond):
            w, h = float(size[0]), float(size[1])
            applied.append(size_cond not in (0, _Cond.ALWAYS))
        if applied:
            window.box = (x, y, w, h)
            # It has a box of its own now, so it must stop taking the
            # frame's -- otherwise the assignment in `begin` silently undoes
            # this.
            window.follows_frame = False
            # Sticky only if the placement was one-time. A window re-placed
            # every frame -- a main window pinned to the viewport is the
            # usual one -- is not remembering anything: its owner restates
            # it, and recording it as sticky would have a future `.ini` save
            # a box nobody asked to keep.
            window.sticky = any(applied)

    def begin(self, name: str, box: Optional[Rect] = None, flags: int = 0, *,
              no_mouse_inputs: bool = False, auto_resize: bool = False) -> bool:
        """``ImGui::Begin``: push a window and lay out inside it.

        The window keeps its place in the display list across frames, exactly
        as ImGui's ``g.Windows`` does -- creation order, moved to the end by
        focus -- and that one list is what both the drawing and the hit test
        walk.

        *flags* is an ``ImGuiWindowFlags`` mask. emtk windows have no title
        bar, no scrollbars and no chrome to suppress, so most of the mask is
        already true of every window here and is accepted and ignored -- the
        two that *say* something about behaviour, ``AlwaysAutoResize`` and
        ``NoMouseInputs``, are honoured. Accepting the whole mask is the
        point: a port writes ``Begin(name, nullptr, NoTitleBar | NoResize)``
        and it should not have to be edited to say the same thing about a
        window that never had a title bar to begin with.
        """
        from .flags import WindowFlags as _WF

        if flags & _WF.ALWAYS_AUTO_RESIZE:
            auto_resize = True
        if flags & (_WF.NO_MOUSE_INPUTS | _WF.NO_INPUTS):
            no_mouse_inputs = True
        title, key = split_label(name)
        window = next((w for w in self.windows if w.name == key), None)
        created = window is None
        pending = self.state(("next_window",))
        if created:
            # A window about to be placed outright takes no slot in the
            # cascade: a full-frame main window says `SetNextWindowPos` and
            # `SetNextWindowSize`, and letting it consume a step would leave
            # a gap in the offsets that reads as a placement bug.
            told = pending.get("pos") is not None and pending.get("size") is not None
            placed = box if box is not None else self._first_box(claim=not told)
            window = _Window(
                name=key, title=title, box=placed,
                follows_frame=box is None and self.window_placement == PLACE_FRAME,
                sticky=box is None and self.window_placement != PLACE_FRAME,
            )
            self.windows.append(window)
        # ``Begin``: a window that appears is focused, and focus is the front of
        # the list. A window the ini settings created first would otherwise
        # stay behind everything submitted after it and lose presses on the
        # overlap. Calling begin twice in one frame appends; it is not appearing.
        appearing = not window.active and not window.was_active
        if (appearing and not created
                and not flags & (_WF.NO_FOCUS_ON_APPEARING | _WF.NO_BRING_TO_FRONT_ON_FOCUS)):
            self.windows.remove(window)
            self.windows.append(window)
        window.title = title
        if box is not None:
            window.box = box
            window.follows_frame = False
            # Not sticky: the caller hands it a box every frame and so owns
            # the placement. Sticky means *emtk* is remembering one.
            window.sticky = False
        window.active = True
        window.no_mouse_inputs = no_mouse_inputs
        self._place_next(window, pending, created)
        if pending.pop("focus", False) and self.windows[-1] is not window:
            self.windows.remove(window)
            self.windows.append(window)
        opacity = min(max(float(pending.pop("bg_alpha", 1.0)), 0.0), 1.0)
        constraints = pending.pop("constraints", None)
        if constraints is not None:
            window.size_min, window.size_max = constraints
        window.auto_resize = bool(auto_resize or pending.pop("auto_resize", False))
        # A window with no box of its own is the frame, so it follows the
        # frame -- including when the host resized between this call and the
        # last one. An auto-resizing window sizes itself in `end()` instead,
        # and must not be overwritten here.
        if window.follows_frame and not window.auto_resize:
            window.box = self.box
        dock_id = pending.pop("dock_id", None)
        if dock_id is not None:
            window.dock_id = int(dock_id)
        self._window_stack.append(window)
        self.current_window = window
        self._child.append((self.layout, self.clip_rect))
        self.clip_rect = window.box
        x, y, w, h = window.box
        pad_x, pad_y = (max(float(v), 0.0) for v in self.style.window_padding)
        if not window.auto_resize:      # one that follows its content grows to hold both
            pad_x, pad_y = min(pad_x, 0.5 * w), min(pad_y, 0.5 * h)
        window.padding = (pad_x, pad_y)
        self.layout = Layout(self.p, x + pad_x, y + pad_y, max(w - 2.0 * pad_x, 0.0),
                             max(h - 2.0 * pad_y, 0.0), style=self.layout.style)
        bx, by, bw, bh = self.box
        # a window that fills the frame is the frame: no shadow to cast and no corners to cut
        floats = not (x <= bx and y <= by and x + w >= bx + bw and y + h >= by + bh)
        rounding = self.style.window_rounding if floats else 0.0
        # one without a title, or from edge to edge, is a pane beside others: its tone sets it off
        spans = (x <= bx and x + w >= bx + bw) or (y <= by and y + h >= by + bh)
        pane = (spans or bool(flags & _WF.NO_TITLE_BAR)) and _style.METRICS["area_border"] <= 0.0
        framed = (floats and not pane) or not _style.METRICS["soft_shadow"]
        rounding = 0.0 if pane else rounding
        if not flags & _WF.NO_BACKGROUND and self.style.window_shadow_size > 0 and framed:
            boxes.shadow(self.p, *window.box, rounding,
                         self.style.window_shadow_size, self.style.window_shadow_color)
        self.p.push_clip(*window.box)
        if not flags & _WF.NO_BACKGROUND:
            # Dear ImGui's window: an opaque background and a border, so what
            # is drawn under a window (a plot, another window) does not show
            # through its contents. NoBackground is the way out.
            bg_role = Col.MENU_BAR_BG if (flags & _WF.MENU_BAR) else Col.WINDOW_BG
            bg = self.style.color(bg_role)
            boxes.fill(self.p, *window.box, (*tuple(bg)[:3], round(255 * opacity)), rounding)
            if self.style.window_border_size > 0.0 and framed:
                boxes.outline(self.p, *window.box, self.style.color(Col.BORDER), rounding,
                              self.style.window_border_size)
        return True

    def end(self) -> None:
        """``ImGui::End``.

        A window marked ``auto_resize`` takes the size of what was submitted
        into it, kept inside whatever ``SetNextWindowSizeConstraints`` asked
        for -- which is the whole of the reference's auto-resizing example.
        """
        if not self._window_stack:
            return
        window = self._window_stack[-1]
        if self.layout.settle_fills():
            self.request_frame()
        reached = (max(self.layout.content_width(), 1.0),
                   max(self.layout.content_height(), 1.0))
        window.content_size = reached
        if window.auto_resize:
            width, height = (v + 2.0 * pad for v, pad in zip(reached, window.padding))
            if window.size_min:
                width = max(width, window.size_min[0])
                height = max(height, window.size_min[1])
            if window.size_max:
                width = min(width, window.size_max[0])
                height = min(height, window.size_max[1])
            window.box = (window.box[0], window.box[1], width, height)
        self.p.pop_clip()
        self._window_stack.pop()
        self.layout, self.clip_rect = self._child.pop()
        self.current_window = self._window_stack[-1] if self._window_stack else None

    # -- docking ---------------------------------------------------------- #
    def dock_node(self, dock_id: int):
        """The node with this id, created on first use.

        A dock node is a box that windows share. Several windows in one node
        are tabs of it -- which is what docking *is*, once the dragging is left
        to the host: a place, a list of windows, and one of them on top.
        """
        nodes = self.state(("dock",)).setdefault("nodes", {})
        node = nodes.get(int(dock_id))
        if node is None:
            node = {"id": int(dock_id), "box": self.box, "windows": [],
                    "selected": None, "split": None}
            nodes[int(dock_id)] = node
        return node

    def dock_windows(self, dock_id: int) -> list:
        """The windows that are tabs of the dock *dock_id*."""
        return self.dock_node(dock_id)["windows"]

    def set_window_focus(self, name: str) -> None:
        """``FocusWindow``: to the end of the list, which is the front."""
        window = next((w for w in self.windows if w.name == name), None)
        if window is not None:
            self.windows.remove(window)
            self.windows.append(window)

    # -- child regions ------------------------------------------------------------- #
    def begin_child(self, box: Rect, clip: bool = True, child_id: Any = None, scrollable: bool = True) -> Layout:
        """Lay out inside *box* until :meth:`end_child`; the parent's cursor is
        restored after.

        Supports vertical scrolling via mouse wheel and interactive scrollbar
        when content height exceeds the child region bounds.
        """
        x, y, w, h = box
        if w <= 0.0 or h <= 0.0:
            avail_w, avail_h = self.layout.avail()
            w = avail_w + w if w <= 0.0 else w
            h = avail_h + h if h <= 0.0 else h
            box = (x, y, max(w, 0.0), max(h, 0.0))

        cid = child_id if child_id is not None else (round(box[0], 1), round(box[1], 1))
        child_key = ("__child__", *self._ids, cid)
        state = self.storage.setdefault(child_key, {})

        mx, my = self.io.mouse_pos
        is_hovered = (box[0] <= mx <= box[0] + box[2] and box[1] <= my <= box[1] + box[3])
        if is_hovered and scrollable:
            self.hovered_child = child_key
            self.storage["__hovered_child__"] = child_key

        if not scrollable:
            state["scroll_y"] = 0.0
            state["content_height"] = box[3]
            state["dragging"] = False
            self._child.append((self.layout, box, state, clip, 0.0, False, False, self.clip_rect))
            if clip:
                self.p.push_clip(*box)
                self.clip_rect = _intersect_rects(self.clip_rect, box)
            self.layout = Layout(self.p, box[0], box[1], box[2], box[3], style=self.layout.style)
            return self.layout

        prev_content_h = float(state.get("content_height", box[3]))
        has_overflow = prev_content_h > box[3] + 1.0
        size = _style.METRICS["scrollbar_size"]
        scrollbar_w = size if has_overflow else 0.0

        max_scroll = max(0.0, prev_content_h - box[3])
        scroll_y = float(state.get("scroll_y", 0.0))

        # Mouse wheel scrolling: 40px per notch (Qt / Dear ImGui convention: positive steps scroll up / content moves down)
        # In nested scroll areas, route wheel to the innermost hovered child
        # A child with nothing to scroll leaves the wheel to the widgets inside it (a node
        # editor or plot zooms with it); only a child that can scroll takes it.
        if is_hovered and self.io.mouse_wheel != 0.0 and has_overflow:
            target_child = self.hovered_child_previous_frame
            if target_child is None or target_child == child_key:
                scroll_y -= self.io.mouse_wheel * 40.0
                self.io.mouse_wheel = 0.0

        # Scrollbar interaction
        bar_x = box[0] + box[2] - size
        bar_y = box[1] + 2.0
        bar_h = box[3] - 4.0
        if has_overflow and bar_h > 12.0:
            thumb_h = max(18.0, bar_h * (box[3] / max(prev_content_h, 1.0)))
            travel = bar_h - thumb_h

            if self.io.mouse_down[0]:
                if not state.get("dragging", False):
                    # Check if mouse pressed on scrollbar track or thumb
                    if (bar_x - 3.0 <= mx <= bar_x + size + 1.0 and bar_y <= my <= bar_y + bar_h):
                        state["dragging"] = True
                        curr_thumb_y = bar_y + (travel * (scroll_y / max_scroll) if max_scroll > 0 else 0.0)
                        if curr_thumb_y <= my <= curr_thumb_y + thumb_h:
                            state["drag_offset"] = my - curr_thumb_y
                        else:
                            state["drag_offset"] = thumb_h * 0.5
                            new_thumb_y = my - state["drag_offset"]
                            frac = (new_thumb_y - bar_y) / max(1.0, travel)
                            scroll_y = frac * max_scroll
                else:
                    new_thumb_y = my - state.get("drag_offset", thumb_h * 0.5)
                    frac = (new_thumb_y - bar_y) / max(1.0, travel)
                    scroll_y = frac * max_scroll
            else:
                state["dragging"] = False

        scroll_y = max(0.0, min(scroll_y, max_scroll))
        state["scroll_y"] = scroll_y

        self._child.append((self.layout, box, state, clip, scrollbar_w, has_overflow, True, self.clip_rect))
        if clip:
            self.p.push_clip(*box)
            # Hit-testing uses the clip rect, not the painter's: narrow it too, or a row scrolled
            # out of this child stays clickable at its hidden position.
            self.clip_rect = _intersect_rects(self.clip_rect, box)

        child_w = max(1.0, box[2] - (scrollbar_w + 2.0 if has_overflow else 0.0))
        # The layout keeps the child's own height: content is laid out as if unscrolled and only
        # moved up. A height of ``box + scroll`` made an item that fills the room left (``avail``)
        # grow by the scroll every frame, and the scroll range with it.
        self.layout = Layout(self.p, box[0], box[1] - scroll_y, child_w, box[3], style=self.layout.style)
        return self.layout

    def end_child(self, clip: bool = True) -> Rect:
        """Close a child, draw scrollbar on overflow, and advance the parent past it."""
        entry = self._child.pop()
        layout, box, state, pushed_clip, scrollbar_w, has_overflow = entry[:6]
        is_scrollable = entry[6] if len(entry) > 6 else True

        actual_content_h = self.layout.content_height()
        state["content_height"] = actual_content_h
        if self.layout.settle_fills():
            self.request_frame()

        if pushed_clip:
            self.p.pop_clip()
            if len(entry) > 7:
                self.clip_rect = entry[7]

        # Render scrollbar if content overflows
        if is_scrollable and actual_content_h > box[3] + 1.0 and box[3] > 14.0:
            size = _style.METRICS["scrollbar_size"]
            bar_x = box[0] + box[2] - size
            bar_y = box[1] + 2.0
            bar_h = box[3] - 4.0
            thumb_h = max(18.0, bar_h * (box[3] / max(actual_content_h, 1.0)))
            travel = bar_h - thumb_h
            max_s = max(0.0, actual_content_h - box[3])
            curr_s = state.get("scroll_y", 0.0)
            thumb_y = bar_y + (travel * (curr_s / max_s) if max_s > 0 else 0.0)

            if _style.METRICS["scrollbar_rest"] > 0.0:
                boxes.scroll_bar(self.p, bar_x, bar_y, size, bar_h, thumb_y - bar_y, thumb_h,
                                 state.get("dragging", False), _style.SCROLL_THUMB,
                                 _style.SCROLL_THUMB_HOT, _style.SCROLL_TRACK)
                self.layout = layout
                self.layout.advance(box[2], box[3])
                return box

            # Draw track background
            if _style.SCROLL_TRACK[3] > 0:
                self.p.fill_rect(bar_x, bar_y, size, bar_h, _style.SCROLL_TRACK)

            # Draw thumb
            mx, my = self.io.mouse_pos
            is_drag = state.get("dragging", False)
            is_hover = (bar_x - 3.0 <= mx <= bar_x + size + 1.0 and thumb_y <= my <= thumb_y + thumb_h)
            thumb_col = _style.SCROLL_THUMB_HOT if (is_drag or is_hover) else _style.SCROLL_THUMB
            boxes.fill(self.p, bar_x + 1.0, thumb_y, size - 2.0, thumb_h, thumb_col, "frame_rounding")

        self.layout = layout
        self.layout.advance(box[2], box[3])
        return box

    # -- overlays ------------------------------------------------------------ #
    #
    # emtk draws as it goes, so "over everything" can only mean "after
    # everything": an overlay is a draw callback queued during the frame and
    # run at its end, on top of whatever the windows drew, clipped to the
    # frame. It is what a combo's list and a context menu are
    # (:mod:`emtk.overlays`), and why no host has to draw them.
    #
    # While one is open it owns the input, as a popup does in Dear ImGui
    # (``IsWindowContentHoverable`` is false under a popup): the next frame
    # starts with the pointer and the keys *held back* from everything else --
    # nothing under the list hovers, a click outside it closes it without
    # reaching what is behind, and the wheel scrolls the list and not the
    # panel under it -- and the overlays get them back when they run.
    def add_overlay(self, key: Any, draw: Callable[["Context"], bool]) -> None:
        """Queue ``draw(ctx)`` to run after everything else this frame.

        *draw* returns whether the overlay is still open; an open one is
        submitted again next frame by whoever owns it, and holds that frame's
        input (see :meth:`hold_input_for_overlays`). One that is not
        submitted is gone.
        """
        self._overlays.append((key, draw))

    def overlay_open(self) -> bool:
        """Whether an overlay was open at the end of the last frame."""
        return bool(self.storage.get("__overlays_open__"))

    def hold_input_for_overlays(self) -> None:
        """Hold this frame's pointer and keys back for the open overlays.

        Called by :meth:`new_frame`. The frame then sees no pointer (it is
        ``(-1, -1)``), no clicks, releases, wheel or keys; :meth:`draw_overlays`
        puts them back for the overlays, and the pointer back for the host.
        """
        self._overlay_input = None
        if not self.overlay_open():
            return
        io = self.io
        self._overlay_input = {
            "mouse_pos": tuple(io.mouse_pos),
            "mouse_clicked": list(io.mouse_clicked),
            "mouse_released": list(io.mouse_released),
            "mouse_double_clicked": list(io.mouse_double_clicked),
            "mouse_wheel": io.mouse_wheel,
            "mouse_wheel_h": io.mouse_wheel_h,
            "key": io.key,
            "text": io.text,
            "key_events": list(io.key_events),
        }
        io.mouse_pos = (-1.0, -1.0)
        io.mouse_clicked = [False, False, False]
        io.mouse_released = [False, False, False]
        io.mouse_double_clicked = [False, False, False]
        io.mouse_wheel = io.mouse_wheel_h = 0.0
        io.key, io.text, io.key_events = 0, "", []

    def _replay_dismissed_click(self) -> None:
        """Feed back the press that closed a popup, when nothing took it.

        The frame that ran while the popup was up saw no input (it was held
        for the overlay), so the dismissing press reached nothing. Delivered
        here as one complete click -- down edge and up edge together -- so a
        button under the pointer fires and a second menu title opens without
        a second click. Dropped when another overlay is already up: its input
        wins, and a replay must not land behind its back.

        Kept in ``storage``, not on the context: a context is one frame.
        """
        replay = self.storage.pop("__replay_click__", None)
        if replay is None:
            return
        if self.overlay_open():
            return
        button, x, y = replay
        io = self.io
        io.mouse_pos = (float(x), float(y))
        io.mouse_clicked_pos[button] = (float(x), float(y))
        io.mouse_clicked[button] = True
        io.mouse_released[button] = True
        io.mouse_down[button] = False

    def draw_overlays(self) -> None:
        """Run this frame's overlays, over everything, with the input held back.

        Called by :meth:`end_frame`. Each runs outside every window, with a
        fresh layout over the frame's box and the clip reset to it.
        """
        held, self._overlay_input = self._overlay_input, None
        if held is not None:
            for name, value in held.items():
                setattr(self.io, name, value)
        queued, self._overlays = self._overlays, []
        still_open: list = []
        if queued:
            saved = (self.layout, self.clip_rect, self.current_window)
            self.current_window = None
            self.clip_rect = self.box
            self.layout = Layout(self.p, *self.box, style=self.layout.style)
            self.p.push_clip(*self.box)
            self.in_overlay = True
            try:
                for key, draw in queued:
                    # One that raises is gone: an overlay that stayed "open"
                    # because it failed would hold every later frame's input.
                    mark = self.stack_mark()
                    try:
                        if draw(self):
                            still_open.append(key)
                    except Exception as error:  # noqa: BLE001 - reported; the input is released
                        from .frame_errors import report_frame_error  # noqa: PLC0415

                        self.unwind(mark)  # the overlays after it start from a clean state
                        report_frame_error(error, f"the overlay {key!r} failed to draw and was closed")
                        self.request_frame()
            finally:
                self.in_overlay = False
                self.p.pop_clip()
                self.layout, self.clip_rect, self.current_window = saved
        self.storage["__overlays_open__"] = still_open

    # -- popups and tooltips ------------------------------------------------------- #
    def open_popup(self, name: str) -> None:
        """Open the popup *name*."""
        self._popups[name] = True
        self.state(("popup",))["open_pos"] = tuple(self.io.mouse_pos)

    def open_context_popup(self, name: str, position: tuple[float, float]) -> None:
        """Open a menu overlay anchored to a context-click position."""
        for key, value in self.storage.items():
            if (isinstance(key, tuple) and len(key) == 2 and key[0] == "__state__"
                    and isinstance(key[1], tuple) and key[1][:1] == ("context_popup",)
                    and isinstance(value, dict)):
                value["open"] = False
                self._popups[key[1][1]] = False
                old_popup = value.get("popup")
                if old_popup is not None:
                    old_popup.close()
        state = self.state(("context_popup", name))
        state.update(open=True, selected=None, position=tuple(position), just_opened=True,
                     dispatched=False)
        self._popups[name] = True
        self.state(("popup",))["open_pos"] = tuple(position)

    def is_popup_open(self, name: str) -> bool:
        """Whether the popup *name* is open."""
        return bool(self._popups.get(name))

    def close_current_popup(self, name: str) -> None:
        """Close the popup *name*."""
        self._popups[name] = False
        state = self.storage.get(("__state__", ("context_popup", name)))
        if state is not None:
            state["open"] = False
            popup = state.get("popup")
            if popup is not None:
                popup.close()

    def begin_popup(self, name: str) -> bool:
        """Whether to submit the contents of the popup *name*; then call :meth:`end_popup`."""
        state = self.state(("context_popup", name))
        if state.get("open") or state.get("selected") is not None:
            self._context_popup_stack.append(name)
            entries = []
            self._context_popup_builds[name] = entries
            self._menu_entry_stack.append(entries)
            self._context_popup_last_item = None
            return True
        return self.is_popup_open(name)

    def end_popup(self) -> None:
        """End a :meth:`begin_popup` that returned ``True``."""
        if not self._context_popup_stack:
            return
        name = self._context_popup_stack.pop()
        entries = self._context_popup_builds.pop(name, [])
        if self._menu_entry_stack:
            self._menu_entry_stack.pop()
        state = self.state(("context_popup", name))
        if state.pop("dispatched", False):
            state["open"] = False
            self._popups[name] = False
            # The pick is spent; the stored position goes with it, and the
            # title is told the popup closed under this frame -- its own
            # "open" outlived the popup and would otherwise re-open (and, on
            # a reused panel, re-open invisibly) every frame after.
            state.pop("position", None)
            state["closed"] = True
            popup = state.get("popup")
            if popup is not None:
                popup.close()
            return
        if not state.get("open") or not entries:
            return

        popup = state.get("popup")
        if popup is None:
            from .widgets.menus import Popup

            popup = state["popup"] = Popup(entries)
            popup.open_at(*state["position"])
            popup.open = True
        else:
            # A popup closed by a pick is reused when its menu opens again:
            # the state says open, so the panel says open with it -- and is
            # re-anchored, because the point it was opened at last time says
            # nothing about where the title sits now (the window moved, the
            # dock moved) and a stale anchor is a menu that opens in the
            # wrong place.
            popup.entries = entries
            popup.open_at(*state["position"])
            popup.open = True

        def draw_overlay(ctx: "Context") -> bool:
            current = state.get("popup")
            if current is None or not state.get("open"):
                return False
            current.entries = entries
            if state.pop("just_opened", False):
                current.draw(ctx.p, *ctx.box)
                return True

            x, y = ctx.io.mouse_pos
            if ctx.io.mouse_wheel:
                current.wheel(x, y, ctx.io.mouse_wheel)
            if any(ctx.io.mouse_released):
                current.release()
            if any(ctx.io.mouse_down) and not any(ctx.io.mouse_clicked):
                current.drag(x, y)
            current.draw(ctx.p, *ctx.box)
            current.hover(x, y)

            selected = None
            if any(ctx.io.mouse_clicked) and not current.contains(x, y):
                # A press outside the panel dismisses the popup — the standard
                # menu contract. Without it the overlay stayed open forever and
                # swallowed every subsequent click. The press itself is not
                # spent: recorded for the next frame, so it lands on whatever
                # is under the pointer, exactly as a plain popup's does in the
                # reference -- a second menu title opens on the same click,
                # and a click meant for a control under the menu reaches it.
                # The one exception is the press on the open menu's own title:
                # that is a toggle-off, and replaying it would re-open what
                # the click just closed.
                rect = (getattr(ctx, "_menu_title_rects", {}) or {}).get(name)
                on_own_title = (rect is not None
                                and rect[0] <= x < rect[0] + rect[2]
                                and rect[1] <= y < rect[1] + rect[3])
                if not on_own_title:
                    for button in (0, 1, 2):
                        if ctx.io.mouse_clicked[button]:
                            self.storage["__replay_click__"] = (button, x, y)
                            break
                state["open"] = False
                self._popups[name] = False
                return False
            if any(ctx.io.mouse_clicked):
                result = current.press(x, y, *ctx.box)
                if result.item is not None:
                    # The pick is remembered by label, not by index: the menu
                    # rebuilds its items every frame, and a menu whose item
                    # list shifts -- Run's first row flips between "Run
                    # Script" and "Stop" the moment a script starts -- would
                    # deliver the pick to whatever sits at that index now.
                    selected = getattr(result.item, "label", None)
                elif result.closed:
                    state["open"] = False
                    self._popups[name] = False
            elif ctx.io.key_events:
                for key, text, modifiers in ctx.io.key_events:
                    result = current.key(key, text, modifiers)
                    if result.item is not None:
                        selected = getattr(result.item, "label", None)
                    if result.closed:
                        state["open"] = False
                        self._popups[name] = False
                    if selected is not None or result.closed:
                        break
            if selected is not None:
                state["selected"] = selected
                state["open"] = False
                self._popups[name] = False
                return False
            if current.tooltip:
                ctx.set_tooltip(current.tooltip, owner=("context-popup", name))
            return bool(state.get("open"))

        self.add_overlay(("context-popup", name), draw_overlay)

    @staticmethod
    def _find_menu_entry(entries, label: str):
        from .widgets.menus import Menu, MenuItem

        for entry in entries:
            if isinstance(entry, MenuItem):
                if entry.label == label or getattr(entry, "display_label", None) == label:
                    return entry
            elif isinstance(entry, Menu):
                if entry.label == label or getattr(entry, "display_label", None) == label:
                    return entry
                sub = Context._find_menu_entry(entry.entries, label)
                if sub is not None:
                    return sub
        return None

    def context_menu_item(self, label: str, shortcut: str = "", selected: bool = False,
                          enabled: bool = True, icon: str | None = None) -> bool:
        """Record a context-popup menu row (with an optional *icon*) and return its deferred selection."""
        if not self._context_popup_stack:
            return False
        from .widgets.menus import MenuItem
        from .i18n import tr

        name = self._context_popup_stack[-1]
        entries = self._menu_entry_stack[-1] if self._menu_entry_stack else self._context_popup_builds[name]
        item = MenuItem(tr(label), shortcut=shortcut, checked=selected, enabled=enabled, icon=icon)
        entries.append(item)
        state = self.state(("context_popup", name))
        self._context_popup_last_item = item

        popup = state.get("popup")
        if popup is not None and getattr(popup, "entries", None):
            existing_item = self._find_menu_entry(popup.entries, item.label)
            if existing_item is not None and getattr(existing_item, "_row", None) is not None:
                item._row = existing_item._row
                self._last_item = existing_item._row
        # The pending pick is a label (see the overlay): a menu whose items
        # changed between the press and this frame dispatches the row it
        # named, not whatever now sits at its old position.
        if state.get("selected") is not None and state.get("selected") == item.label:
            state["selected"] = None
            state["dispatched"] = True
            self._context_popup_last_item = None
            return bool(enabled)
        return False

    def set_tooltip(self, text: str, owner: Any = None) -> None:
        """This frame's tooltip, belonging to *owner* (the hovered item by default).

        Only one tooltip shows. A second call for the same item adds a line
        (a combo's full caption, then its description); one for another item
        replaces it. When and where it shows is :mod:`emtk.tooltip`'s.
        """
        if text is None or str(text) == "":
            return
        text = str(text)
        if owner is None:
            owner = self.hovered_id if self.hovered_id is not None else ("text", text)
        if self.tooltip and owner == self.tooltip_owner:
            if text not in self.tooltip.split("\n"):
                self.tooltip = f"{self.tooltip}\n{text}"
            return
        self.tooltip = text
        self.tooltip_owner = owner
        self.tooltip_plot = None

    def request_frame(self) -> None:
        """Ask the host for another draw soon (an animation, a held button)."""
        self.frame_requested = True

    def request_frame_at(self, when: float) -> None:
        """Ask for one frame at :attr:`IO.now` *when*, though nothing happens.

        Not a stream of frames: the frame's end turns the earliest such
        request into :attr:`IO.next_frame_in` and a host sleeps until then.
        """
        when = float(when)
        if self.frame_due_at is None or when < self.frame_due_at:
            self.frame_due_at = when


# --------------------------------------------------------------------------- #
# The current context, and the module-level API a port is written against
# --------------------------------------------------------------------------- #
#
# Dear ImGui code names no context: `ImGui::Button("Save")` reads `GImGui`, a
# file-static pointer to the one context (`imgui.cpp`: `ImGuiContext* GImGui`).
# A port that had to thread `ctx` through every call would not be a port; it
# would be a rewrite with the same words. So this module keeps the same shape:
# one current context, and free functions that read it.
#
#     if im.button("Save"):        # if (ImGui::Button("Save"))
#         save()
#
# The one place Python must differ is the pointer arguments. C++ writes through
# `bool*` and `float*`; here the value comes back, exactly as pyimgui and
# imgui-bundle do it, so a port from either lands unchanged::
#
#     changed, value = im.slider_float("alpha", value, 0.0, 1.0)

_CURRENT: Optional["Context"] = None

#: Held for the whole of every :func:`frame`. The current context here and
#: implot's ``gp`` are process globals, so a frame drawn on a worker thread (a
#: figure saved by a background export job) would otherwise swap them out from
#: under the GUI thread mid-frame -- a host plot then found "begin_plot()
#: inside a plot" or mismatched subplots. Reentrant: a figure saved from inside
#: a frame on the same thread nests as before.
FRAME_LOCK = threading.RLock()


def create_context(painter: Painter, box: Rect, **kwargs) -> "Context":
    """A context, made current. ``ImGui::CreateContext``."""
    ctx = Context(painter, box, **kwargs)
    set_current_context(ctx)
    return ctx


def set_current_context(ctx: Optional["Context"]) -> None:
    """Draw with *ctx* from now on (``None``: with none)."""
    global _CURRENT
    _CURRENT = ctx


@contextmanager
def _mouse_only(ctx: Context):
    """Items that no key works on, such as a divider: the Tab key passes them by."""
    ctx.push_item_flag(ItemFlags.NO_TAB_STOP, True)
    try:
        yield
    finally:
        ctx.pop_item_flag()


def get_current_context() -> "Context":
    """The context that is drawn with. Raises ``RuntimeError`` outside a frame."""
    if _CURRENT is None:
        raise RuntimeError(
            "no current im context: call im.create_context(painter, box) or "
            "use `with im.frame(painter, box):`"
        )
    return _CURRENT


@contextmanager
def frame(painter: Painter, box: Rect, io: Optional[IO] = None,
          style: Optional[Style] = None, storage: Optional[dict] = None,
          now: Optional[float] = None):
    """One frame against a fresh context, made current for the block.

    ``ImGui::NewFrame() ... ImGui::Render()`` without the bookkeeping::

        with im.frame(painter, (0, 0, 300, 200)) as ctx:
            im.text("Hello, world!")
    """
    with FRAME_LOCK:
        previous = _CURRENT
        ctx = Context(painter, box, io=io, style=style, storage=storage)
        set_current_context(ctx)
        ctx.new_frame(now)
        mark = ctx.stack_mark()
        try:
            yield ctx
        except BaseException:
            # The style, the fonts and the node editor outlive the frame: what the app pushed
            # before it raised would stay pushed in every later one.
            ctx.unwind(mark)
            raise
        finally:
            # The outer context comes back even when the frame's end raises: a hosted
            # frame that failed there left itself current, and everything its host drew
            # after it (the next docks) went into the dead child's frame and showed nothing.
            try:
                ctx.end_frame()
            finally:
                set_current_context(previous)


def get_io() -> IO:
    """``ImGui::GetIO``: pointer, keys and time of this frame, and what the host is asked for."""
    return get_current_context().io


def get_style() -> Style:
    """``ImGui::GetStyle``: sizes and colours of this context."""
    return get_current_context().style


def get_window_draw_list() -> DrawList:
    """``ImGui::GetWindowDrawList``."""
    return get_current_context().draw

get_foreground_draw_list = get_window_draw_list
get_background_draw_list = get_window_draw_list


class ImWidget(Control):
    """A ``def widget(ctx, *args, **kw)`` as a retained emtk control.

    Construct with the function and the arguments it should be called with;
    change them through :attr:`args` / :attr:`kwargs`. The result of the last
    call is :attr:`result`. Optional ``on_result(result)`` is called after
    every replay whose result is not ``None``.
    """

    def __init__(self, fn: Callable[..., Any], *args: Any, on_result: Optional[Callable[[Any], None]] = None,
                 style: Optional[Style] = None, **kwargs: Any) -> None:
        self.fn = fn
        self.args = list(args)
        self.kwargs = dict(kwargs)
        self.on_result = on_result
        self.io = IO()
        self.style = style if style is not None else Style()
        self.storage: dict = {}
        self.result: Any = None
        self.tooltip: Optional[str] = None
        self.wants_frame = False
        self._painter: Optional[Painter] = None
        self._last_click: tuple[float, int] = (0.0, -1)

    # -- the replay -------------------------------------------------------------- #
    def _replay(self) -> Any:
        if self._painter is None or self._box is None:
            return None
        ctx = Context(self._painter, self._box, io=self.io, style=self.style, storage=self.storage)
        ctx.hold_input_for_overlays()
        result = self.fn(ctx, *self.args, **self.kwargs)
        ctx.draw_overlays()
        self.result = result
        self.tooltip = ctx.tooltip
        self.wants_frame = ctx.frame_requested
        self.io.end_event()
        if result is not None and self.on_result is not None:
            self.on_result(result)
        return result

    # -- Control ------------------------------------------------------------------- #
    def draw(self, p: Painter, x: float, y: float, w: float, h: float) -> None:
        self.remember(x, y, w, h)
        self._painter = p
        self.io.begin_frame()
        self._replay()

    def _button_index(self, button: int) -> int:
        return 1 if button == RIGHT_BUTTON else 2 if button == MIDDLE_BUTTON else 0

    def press(self, px, py, x, y, w, h, modifiers=0, clicks=1, button=LEFT_BUTTON):
        self.remember(x, y, w, h)
        i = self._button_index(button)
        self.io.mouse_pos = (float(px), float(py))
        self.io.mouse_down[i] = True
        self.io.mouse_clicked[i] = True
        self.io.mouse_double_clicked[i] = clicks >= 2
        self.io.mouse_clicked_pos[i] = (float(px), float(py))
        self._modifiers(modifiers)
        return self._replay()

    def hover(self, px, py) -> Any:
        """Pointer motion with no button held (ImGui sees hover every frame)."""
        self.io.mouse_pos = (float(px), float(py))
        return self._replay()

    def drag(self, px, py, x=None, y=None, w=None, h=None, modifiers=0, button=LEFT_BUTTON):
        self.io.mouse_pos = (float(px), float(py))
        self._modifiers(modifiers)
        return self._replay()

    def release(self, px=None, py=None, x=None, y=None, w=None, h=None, modifiers=0, button=LEFT_BUTTON):
        i = self._button_index(button)
        if px is not None and py is not None:
            self.io.mouse_pos = (float(px), float(py))
        self.io.mouse_down[i] = False
        self.io.mouse_released[i] = True
        self._modifiers(modifiers)
        return self._replay()

    def key(self, key: int, text: str = "", modifiers: int = 0):
        from .keys import typed_text  # noqa: PLC0415

        self.io.key = int(key)
        self.io.text = typed_text(text, modifiers)
        self.io.key_events = [(int(key), str(text or ""), int(modifiers))]
        self._modifiers(modifiers)
        return self._replay()

    def compose(self, text: str, cursor: int | None = None):
        """The input method's preedit (:mod:`emtk.ime`): kept in ``io`` for the focused field."""
        text = str(text or "")
        self.io.preedit = text
        self.io.preedit_cursor = len(text) if cursor is None else max(0, min(int(cursor), len(text)))
        return self._replay()

    @property
    def ime_caret(self):
        """``(x, y, height)`` of the focused text caret last drawn, else ``None``."""
        return self.io.ime_caret

    def scroll(self, px, py, dx: float, dy: float, modifiers: int = 0):
        self.io.mouse_pos = (float(px), float(py))
        self.io.mouse_wheel = float(dy)
        self.io.mouse_wheel_h = float(dx)
        self._modifiers(modifiers)
        return self._replay()

    def leave(self) -> None:
        """The pointer has left the widget."""
        self.io.mouse_pos = (-1.0, -1.0)

    def _modifiers(self, modifiers: int) -> None:
        from .events import ALT_MODIFIER, CONTROL_MODIFIER, META_MODIFIER, SHIFT_MODIFIER

        self.io.key_ctrl = bool(modifiers & CONTROL_MODIFIER)
        self.io.key_shift = bool(modifiers & SHIFT_MODIFIER)
        self.io.key_alt = bool(modifiers & ALT_MODIFIER)
        self.io.key_super = bool(modifiers & META_MODIFIER)



# --------------------------------------------------------------------------- #
# The frame, as free functions
# --------------------------------------------------------------------------- #
def new_frame(now=None) -> None:
    """``ImGui::NewFrame``."""
    get_current_context().new_frame(now)


def end_frame() -> None:
    """``ImGui::EndFrame``."""
    get_current_context().end_frame()


def render() -> None:
    """``ImGui::Render``. emtk draws as it goes, so this ends the frame."""
    get_current_context().end_frame()


def get_frame_count() -> int:
    """``ImGui::GetFrameCount``: how many frames were drawn before this one."""
    return get_current_context().io.frame_count


def get_time() -> float:
    """``ImGui::GetTime``: seconds since the context started counting."""
    return get_current_context().io.now


def get_font_size() -> float:
    """``ImGui::GetFontSize``: the height of a line of text, in pixels."""
    return get_current_context().p.line_height()


def get_text_line_height() -> float:
    """``ImGui::GetTextLineHeight``: the height of a line of text, in pixels."""
    return get_current_context().p.line_height()


def get_text_line_height_with_spacing() -> float:
    """``ImGui::GetTextLineHeightWithSpacing``: from one line of text to the next, in pixels."""
    ctx = get_current_context()
    return ctx.p.line_height() + ctx.style.item_spacing[1]


def get_frame_height() -> float:
    """``ImGui::GetFrameHeight``: the height of a button or field, in pixels."""
    ctx = get_current_context()
    return ctx.p.line_height() + ctx.style.frame_padding[1] * 2.0


def get_frame_height_with_spacing() -> float:
    """``ImGui::GetFrameHeightWithSpacing``: from one line of buttons or fields to the next, in pixels."""
    return get_frame_height() + get_current_context().style.item_spacing[1]


__all__ += ["new_frame", "end_frame", "render", "get_frame_count", "get_time",
            "get_font_size", "get_text_line_height",
            "get_text_line_height_with_spacing", "get_frame_height",
            "get_frame_height_with_spacing"]
