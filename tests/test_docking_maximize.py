"""A double click on a dock's tab shows that window over the whole dock area; Restore (or a
double click on its title) brings the layout back, as it was."""

from test_docking import BOX, Driver, make


def _double_click(host, point):
    host.press(*point, clicks=1)
    host.release(*point)
    host.press(*point, clicks=2)
    host.release(*point)


def test_a_double_clicked_tab_fills_the_dock_area_and_restore_brings_the_layout_back():
    docks, log = make()
    host = Driver(docks)
    regions = dict(docks.region_boxes)
    _double_click(host, host.tab("plot"))
    assert docks.maximized == "plot"
    log.clear()
    host.frame()
    assert docks.window("plot").frame == BOX
    assert {key for key, _box in log} == {"plot"}  # the others are not drawn
    assert docks.window("form").content is None and docks.window("notes").content is None
    x, y, w, h = docks.window("plot").content
    assert w > BOX[2] - 20.0 and h > BOX[3] - docks._title_h - 20.0
    _double_click(host, (BOX[0] + 40.0, BOX[1] + docks._title_h / 2.0))  # the title
    assert docks.maximized is None
    host.frame()
    assert docks.region_boxes == regions and docks.region_of("plot") == "center"


def test_restore_button_and_a_closed_window_end_the_maximized_view():
    docks, _log = make()
    host = Driver(docks)
    docks.toggle_maximized("form")
    host.frame()
    texts = [t for t in host.painter.texts if t[5] == "Restore"]
    assert texts, "the maximized window shows a Restore button"
    x, y, w, h = texts[0][:4]
    host.press(x + w / 2.0, y + h / 2.0)
    host.release(x + w / 2.0, y + h / 2.0)
    assert docks.maximized is None
    docks.toggle_maximized("table")
    docks.window("table").visible = False
    host.frame()
    assert docks.maximized is None
