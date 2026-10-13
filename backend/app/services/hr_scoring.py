"""HR scoring: every score is kept as history; the latest one is the answer's current score."""

import logging

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import Conflict, InvalidInput
from app.models import HrScoreEvent, User
from app.models.enums import SubmissionState
from app.services.hr_review import HrReviewService

logger = logging.getLogger(__name__)

SCORE_RANGE = range(1, 5)


class HrScoringService:
    def __init__(self, db: AsyncSession, review: HrReviewService, settings: Settings) -> None:
        self.db = db
        self.review = review
        self.settings = settings

    def _clean_reason(self, reason: str) -> str:
        cleaned = reason.strip()
        if not cleaned:
            raise InvalidInput("Give a reason for the score")
        if len(cleaned) > self.settings.max_score_reason_chars:
            raise InvalidInput(f"The reason is longer than {self.settings.max_score_reason_chars} characters")
        return cleaned

    async def score(self, scorer: User, answer_id: str, score: int, reason: str) -> HrScoreEvent:
        """Record a score. Any HR user may rescore; the latest score wins, older ones stay as history."""
        if score not in SCORE_RANGE:
            raise InvalidInput("Score must be between 1 and 4")
        cleaned = self._clean_reason(reason)
        answer = await self.review.get_answer(answer_id)
        if answer.submission_state is not SubmissionState.COUNTED:
            raise Conflict("This answer was replaced by a newer submission; score the current one")
        event = HrScoreEvent(answer_id=answer.id, hr_user_id=scorer.id, score=score, reason=cleaned)
        self.db.add(event)
        answer.score, answer.reason, answer.grading_hr_user_id = score, cleaned, scorer.id
        await self.db.commit()
        logger.info("HR score answer_id=%s scorer=%s score=%d", answer.id, scorer.id, score)
        return event
