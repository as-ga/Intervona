"""API-only session view models."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from shared_models import InterviewContext, ScoreCard

__all__ = ["SessionStatus", "SessionView"]

SessionStatus = Literal[
    "prep", "ready", "rejected", "error", "complete", "no_answers"
]


class SessionView(BaseModel):
    """Read model for a single session's status, progress and context."""

    model_config = ConfigDict(extra="forbid")

    session_id: str
    status: SessionStatus
    progress: list[str] = Field(default_factory=list)
    prep_warnings: list[str] = Field(default_factory=list)
    context: InterviewContext | None = None
    scorecard: ScoreCard | None = None
