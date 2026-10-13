"""Candidate-facing view of the result HR published for an interview."""

from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import NotFound
from app.models import Candidate, CandidateResult, PositionRole
from app.models.enums import ResultOutcome
from app.services.interview import InterviewService, SessionStatus


@dataclass(frozen=True)
class ResultView:
    role_id: str
    role_name: str
    session_status: SessionStatus
    status: Literal["pending", "published"]
    outcome: ResultOutcome | None = None
    reason: str | None = None
    published_at: datetime | None = None


class CandidateResultService:
    def __init__(self, db: AsyncSession, interview: InterviewService) -> None:
        self.db = db
        self.interview = interview

    async def get(self, candidate: Candidate, role_id: str) -> ResultView:
        role = await self.db.get(PositionRole, role_id)
        if role is None:
            raise NotFound("Unknown role")
        session = await self.interview.find_session(candidate, role.id)
        session_status = self.interview.status_of(session)
        result = await self.db.scalar(select(CandidateResult).where(
            CandidateResult.candidate_id == candidate.id, CandidateResult.role_id == role.id))
        if result is None:
            return ResultView(role.id, role.role_name, session_status, "pending")
        return ResultView(role.id, role.role_name, session_status, "published",
                          result.outcome, result.reason, result.published_at)
