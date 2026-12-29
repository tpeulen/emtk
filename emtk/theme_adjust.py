"""What a user changes about whatever theme is chosen: spacing, corners, accent, tint, outlines, shadows.

:class:`Adjustments` lie over a theme and belong to none, so they stay when another theme is chosen::

    from emtk import theme

    theme.set_adjustments(theme.Adjustments(compact=False, accent="#2f8f5b"))
    theme.apply_theme("light")      # light, with room between the rows and a green accent

A colour that is given here lends its hue and its saturation, never its brightness: each colour of the
theme is replaced by one as bright as itself. The contrast of text to what it stands on is therefore that
of the theme, whatever colour is picked.
"""
from __future__ import annotations

import colorsys
from dataclasses import dataclass, replace

from . import style as _style

__all__ = ["Adjustments", "adjusted", "like", "recoloured"]

#: Colours that say something -- a warning, a success, a target -- and keep their hue in every accent.
MEANINGS = frozenset({
    "TEXT_WARNING", "TEXT_DANGER", "TEXT_TIP", "CHECK_ON", "DRAG_DROP_TARGET", "THUMB_HELD",
    "TABLE_BAR_NEGATIVE",
})
#: The strongest tint of the greys: this part of the saturation of the colour that is given.
TINT_SHARE = 0.3
#: How far, in degrees, the hue of a colour may be from the theme's accent and still belong to it.
ACCENT_REACH = 16.0


@dataclass(frozen=True)
class Adjustments:
    """Changes to every theme; ``None`` leaves the matter to the theme.

    Raises
    ------
    ValueError
        For a colour that cannot be read or a negative radius.
    """

    #: Rows close together, as the themes are made. ``False``: more room in and between the controls.
    compact: bool = True
    #: Corner radius of fields, buttons and tabs in pixels; windows and docks have one pixel more.
    corners: float | None = None
    #: The colour of what is chosen, ticked or the main button: ``"#rrggbb"`` or ``(r, g, b)``.
    accent: str | tuple | None = None
    #: The colour the greys lean to.
    tint: str | tuple | None = None
    #: A line round fields, tables, tool bars and lists.
    outlines: bool | None = None
    #: Lines between the columns of a table, and round it.
    table_lines: bool | None = None
    #: Shadows of windows, menus and dialogs.
    shadows: bool | None = None

    def __post_init__(self) -> None:
        if self.corners is not None and not float(self.corners) >= 0.0:
            raise ValueError(f"corners are {self.corners!r}: a radius is 0 or more")
        for name in ("accent", "tint"):
            value = getattr(self, name)
            if value is not None:       # one spelling, so that equal colours are equal adjustments
                object.__setattr__(self, name, _rgb(value))


def _rgb(value) -> tuple[int, int, int]:
    """``(r, g, b)`` of a colour in any spelling of a style sheet, or as a tuple."""
    if isinstance(value, str):
        from .stylesheet import parse_color  # noqa: PLC0415 - it reads the themes

        value = parse_color(value)
    return _style.parse_colour(value)[:3]


def _hls(colour) -> tuple[float, float, float]:
    """``(hue in degrees, lightness, saturation)`` of a colour."""
    hue, level, saturation = colorsys.rgb_to_hls(*(float(v) / 255.0 for v in tuple(colour)[:3]))
    return hue * 360.0, level, saturation


def like(colour, hue: float, saturation: float, strongest: float = 1.0) -> tuple:
    """The colour of *hue* (degrees) and *saturation* that is as bright as *colour*; its alpha stays.

    *strongest* limits how far its channels lie apart (0 .. 1): a pale green of the saturation of a
    pale blue is a much louder colour.
    """
    wanted, low, high = _style.relative_luminance(colour), 0.0, 1.0
    found = tuple(colour)[:3]
    for _ in range(24):
        level = (low + high) / 2.0
        spread = 1.0 - abs(2.0 * level - 1.0)       # what a saturation of 1 has at this lightness
        strength = min(saturation, strongest / spread) if spread > 0.0 else saturation
        found = tuple(round(255.0 * v) for v in colorsys.hls_to_rgb(hue / 360.0, level, strength))
        low, high = (level, high) if _style.relative_luminance(found) < wanted else (low, level)
    return (*found, *tuple(colour)[3:])


def _is_grey(colour) -> bool:
    """Whether *colour* is a grey of a theme: neutral, or with the faint hue of a tinted theme."""
    _hue, _level, saturation = _hls(colour)
    return max(colour[:3]) - min(colour[:3]) <= 6 or saturation <= 0.3


def _main_button(theme):
    """The primary button of *theme*, or ``None``: it has the accent in its purest form."""
    role = theme.roles.get("primary") or _style.BUTTON_ROLES.get("primary")
    return None if role is None else role.resolve(theme.palette["WINDOW_BG"])


def recoloured(theme, accent=None, tint=None):
    """*theme* with another accent, and with its greys leaning to *tint*; each colour as bright as before."""
    button = _main_button(theme)
    own = None if button is None else _hls(button.fill)[0]
    light = not _style.is_dark(theme.palette["WINDOW_BG"])
    accent = None if accent is None else _hls(_rgb(accent))
    tint = None if tint is None else _hls(_rgb(tint))

    def one(colour):
        hue, level, saturation = _hls(colour)
        if _is_grey(colour):
            # surfaces only: text stays neutral, on dark ground as on light
            surface = level > 0.55 if light else level < 0.45
            return like(colour, tint[0], tint[2] * TINT_SHARE) if tint and surface else colour
        if accent and own is not None and abs((hue - own + 180.0) % 360.0 - 180.0) <= ACCENT_REACH:
            if level < 0.55:
                return like(colour, accent[0], accent[2])
            pale = (max(colour[:3]) - min(colour[:3])) / 255.0
            return like(colour, accent[0], min(1.0, accent[2] * 1.4), pale)
        return colour

    palette = {name: colour if name in MEANINGS else one(colour) for name, colour in theme.palette.items()}
    roles = dict(theme.roles)
    if accent and button is not None:
        button = replace(button, **{state: one(getattr(button, state)) for state in ("fill", "hovered", "active")})
        roles["primary"] = _style.ThemedButtonRole(dark=button, light=button)
    return replace(theme, palette=palette, roles=roles)


def adjusted(theme, changes: Adjustments, roomy: dict, usual: tuple[dict, ...]):
    """*theme* with *changes*; *theme* itself when there are none.

    Parameters
    ----------
    theme : emtk.theme.Theme
    changes : Adjustments
    roomy : dict
        The measures of a look that is not compact.
    usual : tuple of dict
        The measures of the shipped themes. A measure that a style sheet set to anything else is the
        choice of its author and stays.
    """
    if changes == Adjustments():
        return theme
    metrics = {**usual[0], **theme.metrics}
    if not changes.compact:
        metrics.update({name: value for name, value in roomy.items()
                        if any(metrics[name] == known[name] for known in usual)})
    if changes.corners is not None:
        radius = float(changes.corners)
        outer = radius + 1.0 if radius else 0.0
        metrics.update(frame_rounding=radius, grab_rounding=radius, tab_rounding=radius,
                       row_rounding=radius * 0.5, window_rounding=outer, area_rounding=outer)
    if changes.outlines is not None:
        metrics.update(frame_border_size=float(changes.outlines), area_border=float(changes.outlines))
    if changes.table_lines is not None:
        metrics["table_lines"] = bool(changes.table_lines)
    if changes.shadows is not None:
        size = metrics["window_shadow_size"] or usual[0]["window_shadow_size"]
        metrics["window_shadow_size"] = size if changes.shadows else 0.0
    made = replace(theme, metrics=metrics)
    if changes.accent is None and changes.tint is None:
        return made
    return recoloured(made, changes.accent, changes.tint)
