"""What the user changes about every theme: it lies over whatever theme is chosen, text stays readable
in every accent and tint, and taking it away leaves the theme as it was."""
from __future__ import annotations

import pytest

from emtk import style as st
from emtk import theme
from emtk.im_core import Style, _default_colors
from emtk.styles import available_stylesheets
from emtk.stylesheet import read_stylesheet
from emtk.theme import Adjustments
from emtk.theme_adjust import MEANINGS, like, recoloured

#: Colours a user may pick, the awkward ones too: pure, pale, nearly black, white, grey.
PICKED = ("#ff0000", "#00ff00", "#0000ff", "#ffff00", "#ff00ff", "#2f8f5b", "#ffd9ec", "#100500", "#ffffff",
          "#808080")


def _looks():
    found = dict(theme.THEMES)
    for name in available_stylesheets():
        found.setdefault(name, read_stylesheet(name))
    return {name: found[name] for name in ("classic_dark", "classic_light", *available_stylesheets())}


LOOKS = _looks()


@pytest.fixture(autouse=True)
def _plain_theme():
    yield
    theme.set_adjustments(Adjustments())
    theme.apply_theme("classic_dark")


def test_without_a_change_a_theme_is_itself():
    look = theme.THEMES["dark"]
    assert theme._with_adjustments(look) is look


@pytest.mark.parametrize("name", sorted(LOOKS))
@pytest.mark.parametrize("colour", PICKED)
def test_text_reads_in_every_accent_and_tint(name, colour):
    """No picked colour takes a surface below 4.5:1, or a mark below 3:1, that the theme has above it."""
    plain = LOOKS[name]
    made = recoloured(plain, accent=colour, tint=colour)

    def seen(palette, surface):
        window, over = palette["WINDOW_BG"][:3], st.parse_colour(palette[surface])
        return st.lerp_colour(window, over, over[3] / 255.0)[:3]

    pairs = [("TEXT", surface, 4.5) for surface in theme.TEXT_SURFACES]
    pairs += [(ink, "WINDOW_BG", 4.5) for ink in ("DIM", "LABEL", "TEXT_LINK", "HEADING_1", "TEXT_NOTE",
                                                  "TEXT_WARNING", "TEXT_DANGER")]
    pairs += [("CHECK_MARK_ON", "CHECK_BG_ON", 3.0), ("NAV_CURSOR", "WINDOW_BG", 3.0)]
    for ink, surface, least in pairs:
        before = st.contrast_ratio(seen(plain.palette, surface), plain.palette[ink])
        after = st.contrast_ratio(seen(made.palette, surface), made.palette[ink])
        assert after >= min(least, before) - 0.05, f"{name} in {colour}: {ink} on {surface} {after:.2f}"
    button = made.roles["primary"].resolve(made.palette["WINDOW_BG"])
    was = plain.roles["primary"].resolve(plain.palette["WINDOW_BG"])
    for state in ("fill", "hovered", "active"):
        before, after = (st.contrast_ratio(getattr(one, state), one.text) for one in (was, button))
        assert after >= min(4.5, before) - 0.05, f"{name} in {colour}: main button {state} {after:.2f}"


@pytest.mark.parametrize("name", sorted(LOOKS))
def test_an_accent_changes_the_main_button_and_no_warning(name):
    plain, made = LOOKS[name], recoloured(LOOKS[name], accent="#b0308f")
    window = plain.palette["WINDOW_BG"]
    assert made.roles["primary"].resolve(window).fill != plain.roles["primary"].resolve(window).fill
    assert made.palette["CHECK_BG_ON"] != plain.palette["CHECK_BG_ON"] or name.startswith("classic")
    for meaning in MEANINGS:
        assert made.palette[meaning] == plain.palette[meaning]
    assert made.palette["WINDOW_BG"] == plain.palette["WINDOW_BG"]      # greys are the tint's


@pytest.mark.parametrize("name", ["dark", "light", "dark_green"])
def test_a_tint_colours_the_surfaces_and_not_the_text(name):
    made = recoloured(LOOKS[name], tint="#ff8000").palette
    r, _g, b = made["WINDOW_BG"][:3]
    assert r > b
    assert made["TEXT"] == LOOKS[name].palette["TEXT"]


def test_a_colour_keeps_its_brightness_and_its_alpha():
    for colour in ((63, 97, 154, 255), (48, 48, 48, 120), (255, 255, 255, 255), (0, 0, 0, 10)):
        other = like(colour, 120.0, 0.8)
        assert other[3] == colour[3]
        assert st.relative_luminance(other) == pytest.approx(st.relative_luminance(colour), abs=0.01)


def test_the_window_takes_a_change_at_once_and_the_next_theme_has_it_too():
    style, heard = Style(), []
    theme.apply_theme("dark", styles=[style])
    compact = dict(st.METRICS)
    forget = theme.on_change(heard.append)
    try:
        assert theme.set_adjustments(Adjustments(compact=False, corners=6)) == Adjustments()
    finally:
        forget()
    assert heard == ["dark"]
    assert theme.current_theme() == "dark"
    assert st.METRICS["item_spacing"] == theme.ROOMY["item_spacing"] == style.item_spacing
    assert (st.METRICS["frame_rounding"], st.METRICS["window_rounding"]) == (6.0, 7.0)
    theme.apply_theme("light", styles=[style])
    assert style.item_spacing == theme.ROOMY["item_spacing"] and style.frame_rounding == 6.0
    theme.apply_theme("dark", styles=[style])
    theme.set_adjustments(Adjustments())
    assert dict(st.METRICS) == compact
    assert style.item_spacing == compact["item_spacing"]


@pytest.mark.parametrize("name", sorted(LOOKS))
def test_every_shipped_theme_can_be_roomy(name):
    theme.set_adjustments(Adjustments(compact=False))
    made = theme._with_adjustments(LOOKS[name])
    assert {key: made.metrics[key] for key in theme.ROOMY} == theme.ROOMY


def test_a_measure_of_ones_own_sheet_stays():
    sheet = ":root { --item-spacing: 11px 7px; }"
    own = read_stylesheet(sheet, name="own_dark").metrics["item_spacing"]
    assert own not in (theme.METRICS["item_spacing"], theme.CLASSIC_METRICS["item_spacing"])
    theme.set_adjustments(Adjustments(compact=False))
    made = theme._with_adjustments(read_stylesheet(sheet, name="own_dark"))
    assert made.metrics["item_spacing"] == own
    assert made.metrics["cell_padding"] == theme.ROOMY["cell_padding"]


def test_an_accent_goes_before_the_colours_of_a_style_sheet():
    style = Style()
    theme.set_adjustments(Adjustments(accent="#2f8f5b"))
    theme.apply_stylesheet("dark_blue", styles=[style])
    red, green, blue = st.CHECK_BG_ON[:3]
    assert green > red and green > blue
    assert {key: style.colors[key] for key in _default_colors()} == _default_colors()


def test_lines_and_shadows_are_switched_both_ways():
    for name in ("dark", "light", "classic_dark"):
        for on in (True, False):
            theme.set_adjustments(Adjustments(outlines=on, table_lines=on, shadows=on))
            theme.apply_theme(name)
            assert st.METRICS["frame_border_size"] == st.METRICS["area_border"] == st.FRAME_BORDER_SIZE == float(on)
            assert st.METRICS["table_lines"] is on
            assert (st.METRICS["window_shadow_size"] > 0.0) is on


def test_a_sample_has_the_changes_of_the_user():
    from emtk import im

    seen = {}

    def gui():
        with theme.look("light") as made:
            seen["spacing"], seen["window"] = im.get_style().item_spacing, made.palette["WINDOW_BG"]
        seen["after"] = im.get_style().item_spacing

    from emtk.app import ImApp
    from emtk.testing import RecordingPainter

    theme.set_adjustments(Adjustments(compact=False))
    theme.apply_theme("dark")
    ImApp(gui).draw(RecordingPainter(), 0, 0, 300, 200)
    assert seen["spacing"] == seen["after"] == theme.ROOMY["item_spacing"]
    assert seen["window"] == theme.THEMES["light"].palette["WINDOW_BG"]


@pytest.mark.parametrize("wrong", [{"corners": -1}, {"corners": float("nan")}, {"accent": "no colour"}])
def test_what_cannot_be_is_refused(wrong):
    with pytest.raises(ValueError):
        Adjustments(**wrong)


def test_a_pale_accent_is_no_louder_than_the_one_it_replaces():
    plain, made = theme.THEMES["light"].palette, recoloured(theme.THEMES["light"], accent="#3d9b5c").palette

    def spread(colour):
        return max(colour[:3]) - min(colour[:3])

    assert spread(made["HEADER"]) <= spread(plain["HEADER"]) + 2
    assert made["HEADER"][1] == max(made["HEADER"][:3])


def test_a_card_is_higher_where_rows_need_more_room():
    from emtk.theme_preview import CARD_SIZE, card_size

    theme.apply_theme("dark")
    assert card_size() == CARD_SIZE
    theme.set_adjustments(Adjustments(compact=False))
    assert card_size()[1] >= CARD_SIZE[1] + 20.0


@pytest.mark.parametrize("name", sorted(theme.THEMES))
def test_rows_of_tables_and_menus_get_more_room_only_when_it_is_asked_for(name):
    theme.apply_theme(name)
    assert st.row_height(13.0, 1.25) == 13.0 * 1.25
    theme.set_adjustments(Adjustments(compact=False))
    assert st.row_height(13.0, 1.25) == 13.0 * 1.25 + 3.0


def test_a_table_shows_as_many_rows_as_it_says_it_is_high():
    from emtk.testing import RecordingPainter
    from emtk.widgets.data_table import DataTable, TableColumn

    heights = []
    for compact in (True, False):
        theme.set_adjustments(Adjustments(compact=compact))
        theme.apply_theme("dark")
        table = DataTable([TableColumn("a")])
        table.set_records([{"a": f"row {i}"} for i in range(9)])
        painter = RecordingPainter()
        heights.append(table.natural_height(painter.line_height()))
        table.draw(painter, 0.0, 0.0, 200.0, heights[-1])
        assert {f"row {i}" for i in range(9)} <= set(painter.strings), "every row is seen"
    assert heights[1] == pytest.approx(heights[0] + 9 * 3.0)


def test_equal_colours_are_equal_changes():
    assert Adjustments(accent="#2F8F5B") == Adjustments(accent=(47, 143, 91, 255))
