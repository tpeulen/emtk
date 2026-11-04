"""A text field that wraps: the chat prompt's editor, with a shell's history.

Why not the code editor
-----------------------
``im.input_text_multiline`` edits through :class:`~.text_editor.TextEditor`,
which is a code editor: one document row per screen row, and a long row
scrolls sideways. A prompt is prose. Typed into a code editor, the start of a
long sentence scrolls out of sight while the user is still writing it, which
is the one thing a message box must never do.

So this is :class:`~.text_field.TextField` (the caret, selection, undo,
clipboard and platform shortcuts every emtk field shares) with three
additions:

* **newlines are text** -- Shift+Enter puts one in, a paste keeps them;
* **soft wrapping** -- :func:`wrap_spans` folds the text into visual lines at
  word boundaries (the same rules as :func:`emtk.widgets.text.wrap_lines`,
  which it shares), and Up/Down/Home/End move by *visual* line;
* **a history** -- :class:`PromptHistory` is a shell's: Up on the first line
  recalls the previous entry, Down on the last line goes forward, and going
  past the newest gives back the draft that was being typed.

The immediate-mode function that draws it is :func:`emtk.im.input_text_wrapped`.
"""
from __future__ import annotations

from collections.abc import Callable

from .text import _wrap_position
from .text_field import TextField

__all__ = ["PromptHistory", "WrapField", "wrap_spans"]


class _Measure:
    """The one method :func:`~.text._wrap_position` asks of a painter."""

    def __init__(self, width: Callable[[str], float]) -> None:
        self.text_width = width


def wrap_spans(width: Callable[[str], float], text: str,
               wrap_width: float) -> list[tuple[int, int]]:
    """The visual lines of *text* folded to *wrap_width*, as index spans.

    Parameters
    ----------
    width : callable
        Measures a string in pixels.
    text : str
        The text; a newline always breaks the line.
    wrap_width : float
        The room a line has, in pixels.

    Returns
    -------
    list of (int, int)
        ``(start, end)`` of each line, ``text[start:end]`` being what it shows.
        The blanks a break consumed lie between one line's end and the next
        line's start. There is always at least one line, and a text that ends
        in a newline ends in an empty line -- where the caret goes after
        Shift+Enter.
    """
    if not text:
        return [(0, 0)]
    measure, widths = _Measure(width), {}
    spans: list[tuple[int, int]] = []
    index, end = 0, len(text)
    while index < end:
        if wrap_width > 0.0:
            stop = _wrap_position(text, index, wrap_width, widths, measure)
        else:
            stop = text.find("\n", index)
            stop = end if stop < 0 else stop
        spans.append((index, stop))
        nxt = stop
        while nxt < end and text[nxt] in " \t":
            nxt += 1
        if nxt < end and text[nxt] == "\n":
            nxt += 1
        index = nxt if nxt > index else index + 1
    if text.endswith("\n"):
        spans.append((end, end))
    return spans


def line_of(spans: list[tuple[int, int]], index: int) -> int:
    """The visual line a caret at *index* is drawn on."""
    found = 0
    for row, (start, _end) in enumerate(spans):
        if start <= index:
            found = row
        else:
            break
    return found


class PromptHistory:
    """What was sent before, stepped through like a shell's history.

    Parameters
    ----------
    entries : list of str, optional
        The history, oldest first. The list is used *as given* -- not copied --
        so its owner persists the very list this records into.
    limit : int
        The most entries kept; the oldest go first.

    Notes
    -----
    Recording an entry equal to the newest one does not add it again (no
    consecutive duplicates), and recording ends any browsing.
    """

    def __init__(self, entries: list[str] | None = None, limit: int = 200) -> None:
        self.entries = entries if entries is not None else []
        self.limit = int(limit)
        #: The entry shown, counted from the newest (0); ``None`` while editing the draft.
        self.position: int | None = None
        self.draft = ""

    def record(self, text: str) -> None:
        """Remember *text* as the newest entry."""
        text = str(text)
        self.position = None
        self.draft = ""
        if not text.strip():
            return
        if not self.entries or self.entries[-1] != text:
            self.entries.append(text)
        del self.entries[:-self.limit or None]

    def previous(self, current: str) -> str | None:
        """The entry before the shown one (the newest, from the draft), or ``None``."""
        if not self.entries:
            return None
        if self.position is None:
            self.draft = current
            self.position = 0
        elif self.position + 1 < len(self.entries):
            self.position += 1
        else:
            return None
        return self.entries[-1 - self.position]

    def next(self) -> str | None:
        """The entry after the shown one, the draft past the newest, or ``None``."""
        if self.position is None:
            return None
        if self.position == 0:
            self.position = None
            return self.draft
        self.position -= 1
        return self.entries[-1 - self.position]


class WrapField(TextField):
    """A :class:`TextField` whose text has lines, folded to the width it is drawn at.

    The owner tells it how it is laid out with :meth:`set_layout` (the drawing
    does, every frame); the keys then move by visual line. Enter is not
    handled here: whether it sends, queues or breaks the line is the owner's
    choice, and Shift+Enter is :meth:`newline`.
    """

    def __init__(self, on_change: Callable[[str], None] | None = None,
                 placeholder: str = "") -> None:
        super().__init__(on_change=on_change, placeholder=placeholder)
        self._width: Callable[[str], float] = lambda s: 7.0 * len(s)
        self._wrap_width = 0.0
        #: The caret's x while Up/Down walk the lines, so a short line in
        #: between does not pull it to the left for good.
        self._goal_x: float | None = None

    def set_layout(self, width: Callable[[str], float], wrap_width: float) -> None:
        """How the text is measured and how wide a line may be."""
        self._width, self._wrap_width = width, float(wrap_width)

    def spans(self) -> list[tuple[int, int]]:
        """The visual lines of the current text (see :func:`wrap_spans`)."""
        return wrap_spans(self._width, self.text, self._wrap_width)

    def insert(self, text: str, typing: bool = False) -> bool:
        """Put *text* in place of the selection, keeping its newlines.

        Tabs become spaces and ``\\r\\n`` a newline; other control characters
        are dropped, as :meth:`TextField.insert` drops them.
        """
        text = str(text).replace("\r\n", "\n").replace("\r", "\n").replace("\t", " ")
        clean = "".join(ch for ch in text if ch == "\n" or (ch >= " " and ch != "\x7f"))
        if not clean and not self.has_selection():
            return False
        lo, hi = self.selection()
        self._replace(lo, hi, clean, typing=typing and bool(clean) and "\n" not in clean)
        return True

    def newline(self) -> None:
        """Break the line at the caret (Shift+Enter)."""
        self.insert("\n")

    def caret_line(self) -> tuple[int, int]:
        """``(line, line_count)`` of the caret."""
        spans = self.spans()
        return line_of(spans, self.cursor), len(spans)

    def _x_in(self, span: tuple[int, int], index: int) -> float:
        start, end = span
        return self._width(self.text[start:min(index, end)])

    def _index_in(self, span: tuple[int, int], x: float) -> int:
        start, end = span
        best, best_d = start, abs(x)
        for i in range(start + 1, end + 1):
            d = abs(self._width(self.text[start:i]) - x)
            if d < best_d:
                best, best_d = i, d
        return best

    def index_at(self, x: float, row: int) -> int:
        """The caret position at *x* pixels into visual line *row*."""
        spans = self.spans()
        row = max(0, min(int(row), len(spans) - 1))
        return self._index_in(spans[row], x)

    def move_line(self, delta: int, extend: bool = False) -> bool:
        """Move the caret *delta* visual lines; ``False`` when there is none that way."""
        spans = self.spans()
        row = line_of(spans, self.cursor)
        target = row + delta
        if not 0 <= target < len(spans):
            return False
        if self._goal_x is None:
            self._goal_x = self._x_in(spans[row], self.cursor)
        goal = self._goal_x
        self.move(self._index_in(spans[target], goal), extend=extend)
        self._goal_x = goal
        return True

    def key(self, key: int, text: str = "", modifiers: int = 0) -> bool:
        """Handle a key: Up/Down/Home/End by visual line, the rest as a field does.

        Returns
        -------
        bool
            Whether the key was consumed. Up on the first line and Down on the
            last are **not**: that is where the owner's history takes over.
        """
        from ..events import CONTROL_MODIFIER, SHIFT_MODIFIER
        from ..keys import KEY_DOWN, KEY_END, KEY_HOME, KEY_UP

        shift = bool(modifiers & SHIFT_MODIFIER)
        if key in (KEY_UP, KEY_DOWN):
            return self.move_line(-1 if key == KEY_UP else 1, extend=shift)
        self._goal_x = None
        if key in (KEY_HOME, KEY_END) and not modifiers & CONTROL_MODIFIER:
            spans = self.spans()
            start, end = spans[line_of(spans, self.cursor)]
            self.move(start if key == KEY_HOME else end, extend=shift)
            return True
        return super().key(key, text, modifiers)
