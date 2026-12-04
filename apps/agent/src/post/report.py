"""Assemble scoring results and generate evidence-based feedback."""

from __future__ import annotations

from statistics import mean
from typing import TYPE_CHECKING

from pydantic import BaseModel

from shared_models import CompetencyScore, InterviewContext, LanguageReport, ModelAnswer, ScoreCard

from .prompts import model_answer_prompts, report_summary_prompts

if TYPE_CHECKING:
    from core.deps import Deps


class ReportFeedback(BaseModel):
    strengths: list[str]
    weaknesses: list[str]
    next_steps: list[str]
    summary: str


def _overall_score(scores: list[CompetencyScore]) -> float:
    return round(mean(s.score for s in scores), 2) if scores else 0.0


def _weak_competencies(scores: list[CompetencyScore]) -> list[str]:
    return [
        s.competency
        for s in sorted(scores, key=lambda s: s.score)
        if s.level in {"weak", "developing"}
    ]


def _coverage_pct(ctx: InterviewContext) -> float:
    planned = {q.id for q in ctx.plan.questions}
    answered = {a.question_id for a in ctx.answers if a.transcript.strip()}
    return len(planned & answered) / len(planned) if planned else 0.0


async def generate_report(
    ctx: InterviewContext,
    scores: list[CompetencyScore],
    language: LanguageReport,
    deps: Deps,
) -> ScoreCard:
    overall = _overall_score(scores)
    weak = _weak_competencies(scores)
    answers = {a.question_id: a.transcript for a in ctx.answers if a.transcript.strip()}
    model_answers: list[ModelAnswer] = []
    if deps.settings.llm_provider.lower() == "mock" or not scores:
        feedback = ReportFeedback(
            strengths=[s.evidence for s in scores if s.level in {"solid", "strong"} and s.evidence],
            weaknesses=[s.evidence for s in scores if s.competency in weak and s.evidence],
            next_steps=[
                f"Practice {topic} with a specific example and measurable outcome."
                for topic in weak
            ],
            summary="Review the recorded answers and practice the competencies listed below."
            if scores
            else "There were no recorded answers matched to the interview questions.",
        )
    else:
        lines = "\n".join(f"{s.competency}: {s.score}/5. {s.evidence}" for s in scores)
        system, user = report_summary_prompts(ctx, lines, overall)
        feedback = await deps.llm.complete_json(system=system, user=user, schema=ReportFeedback)
        questions = [
            q for q in ctx.plan.questions if q.id in answers and q.target_competency in weak
        ][:2]
        for question in questions:
            system, user = model_answer_prompts(question, ctx.candidate, answers[question.id])
            answer = (await deps.llm.complete_text(system=system, user=user)).strip()
            if answer:
                model_answers.append(ModelAnswer(question_id=question.id, answer=answer))
    return ScoreCard(
        overall_score=overall,
        competency_scores=scores,
        weak_competencies=weak,
        language_report=language,
        model_answers=model_answers,
        coverage_pct=_coverage_pct(ctx),
        **feedback.model_dump(),
    )
