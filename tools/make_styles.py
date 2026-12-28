"""Write the style sheets of ``emtk/styles``: the themes ``dark`` and ``light``, and ``dark`` in other colours.

    python tools/make_styles.py

A tinted sheet has the greys of ``dark`` in a hue and another accent, each as bright as the colour it
replaces, so text reads on it as it does in ``dark``.
"""
from __future__ import annotations

import colorsys
import sys
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from emtk import style, theme  # noqa: E402
from emtk.stylesheet import to_stylesheet  # noqa: E402

#: name -> (hue of the greys, their saturation, hue of the accent, its saturation), hues in degrees
TINTS = {
    "dark_blue": (216.0, 0.17, 214.0, 0.52),
    "dark_green": (140.0, 0.09, 146.0, 0.40),
    "dark_orange": (28.0, 0.07, 25.0, 0.66),
    "dark_violet": (268.0, 0.11, 264.0, 0.46),
}


def like(colour, hue: float, saturation: float) -> tuple:
    """The colour of *hue* and *saturation* that is as bright as *colour*."""
    wanted, low, high = style.relative_luminance(colour), 0.0, 1.0
    for _ in range(24):
        level = (low + high) / 2.0
        found = tuple(round(255.0 * v) for v in colorsys.hls_to_rgb(hue / 360.0, level, saturation))
        low, high = (level, high) if style.relative_luminance(found) < wanted else (low, level)
    return (*found, *tuple(colour)[3:])


def tinted(colour, tint) -> tuple:
    grey_hue, grey, accent_hue, accent = tint
    r, g, b, a = style.parse_colour(colour)
    hue, level, saturation = colorsys.rgb_to_hls(r / 255.0, g / 255.0, b / 255.0)
    if max(r, g, b) - min(r, g, b) <= 6:
        return like((r, g, b, a), grey_hue, grey) if 0.05 < level < 0.45 else (r, g, b, a)
    if 205.0 < hue * 360.0 < 232.0:
        return like((r, g, b, a), accent_hue, accent if level < 0.55 else min(1.0, accent * 1.4))
    return (r, g, b, a)


def make(name: str) -> theme.Theme:
    if name not in TINTS:
        return theme.THEMES[name]
    base, tint = theme.THEMES["dark"], TINTS[name]
    primary = base.roles["primary"].resolve(base.palette["WINDOW_BG"])
    return replace(
        base,
        palette={key: tinted(colour, tint) for key, colour in base.palette.items()},
        roles={**base.roles, "primary": replace(primary, **{state: tinted(getattr(primary, state), tint)
                                              for state in ("fill", "hovered", "active")})},
    )


def text(name: str) -> str:
    title = name.replace("_", " ").capitalize()
    return (f"/* {title}: every colour and measure of the look by its name (emtk.theme).\n"
            "   In a copy, a line that is deleted is taken from dark, or from light when the name of the\n"
            "   sheet contains it. Written by tools/make_styles.py. */\n" + to_stylesheet(make(name)))


def main() -> int:
    for name in ("dark", "light", *TINTS):
        path = ROOT / "emtk" / "styles" / f"{name}.css"
        path.write_text(text(name), encoding="utf-8")
        print(path.relative_to(ROOT))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
