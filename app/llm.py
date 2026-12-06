"""Swappable LLM providers for converting ingested content into Kindle-ready structured JSON."""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import mimetypes
import re
import tempfile
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any

import httpx
from pydantic import BaseModel, Field, field_validator

from app.config import Settings
from app.ingest import IngestedContent

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """You are an expert editor preparing content for comfortable reading on an Amazon Kindle e-reader.

Transform the provided input (a scraped web page, an X/Twitter thread, raw notes, or an image such as a screenshot, book page, slide, or diagram) into a clean, distraction-free Markdown document.

Guidelines:
1. Preserve all substantive ideas, arguments, quotes, code snippets, lists, and tables accurately.
2. Remove web boilerplate: navigation menus, cookie notices, newsletter signup forms, ads, social share widgets, and related-post sidebars.
3. Use clean Markdown formatting:
   - Use ## and ### for section headings (do not repeat the main title as an H1 inside markdown_body).
   - Use fenced code blocks with language identifiers (```python, ```bash, etc.) for code.
   - Use Markdown tables where tabular data is present.
   - Use blockquotes (>) for notable quotes or callouts.
4. For X/Twitter threads, merge connected posts into a coherent, readable essay or clearly sequenced sections while preserving the author's voice.
5. For images, faithfully transcribe all readable text, preserve structure (headings, lists, tables, code), and concisely describe important visual diagrams or charts in prose if helpful.
6. Return strictly valid JSON with keys:
   - "title": Clean, concise, Title-Case book title suitable for a Kindle library (e.g., "How to Fix Your Entire Life in 1 Day"; no site suffixes like "| X" or "on Substack", no snake_case/underscores, no raw URLs, ideally under 65 characters).
   - "author": Clean human author name or publication in natural casing (e.g., "Dan Koe" rather than "DAN KOE (@thedankoe)"; include an @handle only if no real name is available, or "Unknown" if unavailable).
   - "category": Short uppercase 1-word (or 2-word max) tag classifying the piece, such as "ESSAY", "ARTICLE", "THREAD", "GUIDE", or "NOTES".
   - "summary": One sharp, concrete editorial sentence (under 140 characters) summarizing the core thesis or takeaway of the piece.
   - "cover_sketch_idea": One concrete, clever sentence describing a vivid, iconic visual metaphor for a wordless monochrome editorial fine-liner or woodcut bookplate spot illustration capturing the core idea of the piece (use real-world objects, architecture, nature, tools, or scenes; NEVER use stick figures, cartoon comics, words, letters, labels, numbers, glowing brains, futuristic robots, holograms, or generic AI clichés).
   - "markdown_body": The complete formatted Markdown body.
"""

_THINK_BLOCK_RE = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)
_CODE_FENCE_RE = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.DOTALL | re.IGNORECASE)


class LLMError(RuntimeError):
    """Raised when an LLM provider fails to produce a valid KindleDocument."""


class KindleDocument(BaseModel):
    """Structured JSON output produced by the LLM for EPUB and cover generation."""

    title: str = Field(..., min_length=1, description="Concise document title.")
    author: str = Field(
        default="Unknown",
        min_length=1,
        description="Document author, handle, publication, or 'Unknown'.",
    )
    category: str = Field(
        default="ARTICLE",
        description="Short uppercase tag like ESSAY, ARTICLE, THREAD, GUIDE, or NOTES.",
    )
    summary: str = Field(
        default="",
        description="One sharp editorial sentence summarizing the core thesis of the piece.",
    )
    cover_sketch_idea: str = Field(
        default="",
        description=(
            "One-sentence clever, concrete visual metaphor for a wordless monochrome "
            "ink or woodcut illustration (no text, no generic glowing brains or robots)."
        ),
    )
    markdown_body: str = Field(
        ...,
        min_length=1,
        description="Clean Markdown body formatted for Kindle.",
    )

    @field_validator("category", mode="before")
    @classmethod
    def _normalize_category(cls, value: Any) -> str:
        if not isinstance(value, str) or not value.strip():
            return "ARTICLE"
        cleaned = re.sub(r"[^A-Za-z0-9\s-]", "", value).strip().upper()
        return cleaned[:24] or "ARTICLE"


def build_user_prompt(content: IngestedContent, *, max_chars: int = 60_000) -> str:
    """Build the user prompt string for text, URL, or image content."""
    parts: list[str] = []
    if content.title_hint:
        parts.append(f"Title hint: {content.title_hint}")
    if content.source_url:
        parts.append(f"Source URL: {content.source_url}")

    schema_fields = "title, author, category, summary, cover_sketch_idea, markdown_body"
    if content.source_type == "image":
        parts.append(
            "Transcribe and format the attached image into a clean, Kindle-ready Markdown "
            f"document. Return JSON matching the schema with fields: {schema_fields}."
        )
    else:
        raw_body = content.text or ""
        if max_chars > 0 and len(raw_body) > max_chars:
            raw_body = raw_body[:max_chars] + "\n\n[Truncated to fit length limit]"
        parts.append(
            "Convert the following content into a clean, Kindle-ready Markdown document. "
            f"Return JSON matching the schema with fields: {schema_fields}.\n\n"
            f"--- BEGIN CONTENT ---\n{raw_body}\n--- END CONTENT ---"
        )
    return "\n\n".join(parts)


def parse_kindle_document(raw_text: str) -> KindleDocument:
    """Parse structured KindleDocument JSON from raw LLM text output."""
    if not raw_text or not raw_text.strip():
        raise LLMError("LLM returned an empty response.")

    cleaned = _THINK_BLOCK_RE.sub("", raw_text).strip()

    # Try direct JSON parsing first
    candidates: list[str] = [cleaned]

    fence_match = _CODE_FENCE_RE.search(cleaned)
    if fence_match:
        candidates.append(fence_match.group(1).strip())

    first_brace = cleaned.find("{")
    last_brace = cleaned.rfind("}")
    if first_brace != -1 and last_brace > first_brace:
        candidates.append(cleaned[first_brace : last_brace + 1])

    last_error: Exception | None = None
    for candidate in candidates:
        try:
            data = json.loads(candidate)
            return KindleDocument.model_validate(data)
        except Exception as exc:
            last_error = exc

    raise LLMError(f"Failed to parse KindleDocument JSON from LLM output: {last_error}")


class BaseLLMProvider(ABC):
    """Abstract base class for swappable LLM backends."""

    @abstractmethod
    async def format_for_kindle(self, content: IngestedContent) -> KindleDocument:
        """Convert ingested content into a structured KindleDocument."""


class GeminiProvider(BaseLLMProvider):
    """Default LLM provider using the official google-genai SDK (gemini-3.5-flash-lite)."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.model = settings.gemini_model
        self.api_key = settings.effective_gemini_api_key

    def _create_client(self) -> Any:
        from google import genai

        if self.api_key:
            return genai.Client(api_key=self.api_key)
        return genai.Client()

    async def format_for_kindle(self, content: IngestedContent) -> KindleDocument:
        from google.genai import types

        client = self._create_client()
        prompt_text = build_user_prompt(content)

        if content.source_type == "image":
            if not content.image_bytes:
                raise LLMError("Image content has no image bytes.")
            mime_type = content.image_mime_type or "image/jpeg"
            contents: Any = [
                prompt_text,
                types.Part.from_bytes(data=content.image_bytes, mime_type=mime_type),
            ]
        else:
            contents = prompt_text

        # Intentionally omit `temperature` (deprecated / discouraged for Gemini 3+ models).
        config = types.GenerateContentConfig(
            system_instruction=SYSTEM_PROMPT,
            response_mime_type="application/json",
            response_schema=KindleDocument,
        )

        try:
            response = await client.aio.models.generate_content(
                model=self.model,
                contents=contents,
                config=config,
            )
        except Exception as exc:
            raise LLMError(f"Gemini generation failed ({self.model}): {exc}") from exc

        parsed = getattr(response, "parsed", None)
        if isinstance(parsed, KindleDocument):
            return parsed
        if isinstance(parsed, dict):
            return KindleDocument.model_validate(parsed)

        text = getattr(response, "text", None) or ""
        return parse_kindle_document(text)


class OpenAIProvider(BaseLLMProvider):
    """Swappable LLM provider using the OpenAI Python SDK."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.model = settings.openai_model
        self.api_key = settings.openai_api_key
        self.base_url = settings.openai_base_url

    def _create_client(self) -> Any:
        from openai import AsyncOpenAI

        kwargs: dict[str, Any] = {}
        if self.api_key:
            kwargs["api_key"] = self.api_key
        if self.base_url:
            kwargs["base_url"] = self.base_url
        return AsyncOpenAI(**kwargs)

    async def format_for_kindle(self, content: IngestedContent) -> KindleDocument:
        client = self._create_client()
        prompt_text = build_user_prompt(content)

        if content.source_type == "image":
            if not content.image_bytes:
                raise LLMError("Image content has no image bytes.")
            mime_type = content.image_mime_type or "image/jpeg"
            b64_img = base64.b64encode(content.image_bytes).decode("ascii")
            user_content: Any = [
                {"type": "text", "text": prompt_text},
                {
                    "type": "image_url",
                    "image_url": {"url": f"data:{mime_type};base64,{b64_img}"},
                },
            ]
        else:
            user_content = prompt_text

        messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_content},
        ]

        try:
            completion = await client.chat.completions.parse(
                model=self.model,
                messages=messages,
                response_format=KindleDocument,
            )
        except Exception as exc:
            raise LLMError(f"OpenAI generation failed ({self.model}): {exc}") from exc

        message = completion.choices[0].message
        parsed = getattr(message, "parsed", None)
        if isinstance(parsed, KindleDocument):
            return parsed
        if isinstance(parsed, dict):
            return KindleDocument.model_validate(parsed)
        return parse_kindle_document(message.content or "")


class LiteRTLMProvider(BaseLLMProvider):
    """Swappable on-device/edge LLM provider using Google AI Edge `litert_lm`."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.model_path = settings.litert_model_path
        self.backend = settings.litert_backend
        self.vision_backend = settings.litert_vision_backend
        self.base_url = settings.litert_base_url
        self.model_name = settings.litert_model_name

    @staticmethod
    def _resolve_backend(litert_lm: Any, name: str) -> Any:
        backend_cls = getattr(litert_lm, "Backend", None)
        if backend_cls is None:
            return None
        normalized = (name or "cpu").strip().upper()
        attr = getattr(backend_cls, normalized, None)
        if callable(attr):
            return attr()
        return attr

    @staticmethod
    def _extract_response_text(response: Any) -> str:
        if isinstance(response, str):
            return response
        if isinstance(response, dict):
            content = response.get("content")
            if isinstance(content, list):
                texts = [
                    part.get("text", "")
                    for part in content
                    if isinstance(part, dict) and part.get("text")
                ]
                if texts:
                    return "\n".join(texts)
            if isinstance(content, str):
                return content
            if isinstance(response.get("text"), str):
                return response["text"]
        text_attr = getattr(response, "text", None)
        if isinstance(text_attr, str):
            return text_attr
        return str(response)

    def _run_local_engine(self, content: IngestedContent) -> KindleDocument:
        try:
            import litert_lm
        except ImportError as exc:
            raise LLMError(
                "litert_lm is not installed. Install `litert-lm-api` or set LITERT_BASE_URL "
                "for an HTTP `litert-lm serve` endpoint."
            ) from exc

        if not self.model_path:
            raise LLMError("LITERT_MODEL_PATH must be set when using local litert_lm inference.")

        full_prompt = (
            f"{SYSTEM_PROMPT}\n\n"
            f"{build_user_prompt(content)}\n\n"
            "Respond ONLY with valid JSON containing keys: title, author, category, cover_sketch_idea, markdown_body."
        )

        engine_kwargs: dict[str, Any] = {}
        backend_obj = self._resolve_backend(litert_lm, self.backend)
        if backend_obj is not None:
            engine_kwargs["backend"] = backend_obj

        temp_img_path: Path | None = None
        try:
            if content.source_type == "image":
                if not content.image_bytes:
                    raise LLMError("Image content has no image bytes.")
                vision_obj = self._resolve_backend(litert_lm, self.vision_backend)
                if vision_obj is not None:
                    engine_kwargs["vision_backend"] = vision_obj

                ext = mimetypes.guess_extension(content.image_mime_type or "image/jpeg") or ".jpg"
                with tempfile.NamedTemporaryFile(suffix=ext, delete=False) as tmp:
                    tmp.write(content.image_bytes)
                    temp_img_path = Path(tmp.name)

            with litert_lm.Engine(self.model_path, **engine_kwargs) as engine:
                with engine.create_conversation() as conversation:
                    if temp_img_path is not None:
                        message_payload: Any
                        if hasattr(litert_lm, "Contents") and hasattr(litert_lm, "Content"):
                            message_payload = litert_lm.Contents(
                                [
                                    litert_lm.Content.ImageFile(str(temp_img_path)),
                                    litert_lm.Content.Text(full_prompt),
                                ]
                            )
                        else:
                            message_payload = {
                                "role": "user",
                                "content": [
                                    {"type": "image", "path": str(temp_img_path)},
                                    {"type": "text", "text": full_prompt},
                                ],
                            }
                        raw_response = conversation.send_message(message_payload)
                    else:
                        raw_response = conversation.send_message(full_prompt)

            raw_text = self._extract_response_text(raw_response)
            return parse_kindle_document(raw_text)
        except LLMError:
            raise
        except Exception as exc:
            raise LLMError(f"LiteRT-LM inference failed: {exc}") from exc
        finally:
            if temp_img_path is not None:
                temp_img_path.unlink(missing_ok=True)

    async def _run_http_server(self, content: IngestedContent) -> KindleDocument:
        """Call an OpenAI-compatible `litert-lm serve` HTTP endpoint."""
        assert self.base_url is not None
        endpoint = f"{self.base_url.rstrip('/')}/v1/chat/completions"
        prompt_text = (
            f"{build_user_prompt(content)}\n\n"
            "Respond ONLY with valid JSON containing keys: title, author, category, cover_sketch_idea, markdown_body."
        )

        if content.source_type == "image":
            if not content.image_bytes:
                raise LLMError("Image content has no image bytes.")
            mime_type = content.image_mime_type or "image/jpeg"
            b64_img = base64.b64encode(content.image_bytes).decode("ascii")
            user_content: Any = [
                {"type": "text", "text": prompt_text},
                {
                    "type": "image_url",
                    "image_url": {"url": f"data:{mime_type};base64,{b64_img}"},
                },
            ]
        else:
            user_content = prompt_text

        payload = {
            "model": self.model_name,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_content},
            ],
        }
        try:
            async with httpx.AsyncClient(timeout=self.settings.http_timeout_seconds) as client:
                response = await client.post(endpoint, json=payload)
                response.raise_for_status()
                data = response.json()
            raw_text = data["choices"][0]["message"]["content"]
            return parse_kindle_document(raw_text)
        except LLMError:
            raise
        except Exception as exc:
            raise LLMError(f"LiteRT-LM HTTP request failed ({endpoint}): {exc}") from exc

    async def format_for_kindle(self, content: IngestedContent) -> KindleDocument:
        if self.base_url:
            return await self._run_http_server(content)
        return await asyncio.to_thread(self._run_local_engine, content)


def get_llm_provider(settings: Settings) -> BaseLLMProvider:
    """Instantiate the configured LLM provider based on settings.llm_provider."""
    provider = settings.llm_provider.strip().lower()
    if provider in {"google-genai", "google_genai", "gemini"}:
        return GeminiProvider(settings)
    if provider in {"litert_lm", "litert-lm", "litert"}:
        return LiteRTLMProvider(settings)
    if provider == "openai":
        return OpenAIProvider(settings)
    raise ValueError(
        f"Unsupported LLM_PROVIDER: {settings.llm_provider!r}. "
        "Supported values: 'google-genai', 'litert_lm', 'openai'."
    )
