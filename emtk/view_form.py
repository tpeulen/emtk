"""``emtk.view_form`` -- an AutoForm ``view.json`` drawn as an immediate-mode form.

:mod:`emtk.widgets.view_spec` turns a view spec into rows of the retained
:class:`~emtk.widgets.settings_editor.SettingsEditor`: a searchable list of
settings, one per row, with a group selector and a description footer. That is
the right shape for a configuration panel and the wrong one for a *form* -- a
dialog whose fields sit label-beside-field, several to a line, with *Ok* and
*Cancel* under them, or a strip of controls under a plot. Those are what an
application declares in the same ``view.json`` dialect and needs drawn inside
its own windows, between its own plots.

So this module draws a spec **in place**, with ``im`` widgets, in the current
window:

.. code-block:: python

    spec = load_view_spec("remove_bleaching.view.json")
    state = FormState()
    ...
    im.begin("Remove Photo-bleaching", box)
    draw_form(spec, model, state)
    im.end()

It reads the same dialect AutoForm reads -- ``panel`` (``title``, ``n_col``,
``hidden_when``), ``value`` (``kind`` int/float/str, ``minimum``, ``maximum``,
``decimals``, ``style`` ``"slider"``/``"scientific"``, ``read_only``,
``call``, ``enter_call`` (a model method run with no argument when Enter is pressed in
the field -- after the commit, changed or not; a click elsewhere only commits: a login or
search box's "go"), ``live`` (a ``str`` field that commits every edit as it is typed, a
search-as-you-type box; the model debounces if it must); a slider with ``"field": false`` is the slider alone, its value
written on it, a double click to type one), ``choice`` (``options``, ``labels``, ``descriptions`` (a tooltip per radio option), ``descriptions_source`` /
``enabled_source`` (model methods: a tooltip per radio option, and which radio options can be picked -- the
others are greyed, their tooltip saying why), ``options_source``,
``style`` ``"radio"`` (inline) or ``"radio_list"`` (stacked), ``call``), ``toggle``, ``toggle_row``, ``button_row`` (a button's
``icon`` is drawn in front of its ``label``; ``label_source`` / ``role_source`` take the caption / role from
the model (a toggle); its ``role`` -- ``"primary"`` for the panel's one
main action, ``"success"``, ``"danger"`` for a destructive one -- colours it from the theme,
:data:`emtk.style.BUTTON_ROLES`),
``info``, ``progress`` (a bar over a fraction, indeterminate while it is
``None``), ``value`` of ``kind: "text"`` (a multi-line field, ``lines`` tall,
committed on a click elsewhere), every editable ``int``/``float`` ``value`` as a spin box (up/down
arrows at its right edge, and the wheel over it, step by ``step`` or by :func:`spin_step`;
``"spin": false`` opts out, a number beside a slider opts in with ``"spin": true``), and the two
table dialects -- ``table`` and ``custom``
``data_table`` (:mod:`emtk.widgets.data_table`), one full-width row each --
and no key of its own. A container with ``collapsible: true`` draws AutoForm's
fold -- a header line that opens and closes it, closed at first when it says
``collapsed: true`` -- and remembers the fold in :attr:`FormState.folds`. A
leaf's ``width`` fixes its control to that many pixels instead of sharing out
the line; the others share it by ``weight`` (a button row of ``weight`` 0 is
as wide as its labels), none narrower than ``min_width`` pixels or
``min_chars`` characters (a choice shows 12 by default). A line that cannot
give every control its minimum **wraps** -- at a leaf marked ``wrap_before``
if it has one -- and a button row too narrow for its labels wraps its
buttons, so a narrow window shows every control whole instead of clipping.
In a wide window its buttons stop growing at :data:`BUTTON_MAX_CHARS`; ``"stretch": true``
fills the row. A button and every other control can say ``enabled_when``: the name of an
attribute or method of the model, or a condition as ``hidden_when`` takes it.
A wrapped line starts under the first control, past its label, unless the
container says ``"wrap_indent": false`` (a toolbar). A ``value`` with ``elide: "start"`` shows the end of a long text (a path). A ``custom`` section whose ``key`` the host registered in
:attr:`FormState.custom` is drawn by the host's callback, full width, in its
place in the form -- a plot between two rows of fields. With a ``label`` it is a row of the
form: the caption stands with the captions of the fields, and the callback is given the
width that is left beside it.

In a theme that sets forms in columns (``form_columns``), a form with one field to a line sets
its short fields side by side: a number, a field with a ``width``, and a choice whose longest
option has at most 28 characters. The choice is as wide as that option needs, whichever is
chosen. One with a longer option keeps its line, and so do ``editable`` ones.

A ``value`` of ``kind: "date"``, ``"time"`` or ``"datetime"`` is a date field with a popup
calendar, an ``HH:MM:SS`` time field, or both on one row (:mod:`emtk.widgets.calendar`).
The model's attribute may hold a :mod:`datetime` object or its ISO 8601 string -- what it
held is what is written back -- and ``minimum`` / ``maximum`` are ISO strings in the spec
(``"2026-01-01"``, ``"08:00"``). ``seconds: false`` edits ``HH:MM`` only, ``first_weekday``
(0 = Monday) and ``week_numbers`` set up the calendar, ``date_format`` (a ``strftime``
format) is what the date field shows.

Two more of AutoForm's field types are drawn without the host's help: a
``value`` of ``kind: "color"`` (a ``"#rrggbb"`` string: a swatch that opens a
picker under the field, and the hex text beside it), and the ``custom``
``code_editor`` section (``target`` the text attribute; ``options``
``height``, ``read_only``, ``language``) -- an
:class:`emtk.widgets.text_editor.TextEditor` bound to the attribute, written
back on every edit.

Two things a form needs that the dialect
does not say are asked of the **model**, so the spec stays shared:

``model.enabled(name) -> bool``
    whether the field or action ``name`` is usable right now (an edit box that
    only counts while its checkbox is ticked, *Stop* only while running);
``model.bounds(name) -> (lo, hi)``
    limits that move at run time (a slider over however many series are
    loaded), overriding the spec's ``minimum``/``maximum``.

Typing follows the edit-box convention of the desktop toolkits a port comes
from: the text is edited freely and **committed** on Enter or when the pointer
goes down elsewhere, then parsed, clamped and written. A choice opens its list
itself, as an overlay over everything the frame drew (:mod:`emtk.overlays`):
below the field or flipped above it, as wide as its longest option, inside the
frame, scrolled when long, with the keyboard; a long one (or one whose section
says ``"filter": true``) has a filter field at its top that narrows it to what
is typed. The host draws and routes nothing for it.
"""
from __future__ import annotations

import itertools
import logging
import math
from collections.abc import Callable, Sequence
from functools import lru_cache
from typing import Any

from . import _spec
from . import im_core as _core
from . import im_widgets as _w
from . import overlays as _overlays
from . import style as _style
from .flags import InputTextFlags
from .i18n import tr
from .keys import KEY_DOWN, KEY_ESCAPE, KEY_UP

__all__ = ["FormState", "draw_form", "draw_sections", "find_section", "section_name",
           "EDIT_LISTENERS", "listen_to_edits",
           "format_value", "parse_value", "parse_colour_text", "spin_step", "icon_caption"]


#: Section types that hold other sections.
_CONTAINERS = frozenset({"panel", "group", "box", "tab", "tabs", "row", "column"})

#: The immediate-mode view dialect, declared beside its readers. Client schema
#: builders may union legacy dataclass fields with these keys, but must keep
#: type-specific keys scoped so misspellings do not become universally valid.
COMMON_KEYS = frozenset({
    "type", "_comment", "attr", "target", "key", "label", "title", "description",
    "visible", "hidden_when", "enabled_when", "width", "weight", "min_width", "min_chars",
    "wrap_before", "wrap_indent", "elide", "tooltip_source",
})
_CONTAINER_KEYS = frozenset({"sections", "n_col", "collapsible", "collapsed"})
_VALUE_KEYS = frozenset({
    "kind", "minimum", "maximum", "decimals", "step", "special_text", "suffix",
    "style", "read_only", "field", "spin", "placeholder", "lines", "call", "enter_call", "live",
    # kind date / time / datetime
    "seconds", "first_weekday", "week_numbers", "date_format",
})
TABLE_KEYS = frozenset({
    "source", "target", "columns_source", "columns", "selected_call", "selected_attr",
    "activated_call", "activated_cell_call", "edited_call", "delete_call", "context_call", "context_menu",
    "colour_source", "editable", "editable_call", "height", "expand", "stretch", "min_height",
    "expanded_attr", "highlight_attr", "muted_key", "link_key", "status", "column_picker", "tree_key", "filter",
    "tooltip_key", "tooltip_plot_call", "selection_note", "row_key", "min_column_width", "fit_columns", "fit_rows", "drag_call", "selection_attr", "sort",
    "selection", "placeholder",
})
SECTION_KEYS: dict[str, frozenset[str]] = {
    **{name: _CONTAINER_KEYS for name in _CONTAINERS},
    "value": _VALUE_KEYS,
    "choice": frozenset({"options", "choices", "options_source", "labels", "descriptions",
                         "descriptions_source", "enabled_source",
                         "style", "filter", "call", "editable", "placeholder"}),
    "toggle": frozenset({"call"}),
    "toggle_row": frozenset({"items"}),
    "button_row": frozenset({"buttons", "stretch"}),
    "progress": frozenset({"text_source"}),
    "info": frozenset({"source", "text", "is_markdown", "is_html", "tooltip_source", "wrap"}),
    "custom": frozenset({"source", "options", "height", "read_only", "stretch", "min_height"}),
    "table": TABLE_KEYS,
    "splitter": frozenset({"between", "attr"}),
}
VIEW_KEYS = frozenset({"sections", "title", "model", "n_col", "hidden_when", "visible"})
#: The keys of the entries that a section lists: the buttons of a ``button_row``, the ``items`` of a
#: ``toggle_row``, the columns of a table and the entries of its context menu.
ITEM_KEYS: dict[str, frozenset[str]] = {
    "buttons": frozenset({"_comment", "label", "action", "description", "role", "icon", "label_source", "role_source",
                          "hidden_when", "enabled_when"}),
    "items": frozenset({"_comment", "type", "attr", "target", "label", "description", "call", "enabled_when"}),
    "columns": frozenset({"_comment", "key", "title", "label", "units", "width", "min_width", "format", "fmt", "display", "range",
                          "tooltip", "description", "visible", "align", "editable", "shade", "background",
                          "collapse_order", "call", "choices", "filter_choices", "icon_key"}),
    "context_menu": frozenset({"_comment", "label", "call", "description", "enabled_when", "separator", "items_source"}),
}

#: JSON fields carrying authored user-facing text, including lists of labels or
#: tooltips. Choice options/choices are displayed when explicit labels are absent;
#: special_text is a numeric sentinel's displayed spelling. Binding identifiers
#: (attr, source, call, action, key) are deliberately not translation keys.
TEXT_KEYS = frozenset({
    "label", "title", "description", "text", "hint", "placeholder", "suffix",
    "tooltip", "units", "descriptions", "labels", "caption", "special_text",
    "options", "choices",
})
__all__ += ["COMMON_KEYS", "SECTION_KEYS", "ITEM_KEYS", "TABLE_KEYS", "VIEW_KEYS", "TEXT_KEYS", "unread_keys"]



#: Gives every :class:`FormState` its own id scope.
_FORM_SCOPES = itertools.count(1)


class FormState:
    """What a form remembers between frames.

    Attributes
    ----------
    buffers : dict
        Text being typed into a field, by field name, until it is committed.
    rects : dict
        Screen rectangle of every drawn field or action, by name -- what a
        guided tour spotlights and what a test clicks.
    on_used : callable or None
        ``on_used(name)`` after a field is committed or an action pressed.
    tables : dict
        The bound table of every table section drawn, by name (its ``source``),
        so its sort, filter, scroll and selection outlive the frame.
    folds : dict
        Whether each collapsible container is open, by title. Absent until the
        user folds it: the spec's ``collapsed`` decides until then.
    tabs : dict
        Selected page of each semantic tab bar, by its section path and identity.
    custom : dict
        ``key -> draw(section, model, state, width)`` for ``custom`` sections the
        host draws itself.
    """

    def __init__(self, on_used: Callable[[str], None] | None = None) -> None:
        #: The id scope of this form's widgets (see :func:`draw_sections`).
        self.scope = next(_FORM_SCOPES)
        self._depth = 0
        #: The label widths the panels being drawn have in common (:func:`_label_columns`).
        self._columns: dict = {}
        self.tables: dict[str, Any] = {}
        #: A splitter section's share of the first table (``between`` names -> 0..1), when its
        #: spec keeps none on the model.
        self.splits: dict[tuple, float] = {}
        self.folds: dict[str, bool] = {}
        self.tabs: dict[tuple, str] = {}
        self._tab_rects: dict[tuple, dict[str, tuple]] = {}
        self.custom: dict[str, Callable[[dict, Any, FormState, float], None]] = {}
        self.buffers: dict[str, str] = {}
        self.rects: dict[str, tuple] = {}
        self.on_used = on_used
        #: Colour fields whose picker is open, by name.
        self.pickers: set[str] = set()
        #: The text editor of every ``code_editor`` section, by name.
        self.editors: dict[str, Any] = {}
        #: The ``code_editor`` that has the keyboard, or ``None``.
        self.editor_focus: str | None = None
        #: Sliders without a field (``"field": false``) being typed into, by name.
        self.typing: set[str] = set()
        #: What each stretching non-table section measured of the rows after it.
        self.fills: dict[str, Any] = {}

    def used(self, name: str) -> None:
        """Report that the user used *name*."""
        if self.on_used is not None:
            self.on_used(name)


def section_name(section: dict) -> str:
    """The name a section is known by: its ``attr``, ``key`` or ``target``."""
    for key in ("attr", "key", "target"):
        value = section.get(key)
        if isinstance(value, str) and value:
            return value
    return ""


def find_section(spec: dict | Sequence, title: str) -> dict | None:
    """The first container whose ``title`` is *title*, searched depth first.

    Parameters
    ----------
    spec : dict or sequence
        A view spec, or a list of sections.
    title : str
        Panel title.

    Returns
    -------
    dict or None
    """
    sections = spec.get("sections", []) if isinstance(spec, dict) else spec
    for section in sections or ():
        if not isinstance(section, dict):
            continue
        if section.get("title") == title:
            return section
        found = find_section(section.get("sections") or [], title)
        if found is not None:
            return found
    return None


def unread_keys(spec: Any, extra: dict | None = None) -> list[str]:
    """Every key of a view spec that nothing reads, one line each; an empty list for a good spec.

    A form ignores a key it does not know, so a misspelt one, or one that is right in another
    place, does nothing and says nothing. Meant for the tests of an application.

    Parameters
    ----------
    spec : dict or list
        A view spec, or a list of sections.
    extra : dict, optional
        What the application itself reads: ``{section type or item list: keys}``, for example
        ``{"custom": {"palette"}, "columns": {"advanced"}}``; ``"*"`` for every section. A section
        type that is neither in :data:`SECTION_KEYS` nor here is reported as unknown.
    """
    import difflib  # noqa: PLC0415

    extra = {name: frozenset(keys) for name, keys in (extra or {}).items()}
    found: list[str] = []

    def report(where: str, key: str, known: frozenset) -> None:
        near = difflib.get_close_matches(key, known, n=1)
        found.append(f"{where}: nothing reads {key!r}" + (f"; is it {near[0]!r}?" if near else ""))

    def walk(sections: Any, path: str) -> None:
        for i, section in enumerate(sections or ()):
            if not isinstance(section, dict):
                continue
            kind = str(section.get("type", "")).lower()
            where = f"{path}[{i}] {kind or 'section'}"
            if kind == "data_table":
                kind = "table"
            if kind not in SECTION_KEYS and kind not in extra:
                found.append(f"{where}: unknown section type")
            else:
                known = COMMON_KEYS | SECTION_KEYS.get(kind, frozenset()) | extra.get(kind, frozenset()) | extra.get("*", frozenset())
                for key in section:
                    if key not in known:
                        report(where, key, known)
            options = section.get("options")                # a custom section's table keeps its columns there
            for part, prefix in ((section, where), (options if isinstance(options, dict) else {}, where + ".options")):
                for name, keys in ITEM_KEYS.items():
                    known = keys | extra.get(name, frozenset())
                    items = part.get(name)
                    for k, item in enumerate(items if isinstance(items, (list, tuple)) else ()):
                        for key in item if isinstance(item, dict) else ():
                            if key not in known:
                                report(f"{prefix}.{name}[{k}]", key, known)
            walk(section.get("sections"), where + ".sections")

    if isinstance(spec, dict):
        known = VIEW_KEYS | {"_comment"} | extra.get("view", frozenset())
        for key in spec:
            if key not in known:
                report("view", key, known)
        walk(spec.get("sections"), "sections")
    else:
        walk(spec, "sections")
    return found


def _suffix(section: dict) -> str:
    """A number's ``suffix`` in the active language, set off from it as the spec has it."""
    text = str(section.get("suffix") or "")
    shown = tr(text)
    if shown == text:
        return text
    lead, trail = len(text) - len(text.lstrip()), len(text) - len(text.rstrip())
    return text[:lead] + shown.strip() + text[len(text) - trail:]


def format_value(value: Any, section: dict) -> str:
    """How a ``value`` section shows its number.

    ``decimals`` fixes the digits; ``style: "scientific"`` writes an exponent;
    neither gives the shortest faithful spelling (``0.05``, ``100``). A
    ``suffix`` (AutoForm's, ``" fps"``) is written after a number. A
    ``special_text`` stands for the ``minimum`` (a spin box's special value
    text: ``-1`` reads "All cores", ``0`` "Auto"), and typing it sets it.

    Parameters
    ----------
    value : object
        The model's value.
    section : dict
        The section.

    Returns
    -------
    str
    """
    kind = str(section.get("kind", "str")).lower()
    if value is None:
        return ""
    if kind in _TEMPORAL_KINDS:
        parsed = _temporal(value, kind)
        if parsed is None:
            return ""
        if kind == "date":
            return parsed.isoformat()
        return parsed.isoformat(timespec="seconds" if section.get("seconds", True) else "minutes")
    special = section.get("special_text")
    if special and kind in ("int", "float") and section.get("minimum") is not None:
        try:
            if float(value) == float(section["minimum"]):
                return tr(str(special))
        except (TypeError, ValueError):
            pass
    suffix = _suffix(section) if kind in ("int", "float") else ""
    return _format_number(value, section, kind) + suffix


def _format_number(value: Any, section: dict, kind: str) -> str:
    if kind == "int":
        try:
            return str(int(round(float(value))))
        except (TypeError, ValueError):
            return str(value)
    if kind == "float":
        try:
            number = float(value)
        except (TypeError, ValueError):
            return str(value)
        decimals = section.get("decimals")
        if str(section.get("style", "")).lower() == "scientific":
            return f"{number:.{int(decimals if decimals is not None else 1)}e}"
        if decimals is not None:
            return f"{number:.{int(decimals)}f}"
        return f"{number:g}"
    return str(value)


def parse_value(text: str, section: dict, bounds: tuple | None = None) -> Any:
    """Parse and clamp what was typed into a ``value`` section.

    Parameters
    ----------
    text : str
        Field contents.
    section : dict
        The section.
    bounds : tuple, optional
        Run-time ``(lo, hi)``; the spec's ``minimum``/``maximum`` otherwise.

    Returns
    -------
    object
        The value, or ``None`` when it does not parse -- a typo leaves the
        model as it was rather than writing zero into it.
    """
    kind = str(section.get("kind", "str")).lower()
    if kind in ("color", "colour"):
        return parse_colour_text(text)
    if kind in _TEMPORAL_KINDS:
        parsed = _temporal(text, kind)
        if parsed is None:
            return None
        lo, hi = bounds if bounds is not None else (section.get("minimum"), section.get("maximum"))
        lo, hi = _temporal(lo, kind), _temporal(hi, kind)
        if lo is not None and parsed < lo:
            parsed = lo
        if hi is not None and parsed > hi:
            parsed = hi
        return parsed
    if kind not in ("int", "float"):
        return text
    text = str(text).strip()
    special = str(section.get("special_text") or "").strip()
    # The shown spelling is the translated one; the source spelling still parses.
    if special and text.lower() in (special.lower(), tr(special).lower()) \
            and section.get("minimum") is not None:
        lo = section["minimum"] if bounds is None or bounds[0] is None else bounds[0]
        return int(round(float(lo))) if kind == "int" else float(lo)
    for suffix in (_suffix(section).strip(), str(section.get("suffix") or "").strip()):
        if suffix and text.endswith(suffix):
            text = text[:-len(suffix)].strip()
            break
    try:
        number = float(text)
    except ValueError:
        return None
    if not math.isfinite(number):
        return None
    lo, hi = bounds if bounds is not None else (section.get("minimum"), section.get("maximum"))
    if lo is not None:
        number = max(number, float(lo))
    if hi is not None:
        number = min(number, float(hi))
    return int(round(number)) if kind == "int" else number


#: ``value`` kinds drawn by :mod:`emtk.widgets.calendar`.
_TEMPORAL_KINDS = ("date", "time", "datetime")


def _temporal(value: Any, kind: str):
    """*value* (an object or its ISO 8601 text) as the ``datetime`` type *kind* names; ``None`` if not one."""
    import datetime as _dt  # noqa: PLC0415

    if value is None or value == "":
        return None
    try:
        if kind == "date":
            if isinstance(value, _dt.datetime):
                return value.date()
            if isinstance(value, _dt.date):
                return value
            from .widgets.calendar import parse_date  # noqa: PLC0415

            return parse_date(str(value))
        if kind == "time":
            if isinstance(value, _dt.datetime):
                return value.time()
            if isinstance(value, _dt.time):
                return value
            return _dt.time.fromisoformat(str(value).strip())
        if isinstance(value, _dt.datetime):
            return value
        if isinstance(value, _dt.date):
            return _dt.datetime.combine(value, _dt.time())
        return _dt.datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None


def parse_colour_text(text: Any) -> str | None:
    """``"#abc"``, ``"aabbcc"`` or ``"#AABBCC"`` as ``"#aabbcc"``; ``None`` if not a colour."""
    value = str(text or "").strip().lstrip("#").lower()
    if len(value) == 3:
        value = "".join(c * 2 for c in value)
    if len(value) not in (6, 8) or any(c not in "0123456789abcdef" for c in value):
        return None
    return "#" + value[:6]


def _rgb(text: Any) -> tuple:
    value = parse_colour_text(text) or "#000000"
    return tuple(int(value[i:i + 2], 16) for i in (1, 3, 5))


def _hidden(section: dict, model: Any) -> bool:
    """AutoForm's ``hidden_when`` / ``visible`` on a section."""
    if section.get("visible") is False:
        return True
    cond = section.get("hidden_when")
    if not cond:
        return False
    if not isinstance(cond, dict):
        raise _spec.fail(section, "hidden_when", 'a condition like {"attr": "mode", "equals": "manual"}')
    return _holds(cond, model)


def _columns_of(section: dict) -> int:
    """``n_col``: how many fields stand side by side."""
    return max(1, int(min(_spec.number(section, "n_col", 1), 1000)))


def _holds(cond: dict, model: Any) -> bool:
    """Whether the condition ``{"target", "attr", "equals" | "not_equals"}`` is true now."""
    try:
        owner = getattr(model, cond["target"]) if cond.get("target") else model
        value = getattr(owner, cond["attr"])
    except (AttributeError, KeyError):
        return False
    if "equals" in cond:
        return str(value).lower() == str(cond["equals"]).lower()
    if "not_equals" in cond:
        return str(value).lower() != str(cond["not_equals"]).lower()
    return False


@lru_cache(maxsize=256)
def _say_once(message: str) -> None:
    """A mistake in a spec, once: a form is drawn sixty times a second."""
    logging.getLogger("emtk").warning(message)


def _enabled(model: Any, name: str, spec: dict | None = None) -> bool:
    """Whether the control *name* may be used: the model's ``enabled(name)``, and the
    ``enabled_when`` of its entry in the *spec*, both when both are there.

    ``enabled_when`` is what a table menu takes too, the name of an attribute or a method of the
    model, or the condition of ``hidden_when``: ``{"attr": "mode", "equals": "auto"}``.
    """
    gate = spec.get("enabled_when") if spec else None
    if gate:
        try:
            value = _holds(gate, model) if isinstance(gate, dict) else getattr(model, str(gate))
            if not (value() if callable(value) else value):
                return False
        except Exception as exc:  # noqa: BLE001 - a bad condition must not blank the form
            _say_once(f"{type(model).__name__}: enabled_when {gate!r} of {name!r} cannot be read ({exc!r}); "
                      "the control stays usable")
    hook = getattr(model, "enabled", None)
    if callable(hook) and name:
        try:
            return bool(hook(name))
        except Exception:  # noqa: BLE001 - a bad hook must not blank the form
            return True
    return True


def _bounds(model: Any, section: dict) -> tuple:
    hook = getattr(model, "bounds", None)
    if callable(hook):
        try:
            got = hook(section_name(section))
        except Exception:  # noqa: BLE001
            got = None
        if got is not None:
            return tuple(got)
    return (section.get("minimum"), section.get("maximum"))


def _options(section: dict, model: Any) -> tuple[list, list[str]]:
    """``(values, labels)`` of a choice; labels default to the values."""
    values = section.get("options") or section.get("choices")
    if values and (isinstance(values, (str, bytes)) or not hasattr(values, "__iter__")):
        raise _spec.fail(section, "options" if section.get("options") else "choices", "a list")
    if not values and section.get("options_source"):
        produced = getattr(model, section["options_source"], None)
        if callable(produced):
            produced = produced()
        values = list(produced or [])
    values = list(values or [])
    if values and all(isinstance(v, (list, tuple)) and len(v) == 2 for v in values):
        return [v[0] for v in values], [tr(str(v[1])) for v in values]
    labels = section.get("labels") or [str(v) for v in values]
    if not isinstance(labels, (list, tuple)):
        raise _spec.fail(section, "labels", "a list of texts, one for each choice")
    labels = [*labels[:len(values)], *(str(v) for v in values[len(labels):])]
    return values, [tr(str(label)) for label in labels]


#: Callables told of every value a form writes, as ``listener(model, attr, value)``: a host that
#: computes on a copy of the model (a background job) replays what the user typed meanwhile, so
#: the copy merged back does not undo it. Add and remove with :func:`listen_to_edits`.
EDIT_LISTENERS: list = []


def listen_to_edits(listener, active: bool = True) -> None:
    """Add (``active``) or remove *listener* from :data:`EDIT_LISTENERS`."""
    if active and listener not in EDIT_LISTENERS:
        EDIT_LISTENERS.append(listener)
    elif not active and listener in EDIT_LISTENERS:
        EDIT_LISTENERS.remove(listener)


def _edited(model: Any, attr: str, value: Any) -> None:
    for listener in list(EDIT_LISTENERS):
        listener(model, attr, value)


def _commit(model: Any, section: dict, value: Any, state: FormState) -> None:
    """Write a value the way AutoForm does: ``setattr`` then the ``call``."""
    attr = section.get("attr")
    if attr:
        setattr(model, attr, value)
        _edited(model, attr, value)
    call = section.get("call")
    if call:
        fn = getattr(model, call, None)
        if callable(fn):
            fn(value)
    state.used(section_name(section) or str(call))


def _label(text: str, width: float = 0.0) -> None:
    """A label centred on a field row, reserving at least *width*."""
    x, y = _w.get_cursor_screen_pos()
    tw, th = _w.calc_text_size(text)[:2]
    fh = _core.get_frame_height()
    if text:
        colour = _w._label_ink(_core.get_current_context())
        _core.get_window_draw_list().add_text((x, y + max(0.0, (fh - th) / 2.0)),
                                              colour, text)
    _w.dummy(max(width, tw), fh)


def _id(label: str, name: str) -> str:
    """``label##name``, safe for a label ending in ``#``.

    ``"log #" + "##" + name`` would read as ``###`` -- ImGui's "replace the
    id" marker -- and show "log ". A trailing space keeps the two apart.
    """
    label = str(label)
    if label.endswith("#"):
        label += " "
    return f"{label}##{name}"


def _remember(state: FormState, name: str) -> None:
    rect = _core.get_current_context().get_item_rect()
    if name and rect is not None:
        state.rects[name] = tuple(rect)


def _tooltip(section: dict) -> None:
    description = section.get("description")
    if description:
        _w.set_item_tooltip(str(description))


def _commit_value_buffer(section: dict, model: Any, state: FormState,
                         shown_value: str, bounds: tuple) -> None:
    """Finish a value edit using its normal parsing and callback contract."""
    name = section_name(section)
    if name not in state.buffers:
        return
    typed = state.buffers.pop(name)
    if typed != shown_value:
        parsed = parse_value(typed, section, bounds)
        if parsed is not None:
            _commit(model, section, parsed, state)


def _has_stepper(section: dict) -> bool:
    """Whether a ``value`` section shows arrows at its right edge (and the wheel steps it).

    Every editable number does unless the spec says ``"spin": false``; a number beside a slider
    opts in with ``"spin": true``.
    """
    wants = section.get("spin")
    style = str(section.get("style", "")).lower()
    return (str(section.get("kind", "str")).lower() in ("int", "float")
            and not section.get("read_only") and wants is not False
            and style not in ("edit", "plain")  # an explicit plain edit field stays one
            and (style == "spin" or bool(wants) or style != "slider"))


def _draw_value(section: dict, model: Any, state: FormState, width: float) -> None:
    name = section_name(section)
    value = getattr(model, section.get("attr", ""), None) if section.get("attr") else None
    shown_value = format_value(value, section)
    bounds = _bounds(model, section)
    read_only = bool(section.get("read_only"))
    slider = str(section.get("style", "")).lower() == "slider"
    kind = str(section.get("kind", "str")).lower()

    if slider and section.get("field") is False and kind in ("int", "float"):
        _draw_bare_slider(section, model, state, width, value, bounds)
        return
    if kind == "text":
        _draw_text_block(section, model, state, width, shown_value, read_only)
        return
    if kind in _TEMPORAL_KINDS:
        _draw_temporal(section, model, state, width, value, bounds, read_only, kind)
        return
    colour = kind in ("color", "colour")
    field_w = width
    if slider:
        field_w = max(40.0, min(90.0, 0.12 * width))
        special = section.get("special_text")
        if special:
            # Room for the sentinel's spelling in the active language.
            # (plus a frame height: the field's caret and inner margin)
            need = _w.calc_text_size(tr(str(special)))[0] \
                + 2.0 * _core.get_style().frame_padding[0] + _core.get_frame_height()
            field_w = min(max(field_w, need), 0.5 * width)
    if colour:
        swatch = _core.get_frame_height() * 1.6
        if _w.color_button(f"##{name}.swatch", (*_rgb(value), 255), 0,
                           (swatch, _core.get_frame_height())) and not read_only:
            state.pickers.symmetric_difference_update({name})
        _remember(state, f"{name}.swatch")
        _tooltip(section)
        _w.same_line()
        field_w = max(width - swatch - _gap_beside(6.0), 24.0)
    spin = _has_stepper(section)
    stepper_w = _core.get_frame_height() * 0.6 if spin else 0.0
    shown = state.buffers.get(name, shown_value)
    _w.set_next_item_width(max(field_w - stepper_w, 16.0))
    flags = InputTextFlags.ENTER_RETURNS_TRUE | (InputTextFlags.READ_ONLY if read_only else 0)
    if kind in ("int", "float"):
        # A number is replaced, not extended, as ImGui's InputScalar does.
        flags |= InputTextFlags.AUTO_SELECT_ALL
    if kind == "password":
        # A spec that says ``kind: "password"`` gets a masked field: the text is never drawn.
        flags |= InputTextFlags.PASSWORD
    # read-only: shown dimmed, as the date and text-block fields are, so it reads as a value the
    # form reports rather than one to edit
    _w.begin_disabled(read_only)
    entered, text = _w.input_text(f"##{name}", shown, str(section.get("placeholder", "")), flags,
                                  elide_start=str(section.get("elide", "")).lower() == "start")
    _w.end_disabled()
    _remember(state, f"{name}.edit" if slider else name)
    _tooltip(section)
    if kind in ("int", "float") and not read_only and value is not None:
        # Up/Down steps the focused number field, as the spinbox widgets do: the
        # value commits at once and the key never reaches the text caret.
        _ctx = _core.get_current_context()
        item_id = _ctx.get_id(f"##{name}")
        has_keyboard = (_ctx.state(("focus",)).get("id") == item_id
                        or _ctx.is_nav_focused(item_id))
        if value is not None and has_keyboard and _ctx.io.key in (KEY_UP, KEY_DOWN):
            key = _ctx.io.key
            stepped = parse_value(
                format_value(float(value) + (1 if key == KEY_UP else -1)
                             * spin_step(value, section), section),
                section, bounds,
            )
            _ctx.io.key = 0
            _ctx.io.key_events[:] = [event for event in _ctx.io.key_events
                                     if event[0] != key]
            _ctx.request_frame()
            if stepped is not None and stepped != value:
                state.buffers.pop(name, None)
                _commit(model, section, stepped, state)
            return
    if spin:
        field_hovered = _w.is_item_hovered()
        delta = _stepper(name, stepper_w)
        _remember(state, f"{name}.stepper")
        wheel = _core.get_io().mouse_wheel
        focused = (
            value is not None
            and _core.get_current_context().state(("focus",)).get("id")
            == _core.get_current_context().get_id(f"##{name}")
        )
        if not delta and wheel and (field_hovered or _w.is_item_hovered() or focused):
            # One step a notch, as a spin box does: the frame loop spends the wheel once, so
            # three notches delivered before a frame are three steps in that frame. A
            # fractional (trackpad) remainder still counts as one step in its direction.
            # The *focused* field steps wherever the pointer is -- WheelFocus, as the
            # spin boxes the desktop shell ships: click a number, wheel anywhere.
            delta = int(wheel) or (1 if wheel > 0 else -1)
        if delta and value is not None:
            state.buffers.pop(name, None)
            stepped = parse_value(format_value(float(value) + delta * spin_step(value, section),
                                               section), section, bounds)
            if stepped is not None and stepped != value:
                _commit(model, section, stepped, state)
            return
    text = text.replace("\r", "").replace("\n", "")
    if text != shown:
        state.buffers[name] = text
        if section.get("live") and not read_only and kind in ("str", "password"):
            # A live field (a search box) commits every edit, not only on Enter.
            _commit_value_buffer(section, model, state, shown_value, bounds)
    io = _core.get_io()
    clicked_away = io.mouse_clicked[0] and not _w.is_item_hovered()
    if io.key == KEY_ESCAPE:
        state.buffers.pop(name, None)
    elif name in state.buffers and (entered or clicked_away):
        _commit_value_buffer(section, model, state, shown_value, bounds)
    if entered and not read_only and section.get("enter_call"):
        # Enter in the field is the form's "go" (a login box, a search box): run the action
        # after the commit, whether or not the text changed. A click elsewhere only commits.
        fn = getattr(model, str(section["enter_call"]), None)
        if callable(fn):
            fn()
            state.used(name)

    if colour and name in state.pickers:
        changed, rgb = _w.color_picker3(f"##{name}.picker", _rgb(value))
        _remember(state, f"{name}.picker")
        if changed and not read_only:
            picked = "#%02x%02x%02x" % tuple(int(c) for c in rgb[:3])
            if picked != parse_colour_text(value):
                _commit(model, section, picked, state)

    if slider and kind in ("int", "float"):
        lo, hi = bounds
        lo = 0.0 if lo is None else float(lo)
        hi = lo if hi is None else max(float(hi), lo)
        _w.same_line()
        _w.set_next_item_width(max(width - field_w - _gap_beside(8.0), 16.0))
        current = value if value is not None else lo
        if kind == "int":
            changed, new = _w.slider_int(f"##{name}.slider", int(current), int(lo), int(hi))
        else:
            changed, new = _w.slider_float(f"##{name}.slider", float(current), lo, hi)
        _remember(state, f"{name}.slider")
        _tooltip(section)
        if changed and new != current and not read_only:
            _commit(model, section, new, state)


def _draw_temporal(section: dict, model: Any, state: FormState, width: float, value: Any,
                   bounds: tuple, read_only: bool, kind: str) -> None:
    """A ``value`` of ``kind`` date / time / datetime: :mod:`emtk.widgets.calendar`'s fields.

    What the model holds decides what is written back: an ISO string stays a
    string (a model loaded from JSON), a :mod:`datetime` object stays one.
    """
    from .widgets import calendar as _calendar  # noqa: PLC0415

    name = section_name(section)
    current = _temporal(value, kind)
    lo, hi = (_temporal(bound, kind) for bound in bounds)
    seconds = bool(section.get("seconds", True))
    first = int(_spec.number(section, "first_weekday"))
    if read_only:
        _w.begin_disabled(True)
    _w.set_next_item_width(width)
    if kind == "date":
        changed, new = _calendar.date_input(f"##{name}", current, lo, hi, section.get("date_format"),
                                            first, bool(section.get("week_numbers")))
    elif kind == "time":
        changed, new = _calendar.time_input(f"##{name}", current, seconds, lo, hi)
    else:
        changed, new = _calendar.datetime_input(f"##{name}", current, lo, hi, seconds,
                                                section.get("date_format"), first)
    if read_only:
        _w.end_disabled()
    _remember(state, name)
    _tooltip(section)
    if changed and not read_only and new is not None:
        if isinstance(value, str):
            new = format_value(new, section)
        _commit(model, section, new, state)


def _draw_text_block(section: dict, model: Any, state: FormState, width: float,
                     shown_value: str, read_only: bool) -> None:
    """A ``value`` of ``kind: "text"``: AutoForm's multi-line text field.

    ``lines`` (default 3) sets its height. What is typed is kept in
    :attr:`FormState.buffers` and written to the model when the pointer goes
    down elsewhere -- the single-line fields' click-away commit; a newline is
    text here, not a commit. ``read_only`` shows the text without editing.
    """
    name = section_name(section)
    lines = max(1, int(min(_spec.number(section, "lines", 3), 1000)))
    height = _core.get_text_line_height() * lines + 2.0 * _core.get_style().frame_padding[1]
    shown = state.buffers.get(name, shown_value)
    _w.begin_disabled(read_only)
    changed, text = _w.input_text_multiline(f"##{name}", shown, (max(width, 30.0), height))
    _w.end_disabled()
    _remember(state, name)
    _tooltip(section)
    if changed and not read_only:
        state.buffers[name] = text
    io = _core.get_io()
    if name in state.buffers and io.mouse_clicked[0] and not _w.is_item_hovered(True):
        typed = state.buffers.pop(name)
        if typed != shown_value:
            _commit(model, section, typed, state)


def _slider_format(section: dict, kind: str) -> str:
    """The printf format a slider writes its value with: the field's spelling."""
    suffix = _suffix(section).replace("%", "%%")
    if kind == "int":
        return "%d" + suffix
    decimals = section.get("decimals")
    return ("%%.%df" % int(decimals) if decimals is not None else "%g") + suffix


def _gap_beside(classic: float) -> float:
    """The gap between the two parts of a field (a number and its slider, a colour and its text), so
    that they end where the other fields end. Classic themes leave *classic* pixels."""
    return _core.get_style().item_spacing[0] if _style.METRICS["form_columns"] > 1 else classic


def _draw_bare_slider(section: dict, model: Any, state: FormState, width: float,
                      value: Any, bounds: tuple) -> None:
    """A slider with no field beside it (``"field": false``): one control.

    The slider writes its value (and ``suffix``) on itself, so a field showing
    the same number is not needed; a **double click** turns it into a field for
    typing an exact value, committed on Enter or a click elsewhere (Escape
    leaves it as it was). Its rectangle is ``<name>.slider``, and
    ``<name>.edit`` while it is typed into.
    """
    name = section_name(section)
    kind = str(section.get("kind", "int")).lower()
    read_only = bool(section.get("read_only"))
    io = _core.get_io()
    if name in state.typing and not read_only:
        first = name not in state.buffers
        typed = state.buffers.setdefault(name, "")
        if first:
            _w.set_keyboard_focus_here()
        _w.set_next_item_width(width)
        entered, text = _w.input_text(f"##{name}.typed", typed, format_value(value, section),
                                      InputTextFlags.ENTER_RETURNS_TRUE)
        _remember(state, f"{name}.edit")
        _tooltip(section)
        state.buffers[name] = text.replace("\r", "").replace("\n", "")
        away = io.mouse_clicked[0] and not _w.is_item_hovered() and not first
        if io.key == KEY_ESCAPE:
            state.typing.discard(name)
            state.buffers.pop(name, None)
        elif entered or away:
            state.typing.discard(name)
            parsed = parse_value(state.buffers.pop(name), section, bounds)
            if parsed is not None and parsed != value:
                _commit(model, section, parsed, state)
        return
    lo, hi = bounds
    lo = 0.0 if lo is None else float(lo)
    hi = lo if hi is None else max(float(hi), lo)
    current = value if value is not None else lo
    fmt = _slider_format(section, kind)
    _w.set_next_item_width(max(width, 16.0))
    if kind == "int":
        changed, new = _w.slider_int(f"##{name}.slider", int(current), int(lo), int(hi), fmt)
    else:
        changed, new = _w.slider_float(f"##{name}.slider", float(current), lo, hi, fmt)
    _remember(state, f"{name}.slider")
    _tooltip(section)
    if read_only:
        return
    if _w.is_item_hovered() and io.mouse_double_clicked[0]:
        state.typing.add(name)
        state.buffers.pop(name, None)
        return
    if changed and new != current:
        _commit(model, section, new, state)


def spin_step(value: Any, section: dict) -> float:
    """How far one click of a spin box's arrows moves *value*.

    The section's ``step`` when it names one; otherwise pyqtgraph's SpinBox
    decimal stepping (:func:`emtk.im_widgets.spin_step_by`): the size of one
    up-step from *value* -- a hundredth of its own magnitude for a float
    (``6`` steps by ``0.01``, ``0.05`` by ``0.0005``), a whole ``1`` for an
    ``int``. A step that is always visible in the number and never jumps it
    past its own scale.
    """
    from .im_widgets import spin_step_by

    step = section.get("step")
    if step:
        return float(step)
    return float(spin_step_by(
        value, 1,
        integer=str(section.get("kind", "")).lower() == "int",
    )) - float(value or 0.0)


def _stepper(name: str, width: float) -> int:
    """The up/down arrows of a spin box, stacked at the field's right edge.

    Returns ``+1`` or ``-1`` on the frame an arrow is clicked, else ``0``.
    """
    ctx = _core.get_current_context()
    _w.same_line(0.0, 0.0)
    height = _core.get_frame_height()
    box = ctx.layout.row(height=height, width=width)
    x, y, w, h = box
    delta = hot = down = 0
    for sign, top in ((1, y), (-1, y + h / 2.0)):
        half = (x, top, w, h / 2.0)
        hovered, held, pressed = ctx.button_behavior(half, ctx.get_id(f"##{name}.step{sign}"))
        hot = sign if hovered else hot
        down = sign if held else down
        delta = sign if pressed else delta
    _w._paint_field(ctx, box)
    _w._stepper_arrows(ctx, box, hot, down)
    ctx._last_item = box
    ctx._last_id = ctx.get_id(f"##{name}.stepper")
    return delta


def _model_list(model: Any, source: Any) -> list | None:
    """What the model method (or attribute) *source* gives, as a list; ``None`` without one."""
    if not source:
        return None
    produced = getattr(model, str(source), None)
    try:
        produced = produced() if callable(produced) else produced
    except Exception:  # noqa: BLE001 - a bad hook must not blank the form
        return None
    return list(produced) if produced is not None else None


def _draw_choice(section: dict, model: Any, state: FormState, width: float) -> None:
    name = section_name(section)
    values, labels = _options(section, model)
    current = getattr(model, section.get("attr", ""), None) if section.get("attr") else None
    # A value that is none of the options (a device a settings file names that is not
    # attached, say): the combo shows the first option, and picking that one must commit --
    # else what is shown can never become what is set.
    matched = next((i for i, v in enumerate(values) if str(v) == str(current)), None)
    index = 0 if matched is None else matched
    style = str(section.get("style", "")).lower()
    if style in ("radio", "radio_list"):
        # "radio" puts the buttons on one line (AutoForm's inline radios);
        # "radio_list" stacks them, one per line, for options that are sentences.
        # ``enabled_source``: a model method giving one bool per option -- an option whose
        # input is missing is greyed (its tooltip, from ``descriptions_source``, says why).
        enabled = _model_list(model, section.get("enabled_source"))
        notes = _model_list(model, section.get("descriptions_source"))
        if notes is None:
            notes = section.get("descriptions") or ()
        # One group: a stacked option starts under the first one, in the field column,
        # not under the label.
        _w.begin_group()
        for i, label in enumerate(labels):
            if i and style == "radio":
                _w.same_line()
            off = enabled is not None and i < len(enabled) and not enabled[i]
            if off:
                _w.begin_disabled(True)
            if _w.radio_button(_id(label, f"{name}{i}"), i == matched) and i != matched and not off:
                _commit(model, section, values[i], state)
            if off:
                _w.end_disabled()
            # ``descriptions``: one tooltip per option, beside ``options``/``labels``.
            if i < len(notes) and notes[i]:
                _w.set_item_tooltip(str(notes[i]))
            else:
                _tooltip(section)
            _remember(state, f"{name}.{i}")
        _w.end_group()
        _remember(state, name)
        return
    ctx = _core.get_current_context()
    key = (ctx.get_id(f"##choice-{name}"), id(state))
    if section.get("editable"):
        _draw_editable_choice(section, model, state, width, key, values, labels, current)
        return
    picked = _overlays.take_choice(key)
    if picked is not None and 0 <= picked < len(values) and picked != matched:
        _commit(model, section, values[picked], state)
        index = picked
    caption = labels[index] if labels else ""
    clicked = _combo_field(f"##choice-{name}", caption, width)
    field = tuple(ctx.get_item_rect())
    _overlays.combo_list(key, list(labels), index, below=field if clicked else None,
                         filter=section.get("filter"))
    _remember(state, name)
    _tooltip(section)



def _draw_editable_choice(section: dict, model: Any, state: FormState, width: float, key: Any,
                          values: Sequence, labels: Sequence[str], current: Any) -> None:
    """A ``choice`` with ``editable: true``: a text field with the options under an arrow.

    Qt's editable QComboBox: the options are suggestions, not a fence -- a
    licence identifier the list lacks is typed in. The text commits as a
    ``value`` does (Enter or a click elsewhere); a row picked from the list
    commits at once and replaces what was being typed.
    """
    name = section_name(section)
    picked = _overlays.take_choice(key)
    if picked is not None and 0 <= picked < len(values):
        state.buffers.pop(name, None)
        if str(values[picked]) != str(current):
            _commit(model, section, values[picked], state)
    arrow_w = _core.get_frame_height()
    field = dict(section, type="value", kind="str")
    field.pop("editable", None)
    _draw_value(field, model, state, max(width - arrow_w, 16.0))
    text_rect = state.rects.get(name)
    _w.same_line(spacing=0.0)
    clicked = _combo_field(f"##choice-{name}.arrow", "", arrow_w)
    _remember(state, f"{name}.arrow")
    _tooltip(section)
    below = None
    if clicked:
        arrow = tuple(ctx_rect) if (ctx_rect := _core.get_current_context().get_item_rect()) else None
        if text_rect and arrow:
            below = (text_rect[0], text_rect[1], arrow[0] + arrow[2] - text_rect[0], text_rect[3])
        else:
            below = arrow
    index = next((i for i, v in enumerate(values) if str(v) == str(current)), -1)
    _overlays.combo_list(key, list(labels), index, below=below, filter=section.get("filter"))

def _fit_text(text: str, room: float) -> str:
    """*text*, or as much of it as fits in *room* logical px, with an ellipsis for the rest."""
    return _style.elide(lambda t: _w.calc_text_size(t)[0], text, room)


def _combo_field(item_id: str, caption: str, width: float) -> bool:
    """A closed combo box: the current choice left-aligned, a down arrow at the
    right, as a desktop toolkit draws one. True on the click that opens it."""
    ctx = _core.get_current_context()
    height = _core.get_frame_height()
    box = ctx.layout.row(height=height, width=width)
    hovered, _held, pressed = ctx.button_behavior(box, ctx.get_id(item_id))
    x, y, w, h = box
    draw = _core.get_window_draw_list()
    style = ctx.style
    _w._paint_field(ctx, box, ctx.get_id(item_id), hovered)
    arrow = max(h * 0.4, 4.0)
    ax = x + w - style.frame_padding[0] - arrow
    # room ends a padding short of the arrow: a glyph cut flush against it
    # reads as part of the arrow ("rati▾")
    room = max(ax - 2.0 - (x + style.frame_padding[0]), 1.0)
    # no caption (an editable choice's arrow): nothing to fit, so no lone "…"
    shown = _fit_text(caption, room) if caption else ""
    if shown:
        th = _w.calc_text_size(shown)[1]
        draw.push_clip_rect((x, y), (ax, y + h))
        draw.add_text((x + style.frame_padding[0], y + (h - th) / 2.0),
                      _w._col(_core.Col.TEXT), shown)
        draw.pop_clip_rect()
    if hovered and shown != caption:
        _w.set_tooltip(caption)
    _w._arrow(ctx, ax + arrow * 0.5, y + h * 0.5, arrow * 0.5, _w.Dir.DOWN, _w._col(_core.Col.TEXT))
    return pressed


def _section_title(title: str) -> None:
    """The title of a group of fields: the caption and a rule to the end of the line.

    As a line of text alone it could not be told from the caption of a field.
    """
    ctx = _core.get_current_context()
    if _w.calc_text_size(title)[0] < ctx.layout.avail()[0] - 8.0:
        _w.separator_text(title)
    else:
        _w.text_wrapped(title)


def _draw_toggle(section: dict, model: Any, state: FormState, label: str) -> None:
    name = section_name(section)
    value = bool(getattr(model, section.get("attr", ""), False)) if section.get("attr") else False
    changed, new = _w.checkbox(_id(label, name), value)
    _remember(state, name)
    _tooltip(section)
    if changed:
        _commit(model, section, bool(new), state)


def icon_caption(icon: str, text: str) -> str:
    """*text* with the pictogram *icon* set clear in front of it (``"❓  Help"``).

    A colour pictogram is drawn as an image one line high
    (:func:`emtk.icons.draw_caption`), so it takes two spaces to stand clear of
    the word; a plain geometric glyph (the ▶ of a run button, U+25A0–U+25FF)
    one. Presentation modifiers (``"▶️"`` is U+25B6 then U+FE0F) are dropped:
    the atlas has no cell for them and would draw a missing-glyph box. An empty
    *icon* leaves *text* as it is.
    """
    icon = _w.icon_text(icon)
    if not icon:
        return str(text)
    gap = " " if 0x25A0 <= ord(icon[0]) <= 0x25FF else "  "
    return f"{icon}{gap}{text}"


def _button_label(item: dict, model: Any) -> str:
    """The caption a button-row entry draws: its ``label`` (or ``label_source``),
    behind its ``icon`` when it declares one."""
    action = str(item.get("action", ""))
    label = item.get("label", action)
    source = item.get("label_source")
    if source and callable(getattr(model, source, None)):
        label = str(getattr(model, source)())
    return icon_caption(str(item.get("icon") or ""), _tr_label(label))


def _button_role(item: dict, model: Any):
    """A button-row entry's colour role: its ``role``, or the model's ``role_source()`` --
    a toggle that changes colour with its state (Laser on green, Laser off red)."""
    source = item.get("role_source")
    if source and callable(getattr(model, source, None)):
        return getattr(model, source)() or None
    return item.get("role")


#: The narrowest a button-row button is drawn, however short its label.
BUTTON_MIN_WIDTH = 16.0
#: How wide the buttons of a row grow to fill it, in digits, unless a label needs more. In a
#: panel the row still ends where the fields above it end; across a wide window two buttons are
#: not half a metre long. A row with a ``weight``, a ``width``
#: or ``"stretch": true`` fills it.
BUTTON_MAX_CHARS = 24


def _button_natural(label: str) -> float:
    """What a button needs to show *label* whole: its text and the frame padding."""
    pad = _core.get_style().frame_padding[0]
    return _w.calc_text_size(_visible(label))[0] + 2.0 * pad


def _visible(label: str) -> str:
    return str(label).split("##", 1)[0]


def _tr_label(label: Any) -> str:
    """A spec label translated once, where it is read: ``"Run##go"`` → ``"Starten##go"``.

    The form measures what it draws, so the text is translated here -- before
    any width is taken -- and the widget's own ``tr()`` then finds nothing more
    to translate. Measuring the source and drawing the translation is what
    clipped every German toolbar button.
    """
    text, sep, ident = str(label).partition("##")
    if not text:
        return str(label)
    # Whitespace a layout added to align a caption column is not part of the source:
    # translate the words and keep the padding, or a padded caption is never found.
    core = text.strip()
    if not core:
        return str(label)
    lead = text[: len(text) - len(text.lstrip())]
    trail = text[len(text.rstrip()):]
    return lead + tr(core) + trail + sep + ident


def _flow(widths: Sequence[float], room: float, spacing: float) -> list[list[int]]:
    """Indices of *widths* packed into lines no wider than *room*, in order.

    A width wider than *room* gets a line of its own (it cannot do better).
    """
    lines: list[list[int]] = []
    used = 0.0
    for i, width in enumerate(widths):
        if lines and used + spacing + width <= room + 0.5:
            lines[-1].append(i)
            used += spacing + width
        else:
            lines.append([i])
            used = width
    return lines


def _draw_buttons(section: dict, model: Any, state: FormState, width: float) -> None:
    """A button row: the buttons share *width*; when their labels do not fit
    side by side they **wrap**, each line's buttons sharing that line, so a
    narrow column shows every label whole instead of clipping them all.
    None grows beyond :data:`BUTTON_MAX_CHARS`, unless the row is to stretch."""
    buttons = [item for item in _spec.entries(section, "buttons") if not _hidden(item, model)]
    if not buttons:
        return
    # The buttons of one row belong together: ImGui's inner spacing, as
    # between the parts of one widget, not the item spacing between widgets.
    spacing = _core.get_style().item_inner_spacing[0]
    labels = [_button_label(item, model) for item in buttons]
    natural = [_button_natural(label) for label in labels]
    lines = _flow(natural, width, spacing)
    if len(lines) > 1:
        # Balanced, not greedy: the same number of lines, as even as they go,
        # so a wrap never leaves one button stretched alone across the row.
        cap = (sum(natural) + spacing * (len(natural) - 1)) / len(lines)
        while cap < width:
            even = _flow(natural, cap, spacing)
            if len(even) <= len(lines):
                lines = even
                break
            cap += 4.0
    stretch = section.get("stretch")
    if stretch is None:
        stretch = bool(section.get("weight") or section.get("width"))
    most = math.inf if stretch else BUTTON_MAX_CHARS * _w.calc_text_size("0")[0]
    for line in lines:
        room = width - spacing * (len(line) - 1)
        need = sum(natural[i] for i in line)
        for k, i in enumerate(line):
            item = buttons[i]
            # Extra room is shared evenly, so equal labels make equal buttons. The half point is
            # _flow's: a row given exactly its own width must not fail on the last digit.
            button_w = max(natural[i] + (room - need) / len(line), BUTTON_MIN_WIDTH) \
                if need <= room + 0.5 else room
            button_w = min(button_w, max(natural[i], most))
            if k:
                _w.same_line(0.0, spacing)
            action = str(item.get("action", ""))
            _w.begin_disabled(not _enabled(model, action, item))
            pressed = _w.button(_id(labels[i], action), (button_w, 0.0),
                                role=_button_role(item, model))
            _remember(state, action)
            if item.get("description"):
                _w.set_item_tooltip(str(item["description"]))
            _w.end_disabled()
            if pressed:
                state.used(action)
                fn = getattr(model, action, None)
                if callable(fn):
                    fn()


def _label_of(section: dict) -> str:
    kind = str(section.get("type", "")).lower()
    if kind in ("button_row", "toggle", "toggle_row", "info"):
        return ""
    return _tr_label(section.get("label", ""))


def _weight(section: dict) -> float:
    if section.get("width"):
        return 0.0
    if section.get("weight") is not None:
        return max(_spec.number(section, "weight"), 0.0)
    kind = str(section.get("type", "")).lower()
    if kind == "button_row":
        return 0.8 * len(_spec.entries(section, "buttons"))
    if kind in ("toggle", "toggle_row"):
        return 0.0
    if kind == "value" and str(section.get("style", "")).lower() == "slider":
        return 4.0
    return 1.0


def _toggle_width(label: str) -> float:
    """What :func:`emtk.im_widgets.checkbox` takes: the box, and a label beside it."""
    style = _core.get_style()
    height = _core.get_frame_height()
    text = _w.calc_text_size(_visible(label))[0] if label else 0.0
    return _w._mark_side(height) + 2.0 * style.item_inner_spacing[0] + text if text else height


def _fixed_width(section: dict, model: Any = None) -> float:
    """Width a control takes regardless of the space there is: a declared
    ``width`` (for a button row, never less than its labels need), what a
    checkbox row needs, or -- a button row of ``weight`` 0 -- its labels."""
    kind = str(section.get("type", "")).lower()
    if section.get("width"):
        width = _spec.number(section, "width")
        if kind == "button_row":
            width = max(width, _min_width(section, model))
        return width
    if kind == "button_row" and section.get("weight") is not None \
            and _spec.number(section, "weight") <= 0:
        # weight 0: as wide as the labels, and no wider
        return _min_width(section, model)
    if kind == "toggle":
        return _toggle_width(_tr_label(section.get("label", "")))
    if kind == "toggle_row":
        spacing = _core.get_style().item_spacing[0]
        items = _spec.entries(section, "items")
        return sum(_toggle_width(_tr_label(item.get("label", ""))) for item in items) \
            + spacing * max(len(items) - 1, 0)
    return 0.0


#: Characters a control shows at the least, before its line wraps: a choice
#: (a parameter name), and a value field. ``min_chars`` in a section overrides.
MIN_CHARS = {"choice": 8, "value": 4}
#: What a text that wraps has beside another control, where the theme sets forms in columns: with
#: fewer to a line it goes under that control.
INFO_CHARS = 18


def _min_width(section: dict, model: Any = None) -> float:
    """The narrowest a control may be drawn and still be read.

    ``min_width`` (pixels) or ``min_chars`` in the section say so; otherwise a
    choice shows :data:`MIN_CHARS` characters beside its arrow, a value field
    a few digits (and its stepper), a button row its labels side by side.
    A line whose controls cannot all get this much **wraps** (:func:`_draw_grid`).
    """
    if section.get("min_width"):
        return _spec.number(section, "min_width")
    kind = str(section.get("type", "")).lower()
    style = _core.get_style()
    pad = style.frame_padding[0]
    fh = _core.get_frame_height()
    if kind == "button_row":
        buttons = [item for item in _spec.entries(section, "buttons")
                   if model is None or not _hidden(item, model)]
        if not buttons:
            return 0.0
        # A button is never drawn narrower than BUTTON_MIN_WIDTH (_draw_buttons);
        # measuring less lets a ``+`` run into the control beside it.
        return sum(max(_button_natural(_button_label(item, model)), BUTTON_MIN_WIDTH)
                   for item in buttons) \
            + style.item_inner_spacing[0] * (len(buttons) - 1)
    chars = MIN_CHARS.get(kind)
    if section.get("min_chars") is not None:
        chars = min(_spec.number(section, "min_chars"), 1000)
    if chars is None:
        return 16.0
    text = _w.calc_text_size("0" * int(chars))[0]
    if kind == "choice":
        if str(section.get("style", "")).lower() in ("radio", "radio_list"):
            return 16.0
        # _combo_field: padding, text, a padding's gap, the arrow, padding
        return text + 2.0 * pad + fh * 0.25 + 2.0
    if kind == "value":
        style_name = str(section.get("style", "")).lower()
        spin = style_name == "spin" or bool(section.get("spin"))
        special = section.get("special_text")
        if special:
            # The sentinel's spelling is shown in the field; in its language.
            text = max(text, _w.calc_text_size(tr(str(special)))[0])
        return text + 2.0 * pad + (fh * 0.6 if spin else 0.0) \
            + (32.0 if style_name == "slider" else 0.0)
    return 16.0


#: Characters of a text or a choice that aligning labels leaves to the control.
AMPLE_CHARS = 16


def _ample_width(section: dict, model: Any) -> float:
    """The width that shows a control's content whole: every number of its range, or
    :data:`AMPLE_CHARS` characters. Aligned labels take room only above it (:func:`_draw_grid`)."""
    kind = str(section.get("type", "")).lower()
    if kind not in ("value", "choice"):
        return _min_width(section, model)
    texts = ["0" * AMPLE_CHARS]
    if kind == "value" and str(section.get("kind", "str")).lower() in ("int", "float"):
        lo, hi = _bounds(model, section)
        texts = [format_value(number, section) for number in
                 (-1000 if lo is None else lo, 1000 if hi is None else hi,
                  getattr(model, str(section.get("attr", "")), None))]
    style = _core.get_style()
    fh = _core.get_frame_height()
    width = _w.calc_text_size(max(texts, key=len))[0] + 2.0 * style.frame_padding[0] + 2.0
    if kind == "choice":
        width += fh * 0.25
    elif _has_stepper(section):
        width += fh * 0.6
    return width


def _is_cut(section: dict, model: Any, own: float, common: float) -> bool:
    """Whether a control that has the width *own* would lose something it shows when it has only
    *common*, behind the wider captions the panels of the form have in common."""
    ample = _ample_width(section, model) - 0.5
    if common >= min(own - 0.5, ample):
        return False
    # what does not show its longest number either way may lose a little for one line of captions
    return _style.METRICS["form_columns"] < 2 or own >= ample or common < 0.85 * own


def _draw_control(section: dict, model: Any, state: FormState, width: float) -> None:
    """The control of a leaf section, without its label."""
    source = _spec.text(section, "tooltip_source")
    if source and str(section.get("type", "")).lower() != "info":
        # a tooltip the model writes (a device's own limit under a duration field), before
        # the section's description: a note that would be a line of text on the form
        extra = getattr(model, source, None)
        extra = extra() if callable(extra) else extra
        description = tr(str(section.get("description") or ""))
        text = "\n\n".join(t for t in (str(extra or ""), description) if t)
        section = {**section, "description": text}
    _draw_control_body(section, model, state, width)


def _draw_control_body(section: dict, model: Any, state: FormState, width: float) -> None:
    kind = str(section.get("type", "")).lower()
    for key in ("attr", "source"):
        if key in section:
            _spec.text(section, key)
    if kind not in SECTION_KEYS:
        _say_once(f"a form section of type {kind!r} ({section_name(section) or 'no name'}) is not known; nothing is drawn for it")
        return
    if kind == "value":
        _draw_value(section, model, state, width)
    elif kind == "choice":
        _draw_choice(section, model, state, width)
    elif kind == "toggle":
        _draw_toggle(section, model, state, _tr_label(section.get("label", "")))
    elif kind == "toggle_row":
        for i, item in enumerate(_spec.entries(section, "items")):
            if i:
                _w.same_line()
            _draw_toggle(dict(item, type="toggle"), model, state,
                         _tr_label(item.get("label", "")))
    elif kind == "button_row":
        _draw_buttons(section, model, state, width)
    elif kind == "progress":
        _draw_progress(section, model, width)
    elif kind == "splitter":
        _draw_splitter(section, model, state, width)
    elif kind == "custom":
        _draw_custom_row(section, model, state, width)
    elif kind == "info":
        text = _info_text(section, model)
        if section.get("is_markdown") and not section.get("is_html"):
            # Drawn as a document -- headings, lists, grid tables, emphasis --
            # at the type scale's roles, not flattened to one wrapped string.
            from .widgets.markdown import render_markdown

            render_markdown(text)
            return
        rich = bool(section.get("is_markdown") or section.get("is_html")) or _HAS_MARKUP(text)
        text = _plain_text(text) if rich else text
        line = text if section.get("wrap") else _one_line(text, width)
        if line == text:
            _w.text_wrapped(text)
        else:   # one line on the form; the whole text where the pointer asks for it
            _w.text_unformatted(line)
        if _w.is_item_hovered():
            tooltip = getattr(model, _spec.text(section, "tooltip_source"), None)
            tooltip = tooltip() if callable(tooltip) else tooltip
            if line != text:
                extra = str(tooltip) if tooltip else str(section.get("description") or "")
                _w.set_item_tooltip(text + ("\n\n" + tr(extra) if extra and extra != text else ""))
            elif tooltip:
                _w.set_item_tooltip(str(tooltip))
            else:
                _tooltip(section)


def _info_text(section: dict, model: Any) -> str:
    """The text of an info section: what its ``source`` holds or returns, else its own."""
    source = section.get("source")
    text = None
    if source:
        # A method, or a plain attribute / property holding the text.
        text = getattr(model, source, None)
        text = text() if callable(text) else text
    # The spec's own text is translated here, before it is cut to a line or its markup is
    # taken out; what the model returns is the model's to translate.
    return _w._tr_block(section.get("text", "")) if text is None else str(text)


def _one_line(text: str, width: float) -> str:
    """What an info section shows on the form: its first sentence on one line.

    A form is read at a glance: a paragraph of explanation in its middle buries the controls
    around it. The line is the text's first line, cut at its first sentence, and shortened with
    an ellipsis to *width*; the whole text is the line's tooltip. A text that is one short
    line already is returned unchanged (and drawn as before). ``"wrap": true`` on the section
    keeps the old, whole-text drawing.
    """
    import re as _re

    stripped = text.strip()
    first = stripped.split("\n", 1)[0].strip()
    match = _re.search(r"(?<=[.!?])\s+(?=[A-Z0-9(\"'\u2018\u201c])", first)
    line = first[:match.start()] if match else first
    if line != stripped:
        line = line.rstrip()
    if width > 0 and _w.calc_text_size(line)[0] > width:
        line = _fit_text(line, width)
    elif line != stripped and not line.endswith("\u2026"):
        line += " \u2026"   # more on hover
    return line if line != stripped else text


#: Rich text an info section may carry, flattened for the canvas: block tags
#: become newlines, inline emphasis is dropped, entities are decoded. The Qt
#: info block rendered this formatting; the canvas has no rich text, and
#: drawing the raw markup shows the tags to the user.
_HTML_BLOCK = ("br", "p", "div", "li", "tr", "h1", "h2", "h3", "h4")
_TAG_RE = None


def _HAS_MARKUP(text: str) -> bool:
    global _TAG_RE
    if _TAG_RE is None:
        import re as _re

        _TAG_RE = _re.compile(
            r"<\s*(?:" + "|".join(_HTML_BLOCK) + r")\b|<\s*/?\s*(?:i|b|em|strong|code|sub|sup)\s*>",
            _re.IGNORECASE,
        )
    return bool(_TAG_RE.search(text))


def _plain_text(rich: str) -> str:
    import html as _html
    import re as _re

    text = _re.sub(
        r"<\s*(?:" + "|".join(_HTML_BLOCK) + r")\s*/?>", "\n", rich, flags=_re.IGNORECASE
    )
    text = _re.sub(r"<[^>]+>", "", text)
    text = _html.unescape(text)
    return _re.sub(r"\n{3,}", "\n\n", text).strip()


def _draw_progress(section: dict, model: Any, width: float) -> None:
    """A ``progress`` section: a bar over ``attr`` (a fraction in ``[0, 1]``).

    ``None`` is *indeterminate*: a block that sweeps the bar, as a busy
    indicator does, while the work cannot say how far it is. ``text_source``
    names the model attribute or method whose text is written *into* the bar
    -- a progress bar carries its own text, never a line beside it.
    """
    value = getattr(model, section.get("attr", ""), None) if section.get("attr") else None
    if callable(value):
        value = value()
    text = ""
    source = section.get("text_source")
    if source:
        got = getattr(model, source, None)
        text = str((got() if callable(got) else got) or "")
    height = _core.get_frame_height()
    if value is not None:
        _w.progress_bar(float(value), (width, height), text)
        return
    x, y = _w.get_cursor_screen_pos()
    _w.progress_bar(0.0, (width, height), "")
    block = max(width * 0.25, 10.0)
    phase = (_core.get_time() * 0.8) % 1.0
    left = x + (width + block) * phase - block
    draw = _core.get_window_draw_list()
    draw.push_clip_rect((x, y), (x + width, y + height))
    draw.add_rect_filled((left, y), (left + block, y + height),
                         _core.get_style().color(_core.Col.SLIDER_GRAB),
                         _core.get_style().frame_rounding)
    draw.pop_clip_rect()
    if text:
        tw, th = _w.calc_text_size(text)[:2]
        draw.add_text((x + (width - tw) / 2.0, y + (height - th) / 2.0),
                      _core.get_style().color(_core.Col.TEXT), text)


def _segments(label_w: list, need_w: list, avail: float, spacing: float,
              breaks: frozenset = frozenset()) -> list:
    """Columns ``0..n-1`` cut into runs that each fit *avail* at their least.

    One run when the line fits. Otherwise the line is cut at the columns in
    *breaks* first (a section's ``wrap_before``: where the spec would rather
    it broke), the pieces packed into as few lines as greedy packing needs and
    as even as can be (:func:`_balance`), and a piece still too wide cut
    wherever it must. The cut is the same for every line of the
    grid, so columns stay aligned after a wrap; a column wider than *avail*
    on its own gets a run of its own.
    """
    n = len(label_w)

    def width(cols) -> float:
        return sum(label_w[c] + need_w[c] for c in cols) + spacing * max(len(cols) - 1, 0)

    def pack(pieces) -> list:
        runs: list[list[int]] = []
        for piece in pieces:
            if runs and width(runs[-1] + piece) <= avail + 0.5:
                runs[-1].extend(piece)
            else:
                runs.append(list(piece))
        return runs

    everything = list(range(n))
    if width(everything) <= avail + 0.5:
        return [everything]
    pieces, current = [], []
    for c in everything:
        if c in breaks and current:
            pieces.append(current)
            current = []
        current.append(c)
    if current:
        pieces.append(current)
    runs = []
    for run in _balance(pack(pieces), pieces, width, avail):
        runs.extend(pack([[c] for c in run]) if width(run) > avail + 0.5 else [run])
    return runs


def _balance(runs: list, pieces: list, width: Callable, avail: float) -> list:
    """*pieces* cut into as many lines as the greedy *runs*, the widest as
    narrow as it can be.

    Greedy packing fills the first lines and leaves the last one short -- four
    buttons alone on a toolbar's second line, the rest of it empty. The same
    number of lines, cut so they are as even as the breaks allow, leaves every
    line's flexible controls something to share instead. A line only ever
    holds several pieces when they fit *avail*.
    """
    n, k = len(pieces), len(runs)
    if k < 2 or k >= n:
        return runs
    greedy = max(width(run) for run in runs)
    best: dict = {}

    def cut(start: int, lines: int):
        """``(widest, lines)`` for ``pieces[start:]`` in *lines* lines, or None."""
        key = (start, lines)
        if key not in best:
            answer = None
            ends = [n] if lines == 1 else range(start + 1, n - lines + 2)
            for end in ends:
                line = [c for piece in pieces[start:end] for c in piece]
                if end - start > 1 and width(line) > avail + 0.5:
                    break
                rest = (0.0, []) if lines == 1 else cut(end, lines - 1)
                if rest is None:
                    continue
                widest = max(width(line), rest[0])
                if answer is None or widest < answer[0] - 0.5:
                    answer = (widest, [line] + rest[1])
            best[key] = answer
        return best[key]

    even = cut(0, k)
    return even[1] if even is not None and even[0] <= greedy + 0.5 else runs


def _share(run: list, label_w: list, fixed_w: list, min_w: list, weight: list,
           avail: float, spacing: float) -> dict:
    """Control widths of the columns of *run*: fixed ones as declared, the
    rest sharing what is left by weight -- none below its minimum."""
    free = avail - sum(label_w[c] + fixed_w[c] for c in run) - spacing * (len(run) - 1)
    flexible = [c for c in run if weight[c] > 0]
    widths = {c: fixed_w[c] for c in run}
    # A column pinned at its minimum leaves the rest to the others.
    while flexible:
        total = sum(weight[c] for c in flexible)
        unit = max(free, 0.0) / total
        short = [c for c in flexible if unit * weight[c] < min_w[c]]
        if not short:
            for c in flexible:
                widths[c] += unit * weight[c]
            break
        for c in short:
            # never past the line: a control alone on a line too narrow for
            # its minimum gets the line (a button row then wraps inside it)
            give = min(min_w[c], max(free, 0.0))
            widths[c] += give
            free -= give
            flexible.remove(c)
    return widths


#: A label wider than this part of the form keeps its own column, or one long label would push
#: the fields of all panels to the right.
SHARED_LABEL_SHARE = 0.4


def _column_spacing() -> float:
    """The room between a field and the caption of the field beside it."""
    return _style.METRICS["column_spacing"] or _core.get_style().item_spacing[0]


#: A limit whose text is longer than this (``1.8e308`` with two decimals) says "no limit".
_LONGEST_NUMBER = 24


def _is_number(section: dict) -> bool:
    """Whether a section is a field for a number."""
    return (str(section.get("type", "")).lower() == "value"
            and str(section.get("kind", "str")).lower() in ("int", "float"))


def _is_short_number(section: dict) -> bool:
    """Whether a section is a number field that says nothing about its width: as wide as a number
    is, where the theme lets fields stand side by side (``number_digits``)."""
    return (_style.METRICS["number_digits"] > 0
            and _is_number(section)
            and str(section.get("style", "")).lower() != "slider"
            and not section.get("width") and section.get("weight") is None)


#: A choice with a longer option than this keeps its line: it is a sentence or a file, not a word.
_LONGEST_OPTION = 28


def _layout_labels(section: dict, model: Any) -> tuple[str, ...]:
    """The options of a choice as they are shown, for the layout. A method of the model is asked once
    a frame, however often the form is measured in it."""
    source = section.get("options_source")
    if not source or section.get("options") or section.get("choices"):
        return tuple(_options(section, model)[1])
    ctx = _core.get_current_context()
    store = ctx.state(("form-options",))
    if store.get("frame") != ctx.io.frame_count:
        store.clear()
        store["frame"] = ctx.io.frame_count
    key = (id(model), str(source), tuple(map(str, section.get("labels") or ())))
    if key not in store:
        store[key] = tuple(_options(section, model)[1])
    return store[key]


@lru_cache(maxsize=512)
def _widest(labels: tuple[str, ...], face: tuple) -> float:
    """The width of the widest of *labels* in the current face, of which *face* are measures: a list
    is measured again when it changes, or the face does."""
    return max((_w.calc_text_size(text)[0] for text in labels), default=0.0)


def _short_choice_width(section: dict, model: Any) -> float:
    """What a choice without a width needs to show its longest option beside the arrow, whichever is
    chosen; 0 for one that keeps its line: a long option, radio buttons, a text that can be typed."""
    if (_style.METRICS["number_digits"] <= 0 or str(section.get("type", "")).lower() != "choice"
            or str(section.get("style", "")).lower() in ("radio", "radio_list") or section.get("editable")
            or section.get("width") or section.get("weight") is not None):
        return 0.0
    try:
        labels = _layout_labels(section, model)
    except Exception:  # noqa: BLE001 - it is reported where the choice itself is drawn
        return 0.0
    if any(len(text) > _LONGEST_OPTION for text in labels):
        return 0.0
    widest = _widest(labels, tuple(_w.calc_text_size("Wi0")[:2]))
    # as _combo_field sets them: padding, the text, a gap, the arrow, padding
    return max(_min_width(section, model), widest + 2.0 * _core.get_style().frame_padding[0]
               + max(_core.get_frame_height() * 0.4, 4.0) + 3.0)


def _narrow_width(section: dict, model: Any) -> float:
    """What a field that does not take its whole line needs: its declared width, a choice its
    longest option, or -- a number without a width -- its limits and its value whole, with their unit
    and the word that stands for the lowest, and the digits the theme gives a number (half of them
    where both limits are shorter)."""
    choice = _short_choice_width(section, model)
    if choice:
        return choice
    if not _is_short_number(section):
        return _fixed_width(section, model) or _min_width(section, model)
    limits = [format_value(limit, section) for limit in _bounds(model, section)]
    texts = [*limits, format_value(getattr(model, str(section.get("attr", "")), None), section)]
    texts = [text for text in texts if len(text) <= _LONGEST_NUMBER]
    digits = int(_style.METRICS["number_digits"])
    if all(limits) and max(map(len, limits)) < digits:
        digits = (digits + 1) // 2
    texts.append("0" * digits)
    room = max(_w.calc_text_size(text)[0] for text in texts) + 2.0 * _core.get_style().frame_padding[0]
    # two pixels for the text cursor behind the last digit
    return max(_min_width(section, model),
               room + 2.0 + (_core.get_frame_height() * 0.6 if _has_stepper(section) else 0.0))


def _starts_the_line(section: dict) -> bool:
    """Whether a section without a caption begins where the captions begin and takes their room too:
    a check box, a line of text, a row of buttons, where the theme sets forms in columns. In a
    classic theme it stands under the fields."""
    return (_style.METRICS["form_columns"] > 1 and str(section.get("type", "")).lower()
            in ("toggle", "toggle_row", "info", "button_row"))


def _flow_columns(leaves: list, model: Any, n_col: int, avail: float,
                  shared: dict) -> list[tuple[list, int]]:
    """*leaves* as grids, ``(leaves, columns)`` each: a form with one field to a line sets fields
    of a fixed width side by side while there is room for them.

    A number is a few digits wide and most choices are a word; under one another such fields leave
    the right part of a wide panel empty. The theme says how many may stand in a line
    (``form_columns``), and how wide a number is that says nothing itself (:func:`_narrow_width`). A
    choice that is wider than a column, or would cost the numbers beside it more lines than it saves,
    keeps its line. The columns divide the panel evenly,
    as many as fit, so that they stand under each other from grid to grid and a single number takes
    one of them. The first keeps the caption column all panels have in common (*shared*), unless
    several fields would then have a line each. Check boxes are a grid of their own. Paths, sliders
    and texts, which take the whole line, keep one each.
    """
    most = int(_style.METRICS["form_columns"])
    if n_col > 1 or most < 2 or any(s.get("wrap_before") for s in leaves):
        return [(leaves, n_col)]
    spacing, between = _core.get_style().item_spacing[0], _column_spacing()
    kinds = [str(section.get("type", "")).lower() for section in leaves]
    choices = [_short_choice_width(section, model) for section in leaves]

    def group(i: int, choices_too: bool) -> str:
        if kinds[i] == "toggle":
            alone = "toggle" not in kinds[max(i - 1, 0):i] + kinds[i + 1:i + 2]
            return "field" if alone else "toggle"
        if choices[i]:
            text = _label_of(leaves[i])
            label = _w.calc_text_size(text)[0] + spacing if text else 0.0
            return "field" if choices_too and label + choices[i] <= _pitch(avail, 2) - between else "line"
        narrow = kinds[i] in ("value", "choice") and _weight(leaves[i]) == 0.0
        return "field" if narrow or _is_short_number(leaves[i]) else "line"

    def columns_for(run: list) -> int:
        labels = [_w.calc_text_size(text)[0] + spacing if text else 0.0
                  for text in map(_label_of, run)]
        controls = [_narrow_width(section, model) for section in run]
        fields = [0.0 if _starts_the_line(section) else control
                  for section, control in zip(run, controls)]
        for first in (shared.get(0, 0.0), 0.0)[:len(run)]:
            for columns in range(most, 1, -1):
                room = _pitch(avail, columns) - between
                wide = [max(labels[c::columns]) for c in range(min(columns, len(run)))]
                if wide[0]:
                    wide[0] = max(wide[0], first)
                if max(controls) <= room and all(
                        label + max(fields[c::columns]) <= room for c, label in enumerate(wide)):
                    return columns
        return 1

    def grids_of(choices_too: bool) -> list[tuple[list, int]]:
        grids: list[tuple[list, int]] = []
        for kind, indices in itertools.groupby(range(len(leaves)), lambda i: group(i, choices_too)):
            run = [leaves[i] for i in indices]
            columns = columns_for(run) if kind != "line" else 1
            if columns == 1 and grids and grids[-1][1] == 1:
                grids[-1][0].extend(run)
            else:
                grids.append((run, columns))
        return grids

    def lines(grids: list) -> int:
        return sum(math.ceil(len(run) / columns) for run, columns in grids)

    grids = grids_of(True)
    if any(choices) and any(columns > 1 for _, columns in grids):
        return min(grids, grids_of(False), key=lines)
    return grids


def _pitch(avail: float, columns: int) -> float:
    """From the left edge of a column of a form to that of the next, *columns* filling *avail*."""
    return math.floor((avail + _column_spacing()) / columns)


def _label_columns(sections: Sequence, model: Any, avail: float, n_col: int = 1) -> dict:
    """The label widths the stacked panels of a form have in common, by ``(n_col, column)``.

    Each panel is a grid of its own, and the fields of two panels one above the other began at
    different places. The first column is one for all of them. Only forms are aligned, one or two
    fields to a line; a toolbar is not, and a panel in tabs has its own stack. A folded panel
    counts, so that opening it moves nothing.
    """
    shared: dict = {}
    spacing = _core.get_style().item_spacing[0]

    def take(leaves: list, columns: int) -> None:
        for i, section in enumerate(leaves):
            text, column = _label_of(section), i % columns
            if text:
                width = _w.calc_text_size(text)[0] + spacing
                if width <= SHARED_LABEL_SHARE * avail:
                    key = (columns, column) if column else 0
                    shared[key] = max(shared.get(key, 0.0), width)

    grids = [(leaves, columns) for leaves, columns in _leaf_grids(sections, model, n_col) if columns <= 2]
    for leaves, columns in grids:
        take(leaves, columns)
    first = shared.get(0, 0.0)
    for leaves, columns in grids:
        for run, flowing in _flow_columns(leaves, model, columns, avail, {0: first}):
            if flowing != columns:
                take(run, flowing)
    if first:
        shared[0] = first
    return shared


def _leaf_grids(sections: Sequence, model: Any, n_col: int) -> list[tuple[list, int]]:
    """The simple sections that are drawn as one grid each, and how many stand in a line of it."""
    if sections and not isinstance(sections, (list, tuple)):
        raise ValueError(f"the sections of a form must be a list, not {str(sections)[:60]!r}")
    grids: list[tuple[list, int]] = [([], n_col)]
    for section in sections or ():
        if not isinstance(section, dict) or _hidden(section, model):
            continue
        kind = str(section.get("type", "")).lower()
        if _is_custom_row(section):
            if n_col > 1:
                grids += [([section], 1), ([], n_col)]
            else:
                grids[-1][0].append(section)
        elif _is_table(section) or kind in ("custom", "tabs"):
            grids.append(([], n_col))
        elif kind in _CONTAINERS or isinstance(section.get("sections"), list):
            if section.get("wrap_indent", True):
                grids += _leaf_grids(section.get("sections") or [], model, _columns_of(section))
            grids.append(([], n_col))
        else:
            grids[-1][0].append(section)
    return [grid for grid in grids if grid[0]]


def _draw_grid(leaves: list, model: Any, state: FormState, n_col: int,
               indent_wraps: bool = True, even: bool = False) -> None:
    """Lay leaf sections out ``n_col`` to a line, **aligned in columns**.

    Every label of a column is as wide as the column's widest, and every control
    starts at the same x -- the label/field grid a form reads down, rather than
    fields that start wherever their own label happens to end.

    Controls with no ``width`` share the room left by weight, none narrower
    than :func:`_min_width`. When a line cannot give every control that
    much, it **wraps**: its columns continue on the next line (the same cut on
    every line of the grid), and each part shares its own line. A continuation
    starts under the first control, past the first label -- unless
    *indent_wraps* is false (a container's ``"wrap_indent": false``: a toolbar,
    whose lines all start at the left edge). *even*: the columns divide the line evenly and
    their fields fill them (:func:`_flow_columns`).
    """
    n_col = max(1, int(n_col))
    rows = [leaves[i:i + n_col] for i in range(0, len(leaves), n_col)]
    spacing, between = _core.get_style().item_spacing[0], _column_spacing()
    label_w = [0.0] * n_col
    fixed_w = [0.0] * n_col
    min_w = [0.0] * n_col
    weight = [0.0] * n_col
    breaks = set()
    for row in rows:
        for c, section in enumerate(row):
            if section.get("wrap_before"):
                breaks.add(c)
            text = _label_of(section)
            if text:
                # a label sits a full item spacing from its own field, so the longest
                # label never touches the control beside it
                label_w[c] = max(label_w[c], _w.calc_text_size(text)[0] + spacing)
            if _starts_the_line(section):
                continue
            fixed_w[c] = max(fixed_w[c], (_narrow_width if even else _fixed_width)(section, model))
            weight[c] = max(weight[c], _weight(section))
            if _weight(section) > 0:
                min_w[c] = max(min_w[c], _min_width(section, model))
    avail = _w.get_content_region_avail()[0]
    for i, section in enumerate(leaves):
        if _starts_the_line(section):       # it has the room of the captions too
            c = i % n_col
            weight[c] = max(weight[c], _weight(section))
            least = max(_fixed_width(section, model), _min_width(section, model))
            if n_col > 1 and section.get("wrap") and section.get("type") == "info":
                least = max(least, min(_w.calc_text_size(_info_text(section, model))[0],
                                       _w.calc_text_size("0" * INFO_CHARS)[0]))
            least = min(least, avail) - label_w[c]
            if weight[c] > 0:
                min_w[c] = max(min_w[c], least - fixed_w[c])
            else:
                fixed_w[c] = max(fixed_w[c], least)
    need_w = [fixed_w[c] + (min_w[c] if weight[c] > 0 else 0.0) for c in range(n_col)]
    if n_col == 1 and _style.METRICS["form_columns"] > 1 and label_w[0] and not even:
        # a declared width is what a field has where there is room: before its caption goes on a
        # line of its own, it gives up to half of it
        room = max(avail - label_w[0], 0.5 * fixed_w[0], min_w[0])
        need_w[0], fixed_w[0] = min(need_w[0], room), min(fixed_w[0], room)
    runs = _segments(label_w, need_w, avail, between, frozenset(breaks))
    if (1 < n_col == len(runs) and not breaks and indent_wraps and not even
            and _style.METRICS["form_columns"] > 1):
        # one field to a line after all: their captions are one column
        _draw_grid(leaves, model, state, 1)
        return

    def place(k: int, run: list, labels: list) -> tuple:
        # A continuation whose first column has no label starts under the
        # first run's first control, not under its label.
        indent = labels[0] if (k and indent_wraps and not labels[run[0]]) else 0.0
        least = sum(labels[c] + need_w[c] for c in run) + between * (len(run) - 1)
        if indent + least > avail + 0.5:
            indent = 0.0
        return indent, least, _share(run, labels, fixed_w, min_w, weight, avail - indent, between)

    if even:
        pitch = _pitch(avail, n_col)
        for c, own in enumerate(label_w):
            common = state._columns.get((n_col, c) if c else 0, 0.0) if own else 0.0
            if common > own and common + fixed_w[c] <= pitch - between:
                label_w[c] = common
    elif n_col <= 2 and indent_wraps and state._columns:
        # The same label columns as the panels above and below, where that wraps nothing and
        # leaves every control the room for its content.
        common = [max(own, state._columns.get((n_col, c) if c else 0, 0.0)) if own else 0.0
                  for c, own in enumerate(label_w)]
        if common != label_w and runs == _segments(common, need_w, avail, between, frozenset(breaks)):
            for k, run in enumerate(runs):
                own, (_, least, wide) = place(k, run, label_w)[2], place(k, run, common)
                if least > avail + 0.5 or any(
                        _is_cut(row[c], model, own[c], wide[c])
                        for c in run for row in rows if c < len(row) and _weight(row[c]) > 0):
                    break
            else:
                label_w = common
    layout = []
    if even:
        # as wide as the column, but in a very wide window a few digits are not half a metre of field
        layout.append((list(range(n_col)), {c: min(pitch - between - label_w[c], 3.0 * fixed_w[c])
                                            for c in range(n_col)},
                       {c: c * pitch for c in range(n_col)}, False))
        runs = []
    for k, run in enumerate(runs):
        indent, least, widths = place(k, run, label_w)
        if len(run) == 1 and avail > 0:
            # A control alone on its line never runs past it: a weight-0 button row
            # sized to its labels then wraps inside the line instead of leaving the window.
            c = run[0]
            line = max(avail - indent - label_w[c], 16.0)
            to_the_edge = (n_col == 1 and _style.METRICS["form_columns"] > 1 and widths[c] > 0.5 * line
                           and not any(_is_number(section) for section in leaves))
            # one that takes most of the line ends where the lines above and below it end
            widths[c] = line if to_the_edge else min(widths[c], line)
        # A lone control whose label leaves it less than its minimum would start past the right edge (or as a
        # sliver of it) and draw empty: the label goes on a line of its own above the control instead.
        stacked = (len(run) == 1 and label_w[run[0]] > 0
                   and indent + least > avail + 0.5 and (fixed_w[run[0]] or weight[run[0]] > 0))
        if stacked:
            c = run[0]
            widths = {c: max(avail - indent, 16.0)}
        x, column_x = indent, {}
        for c in run:
            column_x[c] = x
            x += (0.0 if stacked else label_w[c]) + widths[c] + between
        layout.append((run, widths, column_x, stacked))
    for row in rows:
        for run, widths, column_x, stacked in layout:
            first = True
            for c in run:
                if c >= len(row):
                    continue
                section = row[c]
                name = section_name(section)
                _w.begin_disabled(not _enabled(model, name, section))
                if not first:
                    _w.same_line(column_x[c])
                elif column_x[c]:
                    _w.dummy(column_x[c], 0.0)
                    _w.same_line(column_x[c])
                first = False
                if stacked and _label_of(section):
                    # (a section of this column without a label of its own, a button row
                    # under a stacked field, draws no empty label line above itself)
                    text = _label_of(section)
                    shown = _fit_text(text, max(avail - column_x[c], 16.0))
                    _label(shown)
                    if shown != text and _w.is_item_hovered():
                        _w.set_tooltip(text)
                elif label_w[c] > 0 and not stacked and not _starts_the_line(section):
                    _label(_label_of(section), label_w[c])
                    _w.same_line(column_x[c] + label_w[c])
                room = widths[c]
                if _starts_the_line(section) and not stacked:
                    room += label_w[c]
                _draw_control(section, model, state, max(room, 16.0))
                _w.end_disabled()


def _is_custom_row(section: dict) -> bool:
    """Whether a ``custom`` section is a row of the form: it has a ``label``."""
    return (str(section.get("type", "")).lower() == "custom" and bool(section.get("label"))
            and not _is_table(section))


def _draw_custom_row(section: dict, model: Any, state: FormState, width: float) -> None:
    """What the host draws beside the caption of a ``custom`` section, *width* wide. Its rows all
    begin where the fields begin."""
    draw = state.custom.get(section.get("key"))
    # on a whole pixel, where the layout begins the rows after the first
    x, y = _w.get_cursor_screen_pos()
    _w.set_cursor_screen_pos((math.floor(x), y))
    width += x - math.floor(x)
    _w.begin_group()
    try:
        if draw is not None:
            draw(section, model, state, float(width))
        elif section.get("key") == "code_editor":
            _draw_code_editor(section, model, state)
    finally:
        _w.end_group()
    if not _core.get_current_context().tooltip:      # one of its own controls may have said more
        _tooltip(section)
    if draw is not None:
        _remember(state, section_name(section))


def _is_table(section: dict) -> bool:
    from .widgets.data_table import is_table_section

    return is_table_section(section)


def _draw_table_section(section: dict, model: Any, state: FormState) -> None:
    """A table section as one full-width item, bound once and kept in *state*."""
    from .widgets.data_table import TableBinding, draw_table

    options = dict(section.get("options") or {})
    name = str(options.get("source") or section.get("source") or section_name(section))
    binding = state.tables.get(name)
    if binding is None or binding.model is not model:
        binding = state.tables[name] = TableBinding(section, model)
    if section.get("title") and str(section.get("type", "")).lower() == "custom":
        _section_title(tr(str(section["title"])))
        _tooltip(section)
    draw_table(binding, name)
    _remember(state, name)


#: Height of a splitter section's grip row.
SPLITTER_HEIGHT = 7.0


def _draw_splitter(section: dict, model: Any, state: FormState, width: float) -> None:
    """A grip between two stretching tables (``between``: their sources): dragged, it moves
    height from one to the other by changing their stretch weights; ``attr`` (optional) keeps
    the first table's share (0..1) on the model, so the split is saved with its settings."""
    from . import im

    names = [str(n) for n in section.get("between") or ()][:2]
    attr = str(section.get("attr") or "")
    bindings = [state.tables.get(n) for n in names]
    box = _core.get_current_context().layout.row(height=SPLITTER_HEIGHT, width=float(width))
    if len(names) != 2 or None in bindings:
        return
    first, second = bindings
    total = float(first.fill.weight + second.fill.weight) or 2.0
    share = getattr(model, attr, None) if attr else state.splits.get(tuple(names))
    if isinstance(share, (int, float)) and 0.0 < float(share) < 1.0:
        first.fill.weight, second.fill.weight = total * float(share), total * (1.0 - float(share))
    rects = [state.rects.get(n) for n in names]
    if None not in rects:
        h1, h2 = float(rects[0][3]), float(rects[1][3])
        minimum = [float(getattr(b, "min_height", 52.0) or 52.0) for b in bindings]
        changed, n1, n2 = im.splitter_behavior(
            box, im.get_id(f"##splitter-{names[0]}-{names[1]}"), im.Axis.Y, h1, h2,
            minimum[0], minimum[1],
        )
        if changed and n1 + n2 > 0:
            share = n1 / (n1 + n2)
            first.fill.weight, second.fill.weight = total * share, total * (1.0 - share)
            state.splits[tuple(names)] = share
            if attr:
                setattr(model, attr, share)
                _edited(model, attr, share)
    hovered = im.is_mouse_hovering_rect(box[:2], (box[0] + box[2], box[1] + box[3]))
    held = im.is_mouse_down(0) and hovered
    colour = im.get_style().color(
        im.Col.SEPARATOR_ACTIVE if held else im.Col.SEPARATOR_HOVERED
    ) if hovered else _w._splitter_ink(_core.get_current_context())
    bar = 3.0 if hovered else 1.0
    mid = box[1] + box[3] / 2.0
    im.get_window_draw_list().add_rect_filled(
        (box[0], mid - bar / 2.0), (box[0] + box[2], mid + bar / 2.0), colour
    )
    if hovered:
        im.set_tooltip(tr("Drag to share the height between the tables above and below."))


def _commit_tab_edits(sections: Sequence, model: Any, state: FormState,
                      drawn: dict) -> None:
    """Commit pending value fields from the page being left, without drawing it."""
    for section in sections or ():
        if not isinstance(section, dict) or _hidden(section, model):
            continue
        name = section_name(section)
        if (section.get("type") == "value" and name in state.buffers
                and (name in drawn or f"{name}.edit" in drawn)):
            value = getattr(model, section.get("attr", ""), None)
            _commit_value_buffer(section, model, state, format_value(value, section),
                                 _bounds(model, section))
            state.typing.discard(name)
        _commit_tab_edits(section.get("sections") or (), model, state, drawn)


def _draw_tabs(section: dict, model: Any, state: FormState, path: tuple,
               titles: bool) -> None:
    """Draw real tab headers first, then submit only the final selected page."""
    from .i18n import tr

    if section.get("sections") and not isinstance(section["sections"], (list, tuple)):
        raise _spec.fail(section, "sections", "a list of pages")
    children = [(index, child) for index, child in enumerate(section.get("sections") or ())
                if isinstance(child, dict) and not _hidden(child, model)]
    name = section_name(section) or str(section.get("title") or repr(path))
    identity = (path, name)
    # Retire only this bar's previous targets. Other forms can share state.
    drawn = state._tab_rects.pop(identity, {})
    for target, box in drawn.items():
        if state.rects.get(target) == box:
            state.rects.pop(target, None)
    if not children:
        return
    if section.get("collapsible"):
        if not _fold(section, state):
            return
    elif titles and section.get("title"):
        _section_title(tr(str(section["title"])))
        _tooltip(section)
    before = dict(state.rects)
    ctx = _core.get_current_context()
    bar_id = repr(ctx.get_id(f"##form-tabs-{id(state)}-{identity!r}"))
    labels = []
    for index, child in children:
        token = section_name(child) or str(child.get("title") or index)
        title = str(child.get("title") or child.get("label") or token)
        labels.append((index, child, token, _id(tr(title), token)))
    store = ctx.state(("tabbar", bar_id))
    ctx.push_id(bar_id)
    item_ids = {token: ctx.get_id(label) for _, _, token, label in labels}
    ctx.pop_id()
    if store.get("selected") not in item_ids.values():
        token = state.tabs.get(identity, labels[0][2])
        store["selected"] = item_ids.get(token, item_ids[labels[0][2]])
    previous = store["selected"]
    if not _w.begin_tab_bar(bar_id):
        return
    try:
        for _, child, token, label in labels:
            active = _w.begin_tab_item(label)
            _remember(state, f"{name}.{token}")
            if child.get("description"):
                _w.set_item_tooltip(tr(str(child["description"])))
            if active:
                _w.end_tab_item()
        selected = next(row for row in labels if item_ids[row[2]] == store["selected"])
        index, child, token, _ = selected
        state.tabs[identity] = token
        if previous != store["selected"]:
            old_page = next((row[1] for row in labels if item_ids[row[2]] == previous), None)
            if old_page is not None:
                _commit_tab_edits(old_page.get("sections") or (), model, state, drawn)
            state.used(f"{name}.{token}")
        ctx.layout = ctx._tabbar_layouts[-1]["body"]
        ctx.push_id(token)
        try:
            draw_sections(child.get("sections") or [], model, state,
                          int(child.get("n_col") or 1), titles,
                          bool(child.get("wrap_indent", True)), path + (index,), _stack=True)
        finally:
            ctx.pop_id()
        state._tab_rects[identity] = {target: box for target, box in state.rects.items()
                                     if before.get(target) != box}
    finally:
        _w.end_tab_bar()


def draw_sections(sections: Sequence, model: Any, state: FormState, n_col: int = 1,
                  titles: bool = True, indent_wraps: bool = True,
                  _path: tuple = (), _stack: bool = False) -> None:
    """Draw a list of sections into the current window.

    Parameters
    ----------
    sections : sequence of dict
        Sections, as in a spec's ``"sections"``.
    model : object
        The object the fields read and write.
    state : FormState
        What the form keeps between frames.
    n_col : int
        Fields per line for the simple sections (AutoForm's ``n_col``). With one, fields of a
        fixed width stand side by side where the theme lets them (``form_columns``).
    titles : bool
        Draw a nested panel's title as a caption line.
    indent_wraps : bool
        Start a wrapped line under the first control rather than at the left
        edge (:func:`_draw_grid`); a container's ``wrap_indent`` sets it.
    _path : tuple
        Internal section path distinguishing nested tab bars.
    _stack : bool
        Internal: a tab's body, whose panels align with each other and with nothing else.

    Notes
    -----
    The fields of panels one above the other start at the same place (:func:`_label_columns`).

    A form's widgets are identified inside the form's own id scope
    (:attr:`FormState.scope`). Without it two forms that name an action or a field
    alike -- a toolbar's ``import_file`` and a panel's ``import_file`` -- shared one
    id: pressing the second button released the first one's capture and nothing ran.
    """
    outermost = state._depth == 0
    if outermost:
        _core.get_current_context().push_id(("form", state.scope))
    before = state._columns
    if outermost or _stack:
        state._columns = _label_columns(sections, model, _w.get_content_region_avail()[0], n_col) \
            if indent_wraps else {}
    state._depth += 1
    try:
        _draw_sections(sections, model, state, n_col, titles, indent_wraps, _path)
    finally:
        state._depth -= 1
        state._columns = before
        if outermost:
            _core.get_current_context().pop_id()


def _draw_sections(sections: Sequence, model: Any, state: FormState, n_col: int,
                   titles: bool, indent_wraps: bool, _path: tuple) -> None:
    """The body of :func:`draw_sections` (inside the form's id scope)."""
    leaves: list = []

    def flush() -> None:
        if not leaves:
            return
        grids = _flow_columns(list(leaves), model, n_col, _w.get_content_region_avail()[0], state._columns) \
            if indent_wraps else [(list(leaves), n_col)]
        leaves.clear()
        for run, columns in grids:
            _draw_grid(run, model, state, columns, indent_wraps, columns != n_col)

    for index, section in enumerate(sections or ()):
        if not isinstance(section, dict) or _hidden(section, model):
            continue
        kind = str(section.get("type", "")).lower()
        if _is_table(section):
            flush()
            _draw_table_section(section, model, state)
            continue
        if _is_custom_row(section):
            if n_col > 1:   # it has a line, whatever stands beside each other above and below it
                flush()
                _draw_grid([section], model, state, 1, indent_wraps)
            else:
                leaves.append(section)
            continue
        if kind == "custom" and section.get("key") in state.custom:
            flush()
            state.custom[section["key"]](section, model, state,
                                         float(_w.get_content_region_avail()[0]))
            continue
        if kind == "custom" and section.get("key") == "code_editor":
            flush()
            _draw_code_editor(section, model, state)
            continue
        if kind == "tabs":
            flush()
            _draw_tabs(section, model, state, _path + (index,), titles)
            continue
        if kind in _CONTAINERS or isinstance(section.get("sections"), list):
            flush()
            if not _shows_anything(section, model, state):
                continue   # every child hidden: no orphan title over nothing
            if section.get("collapsible"):
                if not _fold(section, state):
                    continue
            elif titles and section.get("title"):
                _section_title(tr(str(section["title"])))
                _tooltip(section)
            draw_sections(section.get("sections") or [], model, state,
                          _columns_of(section), titles,
                          bool(section.get("wrap_indent", True)), _path + (index,))
            continue
        leaves.append(section)
    flush()


def _shows_anything(section: dict, model: Any, state: FormState) -> bool:
    """Whether a container has a child that is not hidden (recursively); a custom child counts."""
    children = section.get("sections")
    if not isinstance(children, list) or _is_table(section):
        return True
    for child in children:
        if not isinstance(child, dict) or _hidden(child, model):
            continue
        kind = str(child.get("type", "")).lower()
        if (kind in _CONTAINERS or isinstance(child.get("sections"), list)) and kind != "tabs":
            if _shows_anything(child, model, state):
                return True
            continue
        return True
    return False


def _draw_code_editor(section: dict, model: Any, state: FormState) -> None:
    """AutoForm's ``code_editor``: a text editor over the ``target`` attribute.

    The editor is kept in :attr:`FormState.editors`; the attribute is read
    every frame (a model that loads a file shows it) and written back when an
    edit changes the text. A click in the editor gives it the keyboard, a
    click elsewhere takes it away. The event loop itself is
    :func:`emtk.widgets.text_editor.draw_editor` -- this wrapper only binds
    the editor to the model attribute and sizes the box.
    """
    from .widgets.text_editor import TextEditor, draw_editor, shipped_languages

    options = dict(section.get("options") or {})
    attr = str(section.get("target") or section.get("attr") or "")
    name = attr or section_name(section) or "code_editor"
    read_only = bool(options.get("read_only", section.get("read_only", False)))
    editor = state.editors.get(name)
    if editor is None:
        wanted = str(options.get("language", "none")).lower()
        language = {k.lower(): v for k, v in shipped_languages().items()}.get(wanted)
        editor = state.editors[name] = TextEditor("", language=language, read_only=read_only)
        editor._bound_text = None
    text = str(getattr(model, attr, "") or "") if attr else ""
    if section.get("title"):
        _section_title(tr(str(section["title"])))

    ctx = _core.get_current_context()
    avail_w, avail_h = _w.get_content_region_avail()[:2]
    merged = {**section, **options}
    height = _spec.number(merged, "height", 240.0)
    stretch = _spec.number(merged, "stretch") or (1.0 if merged.get("expand") else 0.0)
    if stretch > 0.0:
        # Fills the room the rows after it leave, measured (emtk.layout.Fill),
        # rather than all of it -- which pushed those rows out of the region.
        from .layout import Fill

        fill = state.fills.setdefault(name, Fill(stretch))
        fill.weight = stretch
        minimum = _spec.number(merged, "min_height", 60.0) or 60.0
        box = ctx.layout.fill_box(fill, min(height, float(avail_h)), minimum, float(avail_w))
    else:
        box = ctx.layout.row(height=height, width=float(avail_w))
    state.rects[name] = tuple(box)
    editor, text_now = draw_editor(name, text, box=box, editor=editor,
                                   read_only=read_only, enabled=_enabled(model, name, section))
    # the description tooltip reads the item hover draw_editor's item_add registered
    _tooltip(section)
    # the keyboard owner mirrors into the form state (one name at most, as before):
    # draw_editor keeps the truth in the context's widget storage.
    focus_store = _core.get_current_context().get_storage(
        _core.get_current_context().get_id(f"##code-editor-store-{name}"))
    if focus_store.get("focus"):
        state.editor_focus = name
    elif state.editor_focus == name:
        state.editor_focus = None
    if attr and text_now != text and not read_only:
        setattr(model, attr, text_now)
        _edited(model, attr, text_now)
        state.used(name)


def _fold(section: dict, state: FormState) -> bool:
    """A collapsible container's header line; returns whether it is open.

    A compact header in the spirit of ImGui's ``CollapsingHeader``: the whole
    line is the button, a triangle (right when folded, down when open) and the
    title sit at its left, and it is a text line plus a little padding tall --
    lighter than a field, so it reads as a heading rather than as a control.
    Its background is the style's ``HEADER`` colour at a fraction of its
    alpha, stronger under the pointer and while held; a section's
    ``description`` is its tooltip.
    """
    title = str(section.get("title", ""))
    is_open = state.folds.get(title, not bool(section.get("collapsed", False)))
    ctx = _core.get_current_context()
    style = _core.get_style()
    pad_y = style.frame_padding[1] if _style.METRICS["panel_headers"] else \
        max(style.frame_padding[1] - 1.0, 1.0)
    height = _core.get_text_line_height() + 2.0 * pad_y
    box = ctx.layout.row(height=height)
    hovered, held, pressed = ctx.button_behavior(box, ctx.get_id(f"##fold-{title}"))
    if pressed:
        is_open = not is_open
        state.folds[title] = is_open
        state.used(f"{title}.fold")
    state.rects[f"{title}.fold"] = tuple(box)
    _tooltip(section)
    if _style.METRICS["panel_headers"]:
        # the title is the key of the fold in the spec and drawn translated
        _w._panel_header(ctx, box, ctx.get_id(f"##fold-{title}"), tr(title), is_open, hovered, held)
        return is_open
    x, y, w, h = box
    draw = _core.get_window_draw_list()
    role, share = ((_core.Col.HEADER_ACTIVE, 0.5) if held else
                   (_core.Col.HEADER_HOVERED, 0.45) if hovered else
                   (_core.Col.HEADER, 0.6))
    colour = tuple(style.color(role))
    alpha = colour[3] if len(colour) > 3 else 255
    draw.add_rect_filled((x, y), (x + w, y + h),
                         (*colour[:3], int(round(alpha * share))), style.frame_rounding)
    text_colour = style.color(_core.Col.TEXT)
    shown = tr(title)  # the fold is keyed by the spec's title, drawn translated
    th = _w.calc_text_size(shown)[1]
    mark = th * 0.5
    gap = style.item_inner_spacing[0] + 1.0
    left = x + style.frame_padding[0]
    cy = y + h / 2.0
    if is_open:
        draw.add_triangle_filled((left, cy - mark * 0.4), (left + mark, cy - mark * 0.4),
                                 (left + mark / 2.0, cy + mark * 0.5), text_colour)
    else:
        draw.add_triangle_filled((left + mark * 0.1, cy - mark / 2.0),
                                 (left + mark * 0.1, cy + mark / 2.0),
                                 (left + mark, cy), text_colour)
    draw.add_text((left + mark + gap, y + (h - th) / 2.0), text_colour, shown)
    return is_open


def draw_form(spec: dict, model: Any, state: FormState, titles: bool = True) -> None:
    """Draw a whole view spec into the current window.

    Parameters
    ----------
    spec : dict
        A parsed ``view.json`` (or a single panel section).
    model : object
        The object the fields read and write.
    state : FormState
        What the form keeps between frames.
    titles : bool
        Draw panel titles as caption lines. A host that frames each panel
        itself -- a titled box around it -- passes ``False``.
    """
    if _hidden(spec, model):
        return
    draw_sections(spec.get("sections") or [], model, state, _columns_of(spec), titles)
