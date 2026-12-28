Gallery
=======

Every widget in the default themes, dark and light (:doc:`themes`). The pages are those of
:mod:`emtk.gallery`; run them as a program with::

    from emtk import gallery, native

    native.NativeHost(gallery.make_app(), size=(900, 640)).run()

The pictures are also a test: ``tests/test_gallery.py`` draws each page again
and compares. After a change that is meant to be seen, look at the new
pictures, write them with ``python docs/make_screenshots.py gallery`` and
commit them with the change.

.. contents::
   :local:

Fields
------

The columns are the states of a widget: at rest, under the pointer, pressed,
reached with the Tab key, and disabled. A field that has the keyboard wears a
frame in the accent colour in both themes.

.. image:: _screenshots/gallery/fields_dark.png
   :scale: 50 %
   :alt: Text and number fields, sliders and combo boxes in five states, dark theme

.. image:: _screenshots/gallery/fields_light.png
   :scale: 50 %
   :alt: Text and number fields, sliders and combo boxes in five states, light theme

Buttons
-------

.. image:: _screenshots/gallery/buttons_dark.png
   :scale: 50 %
   :alt: Buttons, check boxes, radio buttons and list entries in five states, dark theme

.. image:: _screenshots/gallery/buttons_light.png
   :scale: 50 %
   :alt: Buttons, check boxes, radio buttons and list entries in five states, light theme

Form
----

A form drawn from a specification, see :mod:`emtk.view_form`.

.. image:: _screenshots/gallery/form_dark.png
   :scale: 50 %
   :alt: A form with groups, fields, a choice and buttons, dark theme

.. image:: _screenshots/gallery/form_light.png
   :scale: 50 %
   :alt: The same form, light theme

Tables
------

Above a table of data (:mod:`emtk.widgets.data_table`), below a table of
widgets (:func:`emtk.im.begin_table`). Numbers stand on the right, one below
the other, words on the left.

.. image:: _screenshots/gallery/tables_dark.png
   :scale: 50 %
   :alt: A table of files with one row selected and a table of fit parameters, dark theme

.. image:: _screenshots/gallery/tables_light.png
   :scale: 50 %
   :alt: The same tables, light theme

Plots
-----

.. image:: _screenshots/gallery/plots_dark.png
   :scale: 50 %
   :alt: Lines, a decay with its fit, a histogram, points, a heat map and error bars, dark theme

.. image:: _screenshots/gallery/plots_light.png
   :scale: 50 %
   :alt: The same six plots, light theme

A small plot drops what does not fit, first the titles and then numbers; it
never cuts them.

.. image:: _screenshots/gallery/small_plots_dark.png
   :scale: 50 %
   :alt: One plot in six sizes from 60 to 280 pixels, dark theme

.. image:: _screenshots/gallery/small_plots_light.png
   :scale: 50 %
   :alt: The same plots, light theme

Docks, menus and dialogs
------------------------

.. image:: _screenshots/gallery/docks_dark.png
   :scale: 50 %
   :alt: Docked windows with tabs, one with more tabs than fit, and a floating window, dark theme

.. image:: _screenshots/gallery/docks_light.png
   :scale: 50 %
   :alt: The same docks, light theme

.. image:: _screenshots/gallery/menus_dark.png
   :scale: 50 %
   :alt: An open menu with shortcuts, a tick, a disabled entry and a submenu, dark theme

.. image:: _screenshots/gallery/menus_light.png
   :scale: 50 %
   :alt: The same menu, light theme

.. image:: _screenshots/gallery/dialog_dark.png
   :scale: 50 %
   :alt: A dialog window over a program, dark theme

.. image:: _screenshots/gallery/dialog_light.png
   :scale: 50 %
   :alt: The same dialog, light theme

.. image:: _screenshots/gallery/question_dark.png
   :scale: 50 %
   :alt: A question with three answers, dark theme

.. image:: _screenshots/gallery/question_light.png
   :scale: 50 %
   :alt: The same question, light theme

Messages
--------

What a program says besides its data: a tooltip, why a table is empty
(``placeholder``), how far a job is (:class:`emtk.widgets.progress.ProgressOverlay`)
and that a window could not be drawn (:mod:`emtk.frame_errors`).

.. image:: _screenshots/gallery/messages_dark.png
   :scale: 50 %
   :alt: A tooltip, an empty table and plot, a progress panel and an error panel, dark theme

.. image:: _screenshots/gallery/messages_light.png
   :scale: 50 %
   :alt: The same messages, light theme

Text, dates and the ribbon
--------------------------

.. image:: _screenshots/gallery/text_dark.png
   :scale: 50 %
   :alt: Headings, lists, a formula and text in fonts of the system, dark theme

.. image:: _screenshots/gallery/text_light.png
   :scale: 50 %
   :alt: The same text, light theme

.. image:: _screenshots/gallery/dates_dark.png
   :scale: 50 %
   :alt: A calendar, date and time fields, a dial, a counter, a list and a colour, dark theme

.. image:: _screenshots/gallery/dates_light.png
   :scale: 50 %
   :alt: The same controls, light theme

.. image:: _screenshots/gallery/ribbon_dark.png
   :scale: 50 %
   :alt: A ribbon with groups of tools, dark theme

.. image:: _screenshots/gallery/ribbon_light.png
   :scale: 50 %
   :alt: The same ribbon, light theme
