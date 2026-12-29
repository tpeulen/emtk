"""Tabs that do not fit one row go on in the next, those of docks and those of a tab bar; no title is cut."""

from __future__ import annotations

from emtk import im
from emtk.app import ImApp
from emtk.docking import DockManager, Region
from emtk.events import LEFT_BUTTON
from emtk.testing import Driver

LONG = "Channel definition"


class TabsApp(ImApp):
    def __init__(self):
        self.docks = DockManager(Region("main"))
        self.docks.add_window("params", "IRF parameters", self.content, dock="main")
        self.docks.add_window("channels", LONG, self.content, dock="main")
        super().__init__(self.gui)
        self.io.wall_clock = False

    def content(self, box):
        im.text("content")

    def gui(self):
        self.docks.draw(im.get_current_context().box)


def _least():
    """The width in which both tabs just stand in one row, as close as they may."""
    app, painter = _strip(700)
    texts = painter.text_width("IRF parameters") + painter.text_width(LONG)
    return int(texts + 4.0 * DockManager.MIN_TAB_PAD + app.docks._title_h + 3.0 + 2.0) + 1


def _strip(width):
    app = TabsApp()
    painter = Driver(app, (width, 200)).frame(3)
    return app, painter


def _titles(app, painter):
    """``{key: (title as drawn, its tab)}`` of the strip."""
    rects = dict(app.docks._tab_rects["main"])
    out = {}
    for key, (x, y, w, h) in rects.items():
        out[key] = (next((t[5] for t in painter.texts if x <= t[0] < x + w and y <= t[1] < y + h
                          and t[5] != "×"), None), rects[key])
    return out


def test_tabs_that_nearly_fit_stand_closer_and_keep_their_titles():
    width = _least()
    app, painter = _strip(width)
    shown = _titles(app, painter)
    assert {title for title, _tab in shown.values()} == {"IRF parameters", LONG}
    assert len({tab[1] for _title, tab in shown.values()}) == 1
    for title, (x, _y, w, _h) in shown.values():
        assert x + w <= width
        assert w >= painter.text_width(title) + 2.0 * DockManager.MIN_TAB_PAD


def test_tabs_that_do_not_fit_go_on_in_a_further_row_and_the_panel_begins_below_it():
    app, painter = _strip(_least() - 10)
    shown = _titles(app, painter)
    assert {title for title, _tab in shown.values()} == {"IRF parameters", LONG}
    assert len({tab[1] for _title, tab in shown.values()}) == 2
    lowest = max(tab[1] + tab[3] for _title, tab in shown.values())
    window = app.docks.windows["params"]
    assert window.content[1] >= lowest
    assert next(t for t in painter.texts if t[5] == "content")[1] >= lowest


def test_a_tab_of_the_second_row_is_picked_by_a_click_and_the_rows_stay():
    app, _painter = _strip(_least() - 10)
    driver = Driver(app, (_least() - 10, 200))
    driver.frame(2)
    before = dict(app.docks._tab_rects["main"])
    x, y, _w, h = app.docks.tab_rect("channels")
    driver.click((x + 12.0, y + h / 2.0))
    driver.frame(2)
    assert app.docks.active_tab("main") == "channels"
    assert dict(app.docks._tab_rects["main"]) == before


def test_a_tab_dragged_to_the_second_row_goes_there():
    app, _painter = _strip(_least() - 10)
    driver = Driver(app, (_least() - 10, 200))
    driver.frame(2)
    x, y, _w, h = app.docks.tab_rect("params")
    x2, y2, w2, _h2 = app.docks.tab_rect("channels")
    app.pointer_press(x + 10.0, y + h / 2.0, LEFT_BUTTON)
    driver.frame(1)
    app.pointer_move(x2 + w2 - 4.0, y2 + h / 2.0, LEFT_BUTTON)
    driver.frame(1)
    app.pointer_release(x2 + w2 - 4.0, y2 + h / 2.0, LEFT_BUTTON)
    driver.frame(2)
    assert app.docks.tabs["main"] == ["channels", "params"]


def test_in_a_low_panel_the_tabs_scroll_with_the_shown_one_in_view():
    app = TabsApp()
    width = _least() - 10
    driver = Driver(app, (width, 40))
    driver.frame(3)
    assert len({tab[1] for _key, tab in app.docks._tab_rects["main"]}) == 1
    for key in ("channels", "params"):
        app.docks.focus(key)
        painter = driver.frame(3)
        title, (x, _y, w, _h) = _titles(app, painter)[key]
        assert title == app.docks.windows[key].title and x >= 0.0
        assert x + w <= width - 2.0 * app.docks._title_h


def test_a_wide_strip_keeps_every_title_whole():
    _app, painter = _strip(700)
    assert any(t[5] == LONG for t in painter.texts)
    assert any(t[5] == "IRF parameters" for t in painter.texts)


TITLES = ("Spectrum", "Duration", "Photons per burst", "Distance", "Fragments")


def _bar():
    im.begin("bars")
    if im.begin_tab_bar("tabs"):
        for title in TITLES:
            if im.begin_tab_item(title):
                im.text("body " + title)
                im.end_tab_item()
        im.end_tab_bar()
    im.end()


def _label_rects(painter):
    return {t[5]: (t[0], t[1]) for t in painter.texts if t[5] in TITLES}


def test_a_tab_bar_wider_than_its_window_wraps_its_tabs_onto_more_rows_all_inside_it():
    painter = Driver(_bar, size=(300, 240)).frame(4)
    where = _label_rects(painter)
    assert set(where) == set(TITLES)  # every tab is drawn whole
    assert len({y for _x, y in where.values()}) >= 2  # on more than one row
    for title, (x, _y) in where.items():
        assert x + painter.text_width(title) <= 300.0


def test_a_tab_bar_that_fits_stays_on_one_row():
    painter = Driver(_bar, size=(900, 240)).frame(4)
    where = _label_rects(painter)
    assert set(where) == set(TITLES)
    assert len({y for _x, y in where.values()}) == 1


def test_a_wrapped_tab_bar_still_selects_by_click():
    driver = Driver(_bar, size=(300, 240))
    painter = driver.frame(4)
    x, y = _label_rects(painter)["Fragments"]
    driver.click((x + 4.0, y + 4.0))
    texts = [t[5] for t in driver.frame(3).texts]
    assert "body Fragments" in texts
