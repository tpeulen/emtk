"""A sample of a theme: real controls drawn in it, to choose from before it is applied.

::

    for name in theme.THEMES:
        if theme_card(name, name, selected=name == theme.current_theme()):
            theme.apply_theme(name)
        im.same_line()

The card is one button. What it shows (buttons, a check box, a field, a chosen row, a curve) is
drawn by the controls themselves within :func:`emtk.theme.look`, so a card cannot promise what the
theme does not keep.
"""
from __future__ import annotations

import copy
import math

from . import im
from . import style as _style
from . import theme as _theme
from .i18n import tr
from .im_core import Col, ItemFlags, get_current_context

__all__ = ["CARD_SIZE", "card_size", "theme_card"]

#: Width and height of a card at scale 1 in a compact theme.
CARD_SIZE = (208.0, 124.0)

#: The curve of the sample: a decay behind a response of finite width.
_DECAY = tuple(math.exp(-i / 16.0) / (1.0 + math.exp((9.0 - i) * 1.1)) for i in range(72))


def card_size() -> tuple[float, float]:
    """Width and height of a card with the distances in force: :data:`CARD_SIZE`, higher where the
    rows need more room (:class:`emtk.theme.Adjustments`, ``compact=False``)."""
    now, usual = _style.METRICS, _theme.METRICS
    more = sum(times * max(0.0, now[name][1] - usual[name][1])
               for name, times in (("frame_padding", 8.0), ("item_spacing", 4.0), ("window_padding", 2.0)))
    return CARD_SIZE[0], CARD_SIZE[1] + math.ceil(more)


def theme_card(label: str, theme: str | _theme.Theme, size: tuple[float, float] | None = None,
               selected: bool = False) -> bool:
    """A button that shows *theme*, a name or a :class:`emtk.theme.Theme`; True when it is pressed.

    Parameters
    ----------
    label : str
        The name written in the title bar of the sample. What follows ``##`` is not shown and is the
        card's identity, as with every control: each card needs its own.
    theme : str or Theme
        What the sample is drawn in.
    size : tuple of float, optional
        Width and height; :func:`card_size` without one.
    selected : bool
        Whether this is the theme in use: the card has a frame and a tick.
    """
    width, height = size or card_size()
    ctx = get_current_context()
    x, y = im.get_cursor_screen_pos()
    # First, so that the pointer is the card's and not that of a control in the sample.
    pressed = im.invisible_button(label, (width, height))
    hovered, focused = im.is_item_hovered(), im.is_item_focused() and ctx.nav_visible
    card, rows = ctx.last_item(), ctx.layout
    im.push_id(label)
    im.push_item_flag(ItemFlags.NO_TAB_STOP | ItemFlags.NO_NAV, True)
    ctx.layout = copy.copy(rows)        # the sample moves no line of the caller
    try:
        with _theme.look(theme):
            rounding = im.get_style().window_rounding
            _sample(label.split("##", 1)[0], (x, y, width, height))
    finally:
        ctx.layout = rows
        im.pop_item_flag()
        im.pop_id()
        ctx.set_last_item(card)         # for a tooltip of the caller
    colours = im.get_style()
    if selected or hovered or focused:
        colour = colours.color(Col.NAV_HIGHLIGHT if selected or focused else Col.TEXT_DISABLED)
        ctx.draw.add_rect((x - 1.5, y - 1.5), (x + width + 1.5, y + height + 1.5), colour,
                          rounding + 1.0 if rounding else 0.0, thickness=2.0 if selected or focused else 1.0)
    else:
        ctx.draw.add_rect((x, y), (x + width, y + height), colours.color(Col.BORDER), rounding,
                          thickness=1.0)
    return pressed


def _sample(name: str, box: tuple[float, float, float, float]) -> None:
    """The window of the sample, in the theme in force."""
    x, y, width, height = box
    ctx = get_current_context()
    style, draw = im.get_style(), ctx.draw
    pad_x, pad_y = max(style.window_padding[0], 5.0), max(style.window_padding[1], 4.0)
    bar = ctx.p.line_height() + 2.0 * style.frame_padding[1] + 2.0
    rounding = style.window_rounding
    draw.push_clip_rect((x, y), (x + width, y + height), True)
    draw.add_rect_filled((x, y), (x + width, y + height), style.color(Col.WINDOW_BG), rounding)
    draw.add_rect_filled((x, y), (x + width, y + bar), style.color(Col.TITLE_BG_ACTIVE), rounding)
    draw.add_rect_filled((x, y + bar - rounding), (x + width, y + bar), style.color(Col.TITLE_BG_ACTIVE))
    draw.add_text((x + pad_x, y + (bar - ctx.p.line_height()) * 0.5), style.color(Col.TEXT), name)
    draw.pop_clip_rect()
    inner = (x + pad_x, y + bar + pad_y, width - 2.0 * pad_x, height - bar - 2.0 * pad_y)
    im.begin_child(inner, child_id="sample", scrollable=False)
    half = (inner[2] - style.item_spacing[0]) * 0.5
    im.button(tr("Save") + "##sample_main", (half, 0.0), role="primary")
    im.same_line()
    im.button(tr("Open") + "##sample_other", (half, 0.0))
    im.checkbox(tr("Selected") + "##check", True)
    im.same_line(half + style.item_spacing[0])
    im.set_next_item_width(half)
    im.slider_float("##value", 2.5, 0.0, 4.0)
    im.selectable(tr("Lifetime") + "##row", True)
    left = im.get_content_region_avail()[1]
    im.plot_lines("##curve", _DECAY, size=(inner[2], max(12.0, left)))
    im.end_child()
