"""``emtk.file_dialog`` -- choose files to open, a file to save or a folder, inside a frame.

Dear ImGui has no file dialog; applications either reach for the host's native
one or draw their own. The native dialog is not an answer for emtk: a browser
host has none, and a test that has to press *Load* cannot drive one. So this is
the one drawn by emtk itself, with the immediate-mode shape every other widget
has -- it is a panel body, called every frame between ``begin`` and ``end``:

.. code-block:: python

    dialog = FileDialog("Load", filters=[("Raw time series (.dat)", ["*.dat"]),
                                          ("SMD (.json.gz)", ["*.json.gz"])],
                        multiselect=True)
    ...
    im.begin("Load")
    result = dialog.draw()
    im.end()
    if result:          # a list of paths
        load(result, dialog.filter_index)
    elif result is False:
        close()

What it shows, top to bottom:

* back, forward, up; the folder as a row of names, each a click away; a star that
  keeps the folder; a search field for the names in this folder;
* at the left the places of :mod:`emtk.places` (favourites, the usual folders, recent
  ones, drives), at the right the listing: name, size and date, sorted by a click on the
  heading, folders first and ``run2`` before ``run10``;
* the name to save under or what is selected, the file format, and the buttons.

Keys: the arrows, Page Up/Down, Home and End move in the listing, with Shift or Ctrl a
click extends the selection, Ctrl+A takes everything; typed letters jump to a name; Return
opens; Backspace or Alt+Up goes to the folder above, Alt+Left/Right through the folders seen
before; Ctrl+L types a path, Ctrl+F searches, F5 reads the folder again, Ctrl+H shows hidden
files. On a Mac, Cmd stands for Ctrl.

A folder is read in the background: a slow network share shows "Reading …" and what has
arrived so far, while the window stays usable.

The ideas are those of the Dear ImGui file dialogs: ImGuiFileDialog (path as buttons,
places, keyboard), ImFileDialog (favourites) and dear-file-browser (history, columns,
background reading). No code of theirs is used.
"""
from __future__ import annotations

import fnmatch
import os
import re
import sys
import threading
import time
from collections.abc import Sequence
from typing import NamedTuple

from . import im_core as _core
from . import im_widgets as _w
from . import places as _places
from .events import ALT_MODIFIER, CONTROL_MODIFIER, META_MODIFIER
from .filtered_list import filter_field
from .flags import Axis
from .flags import InputTextFlags as _ITF
from .i18n import mark, tr
from .keys import (
    KEY_BACKSPACE,
    KEY_DOWN,
    KEY_ENTER,
    KEY_F5,
    KEY_LEFT,
    KEY_RETURN,
    KEY_RIGHT,
    KEY_UP,
    letter_of,
    mac_behaviors,
)
from .widgets.data_table import TableBinding, TableModel, draw_table

__all__ = ["FileDialog", "natural_key", "parse_filters", "size_text"]


def _in_browser() -> bool:
    """True under Pyodide, where 'load from computer' is the platform picker."""
    return sys.platform == "emscripten" or "pyodide" in sys.modules


def _module_start_local_pick(accept: str | None) -> bool:
    """Module-level seam over ``emtk.web.page.start_local_pick`` for tests."""
    try:
        from emtk.web.page import start_local_pick
    except Exception:  # noqa: BLE001 - off a page there is nothing to start
        return False
    return bool(start_local_pick(accept))


#: The error line's colour.
ERROR_COLOUR = (255, 92, 92, 255)
#: The page hint's colour.
HINT_COLOUR = (170, 170, 180, 255)
#: How long a frame waits for a folder before it shows "Reading …" (seconds).
READ_WAIT = 0.05
#: Letters typed within this time make one word to jump to (seconds).
TYPE_AHEAD = 1.0


def parse_filters(spec: str) -> list[tuple[str, list[str]]]:
    """Split a Qt-style filter string into ``(label, patterns)`` pairs.

    Parameters
    ----------
    spec : str
        ``"Sessions (*.mat);;All files (*)"``.

    Returns
    -------
    list of tuple
        ``[("Sessions", ["*.mat"]), ("All files", ["*"])]``. A section with no
        parenthesised patterns is dropped; an empty result is ``All files``.
    """
    sections: list[tuple[str, list[str]]] = []
    for section in str(spec or "").split(";;"):
        if "(" not in section or ")" not in section:
            continue
        label = section[: section.rindex("(")].strip()
        body = section[section.rindex("(") + 1: section.rindex(")")]
        patterns = [part.strip() for part in body.split() if part.strip()]
        if label and patterns:
            sections.append((label, patterns))
    return sections or [(mark("All files", domain="emtk"), ["*"])]


def _default_start_directory() -> str:
    """Where a dialog with no ``directory`` opens: user files first.

    On a page that is the mount, else the drop folder -- the two places a
    browser can hand the page files. Elsewhere the folder files were last taken
    from, and only then the process's working folder, which for a program
    started from the desktop is no place of the user's.
    """
    last = next(iter(_places.recent()), "")
    start = last if last and os.path.isdir(last) else os.getcwd()
    try:
        from emtk.web.page import user_files_dir
    except ImportError:  # the page module is absent
        return start
    return user_files_dir(start)


def _local_files_hint(mode: str = "open", directory: str = "") -> str | None:
    """One line telling a page user how files get into the dialog, or from *directory* out of the page."""
    try:
        from emtk.web import page
    except ImportError:
        return None
    if not page.running_on_page():
        return None
    if mode != "open":
        if (directory + "/").startswith(page.MOUNT_DIR + "/"):      # on the user's disk already
            return None
        return mark("What is saved here also goes to the browser's downloads.", domain="emtk")
    return mark(
        "Drop files onto the window (or use the Mount folder button) "
        "and they appear here.", domain="emtk")


def _expect(path: str) -> bool:
    """On a page, hand what the app writes to *path* to the browser (:mod:`emtk.web.outbox`)."""
    try:
        from emtk.web.outbox import expect
    except ImportError:  # the page modules are absent
        return False
    return expect(path)


def natural_key(name: str) -> list:
    """Sort key that counts: ``run2`` before ``run10``, upper and lower case alike."""
    # split() alternates text and digits, so equal positions always compare like with like
    return [int(part) if i % 2 else part for i, part in enumerate(re.split(r"(\d+)", name.casefold()))]


def size_text(size: int | None) -> str:
    """A file size in decimal units, as the file managers show it."""
    if size is None:
        return ""
    value = float(size)
    for unit in ("B", "kB", "MB", "GB"):
        if value < 999.5:
            return f"{value:.0f} {unit}" if unit == "B" or value >= 99.5 else f"{value:.1f} {unit}"
        value /= 1000.0
    return f"{value:.1f} TB"


def _keys_named(text: str) -> str:
    """*text* with the shortcuts as this computer's keyboard names them."""
    if not mac_behaviors():
        return text
    return text.replace("Strg+", "Cmd+").replace("Ctrl+", "Cmd+").replace("Alt+", "Option+")


class Entry(NamedTuple):
    """One line of a folder, as read."""

    name: str
    is_dir: bool
    size: int | None = None
    mtime: float | None = None


class _Reader:
    """Reads one folder on a thread: the names first, then sizes and dates."""

    def __init__(self, directory: str) -> None:
        self.directory = directory
        self.entries: list[Entry] = []
        self.error = ""
        #: Raised at every publication; the dialog rebuilds its rows then.
        self.version = 0
        self.done = threading.Event()
        #: Set by the dialog when it has moved on: the rest need not be read.
        self.dropped = False

    def start(self) -> _Reader:
        if _in_browser():
            self.run()
        else:
            threading.Thread(target=self.run, name="emtk-file-dialog", daemon=True).start()
        return self

    def run(self) -> None:
        try:
            with os.scandir(self.directory) as listing:
                found = [(item, self._is_dir(item)) for item in listing]
            self.entries = [Entry(item.name, folder) for item, folder in found]
            self.version += 1
            full = []
            for item, folder in found:
                if self.dropped:
                    return
                try:
                    stat = item.stat()
                    full.append(Entry(item.name, folder, None if folder else stat.st_size, stat.st_mtime))
                except OSError:        # a dead link, a file that went away meanwhile
                    full.append(Entry(item.name, folder))
            self.entries = full
        except OSError as exc:
            self.error = exc.strerror or str(exc)
        finally:
            self.version += 1
            self.done.set()

    @staticmethod
    def _is_dir(item) -> bool:
        try:
            return item.is_dir()
        except OSError:
            return False


class _Rows(TableModel):
    """The entries shown, for :class:`~emtk.widgets.data_table.DataTable`."""

    def __init__(self) -> None:
        self.entries: list[Entry] = []

    def show(self, entries: list[Entry]) -> None:
        self.entries = entries
        self.revision += 1

    def keys(self) -> Sequence[str]:
        return ("name", "size", "modified")

    def row_count(self) -> int:
        return len(self.entries)

    def value(self, index: int, key: str):
        entry = self.entries[index]
        if key == "icon":
            return "📁" if entry.is_dir else "📄"
        if key == "size":
            return size_text(entry.size)
        if key == "modified":
            return "" if entry.mtime is None else time.strftime("%Y-%m-%d %H:%M", time.localtime(entry.mtime))
        return entry.name          # "name", and "id": the row's identity

    def sorted_rows(self, indices, key, descending):
        rows = self.entries
        by_name = sorted(indices, key=lambda i: natural_key(rows[i].name))
        if key == "name":
            ordered = by_name[::-1] if descending else by_name
        else:
            field = 2 if key == "size" else 3
            ordered = sorted(by_name, key=lambda i: rows[i][field] or 0.0, reverse=descending)
        return [i for i in ordered if rows[i].is_dir] + [i for i in ordered if not rows[i].is_dir]


#: The listing, as an AutoForm table section. Short of width the date goes first, then the size.
_LISTING = {
    "type": "custom", "key": "data_table",
    "options": {
        "source": "_rows", "row_key": "id", "sort": {"key": "name"},
        "columns": [
            {"key": "name", "title": mark("Name", domain="emtk"), "min_width": 230,
             "icon_key": "icon"},
            {"key": "size", "title": mark("Size", domain="emtk"), "width": 78, "align": "right",
             "collapse_order": 2},
            {"key": "modified", "title": mark("Modified", domain="emtk"), "width": 130, "align": "right",
             "collapse_order": 1},
        ],
        "context_menu": [
            {"label": mark("Copy path", domain="emtk"), "call": "_menu_copy_path"},
            {"label": mark("Show hidden files", domain="emtk"), "call": "_menu_toggle_hidden"},
            {"label": mark("Read again", domain="emtk"), "call": "_menu_reload"},
        ],
    },
}


def _listing() -> dict:
    """:data:`_LISTING`; on a page its menu also hands a file to the browser."""
    if _local_files_hint() is None:
        return _LISTING
    options = _LISTING["options"]
    menu = [*options["context_menu"], {"label": mark("Download", domain="emtk"), "call": "_menu_download"}]
    return {**_LISTING, "options": {**options, "context_menu": menu}}


class FileDialog:
    """A file chooser drawn by emtk.

    Parameters
    ----------
    title : str
        What the dialog is for; also the action button's caption when
        ``action`` is not given.
    mode : {"open", "save", "folder"}
        Choose existing files, name one to write, or choose a folder. In
        folder mode only folders are listed: a click selects one, a double
        click enters it, and the action takes the selected folder -- or the
        folder being shown when none is selected.
    filters : sequence of (str, sequence of str), or str
        ``(label, patterns)`` pairs, or a Qt-style filter string. Patterns are
        shell globs matched case-insensitively against the file *name*, so a
        compound extension (``*.json.gz``) works.
    directory : str, optional
        Where to start. The folder last used when it is not given, the home
        folder when it does not exist.
    filename : str, optional
        Initial name in save mode.
    multiselect : bool
        In open mode, several files can be selected (Shift or Ctrl and a click).
    action : str, optional
        Caption of the action button (``"Open"`` / ``"Save"`` by default).
    rows : int
        The listing is never less than this many lines high, in a window that
        does not give it a height.

    Attributes
    ----------
    directory : str
        The folder being shown.
    filter_index : int
        Which filter is selected -- the third output of ``uigetfile``.
    selection : list of str
        Selected file names in :attr:`directory` (folder names in folder mode).
    filename : str
        The save-mode name field.
    search : str
        What the search field holds; only names containing it are listed.
    show_hidden : bool
        Whether names with a leading dot are listed.
    folders, files : list of str
        The names listed, in counting order.
    error : str
        Shown in red beside the buttons; cleared by the next successful choice.
    """

    #: Width of the places list, and the dialog width below which it is left out.
    PLACES_W = 150.0
    PLACES_FROM = 470.0

    def __init__(self, title: str = mark("Open", domain="emtk"), mode: str = "open",
                 filters: Sequence | str = ((mark("All files", domain="emtk"), ("*",)),),
                 directory: str | None = None, filename: str = "",
                 multiselect: bool = False, action: str | None = None,
                 rows: int = 6, auto_pick: bool | None = None) -> None:
        if mode not in ("open", "save", "folder"):
            raise ValueError(f"mode must be 'open', 'save' or 'folder', not {mode!r}")
        self.title = title
        self.mode = mode
        self.filters = (parse_filters(filters) if isinstance(filters, str)
                        else [(str(label), [str(p) for p in patterns])
                              for label, patterns in filters]) or [
                                  (mark("All files", domain="emtk"), ["*"])]
        self.filter_index = 0
        start = os.path.abspath(os.path.expanduser(
            directory if directory is not None else _default_start_directory()))
        self.directory = start if os.path.isdir(start) else os.path.expanduser("~")
        self.filename = filename
        self.multiselect = bool(multiselect) and mode == "open"
        self.action = action or {"save": mark("Save", domain="emtk"),
                                  "folder": mark("Choose", domain="emtk")}.get(
            mode, mark("Open", domain="emtk"))
        self.rows = max(1, int(rows))
        self.selection: list[str] = []
        self.search = ""
        self.show_hidden = False
        self.error = ""
        self._pending_overwrite: list[str] | None = None
        self.overwrite_confirmed = False
        self.folders: list[str] = []
        self.files: list[str] = []
        #: Folders seen before and after the shown one (back, forward).
        self._back: list[str] = []
        self._forward: list[str] = []
        self._reader: _Reader | None = None
        self._rows = _Rows()
        #: What the listing was last built from.
        self._built: tuple = ()
        self._table = TableBinding(_listing(), self)
        control = self._table.control
        control.single_select = not self.multiselect
        control.on_activate = self._on_activate
        control.focused = mode != "save"       # there the name field has the keyboard
        control.set_column_hidden("size", mode == "folder")
        #: The selection the table was last given or gave.
        self._table_selection: tuple = ()
        self._activated: int | None = None
        self._typed, self._typed_at = "", 0.0
        #: Until when the last line says that a path was copied.
        self._copied_until = 0.0
        self._groups: list = []
        self._groups_at = 0.0
        self._places_w = self.PLACES_W
        #: The path being typed (Ctrl+L), else ``None`` and the path is a row of buttons.
        self._path_edit: str | None = None
        #: The name of a folder about to be made, else ``None``.
        self._new_folder: str | None = None
        #: Field to focus in the next frame: "path", "search", "name" or "folder".
        self._focus = "name" if mode == "save" else ""
        #: Whether the search field had the keyboard in the last frame.
        self._in_search = False
        #: A "Load from computer…" pick in flight (pages only): the browser's
        #: file sheet is up; each frame polls for its result.
        self._pick_pending: bool = False
        #: On a page an open dialog starts the browser's file sheet by itself
        #: (``None``: when its listing has nothing matching; ``True``: always;
        #: ``False``: never). One try per :meth:`open`.
        self.auto_pick = auto_pick
        self._pick_tried: bool = False

    def open(self) -> None:
        """Show this dialog again: the folder is read anew, a new computer pick may start."""
        self._pick_tried = False
        self._pick_pending = False
        self.error = ""
        self.reload()

    # -- the model, usable without drawing ----------------------------------- #
    def reload(self) -> None:
        """Read the folder again at the next :meth:`refresh`."""
        if self._reader is not None:
            self._reader.dropped = True
        self._reader = None

    @property
    def reading(self) -> bool:
        """Whether the folder is still being read."""
        return self._reader is not None and not self._reader.done.is_set()

    def refresh(self, wait: float | None = None) -> None:
        """Bring the listing up to date with the folder, the filter and the search.

        Parameters
        ----------
        wait : float, optional
            Seconds to wait for a folder that is being read; until it has been
            read when ``None``. What has arrived is listed either way.
            An unreadable folder lists nothing and says why in :attr:`error`.
        """
        reader = self._reader
        if reader is None or reader.directory != self.directory:
            if reader is not None:
                reader.dropped = True
            reader = self._reader = _Reader(self.directory).start()
        reader.done.wait(wait)
        token = (reader, reader.version, self.filter_index, self.search, self.show_hidden)
        if token == self._built:
            return
        moved = not self._built or self._built[0] is not reader
        self._built = token
        needle = self.search.strip().casefold()
        shown = [entry for entry in reader.entries if self._lists(entry, needle)]
        self.folders = sorted((e.name for e in shown if e.is_dir), key=natural_key)
        self.files = sorted((e.name for e in shown if not e.is_dir), key=natural_key)
        self._rows.show(shown)
        if reader.error:
            self.error = tr("This folder cannot be read:", domain="emtk") + f" {reader.error}"
        if reader.done.is_set():
            keep = set(self.folders if self.mode == "folder" else self.files)
            self.selection = [name for name in self.selection if name in keep]
        if moved:
            self._table.control.bar.top = 0

    def _lists(self, entry: Entry, needle: str) -> bool:
        if entry.name.startswith(".") and not self.show_hidden:
            return False
        if needle:
            name = entry.name.casefold()
            if not (fnmatch.fnmatchcase(name, needle) if set("*?") & set(needle) else needle in name):
                return False
        return entry.is_dir or (self.mode != "folder" and self.matches(entry.name))

    def matches(self, name: str) -> bool:
        """Whether *name* passes the selected filter.

        Parameters
        ----------
        name : str
            A file name, without its folder.

        Returns
        -------
        bool
        """
        patterns = self.filters[self.filter_index][1]
        lowered = name.lower()
        return any(fnmatch.fnmatch(lowered, pattern.lower()) for pattern in patterns)

    def go(self, folder: str) -> None:
        """Show *folder* (a full path); :meth:`back` returns to the present one.

        The folder is not looked at here: whether it can be read shows in the listing, so a
        share that does not answer never holds the caller.
        """
        folder = os.path.abspath(folder)
        if folder == self.directory:
            return
        self._back.append(self.directory)
        self._forward.clear()
        self._show(folder)

    def _show(self, folder: str) -> None:
        self.directory = folder
        self.selection = []
        self.search = ""
        self.error = ""
        self._path_edit = self._new_folder = None
        self._table.control.selected_key = None
        self._table.control.also_selected = set()

    def back(self) -> None:
        """The folder seen before."""
        if self._back:
            self._forward.append(self.directory)
            self._show(self._back.pop())

    def forward(self) -> None:
        """The folder :meth:`back` came from."""
        if self._forward:
            self._back.append(self.directory)
            self._show(self._forward.pop())

    def enter(self, folder: str) -> None:
        """Show *folder*: a name in :attr:`directory`, or ``".."`` for up.

        Going up selects the folder one came from, so Return goes back into it.

        Parameters
        ----------
        folder : str
            Folder name or ``".."``.
        """
        if folder != "..":
            target = os.path.join(self.directory, folder)
            if os.path.isdir(target):
                self.go(target)
                self.refresh(READ_WAIT)
            return
        came_from = os.path.basename(self.directory)
        self.go(os.path.dirname(self.directory))
        self.refresh(READ_WAIT)
        self._table.refresh()
        self._table.control.select_key(came_from)

    def select(self, name: str) -> None:
        """Select the file *name*, or toggle it in multi-select.

        Parameters
        ----------
        name : str
            A file in the current listing.
        """
        if self.multiselect:
            if name in self.selection:
                self.selection.remove(name)
            else:
                self.selection.append(name)
        else:
            self.selection = [name]
        if self.mode == "save":
            self.filename = name

    def chosen(self) -> list[str]:
        """The absolute paths the action button would return.

        In save mode this is the name field, with the selected filter's
        extension appended when the name has none of the filter's patterns --
        the ``uiputfile`` behaviour, and what stops ``session`` being written
        where ``session.mat`` was meant.

        Returns
        -------
        list of str
            Empty when nothing is chosen.
        """
        if self.mode == "save":
            name = self.filename.strip()
            if not name:
                return []
            if not self.matches(name):
                for pattern in self.filters[self.filter_index][1]:
                    if pattern.startswith("*.") and "*" not in pattern[2:]:
                        name += pattern[1:]
                        break
            return [os.path.join(self.directory, name)]
        if self.mode == "folder" and not self.selection:
            return [self.directory]
        return [os.path.join(self.directory, name) for name in self.selection]

    def choose(self) -> list[str] | None:
        """Press the action button.

        Returns
        -------
        list of str or None
            The chosen paths, or ``None`` with :attr:`error` set when nothing
            usable is chosen. The folder is remembered as a recent one.
        """
        paths = self.chosen()
        if not paths:
            self.error = (mark("Enter a file name.", domain="emtk") if self.mode == "save"
                          else mark("Select a file first.", domain="emtk"))
            return None
        if self.mode == "open" and not all(os.path.isfile(p) for p in paths):
            self.error = mark("No such file.", domain="emtk")
            return None
        if self.mode == "folder" and not all(os.path.isdir(p) for p in paths):
            self.error = mark("No such folder.", domain="emtk")
            return None
        if self.mode == "save" and not os.path.isdir(os.path.dirname(paths[0])):
            self.error = mark("No such folder.", domain="emtk")
            return None
        self.error = ""
        _places.remember(paths[0] if self.mode == "folder" else os.path.dirname(paths[0]))
        if self.mode != "open":
            _expect(paths[0])
        return paths

    def make_folder(self, name: str) -> bool:
        """Make the folder *name* in the shown one and enter it; ``False`` with :attr:`error` set."""
        name = name.strip()
        if not name or name in (".", "..") or os.path.basename(name) != name:
            self.error = mark("Enter a folder name without / or \\.", domain="emtk")
            return False
        try:
            os.mkdir(os.path.join(self.directory, name))
        except OSError as exc:
            self.error = f"{name}: {exc.strerror or exc}"
            return False
        self.reload()
        self.enter(name)
        return True

    # -- the path: buttons, or typed ------------------------------------------ #

    def _jump_to(self, text: str) -> None:
        """Show the folder *text* names, or select the file it names.

        A relative name resolves against the folder being shown, the way every
        host's dialog resolves it. A path that is neither a folder nor a file
        is said in :attr:`error`; a pasted path in quotes (macOS' "Copy as
        Pathname", Windows' shell) has them taken off first.
        """
        target = text.strip().strip("\"").strip("'").strip()
        if not target:
            return
        path = os.path.expanduser(target)
        if not os.path.isabs(path):
            path = os.path.normpath(os.path.join(self.directory, path))
        if os.path.isdir(path):
            self.go(path)
            self._path_edit = None
        elif os.path.isfile(path):
            folder, name = os.path.split(path)
            self.go(folder)
            self._path_edit = None
            if not self.matches(name):
                # the pasted path is the user's choice: list it with the first filter that has it
                self.filter_index = next((i for i, (_label, patterns) in enumerate(self.filters)
                                          if any(fnmatch.fnmatch(name.lower(), p.lower()) for p in patterns)),
                                         self.filter_index)
            self.show_hidden = self.show_hidden or name.startswith(".")
            self.refresh()
            self.selection = [name]
            if self.mode == "save":
                self.filename = name
            self.error = ""
        else:
            self.error = tr("No such file or folder:", domain="emtk") + f" {target}"

    def _copy_target(self) -> str:
        """The path "Copy path" puts on the clipboard: what is chosen, else where."""
        if self.mode == "save" and self.filename:
            return os.path.join(self.directory, self.filename)
        if self.selection:
            return "\n".join(os.path.join(self.directory, name) for name in self.selection)
        return self.directory

    def _copy_path(self) -> None:
        """Put the chosen path on the clipboard and say so for two seconds."""
        _w.set_clipboard_text(self._copy_target())
        ctx = _core.get_current_context()
        self._copied_until = float(ctx.io.now) + 2.0
        ctx.request_frame_at(self._copied_until)

    def _crumbs(self) -> list[tuple[str, str]]:
        """``(name, path)`` of every folder from the root down to the shown one."""
        out, path = [], self.directory
        while True:
            parent, name = os.path.split(path)
            if not name or parent == path:
                return [(path, path), *reversed(out)]
            out.append((name, path))
            path = parent

    def _draw_path(self, width: float) -> None:
        """The path in *width* pixels: a field while it is typed, else a button per folder."""
        style = _core.get_style()
        if self._path_edit is not None:
            _w.set_next_item_width(width)
            if self._focus == "path":
                _w.set_keyboard_focus_here()
                self._focus = ""
            entered, self._path_edit = _w.input_text(
                "##file-dialog-path", self._path_edit,
                hint=tr("path -- paste or type, then Return", domain="emtk"),
                flags=_ITF.ENTER_RETURNS_TRUE | _ITF.AUTO_SELECT_ALL, elide_start=True)
            _w.set_item_tooltip(tr("Paste or type a path and press Return: a folder is shown, a file is "
                                   "selected in its folder.", domain="emtk"))
            if entered:
                self._jump_to(self._path_edit)
                if self._path_edit is None:
                    self._focus_listing(_core.get_current_context())
            return
        pad = 5.0
        crumbs = self._crumbs()
        widths = [_w.calc_text_size(name)[0] + 2.0 * pad for name, _path in crumbs]
        arrow = _w.calc_text_size("›")[0] + 4.0
        first, total = len(crumbs) - 1, widths[-1]
        while first > 0 and total + widths[first - 1] + arrow <= width - 26.0:
            first -= 1
            total += widths[first] + arrow
        x, y = _w.get_cursor_screen_pos()
        height = _core.get_frame_height()
        draw = _core.get_window_draw_list()
        draw.add_rect_filled((x, y), (x + width, y + height), style.color(_core.Col.FRAME_BG),
                             style.frame_rounding)
        shown, widths = crumbs[first:], widths[first:]
        if first:
            # what does not fit stays one click away: the folder above the first one shown
            shown, widths = [("…", crumbs[first - 1][1]), *shown], [22.0, *widths]
        left = width
        _w.push_style_color(_core.Col.BUTTON, (0, 0, 0, 0))
        for index, ((name, path), w) in enumerate(zip(shown, widths)):
            if index:
                _w.same_line(0.0, arrow)
                tw, th = _w.calc_text_size("›")
                draw.add_text((_w.get_cursor_screen_pos()[0] - (arrow + tw) / 2.0, y + (height - th) / 2.0),
                              style.color(_core.Col.TEXT_DISABLED), "›")
                left -= arrow
            w = max(min(w, left), 1.0)
            left -= w
            if _w.button(f"{name}##crumb:{path}", (w, height)):
                if path == self.directory:
                    self._edit_path()
                else:
                    self.go(path)
            _w.set_item_tooltip(path + "\n" + (
                _keys_named(tr("Click to type a path (Ctrl+L).", domain="emtk")) if path == self.directory
                else tr("Show this folder.", domain="emtk")))
        _w.pop_style_color()
        _w.same_line(0.0, 0.0)     # the empty end of the bar: a click there types a path
        if _w.invisible_button("##crumbs-rest", (max(left, 1.0), height)):
            self._edit_path()
        _w.set_item_tooltip(_keys_named(tr("Click to type a path (Ctrl+L).", domain="emtk")))

    def _focus_field(self, name: str) -> None:
        """Give a field the keyboard in the next frame; the listing lets go of it."""
        self._focus = name
        self._table.control.focused = False

    def _focus_listing(self, ctx) -> None:
        """Give the listing the keyboard back, its first row selected if none is."""
        ctx.state(("focus",)).pop("id", None)
        _w.set_nav_id(None)
        control = self._table.control
        control.focused = True
        order = control.order()
        if control.selected_key is None and order:
            control.selected_key = self._rows.entries[order[0]].name

    def _edit_path(self) -> None:
        self._path_edit = self.directory
        self._focus_field("path")

    # -- keys ------------------------------------------------------------------ #

    def _on_activate(self, index: int) -> None:
        self._activated = index

    def _open_row(self, index: int) -> list[str] | None:
        """A double click or Return on a row: enter the folder, take the file."""
        entry = self._rows.entries[index]
        if entry.is_dir:
            self.enter(entry.name)
            return None
        if entry.name not in self.selection:
            self.selection = [entry.name]
        if self.mode == "save":
            self.filename = entry.name
        return self.choose()

    def _keys(self, ctx) -> list[str] | None:
        """This frame's shortcuts; what they use up is taken out of the input."""
        io = ctx.io
        control = self._table.control
        events = list(io.key_events) or ([(io.key, io.text, _w._current_modifiers(io))]
                                         if io.key or io.text else [])
        left: list = []
        result = None
        command = META_MODIFIER if mac_behaviors() else CONTROL_MODIFIER
        for event in events:
            key, text, mods = int(event[0]), event[1], event[2]
            held = mods & (CONTROL_MODIFIER | ALT_MODIFIER | META_MODIFIER)
            letter = letter_of(key, text) if held & command else ""
            listing = control.focused and not self.reading
            if letter == "l":
                self._edit_path()
            elif letter == "f":
                self._focus_field("search")
            elif self._in_search and key in (KEY_DOWN, KEY_RETURN, KEY_ENTER):
                self._focus_listing(ctx)
            elif letter == "h":
                self.show_hidden = not self.show_hidden
            elif key == KEY_F5 or letter == "r":
                self.reload()
            elif held & ALT_MODIFIER and key == KEY_LEFT:
                self.back()
            elif held & ALT_MODIFIER and key == KEY_RIGHT:
                self.forward()
            elif (held & (ALT_MODIFIER | command) and key == KEY_UP
                  or control.focused and key == KEY_BACKSPACE):
                self.enter("..")
            elif listing and letter == "a":
                self._select_all()
            elif listing and letter == "c":
                self._copy_path()
            elif listing and key in (KEY_RETURN, KEY_ENTER):
                index = control.selected_index()
                if index is not None:
                    result = self._open_row(index)
                elif self.mode == "folder":
                    result = self.choose()
            elif listing and key == KEY_DOWN and control.selected_key is None:
                self._focus_listing(ctx)
            elif listing and text and text.isprintable() and not held:
                self._type_ahead(text, ctx)
            else:
                left.append(event)
                continue
            ctx.request_frame()
        if len(left) != len(events):
            io.key_events[:] = left
            io.key, io.text = (int(left[-1][0]), left[-1][1]) if left else (0, "")
        return result

    def _type_ahead(self, text: str, ctx) -> None:
        """Go to the next name starting with what was typed within :data:`TYPE_AHEAD`."""
        now = float(ctx.io.now)
        self._typed = text if now - self._typed_at > TYPE_AHEAD else self._typed + text
        self._typed_at = now
        wanted = self._typed.casefold()
        control = self._table.control
        names = [self._rows.entries[i].name for i in control.order()]
        at = names.index(control.selected_key) if control.selected_key in names else -1
        if len(wanted) == 1:       # the same letter again: the next one
            names = names[at + 1:] + names[:at + 1]
        match = next((n for n in names if n.casefold().startswith(wanted)), None)
        if match is not None:
            control.also_selected = set()
            control.select_key(match)

    def _select_all(self) -> None:
        if self.multiselect:
            self.selection = list(self.files)

    # -- the listing's menu ---------------------------------------------------- #

    def _menu_copy_path(self, _index=None) -> None:
        self._copy_path()

    def _menu_toggle_hidden(self, _index=None) -> None:
        self.show_hidden = not self.show_hidden

    def _menu_reload(self, _index=None) -> None:
        self.reload()

    def _menu_download(self, record=None) -> None:
        """On a page: hand the file to the browser, a folder as one ``.zip``."""
        from emtk.web.outbox import download_path

        entry = self._rows.entries[record] if isinstance(record, int) else record
        name = entry.get("name") if isinstance(entry, dict) else getattr(entry, "name", None)
        try:
            download_path(os.path.join(self.directory, str(name)) if name else self.directory)
        except OSError as exc:
            self.error = f"{name}: {exc.strerror or exc}"

    # -- a page's "Load from computer…" -------------------------------------- #

    def _pick_accept(self) -> str | None:
        """The current filter as the picker's ``accept``, when it can be one.

        The browser's ``accept`` takes single extensions; a compound pattern
        (``*.json.gz``) or a catch-all has no honest equivalent, so it is left
        off and every file is offered.
        """
        patterns = self.filters[self.filter_index][1] if self.filters else []
        extensions = []
        for pattern in patterns:
            if pattern.startswith("*.") and "." not in pattern[2:]:
                extensions.append(pattern[1:])
        return " ".join(dict.fromkeys(extensions)) or None

    def should_auto_pick(self) -> bool:
        """Whether this dialog opens the browser's file sheet on its own.

        On a page the sandbox's folders are empty until the user brings files
        in, so loading from the computer *is* the default path: an open dialog
        with nothing matching in its listing starts the sheet itself. On the
        desktop the same surprise would be wrong -- a native dialog starts on
        the listing, and the explicit ``Load from computer`` button (or
        ``auto_pick=True``) opens the platform picker.
        """
        if self.mode != "open" or self._pick_tried:
            return False
        if self.auto_pick is not None:
            return bool(self.auto_pick)
        if not _in_browser():
            return False
        return not any(self.matches(name) for name in self.files)

    def _maybe_auto_pick(self) -> None:
        """Start the browser's file sheet once, when :meth:`should_auto_pick` says so."""
        if not self.should_auto_pick():
            return
        self._pick_tried = True
        if _module_start_local_pick(self._pick_accept()):
            self._pick_pending = True
            self.error = ""

    def _draw_local_pick_button(self, _w) -> bool:
        """Draw the pick button and drive a pick in flight; True while one runs.

        On a page an open-mode dialog can fetch files the way the user expects:
        the browser's own file sheet. The chosen files land in the page's
        user-files folder, the dialog shows it and preselects them.
        """
        if self.mode != "open":
            return False
        from emtk.web.page import (
            local_pick_result,
            running_on_page,
            start_local_pick,
        )

        if not running_on_page():
            return False
        if self._pick_pending:
            outcome = local_pick_result()
            if outcome == "waiting":
                _w.text_colored(HINT_COLOUR, tr("choose files in the browser's dialog…",
                                                domain="emtk"))
                return True
            self._pick_pending = False
            if isinstance(outcome, tuple):
                directory, names = outcome
                self.directory = directory if os.path.isdir(directory) else self.directory
                self.page = 0
                self.refresh()
                here = set(self.files)
                self.selection = [name for name in names if name in here]
                return True
            if isinstance(outcome, str) and outcome.startswith("error: "):
                self.error = outcome[len("error: "):]
            return False
        _w.same_line()
        if _w.button(tr("Load from computer…", domain="emtk")):
            if start_local_pick(self._pick_accept()):
                self._pick_pending = True
                self.error = ""
            else:
                self.error = mark("This page cannot open the browser's file picker.",
                                  domain="emtk")
        _w.set_item_tooltip(tr("Choose a file on this computer; it is copied into the page "
                               "and selected here.", domain="emtk"))
        return False

    # -- the panel ----------------------------------------------------------- #
    def draw(self) -> list[str] | bool | None:
        """Draw the dialog body into the current window.

        Returns
        -------
        list of str, False or None
            The chosen paths on the frame the action is taken, ``False`` on
            the frame Cancel is pressed, ``None`` while the dialog stays open.
        """
        ctx = _core.get_current_context()
        asking = self._pending_overwrite is not None
        result: list[str] | bool | None = None
        self.refresh(READ_WAIT)
        self._maybe_auto_pick()
        if not asking:
            result = self._keys(ctx)
        _w.begin_disabled(asking)
        self._draw_toolbar(ctx)
        picked = self._draw_middle(ctx)
        self._draw_choice(ctx)
        _w.end_disabled()
        if asking:
            return self._draw_overwrite(ctx)
        pressed = self._draw_buttons(ctx)
        result = result or picked
        if pressed is not None:
            result = pressed
        self.refresh(0.0)
        if self.reading:
            ctx.request_frame()
        if isinstance(result, list) and self.mode == "save" and os.path.isfile(result[0]):
            self.overwrite_confirmed = False
            self._pending_overwrite = result
            ctx.request_frame()
            return None
        return result

    def _draw_toolbar(self, ctx) -> None:
        """History, up, the path, the star and the search field, on one line."""
        avail = _w.get_content_region_avail()[0]
        gap = _core.get_style().item_spacing[0]
        square = _core.get_frame_height()
        # The path is what one looks for: the search field gives way before it does.
        search_w = min(170.0, avail * 0.27)
        for name, direction, enabled, action, tip in (
                ("back", _w.Dir.LEFT, bool(self._back), self.back,
                 _keys_named(tr("Back to the folder seen before (Alt+Left).", domain="emtk"))),
                ("forward", _w.Dir.RIGHT, bool(self._forward), self.forward,
                 _keys_named(tr("Forward again (Alt+Right).", domain="emtk"))),
                ("up", _w.Dir.UP, os.path.dirname(self.directory) != self.directory, lambda: self.enter(".."),
                 tr("The folder above (Backspace).", domain="emtk"))):
            _w.begin_disabled(not enabled)
            if _w.arrow_button(f"##file-dialog-{name}", direction):
                action()
            _w.end_disabled()
            _w.set_item_tooltip(tip)
            _w.same_line(0.0, 2.0 if name != "up" else gap)
        extra = 2.0 * (square + gap) if self.mode != "open" else square + gap
        self._draw_path(max(avail - 3.0 * square - 4.0 - gap - extra - search_w - gap, 60.0))
        _w.same_line()
        kept = _places.is_favourite(self.directory)
        if _w.button(("★" if kept else "☆") + "##file-dialog-star", (square, square)):
            _places.toggle_favourite(self.directory)
            self._groups_at = 0.0
        _w.set_item_tooltip(tr("Take this folder off the favourites.", domain="emtk") if kept
                            else tr("Keep this folder under Favourites.", domain="emtk"))
        if self.mode != "open":
            _w.same_line()
            if _w.button("+##file-dialog-new-folder", (square, square)):
                self._new_folder = ""
                self._focus_field("folder")
            _w.set_item_tooltip(tr("Make a new folder here.", domain="emtk"))
        _w.same_line()
        _w.set_next_item_width(-1.0)
        if self._focus == "search":
            _w.set_keyboard_focus_here()
            self._focus = ""
        _changed, self.search = filter_field(
            "##file-dialog-search", self.search, tr("Search this folder", domain="emtk"),
            tooltip=_keys_named(tr(
                "Lists only names with this text; * and ? stand for any letters (Ctrl+F).", domain="emtk")))
        field = ctx.get_id("##file-dialog-search")
        self._in_search = ctx.state(("focus",)).get("id") == field or ctx.is_nav_focused(field)

    def _draw_middle(self, ctx) -> list[str] | None:
        """The places and the listing, in the height the rows below them leave."""
        style = _core.get_style()
        line, gap = _core.get_frame_height(), style.item_spacing[1]
        below = 2 + (self._new_folder is not None) + bool(_local_files_hint(self.mode, self.directory))
        avail_w, avail_h = _w.get_content_region_avail()[:2]
        height = max(avail_h - below * (line + gap) - gap,
                     ctx.p.line_height() * 1.25 * (self.rows + 1))
        now = time.monotonic()
        if not self._groups_at or now - self._groups_at > 10.0:
            self._groups, self._groups_at = _places.groups(), now
        list_w = avail_w
        if self._groups and avail_w >= self.PLACES_FROM:
            split = 8.0
            places_w = min(self._places_w, avail_w * 0.4)
            x, y = _w.get_cursor_screen_pos()
            _w.begin_child((x, y, places_w, height))
            self._draw_places()
            _w.end_child()
            _w.same_line(0.0, 0.0)
            _moved, self._places_w, _rest = _w.splitter(
                "##file-dialog-split", Axis.X, split, height, places_w,
                avail_w - places_w - split, 90.0, 260.0, hover_extend=0.0)
            _w.same_line(0.0, 0.0)
            list_w = avail_w - places_w - split
        x, y = _w.get_cursor_screen_pos()
        self._give_selection()
        draw_table(self._table, "file-dialog", list_w, height)
        self._take_selection()
        if not self._rows.entries:
            self._draw_empty((x, y, list_w, height))
        index, self._activated = self._activated, None
        return self._open_row(index) if index is not None else None

    def _draw_empty(self, box) -> None:
        """What an empty listing says instead of nothing."""
        if self.reading:
            text = tr("Reading …", domain="emtk")
        elif self._reader is not None and self._reader.error:
            text = tr("This folder cannot be read.", domain="emtk")
        elif self.search:
            text = tr("No name contains “{text}”.", domain="emtk").format(text=self.search)
        elif self.mode == "folder":
            text = tr("No folders in here.", domain="emtk")
        elif self._reader is not None and any(
                not e.is_dir and not e.name.startswith(".") for e in self._reader.entries):
            text = tr("No files of this format in here.", domain="emtk")
        else:
            text = tr("This folder is empty.", domain="emtk")
        tw, th = _w.calc_text_size(text)
        _core.get_window_draw_list().add_text(
            (box[0] + max(box[2] - tw, 0.0) / 2.0, box[1] + (box[3] - th) / 2.0),
            _core.get_style().color(_core.Col.TEXT_DISABLED), text)

    def _draw_places(self) -> None:
        for heading, places in self._groups:
            _w.text_disabled(tr(heading, domain="emtk"))
            for place in places:
                if _w.selectable(f"{tr(place.label, domain='emtk')}##place:{heading}:{place.path}",
                                 place.path == self.directory, icon=place.icon):
                    self.go(place.path)
                _w.set_item_tooltip(place.path)
                if place.removable and _w.begin_popup_context_item(f"##forget:{heading}:{place.path}"):
                    if _w.menu_item(tr("Take off this list", domain="emtk")):
                        _places.forget(place.path)
                        self._groups_at = 0.0
                    _w.end_popup()

    def _give_selection(self) -> None:
        """Hand a selection made outside the table (:meth:`select`, a pasted path) to it."""
        wanted = tuple(self.selection)
        if wanted == self._table_selection:
            return
        self._table.refresh()
        control = self._table.control
        control.also_selected = set(wanted)
        if wanted:
            control.select_key(wanted[0])
        else:
            control.selected_key = None
        self._table_selection = wanted

    def _take_selection(self) -> None:
        """Read back what a click or a key selected; a folder counts in folder mode only."""
        entries = [self._rows.entries[i] for i in self._table.control.selected_indices()]
        names = [e.name for e in entries if e.is_dir == (self.mode == "folder")]
        if set(names) != set(self._table_selection):
            self.selection = names
            if names:
                self.error = ""
                if self.mode == "save":
                    self.filename = names[0]
        self._table_selection = tuple(self.selection)

    def _draw_choice(self, ctx) -> None:
        """The name to save under, or what is selected, and the file format."""
        avail = _w.get_content_region_avail()[0]
        gap = _core.get_style().item_spacing[0]
        if self._new_folder is not None:
            self._draw_new_folder(avail, gap)
        filter_w = 0.0 if self.mode == "folder" else min(230.0, avail * 0.38)
        width = avail - (filter_w + gap if filter_w else 0.0)
        if self.mode == "save":
            _w.set_next_item_width(width)
            if self._focus == "name":
                _w.set_keyboard_focus_here()
                self._focus = ""
            _changed, name = _w.input_text("##file-dialog-name", self.filename,
                                           tr("file name", domain="emtk"))
            self.filename = name.replace("\r", "").replace("\n", "")
            _w.set_item_tooltip(tr("Enter the output file name; the selected format supplies its "
                                   "extension.", domain="emtk"))
        else:
            x, y = _w.get_cursor_screen_pos()
            text = self._chosen_text()
            style = _core.get_style()
            _w.dummy(width, _core.get_frame_height())
            _core.get_window_draw_list().add_text(
                (x, y + style.frame_padding[1]),
                style.color(_core.Col.TEXT if self.selection else _core.Col.TEXT_DISABLED),
                _w._elided(ctx, text, width - 4.0))
        if filter_w:
            _w.same_line()
            _w.set_next_item_width(-1.0)
            labels = [tr(label) for label, _patterns in self.filters]
            changed, index = _w.combo("##file-dialog-filter", self.filter_index, labels)
            _w.set_item_tooltip(tr("Choose which file formats to list or save.", domain="emtk"))
            if changed and index != self.filter_index:
                self.filter_index = index
                self.refresh(0.0)

    def _chosen_text(self) -> str:
        if self.mode == "folder":
            return self.chosen()[0]
        if not self.selection:
            return tr("Nothing selected", domain="emtk")
        if len(self.selection) == 1:
            return self.selection[0]
        sizes = {e.name: e.size or 0 for e in self._rows.entries}
        total = size_text(sum(sizes.get(name, 0) for name in self.selection))
        return tr("{count} files, {size}", domain="emtk").format(
            count=len(self.selection), size=total) + ": " + ", ".join(self.selection)

    def _draw_new_folder(self, avail: float, gap: float) -> None:
        """The name of a new folder, with its two buttons."""
        _w.set_next_item_width(max(avail - 2.0 * (90.0 + gap), 60.0))
        if self._focus == "folder":
            _w.set_keyboard_focus_here()
            self._focus = ""
        entered, self._new_folder = _w.input_text(
            "##file-dialog-folder-name", self._new_folder or "",
            hint=tr("name of the new folder", domain="emtk"), flags=_ITF.ENTER_RETURNS_TRUE)
        _w.same_line()
        pressed = _w.button(tr("Make folder", domain="emtk"), (90.0, 0.0))
        if (pressed or entered) and self.make_folder(self._new_folder):
            self._new_folder = None
            return
        _w.same_line()
        if _w.button(tr("Never mind", domain="emtk"), (90.0, 0.0)):
            self._new_folder = None
            self.error = ""

    def _note(self, ctx, text: str, colour, width: float) -> None:
        """*text* at the start of the last line, cut to *width*, which it takes up."""
        x, y = _w.get_cursor_screen_pos()
        _w.dummy(max(width, 1.0), _core.get_frame_height())
        _core.get_window_draw_list().add_text((x, y + _core.get_style().frame_padding[1]), colour,
                                              _w._elided(ctx, text, width))
        if _w.calc_text_size(text)[0] > width:
            _w.set_item_tooltip(text)

    def _draw_buttons(self, ctx) -> list[str] | bool | None:
        """The last line: how much is listed or what is wrong, then the action and Cancel."""
        result: list[str] | bool | None = None
        gap = _core.get_style().item_spacing[0]
        caption = tr(self.action, domain="emtk")
        action_w = max(90.0, _w.calc_text_size(caption)[0] + 24.0)
        hint = _local_files_hint(self.mode, self.directory)
        room = _w.get_content_region_avail()[0] - action_w - 90.0 - 2.0 * gap
        if hint and self.mode == "open":         # a page: room for its button
            room -= _w.calc_text_size(tr("Load from computer…", domain="emtk"))[0] + 3.0 * gap
        if self.error:
            self._note(ctx, tr(self.error, domain="emtk"), ERROR_COLOUR, room)
        else:
            self._note(ctx, self._count_text(), _core.get_style().color(_core.Col.TEXT_DISABLED), room)
        picking = self._draw_local_pick_button(_w)
        _w.same_line()
        if _w.button(caption, (action_w, 0.0), role="primary"):
            result = self._act()
        _w.set_item_tooltip({"save": tr("Save to the chosen output file.", domain="emtk"),
                             "folder": tr("Use the selected folder.", domain="emtk"),
                             "open": tr("Open the selected files.", domain="emtk")}[self.mode])
        _w.same_line()
        if _w.button(tr("Cancel", domain="emtk"), (90.0, 0.0)):
            result = False
        _w.set_item_tooltip(tr("Close the file chooser without selecting a path.", domain="emtk"))
        if hint:
            _w.text_colored(HINT_COLOUR, tr(hint, domain="emtk"))
        return None if picking else result       # a pick started or resolved: not a choice's frame

    def _act(self) -> list[str] | None:
        """The action button: with only a folder selected in open or save mode, go into it."""
        index = self._table.control.selected_index() if self.mode == "open" and not self.selection else None
        if index is not None and self._rows.entries[index].is_dir:
            self.enter(self._rows.entries[index].name)
            return None
        return self.choose()

    def _count_text(self) -> str:
        if self.reading:
            return tr("Reading …", domain="emtk")
        if float(_core.get_io().now) < self._copied_until:
            return tr("Path copied.", domain="emtk")
        files, folders = len(self.files), len(self.folders)
        if self.mode == "folder":
            return tr("Folders: {folders}", domain="emtk").format(folders=folders)
        return tr("Files: {files}, folders: {folders}", domain="emtk").format(files=files, folders=folders)

    def _draw_overwrite(self, ctx) -> list[str] | bool | None:
        """The last line while an existing file is about to be replaced."""
        assert self._pending_overwrite is not None
        gap = _core.get_style().item_spacing[0]
        captions = [tr("Replace existing file", domain="emtk"), tr("Choose another name", domain="emtk"),
                    tr("Cancel", domain="emtk")]
        widths = [_w.calc_text_size(caption)[0] + 24.0 for caption in captions[:2]] + [90.0]
        room = _w.get_content_region_avail()[0] - 3.0 * gap
        if sum(widths) > room:                   # a narrow window: all three stay reachable
            widths = [width * room / sum(widths) for width in widths]
            captions = [_w._elided(ctx, text, width - 8.0) for text, width in zip(captions, widths)]
        text = tr("“{name}” exists already.", domain="emtk").format(
            name=os.path.basename(self._pending_overwrite[0]))
        self._note(ctx, text, ERROR_COLOUR, max(room - sum(widths), 0.0))
        _w.same_line()
        if _w.button(captions[0], (widths[0], 0.0), role="danger"):
            paths, self._pending_overwrite = self._pending_overwrite, None
            self.overwrite_confirmed = True
            return paths
        _w.set_item_tooltip(tr("Replace this existing file with the new output.", domain="emtk")
                            + "\n" + self._pending_overwrite[0])
        _w.same_line()
        if _w.button(captions[1], (widths[1], 0.0)):
            self._pending_overwrite = None
            self._focus_field("name")
        _w.set_item_tooltip(tr("Return to the file chooser without replacing the file.", domain="emtk"))
        _w.same_line()
        if _w.button(captions[2], (widths[2], 0.0)):
            self._pending_overwrite = None
            return False
        _w.set_item_tooltip(tr("Close the file chooser without selecting a path.", domain="emtk"))
        return None
