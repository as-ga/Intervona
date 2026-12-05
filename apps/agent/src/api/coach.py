"""Study coach endpoints and session-aware coaching."""

from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict

from coach import run_coach_chat, run_coach_plan
from core.deps import build_deps
from shared_models import CoachChatRequest, CoachReply, ScoreCard, StudyPlan

router = APIRouter()


class CoachPlanRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    scorecard: ScoreCard


@router.post("/api/coach/plan", response_model=StudyPlan)
async def coach_plan(req: CoachPlanRequest) -> StudyPlan:
    return await run_coach_plan(req.scorecard, build_deps())


@router.post("/api/coach/chat", response_model=CoachReply)
async def coach_chat(req: CoachChatRequest) -> CoachReply:
    return await run_coach_chat(req, build_deps())
