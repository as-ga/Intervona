from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

from core.logging import get_logger
from core.tracing import add_event, start_span, start_trace
from shared_models import LanguageReport, ScoreCard

from .evaluator import evaluate
from .language_coach import coach
from .report import (
    _coverage_pct,
    _overall_score,
    _weak_competencies,
    generate_report,
)
from .verifier import verify_scores

if TYPE_CHECKING:
    from core.deps import Deps
    from shared_models import CompetencyScore, InterviewContext, ScoreRequest

log = get_logger(__name__)

__all__ = ["coach", "evaluate", "generate_report",
           "run_score", "verify_scores"]


def _missing_context_scorecard(session_id: str) -> ScoreCard:
    """A valid, empty scorecard for a session whose context cannot be loaded."""
    return ScoreCard(
        overall_score=0.0,
        competency_scores=[],
        strengths=[],
        weaknesses=[],
        weak_competencies=[],
        model_answers=[],
        next_steps=[],
        language_report=LanguageReport(
            fluency_score=0.0,
            filler_word_count=0,
            clarity_score=0.0,
            code_switching_notes="",
            pronunciation_notes="",
            summary="No interview context was found for this session.",
        ),
        summary=f"No interview context was found for session {session_id}; nothing to score.",
        coverage_pct=0.0,
    )


def _no_answers_scorecard(session_id: str) -> ScoreCard:
    """A valid, empty scorecard for a session that has a context but NO answers."""
    return ScoreCard(
        overall_score=0.0,
        competency_scores=[],
        strengths=[],
        weaknesses=[],
        weak_competencies=[],
        model_answers=[],
        next_steps=[],
        language_report=LanguageReport(
            fluency_score=0.0,
            filler_word_count=0,
            clarity_score=0.0,
            code_switching_notes="",
            pronunciation_notes="",
            summary="No answers were recorded for this interview.",
        ),
        summary=(
            f"No answers were recorded for session {session_id}; "
            "the interview ended before any question was answered."
        ),
        coverage_pct=0.0,
    )


def _fallback_language_report() -> LanguageReport:
    """Neutral, well-formed language report used when the coach stage fails."""
    return LanguageReport(
        fluency_score=0.0,
        filler_word_count=0,
        clarity_score=0.0,
        code_switching_notes="",
        pronunciation_notes="",
        summary="Spoken-language assessment was unavailable for this interview.",
    )


def _degraded_scorecard(
    ctx: InterviewContext,
    comp_scores: list[CompetencyScore],
    lang_report: LanguageReport,
) -> ScoreCard:
    """A valid ScoreCard assembled WITHOUT the LLM narrative."""
    return ScoreCard(
        overall_score=_overall_score(comp_scores),
        competency_scores=comp_scores,
        strengths=[],
        weaknesses=[],
        weak_competencies=_weak_competencies(comp_scores),
        model_answers=[],
        next_steps=["Re-run scoring to generate the full written report."],
        language_report=lang_report,
        summary=(
            "Partial scorecard: detailed report generation was temporarily "
            "unavailable. Competency scores are preserved; re-run scoring for "
            "the full narrative and model answers."
        ),
        coverage_pct=_coverage_pct(ctx),
    )


async def _guarded(coro, *, label: str, timeout: float):
    """Await ``coro`` with a timeout; on ANY error return ``None`` to fall back."""
    try:
        return await asyncio.wait_for(coro, timeout=timeout)
    except Exception:
        log.exception("post: scoring stage %r failed; degrading", label)
        return None


# Serialize concurrent score requests for the same session.
_scoring_locks: dict[str, asyncio.Lock] = {}


def _scoring_lock(session_id: str) -> asyncio.Lock:
    lock = _scoring_locks.get(session_id)
    if lock is None:
        lock = asyncio.Lock()
        _scoring_locks[session_id] = lock
    return lock


async def run_score(req: ScoreRequest, deps: Deps) -> ScoreCard:
    """Score a completed interview with fallbacks for failed stages."""
    async with _scoring_lock(req.session_id):
        return await _run_score_locked(req, deps)


async def _run_score_locked(req: ScoreRequest, deps: Deps) -> ScoreCard:
    view = await deps.repo.get_session_view(req.session_id)
    if view is not None and view.status == "complete" and view.scorecard is not None:
        log.info(
            "post: session %s already scored; returning persisted card", req.session_id)
        return view.scorecard

    ctx = view.context if view else None
    if ctx is None:
        return _missing_context_scorecard(req.session_id)

    # Empty transcripts do not count as answers.
    if not any((a.transcript or "").strip() for a in ctx.answers):
        log.info(
            "post: session %s has no answers; skipping scoring (no_answers)", req.session_id)
        await deps.repo.update_status(req.session_id, "no_answers")
        return _no_answers_scorecard(req.session_id)

    timeout = deps.settings.score_stage_timeout_sec

    with start_trace("score", session_id=req.session_id):
        with start_span("post.evaluate"):
            comp_scores = await _guarded(evaluate(ctx, deps), label="evaluate", timeout=timeout)
        if comp_scores is None:
            # Leave failed evaluations retriable without saving a zero score.
            log.error(
                "post: evaluate stage failed for %s; marking error (no card persisted)", req.session_id)
            await deps.repo.update_status(req.session_id, "error")
            return _degraded_scorecard(ctx, [], _fallback_language_report())

        if deps.settings.enable_score_verifier:
            with start_span("post.verify"):
                verified = await _guarded(
                    verify_scores(ctx, comp_scores, deps), label="verify", timeout=timeout
                )
            if verified is not None:
                comp_scores = verified

        with start_span("post.coach"):
            lang_report = await _guarded(coach(ctx, deps), label="coach", timeout=timeout)
        if lang_report is None:
            lang_report = _fallback_language_report()

        with start_span("post.report"):
            scorecard = await _guarded(
                generate_report(ctx, comp_scores, lang_report, deps),
                label="generate_report",
                timeout=timeout,
            )
        if scorecard is None:
            scorecard = _degraded_scorecard(ctx, comp_scores, lang_report)

        await deps.repo.save_scorecard(req.session_id, scorecard)
        await deps.repo.update_status(req.session_id, "complete")
        add_event(
            "score.complete",
            {"overall": scorecard.overall_score,
                "competencies": len(scorecard.competency_scores)},
        )

        return scorecard
