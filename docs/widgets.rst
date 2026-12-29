Widget guide
=============

The families below are the ones |CONTROL_MODULES| enumerates. Each
module is documented in the API reference (generated from its docstrings);
this page gives the shape of each family and a runnable example.

.. contents::

Text
----

``widgets.text`` draws strings in the seven layouts the reference
distinguishes: plain text, coloured, disabled, wrapped, bulleted, labelled
and separated.

.. image:: _screenshots/text.png
   :width: 320px
   :alt: Plain, coloured, disabled text and a bullet item

::

    painter = RecordingPainter()
    with im.frame(painter, (0, 0, 300, 200)):
        im.begin("Text")
        im.text("plain")
        im.text_colored((255, 200, 50), "coloured")
        im.text_disabled("dimmed")
        im.bullet_text("bulleted")
        im.separator()
        im.end()

    assert "plain" in painter.strings
    assert "coloured" in painter.strings

Sub- and superscripts are written with braces: ``"I_{DD}"``, ``"R_{0} [Å]"``, ``"x^{2}"``. This holds for
labels, text, axis names and legends. A script is Unicode's own glyph where there is one, and otherwise the
same letters, smaller and lower. ``my_file.txt`` has no braces and stays as it is; ``\\_{`` stands for the
characters themselves. Formulas in Markdown (``$I_{DD}$``) are set the same way; inline code is shown as
written.

::

    painter = RecordingPainter()
    with im.frame(painter, (0, 0, 300, 200)):
        im.text("R_{0} and I_{DD}")

    assert painter.strings == ["R₀ and I", "DD"]

Basic
------

``widgets.basic`` carries the foundational controls: :class:`Button`,
:class:`Checkbox`, :class:`SliderFloat`, :class:`ProgressBar`,
:class:`TreeNode`, :class:`Separator`, :class:`Toggle`,
:class:`RadioGroup`, :class:`InputInt`, :class:`Combo`,
:class:`ListBox`, :class:`Table`, :class:`Tabs`, :class:`TextInput`,
:class:`Tooltip`, :class:`ColorEdit4`, :class:`PlotLines`,
:class:`Histogram`, :class:`ScrollBar`, and the layout helper
:func:`fit_text`.

These are retained controls: they own their state and draw into a box.
The immediate-mode functions in ``im`` are the other shape.

.. image:: _screenshots/basic.png
   :width: 320px
   :alt: A checkbox, three kinds of button and a progress bar

::

    painter = RecordingPainter()
    with im.frame(painter, (0, 0, 300, 200)):
        im.begin("Basic")
        im.checkbox("enabled", True)
        im.progress_bar(0.7, (0, 0, -1, 0))
        im.end()

    assert len(painter.fills) > 0

Buttons
-------

``widgets.buttons`` adds :class:`SmallButton` (no vertical frame padding,
sits inside a line of text), :class:`InvisibleButton` (a hit box that
paints nothing), :class:`ArrowButton` (a framed button with a triangular
arrow), :class:`CheckboxFlags` (a checkbox over a bitmask, with the
reference's *mixed* state), and :class:`RadioButton`.

::

    painter = RecordingPainter()
    with im.frame(painter, (0, 0, 300, 200)):
        im.begin("Buttons")
        im.button("Normal")
        im.small_button("Small")
        im.arrow_button("arrow", im.Dir.LEFT)
        im.end()

    assert "Normal" in painter.strings
    assert "Small" in painter.strings

Sliders
--------

``widgets.sliders`` ports the full slider family: horizontal and vertical,
float and integer, linear and logarithmic, single and multi-component, and
:func:`slider_angle` (radians stored, degrees shown). The reference's
``ScaleRatioFromValueT`` / ``ScaleValueFromRatioT`` pair is ported
faithfully, including the awkward half: a logarithmic slider cannot take
``log(0)``, so the bounds are fudged away from zero by an epsilon derived
from the format string's precision.

.. image:: _screenshots/sliders.png
   :width: 360px
   :alt: Float, integer and angle sliders

::

    painter = RecordingPainter()
    with im.frame(painter, (0, 0, 300, 200)):
        im.begin("Sliders")
        changed, f = im.slider_float("float", 0.5, 0.0, 1.0)
        changed, i = im.slider_int("int", 5, 0, 100)
        im.end()

    assert isinstance(f, float)
    assert isinstance(i, int)

Drag
----

``widgets.drag`` provides scrubbing controls: a number you scrub rather
than a slider you aim. The box is only where the gesture *starts*; from
then on the value moves by the mouse's delta, scaled by ``v_speed``. An
integer drag at a tenth of a unit per pixel would round every single event
to zero and never move at all — the reference fixes this with an
accumulator (``g.DragCurrentAccum``), ported faithfully here.

::

    painter = RecordingPainter()
    with im.frame(painter, (0, 0, 300, 200)):
        im.begin("Drag")
        changed, v = im.drag_float("drag", 1.0, 0.01)
        im.end()

    assert isinstance(v, float)

Inputs
------

``widgets.inputs`` ports the reference's scalar editor: a field you type a
number into, with optional ``-``/``+`` buttons and a printf format that
decides both how the value is shown and how the typed string is read back.
Also carries ``InputTextMultiline`` and ``InputTextWithHint``.

The end of an edit
~~~~~~~~~~~~~~~~~~

A field reports every letter as a change. To use a value only once it is
complete, ask the item that was drawn last:

- ``im.is_item_active()`` is true while the field has the caret or a slider is
  held,
- ``im.is_item_deactivated_after_edit()`` is true in the one frame in which an
  edited field is left, by Enter, Tab or a click elsewhere, or an edited slider
  is let go.

::

    name = "Donor only"
    painter = RecordingPainter()
    with im.frame(painter, (0, 0, 300, 60)):
        im.begin("Sample")
        changed, name = im.input_text("name", name)
        if im.is_item_deactivated_after_edit():
            print("store", name)
        im.end()

Text editing shortcuts
----------------------

Every emtk text entry -- ``im.input_text`` and view-form fields, a combo
list's filter, DataTable cells and filter, the retained inputs -- edits
through :class:`emtk.widgets.text_field.TextField`, so the shortcuts are the
same everywhere; the code editor follows the same table. Hosts deliver the
*primary* modifier as ``CONTROL_MODIFIER`` (``io.key_ctrl``): Command on a
Mac (the browser's client, read from ``navigator``), Ctrl elsewhere;
``emtk.keys.mac_behaviors()`` says which, ``set_mac_behaviors()`` forces it.

=====================  ======================  ==========================
action                 Mac                     Windows / Linux
=====================  ======================  ==========================
select all             Cmd+A                   Ctrl+A
copy / cut / paste     Cmd+C / X / V           Ctrl+C / X / V
undo                   Cmd+Z                   Ctrl+Z
redo                   Cmd+Shift+Z             Ctrl+Y, Ctrl+Shift+Z
word left / right      Option+Left / Right     Ctrl+Left / Right
line start / end       Cmd+Left / Right,       Home / End
                       Home / End, Ctrl+A / E
delete word            Option+Backspace        Ctrl+Backspace / Delete
delete to line start   Cmd+Backspace           --
=====================  ======================  ==========================

Shift with any movement extends the selection, typing or pasting replaces
it, Backspace and Delete remove it; a click places the caret, a drag
selects, a double click selects a word and a triple click everything. On a
Mac Control-A/E/B/F/D/H/K keep their Emacs meaning, as in a Cocoa field --
so Control-A is line start there, not select all. The command line is a
readline prompt and keeps Ctrl/Cmd+A as line start on every platform.

Filtered lists
--------------

A filter above a list stays in sight while the list scrolls:
``im.begin_filtered_list(id, text, hint)`` draws the field in the parent and
opens the list as a ``begin_child`` in the height left (or ``height=``), so
the rows scroll -- and are clipped -- under it; close it with
``im.end_filtered_list()``. Anything drawn before it (a toolbar) is fixed
too. Escape clears the field (a second Escape lets go of the keyboard), Down
moves into the list, Up/Down walk its entries with the focused one scrolled
into view, Enter activates it and Up on the first entry returns to the
field. ``im.filter_field`` is the field alone. A ``DataTable`` keeps its
filter and header above its rows, and pins them to the top of a scrolled
parent (a ``fit_rows`` table in a long form)::

    changed, query = im.begin_filtered_list("tools", query, "Filter tools")
    for name in names:
        if query.casefold() in name.casefold():
            im.selectable(name)
    im.end_filtered_list()

The clipboard is :mod:`emtk.clipboard` (``copy`` / ``paste``): Qt hosts use
``QClipboard``, the Tk host its root, a glfw window glfw's clipboard, other
native windows ``pbcopy``/``pbpaste``, ``wl-copy``/``xclip`` or ``clip``/
``Get-Clipboard``. In a page ``boot.js`` lets the browser raise its
``copy``/``cut``/``paste`` events for Cmd/Ctrl+C/X/V and forwards them with
their text (``WebPage.copy`` / ``WebPage.paste``), preventing the browser's
default only when the app took the shortcut.
``copy_image(png)`` puts a picture on the clipboard (a plot to paste into a
slide): Qt hosts through ``QClipboard.setImage``, otherwise AppleScript's
``PNGf`` on macOS, ``System.Windows.Forms.Clipboard`` on Windows and
``wl-copy``/``xclip`` with ``image/png`` on Linux.

Colour
------

``widgets.color`` ports the reference's colour family: a swatch
(:class:`ColorButton`), a numeric editor (:class:`ColorEdit4` and
:class:`ColorEditRGB`), and a saturation/value picker with a hue bar
(:class:`ColorPicker4`). The hue-state bug is avoided structurally:
:class:`ColorState` holds H, S, V and the byte triple side by side, so a
drag on the hue bar cannot snap to red at the white or black edge.

Selection
----------

``widgets.selection`` ports :class:`Selectable`,
:class:`CollapsingHeader`, and the multi-select model
(:class:`MultiSelectState`) that turns clicks plus modifiers into
selection requests.

.. image:: _screenshots/selection.png
   :width: 320px
   :alt: Collapsing headers and selectable rows

::

    painter = RecordingPainter()
    with im.frame(painter, (0, 0, 300, 200)):
        im.begin("Selection")
        im.selectable("option A")
        im.selectable("option B")
        im.collapsing_header("Section")
        im.end()

    assert "option A" in painter.strings

List view
----------

``widgets.list_view`` provides virtualised lists: the view asks the model
for the rows it is about to draw and no others, so a list of a hundred
thousand rows costs the same as a list of twenty.

Menus
------

``widgets.menus`` ports :class:`MenuBar`, :class:`Menu`,
:class:`MenuItem`, :class:`Popup`, and :class:`PopupModal`.

.. image:: _screenshots/menus.png
   :width: 360px
   :alt: A menu bar with the View menu open, its items showing shortcuts

Tabs
----

``widgets.tabs`` ports the reference's full tab bar: measured per-tab
widths, shrinking (the widest tab pays first), scrolling (with the
selected tab kept visible), and reordering by drag.

.. image:: _screenshots/tabs.png
   :width: 320px
   :alt: A tab bar with three tabs, the first selected

Tables
------

``widgets.tables`` ports the reference's data table: sized, resized,
reordered, multi-sorted, frozen, clipped.

.. image:: _screenshots/table.png
   :width: 360px
   :alt: A data table with three columns and four rows

::

    painter = RecordingPainter()
    with im.frame(painter, (0, 0, 300, 200)):
        im.begin("Table")
        im.begin_table("t", 3)
        for col in range(3):
            im.table_setup_column(f"Col {col}")
        im.table_headers_row()
        im.table_next_row()
        for col in range(3):
            im.table_next_column()
            im.text(f"{col}")
        im.end_table()
        im.end()

A table with ``SCROLL_Y`` and a height scrolls inside that height, and
``table_setup_scroll_freeze(0, 1)`` keeps its header in place. A height below
zero leaves that much room under the table. ``ROW_BG`` shades every second
row, and ``ListClipper`` draws only the rows in view::

    from emtk.flags import TableFlags

    painter = RecordingPainter()
    with im.frame(painter, (0, 0, 300, 200)):
        im.begin("Files")
        flags = TableFlags.SCROLL_Y | TableFlags.ROW_BG
        if im.begin_table("files", 2, flags, (0, -24)):
            im.table_setup_scroll_freeze(0, 1)
            im.table_setup_column("File")
            im.table_setup_column("Photons")
            im.table_headers_row()
            for number in range(500):
                im.table_next_row()
                im.table_next_column()
                im.text(f"m{number:03d}.ptu")
                im.table_next_column()
                im.text(f"{1000 * number}")
            im.end_table()
        im.text("500 files")
        im.end()

Tables do not scroll sideways: ``SCROLL_X`` and frozen columns have no effect.

Declared tables
---------------

``widgets.data_table`` draws the tables a ChiSurf ``view.json`` declares --
``{"type": "table"}`` and ``{"type": "custom", "key": "data_table"}`` -- the
way AutoForm's Qt renderer reads them: records or named arrays from a model
``source``, column specs, values sorted as values, selection into
``selected_call``, and a refresh that notices a source growing while a
computation streams. A column with ``"display": "bar"`` and a ``range`` draws
its value as a bar under the text (diverging, coloured by sign, when the range
spans zero). :func:`emtk.widgets.view_spec.table_bindings` and
:class:`emtk.widgets.view_spec.ViewSpecPanel` render them from a retained
panel; :mod:`emtk.view_form` draws them in an immediate-mode form.

``ViewSpecPanel`` hosts an inner ``ImApp`` and uses ``view_form.draw_sections``
for its settings. A spec's ``n_col`` packs fields into rows, and their ``weight``
shares the available width; ``width``, ``min_width`` and ``wrap_before`` follow
the same rules as an immediate-mode form. For example, two fields with weights
1 and 3 receive control widths in a 1:3 ratio when their minimum widths fit.
A ``button_row`` with ``weight: 1`` stretches to fill its row.

In the themes that set forms in columns (:doc:`themes`), a form with one field to
a line sets its short fields side by side while there is room: numbers, fields
with a ``width``, and choices whose longest option has at most 28 characters. A
choice is as wide as its longest option needs, whichever is chosen, and keeps its
line when it is wider than a column. ``weight`` gives it the line in any case::

    {"type": "choice", "attr": "model", "label": "Model", "options_source": "models"},
    {"type": "value", "attr": "bins", "label": "Bins", "kind": "int"},
    {"type": "choice", "attr": "file", "label": "File", "options_source": "files", "weight": 1}

A ``custom`` section is drawn by the host over the whole line. With a ``label`` it
is a row of the form: its caption stands in the column of the captions, and the
host's function gets the width that is left::

    {"type": "custom", "key": "swatches", "label": "Colours"}

When a numeric section omits ``style``, the panel preserves its former integer
stepper or float slider, with default bounds 0–100 or 0–1 respectively. An
explicit ``style`` wins. This normalization uses a copy of the section and does
not change the spec or the defaults of ``view_form.draw_form``.

The panel retains the group selector and setting search above the fields.
Descriptions are hover tooltips. Tables retain filtering, sorting, selection
callbacks and source refresh, with expanding tables sharing the remaining
height. In a form drawn by ``view_form``, an ``expand`` table leaves exactly
the room the rows after it take (fields, a button row, a status line drawn by
the host): they are measured at the end of the region -- the window, child or
the frame -- and the table is laid out to fit from the next frame on
(``emtk.layout.Fill``). There is no height to declare for them; a translation,
a label that stacks under its field or a re-flowed button row settles in one
frame. Several such items share the room by their ``stretch`` weight
(``expand: true`` is weight 1; ``min_height`` is the least each gets);
hand-drawn code asks ``im.stretch_height(id, weight, minimum)`` for the
height of a plot or child region it then places at the cursor. Pointer and keyboard events are applied on the next ``draw``, following
the usual ``ImApp`` contract. Table cell editors and filters preserve the
host-normalized keyboard modifiers: Ctrl+A (Command+A on macOS) selects all,
and typing replaces the selection. Enter commits a cell; Escape cancels it.
A table without rows shows the
section's ``placeholder``, one sentence that says what would fill it.
``item_rects`` exposes the current named controls
for tours and ``emtk.testing.Driver``. ``visible_rows`` remains accepted by the
constructor; the form now scrolls with its window instead of limiting its rows.

::

    from emtk.widgets.data_table import TableBinding

    class Ranking:
        def rows(self):
            return [{"score": 0.8, "x": "Tau"}, {"score": -0.3, "x": "N"}]

    section = {"type": "custom", "key": "data_table", "options": {
        "source": "rows", "sort": {"key": "score", "descending": True},
        "columns": [{"key": "score", "display": "bar", "range": [-1, 1]},
                    {"key": "x"}]}}
    binding = TableBinding(section, Ranking())
    painter = RecordingPainter()
    binding.control.draw(painter, 0, 0, 300, 120)
    assert "Tau" in painter.strings

Drag and drop
-------------

``widgets.dragdrop`` ports the reference's drag-and-drop: :class:`Payload`,
:class:`DragDropSource`, :class:`DragDropTarget`, and the
:class:`DragDropContext` state machine.

Text editor
------------

``widgets.text_editor`` is the port of ImGuiColorTextEdit: a colourising
text editor with syntax highlighting, bracket matching, undo/redo, and
multiple cursors.

Memory editor
--------------

``widgets.memory_editor`` ports the imgui_club memory editor: a hex viewer
and editor for any buffer the host provides.

Layout
-------

``layout`` carries the layout cursor: the arithmetic that decides where the
next widget goes.

:func:`~emtk.im_widgets.splitter` is the draggable divider between two
resizable panes, and :func:`~emtk.im_widgets.splitter_behavior` is the drag
on its own for a window that draws its own bar. The sizes come back rather
than being written through pointers, as everywhere else in ``im``:

.. doctest::

    >>> import emtk
    >>> from emtk.testing import RecordingPainter
    >>> state = {"left": 150.0, "right": 242.0}
    >>> def two_panes():
    ...     im.begin("panes")
    ...     x, y = im.get_cursor_screen_pos()
    ...     im.begin_child((x, y, state["left"], 200.0))
    ...     im.text("controls")
    ...     im.end_child()
    ...     im.same_line(0.0, 0.0)
    ...     moved, state["left"], state["right"] = im.splitter(
    ...         "##v", im.Axis.X, 12.0, 200.0,
    ...         state["left"], state["right"], 60.0, 80.0)
    ...     im.same_line(0.0, 0.0)
    ...     im.end()
    ...     return moved
    >>> with emtk.frame(RecordingPainter(), (0, 0, 400, 300)):
    ...     moved = two_panes()
    >>> moved, state["left"], state["right"]
    (False, 150.0, 242.0)

``thickness`` is the space the divider takes and the size of the grab
target; ``bar_margin`` insets what is actually drawn, so a bar that is easy
to hit does not have to look like a slab. ``min_size1`` and ``min_size2``
both hold at once, so a drag stops at whichever limit it reaches first
instead of collapsing the other pane.

Splitter
---------

``widgets.splitter`` is the same control retained: it owns the boundary, and
:meth:`~emtk.widgets.splitter.Splitter.split` hands back the three rectangles
a two-pane layout is made of, already clamped.

.. doctest::

    >>> from emtk.widgets.splitter import Splitter
    >>> sp = Splitter(150.0, thickness=12.0, min_size1=60.0, min_size2=80.0)
    >>> pane1, bar, pane2 = sp.split(0.0, 0.0, 400.0, 300.0)
    >>> pane1, bar, pane2
    ((0.0, 0.0, 150.0, 300.0), (150.0, 0.0, 12.0, 300.0), (162.0, 0.0, 238.0, 300.0))

They tile the region exactly. A resize too small for the starting sizes
clamps rather than inverting a pane -- and when the region cannot hold both
minimums at once, the first pane keeps its own and the second is squeezed
below it, which is arbitrary but stable. The alternative is a boundary that
jumps between the two limits as the window resizes:

.. doctest::

    >>> pane1, bar, pane2 = sp.split(0.0, 0.0, 150.0, 300.0)
    >>> sp.size1, sp.size2
    (60.0, 78.0)
    >>> pane1[2] + bar[2] + pane2[2]
    150.0

Dates and times
---------------

``widgets.calendar`` is ``QCalendarWidget``, ``QDateEdit``, ``QTimeEdit`` and
``QDateTimeEdit`` spelled the ``im`` way: :func:`~emtk.widgets.calendar.calendar`
(a month grid with today outlined, ``min_date`` / ``max_date`` bounds, ISO week
numbers and the keyboard -- arrows move the cursor, Page Up / Down a month,
Shift a year, Home / End, Enter selects),
:func:`~emtk.widgets.calendar.date_input` (a field with a popup calendar),
:func:`~emtk.widgets.calendar.time_input` (``HH:MM:SS`` segments) and
:func:`~emtk.widgets.calendar.datetime_input`. Values are the standard
library's :mod:`datetime` objects; month and weekday names go through
:func:`emtk.i18n.tr`.

.. image:: _screenshots/calendar.png
   :width: 330px
   :alt: A month calendar with week numbers, a date field and a time field

.. doctest::

    >>> import datetime as dt
    >>> painter = RecordingPainter()
    >>> with im.frame(painter, (0, 0, 320, 300)):
    ...     _ = im.begin("Dates")
    ...     changed, day = im.calendar("##day", dt.date(2026, 10, 19),
    ...                                min_date=dt.date(2026, 10, 1))
    ...     changed, at = im.time_input("start", dt.time(14, 30))
    ...     im.end()
    >>> "October 2026" in painter.strings, changed, day
    (True, False, datetime.date(2026, 10, 19))

In a form, a ``value`` of ``kind`` ``"date"``, ``"time"`` or ``"datetime"``
draws these (:mod:`emtk.view_form`); the model may hold the object or its ISO
string.

Instruments and form controls
-----------------------------

``widgets.instruments`` has the knob and the readout of an instrument panel,
:func:`~emtk.widgets.instruments.dial` (``QDial``) and
:func:`~emtk.widgets.instruments.lcd_number` (``QLCDNumber``, drawn as
segments). ``widgets.form_controls`` has the tristate checkbox, the text field
with completions (``QCompleter``), the shortcut recorder
(``QKeySequenceEdit``) and the tool box (``QToolBox``). Which Qt widget maps to
which emtk control, and which ones are deliberately absent, is in
:doc:`qt_widgets`.

.. image:: _screenshots/instruments.png
   :width: 360px
   :alt: A dial, a seven-segment readout, a partial checkbox and a shortcut field

.. doctest::

    >>> painter = RecordingPainter()
    >>> with im.frame(painter, (0, 0, 320, 300)):
    ...     _ = im.begin("Panel")
    ...     changed, gain = im.dial("gain", 6.5, 0.0, 10.0)
    ...     overflow = im.lcd_number(1234.5, digits=6, fmt="%.1f")
    ...     changed, all_rows = im.checkbox_tristate("all rows", None)
    ...     im.end()
    >>> gain, overflow, all_rows
    (6.5, False, None)

Control
--------

``control`` defines the :class:`~emtk.control.Control` base class: the
contract every retained control follows.

Axis and markers
-----------------

``widgets.axis`` ports the implot linear axis.
``widgets.markers`` provides scatter-plot marker shapes.

Plot
----

``widgets.plot`` ports the implot ``BeginPlot`` / ``PlotLine`` /
``EndPlot`` pattern as a context manager, for a small plot in a panel. The
numbers of the y axis stand left of the box: leave about 34 pixels there. For
titles, zoom, log axes and everything else use :mod:`emtk.implot`.

.. image:: _screenshots/plot.png
   :width: 360px
   :alt: A line plot with two series, gridlines and a legend

::

    import math

    from emtk.widgets.plot import begin_plot

    xs = [i * 0.1 for i in range(96)]
    painter = RecordingPainter()
    with begin_plot(painter, 44, 10, 286, 180, show_ticks=True) as plot:
        plot.line("sin", xs, [math.sin(x) for x in xs])
        plot.line("cos", xs, [math.cos(x) * 0.6 for x in xs])

    assert "sin" in painter.strings

ImPlot
------

``implot`` is ImPlot's 2-D library, ported whole and spelled the way a C++
port reads (``begin_plot`` / ``setup_axes`` / ``plot_line`` / ``end_plot``,
and every ``ImPlot*_`` constant): line, scatter, bubbles, polygons, stairs,
shaded bands, bars and bar groups (stacked too), error bars, stems, infinite
lines, pie charts, heatmaps, 1-D and 2-D histograms, digital signals, images,
text, annotations, tags and legend-only items; six axes with linear, time,
log10, symlog and custom scales, inversion, formats, custom ticks, links,
constraints and equal aspect; subplots with linked axes and a shared legend;
all sixteen built-in colormaps with the colormap scale, slider and button;
and the interaction -- left drag pans, the wheel zooms about the cursor, right
drag box-selects, a double click fits, an axis drags and zooms alone, a legend
entry click hides its item, right click opens the plot, axis and legend menus
-- plus ``drag_point``/``drag_line_x``/``drag_line_y``/``drag_rect``, which
return ``(modified, value..., clicked, hovered, held)``.
``implot_demo.show_demo_window()`` is the reference demo, section for section.
Beyond ImPlot it takes a dash pattern in ``PlotSpec(dash=(on, off))`` (and the
obsolete ``set_next_line_style(colour, weight, dash=...)``).

.. image:: _screenshots/implot.png
   :width: 420px
   :alt: An ImPlot plot with bars, a shaded band, a line, error bars and a legend

::

    from emtk import implot

After ``end_plot()`` the plot is the last item, so a tooltip set there belongs to the whole plot::

    painter = RecordingPainter()
    with im.frame(painter, (0, 0, 300, 200)):
        implot.begin_plot("decay", (300, 180))
        implot.plot_line("donor", [0, 1, 2], [3, 2, 1])
        implot.end_plot()
        im.set_item_tooltip("Photons per channel of the donor")
        assert im.get_item_rect() == (0, 0, 300, 180)

Plot3D
------

``implot3d`` is ImPlot3D, ported whole: a rotatable 3-D box with ticks and
labels on its outer edges, scatter, line, triangle, quad, surface, mesh (the
reference's cube, sphere and duck included), image and text items, legends,
colormaps, and the reference's mouse bindings -- left drag pans, the wheel
zooms, right drag rotates, a double right click snaps to a face or back to the
initial view. Every item is projected into triangles, sorted back to front and
drawn through the painter, so it runs on every host;
``implot3d_demo.show_demo_window()`` is the reference's demo, section for
section.

.. image:: _screenshots/plot3d.png
   :width: 360px
   :alt: A colormapped surface in ImPlot3D's rotated box

::

    from emtk import implot3d

    painter = RecordingPainter()
    with im.frame(painter, (0, 0, 420, 420)):
        im.begin("Plot3D")
        if implot3d.begin_plot("Line"):
            implot3d.setup_axes("x", "y", "z")
            implot3d.plot_line("helix", [0.0, 0.5, 1.0], [0.0, 1.0, 0.0], [0.0, 0.5, 1.0])
            implot3d.end_plot()
        im.end()

    assert painter.triangles

Window edges, folding and the pointer shape
-------------------------------------------

Floating dock windows (``emtk.docking``) and dialog windows
(``emtk.dialog_window.DialogWindow`` -- the help, message and file dialogs are
drawn in one) resize from **every edge and corner**: the outermost few pixels
of the frame (``docking.resize_zones``) belong to resizing, everything inside
them to the title bar, its buttons and the content. Only the dragged edges
move (``docking.resize_frame``): a drag on the left or top edge keeps the right
or bottom edge where it was, the minimum size stops it, and dock windows snap
the moved edges to the box and to other windows. A double click on the title
folds a window to its title bar and a second one unfolds it at the height it
had; a folded window resizes sideways only.

The pointer shape follows: a widget asks for one with
``im.set_mouse_cursor(MouseCursor.RESIZE_EW)`` (reset to the arrow every
frame), and every host shows it after the frame -- ``canvas.set_cursor`` on the
native host (a platform without the diagonal shapes gets the nearest one), the
widget cursor in Qt and Tk, ``canvas.style.cursor`` on a page
(``emtk.app.mouse_cursor`` gives the CSS name).

File dialog
-----------

``file_dialog.FileDialog`` chooses files to open, a file to save or a folder, drawn by
emtk inside any window. Dear ImGui has none, a browser host has no native one, and a test
cannot press a native dialog's buttons.

.. image:: _screenshots/file_dialog.png
   :width: 640px
   :alt: The file dialog: places at the left, the folder's files with size and date at the right

* The folder is a row of names, each a click away; back, forward and up are beside it.
* At the left are the places: favourites (the star keeps a folder), the usual folders, recent
  ones and drives.
* A click on a heading sorts by name, size or date. Folders come first, and ``run2`` stands
  before ``run10``.
* The search field narrows the listing; the format chosen comes back as ``filter_index``.
* Everything works from the keyboard: the arrows, Return and Backspace, typed letters, Ctrl+L
  to type a path, Ctrl+F to search, Ctrl+A, F5 and Ctrl+H for hidden files.
* A folder is read in the background, so a slow network share does not stop the window.
* When a file is saved, the filter's extension is appended, a new folder can be made, and an
  existing file is replaced only after a question.

Favourites and recent folders are kept between two starts once the application names a file
for them, and it can add places of its own:

.. code-block:: python

    from emtk import places

    places.configure(settings_folder / "file_places.json")
    places.add("Project", lambda: project.folder)

::

    from emtk.file_dialog import FileDialog

    dialog = FileDialog("Load", filters="Sessions (*.mat);;Raw (*.dat)")
    painter = RecordingPainter()
    with im.frame(painter, (0, 0, 400, 400)):
        im.begin("Load")
        result = dialog.draw()
        im.end()

    assert result is None

Circle plot
------------

``widgets.circle`` is a Circos-style circular layout, ported from
pyCirclize.

DrawList
---------

``drawlist`` provides ``ImDrawList`` names over any :class:`Painter`:
``add_line``, ``add_rect_filled``, ``add_circle_filled``.

::

    painter = RecordingPainter()
    with im.frame(painter, (0, 0, 300, 200)):
        im.begin("DrawList")
        dl = im.get_window_draw_list()
        dl.add_rect_filled(10, 10, 80, 40, (80, 80, 80, 255))
        im.end()

    assert painter.fills

View declaration vocabulary
----------------------------

``emtk.view_form.COMMON_KEYS`` and ``SECTION_KEYS`` describe the keys consumed
by the immediate-mode form readers. ``TABLE_KEYS`` is the shared table's
option vocabulary; ``VIEW_KEYS`` describes a form envelope. Client validators
can combine these with their own loader or preprocessing contracts without
copying a second toolkit key list. Type-specific keys stay scoped: a choice
uses ``style`` rather than ``kind``, and an info field does not declare grid
columns. ``tests/test_view_form_schema.py`` guards every literal section read
in both form and view-spec readers so a new read cannot silently outrun the
published dialect.


Translatable form fields
------------------------

``emtk.view_form.TEXT_KEYS`` exports the immutable JSON vocabulary carrying
user-facing form text. Extractors should include labels, descriptions, hints,
placeholders, units, numeric ``special_text`` and displayed choice values when
explicit labels are absent. Binding keys (``attr``, ``source``, ``call`` and
``action``) identify model APIs and should not enter translation catalogues.
The declaration does not change rendering; it gives schema/translation tools
the same text contract as the renderer.
