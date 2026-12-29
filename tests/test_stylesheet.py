"""Tests for EMTK style sheets: parsing CSS/QSS, palette mapping, metrics, Language.css, and live application."""
from __future__ import annotations

import pytest

import emtk
from emtk import im, theme
from emtk.im_core import Col, Style
from emtk.stylesheet import StyleSheet, apply_stylesheet, parse_color, parse_length, parse_stylesheet
from emtk.widgets.text_editor import Language, shipped_languages


@pytest.fixture(autouse=True)
def _restore_theme():
    yield
    theme.apply_theme("classic_dark")


def test_parse_color():
    assert parse_color("#fff") == (255, 255, 255, 255)
    assert parse_color("#123456") == (18, 52, 86, 255)
    assert parse_color("#12345678") == (18, 52, 86, 120)
    assert parse_color("rgb(10, 20, 30)") == (10, 20, 30, 255)
    assert parse_color("rgba(10, 20, 30, 0.5)") == (10, 20, 30, 128)
    assert parse_color("transparent") == (0, 0, 0, 0)
    with pytest.raises(ValueError):
        parse_color("invalid_color_format_xyz")


def test_parse_length():
    assert parse_length("4px") == 4.0
    assert parse_length("2.5em") == 2.5
    assert parse_length("10") == 10.0


def test_css_language_available():
    lang = Language.css()
    assert lang.name == "CSS"
    assert "color" in lang.keywords
    assert "background-color" in lang.keywords
    shipped = shipped_languages()
    assert "CSS" in shipped


def test_parse_stylesheet_css_rules():
    css = """
    /* Main window and buttons */
    window {
        background-color: #202228;
        color: #e0e4ec;
        border-color: #404452;
        border-radius: 6px;
    }

    button {
        background-color: #324060;
        color: #ffffff;
        border-radius: 4px;
        padding: 5px 10px;
    }

    button:hover {
        background-color: #445880;
    }

    button:active {
        background-color: #243048;
    }

    tab:selected {
        background-color: #384868;
    }
    """
    palette, metrics, style = parse_stylesheet(css)

    assert palette["WINDOW_BG"] == (32, 34, 40, 255)
    assert palette["TEXT"] == (224, 228, 236, 255)
    assert palette["BUTTON"] == (50, 64, 96, 255)
    assert palette["BUTTON_HOVERED"] == (68, 88, 128, 255)
    assert palette["BUTTON_ACTIVE"] == (36, 48, 72, 255)
    assert palette["TAB_SELECTED"] == (56, 72, 104, 255)

    assert metrics["frame_rounding"] == 4.0
    assert metrics["frame_padding"] == (5.0, 10.0)
    assert style.frame_rounding == 4.0
    assert style.color(Col.BUTTON) == (50, 64, 96, 255)


def test_parse_stylesheet_native_rules():
    css = """
    /* EMTK native selectors */
    window {
        background: #1e1e1e;
        color: #dcdcdc;
    }

    button {
        background-color: #2d2d30;
    }

    button:hover {
        background-color: #3e3e42;
    }

    tab {
        background: #252526;
    }

    tab:selected {
        background: #1e1e1e;
    }
    """
    palette, metrics, style = parse_stylesheet(css)

    assert palette["WINDOW_BG"] == (30, 30, 30, 255)
    assert palette["TEXT"] == (220, 220, 220, 255)
    assert palette["BUTTON"] == (45, 45, 48, 255)
    assert palette["BUTTON_HOVERED"] == (62, 62, 66, 255)
    assert palette["TAB"] == (37, 37, 38, 255)
    assert palette["TAB_SELECTED"] == (30, 30, 30, 255)


def test_parse_stylesheet_direct_palette_variables():
    css = """
    :root {
        --window-bg: #102030;
        --button: #204060;
        --plot-bg: #050a10;
        --frame-rounding: 8;
        --frame-border-size: 1.5;
    }
    """
    palette, metrics, style = parse_stylesheet(css)
    assert palette["WINDOW_BG"] == (16, 32, 48, 255)
    assert palette["BUTTON"] == (32, 64, 96, 255)
    assert palette["PLOT_BG"] == (5, 10, 16, 255)
    assert metrics["frame_rounding"] == 8.0
    assert metrics["frame_border_size"] == 1.5


def test_apply_stylesheet_updates_process_and_listeners():
    notifications = []
    stop = theme.on_change(notifications.append)

    css = """
    * {
        background-color: #121820;
        color: #f0f2f5;
    }
    button {
        background-color: #203550;
    }
    """
    kept_style = Style()
    applied_name = apply_stylesheet(css, name="my_custom_theme", styles=[kept_style])

    assert applied_name == "my_custom_theme"
    assert theme.current_theme() == "my_custom_theme"
    assert "my_custom_theme" in theme.THEMES

    assert emtk.style.WINDOW_BG == (18, 24, 32, 255)
    assert emtk.style.BUTTON == (32, 53, 80, 255)

    assert kept_style.color(Col.WINDOW_BG)[:3] == (18, 24, 32)
    assert kept_style.color(Col.BUTTON)[:3] == (32, 53, 80)

    assert "my_custom_theme" in notifications
    stop()


def test_apply_stylesheet_from_file(tmp_path):
    path = tmp_path / "test_theme.css"
    path.write_text("window { background: #223344; color: #ffffff; }")

    name = theme.apply_stylesheet(path)
    assert name == "test_theme"
    assert emtk.style.WINDOW_BG == (34, 51, 68, 255)


def test_tooltip_does_not_override_popup_bg():
    css = """
    menu {
        background-color: #2c2c2c;
    }
    tooltip {
        background-color: rgba(255, 200, 80, 0.9);
        color: #000000;
    }
    """
    palette, metrics, style = parse_stylesheet(css)
    assert palette["POPUP_BG"] == (44, 44, 44, 255)
    assert style.colors[Col.POPUP_BG] == (44, 44, 44, 255)


def test_shipped_native_stylesheets():
    from emtk import styles

    available = styles.available_stylesheets()
    assert "dark" in available
    assert "dark_blue" in available
    assert "light" in available

    name = theme.apply_stylesheet("dark_blue")
    assert name == "dark_blue"
    r, _g, b, _a = emtk.style.WINDOW_BG
    assert b > r + 8, "a blue grey"


def _shipped() -> list:
    from emtk import styles

    return styles.available_stylesheets()


@pytest.mark.parametrize("name", _shipped())
def test_a_shipped_sheet_is_the_one_its_theme_writes(name):
    import importlib.util
    import pathlib

    from emtk import styles

    path = pathlib.Path(__file__).resolve().parents[1] / "tools" / "make_styles.py"
    spec = importlib.util.spec_from_file_location("make_styles", path)
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    assert styles.get_stylesheet(name) == tool.text(name), "run python tools/make_styles.py"


@pytest.mark.parametrize("name", ["dark", "light"])
def test_the_sheet_of_a_theme_gives_the_theme(name):
    from emtk.stylesheet import to_stylesheet

    made = theme.THEMES[name]
    palette, metrics, _style = parse_stylesheet(to_stylesheet(name), base_theme="classic_dark")
    window = made.palette["WINDOW_BG"]
    assert palette == {key: emtk.style.parse_colour(value) for key, value in made.palette.items()}
    assert {key: metrics[key] for key in made.metrics} == made.metrics
    for role, colours in made.roles.items():
        assert metrics["roles"][role].resolve(window) == colours.resolve(window)


@pytest.mark.parametrize("name", _shipped())
def test_text_reads_in_every_shipped_sheet(name):
    theme.apply_stylesheet(name)
    window = emtk.style.WINDOW_BG

    def seen(colour):
        colour = emtk.style.parse_colour(colour)
        return emtk.style.lerp_colour(window, colour, colour[3] / 255.0)[:3]

    for surface in theme.TEXT_SURFACES:
        ratio = emtk.style.contrast_ratio(seen(getattr(emtk.style, surface)), emtk.style.TEXT)
        assert ratio >= 4.5, f"TEXT on {surface} {ratio:.2f}"
    for role, colours in emtk.style.BUTTON_ROLES.items():
        colours = colours.resolve(window)
        for state in ("fill", "hovered", "active"):
            ratio = emtk.style.contrast_ratio(getattr(colours, state), colours.text)
            assert ratio >= 4.5, f"{role} {state} {ratio:.2f}"


def test_a_sheet_is_laid_over_the_theme_its_window_asks_for():
    theme.apply_theme("light")
    apply_stylesheet(":root { --window-bg: #101820; }", name="night")
    assert emtk.style.TEXT == theme.DARK["TEXT"], "dark, although the theme before was light"
    apply_stylesheet(":root { --window-bg: #f8f4e8; }", name="paper")
    assert emtk.style.TEXT == theme.LIGHT["TEXT"]
    apply_stylesheet(":root { --button: #335577; }", name="my_dark_buttons")
    assert emtk.style.WINDOW_BG == theme.DARK["WINDOW_BG"]


def test_a_sheet_names_the_colour_of_the_main_button():
    apply_stylesheet(":root { --primary: #205080; --grab-rounding: 1px; }", name="main_button")
    primary = emtk.style.BUTTON_ROLES["primary"].resolve(emtk.style.WINDOW_BG)
    assert primary.fill == (32, 80, 128, 255) and primary.hovered != primary.fill
    assert emtk.style.METRICS["grab_rounding"] == 1.0


def test_parse_stylesheet_css_variables():
    css = """
    :root {
        --my-win-bg: #112233;
        --my-pop-bg: #223344;
        --my-rounding: 7px;
    }
    window {
        background-color: var(--my-win-bg);
        border-radius: var(--my-rounding);
    }
    menu {
        background-color: var(--my-pop-bg);
    }
    """
    palette, metrics, style = parse_stylesheet(css)
    assert palette["WINDOW_BG"] == (17, 34, 51, 255)
    assert palette["POPUP_BG"] == (34, 51, 68, 255)
    assert metrics["frame_rounding"] == 7.0
    assert style.frame_rounding == 7.0


def test_apply_stylesheet_updates_all_active_styles_and_menu_popup():
    from emtk.widgets import menus

    # Create a Style instance without passing it explicitly
    standalone_style = Style()
    initial_win_bg = standalone_style.color(Col.WINDOW_BG)

    css = """
    :root {
        --popup-bg: #446688;
        --window-bg: #335577;
        --frame-rounding: 9px;
    }
    window { background: var(--window-bg); }
    menu { background: var(--popup-bg); }
    """
    # Apply stylesheet WITHOUT passing standalone_style
    apply_stylesheet(css, name="test_live_all")

    # 1. Standalone Style must be updated automatically
    assert standalone_style.color(Col.WINDOW_BG) != initial_win_bg
    assert standalone_style.color(Col.WINDOW_BG)[:3] == (51, 85, 119)
    assert standalone_style.color(Col.POPUP_BG)[:3] == (68, 102, 136)
    assert standalone_style.frame_rounding == 9.0

    # 2. menus._OPAQUE_POPUP_BG must reflect the new popup background immediately
    assert menus._OPAQUE_POPUP_BG == (68, 102, 136, 255)
    assert menus._opaque_popup_bg() == (68, 102, 136, 255)


def test_a_sheet_takes_what_it_does_not_name_from_the_theme_it_is_based_on():
    apply_stylesheet(":root { --button: #203550; --frame-rounding: 7px; }", name="blue_buttons")
    made, dark = theme.THEMES["blue_buttons"], theme.THEMES["dark"]
    assert made.palette["PANEL_HEADER"] == (32, 53, 80, 255), "section bars follow the buttons"
    assert made.palette["TEXT"] == dark.palette["TEXT"]
    assert made.metrics["frame_rounding"] == 7.0
    assert made.metrics["window_rounding"] == dark.metrics["window_rounding"]
    assert made.ui_font == dark.ui_font
    theme.apply_theme("classic_dark")
    theme.apply_theme("blue_buttons")
    assert emtk.style.METRICS["frame_rounding"] == 7.0, "it can be chosen again by its name"


def test_theme_switch_updates_all_active_styles():
    standalone_style = Style()
    for name in ("light", "dark", "classic_light", "classic_dark"):
        theme.apply_theme(name)
        assert standalone_style.color(Col.WINDOW_BG)[:3] == theme.THEMES[name].palette["WINDOW_BG"][:3]


