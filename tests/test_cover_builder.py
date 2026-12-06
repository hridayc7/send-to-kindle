"""Unit tests for the 2-layer black-and-white xkcd-inspired Kindle EPUB cover builder."""

from __future__ import annotations

import io
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from PIL import Image, ImageDraw

from app.config import Settings
from app.cover_builder import (
    COVER_HEIGHT,
    COVER_WIDTH,
    SKETCH_STYLE_PROMPT,
    build_sketch_prompt,
    detect_source_badge,
    estimate_read_minutes,
    generate_cover,
    generate_sketch_bytes,
    normalize_cover_mode,
    postprocess_ink_sketch,
    render_cover_jpeg,
)
from app.llm import KindleDocument


def _make_sample_sketch_png() -> bytes:
    """Create a synthetic off-white noisy sketch PNG to test high-contrast E-Ink postprocessing."""
    img = Image.new("RGB", (600, 600), (242, 240, 235))  # slightly off-white paper tint
    draw = ImageDraw.Draw(img)
    # Draw a simple stick-figure-like circle and lines in dark gray
    draw.ellipse([220, 140, 380, 300], outline=(40, 40, 40), width=10)
    draw.line([(300, 300), (300, 460)], fill=(35, 35, 35), width=10)
    draw.line([(210, 360), (390, 360)], fill=(35, 35, 35), width=10)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_estimate_read_minutes():
    assert estimate_read_minutes("") == 1
    assert estimate_read_minutes("hello world") == 1
    assert estimate_read_minutes("word " * 440) == 2
    assert estimate_read_minutes("word " * 1100) == 5


@pytest.mark.parametrize(
    ("url", "source_type", "expected_kind", "expected_domain", "expected_badge"),
    [
        ("https://x.com/paulg/status/12345", "url", "x", "x.com", "X ARTICLE"),
        ("https://mobile.twitter.com/user/status/99", "url", "x", "x.com", "X ARTICLE"),
        ("https://stratechery.substack.com/p/post", "url", "substack", "stratechery.substack.com", "SUBSTACK"),
        ("https://github.com/fastapi/fastapi", "url", "github", "github.com", "GITHUB"),
        ("https://medium.com/@author/story", "url", "medium", "medium.com", "MEDIUM"),
        ("https://news.ycombinator.com/item?id=1", "url", "hacker_news", "news.ycombinator.com", "HACKER NEWS"),
        ("https://www.reddit.com/r/python/comments/abc", "url", "reddit", "reddit.com", "REDDIT"),
        (None, "image", "screenshot", "Screenshot", "SCREENSHOT"),
        ("https://paulgraham.com/superlinear.html", "url", "web", "paulgraham.com", "WEB"),
        (None, "text", "web", "Notes", "WEB"),
    ],
)
def test_detect_source_badge_mapping(url, source_type, expected_kind, expected_domain, expected_badge):
    badge = detect_source_badge(source_url=url, source_type=source_type)
    assert badge.kind == expected_kind
    assert badge.domain_label == expected_domain
    assert badge.badge_label == expected_badge


def test_normalize_cover_mode():
    assert normalize_cover_mode(None) is None
    assert normalize_cover_mode("  ") is None
    assert normalize_cover_mode("AI") == "ai"
    assert normalize_cover_mode(" minimal ") == "minimal"
    assert normalize_cover_mode("none") == "none"
    with pytest.raises(ValueError, match="Invalid cover mode"):
        normalize_cover_mode("colorful")


def test_postprocess_ink_sketch_produces_pure_white_bg_and_deep_black_ink():
    raw_png = _make_sample_sketch_png()
    processed = postprocess_ink_sketch(raw_png, target_box=960)
    assert processed.size == (960, 960)
    assert processed.mode == "RGB"

    # Outer corners must be strictly pure #FFFFFF white (zero gray halo on E-Ink)
    for pt in ((0, 0), (959, 0), (0, 959), (959, 959)):
        assert processed.getpixel(pt) == (255, 255, 255)

    # Must contain deep pure-black ink pixels inside the sketch
    extrema = processed.convert("L").getextrema()
    assert extrema[0] == 0
    assert extrema[1] == 255


def test_render_cover_jpeg_dimensions_and_pure_white_background():
    doc = KindleDocument(
        title="How to Do Great Work in an Age of Endless Distraction and Noise",
        author="Paul Graham",
        category="essay",
        cover_sketch_idea="A lone stick figure tending a tiny potted tree inside a labyrinth of ringing phones.",
        markdown_body="word " * 880,
    )
    assert doc.category == "ESSAY"

    cover_bytes = render_cover_jpeg(
        doc,
        source_url="https://paulgraham.com/greatwork.html",
        source_type="url",
        sketch_bytes=_make_sample_sketch_png(),
    )

    with Image.open(io.BytesIO(cover_bytes)) as img:
        assert img.format == "JPEG"
        assert img.size == (COVER_WIDTH, COVER_HEIGHT)
        assert img.size == (1500, 2000)
        assert img.width / img.height == pytest.approx(0.75)
        # Corners must remain pure white #FFFFFF
        assert img.getpixel((10, 10)) == (255, 255, 255)
        assert img.getpixel((1489, 1989)) == (255, 255, 255)
        # Ensure black ink (typography, sketch, rule, logo) was drawn
        min_luma, max_luma = img.convert("L").getextrema()
        assert min_luma < 20
        assert max_luma == 255


def test_render_cover_supports_all_source_marks():
    doc = KindleDocument(title="Source Badge Smoke Test", author="Editor", markdown_body="Body text.")
    cases = [
        ("https://x.com/user/status/1", "url"),
        ("https://demo.substack.com/p/x", "url"),
        ("https://github.com/org/repo", "url"),
        ("https://medium.com/p/123", "url"),
        ("https://news.ycombinator.com/item?id=1", "url"),
        ("https://reddit.com/r/programming", "url"),
        (None, "image"),
        ("https://example.org/essay", "url"),
    ]
    for url, src_type in cases:
        jpeg = render_cover_jpeg(doc, source_url=url, source_type=src_type)
        with Image.open(io.BytesIO(jpeg)) as img:
            assert img.size == (1500, 2000)


def test_build_sketch_prompt_enforces_copyright_safe_editorial_style():
    doc = KindleDocument(
        title="Caching Strategies",
        author="Author",
        cover_sketch_idea="A brass filing cabinet filled with labeled acorns on a desk.",
        markdown_body="Body.",
    )
    prompt = build_sketch_prompt(doc)
    assert SKETCH_STYLE_PROMPT in prompt
    assert "acorns" in prompt
    assert "xkcd" not in prompt.lower()
    assert "no stick figures" in prompt.lower()

    ref_prompt = build_sketch_prompt(doc, has_reference_image=True)
    assert "reference image" in ref_prompt.lower()
    assert "xkcd" not in ref_prompt.lower()


async def test_generate_sketch_bytes_uses_gemini_nano_banana_model(base_settings: Settings):
    raw_sketch = _make_sample_sketch_png()
    fake_response = SimpleNamespace(
        candidates=[
            SimpleNamespace(
                content=SimpleNamespace(
                    parts=[SimpleNamespace(inline_data=SimpleNamespace(data=raw_sketch))]
                )
            )
        ]
    )
    mock_generate = AsyncMock(return_value=fake_response)
    fake_client = SimpleNamespace(
        aio=SimpleNamespace(models=SimpleNamespace(generate_content=mock_generate))
    )

    doc = KindleDocument(
        title="Distributed Locks",
        author="Engineer",
        category="GUIDE",
        cover_sketch_idea="Two stick figures politely passing a single oversized brass key across a chasm.",
        markdown_body="Body text.",
    )

    with patch("google.genai.Client", return_value=fake_client):
        result = await generate_sketch_bytes(doc, base_settings)

    assert result == raw_sketch
    mock_generate.assert_awaited_once()
    call_kwargs = mock_generate.call_args.kwargs
    assert call_kwargs["model"] == "gemini-nano-banana-2.1"
    assert call_kwargs["config"].response_modalities == ["IMAGE"]
    assert call_kwargs["config"].temperature is None


async def test_generate_cover_fallback_when_disabled_or_ai_fails(base_settings: Settings):
    doc = KindleDocument(
        title="Fallback Resilience",
        author="Author",
        category="NOTES",
        cover_sketch_idea="A tiny umbrella shielding an open book from raindrops.",
        markdown_body="Some content here.",
    )

    # 1. GENERATE_COVERS=false -> skips AI sketch generation, still returns 1500x2000 typography cover
    disabled_settings = base_settings.model_copy(update={"generate_covers": False})
    with patch("app.cover_builder.generate_sketch_bytes", new=AsyncMock()) as mock_ai:
        cover_bytes = await generate_cover(doc, disabled_settings, source_url="https://x.com/a/status/1")
    mock_ai.assert_not_awaited()
    assert cover_bytes is not None
    with Image.open(io.BytesIO(cover_bytes)) as img:
        assert img.size == (1500, 2000)

    # 2. cover_mode="minimal" -> skips AI sketch even when GENERATE_COVERS=true
    with patch("app.cover_builder.generate_sketch_bytes", new=AsyncMock()) as mock_ai:
        cover_minimal = await generate_cover(doc, base_settings, cover_mode="minimal")
    mock_ai.assert_not_awaited()
    assert cover_minimal is not None
    with Image.open(io.BytesIO(cover_minimal)) as img:
        assert img.size == (1500, 2000)

    # 3. cover_mode="none" -> returns None
    with patch("app.cover_builder.generate_sketch_bytes", new=AsyncMock()) as mock_ai:
        cover_none = await generate_cover(doc, base_settings, cover_mode="none")
    mock_ai.assert_not_awaited()
    assert cover_none is None

    # 4. AI image generation fails -> gracefully falls back to typography-only 1500x2000 cover
    with patch("google.genai.Client", side_effect=RuntimeError("API quota exceeded")):
        cover_fallback = await generate_cover(doc, base_settings, cover_mode="ai")
    assert cover_fallback is not None
    with Image.open(io.BytesIO(cover_fallback)) as img:
        assert img.size == (1500, 2000)


def test_woodcut_and_minimal_editorial_cover_styles_render_3_4():
    """All 3 cover styles (sketch, woodcut, minimal) render 1500x2000 pure-white E-Ink JPEGs."""
    doc = KindleDocument(
        title="The Craft of Clear Thinking",
        author="Ada Lovelace",
        category="ESSAY",
        summary="A crisp single-sentence thesis on building calm reading tools.",
        cover_sketch_idea="A brass compass resting beside an open fountain pen.",
        markdown_body=" ".join(["word"] * 600),
    )
    assert "woodcut" in build_sketch_prompt(doc, style="woodcut").lower()
    sketch_prompt = build_sketch_prompt(doc, style="sketch").lower()
    assert "fine-liner" in sketch_prompt or "technical pen" in sketch_prompt
    assert "xkcd" not in sketch_prompt
    assert normalize_cover_mode("woodcut") == "woodcut"
    assert normalize_cover_mode("sketch") == "sketch"

    for style in ("sketch", "woodcut", "minimal"):
        jpg = render_cover_jpeg(
            doc,
            source_url="https://paulgraham.com/essay.html",
            source_type="url",
            cover_style=style,
        )
        with Image.open(io.BytesIO(jpg)) as img:
            assert img.size == (1500, 2000)
            assert img.getpixel((5, 5)) == (255, 255, 255)


async def test_generate_sketch_bytes_passes_multimodal_reference_image(base_settings: Settings):
    raw_sketch = _make_sample_sketch_png()
    fake_response = SimpleNamespace(
        candidates=[
            SimpleNamespace(
                content=SimpleNamespace(
                    parts=[SimpleNamespace(inline_data=SimpleNamespace(data=raw_sketch))]
                )
            )
        ]
    )
    mock_generate = AsyncMock(return_value=fake_response)
    fake_client = SimpleNamespace(
        aio=SimpleNamespace(models=SimpleNamespace(generate_content=mock_generate))
    )
    doc = KindleDocument(
        title="Oceanic Cables",
        author="Marine Engineer",
        category="ESSAY",
        cover_sketch_idea="A deep-sea cable coil resting on a ship deck.",
        markdown_body="Body text.",
    )
    with patch("google.genai.Client", return_value=fake_client):
        result = await generate_sketch_bytes(
            doc,
            base_settings,
            reference_image_bytes=raw_sketch,
            reference_image_mime="image/png",
        )

    assert result == raw_sketch
    contents = mock_generate.call_args.kwargs["contents"]
    assert isinstance(contents, list)
    assert len(contents) == 2
    assert "reference image" in contents[1].lower()
