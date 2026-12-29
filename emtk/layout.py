"""The cursor the painter-level controls are laid out against.

Why this exists
---------------
Every control in :mod:`.widgets` takes an explicit box -- ``draw(p, x, y, w,
h)`` -- and that is deliberate: it is why a control needs no global context, no
window stack and no "current" anything, and why it can be tested by handing it
four numbers. It is also why every *host* ends up writing the same arithmetic.
:mod:`.settings_editor` derives its own head, body and foot bands and then
walks ``row_y = body_y + offset * row_h``; :mod:`..density_window` carries
``_ROW``, ``_GAP`` and ``_PAD`` module constants and threads a running ``y``
through four ``_draw_*`` helpers, each of which has to remember to return the
next one. Three hosts, three private ideas of how far apart two rows sit.

The reference implementation solves this with a cursor: ``ItemSize`` advances
it by the item just laid out, ``SameLine`` puts the next item beside the last
instead of below it, ``Indent`` moves the left margin, ``BeginGroup`` /
``EndGroup`` make a run of items measure as one, and ``Columns`` splits the
width. That is what :class:`Layout` is.

What it is not
--------------
Not an immediate-mode context. The reference reaches ``GImGui`` -- a global --
from every one of those functions, and the whole point of the emtk port is
that there is exactly one code path and no ambient state: two panels drawn in
the same frame must not be able to see each other's cursor. So the cursor is an
*object the host threads through*, constructed with the box it lays out inside:

.. code-block:: python

    layout = Layout(p, x, y, w, h)
    title.draw(p, *layout.row())
    layout.separator()
    for setting in settings:
        control.draw(p, *layout.row())
    if layout.content_height() > h:
        ...  # the host now knows it needs a scrollbar

:class:`Layout` draws nothing. It reads ``p.line_height()`` once, to derive a
row height and an indent step, and after that it is arithmetic -- which is what
makes it testable against hand-computed rectangles.

Where the numbers come from
---------------------------
``ImGuiStyle`` in the reference's ``imgui.cpp``: ``ItemSpacing = (8, 4)``,
``FramePadding = (4, 3)``, ``IndentSpacing = 21`` (documented there as
"generally ``FontSize + FramePadding.x * 2``", which is how it is derived here
so it tracks the chrome's font rather than the reference's 13-pixel one), and
``SeparatorSize = 1``. emtk's own defaults are denser in two of them
(:data:`FRAME_PADDING` ``(4, 2)``, :data:`ITEM_SPACING` ``(8, 3)``); the
arithmetic is the reference's. The advance itself is ``ItemSize``:

.. code-block:: text

    line_y1     = IsSameLine ? CursorPosPrevLine.y : CursorPos.y
    line_height = max(CurrLineSize.y, CursorPos.y - line_y1 + size.y)
    CursorPos.x = trunc(Pos.x + Indent.x + ColumnsOffset.x)
    CursorPos.y = trunc(line_y1 + line_height + ItemSpacing.y)

including the truncation, which is what keeps a fractional row height from
smearing text off the pixel grid one row at a time.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from math import ceil, floor

from . import style as _style
from .painter import Painter

__all__ = [
    "FRAME_PADDING",
    "ITEM_SPACING",
    "Fill",
    "LayoutStyle",
    "Layout",
]

#: A rectangle, in the order every control's ``draw`` takes it.
Rect = tuple[float, float, float, float]

#: emtk's default metrics, shared by :class:`LayoutStyle` and
#: :class:`emtk.im_core.Style` so the two cannot drift. Denser than the
#: reference's ``FramePadding = (4, 3)`` / ``ItemSpacing = (8, 4)``: a field is
#: its text line plus 1.5 px above and below (still a comfortable hit target),
#: and lines are 2 px apart -- panels full of controls show more of them.
FRAME_PADDING = (3.0, 1.5)
ITEM_SPACING = (5.0, 2.0)


def _trunc(value: float) -> float:
    """The reference's ``IM_TRUNC``: drop the fraction, towards zero.

    Parameters
    ----------
    value : float
        The coordinate.

    Returns
    -------
    float
        ``value`` with its fractional part removed.
    """
    return float(int(value))


@dataclass
class LayoutStyle:
    """The spacing constants a :class:`Layout` lays out with.

    The defaults are the theme's (:data:`emtk.style.METRICS`), in pixels; without a theme
    :data:`FRAME_PADDING` and :data:`ITEM_SPACING`.

    Attributes
    ----------
    item_spacing_x, item_spacing_y : float
        Gap between two items on a line, and between two lines:
        :data:`ITEM_SPACING` (the reference's ``ItemSpacing`` is ``(8, 4)``).
    frame_padding_x, frame_padding_y : float
        Padding inside a framed control. Only the vertical half is used for
        layout -- it is what makes a row taller than its text -- but both are
        kept because the horizontal half is what ``indent_spacing`` derives
        from. :data:`FRAME_PADDING` (the reference's is ``(4, 3)``).
    indent_spacing : float or None
        How far :meth:`Layout.indent` moves the left margin. ``None`` takes the
        theme's; where that is zero, ``line_height + frame_padding_x * 2``, which is
        what the reference's ``IndentSpacing = 21`` is documented to be.
    separator_size : float
        Thickness of the rule :meth:`Layout.separator` reserves room for. The
        reference's ``SeparatorSize = 1``.
    separator_padding : float
        The room above and below that rule, besides the spacing of the lines.
    """

    item_spacing_x: float = field(default_factory=lambda: _style.METRICS["item_spacing"][0])
    item_spacing_y: float = field(default_factory=lambda: _style.METRICS["item_spacing"][1])
    frame_padding_x: float = field(default_factory=lambda: _style.METRICS["frame_padding"][0])
    frame_padding_y: float = field(default_factory=lambda: _style.METRICS["frame_padding"][1])
    indent_spacing: float | None = None
    separator_size: float = 1.0
    separator_padding: float = field(default_factory=lambda: _style.METRICS["rule_padding"])


@dataclass
class _GroupState:
    """What :meth:`Layout.begin_group` saves and :meth:`Layout.end_group` puts back."""

    cursor_x: float
    cursor_y: float
    prev_line_x: float
    prev_line_y: float
    max_x: float
    max_y: float
    indent: float
    group_offset: float
    curr_line_h: float
    same_line: bool
    text_base: float
    #: :attr:`Layout.text_drop` of the group's first line: what stands beside the group is level
    #: with its first line, not with its last.
    first_text_base: float = 0.0


@dataclass
class _ColumnState:
    """A live ``Columns()`` set: how wide, where the row started, which one is current."""

    count: int
    current: int
    off_min_x: float
    off_max_x: float
    line_min_y: float
    line_max_y: float
    host_max_x: float


class Layout:
    """A layout cursor over a box: ask it for the next row, and it advances.

    The host owns it, passes it around, and throws it away at the end of the
    frame (or calls :meth:`reset`). Nothing else can see it -- there is no
    global "current layout", because two panels drawn in one frame must not be
    able to disturb each other.

    Parameters
    ----------
    p : Painter
        Measured once, for :meth:`Painter.line_height`. Nothing is drawn.
    x, y, w, h : float
        The box to lay out inside. ``x, y`` is the top-left corner and where
        the cursor starts; the right edge ``x + w`` is what a full-width row
        reaches and what :meth:`avail` measures against.
    style : LayoutStyle, optional
        The spacing constants. Defaults to the reference's.

    Attributes
    ----------
    line_h : float
        One line of text, as the painter measures it.
    row_height : float
        The default height of a :meth:`row`: ``line_h + frame_padding_y * 2``,
        the reference's ``GetFrameHeight()``.
    indent_step : float
        How far one :meth:`indent` moves the margin.

    Examples
    --------
    >>> class P:                     # a painter that only has to measure
    ...     def line_height(self): return 12.0
    >>> layout = Layout(P(), 10.0, 20.0, 200.0, 300.0)
    >>> layout.row()
    (10.0, 20.0, 200.0, 16.0)
    >>> layout.row()
    (10.0, 39.0, 200.0, 16.0)
    >>> layout.content_height()
    35.0
    """

    def __init__(
        self,
        p: Painter,
        x: float,
        y: float,
        w: float,
        h: float,
        style: LayoutStyle | None = None,
    ) -> None:
        self.style = style if style is not None else LayoutStyle()
        self.line_h = float(p.line_height())
        self.row_height = self.line_h + self.style.frame_padding_y * 2.0
        self.indent_step = (
            _style.METRICS["indent"] or self.line_h + self.style.frame_padding_x * 2.0
            if self.style.indent_spacing is None
            else float(self.style.indent_spacing)
        )
        self.x = float(x)
        self.y = float(y)
        self.w = float(w)
        self.h = float(h)
        self._origin_x = float(x)
        self._origin_y = float(y)
        self._groups: list[_GroupState] = []
        self._columns: _ColumnState | None = None
        #: The layout this one is a part of, when its box ends where this one's
        #: does and it goes on laying out after this one is done -- a tab bar's
        #: body inside the window it sits in. What follows a :class:`Fill` is
        #: measured there, so the rows after the tab bar count too.
        self.enclosing: Layout | None = None
        #: The fills laid out in this region this frame, for :meth:`settle_fills`:
        #: ``(fill, bottom, height)`` in the order they were placed. A frame
        #: :meth:`reset` keeps them -- they are settled by whoever ends the region.
        self._fills: list[tuple[Fill, float, float]] = []
        #: Where the line below the last folding section begins (:meth:`end_section`).
        self._section_end: float | None = None
        #: ... and the line below the last rule (:meth:`separator`).
        self._rule_end: float | None = None
        self.reset()

    # ------------------------------------------------------------------ #
    # The cursor
    # ------------------------------------------------------------------ #
    def move_cursor_to(self, x: float, y: float) -> None:
        """Move the cursor without discarding what has been laid out.

        Parameters
        ----------
        x, y : float
            Where the next item goes, in screen space.

        Notes
        -----
        This is ``SetCursorScreenPos``, and it is deliberately *not*
        :meth:`reset`. Reset is what a host calls at the top of a frame: it
        re-homes the cursor and clears the accumulated extents, which is right
        when the frame is starting over and wrong in the middle of one. A
        cursor move inside a group that cleared ``_max_x``/``_max_y`` would
        make :meth:`end_group` measure only what came *after* the move.

        The box origin does move with the cursor, because that is what makes
        the rows after the move line up under it rather than under the panel --
        which is the reason callers reach for this in the first place.

        A move along a line that :meth:`same_line` continues stays on that line: text put at
        its right end is level with the controls at its left, and the line keeps its height.
        """
        max_x, max_y = self._max_x, self._max_y
        last_item = self._last_item
        origin_x, origin_y = self._origin_x, self._origin_y
        along = self._same_line and abs(float(y) - self._cursor_y) < 0.5
        line = (self._curr_line_h, self._text_base)
        self.reset(x, y, self.w, self.h)
        if along:
            self._curr_line_h, self._text_base = line
            self._same_line = True
        self._origin_x = origin_x
        self._origin_y = origin_y
        self._max_x = max(max_x, self._max_x)
        self._max_y = max(max_y, self._max_y)
        self._last_item = last_item

    def snap_cursor(self) -> float:
        """Let the next item begin on a whole pixel, as the rows after it do; returns how far it moved left.

        Unlike :meth:`move_cursor_to` it leaves the left edge of the rows below alone.
        """
        x = self._cursor_x
        self._cursor_x = _trunc(x)
        return x - self._cursor_x

    def reset(
        self,
        x: float | None = None,
        y: float | None = None,
        w: float | None = None,
        h: float | None = None,
    ) -> None:
        """Put the cursor back at the top-left, optionally in a new box.

        A host that keeps its :class:`Layout` between frames -- so that last
        frame's :meth:`content_height` is still readable while this frame is
        being laid out -- calls this at the top of its ``draw``.

        Parameters
        ----------
        x, y, w, h : float, optional
            A new box. Each defaults to the current one.
        """
        if x is not None:
            self.x = float(x)
            self._origin_x = float(x)
        if y is not None:
            self.y = float(y)
            self._origin_y = float(y)
        if w is not None:
            self.w = float(w)
        if h is not None:
            self.h = float(h)
        self._cursor_x = self.x
        self._cursor_y = self.y
        self._prev_line_x = self.x
        self._prev_line_y = self.y
        self._max_x = self.x
        self._max_y = self.y
        self._indent = 0.0
        self._group_offset = 0.0
        self._columns_offset = 0.0
        self._curr_line_h = 0.0
        self._prev_line_h = 0.0
        #: How far below the top of this line, and of the one before, the text of its controls is.
        self._text_base = 0.0
        self._prev_text_base = 0.0
        self._same_line = False
        self._last_item: Rect = (self.x, self.y, 0.0, 0.0)
        #: The item that ended the *current* line, if any -- what
        #: :meth:`line_avail` measures from. :meth:`new_line` clears it.
        self._line_item: Rect | None = None
        # Groups survive a cursor re-home: Dear ImGui code moves the cursor
        # inside an open group all the time (a centred title, a nudged row),
        # and wiping the group stack here made every such port lose its
        # balance. begin_child builds a fresh Layout, which is the real
        # "new region" boundary.
        self._columns = None

    @property
    def cursor(self) -> tuple[float, float]:
        """Where the next item would be placed, as ``(x, y)``."""
        return (self._cursor_x, self._cursor_y)

    @property
    def indent_x(self) -> float:
        """The current left margin, relative to the box's left edge."""
        return self._indent

    def advance(self, width: float, height: float) -> None:
        """Move the cursor past an item of this size. The reference's ``ItemSize``.

        Every other method here is written in terms of this one. A host that
        drew something the layout does not know about -- a hand-placed block,
        a control it sized itself -- calls this to keep the cursor honest.

        Parameters
        ----------
        width : float
            How far right the item reached. This is what a following
            :meth:`same_line` with no offset measures from, which is why
            :meth:`separator` passes zero: a rule spans the whole width but
            must not push the cursor off the right edge.
        height : float
            How tall the item was.
        """
        line_y1 = self._prev_line_y if self._same_line else self._cursor_y
        line_height = max(self._curr_line_h, self._cursor_y - line_y1 + float(height))
        if self._groups and abs(line_y1 - self._groups[-1].cursor_y) < 0.5:
            self._groups[-1].first_text_base = self._text_base

        self._prev_line_x = self._cursor_x + float(width)
        self._prev_line_y = line_y1
        self._cursor_x = _trunc(self.x + self._indent + self._columns_offset)
        # Scrolled rows can have negative screen coordinates. Floor keeps the
        # same pixel pitch on either side of zero; truncation adds a pixel to
        # each negative fractional row and changes the child's scroll range.
        self._cursor_y = float(floor(line_y1 + line_height + self.style.item_spacing_y))
        self._max_x = max(self._max_x, self._prev_line_x)
        # The last item occupies its final fractional pixel even though the
        # next cursor is snapped. Include that pixel, without trailing spacing.
        self._max_y = max(self._max_y, float(ceil(line_y1 + line_height)))

        self._prev_line_h = line_height
        self._curr_line_h = 0.0
        self._prev_text_base = self._text_base
        self._text_base = 0.0
        self._same_line = False

    @property
    def text_drop(self) -> float:
        """How far below the cursor text belongs to be level with the controls on its line.

        The reference's ``CurrLineTextBaseOffset``: a button is higher than a line of text by
        its padding, and text put beside it with :meth:`same_line` stands on the line of the
        button's own label. Zero at the start of a line, and where the cursor was moved.
        """
        beside = self._same_line and abs(self._cursor_y - self._prev_line_y) < 0.5
        return self._text_base if beside else 0.0

    # ------------------------------------------------------------------ #
    # Items
    # ------------------------------------------------------------------ #
    def row(self, height: float | None = None, width: float | None = None,
            drop: float | None = None) -> Rect:
        """The next row's rectangle, and advance past it.

        This is the method hosts live on: ``control.draw(p, *layout.row())``.

        Parameters
        ----------
        height : float, optional
            Row height. Defaults to :attr:`row_height`.
        width : float, optional
            Row width. Defaults to everything left to the right edge (of the
            current column, inside :meth:`columns`); a negative width is that
            much short of the edge. Pass a width when the row
            is going to be followed by :meth:`same_line` -- a full-width row
            leaves the cursor at the right edge, and the reference behaves the
            same way.
        drop : float, optional
            How far below the cursor the row begins. An item one line of text tall takes
            :attr:`text_drop`, any other zero.

        Returns
        -------
        tuple of float
            ``(x, y, w, h)``, in the order every control's ``draw`` takes it.
        """
        row_h = self.row_height if height is None else float(height)
        row_w = self.avail()[0] if width is None else float(width)
        if row_w < 0.0:
            # The reference's CalcItemWidth: a negative width is measured from
            # the right edge -- SetNextItemWidth(-1) is "fill the row, less a
            # pixel". Taken literally it was a box of negative width, and the
            # field (a file dialog's name field) was not there at all.
            row_w = max(1.0, self.avail()[0] + row_w)
        if drop is None:
            drop = self.text_drop if abs(row_h - self.line_h) <= 0.5 else 0.0
        if self.line_h < row_h < self.line_h * 1.9:
            # one line of text with room around it: a button, a field, a check box
            self._text_base = max(self._text_base, (row_h - self.line_h) * 0.5)
        box = (self._cursor_x, self._cursor_y + drop, row_w, row_h)
        self.advance(row_w, row_h + drop)
        self._last_item = box
        self._line_item = box
        return box

    def begin_section(self) -> bool:
        """Leave the room of the theme (``section_spacing``) above a folding section or the title of a
        group: none at the top of a panel, a group or a cell, beside another control, and directly below
        a folding section, so that closed ones stand close.

        Returns whether the heading draws a line of its own: not directly below a rule."""
        room, at = _style.METRICS["section_spacing"], self._cursor_y
        ruled = room > 0.0 and self._rule_end is not None and abs(at - self._rule_end) < 0.5
        if room <= 0.0 or self._same_line or ruled or at <= self._origin_y + 0.5:
            return not ruled
        tops = [group.cursor_y for group in self._groups[-1:]]
        if self._columns is not None:
            tops.append(self._columns.line_min_y)
        if self._section_end is not None:
            tops.append(self._section_end)
        if all(abs(at - top) >= 0.5 for top in tops):
            self._cursor_y = at + room
        return True

    def end_section(self) -> None:
        """The heading of a folding section is laid out: what comes next stands below it."""
        self._section_end = self._cursor_y

    def spacing(self) -> None:
        """Leave a gap between two groups of rows: ``group_spacing`` of the theme and the spacing of
        the rows. The reference's ``Spacing()`` -- ``ItemSize(0, 0)``."""
        self.advance(0.0, _style.METRICS["group_spacing"])

    def dummy(self, w: float, h: float) -> Rect:
        """Reserve a rectangle without drawing in it. The reference's ``Dummy()``.

        Parameters
        ----------
        w, h : float
            The size to reserve.

        Returns
        -------
        tuple of float
            The reserved ``(x, y, w, h)``, so the caller can draw into it if it
            turns out it wants to after all.
        """
        box = (self._cursor_x, self._cursor_y, float(w), float(h))
        self.advance(float(w), float(h))
        self._last_item = box
        self._line_item = box
        return box

    def new_line(self) -> None:
        """End the current line, whether or not anything was put on it.

        The reference's ``NewLine()``: a line that already has items keeps its
        own height (``ItemSize(0, 0)``); an empty one gets a blank text line
        (``ItemSize(0, FontSize)``) so that two ``new_line`` calls in a row are
        two visible gaps rather than one.
        """
        self._same_line = False
        self._line_item = None
        if self._curr_line_h > 0.0:
            self.advance(0.0, 0.0)
        else:
            self.advance(0.0, self.line_h)

    def separator(self, thickness: float | None = None) -> Rect:
        """Reserve the rule between two groups of rows.

        Draws nothing -- hand the rectangle to
        :class:`~emtk.widgets.basic.Separator`, which is the control
        that knows what a rule looks like (and how to sit a caption in one).

        Parameters
        ----------
        thickness : float, optional
            Height to reserve. Defaults to :attr:`LayoutStyle.separator_size`.

        Returns
        -------
        tuple of float
            ``(x, y, w, thickness)``, spanning to the right edge.

        Notes
        -----
        The reference's ``SeparatorEx`` spans ``CursorPos.x`` to
        ``WorkRect.Max.x`` but feeds ``ItemSize(ImVec2(0.0f, thickness))`` --
        zero width -- to the layout, with the comment *"We don't provide our
        width to the layout so that it doesn't get feed back into AutoFit"*.
        That is ported as-is: a rule does not widen the panel that contains it.
        """
        rule = self.style.separator_size if thickness is None else float(thickness)
        above = self.style.separator_padding
        box = (self._cursor_x, self._cursor_y + above,
               max(self._work_right() - self._cursor_x, 0.0), rule)
        self.advance(0.0, rule + 2.0 * above)
        self._rule_end = self._cursor_y
        self._last_item = box
        self._line_item = box
        return box

    # ------------------------------------------------------------------ #
    # Placement
    # ------------------------------------------------------------------ #
    def same_line(self, offset: float = 0.0, spacing: float | None = None) -> None:
        """Put the next item beside the previous one instead of below it.

        The two forms are **not** the same rule, and that is the reference's
        design rather than an accident:

        ==================  ==========================================
        ``offset == 0``     right after the previous item, default gap
                            ``item_spacing_x``
        ``offset != 0``     at ``offset`` from the box's left edge (plus
                            any group and column offset), default gap
                            **zero**
        ==================  ==========================================

        The second form is how a column of aligned labels is built -- the
        offset is an absolute position, so a gap on top of it would be a
        surprise; the first is how two buttons are put side by side, where the
        gap is the whole point. Both take the previous line's ``y``, so the two
        items line up.

        Parameters
        ----------
        offset : float, optional
            Distance from the box's left edge. Zero (the default) means "right
            after the previous item".
        spacing : float, optional
            Override the gap. ``None`` takes the default for the form in use.
        """
        if offset != 0.0:
            gap = 0.0 if spacing is None or spacing < 0.0 else float(spacing)
            self._cursor_x = (
                self.x + float(offset) + gap + self._group_offset + self._columns_offset
            )
        else:
            gap = self.style.item_spacing_x if spacing is None or spacing < 0.0 else float(spacing)
            self._cursor_x = self._prev_line_x + gap
        self._cursor_y = self._prev_line_y
        self._curr_line_h = self._prev_line_h
        self._text_base = self._prev_text_base
        self._same_line = True

    def indent(self, width: float | None = None) -> None:
        """Move the left margin right by one step.

        Parameters
        ----------
        width : float, optional
            How far. Defaults to :attr:`indent_step`.
        """
        step = self.indent_step if not width else float(width)
        self._indent += step
        self._cursor_x = self.x + self._indent + self._columns_offset

    def unindent(self, width: float | None = None) -> None:
        """Move the left margin back left by one step.

        Parameters
        ----------
        width : float, optional
            How far. Defaults to :attr:`indent_step`, so that an
            :meth:`indent` / :meth:`unindent` pair returns to exactly where it
            started.
        """
        step = self.indent_step if not width else float(width)
        self._indent -= step
        self._cursor_x = self.x + self._indent + self._columns_offset

    # ------------------------------------------------------------------ #
    # Groups
    # ------------------------------------------------------------------ #
    def begin_group(self) -> None:
        """Start measuring a run of items as one.

        Inside a group the left margin is locked to wherever the cursor was,
        so a group opened after :meth:`same_line` lays out down its own edge
        rather than the panel's. :meth:`end_group` gives back the bounding box
        of everything laid out in between -- which is what a host needs to draw
        a frame around it, or to hit-test it as a unit.
        """
        self._groups.append(
            _GroupState(
                cursor_x=self._cursor_x,
                cursor_y=self._cursor_y,
                prev_line_x=self._prev_line_x,
                prev_line_y=self._prev_line_y,
                max_x=self._max_x,
                max_y=self._max_y,
                indent=self._indent,
                group_offset=self._group_offset,
                curr_line_h=self._curr_line_h,
                same_line=self._same_line,
                text_base=self._text_base,
            )
        )
        self._group_offset = self._cursor_x - self.x - self._columns_offset
        self._indent = self._group_offset
        self._max_x = self._cursor_x
        self._max_y = self._cursor_y
        self._curr_line_h = 0.0

    def end_group(self) -> Rect:
        """Close the group and return its bounding box.

        The group then advances the cursor as a single item of that size, so
        the row after it clears the whole group and a :meth:`same_line` after
        it lands beside the group's right edge.

        Returns
        -------
        tuple of float
            ``(x, y, w, h)`` spanning every item in the group, including ones
            placed with :meth:`same_line`.

        Raises
        ------
        RuntimeError
            If there is no open group. Unbalanced groups are the one way to
            corrupt a layout silently -- the margin stays where the group left
            it and every row after it is wrong -- so this is loud.
        """
        if not self._groups:
            raise RuntimeError("end_group() without begin_group()")
        saved = self._groups.pop()
        last_x, last_y, last_w, last_h = self._last_item
        bb_max_x = max(self._max_x, last_x + last_w, saved.cursor_x)
        bb_max_y = max(self._max_y, last_y + last_h, saved.cursor_y)
        box = (
            saved.cursor_x,
            saved.cursor_y,
            bb_max_x - saved.cursor_x,
            bb_max_y - saved.cursor_y,
        )

        self._cursor_x = saved.cursor_x
        self._cursor_y = saved.cursor_y
        self._prev_line_x = saved.prev_line_x
        self._prev_line_y = saved.prev_line_y
        self._max_x = max(saved.max_x, bb_max_x)
        self._max_y = max(saved.max_y, bb_max_y)
        self._indent = saved.indent
        self._group_offset = saved.group_offset
        self._curr_line_h = saved.curr_line_h
        self._same_line = saved.same_line
        self._text_base = max(saved.text_base, saved.first_text_base)

        self.advance(box[2], box[3])
        self._last_item = box
        self._line_item = box
        return box

    # ------------------------------------------------------------------ #
    # Columns
    # ------------------------------------------------------------------ #
    def columns(self, count: int) -> None:
        """Split the remaining width into ``count`` equal columns.

        Items go into the current column until :meth:`next_column`; wrapping
        past the last column starts a new row below the *tallest* column, so
        columns of unequal length still line up underneath.

        Parameters
        ----------
        count : int
            How many columns. ``1`` ends the current set, which is exactly what
            the reference's ``Columns(1)`` does. Re-declaring the same count is
            a no-op, so a host may call this every frame.

        Notes
        -----
        The reference divides ``[OffMinX, OffMaxX]`` evenly
        (``OffsetNorm = n / count``) and then insets each column by
        ``column_padding = ItemSpacing.x``: the left edge of column *n* is
        ``Pos.x + Indent + n * column_width`` and its right edge is
        ``column_width - 2 * padding`` further on. ``OffMinX`` is pulled
        ``padding`` left of the indent, which is what makes the last column
        stop one padding short of the right edge instead of touching it.
        """
        count = int(count)
        if count < 1:
            raise ValueError("columns(count) needs at least one column")
        if self._columns is not None and self._columns.count == count:
            return
        if self._columns is not None:
            self.end_columns()
        if count == 1:
            return
        padding = self.style.item_spacing_x
        off_min = self._indent - padding
        self._columns = _ColumnState(
            count=count,
            current=0,
            off_min_x=off_min,
            off_max_x=max(self.w, off_min + 1.0),
            line_min_y=self._cursor_y,
            line_max_y=self._cursor_y,
            host_max_x=self._max_x,
        )
        self._columns_offset = 0.0
        self._cursor_x = _trunc(self.x + self._indent + self._columns_offset)

    def next_column(self) -> None:
        """Move to the next column, wrapping to a new row after the last one."""
        columns = self._columns
        if columns is None:
            return
        columns.current = (columns.current + 1) % columns.count
        columns.line_max_y = max(columns.line_max_y, self._cursor_y)
        if columns.current > 0:
            # Columns 1+ ignore the indent, by cancelling it out.
            self._columns_offset = (
                self._column_offset(columns.current) - self._indent + self.style.item_spacing_x
            )
        else:
            self._columns_offset = 0.0
            self._same_line = False
            columns.line_min_y = columns.line_max_y
        self._cursor_x = _trunc(self.x + self._indent + self._columns_offset)
        self._cursor_y = columns.line_min_y
        self._curr_line_h = 0.0

    def end_columns(self) -> None:
        """Close the column set, leaving the cursor below the tallest column."""
        columns = self._columns
        if columns is None:
            return
        columns.line_max_y = max(columns.line_max_y, self._cursor_y)
        self._cursor_y = columns.line_max_y
        # Columns do not grow the panel that contains them.
        self._max_x = columns.host_max_x
        self._columns = None
        self._columns_offset = 0.0
        self._cursor_x = _trunc(self.x + self._indent)

    @property
    def column_index(self) -> int:
        """Which column items are going into; ``0`` when there is no column set."""
        return 0 if self._columns is None else self._columns.current

    @property
    def column_count(self) -> int:
        """How many columns are open; ``1`` when there is no column set."""
        return 1 if self._columns is None else self._columns.count

    def _column_offset(self, index: int) -> float:
        """Left edge of column ``index``, relative to the box's left edge.

        Parameters
        ----------
        index : int
            Column number. ``count`` is valid and gives the right edge of the
            last column, which is how the reference measures widths.

        Returns
        -------
        float
            The offset.
        """
        columns = self._columns
        if columns is None:
            return 0.0
        span = columns.off_max_x - columns.off_min_x
        return columns.off_min_x + span * (index / columns.count)

    # ------------------------------------------------------------------ #
    # Filling the room left
    # ------------------------------------------------------------------ #
    def region(self) -> Layout:
        """The outermost layout whose box ends where this one's does."""
        layout = self
        while layout.enclosing is not None:
            layout = layout.enclosing
        return layout

    def add_fill(self, fill: Fill, box: Rect) -> None:
        """Record that *fill* was just laid out as *box*, for :meth:`settle_fills`.

        A fill placed twice in one region before it settles (a host that never
        ends the region) keeps only its latest place.
        """
        region = self.region()
        bottom = float(box[1]) + float(box[3])
        region._fills = [r for r in region._fills if r[0] is not fill]
        region._fills.append((fill, bottom, float(box[3])))

    def fill_box(self, fill: Fill, first: float, minimum: float = 0.0,
                 width: float | None = None) -> Rect:
        """Lay out *fill* as the next row, as tall as :meth:`Fill.height` says.

        The one call a hand-drawn stretchable item needs: it takes the next
        row at the fill's height and records it for :meth:`settle_fills`.
        """
        height = fill.height(self.avail()[1], first, minimum)
        box = self.row(height=height, width=width)
        self.add_fill(fill, box)
        return box

    def settle_fills(self) -> bool:
        """Measure what was laid out after each fill; tell it for the next frame.

        Called when the region is done -- :meth:`emtk.im_core.Context.end_child`,
        ``end`` and ``end_frame`` -- so :attr:`content_height` is the region's
        last row. Each fill learns the height of everything after it, the fills
        after it excluded (they share the room by weight, see :meth:`Fill.height`).

        Returns
        -------
        bool
            Whether a fill learned something new -- the frame just drawn laid it
            out wrong and the host should draw another.
        """
        records, self._fills = self._fills, []
        changed = False
        for index, (fill, bottom, _) in enumerate(records):
            later = records[index + 1:]
            tail = float(ceil(max(self._max_y - bottom - sum(r[2] for r in later), 0.0)))
            weight = float(sum(r[0].weight for r in later))
            if fill.tail != tail or fill.later != weight:
                fill.tail, fill.later = tail, weight
                changed = True
        return changed

    # ------------------------------------------------------------------ #
    # Measurement
    # ------------------------------------------------------------------ #
    def _work_right(self) -> float:
        """The x the current row may reach: the box's right edge, or the column's."""
        if self._columns is None:
            return self.x + self.w
        right = self.x + self._column_offset(self._columns.current + 1)
        return right - self.style.item_spacing_x

    def avail(self) -> tuple[float, float]:
        """How much room is left from the cursor, as ``(width, height)``.

        The reference's ``GetContentRegionAvail()``. Never negative: a cursor
        already past the edge reports zero rather than a width that would draw
        a control inside out.

        Returns
        -------
        tuple of float
            ``(width, height)``.
        """
        return (
            max(self._work_right() - self._cursor_x, 0.0),
            max(self._origin_y + self.h - self._cursor_y, 0.0),
        )

    def line_avail(self) -> float:
        """How much room the *current line* has left, in pixels.

        After an item the cursor returns to the row start, so :meth:`avail`
        again reads the full width — which is correct for laying out a
        full-width control and exactly wrong for "does the next control still
        fit beside the last one?" That test is the toolbar-wrap idiom the
        reference's own demos spell out: the last item's right edge plus one
        spacing against the work rect. This is that measurement, so callers
        stop re-deriving it (and stop deriving it wrong with :meth:`avail`).

        Zero while nothing has been placed on the line yet — the seed
        ``(x, y, 0, 0)`` rect is not an item.
        """
        item = self._line_item
        if item is None:
            return 0.0
        last_right = item[0] + item[2]
        return max(self._work_right() - last_right - self.style.item_spacing_x, 0.0)

    def content_width(self) -> float:
        """How wide everything laid out so far reached, from the box's left edge."""
        return self._max_x - self._origin_x

    def content_height(self) -> float:
        """How tall everything laid out so far was, from the box's top edge.

        This is what a host tests against its own height to decide whether it
        needs a scrollbar -- the reference sizes its windows off exactly this
        (``CursorMaxPos - CursorStartPos``). The trailing item spacing after
        the last row is not counted, so a panel whose rows exactly fill it does
        not report itself one gap too tall and grow a scrollbar for nothing.
        """
        return self._max_y - self._origin_y


class Fill:
    """An item that takes the height left in its region, less what follows it.

    An expanding table is drawn before the rows under it (a button row, a
    status line), so in the frame it is laid out it cannot know how tall they
    are. A fill remembers: :meth:`Layout.settle_fills` measures, at the end of
    the region, how far the content went past the fill, and the next frame's
    :meth:`height` leaves exactly that much free. What follows never changes
    height with the fill, so the measurement is final after one frame and the
    fill does not move again until the rows after it do (a translation, a
    label that wraps under its field, a resize that re-flows a button row) --
    each of which is again one frame to settle. That replaces a hand-set
    "reserve" number, which was wrong the moment anything below changed size.

    Attributes
    ----------
    tail : float or None
        Height of what was laid out after the fill last frame (the other fills
        after it excluded); ``None`` before its first frame.
    later : float
        The summed :attr:`weight` of the fills after it in the same region.
        They share the room with it in proportion to their weights.
    weight : float
        This fill's share of the room: two fills of weights 1 and 2 in one
        region get a third and two thirds of what the fixed rows leave.
    """

    __slots__ = ("tail", "later", "weight")

    def __init__(self, weight: float = 1.0) -> None:
        self.tail: float | None = None
        self.later = 0.0
        self.weight = max(float(weight), 1e-6)

    def height(self, avail: float, first: float, minimum: float = 0.0) -> float:
        """The fill's height this frame.

        Parameters
        ----------
        avail : float
            The room from the cursor to the bottom of the region.
        first : float
            The height to use before anything has been measured (the first
            frame), capped by *avail*.
        minimum : float
            Never smaller than this; what follows then runs past the region and
            scrolls with it, rather than the fill vanishing.

        Returns
        -------
        float
            A whole number of pixels, so the measurement cannot wobble by a
            rounding pixel from frame to frame.
        """
        if self.tail is None:
            height = min(float(first), float(avail))
        else:
            height = (float(avail) - self.tail) * self.weight / (self.weight + self.later)
        return float(max(floor(height), float(minimum)))
