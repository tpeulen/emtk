Themes
======

A theme is the whole look of an application: its colours, its measures (corner
radii, padding, spacing, shadows), the faces its text is set in and the colours
of its buttons. One call changes it for every window, dock, table, plot, field
and menu of the process, at any time:

.. testcode::

    from emtk import theme

    theme.apply_theme("light")
    assert theme.current_theme() == "light" and theme.is_light()

.. image:: _screenshots/gallery/form_dark.png
   :scale: 50 %
   :alt: A form in the dark theme

.. image:: _screenshots/gallery/form_light.png
   :scale: 50 %
   :alt: The same form in the light theme

The themes of emtk
------------------

``dark`` and ``light``
    Neutral greys that leave the colour to the data, fields with round corners,
    sections as cards, one blue for what is chosen, text in Inter, rows close
    together. ``dark`` is what an :class:`~emtk.app.ImApp` starts in.
``classic_dark`` and ``classic_light``
    Square fields on near-black or white and a monospaced face, as Dear ImGui
    draws them.

The environment variable ``EMTK_THEME`` names another theme to start in. It has
no effect on an application that applies a theme itself.

:mod:`emtk.styles` has style sheets with more colours (``dark_blue``,
``dark_green``, ``dark_orange``, ``dark_violet``):

.. testcode::

    from emtk import theme

    assert "dark_blue" in theme.available_stylesheets()
    theme.apply_stylesheet("dark_blue")

Choosing between themes
-----------------------

:func:`emtk.theme_preview.theme_card` is a button that shows a theme before it is applied: a small
window with real controls, each drawn in that theme's colours, corners and face. A settings page
is one card for every theme:

.. testcode::

    from emtk import im, theme
    from emtk.theme_preview import theme_card

    def themes_page():
        for name in theme.THEMES:
            if theme_card(name, name, selected=name == theme.current_theme()):
                theme.apply_theme(name)
            im.same_line()

:func:`emtk.theme.look` is what the card is made with. It draws a part of a frame in another theme
and leaves everything else as it is. :func:`emtk.stylesheet.read_stylesheet` turns a style sheet
into such a theme without applying it:

.. testcode::

    from emtk.stylesheet import read_stylesheet

    blue = read_stylesheet("dark_blue")

    def sample():
        with theme.look(blue):
            im.button("As it looks in dark blue")

What the user changes about a theme
-----------------------------------

:class:`emtk.theme.Adjustments` lie over whatever theme is in use, a style sheet too, and stay when
another one is chosen. Every window takes a change at once:

.. testcode::

    from emtk import theme

    theme.set_adjustments(theme.Adjustments(compact=False, corners=5, accent="#2f8f5b"))
    theme.apply_theme("light")
    theme.set_adjustments(theme.Adjustments())      # the plain theme again

.. list-table::
   :header-rows: 1
   :widths: 20 20 60

   * - Change
     - Without one
     - What it does
   * - ``compact``
     - ``True``
     - ``False`` gives fields, rows, docks, menus, tables and plots more room: a field is 20 pixels
       high instead of 17, a row takes 24 instead of 19 (:data:`emtk.theme.ROOMY`). Rows of tables, lists
       and menus are 3 pixels higher (:func:`emtk.style.row_height`).
   * - ``corners``
     - ``None``
     - The radius of fields, buttons and tabs in pixels, 0 for square ones. Windows and docks have one
       pixel more.
   * - ``accent``
     - ``None``
     - The colour of the main button, of ticks and of what is chosen.
   * - ``tint``
     - ``None``
     - The colour the greys lean to, with a third of its strength.
   * - ``outlines``
     - ``None``
     - A line round fields, tables, lists and tool bars.
   * - ``table_lines``
     - ``None``
     - Lines between the columns of a table, and round it.
   * - ``shadows``
     - ``None``
     - The shadows of windows, menus and dialogs.

``None`` leaves the matter to the theme. A colour lends its hue and its strength, never its brightness, so
text keeps the contrast the theme gives it, whatever colour is picked. Warnings, dangers and successes
keep their colours. A distance that a style sheet sets to a value of its own stays as it is.

An application keeps the changes itself, as it keeps the name of the theme. The cards of
:func:`emtk.theme_preview.theme_card` show them; :func:`emtk.theme_preview.card_size` is the size of a card
with the distances in force.

How close things stand
----------------------

``dark``, ``light`` and their tints are compact: as much as possible of a form,
a table or a plot is seen without scrolling. A field is 17 pixels high at scale
1 and a row takes 19; the pointer hits a field up to the next one, so a target
is as high as its row. Every measure has a name in
:data:`emtk.style.METRICS`:

.. list-table::
   :header-rows: 1
   :widths: 32 14 54

   * - Measure
     - Value
     - What it is
   * - ``frame_padding``
     - 4, 2.05
     - Between the edge of a field or a button and its text. Its height is the
       line of text and twice the second number; so is that of a tab, a fold
       header and a title bar.
   * - ``item_spacing``
     - 3, 2
     - Between two items of a row, and between two rows.
   * - ``item_inner_spacing``
     - 3, 1
     - Between a field and its label.
   * - ``touch_extra_padding``
     - 0, 2
     - How far beside a control the pointer still hits it.
   * - ``indent``
     - 14
     - How far the lines below a tree node are set in.
   * - ``section_spacing``
     - 4
     - Between the rows of a form and the title of the section below them, on top
       of ``item_spacing``. Closed sections stand as close as rows.
   * - ``group_spacing``
     - 2
     - What ``im.spacing()`` leaves between two groups of rows.
   * - ``rule_padding``
     - 1
     - Above and below ``im.separator()``.
   * - ``window_padding``
     - 5, 4
     - Between the edge of a window and its content.
   * - ``dock_padding``
     - 5
     - The same for a dock.
   * - ``dock_gap``
     - 2
     - The bar between two docks.
   * - ``dialog_padding``
     - 5
     - Inside a dialog window.
   * - ``scrollbar_size``
     - 8
     - The width of a scroll bar.
   * - ``scrollbar_rest``
     - 4
     - How much of it is drawn while the pointer is not near; 0: always all of
       it, with its track.
   * - ``menu_padding``
     - 5
     - Inside a menu.
   * - ``tooltip_padding``
     - 5
     - Inside a tooltip.
   * - ``cell_padding``
     - 3, 1
     - Beside, and above and below the text of a table's cell.
   * - ``plot_padding``
     - 4, 3
     - Round a plot.
   * - ``plot_label_padding``
     - 3, 2
     - Between the axes of a plot, their numbers and their names.
   * - ``legend_padding``
     - 4, 4
     - Round the legend of a plot.
   * - ``legend_inner_padding``
     - 3, 2
     - Inside the legend.
   * - ``form_columns``
     - 3
     - How many short fields of a form stand side by side where there is room.
   * - ``column_spacing``
     - 8
     - Between a field and the caption of the field beside it.
   * - ``number_digits``
     - 8
     - How many digits wide a number is in such a form when its spec gives no
       width; 0: as wide as the line.

In a form with one field to a line, numbers and other short fields stand side by
side as far as the panel is wide enough, in even columns; a path, a slider or a
long text keeps the line. A check box, a text and a row of buttons begin at the
left edge, where the captions begin. A spec that sets ``n_col`` keeps its own
columns, and ``width``, ``weight`` and ``wrap_before`` go before the theme.

Lines, tones and accents
------------------------

In ``dark``, ``light`` and their tints a surface is told from the next by its
tone, from the gap between two areas over a window and a panel to a field. A
line is drawn only where the tone is not enough: round a pop-up and a window
that floats, round a field of the light theme, and as a hair line under the
header of a table and beside the title of a section.

``area_border`` (0)
    The outline of docks, tables, bars without a title and windows as wide as
    their frame.
``table_lines`` (false)
    A line between two columns and round the header of a table.
``accent_line`` (0.6)
    How strong the colour of an accent is in the line on a dock tab and in the
    ribbon. Below 1 only the tab that is shown has such a line, and a caption of
    the ribbon takes the full colour under the pointer.

The bar between two panes shows itself under the pointer (``--splitter`` gives
it a colour at rest), and a scroll bar gets its whole width and its track when
the pointer comes near.

One filled button in a group is enough. ``danger`` and ``warning`` are neutral
buttons with a coloured label and are filled under the pointer, while they are
held and with the keyboard focus. The colour of the label is ``--danger-quiet``;
``--danger-quiet: none`` fills the button at rest too:

.. testcode::

    from emtk import style, theme

    theme.apply_stylesheet(
        ":root { --window-bg: #303030; --danger-quiet: none; --area-border: 1px; }")
    assert style.button_role("danger", style.WINDOW_BG).quiet is None

Captions are in the colour ``LABEL``, a little dimmer than the values beside
them, the empty box of a check mark has its own outline (``CHECK_BORDER``), and
the row under the pointer its own ground (``ROW_HOVERED``).

Corners
-------

``frame_rounding``, ``grab_rounding`` and ``tab_rounding`` (2 pixels) are the
corners of fields and buttons, of what is dragged, and of tabs; ``row_rounding``
(1) those of a chosen row; ``window_rounding`` and ``area_rounding`` (3) those of
windows, menus and docks. Radio buttons stay round. A widget of one's own that
wants a rounder box asks :func:`emtk.boxes.corner`, which never goes beyond the
corners of the theme.

To give an application more air, change a few of them:

.. testcode::

    from emtk import theme

    theme.register_theme(
        "roomy", {}, base="dark",
        metrics={"frame_padding": (6.0, 4.0), "item_spacing": (6.0, 4.0), "dock_padding": 8.0},
    )
    theme.apply_theme("roomy")

A theme of one's own
--------------------

:func:`~emtk.theme.register_theme` takes what differs from another theme. The
names of the colours are those of :mod:`emtk.style`, the names of the measures
the keys of :data:`emtk.style.METRICS`:

.. testcode::

    from emtk import theme

    theme.register_theme(
        "night",
        {"WINDOW_BG": (24, 26, 34, 255), "FRAME_BG": (14, 15, 20, 255)},
        base="dark",
        metrics={"frame_rounding": 2.0, "item_spacing": (6.0, 4.0)},
    )
    theme.apply_theme("night")

The same as a style sheet, in a string or in a file:

.. testcode::

    from emtk import theme

    theme.apply_stylesheet(
        """
        :root { --window-bg: #181a22; --frame-bg: #0e0f14; --frame-rounding: 2px; }
        button { background: #3a4a6a; }
        """,
        name="night_sheet",
    )

:func:`~emtk.stylesheet.to_stylesheet` writes the sheet of a theme, with every
colour and measure by its name, to copy and change:

.. testcode::

    from emtk.stylesheet import to_stylesheet

    sheet = to_stylesheet("dark")
    assert "--window-bg: #303030;" in sheet and "--frame-rounding: 2px;" in sheet

What a sheet does not name comes from ``dark`` or ``light``, whichever fits its
window colour. A sheet without one is laid over the theme its name says, or
over one like the theme in effect.

Body text should have a contrast of 4.5:1 with every surface it stands on
(WCAG AA); :func:`emtk.style.contrast_ratio` computes it:

.. testcode::

    from emtk import style, theme

    palette = theme.THEMES["light"].palette
    for surface in theme.TEXT_SURFACES:
        assert style.contrast_ratio(palette[surface], palette["TEXT"]) >= 4.5

Drawing in the look of the theme
--------------------------------

A widget of one's own reads the colours when it draws, not when the module is
imported, and draws its boxes with :mod:`emtk.boxes`, which knows the corners
and outlines of the theme:

.. testcode::

    from emtk import boxes, style, theme
    from emtk.painter import ALIGN_CENTER
    from emtk.testing import RecordingPainter

    def badge(painter, x, y, text):
        width = painter.text_width(text) + 12.0
        boxes.frame(painter, x, y, width, 20.0, style.BORDER, style.FRAME_BG)
        painter.text(x, y, width, 20.0, ALIGN_CENTER, text, style.TEXT)

    badge(RecordingPainter(), 0.0, 0.0, "2.4 ns")

A colour that has a meaning of its own (a detector, a data set) stays with the
application. :func:`~emtk.theme.on_change` tells when to look the others up
again:

.. testcode::

    from emtk import theme

    stop = theme.on_change(lambda name: print("now", name))
    theme.apply_theme("dark")
    stop()

.. testoutput::

    now dark

Fonts
-----

``ui_font`` and ``prose_font`` of a theme are chains of family names; the first
one that is installed is used. Inter comes with emtk, so ``dark`` and ``light``
show the same text on every computer; its digits all have the same width, and a
value does not move the text after it when it changes. A face the user chooses
(:doc:`font_selection`) goes before that of the theme.

The interface is set in semi-bold in ``dark``, ``light`` and their tints: buttons,
captions, tabs, menus, headers and the content of fields. The measure
``bold_text`` says so, ``--bold-text: false`` in a style sheet turns it off.
Documentation and help keep a regular text with bold headings. The weight a user
chooses goes before it: ``bold`` of the role ``ui`` is ``None`` (as the theme),
``True`` or ``False``.

Inter is Copyright (c) 2016 The Inter Project Authors and licensed under the SIL
Open Font License 1.1; the licence is in ``emtk/fontfiles``.
