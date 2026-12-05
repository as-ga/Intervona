from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

from pydantic import BaseModel, ConfigDict

from core.logging import get_logger
from shared_models import CompetencyScore

from .evaluator import level_for_score
from .prompts import verify_score_prompts

if TYPE_CHECKING:
    from core.deps import Deps
    from shared_models import InterviewContext

log = get_logger(__name__)

__all__ = ["verify_scores"]

# Verify weak and borderline scores.
_VERIFY_LEVELS = frozenset({"weak", "developing"})


class _Verdict(BaseModel):
    """LLM verdict for one adversarial score check; the rest is pinned deterministically."""

    model_config = ConfigDict(extra="forbid")
    justified: bool
    adjusted_score: float
    reason: str


def _clamp_score(value: float) -> float:
    """Clamp a raw score into the documented 0-5 range."""
    return max(0.0, min(5.0, float(value)))


async def _guarded(coro, *, label: str, timeout: float):
    """Await ``coro`` with a timeout; on ANY error return ``None`` (caller falls back)."""
    try:
        return await asyncio.wait_for(coro, timeout=timeout)
    except Exception:
        log.exception(
            "verifier: check %r failed; keeping original score", label)
        return None


async def verify_scores(
    ctx: InterviewContext,
    comp_scores: list[CompetencyScore],
    deps: Deps,
) -> list[CompetencyScore]:
    """Recheck weak and borderline scores against the transcript."""
    timeout = deps.settings.score_verifier_timeout_sec

    # Use the original transcript to verify the evaluator’s evidence.
    answers_by_qid = {a.question_id: a for a in ctx.answers}
    transcript_by_competency: dict[str, str] = {}
    for q in ctx.plan.questions:
        a = answers_by_qid.get(q.id)
        if a is None or not (a.transcript or "").strip():
            continue
        prev = transcript_by_competency.get(q.target_competency, "")
        joined = f"{prev}\n\n{a.transcript}".strip()
        transcript_by_competency[q.target_competency] = joined[:4000]

    verified: list[CompetencyScore] = []
    for cs in comp_scores:
        if cs.level not in _VERIFY_LEVELS:
            verified.append(cs)
            continue

        system, user = verify_score_prompts(
            cs.competency,
            cs.evidence,
            cs.score,
            transcript_excerpt=transcript_by_competency.get(cs.competency, ""),
        )
        verdict = await _guarded(
            deps.llm.complete_json(system=system, user=user, schema=_Verdict),
            label=f"score:{cs.competency}",
            timeout=timeout,
        )
        if verdict is None or verdict.justified:
            verified.append(cs)
            continue

        adjusted = _clamp_score(verdict.adjusted_score)
        verified.append(
            CompetencyScore(
                competency=cs.competency,
                score=adjusted,
                evidence=cs.evidence,
                level=level_for_score(adjusted),
            )
        )
    return verified
