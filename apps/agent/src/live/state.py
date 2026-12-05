"""Interview cursor, transcripts, and difficulty recommendations."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Literal

from shared_models import AnswerRecord

if TYPE_CHECKING:
    from shared_models import InterviewContext, PlannedQuestion, Section

# Difficulty recommendations never move the interview cursor.
Recommendation = Literal["harder", "easier", "advance", "wrap"]

_THIN_WORDS = 12
_RICH_WORDS = 80
_MAX_DIFFICULTY = 5

# Short greetings and acknowledgments do not count as recovered answers.
_MIN_RECOVERED_WORDS = _THIN_WORDS


@dataclass
class InterviewUserdata:
    """Mutable per-session state for one live interview."""

    ctx: InterviewContext
    session_id: str
    transcript: list[dict] = field(default_factory=list)


def current_question(ud: InterviewUserdata) -> PlannedQuestion | None:
    """Return the question at the current cursor, or ``None`` if past the end."""
    questions = ud.ctx.plan.questions
    cursor = ud.ctx.cursor
    if 0 <= cursor < len(questions):
        return questions[cursor]
    return None


def current_section(ud: InterviewUserdata) -> Section | None:
    """Return the section of the current question, or ``None`` if past the end."""
    q = current_question(ud)
    return q.section if q is not None else None


def advance(ud: InterviewUserdata) -> None:
    """Move the cursor forward by one question (may land past the end)."""
    ud.ctx.cursor += 1


def is_complete(ud: InterviewUserdata) -> bool:
    """True once the cursor has moved past the last planned question."""
    return ud.ctx.cursor >= len(ud.ctx.plan.questions)


def save_answer(
    ud: InterviewUserdata,
    *,
    transcript: str,
    started_at: str,
    ended_at: str,
) -> AnswerRecord:
    """Record the candidate's answer to the *current* question."""
    q = current_question(ud)
    question_id = q.id if q is not None else ""
    record = AnswerRecord(
        question_id=question_id,
        transcript=transcript,
        started_at=started_at,
        ended_at=ended_at,
    )
    ud.ctx.answers.append(record)
    return record


def next_section(ud: InterviewUserdata) -> PlannedQuestion | None:
    questions = ud.ctx.plan.questions
    starting_section = current_section(ud)

    if starting_section is None:
        ud.ctx.cursor = len(questions)
        return None

    cursor = ud.ctx.cursor
    while cursor < len(questions) and questions[cursor].section == starting_section:
        cursor += 1
    ud.ctx.cursor = cursor
    return questions[cursor] if cursor < len(questions) else None


def add_turn(ud: InterviewUserdata, role: str, text: str) -> None:
    """Append a turn to the flat running transcript log."""
    q = current_question(ud)
    ud.transcript.append(
        {"role": role, "text": text, "question_id": q.id if q is not None else ""}
    )


def reconstruct_answers(ud: InterviewUserdata) -> int:
    """Recover substantive answers that the model never saved."""
    last_by_qid: dict[str, AnswerRecord] = {}
    for a in ud.ctx.answers:
        last_by_qid[a.question_id] = a
    saved = {qid for qid, a in last_by_qid.items() if (
        a.transcript or "").strip()}
    spoken: dict[str, list[str]] = {}
    for turn in ud.transcript:
        qid = turn.get("question_id") or ""
        text = (turn.get("text") or "").strip()
        if turn.get("role") != "user" or not qid or not text or qid in saved:
            continue
        spoken.setdefault(qid, []).append(text)
    added = 0
    for qid, texts in spoken.items():
        joined = " ".join(texts)
        if len(joined.split()) < _MIN_RECOVERED_WORDS:
            continue
        ud.ctx.answers.append(
            AnswerRecord(
                question_id=qid,
                transcript=joined,
                started_at="",
                ended_at="",
            )
        )
        added += 1
    return added


@dataclass(frozen=True)
class DifficultySignal:
    """An advisory read of how the candidate is doing in the *current* section."""

    recommendation: Recommendation
    section: Section | None
    answered_in_section: int
    section_size: int
    avg_answer_words: float
    current_difficulty: int
    rationale: str


def _answers_by_question_id(ud: InterviewUserdata) -> dict[str, AnswerRecord]:
    """Last saved answer per question id (later answers win)."""
    by_id: dict[str, AnswerRecord] = {}
    for a in ud.ctx.answers:
        by_id[a.question_id] = a
    return by_id


def _word_count(text: str) -> int:
    return len(text.split())


def evaluate_difficulty(ud: InterviewUserdata) -> DifficultySignal:
    """Recommend difficulty from recent answers without advancing the cursor."""
    section = current_section(ud)
    if section is None or section == "wrap":
        return DifficultySignal(
            recommendation="wrap",
            section=section,
            answered_in_section=0,
            section_size=0,
            avg_answer_words=0.0,
            current_difficulty=0,
            rationale=(
                "Past the planned questions — wrap up."
                if section is None
                else "In the wrap section — bring the interview to a close."
            ),
        )

    questions = ud.ctx.plan.questions
    section_qs = [q for q in questions if q.section == section]
    section_size = len(section_qs)
    by_id = _answers_by_question_id(ud)
    answered = [
        by_id[q.id] for q in section_qs if q.id in by_id
    ]
    answered_in_section = len(answered)

    current = current_question(ud)
    current_difficulty = current.difficulty if current is not None else 0

    if answered_in_section == 0:
        return DifficultySignal(
            recommendation="advance",
            section=section,
            answered_in_section=0,
            section_size=section_size,
            avg_answer_words=0.0,
            current_difficulty=current_difficulty,
            rationale=(
                f"No answers yet in the {section} section — proceed as planned."
            ),
        )

    total_words = sum(_word_count(a.transcript) for a in answered)
    avg_words = total_words / answered_in_section

    if avg_words < _THIN_WORDS:
        rec: Recommendation = "easier"
        rationale = (
            f"Answers in the {section} section are thin "
            f"(~{avg_words:.0f} words) — ease off and ask something more concrete."
        )
    elif avg_words > _RICH_WORDS and current_difficulty < _MAX_DIFFICULTY:
        rec = "harder"
        rationale = (
            f"Answers in the {section} section are strong "
            f"(~{avg_words:.0f} words) — push to a harder, deeper question."
        )
    else:
        rec = "advance"
        rationale = (
            f"The {section} section is well covered "
            f"({answered_in_section}/{section_size} answered) — move on."
        )

    return DifficultySignal(
        recommendation=rec,
        section=section,
        answered_in_section=answered_in_section,
        section_size=section_size,
        avg_answer_words=avg_words,
        current_difficulty=current_difficulty,
        rationale=rationale,
    )


def difficulty_hint(ud: InterviewUserdata) -> str:
    """A lean one-line hint string for the live model: ``"<rec>: <rationale>"``."""
    sig = evaluate_difficulty(ud)
    return f"{sig.recommendation}: {sig.rationale}"


def compact_summary(ud: InterviewUserdata) -> str:
    """A short candidate summary string for the lean live prompt."""
    cand = ud.ctx.candidate
    job = ud.ctx.job
    role = f"{job.title} ({job.seniority}) at {job.company_name}"
    return (
        f"Candidate: {cand.name}, {cand.headline}. "
        f"Interviewing for: {role}. "
        f"{cand.summary_120w}"
    )
