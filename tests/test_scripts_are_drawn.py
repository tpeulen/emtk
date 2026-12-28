"""A subscript is the letter that was written, smaller and lower, wherever text is drawn."""
from __future__ import annotations

import unicodedata

import pytest

from emtk import im, implot
from emtk.app import ImApp
from emtk.drawlist import DrawList
from emtk.mathtext import _SUBSCRIPTS, _SUPERSCRIPTS, latex_to_unicode
from emtk.script_text import SCRIPT_SCALE, drawn_runs
from emtk.testing import Driver, MetricPainter, PixelPainter
from emtk.widgets.markdown import draw_inline

BLACK = (0, 0, 0, 255)


class Sizes(MetricPainter):
    """Lists ``(text, x, y, font scale)``, and the right end of every text."""

    def __init__(self):
        super().__init__()
        self.seen, self.turned, self.ends = [], [], []

    def text(self, x, y, w, h, align, string, colour, bold=False):
        self.seen.append((string, x, y, self._font_scale))
        self.ends.append(x + w)
        super().text(x, y, w, h, align, string, colour, bold)

    def text_rotated(self, x, y, w, h, align, string, colour, degrees):
        self.turned.append((string, x + w / 2, y + h / 2, w, self._font_scale))


def test_no_look_alikes():
    """D was a small rho, b a beta, the letters d, f and q came from other scripts, a capital was its small letter."""
    for table in (_SUBSCRIPTS, _SUPERSCRIPTS):
        for letter, glyph in table.items():
            assert unicodedata.normalize("NFKC", glyph) in (letter, {"-": "−"}.get(letter), {"∘": "°", "∗": "*"}.get(
                letter)), (letter, glyph)


@pytest.mark.parametrize("text, runs", [
    ("R_{0} [Å]", [("R₀ [Å]", 0)]),
    ("I_{DD}", [("I", 0), ("DD", -1)]),
    ("Q_{D}^{1/6} n", [("Q", 0), ("D", -1), ("1/6", 1), (" n", 0)]),
    (r"a\_{b}", [("a_{b}", 0)]),
    ("my_file.txt", [("my_file.txt", 0)]),
    ("a_{", [("a_{", 0)]),
    ("_{}", [("", 0)]),
])
def test_only_what_unicode_lacks_is_a_run_of_its_own(text, runs):
    assert drawn_runs(text) == tuple(runs)


@pytest.mark.parametrize("zoom", [1.0, 1.7])
def test_the_script_is_smaller_and_lower_and_the_zoom_stays(zoom):
    painter = Sizes()
    painter.set_font_scale(zoom)
    draw = DrawList(painter)
    draw.add_text((10.0, 20.0), BLACK, "I_{DD} = 3")
    (base, x0, y0, s0), (script, x1, y1, s1), (rest, x2, y2, s2) = painter.seen
    assert (base, script, rest) == ("I", "DD", " = 3")
    assert s0 == s2 == zoom and s1 == pytest.approx(zoom * SCRIPT_SCALE)
    assert y1 > y0 == y2 and x0 < x1 < x2
    assert painter._font_scale == zoom
    assert draw.calc_text_size("I_{DD} = 3")[0] == pytest.approx(x2 - x0 + painter.text_width(" = 3"))


def test_a_painter_that_cannot_scale_gets_one_text():
    class Fixed(MetricPainter):
        set_font_scale = None

    painter = Fixed()
    DrawList(painter).add_text((0.0, 0.0), BLACK, "R_{0} I_{DD}")
    assert painter.strings == ["R₀ I_{DD}"]


def test_a_turned_axis_label_runs_upwards_with_its_script_to_the_right():
    painter = Sizes()
    with im.frame(painter, (0.0, 0.0, 400.0, 300.0)):
        implot.begin_plot("p", (380.0, 280.0))
        implot.setup_axes("τ_{D(A)} [ns]", "I_{DA} [kHz]")
        implot.plot_line("l", [0.0, 1.0], [0.0, 1.0])
        implot.end_plot()
    (i, xi, yi, wi, si), (da, xd, yd, wd, sd), (unit, xu, yu, wu, _su) = painter.turned
    assert (i, da, unit) == ("I", "DA", " [kHz]")
    assert sd == pytest.approx(si * SCRIPT_SCALE) and xd > xi == xu
    assert yi - wi / 2 == pytest.approx(yd + wd / 2) and yd - wd / 2 == pytest.approx(yu + wu / 2)
    assert "D(A)" in [text for text, *_ in painter.seen]


@pytest.mark.parametrize("latex, plain, markup", [
    (r"I_{DD}", "I_(DD)", "I_{DD}"),
    (r"\tau_D", "τ_D", "τ_{D}"),
    (r"R_0^6", "R₀⁶", "R₀⁶"),
    (r"\lambda_\text{bg}", "λ_(bg)", "λ_{bg}"),
    (r"P_\mathrm{same}", "Pₛₐₘₑ", "Pₛₐₘₑ"),
    (r"\frac{I_{DA}}{I_{DD}+I_{DA}}", "(I_(DA))/(I_(DD)+I_(DA))", "(I_{DA})/(I_{DD}+I_{DA})"),
    (r"\tfrac32\,\kappa^2", "(3)/(2) κ²", "(3)/(2) κ²"),
    (r"\sqrt{n^2-\mathrm{NA}^2}", "√(n²-NA²)", "√(n²-NA²)"),
    (r"e^{-N(1-p^{(1)}(0))}", "e^(-N(1-p⁽¹⁾(0)))", "e^{-N(1-p⁽¹⁾(0))}"),
    (r"e^{-t/\tau_{D}}", "e^(-t/τ_D)", "e^{-t/τ_D}"),
    (r"T_{\text{open state}}", "T_(open state)", "T_{open state}"),
    (r"\{a_i, b_i\}", "{aᵢ, bᵢ}", "{aᵢ, bᵢ}"),
    (r"40\%", "40%", "40%"),
    (r"n\_bins", "n_bins", "n_bins"),
    ("a_", "a_", "a_"),
    ("_{", "_", "_"),
])
def test_formulas_as_text(latex, plain, markup):
    assert latex_to_unicode(latex) == plain
    assert latex_to_unicode(latex, markup=True) == markup


def test_prose_sets_formulas_and_shows_code_as_written():
    painter = Sizes()
    with im.frame(painter, (0.0, 0.0, 600.0, 200.0)):
        draw_inline(r"The signal $I_{DD}$ and $T_{\text{open state}}$ of `run_{DD}`.")
    seen = {text: scale for text, _x, _y, scale in painter.seen}
    assert seen["DD"] == seen["open state"] == pytest.approx(SCRIPT_SCALE)
    assert seen["run_{DD}"] == 1.0


def test_wrapping_and_shortening_leave_a_script_whole():
    painter = Sizes()
    with im.frame(painter, (0.0, 0.0, 90.0, 400.0)):
        im.text_wrapped("the lifetime τ_{open state} of the donor and I_{DA,long name} here")
    texts = [text for text, *_ in painter.seen]
    assert "open state" in texts and "DA,long name" in texts and not any("{" in text for text in texts)
    from emtk.style import elide

    for room in range(8, 200):
        shown = elide(lambda t: 7.0 * len(t), "mean I_{DA} of the run", float(room))
        assert shown.count("{") == shown.count("}"), shown


@pytest.mark.parametrize("width", [40.0, 90.0, 170.0])
@pytest.mark.parametrize("prose", [False, True], ids=["text", "markdown"])
def test_a_script_longer_than_the_line_is_broken_at_its_words(width, prose):
    painter = Sizes()
    script = "inner: fit each trace to the current prior and thenagainuntilitends"
    with im.frame(painter, (0.0, 0.0, width, 600.0)):
        if prose:
            draw_inline(rf"$F_{{\text{{{script}}}}}$ and more")
        else:
            im.text_wrapped(f"F_{{{script}}} and more")
    shown = unicodedata.normalize("NFKC", "".join(text for text, *_ in painter.seen))
    assert "".join(shown.split()) == "F" + "".join(script.split()) + "andmore"
    assert max(painter.ends) <= width + 1.0


def test_the_pixels_of_a_subscript_lie_lower():
    def rows(text):
        painter = PixelPainter(80, 40, background=(255, 255, 255, 255))
        DrawList(painter).add_text((10.0, 10.0), BLACK, text)
        return [y for y in range(40) if any(painter.px[(y * 80 + x) * 4] < 128 for x in range(17, 40))]

    level, lowered = rows("IDD"), rows("I_{DD}")
    assert max(lowered) > max(level) and min(lowered) > min(level) and len(lowered) < len(level)


def test_the_colour_field_sets_its_label():
    painter_texts = []

    def gui():
        im.color_edit3("I_{DD}", (10, 20, 30))

    driver = Driver(ImApp(gui), (400, 60))
    driver.frame(2)
    painter_texts = driver.painter.strings
    assert "DD" in painter_texts and "I_{DD}" not in painter_texts
