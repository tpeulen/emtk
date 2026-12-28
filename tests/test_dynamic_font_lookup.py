"""The runtime coverage fonts are found by file name, wherever the distribution keeps them.

Fixed paths found DejaVu and Symbola on Debian (``truetype/dejavu/``) and nothing on
Fedora (``dejavu-sans-fonts/``, ``gdouros-symbola/``), so every glyph outside the baked
atlas drew as nothing there. These tests build a Fedora-shaped tree and never read the
host's fonts.
"""

from __future__ import annotations

import pathlib
import sys

import pytest

from emtk import dynamic_font


@pytest.fixture
def fedora(tmp_path, monkeypatch):
    """A /usr/share/fonts laid out the Fedora way, as the only font root."""
    root = tmp_path / "share" / "fonts"
    files = {
        "dejavu-sans-fonts/DejaVuSans.ttf",
        "gdouros-symbola/Symbola.ttf",
        "google-noto/NotoSansMono-Regular.ttf",
        "google-noto/NotoSansSymbols2-Regular.ttf",
        "google-noto-sans-mono-cjk-vf-fonts/NotoSansMonoCJK-VF.ttc",
        "google-noto/README.txt",
    }
    for rel in files:
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"")
    monkeypatch.setattr(dynamic_font, "_FONT_ROOTS", (str(root), str(tmp_path / "absent")))
    # Debian's paths, which do not exist here.
    monkeypatch.setattr(
        dynamic_font,
        "FONT_CANDIDATES",
        ("/nonexistent/truetype/ancient-scripts/Symbola.ttf", "/nonexistent/DejaVuSans.ttf"),
    )
    dynamic_font._font_index.cache_clear()
    dynamic_font._candidate_paths.cache_clear()
    yield root
    dynamic_font._font_index.cache_clear()
    dynamic_font._candidate_paths.cache_clear()


def test_fedora_fonts_are_found_by_name(fedora):
    """A missing fixed path is looked up by its file name under the font roots."""
    paths = dynamic_font._candidate_paths()
    assert paths[:2] == (
        str(fedora / "gdouros-symbola" / "Symbola.ttf"),
        str(fedora / "dejavu-sans-fonts" / "DejaVuSans.ttf"),
    )
    assert str(fedora / "google-noto" / "NotoSansMono-Regular.ttf") in paths
    assert str(fedora / "google-noto-sans-mono-cjk-vf-fonts" / "NotoSansMonoCJK-VF.ttc") in paths


def test_each_font_appears_once_and_non_fonts_are_ignored(fedora):
    """A file reached both as a fixed path and by name is tried once; README is no font."""
    paths = dynamic_font._candidate_paths()
    assert len(paths) == len(set(paths))
    assert not any(p.endswith("README.txt") for p in paths)


def test_a_path_that_exists_is_used_as_given(fedora, tmp_path, monkeypatch):
    """The fixed path stays the fast path: it wins over a same-named file under a root."""
    direct = tmp_path / "direct" / "Symbola.ttf"
    direct.parent.mkdir()
    direct.write_bytes(b"")
    monkeypatch.setattr(dynamic_font, "FONT_CANDIDATES", (str(direct),))
    dynamic_font._candidate_paths.cache_clear()
    assert dynamic_font._candidate_paths()[0] == str(direct)


@pytest.fixture
def windows(tmp_path, monkeypatch):
    """The fonts folders of a Windows machine: the system's and the user's own, spelled as it likes."""
    system, user = tmp_path / "Windows" / "Fonts", tmp_path / "Local" / "Microsoft" / "Windows" / "Fonts"
    covers = {"consola.ttf": "Aα", "seguiemj.ttf": "🚀⭐", "SEGUISYM.TTF": "A★☆", "segoeui.ttf": "Aαم", "msyh.ttc": "A漢あ",
              "YuGothM.ttc": "A漢あ", "malgun.ttf": "A한"}
    for folder, names in ((system, list(covers)), (user, ["Symbola.ttf"])):
        folder.mkdir(parents=True)
        for name in names:
            (folder / name).write_bytes(b"")
    covers["Symbola.ttf"] = "𓀀"
    roots = dynamic_font._windows_font_roots({"WINDIR": str(system.parent), "LOCALAPPDATA": str(tmp_path / "Local")})
    assert roots == (str(system), str(user))
    monkeypatch.setattr(dynamic_font, "_FONT_ROOTS", roots)
    monkeypatch.setattr(dynamic_font, "FONT_CANDIDATES", tuple(p.replace("C:/", "/nonexistent/").replace("/System/", "/nonexistent/")
                                                               .replace("/usr/", "/nonexistent/") for p in dynamic_font.FONT_CANDIDATES))
    monkeypatch.setattr(dynamic_font, "face_count", lambda path: 1)
    monkeypatch.setattr(dynamic_font, "codepoints", lambda path, face: {ord(c) for c in covers[pathlib.Path(path).name]})
    monkeypatch.setattr(dynamic_font.GlyphCache, "_load", lambda self, path: pathlib.Path(path).name)
    dynamic_font._font_index.cache_clear()
    dynamic_font._candidate_paths.cache_clear()
    yield
    dynamic_font._font_index.cache_clear()
    dynamic_font._candidate_paths.cache_clear()


@pytest.mark.parametrize("char, face", [("★", "SEGUISYM.TTF"), ("漢", "msyh.ttc"), ("あ", "msyh.ttc"), ("한", "malgun.ttf"),
                                        ("م", "segoeui.ttf"), ("α", "consola.ttf"), ("🚀", "seguiemj.ttf"), ("𓀀", "Symbola.ttf"),
                                        ("ʬ", None)])
def test_windows_draws_stars_and_east_asian_text(windows, char, face):
    """None of these was found: ★ marks the favourites of the file dialog."""
    assert dynamic_font.GlyphCache((18, 40), ascent=20)._font_for(char) == face


def test_a_windows_without_a_user_folder_has_one_root():
    assert len(dynamic_font._windows_font_roots({"WINDIR": "D:/Win"})) == 1
    assert dynamic_font._windows_font_roots({})[0].startswith("C:/Windows")


@pytest.mark.parametrize("path, colour", [
    ("/usr/share/fonts/google-noto-emoji-fonts/NotoEmoji-Regular.ttf", False), ("/x/noto-emoji/DejaVuSans.ttf", False),
    ("/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf", True), ("/System/Library/Fonts/Apple Color Emoji.ttc", True)])
def test_a_folder_called_emoji_makes_no_colour_font(path, colour):
    assert dynamic_font.is_colour_font(path) is colour


@pytest.mark.skipif(sys.platform != "win32", reason="the fonts that come with Windows")
@pytest.mark.parametrize("char", "★漢あ한")
def test_this_windows_machine_draws_it(char):
    """With the fonts of the machine itself, and as ink, not as the box of a missing glyph."""
    cache = dynamic_font.GlyphCache((18, 40), ascent=20)
    font = cache._font_for(char)
    assert font is not None, sorted(dynamic_font._font_index())
    assert ord(char) in cache._coverage(font.path)
    x, y, w, h = cache.cell_of(char)
    assert cache.image[y:y + h, x:x + w, 3].max() > 128
