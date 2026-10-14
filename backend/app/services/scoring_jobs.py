"""Scoring jobs: one per (answer content, prompt version). The scoring_jobs table is the source of
truth; Redis (arq) only delivers job ids to the worker, so a lost message is re-sent by the sweep."""

import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Protocol

from arq.connections import ArqRedis
from redis.exceptions import RedisError
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import Conflict, InvalidInput, NotFound
from app.core.queue import get_arq_pool
from app.core.security import content_hash
from app.models import Answer, Candidate, LlmScore, ScoringJob
from app.models.enums import AnswerType, JobStatus, SubmissionState
from app.scorer.prompt import PROMPT_VERSION

logger = logging.getLogger(__name__)

SCORE_TASK = "score_answer"
MAX_PAGE_SIZE = 10
NO_TRANSCRIPT = "Audio answer with no transcript: listen to the recording and add a transcript, or score it yourself"
EMPTY_ANSWER = "The answer is empty: there is nothing for the AI to score"
IMPORTED = "Imported from the data pack: AI scoring runs only for new answers, so a person scores this one"


class JobQueue(Protocol):
    async def enqueue(self, job_id: str, key: str, defer_seconds: float = 0) -> None: ...


class ArqJobQueue:
    def __init__(self, pool: Callable[[], Awaitable[ArqRedis]] = get_arq_pool) -> None:
        self._pool = pool

    async def enqueue(self, job_id: str, key: str, defer_seconds: float = 0) -> None:
        # The key makes re-sends of an unchanged job a no-op in arq (no duplicate runs).
        await (await self._pool()).enqueue_job(SCORE_TASK, job_id, _job_id=key, _defer_by=defer_seconds or None)


@dataclass(frozen=True)
class JobEntry:
    job: ScoringJob
    candidate_name: str
    question_id: str
    role_name: str | None
    can_retry: bool


@dataclass(frozen=True)
class JobPage:
    entries: list[JobEntry]
    total: int  # all jobs matching the filter, across pages
    page: int
    page_size: int


def scored_text(answer: Answer) -> str | None:
    """The text the model would score, or None when there is nothing to score."""
    text = (answer.transcript or "").strip()
    return text or None


def job_content_key(answer: Answer) -> str:
    """What a job is unique on (with the prompt version): the scored text, or the audio itself."""
    text = scored_text(answer)
    return content_hash(text) if text else (answer.content_hash or content_hash(""))


def no_text_reason(answer: Answer) -> str:
    return NO_TRANSCRIPT if answer.answer_type is AnswerType.AUDIO else EMPTY_ANSWER


def retry_block(job: ScoringJob, answer: Answer | None, has_suggestion: bool) -> str | None:
    """Why HR cannot (re)run the AI on this job, or None if they can.

    Allowed: a failed job, or a needs_a_person job the AI never ran on (e.g. an imported answer).
    Refused: a job the AI already judged (an injection flag would just come back), and anything
    with no current text to score.
    """
    if job.status is JobStatus.NEEDS_A_PERSON and has_suggestion:
        return "The AI already scored this answer and flagged it for a person"
    if job.status not in (JobStatus.FAILED, JobStatus.NEEDS_A_PERSON):
        return f"Only failed jobs, or jobs waiting for a person, can be retried (this one is {job.status.value})"
    if answer is None or answer.submission_state is not SubmissionState.COUNTED:
        return "This answer was replaced by a newer submission; its own job is the one that counts"
    text = scored_text(answer)
    if text is None:
        return no_text_reason(answer)
    if content_hash(text) != job.content_hash:
        return "The answer changed after this job was created; a newer job covers it"
    return None


def dispatch_key(job: ScoringJob) -> str:
    return f"score:{job.id}:{job.updated_at.timestamp():.6f}"


class ScoringJobService:
    def __init__(self, db: AsyncSession, queue: JobQueue, settings: Settings) -> None:
        self.db = db
        self.queue = queue
        self.settings = settings

    async def create_for(self, answer: Answer) -> ScoringJob:
        """Job for the answer's current content (idempotent; the caller commits, then dispatches)."""
        key = job_content_key(answer)
        existing = await self.db.scalar(select(ScoringJob).where(
            ScoringJob.answer_id == answer.id, ScoringJob.content_hash == key,
            ScoringJob.prompt_version == PROMPT_VERSION))
        if existing is not None:
            return existing
        job = ScoringJob(answer_id=answer.id, content_hash=key, prompt_version=PROMPT_VERSION,
                         status=JobStatus.QUEUED, attempts=0)
        if scored_text(answer) is None:  # never ask the model to score nothing: a person decides
            job.status = JobStatus.NEEDS_A_PERSON
            job.last_error = no_text_reason(answer)
            job.finished_at = datetime.now(UTC)
        self.db.add(job)
        await self.db.flush()
        return job

    async def dispatch(self, job: ScoringJob, defer_seconds: float = 0) -> None:
        """Send a committed, queued job to the worker. If Redis is down the job stays queued."""
        if job.status is not JobStatus.QUEUED:
            return
        await self.db.refresh(job, ["updated_at"])
        try:
            await self.queue.enqueue(job.id, dispatch_key(job), defer_seconds)
        except (RedisError, OSError, TimeoutError) as exc:
            logger.warning("Could not enqueue job_id=%s (%s); the sweep will retry", job.id, type(exc).__name__)

    async def retry(self, job_id: str) -> JobEntry:
        """HR "Retry": queue the AI for this job with a fresh set of attempts (rules: retry_block)."""
        job = await self.db.get(ScoringJob, job_id)
        if job is None:
            raise NotFound("Scoring job not found")
        answer = await self.db.get(Answer, job.answer_id)
        blocked = retry_block(job, answer, await self._has_suggestion(job.id))
        if blocked:
            raise Conflict(blocked)
        job.status, job.attempts, job.last_error = JobStatus.QUEUED, 0, None
        job.started_at = job.finished_at = None
        await self.db.commit()
        await self.dispatch(job)
        logger.info("Scoring job retried job_id=%s", job.id)
        return await self._entry(job)

    async def list(self, status: JobStatus | None = None, page: int = 1, page_size: int = 10) -> JobPage:
        """One page of jobs, newest first (id breaks ties, so pages never overlap or skip rows)."""
        if page < 1 or not 1 <= page_size <= MAX_PAGE_SIZE:
            raise InvalidInput(f"page must be >= 1 and page_size between 1 and {MAX_PAGE_SIZE}")
        matching = select(ScoringJob.id)
        if status is not None:
            matching = matching.where(ScoringJob.status == status)
        total = int(await self.db.scalar(select(func.count()).select_from(matching.subquery())) or 0)
        query = (select(ScoringJob, Answer, Candidate.candidate_name)
                 .join(Answer, Answer.id == ScoringJob.answer_id)
                 .join(Candidate, Candidate.id == Answer.candidate_id)
                 .where(ScoringJob.id.in_(matching))
                 .order_by(ScoringJob.created_at.desc(), ScoringJob.id.desc())
                 .offset((page - 1) * page_size).limit(page_size))
        rows = (await self.db.execute(query)).all()
        judged = set((await self.db.scalars(select(LlmScore.job_id).where(
            LlmScore.job_id.in_([job.id for job, _, _ in rows])))).all()) if rows else set()
        entries = [JobEntry(job, name, answer.question_id, answer.role, retry_block(job, answer, job.id in judged) is None)
                   for job, answer, name in rows]
        return JobPage(entries, total, page, page_size)

    async def _has_suggestion(self, job_id: str) -> bool:
        return await self.db.scalar(select(LlmScore.id).where(LlmScore.job_id == job_id).limit(1)) is not None

    async def requeue_stale(self) -> int:
        """Re-send queued jobs nobody is working on (lost message, or a worker died mid-job)."""
        lease_expired = datetime.now(UTC) - timedelta(seconds=self.settings.scorer_lease_seconds)
        jobs = (await self.db.scalars(select(ScoringJob).where(
            ScoringJob.status == JobStatus.QUEUED,
            or_(ScoringJob.started_at.is_(None), ScoringJob.started_at < lease_expired)))).all()
        for job in jobs:
            await self.dispatch(job)
        return len(jobs)

    async def _entry(self, job: ScoringJob) -> JobEntry:
        answer = await self.db.get(Answer, job.answer_id)
        candidate = await self.db.get(Candidate, answer.candidate_id) if answer else None
        can_retry = retry_block(job, answer, await self._has_suggestion(job.id)) is None
        return JobEntry(job, candidate.candidate_name if candidate else "", answer.question_id if answer else "",
                        answer.role if answer else None, can_retry)
