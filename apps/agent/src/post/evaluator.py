"""Score answered questions and aggregate results by competency."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

from core.logging import get_logger
from shared_models import CompetencyScore, MasteryLevel

from .prompts import evaluate_answer_prompts

if TYPE_CHECKING:
    from core.deps import Deps
    from shared_models import AnswerRecord, InterviewContext, PlannedQuestion

log = get_logger(__name__)

_MAX_CONCURRENT_SCORING = 4


def _clamp_score(value: float) -> float:
    """Clamp a raw score into the documented 0-5 range."""
    return max(0.0, min(5.0, float(value)))


def level_for_score(score: float) -> MasteryLevel:
    """Map a 0-5 score onto a mastery band (>=4 strong, >=3 solid, >=2 developing)."""
    if score >= 4.0:
        return "strong"
    if score >= 3.0:
        return "solid"
    if score >= 2.0:
        return "developing"
    return "weak"


def _answers_by_question(ctx: InterviewContext) -> dict[str, AnswerRecord]:
    """Index answers by ``question_id`` (last answer wins on duplicates)."""
    return {a.question_id: a for a in ctx.answers}


async def _score_question(
    question: PlannedQuestion,
    answer: AnswerRecord,
    deps: Deps,
) -> CompetencyScore:
    """Score a single answered question, forcing competency + deriving level."""
    system, user = evaluate_answer_prompts(question, answer.transcript)
    raw = await deps.llm.complete_json(system=system, user=user, schema=CompetencyScore)

    score = _clamp_score(raw.score)
    evidence = raw.evidence or "Scored against the question rubric."

    return CompetencyScore(
        competency=question.target_competency,
        score=score,
        evidence=evidence,
        level=level_for_score(score),
    )


def _merge_by_competency(scores: list[CompetencyScore]) -> list[CompetencyScore]:
    """De-dup competencies by averaging their scores; preserve first-seen order."""
    order: list[str] = []
    buckets: dict[str, list[CompetencyScore]] = {}
    for cs in scores:
        if cs.competency not in buckets:
            buckets[cs.competency] = []
            order.append(cs.competency)
        buckets[cs.competency].append(cs)

    merged: list[CompetencyScore] = []
    for competency in order:
        group = buckets[competency]
        if len(group) == 1:
            merged.append(group[0])
            continue
        avg = _clamp_score(sum(cs.score for cs in group) / len(group))
        evidence = " ".join(cs.evidence for cs in group if cs.evidence).strip()
        merged.append(
            CompetencyScore(
                competency=competency,
                score=avg,
                evidence=evidence or "Averaged across multiple questions.",
                level=level_for_score(avg),
            )
        )
    return merged


async def evaluate(ctx: InterviewContext, deps: Deps) -> list[CompetencyScore]:
    """Score answered questions and isolate failures per question."""
    by_question = _answers_by_question(ctx)
    answered = [
        (question, by_question[question.id])
        for question in ctx.plan.questions
        if question.id in by_question
        and (by_question[question.id].transcript or "").strip()
    ]

    semaphore = asyncio.Semaphore(_MAX_CONCURRENT_SCORING)

    async def _score_one(question: PlannedQuestion, answer: AnswerRecord) -> CompetencyScore | None:
        async with semaphore:
            try:
                return await _score_question(question, answer, deps)
            except Exception:
                log.exception("evaluator: scoring failed for question %s; skipping", question.id)
                return None

    results = await asyncio.gather(*(_score_one(q, a) for q, a in answered))
    raw_scores = [r for r in results if r is not None]
    if answered and not raw_scores:
        raise RuntimeError("evaluator: all per-question scoring calls failed")
    return _merge_by_competency(raw_scores)
