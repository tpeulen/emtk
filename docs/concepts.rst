Immediate mode
==============

An immediate-mode GUI does not keep a widget tree. The interface is the
function call that draws it: a panel is a function you can delete, and there
is no retained state to keep in sync with your data.

The contrast is a *retained* GUI (Qt Widgets, tkinter, GTK), where you
construct a ``QPushButton`` once and connect its ``clicked`` signal. The
cost of retained mode is a two-way binding between your data and the
widget tree. The cost of immediate mode is that the whole UI is redrawn
every frame.

emtk chose immediate mode because the reference (Dear ImGui) chose it for
the same reason: the UI is a tool, and a tool that *is* the code that draws
it is a tool you can delete.

.. image:: _screenshots/sliders.png
   :width: 360px
   :alt: Checkboxes, a float slider and an integer slider

The frame lifecycle
====================

A frame is one call to the widget function, inside a context manager that
manages the Dear ImGui ``NewFrame … Render`` pair::

    painter = RecordingPainter()
    with im.frame(painter, (0, 0, 300, 200)) as ctx:
        im.begin("Window")
        im.text("drawn")
        im.end()

On entry, the context ages the previous frame's state (last frame's hovered
item becomes ``hovered_id_previous_frame``), finds the window under the
pointer, and resets the layout cursor. On exit, it moves keyboard focus
according to any ``Tab`` pressed during the frame and clears per-delivery
input edges (``mouse_clicked``, ``mouse_released``). Keyboard navigation is on
by default: ``new_frame`` consumes Tab before application key handlers run;
Shift+Tab moves backwards and the item order wraps. Set
``io.config_flags &= ~emtk.ConfigFlags.NAV_ENABLE_KEYBOARD`` when an application
needs to handle Tab itself. Focused buttons, checkboxes and radio buttons
activate with Enter or Space; slider arrows step through the value range,
combo Up/Down selects an item, and text inputs show a caret when reached by
Tab. Each of these controls draws an inset ``Col.NAV_HIGHLIGHT`` focus ring.

The host provides three things, and that is the whole contract:

1. **A painter.** ``emtk.painter.REQUIRED_OPERATIONS`` is the list of methods
   a surface must implement: ``fill_rect``, ``stroke_rect``, ``gradient_rect``,
   ``text``, ``push_clip``/``pop_clip``, ``fill_triangle``, plus ``text_width``
   and ``line_height`` to measure with.

2. **Pointer and key state**, in ``im.IO``: where the pointer is, which
   buttons went down or up this delivery, the modifiers, the wheel.

3. **Time.** Dear ImGui reads no clock — the backend sets
   ``io.delta_time``. emtk reads the wall clock by default; set
   ``io.wall_clock = False`` and drive ``delta_time`` yourself for a test.

IDs
====

Every widget needs an identity: the hit test has to know which rectangle
the pointer just landed on, and two buttons called "Save" in different
windows have to be told apart. The ID stack provides this.

By default the label *is* the ID. Two widgets with the same label in the
same scope collide, which is why the reference's ``##`` suffix exists::

    painter = RecordingPainter()
    with im.frame(painter, (0, 0, 300, 200)):
        im.begin("Demo")
        im.button("Save")       # id = ("Demo", "Save")
        im.button("Save##2")    # id = ("Demo", "Save##2") — different widget
        im.end()

``###`` *replaces* the ID entirely while hiding the suffix from the label,
so a title that changes every frame keeps one identity::

    im.begin("Frame %d###anim" % n)  # label changes, id stays ("anim")

Nesting scopes with ``push_id`` / ``pop_id`` gives each subtree its own
namespace, so a loop body produces distinct widgets without manual
suffixes.

Hit-testing is a by-product of drawing
========================================

There is no second list of where things are. Every widget calls
``ItemAdd(box, id)`` **as it draws**, so a widget cannot be clickable where
it is not visible. The context keeps one display list, painted forward and
hit-tested backward, so what is drawn last is what takes the click.

A window that is drawn but takes no input says so with a flag on its entry
(``no_mouse_inputs``) rather than by being absent from a second list —
because a second list is the thing that drifts out of step with the first.

The six-operation painter contract
===================================

A painter implements the methods in ``REQUIRED_OPERATIONS``. Every widget
emtk ships is built on those and nothing else. The optional operations
(``image``, ``set_font``, ``text_rotated``) add what cannot be decomposed.

The helper functions in ``emtk.painter`` — ``line``, ``polyline``,
``fill_triangles``, ``fill_convex``, ``fill_circle`` — are built from the
required operations. A painter that provides native spellings of these
(accelerations) gets faster drawing; one that does not gets the same picture
through the fallback.

Plot lines are drawn this way. ``implot`` transforms, culls and splits a line
strip at its NaN gaps in one numpy pass (``Axis.plot_to_pixels_array``, bit for
bit the scalar ``plot_to_pixels``), and hands each unbroken run to
``painter.polyline`` once. The per-segment fallback is ``stroke_segments`` (a
``line`` quad per segment); ``polyline_triangles`` returns the same triangles,
bit for bit and in the same order, as one ``(m, 3, 2)`` array, which is what the
test painters' batched ``polyline`` is built on. Markers go to
``fill_triangles`` as one array; stairs, shaded stairs and shaded bands emit
their rectangles through ``fill_rects`` (``x, y, w, h`` rows, one colour) and
their triangles through ``fill_triangles``, each one call per item. The
per-point colour and dash paths share the vectorised transform; without numpy
every renderer falls back to its per-point original. On a fit window's frame
(``tools/bench_implot_lines.py``: two 2000-channel decay halves as markers and
stairs, model, IRF and background lines, two NaN-gapped residual traces and a
thick zero line) this took the frame from 42 to 16 ms on ``RecordingPainter``,
293 to 124 ms on ``PixelPainter`` and 105 to 16 ms on the GPU ``QuadPainter``,
with identical output (``--digest``).

``emtk.testing.RecordingPainter`` implements the required operations by
recording them. It is what makes every example on these pages run with no
window::

    painter = RecordingPainter()
    assert painter.text_width("abc") == 3 * 7.0   # 7 px per glyph
    assert painter.line_height() == 16.0            # 16 px per line

Window frames and geometry
--------------------------

``Style.window_border_size`` is a width in logical pixels (default 1.5),
including docked panes. ``window_shadow_size`` (default 3) offsets a filled
``window_shadow_color`` rectangle before the background, outside the window
clip. Setting either size to zero disables that effect. ``stroke_rect`` accepts
``width=`` on every shipped painter; ``ScaledPainter`` scales it with geometry.

Hosts honor ``control.window_size`` and optional ``control.window_pos``.
The size is a width/height pair or a callable returning one. Both Qt and
native hosts use this same declaration; ``preferred_size`` is no longer read.
Missing, malformed, nonfinite or nonpositive sizes use the host default.
Qt clamps initial dimensions to the available display. An explicit native
``--size`` overrides the declaration; without it the host resolves the
application size, including saved geometry restored by the application.
Qt reports moves through ``window_moved(x, y)``. The native GLFW backend
reports and restores position when its window APIs are available; offscreen
and other backends omit position support. ``window_screen_changed(rect)``
lets clients validate saved coordinates against the primary work area.
Closing a Qt host calls the app's ``close()`` once, releasing workers and
persisting state. Text and navigation input schedule a frame even before a
control has acquired keyboard focus.

Automatic plot labels
---------------------

Plot axes fit automatic labels to their final measured and edge-clamped
bounds. Major labels take precedence over minor labels on each independent
level. Explicit custom labels remain visible as requested, even when they
overlap each other. Suppressing an automatic label leaves tick positions,
grid lines, data transforms and fitting ranges unchanged. This applies to
horizontal, vertical and inverted axes in narrow views.

Scientific image orientation
----------------------------

Qt image painting supports reversed UV coordinates for horizontal and vertical
reflections, including cropped images. Source rectangles retain positive
extents; a saved destination transform supplies the reflection. This matches
the software painter's corner orientation. Tint multiplies RGB channels and
alpha without mutating the texture, and opacity composes with the caller's
painter state. Clipping, transforms and render hints are restored after drawing.

Recorded visible text bounds
----------------------------

``RecordingPainter.visible_texts`` parallels ``texts`` with the same eight
fields. Its rectangles describe aligned logical font advances intersected
with active clips, measured with the font and scale selected at each draw.
Fully clipped text has zero area. The text's alignment box is recorded in
``text_metadata``; it is not an implicit clip and cannot conceal real overflow.
Existing text, string and operation records retain their shape. Bounds are
logical advances, so actual screenshots remain necessary to inspect raster ink.

Viewport-specific fresh dock defaults
-------------------------------------

``DockManager.configure_default_layout(layout, docks)`` atomically selects a
fresh viewport's initial tree and default window regions before the first draw.
It updates the Reset declaration as well. Restored or user-customized layouts
retain precedence; empty restore metadata remains fresh. Validation failures
leave the tree, windows, defaults and store untouched. The caller's tree is
copied, and visibility, callbacks, floating boxes and selected windows survive.

The workspace
-------------

``Region("center", workspace=True)`` makes a region the manager's workspace:
every floating window lives inside it and is clamped back in when the box
shrinks, and it keeps its space when empty, so it can never be closed. Its tool
bar (and a right-click) offers *Tile* (a near-square grid from ``tile_grid``,
no tile below ``MIN_TILE``; what does not fit is minimized), *Cascade*,
*Tabbed* and *Windows* (a list to pick one). A floating window's ``_`` minimizes
it to the strip along the workspace's bottom. ``DockManager.handle_key`` takes
Ctrl+Tab / Ctrl+Shift+Tab to cycle the children (the keyboard focus ring leaves
Ctrl+Tab alone). Arrangement and minimized state are part of ``state()``; a
layout saved before the workspace was declared still gets it on restore.
``confine = False`` lets a host float a window over the whole box on purpose.

Text commit and cancellation
----------------------------

An Enter-returning text input reports submission even when its value is empty.
AutoForm commits that value once, with unchanged repeated submission producing
no extra model callback. Escape discards a pending single-line buffer and restores
the model value on redraw. Numeric emptiness and read-only fields retain their
existing validation behavior.

Fractional row extents in scrolling panels
------------------------------------------

Vertical row cursors use the same pixel pitch above and below zero. Content
extents include the final occupied fractional pixel without trailing spacing.
This lets the last control scroll fully into view while keeping content height
and maximum scroll stable; an expanding child does not grow with each scroll.
