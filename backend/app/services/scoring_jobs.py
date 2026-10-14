"""Scoring jobs: one per (answer content, prompt version). The scoring_jobs table is the source of
truth; Redis (arq) only delivers job ids to the worker, so a lost message is re-sent by the sweep."""

import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Protocol

from arq.connections import ArqRedis
from redis.exceptions import RedisError
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import Conflict, NotFound
from app.core.queue import get_arq_pool
from app.core.security import content_hash
from app.models import Answer, Candidate, ScoringJob
from app.models.enums import AnswerType, JobStatus, SubmissionState
from app.scorer.prompt import PROMPT_VERSION

logger = logging.getLogger(__name__)

SCORE_TASK = "score_answer"
NO_TRANSCRIPT = "Audio answer with no transcript: listen to the recording and add a transcript, or score it yourself"
EMPTY_ANSWER = "The answer is empty: there is nothing for the AI to score"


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


def scored_text(answer: Answer) -> str | None:
    """The text the model would score, or None when there is nothing to score."""
    text = (answer.transcript or "").strip()
    return text or None


def dispatch_key(job: ScoringJob) -> str:
    return f"score:{job.id}:{job.updated_at.timestamp():.6f}"


class ScoringJobService:
    def __init__(self, db: AsyncSession, queue: JobQueue, settings: Settings) -> None:
        self.db = db
        self.queue = queue
        self.settings = settings

    async def create_for(self, answer: Answer) -> ScoringJob:
        """Job for the answer's current content (idempotent; the caller commits, then dispatches)."""
        text = scored_text(answer)
        key = content_hash(text) if text else (answer.content_hash or content_hash(""))
        existing = await self.db.scalar(select(ScoringJob).where(
            ScoringJob.answer_id == answer.id, ScoringJob.content_hash == key,
            ScoringJob.prompt_version == PROMPT_VERSION))
        if existing is not None:
            return existing
        job = ScoringJob(answer_id=answer.id, content_hash=key, prompt_version=PROMPT_VERSION,
                         status=JobStatus.QUEUED, attempts=0)
        if text is None:  # never ask the model to score nothing: a person decides
            job.status = JobStatus.NEEDS_A_PERSON
            job.last_error = NO_TRANSCRIPT if answer.answer_type is AnswerType.AUDIO else EMPTY_ANSWER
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
        """HR "Retry": a failed job gets a fresh set of attempts. Only failed jobs can be retried."""
        job = await self.db.get(ScoringJob, job_id)
        if job is None:
            raise NotFound("Scoring job not found")
        if job.status is not JobStatus.FAILED:
            raise Conflict(f"Only failed jobs can be retried (this one is {job.status.value})")
        answer = await self.db.get(Answer, job.answer_id)
        if answer is None or answer.submission_state is not SubmissionState.COUNTED:
            raise Conflict("This answer was replaced by a newer submission; its own job is the one that counts")
        text = scored_text(answer)
        if text is None or content_hash(text) != job.content_hash:
            raise Conflict("The answer changed after this job was created; a newer job covers it")
        job.status, job.attempts, job.last_error = JobStatus.QUEUED, 0, None
        job.started_at = job.finished_at = None
        await self.db.commit()
        await self.dispatch(job)
        logger.info("Scoring job retried job_id=%s", job.id)
        return await self._entry(job)

    async def list(self, status: JobStatus | None = None, limit: int = 500) -> list[JobEntry]:
        query = (select(ScoringJob, Candidate.candidate_name, Answer.question_id, Answer.role)
                 .join(Answer, Answer.id == ScoringJob.answer_id)
                 .join(Candidate, Candidate.id == Answer.candidate_id)
                 .order_by(ScoringJob.created_at.desc()).limit(limit))
        if status is not None:
            query = query.where(ScoringJob.status == status)
        return [JobEntry(*row) for row in (await self.db.execute(query)).all()]

    async def enqueue_missing(self) -> dict[JobStatus, int]:
        """Create jobs for counted answers that have none under the current prompt (e.g. seeded data)."""
        has_job = select(ScoringJob.id).where(ScoringJob.answer_id == Answer.id,
                                              ScoringJob.prompt_version == PROMPT_VERSION).exists()
        answers = (await self.db.scalars(select(Answer).where(
            Answer.submission_state == SubmissionState.COUNTED, ~has_job).order_by(Answer.id))).all()
        jobs = [await self.create_for(answer) for answer in answers]
        await self.db.commit()
        for job in jobs:
            await self.dispatch(job)
        counts: dict[JobStatus, int] = {}
        for job in jobs:
            counts[job.status] = counts.get(job.status, 0) + 1
        return counts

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
        return JobEntry(job, candidate.candidate_name if candidate else "", answer.question_id if answer else "",
                        answer.role if answer else None)
