"""Provider adapter interfaces."""

from __future__ import annotations

from typing import Protocol, TypeVar, runtime_checkable

from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)


class SearchResult(BaseModel):
    title: str
    url: str
    snippet: str


@runtime_checkable
class LLMAdapter(Protocol):
    """Text + structured-JSON completion."""

    async def complete_text(self, *, system: str, user: str) -> str: ...

    async def complete_json(self, *, system: str, user: str, schema: type[T]) -> T: ...


@runtime_checkable
class SearchAdapter(Protocol):
    """Web search for company research."""

    async def search(
        self, query: str, *, lang: str = "en", max_results: int = 6
    ) -> list[SearchResult]: ...
