"""Assess communication using the candidate's recorded transcript."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from shared_models import LanguageReport

from .prompts import language_coach_prompts

if TYPE_CHECKING:
    from core.deps import Deps
    from shared_models import InterviewContext


async def coach(ctx: InterviewContext, deps: Deps) -> LanguageReport:
    transcript = "\n".join(a.transcript.strip() for a in ctx.answers if a.transcript.strip())
    filler_count = len(re.findall(r"\b(?:um+|uh+|you know)\b", transcript, re.IGNORECASE))
    pronunciation = "Pronunciation requires audio and cannot be assessed from text."
    if not transcript or deps.settings.llm_provider.lower() == "mock":
        return LanguageReport(
            fluency_score=0,
            clarity_score=0,
            filler_word_count=filler_count,
            code_switching_notes="",
            pronunciation_notes=pronunciation,
            summary="Automated language assessment is unavailable for this transcript.",
        )
    system, user = language_coach_prompts(transcript[:20000], ctx.plan.language_mode.primary)
    report = await deps.llm.complete_json(system=system, user=user, schema=LanguageReport)
    report.fluency_score = min(5, max(0, report.fluency_score))
    report.clarity_score = min(5, max(0, report.clarity_score))
    report.filler_word_count = filler_count
    report.pronunciation_notes = pronunciation
    return report
