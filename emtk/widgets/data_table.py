"""Tables declared in a ``view.json``: AutoForm's ``table`` and ``data_table``.

ChiSurf tools declare tables as data. Two dialects exist, and both are read
here, key for key, as the Qt renderer reads them:

``{"type": "table", ...}``
    the built-in record table: ``source`` (a model attribute or zero-argument
    method returning rows), ``columns`` (``key``, ``label``, ``width``,
    ``description``), ``selected_call`` / ``selected_attr`` /
    ``activated_call``, ``height``, ``expand``;
``{"type": "custom", "key": "data_table", "options": {...}}``
    the scalable table: ``source`` (records, or a mapping of equal-length
    arrays), ``columns`` (``key``, ``title``, ``units``, ``visible``,
    ``width``, ``tooltip``), ``selected_call``, ``height``.

and a handful of options both renderers honour, because a ranked or streamed
table needs them and neither dialect had them:

``display: "bar"`` and ``range: [lo, hi]`` on a column
    the value is drawn as a bar under the cell's text, ``(v - lo)/(hi - lo)``
    of the width. A range that spans zero draws a *diverging* bar from the zero
    point, coloured by sign -- a correlation reads at a glance;
``format`` on a column
    printf spec for numbers (``"%.3f"``); numbers otherwise use ``%.6g``;
``columns_source``
    a model method returning the column list, for a table whose columns are
    only known at run time (a score whose name and range depend on a setting);
``sort: {"key", "descending"}``
    the initial order; a header click sorts by that column, again flips it;
``filter: true``
    a filter box above the rows, matching any cell;
``tooltip_key``
    the record field holding a row's longer description: the tooltip of the
    row under the pointer, as in the Qt table, and the selected row's shown
    under the rows -- unless ``selection_note: false``, for a form that shows
    the selected row's detail itself;
``row_key``
    the record field that identifies a row, so a selection survives rows
    streaming in above it. Without one, a row is its position in the source;
``editable`` (the section, or one column)
    cells the user may change: a ``True``/``False`` cell is a check box a click
    flips, any other cell opens for typing on a double click (Enter commits,
    Escape cancels, a click elsewhere commits). The new value is written into
    a mutable record and handed to ``edited_call(record, key, value)``;
``activated_cell_call``
    called as ``activated_cell_call(record, key)`` on a double click that does
    not open a cell: like ``activated_call``, with the key of the column that
    was double-clicked -- a cell that names another record opens *that* one;
``display: "link"`` on a column
    the cell text is drawn in the link colour and underlined: a value that
    names another record, opened by a double click (``activated_cell_call``);
``background`` on a column
    ``{value: "#rrggbb"}``: a cell whose text is one of the keys is filled
    with that colour -- a status column reads at a glance; its text is drawn
    in the ink that contrasts with the fill (dark on pale, light on dark);
``drag_call``
    rows can be pulled out of the table: ``drag_call(record, x, y, dropped)``
    while a pressed row moves past a few pixels, and once more with
    ``dropped=True`` where the button comes up -- the model decides what lies
    under that point (a dataset dropped onto a fit). A call that takes an
    ``on_table`` keyword is also told whether the pointer is over the table
    itself (a row let go there went nowhere);
``fit_rows``
    the table is as tall as its header and rows, no scrolling (``height``
    then caps it). With a ``tooltip_key`` there is room for the selected row's
    note below them, selected or not, so the form does not move;
``display: "button"`` and ``call`` on a column
    the cell is a small button labelled with the cell text; a click on it
    selects the row and calls ``call(record)`` on the model. An empty cell
    has no button -- a row says ``"Approve"`` only while it can be approved;
``choices`` on an editable column
    the cell is a selector: a click on it opens a list of the choices (a
    popup at the pointer, the current one ticked) and the one picked is
    written like a typed value (``edited_call(record, key, value)``). Each
    choice is a value, or ``{"value", "label"}`` when the cell shows a label
    for a stored value; a value that is none of them (a group row's
    ``"mixed"``) is shown as it is. Enter or F2 on the selected row opens the
    list too, never a typing field;
``display: "script"`` on a column
    ``_{…}`` / ``^{…}`` in the cell text are drawn as sub- and superscripts
    (``w_{z} [nm]``), see :mod:`emtk.script_text`;
``icon_key`` on a column
    the record field holding a pictogram, drawn before the cell's text; the text
    itself stays what it is, for the filter, the clipboard and the sort;
``delete_call``
    called with the selected record when Delete (or Backspace) is pressed;
``context_call``
    called as ``context_call(record, key, (x, y))`` on a right click: the row
    under the pointer (selected first; ``None`` on the header) and the column
    key. The model opens its own menu there -- a painter has no popup of its
    own;
``context_menu``
    a list of ``{"label", "call", "description", "enabled_when"}`` items opened
    as a popup by a right click on a row or Shift+F10 / Menu; see
    :mod:`emtk.widgets.table_menu`;
``colour_source``
    a model attribute (or method) saying how numeric cells are shaded by
    value: ``None`` (not at all), ``"column"`` (each column over its own
    range) or ``"table"`` (one range for every column). A column that says
    ``"shade": false`` is never shaded (a row number, an identifier). The ramp is a hue sweep
    at fixed saturation, as the Qt table's, so the text stays legible;
``expand`` / ``stretch``
    the table takes the height left in its region less what is drawn after
    it -- measured, not declared: the rows under it (a button row, a status
    line) are measured at the end of the region and left room for from the
    next frame on (:class:`emtk.layout.Fill`). Stretching items in one region
    share the room by their ``stretch`` weight (``expand: true`` is weight 1);
    ``min_height`` (default 60) is the least any of them gets, and ``height``
    is the first frame's guess;
``min_column_width``
    columns never get narrower than this; when they do not fit, the table
    scrolls sideways (a bar under the rows, the horizontal wheel, or shift and
    the wheel);
``collapse_order`` on a column
    a table short of width **drops whole columns before it scrolls**, least
    useful first: every column declaring ``collapse_order`` 1 goes together,
    then those declaring 2, and so on, until the rest fit; a column without one
    (``0``) is never dropped. The decision is re-made from the measured width
    every frame, with a few pixels of slack before a tier goes and a wider margin
    before it comes back, so dragging a splitter never makes a column flicker. A
    dropped column stays reachable: the row's tooltip lists its cells;
dotted names
    every model name above (``source``, the ``*_call`` and ``*_attr``
    options, ``columns_source``) may be a dotted path into the model --
    ``"curve_table.rows"`` -- so one form can hold several tables, each an
    object of its own with the same method names;
``editable_call``
    ``editable_call(record, key) -> bool``: whether one cell of an editable
    column may be changed *now* -- a value borrowed from another row, or a
    bound that only counts while its switch is on, is shown but refused;
``muted_key``
    the record field that, when true, draws the row's text dimmed: a row that
    is there to be read, not acted on (a parameter the fit will not move);
``column_picker: true``
    a right click on the header opens a list of the columns, each ticked
    while shown; picking one hides or shows it. The hidden set survives a
    rebind, so a source that streams new columns does not undo the choice;
``fit_columns: true``
    size the columns to their header and contents whenever the rows change;
    spare room is shared out, and a table too wide for its box first narrows
    the columns wider than their header, then scrolls;
``status: true``
    a line under the rows: how many are shown (of how many, while a filter
    narrows them) and across how many columns;
``placeholder: "Load a file to begin."``
    what an empty table shows in place of its rows: why there are none, or what
    to do. A table whose rows a filter hides does not show it;
``selection: "single"``
    at most one row is selected: shift- and ctrl-clicks select the clicked
    row alone and Select All does nothing -- for a table whose selection
    *is* the one record a form shows (the file whose trace is drawn);
``tree_key`` (with ``row_key``)
    rows form a tree: a record's ``tree_key`` field names its parent's
    ``row_key`` (empty for a top-level row). A row with children draws a
    disclosure triangle in the first column; a click on it (a double click
    on the row, or Right/Left) expands or collapses it. Children stay under
    their parent whatever the sort, are indented a step per level, and are
    shown while a filter matches them or their parent;
``link_key``
    the record field naming the row's master (a parameter whose value is
    borrowed from another): the row's text is drawn in the *linked* ink
    (:data:`emtk.style.LINKED`, distinct from the dimmed ink of ``muted_key``)
    and its tooltip says "linked to <master>". Painters have no italic face,
    so the ink is what tells a follower from a fixed or computed row;
``highlight_attr``
    a model attribute holding the key (``row_key``) of the row to draw as a
    drop target -- filled and outlined in the accent colour -- while the model
    says so: a row dragged out of *another* table is about to land on it
    (``None``: no row);
``expanded_attr``
    a model attribute holding the ``set`` of expanded row keys. The table
    reads and writes that set, so the model can open a row itself and the
    choice survives a rebind; without one the table keeps its own.

A cell whose text is shortened to fit its column shows the whole text as its
tooltip.

:meth:`DataTable.fit_columns` sizes the columns to their contents on the next
draw, and :attr:`DataTable.column_filters` narrows the rows by the text of one
column each (``{key: text}``), on top of the filter box.

A ``True``/``False`` cell is drawn as a check box whether or not it is
editable. Colours are read from :mod:`emtk.style` as the table draws, so a
palette the application installs (:func:`emtk.style.use_palette`) applies.

Values are sorted as values, never as their text, and only the visible rows are
drawn, so a table of a hundred thousand rows costs what twenty cost.

A ``source`` may also return a :class:`TableModel`: the model half of a model and
view. The table asks it for the cells it draws and never copies its rows, so a model
can serve a million rows from arrays and format a row only when it is shown. The
filter box formats each row's cells once per change of the rows (or reads a model's
:meth:`TableModel.column_text`), joins them into one search text, and tests that on
each keystroke. A needle that contains the previous one only re-tests the rows that
matched it, so typing narrows quickly even over half a million rows.

:class:`TableBinding` owns the reading of a section against a model and the
refresh when the source grows; :class:`DataTable` is the retained control that
draws and takes input (``draw``/``press``/``drag``/``release``/``hover``/
``scroll``/``key``, the contract ``ControlHost`` drives); :func:`draw_table`
puts a binding into an immediate-mode window.
"""
from __future__ import annotations

import logging
import math
from dataclasses import dataclass
from typing import Any, Callable, Mapping, MutableMapping, Optional, Sequence

from .. import _spec
from .. import boxes
from .. import style as _style
from ..events import ALT_MODIFIER, CONTROL_MODIFIER, META_MODIFIER, SHIFT_MODIFIER
from ..keys import (
    KEY_BACKSPACE,
    KEY_DELETE,
    KEY_DOWN,
    KEY_END,
    KEY_ENTER,
    KEY_ESCAPE,
    KEY_F2,
    KEY_HOME,
    KEY_LEFT,
    KEY_PAGE_DOWN,
    KEY_PAGE_UP,
    KEY_RETURN,
    KEY_RIGHT,
    KEY_TAB,
    KEY_UP,
    letter_of,
    mac_behaviors,
)
from ..layout import Fill
from ..painter import ALIGN_CENTER, ALIGN_HCENTER, ALIGN_LEFT, ALIGN_RIGHT, ALIGN_VCENTER, Painter, bold_font, fill_convex, regular_font
from ..script_text import draw_script_text, script_width
from ..style import fit_text
from .basic import ScrollBar, TextInput
from .text_field import TextField, index_at
from .text_field import paint as paint_field


def _takes_keyword(fn: Callable, name: str) -> bool:
    """Whether *fn* accepts the keyword argument *name* (or any keyword)."""
    import inspect

    try:
        params = inspect.signature(fn).parameters.values()
    except (TypeError, ValueError):
        return False
    return any(p.name == name or p.kind is inspect.Parameter.VAR_KEYWORD for p in params)

__all__ = [
    "TableColumn",
    "TableModel",
    "DataTable",
    "TableBinding",
    "is_table_section",
    "draw_table",
    "parse_number",
]

_ENTER_KEYS = (KEY_RETURN, KEY_ENTER, 10, 13)
_TAB_KEYS = (KEY_TAB, 9)
_ESCAPE_KEYS = (KEY_ESCAPE, 27)


def _is_enter(key: int, text: str = "") -> bool:
    return key in _ENTER_KEYS or text in ("\r", "\n")


def _is_tab(key: int, text: str = "") -> bool:
    return key in _TAB_KEYS or text == "\t"


def _is_escape(key: int, text: str = "") -> bool:
    return key in _ESCAPE_KEYS or text == "\x1b"


#: Number format when a column names none; the Qt table's default.
DEFAULT_FORMAT = "%.6g"


def is_table_section(section: Mapping) -> bool:
    """Whether *section* declares a table this module renders."""
    kind = str(section.get("type", "")).strip().lower()
    if kind in ("table", "data_table"):
        return True
    return kind == "custom" and str(section.get("key", "")).strip().lower() == "data_table"


def _choices(raw: Any) -> tuple:
    """A spec's ``choices`` as ``((value, label), ...)``: plain values label themselves."""
    out = []
    for item in raw or ():
        if isinstance(item, Mapping):
            value = item.get("value", item.get("label", ""))
            out.append((value, str(item.get("label", value))))
        else:
            out.append((item, str(item)))
    return tuple(out)


@dataclass(frozen=True)
class TableColumn:
    """One column, as a spec declares it.

    Attributes
    ----------
    key : str
        Record field (or array name) the column shows.
    title : str
        Header text.
    width : float
        Preferred pixel width; ``0`` shares what the sized columns leave.
    min_width : float
        Never narrower than this when the table is short of room: the table scrolls sideways instead (a name
        squeezed to its first letters is no use). ``0``: the table's ``min_column_width``.
    fmt : str
        printf spec for numbers; empty uses :data:`DEFAULT_FORMAT`.
    display : str
        ``"text"``, ``"bar"``, ``"link"``, ``"button"`` (see :attr:`call`), or ``"script"``: text whose ``_{…}`` /
        ``^{…}`` runs are drawn as sub- and superscripts (:mod:`emtk.script_text`),
        for labels such as ``w_{z} [nm]``.
    range : tuple or None
        ``(lo, hi)`` for a bar.
    tooltip : str
        What the column means.
    visible : bool
        Hidden columns are neither drawn nor filtered on.
    align_right : bool
        Numbers read best right-aligned; set from the first value if not given.
    editable : bool
        Whether the user may change the column's cells.
    """

    key: str
    title: str = ""
    width: float = 0.0
    min_width: float = 0.0
    fmt: str = ""
    display: str = "text"
    range: Optional[tuple] = None
    tooltip: str = ""
    visible: bool = True
    align_right: Optional[bool] = None
    editable: bool = False
    #: Whether value shading applies to this column; a row number or an
    #: identifier is a number that has no magnitude worth a colour.
    shade: bool = True
    #: ``{cell text: (r, g, b[, a])}``: a fixed fill per value (a status column).
    background: Optional[dict] = None
    #: The unit a spec appended to :attr:`title` as ``" (units)"``.
    units: str = ""
    #: When the table is short of width, columns with ``collapse_order`` 1 are
    #: dropped first, then 2, ...; ``0`` is never dropped (see the module notes).
    collapse_order: int = 0
    #: For ``display: "button"``: the model method a click on the cell calls with the record.
    call: str = ""
    #: ``((value, label), ...)``: an editable cell is a selector of these (see the module notes).
    choices: tuple = ()
    #: Force a filter field in this column's selector, even for short lists.
    filter_choices: bool = False
    #: The record field holding a pictogram drawn before the text; empty for none.
    icon_key: str = ""

    def shown_title(self) -> str:
        """The title in the active language: measured and drawn, never :attr:`title`.

        The source title stays the identity a test or a spec refers to; the
        translation is taken where the header is laid out, so a language
        switch re-lays the header on the next frame.
        """
        from ..i18n import tr

        base, suffix = self.title, ""
        if self.units and base.endswith(f" ({self.units})"):
            base, suffix = base[:-len(self.units) - 3], f" ({tr(self.units)})"
        return tr(base) + suffix

    @classmethod
    def from_spec(cls, spec: Mapping, editable: bool = False) -> TableColumn:
        """Read either dialect's column mapping."""
        key = str(spec.get("key", ""))
        title = spec.get("title", spec.get("label", "")) or key
        units = spec.get("units")
        if units:
            title = f"{title} ({units})"
        span = spec.get("range")
        align = spec.get("align")
        return cls(
            key=key,
            title=str(title),
            units=str(units or ""),
            width=_spec.number(spec, "width"),
            min_width=_spec.number(spec, "min_width"),
            fmt=str(spec.get("format", spec.get("fmt", "")) or ""),
            display=str(spec.get("display", "text") or "text").lower(),
            range=(float(span[0]), float(span[1])) if span and len(span) == 2 else None,
            tooltip=str(spec.get("tooltip", spec.get("description", "")) or ""),
            visible=bool(spec.get("visible", True)),
            align_right=None if align is None else str(align).lower() == "right",
            editable=bool(spec.get("editable", editable)),
            shade=bool(spec.get("shade", True)),
            background=_backgrounds(spec.get("background")),
            collapse_order=max(int(_spec.number(spec, "collapse_order")), 0),
            call=str(spec.get("call", "") or ""),
            choices=_choices(spec.get("choices")),
            filter_choices=bool(spec.get("filter_choices", False)),
            icon_key=str(spec.get("icon_key", "") or ""),
        )

    def choice_label(self, value: Any) -> Optional[str]:
        """The label of *value* among :attr:`choices` (``None``: not one of them)."""
        for choice, label in self.choices:
            if choice == value:
                return label
        return None

    def text(self, value: Any) -> str:
        """The cell text for *value*."""
        if value is None:
            return ""
        if self.choices:
            label = self.choice_label(value)
            if label is not None:
                from ..i18n import tr

                return tr(label)
        if isinstance(value, bool):
            return str(value)
        if isinstance(value, (int, float)) or hasattr(value, "__float__") and not isinstance(value, str):
            try:
                number = float(value)
            except (TypeError, ValueError, OverflowError):
                return _plain_text(value)
            if number != number:  # NaN
                return "N/A"
            if isinstance(value, int) and not self.fmt:
                return str(value)
            try:
                return (self.fmt or DEFAULT_FORMAT) % number
            except (TypeError, ValueError, OverflowError):      # "%d" has no text for infinity
                return _plain_text(value)
        return _plain_text(value)

    def bar(self, value: Any) -> Optional[tuple]:
        """``(start, end, colour)`` as fractions of the cell width, or ``None``."""
        if self.display != "bar" or self.range is None:
            return None
        try:
            number = float(value)
        except (TypeError, ValueError):
            return None
        if number != number:
            return None
        lo, hi = self.range
        if not hi > lo:
            return None

        def at(v: float) -> float:
            return min(max((v - lo) / (hi - lo), 0.0), 1.0)

        if lo < 0.0 < hi:
            zero, point = at(0.0), at(number)
            colour = _style.TABLE_BAR_POSITIVE if number >= 0 else _style.TABLE_BAR_NEGATIVE
            return (min(zero, point), max(zero, point), colour)
        return (0.0, at(number), _style.TABLE_BAR)


def _contrasting_ink(fill: Sequence[int]) -> tuple:
    """Text colour for a cell filled with *fill*: near black on a pale fill, near white on a
    dark one -- a status fill chosen for one theme stays readable under the other."""
    r, g, b = (float(c) / 255.0 for c in tuple(fill)[:3])
    luminance = 0.2126 * r + 0.7152 * g + 0.0722 * b
    return (20, 20, 20, 255) if luminance > 0.55 else (245, 245, 245, 255)


def _backgrounds(spec: Any) -> Optional[dict]:
    """A column's ``background`` map with its colours read: ``"#rrggbb"`` or a tuple."""
    if not isinstance(spec, Mapping) or not spec:
        return None
    out = {}
    for value, colour in spec.items():
        if isinstance(colour, str):
            text = colour.strip().lstrip("#")
            if len(text) not in (6, 8):
                continue
            try:
                parts = [int(text[i:i + 2], 16) for i in range(0, len(text), 2)]
            except ValueError:
                continue
            out[str(value).lower()] = tuple(parts)
        elif isinstance(colour, (list, tuple)) and len(colour) in (3, 4):
            out[str(value).lower()] = tuple(int(c) for c in colour)
    return out or None


def _ramp(fraction: float) -> tuple:
    """The value shade: blue at a range's top to green at its bottom, half opaque.

    Hue sweeps 0.66 -> 0.99 at saturation 0.7 and value 1.0 (the Qt table's
    ramp), so the cell text stays readable on every shade.
    """
    import colorsys

    fraction = min(max(float(fraction), 0.0), 1.0)
    hue = (0.66 + 0.33 * fraction) % 1.0
    r, g, b = colorsys.hsv_to_rgb(hue, 0.7, 1.0)
    return (int(r * 255 + 0.5), int(g * 255 + 0.5), int(b * 255 + 0.5), 110)


def _np_bool():
    """numpy's bool type when numpy is loaded, for ``isinstance`` checks."""
    import sys

    numpy = sys.modules.get("numpy")
    return numpy.bool_ if numpy is not None else bool


def _plain_text(value: Any) -> str:
    """``str(value)``, or the name of its type for an object whose own text raises: one bad cell is one bad cell."""
    try:
        return str(value)
    except Exception:  # noqa: BLE001 - whatever the object's __str__ does
        return f"<{type(value).__name__}>"


def _is_number(value: Any) -> bool:
    if value is None or isinstance(value, (str, bool)):
        return False
    try:
        float(value)
    except (TypeError, ValueError, OverflowError):
        return False
    return True


def parse_number(text: str) -> float:
    """A number as typed or as a table shows it.

    Accepts the typographic minus (U+2212) a formatted cell or a pasted
    value carries, and ``∞``/``−∞`` for an open bound, besides what
    :func:`float` reads. Raises :class:`ValueError` for anything else.
    """
    cleaned = str(text).strip().replace("\u2212", "-").replace("\u221e", "inf")
    if cleaned.count(",") == 1 and "." not in cleaned:
        cleaned = cleaned.replace(",", ".")
    cleaned = "".join(cleaned.split())  # a thin space between digit groups
    return float(cleaned)


def _sort_key(value: Any) -> tuple:
    """Numbers before text; NaN and missing last."""
    if value is None:
        return (2, 0.0, "")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        try:
            number = float(value)
        except OverflowError:               # an integer beyond a float sorts beyond every float
            number = math.inf if value > 0 else -math.inf
        return (2, 0.0, "") if number != number else (0, number, "")
    try:
        number = float(value)  # numpy scalars
        if not isinstance(value, str):
            return (2, 0.0, "") if number != number else (0, number, "")
    except (TypeError, ValueError, OverflowError):
        pass
    return (1, 0.0, _plain_text(value).lower())


class TableModel:
    """Rows served on demand: the model half of a table's model and view.

    A table over a model asks it for the cells it draws and never copies the rows, so a model
    can serve a million rows from arrays, a file or a computation and format a cell only when it
    is shown. A ``source`` that returns a :class:`TableModel` is shown through it
    (:meth:`DataTable.set_model`).

    Subclasses implement :meth:`keys`, :meth:`row_count` and :meth:`value`. They may also
    implement :meth:`column_text` to give a whole column's text at once (a vectorised format),
    which the filter box then reads instead of formatting every cell. A model whose rows change
    raises :attr:`revision`.
    """

    #: Raised by the model when its rows change; the table re-reads, re-filters and re-sorts.
    revision: int = 0

    def keys(self) -> Sequence[str]:
        """The column keys, left to right (the columns shown unless the spec lists its own)."""
        raise NotImplementedError

    def row_count(self) -> int:
        """How many rows the model has."""
        raise NotImplementedError

    def value(self, index: int, key: str) -> Any:
        """The value of one cell (the table formats it with the column's ``format``)."""
        raise NotImplementedError

    def column_text(self, key: str) -> Optional[Sequence[str]]:
        """Every row's text in column *key* as the filter box matches it, or ``None``.

        ``None`` (the default) lets the table format the cells itself, once per change of the
        model; a model that can produce the column's text faster (one vectorised call) returns
        it here.
        """
        return None

    def sorted_rows(self, indices: Sequence[int], key: str, descending: bool) -> Optional[Sequence[int]]:
        """The row *indices* ordered by column *key*, or ``None`` for the table's own order.

        For a model whose order is not that of the shown values: folders before files, ``run2``
        before ``run10``, a size shown as text.
        """
        return None

    def __len__(self) -> int:
        return self.row_count()


#: Joins a row's cells in the filter's search text; no needle typed into the box contains it,
#: so a match never spans two cells.
_CELL_SEPARATOR = "\x00"


class DataTable:
    """A sortable, filterable, virtualised table over records.

    Parameters
    ----------
    columns : sequence of TableColumn
        Left to right.
    on_select : callable, optional
        ``on_select(index)`` with the **source index** of the row the user
        selected (by click or arrow key), ``None`` when the selection is
        cleared. Not called by :meth:`select_key`.
    on_activate : callable, optional
        ``on_activate(index)`` on a double click that does not open a cell.
    on_edit : callable, optional
        ``on_edit(index, key, value)`` when the user changed a cell.
    on_delete : callable, optional
        ``on_delete(index)`` when Delete is pressed on the selected row.
    filter_box : bool
        Draw a filter box above the rows.
    tooltip_key : str
        Record field shown under the rows for the selected row.
    row_key : str
        Record field that identifies a row; the source index otherwise.
    row_scale : float
        Row height as a multiple of the line height.
    """

    WHEEL_ROWS = 3
    #: Horizontal padding inside each cell.
    CELL_PAD_X = 3.0
    #: The height of the filter box in line heights, and the room below it.
    FILTER_SCALE = 1.4
    FILTER_GAP = 1.0
    #: Indent per tree level, and the room of the disclosure triangle.
    TREE_INDENT = 12.0
    #: Room for a column's ``icon_key`` pictogram and its gap, in line heights.
    ICON_SLOT = 1.3

    def __init__(
        self,
        columns: Sequence[TableColumn] = (),
        *,
        on_select: Optional[Callable[[Optional[int]], None]] = None,
        on_activate: Optional[Callable[[int], None]] = None,
        filter_box: bool = False,
        tooltip_key: str = "",
        row_key: str = "",
        row_scale: float = 1.25,
        on_edit: Optional[Callable[[int, str, Any], None]] = None,
        on_delete: Optional[Callable[[int], None]] = None,
        on_context: Optional[Callable[[Optional[int], Optional[str], float, float], None]] = None,
        min_column_width: float = 0.0,
        cell_editable: Optional[Callable[[int, str], bool]] = None,
        muted: Optional[Callable[[int], bool]] = None,
        status: bool = False,
        column_picker: bool = False,
        tree_key: str = "",
        linked: Optional[Callable[[int], str]] = None,
        on_button: Optional[Callable[[int, str], None]] = None,
    ) -> None:
        self.columns: list[TableColumn] = list(columns)
        #: ``on_button(index, key)``: a ``display: "button"`` cell was clicked.
        self.on_button = on_button
        #: ``linked(index)``: the master a row borrows its value from (``""``: none); the row is
        #: drawn in the linked ink and its tooltip names the master.
        self.linked = linked
        #: Record field naming a row's parent (its ``row_key``); ``""``: a flat table.
        self.tree_key = str(tree_key or "")
        #: Keys of the expanded rows of a tree.
        self.expanded: set = set()
        self._depth: dict = {}
        self._has_children: set = set()
        #: ``(source index, column key) -> full text`` of the cells drawn shortened.
        self._elided: dict = {}
        #: ``cell_editable(index, key)``: whether an editable column's cell at
        #: source *index* may be changed now. ``None`` allows every one.
        self.cell_editable = cell_editable
        #: ``muted(index)``: whether the row's text is drawn dimmed.
        self.muted = muted
        #: Show the selected row's ``tooltip_key`` text under the rows.
        self.selection_note = True
        #: Whether the table is given its :meth:`natural_height` (``fit_rows``).
        self._fits_rows = False
        #: What the table says while it has no rows, in its middle.
        self.placeholder = ""
        #: Draw the row/column count under the rows.
        self.show_status = bool(status)
        #: A right click on the header asks for the column list.
        self.column_picker = bool(column_picker)
        #: Keys of the columns the user hid through the picker.
        self.hidden: set = set()
        #: Keys of the columns dropped because the table is short of width
        #: (``collapse_order``), decided by every draw; never the user's choice.
        self.collapsed: set = set()
        #: How many collapse tiers the last draw dropped.
        self._collapse_tiers = 0
        #: Where the header was right-clicked, while the column list is due.
        self.picker_at: Optional[tuple] = None
        #: The column list while it is open (a :class:`~.menus.Popup`).
        self.picker_panel: Any = None
        #: ``(source index, column key, (x, y))`` of a selector cell whose choices are due.
        self.choice_at: Optional[tuple] = None
        #: Key of the row drawn as a drop target (``None``: none).
        self.highlight_key: Any = None
        #: The choices while they are open (a :class:`~.menus.Popup`), and the cell they are for.
        self.choice_panel: Any = None
        self._choice_cell: Optional[tuple] = None
        self._picker_keys: list = []
        self.on_select = on_select
        #: ``on_selection_change(indices)`` after the set of selected rows changed
        #: (a click, ctrl/shift-click, Select All, a delete); *indices* are source indices.
        self.on_selection_change: Optional[Callable[[list], None]] = None
        self.on_activate = on_activate
        self.activated_key: Optional[str] = None
        self.on_edit = on_edit
        self.on_delete = on_delete
        self.on_context = on_context
        #: ``None``, ``"column"`` or ``"table"``: how numeric cells are shaded.
        self.colour_values: Optional[str] = None
        self._colour_ranges: dict = {}
        self._colour_for: tuple = ()
        #: ``{column key: text}``: rows whose cell in that column contains it.
        self.column_filters: dict[str, str] = {}
        #: Narrowest a column is drawn; wider tables scroll sideways.
        self.min_column_width = float(min_column_width)
        #: Index (among the visible columns) of the leftmost column drawn.
        self.first_column = 0
        self._fit_pending = False
        self._fitted: dict[str, float] = {}
        #: Header widths, from the last measure: a column is not squeezed below it.
        self._title_w: dict[str, float] = {}
        #: Size the columns to their contents whenever the rows change.
        self.auto_fit = False
        self._fitted_for: tuple = ()
        self._shown: list[TableColumn] = []
        self._hbar_box: Optional[tuple] = None
        self._hbar_held = False
        #: ``(source index, column key)`` of the cell being typed into.
        self.editing: Optional[tuple] = None
        self.editor = TextInput("", "")
        self._editor_box: Optional[tuple] = None
        #: Caret x positions of the cell editor and the filter, from the last
        #: draw: a click there places the caret, a drag selects.
        self._editor_xs: list = []
        self._filter_xs: list = []
        self._field_drag: Optional[tuple[TextField, list[float]]] = None
        #: ``on_row_drag(index, x, y, dropped)``: a row pulled out of the table
        #: (a dataset dragged onto a fit). Called while it moves, and once more
        #: with ``dropped=True`` where the button came up. ``None``: rows do not drag.
        self.on_row_drag: Optional[Callable[[int, float, float, bool], None]] = None
        #: The row pressed and where (``(index, x, y)``), until the button comes up.
        self._row_press: Optional[tuple[int, float, float]] = None
        #: Whether that press has become a drag (moved past :attr:`DRAG_THRESHOLD`).
        self.row_dragging = False
        self._row_at: tuple[float, float] = (0.0, 0.0)
        self.show_filter = bool(filter_box)
        self.tooltip_key = str(tooltip_key or "")
        self.row_key = str(row_key or "")
        self.row_scale = float(row_scale)
        self.records: Sequence[Any] = ()
        self.arrays: Optional[Mapping[str, Sequence]] = None
        #: The model the rows are served from (:meth:`set_model`), or ``None``.
        self.model: Optional[TableModel] = None
        #: The lower-cased search text of every row (its cells joined), built once per change
        #: of the rows or columns: a keystroke in the filter box is then one substring test
        #: per row, not a format of every cell.
        self._search_rows: list = []
        self._search_for: tuple = ()
        #: ``{column key: lower-cased texts}`` for the per-column filters, same lifetime.
        self._column_texts: dict = {}
        #: ``(search token, needle, matching source indices)`` of the last filter: a needle
        #: that contains it only re-tests those rows (typing narrows).
        self._last_match: tuple = ((), "", [])
        self.sort_key_name: Optional[str] = None
        self.descending = False
        self.filter = TextInput("", "", placeholder="filter")
        self.filter_focused = False
        self.focused = False
        self.selected_key: Any = None
        self.selected_column: Optional[str] = None
        #: Keys of rows selected *besides* :attr:`selected_key` (Select All);
        #: a click on a row or a move of the selection clears them.
        self.also_selected: set = set()
        #: At most one selected row (``selection: "single"``): no shift/ctrl extension, no Select All.
        self.single_select = False
        #: The row a shift-click extends from (the last row clicked without shift).
        self.anchor_key: Any = None
        self.hovered: Optional[int] = None
        self.bar = ScrollBar()
        self.revision = 0
        self._order: list[int] = []
        self._order_for: tuple = ()
        self._filter_box: Optional[tuple] = None
        self._header_box: Optional[tuple] = None
        self._body_box: Optional[tuple] = None
        #: Where row 0 of the window sits: the top of the body as laid out, which is below
        #: :attr:`_body_box` while the filter and header are pinned over the first rows.
        self._rows_top: Optional[float] = None
        #: The top of what can be seen of the table (the clip of a scrolled parent), set by
        #: whoever draws it; ``None`` is "all of it". See :meth:`draw`.
        self.visible_top: Optional[float] = None
        self._widths: list[float] = []
        self._row_h = 20.0
        self._visible = 1

    # -- contents ---------------------------------------------------------------- #

    def set_records(self, records: Sequence[Any]) -> None:
        """Show *records*: mappings or objects, one per row."""
        self.records = records
        self.arrays = None
        self.model = None
        self.revision += 1

    def set_arrays(self, arrays: Mapping[str, Sequence]) -> None:
        """Show a mapping of equal-length columns."""
        self.arrays = arrays
        self.records = ()
        self.model = None
        self.revision += 1

    def set_model(self, model: TableModel) -> None:
        """Show the rows *model* serves: cells are asked for as they are drawn, never copied."""
        self.model = model
        self.records = ()
        self.arrays = None
        self.revision += 1

    def changed(self) -> None:
        """The source changed in place (rows appended): recompute order and rows."""
        self.revision += 1

    def row_count(self) -> int:
        """Rows in the source."""
        if self.model is not None:
            return int(self.model.row_count())
        if self.arrays is not None:
            return min((len(v) for v in self.arrays.values()), default=0)
        return len(self.records)

    def value(self, index: int, key: str) -> Any:
        """One cell's value."""
        if self.model is not None:
            return self.model.value(index, key)
        if self.arrays is not None:
            column = self.arrays.get(key)
            return column[index] if column is not None else None
        record = self.records[index]
        if isinstance(record, Mapping):
            return record.get(key)
        return getattr(record, key, None)

    def key_of(self, index: int) -> Any:
        """The identity of the row at source *index*."""
        return self.value(index, self.row_key) if self.row_key else index

    def wanted_columns(self) -> list[TableColumn]:
        """The columns the spec and the user want: declared visible, not hidden by the picker.

        What is drawn is these less the ones dropped for width (:attr:`collapsed`).
        """
        return [c for c in self.columns if c.visible and c.key not in self.hidden]

    def visible_columns(self) -> list[TableColumn]:
        """The columns drawn: wanted, and not dropped because the table is short of width."""
        return [c for c in self.wanted_columns() if c.key not in self.collapsed]

    def set_column_hidden(self, key: str, hidden: bool) -> None:
        """Hide or show one column, as the picker does. The last one stays."""
        if hidden and len([c for c in self.wanted_columns() if c.key != key]) == 0:
            return
        if (key in self.hidden) == bool(hidden):
            return
        (self.hidden.add if hidden else self.hidden.discard)(key)
        self.first_column = 0
        self.changed()

    def status_text(self) -> str:
        """``"6 rows × 11 columns"``, or ``"2 of 6 rows × ..."`` while filtered."""
        shown, total = len(self.order()), self.row_count()
        rows = f"{shown} of {total} rows" if shown != total else \
            f"{total} row{'' if total == 1 else 's'}"
        count = len(self.visible_columns())
        return f"{rows} × {count} column{'' if count == 1 else 's'}"

    def order(self) -> list[int]:
        """Source indices, filtered and sorted as displayed (cached per change)."""
        wanted = (self.revision, self.row_count(), self.filter.text, self.sort_key_name,
                  self.descending, tuple(c.key for c in self.columns),
                  tuple(sorted(self.column_filters.items())),
                  frozenset(self.expanded) if self.tree_key else None)
        if wanted == self._order_for:
            return self._order
        count = self.row_count()
        # Filter on what the user wants shown, not on what fits: a narrower
        # window must not change which rows a filter keeps.
        columns = self.wanted_columns()
        needle = self.filter.text.strip().lower()
        indices = list(range(count))
        if needle:
            indices = self._matching(needle, columns, count)
        by_key = {c.key: c for c in self.columns}
        for key, text in self.column_filters.items():
            needle_c = str(text).strip().lower()
            column = by_key.get(key)
            if not needle_c or column is None:
                continue
            texts = self._column_text(column, count)
            indices = [i for i in indices if needle_c in texts[i]]
        own = None
        if self.sort_key_name is not None and self.model is not None:
            own = self.model.sorted_rows(indices, self.sort_key_name, self.descending)
        if own is not None:
            indices = list(own)
        elif self.sort_key_name is not None:
            name = self.sort_key_name
            keyed = [(_sort_key(self.value(i, name)), i) for i in indices]
            present = [item for item in keyed if item[0][0] != 2]
            missing = [item for item in keyed if item[0][0] == 2]
            # `sort(reverse=True)` is stable too: equal values keep the
            # producer's order in both directions, and missing values stay
            # last either way.
            present.sort(key=lambda item: item[0], reverse=self.descending)
            keyed = present + missing
            indices = [i for _, i in keyed]
        if self.tree_key:
            filtering = bool(needle) or any(str(t).strip() for t in self.column_filters.values())
            indices = self._tree_order(indices, filtering)
        self._order = indices
        self._order_for = wanted
        return indices

    def _search_token(self, columns: Sequence[TableColumn], count: int) -> tuple:
        model_revision = getattr(self.model, "revision", None) if self.model is not None else None
        return (self.revision, model_revision, count,
                tuple((c.key, c.fmt, c.choices) for c in columns))

    def _column_text(self, column: TableColumn, count: int) -> Sequence[str]:
        """Every row's lower-cased text in *column*, cached until the rows or columns change."""
        token = self._search_token(self.columns, count)
        if self._search_for[:1] != (token,):
            self._search_for = (token,)
            self._search_rows = []
            self._column_texts = {}
        texts = self._column_texts.get(column.key)
        if texts is None:
            given = self.model.column_text(column.key) if self.model is not None else None
            if given is not None and not column.fmt and not column.choices:
                texts = [str(t).lower() for t in given]
            else:
                texts = [column.text(self.value(i, column.key)).lower() for i in range(count)]
            self._column_texts[column.key] = texts
        return texts

    def _matching(self, needle: str, columns: Sequence[TableColumn], count: int) -> list[int]:
        """Source indices of the rows whose cells (in *columns*) contain *needle*, in order.

        A row's cells are formatted once per change of the rows and joined into one search
        text, so a keystroke costs a substring test per row; a needle containing the last one
        only re-tests the rows that matched it.
        """
        token = self._search_token(columns, count)
        if self._search_for != (self._search_token(self.columns, count), token) \
                or len(self._search_rows) != count:
            per_column = [self._column_text(c, count) for c in columns]
            self._search_rows = [_CELL_SEPARATOR.join(cells) for cells in zip(*per_column)] \
                if per_column else [""] * count
            self._search_for = (self._search_token(self.columns, count), token)
        rows = self._search_rows
        last_token, last_needle, last_hits = self._last_match
        if last_token == token and last_needle and last_needle in needle:
            hits = [i for i in last_hits if needle in rows[i]]
        else:
            hits = [i for i, text in enumerate(rows) if needle in text]
        self._last_match = (token, needle, hits)
        return hits

    def _tree_order(self, kept: Sequence[int], filtering: bool) -> list[int]:
        """*kept* (filtered, sorted) as a tree: children under their parent.

        Siblings keep the sorted order; a row is shown while its parent is
        expanded, or, while a filter is on, when it or a descendant matches.
        """
        count = self.row_count()
        by_key = {self.key_of(i): i for i in range(count)}
        parent_of: dict = {}
        for i in range(count):
            pk = self.value(i, self.tree_key)
            if pk not in (None, "") and pk in by_key and by_key[pk] != i:
                parent_of[i] = by_key[pk]
        self._has_children = {self.key_of(i) for i in parent_of.values()}
        keep = set(kept)
        if filtering:
            for i in list(keep):
                seen = set()
                while i in parent_of and i not in seen:
                    seen.add(i)
                    i = parent_of[i]
                    keep.add(i)
        rank = {i: n for n, i in enumerate(kept)}
        children: dict = {}
        roots: list[int] = []
        for i in sorted(keep, key=lambda i: (rank.get(i, len(rank)), i)):
            (children.setdefault(parent_of[i], []) if i in parent_of else roots).append(i)
        out: list[int] = []
        depth: dict = {}
        stack = [(i, 0) for i in reversed(roots)]
        while stack:
            i, level = stack.pop()
            if i in depth:
                continue
            out.append(i)
            depth[i] = level
            if filtering or self.key_of(i) in self.expanded:
                stack.extend((c, level + 1) for c in reversed(children.get(i, ())))
        self._depth = depth
        return out

    def is_parent(self, index: int) -> bool:
        """Whether the row at source *index* has children (a tree only)."""
        return bool(self.tree_key) and self.key_of(index) in self._has_children

    def depth_of(self, index: int) -> int:
        """Tree level of the row at source *index* (0 at the top)."""
        return int(self._depth.get(index, 0)) if self.tree_key else 0

    def set_expanded(self, key: Any, expanded: bool) -> None:
        """Open or close the row identified by *key*."""
        (self.expanded.add if expanded else self.expanded.discard)(key)

    def toggle(self, index: int) -> bool:
        """Flip a parent row open or closed; ``False`` for a row without children."""
        if not self.is_parent(index):
            return False
        key = self.key_of(index)
        self.set_expanded(key, key not in self.expanded)
        return True

    def _indent(self, index: int) -> float:
        """Room before the first column's text: the level, and the triangle."""
        if not self.tree_key:
            return 0.0
        # The triangle's room only while some row has one: a tree of leaves
        # (no vector yet) reads as a flat table.
        return (self.depth_of(index) + (1 if self._has_children else 0)) * self.TREE_INDENT

    def selected_index(self) -> Optional[int]:
        """Source index of the selected row, or ``None``."""
        if self.selected_key is None:
            return None
        for index in range(self.row_count()):
            if self.key_of(index) == self.selected_key:
                return index
        return None

    def select_key(self, key: Any) -> bool:
        """Select the row identified by *key* without notifying; scroll to it."""
        for position, index in enumerate(self.order()):
            if self.key_of(index) == key:
                self.selected_key = key
                self._scroll_to(position)
                return True
        self.selected_key = None
        return False

    def select_all(self) -> None:
        """Select every row (the rows the filter shows), without notifying; nothing with ``single_select``."""
        if self.single_select:
            return
        order = self.order()
        self.also_selected = {self.key_of(i) for i in order}
        if order and self.selected_key not in self.also_selected:
            self.selected_key = self.key_of(order[0])
        self._selection_changed()

    def _selection_changed(self) -> None:
        if self.on_selection_change is not None:
            self.on_selection_change(self.selected_indices())

    def clear_selection(self) -> None:
        """Select nothing (no ``on_select`` call; ``on_selection_change`` is told)."""
        self.selected_key = None
        self.also_selected = set()
        self.anchor_key = None
        self._selection_changed()

    def selected_indices(self) -> list[int]:
        """Source indices of every selected row, in source order."""
        keys = set(self.also_selected)
        if self.selected_key is not None:
            keys.add(self.selected_key)
        return [i for i in range(self.row_count()) if self.key_of(i) in keys]

    def sort_by(self, key: str, descending: Optional[bool] = None) -> None:
        """Sort by column *key*; without *descending*, the same key flips."""
        if descending is None:
            descending = (not self.descending) if self.sort_key_name == key else False
            column = next((c for c in self.columns if c.key == key), None)
            if self.sort_key_name != key and column is not None and column.display == "bar":
                descending = True  # a score opens best-first
        self.sort_key_name = key
        self.descending = bool(descending)

    # -- geometry ---------------------------------------------------------------- #

    def _scroll_to(self, position: int) -> None:
        top = self.bar.top
        if position < top:
            self.bar.top = max(position, 0)
        elif position >= top + self._visible:
            self.bar.top = max(position - self._visible + 1, 0)
        self.bar.clamp(len(self.order()), self._visible)

    def row_at(self, x: float, y: float) -> Optional[int]:
        """Display position of the row under a point."""
        if self._body_box is None:
            return None
        bx, by, bw, bh = self._body_box
        if not (bx <= x <= bx + bw and by <= y <= by + bh):
            return None
        top = by if self._rows_top is None else self._rows_top
        position = self.bar.top + int((y - top) // max(self._row_h, 1e-6))
        return position if 0 <= position < len(self.order()) else None

    def tooltip_at(self, x: float, y: float) -> tuple[str, Any]:
        """``(text, part)`` of the tooltip under a point of the last draw.

        A header shows its column's ``tooltip`` (or ``description``); a row
        shows its ``tooltip_key`` field. ``part`` tells one header or row from
        the next, so moving between them is moving between items. ``("",
        None)`` where there is none.
        """
        if self._inside(self._header_box, x, y):
            column = self.column_at(x)
            if column is not None and column.tooltip:
                from ..i18n import tr

                return (tr(column.tooltip), ("header", column.key))
            return ("", None)
        position = self.row_at(x, y)
        if position is not None:
            index = self.order()[position]
            column = self.column_at(x)
            full = self._elided.get((index, column.key)) if column is not None else None
            hidden = self.collapsed_text(index) if self.collapsed else ""
            note = str(self.value(index, self.tooltip_key) or "") if self.tooltip_key else ""
            if full:
                assert column is not None
                details = (full, note if note != full else "", hidden)
                return ("\n".join(t for t in details if t), ("cell", index, column.key))
            master = self.linked(index) if self.linked is not None else ""
            if master:
                from ..i18n import tr

                text = tr("linked to {name}", domain="emtk").format(name=master)
                return ("\n".join(t for t in (text, hidden) if t), ("link", index))
            if note or hidden:
                return ("\n".join(t for t in (note, hidden) if t), ("row", index))
        return ("", None)

    def column_at(self, x: float) -> Optional[TableColumn]:
        """The column under an x position of the last draw."""
        if self._header_box is None:
            return None
        edge = self._header_box[0]
        for column, width in zip(self._shown, self._widths):
            if edge <= x < edge + width:
                return column
            edge += width
        return None

    #: The least a column without a declared width is given, before any shrinking to fit.
    FLEX_MIN = 40.0

    def _column_widths(self, total: float) -> list[float]:
        """Widths of every visible column, filling *total*.

        A column's natural width is its fitted (measured) width, else its
        declared ``width``; the rest share what is left, never below
        :attr:`min_column_width`. Room to spare is handed back to the columns
        in proportion to their width, so a table never leaves the right half of
        its box empty; a shortfall is taken first from the columns wider than
        their header, and only what cannot be taken makes the table scroll.
        """
        columns = self.visible_columns()
        if not columns:
            return []
        floor = self.min_column_width
        natural = []
        for column in columns:
            width = self._fitted.get(column.key) or column.width
            natural.append(max(width, floor, column.min_width) if width else None)
        known = sum(w for w in natural if w)
        flexible = sum(1 for w in natural if w is None)
        # A column without a width is never squeezed below a few characters by the declared ones: it competes
        # with them for the room (and the table scrolls sideways) instead of collapsing to a pixel.
        share = max((total - known) / flexible, floor, self.FLEX_MIN) if flexible else 0.0
        widths = [w if w else max(share, c.min_width) for w, c in zip(natural, columns)]
        size = sum(widths)
        if size < total and size > 0.0:
            return [w * total / size for w in widths]
        if size <= total:
            return widths
        if not (floor > 0.0 or self._fitted or any(c.min_width for c in columns)):
            return [w * total / size for w in widths]
        # Down to the header (to the contents, for a column of numbers), never below a column's own minimum.
        least = [max(floor, self._title_w.get(c.key, 0.0), c.min_width) for c in columns]
        slack = sum(max(w - m, 0.0) for w, m in zip(widths, least))
        deficit = size - total
        if slack <= 0.0:
            return widths
        take = min(deficit / slack, 1.0)
        return [w - take * max(w - m, 0.0) for w, m in zip(widths, least)]

    #: Pixels a table may overrun its box before a collapse tier is dropped: a
    #: measured width is a few pixels optimistic, and a whole tier over one
    #: pixel reads as flicker while a splitter is dragged (the Qt table's 8).
    COLLAPSE_SLACK = 8.0
    #: Room to spare a dropped tier needs before it comes back. Wider than a
    #: scroll bar, so a vertical bar that appears because a horizontal one went
    #: away cannot toggle a tier between frames.
    COLLAPSE_HYSTERESIS = 16.0

    def collapse_tiers(self) -> list[list[TableColumn]]:
        """The wanted columns that may be dropped for width, grouped, first to go first."""
        orders = sorted({c.collapse_order for c in self.wanted_columns() if c.collapse_order > 0})
        return [[c for c in self.wanted_columns() if c.collapse_order == o] for o in orders]

    def _decide_collapse(self, total: float) -> None:
        """Drop the fewest collapse tiers that let the wanted columns fit *total* at their natural widths.

        Only once nothing droppable is left does the table squeeze text columns
        and then scroll (:meth:`_column_widths`).

        A pure function of the measured widths and *total*, except for the
        hysteresis: a tier dropped last frame comes back only with
        :attr:`COLLAPSE_HYSTERESIS` to spare, so no width toggles a column.
        """
        tiers = self.collapse_tiers()
        wanted = self.wanted_columns()
        if not tiers:
            self.collapsed, self._collapse_tiers = set(), 0
            return

        floor = self.min_column_width
        natural = {}
        for column in wanted:
            width = self._fitted.get(column.key) or column.width
            natural[column.key] = max(width or max(floor, self.FLEX_MIN), floor, column.min_width)

        def need(dropped: int) -> float:
            # Natural widths, not squeezed ones: an optional column goes before a
            # name is shortened to make room for it.
            gone = {c.key for tier in tiers[:dropped] for c in tier}
            return sum(natural[c.key] for c in wanted if c.key not in gone)

        current = min(self._collapse_tiers, len(tiers))
        chosen = len(tiers)
        for dropped in range(len(tiers) + 1):
            if need(dropped) <= total + self.COLLAPSE_SLACK:
                chosen = dropped
                break
        if chosen < current:
            # Bring a tier back only with room to spare; otherwise keep what is dropped.
            for dropped in range(chosen, current):
                if need(dropped) <= total - self.COLLAPSE_HYSTERESIS:
                    break
            else:
                dropped = current
            chosen = dropped
        collapsed = {c.key for tier in tiers[:chosen] for c in tier}
        if collapsed != self.collapsed:
            self.first_column = 0
        self.collapsed, self._collapse_tiers = collapsed, chosen

    def collapsed_text(self, index: int) -> str:
        """``"Lo: 0.1  Hi: 10"``: the cells of the row at source *index* that were dropped for width."""
        from ..i18n import tr

        parts = []
        for column in self.wanted_columns():
            if column.key not in self.collapsed:
                continue
            value = self.value(index, column.key)
            if value is None:
                continue
            if isinstance(value, (bool, _np_bool())):
                text = tr("on", domain="emtk") if value else tr("off", domain="emtk")
            else:
                text = column.text(value)
            if text != "":
                parts.append(f"{column.shown_title()}: {text}")
        return "\n".join(parts)

    def _note_height(self, line: float) -> float:
        """Room for the note of a selected row, two lines; none in a table where no row has one."""
        if not (self.tooltip_key and self.selection_note):
            return 0.0
        if not any(self.value(index, self.tooltip_key) for index in range(self.row_count())):
            return 0.0
        return 2.0 * line + 6.0

    def natural_height(self, line: float) -> float:
        """Height that shows the header, every row without scrolling and the note of a selected row,
        for a *line* height. It is the same whether a row is selected or not."""
        rows = max(len(self.order()), 1)
        filter_h = line * self.FILTER_SCALE + self.FILTER_GAP if self.show_filter else 0.0
        status_h = line * 1.2 if self.show_status else 0.0
        return (filter_h + line * 1.25 + rows * _style.row_height(line, self.row_scale) + self._note_height(line)
                + status_h + 4.0)

    def fit_columns(self) -> None:
        """Size every column to its header and the rows in view, on the next draw."""
        self._fit_pending = True

    def _measure(self, p: Painter, order: Sequence[int]) -> None:
        self._fit_pending = False
        rows = order[self.bar.top:self.bar.top + max(self._visible, 1) + 50]
        fitted = {}
        # Every wanted column, dropped or not: the collapse decision compares
        # widths of columns that are not drawn right now.
        first = next(iter(self.wanted_columns()), None)
        pad = self.CELL_PAD_X
        for column in self.wanted_columns():
            # The cell margins (pad each side), a little air, and room for the
            # sort mark only on the column that carries it.
            with bold_font(p):
                mark = p.text_width("▴ ") if column.key == self.sort_key_name else 0.0
                widest = p.text_width(column.shown_title()) + pad * 2.0 + 2.0 + mark
            self._title_w[column.key] = widest
            numeric = False
            for index in rows:
                value = self.value(index, column.key)
                numeric = numeric or (_is_number(value) and not isinstance(value, (bool, _np_bool())))
                indent = self._indent(index) if column is first else 0.0
                if column.icon_key:
                    indent += self.ICON_SLOT * p.line_height()
                text = column.text(value)
                shown_w = script_width(p, text) if column.display == "script" else p.text_width(text)
                widest = max(widest, shown_w + pad * 2.0 + 1.0 + indent)
            fitted[column.key] = widest
            if numeric:
                # A number is never shortened to fit: '2048' cut to '20.' is a
                # different number. Text columns give way instead, and elide.
                self._title_w[column.key] = widest
        self._fitted = fitted
        self._fitted_for = self._fit_token()

    def _fit_token(self) -> tuple:
        """What fitted widths depend on: the rows, the language the headers are drawn in, the font.

        A language switch re-measures a fitted table, or its translated headers
        (usually longer than the English) stay squeezed into the old widths.
        """
        from .. import fonts
        from ..i18n import generation

        return (self.revision, generation(), fonts.generation())

    def scroll_columns(self, steps: int) -> None:
        """Move the leftmost column by *steps* (positive is right)."""
        count = len(self.visible_columns())
        self.first_column = max(0, min(self.first_column + int(steps), max(count - 1, 0)))

    def colour_of(self, key: str, value: Any) -> Optional[tuple]:
        """The shade of a numeric cell, or ``None`` (see :attr:`colour_values`)."""
        if self.colour_values not in ("column", "table") or not _is_number(value) \
                or isinstance(value, (bool, _np_bool())):
            return None
        number = float(value)
        if number != number:
            return None
        wanted = (self.revision, self.row_count(), self.colour_values,
                  tuple(c.key for c in self.columns))
        if wanted != self._colour_for:
            self._colour_for = wanted
            self._colour_ranges = self._value_ranges()
        span = self._colour_ranges.get("*" if self.colour_values == "table" else key)
        if span is None:
            return None
        lo, hi = span
        fraction = 0.5 if not hi > lo else (hi - number) / (hi - lo)
        return _ramp(fraction)

    def _value_ranges(self) -> dict:
        ranges: dict = {}
        count = self.row_count()
        for column in self.columns:
            if not column.shade:
                continue
            numbers = []
            if self.arrays is not None and column.key in self.arrays:
                data = self.arrays[column.key]
                try:
                    import numpy as np

                    array = np.asarray(data)
                    if array.dtype.kind in "fiu":
                        finite = array[np.isfinite(array)] if array.dtype.kind == "f" else array
                        if finite.size:
                            ranges[column.key] = (float(finite.min()), float(finite.max()))
                        continue
                except (ImportError, TypeError, ValueError):
                    pass
            for index in range(count):
                value = self.value(index, column.key)
                if _is_number(value) and not isinstance(value, (bool, _np_bool())):
                    number = float(value)
                    if number == number:
                        numbers.append(number)
            if numbers:
                ranges[column.key] = (min(numbers), max(numbers))
        if ranges:
            ranges["*"] = (min(lo for lo, _ in ranges.values()),
                           max(hi for _, hi in ranges.values()))
        return ranges

    # -- drawing ------------------------------------------------------------------- #

    def draw(self, p: Painter, x: float, y: float, w: float, h: float) -> None:
        """Paint the filter box, the header, the visible rows and the note.

        The filter and the header stay above the rows: the rows scroll under them inside the box.
        When the box is taller than what can be seen of it -- a table that shows every row
        (``fit_rows``) in a form the user scrolls -- they are *sticky* as well: once the top of
        the table has scrolled out of :attr:`visible_top`, they are drawn at that line, over the
        rows that went under it, until the table's last row reaches them.
        """
        line = p.line_height()
        self._row_h = row_h = _style.row_height(line, self.row_scale)
        filter_h = line * self.FILTER_SCALE + self.FILTER_GAP if self.show_filter else 0.0
        header_h = line * 1.25
        note = ""
        index = self.selected_index()
        if self.tooltip_key and self.selection_note and index is not None:
            note = str(self.value(index, self.tooltip_key) or "")
        note_lines = 2 if note else 0
        note_h = note_lines * line + (6.0 if note_lines else 0.0)
        if self._fits_rows and not note and h >= self.natural_height(line) - 0.5:
            note_h = self._note_height(line)      # the frame of the rows stays when one is selected
        status_h = line * 1.2 if self.show_status else 0.0
        note_h += status_h
        order = self.order()
        body_top = y + filter_h + header_h
        body_h = max(y + h - note_h - body_top, row_h)
        # How far the filter and header are pushed down to stay in sight: never past the last row.
        pin = 0.0
        if self.visible_top is not None and self.visible_top > y:
            pin = max(min(self.visible_top - y, body_h - row_h), 0.0)
        cursor = y + pin
        if self.show_filter:
            box_h = line * self.FILTER_SCALE
            self._filter_box = (x, cursor, w, box_h)
            self._draw_filter(p, x, cursor, w, box_h)
            cursor += box_h + self.FILTER_GAP
        else:
            self._filter_box = None
        self._visible = max(int(body_h // row_h), 1)
        self.bar.clamp(len(order), self._visible)
        bar_w = self.bar.width if self.bar.needed() else 0.0
        list_w = max(w - bar_w, 1.0)
        token = self._fit_token()
        relabelled = bool(self._fitted) and self._fitted_for[1:] != token[1:]
        if self._fit_pending or relabelled or (self.auto_fit and self._fitted_for != token):
            self._measure(p, order)
        self._decide_collapse(list_w)
        widths = self._column_widths(list_w)
        wide = sum(widths) > list_w + 0.5
        if wide:
            hbar_h = self.bar.width
            body_h = max(body_h - hbar_h, row_h)
            self._visible = max(int(body_h // row_h), 1)
            self.bar.clamp(len(order), self._visible)
            self._hbar_box = (x, body_top + body_h, list_w, hbar_h)
        else:
            self.first_column = 0
            self._hbar_box = None
        self.first_column = max(0, min(self.first_column, max(len(widths) - 1, 0)))
        columns = self.visible_columns()[self.first_column:]
        self._shown = columns
        self._widths = widths[self.first_column:]
        self._header_box = (x, cursor, list_w, header_h)
        self._rows_top = body_top
        shown_top = body_top + pin                 # below the pinned filter and header
        self._body_box = (x, shown_top, list_w, max(body_h - pin, 0.0))

        lines = _style.METRICS["table_lines"]
        boxes.area(p, x, cursor, list_w, header_h, _style.BORDER, _style.HEADER_BG)
        p.push_clip(x, cursor, list_w, header_h)
        col_x = x
        for position, (column, width) in enumerate(zip(columns, self._widths)):
            right = self._right_aligned(column, order)
            mark = ""
            if column.key == self.sort_key_name:
                mark = "▾" if self.descending else "▴"
            shown = column.shown_title()
            title = (f"{mark} {shown}" if right else f"{shown} {mark}") if mark else shown
            side = ALIGN_RIGHT if right else ALIGN_LEFT
            if not lines and self._has_check_boxes(column, order):
                side = ALIGN_HCENTER        # over the boxes
            p.text(col_x + self.CELL_PAD_X, cursor, max(width - self.CELL_PAD_X * 2.0, 1.0), header_h,
                   ALIGN_VCENTER | side,
                   fit_text(p, title, width - self.CELL_PAD_X * 2.0, bold=True), _style.TABLE_HEADER_TEXT,
                   bold=True)
            if position and lines:
                p.fill_rect(col_x, cursor + 3.0, 1.0, header_h - 6.0, _style.BORDER)
            col_x += width
        p.pop_clip()

        boxes.area(p, x, shown_top, list_w, max(body_h - pin, 1.0), _style.BORDER, _style.TABLE_ROW_BG)
        p.push_clip(x, shown_top, list_w, max(body_h - pin, 0.0))
        self._elided = {}
        top = self.bar.top
        row_y = body_top
        for position in range(top, min(top + self._visible + 1, len(order))):
            if self.muted is not None and self.muted(order[position]):
                with regular_font(p):       # lighter as well as dimmer
                    self._draw_row(p, position, order[position], columns, order, x, row_y, row_h)
            else:
                self._draw_row(p, position, order[position], columns, order, x, row_y, row_h)
            row_y += row_h
        if self.placeholder and not self.row_count():
            from ..i18n import tr

            room = max(body_h - pin, 0.0)
            words = _wrap(p, tr(self.placeholder), list_w - 24.0, max(int(room // line), 1))
            for offset, text in enumerate(words):
                p.text(x + 12.0, shown_top + (room - line * len(words)) * 0.5 + offset * line, list_w - 24.0, line,
                       ALIGN_CENTER, text, _style.DIM)
        p.pop_clip()
        # over the rows: their fills reach the edge and would leave the outline in pieces
        boxes.area(p, x, shown_top, list_w, max(body_h - pin, 1.0), _style.BORDER)
        if not lines:           # one hair line between the header and the rows
            p.fill_rect(x, shown_top - 1.0, list_w, 1.0, _style.TABLE_BORDER_STRONG)
        if bar_w:
            self.bar.draw(p, x + list_w, shown_top, max(body_h - pin, 1.0))
        if self._hbar_box is not None:
            self._draw_hbar(p, widths, list_w)

        note_y = body_top + body_h + (self._hbar_box[3] if self._hbar_box else 0.0) + 4.0
        if note_lines:
            for offset, text in enumerate(_wrap(p, note, w - 8.0, note_lines)):
                p.text(x + 4.0, note_y + offset * line, w - 8.0, line,
                       ALIGN_VCENTER | ALIGN_LEFT, text, _style.DIM)
            note_y += note_lines * line + 2.0
        if self.show_status:
            p.text(x + 4.0, note_y, w - 8.0, line, ALIGN_VCENTER | ALIGN_LEFT,
                   self.status_text(), _style.DIM)

    def _right_aligned(self, column: TableColumn, order: Sequence[int]) -> bool:
        if column.align_right is not None:
            return column.align_right
        if column.choices:              # its label begins at the left: the arrow is at the right
            return False
        if not order:
            return column.display == "bar"
        return _sort_key(self.value(order[0], column.key))[0] == 0

    def _has_check_boxes(self, column: TableColumn, order: Sequence[int]) -> bool:
        return bool(order) and isinstance(self.value(order[0], column.key), (bool, _np_bool()))

    def _draw_filter(self, p: Painter, x: float, y: float, w: float, h: float) -> None:
        field = self.filter.field
        boxes.frame(p, x, y, w, h, _style.GOLD if self.filter_focused else _style.BORDER, _style.FRAME_BG)
        p.push_clip(x, y, w, h)
        if field.text:
            self._filter_xs = paint_field(p, field, x, y, w, h, _style.TEXT,
                                          _style.GOLD if self.filter_focused else None)
        else:
            from ..i18n import tr

            # A placeholder is display text, like a caption ("filter" -> "filtre").
            p.text(x + 4.0, y, max(w - 8.0, 1.0), h, ALIGN_VCENTER | ALIGN_LEFT,
                   tr(field.placeholder, domain="emtk") if field.placeholder else "", _style.DIM)
            self._filter_xs = [x + 4.0]
            if self.filter_focused:
                p.fill_rect(x + 4.0, y + h * 0.15, max(1.0, h * 0.08), h * 0.7, _style.GOLD)
        p.pop_clip()

    def _draw_row(self, p: Painter, position: int, index: int, columns, order, x: float,
                  y: float, h: float) -> None:
        key = self.key_of(index)
        background: tuple[int, int, int, int] | None
        if (self.selected_key is not None and key == self.selected_key) \
                or key in self.also_selected:
            background = _style.ROW_SEL
        elif position == self.hovered:
            background = _style.ROW_HOVERED
        else:
            background = _style.TABLE_ROW_BG_ALT if position % 2 else None
        target = self.highlight_key is not None and key == self.highlight_key
        if target:
            background = _style.ROW_SEL
        if background is not None:
            wide = sum(self._widths)
            if not _style.METRICS["table_lines"] and self._body_box is not None:
                wide = max(wide, self._body_box[2])     # the whole line, also right of the last column
            p.fill_rect(x, y, wide, h, background)
        if target:
            p.stroke_rect(x + 1.0, y + 1.0, max(sum(self._widths) - 2.0, 1.0), max(h - 2.0, 1.0),
                          _style.CHECK_MARK)
        text_h = min(h, p.line_height() * 1.15)
        colour = _style.DIM if self.muted is not None and self.muted(index) else _style.TEXT
        if self.linked is not None and self.linked(index):
            colour = _style.LINKED
        col_x = x
        tree_column = columns[0] if self.tree_key and self.first_column == 0 and columns else None
        for column, width in zip(columns, self._widths):
            value = self.value(index, column.key)
            indent = 0.0
            if column is tree_column:
                indent = self._indent(index)
                if self.is_parent(index):
                    self._draw_disclosure(p, col_x + indent - self.TREE_INDENT + 3.0, y, h,
                                          self.key_of(index) in self.expanded)
            if self.editing == (index, column.key):
                self._draw_editor(p, col_x, y, width, h)
                col_x += width
                continue
            if isinstance(value, (bool, _np_bool())):
                self._draw_check(p, col_x, y, width, h, bool(value))
                col_x += width
                continue
            shade = self.colour_of(column.key, value)
            ink_on_fill = None
            if column.background and value is not None:
                fill = column.background.get(str(value).lower())
                if fill is not None:
                    shade = fill
                    ink_on_fill = _contrasting_ink(fill)
            if shade is not None:
                p.fill_rect(col_x, y, width, h, shade)
            bar = column.bar(value)
            if bar is not None:
                start, end, bar_colour = bar
                bar_h = max(3.0, h * 0.14)
                inner = width - 8.0
                p.fill_rect(col_x + 4.0 + start * inner, y + h - bar_h - 2.0,
                            max((end - start) * inner, 1.0), bar_h, bar_colour)
            right = self._right_aligned(column, order) and not indent
            text = column.text(value)
            if column.display == "button":
                if text:
                    self._draw_button(p, col_x, y, width, h, text)
                col_x += width
                continue
            if column.display == "script":
                # Scripts are not elided: a label cut inside "w_{z}" would show its markup.
                draw_script_text(p, col_x + self.CELL_PAD_X + indent, y + 1.0, max(width - self.CELL_PAD_X * 2.0 - indent, 1.0),
                                 text_h, ALIGN_VCENTER | (ALIGN_RIGHT if right else ALIGN_LEFT),
                                 text, colour)
                col_x += width
                continue
            icon = self.value(index, column.icon_key) if column.icon_key else ""
            if icon:
                p.text(col_x + self.CELL_PAD_X + indent, y + 1.0, text_h, text_h,
                       ALIGN_VCENTER | ALIGN_LEFT, str(icon), colour)
                indent += self.ICON_SLOT * p.line_height()
            shown = fit_text(p, text, width - self.CELL_PAD_X * 2.0 - indent)
            if shown != text:
                self._elided[(index, column.key)] = text
            link = column.display == "link" and bool(text)
            ink = _style.CHECK_MARK if link else (ink_on_fill or colour)
            if column.choices and self.can_edit(index, column.key):
                # a selector: a frame with a down arrow, as a combo box is drawn
                # on a background fill (a colour cell) only the frame and arrow: the fill stays
                # as painted, so the ink chosen against it stays readable
                self._draw_selector(p, col_x, y, width, h, on_fill=ink_on_fill)
                shown = fit_text(p, text, width - self.CELL_PAD_X * 2.0 - indent - h * 0.6)
            p.text(col_x + self.CELL_PAD_X + indent, y + 1.0, max(width - self.CELL_PAD_X * 2.0 - indent, 1.0), text_h,
                   ALIGN_VCENTER | (ALIGN_RIGHT if right else ALIGN_LEFT), shown, ink)
            if link:
                room = max(width - self.CELL_PAD_X * 2.0 - indent, 1.0)
                tw = min(p.text_width(shown), room)
                lx = col_x + self.CELL_PAD_X + indent + (room - tw if right else 0.0)
                p.fill_rect(lx, y + 1.0 + (text_h + p.line_height()) / 2.0, tw, 1.0, ink)
            col_x += width

    def _draw_hbar(self, p: Painter, widths: Sequence[float], list_w: float) -> None:
        """The sideways scrollbar: the thumb covers the columns in view."""
        assert self._hbar_box is not None
        bx, by, bw, bh = self._hbar_box
        quiet = _style.METRICS["scrollbar_rest"] > 0.0
        p.fill_rect(bx, by, bw, bh, _style.TABLE_ROW_BG if quiet else _style.TABLE_ROW_BG_ALT)
        total = max(sum(widths), 1.0)
        start = sum(widths[:self.first_column])
        span = max(bw * min(list_w / total, 1.0), 12.0)
        at = bx + (bw - span) * min(start / max(total - list_w, 1.0), 1.0)
        if quiet:
            boxes.scroll_bar(p, bx, by, bw, bh, at - bx, span, self._hbar_held, _style.SCROLL_THUMB,
                             _style.SCROLL_THUMB_HOT, _style.SCROLL_TRACK, across=True)
            return
        p.fill_rect(at, by + 1.0, span, max(bh - 2.0, 1.0),
                    _style.CHECK_MARK if self._hbar_held else _style.DIM)

    def _hbar_to(self, x: float) -> None:
        assert self._hbar_box is not None
        bx, _by, bw, _bh = self._hbar_box
        count = len(self.visible_columns())
        fraction = min(max((x - bx) / max(bw, 1e-6), 0.0), 1.0)
        self.first_column = int(round(fraction * max(count - 1, 0)))

    def _draw_button(self, p: Painter, x: float, y: float, w: float, h: float,
                     text: str) -> None:
        """A ``display: "button"`` cell: a filled button inset in the cell, its label centred."""
        bx, by, bw, bh = x + 2.0, y + 2.0, max(w - 4.0, 1.0), max(h - 4.0, 1.0)
        p.fill_rect(bx, by, bw, bh, _style.BUTTON)
        p.text(bx, by, bw, bh, ALIGN_CENTER, fit_text(p, text, bw - 4.0), _style.TEXT)

    def _draw_selector(self, p: Painter, x: float, y: float, w: float, h: float,
                       on_fill: Optional[tuple] = None) -> None:
        """The frame and down arrow of a ``choices`` cell (drawn under its text). *on_fill*: the
        ink of a cell with a ``background`` fill -- the frame is then not filled over it (the
        cell shows its colour at full strength) and the arrow takes that ink."""
        boxes.frame(p, x + 1.0, y + 1.0, max(w - 2.0, 1.0), max(h - 2.0, 1.0), _style.BORDER,
                    None if on_fill is not None else _style.FRAME_BG)
        side = min(h * 0.32, 8.0)
        cx, cy = x + w - self.CELL_PAD_X - side, y + h / 2.0
        fill_convex(p, ((cx - side / 2.0, cy - side * 0.3), (cx + side / 2.0, cy - side * 0.3),
                        (cx, cy + side * 0.4)), on_fill if on_fill is not None else _style.TEXT)

    def _draw_disclosure(self, p: Painter, x: float, y: float, h: float, open_: bool) -> None:
        """The ▸ / ▾ of a parent row, drawn as a triangle (no glyph needed)."""
        side = min(self.TREE_INDENT - 6.0, h * 0.5)
        cy = y + h / 2.0
        if open_:
            fill_convex(p, ((x, cy - side * 0.35), (x + side, cy - side * 0.35),
                            (x + side / 2.0, cy + side * 0.5)), _style.TEXT)
        else:
            fill_convex(p, ((x + side * 0.15, cy - side / 2.0), (x + side * 0.15, cy + side / 2.0),
                            (x + side * 0.95, cy)), _style.TEXT)

    @staticmethod
    def _draw_check(p: Painter, x: float, y: float, w: float, h: float, on: bool) -> None:
        """A check box centred in the cell."""
        side = max(8.0, min(h - 6.0, p.line_height() * 0.95))
        bx, by = x + (w - side) / 2.0, y + (h - side) / 2.0
        boxes.frame(p, bx, by, side, side, _style.CHECK_BG_ON if on and _style.CHECK_BORDER != _style.BORDER
                    else _style.CHECK_BORDER, _style.CHECK_BG_ON if on else _style.FRAME_BG,
                    rounding=min(_style.METRICS["frame_rounding"], side * 0.3))
        if on:
            _style.check_mark(p, bx, by, side, _style.CHECK_MARK_ON)

    def _draw_editor(self, p: Painter, x: float, y: float, w: float, h: float) -> None:
        """The cell being typed into: a field with a caret."""
        field = self.editor.field
        self._editor_box = (x, y, w, h)
        boxes.frame(p, x + 1.0, y + 1.0, w - 2.0, h - 2.0, _style.CHECK_MARK, _style.FRAME_BG)
        p.push_clip(x + 1.0, y + 1.0, w - 2.0, h - 2.0)
        self._editor_xs = paint_field(p, field, x + 1.0, y, w - 2.0, h, _style.TEXT, _style.TEXT)
        p.pop_clip()

    # -- editing ------------------------------------------------------------------- #

    def column_editable(self, key: str) -> bool:
        """Whether the cells of the column *key* can be edited."""
        column = next((c for c in self.columns if c.key == key), None)
        return bool(column is not None and column.editable)

    def can_edit(self, index: int, key: str) -> bool:
        """Whether cell ``(index, key)`` may be changed now."""
        if not self.column_editable(key):
            return False
        return self.cell_editable is None or bool(self.cell_editable(index, key))

    def open_choices(self, index: int, key: str, at: Optional[tuple] = None) -> None:
        """Ask for the choices of the selector cell ``(index, key)``, at *at* (default: the row)."""
        if at is None:
            at = self._row_point(index)
        self.selected_column = key
        self.choice_at = (index, key, at)

    def pick_choice(self, index: int, key: str, value: Any) -> None:
        """Write *value* into the selector cell ``(index, key)``, as a typed value is written."""
        if value != self.value(index, key):
            self._write(index, key, value)

    def _row_point(self, index: int) -> tuple:
        """A point on the row at source *index* (where its choices open from the keyboard)."""
        order = self.order()
        position = next((p for p, i in enumerate(order) if i == index), 0)
        if self._body_box is None:
            return (0.0, 0.0)
        bx, by, _bw, _bh = self._body_box
        top = by if self._rows_top is None else self._rows_top
        return (bx + 10.0, top + (position - self.bar.top + 1) * max(self._row_h, 1.0))

    def begin_edit(self, index: int, key: str) -> None:
        """Open cell ``(index, key)`` for typing, filled with its text."""
        column = next(c for c in self.columns if c.key == key)
        if column.choices:
            self.open_choices(index, key)
            return
        self.editing = (index, key)
        self.selected_column = key
        value = self.value(index, key)
        self.editor.set_text("" if value is None else (
            repr(float(value)) if isinstance(value, float) and not column.fmt else column.text(value)))
        self.editor.field.select_all()

    def commit_edit(self) -> None:
        """Parse what was typed like the value it replaces, and report it."""
        if self.editing is None:
            return
        index, key = self.editing
        self.editing = None
        self._editor_box = None
        old = self.value(index, key)
        text = self.editor.text.strip()
        value: Any = text
        if isinstance(old, (int, float)) and not isinstance(old, bool) or _is_number(old):
            try:
                if isinstance(old, int) and not isinstance(old, bool):
                    try:
                        value = int(text)
                    except ValueError:
                        value = parse_number(text)
                else:
                    value = parse_number(text)
            except ValueError:
                return  # a typo leaves the cell as it was
        elif old is None and text:
            try:
                value = parse_number(text)
            except ValueError:
                value = text
        if value != old or (isinstance(value, float) and isinstance(old, float) and math.isnan(old)):
            self._write(index, key, value)

    def cancel_edit(self) -> None:
        """Close the cell that is being edited and keep its old value."""
        self.editing = None
        self._editor_box = None

    def copy_selection(self) -> str:
        """Copy the selected rows as TSV to the system clipboard."""
        from .. import clipboard  # noqa: PLC0415

        indices = self.selected_indices()
        if not indices:
            return ""
        cols = [c for c in self.columns if c.visible and c.key not in self.hidden]
        header = "\t".join(c.shown_title() or c.key for c in cols)
        lines = [header]
        for idx in indices:
            lines.append("\t".join(str(cols[i].text(self.value(idx, cols[i].key))) for i in range(len(cols))))
        text = "\n".join(lines)
        clipboard.copy(text)
        return text

    def _move_edit(self, backward: bool = False) -> None:
        """Move the cell editor to the next (or previous) editable cell."""
        order = self.order()
        if not order or self.selected_key is None:
            return
        pos = next((p for p, i in enumerate(order) if self.key_of(i) == self.selected_key), None)
        if pos is None:
            return
        editable_cols = [c.key for c in self.columns
                         if c.visible and c.editable and c.display not in ("bool", "check") and not c.choices]
        if not editable_cols:
            return
        curr_col = self.selected_column or editable_cols[0]
        col_idx = editable_cols.index(curr_col) if curr_col in editable_cols else 0
        step = -1 if backward else 1
        n_rows = len(order)
        n_cols = len(editable_cols)
        p, c = pos, col_idx
        for _ in range(n_rows * n_cols):
            c += step
            if c >= n_cols:
                c = 0
                p += 1
            elif c < 0:
                c = n_cols - 1
                p -= 1
            if not (0 <= p < n_rows):
                return
            idx = order[p]
            col = editable_cols[c]
            if self.can_edit(idx, col):
                self._select_position(p)
                self.begin_edit(idx, col)
                return

    def _write(self, index: int, key: str, value: Any) -> None:
        if self.arrays is None and 0 <= index < len(self.records):
            record = self.records[index]
            if isinstance(record, MutableMapping):
                record[key] = value
        self.revision += 1
        if self.on_edit is not None:
            self.on_edit(index, key, value)

    # -- input --------------------------------------------------------------------- #

    @staticmethod
    def _inside(box, x: float, y: float) -> bool:
        if box is None:
            return False
        bx, by, bw, bh = box
        return bx <= x <= bx + bw and by <= y <= by + bh

    def press(self, x: float, y: float, *box: Any, **kw: Any) -> bool:
        """Focus the filter, sort by a header, select a row, flip or open a cell.

        Accepts the host's ``press(px, py, bx, by, bw, bh, modifiers, clicks)``;
        returns whether the press landed on the table.
        """
        clicks = int(kw.get("clicks", box[5] if len(box) > 5 else 1) or 1)
        modifiers = int(box[4] if len(box) > 4 else kw.get("modifiers", 0) or 0)
        shift = bool(modifiers & SHIFT_MODIFIER)
        toggle = bool(modifiers & (CONTROL_MODIFIER | META_MODIFIER))
        if self.editing is not None:
            if self._inside(self._editor_box, x, y):
                self._press_field(self.editor.field, self._editor_xs, x, clicks, shift)
                return True
            self.commit_edit()
        if self._inside(self._filter_box, x, y):
            if self.filter_focused:
                self._press_field(self.filter.field, self._filter_xs, x, clicks, shift)
            self.filter_focused = True
            return True
        self.filter_focused = False
        if self.bar.needed() and self.bar.press(x, y):
            return True
        if self._inside(self._hbar_box, x, y):
            self._hbar_held = True
            self._hbar_to(x)
            return True
        if self._inside(self._header_box, x, y):
            column = self.column_at(x)
            if column is not None:
                self.sort_by(column.key)
            return True
        position = self.row_at(x, y)
        if position is None:
            return self._inside(self._body_box, x, y)
        if (
            (shift or toggle)
            and not self.single_select
            and self.editing is None
            and not self.is_parent(self.order()[position])
        ):
            self._extend_selection(position, shift)
            return True
        prev_key = self.selected_key
        prev_col = self.selected_column
        self._select_position(position)
        index = self.order()[position]
        if self.on_row_drag is not None and clicks == 1:
            self._row_press, self.row_dragging = (index, x, y), False
        column = self.column_at(x)
        if column is not None:
            self.selected_column = column.key
        if self.is_parent(index) and self._on_disclosure(index, x):
            self.toggle(index)
            return True
        if column is not None and column.display == "button":
            if self.on_button is not None and column.text(self.value(index, column.key)):
                self.on_button(index, column.key)
            return True
        if column is not None and column.choices and self.can_edit(index, column.key):
            self.open_choices(index, column.key, (x, y))
            return True
        if column is not None and self.can_edit(index, column.key):
            value = self.value(index, column.key)
            if isinstance(value, (bool, _np_bool())):
                self._write(index, column.key, not bool(value))
                return True
            self.begin_edit(index, column.key)
            return True
        if clicks > 1 and self.is_parent(index):
            self.toggle(index)
        if clicks > 1 and self.on_activate is not None:
            #: The column of the double click, for ``activated_cell_call``.
            self.activated_key = column.key if column is not None else None
            self.on_activate(index)
        return True

    def _on_disclosure(self, index: int, x: float) -> bool:
        """Whether *x* falls on the triangle of the row at source *index*."""
        if self.first_column != 0 or self._header_box is None or not self._widths:
            return False
        left = self._header_box[0] + self._indent(index) - self.TREE_INDENT
        return left <= x <= left + self.TREE_INDENT + 4.0

    def _extend_selection(self, position: int, range_: bool) -> None:
        """Shift-click selects the rows from the anchor to *position*; ctrl-click flips one row."""
        order = self.order()
        index = order[position]
        key = self.key_of(index)
        if range_ and self.anchor_key is not None:
            anchor = next((p for p, i in enumerate(order) if self.key_of(i) == self.anchor_key), None)
            if anchor is not None:
                low, high = sorted((anchor, position))
                self.also_selected = {self.key_of(order[p]) for p in range(low, high + 1)}
                self.selected_key = key
                self._selection_changed()
                return
        chosen = set(self.also_selected)
        if self.selected_key is not None:
            chosen.add(self.selected_key)
        if key in chosen:
            chosen.discard(key)
            if key == self.selected_key:
                self.selected_key = next(iter(sorted(chosen, key=str)), None) if chosen else None
        else:
            chosen.add(key)
            self.selected_key = key
        self.anchor_key = key
        self.also_selected = chosen
        if self.selected_key is not None:
            self._scroll_to(position)
        self._selection_changed()
        if self.on_select is not None and self.selected_key == key:
            self.on_select(index)

    def _select_position(self, position: int) -> None:
        order = self.order()
        if not order:
            return
        position = min(max(position, 0), len(order) - 1)
        index = order[position]
        key = self.key_of(index)
        changed = key != self.selected_key
        grew = bool(self.also_selected)
        self.selected_key = key
        self.anchor_key = key
        self.also_selected = set()
        self._scroll_to(position)
        if changed and self.on_select is not None:
            self.on_select(index)
        if changed or grew:
            self._selection_changed()

    def _press_field(self, field, xs, x: float, clicks: int, shift: bool) -> None:
        """A press in the cell editor or the filter: caret, word, or all."""
        at = index_at(xs, x)
        self._field_drag = None
        if clicks >= 3:
            field.select_all()
        elif clicks == 2:
            field.select_word_at(at)
        else:
            field.move(at, extend=shift)
            self._field_drag = (field, xs)

    def drag(self, x: float, y: float, *_box: Any) -> bool:
        """The pointer moved to ``(x, y)`` with the button held. Returns whether the table used it."""
        if self._field_drag is not None:
            field, xs = self._field_drag
            field.move(index_at(xs, x), extend=True)
            return True
        return self._drag_table(x, y, *_box)

    #: Pixels a pressed row must move before it is dragged rather than clicked.
    DRAG_THRESHOLD = 6.0

    def _drag_table(self, x: float, y: float, *_box: Any) -> bool:
        """Continue a scrollbar drag, or a row's drag out of the table."""
        if self._row_press is not None and self.on_row_drag is not None:
            index, px, py = self._row_press
            if not self.row_dragging and math.hypot(x - px, y - py) >= self.DRAG_THRESHOLD:
                self.row_dragging = True
            if self.row_dragging:
                self._row_at = (x, y)
                self.on_row_drag(index, x, y, False)
                return True
        if self._hbar_held and self._hbar_box is not None:
            self._hbar_to(x)
            return True
        return self.bar.drag(y)

    def release(self, *_args: Any, **_kw: Any) -> None:
        """The button was let go."""
        self._field_drag = None
        self._release_table(*_args, **_kw)

    def _release_table(self, *_args: Any, **_kw: Any) -> None:
        """End a scrollbar drag; a row being dragged is dropped where the pointer is."""
        pressed, dragging = self._row_press, self.row_dragging
        self._row_press, self.row_dragging = None, False
        if pressed is not None and dragging and self.on_row_drag is not None:
            self.on_row_drag(pressed[0], self._row_at[0], self._row_at[1], True)
        self._hbar_held = False
        self.bar.release()

    def context(self, x: float, y: float) -> bool:
        """A right click: select the row under it and report row and column.

        Returns whether it landed on the table (header or rows).
        """
        on_header = self._inside(self._header_box, x, y)
        if on_header and self.column_picker:
            self.picker_at = (x, y)
            return True
        position = self.row_at(x, y)
        if position is None and not on_header:
            return self._inside(self._body_box, x, y)
        index = None
        if position is not None:
            if self.editing is not None:
                self.commit_edit()
            index = self.order()[position]
            # A right click inside the selection keeps it, so a menu can act on
            # every selected row (Select All, then Delete); elsewhere it selects.
            if self.key_of(index) not in self.also_selected:
                self._select_position(position)
        column = self.column_at(x)
        if column is not None:
            self.selected_column = column.key
        if self.on_context is not None:
            self.on_context(index, column.key if column is not None else None, x, y)
        return True

    def hover(self, x: float, y: float, *_box: Any) -> None:
        """Track the row under the pointer."""
        self.hovered = self.row_at(x, y)

    def scroll(self, rows: int) -> int:
        """Scroll by whole rows (positive is down)."""
        return self.bar.scroll(int(rows))

    def key(self, key: int, text: str = "", modifiers: int = 0) -> bool:
        """Type into a cell or the filter, delete a row, or move the selection."""
        order = self.order()
        if self.editing is not None:
            if _is_enter(key, text):
                # Text typed in the same frame as Enter came first.
                if text and text not in ("\r", "\n"):
                    self.editor.field.key(0, text, modifiers)
                self.commit_edit()
                return True
            if _is_escape(key, text):
                self.cancel_edit()
                return True
            if _is_tab(key, text):
                shift = bool(modifiers & SHIFT_MODIFIER)
                self.commit_edit()
                self._move_edit(shift)
                return True
            if key in (KEY_UP, KEY_DOWN) and order:
                self.commit_edit()
                moves = {KEY_UP: -1, KEY_DOWN: 1}
                current = next((pos for pos, i in enumerate(order)
                                if self.key_of(i) == self.selected_key), None)
                if current is not None:
                    target = min(max(current + moves[key], 0), len(order) - 1)
                    self._select_position(target)
                return True
            self.editor.field.key(key, text, modifiers)
            return True
        if self.filter_focused:
            if _is_escape(key, text):
                self.filter_focused = False
                return True
            return self.filter.field.key(key, text, modifiers)
        if not order:
            return False
        primary = bool(modifiers & CONTROL_MODIFIER)
        mac = mac_behaviors()
        chord = (primary and not (primary and bool(modifiers & ALT_MODIFIER))) or (mac and bool(modifiers & META_MODIFIER))
        letter = letter_of(key, text) if chord else ""
        if letter == "c":
            self.copy_selection()
            return True
        if (_is_enter(key, text) or key == KEY_F2) and self.selected_key is not None:
            pos = next((p for p, i in enumerate(order) if self.key_of(i) == self.selected_key), None)
            if pos is not None:
                idx = order[pos]
                col_key = self.selected_column
                if col_key is None or not self.can_edit(idx, col_key):
                    col_key = next((c.key for c in self.columns if self.can_edit(idx, c.key) and c.display not in ("bool", "check")), None)
                if col_key is not None and self.can_edit(idx, col_key):
                    self.begin_edit(idx, col_key)
                    return True
        if _is_tab(key, text) and self.selected_key is not None:
            shift = bool(modifiers & SHIFT_MODIFIER)
            self._move_edit(shift)
            return True
        if not (modifiers & (CONTROL_MODIFIER | META_MODIFIER | ALT_MODIFIER)) and text and text >= " " and self.selected_key is not None:
            pos = next((p for p, i in enumerate(order) if self.key_of(i) == self.selected_key), None)
            if pos is not None:
                idx = order[pos]
                col_key = self.selected_column
                if col_key is None:
                    col_key = next((c.key for c in self.columns if self.can_edit(idx, c.key) and c.display not in ("bool", "check")), None)
                column = next((c for c in self.columns if c.key == col_key), None)
                if col_key is not None and self.can_edit(idx, col_key) and not (column and column.choices):
                    self.begin_edit(idx, col_key)
                    self.editor.field.insert(text, typing=True)
                    return True
        if key in (KEY_DELETE, KEY_BACKSPACE):
            indices = self.selected_indices()
            if not indices or self.on_delete is None:
                return False
            # Last first, so a source that renumbers on delete keeps the
            # earlier indices valid.
            for index in reversed(indices):
                self.on_delete(index)
            self.clear_selection()
            return True
        current = next((pos for pos, i in enumerate(order)
                        if self.key_of(i) == self.selected_key), None)
        if key in (KEY_LEFT, KEY_RIGHT) and self.tree_key and current is not None:
            index = order[current]
            if not self.is_parent(index):
                return False
            self.set_expanded(self.key_of(index), key == KEY_RIGHT)
            return True
        moves = {KEY_UP: -1, KEY_DOWN: 1, KEY_PAGE_UP: -self._visible, KEY_PAGE_DOWN: self._visible}
        if key in moves:
            if current is None:
                target = 0 if moves[key] > 0 else len(order) - 1
            else:
                target = current + moves[key]
        elif key == KEY_HOME:
            target = 0
        elif key == KEY_END:
            target = len(order) - 1
        else:
            return False
        self._select_position(target)
        return True


def _wrap(p: Painter, text: str, width: float, lines: int) -> list[str]:
    """Break *text* at spaces into at most *lines* lines; the last is shortened."""
    words = str(text).split()
    out: list[str] = []
    current = ""
    while words and len(out) < lines - 1:
        candidate = f"{current} {words[0]}".strip()
        if current and p.text_width(candidate) > width:
            out.append(current)
            current = ""
            continue
        current = candidate
        words.pop(0)
    rest = " ".join(([current] if current else []) + words)
    if rest:
        out.append(fit_text(p, rest, width))
    return out


_SAID: set = set()


def _say_source_failed(source: str, name: str, error: Exception) -> None:
    """Why a table is empty, once: its source is asked in every frame."""
    key = (source, name, type(error).__name__, str(error)[:200])
    if key not in _SAID and len(_SAID) < 1000:
        _SAID.add(key)
        logging.getLogger("emtk").warning("table %r is empty: %s raised", source, name, exc_info=error)


class TableBinding:
    """A table section read against a model.

    Parameters
    ----------
    section : mapping
        A ``table`` section or a ``custom`` ``data_table`` section.
    model : object
        What ``source``, ``columns_source`` and the callbacks are looked up on.

    Attributes
    ----------
    control : DataTable
        The control, refreshed from the model by :meth:`refresh`.
    height : float
        The section's ``height`` (default 240, as in the Qt renderer).
    expand : bool
        Fill the height left in the region, less what is drawn after the table.
    fill : emtk.layout.Fill
        What an expanding table measured of the rows after it, last frame.
    """

    def __init__(self, section: Mapping, model: Any) -> None:
        self.section = dict(section)
        self.model = model
        options = dict(section.get("options") or {})
        merged = {**{k: v for k, v in section.items() if k != "options"}, **options}
        self.options = merged
        self.source = str(merged.get("source", "") or merged.get("target", "") or "")
        self.columns_source = str(merged.get("columns_source", "") or "")
        self.selected_call = str(merged.get("selected_call", "") or "")
        self.selected_attr = str(merged.get("selected_attr", "") or "")
        self.selection_attr = str(merged.get("selection_attr", "") or "")
        self.activated_call = str(merged.get("activated_call", "") or "")
        self.activated_cell_call = str(merged.get("activated_cell_call", "") or "")
        self.edited_call = str(merged.get("edited_call", "") or "")
        self.delete_call = str(merged.get("delete_call", "") or "")
        self.context_call = str(merged.get("context_call", "") or "")
        self.context_menu = _spec.entries(merged, "context_menu")
        self.menu_request = self.menu_panel = None
        self.colour_source = str(merged.get("colour_source", "") or "")
        self.editable = bool(merged.get("editable", False))
        self.height = _spec.number(merged, "height", 240.0) or 240.0
        #: ``stretch``: this table's share of the room left in its region, against
        #: the other stretching items; ``expand: true`` is ``stretch: 1``.
        self.stretch = _spec.number(merged, "stretch") or (1.0 if merged.get("expand") else 0.0)
        self.expand = self.stretch > 0.0
        #: An expanding table is never shorter than this (``min_height``).
        self.min_height = _spec.number(merged, "min_height", 60.0) or 60.0
        #: Size the table to its rows (header plus one line per row, no scrolling)
        #: rather than to ``height``; ``height``, when given, then caps it.
        self.fit_rows = bool(merged.get("fit_rows", False))
        self.max_height = _spec.number(merged, "height")
        #: What an expanding table learned about the rows drawn after it.
        self.fill = Fill(self.stretch or 1.0)
        self._declared_columns = _spec.entries(merged, "columns")
        self.editable_call = str(merged.get("editable_call", "") or "")
        self.expanded_attr = str(merged.get("expanded_attr", "") or "")
        self.highlight_attr = str(merged.get("highlight_attr", "") or "")
        self.muted_key = str(merged.get("muted_key", "") or "")
        self.link_key = str(merged.get("link_key", "") or "")
        self.control = DataTable(
            cell_editable=self._cell_editable if self.editable_call else None,
            muted=self._muted if self.muted_key else None,
            linked=self._linked if self.link_key else None,
            status=bool(merged.get("status", False)),
            column_picker=bool(merged.get("column_picker", False)),
            tree_key=str(merged.get("tree_key", "") or ""),
            on_select=self._on_select,
            on_activate=self._on_activate,
            on_edit=self._on_edit,
            on_delete=self._on_delete,
            filter_box=bool(merged.get("filter", False)),
            tooltip_key=str(merged.get("tooltip_key", "") or ""),
            row_key=str(merged.get("row_key", "") or ""),
            on_context=self._on_context,
            min_column_width=_spec.number(merged, "min_column_width"),
            on_button=self._on_button,
        )
        self.control.auto_fit = bool(merged.get("fit_columns", False))
        self.control.single_select = str(merged.get("selection", "") or "") == "single"
        self.control.selection_note = bool(merged.get("selection_note", True))
        self.control._fits_rows = self.fit_rows
        self.control.placeholder = str(merged.get("placeholder", "") or "")
        #: ``drag_call(record, x, y, dropped)`` on the model: rows can be dragged out.
        self.drag_call = str(merged.get("drag_call", "") or "")
        if self.drag_call:
            self.control.on_row_drag = self._on_row_drag
        if self.selection_attr:
            self.control.on_selection_change = self._on_selection
        sort = merged.get("sort")
        if isinstance(sort, Mapping) and sort.get("key"):
            self.control.sort_by(str(sort["key"]), bool(sort.get("descending", False)))
        self._data_token: tuple = ()
        self._columns_token: tuple = ()
        #: The value of ``selected_attr`` the table last wrote or followed.
        self._selected_seen: Any = None
        self.refresh()

    # -- reading the model ------------------------------------------------------- #

    def _lookup(self, name: str) -> Any:
        """The model's attribute *name*; a dotted name walks into it (``table.rows``).

        A dotted name lets one model carry several tables, each an object of
        its own with the same method names.
        """
        target = self.model
        for part in str(name).split("."):
            target = getattr(target, part, None)
            if target is None:
                return None
        return target

    def _call(self, name: str) -> Any:
        if not name:
            return None
        value = self._lookup(name)
        try:
            return value() if callable(value) else value
        except Exception as error:  # noqa: BLE001 - a failing source shows an empty table
            _say_source_failed(self.source, name, error)
            return None

    def _column_specs(self, data: Any) -> list:
        declared = self._call(self.columns_source) if self.columns_source else None
        declared = list(declared) if declared else list(self._declared_columns)
        if isinstance(data, TableModel):
            keys = [str(k) for k in data.keys()]
        elif isinstance(data, Mapping):
            keys = [str(k) for k in data]
        elif data:
            first = data[0]
            keys = [str(k) for k in first] if isinstance(first, Mapping) else []
        else:
            keys = []
        if not declared:
            return [{"key": key} for key in keys]
        # A record source shows every field unless the spec lists columns; the
        # built-in table shows exactly the listed ones. Listing is the common
        # case for both, and a listed-only table is what a ranked view wants.
        return declared

    def refresh(self) -> bool:
        """Re-read the source; rebind when it changed. Returns whether it did.

        A source that grows in place -- a list the producer appends to while a
        computation streams -- is noticed by its length, and one that carries a
        ``revision`` attribute by that, so an append costs one comparison here.
        """
        if self.expanded_attr:
            shared = self._lookup(self.expanded_attr)
            if isinstance(shared, set) and shared is not self.control.expanded:
                self.control.expanded = shared
        if self.highlight_attr:
            self.control.highlight_key = self._lookup(self.highlight_attr)
        if self.colour_source:
            mode = self._call(self.colour_source)
            self.control.colour_values = str(mode) if mode in ("column", "table") else None
        data = self._call(self.source)
        size = None
        if isinstance(data, TableModel):
            size = data.row_count()
        elif data is not None:
            try:
                size = len(data) if not isinstance(data, Mapping) else \
                    min((len(v) for v in data.values()), default=0)
            except TypeError:
                size = None
        token = (id(data), size, getattr(data, "revision", None))
        specs = self._column_specs(data)
        columns_token = tuple(tuple(sorted((str(k), repr(v)) for k, v in dict(s).items()))
                              for s in specs if isinstance(s, Mapping))
        changed = False
        if columns_token != self._columns_token:
            self._columns_token = columns_token
            self.control.columns = [TableColumn.from_spec(s, self.editable) for s in specs
                                    if isinstance(s, Mapping)]
            self.control.changed()
            changed = True
        if token != self._data_token:
            self._data_token = token
            if data is None:
                self.control.set_records(())
            elif isinstance(data, TableModel):
                self.control.set_model(data)
            elif isinstance(data, Mapping):
                self.control.set_arrays(data)
            else:
                self.control.set_records(data)
            changed = True
        if self.selected_attr and self._follow_selected_attr():
            changed = True
        return changed

    def _follow_selected_attr(self) -> bool:
        """Highlight the row the model's ``selected_attr`` now names (the model may set it, not only the table).

        The table writes the attribute when a row is clicked; a model that assigns it itself (a dataset
        selected programmatically) used to leave the highlight on the old row, so the selection was
        stated twice. What the table wrote last is remembered, so only a different value is followed.
        """
        owner, _, attr = self.selected_attr.rpartition(".")
        try:
            value = getattr(self._lookup(owner) if owner else self.model, attr)
        except Exception:  # noqa: BLE001
            return False
        if value is self._selected_seen:
            return False
        self._selected_seen = value
        control = self.control
        if value is None or (isinstance(value, Mapping) and not value):
            moved = control.selected_key is not None or bool(control.also_selected)
            control.selected_key, control.also_selected, control.anchor_key = None, set(), None
            return moved
        for index in range(control.row_count()):
            record = self.record(index)
            same = record is value or (
                isinstance(record, Mapping) and isinstance(value, Mapping)
                and (record.get(control.row_key) == value.get(control.row_key) if control.row_key
                     else record == value))
            if same:
                key = control.key_of(index)
                if key == control.selected_key:
                    return False  # already the highlighted row (other selected rows stay)
                control.also_selected = set()
                control.anchor_key = key
                return control.select_key(key)
        return False

    def record(self, index: Optional[int]) -> Any:
        """What a callback receives for source *index*: the record, else the index."""
        if index is None:
            return None
        if self.control.arrays is None and 0 <= index < len(self.control.records):
            return self.control.records[index]
        return index

    def _cell_editable(self, index: int, key: str) -> bool:
        fn = self._lookup(self.editable_call)
        if not callable(fn):
            return True
        try:
            return bool(fn(self.record(index), key))
        except Exception:  # noqa: BLE001 - a failing rule refuses the edit
            return False

    def _muted(self, index: int) -> bool:
        return bool(self.control.value(index, self.muted_key))

    def _linked(self, index: int) -> str:
        return str(self.control.value(index, self.link_key) or "")

    def _on_row_drag(self, index: int, x: float, y: float, dropped: bool) -> None:
        fn = self._lookup(self.drag_call)
        if not callable(fn):
            return
        if _takes_keyword(fn, "on_table"):
            # Whether the pointer is over this table itself: a row let go there was not taken
            # anywhere (the model cannot know the table's box).
            control = self.control
            on_table = control._inside(control._body_box, x, y) or control._inside(
                control._header_box, x, y
            )
            fn(self.record(index), x, y, dropped, on_table=bool(on_table))
        else:
            fn(self.record(index), x, y, dropped)

    def _on_select(self, index: Optional[int]) -> None:
        payload = self.record(index)
        if self.selected_attr:
            try:
                owner, _, attr = self.selected_attr.rpartition(".")
                shown = payload if payload is not None else {}
                setattr(self._lookup(owner) if owner else self.model, attr, shown)
                self._selected_seen = shown
            except Exception:  # noqa: BLE001
                pass
        if self.selected_call:
            fn = self._lookup(self.selected_call)
            if callable(fn):
                fn(payload)

    def selected_records(self) -> list:
        """The records of every selected row (source order); empty when none is."""
        return [self.record(i) for i in self.control.selected_indices()]

    def _on_selection(self, indices: list) -> None:
        owner, _, attr = self.selection_attr.rpartition(".")
        try:
            setattr(self._lookup(owner) if owner else self.model, attr,
                    [self.record(i) for i in indices])
        except Exception:  # noqa: BLE001
            pass

    def _on_edit(self, index: int, key: str, value: Any) -> None:
        if self.edited_call:
            fn = self._lookup(self.edited_call)
            if callable(fn):
                fn(self.record(index), key, value)

    def _on_delete(self, index: int) -> None:
        if self.delete_call:
            fn = self._lookup(self.delete_call)
            if callable(fn):
                fn(self.record(index))

    def _on_context(self, index: Optional[int], key: Optional[str], x: float, y: float) -> None:
        if self.context_menu and index is not None:
            from . import table_menu
            table_menu.request(self, self.record(index), key, x, y)
        if self.context_call:
            fn = self._lookup(self.context_call)
            if callable(fn):
                fn(self.record(index), key, (x, y))

    def _on_button(self, index: int, key: str) -> None:
        column = next((c for c in self.control.columns if c.key == key), None)
        fn = self._lookup(column.call) if column is not None and column.call else None
        if callable(fn):
            fn(self.record(index))

    def _on_activate(self, index: int) -> None:
        if self.activated_call:
            fn = self._lookup(self.activated_call)
            if callable(fn):
                fn(self.record(index))
        if self.activated_cell_call:
            fn = self._lookup(self.activated_cell_call)
            if callable(fn):
                fn(self.record(index), getattr(self.control, "activated_key", None))


def draw_table(binding: TableBinding, name: str, width: Optional[float] = None,
               height: Optional[float] = None) -> None:
    """Draw a bound table as one item of the current immediate-mode window.

    The table is refreshed from its model, laid out as an item of *width* by
    *height* (the section's ``height``, or the remaining space when it asks to
    ``expand``), and fed the frame's pointer, wheel and keys while hovered or
    while its filter has focus.
    """
    from .. import im_core as core
    from .. import im_widgets as widgets
    from ..i18n import tr

    ctx = core.get_current_context()
    binding.refresh()
    avail_w, avail_h = widgets.get_content_region_avail()[:2]
    w = float(width) if width is not None else float(avail_w)
    if height is not None:
        h = float(height)
    elif binding.fit_rows:
        h = binding.control.natural_height(ctx.p.line_height())
        if binding.max_height:
            h = min(h, binding.max_height)
    else:
        h = (binding.fill.height(avail_h, binding.height, binding.min_height)
             if binding.expand else binding.height)
    box = ctx.layout.row(height=h, width=w)
    if height is None and not binding.fit_rows and binding.expand:
        ctx.layout.add_fill(binding.fill, box)
    item_id = ctx.get_id(f"##table-{name}")
    hovered = ctx.item_add(box, item_id)
    control = binding.control
    io = ctx.io
    px, py = io.mouse_pos
    if hovered:
        control.hover(px, py)
        if io.mouse_clicked[0]:
            control.focused = True
            modifiers = (
                (SHIFT_MODIFIER if io.key_shift else 0)
                | (CONTROL_MODIFIER if io.key_ctrl else 0)
                | (META_MODIFIER if io.key_super else 0)
            )
            control.press(px, py, *box, modifiers, 2 if io.mouse_double_clicked[0] else 1)
        if io.mouse_clicked[1]:
            control.focused = True
            control.context(px, py)
        wheel_h = getattr(io, "mouse_wheel_h", 0.0) or (io.mouse_wheel if io.key_shift else 0.0)
        if wheel_h and control._hbar_box is not None:
            control.scroll_columns(-1 if wheel_h > 0 else 1)
            io.mouse_wheel_h = 0.0
            if io.key_shift:
                io.mouse_wheel = 0.0
        elif io.mouse_wheel:
            control.scroll(-int(io.mouse_wheel) * DataTable.WHEEL_ROWS or
                           (-DataTable.WHEEL_ROWS if io.mouse_wheel > 0 else DataTable.WHEEL_ROWS))
            io.mouse_wheel = 0.0
    else:
        control.hovered = None
        if io.mouse_clicked[0]:
            control.focused = False
            control.filter_focused = False
        # A click anywhere else ends the typing and keeps what was typed, as
        # Enter does; without it the cell stayed open, and uncommitted.
        if (io.mouse_clicked[0] or io.mouse_clicked[1]) and control.editing is not None:
            control.commit_edit()
    if io.mouse_down[0] and (control.bar.needed() or control._hbar_held
                             or control._row_press is not None):
        control.drag(px, py)
    if io.mouse_released[0]:
        control.release()
    if control.editing is not None or control.filter_focused:
        ctx.io.want_capture_keyboard = True
        ctx.io.want_text_input = True
        widgets.set_next_frame_want_capture_keyboard(True)
    events = list(io.key_events)
    if not events and (io.key or io.text):
        events = [(io.key, io.text, widgets._current_modifiers(io))]
    if events and (control.editing is not None or control.filter_focused or control.focused):
        consumed = False
        for k, txt, mods in events:
            if control.key(int(k), txt, mods):
                consumed = True
        if consumed:
            io.key_events.clear()
            io.key, io.text = 0, ""
    _column_picker(control, name)
    _choice_picker(control, name)
    from . import table_menu
    table_menu.draw(binding, name, hovered)
    # What can be seen of the table: a scrolled form keeps its filter and header in sight.
    control.visible_top = float(ctx.clip_rect[1])
    control.draw(ctx.p, *box)
    if hovered:
        tip, part = control.tooltip_at(px, py)
        if not tip and binding.options.get("description"):
            tip, part = tr(str(binding.options["description"])), "section"
        if tip:
            ctx.set_tooltip(tip, owner=(item_id, part))
            if isinstance(part, tuple) and part[0] in ("cell", "row"):
                callback = binding._lookup(str(binding.options.get("tooltip_plot_call", "")))
                if callable(callback):
                    ctx.tooltip_plot = callback(binding.record(part[1]))


def _choice_picker(control: DataTable, name: str) -> None:
    """Keep a selector cell's choices up while they are open; write the one picked."""
    from .. import overlays
    from ..i18n import tr
    from .menus import MenuItem, Popup

    if control.choice_at is not None:
        index, key, (x, y) = control.choice_at
        control.choice_at = None
        column = next((c for c in control.columns if c.key == key), None)
        if column is not None and column.choices:
            current = control.value(index, key)
            items = [MenuItem(tr(label), checked=value == current, checkable=False)
                     for value, label in column.choices]
            panel = Popup(items)
            # Long choice lists need the same searchable popup as a combo.
            panel.open_below((x, y, 0, 0), filter=column.filter_choices or len(items) >= 12)
            control.choice_panel, control._choice_cell = panel, (index, key)
    panel = control.choice_panel
    if panel is None:
        return

    def close() -> None:
        control.choice_panel = control._choice_cell = None

    def picked(item) -> None:
        cell = control._choice_cell
        position = next((i for i, row in enumerate(panel.entries) if row is item), None)
        column = next((c for c in control.columns if cell and c.key == cell[1]), None)
        if cell is not None and column is not None and position is not None and position < len(column.choices):
            control.pick_choice(cell[0], cell[1], column.choices[position][0])
        close()

    overlays.popup(("table-choices", name), panel, on_close=close, on_pick=picked)


def _column_picker(control: DataTable, name: str) -> None:
    """Keep the header's column list up while it is open; apply what is picked."""
    from .. import overlays
    from ..i18n import mark
    from .menus import MenuItem, Popup

    if control.picker_at is not None:
        keys = [c.key for c in control.columns if c.visible]
        items = [MenuItem(c.shown_title() or c.key, checked=c.key not in control.hidden, checkable=True)
                 for c in control.columns if c.visible]
        panel = Popup(items, title=mark("Columns", domain="emtk"))
        panel.open_at(*control.picker_at)
        control.picker_panel, control._picker_keys = panel, keys
        control.picker_at = None
    panel = control.picker_panel
    if panel is None:
        return

    def close() -> None:
        control.picker_panel = None

    def picked(item) -> None:
        index = next((i for i, row in enumerate(panel.entries) if row is item), None)
        if index is not None and index < len(control._picker_keys):
            key = control._picker_keys[index]
            control.set_column_hidden(key, key not in control.hidden)
        close()

    overlays.popup(("table-picker", name), panel, on_close=close, on_pick=picked)
