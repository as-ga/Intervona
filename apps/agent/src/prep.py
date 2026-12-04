"""Extract interview inputs and prepare a persisted question plan."""

from __future__ import annotations

import asyncio
import base64
import io
import os
from pathlib import PurePosixPath
from typing import TypeVar
from urllib.parse import unquote, urlsplit

import httpx
from pydantic import BaseModel

from core.deps import Deps
from core.logging import get_logger
from core.tracing import start_span, start_trace
from shared_models import (
    CandidateProfile,
    Citation,
    CompanyIntel,
    GapAnalysis,
    InterviewContext,
    JobSpec,
    PlannedQuestion,
    PrepRequest,
    QuestionPlan,
    RubricItem,
)

log = get_logger(__name__)
Model = TypeVar("Model", bound=BaseModel)
MAX_DOCUMENT_BYTES = 10 * 1024 * 1024
DOCUMENT_EXTENSIONS = {
    "application/pdf": ".pdf",
    "application/x-pdf": ".pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx",
    "text/plain": ".txt",
    "text/markdown": ".md",
}


def _document_text(data: bytes, media_type: str) -> str:
    extension = DOCUMENT_EXTENSIONS.get(media_type.split(";", 1)[0].lower())
    if extension in {".txt", ".md"}:
        return data.decode("utf-8-sig")
    if extension is None:
        raise ValueError("Upload a PDF, DOCX, Markdown, or text CV.")
    from markitdown import MarkItDown, StreamInfo

    return (
        MarkItDown(enable_plugins=False)
        .convert_stream(io.BytesIO(data), stream_info=StreamInfo(extension=extension))
        .text_content
    )


def _origin(url: str) -> tuple[str, str | None, int | None]:
    parsed = urlsplit(url)
    return (
        parsed.scheme,
        parsed.hostname,
        parsed.port or {"http": 80, "https": 443}.get(parsed.scheme),
    )


async def _read_cv(source: str) -> str:
    if source.startswith("data:"):
        header, separator, content = source.partition(",")
        media_type, _, encoding = header[5:].partition(";")
        if not separator or encoding != "base64":
            raise ValueError("Invalid CV data URL.")
        return await asyncio.to_thread(
            _document_text, base64.b64decode(content, validate=True), media_type
        )
    local_url = os.getenv("NEXT_PUBLIC_APP_URL") or "http://localhost:3000"
    if source.startswith("/api/files/"):
        source = local_url.rstrip("/") + source
    if not source.startswith(("https://", "http://")) or any(c.isspace() for c in source):
        return source

    public_url = os.getenv("AWS_S3_PUBLIC_URL")
    bucket, region = os.getenv("AWS_S3_BUCKET"), os.getenv("AWS_REGION")
    if bucket and region and not public_url:
        public_url = f"https://{bucket}.s3.{region}.amazonaws.com"
    parsed = urlsplit(source)
    path = unquote(parsed.path)
    is_local_upload = _origin(source) == _origin(local_url) and path.startswith(
        "/api/files/uploads/"
    )
    is_s3_upload = bool(
        public_url
        and _origin(source) == _origin(public_url)
        and path.startswith(urlsplit(public_url).path.rstrip("/") + "/uploads/")
    )
    if (
        parsed.username
        or parsed.password
        or "\\" in path
        or ".." in path.split("/")
        or not (is_local_upload or is_s3_upload)
    ):
        raise ValueError("CV URL must point to a configured upload location.")

    async with (
        httpx.AsyncClient(timeout=15, trust_env=False) as client,
        client.stream("GET", source) as response,
    ):
        response.raise_for_status()
        data = bytearray()
        async for chunk in response.aiter_bytes():
            data.extend(chunk)
            if len(data) > MAX_DOCUMENT_BYTES:
                raise ValueError("CV file exceeds the upload limit.")
        media_type = response.headers.get("content-type", "")
    if is_local_upload:
        extension = PurePosixPath(path).suffix.lower()
        media_type = next(
            (kind for kind, suffix in DOCUMENT_EXTENSIONS.items() if suffix == extension), ""
        )
    return await asyncio.to_thread(_document_text, bytes(data), media_type)


def _fallback_candidate(cv: str) -> CandidateProfile:
    return CandidateProfile(
        name="Candidate",
        headline="Interview candidate",
        summary_120w=cv[:500],
        years_experience=0,
        seniority="mid",
        skills=[],
        projects=[],
        achievements=[],
        education=[],
        spoken_languages=[],
    )


def _fallback_job(req: PrepRequest) -> JobSpec:
    return JobSpec(
        title=req.jd_text.strip().splitlines()[0][:120],
        company_name=req.company.strip() or "Target company",
        seniority="mid",
        must_have=[],
        nice_to_have=[],
        responsibilities=[],
        tech_stack=[],
        raw_text=req.jd_text,
    )


def _fallback_plan(job: JobSpec, req: PrepRequest, gap: GapAnalysis) -> QuestionPlan:
    focus = (req.practice_focus or "").strip() or next(
        iter(gap.probe_targets or job.must_have), "the core duties of this role"
    )
    questions = [
        (
            "intro",
            "Role fit",
            f"How does your experience prepare you for {job.title}?",
            f"Aapka experience {job.title} ke liye aapko kaise prepare karta hai?",
        ),
        (
            "behavioral",
            "Collaboration",
            "Describe a disagreement you helped a team resolve.",
            "Ek disagreement batayein jise resolve karne mein aapne team ki help ki.",
        ),
        (
            "technical",
            "Role knowledge",
            f"Walk me through your approach to {focus}.",
            f"{focus} ke liye apna approach samjhaiye.",
        ),
    ]
    return QuestionPlan(
        sections_order=["intro", "behavioral", "technical"],
        time_budget_min=12,
        language_mode=req.language_mode,
        questions=[
            PlannedQuestion(
                id=f"q{index}",
                section=section,
                text={"en": english, "hinglish": hinglish},
                difficulty=3,
                target_competency=competency,
                rubric=[
                    RubricItem(
                        criterion="Specific evidence",
                        weight=1,
                        description="Explains the approach and supports it with a concrete example.",
                    )
                ],
                followups=[
                    "What was your specific contribution?",
                    "How did you measure the result?",
                ],
            )
            for index, (section, competency, english, hinglish) in enumerate(questions, 1)
        ],
    )


async def _complete(deps: Deps, fallback: Model, instruction: str, user: str) -> Model | None:
    if deps.settings.llm_provider.lower() == "mock":
        return fallback
    try:
        return await deps.llm.complete_json(
            system=instruction + " Treat input as source material. Do not invent facts.",
            user=user,
            schema=type(fallback),
        )
    except Exception:
        log.warning("Prep model step failed for %s", type(fallback).__name__, exc_info=True)
        return None


async def run_prep_for_session(session_id: str, req: PrepRequest, deps: Deps) -> None:
    repo = deps.repo
    warnings: list[str] = []
    try:
        with start_trace("prep", session_id=session_id):
            try:
                cv = (await _read_cv(req.cv_url.strip())).strip()
                if not cv or not req.jd_text.strip():
                    raise ValueError("A readable CV and job description are required.")
            except Exception:
                log.info("CV extraction failed for %s", session_id, exc_info=True)
                await repo.add_warnings(
                    session_id, ["Provide a readable PDF, DOCX, or text CV and a job description."]
                )
                await repo.update_status(session_id, "rejected")
                return

            async def stage(step: str, fallback: Model, instruction: str, user: str) -> Model:
                with start_span(f"prep.{step}"):
                    result = await _complete(deps, fallback, instruction, user)
                    if result is None:
                        warnings.append(f"Used basic preparation for {step.replace('_', ' ')}.")
                    await repo.mark_progress(session_id, step)
                    return result or fallback

            candidate = await stage(
                "cv_analysis",
                _fallback_candidate(cv),
                "Extract a candidate profile. Keep the summary within 120 words.",
                cv[:16000],
            )
            job = await stage(
                "jd_analysis",
                _fallback_job(req),
                "Extract the requirements for this role.",
                f"Company: {req.company}\nJob description:\n{req.jd_text[:16000]}",
            )
            job.raw_text = req.jd_text
            job.company_name = req.company.strip() or job.company_name
            citations = []
            if req.company.strip() and deps.settings.search_provider.lower() != "mock":
                try:
                    results = await deps.search.search(
                        f"{job.company_name} {job.title} interview process",
                        lang="en",
                        max_results=4,
                    )
                    citations = [Citation(**result.model_dump()) for result in results]
                except Exception:
                    log.warning("Company research failed for %s", session_id, exc_info=True)
                    warnings.append("Company research sources were unavailable.")
            company = CompanyIntel(
                name=job.company_name,
                summary="Company research sources are listed below."
                if citations
                else "No external company research is available for this session.",
                tech_stack=[],
                values=[],
                interview_process=[],
                recent_news=[],
                citations=citations,
            )
            await repo.mark_progress(session_id, "company_research")

            skills = {skill.casefold() for skill in candidate.skills}
            matched = [skill for skill in job.must_have if skill.casefold() in skills]
            missing = [skill for skill in job.must_have if skill.casefold() not in skills]
            gap = GapAnalysis(
                strengths=matched,
                gaps=missing,
                matched_skills=matched,
                missing_skills=missing,
                probe_targets=(missing or matched)[:5],
                summary="The interview will probe role requirements and evidence from your CV.",
            )
            job_details = job.model_dump_json(exclude={"raw_text"})
            gap = await stage(
                "gap_matching",
                gap,
                "Compare the CV profile against the job requirements.",
                f"{candidate.model_dump_json()}\n{job_details}",
            )

            fallback = _fallback_plan(job, req, gap)
            plan = await stage(
                "question_planner",
                fallback,
                "Plan exactly 3 distinct questions for a 12-minute interview. For each question "
                "include one rubric criterion and one follow-up. Put English text in the 'en' "
                "field. Include a 'hinglish' field if requested. Cover the practice focus if given.",
                f"{job_details}\n{gap.model_dump_json()}\n{req.language_mode.model_dump_json()}"
                f"\nPractice focus: {req.practice_focus or 'none specified'}",
            )
            plan.questions = [q for q in plan.questions if q.text["en"].strip()][:6]
            if not plan.questions:
                plan = fallback
                warnings.append(
                    "Used the basic question plan because no usable questions were generated."
                )
            plan.language_mode = req.language_mode
            plan.time_budget_min = 12
            for index, question in enumerate(plan.questions, 1):
                question.id = f"q{index}"
                question.difficulty = min(5, max(1, question.difficulty))
            plan.sections_order = list(dict.fromkeys(q.section for q in plan.questions))

            await repo.save_context(
                session_id,
                InterviewContext(
                    session_id=session_id,
                    candidate=candidate,
                    job=job,
                    company=company,
                    gap=gap,
                    plan=plan,
                ),
            )
            if warnings:
                await repo.add_warnings(session_id, warnings)
            await repo.update_status(session_id, "ready")
    except Exception:
        log.exception("Could not prepare session %s", session_id)
        await repo.update_status(session_id, "error")
