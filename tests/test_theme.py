"""Themes: every palette name has a value in every theme, text stays readable, the switch reaches
painter-level controls, immediate-mode styles, text editors and plots -- and switching back
restores the shipped look exactly."""
from __future__ import annotations

import pytest

import emtk
from emtk import im
from emtk import style as st
from emtk import theme
from emtk.im_core import Col, Style
from emtk.testing import RecordingPainter


def _colours(painter):
    found = set()
    for call in painter.calls:
        for arg in call[1:]:
            if isinstance(arg, tuple) and len(arg) in (3, 4) and all(isinstance(v, int) for v in arg):
                found.add(tuple(arg[:3]))
    return found


@pytest.mark.parametrize("name", sorted(theme.THEMES))
def test_every_theme_sets_every_palette_name(name):
    palette, _border = theme.THEMES[name]
    assert set(palette) == set(theme.palette_names())
    for value in palette.values():
        st.parse_colour(value)


@pytest.mark.parametrize("name", sorted(theme.THEMES))
def test_text_reads_on_every_surface(name):
    palette, _border = theme.THEMES[name]
    window = palette["WINDOW_BG"][:3]

    def seen(colour):
        colour = st.parse_colour(colour)
        return st.lerp_colour(window, colour, colour[3] / 255.0)[:3] if colour[3] < 255 else colour[:3]

    for surface in theme.TEXT_SURFACES:
        ratio = st.contrast_ratio(seen(palette[surface]), palette["TEXT"])
        assert ratio >= 4.5, f"{name}: TEXT on {surface} {ratio:.2f}"
    for role in ("TABLE_HEADER_TEXT", "TEXT_LINK", "HEADING_1", "HEADING_2", "HEADING_3",
                 "TEXT_NOTE", "TEXT_WARNING", "TEXT_DANGER", "PLOT_LABEL_TEXT", "PLOT_TICK_TEXT"):
        surface = "TABLE_HEADER_BG" if role == "TABLE_HEADER_TEXT" else (
            "PLOT_BG" if role.startswith("PLOT") else "WINDOW_BG")
        ratio = st.contrast_ratio(seen(palette[surface]), palette[role])
        assert ratio >= 4.5, f"{name}: {role} on {surface} {ratio:.2f}"
    assert st.contrast_ratio(seen(palette["WINDOW_BG"]), palette["DIM"]) >= 4.5


@pytest.mark.parametrize("name", sorted(theme.THEMES))
def test_every_role_button_reads_in_every_state(name):
    theme.apply_theme(name)
    for role, colours in st.BUTTON_ROLES.items():
        variant = colours.resolve(st.WINDOW_BG) if hasattr(colours, "resolve") else colours
        for state in ("fill", "hovered", "active"):
            ratio = st.contrast_ratio(getattr(variant, state), variant.text)
            assert ratio >= 4.5, f"{name}: {role} {state} {ratio:.2f}"


@pytest.mark.parametrize("name", sorted(theme.THEMES))
def test_marks_and_the_keyboard_ring_can_be_seen(name):
    """WCAG asks 3:1 of a graphic: the tick in its box, the box and the ring on the window."""
    palette = theme.THEMES[name].palette
    pairs = [("CHECK_MARK_ON", "CHECK_BG_ON"), ("NAV_CURSOR", "WINDOW_BG"), ("SLIDER_GRAB", "FRAME_BG"),
             ("PROGRESS", "TRACK_BG")]
    for ink, ground in pairs:
        if ink in palette and ground in palette:
            ratio = st.contrast_ratio(palette[ink], palette[ground])
            assert ratio >= 3.0, f"{name}: {ink} on {ground} {ratio:.2f}"


def test_light_is_light_and_dark_is_dark():
    assert not st.is_dark(theme.LIGHT["WINDOW_BG"])
    assert st.is_dark(theme.DARK["WINDOW_BG"])
    for surface in ("WINDOW_BG", "FRAME_BG", "TAB", "TABLE_ROW_BG", "MENU_BAR_BG", "PLOT_BG",
                    "POPUP_BG", "TITLE_BG", "CODE_BG", "WORKSPACE_BG"):
        assert not st.is_dark(theme.LIGHT[surface]), surface


def test_the_switch_reaches_the_palette_styles_and_back():
    before = {name: getattr(st, name) for name in theme.palette_names()}
    kept = Style()
    assert theme.apply_theme("light", styles=[kept]) == "classic_dark"
    assert theme.current_theme() == "light" and theme.is_light()
    assert st.WINDOW_BG == theme.LIGHT["WINDOW_BG"]
    assert Style().color(Col.WINDOW_BG)[:3] == theme.LIGHT["WINDOW_BG"][:3]
    assert Style().frame_border_size == 1.0, "a light field needs an edge"
    assert kept.color(Col.TAB)[:3] == theme.LIGHT["TAB"][:3] and kept.frame_border_size == 1.0
    theme.apply_theme("classic_dark", styles=[kept])
    assert {name: getattr(st, name) for name in theme.palette_names()} == before
    assert Style().frame_border_size == 0.0
    assert kept.color(Col.TAB)[:3] == before["TAB"][:3]


def test_a_theme_carries_measures_and_styles_take_them_unless_the_application_set_its_own():
    kept, own = Style(), Style(frame_rounding=1.0)
    theme.apply_theme("dark")
    assert Style().frame_rounding == kept.frame_rounding == theme.METRICS["frame_rounding"] > 0.0
    assert kept.item_spacing == theme.METRICS["item_spacing"]
    assert own.frame_rounding == 1.0 and own.window_rounding == theme.METRICS["window_rounding"]
    theme.apply_theme("classic_dark")
    assert kept.frame_rounding == 0.0 and own.frame_rounding == 1.0


def test_a_theme_carries_the_face_of_the_interface_unless_the_user_chose_one():
    from emtk import font_render, fonts

    assert font_render.font_spec(None).family == "monospace"
    theme.apply_theme("dark")
    try:
        assert font_render.font_spec(None).family == "Inter"
        fonts.update(ui="monospace")
        assert font_render.font_spec(None).family == "monospace"
    finally:
        fonts.reset()


def test_the_face_of_the_default_look_comes_with_emtk():
    """The same text on every computer: Inter is in the package, licence included."""
    from importlib import resources

    from emtk import font_render

    files = {entry.name for entry in (resources.files("emtk") / "fontfiles").iterdir()}
    assert {"Inter-Regular.ttf", "Inter-SemiBold.ttf", "Inter-LICENSE.txt"} <= files
    assert "Inter" in font_render._faces()


def test_numbers_keep_their_width_while_they_run():
    from emtk import font_render

    theme.apply_theme("dark")
    spec = font_render.font_spec(None)
    widths = {round(font_render.text_width(spec, digit * 6, 1.0), 3) for digit in "0123456789"}
    assert len(widths) == 1, "a value that changes does not move the text after it"
    assert font_render.text_width(spec, "iiii", 1.0) < font_render.text_width(spec, "MMMM", 1.0)


def test_an_app_starts_in_the_default_theme_and_the_environment_can_name_another(monkeypatch):
    monkeypatch.setattr(theme, "_applied", False)
    monkeypatch.delenv(theme.ENV)
    assert theme.apply_default() == theme.DEFAULT == theme.current_theme()
    monkeypatch.setattr(theme, "_applied", False)
    monkeypatch.setenv(theme.ENV, "classic_light")
    assert theme.apply_default() == "classic_light"
    monkeypatch.setenv(theme.ENV, "light")
    assert theme.apply_default() == "classic_light", "a theme that was chosen stays"


def test_a_theme_of_ones_own_is_a_few_changes_to_another():
    made = theme.register_theme("lab", {"WINDOW_BG": (20, 30, 40, 255)}, metrics={"frame_rounding": 9.0},
                                base="light")
    assert made.metrics["window_rounding"] == theme.METRICS["window_rounding"]
    theme.apply_theme("lab")
    assert st.WINDOW_BG == (20, 30, 40, 255) and st.TEXT == theme.LIGHT["TEXT"]
    assert st.METRICS["frame_rounding"] == 9.0
    palette, border = theme.THEMES["lab"]
    assert palette is made.palette and border == 1.0


def test_listeners_hear_the_switch():
    heard = []
    stop = theme.on_change(heard.append)
    theme.apply_theme("light")
    stop()
    theme.apply_theme("dark")
    assert heard == ["light"]


def test_an_unknown_theme_is_refused():
    with pytest.raises(KeyError, match="not a theme"):
        theme.apply_theme("sepia")


def test_an_app_without_a_style_draws_in_the_new_theme():
    def gui():
        im.begin("w", (0, 0, 300, 200))
        im.text("hello")
        im.button("Go")
        im.end()

    from emtk.app import ImApp

    app = ImApp(gui)
    theme.apply_theme("light")
    painter = RecordingPainter()
    app.draw(painter, 0, 0, 300, 200)
    colours = _colours(painter)
    assert theme.LIGHT["BUTTON"][:3] in colours
    text = [t[6] for t in painter.texts if t[5] == "hello"]
    assert text and tuple(text[0])[:3] == theme.LIGHT["TEXT"][:3]


def test_painter_level_controls_and_plots_follow_the_theme():
    from emtk.widgets.basic import ProgressBar
    from emtk.widgets.plot import Plot

    theme.apply_theme("light")
    painter = RecordingPainter()
    ProgressBar("p", 0.5).draw(painter, 0, 0, 100, 20)
    plot = Plot(0, 30, 200, 120)
    plot.line("data", [0, 1, 2], [0, 1, 0])
    plot.draw(painter)
    colours = _colours(painter)
    assert theme.LIGHT["TRACK_BG"][:3] in colours
    assert theme.LIGHT["PLOT_AXIS_LINE"][:3] in colours


def test_a_text_editor_takes_the_light_token_palette_unless_given_one():
    from emtk.widgets.text_editor import DARK_PALETTE, LIGHT_PALETTE, TextEditor

    editor = TextEditor("x = 1")
    assert editor.palette == DARK_PALETTE
    theme.apply_theme("light")
    assert editor.palette == LIGHT_PALETTE
    editor.palette = DARK_PALETTE
    assert editor.palette == DARK_PALETTE, "an assigned palette is kept"


def test_button_roles_take_the_light_variant():
    theme.apply_theme("light")
    assert st.button_role("primary", Style().color(Col.WINDOW_BG)) is st.BUTTON_ROLES["primary"].light


def test_a_surface_without_a_background_is_cleared_in_the_theme():
    from emtk.app import ControlSurface

    class Nothing:
        def draw(self, painter, x, y, w, h):
            pass

    surface = ControlSurface(Nothing())
    assert surface.background == st.HOST_BG
    theme.apply_theme("light")
    assert surface.background == theme.LIGHT["HOST_BG"]
    pinned = ControlSurface(Nothing(), background=(1, 2, 3))
    assert pinned.background == (1, 2, 3), "a background given is kept"


def test_a_node_editor_takes_the_theme_unless_a_palette_was_chosen():
    from emtk import nodes

    theme.apply_theme("classic_dark")
    style = nodes.Style()
    assert style.colors[nodes.Col.GRID_BACKGROUND] == nodes._DARK[nodes.Col.GRID_BACKGROUND]
    theme.apply_theme("classic_light")
    nodes.sync_theme(style)
    assert style.colors[nodes.Col.GRID_BACKGROUND] == nodes._LIGHT[nodes.Col.GRID_BACKGROUND]
    chosen = nodes.Style()
    nodes.style_colors_dark(chosen)
    nodes.sync_theme(chosen)
    assert chosen.colors[nodes.Col.GRID_BACKGROUND] == nodes._DARK[nodes.Col.GRID_BACKGROUND]


def test_the_accent_of_a_dock_colours_what_is_inside_only_as_far_as_the_theme_says():
    from emtk import accents, im
    from emtk.style import Accent, use_metrics
    from emtk.testing import MetricPainter

    accent = Accent(fill="#00727C", text="#FFFFFF", ink="#6FD3DC")
    theme.apply_theme("dark")
    with im.frame(MetricPainter(), (0, 0, 200, 100)):
        style = im.get_style()
        assert accents.header_colours(style, accent)        # the shipped themes show the zones
        use_metrics({"accent_tint": 0.0})
        assert accents.region_colours(style, accent) == {} == accents.header_colours(style, accent)
        use_metrics({"accent_tint": 0.5})
        half = accents.header_colours(style, accent)
        use_metrics({"accent_tint": 1.0})
        full = accents.header_colours(style, accent)
    grey = im.Col.BUTTON
    assert half[grey][0] > full[grey][0] and half.keys() == full.keys()


@pytest.mark.parametrize("name", ["dark", "light", "classic_dark", "classic_light"])
def test_a_dock_shows_the_colour_of_its_zone_in_every_theme(name):
    from emtk import im
    from emtk.docking import DockManager
    from emtk.style import Accent, contrast_ratio
    from emtk.testing import MetricPainter

    teal, plum = (Accent(fill=c, text="#FFFFFF") for c in ("#00727C", "#7A3E78"))
    theme.apply_theme(name)
    with im.frame(MetricPainter(), (0, 0, 200, 100)):
        style = im.get_style()
        assert DockManager._tab_colours(style, teal, True, False) == (teal.fill, teal.text)
        behind = [DockManager._tab_colours(style, zone, False, False) for zone in (teal, plum, None)]
    assert len({fill for fill, _ink in behind}) == 3
    assert all(contrast_ratio(fill, ink) >= 4.5 for fill, ink in behind[:2])


def test_a_node_graph_takes_the_colours_of_every_theme():
    from emtk import nodes, style

    theme.apply_theme("dark")
    look = nodes.Style()
    assert look.colors[nodes.Col.GRID_BACKGROUND] == style.PLOT_BG
    theme.apply_stylesheet("dark_blue")
    nodes.sync_theme(look)
    assert look.colors[nodes.Col.NODE_BACKGROUND] == style.WINDOW_BG
    theme.apply_theme("classic_dark")
    nodes.sync_theme(look)
    assert look.colors == nodes._DARK


#: Fixed colours that are right in every theme: scrims and shades over anything, white and black ink
#: for glyph images and prints, and mid tones that read on light and on dark.
FIXED_COLOURS = {
    "dynamic_font.py": {(255, 255, 255, 255)},
    "figure.py": {(255, 255, 255, 255), (0, 0, 0, 255)},
    "font_render.py": {(255, 255, 255, 255)},
    "help_guide.py": {(0, 0, 0, 110), (0, 0, 0, 95), (60, 90, 160, 200)},
    "icons.py": {(255, 255, 255, 255)},
    "implot.py": {(255, 255, 255, 25), (255, 255, 255, 51)},  # over a colour map
    "tooltip.py": {(106, 166, 245, 255)},
    "widgets/memory_editor.py": {(0, 0, 0, 40)},
    "widgets/progress.py": {(0, 0, 0, 140)},
    "widgets/text_editor.py": {(140, 140, 140)},
}


def test_no_widget_draws_with_a_colour_of_one_theme():
    """A dark fill written into a call hid the dark text on it in the light themes."""
    import ast
    import pathlib

    import emtk

    calls = {
        "fill_rect", "stroke_rect", "text", "line", "polyline", "fill_triangle", "add_rect_filled",
        "add_rect", "add_text", "add_line", "add_circle_filled", "add_circle", "push_style_color",
        "text_colored",
    }
    own = {"style.py", "theme.py", "gallery.py", "testing.py", "testing_realistic.py"}
    root = pathlib.Path(emtk.__file__).parent
    found = []
    for path in sorted(root.rglob("*.py")):
        name = path.relative_to(root).as_posix()
        if name in own or "demo" in name:
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(node, ast.Call):
                continue
            called = getattr(node.func, "attr", getattr(node.func, "id", ""))
            if called not in calls:
                continue
            for argument in [*node.args, *(k.value for k in node.keywords)]:
                for part in ast.walk(argument):
                    if not isinstance(part, ast.Tuple) or len(part.elts) not in (3, 4):
                        continue
                    colour = tuple(getattr(e, "value", None) for e in part.elts)
                    if not all(type(c) is int and 0 <= c <= 255 for c in colour) or max(colour) < 2:
                        continue
                    if colour[3:] != (0,) and colour not in FIXED_COLOURS.get(name, ()):
                        found.append(f"{name}:{node.lineno} {called} {colour}")
    assert not found, "take a name of emtk.style, read while drawing:\n" + "\n".join(found)
