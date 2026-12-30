"""``emtk.docking`` -- sticky windows and dock regions.

An emtk window (:func:`emtk.begin`) is a box to lay out in, placed by the
caller. An application with panels wants more: windows the user can move,
resize, fold and close, that snap flush to the edges and to each other, and
that can be *docked* -- dropped into a region of the application where they
stick and fill it, several in one region becoming tabs. This module is that
window manager, in two layers.

The geometry of stickiness
--------------------------
Pure functions and one small state machine, no drawing, usable by any
application that paints its own windows (a 3-D viewer's in-viewport chrome):

* :func:`snap` -- a frame dragged near (or flung past) an edge of the bounds
  lands flush on it and is *anchored* there; :func:`anchored_position` keeps
  an anchored window on its edge when the bounds resize.
* :func:`snap_to_frames` -- a frame dragged near another window's edge lands
  flush against it, and aligns the perpendicular edge when nearly level.
* :func:`frames_touch` / :func:`stuck_group` -- two windows sitting flush are
  *stuck*. Stuck is read off the geometry, not kept as links: pulling one
  window flush against another is all it takes to join them.
* :class:`WindowDrag` -- a title-bar drag of one window and the group stuck
  to it: the group travels at its offsets from the lead (a shift-drag takes
  the window alone), the lead snaps to windows and to the bounds.
* :func:`load_states` / :func:`save_states` and :class:`LayoutStore` -- the
  layout as JSON, in a file on the desktop and in ``localStorage`` in a page.

The window manager
------------------
:class:`DockManager` draws the windows through :mod:`emtk.im`. The
application declares its **regions** -- a tree of :class:`Split` and
:class:`Region` -- and its **windows**, each with a ``draw(box)`` callback
for its content, then calls :meth:`DockManager.draw` once per frame::

    from emtk.docking import DockManager, Region, Split

    docks = DockManager(Split("h", 0.3, Region("left"),
                              Split("v", 0.7, Region("center"), Region("bottom"))))
    docks.add_window("form", "Form", draw_form, dock="left")
    docks.add_window("table", "Table", draw_table, dock="left")    # a tab beside Form
    docks.add_window("plot", "Plot", draw_plot, dock="center")
    docks.add_window("notes", "Notes", draw_notes, box=(500, 80, 280, 200))  # floating

    # every frame, inside emtk.frame(...)
    docks.draw((0.0, 0.0, width, height))

What the user can do:

* drag a floating window by its title bar; it snaps to the edges of the
  box and to other floating windows, and windows stuck to it travel with it
  (shift-drag to take it alone). A band along a glued edge and an accent
  border on the partner windows show the snap while the drag lasts;
* resize it from any edge or corner (:func:`resize_zones`: the outermost
  pixels of the frame; the pointer shows the matching resize arrow, the
  bottom-right grip is the visible handle) -- only the edges dragged move,
  they snap like a move does, and a window left flush with an edge is
  anchored there; fold it to its title with the arrow or a double click on
  the title (not on its buttons) and unfold it at the height it had -- a
  folded window resizes sideways only; close it with ``×``;
* while a window is dragged, every region shows a drop target -- a pad in
  its middle, and its tab strip. Over one, the whole region lights up where
  the window will go, and releasing docks it there: it sticks to the region
  and fills it. Elsewhere the window stays floating;
* windows docked in one region are its tabs; a tab is dragged along the
  strip to reorder it and dragged off the strip to undock it, which carries
  on as a floating drag -- straight into another region if wanted; a double
  click on a tab shows that window over the whole dock area (its title bar
  says so, with **Restore**; a double click on that title brings the layout
  back as it was, :meth:`DockManager.toggle_maximized`);
* drag the bar between two regions to resize them. A region with nothing
  visible in it gives its space to its neighbour.

The workspace
-------------
A region declared ``Region("center", workspace=True)`` is the **workspace**:
the place the application's *documents* live -- the windows added with
``workspace=True`` (ChiSurf's fit windows), so none can drift out of reach.
They float inside it (clamped back in when the box shrinks) or are its tabs,
and they dock nowhere else. Every other window is a dock: it docks in any
other region (or beside the workspace, splitting it), floats over the whole
box, and is never one of the workspace's children nor one of its tabs. The
workspace can never be closed -- it is a region, not a window, and it keeps its
space when it is empty. A tool bar along its top arranges its children (the
workspace windows floating in it and docked in it): *Tile* lays them out in a
near-square grid of usable tiles (:func:`tile_grid`; what does not fit is
minimized), *Cascade* floats them, each a step below the last, *Tabbed* docks
them all as its tabs, and *Windows* lists them to pick one. A floating
window's ``_`` minimizes it to the strip along the workspace's bottom, where
a click brings it back; Ctrl+Tab (:meth:`DockManager.handle_key`) cycles the
children. Without a workspace region floating windows range over the whole box.

A manager inside a window of another one is that window's ``nested``::

    docks.add_window("workspace", "Workspace", nested=documents, dock="center")

While that window is docked and on top, the buttons of the inner workspace stand
in the strip of the outer one, right of its tabs, and the inner manager begins
with its windows: it has no tool bar, and no tab strip until a second window is
docked in it. *Windows* also closes the only one, which has no tab, and shows
the documents that were closed.

:meth:`DockManager.state` / :meth:`DockManager.restore` are the whole layout
-- floating boxes, what is docked where, tab order, the selected tabs, split
ratios, visibility, and the application's own values (:meth:`DockManager.set_extra`)
-- as a JSON-able dict, and a :class:`LayoutStore` passed
as ``store`` loads it at start and saves it after every change.

Everything is in logical pixels, the space :func:`emtk.frame` lays out in;
the device pixel ratio is the host's business and is applied once, there.
"""
from __future__ import annotations

import json
import logging
import math
import os
import pathlib
import sys
from contextlib import contextmanager
from copy import deepcopy
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Iterable, Iterator, List, Optional, Sequence, Tuple, Union

from . import boxes
from . import im_core as _core
from . import style as _style
from .accents import header_colours, neutral_tab, resolve
from .flags import WindowFlags
from .i18n import tr

__all__ = [
    "SNAP_DISTANCE",
    "STICK_DISTANCE",
    "TOUCH_SLACK",
    "snap",
    "anchored_position",
    "frames_touch",
    "stuck_group",
    "snap_to_frames",
    "DragStep",
    "WindowDrag",
    "load_states",
    "save_states",
    "LayoutStore",
    "Region",
    "Split",
    "DockWindow",
    "DockManager",
    "ACCENT_STRIPE",
    "MIN_TILE",
    "tile_grid",
]

logger = logging.getLogger(__name__)

Rect = Tuple[float, float, float, float]

#: How near an edge of the bounds (logical pixels) a dragged window snaps flush to it.
SNAP_DISTANCE = 14.0
#: How near another window's edge a dragged window snaps flush against it.
STICK_DISTANCE = 8.0
#: How flush two frames must be to count as stuck together.
TOUCH_SLACK = 2.0


# --------------------------------------------------------------------------- #
# The geometry of stickiness
# --------------------------------------------------------------------------- #
def snap(x: float, y: float, w: float, h: float,
         width: float, height: float, top: float = 0.0,
         distance: float = SNAP_DISTANCE, left: float = 0.0
         ) -> Tuple[float, float, Optional[str]]:
    """Snap a window rectangle to the edges of the bounds.

    Parameters
    ----------
    x, y, w, h : float
        The window frame being dragged.
    width, height : float
        The right and bottom edge of the bounds (the viewport's size when it
        starts at the origin).
    top : float
        The top edge: the height of fixed chrome (menu and tool bars) that the
        snapped position should sit below.
    distance : float
        How near an edge the frame must be to snap.
    left : float
        The left edge.

    Returns
    -------
    tuple
        ``(x, y, anchor)`` -- the snapped position, and where the window is
        now glued: a corner (``"top-right"``, ...), a side (``"right"``,
        ``"top"``, ...), or ``None`` in the open. An anchored window follows
        its edge when the bounds resize (:func:`anchored_position`).

    Notes
    -----
    An edge counts as reached when the frame is within ``distance`` of it
    **or pushed past it** -- which is how an edge is actually hit: the cursor
    is flung at it and overshoots, the frame ends far beyond the line, and a
    symmetric ``abs()`` test concludes the window is nowhere near the edge it
    has just been slammed into. That miss is what makes sides feel unsticky.
    """
    at_left = x <= left + distance
    at_right = (x + w) >= width - distance
    high = y <= top + distance
    low = (y + h) >= height - distance

    if at_left:
        x = float(left)
    elif at_right:
        x = width - w
    if high:
        y = float(top)
    elif low:
        y = height - h

    vertical = "top" if high else ("bottom" if low else "")
    horizontal = "left" if at_left else ("right" if at_right else "")
    anchor = "-".join(part for part in (vertical, horizontal) if part) or None
    return x, y, anchor


def anchored_position(anchor: str, x: float, y: float, w: float, h: float,
                      width: float, height: float, top: float = 0.0,
                      left: float = 0.0) -> Tuple[float, float]:
    """Return the frame position an anchored window takes in these bounds.

    A corner anchor pins both coordinates; a side anchor pins one and keeps
    the window's own position on the other, so a window parked on the right
    side stays on the right side -- at its own height -- through resizes.
    *width*/*height* are the right and bottom edges, as for :func:`snap`.
    """
    parts = set(str(anchor).split("-"))
    if "left" in parts:
        x = float(left)
    elif "right" in parts:
        x = max(width - w, float(left))
    if "top" in parts:
        y = float(top)
    elif "bottom" in parts:
        y = max(height - h, float(top))
    return x, y


def frames_touch(a: Sequence[float], b: Sequence[float],
                 slack: float = TOUCH_SLACK) -> bool:
    """Whether two frames ``(x, y, w, h)`` share an edge.

    Flush within *slack*, with the spans along that edge overlapping -- the
    geometric definition of *stuck*.
    """
    ax, ay, aw, ah = a[:4]
    bx, by, bw, bh = b[:4]
    h_overlap = min(ax + aw, bx + bw) - max(ax, bx)
    v_overlap = min(ay + ah, by + bh) - max(ay, by)
    beside = abs((ax + aw) - bx) <= slack or abs((bx + bw) - ax) <= slack
    stacked = abs((ay + ah) - by) <= slack or abs((by + bh) - ay) <= slack
    return (beside and v_overlap > 0) or (stacked and h_overlap > 0)


def stuck_group(frames: Dict[Any, Sequence[float]], key: Any,
                slack: float = TOUCH_SLACK) -> List[Any]:
    """The keys of the windows transitively touching *key*, *key* first.

    *frames* maps each candidate window (visible, movable) to its frame.
    Stuck is read off the geometry rather than kept as links: two windows
    that sit flush are a group, and pulling one flush against another is all
    it takes to join them.
    """
    if key not in frames:
        return [key]
    group = {key}
    ordered = [key]
    grew = True
    while grew:
        grew = False
        for other, frame in frames.items():
            if other in group:
                continue
            if any(frames_touch(frames[member], frame, slack) for member in ordered):
                group.add(other)
                ordered.append(other)
                grew = True
    return ordered


def snap_to_frames(key: Any, x: float, y: float, w: float, h: float,
                   frames: Dict[Any, Sequence[float]], skip: Iterable[Any] = (),
                   stick: float = STICK_DISTANCE) -> Tuple[float, float, set]:
    """Snap a dragged frame flush against other windows' edges.

    Parameters
    ----------
    key : hashable
        The dragged window, never snapped against itself.
    x, y, w, h : float
        Where the drag would put its frame.
    frames : dict
        ``{key: (x, y, w, h)}`` of the windows it may land against.
    skip : iterable
        Keys to leave out -- the followers of the drag: a group must not
        snap against itself.
    stick : float
        How near an edge must be.

    Returns
    -------
    tuple
        The adjusted ``(x, y)`` and the set of keys it landed against, for
        the visual hint.
    """
    skip = set(skip)
    hit_keys: set = set()
    for other, frame in frames.items():
        if other == key or other in skip:
            continue
        ox, oy, ow, oh = frame[:4]
        v_overlap = min(y + h, oy + oh) - max(y, oy)
        h_overlap = min(x + w, ox + ow) - max(x, ox)
        snapped = False
        if v_overlap > 0:
            if abs((x + w) - ox) <= stick:
                x = ox - w
                snapped = True
            elif abs((ox + ow) - x) <= stick:
                x = ox + ow
                snapped = True
        if h_overlap > 0:
            if abs((y + h) - oy) <= stick:
                y = oy - h
                snapped = True
            elif abs((oy + oh) - y) <= stick:
                y = oy + oh
                snapped = True
        if snapped:
            # Align the perpendicular edge too when it is nearly level -- a
            # stuck pair with a two-pixel step reads as a mistake.
            if abs(y - oy) <= stick:
                y = oy
            if abs(x - ox) <= stick:
                x = ox
            hit_keys.add(other)
    return x, y, hit_keys


@dataclass
class DragStep:
    """Where one step of a :class:`WindowDrag` puts the windows.

    Attributes
    ----------
    x, y : float
        The lead window's new position.
    anchor : str or None
        The edge or corner of the bounds it is glued to now.
    edges : tuple of str
        The glued edges (``("top", "right")``), for the hint bands.
    stuck : set
        The windows it landed flush against, for the hint borders.
    followers : dict
        ``{key: (x, y)}`` -- the new position of every window travelling
        with it.
    """

    x: float
    y: float
    anchor: Optional[str] = None
    edges: Tuple[str, ...] = ()
    stuck: set = field(default_factory=set)
    followers: Dict[Any, Tuple[float, float]] = field(default_factory=dict)


class WindowDrag:
    """A title-bar drag of one window, and of the group stuck to it.

    Parameters
    ----------
    key : hashable
        The window grabbed (the lead).
    grab : (float, float)
        The pointer's offset from the lead's top-left corner.
    followers : list of (key, dx, dy)
        The windows travelling with it, at their offsets from the lead.

    Notes
    -----
    Use :meth:`start` to make one from the frames on screen, then
    :meth:`move` for each pointer position.
    """

    def __init__(self, key: Any, grab: Tuple[float, float],
                 followers: Sequence[Tuple[Any, float, float]] = ()) -> None:
        self.key = key
        self.grab = (float(grab[0]), float(grab[1]))
        self.followers = [(k, float(dx), float(dy)) for k, dx, dy in followers]

    @classmethod
    def start(cls, key: Any, px: float, py: float,
              frames: Dict[Any, Sequence[float]], alone: bool = False,
              slack: float = TOUCH_SLACK) -> "WindowDrag":
        """Grab *key* at ``(px, py)``.

        Windows that touch it move with it -- stuck is geometric, read off
        *frames* at the moment the drag starts, so nothing has to be linked or
        unlinked explicitly. *alone* (a shift-drag) takes the window by
        itself, which is how a stuck pair is pulled apart.
        """
        x, y = float(frames[key][0]), float(frames[key][1])
        followers = [] if alone else [
            (other, float(frames[other][0]) - x, float(frames[other][1]) - y)
            for other in stuck_group(frames, key, slack) if other != key
        ]
        return cls(key, (px - x, py - y), followers)

    @property
    def follower_keys(self) -> set:
        return {k for k, _dx, _dy in self.followers}

    def move(self, px: float, py: float, size: Tuple[float, float],
             frames: Dict[Any, Sequence[float]], bounds: Optional[Rect] = None,
             snapping: bool = True, stick: float = STICK_DISTANCE,
             distance: float = SNAP_DISTANCE) -> DragStep:
        """The windows' positions with the pointer at ``(px, py)``.

        Parameters
        ----------
        size : (float, float)
            The lead's frame size (its title bar alone while folded).
        frames : dict
            ``{key: (x, y, w, h)}`` of the windows the lead may snap against.
        bounds : (x, y, w, h), optional
            The area the windows live in, whose edges it snaps to.
        snapping : bool
            Off: the window goes exactly where it is dropped, owns its
            position and follows no edge. Stuck windows still travel with it
            -- stickiness and snapping are different promises.
        """
        w, h = float(size[0]), float(size[1])
        x, y = px - self.grab[0], py - self.grab[1]
        anchor = None
        stuck: set = set()
        if snapping:
            skip = {self.key} | self.follower_keys
            x, y, stuck = snap_to_frames(self.key, x, y, w, h, frames, skip, stick)
            if bounds is not None:
                bx, by, bw, bh = bounds
                x, y, anchor = snap(x, y, w, h, bx + bw, by + bh, top=by,
                                    distance=distance, left=bx)
        edges = tuple(anchor.split("-")) if anchor else ()
        followers = {k: (x + dx, y + dy) for k, dx, dy in self.followers}
        return DragStep(x, y, anchor, edges, stuck, followers)


# --------------------------------------------------------------------------- #
# Persistence
# --------------------------------------------------------------------------- #
def load_states(path, fields: Optional[Sequence[str]] = None) -> dict:
    """Read a layout written by :func:`save_states`; ``{}`` when none or bad.

    With *fields*, the file is ``{key: {field: value}}`` and only those
    fields of each entry are kept -- what a caller that restores a few known
    attributes per window wants.
    """
    if path is None:
        return {}
    try:
        raw = json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except Exception:  # noqa: BLE001 - a bad file is a fresh start, not a crash
        logger.debug("emtk.docking: unreadable layout %s; starting fresh", path,
                     exc_info=True)
        return {}
    if not isinstance(raw, dict):
        return {}
    if fields is None:
        return raw
    states: dict = {}
    for key, entry in raw.items():
        if isinstance(entry, dict):
            states[str(key)] = {name: entry[name] for name in fields if name in entry}
    return states


def save_states(states: dict, path) -> bool:
    """Write *states* as JSON to *path*; ``False`` when there is nowhere to write."""
    if path is None:
        return False
    try:
        path = pathlib.Path(path)
        text = json.dumps(states, indent=2, sort_keys=True)
        path.parent.mkdir(parents=True, exist_ok=True)
        # Whole or not at all: a program that ends while it writes must not lose the layout.
        part = path.with_name(f"{path.name}.{os.getpid()}.part")
        try:
            part.write_text(text, encoding="utf-8")
            os.replace(part, path)
        finally:
            part.unlink(missing_ok=True)
        return True
    except Exception:  # noqa: BLE001
        logger.debug("emtk.docking: could not save the layout to %s", path, exc_info=True)
        return False


def sound_state(state: dict) -> dict:
    """*state* (:meth:`DockManager.state`) without the parts that are not what they should be.

    A layout file is written by hand, by an older version, or cut short by a full disk. What is
    wrong in it costs that part its place, never the program its start.
    """
    def names(value: Any) -> list:
        return [k for k in value if isinstance(k, str)] if isinstance(value, (list, tuple)) else []

    def numbers(value: Any) -> bool:
        return all(isinstance(v, (int, float)) and math.isfinite(v) for v in value)

    def table(name: str) -> dict:
        value = state.get(name)
        return value if isinstance(value, dict) else {}

    good = dict(state)
    good["splits"] = {k: v for k, v in table("splits").items() if numbers([v])}
    good["regions"] = {k: {**v, "tabs": names(v.get("tabs")), "selected": next(iter(names([v.get("selected")])), None)}
                       for k, v in table("regions").items() if isinstance(v, dict)}
    good["windows"] = {}
    for key, value in table("windows").items():
        if not isinstance(value, dict):
            continue
        entry = dict(value)
        if entry.get("dock") is not None and not isinstance(entry["dock"], str):
            del entry["dock"]
        box = entry.get("box")
        if box is not None and not (isinstance(box, (list, tuple)) and len(box) == 4 and numbers(box) and min(box[2:]) > 0):
            del entry["box"]
        good["windows"][key] = entry
    good["z"] = names(state.get("z"))
    good["extras"] = table("extras")
    return good


class LayoutStore:
    """Where a layout lives between runs: a file, or the page's ``localStorage``.

    Parameters
    ----------
    name : str
        The layout's name; the ``localStorage`` key is ``emtk.layout.<name>``.
    path : str or pathlib.Path, optional
        The JSON file on the desktop. ``None`` keeps nothing on the desktop.
    storage : object, optional
        Anything with ``getItem``/``setItem``/``removeItem`` -- the DOM's
        ``localStorage``, which is what is used in a page (Pyodide's file
        system is gone when the tab closes). A test passes a stand-in.
    """

    def __init__(self, name: str, path=None, storage=None) -> None:
        self.name = str(name)
        self.path = None if path is None else pathlib.Path(path)
        self.storage = storage if storage is not None else self._page_storage()

    @staticmethod
    def _page_storage():
        if sys.platform != "emscripten":
            return None
        try:
            import js  # noqa: PLC0415 - only exists inside Pyodide

            return js.localStorage
        except Exception:  # noqa: BLE001
            return None

    @property
    def key(self) -> str:
        return f"emtk.layout.{self.name}"

    def load(self) -> dict:
        """The saved layout, ``{}`` when there is none."""
        if self.storage is not None:
            try:
                text = self.storage.getItem(self.key)
                data = json.loads(text) if text else {}
                return data if isinstance(data, dict) else {}
            except Exception:  # noqa: BLE001
                logger.debug("emtk.docking: unreadable stored layout", exc_info=True)
                return {}
        return load_states(self.path)

    def save(self, data: dict) -> bool:
        """Keep the layout *data*. Returns whether that worked; a full disk or a read-only folder is no
        error.
        """
        if self.storage is not None:
            try:
                self.storage.setItem(self.key, json.dumps(data, sort_keys=True))
                return True
            except Exception:  # noqa: BLE001
                logger.debug("emtk.docking: could not store the layout", exc_info=True)
                return False
        return save_states(data, self.path)

    def clear(self) -> None:
        """Forget the saved layout."""
        if self.storage is not None:
            try:
                self.storage.removeItem(self.key)
            except Exception:  # noqa: BLE001
                pass
            return
        try:
            if self.path is not None and self.path.is_file():
                self.path.unlink()
        except OSError:
            logger.debug("emtk.docking: could not remove %s", self.path, exc_info=True)


#: The smallest tile :func:`tile_grid` makes, logical pixels: below it a window is a sliver.
MIN_TILE = (380.0, 280.0)


def tile_grid(count: int, width: float, height: float,
              min_tile: Tuple[float, float] = MIN_TILE) -> Tuple[int, int]:
    """``(rows, cols)`` of the grid *count* windows are tiled into in a *width* x *height* area.

    The grid is the most square-tiled one (tiles near 4:3, few empty cells) that keeps every
    tile at least *min_tile*; when even the largest such grid holds fewer than *count*, that
    largest grid is returned and the caller decides where the rest go.
    """
    import math

    count = max(int(count), 1)
    max_cols = max(1, int(width // min_tile[0]))
    max_rows = max(1, int(height // min_tile[1]))
    best = None
    for cols in range(1, min(count, max_cols) + 1):
        rows = math.ceil(count / cols)
        if rows > max_rows:
            continue
        aspect = abs(math.log(max(width / cols, 1.0) / max(height / rows, 1.0))
                     - math.log(4.0 / 3.0))
        score = (rows * cols - count, aspect)
        if best is None or score < best[0]:
            best = (score, rows, cols)
    if best is None:
        return max_rows, max_cols
    return best[1], best[2]


# --------------------------------------------------------------------------- #
# Regions and windows
# --------------------------------------------------------------------------- #
@dataclass
class Region:
    """A named place windows dock into.

    Attributes
    ----------
    name : str
    keep : bool
        Keep the region's space (drawn empty) when nothing is docked in it.
        Off by default: an empty region gives its space to its neighbour.
    workspace : bool
        The manager's workspace: floating windows are kept inside it, it
        draws the workspace tool bar and the minimized strip, and it always
        keeps its space (see the module docstring). One per manager; the
        first one declared counts.
    """

    name: str
    keep: bool = False
    workspace: bool = False


@dataclass
class Split:
    """Two nodes side by side (``axis="h"``) or one over the other (``"v"``).

    Attributes
    ----------
    axis : str
        ``"h"``: *first* on the left; ``"v"``: *first* on top.
    ratio : float
        The share of the space *first* takes; the bar between them drags it.
    first, second : Region or Split
    name : str
        Identity in a saved layout; derived from the position in the tree
        (``"root"``, ``"root.1"``, ...) when left empty.
    min_size : float
        Neither side is dragged below this (logical pixels).
    """

    axis: str
    ratio: float
    first: "Node"
    second: "Node"
    name: str = ""
    min_size: float = 80.0


Node = Union[Region, Split]


@dataclass
class DockWindow:
    """One window of a :class:`DockManager`.

    Attributes
    ----------
    key : str
        Identity (in the saved layout too).
    title : str
        Shown in its title bar or tab.
    draw : callable or None
        ``draw(box)`` -- the content, called inside an :func:`emtk.begin_child`
        of the content box, so it lays out with :mod:`emtk.im` as anywhere.
    box : (x, y, w, h) or None
        The floating frame: where the window is, or goes when it is undocked.
        ``h`` is the unfolded height. ``None`` until it first floats.
    visible, collapsed : bool
    closable, resizable, movable, dockable : bool
        What the user may do to it. ``movable`` covers undocking.
    core : bool
        The application's own panel: "Close all panels" and "Close other panels" leave it
        open (its own close button still works when :attr:`closable`).
    anchor : str or None
        The edge or corner of the dock box a floating window is glued to.
    min_size : (float, float)
    padding : float, optional
        Space between the frame and the content box; the theme's (``dock_padding``) when not given,
        none round a :attr:`nested` manager.
    tooltip : str
        What the window shows, on hovering its tab or title (before the move hint).
    accent : emtk.style.Accent, emtk.style.ThemedAccent or None
        The colour of the kind of task the window is for: its tab is drawn in it (strongly
        when on top, muted behind), with a stripe under the tab strip, and a floating
        window's title bar takes it. ``None`` draws the theme's tab colours.
    header_tint : bool
        Tint the section headers drawn inside the window with a muted share of its
        :attr:`accent`.
    minimized : bool
        Floating in the workspace but shown only as a chip on its minimized
        strip (:meth:`DockManager.minimize`); focusing it brings it back.
    workspace : bool
        A document of the workspace (``Region(..., workspace=True)``): it floats
        inside the workspace or is its tab, and docks nowhere else. ``False`` (a
        dock): it docks in any other region and floats over the whole box.
    nested : DockManager, optional
        A manager with a workspace that fills this window (:attr:`draw` may be left out). While
        this window is docked and on top, the buttons of that workspace (Tile, Cascade, Tabbed,
        Windows) stand at the right end of this window's own tab strip, and the inner manager has no
        tool bar; it has no tab strip either while at most one of its windows is docked.
    frame, content : (x, y, w, h) or None
        Where it was drawn last frame (``None`` when not drawn).
    """

    key: str
    title: str = ""
    draw: Optional[Callable[[Rect], Any]] = None
    box: Optional[Rect] = None
    visible: bool = True
    collapsed: bool = False
    closable: bool = True
    resizable: bool = True
    movable: bool = True
    dockable: bool = True
    core: bool = False
    anchor: Optional[str] = None
    min_size: Tuple[float, float] = (120.0, 60.0)
    padding: Optional[float] = None
    scrollable: bool = True
    tooltip: str = ""
    accent: Optional[Any] = None
    header_tint: bool = False
    minimized: bool = False
    workspace: bool = False
    nested: Optional["DockManager"] = None
    frame: Optional[Rect] = None
    content: Optional[Rect] = None
    title_buttons: Sequence[Any] = ()
    title_button_rects: Dict[int, Rect] = field(default_factory=dict)


#: The pointer takes the bar between two regions (``dock_gap`` of the theme) also this far beside it.
SPLITTER_REACH = 2.0
#: A drop pad's side: this share of the region's shorter side, within bounds.
PAD_FRACTION = 0.34
PAD_MIN = 44.0
PAD_MAX = 110.0
#: How far off its tab strip a tab must be dragged to come undocked.
UNDOCK_DISTANCE = 14.0
#: The resize grip's side.
GRIP = 14.0
#: The resize band along every edge of a floating window: the outermost pixels belong to
#: resizing, everything inside them to the title, its buttons and the content.
EDGE = 5.0
#: The band along the top edge, thinner: the title bar under it still drags the window.
TOP_EDGE = 3.0
#: How far a corner zone reaches along each of its two edges.
CORNER = GRIP

#: A resize zone's pointer shape (:data:`emtk.flags.MouseCursor` values).
ZONE_CURSORS = {"n": 3, "s": 3, "e": 4, "w": 4, "ne": 5, "sw": 5, "nw": 6, "se": 6}


def resize_zones(frame: Rect, folded: bool = False) -> Dict[str, Tuple[Rect, ...]]:
    """The eight resize zones of a window frame ``(x, y, w, h)``, each one or two rects.

    Every zone lies *inside* the frame, so it never takes a click from a neighbour.
    The corners are L-shaped bands :data:`CORNER` long (the bottom-right one the full
    :data:`GRIP` square, the grip drawn there); the top band is :data:`TOP_EDGE` thin so
    the title bar below it still drags. A *folded* window (title only) resizes sideways
    only: its two side bands, no top, bottom or corners.
    """
    x, y, w, h = (float(v) for v in frame)
    e, c, t = EDGE, min(CORNER, w / 2.0, h / 2.0), TOP_EDGE
    if folded:
        return {"w": ((x, y, e, h),), "e": ((x + w - e, y, e, h),)}
    return {
        "nw": ((x, y, c, t), (x, y, e, c)),
        "ne": ((x + w - c, y, c, t), (x + w - e, y, e, c)),
        "sw": ((x, y + h - c, e, c), (x, y + h - e, c, e)),
        "se": ((x + w - GRIP, y + h - GRIP, GRIP, GRIP),),
        "n": ((x + c, y, max(w - 2.0 * c, 0.0), t),),
        "s": ((x + c, y + h - e, max(w - 2.0 * c, 0.0), e),),
        "w": ((x, y + c, e, max(h - 2.0 * c, 0.0)),),
        "e": ((x + w - e, y + c, e, max(h - 2.0 * c, 0.0)),),
    }


def resize_frame(zone: str, origin: Sequence[float], dx: float, dy: float,
                 min_size: Tuple[float, float], bounds: Rect,
                 others: Iterable[Rect] = (), snap: float = 0.0) -> Rect:
    """The frame ``(x, y, w, h)`` after dragging the *zone* of *origin* by ``(dx, dy)``.

    Only the dragged edges move: the left/top ones move the origin and keep the
    opposite edge where it was. Each moved edge snaps (within *snap*) flush to the
    *bounds* and to the edges of the *others*, stays inside the bounds (or where it
    already was, for a window hanging past them), and the size never drops below
    *min_size* -- a too-small drag from the left or top stops with the right or
    bottom edge still fixed.
    """
    x0, y0, w0, h0 = (float(v) for v in origin)
    bx, by, bw, bh = (float(v) for v in bounds)
    mw, mh = (float(v) for v in min_size)
    left, top, right, bottom = x0, y0, x0 + w0, y0 + h0
    others = [tuple(float(v) for v in o[:4]) for o in others]
    verticals = [bx, bx + bw] + [v for o in others for v in (o[0], o[0] + o[2])]
    horizontals = [by, by + bh] + [v for o in others for v in (o[1], o[1] + o[3])]

    def snapped(value: float, lines: list) -> float:
        if snap <= 0.0:
            return value
        best = min(lines, key=lambda line: abs(line - value), default=value)
        return best if abs(best - value) <= snap else value

    if "w" in zone:
        left = snapped(x0 + dx, verticals)
        left = max(left, min(bx, x0))
        left = min(left, right - mw)
    if "e" in zone:
        right = snapped(x0 + w0 + dx, verticals)
        right = min(right, max(bx + bw, x0 + w0))
        right = max(right, left + mw)
    if "n" in zone:
        top = snapped(y0 + dy, horizontals)
        top = max(top, min(by, y0))
        top = min(top, bottom - mh)
    if "s" in zone:
        bottom = snapped(y0 + h0 + dy, horizontals)
        bottom = min(bottom, max(by + bh, y0 + h0))
        bottom = max(bottom, top + mh)
    return (left, top, right - left, bottom - top)


def anchor_of(frame: Rect, bounds: Rect, slack: float = 0.5) -> Optional[str]:
    """The edge or corner of *bounds* a frame is flush with (as :func:`snap` names it), or ``None``."""
    x, y, w, h = (float(v) for v in frame)
    bx, by, bw, bh = (float(v) for v in bounds)
    vertical = "top" if abs(y - by) <= slack else ("bottom" if abs(y + h - (by + bh)) <= slack else "")
    horizontal = "left" if abs(x - bx) <= slack else ("right" if abs(x + w - (bx + bw)) <= slack else "")
    return "-".join(part for part in (vertical, horizontal) if part) or None
#: The band drawn along an edge a dragged window is glued to.
HINT_BAND = 3.0
#: The accent stripe under a tab strip and along an inactive accented tab, logical pixels.
ACCENT_STRIPE = 2.0


def _grip_colour(style, hot: bool):
    """The colour of a resize handle (:func:`emtk.boxes.grip`), under the pointer or not."""
    if style.window_rounding > 0.0:
        return style.color(_core.Col.TEXT if hot else _core.Col.TEXT_DISABLED)
    return style.color(_core.Col.BUTTON_HOVERED if hot else _core.Col.HEADER)


def _accent_line(p, box: Rect, colour, ground, rounding: float) -> None:
    """The line of an accent's colour along the top of a tab or a title bar, as strong as the theme
    has it on its *ground*."""
    x, y, w, _h = box
    colour = _style.lerp_colour(ground, colour, _style.METRICS["accent_line"])
    inset = rounding if rounding > 0.0 else 0.0    # the round corners keep the bar's colour
    p.fill_rect(x + inset, y, max(w - 2.0 * inset, 0.0), ACCENT_STRIPE, colour)


@contextmanager
def _docked_look(style) -> Iterator[None]:
    """*style* for the box of a docked region: an area of the frame, not a window over it."""
    rounding = _style.METRICS["area_rounding"]
    if rounding <= 0.0:
        yield
        return
    kept = style.window_rounding, style.window_border_size, style.window_shadow_size
    style.window_rounding, style.window_border_size, style.window_shadow_size = rounding, 0.0, 0.0
    try:
        yield
    finally:
        style.window_rounding, style.window_border_size, style.window_shadow_size = kept


_MISSING = object()


def _slot_at(rects: Sequence[Tuple[str, Rect]], px: float, py: float) -> int:
    """The place in a tab strip that (*px*, *py*) points at: 0 before the first tab of *rects*."""
    above = [tab[1] for _k, tab in rects if tab[1] <= py]
    row = max(above) if above else min((tab[1] for _k, tab in rects), default=py)
    for i, (_k, tab) in enumerate(rects):
        if tab[1] > row or (tab[1] == row and px < tab[0] + tab[2] / 2.0):
            return i
    return len(rects)


def _hit(px: float, py: float, rect: Optional[Rect]) -> bool:
    if rect is None:
        return False
    x, y, w, h = rect
    return x <= px < x + w and y <= py < y + h


class DockManager:
    """Sticky floating windows and dock regions, drawn with :mod:`emtk.im`.

    Parameters
    ----------
    layout : Region or Split, optional
        The regions windows dock into; one ``Region("center")`` by default.
    store : LayoutStore, optional
        Loaded by :meth:`load` and written after every change the user makes.
    on_change : callable, optional
        ``on_change(manager)`` once a frame in which the layout changed -- by
        the user (a drop, a close, a resize or a split let go, a tab chosen)
        or by the application (:meth:`show`, :meth:`hide`, :meth:`focus`,
        :meth:`dock`, ...). The store is written at the same moment.
    snapping : bool
        Whether dragged windows snap to the edges and to each other.
    name : str
        Prefix of the :mod:`emtk.im` windows it submits, so two managers in
        one frame do not collide.

    See the module docstring for the whole picture.
    """

    #: Where the buttons of the workspace were drawn last frame.
    _workspace_buttons: Dict[str, Rect] = {}

    def __init__(self, layout: Optional[Node] = None, store: Optional[LayoutStore] = None,
                 on_change: Optional[Callable[["DockManager"], Any]] = None,
                 snapping: bool = True, name: str = "dock") -> None:
        self.layout: Node = layout if layout is not None else Region("center")
        self.name = str(name)
        self.store = store
        self.on_change = on_change
        self.snapping = bool(snapping)
        self.regions: Dict[str, Region] = {}
        self.splits: Dict[str, Split] = {}
        self._index(self.layout, "root")
        self._default_ratios = {name: s.ratio for name, s in self.splits.items()}
        self._initial_layout = self._deserialize_node(self._serialize_node(self.layout))
        #: Region name -> window keys docked there, in tab order.
        self.tabs: Dict[str, List[str]] = {name: [] for name in self.regions}
        #: Region name -> the key of its tab on top.
        self.selected: Dict[str, Optional[str]] = {name: None for name in self.regions}
        self.windows: Dict[str, DockWindow] = {}
        #: Floating windows, back to front.
        self.z: List[str] = []
        #: The window the user last pressed in (a tab, a body, a floating frame) or :meth:`focus` named.
        self.focused: Optional[str] = None
        #: The window shown over the whole dock area (a double click on its tab), else ``None``.
        self.maximized: Optional[str] = None
        self.box: Rect = (0.0, 0.0, 0.0, 0.0)
        #: Last frame's region boxes and splitter bars.
        self.region_boxes: Dict[str, Rect] = {}
        self.splitters: List[Tuple[Split, Rect, Rect]] = []
        self._tab_rects: Dict[str, List[Tuple[str, Rect]]] = {}
        self._tab_scroll: Dict[str, float] = {}
        #: The tab each strip has scrolled to, with the strip's width at the time.
        self._tab_scrolled_to: Dict[str, tuple] = {}
        #: The height of each region's tab strip as drawn: one title height per row of tabs.
        self._strip_heights: Dict[str, float] = {}
        self._defaults: Dict[str, dict] = {}
        self._saved: dict = {}
        self._drag: Optional[dict] = None
        #: The resize zone under the pointer (or being dragged) per window, last drawn.
        self._zone_hot: Dict[str, Optional[str]] = {}
        self._context_targets: Dict[str, Optional[str]] = {}
        self._context_positions: Dict[str, Tuple[float, float]] = {}
        self._context_heights: Dict[str, float] = {}
        #: The context menus drawn last frame (their scopes), and an Escape a host passed in
        #: through :meth:`handle_key` for them to close on at the next frame.
        self._menus_shown: set = set()
        self._escape_pending = False
        #: While a window is dragged: the region under the pointer.
        self.drop_target: Optional[str] = None
        self._hint_edges: Tuple[str, ...] = ()
        self._hint_keys: set = set()
        self._title_h = 16.0
        #: Whether the tabs of the workspace stand in the row of its tool bar (last frame).
        self._workspace_joined = False
        #: Whether the manager around this one draws the buttons of its workspace (last frame): it is
        #: the :attr:`DockWindow.nested` of a window that is docked there and on top.
        self._hosted = False
        #: The names of the windows submitted last frame, back to front, those of nested managers too.
        self._drawn: List[str] = []
        #: The layout changed since it was last written; flushed by :meth:`draw`.
        self._dirty = False
        #: A viewport-specific declaration is chosen once, before any saved,
        #: drawn or explicitly changed layout becomes authoritative.
        self._default_layout_locked = False
        #: The application's own layout values (a splitter inside a window, a
        #: panel's size), kept and saved with the layout: :meth:`set_extra`.
        self.extras: Dict[str, Any] = {}
        #: Keep floating windows inside the workspace region (when the layout has one). A
        #: host turns it off only to float a window over the whole box on purpose (a figure).
        self.confine = True
        #: Where each region's tab strip and content were drawn last frame (the workspace's
        #: lie under its tool bar and above its minimized strip; the others are the region box).
        self._inner_boxes: Dict[str, Rect] = {}
        self._last_bounds: Optional[Rect] = None
        #: ``workspace_background(rect)``, drawn into the workspace's body each frame, under
        #: the body's tab content and the floating windows: a host's watermark (the
        #: machine, the versions). Draw-list only -- it takes no input -- and a failure is
        #: logged, never raised into the frame.
        self.workspace_background: Optional[Callable[[Rect], Any]] = None

    # ------------------------------------------------------------ the tree
    def configure_default_layout(self, layout: Node, docks: dict[str, str]) -> bool:
        """Choose the first viewport's layout and Reset default for a fresh manager.

        Parameters
        ----------
        layout : Region or Split
            The declared tree for this viewport. Copied before indexing so the
            caller's tree is not modified.
        docks : mapping of str to str
            Window keys to their new default regions. Unmapped docked windows
            retain their region names; every such region must remain present.
            Unmapped floating windows retain their boxes and stacking order.

        Returns
        -------
        bool
            True when both the live layout and its Reset declaration changed.
            False, without changes, after meaningful restoration, drawing,
            explicit layout changes, or an earlier successful configuration.
            Empty restoration, including ``restore({})``, remains fresh.

        Raises
        ------
        KeyError
            A mapping names an unknown window or a region absent from the new
            tree, including an unmapped window's previous region.
        ValueError
            The tree is invalid. Validation is atomic: failures leave current
            state, Reset defaults, window properties and the store unchanged.

        Notes
        -----
        Call before the manager's first ``draw``. Visibility, collapse, titles,
        callbacks and other window properties are preserved. This declaration
        does not write or clear the store; Reset keeps its existing clearing
        behavior and restores the newly declared tree and placements.
        """
        if self._default_layout_locked or self._dirty:
            return False
        if not isinstance(layout, (Region, Split)):
            raise ValueError("default layout must be a Region or Split")
        try:
            candidate = DockManager(deepcopy(layout))
        except (AttributeError, TypeError, ValueError) as exc:
            raise ValueError("invalid default layout tree") from exc
        placements = {key: self.region_of(key) for key in self.windows}
        for key, region in docks.items():
            if key not in self.windows:
                raise KeyError(f"no window {key!r}")
            if region not in candidate.regions:
                raise KeyError(f"no region {region!r} in the default layout")
            placements[key] = region
        for key, region in placements.items():
            if region is not None and region not in candidate.regions:
                raise KeyError(f"window {key!r} needs a default mapping for region {region!r}")

        tabs: dict[str, list[str]] = {region: [] for region in candidate.regions}
        selected: dict[str, str | None] = dict.fromkeys(candidate.regions)
        order = [key for keys in self.tabs.values() for key in keys]
        order.extend(key for key in self.windows if key not in order)
        for key in order:
            region = placements[key]
            if region is not None:
                tabs[region].append(key)
        for key in self.selected.values():
            if key is None:
                continue
            region = placements.get(key)
            if region is not None and selected[region] is None:
                selected[region] = key
        for region, keys in tabs.items():
            if selected[region] is None and keys:
                selected[region] = keys[0]

        self.layout = candidate.layout
        self.regions, self.splits = candidate.regions, candidate.splits
        self._initial_layout = candidate._initial_layout
        self._default_ratios = dict(candidate._default_ratios)
        self.tabs, self.selected = tabs, selected
        self.z = [key for key in self.z if placements[key] is None]
        for key, region in placements.items():
            self._defaults[key]["dock"] = region
        self.region_boxes, self.splitters = {}, []
        self._tab_rects, self._tab_scroll = {}, {}
        self._tab_scrolled_to, self._strip_heights = {}, {}
        self._default_layout_locked = True
        return True

    def _index(self, node: Node, path: str) -> None:
        if isinstance(node, Region):
            if node.name in self.regions:
                raise ValueError(f"two regions are called {node.name!r}")
            self.regions[node.name] = node
            return
        if node.axis not in ("h", "v"):
            raise ValueError(f"a split's axis is 'h' or 'v', not {node.axis!r}")
        if not node.name or node.name.startswith("root") or node.name in self.splits:
            node.name = path
        self.splits[node.name] = node
        self._index(node.first, f"{path}.0")
        self._index(node.second, f"{path}.1")

    def _reindex(self) -> None:
        self.regions.clear()
        self.splits.clear()
        self._index(self.layout, "root")
        for name in self.regions:
            self.tabs.setdefault(name, [])
            self.selected.setdefault(name, None)
        for name, s in self.splits.items():
            self._default_ratios.setdefault(name, s.ratio)

    def _serialize_node(self, node: Node) -> dict:
        if isinstance(node, Region):
            return {
                "type": "region",
                "name": node.name,
                "keep": bool(node.keep),
                "workspace": bool(getattr(node, "workspace", False)),
                "dynamic": bool(getattr(node, "_dynamic", False)),
            }
        return {
            "type": "split",
            "axis": node.axis,
            "ratio": round(float(node.ratio), 4),
            "name": node.name,
            "min_size": float(node.min_size),
            "first": self._serialize_node(node.first),
            "second": self._serialize_node(node.second),
        }

    def _deserialize_node(self, data: dict) -> Optional[Node]:
        if not isinstance(data, dict):
            return None
        ntype = data.get("type")
        if ntype == "region":
            r = Region(name=str(data["name"]), keep=bool(data.get("keep", False)),
                       workspace=bool(data.get("workspace", False)))
            if data.get("dynamic"):
                r._dynamic = True
            return r
        elif ntype == "split":
            first = self._deserialize_node(data.get("first", {}))
            second = self._deserialize_node(data.get("second", {}))
            if first is None or second is None:
                return None
            return Split(
                axis=str(data.get("axis", "h")),
                ratio=float(data.get("ratio", 0.5)),
                first=first,
                second=second,
                name=str(data.get("name", "")),
                min_size=float(data.get("min_size", 80.0)),
            )
        return None

    def split_region(self, region_name: str, zone: str,
                     new_region_name: Optional[str] = None, ratio: float = 0.5) -> str:
        """Split *region_name* along *zone* ('left', 'right', 'top', 'bottom').

        Creates and returns the name of a new dynamic Region.
        """
        if region_name not in self.regions:
            raise KeyError(f"no region {region_name!r}")
        target_node = self.regions[region_name]

        if new_region_name is None:
            base = f"{region_name}_{zone}"
            candidate = base
            i = 1
            while candidate in self.regions or candidate in self.tabs:
                i += 1
                candidate = f"{base}_{i}"
            new_region_name = candidate

        new_region = Region(name=new_region_name, keep=False)
        new_region._dynamic = True

        if zone in ("left", "right"):
            axis = "h"
            first, second = (new_region, target_node) if zone == "left" else (target_node, new_region)
            r = ratio if zone == "left" else (1.0 - ratio)
        elif zone in ("top", "bottom"):
            axis = "v"
            first, second = (new_region, target_node) if zone == "top" else (target_node, new_region)
            r = ratio if zone == "top" else (1.0 - ratio)
        else:
            raise ValueError(f"invalid split zone: {zone!r}")

        new_split = Split(axis=axis, ratio=r, first=first, second=second)

        if self.layout is target_node:
            self.layout = new_split
        else:
            def replace_in(node: Node) -> bool:
                if isinstance(node, Split):
                    if node.first is target_node:
                        node.first = new_split
                        return True
                    if node.second is target_node:
                        node.second = new_split
                        return True
                    return replace_in(node.first) or replace_in(node.second)
                return False
            replace_in(self.layout)

        self._reindex()
        self._dirty = True
        return new_region_name

    def split_root(self, zone: str, new_region_name: Optional[str] = None,
                   ratio: float = 0.3) -> str:
        """Split the entire layout along *zone* ('left', 'right', 'top', 'bottom')."""
        if new_region_name is None:
            base = f"dock_{zone}"
            candidate = base
            i = 1
            while candidate in self.regions or candidate in self.tabs:
                i += 1
                candidate = f"{base}_{i}"
            new_region_name = candidate

        new_region = Region(name=new_region_name, keep=False)
        new_region._dynamic = True

        if zone in ("left", "right"):
            axis = "h"
            first, second = (new_region, self.layout) if zone == "left" else (self.layout, new_region)
            r = ratio if zone == "left" else (1.0 - ratio)
        elif zone in ("top", "bottom"):
            axis = "v"
            first, second = (new_region, self.layout) if zone == "top" else (self.layout, new_region)
            r = ratio if zone == "top" else (1.0 - ratio)
        else:
            raise ValueError(f"invalid split zone: {zone!r}")

        self.layout = Split(axis=axis, ratio=r, first=first, second=second)
        self._reindex()
        self._dirty = True
        return new_region_name

    def prune_empty(self) -> bool:
        """Prune empty dynamic regions from the layout tree."""
        if len(self.regions) <= 1:
            return False

        changed = False

        def _prune(node: Node) -> Optional[Node]:
            nonlocal changed
            if isinstance(node, Region):
                if getattr(node, "_dynamic", False) and not self.tabs.get(node.name):
                    changed = True
                    return None
                return node

            first = _prune(node.first)
            second = _prune(node.second)

            if first is None and second is None:
                changed = True
                return None
            if first is None:
                changed = True
                return second
            if second is None:
                changed = True
                return first

            node.first = first
            node.second = second
            return node

        new_layout = _prune(self.layout)
        if changed and new_layout is not None:
            self.layout = new_layout
            self._reindex()
            for name in list(self.tabs):
                if name not in self.regions:
                    self.tabs.pop(name, None)
                    self.selected.pop(name, None)
                    self._tab_rects.pop(name, None)
                    self._tab_scroll.pop(name, None)
                    self._tab_scrolled_to.pop(name, None)
                    self._strip_heights.pop(name, None)
            self._dirty = True
            return True
        return False


    # --------------------------------------------------------- the windows
    def add_window(self, key: str, title: str = "", draw: Optional[Callable] = None,
                   dock: Optional[str] = None, box: Optional[Rect] = None,
                   **options) -> DockWindow:
        """Add (or replace) a window; returns it.

        Parameters
        ----------
        key : str
        title : str
            Defaults to *key*.
        draw : callable
            ``draw(box)``, the content.
        dock : str, optional
            The region it starts docked in (a tab after those already there).
        box : (x, y, w, h), optional
            Its floating frame -- where it starts when *dock* is not given.
        **options
            Any other :class:`DockWindow` attribute (``closable``,
            ``min_size``, ``visible``, ...).

        Notes
        -----
        A layout loaded earlier (:meth:`restore`, :meth:`load`) that knows
        this window is applied to it here, so windows may be added after the
        layout is read.
        """
        if dock is not None and dock not in self.regions:
            raise KeyError(f"no region {dock!r}; the regions are {sorted(self.regions)}")
        if key in self.windows:
            self._forget(key)
        win = DockWindow(key=key, title=title or key, draw=draw,
                         box=None if box is None else tuple(float(v) for v in box),
                         **options)
        self.windows[key] = win
        self._defaults[key] = {"dock": dock, "box": win.box, "visible": win.visible,
                               "collapsed": win.collapsed}
        home = self._home(key, dock) if dock is not None else None
        if home is not None:
            self._put(key, home)
        else:
            if win.box is None:
                win.box = (40.0, 40.0, 320.0, 240.0)
            self.z.append(key)
        entry = (self._saved.get("windows") or {}).get(key)
        if isinstance(entry, dict):
            self._apply_entry(win, entry)
            self._order_tabs()
        return win

    def remove_window(self, key: str) -> bool:
        """Drop a window. Returns whether there was one.

        Its place (docked region and tab, or floating frame) is kept, as for a window
        a restored layout names but that is not added yet: added again, it goes back
        where the user left it (:meth:`remembers`).
        """
        if key not in self.windows:
            return False
        entry = self.state()["windows"].get(key)
        if entry is not None:
            saved = self._saved if isinstance(self._saved, dict) else {}
            saved.setdefault("windows", {})[key] = entry
            region = entry.get("dock")
            if region:
                tabs = saved.setdefault("regions", {}).setdefault(region, {}).setdefault(
                    "tabs", list(self.tabs.get(region, [])))
                if key not in tabs:
                    tabs.append(key)
            self._saved = saved
        self._forget(key)
        self.windows.pop(key, None)
        self._defaults.pop(key, None)
        self.prune_empty()
        return True

    def window(self, key: str) -> Optional[DockWindow]:
        """The window *key*, or ``None`` when there is none."""
        return self.windows.get(key)

    def remembers(self, key: str) -> bool:
        """Whether a place for *key* is known: from a restored layout, or from when it was
        last open (:meth:`remove_window`). A host uses it to choose a first place (docked
        or floating) only for a window the user has never placed."""
        return isinstance((self._saved.get("windows") or {}).get(key), dict)

    def region_of(self, key: str) -> Optional[str]:
        """The region *key* is docked in, or ``None`` when it floats."""
        for name, keys in self.tabs.items():
            if key in keys:
                return name
        return None

    def docked(self, region: str) -> List[str]:
        """The windows docked in *region*, in tab order."""
        return list(self.tabs[region])

    def floating(self) -> List[str]:
        """The floating windows, back to front."""
        return list(self.z)

    def active_tab(self, region: str) -> Optional[str]:
        """The visible tab on top of *region*, or ``None`` when it shows nothing."""
        shown = [k for k in self.tabs[region] if self.windows[k].visible]
        if not shown:
            return None
        chosen = self.selected.get(region)
        return chosen if chosen in shown else shown[0]

    def is_shown(self, key: str) -> bool:
        """Whether *key* is drawn: visible, and on top of its region if docked."""
        win = self.windows.get(key)
        if win is None or not win.visible:
            return False
        region = self.region_of(key)
        if region is None:
            return not win.minimized
        return self.active_tab(region) == key

    def _forget(self, key: str) -> None:
        for name, keys in self.tabs.items():
            if key in keys:
                keys.remove(key)
                if self.selected.get(name) == key:
                    self.selected[name] = keys[0] if keys else None
        if key in self.z:
            self.z.remove(key)

    def _put(self, key: str, region: str, index: Optional[int] = None) -> None:
        self._forget(key)
        keys = self.tabs[region]
        if index is None or index >= len(keys):
            keys.append(key)
        else:
            keys.insert(max(int(index), 0), key)
        if self.selected.get(region) is None:
            self.selected[region] = key

    # ------------------------------------------------------------- actions
    def dock(self, key: str, region: str, index: Optional[int] = None,
             select: bool = True) -> None:
        """Dock *key* in *region* (at tab *index*), shown on top unless *select* is off."""
        if region not in self.regions:
            raise KeyError(f"no region {region!r}")
        win = self.windows[key]
        home = self._home(key, region)
        if home is None:
            # A dock asked into the workspace, with nowhere else declared: it floats.
            if key not in self.z:
                self.undock(key)
            return
        if home != region:
            index = None
        region = home
        self._put(key, region, index)
        win.anchor = None
        win.minimized = False
        if select:
            self.selected[region] = key
        self._dirty = True

    def undock(self, key: str, box: Optional[Rect] = None) -> None:
        """Float *key*, at *box* or where it last floated."""
        win = self.windows[key]
        region = self.region_of(key)
        if box is not None:
            win.box = tuple(float(v) for v in box)
        elif win.box is None:
            win.box = self._undocked_box(region)
        self._forget(key)
        self.z.append(key)
        self.prune_empty()
        self._dirty = True

    def _undocked_box(self, region: Optional[str]) -> Rect:
        bx, by, bw, bh = self.box if self.box[2] > 0 else (0.0, 0.0, 800.0, 600.0)
        rect = self.region_boxes.get(region) if region else None
        # A third of the box across and under half of it down: a floated panel
        # is something to glance at beside the rest, not a second main window.
        w = min(rect[2] if rect else 360.0, max(bw * 0.3, 240.0))
        h = min(rect[3] if rect else 260.0, max(bh * 0.45, 180.0))
        x = rect[0] + 24.0 if rect else bx + 40.0
        y = rect[1] + 24.0 if rect else by + 40.0
        return (x, y, w, h)

    def _known(self, key: str) -> DockWindow:
        """The window *key*; an error that names the windows there are, when it is not one of them."""
        if key not in self.windows:
            raise KeyError(f"no dock window {key!r}; there are: {', '.join(map(str, self.windows)) or 'none'}")
        return self.windows[key]

    def show(self, key: str) -> None:
        """Show the window *key*. Raises ``KeyError`` when there is none."""
        self._known(key).visible = True
        self._dirty = True

    def hide(self, key: str) -> None:
        """Hide the window *key*; its place is kept. Raises ``KeyError`` when there is none."""
        self._known(key).visible = False
        self._dirty = True

    def closable_panels(self, keep: Iterable[str] = ()) -> List[str]:
        """Keys of the shown windows "Close all/other panels" would close.

        Those that are visible, :attr:`~DockWindow.closable` and not
        :attr:`~DockWindow.core`, except the keys in *keep*.
        """
        kept = set(keep)
        return [key for key, win in self.windows.items()
                if win.visible and win.closable and not win.core and key not in kept]

    def close_panels(self, keep: Iterable[str] = ()) -> List[str]:
        """Close every panel :meth:`closable_panels` names; returns their keys.

        Closing is :meth:`hide`, so a host that treats a hidden window as a closed
        one (as an app hosting tools does) sees each close exactly as if its own
        close button had been pressed. :meth:`reset` brings the layout back.
        """
        keys = self.closable_panels(keep)
        for key in keys:
            self.hide(key)
        return keys

    def toggle(self, key: str) -> bool:
        """Show a hidden window (on top) or hide a shown one; returns visibility.

        A docked window that is visible but under another tab is brought to
        the top rather than hidden -- the View menu's toggle is "let me see
        it" as often as "put it away".
        """
        win = self.windows[key]
        if win.visible and self.is_shown(key):
            win.visible = False
            self._dirty = True
        else:
            self.focus(key)
        return win.visible

    def is_visible(self, key: str) -> bool:
        """Whether the window *key* is shown. Raises ``KeyError`` when there is none."""
        win = self.windows.get(key)
        return bool(win is not None and win.visible)

    def focus(self, key: str) -> None:
        """Show *key* and bring it to the front: its tab on top, or raised."""
        win = self.windows[key]
        win.visible = True
        win.collapsed = False
        win.minimized = False
        self.focused = key
        region = self.region_of(key)
        if region is not None:
            self.selected[region] = key
        else:
            self.raise_window(key)
        self._dirty = True

    def tab_rect(self, key: str) -> Optional[Rect]:
        """Where the window *key* can be grabbed or picked, as drawn last frame: its tab in a region's tab strip,
        else its title bar (a lone or floating window), or all of it where it has neither (the only document of a
        :attr:`DockWindow.nested` workspace); ``None`` if it is not drawn. For a guided tour or a test that
        points at "the Positions tab" without knowing how the user arranged the windows."""
        for rects in self._tab_rects.values():
            for k, rect in rects:
                if k == key:
                    return rect
        win = self.windows.get(key)
        if win is not None and win.visible and self._without_strip() == key:
            return win.frame
        frame, content = getattr(win, "frame", None), getattr(win, "content", None)
        if win is None or not win.visible or not frame or not content:
            return None
        return (frame[0], frame[1], frame[2], max(content[1] - frame[1], 1.0))

    def raise_window(self, key: str) -> None:
        """Show the window *key* and bring its tab to the front. Raises ``KeyError`` when there is none."""
        if key in self.z and self.z[-1] != key:
            self.z.remove(key)
            self.z.append(key)

    # ----------------------------------------------------------- workspace
    @property
    def workspace(self) -> Optional[str]:
        """The name of the workspace region (``Region(..., workspace=True)``), ``None`` if none."""
        return next((name for name, region in self.regions.items() if region.workspace), None)

    def workspace_children(self) -> List[str]:
        """The windows of the workspace, in the order they were added: the ``workspace=True``
        windows floating in it (minimized too) and docked in it. Hidden ones are left out."""
        region = self.workspace
        if region is None:
            return []
        docked = set(self.tabs.get(region, []))
        return [key for key, win in self.windows.items()
                if win.visible and win.workspace and (key in self.z or key in docked)]

    def in_workspace(self, key: str) -> bool:
        """Whether *key* is a document of the workspace (added with ``workspace=True``, and the
        layout has a workspace region)."""
        win = self.windows.get(key)
        return win is not None and win.workspace and self.workspace is not None

    def admits(self, key: str, region: Optional[str]) -> bool:
        """Whether *key* may dock in *region*: a workspace window only in the workspace, any
        other window anywhere but the workspace."""
        if region is None or region not in self.regions:
            return False
        if self.workspace is None:
            return True
        return (region == self.workspace) == self.in_workspace(key)

    def _home(self, key: str, region: Optional[str]) -> Optional[str]:
        """Where *key* docks when asked into *region*: *region* when it is admitted, else the
        workspace for a workspace window, else the window's declared dock if admitted, else
        ``None`` (it floats)."""
        if self.admits(key, region):
            return region
        if self.in_workspace(key):
            return self.workspace
        declared = (self._defaults.get(key) or {}).get("dock")
        return declared if self.admits(key, declared) else None

    def _bounds_of(self, win: DockWindow) -> Rect:
        """The box *win* floats in: :meth:`floating_bounds` for a workspace window, the whole
        box for any other."""
        if win.workspace:
            return self.floating_bounds()
        return self.box

    def _workspace_rect(self) -> Optional[Rect]:
        region = self.workspace
        if region is None:
            return None
        rect = self.region_boxes.get(region)
        if rect is None and self.box[2] > 0:
            rect = self.compute_layout(self.box)[0].get(region)
        return rect

    def _without_strip(self) -> Optional[str]:
        """The only docked window of a workspace whose buttons the manager around it draws: it needs
        no tab. ``None`` where there is a tab strip or nothing is docked."""
        if not self._hosted or self.workspace is None:
            return None
        shown = [k for k in self.tabs.get(self.workspace, []) if self.windows[k].visible]
        return shown[0] if len(shown) == 1 else None

    def _tabs_height(self, region: str) -> float:
        """The height of a region's tab strip: a title height for each row its tabs take."""
        return max(self._strip_heights.get(region, 0.0), self._title_h)

    def _strip_height(self, minimized: Optional[bool] = None) -> float:
        if minimized is None:
            minimized = any(self.windows[k].minimized and self.windows[k].visible for k in self.z)
        return self._title_h + 4.0 if minimized else 0.0

    def floating_bounds(self, minimized: Optional[bool] = None) -> Rect:
        """The box floating windows are kept in: the workspace under its tool bar (and under
        its tab strip while it has tabs), above its minimized strip -- or the whole box when
        there is no workspace or :attr:`confine` is off. *minimized* asks as if the strip
        were (``True``) or were not (``False``) shown."""
        rect = self._workspace_rect() if self.confine else None
        if rect is None:
            return self.box
        x, y, w, h = rect
        top = 0.0 if self._hosted else self._title_h
        if (any(self.windows[k].visible for k in self.tabs.get(self.workspace, []))
                and self._without_strip() is None):
            tabs = self._tabs_height(self.workspace)
            top = tabs if self._workspace_joined else top + tabs
        bottom = self._strip_height(minimized)
        return (x, y + top, w, max(h - top - bottom, self._title_h))

    def minimize(self, key: str) -> None:
        """Minimize *key* to the workspace's strip (a docked window is floated first).

        Only a workspace window has a place on the strip; any other is left as it is.
        """
        win = self.windows[key]
        if not self.in_workspace(key):
            return
        if key not in self.z:
            self.undock(key)
        win.minimized = True
        if self.focused == key:
            rest = [k for k in self.workspace_children() if not self.windows[k].minimized]
            self.focused = rest[-1] if rest else None
            if self.focused is not None:
                self.focus(self.focused)
        self._dirty = True

    def tile_workspace(self, keys: Optional[Sequence[str]] = None) -> None:
        """*Tile*: the workspace's windows float in a near-square grid (:func:`tile_grid`).

        No tile is smaller than :data:`MIN_TILE`; when the workspace cannot hold them all, the
        grid is as large as fits and the rest are minimized to the strip, from where a click (or
        *Windows*, or Ctrl+Tab) brings each back in its tile.
        """
        keys = self._workspace_keys(keys)
        if not keys:
            return
        for key in keys:
            if key not in self.z:
                self.undock(key)
        bounds = self.floating_bounds(minimized=False)
        rows, cols = tile_grid(len(keys), bounds[2], bounds[3])
        if rows * cols < len(keys):
            bounds = self.floating_bounds(minimized=True)
            rows, cols = tile_grid(len(keys), bounds[2], bounds[3])
        capacity = rows * cols
        bx, by, bw, bh = bounds
        cw, ch = bw / cols, bh / rows
        for index, key in enumerate(keys):
            slot = index % capacity
            row, col = divmod(slot, cols)
            win = self.windows[key]
            win.box = (bx + col * cw, by + row * ch, cw, ch)
            win.anchor = None
            win.collapsed = False
            win.minimized = index >= capacity
        for key in reversed(keys[:capacity]):
            self.raise_window(key)
        self._dirty = True

    def cascade_workspace(self, keys: Optional[Sequence[str]] = None) -> None:
        """*Cascade*: the workspace's windows float, each a title bar below and right of the last."""
        keys = self._workspace_keys(keys)
        if not keys:
            return
        for key in keys:
            if key not in self.z:
                self.undock(key)
            self.windows[key].minimized = False
        bx, by, bw, bh = self.floating_bounds(minimized=False)
        step = self._title_h + 8.0
        w, h = max(bw * 0.6, 240.0), max(bh * 0.6, 160.0)
        span = max(int(min((bw - w), (bh - h)) // step), 0) + 1
        for index, key in enumerate(keys):
            offset = step * (index % span)
            win = self.windows[key]
            win.box = (bx + offset, by + offset, w, h)
            win.anchor = None
            win.collapsed = False
            self.raise_window(key)
        self._dirty = True

    def tab_workspace(self, keys: Optional[Sequence[str]] = None) -> None:
        """*Tabbed*: every window of the workspace a tab of the workspace region."""
        region = self.workspace
        keys = self._workspace_keys(keys)
        if region is None or not keys:
            return
        front = self.focused if self.focused in keys else keys[0]
        for key in keys:
            if self.region_of(key) != region:
                self.dock(key, region, select=False)
            self.windows[key].minimized = False
        self.selected[region] = front
        self._dirty = True

    def _workspace_keys(self, keys: Optional[Sequence[str]]) -> List[str]:
        """*keys* (default: :meth:`workspace_children`), keeping the workspace windows only."""
        if keys is None:
            return self.workspace_children()
        return [key for key in keys if self.in_workspace(key)]

    def cycle_workspace(self, step: int = 1) -> Optional[str]:
        """Bring the next (``step=-1``: the previous) window of the workspace to the front."""
        keys = self.workspace_children()
        if not keys:
            return None
        index = keys.index(self.focused) if self.focused in keys else (-1 if step > 0 else 0)
        key = keys[(index + (1 if step > 0 else -1)) % len(keys)]
        self.focus(key)
        return key

    def handle_key(self, key: int, modifiers: int = 0) -> bool:
        """A host's key hook: Escape closes an open dock or workspace menu; Ctrl+Tab and
        Ctrl+Shift+Tab cycle the workspace's windows.

        Returns whether the key was taken. :meth:`draw` reads the same keys from the frame's
        input, for a host that passes keys on without asking first. A host that routes keys to
        the focused panel's own app (a nested surface) must ask here first: the menu is drawn in
        the docks' frame, so an Escape delivered only to the panel never reaches it.
        """
        from .events import CONTROL_MODIFIER, SHIFT_MODIFIER
        from .keys import KEY_ESCAPE, KEY_TAB

        if int(key) == KEY_ESCAPE and self._menus_shown:
            self._escape_pending = True
            return True
        if int(key) != KEY_TAB or not int(modifiers) & CONTROL_MODIFIER:
            return False
        if self.workspace is None:
            return False
        return self.cycle_workspace(-1 if int(modifiers) & SHIFT_MODIFIER else 1) is not None

    def set_ratio(self, split: str, ratio: float) -> None:
        """The share of the first side of the *split*, kept between 0.02 and 0.98. Raises ``KeyError`` when
        there is no such split.
        """
        if split not in self.splits:
            raise KeyError(f"no split {split!r}; there are: {', '.join(map(str, self.splits)) or 'none'}")
        self.splits[split].ratio = min(max(float(ratio), 0.02), 0.98)
        self._dirty = True

    def extra(self, key: str, default: Any = None) -> Any:
        """The application's layout value *key* (:meth:`set_extra`), or *default*."""
        return self.extras.get(key, default)

    def set_extra(self, key: str, value: Any) -> None:
        """Keep a JSON-able layout value of the application's own -- where the
        user dragged a splitter inside a window, say -- with the layout.

        It is saved with the rest (:meth:`state`, the store) when it changes,
        restored by :meth:`restore` and forgotten by :meth:`reset`, so the
        application reads it back with :meth:`extra` and falls back to its
        default.
        """
        if self.extras.get(key, _MISSING) != value:
            self.extras[key] = value
            self._dirty = True

    # --------------------------------------------------------------- state
    def state(self) -> dict:
        """The whole layout as a JSON-able dict (see :meth:`restore`)."""
        windows: Dict[str, dict] = {}
        for key, entry in (self._saved.get("windows") or {}).items():
            if key not in self.windows and isinstance(entry, dict):
                windows[key] = dict(entry)   # a window not added this run keeps its place
        for key, win in self.windows.items():
            windows[key] = {
                "dock": self.region_of(key),
                "box": None if win.box is None else [round(float(v), 2) for v in win.box],
                "visible": bool(win.visible),
                "collapsed": bool(win.collapsed),
                "minimized": bool(win.minimized),
                "anchor": win.anchor,
            }
        regions = {}
        for name in self.regions:
            tabs = list(self.tabs[name])
            for key, entry in windows.items():
                if key not in self.windows and entry.get("dock") == name:
                    saved = ((self._saved.get("regions") or {}).get(name) or {}).get("tabs") or []
                    at = saved.index(key) if key in saved else len(tabs)
                    tabs.insert(min(at, len(tabs)), key)
            regions[name] = {"tabs": tabs, "selected": self.selected.get(name)}
        return {
            "version": 1,
            "layout": self._serialize_node(self.layout),
            "splits": {name: round(float(s.ratio), 4) for name, s in self.splits.items()},
            "regions": regions,
            "windows": windows,
            "z": [k for k in self.z],
            "extras": dict(self.extras),
        }

    def to_json(self) -> str:
        """The layout as text, for :meth:`restore`."""
        return json.dumps(self.state(), indent=2, sort_keys=True)

    def restore(self, state: Optional[dict]) -> None:
        """Put the layout of :meth:`state` back.

        Windows it names that are not added yet get their place when they
        are (:meth:`add_window`); windows it does not name keep theirs;
        regions and splits it names that no longer exist are ignored.
        """
        if not isinstance(state, dict):
            return
        if self._dirty or any(
                state.get(key) for key in ("layout", "splits", "regions", "windows", "z", "extras")):
            self._default_layout_locked = True
        self._saved = state = sound_state(state)
        if "layout" in state and isinstance(state["layout"], dict):
            declared = {name for name, region in self.regions.items() if region.workspace}
            before = self.layout
            try:
                new_layout = self._deserialize_node(state["layout"])
                if new_layout is not None:
                    self.layout = new_layout
                    self._reindex()
            except (TypeError, ValueError, KeyError, AttributeError) as error:
                logger.warning("the saved dock layout cannot be read (%s); the default one is used", error)
                new_layout, self.layout = None, before
                self._reindex()
            if new_layout is not None:
                # A layout saved before the application declared its workspace still gets it.
                for name in declared:
                    if name in self.regions:
                        self.regions[name].workspace = True
                self._rehome_orphans()
        for name, ratio in (state.get("splits") or {}).items():
            if name in self.splits:
                try:
                    self.set_ratio(name, float(ratio))
                except (TypeError, ValueError):
                    pass
        for key, entry in (state.get("windows") or {}).items():
            win = self.windows.get(key)
            if win is not None and isinstance(entry, dict):
                self._apply_entry(win, entry)
        self._order_tabs()
        for name, entry in (state.get("regions") or {}).items():
            if name in self.regions and isinstance(entry, dict):
                chosen = entry.get("selected")
                if chosen in self.tabs[name]:
                    self.selected[name] = chosen
        z = [k for k in (state.get("z") or []) if k in self.z]
        self.z = z + [k for k in self.z if k not in z]
        extras = state.get("extras")
        if isinstance(extras, dict):
            self.extras = dict(extras)
        self._dirty = False

    def _rehome_orphans(self) -> None:
        """Windows docked in a region the restored layout no longer has go to its first region.

        A layout saved by an earlier version of an app (other region names) would otherwise leave them docked
        where nothing is drawn: present, visible, and never on screen.
        """
        home = next(iter(self.regions), None)
        for name in [n for n in self.tabs if n not in self.regions]:
            keys = self.tabs.pop(name)
            self.selected.pop(name, None)
            if home is not None:
                for key in keys:
                    self._put(key, home)

    @classmethod
    def from_json(cls, text: str, layout: Optional[Node] = None, **kwargs) -> "DockManager":
        """A manager over *layout* with the state *text* (windows re-added later)."""
        manager = cls(layout, **kwargs)
        manager.restore(json.loads(text))
        return manager

    def _apply_entry(self, win: DockWindow, entry: dict) -> None:
        dirty = self._dirty
        try:
            self._apply(win, entry)
        finally:
            self._dirty = dirty

    def _apply(self, win: DockWindow, entry: dict) -> None:
        box = entry.get("box")
        if isinstance(box, (list, tuple)) and len(box) == 4:
            try:
                win.box = tuple(float(v) for v in box)
            except (TypeError, ValueError):
                pass
        if "visible" in entry:
            win.visible = bool(entry["visible"])
        if "collapsed" in entry:
            win.collapsed = bool(entry["collapsed"])
        if "minimized" in entry:
            win.minimized = bool(entry["minimized"])
        if "anchor" in entry:
            win.anchor = str(entry["anchor"]) if entry["anchor"] else None
        if "dock" in entry:
            region = entry.get("dock")
            if region in self.regions:
                # A layout saved before the window's place was ruled (a tool docked in the
                # workspace) puts it where the rule allows.
                home = self._home(win.key, region)
                if home is None:
                    if self.region_of(win.key) is not None:
                        self.undock(win.key)
                elif self.region_of(win.key) != home:
                    self._put(win.key, home)
            elif region is None and self.region_of(win.key) is not None:
                self.undock(win.key)

    def _order_tabs(self) -> None:
        """Tabs in the order the saved layout lists them."""
        for name, entry in (self._saved.get("regions") or {}).items():
            if name not in self.tabs or not isinstance(entry, dict):
                continue
            order = [k for k in (entry.get("tabs") or []) if isinstance(k, str)]
            rank = {k: i for i, k in enumerate(order)}
            self.tabs[name].sort(key=lambda k: rank.get(k, len(rank)))
            chosen = entry.get("selected")
            if chosen in self.tabs[name]:
                self.selected[name] = chosen

    def load(self) -> bool:
        """Restore the layout from :attr:`store`; whether there was one."""
        if self.store is None:
            return False
        data = self.store.load()
        if not data:
            return False
        self.restore(data)
        return True

    def save(self) -> bool:
        """Write the layout to :attr:`store`."""
        return self.store.save(self.state()) if self.store is not None else False

    def reset(self) -> None:
        """Put every window and split back as the application declared them.

        The escape hatch for a layout that has gone wrong, and it forgets the
        stored layout too: restoring this session without clearing the store
        would bring the bad layout back on the next run.
        """
        self._saved = {}
        self.extras = {}
        if hasattr(self, "_initial_layout") and self._initial_layout is not None:
            self.layout = self._deserialize_node(self._serialize_node(self._initial_layout))
            self._reindex()
        for name, ratio in self._default_ratios.items():
            if name in self.splits:
                self.splits[name].ratio = ratio
        for name in self.tabs:
            self.tabs[name] = []
            self.selected[name] = None
        self.z = []
        for key, win in self.windows.items():
            default = self._defaults.get(key) or {}
            win.visible = bool(default.get("visible", True))
            win.collapsed = bool(default.get("collapsed", False))
            win.minimized = False
            win.anchor = None
            win.box = default.get("box")
            if default.get("dock"):
                self._put(key, default["dock"])
            else:
                if win.box is None:
                    win.box = (40.0, 40.0, 320.0, 240.0)
                self.z.append(key)
        if self.store is not None:
            self.store.clear()
        self._dirty = False

    def _changed(self) -> None:
        """The layout changed: written (and announced) at the end of the frame."""
        self._dirty = True

    def flush(self) -> bool:
        """Write a changed layout to the store and tell ``on_change``, now.

        :meth:`draw` calls it at the end of every frame, so a change is saved
        once however many steps made it. Returns whether there was one.
        """
        if not self._dirty:
            return False
        self._default_layout_locked = True
        self._dirty = False
        if self.store is not None:
            self.save()
        if self.on_change is not None:
            try:
                self.on_change(self)
            except Exception:  # noqa: BLE001 - a listener must not break the frame
                logger.exception("emtk.docking: on_change failed")
        return True

    # -------------------------------------------------------------- layout
    def _present(self, node: Node, force: Optional[str] = None) -> bool:
        if isinstance(node, Region):
            return (node.keep or node.workspace or node.name == force
                    or any(self.windows[k].visible for k in self.tabs[node.name]))
        return self._present(node.first, force) or self._present(node.second, force)

    def compute_layout(self, box: Rect, force: Optional[str] = None
                       ) -> Tuple[Dict[str, Rect], List[Tuple[Split, Rect, Rect]]]:
        """Region boxes and splitter bars for *box*.

        Returns ``({region: rect}, [(split, split_rect, bar_rect)])`` for the
        regions with something to show (and *force*, laid out as if it had).
        """
        boxes: Dict[str, Rect] = {}
        bars: List[Tuple[Split, Rect, Rect]] = []

        def walk(node: Node, rect: Rect) -> None:
            if isinstance(node, Region):
                boxes[node.name] = rect
                return
            a = self._present(node.first, force)
            b = self._present(node.second, force)
            if a and b:
                x, y, w, h = rect
                gap = _style.METRICS["dock_gap"]
                span = (w if node.axis == "h" else h) - gap
                low = min(node.min_size, span / 2.0)
                cut = round(min(max(span * node.ratio, low), span - low))
                if node.axis == "h":
                    one, two = (x, y, cut, h), (x + cut + gap, y, span - cut, h)
                    bar = (x + cut, y, gap, h)
                else:
                    one, two = (x, y, w, cut), (x, y + cut + gap, w, span - cut)
                    bar = (x, y + cut, w, gap)
                bars.append((node, rect, bar))
                walk(node.first, one)
                walk(node.second, two)
            elif a:
                walk(node.first, rect)
            elif b:
                walk(node.second, rect)

        if self._present(self.layout, force):
            walk(self.layout, tuple(float(v) for v in box))
        return boxes, bars

    def drop_targets(self) -> Dict[str, Tuple[Rect, Rect, Rect]]:
        """``{region: (preview, pad, strip)}`` for a window dragged now.

        *preview* is the box the window would fill -- the region's box, or,
        for an empty region, the box it would get once something is in it.
        *pad* is the target in its middle and *strip* its tab strip.
        """
        targets = {}
        for name in self.regions:
            rect = self.region_boxes.get(name)
            if rect is None:
                rect = self.compute_layout(self.box, force=name)[0].get(name)
            if rect is None:
                continue
            x, y, w, h = rect
            side = min(max(min(w, h) * PAD_FRACTION, PAD_MIN), PAD_MAX, min(w, h))
            btn = min(side * 0.65, 32.0)
            pad = (x + (w - btn) / 2.0, y + (h - btn) / 2.0, btn, btn)
            inner = self._inner_boxes.get(name, rect)
            strip = (inner[0], inner[1], inner[2], self._tabs_height(name))
            targets[name] = (rect, pad, strip)
        return targets

    def _all_target_specs(self) -> dict:
        buttons = []
        zones = []
        for name in self.regions:
            rect = self.region_boxes.get(name)
            if rect is None:
                rect = self.compute_layout(self.box, force=name)[0].get(name)
            if rect is None:
                continue
            rx, ry, rw, rh = rect
            if rw < 30.0 or rh < 30.0:
                continue

            side = min(max(min(rw, rh) * PAD_FRACTION, PAD_MIN), PAD_MAX, min(rw, rh))
            btn = min(side * 0.65, 32.0)
            gap = 3.0

            cx = rx + (rw - btn) / 2.0
            cy = ry + (rh - btn) / 2.0

            # Buttons: center, left, right, top, bottom
            c_pad = (cx, cy, btn, btn)
            buttons.append((name, c_pad, rect))

            l_pad = (cx - btn - gap, cy, btn, btn)
            r_pad = (cx + btn + gap, cy, btn, btn)
            t_pad = (cx, cy - btn - gap, btn, btn)
            b_pad = (cx, cy + btn + gap, btn, btn)

            buttons.append((f"{name}:left", l_pad, (rx, ry, rw * 0.5, rh)))
            buttons.append((f"{name}:right", r_pad, (rx + rw * 0.5, ry, rw * 0.5, rh)))
            buttons.append((f"{name}:top", t_pad, (rx, ry, rw, rh * 0.5)))
            buttons.append((f"{name}:bottom", b_pad, (rx, ry + rh * 0.5, rw, rh * 0.5)))

            # Edge zones (thin 14px strip along edges)
            edge = 14.0
            th = self._title_h

            if rw > 60.0 and rh > 60.0:
                zones.append((f"{name}:left", (rx, ry + th, edge, max(rh - th, 1.0)), (rx, ry, rw * 0.5, rh)))
                zones.append((f"{name}:right", (rx + rw - edge, ry + th, edge, max(rh - th, 1.0)), (rx + rw * 0.5, ry, rw * 0.5, rh)))
                zones.append((f"{name}:top", (rx + edge, ry + th, max(rw - 2 * edge, 1.0), edge), (rx, ry, rw, rh * 0.5)))
                zones.append((f"{name}:bottom", (rx + edge, ry + rh - edge, max(rw - 2 * edge, 1.0), edge), (rx, ry + rh * 0.5, rw, rh * 0.5)))

        return {"buttons": buttons, "zones": zones}

    def get_target_preview(self, target: Optional[str]) -> Optional[Rect]:
        """The bounding rectangle a window would fill if dropped on *target*."""
        if not target:
            return None
        if target.startswith("root:"):
            zone = target[5:]
            bx, by, bw, bh = self.box
            if zone == "left":
                return (bx, by, bw * 0.3, bh)
            elif zone == "right":
                return (bx + bw * 0.7, by, bw * 0.3, bh)
            elif zone == "top":
                return (bx, by, bw, bh * 0.3)
            elif zone == "bottom":
                return (bx, by + bh * 0.7, bw, bh * 0.3)
            return None

        if ":" in target:
            region_name, zone = target.split(":", 1)
        else:
            region_name, zone = target, "center"

        rect = self.region_boxes.get(region_name)
        if rect is None:
            rect = self.compute_layout(self.box, force=region_name)[0].get(region_name)
        if rect is None:
            return None

        rx, ry, rw, rh = rect
        if zone == "center":
            return rect
        elif zone == "left":
            return (rx, ry, rw * 0.5, rh)
        elif zone == "right":
            return (rx + rw * 0.5, ry, rw * 0.5, rh)
        elif zone == "top":
            return (rx, ry, rw, rh * 0.5)
        elif zone == "bottom":
            return (rx, ry + rh * 0.5, rw, rh * 0.5)
        return rect

    def target_admits(self, key: Optional[str], target: str) -> bool:
        """Whether a drop of *key* on *target* is allowed: a workspace window only into the
        workspace (as its tab), any other window anywhere but into the workspace -- beside it
        (a split of it) is a dock of its own."""
        if key is None or key not in self.windows or self.workspace is None:
            return True
        if target.startswith("root:"):
            return not self.in_workspace(key)
        region, _, zone = target.partition(":")
        zone = zone or "center"
        if self.in_workspace(key):
            return region == self.workspace and zone == "center"
        return region != self.workspace or zone != "center"

    def target_at(self, px: float, py: float, key: Optional[str] = None) -> Optional[str]:
        """The drop target under ``(px, py)`` for window *key* (any window: ``None``), or ``None``."""
        drop_specs = self._all_target_specs()
        for target_id, pad_rect, _preview in drop_specs.get("buttons", []):
            if _hit(px, py, pad_rect) and self.target_admits(key, target_id):
                return target_id

        for r_name, (_rect, _pad, strip) in self.drop_targets().items():
            if _hit(px, py, strip) and self.target_admits(key, r_name):
                return r_name

        return None

    def _floating_frame(self, win: DockWindow) -> Rect:
        """The frame a floating window is drawn at: its box, kept inside its bounds (:meth:`_bounds_of`)."""
        bx, by, bw, bh = self._bounds_of(win)
        x, y, w, h = win.box if win.box is not None else (bx + 40.0, by + 40.0, 320.0, 240.0)
        mw, mh = win.min_size
        w = min(max(w, mw), max(bw, mw))
        h = min(max(h, mh, self._title_h), max(bh, self._title_h))
        fh = self._title_h if win.collapsed else h
        x = min(max(x, bx), max(bx + bw - w, bx))
        y = min(max(y, by), max(by + bh - self._title_h, by))
        return (x, y, w, fh)

    def _follow_box(self, box: Rect) -> None:
        """Anchored windows follow their edge; every floating window stays reachable."""
        self.box = tuple(float(v) for v in box)
        old = self._last_bounds
        workspace_bounds = self.floating_bounds()
        self._last_bounds = (workspace_bounds, self.box)
        for key in self.z:
            win = self.windows[key]
            if win.box is None:
                continue
            kind = 0 if win.workspace else 1
            bx, by, bw, bh = self._last_bounds[kind]
            moved = old is not None and old[kind] != self._last_bounds[kind]
            x, y, w, h = win.box
            if moved and win.anchor:
                fw, fh = self._floating_frame(win)[2:]
                x, y = anchored_position(win.anchor, x, y, fw, fh, bx + bw, by + bh,
                                         top=by, left=bx)
                win.box = (x, y, w, h)
            fx, fy, _fw, fh = self._floating_frame(win)
            if moved:
                # A drag may leave a window hanging below the edge by its title bar; when
                # the bounds themselves change (the host shrank, a dock grew) the whole
                # frame is pulled back inside, so no window ends up with only its title
                # showing because of a resize the user did not aim at it.
                fy = min(fy, max(by + bh - fh, by))
            win.box = (fx, fy, w, h)

    def _frames(self, keys: Iterable[str]) -> Dict[str, Rect]:
        return {k: self._floating_frame(self.windows[k]) for k in keys
                if self.windows[k].visible and not self.windows[k].minimized}

    # --------------------------------------------------------------- drags
    def _begin_move(self, ctx, key: str, px: float, py: float, item_id, alone: bool) -> None:
        movable = [k for k in self.z if self.windows[k].movable]
        frames = self._frames(movable)
        frames.setdefault(key, self._floating_frame(self.windows[key]))
        self._drag = {"kind": "move", "key": key, "id": item_id,
                      "drag": WindowDrag.start(key, px, py, frames, alone=alone),
                      "moved": False}
        ctx.set_active_id(item_id)

    def _update_drag(self, ctx) -> None:
        drag = self._drag
        if drag is None:
            return
        io = ctx.io
        px, py = io.mouse_pos
        if not io.mouse_down[0]:
            self._finish_drag(ctx, px, py)
            return
        kind = drag["kind"]
        if kind == "tab":
            self._drag_tab(ctx, drag, px, py)
            drag = self._drag
            kind = drag["kind"]
        if kind == "move":
            self._drag_move(drag, px, py)
        elif kind == "resize":
            self._drag_resize(drag, px, py)
        elif kind == "split":
            split, rect = drag["split"], drag["rect"]
            x, y, w, h = rect
            span = (w if split.axis == "h" else h) - _style.METRICS["dock_gap"]
            if span > 0:
                at = (px - x if split.axis == "h" else py - y) - drag["grab"]
                low = min(split.min_size, span / 2.0)
                split.ratio = min(max(at, low), span - low) / span

    def _drag_resize(self, drag: dict, px: float, py: float) -> None:
        """Move the dragged edges of a floating window (:func:`resize_frame`)."""
        win = self.windows.get(drag["key"])
        if win is None or win.box is None:
            return
        ox, oy, x, y, w, h = drag["origin"]
        folded = win.collapsed
        bounds = self._bounds_of(win)
        others = [frame for key, frame in self._frames(
            k for k in self.z if k != win.key and self.windows[k].workspace == win.workspace).items()]
        min_h = max(win.min_size[1], self._title_h)
        nx, ny, nw, nh = resize_frame(drag["zone"], (x, y, w, h), px - ox, py - oy,
                                      (win.min_size[0], min_h), bounds, others,
                                      snap=SNAP_DISTANCE if self.snapping else 0.0)
        # A folded window keeps its unfolded height, restored exactly when it unfolds.
        win.box = (nx, ny if not folded else y, nw, h if folded else nh)
        frame = (nx, win.box[1], nw, self._title_h if folded else nh)
        win.anchor = anchor_of(frame, bounds)

    def _drag_move(self, drag: dict, px: float, py: float) -> None:
        key = drag["key"]
        win = self.windows.get(key)
        if win is None or key not in self.z:
            self._drag = None
            return
        drag["moved"] = True
        mover: WindowDrag = drag["drag"]
        target = self.target_at(px, py, key) if win.dockable else None
        self.drop_target = target
        frame = self._floating_frame(win)
        others = [k for k in self.z if k != key]
        step = mover.move(px, py, (frame[2], frame[3]), self._frames(others),
                          bounds=self._bounds_of(win),
                          snapping=self.snapping and target is None)
        _x, _y, w, h = win.box
        win.box = (step.x, step.y, w, h)
        win.anchor = step.anchor
        self._hint_edges = step.edges
        self._hint_keys = set(step.stuck)
        for other, (ox, oy) in step.followers.items():
            follower = self.windows.get(other)
            if follower is None or follower.box is None:
                continue
            follower.box = (ox, oy, follower.box[2], follower.box[3])
            follower.anchor = None
        for other in [key, *step.followers]:
            follower = self.windows.get(other)
            if follower is not None and follower.box is not None:
                fx, fy = self._floating_frame(follower)[:2]
                follower.box = (fx, fy, follower.box[2], follower.box[3])

    def _drag_tab(self, ctx, drag: dict, px: float, py: float) -> None:
        region, key = drag["region"], drag["key"]
        rect = self._inner_boxes.get(region, self.region_boxes.get(region))
        win = self.windows.get(key)
        if rect is None or win is None or key not in self.tabs.get(region, []):
            self._drag = None
            return
        x, y, w, _h = rect
        sx, sy = drag["start"]
        off_strip = (py < y - UNDOCK_DISTANCE
                     or py > y + self._tabs_height(region) + UNDOCK_DISTANCE
                     or px < x - UNDOCK_DISTANCE or px > x + w + UNDOCK_DISTANCE)
        if off_strip and win.movable:
            # Off the strip: the tab comes away as a floating window under
            # the pointer, and the same press goes on as a floating drag.
            if win.box is None:
                win.box = self._undocked_box(region)
            bw, bh = win.box[2], win.box[3]
            grab_x = min(max(drag["grab_x"], 24.0), max(bw - 48.0, 24.0))
            grab_y = self._title_h / 2.0
            win.box = (px - grab_x, py - grab_y, bw, bh)
            win.collapsed = False
            self._forget(key)
            self.z.append(key)
            self._drag = {"kind": "move", "key": key, "id": drag["id"],
                          "drag": WindowDrag(key, (grab_x, grab_y)), "moved": True}
            return
        if abs(px - sx) < 4.0:
            return
        # Along the strip: reorder.
        keys = self.tabs[region]
        rects = self._tab_rects.get(region) or []
        slot = _slot_at(rects, px, py)
        current = keys.index(key)
        if slot > current:
            slot -= 1
        if slot != current:
            keys.remove(key)
            keys.insert(min(slot, len(keys)), key)

    def _apply_drop(self, key: str, target: str, px: float, py: float) -> None:
        if target.startswith("root:"):
            zone = target[5:]
            new_r = self.split_root(zone)
            self.dock(key, new_r)
            return

        if ":" in target:
            region_name, zone = target.split(":", 1)
        else:
            region_name, zone = target, "center"

        if zone == "center":
            index = None
            strip = self.drop_targets().get(region_name, (None, None, None))[2]
            if strip and _hit(px, py, strip):
                rects = self._tab_rects.get(region_name) or []
                index = _slot_at(rects, px, py) if rects else None
            self.dock(key, region_name, index)
        elif zone in ("left", "right", "top", "bottom"):
            new_r = self.split_region(region_name, zone)
            self.dock(key, new_r)

    def _finish_drag(self, ctx, px: float, py: float) -> None:
        drag, self._drag = self._drag, None
        if ctx.active_id == drag.get("id"):
            ctx.clear_active_id()
        target, self.drop_target = self.drop_target, None
        self._hint_edges, self._hint_keys = (), set()
        kind = drag["kind"]
        if kind == "move" and drag.get("moved"):
            key = drag["key"]
            if target is not None and key in self.windows and self.windows[key].dockable:
                self._apply_drop(key, target, px, py)
            self.prune_empty()
            self._changed()
        elif kind in ("resize", "split", "tab"):
            self._changed()

    # ------------------------------------------------------------- drawing
    def _id(self, *parts) -> tuple:
        return ("##emtk.docking", self.name, *parts)

    def draw(self, box: Rect) -> None:
        """Draw every window and region into *box*, and handle their input.

        Call once per frame inside :func:`emtk.frame` (inside another window
        is fine). The windows' ``draw`` callbacks run from here.
        """
        ctx = _core.get_current_context()
        self._default_layout_locked = True
        io = ctx.io
        # The windows submitted before this call -- the application's own,
        # under the docks -- and so the ones the docks must hit-test in front of.
        before = {id(w) for w in ctx.windows if w.active}
        self._title_h = float(ctx.p.line_height() + ctx.style.frame_padding[1] * 2.0)
        self.box = tuple(float(v) for v in box)
        self.region_boxes, self.splitters = self.compute_layout(self.box)
        self._follow_box(box)
        self._update_drag(ctx)
        from .keys import KEY_TAB

        if io.key == KEY_TAB and io.key_ctrl and self.workspace is not None:
            # Ctrl+Tab, from a host that passes keys on without asking :meth:`handle_key` first.
            self.cycle_workspace(-1 if io.key_shift else 1)
        # A press on a floating window brings it to the front.
        if (io.mouse_clicked[0] or io.mouse_clicked[1]) and ctx.hovered_window is not None:
            name = ctx.hovered_window.name
            prefix = f"##{self.name}.win."
            if name.startswith(prefix) and name[len(prefix):] in self.z:
                self.raise_window(name[len(prefix):])
        if io.mouse_clicked[0] or io.mouse_clicked[1]:
            self._focus_pressed(ctx)
        self.region_boxes, self.splitters = self.compute_layout(self.box)
        submitted: List[str] = []

        if self.maximized is not None and not (
            self.maximized in self.windows and self.windows[self.maximized].visible
        ):
            self.maximized = None  # closed or gone: the layout comes back
        if self.maximized is not None:
            name = f"##{self.name}.max"
            ctx.begin(name, self.box)
            submitted.append(name)
            self._draw_maximized(ctx, self.windows[self.maximized], self.box)
            ctx.end()
            for key, win in self.windows.items():
                if key != self.maximized:
                    win.frame = win.content = None
            self._finish_draw(ctx, submitted, before)
            return

        area = f"##{self.name}.area"
        ctx.begin(area, self.box, WindowFlags.NO_BACKGROUND)
        submitted.append(area)
        if self.region_boxes and _style.METRICS["area_rounding"] > 0.0:
            ctx.p.fill_rect(*self.box, _style.AREA_GAP)
        if not self.region_boxes and not any(win.visible for win in self.windows.values()):
            if self._mouse_item(ctx, self.box, self._id("empty", self.name)) and io.mouse_clicked[1]:
                self._open_context(ctx, "empty", None)
        ctx.end()

        workspace = self.workspace
        for region, rect in self.region_boxes.items():
            name = f"##{self.name}.region.{region}"
            with _docked_look(ctx.style):
                ctx.begin(name, rect)
            submitted.append(name)
            if region == workspace:
                self._draw_workspace(ctx, region, rect)
            else:
                self._inner_boxes[region] = rect
                self._draw_region(ctx, region, rect)
            ctx.end()
        self._draw_splitters(ctx, submitted)

        shown = [k for k in self.z if self.windows[k].visible and not self.windows[k].minimized]
        front = shown[-1] if shown else None
        for key in list(self.z):
            win = self.windows[key]
            if not win.visible or win.minimized:
                win.frame = win.content = None
                continue
            name = f"##{self.name}.win.{key}"
            frame = self._floating_frame(win)
            ctx.begin(name, frame)
            submitted.append(name)
            self._draw_floating(ctx, win, frame, key == front)
            ctx.end()

        overlay = f"##{self.name}.overlay"
        ctx.begin(overlay, self.box, WindowFlags.NO_BACKGROUND, no_mouse_inputs=True)
        submitted.append(overlay)
        self._draw_overlay(ctx)
        ctx.end()
        self._finish_draw(ctx, submitted, before)

    def _finish_draw(self, ctx, submitted: List[str], before: set) -> None:
        """The end of :meth:`draw`: the context menus, the display order, the layout saved."""
        shown, self._menus_shown = self._menus_shown, set()
        for scope in list(self._context_targets):
            self._draw_context(ctx, scope)
        if shown:
            self._escape_pending = False
        self._sync_order(ctx, submitted, before)
        if self._drag is None:
            self.flush()

    def toggle_maximized(self, key: Optional[str] = None) -> None:
        """Show window *key* over the whole dock area, or bring the layout back.

        A double click on a tab does this; so do the maximized window's Restore button and a
        double click on its title. The layout is left as it was underneath.
        """
        self.maximized = None if key is None or self.maximized == key else key
        if self.maximized is not None:
            self.focused = key
        self._changed()

    def _draw_maximized(self, ctx, win: DockWindow, box: Rect) -> None:
        """*win* over the whole dock area: its title, a Restore button and its content."""
        from .i18n import tr

        io = ctx.io
        draw = ctx.draw
        style = ctx.style
        x, y, w, h = box
        th = self._title_h
        accent = resolve(win.accent, style)
        fill, ink = self._tab_colours(style, accent, True, False)
        boxes.fill(ctx.p, x, y, w, th, fill, ctx.style.window_rounding, boxes.TOP)
        caption = tr("Restore", domain="emtk")
        bw = ctx.p.text_width(caption) + (style.frame_padding[0] + 4.0) * 2.0
        button = (x + w - bw - 2.0, y + 1.0, bw, th - 2.0)
        draw.add_rect_filled((button[0], button[1]), (button[0] + button[2], button[1] + button[3]),
                             style.color(_core.Col.BUTTON), boxes.corner(2.0))
        if self._button(ctx, button, self._id("restore", win.key), caption,
                        tooltip=tr("Bring the other panels back (or double-click the title).",
                                   domain="emtk")):
            self.toggle_maximized(None)
        right = button[0] - 2.0
        hosting = win.nested is not None and win.nested._can_be_hosted(ctx, th, w)
        if hosting:
            right = win.nested._draw_workspace_buttons(ctx, right, y)
        title_rect = (x, y, max(right - x, 0.0), th)
        item = self._id("max_title", win.key)
        hovered = self._mouse_item(ctx, title_rect, item)
        if hovered:
            ctx.set_tooltip(tr("Double-click to bring the other panels back.", domain="emtk"))
            if io.mouse_double_clicked[0]:
                self.toggle_maximized(None)
        text_h = ctx.p.line_height()
        ctx.p.push_clip(*title_rect)
        draw.add_text((x + style.frame_padding[0] + 2.0, y + (th - text_h) / 2.0), ink, tr(win.title))
        ctx.p.pop_clip()
        win.frame = box
        self._draw_content(ctx, win, (x, y + th, w, max(h - th, 1.0)), hosting)

    def _focus_pressed(self, ctx) -> None:
        """A press lands in a floating window or in a docked region: that window becomes :attr:`focused`."""
        hovered = ctx.hovered_window
        prefix = f"##{self.name}.win."
        if hovered is not None and hovered.name.startswith(prefix):
            key = hovered.name[len(prefix):]
            if key in self.windows:
                self.focused = key
                return
        px, py = ctx.io.mouse_pos
        for region, (x, y, w, h) in self.region_boxes.items():
            if x <= px < x + w and y <= py < y + h:
                top = self.active_tab(region)
                if top is not None:
                    self.focused = top
                return

    def _sync_order(self, ctx, names: List[str], before: set) -> None:
        """Put this manager's windows in :mod:`emtk.im`'s display list in drawing order.

        The list is what hit-testing walks, so it must say what the screen
        says: a raised window is drawn last *and* hit first. The manager's
        windows go right after those submitted before it (*before*, ids) and
        ahead of everything else -- a dialog the application draws after the
        docks is in front of them however early it was first opened. The windows of a
        :attr:`DockWindow.nested` manager follow the one they are drawn in, so that a
        window that floats here is in front of them.
        """
        hosts = {self._window_name(key): win.nested for key, win in self.windows.items()
                 if win.nested is not None and win.frame is not None}
        names = [each for name in names
                 for each in (name, *(hosts[name]._drawn if name in hosts else ()))]
        self._drawn = names
        wanted = set(names)
        by_name = {w.name: w for w in ctx.windows if w.name in wanted}
        mine = [by_name[n] for n in names if n in by_name]
        earlier = [w for w in ctx.windows if w.name not in wanted and id(w) in before]
        later = [w for w in ctx.windows if w.name not in wanted and id(w) not in before]
        ctx.windows[:] = earlier + mine + later

    def _window_name(self, key: str) -> str:
        """The name of the :mod:`emtk.im` window that *key* is drawn in."""
        if self.maximized == key:
            return f"##{self.name}.max"
        region = self.region_of(key)
        return f"##{self.name}.region.{region}" if region is not None else f"##{self.name}.win.{key}"

    @staticmethod
    def _mouse_item(ctx, rect: Rect, item) -> bool:
        """``item_add`` for a part that only the mouse uses."""
        with _core._mouse_only(ctx):
            return ctx.item_add(rect, item)

    def _draw_splitters(self, ctx, submitted: List[str]) -> None:
        """The bars between the regions, each in a window of its own over the edges of its regions:
        a bar as narrow as the theme draws it is taken from beside it too."""
        io = ctx.io
        for split, rect, bar in self.splitters:
            item = self._id("split", split.name)
            x, y, w, h = bar
            reach = (x - SPLITTER_REACH, y, w + 2.0 * SPLITTER_REACH, h) if split.axis == "h" else \
                (x, y - SPLITTER_REACH, w, h + 2.0 * SPLITTER_REACH)
            name = f"##{self.name}.bar.{split.name}"
            with _docked_look(ctx.style):
                ctx.begin(name, reach, WindowFlags.NO_BACKGROUND)
            submitted.append(name)
            hovered = self._mouse_item(ctx, reach, item)
            if hovered and io.mouse_clicked[0] and self._drag is None:
                x, y = rect[0], rect[1]
                grab = (io.mouse_pos[0] - bar[0]) if split.axis == "h" else (io.mouse_pos[1] - bar[1])
                self._drag = {"kind": "split", "split": split, "rect": rect,
                              "grab": grab, "id": item}
                ctx.set_active_id(item)
            active = self._drag is not None and self._drag.get("id") == item
            if hovered or active:
                colour = ctx.style.color(_core.Col.SEPARATOR_ACTIVE if active
                                         else _core.Col.SEPARATOR_HOVERED)
                x, y, w, h = bar
                ctx.draw.add_rect_filled((x, y), (x + w, y + h), colour)
            ctx.end()

    #: The most rows of tabs one strip takes, and the most of the panel's height they cover.
    MAX_TAB_ROWS = 3
    MAX_TAB_SHARE = 0.4
    #: The least room left and right of a title before the tabs go on a further row.
    MIN_TAB_PAD = 3.0

    def _draw_title_buttons(self, ctx, win: DockWindow, right: float, y: float) -> float:
        """The application's buttons (:attr:`DockWindow.title_buttons`) of *win* in a tab strip whose
        first row begins at *y*, the first at *right*; returns where the room left of them ends."""
        draw, style = ctx.draw, ctx.style
        win.title_button_rects.clear()
        pad_x_btn = style.frame_padding[0] + 4.0
        for idx, btn in enumerate(win.title_buttons or ()):
            if isinstance(btn, dict):
                label_val = btn.get("label", "")
                action_val = btn.get("action")
                tip_val = btn.get("tooltip", "")
            elif isinstance(btn, (tuple, list)):
                label_val = btn[0]
                action_val = btn[1]
                tip_val = btn[2] if len(btn) > 2 else ""
            else:
                label_val = getattr(btn, "label", "")
                action_val = getattr(btn, "action", None)
                tip_val = getattr(btn, "tooltip", "")

            label_str = label_val() if callable(label_val) else str(label_val)
            tip_str = tip_val() if callable(tip_val) else (str(tip_val) if tip_val else "")

            bw = ctx.p.text_width(label_str) + pad_x_btn * 2.0
            btn_rect = (right - bw, y + 1.0, bw, self._title_h - 2.0)
            right = btn_rect[0] - 2.0
            win.title_button_rects[idx] = btn_rect
            draw.add_rect_filled((btn_rect[0], btn_rect[1]),
                                 (btn_rect[0] + btn_rect[2], btn_rect[1] + btn_rect[3]),
                                 style.color(_core.Col.BUTTON), boxes.corner(2.0))
            if self._button(ctx, btn_rect, self._id("title_btn", win.key, idx), label_str, tooltip=tip_str):
                if callable(action_val):
                    action_val()
                self._changed()
        return right

    def _draw_region(self, ctx, region: str, rect: Rect, reserve: float = 0.0) -> None:
        """A region: its tab strip and the panel on top. *reserve*: what the first row of the strip
        leaves free at its right end, for the buttons of the workspace."""
        io = ctx.io
        draw = ctx.draw
        style = ctx.style
        x, y, w, h = rect
        th = self._title_h
        pad_x = style.frame_padding[0] + 2.0
        boxes.fill(ctx.p, x, y, w, th, style.color(_core.Col.TITLE_BG),
                   0.0 if region == self.workspace and not self._workspace_joined else "area_rounding",
                   boxes.TOP)
        shown = [k for k in self.tabs[region] if self.windows[k].visible]
        top = self.active_tab(region)
        top_win = self.windows.get(top) if top else None

        right = x + w - 2.0 - reserve

        hosting = False
        if top_win is not None:
            nested = top_win.nested
            hosting = nested is not None and nested._can_be_hosted(ctx, th, w)
            if hosting:
                right = nested._draw_workspace_buttons(ctx, right, y)
                only = nested.windows.get(nested._without_strip())
                if only is not None:    # it has no strip of its own for them
                    right = nested._draw_title_buttons(ctx, only, right, y)
            right = self._draw_title_buttons(ctx, top_win, right, y)

        from .i18n import tr

        # A title is never cut while there is another way: the covered tabs give up their close box
        # (such a panel closes from its context menu, or once shown), then every tab some of the room
        # beside its title, then the tabs go on in a further row. What is left scrolls: a panel too
        # low for the rows.
        close_size = th
        closable = {k for k in shown if self.windows[k].closable}
        texts = [ctx.p.text_width(tr(self.windows[k].title)) for k in shown]
        strip_room = max(right - x, 0.0)
        spacing = 1.0 + max(len(shown) - 1, 0) * 2.0

        def _widths(closing):
            return [text + pad_x * 2.0 + (close_size if k in closing else 0.0)
                    for k, text in zip(shown, texts)]

        with_close = closable
        tab_widths = _widths(with_close)
        rows = [0] * len(shown)
        if sum(tab_widths) + spacing > strip_room and len(shown) > 1:
            # Room for one close box, whichever tab is shown: the strip does not change its rows
            # when another tab is picked.
            one = close_size if closable else 0.0
            pad = (strip_room - spacing - sum(texts) - one) / (2.0 * len(shown))
            if pad >= self.MIN_TAB_PAD:
                pad_x = min(pad_x, pad)
                with_close = closable & {top}
                tab_widths = _widths(with_close)
            else:
                rows = self._tab_rows(tab_widths, strip_room, w - 2.0, h)
        row_count = max(rows, default=0) + 1
        strip_h = th * row_count
        self._strip_heights[region] = strip_h
        if row_count > 1:
            ctx.p.fill_rect(x, y + th, w, strip_h - th, style.color(_core.Col.TITLE_BG))
            tab_widths = [min(wanted, (strip_room if row == 0 else w - 2.0) - 1.0)
                          for wanted, row in zip(tab_widths, rows)]
        total_tw = sum(tab_widths) + spacing

        if region not in self._tab_scroll:
            self._tab_scroll[region] = 0.0

        if row_count == 1 and total_tw > strip_room + 0.5 and len(shown) > 1:
            arrow_w = th
            buttons_w = arrow_w * 2.0
            scroll_right_rect = (right - arrow_w, y, arrow_w, th)
            scroll_left_rect = (right - buttons_w, y, arrow_w, th)
            right -= buttons_w + 2.0
            strip_room = max(right - x, 0.0)
            tab_widths = [min(wanted, max(strip_room - 2.0, 0.0)) for wanted in tab_widths]
            max_scroll = max(sum(tab_widths) + spacing - strip_room, 0.0)
            if self._tab_scrolled_to.get(region) != (top, strip_room):
                # Another tab is shown, or the strip has another width: bring that tab into view.
                self._tab_scrolled_to[region] = (top, strip_room)
                at = shown.index(top) if top in shown else 0
                left = sum(tab_widths[:at]) + 2.0 * at
                self._tab_scroll[region] = min(
                    max(self._tab_scroll[region], left + tab_widths[at] + 2.0 - strip_room), left)

            if self._button(ctx, scroll_left_rect, self._id("scroll_left", region), "◀",
                            tooltip=tr("Show the tabs further left.", domain="emtk")):
                self._tab_scroll[region] = max(0.0, self._tab_scroll[region] - 60.0)
                self._changed()
            if self._button(ctx, scroll_right_rect, self._id("scroll_right", region), "▶",
                            tooltip=tr("Show the tabs further right.", domain="emtk")):
                self._tab_scroll[region] = min(max_scroll, self._tab_scroll[region] + 60.0)
                self._changed()

            self._tab_scroll[region] = max(0.0, min(self._tab_scroll[region], max_scroll))
        else:
            self._tab_scroll[region] = 0.0

        rects: List[Tuple[str, Rect]] = []
        cursor = x + 1.0 - self._tab_scroll[region]
        row = 0
        ctx.p.push_clip(x, y, max(right - x, 0.0), th)
        for key, wanted, tab_row in zip(shown, tab_widths, rows):
            win = self.windows[key]
            if tab_row != row:
                row, cursor = tab_row, x + 1.0
                ctx.p.pop_clip()
                ctx.p.push_clip(x, y + row * th, w, th)

            title = tr(win.title)
            has_close = key in with_close
            extra_w = pad_x * 2.0 + (close_size if has_close else 0.0)
            full_tw = ctx.p.text_width(title) + extra_w
            tw = wanted
            shown_title = title
            if wanted < full_tw:
                from .style import fit_text  # noqa: PLC0415

                shown_title = fit_text(ctx.p, title, max(wanted - extra_w, 0.0))
            tab = (cursor, y + row * th + 1.0, tw, th - 1.0)
            rects.append((key, tab))

            tab_hit_w = tab[2] - (close_size if has_close else 0.0)
            tab_hit_rect = (tab[0], tab[1], max(tab_hit_w, 0.0), tab[3])
            item = self._id("tab", key)
            hovered = self._mouse_item(ctx, tab_hit_rect, item)
            if hovered:
                ctx.set_tooltip(f"{tr(win.tooltip) if win.tooltip else title}\n"
                                + tr("Drag to move this panel; right-click for panel actions.",
                                     domain="emtk"))
            if hovered and io.mouse_clicked[1]:
                self._open_context(ctx, region, key)
            if hovered and io.mouse_clicked[0] and self._drag is None and io.mouse_double_clicked[0]:
                self.selected[region] = key
                self.focused = key
                self.toggle_maximized(key)
            elif hovered and io.mouse_clicked[0] and self._drag is None:
                if self.selected.get(region) != key:
                    self.selected[region] = key
                self.focused = key
                self._drag = {"kind": "tab", "region": region, "key": key, "id": item,
                              "start": tuple(io.mouse_pos),
                              "grab_x": io.mouse_pos[0] - tab[0] + 4.0}
                ctx.set_active_id(item)
            active = key == top
            accent = resolve(win.accent, style)
            fill, ink = self._tab_colours(style, accent, active, hovered)
            boxes.fill(ctx.p, *tab, fill, "tab_rounding", boxes.TOP)
            # A muted tab keeps a line of its full colour, so the kind still reads at a glance; where
            # that line is quiet, only the tab that is shown has one.
            quiet = _style.METRICS["accent_line"] < 1.0
            if accent is not None and (active if quiet else
                                       not active or _style.METRICS["tab_rounding"] > 0.0):
                _accent_line(ctx.p, tab, accent.fill, fill, _style.METRICS["tab_rounding"])
            text_h = ctx.p.line_height()
            draw.add_text((tab[0] + pad_x, tab[1] + (tab[3] - text_h) / 2.0), ink,
                          shown_title)
            if has_close:
                cb_rect = (tab[0] + tab[2] - close_size, y + row * th, close_size, th)
                if self._button(ctx, cb_rect, self._id("close_tab", key), "×", ink=ink):
                    win.visible = False
                    self._changed()
            cursor += tw + 2.0
        ctx.p.pop_clip()
        self._tab_rects[region] = rects
        # The rest of the strip drags the tab on top, as its title bar would.
        rest = (cursor, y + row * th, max((right if row == 0 else x + w) - cursor, 0.0), th)
        if rest[2] > 0:
            item = self._id("strip", region)
            hovered = self._mouse_item(ctx, rest, item)
            if hovered and io.mouse_clicked[1]:
                self._open_context(ctx, region, top)
            if top is not None and hovered and io.mouse_clicked[0] and self._drag is None:
                self._drag = {"kind": "tab", "region": region, "key": top, "id": item,
                              "start": tuple(io.mouse_pos), "grab_x": 40.0}
                ctx.set_active_id(item)
        top_accent = resolve(top_win.accent, style) if top_win is not None else None
        below = y + strip_h
        if top_accent is not None and _style.METRICS["accent_tint"] > 0.0:
            draw.add_rect_filled((x, below - ACCENT_STRIPE / 2.0),
                                 (x + w, below + ACCENT_STRIPE / 2.0), top_accent.fill)
        else:
            draw.add_line((x, below), (x + w, below), style.color(_core.Col.TAB_SELECTED))

        for key in self.tabs[region]:
            if key != top:
                self.windows[key].frame = self.windows[key].content = None
        if top_win is None or not top_win.visible:
            return
        top_win.frame = rect
        self._draw_content(ctx, top_win, (x, y + strip_h, w, h - strip_h), hosting)

    def _tab_rows(self, widths: List[float], first: float, room: float, height: float) -> List[int]:
        """The row of each tab of a strip that is too narrow for one row.

        The tabs keep their order and fill each row before the next begins. Every tab is in row 0
        when they need more rows than :attr:`MAX_TAB_ROWS`, or more of the panel's *height* than
        :attr:`MAX_TAB_SHARE`: the strip then scrolls.

        Parameters
        ----------
        widths : list of float
            The width of every tab.
        first : float
            The room of the first row; the panel's own buttons stand beside it.
        room : float
            The room of the other rows.
        height : float
            The height of the panel, its strip included.
        """
        rows: List[int] = []
        row, used = 0, 1.0
        for width in widths:
            limit = first if row == 0 else room
            if used > 1.0 and used + width > limit:
                row, used = row + 1, 1.0
            rows.append(row)
            used += width + 2.0
        most = min(self.MAX_TAB_ROWS, int(self.MAX_TAB_SHARE * height / self._title_h))
        return rows if row < most else [0] * len(widths)

    def _draw_workspace_background(self, ctx, inner: Rect) -> None:
        """What the application draws under the workspace's windows (:attr:`workspace_background`).

        Before the body's tab: a tab's content draws no fill of its own, so the background
        shows through an empty part of it (the Start text) and under what fills it (a
        plot), and every floating window is drawn later, over it.
        """
        if self.workspace_background is None:
            return
        ctx.p.push_clip(*inner)
        try:
            self.workspace_background(inner)
        except Exception:  # noqa: BLE001 - a watermark must not take the frame down
            logger.exception("the workspace background failed to draw")
        finally:
            ctx.p.pop_clip()

    def _workspace_tools(self) -> list:
        """The buttons of the workspace: ``(key, label, tooltip, action)``."""
        return [
            ("tile", tr("Tile", domain="emtk"),
             tr("Arrange the workspace's windows side by side in a grid.", domain="emtk"),
             self.tile_workspace),
            ("cascade", tr("Cascade", domain="emtk"),
             tr("Float the workspace's windows, each a little below the last.", domain="emtk"),
             self.cascade_workspace),
            ("tabbed", tr("Tabbed", domain="emtk"),
             tr("Show the workspace's windows as tabs.", domain="emtk"),
             self.tab_workspace),
            ("windows", tr("Windows", domain="emtk"),
             tr("List the workspace's windows and bring one to the front.", domain="emtk"),
             None),
        ]

    def _workspace_buttons_width(self, ctx, height: float) -> float:
        """The room the buttons of the workspace take at the right end of a strip *height* high."""
        return sum(ctx.p.text_width(label) + ctx.style.frame_padding[0] * 2.0 + 2.0
                   for _, label, _, _ in self._workspace_tools()) + height * 0.6 + 2.0

    def _can_be_hosted(self, ctx, height: float, width: float) -> bool:
        """Whether a strip of a manager around this one has the room for the buttons of the
        workspace, and there is one."""
        self._title_h = height
        return self.workspace is not None and self._workspace_buttons_width(ctx, height) < 0.5 * width

    def _closed_documents(self) -> List[str]:
        """The windows of the workspace that are closed: its menu brings them back."""
        return [key for key, win in self.windows.items() if win.workspace and not win.visible]

    def _draw_workspace_buttons(self, ctx, right: float, y: float) -> float:
        """Tile, Cascade, Tabbed and Windows in a strip that begins at *y*, the last ending at
        *right*; returns where the room left of them ends."""
        draw = ctx.draw
        style = ctx.style
        th = self._title_h
        pad_x = style.frame_padding[0]
        children = self.workspace_children()
        self._workspace_buttons = {}
        for key, label, tip, action in reversed(self._workspace_tools()):
            arrow = th * 0.6 if action is None else 0.0
            bw = ctx.p.text_width(label) + pad_x * 2.0 + arrow
            right -= bw
            button = (right, y + 1.0, bw, th - 2.0)
            right -= 2.0
            self._workspace_buttons[key] = button
            enabled = bool(children) or (action is None and bool(self._closed_documents()))
            corner = boxes.corner(3.0)
            boxes.fill(ctx.p, *button, style.color(_core.Col.BUTTON), corner)
            if style.frame_border_size > 0.0:
                boxes.outline(ctx.p, *button, style.color(_core.Col.BORDER), corner,
                              style.frame_border_size)
            if arrow:
                # The list opens below: a small down-pointing triangle after the caption.
                cx, cy, r = button[0] + bw - pad_x - arrow / 2.0, y + th / 2.0, th * 0.16
                draw.add_triangle_filled((cx - r, cy - r * 0.6), (cx + r, cy - r * 0.6),
                                         (cx, cy + r * 0.7),
                                         style.color(_core.Col.TEXT if enabled
                                                     else _core.Col.TEXT_DISABLED))
                label_rect = (button[0], button[1], bw - arrow, button[3])
            else:
                label_rect = button
            if self._button(ctx, button, self._id("workspace", key), None, tooltip=tip,
                            enabled=enabled):
                if action is None:
                    self._open_context(ctx, "workspace", None)
                    self._context_positions["workspace"] = (button[0], button[1] + th)
                else:
                    self.maximized = None
                    action()
                    self._changed()
            tw = ctx.p.text_width(label)
            draw.add_text((label_rect[0] + (label_rect[2] - tw) / 2.0,
                           y + (th - ctx.p.line_height()) / 2.0),
                          style.color(_core.Col.TEXT if enabled else _core.Col.TEXT_DISABLED),
                          label)
        return right

    def _draw_workspace(self, ctx, region: str, rect: Rect) -> None:
        """The workspace region: its tool bar, its tabs and content, and its minimized strip."""
        io = ctx.io
        draw = ctx.draw
        style = ctx.style
        x, y, w, h = rect
        th = self._title_h
        pad_x = style.frame_padding[0]
        minimized = [k for k in self.z if self.windows[k].visible and self.windows[k].minimized]
        strip_h = self._strip_height(bool(minimized))
        top = self.active_tab(region)
        only = self._without_strip()
        if self._hosted:
            # The manager around this one has the buttons in its own strip.
            self._workspace_joined = True
            tabs = th if top is not None and only is None else 0.0
            inner = (x, y, w, max(h - strip_h, th))
            self._draw_workspace_background(ctx, (x, y + tabs, w, max(h - tabs - strip_h, 0.0)))
            if only is not None:
                self._draw_only_document(ctx, region, only, inner)
            elif top is not None:
                self._draw_region(ctx, region, inner)
        else:
            # Compact: the tabs of the workspace stand in the row of its tool bar.
            taken = self._workspace_buttons_width(ctx, th)
            self._workspace_joined = (top is not None and _style.METRICS["area_rounding"] > 0.0
                                      and taken < 0.5 * w)
            if self._workspace_joined:
                inner = (x, y, w, max(h - strip_h, th))
                self._draw_workspace_background(ctx, (x, y + th, w, max(h - th - strip_h, 0.0)))
                self._draw_region(ctx, region, inner, taken)
            else:
                inner = (x, y + th, w, max(h - th - strip_h, th))
                boxes.fill(ctx.p, x, y, w, th, style.color(_core.Col.MENU_BAR_BG), "area_rounding",
                           boxes.TOP)
                if _style.METRICS["area_border"] > 0.0:
                    draw.add_line((x, y + th - 1.0), (x + w, y + th - 1.0),
                                  style.color(_core.Col.BORDER))
            right = self._draw_workspace_buttons(ctx, x + w - 2.0, y)
        self._inner_boxes[region] = inner
        if not self._workspace_joined:
            caption = tr("Workspace", domain="emtk")
            caption_rect = (x, y, max(right - x, 0.0), th)
            item = self._id("workspace", "bar")
            hovered = self._mouse_item(ctx, caption_rect, item)
            if hovered:
                ctx.set_tooltip(tr("Floating windows live here and cannot leave it. Right-click "
                                   "for Tile, Cascade, Tabbed and the list of windows.",
                                   domain="emtk"))
                if io.mouse_clicked[1]:
                    self._open_context(ctx, "workspace", None)
            ctx.p.push_clip(*caption_rect)
            draw.add_text((x + pad_x, y + (th - ctx.p.line_height()) / 2.0),
                          style.color(_core.Col.TEXT_DISABLED), caption)
            ctx.p.pop_clip()
            self._draw_workspace_background(ctx, inner)
        if top is not None and not self._workspace_joined:
            self._draw_region(ctx, region, inner)
        elif top is None:
            # No tabs: no empty tab strip either -- the floating windows have the whole of it.
            self._tab_rects[region] = []
            for key in self.tabs[region]:
                self.windows[key].frame = self.windows[key].content = None
            body = inner
            item = self._id("workspace", "body")
            if self._mouse_item(ctx, body, item) and io.mouse_clicked[1]:
                self._open_context(ctx, "workspace", None)
        if not minimized:
            return
        sy = y + h - strip_h
        boxes.fill(ctx.p, x, sy, w, y + h - sy, style.color(_core.Col.MENU_BAR_BG), "area_rounding",
                   boxes.BOTTOM)
        cursor = x + 2.0
        for key in minimized:
            win = self.windows[key]
            title = tr(win.title)
            cw = min(ctx.p.text_width(title) + pad_x * 2.0 + 8.0, 200.0)
            chip = (cursor, sy + 2.0, cw, th)
            cursor += cw + 3.0
            if chip[0] + chip[2] > x + w:
                break
            item = self._id("minimized", key)
            with _core._mouse_only(ctx):
                hovered, held, pressed = ctx.button_behavior(chip, item)
            accent = resolve(win.accent, style)
            fill, ink = self._tab_colours(style, accent, False, hovered or held)
            boxes.fill(ctx.p, *chip, fill, style.frame_rounding)
            if accent is not None and _style.METRICS["accent_line"] >= 1.0:
                _accent_line(ctx.p, chip, accent.fill, fill, style.frame_rounding)
            ctx.p.push_clip(*chip)
            draw.add_text((chip[0] + pad_x + 2.0, chip[1] + (th - ctx.p.line_height()) / 2.0),
                          ink, title)
            ctx.p.pop_clip()
            if hovered:
                ctx.set_tooltip(tr("Restore {title} in the workspace.", domain="emtk")
                                .format(title=title))
            if pressed:
                self.focus(key)
                self._changed()

    def _draw_only_document(self, ctx, region: str, key: str, rect: Rect) -> None:
        """The only docked window of a workspace without a strip of its own: it fills *rect*."""
        self._tab_rects[region] = []
        self._strip_heights[region] = 0.0
        for other in self.tabs[region]:
            if other != key:
                self.windows[other].frame = self.windows[other].content = None
        self.windows[key].frame = rect
        self._draw_content(ctx, self.windows[key], rect)

    def _draw_floating(self, ctx, win: DockWindow, frame: Rect, front: bool) -> None:
        io = ctx.io
        draw = ctx.draw
        style = ctx.style
        x, y, w, fh = frame
        th = self._title_h
        win.frame = frame
        title_text = style.color(_core.Col.TEXT)
        accent = resolve(win.accent, style)
        if accent is None:
            title_bg = style.color(_core.Col.TITLE_BG_ACTIVE if front else _core.Col.TITLE_BG)
        else:
            title_bg, title_text = self._tab_colours(style, accent, front, False)
        rounding = style.window_rounding
        corners = boxes.ALL if win.collapsed else boxes.TOP
        boxes.fill(ctx.p, x, y, w, th, title_bg, rounding, corners)
        quiet = _style.METRICS["accent_line"] < 1.0
        if accent is not None and (front if quiet else not front or rounding > 0.0):
            _accent_line(ctx.p, (x, y, w, th), accent.fill, title_bg, rounding)
        # The resize bands first: the outermost pixels of every edge resize the window
        # (the first item to claim the pointer keeps it); the buttons and the title own
        # everything inside them.
        if win.resizable:
            self._resize_zones(ctx, win, frame)
        # The buttons next.
        fold = (x, y, th, th)
        if self._button(ctx, fold, self._id("fold", win.key), None):
            win.collapsed = not win.collapsed
            self._changed()
        self._fold_arrow(draw, fold, win.collapsed, title_text)
        right = x + w
        if win.closable:
            close_rect = (x + w - th, y, th, th)
            right = close_rect[0]
            if self._button(ctx, close_rect, self._id("close", win.key), "×", ink=title_text):
                win.visible = False
                self._changed()
        if self.in_workspace(win.key) and self.confine:
            minimize_rect = (right - th, y, th, th)
            right = minimize_rect[0]
            if self._button(ctx, minimize_rect, self._id("minimize", win.key), "_", ink=title_text,
                            tooltip=tr("Minimize this window to the workspace's strip.",
                                       domain="emtk")):
                self.minimize(win.key)
                self._changed()

        win.title_button_rects.clear()
        pad_x_btn = style.frame_padding[0] + 4.0
        for idx, btn in enumerate(win.title_buttons or ()):
            if isinstance(btn, dict):
                label_val = btn.get("label", "")
                action_val = btn.get("action")
                tip_val = btn.get("tooltip", "")
            elif isinstance(btn, (tuple, list)):
                label_val = btn[0]
                action_val = btn[1]
                tip_val = btn[2] if len(btn) > 2 else ""
            else:
                label_val = getattr(btn, "label", "")
                action_val = getattr(btn, "action", None)
                tip_val = getattr(btn, "tooltip", "")

            label_str = label_val() if callable(label_val) else str(label_val)
            tip_str = tip_val() if callable(tip_val) else (str(tip_val) if tip_val else "")

            bw = ctx.p.text_width(label_str) + pad_x_btn * 2.0
            btn_rect = (right - bw, y + 1.0, bw, th - 2.0)
            right = btn_rect[0] - 2.0
            win.title_button_rects[idx] = btn_rect
            draw.add_rect_filled((btn_rect[0], btn_rect[1]),
                                 (btn_rect[0] + btn_rect[2], btn_rect[1] + btn_rect[3]),
                                 style.color(_core.Col.BUTTON), boxes.corner(2.0))
            if self._button(ctx, btn_rect, self._id("title_btn", win.key, idx), label_str, tooltip=tip_str):
                if callable(action_val):
                    action_val()
                self._changed()

        title_rect = (x + th, y, max(right - x - th, 0.0), th)
        item = self._id("title", win.key)
        hovered = self._mouse_item(ctx, title_rect, item)
        if hovered and win.tooltip:
            ctx.set_tooltip(tr(win.tooltip), owner=item)
        context = f"floating.{win.key}"
        if hovered and io.mouse_clicked[1]:
            self._open_context(ctx, context, win.key)
        if hovered and io.mouse_clicked[0] and self._drag is None:
            if io.mouse_double_clicked[0]:
                win.collapsed = not win.collapsed
                self._changed()
            elif win.movable:
                self._begin_move(ctx, win.key, io.mouse_pos[0], io.mouse_pos[1], item,
                                 alone=bool(io.key_shift))
        ctx.p.push_clip(*title_rect)
        text_h = ctx.p.line_height()
        draw.add_text((title_rect[0] + 2.0, y + (th - text_h) / 2.0),
                      title_text, tr(win.title))
        ctx.p.pop_clip()
        if win.collapsed:
            win.content = None
            return
        grip = None
        grip_hot = False
        if win.resizable:
            grip = (x + w - GRIP, y + fh - GRIP, GRIP, GRIP)
            grip_hot = self._zone_hot.get(win.key) == "se"
        self._draw_content(ctx, win, (x, y + th, w, fh - th))
        if grip is not None:
            gx, gy, gw, gh = grip
            boxes.grip(ctx.p, gx + gw, gy + gh, gw, _grip_colour(style, grip_hot))

    def _resize_zones(self, ctx, win: DockWindow, frame: Rect) -> None:
        """Claim the eight resize zones of *win* (:func:`resize_zones`): the pointer shape
        over them, and a press there starts a resize of those edges."""
        io = ctx.io
        dragging = self._drag if (self._drag or {}).get("kind") == "resize" else None
        hot = None
        for zone, rects in resize_zones(frame, folded=win.collapsed).items():
            for index, rect in enumerate(rects):
                item = self._id("edge", win.key, zone, index)
                if self._mouse_item(ctx, rect, item) and self._drag is None:
                    hot = zone
                    if io.mouse_clicked[0]:
                        box = win.box if win.box is not None else frame
                        self._drag = {"kind": "resize", "key": win.key, "id": item,
                                      "zone": zone,
                                      "origin": (io.mouse_pos[0], io.mouse_pos[1], *box)}
                        ctx.set_active_id(item)
        if dragging is not None and dragging.get("key") == win.key:
            hot = dragging["zone"]
        self._zone_hot[win.key] = hot
        if hot is not None:
            ctx.io.mouse_cursor = 4 if win.collapsed else ZONE_CURSORS[hot]

    def _open_context(self, ctx, scope: str, key: Optional[str]) -> None:
        self._context_targets[scope] = key
        self._context_heights.pop(scope, None)
        self._context_positions[scope] = tuple(ctx.io.mouse_pos)
        ctx.open_popup(f"##{self.name}.context.{scope}")

    def _draw_context(self, ctx, scope: str) -> None:
        from . import im

        if not ctx.begin_popup(f"##{self.name}.context.{scope}"):
            return
        if self._escape_pending:
            ctx.close_current_popup(f"##{self.name}.context.{scope}")
            ctx.end_popup()
            return
        self._menus_shown.add(scope)
        if scope == "workspace":
            self._draw_workspace_menu(ctx, scope)
            return
        win = self.windows.get(self._context_targets.get(scope))
        width = min(260.0, self.box[2])
        # The rows are laid out by the window itself, so its height is the one the last frame
        # measured; the first frame has only an estimate (every row a title high).
        height = self._context_heights.get(scope)
        if height is None:
            hidden = sum(not panel.visible for panel in self.windows.values())
            rows = 3 + hidden
            if win is not None:
                rows += 2 if self.region_of(win.key) is not None else 1 + len(self.regions)
            height = rows * self._title_h + 16.0
        height = min(height, self.box[3])
        px, py = self._context_positions[scope]
        px = max(self.box[0], min(px, self.box[0] + self.box[2] - width))
        py = max(self.box[1], min(py, self.box[1] + self.box[3] - height))
        menu_box = (px, py, width, height)
        if (ctx.io.mouse_clicked[0] or ctx.io.mouse_clicked[1]) and not _hit(*ctx.io.mouse_pos, menu_box):
            ctx.close_current_popup(f"##{self.name}.context.{scope}")
            return
        ctx.begin(f"##{self.name}.context-window.{scope}", menu_box)
        if win is not None:
            if self.region_of(win.key) is not None:
                if im.menu_item(tr("Undock", domain="emtk"), enabled=win.movable):
                    self.undock(win.key)
                    im.close_current_popup()
            elif win.dockable:
                for region in self.regions:
                    if im.menu_item(tr("Dock in {region}", domain="emtk").format(region=region)):
                        self.dock(win.key, region)
                        im.close_current_popup()
            if im.menu_item(tr("Close panel", domain="emtk"), enabled=win.closable):
                self.hide(win.key)
                im.close_current_popup()
        keep = (win.key,) if win is not None else ()
        if win is not None and im.menu_item(
                tr("Close other panels", domain="emtk"),
                enabled=bool(self.closable_panels(keep))):
            self.close_panels(keep)
            im.close_current_popup()
        if im.menu_item(tr("Close all panels", domain="emtk"),
                        enabled=bool(self.closable_panels())):
            self.close_panels()
            im.close_current_popup()
        im.separator()
        for key, panel in self.windows.items():
            if not panel.visible and im.menu_item(
                    tr("Show {title}", domain="emtk").format(title=tr(panel.title)) + f"##{key}"):
                self.show(key)
                region = self.region_of(key)
                if region is not None:
                    self.selected[region] = key
                im.close_current_popup()
        if im.menu_item(tr("Restore default layout", domain="emtk")):
            self.reset()
            im.close_current_popup()
        last = im.get_item_rect()
        if last is not None:
            self._context_heights[scope] = last[1] + last[3] + 8.0 - menu_box[1]
        ctx.end()
        ctx.end_popup()

    def _draw_workspace_menu(self, ctx, scope: str) -> None:
        """The workspace's menu: Tile, Cascade, Tabbed, then every window of it to pick."""
        from . import im

        children = self.workspace_children()
        width = min(280.0, self.box[2])
        height = self._context_heights.get(scope) or (
            (5 + len(children) + len(self._closed_documents())) * self._title_h + 16.0)
        height = min(height, self.box[3])
        px, py = self._context_positions[scope]
        px = max(self.box[0], min(px, self.box[0] + self.box[2] - width))
        py = max(self.box[1], min(py, self.box[1] + self.box[3] - height))
        menu_box = (px, py, width, height)
        popup = f"##{self.name}.context.{scope}"
        from .keys import KEY_ESCAPE

        if ctx.io.key == KEY_ESCAPE:
            ctx.close_current_popup(popup)
            return
        if ((ctx.io.mouse_clicked[0] or ctx.io.mouse_clicked[1])
                and not _hit(*ctx.io.mouse_pos, menu_box)
                and not any(_hit(*ctx.io.mouse_pos, r)
                            for r in self._workspace_buttons.values())):
            ctx.close_current_popup(popup)
            return
        ctx.begin(f"##{self.name}.context-window.{scope}", menu_box)
        for label, tip, action in (
                (tr("Tile", domain="emtk"),
                 tr("Arrange the workspace's windows side by side in a grid.", domain="emtk"),
                 self.tile_workspace),
                (tr("Cascade", domain="emtk"),
                 tr("Float the workspace's windows, each a little below the last.", domain="emtk"),
                 self.cascade_workspace),
                (tr("Tabbed", domain="emtk"),
                 tr("Show the workspace's windows as tabs.", domain="emtk"),
                 self.tab_workspace)):
            if im.menu_item(label + "##workspace", enabled=bool(children)):
                action()
                self._changed()
                im.close_current_popup()
            im.set_item_tooltip(tip)
        im.separator()
        if not children:
            im.text_disabled(tr("No windows in the workspace.", domain="emtk"))
        for key in children:
            win = self.windows[key]
            title = tr(win.title)
            if win.minimized:
                title = tr("{title} (minimized)", domain="emtk").format(title=title)
            if im.menu_item(f"{title}##workspace.{key}", selected=key == self.focused):
                self.maximized = None
                self.focus(key)
                self._changed()
                im.close_current_popup()
            im.set_item_tooltip(tr("Bring this window to the front.", domain="emtk"))
        only = self.windows.get(self._without_strip())
        closed = self._closed_documents()
        if closed or (only is not None and only.closable):
            im.separator()
        if only is not None and only.closable:      # it has no tab with a close box
            if im.menu_item(tr("Close {title}", domain="emtk").format(title=tr(only.title))
                            + f"##workspace.close.{only.key}"):
                self.hide(only.key)
                im.close_current_popup()
        for key in closed:
            if im.menu_item(tr("Show {title}", domain="emtk").format(title=tr(self.windows[key].title))
                            + f"##workspace.show.{key}"):
                self.show(key)
                self.focus(key)
                im.close_current_popup()
        last = im.get_item_rect()
        if last is not None:
            self._context_heights[scope] = last[1] + last[3] + 8.0 - menu_box[1]
        ctx.end()
        ctx.end_popup()

    def _draw_content(self, ctx, win: DockWindow, body: Rect, hosting: bool = False) -> None:
        """The content of *win*. *hosting*: the strip above has the buttons of its nested workspace."""
        x, y, w, h = body
        p = win.padding
        if p is None:
            p = _style.METRICS["dock_padding"] if win.nested is None else 0.0
        if win.nested is not None:
            win.nested._hosted = hosting
        content = (x + p, y + p, max(w - 2.0 * p, 1.0), max(h - 2.0 * p, 1.0))
        win.content = content
        # Keyed by the window, not by where the content box is: a box that moves by a pixel (a
        # status line above the dock, other font metrics) must not reset the window's scroll.
        ctx.begin_child(content, scrollable=win.scrollable, child_id=("dockwin", id(self), win.key))
        ctx.push_id(("dockwin", win.key))
        tinted = 0
        if win.header_tint and win.accent is not None:
            for role, colour in header_colours(ctx.style, win.accent).items():
                ctx.push_style_color(role, colour)
                tinted += 1
        mark = ctx.stack_mark()
        try:
            if win.draw is not None:
                win.draw(content)
            elif win.nested is not None:
                win.nested.draw(content)
        except Exception as error:  # noqa: BLE001 - one window must not take the frame down
            from .frame_errors import draw_error_panel, report_frame_error  # noqa: PLC0415

            ctx.unwind(mark)  # what the window opened before it raised, so the pops below match
            record = report_frame_error(error)      # logged once, not in every frame
            if record.count == 1:
                logger.error("emtk.docking: window %r failed to draw", win.key)
            ctx.p.push_clip(x, y, w, h)
            try:
                draw_error_panel(ctx.p, x, y, w, h, record, whole_frame=False)
            finally:
                ctx.p.pop_clip()
        finally:
            ctx.pop_style_color(tinted)
            ctx.pop_id()
            ctx.end_child()

    @staticmethod
    def _tab_colours(style, accent: Optional[_style.Accent], active: bool,
                     hovered: bool) -> Tuple[tuple, tuple]:
        """``(background, text)`` of a tab (or a floating title bar) with *accent*.

        Without one: the theme's tab colours. With one: :attr:`~emtk.style.Accent.fill` and its
        text when *active*; otherwise the theme's tab colour with a muted share of the accent
        (more of it under the pointer) and whichever text reads better on that.
        """
        text = style.color(_core.Col.TEXT)
        if _style.METRICS["tab_rounding"] > 0.0:
            # quiet: the chosen tab is one with its panel, the others with the strip they are in
            base = (style.color(_core.Col.WINDOW_BG) if active
                    else _style.TAB_HOVERED if hovered else style.color(_core.Col.TITLE_BG))
            if accent is None:
                return base, text if active or hovered else _style.DIM
            strength = _style.METRICS["accent_tint"]
            if strength <= 0.0:
                return base, text if active or hovered else _style.DIM
            if active:      # the zone's colour in full: it says what the panel is for
                return accent.fill, accent.text
            background = accent.mute(base, min(accent.muted * (2.0 if hovered else 1.6), 1.0))
            return background, accent.muted_text(background, text)
        if accent is None:
            role = (_core.Col.TAB_SELECTED if active
                    else (_core.Col.HEADER_HOVERED if hovered else _core.Col.TAB))
            return style.color(role), text
        if active:
            return accent.fill, accent.text
        base = neutral_tab(style)
        share = min(accent.muted * (1.5 if hovered else 1.0), 1.0)
        background = accent.mute(base, share)
        return background, accent.muted_text(background, text)

    def _button(self, ctx, rect: Rect, item, label: Optional[str], tooltip: str = "",
                enabled: bool = True, ink=None) -> bool:
        """A title-bar button: highlighted under the pointer, pressed on release.

        *ink* is the text colour of the bar it is on; under the pointer the button has its own
        background and the theme's text."""
        with _core._mouse_only(ctx):    # nothing would show that Return now closes the panel
            hovered, held, pressed = ctx.button_behavior(rect, item)
        if hovered:
            from .i18n import tr

            ctx.set_tooltip(tooltip or (
                tr("Close this panel; reopen it from a dock header context menu.", domain="emtk")
                if label == "×" else tr("Collapse or expand this panel.", domain="emtk")))
        if not enabled:
            hovered = held = pressed = False
        if hovered or held:
            x, y, w, h = rect
            ctx.draw.add_rect_filled((x + 2.0, y + 2.0), (x + w - 2.0, y + h - 2.0),
                                     ctx.style.color(_core.Col.BUTTON_ACTIVE if held
                                                     else _core.Col.BUTTON_HOVERED),
                                     min(ctx.style.frame_rounding, 3.0))
        if label:
            x, y, w, h = rect
            tw = ctx.p.text_width(label)
            th = ctx.p.line_height()
            ctx.draw.add_text((x + (w - tw) / 2.0, y + (h - th) / 2.0),
                              ink if ink is not None and enabled and not (hovered or held)
                              else ctx.style.color(_core.Col.TEXT if enabled
                                                   else _core.Col.TEXT_DISABLED), label)
        return bool(pressed)

    @staticmethod
    def _fold_arrow(draw, rect: Rect, collapsed: bool, colour) -> None:
        x, y, w, h = rect
        cx, cy = x + w / 2.0, y + h / 2.0
        r = min(w, h) * 0.22
        if collapsed:        # pointing right
            draw.add_triangle_filled((cx - r * 0.7, cy - r), (cx + r, cy), (cx - r * 0.7, cy + r),
                                     colour)
        else:                # pointing down
            draw.add_triangle_filled((cx - r, cy - r * 0.7), (cx + r, cy - r * 0.7),
                                     (cx, cy + r), colour)

    def _draw_overlay(self, ctx) -> None:
        draw = ctx.draw
        accent = _style.NAV_CURSOR
        drag = self._drag
        if drag is None or drag.get("kind") != "move" or not drag.get("moved"):
            return
        win = self.windows.get(drag["key"])
        # Drop targets: a pad in every region, the whole region lit under the pointer.
        if win is not None and win.dockable:
            if self.drop_target is not None:
                preview = self.get_target_preview(self.drop_target)
                if preview is not None:
                    x, y, w, h = preview
                    draw.add_rect_filled((x, y), (x + w, y + h), _style.HEADER)
                    draw.add_rect((x, y), (x + w, y + h), accent, thickness=2.0)

            drop_specs = self._all_target_specs()
            for target_id, pad_rect, _prev in drop_specs.get("buttons", []):
                if not self.target_admits(drag["key"], target_id):
                    continue
                px, py, pw, ph = pad_rect
                lit = target_id == self.drop_target
                draw.add_rect_filled((px, py), (px + pw, py + ph),
                                     _style.BUTTON_HOVERED if lit else _style.BUTTON, boxes.corner(4.0))
                draw.add_rect((px, py), (px + pw, py + ph), accent, boxes.corner(4.0))
                text_dim = _style.with_alpha(_style.TEXT, 200)
                if ":" not in target_id or target_id.endswith(":center"):
                    inset = pw * 0.22
                    draw.add_rect((px + inset, py + inset), (px + pw - inset, py + ph - inset),
                                  text_dim, boxes.corner(2.0))
                elif target_id.endswith(":left"):
                    draw.add_rect_filled((px + 3.0, py + 3.0),
                                         (px + pw * 0.45, py + ph - 3.0),
                                         accent if lit else text_dim)
                elif target_id.endswith(":right"):
                    draw.add_rect_filled((px + pw * 0.55, py + 3.0),
                                         (px + pw - 3.0, py + ph - 3.0),
                                         accent if lit else text_dim)
                elif target_id.endswith(":top"):
                    draw.add_rect_filled((px + 3.0, py + 3.0),
                                         (px + pw - 3.0, py + ph * 0.45),
                                         accent if lit else text_dim)
                elif target_id.endswith(":bottom"):
                    draw.add_rect_filled((px + 3.0, py + ph * 0.55),
                                         (px + pw - 3.0, py + ph - 3.0),
                                         accent if lit else text_dim)

        if self.drop_target is not None:
            return
        # The snap hint: the glued window and its partners outlined, bands on glued edges.
        for key in {drag["key"], *self._hint_keys}:
            other = self.windows.get(key)
            if other is None or other.frame is None:
                continue
            if key == drag["key"] and not (self._hint_edges or self._hint_keys):
                continue
            x, y, w, h = other.frame
            draw.add_rect((x, y), (x + w, y + h), accent, thickness=2.0)
        bx, by, bw, bh = self.box
        band = HINT_BAND
        for edge in self._hint_edges:
            if edge == "left":
                draw.add_rect_filled((bx, by), (bx + band, by + bh), accent)
            elif edge == "right":
                draw.add_rect_filled((bx + bw - band, by), (bx + bw, by + bh), accent)
            elif edge == "top":
                draw.add_rect_filled((bx, by), (bx + bw, by + band), accent)
            elif edge == "bottom":
                draw.add_rect_filled((bx, by + bh - band), (bx + bw, by + bh), accent)
