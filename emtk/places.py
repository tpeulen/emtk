"""``emtk.places`` -- the folders a file dialog offers beside its listing.

Four groups, in this order:

* **Favourites** -- folders the user kept with the star of the dialog;
* **Places** -- the home folder and the usual folders in it, and what the application added
  with :func:`add` (a project folder, the example data);
* **Recent** -- the folders files were last taken from or saved to;
* **Drives** -- mounted volumes, drive letters, network shares.

Favourites and recent folders live as long as the process. An application that wants them back
at the next start names a file for them once::

    from emtk import places
    places.configure(settings_folder / "file_places.json")
    places.add("Project", project.folder)

emtk itself never chooses a file to write to. A stored folder is only *listed* here, never
looked at: a share that is not connected would hold the frame until the system gives up. Whether
it can be read shows when the user opens it.
"""
from __future__ import annotations

import json
import os
import sys
from collections.abc import Callable
from pathlib import Path
from typing import NamedTuple

from .i18n import mark

__all__ = ["Place", "add", "clear", "configure", "favourites", "forget", "groups", "is_favourite",
           "recent", "remember", "remove", "toggle_favourite"]

#: How many recent folders are kept.
RECENT_MAX = 8


class Place(NamedTuple):
    """One folder of the side list."""

    label: str
    path: str
    icon: str = "📁"
    #: Whether the user may take it off the list (a favourite, a recent folder).
    removable: bool = False


_store: Path | None = None
_favourites: list[str] = []
_recent: list[str] = []
#: ``{label: (path or callable giving it, icon)}`` of the application's own places.
_added: dict[str, tuple[str | os.PathLike | Callable[[], object], str]] = {}


def configure(store: str | os.PathLike | None) -> None:
    """Keep favourites and recent folders in the JSON file *store* (``None``: only in memory).

    A file that is missing or cannot be read starts empty; it is written at the next change.
    Naming the file already in use changes nothing.
    """
    global _store
    if store is not None and Path(store) == _store:
        return
    _store = None if store is None else Path(store)
    _favourites.clear()
    _recent.clear()
    if _store is None:
        return
    try:
        data = json.loads(_store.read_text(encoding="utf-8"))
        _favourites.extend(str(p) for p in data.get("favourites", ()))
        _recent.extend(str(p) for p in data.get("recent", ()) if str(p) not in _recent)
        del _recent[RECENT_MAX:]
    except (OSError, ValueError, AttributeError, TypeError):
        return


def _save() -> None:
    """Write the store, whole or not at all; a folder that cannot be written costs only the memory."""
    if _store is None:
        return
    part = _store.with_name(_store.name + ".part")
    try:
        _store.parent.mkdir(parents=True, exist_ok=True)
        part.write_text(json.dumps({"favourites": _favourites, "recent": _recent}, indent=1,
                                   ensure_ascii=False), encoding="utf-8")
        os.replace(part, _store)
    except OSError:
        part.unlink(missing_ok=True)


def clear() -> None:
    """Forget everything: favourites, recent folders, the application's places and the store."""
    configure(None)
    _added.clear()


def add(label: str, path, icon: str = "📁") -> None:
    """Offer *path* under *label* in every dialog; again with the same label moves it.

    *path* may be a callable, asked each time a dialog lists its places: the folder of the
    project that is open *now*. One that gives nothing is left out.
    """
    _added[str(label)] = (path, icon)


def remove(label: str) -> None:
    """Take back what :func:`add` offered under *label*."""
    _added.pop(str(label), None)


def _normal(path) -> str:
    return os.path.normpath(os.path.abspath(os.path.expanduser(os.fspath(path))))


def favourites() -> list[str]:
    """The folders the user kept, oldest first."""
    return list(_favourites)


def recent() -> list[str]:
    """The folders last used, newest first."""
    return list(_recent)


def is_favourite(path) -> bool:
    """Whether the user kept *path*."""
    return _normal(path) in _favourites


def toggle_favourite(path) -> bool:
    """Keep *path*, or stop keeping it; returns whether it is kept now."""
    path = _normal(path)
    if path in _favourites:
        _favourites.remove(path)
    else:
        _favourites.append(path)
    _save()
    return path in _favourites


def remember(path) -> None:
    """Put *path* at the head of the recent folders."""
    path = _normal(path)
    if _recent[:1] == [path]:
        return
    if path in _recent:
        _recent.remove(path)
    _recent.insert(0, path)
    del _recent[RECENT_MAX:]
    _save()


def forget(path) -> None:
    """Take *path* off the favourites and the recent folders."""
    path = _normal(path)
    for paths in (_favourites, _recent):
        if path in paths:
            paths.remove(path)
    _save()


def _short(path: str) -> str:
    """The folder's own name; a root keeps its path."""
    return os.path.basename(path.rstrip("\\/")) or path


def _labelled(paths: list[str], icon: str) -> list[Place]:
    """Places named by their folder, with the parent added where two folders share a name."""
    names = [_short(p) for p in paths]
    out = []
    for path, name in zip(paths, names):
        parent = _short(os.path.dirname(path))
        out.append(Place(f"{name} ({parent})" if names.count(name) > 1 else name, path, icon, True))
    return out


def drives() -> list[Place]:
    """Mounted volumes, without looking into them."""
    if sys.platform == "win32":
        import ctypes

        mask = ctypes.windll.kernel32.GetLogicalDrives()
        return [Place(f"{chr(65 + i)}:", f"{chr(65 + i)}:\\", "💾") for i in range(26) if mask >> i & 1]
    user = os.path.basename(os.path.expanduser("~"))
    roots = ["/Volumes"] if sys.platform == "darwin" else [f"/run/media/{user}", f"/media/{user}", "/mnt"]
    found = []
    for root in roots:
        try:
            names = sorted(os.listdir(root), key=str.casefold)
        except OSError:
            continue
        found += [Place(name, os.path.join(root, name), "💾") for name in names
                  # links are the system's own volume, com.apple.* its backup snapshots
                  if not name.startswith((".", "com.apple."))
                  and not os.path.islink(os.path.join(root, name))]
    return found


def _usual() -> list[Place]:
    home = os.path.expanduser("~")
    out = [Place(mark("Home", domain="emtk"), home, "👤")]
    for name, icon in ((mark("Desktop", domain="emtk"), "💻"), (mark("Documents", domain="emtk"), "📄"),
                       (mark("Downloads", domain="emtk"), "📥")):
        if os.path.isdir(os.path.join(home, name)):
            out.append(Place(name, os.path.join(home, name), icon))
    return out


def groups() -> list[tuple[str, list[Place]]]:
    """``(heading, places)`` of every group that has any."""
    own = []
    for label, (path, icon) in _added.items():
        value = path() if callable(path) else path
        if value:
            own.append(Place(label, _normal(value), icon))
    on_page = sys.platform == "emscripten"
    listed = [
        (mark("Favourites", domain="emtk"), _labelled(_favourites, "★")),
        (mark("Places", domain="emtk"), own + ([] if on_page else _usual())),
        (mark("Recent", domain="emtk"), _labelled(_recent, "🕘")),
        (mark("Drives", domain="emtk"), [] if on_page else drives()),
    ]
    return [(heading, places) for heading, places in listed if places]
