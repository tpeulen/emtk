"""Dear ImGui context menus must float over their parent content."""

from emtk import im
from emtk.im_core import IO
from emtk.testing import RecordingPainter


def draw(gui, io, storage, size=(500.0, 300.0)):
    painter = RecordingPainter()
    with im.frame(painter, (0, 0, *size), io=io, storage=storage):
        gui()
    return painter


def test_context_menu_is_an_overlay_and_dispatches_selection_next_frame():
    storage = {}
    io = IO()
    actions = []
    item_rect = None

    def gui():
        nonlocal item_rect
        im.selectable("Target row")
        item_rect = im.get_item_rect()
        if im.begin_popup_context_item("row-actions"):
            if im.menu_item("Remove row"):
                actions.append("remove")
            im.set_item_tooltip("Remove the row without deleting its source")
            im.end_popup()
        im.text("Content remains in the parent layout")

    painter = draw(gui, io, storage)
    assert "Remove row" not in painter.strings
    io.mouse_pos = (item_rect[0] + 5, item_rect[1] + 5)
    io.mouse_down[1] = True
    io.mouse_clicked[1] = True
    io.mouse_clicked_pos[1] = io.mouse_pos
    painter = draw(gui, io, storage)
    assert "Remove row" in painter.strings
    popup = storage[("__state__", ("context_popup", "row-actions"))]["popup"]
    row = popup.row_rect(0)
    assert row is not None
    assert popup.panel_rect is not None
    assert popup.panel_rect[0] >= 0 and popup.panel_rect[1] >= 0

    io.mouse_clicked[1] = False
    io.mouse_down[1] = False
    io.mouse_pos = (row[0] + row[2] / 2, row[1] + row[3] / 2)
    io.mouse_down[0] = True
    io.mouse_clicked[0] = True
    io.mouse_clicked_pos[0] = io.mouse_pos
    draw(gui, io, storage)

    io.mouse_clicked[0] = False
    io.mouse_down[0] = False
    painter = draw(gui, io, storage)
    assert actions == ["remove"]
    assert "Remove row" not in painter.strings


def test_a_menu_hides_the_id_behind_a_label_and_tells_two_equal_labels_apart():
    """``"Open##b"`` is drawn as *Open*; the row picked is the one pressed, not the first called *Open*."""
    storage, io, picked = {}, IO(), []

    def gui():
        if im.button("menu"):
            left, top, _width, height = im.get_item_rect()
            im.get_current_context().open_context_popup("files", (left, top + height))
        if im.begin_popup("files"):
            for name in ("a", "b"):
                if im.menu_item(f"Open##{name}"):
                    picked.append(name)
            if im.begin_menu("More##files"):
                im.menu_item("Close##files")
                im.end_menu()
            im.end_popup()
        im.button("below")

    def press(x, y):
        io.mouse_pos, io.mouse_clicked_pos[0] = (x, y), (x, y)
        io.mouse_down[0] = io.mouse_clicked[0] = True
        draw(gui, io, storage)
        io.mouse_down[0] = io.mouse_clicked[0] = False
        io.mouse_released[0] = True
        draw(gui, io, storage)
        io.mouse_released[0] = False
        return draw(gui, io, storage)

    draw(gui, io, storage)
    shown = press(8, 8).strings
    assert shown.count("Open") == 2 and "More" in shown
    assert not [text for text in shown if "##" in text]
    row = storage[("__state__", ("context_popup", "files"))]["popup"].row_rect(1)
    press(row[0] + row[2] / 2, row[1] + row[3] / 2)
    assert picked == ["b"]
