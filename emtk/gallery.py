"""``emtk.gallery`` -- every widget in every state, on a few pages.

What it is for
--------------
One place to look at the whole look: the controls normal, under the pointer, held, with the
keyboard focus, and disabled; the tables, plots, docks, menus, dialogs and forms. It is an app
like any other::

    python -m emtk.native --app emtk.gallery:make_app
    python -m emtk.web.serve --app emtk.gallery:make_app

and it is a set of pictures (:func:`picture`): ``python docs/make_screenshots.py gallery`` writes
the pages in both themes for the documentation, and ``tests/test_gallery.py`` compares them with
the committed ones. A change to a colour, a size or a widget shows up there: look at the new
pictures, and commit them with the change.

How a state is made
-------------------
Nothing here fakes a state: every cell of :func:`states_page` is a frame of its own with its
own :class:`~emtk.im_core.IO`, and the state is the one the widget reaches when the pointer
rests on it, holds it, or Tab reaches it. A widget that shows no difference shows none here.
"""
from __future__ import annotations

import math
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from . import im
from . import im_core as _core
from . import style as _style
from .keys import KEY_TAB
from .painter import ALIGN_LEFT, ALIGN_VCENTER

__all__ = ["STATES", "WIDGETS", "Page", "Pages", "state_boxes", "states_page", "draw_page", "picture", "make_app"]

#: The columns of the state pages.
STATES = ("normal", "hovered", "pressed", "focused", "disabled")

#: Page background behind the cells; the window colour of the theme over the host colour.
_CAPTION_W = 108.0
_CELL_W = 172.0
_HEAD_H = 20.0
_GAP = 6.0


# --------------------------------------------------------------------------- #
# The widgets of the state pages
# --------------------------------------------------------------------------- #
def _keep(store: dict, name: str, value: Any):
    return store.setdefault(name, value)


def _button(_s):
    im.button("Compute")


def _primary(_s):
    im.button("Run fit", role="primary")


def _success(_s):
    im.button("Apply", role="success")


def _warning(_s):
    im.button("Pause", role="warning")


def _danger(_s):
    im.button("Delete", role="danger")


def _icon_button(_s):
    im.button("💾 Save as…")


def _small(_s):
    im.small_button("Small")


def _toggle_off(_s):
    im.toggle_button("Grid", False)


def _toggle_on(_s):
    im.toggle_button("Grid", True)


def _arrow(_s):
    im.arrow_button("##arrow", im.Dir.RIGHT)


def _check_off(_s):
    im.checkbox("Logarithmic", False)


def _check_on(_s):
    im.checkbox("Logarithmic", True)


def _check_mixed(_s):
    im.checkbox_tristate("All channels", None)


def _radio_off(_s):
    im.radio_button("Donor", False)


def _radio_on(_s):
    im.radio_button("Acceptor", True)


def _link(_s):
    im.text_link("Open the manual")


def _slider(s):
    im.set_next_item_width(-60.0)
    _c, s["v"] = im.slider_float("tau / ns", _keep(s, "v", 3.85), 0.0, 10.0)


def _slider_int(s):
    im.set_next_item_width(-60.0)
    _c, s["v"] = im.slider_int("bins", _keep(s, "v", 64), 1, 256)


def _drag(s):
    im.set_next_item_width(-60.0)
    _c, s["v"] = im.drag_float("shift", _keep(s, "v", 0.125))


def _text(s):
    im.set_next_item_width(-60.0)
    _c, s["v"] = im.input_text("name", _keep(s, "v", "Sample A"))


def _text_hint(s):
    im.set_next_item_width(-60.0)
    _c, s["v"] = im.input_text("filter", _keep(s, "v", ""), "type to filter")


def _input_int(s):
    im.set_next_item_width(-60.0)
    _c, s["v"] = im.input_int("count", _keep(s, "v", 12))


def _combo(s):
    im.set_next_item_width(-60.0)
    _c, s["v"] = im.combo("model", _keep(s, "v", 0), ["Two lifetimes", "Gaussian", "Worm-like chain"])


def _select_off(_s):
    im.selectable("burst_0001.ptu", False)


def _select_on(_s):
    im.selectable("burst_0002.ptu", True)


def _header(_s):
    im.collapsing_header("Background")


def _tree(_s):
    im.tree_node("Detectors")


def _tab_on(_s):
    if im.begin_tab_bar("tabs"):
        im.begin_tab_item("Histogram")
        im.end_tab_item()
        im.end_tab_bar()


def _color(_s):
    im.color_button("##c", (66, 150, 250, 255), 0, (28.0, 0.0))


def _progress(_s):
    im.progress_bar(0.62, (-1.0, 0.0))


@dataclass(frozen=True)
class Widget:
    """One row of a state page: its caption, what draws it, and the states it has."""

    caption: str
    draw: Callable[[dict], Any]
    states: tuple = STATES


#: The rows of the state pages: page title -> widgets.
WIDGETS: dict[str, list[Widget]] = {
    "Buttons": [
        Widget("button", _button), Widget("primary", _primary), Widget("success", _success),
        Widget("warning", _warning), Widget("danger", _danger), Widget("with icon", _icon_button),
        Widget("small", _small), Widget("toggle, off", _toggle_off), Widget("toggle, on", _toggle_on),
        Widget("arrow", _arrow), Widget("link", _link),
    ],
    "Fields": [
        Widget("check box", _check_off), Widget("checked", _check_on), Widget("partly", _check_mixed),
        Widget("radio", _radio_off), Widget("chosen", _radio_on),
        Widget("slider", _slider), Widget("integer slider", _slider_int), Widget("drag", _drag),
        Widget("text", _text), Widget("empty, hint", _text_hint), Widget("spin box", _input_int),
        Widget("choice", _combo), Widget("row", _select_off), Widget("selected row", _select_on),
        Widget("section", _header), Widget("tree node", _tree), Widget("tab", _tab_on),
        Widget("colour", _color), Widget("progress", _progress, ("normal", "disabled")),
    ],
}


@dataclass
class _Cell:
    """One widget in one state: its own input and widget memory."""

    io: Any = field(default_factory=_core.IO)
    storage: dict = field(default_factory=dict)
    values: dict = field(default_factory=dict)
    rect: tuple | None = None
    frames: int = 0


def _cell(painter, box, widget: Widget, state: str, cell: _Cell) -> None:
    """One frame of *widget* brought into *state*."""
    io = cell.io
    io.wall_clock = False
    io.delta_time = 1.0 / 60.0
    rect = cell.rect
    centre = None if rect is None else (rect[0] + min(rect[2] * 0.4, 40.0), rect[1] + rect[3] * 0.5)
    if centre is not None and state in ("hovered", "pressed"):
        io.mouse_pos = centre
        if state == "pressed" and not io.mouse_down[0]:
            io.mouse_down[0] = io.mouse_clicked[0] = True
            io.mouse_clicked_pos[0] = centre
    elif centre is not None and state == "focused" and cell.frames == 1:
        io.key = KEY_TAB
        io.key_events.append((KEY_TAB, "", 0))
    with im.frame(painter, box, io=io, storage=cell.storage) as ctx:
        if state == "disabled":
            im.begin_disabled()
        widget.draw(cell.values)
        cell.rect = ctx.get_item_rect() or cell.rect
        if state == "disabled":
            im.end_disabled()
    cell.frames += 1


def states_size(title: str) -> tuple[float, float]:
    """The size of :func:`states_page` for *title*, in logical pixels."""
    rows = len(WIDGETS[title])
    return (_CAPTION_W + _CELL_W * len(STATES) + _GAP, _HEAD_H + rows * 22.0 + _GAP * 2)


def state_boxes(title: str, x: float = 8.0, y: float = 8.0) -> dict:
    """``{(caption, state): (x, y, w, h)}``: where :func:`states_page` draws each cell."""
    return {(widget.caption, state): (x + _CAPTION_W + column * _CELL_W, y + _HEAD_H + row * 22.0,
                                      _CELL_W - 14.0, 20.0)
            for row, widget in enumerate(WIDGETS[title])
            for column, state in enumerate(STATES) if state in widget.states}


def states_page(painter, box, title: str, cells: dict) -> None:
    """The widgets of :data:`WIDGETS` [*title*] in every state, one frame of each cell."""
    x, y, _w, _h = box
    boxes = state_boxes(title, x, y)
    for column, state in enumerate(STATES):
        painter.text(x + _CAPTION_W + column * _CELL_W, y, _CELL_W, _HEAD_H,
                     ALIGN_LEFT | ALIGN_VCENTER, state, _style.DIM)
    for row, widget in enumerate(WIDGETS[title]):
        top = y + _HEAD_H + row * 22.0
        painter.text(x + _GAP, top, _CAPTION_W, painter.line_height() + 3.0,
                     ALIGN_LEFT | ALIGN_VCENTER, widget.caption, _style.DIM)
        for state in widget.states:
            _cell(painter, boxes[widget.caption, state], widget, state,
                  cells.setdefault((title, row, state), _Cell()))


# --------------------------------------------------------------------------- #
# The other pages: one app each
# --------------------------------------------------------------------------- #
_FILES = [
    {"file": "m000_a488.ptu", "photons": 1250341, "rate": 41.678, "tau": 3.94, "chi2": 1.02, "state": "fitted"},
    {"file": "m001_a488.ptu", "photons": 982004, "rate": 32.733, "tau": 3.91, "chi2": 1.08, "state": "fitted"},
    {"file": "m002_free_dye_long_name.ptu", "photons": 76120, "rate": 2.537, "tau": 0.37, "chi2": 14.7, "state": "poor"},
    {"file": "m003.ptu", "photons": 0, "rate": 0.0, "tau": float("nan"), "chi2": float("nan"), "state": "empty"},
    {"file": "m004.ptu", "photons": 1530, "rate": 0.051, "tau": -0.02, "chi2": 0.96, "state": "queued"},
    {"file": "m005.ptu", "photons": 5010777, "rate": 167.026, "tau": 4.05, "chi2": 1.00, "state": "fitted"},
]


class Page:
    """One page of the gallery: a title, a size and a ``draw(box)`` run inside a frame."""

    def __init__(self, title: str, size: tuple[float, float], draw: Callable[[Any], None],
                 clicks: tuple = (), hover: tuple | None = None, behind: bool = False) -> None:
        self.title = title
        self.size = size
        self.draw = draw
        #: Names (:attr:`Pages.rects`) clicked in order, and the one the pointer rests on, before
        #: the picture is taken: a menu nobody opened shows nothing.
        self.clicks = clicks
        self.hover = hover
        #: A window here shows what lies behind it, blurred, from the frame it opened in.
        self.behind = behind


class _FormModel:
    """What the form page edits."""

    def __init__(self) -> None:
        self.model_name = "Two lifetimes"
        self.tau1, self.tau2, self.x1 = 3.85, 1.2, 0.65
        self.background, self.auto_bg = 0.02, True
        self.bins, self.first, self.last = 64, 120, 3400
        self.method = "Maximum likelihood"
        self.path = "/data/2026-12-01/measurement_with_a_long_name/m000_a488.ptu"
        self.note = "Donor only reference, 10 mM MgCl2"
        self.shift = 0.0
        self.fraction = 0.45
        self.files = _FILES
        self.no_files: list = []
        self.chosen = _FILES[1]

    def fit(self) -> None: ...

    def reset(self) -> None: ...

    def enabled(self, name: str) -> bool:
        return name not in ("background", "reset")


_FORM = {"sections": [
    {"type": "panel", "title": "Data", "sections": [
        {"type": "value", "attr": "path", "label": "File", "kind": "str", "elide": "start"},
        {"type": "value", "attr": "note", "label": "Note", "kind": "str"},
    ]},
    {"type": "panel", "title": "Model", "n_col": 2, "sections": [
        {"type": "choice", "attr": "model_name", "label": "Model",
         "options": ["One lifetime", "Two lifetimes", "Gaussian distances"]},
        {"type": "value", "attr": "bins", "label": "Bins", "kind": "int", "minimum": 1, "maximum": 4096},
        {"type": "value", "attr": "tau1", "label": "τ₁ [ns]", "kind": "float", "decimals": 3},
        {"type": "value", "attr": "x1", "label": "x₁", "kind": "float", "decimals": 3},
        {"type": "value", "attr": "tau2", "label": "τ₂ [ns]", "kind": "float", "decimals": 3},
        {"type": "value", "attr": "shift", "label": "Shift [ns]", "kind": "float", "decimals": 3},
    ]},
    {"type": "panel", "title": "Background", "sections": [
        {"type": "toggle", "attr": "auto_bg", "label": "Estimate from the tail"},
        {"type": "value", "attr": "background", "label": "Constant", "kind": "float"},
        {"type": "value", "attr": "fraction", "label": "Scatter", "kind": "float", "style": "slider",
         "minimum": 0.0, "maximum": 1.0},
        {"type": "choice", "attr": "method", "label": "Method", "style": "radio",
         "options": ["Maximum likelihood", "Least squares"]},
    ]},
    {"type": "button_row", "buttons": [
        {"label": "Run fit", "action": "fit", "role": "primary"},
        {"label": "Reset", "action": "reset"}, {"label": "Delete", "action": "reset2", "role": "danger"}]},
    {"type": "info", "text": "4 free parameters, 3281 channels"},
]}


_TABLE = {"sections": [{
    "type": "custom", "key": "data_table", "title": "Data table", "options": {
    "source": "files", "row_key": "file", "selected_attr": "chosen", "filter": True, "status": True, "height": 160,
    "fit_columns": True,
    "description": "Files of this measurement",
    "columns": [
        {"key": "file", "title": "File", "description": "The photon stream"},
        {"key": "photons", "title": "Photons", "format": "%d"},
        {"key": "rate", "title": "Rate", "units": "kHz", "format": "%.2f"},
        {"key": "tau", "title": "τ", "units": "ns", "format": "%.2f"},
        {"key": "chi2", "title": "χ²", "format": "%.2f"},
        {"key": "state", "title": "State"},
    ]},
}]}


_EMPTY_TABLE = {"sections": [
    {"type": "data_table", "key": "curves", "source": "no_files", "height": 120,
     "placeholder": "No decay is loaded yet. Load a photon file, or drop one here.", "columns": [
        {"key": "file", "title": "File", "stretch": 1}, {"key": "tau", "title": "Lifetime / ns"}]},
]}


def _begin(name: str, box) -> tuple[float, float, float, float]:
    """A window on the page itself: no frame, its contents a few pixels in. Returns their box."""
    x, y, w, h = box
    inner = (x + 8.0, y + 6.0, max(w - 16.0, 1.0), max(h - 12.0, 1.0))
    im.begin(name, inner, im.WindowFlags.NO_BACKGROUND)
    return inner


class Pages:
    """The pages and what they remember between frames."""

    def __init__(self) -> None:
        self.values: dict = {}
        self.cells: dict = {}
        self.rects: dict = {}
        self._table = None
        self._docks = None
        self._questions = None
        self._ribbon = None
        self._waiting = None
        self._empty = None
        self._form_state = None
        self._form_model = _FormModel()
        self._dialog = None
        self.pages: list[Page] = [
            *(Page(title, states_size(title), self._states(title)) for title in WIDGETS),
            Page("Form", (460.0, 330.0), self.form),
            Page("Tables", (560.0, 330.0), self.tables),
            Page("Plots", (900.0, 620.0), self.plots),
            Page("Small plots", (930.0, 300.0), self.small_plots),
            Page("Docks", (760.0, 420.0), self.docks),
            Page("Menus", (420.0, 250.0), self.menus, clicks=("menu",), hover="item"),
            Page("Dialog", (520.0, 260.0), self.dialog, behind=True),
            Page("Question", (520.0, 260.0), self.question, behind=True),
            Page("Messages", (720.0, 380.0), self.messages, hover="tip"),
            Page("Text", (560.0, 420.0), self.text),
            Page("Dates", (520.0, 330.0), self.dates),
            Page("Ribbon", (760.0, 130.0), self.ribbon),
        ]

    def page(self, title: str) -> Page:
        """The page named *title* (``KeyError`` with the names when there is none)."""
        for page in self.pages:
            if page.title == title:
                return page
        raise KeyError(f"{title!r} is not a page ({', '.join(p.title for p in self.pages)})")

    def _states(self, title: str):
        def draw(box) -> None:
            states_page(_core.get_current_context().p, box, title, self.cells)

        return draw

    # ------------------------------------------------------------ the pages
    def form(self, box) -> None:
        """A form from a specification."""
        from .view_form import FormState, draw_form  # noqa: PLC0415

        if self._form_state is None:
            self._form_state = FormState()
        _begin("form", box)
        draw_form(_FORM, self._form_model, self._form_state)
        im.end()

    def tables(self, box) -> None:
        """A table of data, and a table of widgets."""
        from .view_form import FormState, draw_form  # noqa: PLC0415

        if self._table is None:
            self._table = FormState()
        _begin("tables", box)
        draw_form(_TABLE, self._form_model, self._table)
        im.separator_text("Table of widgets")
        if im.begin_table("t", 4, im.TableFlags.BORDERS | im.TableFlags.ROW_BG):
            for heading in ("Parameter", "Value", "Fixed", "Link"):
                im.table_setup_column(heading)
            im.table_headers_row()
            for i, (name, value) in enumerate((("tau 1", 3.85), ("tau 2", 1.2), ("shift", -0.031))):
                im.table_next_row()
                im.table_next_column()
                im.align_text_to_frame_padding()
                im.text(name)
                im.table_next_column()
                im.push_id(i)
                im.set_next_item_width(-1.0)
                im.input_float("##v", value)
                im.table_next_column()
                im.checkbox("##f", i == 2)
                im.table_next_column()
                im.align_text_to_frame_padding()
                im.text_disabled("not linked")
                im.pop_id()
            im.end_table()
        im.end()

    def plots(self, box) -> None:
        """Lines, a decay with its fit, bars, points, a heat map and error bars."""
        x, y, w, h = _begin("plots", box)
        gap = 8.0
        pw, ph = (w - 2 * gap) / 3.0, (h - gap) / 2.0
        for i, draw in enumerate((_plot_lines, _plot_decay, _plot_histogram, _plot_scatter,
                                  _plot_heatmap, _plot_errors)):
            im.set_cursor_screen_pos((x + (i % 3) * (pw + gap), y + (i // 3) * (ph + gap)))
            draw((pw, ph))
        im.end()

    def small_plots(self, box) -> None:
        """Plots from 60 pixels on."""
        x, y, _w, _h = _begin("small plots", box)
        at = x
        for i, (pw, ph) in enumerate(((60.0, 60.0), (90.0, 90.0), (120.0, 120.0), (160.0, 200.0),
                                      (220.0, 90.0), (210.0, 280.0))):
            im.set_cursor_screen_pos((at, y))
            _plot_small(f"##small{i}", (pw, ph))
            at += pw + 8.0
        im.end()

    def docks(self, box) -> None:
        """Docked windows and tabs."""
        from .docking import DockManager, Region, Split  # noqa: PLC0415

        if self._docks is None:
            docks = DockManager(Split("h", 0.3, Region("left"),
                                      Split("v", 0.66, Region("center"), Region("bottom"))))
            docks.add_window("fit", "Fit", self._dock_form, dock="left")
            docks.add_window("table", "Parameters", self._dock_text, dock="left")
            docks.add_window("plot", "Decay", lambda b: _plot_decay((-1.0, -1.0)), dock="center")
            for key, title in (("res", "Residuals"), ("acf", "Autocorrelation"), ("corr", "Correlation matrix"),
                               ("post", "Posterior samples"), ("chi", "Chi2 surface"), ("log", "Log"),
                               ("info", "Information")):
                docks.add_window(key, title, self._dock_text, dock="bottom")
            docks.add_window("notes", "Notes", self._dock_text, box=(470.0, 60.0, 230.0, 130.0))
            self._docks = docks
        self._docks.draw(box)

    def _dock_form(self, _box) -> None:
        v = self.values
        _c, v["n"] = im.input_text("name", v.get("n", "trace 1"))
        _c, v["f"] = im.slider_float("frequency", v.get("f", 3.0), 0.5, 10.0)
        _c, v["e"] = im.checkbox("envelope", v.get("e", True))
        im.button("Reset layout")

    def _dock_text(self, _box) -> None:
        im.text_wrapped("Drag a tab to undock it, drag a title bar onto a pad to dock the window there.")

    def menus(self, box) -> None:
        """A menu bar with one menu open."""
        im.begin("menus", box)
        if im.begin_menu_bar():
            if im.begin_menu("File"):
                im.menu_item("Open…", "Ctrl+O")
                self.rects["item"] = im.get_item_rect()
                im.menu_item("Save", "Ctrl+S")
                im.separator()
                im.menu_item("Autosave", "", True)
                im.menu_item("Export (nothing to export)", "Ctrl+E", False, False)
                if im.begin_menu("Recent"):
                    im.menu_item("m000.ptu")
                    im.end_menu()
                im.separator()
                im.menu_item("Quit", "Ctrl+Q")
                im.end_menu()
            self.rects["menu"] = im.get_item_rect()
            im.same_line()
            if im.begin_menu("Edit"):
                im.menu_item("Copy", "Ctrl+C")
                im.end_menu()
            im.same_line()
            if im.begin_menu("View"):
                im.menu_item("Zoom in")
                im.end_menu()
            im.end_menu_bar()
        im.text("The window under the menu")
        im.end()

    def dialog(self, box) -> None:
        """A dialog window."""
        from .dialog_window import DialogWindow  # noqa: PLC0415

        im.begin("behind", box)
        im.text("What the dialog covers")
        im.button("Behind")
        im.end()
        if self._dialog is None:
            self._dialog = DialogWindow("Export settings", size=(340.0, 180.0))
            self._dialog.show()
        self._dialog.begin(box)
        v = self.values
        _c, v["fmt"] = im.combo("format", v.get("fmt", 0), ["PNG", "SVG", "PDF"])
        _c, v["dpi"] = im.input_int("dpi", v.get("dpi", 300))
        _c, v["bg"] = im.checkbox("transparent background", v.get("bg", False))
        im.separator()
        im.button("Export", role="primary")
        im.same_line()
        im.button("Cancel")
        self._dialog.end()

    def question(self, box) -> None:
        """A question with its answers."""
        from .message_dialog import MessageDialogs  # noqa: PLC0415

        im.begin("behind", box)
        im.text("What the question covers")
        im.end()
        if self._questions is None:
            self._questions = MessageDialogs()
            self._questions.choice(
                "Unsaved changes", "Save the project before closing? Three fits have changed since it was "
                "last saved.", {"save": "Save", "discard": "Discard", "cancel": "Cancel"},
                detail="/data/2026-12-01/project.csp")
        self._questions.draw(box)

    def messages(self, box) -> None:
        """What a program says besides its data: nothing there yet, busy, what a button does, an error."""
        from . import implot  # noqa: PLC0415
        from .frame_errors import FrameError, draw_error_panel  # noqa: PLC0415
        from .offset_painter import OffsetPainter  # noqa: PLC0415
        from .view_form import FormState, draw_form  # noqa: PLC0415
        from .widgets.progress import ProgressOverlay  # noqa: PLC0415

        if self._waiting is None:
            self._empty = FormState()
            self._waiting = ProgressOverlay()
            self._waiting.begin("Sampling the posterior", message="chain 3 of 8", cancellable=True)
            self._waiting.fraction = 0.35
        self._waiting._started = time.monotonic() - 83.4     # a picture does not depend on when it is taken
        x, y, w, h = _begin("messages", box)
        half = (w - 8.0) / 2.0
        im.begin_child("empty", (half, h))
        im.button("Load a decay")
        im.set_item_tooltip("Open a photon file or a decay (Ctrl+O). Several files are added up.")
        self.rects["tip"] = im.get_item_rect()
        draw_form(_EMPTY_TABLE, self._form_model, self._empty)
        if implot.begin_plot("##nothing yet", (-1.0, -1.0)):
            implot.setup_axes("time / ns", "counts")
            implot.end_plot()
        im.end_child()
        im.end()
        painter = _core.get_current_context().p
        left, height = x + half + 8.0, (h - 8.0) / 2.0
        painter.push_clip(left, y, half, height)
        self._waiting.paint(OffsetPainter(painter, left, y), half, height)
        painter.pop_clip()
        error = ValueError("tau must be larger than 0 ns, not -1.2")
        draw_error_panel(painter, left, y + height + 8.0, half, height, FrameError(error, 1), whole_frame=False)

    def text(self, box) -> None:
        """Headings, text and the fonts of the system."""
        from .widgets.markdown import render_markdown  # noqa: PLC0415

        _begin("text", box)
        render_markdown(_MARKDOWN)
        im.end()

    def dates(self, box) -> None:
        """Calendar, dates, times, instruments, lists and colours."""
        import datetime as dt  # noqa: PLC0415

        from .keys import KEY_R, MOD_CTRL  # noqa: PLC0415

        _begin("dates", box)
        im.begin_group()
        im.push_item_width(150.0)
        im.calendar("##calendar", dt.date(2026, 10, 19), today=dt.date(2026, 10, 21), show_week_numbers=True)
        im.date_input("acquired", dt.date(2026, 10, 19))
        im.time_input("start", dt.time(14, 30, 5))
        im.pop_item_width()
        im.end_group()
        im.same_line()
        im.begin_group()
        im.push_item_width(150.0)
        im.dial("gain", 6.5, 0.0, 10.0, notches=11)
        im.lcd_number(1234.5, digits=6, fmt="%.1f", label="count rate##lcd")
        im.key_sequence_input("shortcut", MOD_CTRL | KEY_R)
        im.list_box("##list", 1, ["Donor", "Acceptor", "Sensitised"])
        im.pop_item_width()
        im.color_edit3("colour", (66, 150, 250))
        im.end_group()
        im.end()

    def ribbon(self, box) -> None:
        """A ribbon of tools."""
        from .ribbon import Ribbon, RibbonButton, RibbonGroup, RibbonTab  # noqa: PLC0415

        if self._ribbon is None:
            self._ribbon = Ribbon([
                RibbonTab("Home", [
                    RibbonGroup("Project", [RibbonButton("open", "Open", "📂", large=True),
                                            RibbonButton("save", "Save", "💾"),
                                            RibbonButton("undo", "Undo", "↩", enabled=False)]),
                    RibbonGroup("Fit", [RibbonButton("run", "Run", "🚀", large=True),
                                        RibbonButton("scan", "Scan", "📈"),
                                        RibbonButton("sample", "Sample posterior", "🎲")]),
                ]),
                RibbonTab("Tools", []), RibbonTab("Help", []),
            ])
        self._ribbon.draw(box)


_MARKDOWN = """# Lifetime analysis

A *fluorescence decay* is fitted with **two lifetimes**; see the [manual](https://example.org).

## Steps

1. Load the instrument response.
2. Choose the fit range, for example `120` to `3400`.
   - the background is taken from the tail

> A reduced chi-square near 1 does not prove the model.

| Quantity | Value | Unit |
|---|---:|---|
| lifetime 1 | 3.85 | ns |
| lifetime 2 | 1.20 | ns |

```python
fit = decay.fit(model="two lifetimes")
```
"""


# --------------------------------------------------------------------------- #
# The plots
# --------------------------------------------------------------------------- #
def _decay(n: int = 400) -> tuple[list, list, list]:
    import random  # noqa: PLC0415

    rng = random.Random(3)
    xs = [i * 0.05 for i in range(n)]
    model = [2.0 + 9000.0 * (0.7 * math.exp(-x / 3.8) + 0.3 * math.exp(-x / 0.9)) if x > 1.0
             else 2.0 + 9000.0 * math.exp(-((x - 1.0) / 0.25) ** 2) for x in xs]
    data = [max(rng.gauss(m, math.sqrt(m)), 1.0) for m in model]
    return xs, data, model


def _plot_lines(size) -> None:
    from . import implot  # noqa: PLC0415

    if implot.begin_plot("Several curves", size):
        implot.setup_axes("time / s", "signal / a.u.")
        xs = [i * 0.05 for i in range(201)]
        for k in range(6):
            implot.plot_line(f"channel {k + 1}", xs, [math.sin(x + 0.6 * k) * (1 - 0.1 * k) for x in xs])
        implot.end_plot()


def _plot_decay(size) -> None:
    from . import implot  # noqa: PLC0415

    xs, data, model = _decay()
    if implot.begin_plot("Decay##decay", size):
        implot.setup_axes("time / ns", "counts")
        implot.setup_axis_scale(implot.AXIS_Y1, implot.SCALE_LOG10)
        implot.plot_scatter("data", xs, data)
        implot.plot_line("model", xs, model)
        implot.end_plot()


def _plot_histogram(size) -> None:
    import random  # noqa: PLC0415

    from . import implot  # noqa: PLC0415

    rng = random.Random(1)
    if implot.begin_plot("Transfer efficiency", size):
        implot.setup_axes("E", "bursts")
        implot.plot_histogram("low", [rng.gauss(0.25, 0.08) for _ in range(900)], 30)
        implot.plot_histogram("high", [rng.gauss(0.7, 0.07) for _ in range(700)], 30)
        implot.end_plot()


def _plot_scatter(size) -> None:
    import random  # noqa: PLC0415

    from . import implot  # noqa: PLC0415

    rng = random.Random(2)
    if implot.begin_plot("Small and large numbers", size):
        implot.setup_axes("concentration / M", "count rate / Hz")
        implot.plot_scatter("sample", [rng.uniform(1e-9, 9e-9) for _ in range(80)],
                            [rng.uniform(-2.0e6, 4.0e6) for _ in range(80)])
        implot.end_plot()


def _plot_heatmap(size) -> None:
    from . import implot  # noqa: PLC0415

    n = 24
    values = [math.exp(-((i - 8) ** 2 + (j - 14) ** 2) / 40.0) for i in range(n) for j in range(n)]
    if implot.begin_plot("Image", size):
        implot.setup_axes("x / µm", "y / µm")
        implot.plot_heatmap("##h", values, n, n, 0.0, 1.0, "", (0.0, 0.0), (12.0, 12.0))
        implot.end_plot()


def _plot_errors(size) -> None:
    from . import implot  # noqa: PLC0415

    xs = [1.0, 2.0, 3.0, 4.0, 5.0]
    ys = [0.7, 0.78, 0.7, 0.35, 0.25]
    fine = [1.0 + 0.04 * i for i in range(101)]
    if implot.begin_plot("Error bars", size):
        implot.setup_axes("sample", "ratio")
        implot.plot_shaded("band", fine, [0.5 + 0.3 * math.cos(x) - 0.08 for x in fine],
                           [0.5 + 0.3 * math.cos(x) + 0.08 for x in fine],
                           spec=implot.PlotSpec(fill_alpha=0.3))
        implot.plot_error_bars("data", xs, ys, [0.06] * 5, 5)
        implot.plot_scatter("data", xs, ys, 5, spec=implot.PlotSpec(marker=implot.MARKER_SQUARE))
        implot.end_plot()


def _plot_small(title: str, size) -> None:
    from . import implot  # noqa: PLC0415

    if implot.begin_plot(title, size):
        implot.setup_axes("Number of photons (red)", "Transfer efficiency")
        implot.plot_line("a curve with a long name", [0.0, 1.0, 2.0, 3.0], [0.1, 120.0, 40.0, 90.0])
        implot.end_plot()


# --------------------------------------------------------------------------- #
# Drawing a page, and the app
# --------------------------------------------------------------------------- #
def draw_page(painter, page: Page, io=None, storage: dict | None = None,
              margin: float = 8.0) -> None:
    """One frame of *page* on *painter*, on the theme's window colour, *margin* px in."""
    w, h = page.size
    painter.fill_rect(0.0, 0.0, w + 2 * margin, h + 2 * margin, _style.window_colour())
    with im.frame(painter, (margin, margin, w, h), io=io, storage=storage):
        page.draw((margin, margin, w, h))


def picture(title: str, painter: Callable[[int, int], Any] | None = None, frames: int = 24):
    """The page *title* as it looks at rest, its menu open and its tooltip up, in the current theme.

    *painter* makes the canvas from a width and a height; the last one drawn on is returned.
    The default is a :class:`emtk.testing.PixelPainter` of twice the size, as on a sharp
    screen, in the interface face.
    """
    sharp = painter is None
    if sharp:
        from .painter import adopt_interface_font  # noqa: PLC0415
        from .scaled_painter import ScaledPainter  # noqa: PLC0415
        from .testing import PixelPainter  # noqa: PLC0415

        def painter(width: int, height: int):
            canvas = ScaledPainter(PixelPainter(width * 2, height * 2), 2.0)
            adopt_interface_font(canvas)
            return canvas

    pages = Pages()
    page = pages.page(title)
    io, storage = _core.IO(), {}
    io.wall_clock, io.delta_time = False, 0.1      # tooltips wait: by frames here, not by the clock

    def frame(seen: bool = not sharp or page.behind):
        canvas = painter(round(page.size[0]) + 16, round(page.size[1]) + 16)
        if not seen:                        # a frame before the last: nobody looks at its pixels
            canvas.push_clip(0.0, 0.0, 0.0, 0.0)
        draw_page(canvas, page, io=io, storage=storage)
        return canvas

    def middle(name: str) -> tuple[float, float]:
        x, y, w, h = pages.rects[name]
        return (x + w / 2.0, y + h / 2.0)

    canvas = [frame() for _ in range(3)][-1]
    for name in page.clicks:
        io.mouse_pos = io.mouse_clicked_pos[0] = middle(name)
        io.mouse_down[0] = io.mouse_clicked[0] = True
        frame()
        io.mouse_down[0] = io.mouse_clicked[0] = False
        io.mouse_released[0] = True
        frame()
        io.mouse_released[0] = False
        frame()
    if page.hover:
        io.mouse_pos = middle(page.hover)
    for _ in range(frames - 1):
        frame()
    canvas = frame(True)
    return canvas.painter if sharp else canvas


def make_app():
    """The gallery as an app: a page list on the left, the page beside it."""
    from .app import ImApp  # noqa: PLC0415

    pages = Pages()
    chosen = {"page": pages.pages[0].title, "theme": None}

    def gui() -> None:
        viewport = im.get_main_viewport()
        x, y = viewport.pos
        w, h = viewport.size
        im.begin("pages", (x, y, 130.0, h))
        from . import theme  # noqa: PLC0415

        names = list(theme.THEMES)
        at = names.index(theme.current_theme()) if theme.current_theme() in names else -1
        im.set_next_item_width(-1.0)
        changed, at = im.combo("##theme", at, names)
        if changed:
            theme.apply_theme(names[at])
        im.separator()
        for page in pages.pages:
            if im.selectable(page.title, page.title == chosen["page"]):
                chosen["page"] = page.title
        im.end()
        page = pages.page(chosen["page"])
        page.draw((x + 140.0, y + 6.0, max(w - 146.0, 1.0), max(h - 12.0, 1.0)))

    return ImApp(gui)
