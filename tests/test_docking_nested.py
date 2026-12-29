"""emtk.docking: a dock manager inside a window of another one (``DockWindow.nested``)."""
from __future__ import annotations

import pytest

from emtk import im, theme
from emtk.app import ImApp
from emtk.docking import DockManager, Region, Split
from emtk.events import LEFT_BUTTON
from emtk.testing import MetricPainter

BOX = (0.0, 0.0, 900.0, 600.0)
BUTTONS = ("Tile", "Cascade", "Tabbed", "Windows")


def _content(key):
    def draw(_box):
        im.text(f"content of {key}")
    return draw


def make(documents=("start", "a", "b"), docked=("start",), tools=("one",), nested=True):
    """A shell with tools beside a workspace of its own dock manager, as ChiSurf has it."""
    inner = DockManager(Region("center", workspace=True), name="documents")
    for index, key in enumerate(documents):
        inner.add_window(key, key.title(), _content(key), workspace=True,
                         dock="center" if key in docked else None,
                         box=(300.0 + 20 * index, 80.0 + 20 * index, 260.0, 160.0))
    outer = DockManager(Split("h", 0.2, Region("left"), Region("center")), name="shell")
    outer.add_window("tools", "Tools", _content("tools"), dock="left")
    how = {"nested": inner} if nested else {"draw": inner.draw, "padding": 0.0}
    outer.add_window("workspace", "Workspace", dock="center", closable=False, scrollable=False, **how)
    for key in tools:
        outer.add_window(key, key.title(), _content(key), dock="center")
    return outer, inner


class Host:
    def __init__(self, outer, box=BOX):
        self.outer, self.box = outer, box
        self.app = ImApp(lambda: outer.draw(self.box))
        self.frame(3)

    def frame(self, n=1):
        for _ in range(n):
            self.painter = MetricPainter()
            self.app.draw(self.painter, *self.box)
        return self.painter

    def click(self, target):
        x, y = self.at(target)
        self.app.pointer_move(x, y, 0, 0)
        self.frame()
        self.app.pointer_press(x, y, LEFT_BUTTON, 0, 1)
        self.frame()
        self.app.pointer_release(x, y, LEFT_BUTTON)
        self.frame(2)

    def at(self, target):
        if isinstance(target, str):
            target = self.texts(target)[-1]
        x, y, w, h = target[:4]
        return x + w / 2.0, y + h / 2.0

    def texts(self, label):
        return [t for t in self.painter.texts if t[5].strip() == label]


@pytest.fixture(params=["dark", "light", "classic_dark"], autouse=True)
def look(request):
    theme.apply_theme(request.param)
    return request.param


def test_the_buttons_stand_once_and_in_the_strip_of_the_outer_manager():
    outer, inner = make()
    host = Host(outer)
    x, y, w, _h = outer.region_boxes["center"]
    assert all(len(host.texts(label)) == 1 for label in BUTTONS)
    assert set(inner._workspace_buttons) == {"tile", "cascade", "tabbed", "windows"}
    for bx, by, bw, bh in inner._workspace_buttons.values():
        assert y <= by and by + bh <= y + outer._title_h
        assert x + 0.5 * w < bx and bx + bw <= x + w
    assert not host.texts("Start"), "one document needs no tab"


def test_the_workspace_begins_below_the_one_strip():
    outer, inner = make()
    host = Host(outer)
    x, y, w, h = outer.region_boxes["center"]
    below = y + outer._title_h
    assert inner.box == (x, below, w, h - outer._title_h)
    assert inner.floating_bounds() == inner.box
    assert inner.window("start").frame == inner.box
    # and a second docked document brings the tabs of the inner manager back
    inner.dock("a", "center")
    host.frame(2)
    tabs = dict(inner._tab_rects["center"])
    assert set(tabs) == {"start", "a"} and all(below <= rect[1] for rect in tabs.values())
    assert inner.floating_bounds()[1] == pytest.approx(below + inner._title_h)


def test_the_buttons_arrange_the_documents():
    outer, inner = make()
    host = Host(outer)
    host.click("Tabbed")
    assert inner.docked("center") == ["start", "a", "b"]
    host.click("Tile")
    assert not inner.docked("center") and len(inner.floating()) == 3
    bounds = inner.floating_bounds()
    shown = [key for key in inner.floating() if not inner.window(key).minimized]
    assert len(shown) >= 2
    for key in shown:
        x, y, w, h = inner.window(key).frame
        assert bounds[0] - 0.5 <= x and bounds[1] - 0.5 <= y
        assert x + w <= bounds[0] + bounds[2] + 0.5 and y + h <= bounds[1] + bounds[3] + 0.5
    host.click("Cascade")
    assert len({inner.window(key).frame[:2] for key in inner.floating()}) == 3


def test_a_tool_on_top_hides_the_buttons_and_they_come_back():
    outer, _inner = make()
    host = Host(outer)
    outer.focus("one")
    host.frame(2)
    assert not any(host.texts(label) for label in BUTTONS)
    outer.focus("workspace")
    host.frame(2)
    assert all(host.texts(label) for label in BUTTONS)


def test_the_buttons_keep_their_place_beside_many_tabs():
    few, inner_few = make()
    Host(few)
    many, inner_many = make(tools=[f"tool number {i}" for i in range(12)])
    Host(many)
    assert inner_many._workspace_buttons == inner_few._workspace_buttons
    left = min(rect[0] for rect in inner_many._workspace_buttons.values())
    first_row = many.region_boxes["center"][1] + many._title_h
    for _key, (x, y, w, _h) in many._tab_rects["center"]:
        assert y >= first_row - 1.0 or x + w <= left + 0.5 or many._tab_scroll["center"] >= 0.0
    # however many tabs there are, the workspace lies below their rows
    assert inner_many.box[1] == pytest.approx(many.region_boxes["center"][1] + many._strip_heights["center"])


def test_a_narrow_strip_leaves_the_buttons_to_the_inner_manager():
    outer, inner = make()
    host = Host(outer, (0.0, 0.0, 420.0, 400.0))
    assert not inner._hosted
    assert inner._workspace_buttons["tile"][1] >= inner.box[1]
    assert len(host.texts("Tile")) == 1


def test_the_help_button_of_the_only_document_and_that_of_the_window_do_not_overlap():
    pressed = []
    outer, inner = make()
    inner.window("start").title_buttons = [("?", lambda: pressed.append("start"), "Help")]
    outer.window("workspace").title_buttons = [("i", lambda: pressed.append("workspace"), "About")]
    host = Host(outer)
    rects = [*inner._workspace_buttons.values(), inner.window("start").title_button_rects[0],
             outer.window("workspace").title_button_rects[0]]
    rects.sort()
    assert all(a[0] + a[2] <= b[0] for a, b in zip(rects, rects[1:]))
    host.click(inner.window("start").title_button_rects[0])
    host.click(outer.window("workspace").title_button_rects[0])
    assert pressed == ["start", "workspace"]
    # with a strip of its own the document keeps its button there
    inner.dock("a", "center")
    inner.focus("start")
    host.frame(2)
    assert inner.window("start").title_button_rects[0][1] >= inner.box[1]


def test_the_controls_keep_their_names():
    """What finds a button by its id finds it where it stands: the id is that of the inner manager."""
    from emtk import im_core

    def ids(nested):
        outer, _inner = make(nested=nested)
        seen = []
        whole = im_core.Context.button_behavior

        def spy(self, rect, item, *rest, **more):
            seen.append(item)
            return whole(self, rect, item, *rest, **more)

        host = Host(outer)
        im_core.Context.button_behavior = spy
        try:
            host.frame()
        finally:
            im_core.Context.button_behavior = whole
        return {item for item in seen if "workspace" in item}

    assert ids(True) == ids(False) != set()


def test_a_closed_only_document_is_in_the_windows_menu():
    outer, inner = make(documents=("start",))
    host = Host(outer)
    host.click("Windows")
    host.click("Close Start")
    assert not inner.window("start").visible
    assert not host.texts("content of start")
    host.click("Windows")
    host.click("Show Start")
    assert inner.window("start").visible and host.texts("content of start")


def test_a_document_closed_with_its_tab_is_in_the_windows_menu():
    outer, inner = make(docked=("start", "a"))
    host = Host(outer)
    inner.hide("start")
    host.frame(2)
    host.click("Windows")
    host.click("Show Start")
    assert inner.is_shown("start")


def test_the_menu_opens_over_everything_and_closes_with_escape():
    from emtk.keys import KEY_ESCAPE

    outer, inner = make()
    host = Host(outer)
    host.click("Windows")
    menu = host.texts("Cascade")
    assert len(menu) == 2 and menu[-1][1] > inner._workspace_buttons["windows"][1]
    assert inner.handle_key(KEY_ESCAPE, 0)
    host.frame(2)
    assert len(host.texts("Cascade")) == 1


def test_a_window_that_floats_outside_lies_over_the_documents():
    """Hit testing walks the windows back to front: a tool that floats is in front of the workspace."""
    from emtk import im_core

    outer, _inner = make()
    names = []

    class Watched(Host):
        def __init__(self, outer):
            draw = outer.draw

            def drawn(box):
                draw(box)
                names[:] = [w.name for w in im_core.get_current_context().windows if w.active]

            outer.draw = drawn
            super().__init__(outer)

    host = Watched(outer)
    outer.undock("one", box=(320.0, 100.0, 240.0, 150.0))
    host.frame(2)
    place = {name: index for index, name in enumerate(names)}
    assert (place["##shell.region.center"] < place["##documents.region.center"]
            < place["##documents.win.b"] < place["##shell.win.one"])


def test_a_layout_saved_before_still_loads():
    outer, inner = make(nested=False)
    Host(outer)
    inner.dock("b", "center")
    outer.focus("one")
    states = outer.state(), inner.state()
    outer2, inner2 = make()
    outer2.restore(states[0])
    inner2.restore(states[1])
    host = Host(outer2)
    assert outer2.active_tab("center") == "one"
    assert inner2.docked("center") == ["start", "b"]
    outer2.focus("workspace")
    host.frame(2)
    assert all(len(host.texts(label)) == 1 for label in BUTTONS)
    assert outer2.state()["windows"].keys() == states[0]["windows"].keys()


def test_the_workspace_over_the_whole_area_has_its_buttons_beside_restore():
    outer, inner = make()
    host = Host(outer)
    outer.toggle_maximized("workspace")
    host.frame(3)
    restore = host.texts("Restore")[-1]
    assert all(rect[0] + rect[2] <= restore[0] for rect in inner._workspace_buttons.values())
    assert inner.box[1] == pytest.approx(outer.box[1] + outer._title_h)
    host.click("Tile")
    assert not inner.docked("center")


def test_a_floating_window_draws_the_whole_inner_manager():
    outer, inner = make()
    host = Host(outer)
    outer.undock("workspace", box=(200.0, 60.0, 640.0, 400.0))
    host.frame(3)
    assert not inner._hosted
    assert all(len(host.texts(label)) == 1 for label in BUTTONS)
    assert inner._workspace_buttons["tile"][1] >= inner.box[1]


def test_a_document_dropped_on_the_strip_free_workspace_becomes_a_tab():
    outer, inner = make()
    host = Host(outer)
    inner._apply_drop("a", "center", inner.box[0] + 40.0, inner.box[1] + 4.0)
    host.frame(2)
    assert inner.docked("center") == ["start", "a"]
    assert inner.tab_rect("a")[1] >= inner.box[1]


def test_the_only_document_can_be_pointed_at():
    outer, inner = make()
    Host(outer)
    assert inner.tab_rect("start") == inner.window("start").frame
