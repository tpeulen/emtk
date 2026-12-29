"""Tests for EMTK Markdown and Font typography capabilities."""

import pytest
from emtk import im
from emtk.testing import RecordingPainter, PixelPainter
from emtk.widgets.markdown import MarkdownBlock, parse_markdown, render_markdown


def test_parse_markdown():
    text = """# Header 1
A paragraph with **bold**, *italic*, `code`, and [link](docs/page.md).

## Header 2
- Bullet 1
- Bullet 2

$$
E = mc^2
$$

```python
x = 10
```
"""
    blocks = parse_markdown(text)
    kinds = [b.kind for b in blocks]
    assert "h1" in kinds
    assert "p" in kinds
    assert "h2" in kinds
    assert "list_item" in kinds
    assert "math" in kinds
    assert "code" in kinds


def test_a_heading_is_bold_in_the_face_of_the_interface(monkeypatch):
    from emtk import im_widgets

    pushed = []
    original = im_widgets.push_font
    monkeypatch.setattr(im_widgets, "push_font", lambda font: (pushed.append(font), original(font))[1])
    with im.frame(RecordingPainter(), (0, 0, 300, 100)):
        im.heading("Title", level=2)
    assert pushed == [{"bold": True}]


def test_font_scale_and_heading_in_frame():
    p = RecordingPainter()
    with im.frame(p, (0, 0, 800, 600)):
        im.begin("Font Test")

        # Headings
        im.heading("Main Title", level=1)
        im.heading("Section Subtitle", level=2)

        # Font scale stack
        im.push_font_scale(1.5)
        im.text("Scaled text")
        im.pop_font_scale()

        # Custom font
        im.push_font({"family": "sans-serif", "bold": True})
        im.text("Bold Sans Text")
        im.pop_font()

        # Render markdown directly
        im.markdown("# Sub Title\nThis is **bold** and *italic*.")

        im.end()


def test_markdown_on_pixel_painter():
    p = PixelPainter(200, 200, background=(0, 0, 0, 255))
    with im.frame(p, (0, 0, 200, 200)):
        im.begin("MD Win")
        clicked = []
        im.markdown(
            "# Hello World\nA paragraph with [link](target.md).\n- item 1\n",
            on_link=lambda url: clicked.append(url),
        )
        im.end()

    # Pixels should be drawn
    lit = sum(1 for i in range(0, len(p.px), 4) if p.px[i] > 20)
    assert lit > 0


def test_inline_links_wrap_inside_the_window():
    """Every word of a long run of links stays inside the width it was given."""
    links = ", ".join(f"[A fairly long page title number {i}](docs/page_{i}.md)" for i in range(6))
    p = RecordingPainter()
    with im.frame(p, (0, 0, 400, 300)):
        im.begin("Links")
        render_markdown(f"Further reading: {links}.")
        im.end()
    shown = [t for t in p.texts if "title" in t[5]]
    assert shown
    assert max(t[0] + t[2] for t in p.texts) <= 400
    assert len({round(t[1]) for t in shown}) > 1  # more than one row


def test_mermaid_block_parses_and_renders():
    text = """# Layout

```mermaid
graph TD
    R[Record] --> M[measurements/]
    R --> C[calibrations/]
    M --> M0["2013-12-16_K60-N132C_DA_4.75M_smd<br/>80 raw files"]
    M0 -.calibrated by.-> C_2013_12_16
    C --> C_2013_12_16["2013-12-16_singlem13-4<br/>irf · lintable"]
```
"""
    blocks = parse_markdown(text)
    assert [b.kind for b in blocks] == ["h1", "mermaid"]
    p = RecordingPainter()
    with im.frame(p, (0, 0, 760, 900)):
        im.begin("t")
        render_markdown(blocks)
        im.end()
    rendered = "\n".join(p.strings)
    assert "├── measurements/" in rendered   # CLI-style box-drawing tree
    assert "2013-12-16_K60-N132C_DA_4.75M_smd" in rendered
    assert "└─▶ calibrated by: 2013-12-16_singlem13-4" in rendered
    assert "graph TD" not in rendered        # no raw source fallback


def test_mermaid_unsupported_falls_back_to_code():
    text = "```mermaid\nsequenceDiagram\n    A->>B: hi\n```"
    blocks = parse_markdown(text)
    assert [b.kind for b in blocks] == ["code"]
    assert blocks[0].arg == "mermaid"


def test_a_paragraph_stands_apart_from_the_list_before_it():
    p = RecordingPainter()
    with im.frame(p, (0, 0, 400, 300)):
        im.begin("t")
        render_markdown("- first\n- second\n\nAfter the list.\n")
        im.end()
    first, second, after = (next(t[1] for t in p.texts if t[5].startswith(word))
                            for word in ("first", "second", "After"))
    assert after - second > second - first
