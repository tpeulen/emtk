"""What an app saves in a page goes to the browser's downloads.

An app saves by writing a file. In a page that file is in Pyodide's file system, which the user
does not see and which is gone when the tab closes. So the file dialog tells :func:`expect` which
path the user chose, and the page (``boot.js``, twice a second) lets :meth:`Outbox.look` see whether
something was written there. Once the file has not changed for a moment it is handed to the browser
as a download; what was written into a chosen *folder* goes as one ``.zip``. The app needs no code
for it, and a writer in C++ is served like one in Python.

Nothing is handed over for a path in the mounted folder (:data:`emtk.web.page.MOUNT_DIR`): what is
written there is on the user's disk already.
"""
from __future__ import annotations

import io
import os
import time
import zipfile

from ..i18n import tr

__all__ = ["Outbox", "download_path", "expect", "outbox"]

#: Looks in a row that find nothing new before a file counts as finished.
QUIET_LOOKS = 3
#: A folder with more files than this is neither watched (it is no folder of results) nor zipped.
MAX_FILES = 5000
#: Looking through the chosen folders takes at most this share of the time.
MAX_LOAD = 0.02


def _files_below(path: str) -> dict[str, tuple[int, int]]:
    """``{file: (time, size)}`` of *path*, a file or a folder; empty when it does not exist."""
    found: dict[str, tuple[int, int]] = {}
    if os.path.isdir(path):
        names = (os.path.join(folder, name) for folder, _dirs, files in os.walk(path) for name in files)
    else:
        names = iter([path])
    for name in names:
        try:
            stat = os.stat(name)
        except OSError:              # not there (yet), or gone meanwhile
            continue
        found[name] = (stat.st_mtime_ns, stat.st_size)
        if len(found) > MAX_FILES:
            break
    return found


def _zip(folder: str, files) -> bytes:
    """*files* of *folder* in one archive, under the folder's own name."""
    parent = os.path.dirname(folder)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name in sorted(files):
            archive.write(name, os.path.relpath(name, parent))
    return buffer.getvalue()


def _hand_over(name: str, data: bytes) -> None:
    from .page import download

    waiting = dict(outbox.expected)     # download() takes *name* for one that the app sent itself
    try:
        download(name, data)
    finally:
        outbox.expected = waiting


def download_path(path: str, files=None, send=None) -> str:
    """Hand *path* to the browser: a file as it is, a folder (or its *files*) as a ``.zip``.

    Returns the name of the download. Raises :class:`OSError` for what cannot be read, and for a
    folder of more than :data:`MAX_FILES` files.
    """
    path = os.path.abspath(path)
    if os.path.isdir(path):
        files = files or _files_below(path)
        if len(files) > MAX_FILES:
            raise OSError(tr("a folder of more than {count} files is too much for one download",
                             domain="emtk").format(count=MAX_FILES))
        name, data = (os.path.basename(path) or "files") + ".zip", _zip(path, files)
    else:
        name = os.path.basename(path)
        with open(path, "rb") as handle:
            data = handle.read()
    (send or _hand_over)(name, data)
    return name


class _Expected:
    """A chosen path: its files when it was chosen, and as last seen."""

    def __init__(self, path: str) -> None:
        self.path = path
        self.folder = os.path.isdir(path)
        self.before = self.last = _files_below(path)
        self.quiet = 0
        self.rest_until = 0.0           # a folder that takes long to look through is seen less often


class Outbox:
    """The paths whose files go to the browser once they are written.

    Parameters
    ----------
    send : callable, optional
        ``send(name, data)``; :func:`emtk.web.page.download` by default.
    """

    def __init__(self, send=None) -> None:
        self.send = send
        self.expected: dict[str, _Expected] = {}
        #: ``(file name, error)`` of what the last :meth:`look` could not hand over.
        self.failed: list[tuple[str, Exception]] = []

    def expect(self, path: str) -> bool:
        """Watch *path*: a file is handed over once; a folder each time new files have settled.

        ``False`` for a folder of more than :data:`MAX_FILES` files, which is not watched.
        """
        path = os.path.abspath(path)
        wanted = _Expected(path)
        if len(wanted.before) > MAX_FILES:
            return False
        self.expected[path] = wanted
        return True

    def forget(self, name: str) -> None:
        """An app has handed over a file called *name* itself."""
        for path in [p for p, e in self.expected.items() if not e.folder and os.path.basename(p) == name]:
            del self.expected[path]

    def look(self) -> str:
        """Hand over what is finished; the names of the downloads, or ``""``. What fails is in
        :attr:`failed` and is not tried again.
        """
        sent, self.failed = [], []
        # files first: one that goes by itself does not go again with the folder it is in
        for path, wanted in sorted(self.expected.items(), key=lambda item: item[1].folder):
            start = time.monotonic()
            if start < wanted.rest_until:
                continue
            now = _files_below(path)
            spent = time.monotonic() - start
            if spent > 0.005:
                wanted.rest_until = start + spent / MAX_LOAD
            if now != wanted.last:
                wanted.last, wanted.quiet = now, 0
                continue
            changed = [name for name, state in now.items() if wanted.before.get(name) != state]
            if not changed:
                continue
            wanted.quiet += 1
            if wanted.quiet < QUIET_LOOKS:
                continue
            if wanted.folder:
                wanted.before, wanted.quiet = now, 0
            else:
                del self.expected[path]
                for other in self.expected.values():
                    if other.folder and path.startswith(other.path + os.sep):
                        other.before = {**other.before, **now}
            try:
                sent.append(download_path(path, changed, self.send))
            except Exception as exc:  # noqa: BLE001 - one file must not keep the others here
                self.failed.append((os.path.basename(path), exc))
        return ", ".join(sent)


#: The page's own.
outbox = Outbox()


def expect(path: str) -> bool:
    """Hand what is written to *path* to the browser; ``False`` where that is not needed or not done.

    An app calls it when it saves again to a path chosen earlier (Save, not Save as).
    """
    from . import page

    if not page.running_on_page():
        return False
    if page._on_the_disk(path):
        return False
    return outbox.expect(path)
