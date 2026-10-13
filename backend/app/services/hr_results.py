"""HR result publishing: summary of HR scores per candidate/role and publishing the outcome."""

import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import Conflict, InvalidInput, NotFound
from app.models import Candidate, CandidateResult, PositionRole, User
from app.models.enums import ResultOutcome
from app.services.interview import InterviewService, SessionStatus
from app.services.mailer import MockMailer

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ResultSummary:
    candidate: Candidate
    role: PositionRole
    session_status: SessionStatus
    question_count: int
    answered_count: int
    scored_count: int
    average_score: Decimal | None
    suggested_outcome: ResultOutcome | None
    published: CandidateResult | None

    @property
    def ready_to_publish(self) -> bool:
        """Submitted, and every question has a counted answer with an HR score."""
        return (self.session_status == "submitted" and self.question_count > 0
                and self.scored_count == self.question_count)


class ResultPublishingService:
    def __init__(self, db: AsyncSession, interview: InterviewService, mailer: MockMailer,
                 settings: Settings) -> None:
        self.db = db
        self.interview = interview
        self.mailer = mailer
        self.settings = settings

    async def summary(self, candidate_id: str, role_id: str) -> ResultSummary:
        candidate = await self.db.get(Candidate, candidate_id)
        role = await self.db.get(PositionRole, role_id)
        if candidate is None or role is None:
            raise NotFound("Candidate or role not found")
        session = await self.interview.find_session(candidate, role.id)
        answers = await self.interview.counted_answers(session.id) if session else {}
        scores = [a.score for a in answers.values() if a.score is not None]
        average = (Decimal(sum(scores)) / len(scores)).quantize(Decimal("0.01"), ROUND_HALF_UP) if scores else None
        suggested = None
        if average is not None:
            passed = average >= Decimal(str(self.settings.pass_mark))
            suggested = ResultOutcome.ADVANCED if passed else ResultOutcome.REJECTED
        published = await self.db.scalar(select(CandidateResult).where(
            CandidateResult.candidate_id == candidate.id, CandidateResult.role_id == role.id))
        return ResultSummary(candidate, role, self.interview.status_of(session),
                             len(await self.interview.question_stack(role.id)), len(answers), len(scores),
                             average, suggested, published)

    async def publish(self, publisher: User, candidate_id: str, role_id: str, outcome: ResultOutcome,
                      reason: str) -> ResultSummary:
        """HR decides the outcome (the suggestion is advisory). Republishing replaces the result."""
        cleaned = reason.strip()
        if not cleaned:
            raise InvalidInput("Give the candidate a reason for the result")
        if len(cleaned) > self.settings.max_score_reason_chars:
            raise InvalidInput(f"The reason is longer than {self.settings.max_score_reason_chars} characters")
        summary = await self.summary(candidate_id, role_id)
        if not summary.ready_to_publish:
            raise Conflict("Publish only after the interview is submitted and every answer has an HR score")
        result = summary.published or CandidateResult(candidate_id=summary.candidate.id, role_id=summary.role.id)
        result.outcome, result.reason, result.average_score = outcome, cleaned, summary.average_score
        result.published_by, result.published_at = publisher.id, datetime.now(UTC)
        self.db.add(result)
        await self.mailer.send(summary.candidate, f"Your {summary.role.role_name} interview result is ready",
                               "HR has reviewed your answers. Open your interview link to see the result.")
        await self.db.commit()
        logger.info("Result published candidate_id=%s role_id=%s by=%s", summary.candidate.id, summary.role.id,
                    publisher.id)
        return await self.summary(candidate_id, role_id)
