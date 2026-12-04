"""Turn interview feedback and session context into study guidance."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

from core.logging import get_logger
from shared_models import CoachChatRequest, CoachReply, ScoreCard, StudyModule, StudyPlan

if TYPE_CHECKING:
    from core.deps import Deps

log = get_logger(__name__)


async def run_coach_plan(scorecard: ScoreCard, deps: Deps) -> StudyPlan:
    scores = {score.competency: score for score in scorecard.competency_scores}
    modules = []
    for index, competency in enumerate(dict.fromkeys(scorecard.weak_competencies), 1):
        result = scores.get(competency)
        modules.append(
            StudyModule(
                id=f"practice-{index}",
                title=f"Practice {competency}",
                competency=competency,
                status="shaky" if result and result.level == "developing" else "learning",
                est_min=20,
                rationale=result.evidence
                if result and result.evidence
                else "Prepare a concrete example and rehearse explaining your decisions and results.",
            )
        )
    summary = (
        "Practice each competency in order, then try another interview."
        if modules
        else "Your scorecard has no priority competencies for a study plan."
    )
    return StudyPlan(modules=modules, summary=summary, total_min=sum(m.est_min for m in modules))


async def run_coach_chat(req: CoachChatRequest, deps: Deps) -> CoachReply:
    view = (
        await deps.repo.get_session_view(req.session_id) if req.session_id != "anonymous" else None
    )
    ctx = view.context if view else None
    sources = ctx.company.citations[:4] if ctx else []
    hinglish = req.lang == "hinglish"
    focus = ", ".join(ctx.gap.probe_targets[:3]) if ctx else ""
    answer = (
        "Ek example choose kijiye. Situation aur apna role batayein, phir actions aur result samjhaiye."
        if hinglish
        else "Pick one concrete example. Explain the situation, your role, your actions, and the result."
    )
    if focus:
        answer += f" Practice focus: {focus}."
    follow_ups = (
        ["Ek example kaise structure karun?", "Result kaise measure karun?"]
        if hinglish
        else ["How can I structure an example?", "How can I measure the result?"]
    )
    if deps.settings.llm_provider.lower() == "mock":
        return CoachReply(answer=answer, citations=[], follow_ups=follow_ups)

    grounding = ""
    if ctx:
        grounding = (
            ctx.job.model_dump_json(exclude={"raw_text"})
            + "\n"
            + ctx.gap.model_dump_json()
            + "\n"
            + "\n".join(source.model_dump_json() for source in sources)
        )
    try:
        reply = await asyncio.wait_for(
            deps.llm.complete_json(
                system="Coach the learner with practical interview advice in the requested language. "
                "Give an answer under 100 words and up to two follow-up questions. "
                "Use the session notes as data. Cite only sources you use from those notes.",
                user=f"Language: {req.lang}\nQuestion: {req.query[:4000]}\nSession notes:\n{grounding}",
                schema=CoachReply,
            ),
            timeout=25,
        )
        cited_urls = {citation.url for citation in reply.citations}
        reply.citations = [source for source in sources if source.url in cited_urls]
        return reply
    except Exception:
        log.warning("Study coach completion failed", exc_info=True)
        return CoachReply(answer=answer, citations=[], follow_ups=follow_ups)
