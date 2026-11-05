"""The ribbon bar: tabs, grouped large/small buttons, tooltips, folding, search and overflow."""

from __future__ import annotations

from emtk import im
from emtk.app import ImApp
from emtk.ribbon import Ribbon, RibbonButton, RibbonGroup, RibbonTab
from emtk.testing import Driver


def _tabs(pressed: list[str]) -> list[RibbonTab]:
    def button(key, label, icon, **kwargs):
        return RibbonButton(key, label, icon, tooltip=f"Open {label}.",
                            on_press=lambda: pressed.append("cb:" + key), **kwargs)

    return [
        RibbonTab("Spectroscopy", [
            RibbonGroup("Decay", [button("decay", "Decay Analysis", "📉", large=True)]),
            RibbonGroup("Correlation", [button("fcs", "FCS", "〰️"), button("pch", "PCH", "📊")]),
            RibbonGroup("Single-Molecule", [
                button("alex", "ALEX Suite", "🚦"), button("burst", "Burst Analysis", "💥"),
                button("trace", "Intensity trace", "📶"), button("browser", "Trace Browser", "📈"),
            ]),
            RibbonGroup("Kinetics", [button("hmm", "Hidden Markov model", "🔀")]),
            RibbonGroup("Imaging", [button("image", "Image Tools", "🔬", large=True)]),
        ]),
        RibbonTab("Tools", [
            RibbonGroup("System", [button("games", "Games", "🎮"),
                                   button("off", "Disabled tool", "🚫", enabled=False)]),
        ]),
    ]


class _App(ImApp):
    def __init__(self, ribbon: Ribbon, width_box=None) -> None:
        self.ribbon = ribbon
        self.item_rects = ribbon.item_rects
        self.returned: list[str] = []
        super().__init__(self.gui)

    def gui(self) -> None:
        width, height = im.get_main_viewport().size
        im.set_next_window_pos((0.0, 0.0), im.Cond.ALWAYS)
        im.set_next_window_size((width, height), im.Cond.ALWAYS)
        if im.begin("ribbon host", flags=im.WindowFlags.NO_TITLE_BAR | im.WindowFlags.NO_RESIZE):
            key = self.ribbon.draw((0.0, 0.0, width, self.ribbon.height()))
            if key:
                self.returned.append(key)
        im.end()


def _driver(width=1200, pressed=None):
    pressed = [] if pressed is None else pressed
    ribbon = Ribbon(_tabs(pressed))
    app = _App(ribbon)
    driver = Driver(app, size=(width, 300))
    driver.frame(2)
    return driver, ribbon, app, pressed


def test_tabs_groups_and_buttons_are_drawn_with_icons_and_captions():
    driver, ribbon, _app, _pressed = _driver()
    painter = driver.frame()
    strings = painter.strings
    for text in ("Spectroscopy", "Tools", "Decay", "Correlation", "Single-Molecule", "FCS", "PCH",
                 "ALEX Suite", "Trace Browser"):
        assert text in strings, text
    # Icons are colour images (emtk.icons), not strings.
    icons = {icon for icon, *_box in painter.icons}
    assert {"📉", "📊", "🚦"} <= icons
    assert "Games" not in strings  # another tab's button
    # A large button is as tall as the band; a small one is one row.
    large = driver.rect("ribbon.button.decay")
    small = driver.rect("ribbon.button.fcs")
    assert large[3] > 2.5 * small[3]
    # Four small buttons make two columns of up to three.
    alex, browser = driver.rect("ribbon.button.alex"), driver.rect("ribbon.button.browser")
    assert browser[0] > alex[0] and browser[1] == alex[1]
    assert set(ribbon.group_modes.values()) == {"full"}


def test_a_pressed_button_fires_its_callback_and_returns_its_key():
    driver, _ribbon, app, pressed = _driver()
    driver.click("ribbon.button.pch")
    assert pressed == ["cb:pch"]
    assert app.returned == ["pch"]


def test_a_tab_click_switches_the_band():
    driver, ribbon, _app, pressed = _driver()
    driver.click("ribbon.tab.Tools")
    assert ribbon.current == "Tools"
    painter = driver.frame()
    assert "Games" in painter.strings and "FCS" not in painter.strings
    driver.click("ribbon.button.off")
    assert pressed == []  # a disabled button does not fire
    driver.click("ribbon.button.games")
    assert pressed == ["cb:games"]


def test_a_button_shows_its_tooltip():
    driver, _ribbon, _app, _pressed = _driver()
    driver.hover("ribbon.button.burst")
    for _ in range(40):
        driver.surface.on_pointer_move(*driver._pointer, 0, 0)
        painter = driver.frame()
        if "Open Burst Analysis." in painter.strings:
            break
        import time

        time.sleep(0.02)
    assert "Open Burst Analysis." in painter.strings


def test_narrow_width_collapses_groups_from_the_right_and_keeps_every_button_reachable():
    driver, ribbon, app, pressed = _driver(width=600)
    modes = ribbon.group_modes
    assert modes["Imaging"] != "full" and modes["Decay"] == "full"
    order = ["Decay", "Correlation", "Single-Molecule", "Kinetics", "Imaging"]
    ranks = {"full": 0, "collapsed": 1, "overflow": 2}
    assert [ranks[modes[g]] for g in order] == sorted(ranks[modes[g]] for g in order)
    # The collapsed group opens a menu of its buttons; picking one fires it.
    target = "ribbon.group.Spectroscopy.Kinetics" if modes["Kinetics"] == "collapsed" else "ribbon.overflow"
    driver.click(target)
    driver.frame()
    driver.click("Hidden Markov model")
    driver.frame()
    assert pressed == ["cb:hmm"]
    assert "hmm" in app.returned


def test_very_narrow_width_puts_the_rest_behind_the_overflow_button():
    driver, ribbon, _app, pressed = _driver(width=300)
    assert "overflow" in ribbon.group_modes.values()
    driver.click("ribbon.overflow")
    painter = driver.frame()
    assert "Image Tools" in painter.strings
    driver.click("Image Tools")
    driver.frame()
    assert pressed == ["cb:image"]


def test_search_lists_matching_buttons_of_every_tab():
    driver, ribbon, _app, pressed = _driver()
    ribbon.query = "gam"
    painter = driver.frame(2)
    assert "Games" in painter.strings and "FCS" not in painter.strings
    driver.click("ribbon.button.games")
    assert pressed == ["cb:games"]
    ribbon.query = "zzz"
    assert "No tool matches the search." in driver.frame(2).strings


def test_folding_hides_the_band_and_a_tab_click_shows_it_for_one_pick():
    driver, ribbon, _app, pressed = _driver()
    tall = ribbon.height()
    driver.click("ribbon.fold")
    assert ribbon.folded and ribbon.height() < tall
    assert "FCS" not in driver.frame().strings
    driver.click("ribbon.tab.Spectroscopy")
    assert ribbon.peek and ribbon.height() == tall
    driver.click("ribbon.button.fcs")
    assert pressed == ["cb:fcs"] and not ribbon.peek
    driver.click("ribbon.fold")
    assert not ribbon.folded


def test_menu_rows_with_icons_share_one_label_column():
    from emtk.testing import RecordingPainter
    from emtk.widgets.menus import Popup, MenuItem

    painter = RecordingPainter()
    popup = Popup([MenuItem("With icon", icon="🔬"), MenuItem("Plain")])
    popup.open_at(10.0, 10.0)
    popup.open = True
    popup.draw(painter, 0.0, 0.0, 400.0, 300.0)
    xs = {t[5]: t[0] for t in painter.texts}
    icon_x = {icon: x for icon, x, *_rest in painter.icons}
    assert "🔬" in icon_x
    assert xs["With icon"] == xs["Plain"] > icon_x["🔬"]


def test_an_unpinned_ribbon_folds_after_a_pick_and_a_pinned_one_keeps_its_state():
    pressed: list[str] = []
    ribbon = Ribbon(_tabs(pressed), pin=True)
    app = _App(ribbon)
    driver = Driver(app, size=(1200, 300))
    driver.frame(2)
    assert ribbon.pinned and not ribbon.folded
    driver.click("ribbon.pin")  # unpin: auto-fold
    driver.frame(2)
    assert not ribbon.pinned and ribbon.folded
    driver.click("ribbon.tab.Spectroscopy")  # the band shows for one pick
    driver.frame(2)
    assert ribbon.height() > ribbon.tab_row_height()
    driver.click("ribbon.button.fcs")
    driver.frame(2)
    assert pressed == ["cb:fcs"] and ribbon.folded and ribbon.height() == ribbon.tab_row_height()
    assert ribbon.state() == {"pinned": False}
    driver.click("ribbon.pin")  # pin again: unfolded and staying
    driver.frame(2)
    assert ribbon.pinned and not ribbon.folded
    ribbon.folded, ribbon.current = True, "Tools"
    kept = ribbon.state()
    assert kept == {"pinned": True, "folded": True, "current": "Tools"}
    fresh = Ribbon(_tabs([]), pin=True)
    fresh.restore(kept)
    assert fresh.folded and fresh.current == "Tools" and fresh.pinned
    fresh.restore({"pinned": False})
    assert fresh.folded and not fresh.pinned


def test_the_pin_is_drawn_only_when_asked_for():
    driver, ribbon, _app, _pressed = _driver()
    assert "ribbon.pin" not in ribbon.item_rects


def test_an_idle_frame_measures_nothing_again(monkeypatch):
    """The groups are measured once: a frame with the same tabs, font and width asks no text
    width again; a relabelled button and a narrower window are measured anew, and the layout is
    the one a fresh ribbon computes."""
    driver, ribbon, _app, _pressed = _driver(width=1200)
    calls = []
    real = Ribbon._measure_columns

    def counted(self, group):
        calls.append(group.title)
        return real(self, group)

    monkeypatch.setattr(Ribbon, "_measure_columns", counted)
    driver.frame(2)
    assert calls == []
    modes = dict(ribbon.group_modes)
    ribbon.tabs[0].groups[1].buttons[0].label = "Fluorescence correlation spectroscopy"
    driver.frame()
    assert calls == ["Correlation"]
    driver.draw(size=(420, 300))
    narrow = dict(ribbon.group_modes)
    assert narrow != modes
    monkeypatch.setattr(Ribbon, "_measure_columns", real)
    fresh = Ribbon(_tabs([]))
    fresh.tabs[0].groups[1].buttons[0].label = "Fluorescence correlation spectroscopy"
    Driver(_App(fresh), size=(420, 300)).frame(2)
    assert fresh.group_modes == narrow
