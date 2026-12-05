"""Language model adapters with lazy provider imports."""

from __future__ import annotations

import asyncio
import json
from typing import TYPE_CHECKING, Any

from core.logging import get_logger

from .base import LLMAdapter
from .mock import MockLLM

if TYPE_CHECKING:
    from ..config import Settings

log = get_logger(__name__)

_DEFAULT_TIMEOUT_SEC = 90.0


def _schema_prompt(system: str, schema: type) -> str:
    """Append the JSON Schema to the system prompt (provider-agnostic)."""
    schema_json = json.dumps(schema.model_json_schema())
    return (
        f"{system}\n\nReturn ONLY a single JSON value that conforms to this "
        f"JSON Schema (no markdown, no commentary):\n{schema_json}"
    )


def _loads_json(text: str) -> Any:
    """Read the first complete JSON value after stripping reasoning and fences."""
    import re

    t = (text or "").strip()
    # Remove reasoning before scanning for the first JSON value.
    t = re.sub(r"<(think|thinking)>.*?</\1>", "", t, flags=re.DOTALL | re.IGNORECASE).strip()
    # Discard reasoning truncated before its closing tag.
    t = re.sub(r"<(think|thinking)>.*\Z", "", t, flags=re.DOTALL | re.IGNORECASE).strip()
    if t.startswith("```"):
        t = re.sub(r"^```[^\n]*\n?", "", t)
        t = re.sub(r"\n?```\s*$", "", t).strip()
    try:
        return json.loads(t)
    except json.JSONDecodeError:
        pass
    decoder = json.JSONDecoder()
    for i, ch in enumerate(t):
        if ch in "{[":
            try:
                obj, _end = decoder.raw_decode(t, i)
                return obj
            except json.JSONDecodeError:
                continue
    raise json.JSONDecodeError("no JSON value found in LLM response", t, 0)


class GeminiLLM:
    """Google Gemini via ``google-genai`` (lazy import)."""

    def __init__(
        self,
        api_key: str,
        model: str,
        timeout_sec: float = _DEFAULT_TIMEOUT_SEC,
    ) -> None:
        self._api_key = api_key
        self._model = model
        self._timeout = timeout_sec

    def _client(self) -> Any:
        try:
            from google import genai
        except ImportError as exc:  # pragma: no cover - depends on optional SDK
            raise RuntimeError(
                "google-genai is not installed; install the 'gemini' extra."
            ) from exc
        return genai.Client(api_key=self._api_key)

    async def complete_text(self, *, system: str, user: str) -> str:
        client = self._client()
        resp = await asyncio.wait_for(
            client.aio.models.generate_content(
                model=self._model,
                contents=user,
                config={"system_instruction": system},
            ),
            timeout=self._timeout,
        )
        return resp.text or ""

    async def complete_json(self, *, system: str, user: str, schema: type) -> Any:
        client = self._client()
        resp = await asyncio.wait_for(
            client.aio.models.generate_content(
                model=self._model,
                contents=user,
                config={
                    "system_instruction": _schema_prompt(system, schema),
                    "response_mime_type": "application/json",
                },
            ),
            timeout=self._timeout,
        )
        return schema.model_validate(_loads_json(resp.text or "{}"))


class OpenAILLM:
    """OpenAI — and any OpenAI-compatible server — via the ``openai`` SDK."""

    def __init__(
        self,
        api_key: str,
        model: str,
        timeout_sec: float = _DEFAULT_TIMEOUT_SEC,
        base_url: str | None = None,
        *,
        max_tokens: int | None = None,
        ollama_options: bool = False,
    ) -> None:
        self._api_key = api_key
        self._model = model
        self._timeout = timeout_sec
        self._base_url = base_url
        self._max_tokens = max_tokens
        self._ollama_options = ollama_options

    def _client(self) -> Any:
        try:
            from openai import AsyncOpenAI
        except ImportError as exc:  # pragma: no cover - depends on optional SDK
            raise RuntimeError(
                "openai is not installed; install the 'openai' extra."
            ) from exc
        return AsyncOpenAI(api_key=self._api_key, base_url=self._base_url)

    async def _complete(self, system: str, user: str, response_format: Any = None) -> str:
        options = {}
        if response_format:
            options["response_format"] = response_format
        if self._max_tokens:
            options["max_tokens"] = self._max_tokens
        if self._ollama_options:
            options["reasoning_effort"] = "none"
        async with self._client() as client:
            resp = await asyncio.wait_for(
                client.chat.completions.create(
                    model=self._model,
                    messages=[
                        {"role": "system", "content": system},
                        {"role": "user", "content": user},
                    ],
                    **options,
                ),
                timeout=self._timeout,
            )
        return resp.choices[0].message.content or ""

    async def complete_text(self, *, system: str, user: str) -> str:
        return await self._complete(system, user)

    async def complete_json(self, *, system: str, user: str, schema: type) -> Any:
        response_format = {"type": "json_object"}
        if self._ollama_options:
            response_format = {
                "type": "json_schema",
                "json_schema": {"name": schema.__name__, "schema": schema.model_json_schema()},
            }
        raw = await self._complete(_schema_prompt(system, schema), user, response_format)
        return schema.model_validate(_loads_json(raw))


class OllamaLLM(OpenAILLM):
    """Retry responses that fail JSON parsing or validation."""

    _RETRY_NUDGE = (
        "Your previous reply could not be parsed as JSON. Reply with the JSON "
        "value ONLY — no explanation, no markdown fence, no <think> block."
    )

    async def complete_json(self, *, system: str, user: str, schema: type) -> Any:
        try:
            return await super().complete_json(system=system, user=user, schema=schema)
        except ValueError as exc:
            log.warning("OllamaLLM: unparseable JSON (%s); retrying once.", exc)
            return await super().complete_json(
                system=f"{system}\n\n{self._RETRY_NUDGE}", user=user, schema=schema
            )


def get_llm(settings: Settings) -> LLMAdapter:
    """Choose an LLM adapter from settings, falling back to the mock."""
    provider = (settings.llm_provider or "mock").lower()
    if provider == "mock":
        return MockLLM()
    timeout = getattr(settings, "llm_call_timeout_sec", _DEFAULT_TIMEOUT_SEC)
    if provider == "gemini":
        if settings.gemini_api_key:
            return GeminiLLM(settings.gemini_api_key, settings.gemini_model, timeout)
        log.warning("llm_provider=gemini but gemini_api_key is missing; using MockLLM.")
        return MockLLM()
    if provider == "openai":
        if settings.openai_api_key:
            return OpenAILLM(settings.openai_api_key, settings.openai_model, timeout)
        log.warning("llm_provider=openai but openai_api_key is missing; using MockLLM.")
        return MockLLM()
    if provider in {"ollama", "vllm", "llamacpp", "lmstudio", "local"}:
        if settings.ollama_base_url:
            return OllamaLLM(
                settings.local_api_key,
                settings.ollama_model,
                timeout,
                base_url=settings.ollama_base_url,
                max_tokens=settings.ollama_max_tokens,
                ollama_options=provider == "ollama",
            )
        log.warning("llm_provider=%s but ollama_base_url is missing; using MockLLM.", provider)
        return MockLLM()
    log.warning("Unknown llm_provider=%r; using MockLLM.", provider)
    return MockLLM()
