"""Runs one scoring job (worker side). State machine:

    queued -> scored           checked suggestion stored
    queued -> needs_a_person   nothing to score, or possible prompt injection (suggestion kept)
    queued -> queued           transient API error, retried with backoff while attempts remain
    queued -> failed           out of attempts, API rejected the request, refusal, or bad output twice

A failed job never has a suggestion: there is no default score.
"""

import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import or_, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.security import content_hash
from app.models import Answer, LlmScore, Question, ScoringJob
from app.models.enums import AnswerType, JobStatus, SubmissionState
from app.scorer.claude import Scorer, ScorerError, ScoreResult, ScoringRequest, TransientScorerError
from app.services.scoring_jobs import EMPTY_ANSWER, NO_TRANSCRIPT, ScoringJobService, scored_text

logger = logging.getLogger(__name__)

SUPERSEDED = "The answer was replaced by a newer submission before it was scored"
CONTENT_CHANGED = "The answer's text changed after this job was created; a newer job covers it"
INJECTION = "Possible prompt injection in the answer: a person must review it (the AI suggestion is kept)"


class ScoringRunner:
    def __init__(self, db: AsyncSession, jobs: ScoringJobService, scorer: Scorer, settings: Settings) -> None:
        self.db = db
        self.jobs = jobs
        self.scorer = scorer
        self.settings = settings

    async def run(self, job_id: str) -> JobStatus | None:
        """Process the job if it is still queued and unclaimed; return its new status (None = skipped)."""
        job = await self._claim(job_id)
        if job is None:
            logger.info("Job skipped (not queued, or another worker has it) job_id=%s", job_id)
            return None
        answer = await self.db.get(Answer, job.answer_id)
        text = scored_text(answer) if answer else None
        if answer is None or answer.submission_state is not SubmissionState.COUNTED:
            return await self._finish(job, JobStatus.FAILED, SUPERSEDED)
        if text is None:
            return await self._finish(job, JobStatus.NEEDS_A_PERSON, NO_TRANSCRIPT if answer.answer_type is AnswerType.AUDIO else EMPTY_ANSWER)
        if content_hash(text) != job.content_hash:
            return await self._finish(job, JobStatus.FAILED, CONTENT_CHANGED)
        question = await self.db.get(Question, answer.question_id)
        try:
            result = await self.scorer.score(ScoringRequest(question.question_text, question.rubric, text))
        except TransientScorerError as exc:
            return await self._retry_or_fail(job, str(exc), exc.retry_after)
        except ScorerError as exc:
            return await self._finish(job, JobStatus.FAILED, str(exc))
        return await self._store(job, answer, result)

    async def _claim(self, job_id: str) -> ScoringJob | None:
        """Atomically take the job: only one worker can move it from unclaimed to claimed."""
        lease_expired = datetime.now(UTC) - timedelta(seconds=self.settings.scorer_lease_seconds)
        job = await self.db.scalar(
            update(ScoringJob)
            .where(ScoringJob.id == job_id, ScoringJob.status == JobStatus.QUEUED,
                   or_(ScoringJob.started_at.is_(None), ScoringJob.started_at < lease_expired))
            .values(attempts=ScoringJob.attempts + 1, started_at=datetime.now(UTC), finished_at=None)
            .returning(ScoringJob),
            execution_options={"populate_existing": True})
        await self.db.commit()
        return job

    async def _retry_or_fail(self, job: ScoringJob, message: str, retry_after: float | None) -> JobStatus:
        if job.attempts >= self.settings.scorer_max_attempts:
            return await self._finish(job, JobStatus.FAILED, f"{message} (gave up after {job.attempts} attempts)")
        delay = retry_after or self.settings.scorer_retry_base_seconds * 2 ** (job.attempts - 1)
        job.started_at, job.last_error = None, f"{message}; retrying (attempt {job.attempts} failed)"
        await self.db.commit()
        await self.jobs.dispatch(job, defer_seconds=delay)
        logger.warning("Scoring job will retry job_id=%s in %.0fs: %s", job.id, delay, message)
        return JobStatus.QUEUED

    async def _store(self, job: ScoringJob, answer: Answer, result: ScoreResult) -> JobStatus:
        output = result.output
        self.db.add(LlmScore(
            job_id=job.id, answer_id=answer.id, score=output.score,
            level_reasons=[r.model_dump() for r in sorted(output.level_reasons, key=lambda r: r.level)],
            reason=output.reason, injection_suspected=result.injection_suspected, model=result.model,
            prompt_version=job.prompt_version, raw_response=result.raw))
        if result.injection_suspected:
            return await self._finish(job, JobStatus.NEEDS_A_PERSON, INJECTION)
        return await self._finish(job, JobStatus.SCORED, None)

    async def _finish(self, job: ScoringJob, status: JobStatus, message: str | None) -> JobStatus:
        job.status, job.last_error, job.finished_at = status, message, datetime.now(UTC)
        await self.db.commit()
        logger.info("Scoring job finished job_id=%s status=%s attempts=%d", job.id, status.value, job.attempts)
        return status
