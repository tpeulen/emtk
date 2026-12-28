"""Math typesetting and LaTeX rendering for EMTK.

Renders LaTeX mathematics into transparent textures with emtk's own
typesetter (:mod:`emtk.tex`, FreeType glyphs through Pillow), with fast caching
and a graceful Unicode fallback where no math-capable font is installed.
"""

from __future__ import annotations

import logging
import re
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .texture import Texture

logger = logging.getLogger(__name__)

__all__ = [
    "MathTextureCache",
    "calc_math_size",
    "convert_script_markup",
    "latex_to_unicode",
    "normalize_latex",
    "render_math_to_texture",
]

_GREEK_AND_SYMBOLS: dict[str, str] = {
    # Lowercase Greek
    r"\alpha": "α",
    r"\beta": "β",
    r"\gamma": "γ",
    r"\delta": "δ",
    r"\epsilon": "ε",
    r"\varepsilon": "ε",
    r"\zeta": "ζ",
    r"\eta": "η",
    r"\theta": "θ",
    r"\vartheta": "ϑ",
    r"\iota": "ι",
    r"\kappa": "κ",
    r"\varkappa": "ϰ",
    r"\lambda": "λ",
    r"\mu": "µ",
    r"\nu": "ν",
    r"\xi": "ξ",
    r"\omicron": "ο",
    r"\pi": "π",
    r"\varpi": "ϖ",
    r"\rho": "ρ",
    r"\varrho": "ϱ",
    r"\sigma": "σ",
    r"\varsigma": "ς",
    r"\tau": "τ",
    r"\upsilon": "υ",
    r"\phi": "φ",
    r"\varphi": "ϕ",
    r"\chi": "χ",
    r"\psi": "ψ",
    r"\omega": "ω",
    # Uppercase Greek
    r"\Alpha": "Α",
    r"\Beta": "Β",
    r"\Gamma": "Γ",
    r"\Delta": "Δ",
    r"\Epsilon": "Ε",
    r"\Zeta": "Ζ",
    r"\Eta": "Η",
    r"\Theta": "Θ",
    r"\Iota": "Ι",
    r"\Kappa": "Κ",
    r"\Lambda": "Λ",
    r"\Mu": "Μ",
    r"\Nu": "Ν",
    r"\Xi": "Ξ",
    r"\Omicron": "Ο",
    r"\Pi": "Π",
    r"\Rho": "Ρ",
    r"\Sigma": "Σ",
    r"\Tau": "Τ",
    r"\Upsilon": "Υ",
    r"\Phi": "Φ",
    r"\Chi": "Χ",
    r"\Psi": "Ψ",
    r"\Omega": "Ω",
    # Operators & arithmetic
    r"\times": "×",
    r"\div": "÷",
    r"\pm": "±",
    r"\mp": "∓",
    r"\cdot": "·",
    r"\circ": "∘",
    r"\bullet": "•",
    r"\star": "⋆",
    r"\ast": "∗",
    r"\oplus": "⊕",
    r"\ominus": "⊖",
    r"\otimes": "⊗",
    r"\odot": "⊙",
    r"\wedge": "∧",
    r"\vee": "∨",
    r"\cap": "∩",
    r"\cup": "∪",
    r"\setminus": "∖",
    # Relations
    r"\leq": "≤",
    r"\le": "≤",
    r"\geq": "≥",
    r"\ge": "≥",
    r"\neq": "≠",
    r"\ne": "≠",
    r"\approx": "≈",
    r"\equiv": "≡",
    r"\sim": "∼",
    r"\simeq": "≃",
    r"\cong": "≅",
    r"\propto": "∝",
    r"\ll": "≪",
    r"\gg": "≫",
    r"\in": "∈",
    r"\notin": "∉",
    r"\ni": "∋",
    r"\subset": "⊂",
    r"\subseteq": "⊆",
    r"\supset": "⊃",
    r"\supseteq": "⊇",
    r"\parallel": "∥",
    r"\perp": "⊥",
    # Arrows
    r"\to": "→",
    r"\rightarrow": "→",
    r"\leftarrow": "←",
    r"\Leftarrow": "⇐",
    r"\Rightarrow": "⇒",
    r"\leftrightarrow": "↔",
    r"\Leftrightarrow": "⇔",
    r"\mapsto": "↦",
    r"\uparrow": "↑",
    r"\downarrow": "↓",
    # Calculus, sets, logic
    r"\partial": "∂",
    r"\nabla": "∇",
    r"\int": "∫",
    r"\iint": "∬",
    r"\iiint": "∭",
    r"\oint": "∮",
    r"\sum": "∑",
    r"\prod": "∏",
    r"\coprod": "∐",
    r"\infty": "∞",
    r"\forall": "∀",
    r"\exists": "∃",
    r"\nexists": "∄",
    r"\emptyset": "∅",
    r"\varnothing": "⌀",
    r"\sqrt": "√",
    # Brackets & fences
    r"\langle": "⟨",
    r"\rangle": "⟩",
    r"\lceil": "⌈",
    r"\rceil": "⌉",
    r"\lfloor": "⌊",
    r"\rfloor": "⌋",
    r"\vert": "|",
    r"\lvert": "|",
    r"\rvert": "|",
    r"\Vert": "‖",
    r"\lVert": "‖",
    r"\rVert": "‖",
    # Ellipses & dots
    r"\cdots": "⋯",
    r"\ldots": "…",
    r"\dots": "…",
    r"\ddots": "⋱",
    r"\vdots": "⋮",
}

# Only true forms of a character. Unicode has no subscript D, b or c and no capitals; look-alikes stood in
# for them (a small rho for D, a beta for b, the small letter for a capital), and I_{DD} could not be read.
# A script without a form here is drawn as what it is, smaller and lower: :mod:`emtk.script_text`.
_SUBSCRIPTS: dict[str, str] = dict(zip(
    "0123456789+-=()aehijklmnoprstuvxβγρφχ",
    "₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎ₐₑₕᵢⱼₖₗₘₙₒₚᵣₛₜᵤᵥₓᵦᵧᵨᵩᵪ", strict=True))

_SUPERSCRIPTS: dict[str, str] = dict(zip(
    "0123456789+-=()abcdefghijklmnoprstuvwxyzABDEGHIJKLMNOPRTUVW′∘∗*",
    "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾ᵃᵇᶜᵈᵉᶠᵍʰⁱʲᵏˡᵐⁿᵒᵖʳˢᵗᵘᵛʷˣʸᶻᴬᴮᴰᴱᴳᴴᴵᴶᴷᴸᴹᴺᴼᴾᴿᵀᵁⱽᵂ′°**", strict=True))


def unicode_script(content: str, kind: str) -> str | None:
    """*content* as the glyphs Unicode has for a subscript (*kind* ``"_"``) or superscript (``"^"``);
    ``None`` where it lacks one.
    """
    table = _SUBSCRIPTS if kind == "_" else _SUPERSCRIPTS
    return "".join(table[c] for c in content) if all(c in table for c in content) else None


_MATH_FUNCTIONS = (
    "sin", "cos", "tan", "sec", "csc", "cot",
    "arcsin", "arccos", "arctan", "sinh", "cosh", "tanh",
    "exp", "ln", "log", "lg", "det", "dim", "ker",
    "lim", "max", "min", "sup", "inf", "arg", "deg", "gcd", "Pr",
)


def _extract_braced(s: str, start: int) -> tuple[str, int] | None:
    """Extract content inside matching braces {...} starting at *start*."""
    while start < len(s) and s[start].isspace():
        start += 1
    if start >= len(s) or s[start] != "{":
        return None
    depth = 0
    for i in range(start, len(s)):
        if s[i] == "{":
            depth += 1
        elif s[i] == "}":
            depth -= 1
            if depth == 0:
                return s[start + 1:i], i + 1
    return None


def normalize_latex(latex: str) -> str:
    """Normalize LaTeX formula string into a format mathtext can parse cleanly."""
    text = latex.strip()
    if text.startswith("$$") and text.endswith("$$"):
        text = text[2:-2].strip()
    elif text.startswith("$") and text.endswith("$"):
        text = text[1:-1].strip()

    # Environments (align, equation, matrix, cases, split, etc.)
    text = re.sub(
        r"\\begin\{(?:align|align\*|aligned|equation|equation\*|split|gather|gather\*|matrix|pmatrix|bmatrix|vmatrix|Vmatrix|array|cases)\}(.*?)\\end\{(?:align|align\*|aligned|equation|equation\*|split|gather|gather\*|matrix|pmatrix|bmatrix|vmatrix|Vmatrix|array|cases)\}",
        lambda m: m.group(1).replace(r"\\", " ").replace("&", " "),
        text,
        flags=re.DOTALL,
    )
    text = text.replace(r"\\", " ")
    text = re.sub(r"(?<!\\)&", "", text)
    text = re.sub(r"\s+", " ", text)

    # Fractions and binomials
    text = re.sub(r"\\(?:dfrac|tfrac|cfrac)(?![A-Za-z])", r"\\frac", text)
    text = re.sub(r"\\binom\s*\{([^}]+)\}\s*\{([^}]+)\}", r"{\1 \\choose \2}", text)

    # Common LaTeX macros and fonts
    text = re.sub(r"\\(?:text|textrm|mbox|textnormal)\s*\{", r"\\mathrm{", text)
    text = re.sub(r"\\(?:textbf)\s*\{", r"\\mathbf{", text)
    text = re.sub(r"\\(?:textit|emph)\s*\{", r"\\mathit{", text)
    text = re.sub(r"\\boxed\s*\{", "{", text)

    # Blackboard bold / script / sans-serif mapping
    text = re.sub(r"\\(?:mathbb|mathbf|bm|symbf)\s*\{([A-Za-z0-9])\}", r"\\mathbf{\1}", text)
    text = re.sub(r"\\(?:mathsf|mathtt|mathfrak|mathscr|mathcal)(?![A-Za-z])", r"\\mathrm", text)
    text = re.sub(r"\\(?:boldsymbol|bm|pmb)(?![A-Za-z])\s*", r"\\mathbf", text)

    # Delimiters
    text = re.sub(
        r"\\(?:Biggl|Biggr|biggl|biggr|Bigll|Bigl|Bigr|bigl|bigr|Bigg|bigg|Big|big)(?![A-Za-z])",
        "",
        text,
    )
    text = text.replace(r"\left.", "").replace(r"\right.", "")

    # Spacing and tags
    text = re.sub(r"\\(?:!|>|medspace|thinspace|thickspace|negthinspace)", " ", text)
    text = text.replace(r"\qquad", "  ").replace(r"\quad", " ")
    text = text.replace(r"\nonumber", "").replace(r"\notag", "")
    text = re.sub(r"\\label\s*\{[^}]*\}", "", text)
    text = re.sub(r"\\(?:displaystyle|textstyle|scriptstyle|limits|nolimits)\b", "", text)
    text = re.sub(r"\\operatorname\s*\*?\s*\{", r"\\mathrm{", text)

    return text.strip()


_SCRIPT_MARKUP = re.compile(r"(\\?)([_^])\{([^{}]*)\}")


def convert_script_markup(s: str) -> str:
    """Convert inline ``_{...}`` / ``^{...}`` markup to Unicode sub/superscripts.

    "R_{0} [Å]" becomes "R₀ [Å]" and "x^{2}" becomes "x²", for text that is kept
    as a string. Text that is drawn — widget labels, :func:`emtk.im.text`,
    :func:`emtk.im.label_text` — goes through :mod:`emtk.script_text`, which also
    draws the scripts Unicode has no characters for.

    Braces are required so ordinary text that merely contains ``_`` or ``^``
    (file names, units) is never mangled; ``\\_{...}`` / ``\\^{...}`` escape the
    markup. A group whose characters have no Unicode form is left unchanged,
    so the source string stays readable instead of silently losing content.
    """
    if "_" not in s and "^" not in s:
        return s

    def _sub(m: re.Match[str]) -> str:
        escape, kind, content = m.group(1), m.group(2), m.group(3)
        if escape:
            return f"{kind}{{{content}}}"
        mapped = unicode_script(content, kind)
        return m.group(0) if mapped is None else mapped

    return _SCRIPT_MARKUP.sub(_sub, s)


def _replace_scripts(text: str, make) -> str:
    """Every ``_x`` / ``^{…}`` of a formula replaced by ``make(kind, content)``."""
    out, at = [], 0
    while at < len(text):
        kind = text[at]
        if kind == "\\" and at + 1 < len(text):
            out.append(text[at:at + 2])     # an escaped character, \\_ for one, is no script
            at += 2
            continue
        group = None
        if kind in "_^":
            single = text[at + 1:at + 2]
            if single == "{":
                group = _extract_braced(text, at + 1)
            elif single.strip() and single not in "\\}_^":
                group = single, at + 2
        if group is None:
            out.append(kind)
            at += 1
        else:
            out.append(make(kind, group[0]))
            at = group[1]
    return "".join(out)


# Stand for braces that stay while those of LaTeX's own grouping are taken away.
_OPEN, _CLOSE = "\x0e", "\x0f"


def latex_to_unicode(latex: str, markup: bool = False) -> str:
    """Best-effort conversion of a LaTeX formula into clean Unicode text.

    Unicode has few subscripts: ``R_0`` becomes ``R₀``, but there is no subscript ``D``. Such a
    script reads ``I_(DD)``, or stays as ``I_{DD}`` with *markup*, which every text of emtk draws
    smaller and lower (:mod:`emtk.script_text`).
    """
    text = normalize_latex(latex)

    # "\frac12" is one half, "\frac1{x}" one over x
    text = re.sub(r"\\frac\s*(\d)\s*(\d)", r"\\frac{\1}{\2}", text)
    text = re.sub(r"\\frac\s*(\d)\s*(?=\{)", r"\\frac{\1}", text)

    # Nested fraction replacement via balanced braces
    frac_pat = re.compile(r"\\(?:frac|tfrac|dfrac|cfrac)")
    while True:
        m = frac_pat.search(text)
        if not m:
            break
        pos = m.end()
        num_res = _extract_braced(text, pos)
        if num_res is None:
            break
        num, next_pos = num_res
        den_res = _extract_braced(text, next_pos)
        if den_res is None:
            break
        den, end_pos = den_res
        text = text[:m.start()] + f"({num.strip()})/({den.strip()})" + text[end_pos:]

    # Square root
    while (m := re.search(r"\\sqrt(?=\{)", text)) and (radicand := _extract_braced(text, m.end())):
        text = f"{text[:m.start()]}√({radicand[0]}){text[radicand[1]:]}"

    # Standard math functions (\sin, \cos, \ln, etc.)
    # ``(?![A-Za-z])``, not ``\b``: in ``\log_{10}`` the next character is ``_``, a word
    # character, so ``\b`` never matched and the catch-all below deleted ``\log``
    # whole ("A = ₁₀(I₀/I)"). A name followed by a symbol or letter gets
    # its space ("sin θ", not "sinθ").
    for fn in _MATH_FUNCTIONS:
        text = re.sub(r"\\" + fn + r"(?![A-Za-z])\s*(?=[A-Za-z\\])", fn + " ", text)
        text = re.sub(r"\\" + fn + r"(?![A-Za-z])", fn, text)

    # Accents: \hat{x} -> x̂, \bar{x} -> x̄, \vec{x} -> x⃗, \dot{x} -> ẋ, \ddot{x} -> ẍ, \tilde{x} -> x̃
    _ACCENTS = {
        "hat": "\u0302",
        "bar": "\u0304",
        "vec": "\u20D7",
        "dot": "\u0307",
        "ddot": "\u0308",
        "tilde": "\u0303",
    }
    for acc_cmd, acc_char in _ACCENTS.items():
        text = re.sub(
            r"\\" + acc_cmd + r"\{([^}]+)\}",
            lambda m, c=acc_char: m.group(1) + c,
            text,
        )

    # Greek letters and math symbols
    for cmd, sym in _GREEK_AND_SYMBOLS.items():
        text = re.sub(re.escape(cmd) + r"(?![A-Za-z])", sym, text)

    # Font wrappers keep their content: ``_{\mathrm{inner: fit ...}}`` must reach the
    # script rule below as ``_{inner: fit ...}``, not with ``\mathrm{`` inside it.
    for _ in range(4):
        # ``_\mathrm{bg}`` is the script of all of "bg", not of its first letter
        text = re.sub(r"([_^])\s*\\(?:mathrm|mathbf|mathit|mathcal)\s*\{([^{}]*)\}", r"\1{\2}", text)
        text, count = re.subn(
            r"\\(?:mathrm|mathbf|mathit|mathcal|underbrace|overbrace|underline|overline)"
            r"\s*\{([^{}]*)\}", r"\1", text)
        if not count:
            break

    text = re.sub(r"\\[,;: ]", " ", text)
    text = re.sub(r"\\([%#&$])", r"\1", text)
    text = text.replace(r"\{", _OPEN).replace(r"\}", _CLOSE)

    # A script group with a character Unicode has no sub/superscript for (most letters,
    # spaces, punctuation) stays together: half-converting it scattered subscript letters
    # through an annotation ("VBEM\u2098\u2090\u209c\u2095...").
    def _inner(kind: str, content: str) -> str:
        """A script within a script: small already, so its mark is enough."""
        content = _tidy(content)
        return unicode_script(content, kind) or kind + content

    def _tidy(content: str) -> str:
        content = re.sub(r"\\[A-Za-z]+", "", _replace_scripts(content, _inner))
        content = content.replace(r"\|", "|").replace("{", "").replace("}", "")
        return re.sub(r"\s*,\s*", ",", re.sub(r"\s+", " ", content)).strip()

    def _script(kind: str, content: str) -> str:
        content = _tidy(content)
        mapped = unicode_script(content, kind)
        if mapped is not None:
            return mapped
        if markup:
            return f"{kind}{_OPEN}{content}{_CLOSE}"
        return f"{kind}({content})" if len(content) > 1 else f"{kind}{content}"

    text = _replace_scripts(text, _script)

    # Strip formatting tags and delimiters
    text = re.sub(r"\\(?:left|right|mathrm|mathbf|mathit|mathcal)\b", "", text)
    text = re.sub(r"\\[A-Za-z]+", "", text)
    text = text.replace("{", "").replace("}", "").replace(r"\_", "_").replace(r"\|", "|")
    return re.sub(r"\s+", " ", text).strip().replace(_OPEN, "{").replace(_CLOSE, "}")


#: Default pixel budget of a texture cache: 4 million texels, 16 MB of RGBA.
DEFAULT_MAX_TEXELS = 4_000_000


def _texels(texture: Texture) -> int:
    return texture.width * texture.height


class MathTextureCache:
    """LRU Texture cache for rasterized LaTeX mathematics."""

    def __init__(self, maxsize: int = 256, max_texels: int = DEFAULT_MAX_TEXELS) -> None:
        self.maxsize = maxsize
        #: Pixel budget over all cached formulas. A count bound alone is no bound
        #: on memory: a documentation sweep fills 256 entries with display
        #: equations ~900 px wide, ~10 million texels (40 MB) that nothing frees.
        self.max_texels = max_texels
        self._texels = 0
        self._cache: dict[tuple[str, tuple[int, int, int, int], float, int], Texture] = {}
        self._keys: list[tuple[str, tuple[int, int, int, int], float, int]] = []

    @property
    def texels(self) -> int:
        """Pixels held by the cached formulas."""
        return self._texels

    def get(
        self,
        formula: str,
        colour: tuple[int, int, int, int],
        font_size: float,
        dpi: int,
    ) -> Texture | None:
        """The picture of *formula* in this colour, size and resolution, or ``None``."""
        key = (formula, colour, font_size, dpi)
        tex = self._cache.get(key)
        if tex is not None:
            # Move to MRU
            self._keys.remove(key)
            self._keys.append(key)
        return tex

    def put(
        self,
        formula: str,
        colour: tuple[int, int, int, int],
        font_size: float,
        dpi: int,
        texture: Texture,
    ) -> None:
        """Keep the picture of *formula*."""
        key = (formula, colour, font_size, dpi)
        if key in self._cache:
            self._keys.remove(key)
            self._texels -= _texels(self._cache.pop(key))
        # Least recently used out until both bounds hold; the newcomer always stays,
        # even alone over budget, because the caller is about to draw it.
        while self._keys and (len(self._keys) >= self.maxsize
                              or self._texels + _texels(texture) > self.max_texels):
            oldest = self._keys.pop(0)
            self._texels -= _texels(self._cache.pop(oldest))
        self._cache[key] = texture
        self._texels += _texels(texture)
        self._keys.append(key)

    def clear(self) -> None:
        """Forget all pictures."""
        self._cache.clear()
        self._keys.clear()
        self._texels = 0


_GLOBAL_MATH_CACHE = MathTextureCache()


def _color_to_rgba_tuple(c: object) -> tuple[int, int, int, int]:
    if isinstance(c, (list, tuple)) and len(c) >= 3:
        r, g, b = int(c[0]), int(c[1]), int(c[2])
        a = int(c[3]) if len(c) > 3 else 255
        return (r, g, b, a)
    if isinstance(c, str):
        hex_val = c.lstrip("#")
        if len(hex_val) == 6:
            return (int(hex_val[0:2], 16), int(hex_val[2:4], 16), int(hex_val[4:6], 16), 255)
        if len(hex_val) == 8:
            return (int(hex_val[0:2], 16), int(hex_val[2:4], 16), int(hex_val[4:6], 16), int(hex_val[6:8], 16))
    return (255, 255, 255, 255)


def render_math_to_texture(
    formula: str,
    colour: tuple[int, int, int, int] | str = (255, 255, 255, 255),
    font_size: float = 14.0,
    dpi: int = 144,
    cache: MathTextureCache | None = None,
) -> Texture | None:
    """Render LaTeX formula to an RGBA EMTK Texture with transparent background.

    Parameters
    ----------
    formula : str
        LaTeX mathematical expression.
    colour : tuple or str
        RGBA colour tuple or hex string.
    font_size : float
        Font size in points.
    dpi : int
        Rendering DPI (default 144 for crisp high-DPI).
    cache : MathTextureCache, optional
        Optional custom cache instance.

    Returns
    -------
    Texture or None
        Cached EMTK Texture or None if rasterization failed.
    """
    if cache is None:
        cache = _GLOBAL_MATH_CACHE

    rgba = _color_to_rgba_tuple(colour)
    norm = normalize_latex(formula)
    if not norm:
        return None

    cached = cache.get(norm, rgba, font_size, dpi)
    if cached is not None:
        return cached

    try:
        from .tex import TexError, render_rgba
        from .texture import Texture
    except Exception as e:  # pragma: no cover - Pillow missing
        logger.debug("emtk.tex unavailable for math rendering: %s", e)
        return None

    try:
        # Display style: limits stacked on sums, fractions at text size -- the
        # look help pages had from the engine this replaces.
        w, h, px, _baseline = render_rgba(norm, font_size * dpi / 72.0, colour=rgba,
                                          pad=max(1, int(round(0.03 * dpi))), display=True)
        tex = Texture(w, h, px, filter="linear")
        cache.put(norm, rgba, font_size, dpi, tex)
        return tex
    except TexError as e:
        logger.debug("render_math_to_texture: %r is outside emtk.tex: %s", formula, e)
        return None
    except Exception as e:
        logger.debug("render_math_to_texture failed for %r: %s", formula, e)
        return None


def calc_math_size(
    formula: str,
    font_size: float = 14.0,
    dpi: int = 144,
    scale: float = 0.5,
) -> tuple[float, float]:
    """Calculate the layout size of a LaTeX formula (typeset, not drawn)."""
    norm = normalize_latex(formula)
    if norm:
        try:
            from .tex import typeset

            layout = typeset(norm, font_size * dpi / 72.0, display=True)
            pad = 2 * max(1, int(round(0.03 * dpi)))
            return ((layout.width + pad) * scale, (layout.height + layout.depth + pad) * scale)
        except Exception as e:  # noqa: BLE001 - fall back to the Unicode estimate
            logger.debug("calc_math_size: %r not typeset: %s", formula, e)
    # Fallback approximation based on Unicode text
    u = latex_to_unicode(formula)
    return (len(u) * font_size * 0.6, font_size * 1.4)
