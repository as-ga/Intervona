"""Prepare and persist interview questions from a CV and job description."""

from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks, HTTPException

from core.deps import build_deps
from prep import run_prep_for_session
from shared_models import PrepRequest, PrepResponse

router = APIRouter()

# Limit inputs at the route to keep wire schemas compatible.
_MAX_CV_URL_LEN = 2_000_000  # ~1.5MB data-URL CV
_MAX_JD_LEN = 200_000
_MAX_COMPANY_LEN = 500


@router.post("/api/prep", response_model=PrepResponse)
async def prep(req: PrepRequest, background_tasks: BackgroundTasks) -> PrepResponse:
    if (
        len(req.cv_url) > _MAX_CV_URL_LEN
        or len(req.jd_text) > _MAX_JD_LEN
        or len(req.company) > _MAX_COMPANY_LEN
    ):
        raise HTTPException(status_code=413, detail="CV/JD/company input too large")
    deps = build_deps()
    session_id = await deps.repo.create_session(req)
    background_tasks.add_task(run_prep_for_session, session_id, req, deps)
    return PrepResponse(session_id=session_id)
