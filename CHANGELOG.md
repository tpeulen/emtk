# Changes

What a program that uses emtk gains or has to know, newest version first.

## 0.1.63

### New

- **A new look, and themes that carry all of it.** `dark` and `light` are drawn in the manner of Blender: neutral
  greys, round corners, sections as cards, one blue, soft shadows, quiet tabs, text in Inter, which comes with emtk.
  An application takes the new look without a change. The look so far is there as `classic_dark` and `classic_light`;
  `$EMTK_THEME` names the theme to start in, and `theme.apply_theme(name)` switches at any time.
- **The themes are quiet.** Areas, tables and bars are told apart by their tone and have no outline; one hair line is
  left under the header of a table and beside the title of a section. Captions are a little dimmer than their values.
  A panel with an accent keeps its colour in every theme: the shown tab, a floating title bar and the stripe under the
  tabs in full, the other tabs, the section headers and the buttons in a tint. Scroll bars are thin until the pointer is near, and the bar between two panes appears under it. The measures
  are `area_border`, `table_lines`, `accent_line`, `scrollbar_rest` and `section_spacing`, the colours `LABEL`,
  `CHECK_BORDER`, `ROW_HOVERED` and `SPLITTER`.
- The buttons `danger` and `warning` are neutral with a coloured label and filled under the pointer, while held and
  with the keyboard focus, so that a group has one filled button (`ButtonRole.quiet`; `--danger-quiet` in a sheet).
- A field of a form that is left with Tab commits what was typed, as after a click elsewhere.
- Shadows of windows and pop-ups fade out pixel by pixel, and the card of a running calculation is as compact as the
  other pop-ups.
- The rows of a table are marked over its whole width, and rows that cannot be changed are set in the regular weight.
- **The themes are compact.** A row of a form takes 19 pixels at scale 1 (Blender's: 20 to 22), the letters keep their
  size, and a target is as high as its row: `touch_extra_padding` lets a field be hit up to the next one. Less room
  goes to the padding of docks and windows, to rules and indents, and to the margins of plots.
- **Changes that lie over every theme**, for a settings page: `theme.set_adjustments(theme.Adjustments(...))` with
  `compact` (on; off gives rows, docks, menus, tables and plots more room), `corners`, `accent`, `tint`, `outlines`,
  `table_lines` and `shadows`. They stay when another theme is chosen and hold for style sheets too. An accent or a
  tint has the brightness of the colour it replaces, so text can be read in every one.
  `theme_preview.card_size()` is the size of a theme's card with the distances in force.
- Corners are two pixels, those of windows and docks three. `boxes.corner(most)` gives a widget of one's own a radius
  that never goes beyond the theme's.
- **The interface is set in semi-bold**, the running text of documentation stays regular. `ui.bold` of `emtk.fonts` is
  `None` (as the theme), `True` or `False`: what the user chooses goes before the theme, whose measure is `bold_text`.
  `fonts.role_bold(role)` tells the weight in force, and widths are measured in the face that is drawn
  (`painter.bold_font`).
- In a form with one field to a line, short fields stand side by side in even columns while there is room
  (`form_columns`, `column_spacing`). A number without a `width` is a short field, `number_digits` wide, and wide enough
  for its limits and its value. A choice without a `width` is one too, as wide as its longest option; with an option
  of more than 28 characters, or wider than a column, it keeps its line. Check boxes, texts and rows of buttons begin where the captions begin. A field gives up
  to half of its declared `width` before its caption goes on a line of its own.
- A `custom` section of a form with a `label` is a row of the form: the caption stands in the common column, and the
  host's function gets the width beside it. Without a `label` it has the whole line, as before.
- The tabs of a workspace (`Region(workspace=True)`) stand in the row of its buttons Tile, Cascade, Tabbed and Windows.
- A dock manager inside a window of another one: `DockWindow.nested`. The buttons of its workspace stand in the tab
  strip of the outer manager, right of the tabs, so that one strip is above the documents and not two or three; a
  single docked document has no tab. The windows of both managers are kept in drawing order.
- The menu *Windows* of a workspace shows the documents that were closed.
- Every measure of density is the theme's, in one table (`emtk.style.METRICS`; the manual lists them): `indent`,
  `group_spacing`, `rule_padding`, `window_padding`, `dock_padding`, `dock_gap`, `dialog_padding`, `scrollbar_size`,
  `menu_padding`, `tooltip_padding`, `cell_padding`, `plot_padding`, `plot_label_padding`, `legend_padding`,
  `legend_inner_padding` and `touch_extra_padding`. A style sheet sets them too (`--dock-padding: 8px`).
- A theme (`emtk.theme.Theme`) has measures (corner radii, padding, spacing, shadow), faces and button colours beside
  its palette. `theme.register_theme(name, palette, base=..., metrics=...)` makes one from a few changes to another,
  and a style sheet gives what it names and takes the rest from `dark` or `light`. `palette, border = THEMES[name]`
  still works. The manual has a page on themes.
- The shipped style sheets are the themes `dark` and `light` and four tints of `dark` (blue, green, orange, violet),
  with every colour and measure by its name. `stylesheet.to_stylesheet(theme)` writes such a sheet, and a sheet can
  set every measure (`--window-rounding: 4px`) and the colours of the main button (`--primary: #3c629e`).
- A theme can be seen before it is chosen: `emtk.theme_preview.theme_card(label, theme)` is a button that shows a small
  window with real controls in that theme. `with theme.look(name):` draws a part of a frame in another theme, and
  `stylesheet.read_stylesheet(sheet)` reads a style sheet as a theme without applying it.
- Text looks the same on every computer: PIL's Raqm layout, which only some Linux installations have, is not used.
- Accents of docked windows are a line on the tab in the new themes; how far they colour the tab, its headings and
  its buttons is a measure of the theme (`accent_tint`).
- The folding sections of a form are drawn like `im.collapsing_header`, which takes a `width`; the node editor takes
  its colours from the theme.
- `im.scroll_to_rect(rect)` scrolls the region that hides an item, so that a guide can point at a control below the
  visible part of a form.
- For a host that keeps the vertices of a frame: `ImageAtlas.moves` counts how often images were moved, and
  `QuadPainter.drawn_images` are the images the vertices show.
- `emtk.boxes` draws fields, cards, rows, shadows and pop-ups with the corners of the theme, for widgets of one's own.
- The generic font family `theme` is the interface face of the theme. A face chosen in the font settings goes before it.

### Removed

- **Qt.** `emtk.qt_host` (`ControlHost`), `emtk.qt_painter` (`QtPainter`), the Qt window of `emtk.wgpu_host`
  (`WgpuControlHost`, `make_wgpu_control_host`, `wgpu_host_class`), `emtk.native.launch_qt_first` and
  `emtk.tk_host.qt_application_exists` are gone. A program opens its window with `emtk.native.NativeHost(app).run()`,
  or with `emtk.tk_host.TkHost` on a machine without a graphics card; both take the same `app`. On macOS `TkHost`
  raises an error where glfw already has a window; Python aborted (`emtk.tk_host.tk_can_start`).

### Changed

- The content of a window (`im.begin`) keeps `window_padding` from its edge in the new themes; a table stood at the
  very edge. For a window that a program fills itself: `im.push_style_var("window_padding", (0.0, 0.0))`.
- `DockWindow.padding` is `None` unless a program sets it: the padding of the theme.
- The titles of dock tabs are not cut. Tabs that do not fit stand closer, then go on in a second and third row, as those
  of a tab bar do; in a panel too low for that the strip scrolls, with the shown tab in view. `style.tab_cap` and
  `DockManager.MIN_TAB_W` are gone.
- The bar between two docks is taken from two pixels beside it as well.
- In a text (`render_markdown`) what follows a list stands apart from its last item.
- The label of a check box or radio button stands beside its box; it stood where the label of a full-height box would.
- An `ImApp` applies the default theme when nobody has applied one. A program that draws with a painter and widgets
  only keeps the classic look until it calls `theme.apply_theme`.
- The buttons of a question take the green, red and amber of the theme (`message_dialog.role_colours`).
- `style.VALUE` is the colour of the value a control shows, `style.GOLD` that of the text cursor and of what has the
  keyboard. In `dark` and `light` values are written like other text and the text cursor is blue.
- `CirclePlot` takes the colours of its labels from the theme.
- 3D plots of a program that calls no `implot3d.create_context()` follow a change of theme too.
- The buttons of the chat (`draw_chat_input_bar`) and of the help window have the button colours of the theme, and Send is
  greyed as long as there is no message.
- In the light themes: the marked line, its number and the second and further cursors of the text editor, the byte
  being typed and a highlighted range in the memory editor, and the small plot of a tooltip can be seen.
- The colour field behind `#rrggbb` in the text editor is as high as the line, and the ink on a translucent colour is
  chosen for what is seen; brackets are dark enough for the light palette.
- `implot.plot_text(..., backed=True)` lays a translucent field in the plot's background colour under a label, for labels
  on images and heat maps; in a light theme they were dark on dark.
- The memory editor draws in the face of the role `code`, and a click on a letter selects the byte under it; at the end
  of a line it was up to two bytes off.
- Text and small buttons beside a button, a field or a check box (`im.same_line`) are level with its label, as in Dear
  ImGui; they stood a few pixels higher. `Layout.text_drop` tells how far below the cursor that is.
- `gallery.picture` draws at twice the size in the interface face, as a sharp screen shows it.
- A cursor moved along a line (`same_line`, then `set_cursor_pos_x`) stays on it: a name at the right of a menu bar is
  level with the titles.
- `testing.Driver` measures and draws text in the interface face, as a window does; `Driver.screenshot(path, scale=2)`
  gives a sharp picture.

### Repaired

- The name under a node of the node editor was cut at 96 pixels times the zoom. It takes the room up to the next node
  or name; `Style.node_label_max_width` is what it gets where there is none.
- `EditorContext.fit_to_content` framed the graph as if there were no small map, and a node could lie behind it; the
  names under the nodes at the edge stuck out of the editor.
- The arrows of a scrolled tab strip had the tooltip of the fold button.
- A GPU painter without a place for glyphs raised an error when a font was set for the interface. It keeps the baked
  face now for text nobody chose a face for.
- A row of buttons that got exactly the width of its labels drew each as wide as the row, so the last were cut; which
  labels did so depended on the last digit of a sum.
- A link whose colour has no brighter shade did not change under the pointer.
- The label of a table's selector cell stands at the left also when its value is a number; it lay under the arrow.
- The caption of a column of check boxes stands over the boxes in the new themes, not at the right edge.
- A text field of several lines had no outline in the light theme, and its first line was tinted although nobody typed
  there.
- The lowest number beside a plot touched the first number under it.
- The right border of a field was cut in a child window whose width is not a whole number of pixels.
- A slider and the text of a colour end where the other fields of a form end.
- `im.heading` is set in the bold cut of the interface's face, not in another sans-serif.
- `implot.export_plot_svg` ends a line at a missing value, as the plot does; it drew over the gap.
- Pictograms that are a sign in one dark grey (`➕`, `➖`, `〰`) are drawn in the text colour; on a dark button they were
  all but lost.
- The settings list showed a text cursor in every text field, a broken frame, and numbers that touched their buttons.
  A press beside the buttons of a number lowered it, and a number above 100 without an upper limit was shown as 100.
- A menu showed the id behind a label (`im.menu_item("Open##b")` was drawn as "Open##b").
- An empty row stood below a menu bar (`im.end_menu_bar`), and its rule did not touch the bar.
- *Tile*, *Cascade*, *Tabbed* and *Windows* of a workspace have the outline of a button in the light theme.

## 0.1.62

### Repaired

- **In a browser page nothing could compute on the graphics card.** `emtk.wgpu_host.default_device` failed there, because
  the features of the adapter could not be searched; a program was told that there is no graphics card.
  `features` of adapter and device is a set of names now.
- **The note of a selected table row covered what stands below the table** (`fit_rows`). Such a table keeps two lines
  free for it when any of its rows has a note, whether one is selected or not.
- **Files saved in a browser page were lost.** An app in a page writes into the page's own memory, which the
  user cannot open and which is gone when the tab closes; "Save" ended without a download. What is
  saved to a path chosen in the file dialog now goes to the browser's downloads, a chosen folder as one
  `.zip`. The listing's menu can download a file or folder. Files in a mounted folder are on the disk
  already and are left alone. An app that saves again to the same path calls `emtk.web.outbox.expect(path)`.
- **Subscripts could not be read.** Unicode has no subscript D, b or c and no capitals; look-alikes stood in for
  them, and `I_{DD}` appeared as two small rho or as empty boxes. Such letters are now drawn as they
  are, smaller and lower, in labels, text, Markdown, plots and turned axis names.
- **Formulas shown as text were wrong in places:** `\tfrac32` read 32 instead of 3/2, `\sqrt{n^2-\mathrm{NA}^2}`
  put NA² outside the root, and only the first letter of `\lambda_\text{bg}` was a subscript.
- A tooltip set after `implot.end_plot()` showed over the legend only. The plot is the last item now, for
  `is_item_hovered()` and `get_item_rect()` too; the same after `end_subplots()`.
- **A dashed curve of many samples held the program.** It was drawn dash by dash and segment by segment, also
  far outside the plot when zoomed in: 16000 samples took 3.7 s a frame, now 20 ms.
- **In a window with docks the Tab key reached no control.** It went back and forth between the dividers. It now
  passes by dividers, title bars, panel buttons and the edges of table columns.
- `1e999` or a number of thousands of digits in a whole-number field raised an `OverflowError`. The field
  keeps its value.

### Changed

- A page no longer sends the traceback of a failed frame to its server; it can name the user's files. Only
  `emtk.web.serve.serve()`, the development server, asks for it (`Bundle.report_errors`).
- A page no longer warns that it has no installed fonts.

### New

- `latex_to_unicode(formula, markup=True)` keeps scripts that Unicode lacks as `_{…}`, which every text of emtk
  draws. `script_text.draw_line` and `line_width` draw and measure one line with its scripts.
- `Context.last_item()` and `set_last_item()`.

## 0.1.61

- Tables scroll inside their own height while the header row stays (`SCROLL_Y`, `table_setup_scroll_freeze`), and
  draw only the rows in view. The header row of a `begin_table` table looks like that of every other table.
- The end of an edit can be told: `is_item_deactivated_after_edit`, `is_item_edited`, `is_item_toggled_open`;
  `is_item_active` is true while someone types.
- An empty table can say why (`placeholder`).
- Every text of a form is translated: information, suffixes, units and the descriptions in a menu bar.
- Aligned labels leave numbers the room for their digits.
- Plots of many points are drawn much faster, and dense areas show all their samples.
- A long error message can be read in full inside its window.
- Without a graphics device, or with a painter that has no glyphs, the message says what helps.
- A double click opens a number for typing also where frames take long; raised digits in a time field no longer
  end the program.
- The manual shows every widget, and every public function is described.
