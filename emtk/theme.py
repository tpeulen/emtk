"""Themes: one look for the whole process -- colours, measures, faces and button colours.

Every colour emtk draws with is a palette name in :mod:`emtk.style` (``WINDOW_BG``,
``TAB``, ``TABLE_ROW_BG``, ``PLOT_GRID`` ...), read by the controls as they draw, and every
measure of the look (corner radius, padding, spacing) an entry of
:data:`emtk.style.METRICS`. A :class:`Theme` has a value for each, the face the interface is
set in, and the colours of the button roles; :func:`apply_theme` switches all of them:

    from emtk import theme
    theme.apply_theme("light")      # every window, dock, table, plot, field and menu
    theme.apply_theme("dark")       # neutral greys, rounded fields, one blue: the default

The shipped themes
------------------
``dark``, ``light``
    The look of an emtk application. Neutral greys that leave the colour to the data, fields
    with round corners, sections as cards, one accent, text in Inter, rows close together -- the
    manner of Blender's interface.
``classic_dark``, ``classic_light``
    The look of Dear ImGui that emtk began with: square fields on near-black (or on white), a
    monospaced face. A program that draws with emtk's painters and applies no theme has
    ``classic_dark``.

An :class:`~emtk.app.ImApp` applies the default theme when nobody has applied one
(:func:`apply_default`); ``$EMTK_THEME`` names another.

What the user changes about it
------------------------------
:class:`Adjustments` lie over whatever theme is chosen: more room between the rows, other corners,
another accent, a tint of the greys, outlines, table lines, shadows (:func:`set_adjustments`).

What it reaches
---------------
- the painter-level controls (they read ``emtk.style`` when they draw);
- an :class:`~emtk.app.ImApp` without a style of its own (a fresh ``Style()`` each frame);
- every :class:`~emtk.im_core.Style` that exists: its colours, and the measures it still has
  as the theme before gave them. A measure that an application set itself stays;
- a text editor without an assigned palette, ImPlot's automatic colours, and the button
  roles (:data:`emtk.style.BUTTON_ROLES`);
- the interface and prose faces and the weight of the interface (``bold_text``), unless the
  user chose their own (:mod:`emtk.fonts`).

An application keeps colours of its own (a plot's data colours) and listens with
:func:`on_change` for what it must re-read.

Contrast
--------
Every theme keeps body text at WCAG AA (4.5:1) on every surface it is drawn on: the window,
popups, fields, tables (both row colours and the header), tabs, menus and title bars.
``tests/test_theme.py`` holds them to it.
"""
from __future__ import annotations

import contextlib
import os
from collections.abc import Iterator
from dataclasses import dataclass, field, replace
from typing import Callable

from . import style as _style
from .theme_adjust import Adjustments, adjusted

__all__ = [
    "THEMES",
    "Adjustments",
    "adjustments",
    "set_adjustments",
    "DEFAULT",
    "ENV",
    "Theme",
    "TEXT_SURFACES",
    "apply_theme",
    "apply_default",
    "apply_stylesheet",
    "available_stylesheets",
    "register_theme",
    "look",
    "current_theme",
    "is_light",
    "on_change",
    "palette_names",
]

#: The theme an application starts in, and the environment variable that names another.
DEFAULT = "dark"
ENV = "EMTK_THEME"


def palette_names() -> list[str]:
    """Every colour name of :mod:`emtk.style` a theme sets."""
    return sorted(
        name for name, value in vars(_style).items()
        if name.isupper() and isinstance(value, tuple) and name != "ROLE_ALIASES"
    )


def _hex(code: str, alpha: int = 255) -> tuple[int, int, int, int]:
    return (int(code[0:2], 16), int(code[2:4], 16), int(code[4:6], 16), alpha)


#: The values :mod:`emtk.style` defines: the dark look of Dear ImGui.
CLASSIC_DARK: dict[str, tuple] = {name: tuple(getattr(_style, name)) for name in palette_names()}

#: Its light counterpart. Neutral greys with a faint blue cast for surfaces, white fields
#: and table rows, dark text, the same accent blue made deeper so it reads on white.
CLASSIC_LIGHT: dict[str, tuple] = {
    "TEXT": (28, 30, 36),
    "DIM": (92, 96, 106),
    "LABEL": (28, 30, 36),
    "LINKED": (52, 72, 180),
    "GOLD": (138, 96, 0),
    "VALUE": (138, 96, 0),
    "TEXT_DISABLED": (128, 130, 138),
    "WINDOW_BG": (243, 244, 246, 255),
    "POPUP_BG": (252, 252, 253, 252),
    "BORDER": (184, 188, 196, 255),
    "FRAME_BG": (255, 255, 255, 255),
    "FRAME_BG_HOVERED": (232, 240, 252, 255),
    "FRAME_BG_ACTIVE": (214, 228, 250, 255),
    "TITLE_BG": (226, 228, 233, 255),
    "TITLE_BG_ACTIVE": (206, 218, 238, 255),
    "MENU_BAR_BG": (234, 236, 240, 255),
    "SCROLLBAR_BG": (236, 238, 241, 255),
    "SCROLLBAR_GRAB": (190, 194, 202, 255),
    "SCROLLBAR_GRAB_HOVERED": (160, 165, 175, 255),
    "SCROLLBAR_GRAB_ACTIVE": (130, 135, 146, 255),
    "CHECK_MARK": (22, 96, 200, 255),
    "SLIDER_GRAB": (44, 110, 200, 255),
    "SLIDER_GRAB_ACTIVE": (22, 96, 200, 255),
    "BUTTON": (224, 228, 234, 255),
    "BUTTON_HOVERED": (190, 208, 238, 255),
    "BUTTON_ACTIVE": (164, 190, 232, 255),
    "HEADER": (214, 226, 244, 255),
    "HEADER_HOVERED": (196, 214, 240, 255),
    "HEADER_ACTIVE": (176, 202, 238, 255),
    "SEPARATOR": (184, 188, 196, 255),
    "SEPARATOR_HOVERED": (90, 150, 230, 220),
    "SEPARATOR_ACTIVE": (22, 96, 200, 255),
    "TAB": (222, 225, 231, 255),
    "TAB_SELECTED": (255, 255, 255, 255),
    "TAB_HOVERED": (190, 208, 238, 255),
    "PLOT_LINES": (96, 100, 110, 255),
    "PLOT_HISTOGRAM": (196, 128, 0, 255),
    "TABLE_HEADER_BG": (228, 231, 236, 255),
    "TABLE_BORDER_STRONG": (176, 181, 190, 255),
    "TABLE_BORDER_LIGHT": (218, 221, 226, 255),
    "TABLE_ROW_BG": (255, 255, 255, 255),
    "TABLE_ROW_BG_ALT": (246, 247, 249, 255),
    "TABLE_HEADER_TEXT": (30, 58, 110),
    "TEXT_LINK": (20, 88, 196, 255),
    "TEXT_SELECTED_BG": (120, 170, 240, 110),
    "DRAG_DROP_TARGET": (220, 140, 0, 230),
    "NAV_CURSOR": (22, 96, 200, 255),
    "MODAL_DIM_BG": (20, 22, 28, 70),
    "HEADER_BG": (206, 218, 238, 255),
    "TRACK_BG": (220, 223, 229, 255),
    "THUMB": (22, 96, 200, 240),
    "THUMB_HELD": (214, 128, 10, 240),
    "ROW_SEL": (176, 202, 238, 255),
    "CHECK_ON": (24, 140, 60),
    "BTN_BG": (224, 228, 234, 255),
    "BTN_HELD": (184, 202, 230, 255),
    "SCROLL_TRACK": (0, 0, 0, 18),
    "SCROLL_THUMB": (150, 155, 166, 200),
    "SCROLL_THUMB_HOT": (106, 114, 130, 230),
    "PLOT_BG": (255, 255, 255, 255),
    "PLOT_FRAME_BG": (0, 0, 0, 8),
    "PLOT_GRID": (0, 0, 0, 26),
    "PLOT_MINOR_GRID": (0, 0, 0, 12),
    "PLOT_TICK_TEXT": (70, 74, 84),
    "PLOT_LABEL_TEXT": (40, 44, 52),
    "PLOT_AXIS_LINE": (150, 155, 165),
    "PLOT_LEGEND_BG": (255, 255, 255, 225),
    "TABLE_BAR": (52, 120, 210, 255),
    "TABLE_BAR_POSITIVE": (22, 96, 200, 255),
    "TABLE_BAR_NEGATIVE": (196, 100, 0, 255),
    "CODE_BG": (236, 238, 242, 255),
    "CODE_INLINE_BG": (0, 0, 0, 16),
    "HEADING_1": (20, 84, 170, 255),
    "HEADING_2": (24, 112, 56, 255),
    "HEADING_3": (150, 92, 0, 255),
    "HEADING_4": (40, 44, 52, 255),
    "TEXT_NOTE": (20, 90, 180, 255),
    "TEXT_TIP": (24, 116, 56, 255),
    "TEXT_WARNING": (150, 90, 0, 255),
    "TEXT_DANGER": (176, 36, 36, 255),
    "TEXT_QUOTE": (80, 88, 104, 255),
    "CARD_BG": (252, 252, 253, 252),
    "WORKSPACE_BG": (228, 230, 234, 255),
    "HOST_BG": (214, 217, 223, 255),
    "WATERMARK": (0, 0, 0, 16),
    "PANEL_HEADER": (224, 228, 234, 255),
    "PANEL_HEADER_HOVERED": (190, 208, 238, 255),
    "PANEL_HEADER_ACTIVE": (164, 190, 232, 255),
    "CHECK_BG_ON": (255, 255, 255, 255),
    "CHECK_BORDER": (184, 188, 196, 255),
    "ROW_HOVERED": (214, 226, 244, 255),
    "SPLITTER": (184, 188, 196, 255),
    "CHECK_MARK_ON": (25, 103, 210, 255),
    "MENU_ITEM_HOVERED": (196, 214, 240, 255),
    "AREA_GAP": (214, 217, 223, 255),
    "SHADOW": (0, 0, 0, 72),
}

#: Neutral greys, from the gaps between the areas (darkest) over fields and areas to buttons
#: (lightest), so that what is raised is lighter. One blue for what is chosen or running.
DARK: dict[str, tuple] = {
    **CLASSIC_DARK,
    "TEXT": (230, 230, 230),
    "DIM": (166, 166, 166),
    "LABEL": (196, 196, 196),
    "LINKED": (150, 175, 255),
    "GOLD": (143, 184, 245),  # the text cursor and what has the keyboard
    "VALUE": (230, 230, 230),
    "TEXT_DISABLED": (136, 136, 136),
    "WINDOW_BG": _hex("303030"),
    "POPUP_BG": _hex("1f1f1f", 250),
    "BORDER": _hex("4a4a4a"),
    "FRAME_BG": _hex("1e1e1e"),
    "FRAME_BG_HOVERED": _hex("202b40"),
    "FRAME_BG_ACTIVE": _hex("161616"),
    "TITLE_BG": _hex("252525"),
    "TITLE_BG_ACTIVE": _hex("2b2b2b"),
    "MENU_BAR_BG": _hex("1f1f1f"),
    "SCROLLBAR_BG": _hex("282828", 0),
    "SCROLLBAR_GRAB": _hex("5a5a5a"),
    "SCROLLBAR_GRAB_HOVERED": _hex("707070"),
    "SCROLLBAR_GRAB_ACTIVE": _hex("868686"),
    "CHECK_MARK": _hex("71a8ff"),
    "SLIDER_GRAB": _hex("4772b3"),
    "SLIDER_GRAB_ACTIVE": _hex("5680c2"),
    "BUTTON": _hex("505050"),
    "BUTTON_HOVERED": _hex("676767"),
    "BUTTON_ACTIVE": _hex("3d66a5"),
    "HEADER": _hex("375482"),
    "HEADER_HOVERED": _hex("474747"),
    "HEADER_ACTIVE": _hex("3d66a5"),
    "SEPARATOR": _hex("404040"),
    "SEPARATOR_HOVERED": _hex("4772b3", 220),
    "SEPARATOR_ACTIVE": _hex("5680c2"),
    "TAB": _hex("1f1f1f"),
    "TAB_SELECTED": _hex("303030"),
    "TAB_HOVERED": _hex("3a3a3a"),
    "PLOT_LINES": (190, 190, 190, 255),
    "PLOT_HISTOGRAM": _hex("5e8fd6"),
    "TABLE_HEADER_BG": _hex("262626"),
    "TABLE_BORDER_STRONG": _hex("3c3c3c"),
    "TABLE_BORDER_LIGHT": _hex("303030"),
    "TABLE_ROW_BG": _hex("262626"),
    "TABLE_ROW_BG_ALT": _hex("292929"),
    "TABLE_HEADER_TEXT": (166, 166, 166),
    "TEXT_LINK": _hex("7eb0ff"),
    "TEXT_SELECTED_BG": _hex("4772b3", 150),
    "DRAG_DROP_TARGET": (255, 176, 60, 230),
    "NAV_CURSOR": _hex("71a8ff"),
    "MODAL_DIM_BG": (0, 0, 0, 110),
    "HEADER_BG": _hex("262626"),
    "TRACK_BG": _hex("1e1e1e"),
    "THUMB": _hex("4772b3"),
    "THUMB_HELD": _hex("71a8ff"),
    "ROW_SEL": _hex("375482"),
    "CHECK_ON": (120, 200, 130),
    "BTN_BG": _hex("505050"),
    "BTN_HELD": _hex("3d66a5"),
    "SCROLL_TRACK": (255, 255, 255, 14),
    "SCROLL_THUMB": (112, 112, 112, 190),
    "SCROLL_THUMB_HOT": (150, 150, 150, 235),
    "PLOT_BG": _hex("1e1e1e"),
    "PLOT_FRAME_BG": (0, 0, 0, 0),
    "PLOT_GRID": (255, 255, 255, 22),
    "PLOT_MINOR_GRID": (255, 255, 255, 9),
    "PLOT_TICK_TEXT": (172, 172, 172),
    "PLOT_LABEL_TEXT": (208, 208, 208),
    "PLOT_AXIS_LINE": (96, 96, 96),
    "PLOT_LEGEND_BG": _hex("282828", 220),
    "TABLE_BAR": _hex("4f7fc4"),
    "TABLE_BAR_POSITIVE": _hex("5a94e6"),
    "TABLE_BAR_NEGATIVE": (224, 142, 56, 255),
    "CODE_BG": _hex("1c1c1c"),
    "CODE_INLINE_BG": (255, 255, 255, 22),
    "HEADING_1": (240, 240, 240, 255),
    "HEADING_2": (240, 240, 240, 255),
    "HEADING_3": (222, 222, 222, 255),
    "HEADING_4": (204, 204, 204, 255),
    "TEXT_NOTE": _hex("8ab8ff"),
    "TEXT_TIP": (140, 212, 150, 255),
    "TEXT_WARNING": (235, 185, 95, 255),
    "TEXT_DANGER": (245, 120, 116, 255),
    "TEXT_QUOTE": (176, 176, 176, 255),
    "CARD_BG": _hex("282828", 250),
    "HOST_BG": _hex("191919"),
    "WORKSPACE_BG": _hex("1c1c1c"),
    "WATERMARK": (255, 255, 255, 12),
    "PANEL_HEADER": _hex("303030", 0),
    "PANEL_HEADER_HOVERED": _hex("464646"),
    "PANEL_HEADER_ACTIVE": _hex("505050"),
    "CHECK_BG_ON": _hex("4772b3"),
    "CHECK_BORDER": _hex("7c7c7c"),
    "ROW_HOVERED": _hex("363636"),
    "SPLITTER": _hex("404040", 0),
    "CHECK_MARK_ON": _hex("ffffff"),
    "MENU_ITEM_HOVERED": _hex("3d66a5"),
    "AREA_GAP": _hex("191919"),
    "SHADOW": (0, 0, 0, 110),
}

#: The same order by day: grey gaps, light areas, white fields.
LIGHT: dict[str, tuple] = {
    **CLASSIC_LIGHT,
    "TEXT": (32, 32, 32),
    "DIM": (92, 92, 92),
    "LABEL": (72, 72, 72),
    "GOLD": (31, 87, 176),
    "VALUE": (32, 32, 32),
    "TEXT_DISABLED": (126, 126, 126),
    "WINDOW_BG": _hex("efefef"),
    "POPUP_BG": _hex("fbfbfb", 252),
    "BORDER": _hex("c2c2c2"),
    "FRAME_BG": _hex("ffffff"),
    "FRAME_BG_HOVERED": _hex("e6eefc"),
    "FRAME_BG_ACTIVE": _hex("d6e4fb"),
    "TITLE_BG": _hex("dcdcdc"),
    "TITLE_BG_ACTIVE": _hex("e4e4e4"),
    "MENU_BAR_BG": _hex("e0e0e0"),
    "SCROLLBAR_BG": _hex("e6e6e6", 0),
    "SCROLLBAR_GRAB": _hex("b8b8b8"),
    "SCROLLBAR_GRAB_HOVERED": _hex("9e9e9e"),
    "SCROLLBAR_GRAB_ACTIVE": _hex("848484"),
    "CHECK_MARK": _hex("2f66c0"),
    "SLIDER_GRAB": _hex("5b8bd6"),
    "SLIDER_GRAB_ACTIVE": _hex("3f73c4"),
    "BUTTON": _hex("d9d9d9"),
    "BUTTON_HOVERED": _hex("c3c3c3"),
    "BUTTON_ACTIVE": _hex("a9c4f0"),
    "HEADER": _hex("bcd2f5"),
    "HEADER_HOVERED": _hex("d6deea"),
    "HEADER_ACTIVE": _hex("9dbbee"),
    "SEPARATOR": _hex("d4d4d4"),
    "TAB": _hex("dcdcdc"),
    "TAB_SELECTED": _hex("efefef"),
    "TAB_HOVERED": _hex("e8e8e8"),
    "TABLE_HEADER_BG": _hex("ffffff"),
    "TABLE_BORDER_STRONG": _hex("d6d6d6"),
    "TABLE_BORDER_LIGHT": _hex("ebebeb"),
    "TABLE_ROW_BG": _hex("ffffff"),
    "TABLE_ROW_BG_ALT": _hex("fafafa"),
    "TABLE_HEADER_TEXT": (92, 92, 92),
    "HEADER_BG": _hex("ffffff"),
    "TRACK_BG": _hex("ffffff"),
    "THUMB": _hex("5b8bd6"),
    "THUMB_HELD": _hex("3f73c4"),
    "ROW_SEL": _hex("bcd2f5"),
    "BTN_BG": _hex("d9d9d9"),
    "BTN_HELD": _hex("a9c4f0"),
    "SCROLL_TRACK": (0, 0, 0, 14),
    "PLOT_FRAME_BG": (0, 0, 0, 0),
    "PLOT_TICK_TEXT": (84, 84, 84),
    "PLOT_LABEL_TEXT": (52, 52, 52),
    "PLOT_AXIS_LINE": (170, 170, 170),
    "CODE_BG": _hex("e8e8e8"),
    "HEADING_1": (24, 24, 24, 255),
    "HEADING_2": (24, 24, 24, 255),
    "HEADING_3": (48, 48, 48, 255),
    "HEADING_4": (64, 64, 64, 255),
    "TEXT_QUOTE": (92, 92, 92, 255),
    "CARD_BG": _hex("f8f8f8", 252),
    "WORKSPACE_BG": _hex("d2d2d2"),
    "HOST_BG": _hex("c9c9c9"),
    "PANEL_HEADER": _hex("efefef", 0),
    "PANEL_HEADER_HOVERED": _hex("d9d9d9"),
    "PANEL_HEADER_ACTIVE": _hex("cecece"),
    "CHECK_BG_ON": _hex("4a7fd0"),
    "CHECK_BORDER": _hex("868686"),
    "ROW_HOVERED": _hex("edf2fb"),
    "SPLITTER": _hex("d4d4d4", 0),
    "CHECK_MARK_ON": _hex("ffffff"),
    "MENU_ITEM_HOVERED": _hex("bcd2f5"),
    "AREA_GAP": _hex("c9c9c9"),
    "SHADOW": (0, 0, 0, 60),
}

#: The measures :mod:`emtk.style` defines, and those of the round look.
CLASSIC_METRICS: dict = dict(_style.METRICS)
METRICS: dict = {
    **CLASSIC_METRICS,
    # Corners just off square: a pixel or two that do not eat into a caption or a cell.
    "frame_rounding": 2.0,
    "grab_rounding": 2.0,
    "window_rounding": 3.0,
    "area_rounding": 3.0,
    "tab_rounding": 2.0,
    "check_size": 0.8,
    "row_rounding": 1.0,
    "window_border_size": 1.0,
    # Compact: with Inter at the usual size a field is 17 high and its row 19, all of which is hit
    # (a row of Blender's is 20 high, or 22 with the gap, for text of the same size).
    "frame_padding": (4.0, 2.05),
    "item_spacing": (3.0, 2.0),
    "item_inner_spacing": (3.0, 1.0),
    "touch_extra_padding": (0.0, 2.0),
    "indent": 14.0,
    "column_spacing": 8.0,
    "form_columns": 3,
    "number_digits": 8,
    "group_spacing": 2.0,
    "section_spacing": 4.0,
    "rule_padding": 1.0,
    "window_padding": (5.0, 4.0),
    "dock_padding": 5.0,
    "dock_gap": 2.0,
    "dialog_padding": 5.0,
    "menu_padding": 5.0,
    "tooltip_padding": 5.0,
    "scrollbar_rest": 4.0,
    "cell_padding": (3.0, 1.0),
    "plot_padding": (4.0, 3.0),
    "plot_label_padding": (3.0, 2.0),
    "legend_padding": (4.0, 4.0),
    "legend_inner_padding": (3.0, 2.0),
    "window_shadow_size": 8.0,
    "soft_shadow": True,
    "slider_fill": True,
    "tab_underline": True,
    "plot_on_window": True,
    "accent_tint": 0.0,
    "accent_line": 0.6,
    "area_border": 0.0,
    "table_lines": False,
    "panel_headers": True,
    "bold_text": True,
}

#: The measures of density when the user wants more room (:class:`Adjustments`, ``compact=False``): a
#: field is 20 high at the usual size and its row 24.
ROOMY: dict = {
    "frame_padding": (6.0, 3.6),
    "item_spacing": (6.0, 4.0),
    "item_inner_spacing": (5.0, 2.0),
    "touch_extra_padding": (0.0, 3.0),
    "indent": 18.0,
    "column_spacing": 12.0,
    "group_spacing": 5.0,
    "section_spacing": 8.0,
    "rule_padding": 3.0,
    "window_padding": (9.0, 8.0),
    "dock_padding": 8.0,
    "dock_gap": 4.0,
    "dialog_padding": 10.0,
    "menu_padding": 8.0,
    "tooltip_padding": 7.0,
    "cell_padding": (5.0, 3.0),
    "plot_padding": (8.0, 6.0),
    "plot_label_padding": (5.0, 4.0),
    "legend_padding": (8.0, 8.0),
    "legend_inner_padding": (5.0, 4.0),
}

CLASSIC_ROLES: dict = dict(_style.BUTTON_ROLES)


def _roles(primary, success, danger, warning) -> dict[str, _style.ThemedButtonRole]:
    """Button roles from four ``(filled, hovered, held)`` triples of one theme; a fourth colour is
    the label of a button that is filled only under the pointer."""
    made = {}
    for name, codes in (("primary", primary), ("success", success), ("danger", danger),
                        ("warning", warning)):
        role = _style.ButtonRole(*(_hex(code) for code in codes[:3]),
                                 quiet=_hex(codes[3]) if len(codes) > 3 else None)
        made[name] = _style.ThemedButtonRole(dark=role, light=role)
    return made


@dataclass(frozen=True)
class Theme:
    """One look: a colour for every palette name, the measures, the faces, the button roles.

    ``replace(theme, metrics={...})`` and :func:`register_theme` make another from one.
    """

    palette: dict = field(default_factory=dict)
    #: What differs from the round look (:data:`emtk.style.METRICS` names).
    metrics: dict = field(default_factory=dict)
    #: The faces of the ``ui`` and the ``prose`` role (:mod:`emtk.fonts`), as family chains.
    ui_font: str = "Inter, sans-serif"
    prose_font: str = "Inter, sans-serif"
    #: The colours of ``primary``, ``success``, ``danger`` and ``warning`` buttons.
    roles: dict = field(default_factory=dict)

    def __iter__(self) -> Iterator:
        """``palette, border = THEMES[name]``."""
        return iter((self.palette, float(self.metrics.get("frame_border_size", 0.0))))


#: Theme name -> :class:`Theme`.
THEMES: dict[str, Theme] = {
    "dark": Theme(DARK, METRICS, roles=_roles(
        ("3f619a", "4a72b0", "334f80"), ("3a6646", "467a55", "2e5238"),
        ("964040", "a84a4a", "7a3232", "ffaea9"), ("835a18", "946820", "6b4912", "f0c070"))),
    "light": Theme(LIGHT, {**METRICS, "frame_border_size": 1.0}, roles=_roles(
        ("4370b8", "365fa3", "2c4f88"), ("3f7650", "325f40", "274b32"),
        ("b04040", "963434", "7c2a2a", "9c2b2b"), ("8f5f10", "7a500c", "644208", "6e4806"))),
    "classic_dark": Theme(CLASSIC_DARK, CLASSIC_METRICS, "monospace", "", CLASSIC_ROLES),
    "classic_light": Theme(CLASSIC_LIGHT, {**CLASSIC_METRICS, "frame_border_size": 1.0},
                           "monospace", "", CLASSIC_ROLES),
}

#: Surfaces body text (``TEXT``) is drawn on; each must keep it at 4.5:1 in every theme.
TEXT_SURFACES = (
    "WINDOW_BG", "POPUP_BG", "FRAME_BG", "TITLE_BG", "TITLE_BG_ACTIVE", "MENU_BAR_BG",
    "BUTTON", "HEADER", "TAB", "TAB_SELECTED", "TABLE_HEADER_BG", "TABLE_ROW_BG",
    "TABLE_ROW_BG_ALT", "CARD_BG", "CODE_BG", "BTN_BG", "HEADER_BG",
    # and the same under the pointer, held and selected
    "FRAME_BG_HOVERED", "FRAME_BG_ACTIVE", "BUTTON_HOVERED", "BUTTON_ACTIVE",
    "HEADER_HOVERED", "HEADER_ACTIVE", "TAB_HOVERED", "ROW_SEL",
)

_current = "classic_dark"
_applied = False
_listeners: list[Callable[[str], None]] = []
#: What the user changes about every theme, and the theme in effect without it: ``(theme, finish)``.
_adjustments = Adjustments()
_plain: tuple | None = None
#: ``(id of a theme, adjustments)`` -> ``(the theme, the adjusted one)``: a page of samples asks for each
#: in every frame.
_made: dict[tuple, tuple] = {}


def current_theme() -> str:
    """The name of the theme in effect (``"classic_dark"`` until one is applied)."""
    return _current


def is_light() -> bool:
    """Whether the theme in effect is a light one (judged by its window background)."""
    return not _style.is_dark(_style.WINDOW_BG)


def adjustments() -> Adjustments:
    """What the user changes about every theme (:func:`set_adjustments`)."""
    return _adjustments


def set_adjustments(changes: Adjustments) -> Adjustments:
    """Lay *changes* over the theme in effect and over every one that is applied later.

    The windows take them at once and the listeners of :func:`on_change` hear of it. Returns the
    adjustments they replace; ``set_adjustments(Adjustments())`` brings the plain theme back.
    """
    global _adjustments
    previous, _adjustments = _adjustments, changes
    if _plain is not None and changes != previous:
        _install(_current, _plain[0], finish=_plain[1])
    return previous


def _with_adjustments(theme: Theme) -> Theme:
    """*theme* as the user wants it."""
    if _adjustments == Adjustments():
        return theme
    key = (id(theme), _adjustments)
    if key not in _made:
        if len(_made) >= 64:
            _made.clear()
        _made[key] = (theme, adjusted(theme, _adjustments, ROOMY, (METRICS, CLASSIC_METRICS)))
    return _made[key][1]


def on_change(callback: Callable[[str], None]) -> Callable[[], None]:
    """Call *callback(name)* after every :func:`apply_theme`; returns the unsubscribe function."""
    _listeners.append(callback)

    def unsubscribe() -> None:
        if callback in _listeners:
            _listeners.remove(callback)

    return unsubscribe


def apply_theme(name: str, styles=()) -> str:
    """Make theme *name* the process's look; returns the name of the theme it replaced.

    Parameters
    ----------
    name : str
        A key of :data:`THEMES` (``"dark"``, ``"light"``, ``"classic_dark"``, ...).
    styles : iterable of emtk.im_core.Style
        Styles that already exist and should take the theme too. Every style of the process
        is known here, so an application rarely has to name one.

    Raises
    ------
    KeyError
        For a name that is not a theme -- a typo in a settings file must say so.
    """
    if name not in THEMES:
        raise KeyError(f"{name!r} is not a theme ({', '.join(sorted(THEMES))})")
    theme = THEMES[name]
    missing = set(palette_names()) - set(theme.palette)
    if missing:
        raise KeyError(f"theme {name!r} has no value for {sorted(missing)}")
    return _install(name, theme, styles)


def _install(name: str, theme: Theme, styles=(), finish=None) -> str:
    """Make *theme* the look and call it *name*; *finish* runs before the listeners hear of it."""
    global _current, _applied, _plain
    from . import fonts as _fonts  # noqa: PLC0415
    from .im_core import _ACTIVE_STYLES, _default_colors  # noqa: PLC0415

    _plain = (theme, finish)
    theme = _with_adjustments(theme)
    previous = _current
    before = dict(_style.METRICS)
    _style.use_palette(theme.palette)
    _style.use_metrics({**METRICS, **theme.metrics})
    _style.BUTTON_ROLES.update({**CLASSIC_ROLES, **theme.roles})
    _fonts.set_theme_faces(theme.ui_font, theme.prose_font, _style.METRICS["bold_text"])
    colours = _default_colors()
    for style in set(styles or ()) | set(_ACTIVE_STYLES):
        if style is None:
            continue
        style.colors.update(colours)
        style.window_shadow_color = tuple(_style.SHADOW)
        for key, value in _style.METRICS.items():
            # what an application set itself is not the theme's to change
            if hasattr(style, key) and getattr(style, key) == before[key]:
                setattr(style, key, value)
    if finish is not None:
        finish()
    _reset_implot(before)
    _current, _applied = name, True
    for callback in list(_listeners):
        callback(name)
    return previous


def apply_default() -> str:
    """Apply the theme an application starts in, unless one was applied; returns the one in effect.

    :data:`DEFAULT`, or the theme ``$EMTK_THEME`` names. A host calls this before it draws its
    first frame; an application that applied a theme before keeps it.
    """
    if not _applied:
        name = os.environ.get(ENV, "").strip()
        apply_theme(name if name in THEMES else DEFAULT)
    return _current


@contextlib.contextmanager
def look(theme: str | Theme) -> Iterator[Theme]:
    """Draw what is drawn inside in *theme*, a name or a :class:`Theme`; the rest of the frame keeps its own.

    For a sample of a theme before it is chosen (:mod:`emtk.theme_preview`). It is a matter of the
    immediate-mode context that draws: nothing is applied and no listener hears of it. Everything
    opened inside is to be closed inside. A face the user has chosen for the interface stays, and so do
    the :class:`Adjustments`: the sample is what choosing the theme gives.

    ::

        with theme.look("light"):
            im.button("As it looks in light")
    """
    from . import fonts as _fonts  # noqa: PLC0415
    from .im_core import _default_colors, get_current_context  # noqa: PLC0415
    from .im_widgets import pop_font, push_font  # noqa: PLC0415
    from .layout import LayoutStyle  # noqa: PLC0415

    made = _with_adjustments(THEMES[theme] if isinstance(theme, str) else theme)
    context = get_current_context()
    style, layout = context.style, context.layout
    kept = {key: getattr(style, key) for key in _style.METRICS if hasattr(style, key)}
    colours, shadow, rows = dict(style.colors), style.window_shadow_color, layout.style
    roles, before = dict(_style.BUTTON_ROLES), dict(_style.METRICS)
    palette = _style.use_palette(made.palette)
    _style.use_metrics({**METRICS, **made.metrics})
    try:
        _style.BUTTON_ROLES.update({**CLASSIC_ROLES, **made.roles})
        style.colors.update(_default_colors())
        style.window_shadow_color = tuple(_style.SHADOW)
        for key in kept:
            setattr(style, key, _style.METRICS[key])
        layout.style = LayoutStyle()
        _plot_measures(before)
        font = _fonts.role_font("ui")
        chosen = _fonts.config().ui
        if chosen.family == "theme":
            font["family"] = made.ui_font
        if chosen.bold is None:         # the user leaves the weight to the theme
            font["bold"] = bool(_style.METRICS["bold_text"])
        push_font(font)
        try:
            yield made
        finally:
            pop_font()
    finally:
        inside = dict(_style.METRICS)
        _style.use_palette(palette)
        _style.use_metrics(before)
        _style.BUTTON_ROLES.clear()
        _style.BUTTON_ROLES.update(roles)
        style.colors.clear()
        style.colors.update(colours)
        style.window_shadow_color = shadow
        for key, value in kept.items():
            setattr(style, key, value)
        layout.style = rows
        _plot_measures(inside)


def _reset_implot(before: dict) -> None:
    """Put ImPlot back on its automatic colours, which follow the immediate-mode style, and on the
    measures of the theme where it still has those of the theme *before*."""
    for plots, style in _plot_styles():
        if plots is not None:
            plots.style_colors_auto(style)
    _plot_measures(before)


def _plot_styles() -> list[tuple]:
    """The modules of plots in use, each with its style."""
    import sys  # noqa: PLC0415

    internal = sys.modules.get("emtk.implot_internal")
    if internal is None:            # no plot was imported yet
        return []
    # the context of plots is made with the first module that knows axes, `emtk.implot` may come later
    implot, implot3d = sys.modules.get("emtk.implot"), sys.modules.get("emtk.implot3d")
    found = [(implot, internal.gp.style)]
    # a host has a context of 3D plots of its own; those made in a frame may share one style
    styles = {id(context.style): context.style for context in getattr(implot3d, "_CONTEXTS", ())}
    return found + [(implot3d, style) for style in styles.values()]


def _plot_measures(before: dict) -> None:
    """Give the plots the measures in force where they still have those of the theme *before*."""
    import sys  # noqa: PLC0415

    for _plots, style in _plot_styles():
        for name, measure in sys.modules["emtk.implot_internal"].STYLE_MEASURES.items():
            if getattr(style, name) == before[measure]:
                setattr(style, name, _style.METRICS[measure])


def register_theme(name: str, palette: dict[str, tuple] | Theme, frame_border: float | None = None,
                   base: str = DEFAULT, **changes) -> Theme:
    """Register or replace a theme in :data:`THEMES`; returns it.

    Parameters
    ----------
    name : str
    palette : dict or Theme
        A theme, or the colours in which it differs from *base*.
    frame_border : float, optional
        The outline of fields, short for ``metrics={"frame_border_size": ...}``.
    base : str
        The theme everything else is taken from.
    **changes
        Other fields of :class:`Theme`; ``metrics`` and ``roles`` are laid over those of *base*.
    """
    if isinstance(palette, Theme):
        THEMES[name] = palette
        return palette
    start = THEMES[base]
    metrics = {**start.metrics, **changes.pop("metrics", {})}
    if frame_border is not None:
        metrics["frame_border_size"] = float(frame_border)
    roles = {**start.roles, **changes.pop("roles", {})}
    THEMES[name] = replace(start, palette={**start.palette, **palette}, metrics=metrics,
                           roles=roles, **changes)
    return THEMES[name]


def apply_stylesheet(source_or_path, name: str = "custom", styles=()) -> str:
    """Parse a CSS or QSS stylesheet and apply it globally to EMTK."""
    from .stylesheet import apply_stylesheet as _apply_stylesheet  # noqa: PLC0415

    return _apply_stylesheet(source_or_path, name=name, styles=styles)


def available_stylesheets() -> list[str]:
    """Return names of all shipped EMTK native stylesheets (without .css extension)."""
    from .styles import available_stylesheets as _avail  # noqa: PLC0415

    return _avail()

