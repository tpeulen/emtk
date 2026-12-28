"""``emtk.file_dialog`` -- choosing files, with no host dialog and no window.

A native dialog cannot be driven by a test and does not exist in a browser, so
these drive the emtk one the way a user does: by clicking the names it draws.
"""
from __future__ import annotations

import os

import pytest

import emtk
from emtk import places
from emtk.events import ALT_MODIFIER, CONTROL_MODIFIER, META_MODIFIER
from emtk.file_dialog import FileDialog, natural_key, parse_filters, size_text
from emtk.keys import (
    KEY_BACKSPACE,
    KEY_DOWN,
    KEY_F5,
    KEY_LEFT,
    KEY_RETURN,
    KEY_RIGHT,
    mac_behaviors,
)
from emtk.testing import RecordingPainter

COMMAND = META_MODIFIER if mac_behaviors() else CONTROL_MODIFIER


@pytest.fixture(autouse=True)
def _own_places(tmp_path_factory, monkeypatch):
    """No test sees or changes the favourites, the home folder or the drives of this computer."""
    home = tmp_path_factory.mktemp("home")
    monkeypatch.setattr(places, "drives", list)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    places.clear()
    yield home
    places.clear()


@pytest.fixture
def folder(tmp_path):
    (tmp_path / "sub").mkdir()
    (tmp_path / ".hidden.dat").write_text("x")
    for name in ("a.dat", "b.DAT", "c.json.gz", "d.mat", "notes.txt"):
        (tmp_path / name).write_text("x")
    return tmp_path


class _Driver:
    """Draws a dialog frame by frame and clicks on the text it drew."""

    def __init__(self, dialog, width=600.0):
        self.dialog = dialog
        self.width = width
        self.io, self.storage = emtk.IO(), {}
        self.painter = None
        self.result = None

    def frame(self):
        self.painter = RecordingPainter()
        with emtk.frame(self.painter, (0.0, 0.0, self.width, 520.0), io=self.io,
                        storage=self.storage):
            emtk.begin("dialog", (0.0, 0.0, self.width, 520.0))
            self.result = self.dialog.draw()
            emtk.end()
        return self.result

    def where(self, string):
        for x, y, w, h, _align, text, *_rest in self.painter.texts:
            if text == string:
                return (x + 3.0, y + h / 2.0)
        raise AssertionError(f"{string!r} was not drawn: {self.painter.strings}")

    def key(self, key, text="", mods=0):
        """One key press, then the frame that shows what it did."""
        self.io.key_events.append((key, text, mods))
        self.frame()
        result = self.result
        self.io.key_events.clear()
        self.io.key, self.io.text = 0, ""
        self.frame()
        return result

    def click(self, string, double=False, mods=0):
        self.frame()
        pos = self.where(string)
        io = self.io
        io.key_ctrl, io.key_super = bool(mods & CONTROL_MODIFIER), bool(mods & META_MODIFIER)
        io.mouse_pos = io.mouse_clicked_pos[0] = pos
        io.mouse_down[0] = io.mouse_clicked[0] = True
        io.mouse_double_clicked[0] = double
        self.frame()
        io.mouse_down[0] = False
        io.mouse_released[0] = True
        return self.frame()


def test_a_filter_string_splits_like_qts():
    assert parse_filters("Sessions (*.mat);;SMD (*.json *.json.gz)") == [
        ("Sessions", ["*.mat"]), ("SMD", ["*.json", "*.json.gz"])]


def test_save_existing_file_requires_explicit_replacement(folder):
    dialog = FileDialog(mode="save", directory=str(folder), filename="a.dat")
    driver = _Driver(dialog)
    assert driver.click("Save") is None
    assert dialog._pending_overwrite == [str(folder / "a.dat")]
    assert driver.click("Choose another name") is None
    assert dialog._pending_overwrite is None
    assert (folder / "a.dat").read_text() == "x"
    assert driver.click("Save") is None
    assert driver.click("Replace existing file") == [str(folder / "a.dat")]
    assert dialog.overwrite_confirmed
    assert parse_filters("") == [("All files", ["*"])]


@pytest.mark.parametrize("width", [760.0, 380.0])
def test_the_question_about_an_existing_file_can_be_cancelled(folder, width):
    dialog = FileDialog("Save", mode="save", directory=str(folder), filename="a.dat")
    driver = _Driver(dialog, width)
    assert driver.click("Save") is None and dialog._pending_overwrite
    assert driver.click("Cancel") is False
    assert dialog._pending_overwrite is None and not dialog.overwrite_confirmed
    assert (folder / "a.dat").read_text() == "x"


def test_the_listing_is_filtered_case_insensitively_and_hides_dotfiles(folder):
    dialog = FileDialog(filters=[("Raw (.dat)", ["*.dat"]), ("SMD (.json.gz)", ["*.json.gz"])],
                        directory=str(folder))
    dialog.refresh()
    assert dialog.folders == ["sub"]
    assert dialog.files == ["a.dat", "b.DAT"]
    dialog.filter_index = 1
    dialog.refresh()
    assert dialog.files == ["c.json.gz"], "a compound extension must match as a glob"


def test_clicking_a_file_and_open_returns_its_path(folder):
    dialog = FileDialog(filters=[("Raw (.dat)", ["*.dat"])], directory=str(folder))
    drive = _Driver(dialog)
    drive.click("a.dat")
    assert dialog.selection == ["a.dat"]
    assert drive.click("Open") == [os.path.join(str(folder), "a.dat")]


def test_multiselect_toggles_and_returns_every_selected_path(folder):
    dialog = FileDialog(filters=[("Raw (.dat)", ["*.dat"])], directory=str(folder),
                        multiselect=True)
    drive = _Driver(dialog)
    drive.click("a.dat")
    drive.click("b.DAT", mods=COMMAND)
    drive.click("a.dat", mods=COMMAND)
    assert dialog.selection == ["b.DAT"]
    drive.click("a.dat", mods=COMMAND)
    assert sorted(drive.click("Open")) == sorted(
        [os.path.join(str(folder), "a.dat"), os.path.join(str(folder), "b.DAT")])


def test_open_with_nothing_selected_says_so_instead_of_returning(folder):
    dialog = FileDialog(directory=str(folder))
    drive = _Driver(dialog)
    assert drive.click("Open") is None
    assert dialog.error


def test_cancel_returns_false(folder):
    drive = _Driver(FileDialog(directory=str(folder)))
    assert drive.click("Cancel") is False


def test_folders_are_entered_and_left(folder):
    dialog = FileDialog(directory=str(folder))
    drive = _Driver(dialog)
    drive.click("sub")
    assert dialog.directory == str(folder), "one click selects a folder, as in a file manager"
    drive.click("sub", double=True)
    assert dialog.directory == str(folder / "sub")
    drive.click(folder.name)                      # the folder above, in the path
    assert dialog.directory == str(folder)


def test_save_appends_the_filters_extension(folder):
    dialog = FileDialog("Save", mode="save", filters=[("Session (.mat)", ["*.mat"])],
                        directory=str(folder), filename="session")
    assert dialog.chosen() == [os.path.join(str(folder), "session.mat")]
    dialog.filename = "other.mat"
    assert dialog.chosen() == [os.path.join(str(folder), "other.mat")]
    drive = _Driver(dialog)
    assert drive.click("Save") == [os.path.join(str(folder), "other.mat")]


def test_a_double_click_takes_the_file(folder):
    dialog = FileDialog(filters=[("Session (.mat)", ["*.mat"])], directory=str(folder))
    drive = _Driver(dialog)
    drive.frame()
    pos = drive.where("d.mat")
    drive.io.mouse_pos = drive.io.mouse_clicked_pos[0] = pos
    drive.io.mouse_down[0] = drive.io.mouse_clicked[0] = True
    drive.io.mouse_double_clicked[0] = True
    assert drive.frame() == [os.path.join(str(folder), "d.mat")]


def test_a_long_listing_scrolls(tmp_path):
    for i in range(80):
        (tmp_path / f"f{i:02d}.dat").write_text("x")
    dialog = FileDialog(directory=str(tmp_path))
    drive = _Driver(dialog)
    drive.frame()
    assert "f00.dat" in drive.painter.strings and "f79.dat" not in drive.painter.strings
    drive.io.mouse_pos = drive.where("f03.dat")
    for _ in range(30):
        drive.io.mouse_wheel = -1.0
        drive.frame()
    assert "f79.dat" in drive.painter.strings and "f00.dat" not in drive.painter.strings


def test_folder_mode_lists_folders_and_takes_the_one_selected(folder):
    (folder / "sub" / "inner").mkdir()
    dialog = FileDialog("Burst analysis folder", mode="folder", directory=str(folder))
    driver = _Driver(dialog)
    driver.frame()
    assert "a.dat" not in driver.painter.strings
    assert "sub" in driver.painter.strings and "Choose" in driver.painter.strings
    driver.click("sub")
    assert dialog.selection == ["sub"]
    assert driver.click("Choose") == [str(folder / "sub")]


def test_folder_mode_takes_the_folder_shown_when_none_is_selected(folder):
    dialog = FileDialog("Working path", mode="folder", directory=str(folder))
    driver = _Driver(dialog)
    driver.click("sub", double=True)                  # a double click enters
    assert dialog.directory == str(folder / "sub")
    assert driver.click("Choose") == [str(folder / "sub")]


def test_folder_mode_refuses_a_folder_that_went_away(folder):
    dialog = FileDialog("x", mode="folder", directory=str(folder))
    dialog.selection = ["gone"]
    assert dialog.choose() is None and dialog.error == "No such folder."


def test_a_click_that_navigates_away_does_not_hold_the_pointer(folder):
    """The entered folder's entry is gone on the release; the next click works."""
    dialog = FileDialog("Open", directory=str(folder))
    driver = _Driver(dialog)
    driver.click("sub", double=True)
    assert dialog.directory == str(folder / "sub")
    driver.click(folder.name)
    assert dialog.directory == str(folder)


def test_the_save_name_field_is_drawn_across_the_dialog(folder):
    """``set_next_item_width(-1)`` is "to the right edge": the name field used
    to get a negative width and was not drawn at all."""
    dialog = FileDialog("Save", mode="save", filters=[("PNG", ["*.png"])],
                        directory=str(folder), filename="shot.png")
    driver = _Driver(dialog)
    driver.frame()
    calls = driver.painter.calls
    at = next(i for i, call in enumerate(calls) if "shot.png" in call)
    clip = next(call for call in reversed(calls[:at]) if call[0] == "push_clip")
    assert clip[3] > 350.0, clip      # of 600: the file format is beside it


def test_a_negative_row_width_is_measured_from_the_right_edge():
    from emtk.layout import Layout

    layout = Layout(RecordingPainter(), 10.0, 0.0, 200.0, 100.0)
    x, _y, w, _h = layout.row(width=-1.0)
    assert x == 10.0 and w == 199.0


def test_a_dialog_on_a_page_opens_where_the_files_are(tmp_path, monkeypatch):
    """No ``directory`` given: the page's user-files folder wins over cwd.

    A dialog that opened in the virtual home listed an empty filesystem and
    gave a user who had just dropped a file nowhere to click.
    """
    from emtk import file_dialog

    mount = tmp_path / "local" / "my-data"
    mount.mkdir(parents=True)
    monkeypatch.setattr(file_dialog, "_default_start_directory", lambda: str(mount))
    dialog = file_dialog.FileDialog()
    assert dialog.directory == str(mount)


def test_a_dialog_on_a_page_says_how_files_arrive(folder, monkeypatch):
    """On a page the dialog tells the user how files get into it.

    The hint must be drawn, not just exist: a user staring at an empty
    virtual filesystem needs the way forward inside the dialog itself.
    """
    from emtk import file_dialog
    from emtk.web import page as web_page

    monkeypatch.setattr(web_page, "ON_PAGE", True)
    hint = file_dialog._local_files_hint()
    assert hint and hint.lower().startswith("drop files")

    dialog = FileDialog(directory=str(folder))
    drive = _Driver(dialog)
    drive.frame()
    assert any(hint in text for x, y, w, h, _a, text, *_r in drive.painter.texts), (
        f"the hint was not drawn: {drive.painter.strings}")


def test_a_dialog_on_a_desktop_stays_quiet(monkeypatch):
    """Not on a page: no hint, no surprise text in the dialog."""
    from emtk import file_dialog
    from emtk.web import page as web_page

    monkeypatch.setattr(web_page, "ON_PAGE", False)
    assert file_dialog._local_files_hint() is None


def test_on_a_page_an_open_dialog_offers_the_computer(folder, monkeypatch):
    """A dialog that can reach the browser's file picker says so on its face.

    The page's files were reachable only by dropping or mounting; the dialog
    itself offered no way to a file on the user's computer. On a page it does.
    """
    from emtk import file_dialog
    from emtk.web import page as web_page

    dialog = file_dialog.FileDialog(directory=str(folder))
    driver = _Driver(dialog)
    monkeypatch.setattr(web_page, "ON_PAGE", False)
    driver.frame()
    assert "Load from computer…" not in driver.painter.strings
    monkeypatch.setattr(web_page, "ON_PAGE", True)
    driver.frame()
    assert "Load from computer…" in driver.painter.strings
    # a save dialog keeps its name field instead -- picking is for reading
    save = file_dialog.FileDialog(mode="save", directory=str(folder))
    save_driver = _Driver(save)
    save_driver.frame()
    assert "Load from computer…" not in save_driver.painter.strings


def test_a_pick_from_the_computer_lands_selected(folder, monkeypatch):
    """Choose in the browser's sheet: the dialog shows the file, chosen.

    The pick's files land in the page's user-files folder; the dialog switches
    there, preselects what was picked, and Open returns its path -- the user
    never has to know a virtual filesystem exists.
    """
    from emtk import file_dialog
    from emtk.web import page as web_page

    picked = folder / "picked.csv"
    picked.write_text("x,y\n")
    results = iter(["waiting", (str(folder), ["picked.csv"]), (str(folder), ["picked.csv"])])

    monkeypatch.setattr(web_page, "ON_PAGE", True)
    monkeypatch.setattr(web_page, "start_local_pick", lambda accept=None: True)
    monkeypatch.setattr(web_page, "local_pick_result", lambda: next(results))

    dialog = file_dialog.FileDialog(directory=str(folder))
    driver = _Driver(dialog)
    driver.click("Load from computer…")
    assert dialog._pick_pending and dialog.selection == []
    driver.frame()  # waiting: the sheet is up, the dialog keeps drawing
    assert dialog._pick_pending
    driver.frame()  # done: the file is here and chosen
    assert not dialog._pick_pending
    assert dialog.directory == str(folder)
    assert dialog.selection == ["picked.csv"]
    assert driver.click("Open") == [str(picked)]


def test_a_cancelled_pick_keeps_the_dialog_as_it_was(folder, monkeypatch):
    """Closing the browser's sheet without a choice changes nothing."""
    from emtk import file_dialog
    from emtk.web import page as web_page

    monkeypatch.setattr(web_page, "ON_PAGE", True)
    monkeypatch.setattr(web_page, "start_local_pick", lambda accept=None: True)
    monkeypatch.setattr(web_page, "local_pick_result", lambda: "cancel")

    dialog = file_dialog.FileDialog(directory=str(folder))
    driver = _Driver(dialog)
    driver.click("Load from computer…")
    result = driver.frame()
    assert not dialog._pick_pending
    assert dialog.selection == []
    assert result is None  # the dialog stays open, unharmed


def test_a_typed_path_is_gone_to(folder):
    """Ctrl+L types a path; Return shows the folder, or selects the file in its folder."""
    target = folder / "bursts" / "set.csv"
    target.parent.mkdir()
    target.write_text("x\n")
    dialog = FileDialog(directory=str(folder))
    driver = _Driver(dialog)
    driver.frame()

    def type_path(text):
        driver.key(ord("L"), "l", COMMAND)
        assert dialog._path_edit == dialog.directory, "the field starts with the folder shown"
        dialog._path_edit = text
        driver.key(KEY_RETURN, "\r")

    type_path(f'"{target}"')                        # quoted, as "Copy as path" gives it
    assert (dialog.directory, dialog.selection, dialog.error) == (str(target.parent), ["set.csv"], "")
    type_path(str(folder))
    assert dialog.directory == str(folder)
    type_path("bursts")                             # relative to the folder shown
    assert dialog.directory == str(folder / "bursts")
    type_path(str(folder / "nope.csv"))
    assert "nope.csv" in dialog.error and dialog.directory == str(folder / "bursts")


def test_a_click_on_the_end_of_the_path_types_it(folder):
    dialog = FileDialog(directory=str(folder))
    driver = _Driver(dialog)
    driver.click(folder.name)
    assert dialog._path_edit == str(folder)


def test_copy_puts_the_chosen_path_on_the_clipboard(folder, monkeypatch):
    """Ctrl+C copies what is chosen -- the folder when nothing is -- and says so."""
    from emtk import file_dialog

    captured = []
    monkeypatch.setattr(file_dialog._w, "set_clipboard_text", captured.append)
    dialog = FileDialog(directory=str(folder))
    driver = _Driver(dialog)
    driver.frame()
    driver.key(ord("C"), "c", COMMAND)
    assert captured == [str(folder)] and "Path copied." in driver.painter.strings
    driver.click("a.dat")
    driver.key(ord("C"), "c", COMMAND)
    assert captured[-1] == str(folder / "a.dat")
    dialog.mode, dialog.filename = "save", "out"
    assert dialog._copy_target() == str(folder / "out")


def test_names_count_and_sizes_read_well():
    names = ["run10.ptu", "Run2.ptu", "run1.ptu", "a", "10", "9"]
    assert sorted(names, key=natural_key) == ["9", "10", "a", "run1.ptu", "Run2.ptu", "run10.ptu"]
    assert [size_text(n) for n in (0, 999, 1000, 99_400, 100_000, 1_234_567, 5_000_000_000, None)] == [
        "0 B", "999 B", "1.0 kB", "99.4 kB", "100 kB", "1.2 MB", "5.0 GB", ""]


def _shown(dialog):
    return [dialog._rows.entries[i].name for i in dialog._table.control.order()]


def test_a_heading_sorts_and_folders_stay_first(tmp_path):
    for name, size, age in (("run10.dat", 5, 3), ("run2.dat", 50, 1), ("run1.dat", 500, 2)):
        (tmp_path / name).write_bytes(b"x" * size)
        os.utime(tmp_path / name, (1e9 - age, 1e9 - age))
    (tmp_path / "zz").mkdir()
    dialog = FileDialog(directory=str(tmp_path))
    driver = _Driver(dialog)
    driver.frame()
    assert _shown(dialog) == ["zz", "run1.dat", "run2.dat", "run10.dat"]
    driver.click("Size")
    assert _shown(dialog) == ["zz", "run10.dat", "run2.dat", "run1.dat"]
    driver.click("Modified")
    assert _shown(dialog) == ["zz", "run10.dat", "run1.dat", "run2.dat"]
    driver.click("▴ Modified")     # again: newest first
    assert _shown(dialog) == ["zz", "run2.dat", "run1.dat", "run10.dat"]


def test_the_keyboard_alone_opens_a_file(folder):
    (folder / "sub" / "deep.dat").write_text("x")
    dialog = FileDialog(directory=str(folder))
    driver = _Driver(dialog)
    driver.frame()
    driver.key(KEY_DOWN)                            # the first row is the folder
    driver.key(KEY_RETURN, "\r")
    assert dialog.directory == str(folder / "sub")
    driver.key(KEY_BACKSPACE)
    assert dialog.directory == str(folder)
    assert dialog._table.control.selected_key == "sub", "back where one came from"
    driver.key(KEY_LEFT, "", ALT_MODIFIER)
    assert dialog.directory == str(folder / "sub")
    driver.key(KEY_RIGHT, "", ALT_MODIFIER)
    assert dialog.directory == str(folder)
    driver.key(ord("N"), "n")                       # typing goes to the name
    assert dialog.selection == ["notes.txt"]
    assert driver.key(KEY_RETURN, "\r") == [str(folder / "notes.txt")]


def test_ctrl_a_takes_every_file_and_no_folder(folder):
    dialog = FileDialog(directory=str(folder), multiselect=True)
    driver = _Driver(dialog)
    driver.frame()
    driver.key(ord("A"), "a", COMMAND)
    assert sorted(driver.click("Open")) == sorted(
        str(folder / n) for n in ("a.dat", "b.DAT", "c.json.gz", "d.mat", "notes.txt"))
    single = FileDialog(directory=str(folder))
    driver = _Driver(single)
    driver.frame()
    driver.key(ord("A"), "a", COMMAND)
    assert single.selection == []


def test_the_search_narrows_and_its_letters_do_not_move_the_listing(folder):
    dialog = FileDialog(directory=str(folder))
    driver = _Driver(dialog)
    driver.frame()
    driver.key(ord("F"), "f", COMMAND)
    driver.key(ord("n"), "n")
    assert dialog.search == "n" and dialog.files == ["c.json.gz", "notes.txt"]
    dialog.search = "*.dat"
    driver.frame()
    assert dialog.files == ["a.dat", "b.DAT"] and dialog.folders == []
    dialog.search = "zzz"
    driver.frame()
    assert "No name contains “zzz”." in driver.painter.strings


def test_return_in_the_search_goes_on_in_the_results(folder):
    dialog = FileDialog(directory=str(folder))
    driver = _Driver(dialog)
    driver.frame()
    driver.key(ord("F"), "f", COMMAND)
    for letter in "note":
        driver.key(ord(letter), letter)
    assert dialog.search == "note" and dialog.directory == str(folder)
    assert driver.key(KEY_RETURN, "\r") is None and dialog.selection == ["notes.txt"]
    assert driver.key(KEY_RETURN, "\r") == [str(folder / "notes.txt")]


def test_hidden_files_and_reading_again(folder):
    dialog = FileDialog(directory=str(folder))
    driver = _Driver(dialog)
    driver.frame()
    assert ".hidden.dat" not in dialog.files
    driver.key(ord("H"), "h", COMMAND)
    assert ".hidden.dat" in dialog.files
    (folder / "new.dat").write_text("x")
    driver.frame()
    assert "new.dat" not in dialog.files
    driver.key(KEY_F5)
    assert "new.dat" in dialog.files


def test_a_dialog_opened_again_reads_the_folder_again(folder):
    dialog = FileDialog(directory=str(folder))
    dialog.refresh()
    (folder / "measured meanwhile.ptu").write_text("x")
    dialog.open()
    dialog.refresh()
    assert "measured meanwhile.ptu" in dialog.files


def test_a_slow_folder_does_not_hold_the_frame(folder, monkeypatch):
    """A share that answers late: the window says it is reading, Cancel works, then the files come."""
    import threading
    import time

    from emtk import file_dialog

    answer, real = threading.Event(), os.scandir
    monkeypatch.setattr(file_dialog.os, "scandir", lambda path: (answer.wait(20), real(path))[1])
    dialog = FileDialog(directory=str(folder))
    driver = _Driver(dialog)
    began = time.monotonic()
    driver.frame()
    assert time.monotonic() - began < 5.0
    assert dialog.reading and "Reading …" in driver.painter.strings
    assert driver.click("Cancel") is False
    answer.set()
    dialog.refresh()
    driver.frame()
    assert "a.dat" in driver.painter.strings and not dialog.reading


def test_a_folder_that_cannot_be_read_says_why_and_back_works(folder):
    dialog = FileDialog(directory=str(folder))
    driver = _Driver(dialog)
    driver.frame()
    dialog.go(str(folder / "not there"))
    driver.frame()
    assert dialog.error.startswith("This folder cannot be read:") and dialog.files == []
    dialog.back()
    driver.frame()
    assert dialog.error == "" and "a.dat" in dialog.files


def test_favourites_and_recent_folders_are_offered_and_kept(folder, tmp_path_factory):
    store = tmp_path_factory.mktemp("settings") / "places.json"
    places.configure(store)
    places.add("Project", lambda: folder / "sub")
    dialog = FileDialog(directory=str(folder))
    driver = _Driver(dialog)
    driver.click("☆")
    assert places.favourites() == [str(folder)]
    driver.click("a.dat")
    assert driver.click("Open")
    assert places.recent() == [str(folder)]
    driver.click("Project")
    assert dialog.directory == str(folder / "sub")
    places.configure(None)
    assert places.favourites() == []
    places.configure(store)                         # the next start of the program
    assert (places.favourites(), places.recent()) == ([str(folder)], [str(folder)])
    assert FileDialog().directory == str(folder), "without a folder: where one was last"
    store.write_text("not json", encoding="utf-8")
    places.configure(None)
    places.configure(store)
    assert places.favourites() == []


def test_two_favourites_of_one_name_are_told_apart(tmp_path):
    for parent in ("a", "b"):
        (tmp_path / parent / "IRF").mkdir(parents=True)
        places.toggle_favourite(tmp_path / parent / "IRF")
    heading, listed = places.groups()[0]
    assert (heading, [p.label for p in listed]) == ("Favourites", ["IRF (a)", "IRF (b)"])


def test_a_new_folder_is_made_and_entered(folder):
    dialog = FileDialog("Save", mode="save", directory=str(folder), filename="x.txt")
    driver = _Driver(dialog)
    driver.click("+")
    dialog._new_folder = "Results"
    driver.click("Make folder")
    assert dialog.directory == str(folder / "Results") and dialog._new_folder is None
    assert not dialog.make_folder("a/b") and "without" in dialog.error
    assert "+" not in _strings(FileDialog(directory=str(folder)))


def _strings(dialog):
    driver = _Driver(dialog)
    driver.frame()
    return driver.painter.strings


def test_the_places_give_way_in_a_narrow_window(folder):
    dialog = FileDialog(directory=str(folder))
    painter = RecordingPainter()
    with emtk.frame(painter, (0.0, 0.0, 300.0, 300.0), io=emtk.IO(), storage={}):
        emtk.begin("dialog", (0.0, 0.0, 300.0, 300.0))
        dialog.draw()
        emtk.end()
    assert "Places" not in painter.strings and "a.dat" in painter.strings
    assert "Places" in _strings(dialog)



def _in_browser(monkeypatch, on: bool = True):
    """Pretend we run (or don't run) under Pyodide for the rest of the test."""
    import emtk.file_dialog as fd

    monkeypatch.setattr(fd, "_in_browser", lambda: on)


class TestAutoPick:
    """On a page, a dialog with nothing to offer opens the browser's file sheet."""

    @pytest.fixture
    def pick_calls(self, monkeypatch):
        calls = []
        from emtk.web import page

        monkeypatch.setattr(page, "start_local_pick",
                            lambda accept=None: calls.append(accept) or True)
        return calls

    def test_an_empty_listing_starts_the_pick(self, monkeypatch, tmp_path, pick_calls):
        _in_browser(monkeypatch)
        dialog = FileDialog(directory=str(tmp_path), filters=[("Data", ["*.dat"])])
        assert dialog.should_auto_pick() is True
        dialog._maybe_auto_pick()
        assert pick_calls == [".dat"] and dialog._pick_pending  # the filter's accept

    def test_a_listing_with_matches_does_not(self, monkeypatch, tmp_path, pick_calls):
        _in_browser(monkeypatch)
        (tmp_path / "x.dat").write_text("x")
        dialog = FileDialog(directory=str(tmp_path), filters=[("Data", ["*.dat"])])
        dialog.refresh()
        assert dialog.should_auto_pick() is False
        dialog._maybe_auto_pick()
        assert pick_calls == []

    def test_the_pick_starts_once_per_open(self, monkeypatch, tmp_path, pick_calls):
        _in_browser(monkeypatch)
        dialog = FileDialog(directory=str(tmp_path))
        dialog._maybe_auto_pick()
        dialog._maybe_auto_pick()
        assert len(pick_calls) == 1
        dialog.open()  # a host showing it again gets a fresh pick
        dialog._maybe_auto_pick()
        assert len(pick_calls) == 2

    def test_auto_pick_true_starts_even_with_matches(self, monkeypatch, tmp_path, pick_calls):
        _in_browser(monkeypatch)
        (tmp_path / "x.dat").write_text("x")
        dialog = FileDialog(directory=str(tmp_path), auto_pick=True)
        dialog.refresh()
        assert dialog.should_auto_pick() is True

    def test_auto_pick_false_never_starts(self, tmp_path, pick_calls):
        dialog = FileDialog(directory=str(tmp_path), auto_pick=False)
        assert dialog.should_auto_pick() is False
        dialog._maybe_auto_pick()
        assert pick_calls == []

    def test_save_and_folder_dialogs_never_pick(self, tmp_path, pick_calls):
        for mode in ("save", "folder"):
            dialog = FileDialog(mode=mode, directory=str(tmp_path))
            assert dialog.should_auto_pick() is False


def test_on_the_desktop_no_dialog_opens_a_picker_on_its_own(monkeypatch, tmp_path):
    """Native: the listing is where browsing starts; the picker is a click."""
    _in_browser(monkeypatch, on=False)
    import emtk.file_dialog as fd

    calls = []
    monkeypatch.setattr(fd, "_module_start_local_pick",
                        lambda accept=None: calls.append(accept) or True)
    d = fd.FileDialog("Open", mode="open", directory=str(tmp_path), filters=[("Data", ["*.dat"])])
    d.open()
    assert d.should_auto_pick() is False and calls == []
    # on a page the same dialog would have started the sheet
    _in_browser(monkeypatch)
    assert d._pick_tried is False  # nothing tried yet on the desktop
