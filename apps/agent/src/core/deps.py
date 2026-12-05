"""Assemble the provider adapters and session repository."""

from __future__ import annotations

from dataclasses import dataclass

from .adapters.base import LLMAdapter, SearchAdapter
from .adapters.llm import get_llm
from .adapters.search import get_search
from .config import Settings, get_settings
from .persistence.repository import SessionRepository, get_repository
from .tracing import TracedLLM


@dataclass
class Deps:
    settings: Settings
    llm: LLMAdapter
    search: SearchAdapter
    repo: SessionRepository


def _assemble(settings: Settings) -> Deps:
    raw_llm = get_llm(settings)
    provider = (settings.llm_provider or "mock").lower()
    return Deps(
        settings=settings,
        llm=TracedLLM(raw_llm, provider=provider),
        search=get_search(settings),
        repo=get_repository(settings),
    )


# Reuse the default adapters and database pool across requests.
_default_deps: Deps | None = None


def build_deps(settings: Settings | None = None) -> Deps:
    """Assemble the dependency bundle (defaults to cached settings + cached deps)."""
    global _default_deps
    if settings is not None:
        return _assemble(settings)
    current = get_settings()
    if _default_deps is None or _default_deps.settings is not current:
        _default_deps = _assemble(current)
    return _default_deps
