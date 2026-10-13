"""Candidate interview flow: roles, answer sessions, one-question-at-a-time navigation."""

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import Conflict, NotFound
from app.models import Answer, AnswerSession, Candidate, PositionRole, Question, RoleQuestion
from app.models.enums import SubmissionState
from app.services.mailer import MockMailer

SessionStatus = Literal["not_started", "in_progress", "submitted"]


@dataclass(frozen=True)
class SessionView:
    role_id: str
    role_name: str
    status: SessionStatus
    question_count: int
    answered_count: int

    @property
    def next_index(self) -> int:
        return min(self.answered_count + 1, max(self.question_count, 1))


@dataclass(frozen=True)
class QuestionView:
    role_id: str
    index: int
    total: int
    question: Question
    answer: Answer | None
    session_status: SessionStatus


class InterviewService:
    def __init__(self, db: AsyncSession, mailer: MockMailer) -> None:
        self.db = db
        self.mailer = mailer

    @staticmethod
    def status_of(session: AnswerSession | None) -> SessionStatus:
        if session is None:
            return "not_started"
        return "submitted" if session.submitted_at else "in_progress"

    # ---- queries ----
    async def question_stack(self, role_id: str) -> list[Question]:
        rows = await self.db.scalars(
            select(Question).join(RoleQuestion, RoleQuestion.question_id == Question.id)
            .where(RoleQuestion.role_id == role_id).order_by(RoleQuestion.position)
        )
        return list(rows.all())

    async def find_session(self, candidate: Candidate, role_id: str) -> AnswerSession | None:
        return await self.db.scalar(select(AnswerSession).where(
            AnswerSession.candidate_id == candidate.id, AnswerSession.role_id == role_id))

    async def counted_answers(self, session_id: str) -> dict[str, Answer]:
        rows = await self.db.scalars(select(Answer).where(
            Answer.answer_session_id == session_id, Answer.submission_state == SubmissionState.COUNTED))
        return {answer.question_id: answer for answer in rows.all()}

    async def answered_count(self, session_id: str) -> int:
        """Questions with a counted answer (shown as progress on the pre-interview page)."""
        count = await self.db.scalar(select(func.count()).select_from(Answer).where(
            Answer.answer_session_id == session_id, Answer.submission_state == SubmissionState.COUNTED))
        return int(count or 0)

    async def _role(self, role_id: str) -> PositionRole:
        role = await self.db.get(PositionRole, role_id)
        if role is None:
            raise NotFound("Unknown role")
        return role

    async def _view(self, role: PositionRole, session: AnswerSession | None) -> SessionView:
        total = len(await self.question_stack(role.id))
        if session is None:
            return SessionView(role.id, role.role_name, "not_started", total, 0)
        answered = await self.answered_count(session.id)
        return SessionView(role.id, role.role_name, self.status_of(session), total, answered)

    async def list_roles(self, candidate: Candidate) -> list[SessionView]:
        roles = (await self.db.scalars(select(PositionRole).order_by(PositionRole.role_name))).all()
        return [await self._view(role, await self.find_session(candidate, role.id)) for role in roles]

    # ---- commands ----
    async def start_session(self, candidate: Candidate, role_id: str) -> SessionView:
        """Start, or resume the existing session for (candidate, role). Safe to repeat."""
        role = await self._role(role_id)
        session = await self.find_session(candidate, role.id)
        if session is None:
            session = AnswerSession(candidate_id=candidate.id, role_id=role.id, open_at=datetime.now(UTC))
            self.db.add(session)
            await self.db.commit()
        return await self._view(role, session)

    async def require_session(self, candidate: Candidate, role_id: str, *, open_only: bool) -> AnswerSession:
        session = await self.find_session(candidate, role_id)
        if session is None:
            raise Conflict("Start the interview for this role first")
        if open_only and session.submitted_at is not None:
            raise Conflict("This interview was already submitted")
        return session

    async def get_question(self, candidate: Candidate, role_id: str, index: int) -> QuestionView:
        role = await self._role(role_id)
        session = await self.require_session(candidate, role.id, open_only=False)
        stack = await self.question_stack(role.id)
        if not 1 <= index <= len(stack):
            raise NotFound(f"Question {index} does not exist for this role")
        question = stack[index - 1]
        answer = (await self.counted_answers(session.id)).get(question.id)
        view = await self._view(role, session)
        return QuestionView(role.id, index, len(stack), question, answer, view.status)

    async def finish_session(self, candidate: Candidate, role_id: str) -> SessionView:
        role = await self._role(role_id)
        session = await self.require_session(candidate, role.id, open_only=False)
        if session.submitted_at is None:
            stack = await self.question_stack(role.id)
            answered = await self.counted_answers(session.id)
            missing = [i for i, q in enumerate(stack, start=1) if q.id not in answered]
            if missing:
                raise Conflict(f"Answer every question before submitting (missing: {missing})")
            session.submitted_at = datetime.now(UTC)
            await self.mailer.send(candidate, f"Your {role.role_name} interview was submitted",
                                   f"We received all {len(stack)} answers. HR will review them and "
                                   "you will be notified when the result is available.")
            await self.db.commit()
        return await self._view(role, session)
