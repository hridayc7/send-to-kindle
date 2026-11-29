"""Unit tests for pure-Python Markdown + ebooklib EPUB generation."""

from __future__ import annotations

import zipfile
from pathlib import Path

from app.epub_builder import (
    build_epub,
    format_book_title,
    render_markdown_to_html,
    sanitize_filename,
)
from app.llm import KindleDocument


def test_format_book_title():
    assert format_book_title("How to fix your entire life in 1 day") == "How to Fix Your Entire Life in 1 Day"
    assert format_book_title("how_to_fix_your_life | X") == "How to Fix Your Life"
    assert format_book_title("Building iOS apps with AI and LLMs") == "Building iOS Apps with AI and LLMs"
    assert format_book_title("   ") == "Kindle Document"


def test_sanitize_filename():
    assert sanitize_filename("How to fix your entire life in 1 day") == "How to Fix Your Entire Life in 1 Day.epub"
    assert sanitize_filename("Hello: World? / 2026") == "Hello World 2026.epub"
    assert sanitize_filename("   ///   ") == "Kindle Document.epub"
    long_name = sanitize_filename("A Very Thoughtful Essay About " * 6, max_length=60)
    assert long_name.endswith(".epub")
    assert "_" not in long_name
    assert len(long_name) <= 65


def test_render_markdown_extensions_fenced_code_tables_smarty():
    md = '''## Code & Table

"Smart quotes" -- and an em-dash --- right here.

```python
def greet(name: str) -> str:
    return f"Hello {name}"
```

| Feature | Status |
| --- | --- |
| EPUB | Ready |
'''
    rendered = render_markdown_to_html(md)
    assert "<pre><code" in rendered
    assert "<table>" in rendered
    assert "<th>Feature</th>" in rendered
    assert "<td>Ready</td>" in rendered
    # smarty converts straight quotes and dashes into HTML entities / typographic glyphs
    assert ("&ldquo;" in rendered or "\u201c" in rendered)
    assert ("&mdash;" in rendered or "\u2014" in rendered)


def test_build_epub_creates_valid_kindle_archive(tmp_path: Path):
    doc = KindleDocument(
        title="Systems Design & Notes",
        author="Grace Hopper",
        markdown_body=(
            "## Overview\n\n"
            '"Shipping clean EPUBs" --- without pandoc.\n\n'
            "```bash\necho 'hello kindle'\n```\n\n"
            "| Layer | Tool |\n| --- | --- |\n| HTML | markdown |\n| EPUB | ebooklib |\n"
        ),
    )

    epub_path = build_epub(
        doc,
        output_dir=tmp_path,
        source_url="https://example.com/systems",
    )

    assert epub_path.is_file()
    assert epub_path.name == "Systems Design & Notes.epub"

    with zipfile.ZipFile(epub_path, "r") as zf:
        names = set(zf.namelist())
        assert "mimetype" in names
        assert "META-INF/container.xml" in names
        assert "EPUB/style/kindle.css" in names
        assert "EPUB/content.xhtml" in names
        assert "EPUB/content.opf" in names

        css = zf.read("EPUB/style/kindle.css").decode("utf-8")
        assert "white-space: pre-wrap" in css
        assert "border-collapse: collapse" in css

        xhtml = zf.read("EPUB/content.xhtml").decode("utf-8")
        assert "Systems Design &amp; Notes" in xhtml
        assert "Grace Hopper" in xhtml
        assert "https://example.com/systems" in xhtml
        assert "<table>" in xhtml
        assert "<pre><code" in xhtml

        opf = zf.read("EPUB/content.opf").decode("utf-8")
        assert "Systems Design &amp; Notes" in opf
        assert "Grace Hopper" in opf


def test_build_epub_embeds_cover_jpeg(tmp_path: Path):
    import io
    from PIL import Image
    from app.cover_builder import render_cover_jpeg

    doc = KindleDocument(
        title="The Art of Simplicity",
        author="Ada Lovelace",
        category="ESSAY",
        cover_sketch_idea="A tiny paper boat sailing across an open notebook.",
        markdown_body="## Elegance\n\nSimple systems scale.",
    )
    cover_bytes = render_cover_jpeg(doc, source_url="https://paulgraham.com/simplicity.html")
    epub_path = build_epub(
        doc,
        output_dir=tmp_path,
        source_url="https://paulgraham.com/simplicity.html",
        cover_bytes=cover_bytes,
    )

    with zipfile.ZipFile(epub_path, "r") as zf:
        names = set(zf.namelist())
        assert "EPUB/cover.jpg" in names
        assert "EPUB/cover.xhtml" in names

        embedded_bytes = zf.read("EPUB/cover.jpg")
        assert embedded_bytes == cover_bytes
        with Image.open(io.BytesIO(embedded_bytes)) as img:
            assert img.size == (1500, 2000)

        cover_xhtml = zf.read("EPUB/cover.xhtml").decode("utf-8")
        assert 'viewBox="0 0 1500 2000"' in cover_xhtml
        assert "@page { margin: 0; padding: 0; }" in cover_xhtml

        opf = zf.read("EPUB/content.opf").decode("utf-8")
        assert 'href="cover.jpg"' in opf
        assert 'properties="cover-image"' in opf
        assert 'properties="svg"' in opf
        assert 'name="cover"' in opf
