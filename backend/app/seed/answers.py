"""Seed stage for data-pack answers: answer sessions, answers, audio files, and their scoring jobs.

Imported answers are not sent to the AI scorer: each counted one gets a `needs_a_person` job, so HR
sees it in the Jobs list and scores it by hand. AI scoring runs only for answers submitted later."""

import shutil
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any

from app.core.security import content_hash
from sqlalchemy import select

from app.models import Answer, AnswerSession, ScoringJob
from app.models.enums import AnswerType, JobStatus, SubmissionState, TranscriptSource
from app.scorer.prompt import PROMPT_VERSION
from app.seed.context import SeedContext, Upserter
from app.seed.pack import assign_submission_states, parse_datetime
from app.services.scoring_jobs import IMPORTED, job_content_key, no_text_reason, scored_text

SOURCE = "answers/*.json"
JOBS_SOURCE = "scoring_jobs (imported answers)"


def _validate(ctx: SeedContext, raw: dict[str, Any], answers_dir: Path) -> dict[str, Any]:
    """Return the answer enriched with resolved ids; raise ValueError if invalid."""
    if raw["candidate_id"] not in set(ctx.candidate_ids_by_email.values()):
        raise ValueError(f"unknown candidate {raw['candidate_id']}")
    if raw["question_id"] not in ctx.question_ids:
        raise ValueError(f"unknown question {raw['question_id']}")
    audio_file = raw.get("audio_file")
    if audio_file and not (answers_dir / audio_file).is_file():
        raise ValueError(f"audio file {audio_file} not found")
    return raw | {"role_id": ctx.resolve_role(raw["role"]), "submitted": parse_datetime(raw["submitted_at"])}


def _copy_audio(answers_dir: Path, audio_dir: Path, file_name: str) -> str:
    """Copy the recording into app storage (if missing/changed); return its content hash."""
    source = answers_dir / file_name
    target = audio_dir / file_name
    if not target.exists() or target.stat().st_size != source.stat().st_size:
        audio_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
    return content_hash(source.read_bytes())


def _answer_values(answer: dict[str, Any], session_id: str, audio_hash: str | None) -> dict[str, Any]:
    transcript = answer.get("transcript")  # kept as given: "" (empty answer) differs from null (none)
    return {
        "answer_session_id": session_id,
        "candidate_id": answer["candidate_id"],
        "role_id": answer["role_id"],
        "question_id": answer["question_id"],
        "submitted_at": answer["submitted"],
        "duration_seconds": answer.get("duration_seconds"),
        "answer_type": AnswerType.AUDIO if answer.get("audio_file") else AnswerType.TEXT,
        "transcript": transcript,
        "transcript_source": TranscriptSource.DATASET if transcript is not None else None,
        "audio_path": answer.get("audio_file"),
        "content_hash": audio_hash or content_hash(transcript or ""),
    }


async def _seed_sessions(ctx: SeedContext, answers: list[dict[str, Any]]) -> dict[tuple[str, str], str]:
    """One finished session per (candidate, role), spanning its answers' submit times."""
    times: dict[tuple[str, str], list[datetime]] = defaultdict(list)
    for answer in answers:
        times[(answer["candidate_id"], answer["role_id"])].append(answer["submitted"])
    sessions = await Upserter.load(ctx.session, AnswerSession)
    ids: dict[tuple[str, str], str] = {}
    for (candidate_id, role_id), stamps in times.items():
        session_id = f"SES-{candidate_id}-{role_id}"
        values = {"candidate_id": candidate_id, "role_id": role_id,
                  "open_at": min(stamps), "submitted_at": max(stamps)}
        sessions.put(session_id, values)
        ids[(candidate_id, role_id)] = session_id
    await ctx.session.flush()
    return ids


async def seed_answers(ctx: SeedContext, raw_answers: list[dict[str, Any]], answers_dir: Path,
                       audio_dir: Path) -> None:
    valid: list[dict[str, Any]] = []
    for raw in raw_answers:
        try:
            valid.append(_validate(ctx, raw, answers_dir))
        except (KeyError, ValueError) as exc:
            ctx.report.reject(SOURCE, str(raw.get("answer_id")), str(exc))
    session_ids = await _seed_sessions(ctx, valid)
    states = assign_submission_states(valid)
    rows = await Upserter.load(ctx.session, Answer)
    for answer in valid:
        audio_hash = _copy_audio(answers_dir, audio_dir, answer["audio_file"]) if answer.get("audio_file") else None
        session_id = session_ids[(answer["candidate_id"], answer["role_id"])]
        values = _answer_values(answer, session_id, audio_hash)
        rows.put(answer["answer_id"], values | {"submission_state": states[answer["answer_id"]]})
        ctx.report.imported(SOURCE)
    await ctx.session.flush()


async def seed_scoring_jobs(ctx: SeedContext, answer_ids: list[str]) -> None:
    """One needs_a_person job per counted imported answer that has no job yet (idempotent)."""
    has_job = set((await ctx.session.scalars(select(ScoringJob.answer_id).where(
        ScoringJob.answer_id.in_(answer_ids), ScoringJob.prompt_version == PROMPT_VERSION))).all())
    answers = (await ctx.session.scalars(select(Answer).where(
        Answer.id.in_(answer_ids), Answer.submission_state == SubmissionState.COUNTED))).all()
    for answer in answers:
        if answer.id in has_job:
            continue
        reason = IMPORTED if scored_text(answer) else no_text_reason(answer)
        ctx.session.add(ScoringJob(answer_id=answer.id, content_hash=job_content_key(answer),
                                   prompt_version=PROMPT_VERSION, status=JobStatus.NEEDS_A_PERSON,
                                   attempts=0, last_error=reason))
        ctx.report.imported(JOBS_SOURCE)
    await ctx.session.flush()
