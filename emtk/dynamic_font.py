"""Glyphs for the rest of Unicode, rasterised when they are first drawn.

Why the baked atlas is not enough
---------------------------------
The chrome's font is baked at build time into one image, which is what lets it
draw where there is no font engine. An atlas is a fixed-size image, so it holds
a *chosen* set: ASCII, the chrome's own symbols, and the accented Latin letters
people type. Everything else drew as nothing -- so "Zelldichte für Fläche" came
back as "Zelldichte f r Fl che", with no error anywhere, and Greek, Cyrillic,
CJK and every symbol were simply invisible.

Unicode has about 150,000 assigned codepoints. Baking them is not an option and
choosing a bigger subset only moves the edge. So the edge is removed instead:
anything not baked is rasterised **on first use** into a cache appended below
the baked rows, and the texture is updated. The first frame that shows a new
character pays for it; every frame after reads the cache.

What this does not do
---------------------
It does not make the chrome proportional. The layout is monospaced throughout --
every cell is one advance wide, and the panel's arithmetic depends on it -- so a
glyph that is *drawn* wider than a cell is scaled to fit rather than allowed to
overlap its neighbour. For a CJK character, whose natural width is two cells,
that means it renders narrow. Legible and honest; the alternative is a layout
that shifts under text nobody measured.

It also cannot invent a glyph the system has no font for. The rasteriser walks a
short chain of fonts and falls back to the atlas's own placeholder, which is
visible -- the failure this whole module exists to stop being an invisible one.
"""
from __future__ import annotations

import functools
import logging
import os
import pathlib
from collections import OrderedDict

import numpy as np

from .font_cmap import codepoints, face_count

__all__ = ["FONT_CANDIDATES", "GlyphCache"]

logger = logging.getLogger(__name__)

#: Fonts tried in order, first that has the character wins. Menlo first because
#: it is what the atlas is baked from, so a character it covers looks identical
#: whether it came from the bake or from here. The rest are coverage: a
#: pan-Unicode face, then the symbol and CJK faces macOS ships.
#:
#: Paths rather than family names: this runs where there may be no font
#: database to query, and a missing file is skipped rather than fatal.
FONT_CANDIDATES: tuple[str, ...] = (
    "/System/Library/Fonts/Menlo.ttc",
    "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
    "/System/Library/Fonts/Apple Symbols.ttf",
    # The only macOS face with the late Unicode subscripts (ₖ ₘ ₙ ₚ ₛ ₜ):
    # without it τ_k in a documentation formula drew as a .notdef box.
    "/System/Library/Fonts/SFNS.ttf",
    "/System/Library/Fonts/Apple Color Emoji.ttc",
    "/System/Library/Fonts/Hiragino Sans GB.ttc",
    "/System/Library/Fonts/STHeiti Light.ttc",
    "/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf",
    "/usr/share/fonts/noto-color-emoji/NotoColorEmoji.ttf",
    # Fedora ships the colour emoji only as COLRv1, which Pillow does not draw: the same pictures in
    # one colour, instead of the hairlines of Symbola.
    "/usr/share/fonts/google-noto-emoji-fonts/NotoEmoji-Regular.ttf",
    "/usr/share/fonts/truetype/ancient-scripts/Symbola.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "C:/Windows/Fonts/seguiemj.ttf",
    "C:/Windows/Fonts/consola.ttf",
    "C:/Windows/Fonts/arialuni.ttf",
)

#: Font files looked up **by name** under :data:`_FONT_ROOTS`, after the paths above.
#: Distributions disagree on where a font lives -- Debian keeps DejaVu under
#: ``truetype/dejavu/``, Fedora under ``dejavu-sans-fonts/``, Symbola under
#: ``gdouros-symbola/`` -- so a fixed path finds the font on one and nothing on the
#: other, and on Fedora every Greek, Cyrillic, CJK and symbol glyph drew as nothing.
#: Mono faces first (the layout is monospaced), then coverage.
FONT_FILE_NAMES: tuple[str, ...] = (
    "DejaVuSansMono.ttf",
    "NotoSansMono-Regular.ttf",
    "NotoSansMonoCJK-VF.ttc",
    "NotoSansMonoCJKsc-Regular.otf",
    "NotoSansCJK-Regular.ttc",
    "NotoSansCJK-VF.ttc",
    "DroidSansFallbackFull.ttf",
    "NotoSans-Regular.ttf",
    "NotoSansSymbols2-Regular.ttf",
    "NotoSansSymbols-Regular.ttf",
    "Symbola.ttf",
    "DejaVuSans.ttf",
    "NotoColorEmoji.ttf",
    # Windows: signs and stars, then Latin to Arabic, Chinese (with kana), Japanese, Korean.
    "seguisym.ttf",
    "segoeui.ttf",
    "msyh.ttc",
    "YuGothM.ttc",
    "msgothic.ttc",
    "malgun.ttf",
    "simsun.ttc",
)


def _windows_font_roots(environ=os.environ) -> tuple[str, ...]:
    """The fonts of Windows, and those one user installed without administrator rights."""
    roots = [os.path.join(environ.get("WINDIR") or "C:/Windows", "Fonts")]
    if environ.get("LOCALAPPDATA"):
        roots.append(os.path.join(environ["LOCALAPPDATA"], "Microsoft", "Windows", "Fonts"))
    return tuple(roots)


#: Where font files are searched by name (recursively), in order.
_FONT_ROOTS: tuple[str, ...] = (
    "/usr/share/fonts",
    "/usr/local/share/fonts",
    "~/.local/share/fonts",
    "~/.fonts",
    "/System/Library/Fonts",
    "/Library/Fonts",
    "~/Library/Fonts",
    *_windows_font_roots(),
)

_FONT_SUFFIXES = (".ttf", ".ttc", ".otf", ".otc")


@functools.lru_cache(maxsize=1)
def _font_index() -> dict[str, str]:
    """``{file name in lower case: path}`` of every font file under :data:`_FONT_ROOTS` (first
    root wins). Windows spells one file ``msyh.ttc`` or ``MSYH.TTC``, depending on its version.

    One walk per process: the font directories do not change while it runs, and the
    walk is only paid when a glyph outside the baked atlas is first drawn.
    """
    index: dict[str, str] = {}
    for root in _FONT_ROOTS:
        base = pathlib.Path(root).expanduser()
        if not base.is_dir():
            continue
        for directory, _dirs, files in os.walk(base):
            for name in files:
                if name.lower().endswith(_FONT_SUFFIXES):
                    index.setdefault(name.lower(), os.path.join(directory, name))
    return index


def font_file(name: str) -> str:
    """The path of the font file *name* on this machine, or ``""``."""
    return _font_index().get(name.lower(), "")


def is_colour_font(path: str) -> bool:
    """Whether the font at *path* draws emoji as pictures (bitmaps, which are no outlines to set
    text with). Noto Emoji has the pictures of Noto Color Emoji as outlines, like letters."""
    name = pathlib.PurePath(path).name.lower()
    return "emoji" in name and not name.startswith("notoemoji")


@functools.lru_cache(maxsize=1)
def _candidate_paths() -> tuple[str, ...]:
    """The fonts to try, in order: :data:`FONT_CANDIDATES` where they are, else found by
    name, then :data:`FONT_FILE_NAMES` found by name; duplicates and missing files dropped."""
    found: list[str] = []
    for path in FONT_CANDIDATES:
        if not pathlib.Path(path).exists():
            path = font_file(pathlib.PurePath(path).name)
        if path and path not in found:
            found.append(path)
    for name in FONT_FILE_NAMES:
        path = font_file(name)
        if path and path not in found:
            found.append(path)
    return tuple(found)


#: Rows the runtime glyph cache may grow to (16 cells each): 1024 glyphs. Beyond it the glyph used
#: longest ago is evicted -- a frame showing more different runtime glyphs than that at once would
#: still trade cells, which no screen of text does.
MAX_ROWS = 64


class GlyphCache:
    """Glyphs rasterised at runtime, in rows appended below the baked atlas.

    Parameters
    ----------
    cell : tuple of int
        ``(width, height)`` of one cell, in texels -- the baked atlas's own, so
        a runtime glyph is laid out exactly like a baked one.
    ascent : int
        Baseline offset inside the cell, again the atlas's.
    columns : int
        Cells per row. The baked atlas uses 16 and the cache matches it, so the
        two halves of the texture have the same stride.
    rows : int
        How many rows to reserve. 16 rows x 16 columns is 256 live glyphs,
        which is a page of CJK or several alphabets at once; beyond that the
        least recently used cell is taken.

    Attributes
    ----------
    dirty : list
        Cells rasterised since the last :meth:`take_dirty`, for the backend to
        upload. The cache never touches the GPU itself: it is drawn by three
        different backends and knows about none of them.
    """

    def __init__(self, cell, ascent: int, columns: int = 16, rows: int = 16,
                 pad: int = 0, advance: int | None = None,
                 em: float | None = None) -> None:
        self.cell_w, self.cell_h = int(cell[0]), int(cell[1])
        #: The baked face's em, in texels: the size a runtime glyph is drawn
        #: at. Without it the size was guessed from the cell height (0.72 of
        #: it), which is the em *plus* the line gap and the pads -- 1.66x too
        #: large, so a ✕ came out as a tall letter squeezed into one advance:
        #: an "X" beside the word Close, not the close mark.
        self.em = float(em) if em else None
        self.ascent = int(ascent)
        #: Where the pen sits in a baked cell (``pad`` texels from its left and
        #: top) and how wide one advance is, in texels: a cell is the advance
        #: plus a pad on each side, and the painters place every cell -- baked or
        #: rasterised here -- as a whole, ``pad`` to the left of the pen. A glyph
        #: drawn across the whole cell therefore ran ``pad`` texels into each
        #: neighbour, which is how CJK came out as overlapping strokes.
        self.pad = max(0, int(pad))
        self.advance = int(advance) if advance else max(1, self.cell_w - 2 * self.pad)
        self.columns = int(columns)
        self.rows = int(rows)
        self.image = np.zeros(
            (self.rows * self.cell_h, self.columns * self.cell_w, 4), dtype=np.uint8
        )
        #: char -> (x, y, w, h) in the cache's own coordinates.
        self._cells: dict[str, tuple[int, int, int, int]] = {}
        #: Least recently used first, for the eviction a cache at :data:`MAX_ROWS` needs.
        self._order: OrderedDict[str, None] = OrderedDict()
        self.dirty: list[tuple[int, int, int, int]] = []
        #: Bumped by every glyph stored. A *consumed* dirty list cannot serve
        #: two textures -- the second one gets nothing, which is how the
        #: offscreen grab drew blanks while the window drew glyphs. Each
        #: backend remembers the version it last uploaded instead, so any
        #: number of devices can be fed from one cache.
        self.version = 0
        #: path -> loaded PIL font, and path -> covered codepoints. Both are
        #: per file and neither changes while the program runs.
        self._loaded: dict = {}
        self._coverage_cache: dict = {}
        self._unavailable = False

    # ------------------------------------------------------------------ #
    @property
    def capacity(self) -> int:
        """How many glyphs fit before one has to be evicted."""
        return self.columns * self.rows

    def cell_of(self, char: str) -> tuple[int, int, int, int] | None:
        """The cache cell for *char*, rasterising it if this is its first use.

        Returns
        -------
        tuple or None
            ``(x, y, w, h)`` in the cache image, or ``None`` when no font on
            this machine has the character -- the caller then draws the atlas's
            placeholder, which is visible.
        """
        found = self._cells.get(char)
        if found is not None:
            self._order.move_to_end(char)  # recently used: evicted last
            return found
        if self._unavailable:
            return None
        rendered = self._rasterise(char)
        if rendered is None:
            return None
        return self._store(char, rendered)

    def take_dirty(self) -> list:
        """Return the cells written since the last call, and forget them.

        Only useful with a single consumer. Anything drawing to more than one
        texture should compare :attr:`version` instead -- see the note there.
        """
        pending, self.dirty = self.dirty, []
        return pending

    # ------------------------------------------------------------------ #
    def _font_for(self, char: str):
        """The first candidate font that actually **covers** *char*.

        Coverage is read from the font's own character map, not guessed from
        whether it drew something: a font asked for a character it lacks
        happily draws its "tofu" box, so "did it render?" answers yes for every
        font and the first candidate always wins. That is why CJK came out as
        empty boxes while Greek and Cyrillic worked -- Menlo has Greek, has no
        kanji, and was drawing the box.
        """
        from .icons import _emoji_default  # noqa: PLC0415

        code = ord(char)
        paths = _candidate_paths()
        if not _emoji_default(code):        # ✈ in a sentence is a sign, not a picture
            paths = sorted(paths, key=lambda path: "emoji" in pathlib.PurePath(path).name.lower() or "seguiemj" in path.lower())
        for path in paths:
            covered = self._coverage(path)
            if covered is None or code not in covered:
                continue
            font = self._loaded.get(path)
            if font is None:
                font = self._load(path)
                if font is None:
                    continue
            return font
        return None

    def _coverage(self, path: str):
        """The codepoints a font file covers, or ``None`` if it cannot be read.

        Read once per file and cached: parsing a font's tables is milliseconds,
        and the answer does not change while the program runs.
        """
        if path in self._coverage_cache:
            return self._coverage_cache[path]
        covered = None
        if pathlib.Path(path).exists():
            try:
                covered = frozenset().union(
                    *(codepoints(path, face) for face in range(face_count(path))))
            except Exception:  # noqa: BLE001 - an unreadable font is skipped
                covered = None
        self._coverage_cache[path] = covered
        return covered

    def _load(self, path: str):
        """Load one font at the cell's size, remembering it."""
        try:
            from PIL import ImageFont  # noqa: PLC0415
        except ImportError:
            self._unavailable = True
            logger.debug("no PIL: runtime glyphs are unavailable")
            return None
        # Sized from the cell's height rather than a point size: the baked
        # atlas is supersampled, and matching its *cell* is what makes a
        # runtime glyph the same size as a baked one.
        size = max(int(round(self.em)) if self.em else int(self.cell_h * 0.72), 6)
        try:
            font = ImageFont.truetype(path, size)
        except Exception:
            # Fallback for bitmap/sbix fonts (e.g. Apple Color Emoji) requiring fixed strike sizes
            try:
                strike = min([20, 32, 40, 48, 64, 96, 160], key=lambda s: abs(s - size))
                font = ImageFont.truetype(path, strike)
            except Exception:
                return None
        self._loaded[path] = font
        return font

    def _rasterise(self, char: str):
        """Draw one character into a cell-sized RGBA array, or ``None``."""
        font = self._font_for(char)
        if font is None:
            return None
        try:
            from PIL import Image, ImageDraw  # noqa: PLC0415

            name = str(getattr(font, "path", "")).lower()
            if "emoji" in pathlib.PurePath(name).name:
                return self._rasterise_strike(char, font)
            if "seguiemj" in name:
                # Segoe UI Emoji is scalable: its pictures have colour layers, its plain
                # signs (a cross, a half circle) are outlines and are set like text below.
                # Set like text, a picture is only the hairline around it.
                cell = self._rasterise_strike(char, font, outlines=False)
                if cell is not None:
                    return cell

            # Measured first: a glyph wider than one advance is narrowed to
            # fit it rather than allowed to run into its neighbour, because the
            # layout is monospaced and nothing downstream would notice. The
            # glyph sits on the baked glyphs' baseline (``pad + ascent`` from
            # the cell's top) and inside the advance (``pad`` from its left).
            baseline = self.pad + self.ascent
            box = font.getbbox(char, anchor="ls")
            if box is None:
                return None
            width = max(int(box[2] - box[0]), 1)
            room = max(self.advance - 1, 1)
            canvas = Image.new("RGBA", (width + 2, self.cell_h), (0, 0, 0, 0))
            ImageDraw.Draw(canvas).text(
                (1 - box[0], baseline), char, fill=(255, 255, 255, 255), font=font, anchor="ls"
            )
            if width + 2 > room:
                canvas = canvas.resize((room, canvas.height), Image.LANCZOS)
            ink = np.asarray(canvas.split()[-1], dtype=np.uint8)
            alpha = np.zeros((self.cell_h, self.cell_w), dtype=np.uint8)
            # A narrow glyph keeps its own place in the advance (its bearing);
            # one that was narrowed fills the advance.
            left = self.pad + (max(int(box[0]) - 1, 0) if width + 2 <= room else 0)
            span = min(ink.shape[1], self.cell_w - left)
            alpha[:, left:left + span] = ink[: self.cell_h, :span]
            if alpha.max() == 0:
                # The font has no glyph and drew its own blank. Reported as a
                # miss so the caller shows the placeholder: a blank cell here
                # would be the invisible failure again, one layer down.
                return None
        except Exception:  # noqa: BLE001 - a glyph is not worth a frame
            logger.debug("could not rasterise %r", char, exc_info=True)
            return None
        return self._cell_from_alpha(alpha)

    def _rasterise_strike(self, char: str, font, outlines: bool = True):
        """A colour-bitmap glyph (an emoji) as a one-colour mask.

        Colour emoji fonts only load at fixed bitmap strikes (160 px for Apple
        Color Emoji), far larger than a cell. Drawn into a cell-sized canvas
        the strike is cropped to its top-left corner and the mask comes out a
        solid block, so the glyph is drawn whole at its strike size and scaled
        down. The atlas draws monochrome masks, so the picture becomes one:
        the glyph's alpha is its silhouette and its darker pixels (outlines,
        the details inside the shape) are kept, its light fill is thinned.

        With *outlines* off, a glyph without colour of its own is ``None``.
        """
        try:
            from PIL import Image, ImageDraw, ImageFont  # noqa: PLC0415

            # The strike nearest the cell can lack a glyph the font has at
            # another one -- 🧾 draws blank at 40 px and whole at 160 -- so the
            # strikes are walked outwards until one inks. Giving up on the
            # nearest is how a pictograph drew the placeholder on a machine
            # whose colour font has it.
            from .icons import _is_outline_only  # noqa: PLC0415

            canvas = bbox = None
            outline = False
            strikes = sorted((20, 32, 40, 48, 64, 96, 160),
                             key=lambda size: abs(size - font.size))
            for strike in strikes:
                try:
                    face = font if strike == font.size else ImageFont.truetype(
                        str(getattr(font, "path", "")), strike
                    )
                except Exception:  # noqa: BLE001 - a size the font refuses
                    continue
                side = int(strike * 1.6)

                def draw(fill, face=face, side=side):
                    canvas = Image.new("RGBA", (side, side), (0, 0, 0, 0))
                    ImageDraw.Draw(canvas).text((side // 2, side // 2), char, font=face,
                                                fill=fill, anchor="mm", embedded_color=True)
                    return canvas

                canvas = draw((255, 255, 255, 255))
                bbox = canvas.getbbox()
                outline = bbox is not None and _is_outline_only(canvas, draw)
                if outline and not outlines:
                    return None
                if bbox is not None:
                    break
            if canvas is None or bbox is None:
                return None
            canvas = canvas.crop(bbox)
            # Inside its own advance: a cell is three advances wide, and a picture across all of
            # it lay on the letters before and after.
            target = max(int(self.cell_h * 0.78), 6)
            factor = min(target / canvas.height, self.advance / canvas.width)
            small = canvas.resize(
                (max(int(canvas.width * factor), 1), max(int(canvas.height * factor), 1)),
                Image.LANCZOS,
            )
            rgba = np.asarray(small, dtype=np.float32) / 255.0
            luminance = rgba[..., :3] @ np.array([0.299, 0.587, 0.114], dtype=np.float32)
            mask = rgba[..., 3] * (1.0 if outline else np.clip(1.25 - luminance, 0.25, 1.0))
            alpha = np.zeros((self.cell_h, self.cell_w), dtype=np.uint8)
            top = max((self.cell_h - mask.shape[0]) // 2, 0)
            left = max(self.pad + (self.advance - mask.shape[1]) // 2, 0)
            h = min(mask.shape[0], self.cell_h - top)
            w = min(mask.shape[1], self.cell_w - left)
            alpha[top:top + h, left:left + w] = (mask[:h, :w] * 255).astype(np.uint8)
            if alpha.max() == 0:
                return None
        except Exception:  # noqa: BLE001 - a glyph is not worth a frame
            logger.debug("could not rasterise emoji %r", char, exc_info=True)
            return None
        return self._cell_from_alpha(alpha)

    def _cell_from_alpha(self, alpha):
        cell = np.zeros((self.cell_h, self.cell_w, 4), dtype=np.uint8)
        rows, columns = alpha.shape[:2]
        cell[:rows, :columns, 0] = 255
        cell[:rows, :columns, 1] = 255
        cell[:rows, :columns, 2] = 255
        cell[:rows, :columns, 3] = alpha
        return cell

    def _store(self, char: str, cell) -> tuple[int, int, int, int]:
        """Put a rasterised cell in the cache and return where it went.

        A full cache **grows** (twice the rows, up to :data:`MAX_ROWS`) before it evicts, and then
        evicts the glyph used longest ago. It evicted the oldest *stored* glyph before, at 256: a
        glyph the same frame had already placed then had its cell overwritten by the new one --
        that text showed the wrong glyph for a frame, and once more than 256 runtime glyphs were in
        use (units, Greek, arrows, file names) it did so frame after frame: flicker.
        """
        if len(self._order) >= self.capacity and not self._grow():
            evicted, _ = self._order.popitem(last=False)
            self._cells.pop(evicted, None)
        used = {c[1] // self.cell_h * self.columns + c[0] // self.cell_w
                for c in self._cells.values()}
        index = next(i for i in range(self.capacity) if i not in used)

        x = (index % self.columns) * self.cell_w
        y = (index // self.columns) * self.cell_h
        self.image[y:y + self.cell_h, x:x + self.cell_w] = cell
        rect = (x, y, self.cell_w, self.cell_h)
        self._cells[char] = rect
        self._order[char] = None
        self.dirty.append(rect)
        self.version += 1
        return rect

    def _grow(self) -> bool:
        """Twice the rows (the cells keep their places); whether it grew.

        The image is taller afterwards: a host that holds the glyphs in a texture of its own makes
        it again at :attr:`Atlas.texture_height <emtk.font.Atlas.texture_height>`.
        """
        if self.rows >= MAX_ROWS:
            return False
        rows = min(MAX_ROWS, self.rows * 2)
        grown = np.zeros((rows * self.cell_h, self.columns * self.cell_w, 4), dtype=np.uint8)
        grown[: self.image.shape[0]] = self.image
        self.image, self.rows = grown, rows
        self.version += 1
        return True
