"""HR transcripts for audio answers: the typed text is what the AI scores (a new job is queued)."""

import logging

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import Conflict, InvalidInput
from app.models import ScoringJob, User
from app.models.enums import AnswerType, SubmissionState, TranscriptSource
from app.services.hr_review import HrReviewService
from app.services.scoring_jobs import ScoringJobService

logger = logging.getLogger(__name__)


class HrTranscriptService:
    def __init__(self, db: AsyncSession, review: HrReviewService, jobs: ScoringJobService,
                 settings: Settings) -> None:
        self.db = db
        self.review = review
        self.jobs = jobs
        self.settings = settings

    def _clean(self, transcript: str) -> str:
        cleaned = transcript.strip()
        if not cleaned:
            raise InvalidInput("The transcript is empty")
        if len(cleaned) > self.settings.max_text_answer_chars:
            raise InvalidInput(f"The transcript is longer than {self.settings.max_text_answer_chars} characters")
        return cleaned

    async def save(self, editor: User, answer_id: str, transcript: str) -> ScoringJob:
        """Store the transcript and queue scoring for it. Saving the same text again re-uses its job."""
        cleaned = self._clean(transcript)
        answer = await self.review.get_answer(answer_id)
        if answer.answer_type is not AnswerType.AUDIO:
            raise Conflict("Only audio answers take a transcript; text answers are scored as the candidate wrote them")
        if answer.submission_state is not SubmissionState.COUNTED:
            raise Conflict("This answer was replaced by a newer submission; transcribe the current one")
        answer.transcript, answer.transcript_source = cleaned, TranscriptSource.HR
        try:
            job = await self.jobs.create_for(answer)
            await self.db.commit()
        except IntegrityError as exc:  # a concurrent save of the same text created the job first
            await self.db.rollback()
            raise Conflict("Another save for this transcript is in progress; reload and retry") from exc
        await self.jobs.dispatch(job)
        logger.info("HR transcript saved answer_id=%s editor=%s job_id=%s", answer.id, editor.id, job.id)
        return job
