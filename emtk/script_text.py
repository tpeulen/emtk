"""Text with real sub- and superscripts, drawn on any painter.

Labels of scientific quantities carry scripts -- ``w_{r} [nm]``, ``τ_{D}``,
``x^{2}`` -- and :func:`emtk.mathtext.convert_script_markup` can only turn a
script into a Unicode glyph when one exists: there is a subscript ``r`` but no
subscript ``z`` and none for any capital. Here a script is drawn as what it is, a
smaller run set below or above the line, so every letter works.

:func:`draw_line` is behind every text of :class:`~emtk.drawlist.DrawList`, and with it behind labels,
prose, plots and formulas; it takes Unicode's glyphs where they exist. :func:`draw_script_text` sets every
script itself, for the headers and cells of a table.

The markup is the one :mod:`emtk.mathtext` reads: ``_{…}`` for a subscript,
``^{…}`` for a superscript, braces required (a bare ``_`` in a file name is
text), ``\\_{`` / ``\\^{`` for a literal. A painter that cannot scale its font
(no ``set_font_scale``) gets the Unicode conversion instead.
"""

from __future__ import annotations

import functools
import re
from typing import Any

__all__ = ["SCRIPT_SCALE", "has_scripts", "script_runs", "script_width", "draw_script_text",
           "plain_script_text", "draw_line", "line_width"]

#: Size of a script run relative to the base text.
SCRIPT_SCALE = 0.72
#: How far a subscript drops and a superscript rises, as a fraction of the line height.
_SUB_DROP, _SUP_RISE = 0.22, 0.32

_SCRIPT = re.compile(r"(\\?)([_^])\{([^{}]*)\}")


def has_scripts(text: str) -> bool:
    """Whether *text* holds any ``_{…}`` / ``^{…}`` run."""
    return bool(text) and any(not m.group(1) for m in _SCRIPT.finditer(text))


def script_runs(text: str) -> list[tuple[str, int]]:
    """Split *text* into ``(run, level)``: ``0`` base line, ``-1`` subscript, ``1`` superscript.

    Escaped markup (``\\_{x}``) is returned as literal base text without its backslash.
    """
    runs: list[tuple[str, int]] = []
    at = 0

    def push(run: str, level: int) -> None:
        if not run:
            return
        if runs and runs[-1][1] == level:
            runs[-1] = (runs[-1][0] + run, level)
        else:
            runs.append((run, level))

    for match in _SCRIPT.finditer(text):
        push(text[at:match.start()], 0)
        escape, kind, content = match.groups()
        if escape:
            push(f"{kind}{{{content}}}", 0)
        else:
            push(content, -1 if kind == "_" else 1)
        at = match.end()
    push(text[at:], 0)
    return runs


def plain_script_text(text: str) -> str:
    """*text* with the markup removed: what a reader of the label would say."""
    return "".join(run for run, _level in script_runs(text))


@functools.lru_cache(maxsize=4096)
def drawn_runs(text: str) -> tuple[tuple[str, int], ...]:
    """:func:`script_runs` for a line of text: a script Unicode has glyphs for (``R_{0}``) is part of
    the base line as those glyphs, only the others (``I_{DD}``) are runs of their own.
    """
    if "_{" not in text and "^{" not in text:
        return ((text, 0),)
    from .mathtext import unicode_script

    def glyphs(match: re.Match) -> str:
        escape, kind, content = match.groups()
        mapped = None if escape else unicode_script(content, kind)
        return match.group(0) if mapped is None else mapped

    return tuple(script_runs(_SCRIPT.sub(glyphs, text))) or (("", 0),)


def split_units(text: str, fits=None) -> list[str]:
    """The characters of *text*, a script group with its braces as one: where a line may be broken.

    A group for which ``fits(group)`` is false becomes several, one for each of its words, or of its
    characters where a word is too long as well. :func:`join_units` puts a line together again.
    """
    if "{" not in text:
        return list(text)
    units: list[str] = []
    for unit in re.findall(r"[_^]\{[^{}]*\}|.", text, re.DOTALL):
        if len(unit) == 1 or fits is None or fits(unit):
            units.append(unit)
            continue
        for word in re.findall(r"\s*\S+", unit[2:-1]):
            whole = f"{unit[0]}{{{word}}}"
            units += [whole] if fits(whole) else [f"{unit[0]}{{{c}}}" for c in re.findall(r"\s*\S", word)]
    return units


def join_units(line: str, unit: str) -> str:
    """*line* with *unit* of :func:`split_units` after it; parts of one script are one script again."""
    if len(unit) > 1:
        if not line:
            return f"{unit[0]}{{{unit[2:].lstrip()}"
        if line[-1] == "}" and line.rfind(unit[0] + "{") > line.rfind("}", 0, -1):
            return line[:-1] + unit[2:]
    return line + unit


def split_words(text: str) -> list[str]:
    """``text.split()``, but a script group with a space in it (``T_{open state}``) stays whole."""
    return re.findall(r"(?:[_^]\{[^{}]*\}|\S)+", text) if "{" in text else text.split()


def _scalable(p: Any) -> bool:
    return callable(getattr(p, "set_font_scale", None))


def _font_scale(p: Any) -> float:
    """The scale last given to ``p.set_font_scale`` (a node editor zooms with it, a heading grows)."""
    base = float(getattr(p, "_base_font_scale", 1.0) or 1.0)
    return float(getattr(p, "_font_scale", base)) / base


def _runs_width(p: Any, runs: list[tuple[str, int]]) -> list[float]:
    scale = _font_scale(p)
    widths = []
    for run, level in runs:
        if level:
            p.set_font_scale(scale * SCRIPT_SCALE)
            try:
                widths.append(float(p.text_width(run)))
            finally:
                p.set_font_scale(scale)
        else:
            widths.append(float(p.text_width(run)))
    return widths


def _draw_runs(p: Any, runs, widths, line: float, draw) -> None:
    """Call ``draw(run, along, across, width)`` for every run at its font size: *along* the line from its
    start, *across* it downwards.
    """
    scale, along = _font_scale(p), 0.0
    for (run, level), width in zip(runs, widths):
        if level:
            p.set_font_scale(scale * SCRIPT_SCALE)
            try:
                draw(run, along, line * (_SUB_DROP if level < 0 else -_SUP_RISE), width)
            finally:
                p.set_font_scale(scale)
        else:
            draw(run, along, 0.0, width)
        along += width


def line_width(p: Any, text: str) -> float:
    """Width of *text* as :func:`draw_line` draws it."""
    if "{" not in text:
        return p.text_width(text)
    runs = drawn_runs(text)
    if len(runs) == 1 and not runs[0][1]:
        return p.text_width(runs[0][0])
    if not _scalable(p):
        from .mathtext import convert_script_markup

        return p.text_width(convert_script_markup(text))
    return sum(_runs_width(p, runs))


def draw_line(p: Any, x: float, y: float, text: str, colour: Any, bold: bool = False, *,
              turned: bool = False) -> None:
    """One line of text with its scripts, the upper left corner at *x*, *y*.

    *turned* runs it bottom to top, *x*, *y* then being the lower left corner; the painter needs
    ``text_rotated`` for that.
    """
    from .painter import ALIGN_LEFT, ALIGN_VCENTER

    runs = drawn_runs(text)
    if len(runs) > 1 or runs[0][1]:
        if not _scalable(p):
            from .mathtext import convert_script_markup

            runs = ((convert_script_markup(text), 0),)
    align, h = ALIGN_LEFT | ALIGN_VCENTER, p.line_height()

    def level(run, along, across, width):
        p.text(x + along, y + across, width, h, align, run, colour, bold)

    def upwards(run, along, across, width):
        cx, cy = x + across + h * 0.5, y - along - width * 0.5
        p.text_rotated(cx - width * 0.5, cy - h * 0.5, width, h, align, run, colour, -90.0)

    draw = upwards if turned else level
    if len(runs) == 1 and not runs[0][1]:
        draw(runs[0][0], 0.0, 0.0, p.text_width(runs[0][0]))
        return
    _draw_runs(p, runs, _runs_width(p, runs), h, draw)


def script_width(p: Any, text: str) -> float:
    """Advance width of *text* drawn by :func:`draw_script_text` on *p*."""
    if not has_scripts(text):
        return float(p.text_width(text))
    if not _scalable(p):
        from .mathtext import convert_script_markup

        return float(p.text_width(convert_script_markup(text)))
    return sum(_runs_width(p, script_runs(text)))


def draw_script_text(p: Any, x: float, y: float, w: float, h: float, align: int,
                     text: str, colour: Any) -> None:
    """Draw *text* in the box like ``p.text``, its ``_{…}`` / ``^{…}`` runs as scripts.

    *align* is the painter's flags; horizontal alignment is honoured for the
    whole label, the runs are laid out left to right from there.
    """
    from .painter import ALIGN_HCENTER, ALIGN_LEFT, ALIGN_RIGHT, ALIGN_VCENTER

    if not has_scripts(text):
        p.text(x, y, w, h, align, text, colour)
        return
    if not _scalable(p):
        from .mathtext import convert_script_markup

        p.text(x, y, w, h, align, convert_script_markup(text), colour)
        return
    runs = script_runs(text)
    widths = _runs_width(p, runs)
    total = sum(widths)
    if align & ALIGN_RIGHT:
        x += w - total
    elif align & ALIGN_HCENTER:
        x += (w - total) / 2.0
    flags = ALIGN_LEFT | ((align & ~(ALIGN_RIGHT | ALIGN_HCENTER | ALIGN_LEFT)) or ALIGN_VCENTER)
    _draw_runs(p, runs, widths, float(p.line_height()),
               lambda run, along, across, width: p.text(x + along, y + across, width + 1.0, h, flags, run, colour))
