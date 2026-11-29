"""Unit tests for swappable LLM providers (google-genai, openai, litert_lm)."""

from __future__ import annotations

import json
import sys
from types import ModuleType, SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.config import Settings
from app.ingest import IngestedContent
from app.llm import (
    GeminiProvider,
    KindleDocument,
    LiteRTLMProvider,
    LLMError,
    OpenAIProvider,
    get_llm_provider,
    parse_kindle_document,
)


def test_get_llm_provider_switching(base_settings: Settings):
    assert isinstance(get_llm_provider(base_settings), GeminiProvider)
    assert isinstance(
        get_llm_provider(base_settings.model_copy(update={"llm_provider": "gemini"})),
        GeminiProvider,
    )
    assert isinstance(
        get_llm_provider(base_settings.model_copy(update={"llm_provider": "litert_lm"})),
        LiteRTLMProvider,
    )
    assert isinstance(
        get_llm_provider(base_settings.model_copy(update={"llm_provider": "openai"})),
        OpenAIProvider,
    )

    with pytest.raises(ValueError, match="Unsupported LLM_PROVIDER"):
        get_llm_provider(base_settings.model_copy(update={"llm_provider": "unknown-llm"}))


def test_parse_kindle_document_handles_thinking_and_fences():
    raw = (
        "<think>Thinking about formatting...</think>\n"
        "```json\n"
        '{"title": "Clean Essay", "author": "Ada Lovelace", "category": "essay", '
        '"cover_sketch_idea": "A stick figure threading punch cards through a tiny music box.", '
        '"markdown_body": "## Intro\\n\\nHello!"}\n'
        "```"
    )
    doc = parse_kindle_document(raw)
    assert doc.title == "Clean Essay"
    assert doc.author == "Ada Lovelace"
    assert doc.category == "ESSAY"
    assert "music box" in doc.cover_sketch_idea
    assert "## Intro" in doc.markdown_body


async def test_gemini_provider_text_and_no_temperature_param(base_settings: Settings):
    expected_doc = KindleDocument(
        title="Gemini Formatted",
        author="Jane Doe",
        markdown_body="## Summary\n\nBody text.",
    )
    fake_response = SimpleNamespace(parsed=expected_doc, text=expected_doc.model_dump_json())

    mock_generate = AsyncMock(return_value=fake_response)
    fake_client = SimpleNamespace(
        aio=SimpleNamespace(models=SimpleNamespace(generate_content=mock_generate))
    )

    provider = GeminiProvider(base_settings)
    with patch.object(provider, "_create_client", return_value=fake_client):
        result = await provider.format_for_kindle(
            IngestedContent(
                source_type="text",
                extraction_method="raw_text",
                text="Raw note text here.",
            )
        )

    assert result == expected_doc
    mock_generate.assert_awaited_once()
    call_kwargs = mock_generate.call_args.kwargs
    assert call_kwargs["model"] == "gemini-3.5-flash-lite"
    config = call_kwargs["config"]
    assert config.response_mime_type == "application/json"
    assert config.response_schema is KindleDocument
    # Explicitly verify deprecated temperature parameter is NOT set
    assert config.temperature is None


async def test_gemini_provider_multimodal_image(base_settings: Settings):
    expected_doc = KindleDocument(
        title="Whiteboard Notes",
        author="Unknown",
        markdown_body="Transcribed whiteboard bullet points.",
    )
    fake_response = SimpleNamespace(parsed=None, text=expected_doc.model_dump_json())
    mock_generate = AsyncMock(return_value=fake_response)
    fake_client = SimpleNamespace(
        aio=SimpleNamespace(models=SimpleNamespace(generate_content=mock_generate))
    )

    provider = GeminiProvider(base_settings)
    with patch.object(provider, "_create_client", return_value=fake_client):
        result = await provider.format_for_kindle(
            IngestedContent(
                source_type="image",
                extraction_method="image_bytes",
                image_bytes=b"\x89PNG\r\n\x1a\nfakeimg",
                image_mime_type="image/png",
            )
        )

    assert result == expected_doc
    contents = mock_generate.call_args.kwargs["contents"]
    assert isinstance(contents, list)
    assert len(contents) == 2
    image_part = contents[1]
    assert image_part.inline_data.mime_type == "image/png"
    assert image_part.inline_data.data == b"\x89PNG\r\n\x1a\nfakeimg"


async def test_openai_provider_multimodal_and_text(base_settings: Settings):
    expected_doc = KindleDocument(
        title="OpenAI Doc",
        author="Author Name",
        markdown_body="Formatted via OpenAI.",
    )
    fake_completion = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(parsed=expected_doc, content=None))]
    )
    mock_parse = AsyncMock(return_value=fake_completion)
    fake_client = SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(parse=mock_parse))
    )

    settings = base_settings.model_copy(update={"llm_provider": "openai"})
    provider = OpenAIProvider(settings)

    with patch.object(provider, "_create_client", return_value=fake_client):
        result = await provider.format_for_kindle(
            IngestedContent(
                source_type="image",
                extraction_method="image_bytes",
                image_bytes=b"\xff\xd8\xffabc",
                image_mime_type="image/jpeg",
            )
        )

    assert result == expected_doc
    messages = mock_parse.call_args.kwargs["messages"]
    assert messages[1]["content"][1]["type"] == "image_url"
    assert messages[1]["content"][1]["image_url"]["url"].startswith("data:image/jpeg;base64,")


async def test_litert_lm_local_engine_provider(base_settings: Settings, monkeypatch: pytest.MonkeyPatch):
    captured: dict[str, object] = {}

    class FakeConversation:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def send_message(self, payload):
            captured["payload"] = payload
            return {
                "content": [
                    {
                        "text": json.dumps(
                            {
                                "title": "On-Device Note",
                                "author": "Edge User",
                                "markdown_body": "Formatted locally by LiteRT-LM.",
                            }
                        )
                    }
                ]
            }

    class FakeEngine:
        def __init__(self, model_path, **kwargs):
            captured["model_path"] = model_path
            captured["engine_kwargs"] = kwargs

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def create_conversation(self):
            return FakeConversation()

    fake_module = ModuleType("litert_lm")
    fake_module.Engine = FakeEngine  # type: ignore[attr-defined]
    fake_module.Backend = SimpleNamespace(CPU=lambda: "CPU_BACKEND", GPU=lambda: "GPU_BACKEND")  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "litert_lm", fake_module)

    settings = base_settings.model_copy(
        update={
            "llm_provider": "litert_lm",
            "litert_model_path": "/models/gemma-4.litertlm",
            "litert_backend": "cpu",
            "litert_vision_backend": "gpu",
        }
    )
    provider = LiteRTLMProvider(settings)

    # Test multimodal image path + temp file cleanup
    doc = await provider.format_for_kindle(
        IngestedContent(
            source_type="image",
            extraction_method="image_bytes",
            image_bytes=b"\x89PNG\r\n\x1a\n1234",
            image_mime_type="image/png",
        )
    )

    assert doc.title == "On-Device Note"
    assert captured["model_path"] == "/models/gemma-4.litertlm"
    assert captured["engine_kwargs"] == {
        "backend": "CPU_BACKEND",
        "vision_backend": "GPU_BACKEND",
    }
    # Verify temporary image file was deleted after inference
    payload = captured["payload"]
    assert isinstance(payload, dict)
    temp_img_path = payload["content"][0]["path"]
    from pathlib import Path

    assert not Path(temp_img_path).exists()


async def test_litert_lm_missing_model_path_raises(base_settings: Settings, monkeypatch: pytest.MonkeyPatch):
    fake_module = ModuleType("litert_lm")
    monkeypatch.setitem(sys.modules, "litert_lm", fake_module)
    settings = base_settings.model_copy(
        update={"llm_provider": "litert_lm", "litert_model_path": "", "litert_base_url": None}
    )
    provider = LiteRTLMProvider(settings)
    with pytest.raises(LLMError, match="LITERT_MODEL_PATH"):
        await provider.format_for_kindle(
            IngestedContent(source_type="text", extraction_method="raw_text", text="hello")
        )


async def test_litert_lm_http_server_provider(base_settings: Settings):
    fake_json = {
        "choices": [
            {
                "message": {
                    "content": json.dumps(
                        {
                            "title": "LiteRT Serve Doc",
                            "author": "Local Server",
                            "markdown_body": "Served over HTTP.",
                        }
                    )
                }
            }
        ]
    }
    mock_resp = MagicMock()
    mock_resp.raise_for_status = MagicMock()
    mock_resp.json.return_value = fake_json

    mock_client = AsyncMock()
    mock_client.post = AsyncMock(return_value=mock_resp)
    mock_cm = AsyncMock()
    mock_cm.__aenter__.return_value = mock_client
    mock_cm.__aexit__.return_value = False

    settings = base_settings.model_copy(
        update={"llm_provider": "litert_lm", "litert_base_url": "http://127.0.0.1:8080"}
    )
    provider = LiteRTLMProvider(settings)

    with patch("app.llm.httpx.AsyncClient", return_value=mock_cm):
        doc = await provider.format_for_kindle(
            IngestedContent(source_type="text", extraction_method="raw_text", text="hello")
        )

    assert doc.title == "LiteRT Serve Doc"
    assert doc.author == "Local Server"
    mock_client.post.assert_awaited_once()
    assert mock_client.post.call_args.args[0] == "http://127.0.0.1:8080/v1/chat/completions"
