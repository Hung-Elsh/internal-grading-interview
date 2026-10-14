"""HR read side: the role -> candidate -> answer tree and the answer detail view."""

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import Select, func, or_, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import InstrumentedAttribute

from app.core.errors import NotFound
from app.core.text import LIKE_ESCAPE, like_pattern
from app.models import (
    Answer,
    AnswerSession,
    Candidate,
    HrScoreEvent,
    LlmScore,
    PositionRole,
    Question,
    RoleQuestion,
    ScoringJob,
    User,
)
from app.models.enums import JobStatus, SubmissionState
from app.services.interview import InterviewService, SessionStatus
from app.services.scoring_jobs import retry_block


@dataclass(frozen=True)
class TreeAnswer:
    answer_id: str
    question_id: str
    position: int
    answer_type: str
    score: int | None  # HR score (the one that counts)
    suggested_score: int | None  # latest AI suggestion, if any
    job_status: JobStatus | None  # latest scoring job


@dataclass
class TreeCandidate:
    candidate_id: str
    candidate_name: str
    session_status: SessionStatus
    question_count: int
    answers: list[TreeAnswer] = field(default_factory=list)

    @property
    def scored_count(self) -> int:
        return sum(a.score is not None for a in self.answers)


@dataclass
class TreeRole:
    role_id: str
    role_name: str
    candidates: list[TreeCandidate] = field(default_factory=list)


@dataclass(frozen=True)
class TreeFilter:
    role_id: str | None = None
    search: str | None = None
    unscored_only: bool = False


@dataclass(frozen=True)
class ScoreEventView:
    event: HrScoreEvent
    scorer_name: str


@dataclass(frozen=True)
class AnswerDetail:
    answer: Answer
    question: Question
    position: int
    question_count: int
    role: PositionRole
    candidate: Candidate
    session_status: SessionStatus
    earlier_versions: list[Answer]
    suggestion: LlmScore | None
    job: ScoringJob | None
    score_history: list[ScoreEventView]
    job_can_retry: bool = False


class HrReviewService:
    def __init__(self, db: AsyncSession, interview: InterviewService) -> None:
        self.db = db
        self.interview = interview

    def _sessions_query(self, filters: TreeFilter) -> Select:
        stmt = (select(AnswerSession, Candidate, PositionRole)
                .join(Candidate, Candidate.id == AnswerSession.candidate_id)
                .join(PositionRole, PositionRole.id == AnswerSession.role_id)
                .order_by(PositionRole.role_name, Candidate.candidate_name))
        if filters.role_id:
            stmt = stmt.where(AnswerSession.role_id == filters.role_id)
        if filters.search:
            pattern = like_pattern(filters.search.strip())
            stmt = stmt.where(or_(Candidate.candidate_name.ilike(pattern, escape=LIKE_ESCAPE),
                                  Candidate.email.ilike(pattern, escape=LIKE_ESCAPE)))
        return stmt

    async def _question_counts(self) -> dict[str, int]:
        rows = await self.db.execute(select(RoleQuestion.role_id, func.count()).group_by(RoleQuestion.role_id))
        return dict(rows.all())

    async def _counted_answers(self, session_ids: list[str]) -> dict[str, list[TreeAnswer]]:
        rows = await self.db.execute(
            select(Answer, RoleQuestion.position)
            .join(RoleQuestion, (RoleQuestion.role_id == Answer.role_id) & (RoleQuestion.question_id == Answer.question_id))
            .where(Answer.answer_session_id.in_(session_ids), Answer.submission_state == SubmissionState.COUNTED)
            .order_by(RoleQuestion.position))
        rows = rows.all()
        ids = [answer.id for answer, _ in rows]
        jobs = await self._latest_by_answer(ScoringJob.status, ScoringJob, ids)
        suggestions = await self._latest_by_answer(LlmScore.score, LlmScore, ids)
        by_session: dict[str, list[TreeAnswer]] = defaultdict(list)
        for answer, position in rows:
            by_session[answer.answer_session_id].append(TreeAnswer(
                answer.id, answer.question_id, position, answer.answer_type, answer.score,
                suggestions.get(answer.id), jobs.get(answer.id)))
        return by_session

    async def _latest_by_answer(self, column: InstrumentedAttribute[Any], model: type[LlmScore] | type[ScoringJob],
                                answer_ids: list[str]) -> dict[str, Any]:
        """{answer_id: column value of the newest row} in one query (Postgres DISTINCT ON)."""
        if not answer_ids:
            return {}
        rows = await self.db.execute(
            select(model.answer_id, column).where(model.answer_id.in_(answer_ids))
            .order_by(model.answer_id, model.created_at.desc()).ext(distinct_on(model.answer_id)))
        return dict(rows.all())

    async def roles(self) -> list[PositionRole]:
        return list((await self.db.scalars(select(PositionRole).order_by(PositionRole.role_name))).all())

    async def tree(self, filters: TreeFilter) -> list[TreeRole]:
        sessions = (await self.db.execute(self._sessions_query(filters))).all()
        answers = await self._counted_answers([s.id for s, _, _ in sessions])
        totals = await self._question_counts()
        roles: dict[str, TreeRole] = {}
        for session, candidate, role in sessions:
            node = TreeCandidate(candidate.id, candidate.candidate_name, InterviewService.status_of(session),
                                 totals.get(role.id, 0), answers.get(session.id, []))
            if filters.unscored_only and node.scored_count == len(node.answers):
                continue
            roles.setdefault(role.id, TreeRole(role.id, role.role_name)).candidates.append(node)
        return list(roles.values())

    async def get_answer(self, answer_id: str) -> Answer:
        answer = await self.db.get(Answer, answer_id)
        if answer is None:
            raise NotFound("Answer not found")
        return answer

    async def detail(self, answer_id: str) -> AnswerDetail:
        answer = await self.get_answer(answer_id)
        stack = [q.id for q in await self.interview.question_stack(answer.role_id)]
        session = await self.db.get(AnswerSession, answer.answer_session_id)
        earlier = (await self.db.scalars(
            select(Answer).where(Answer.answer_session_id == answer.answer_session_id,
                                 Answer.question_id == answer.question_id, Answer.id != answer.id)
            .order_by(Answer.submitted_at.desc()))).all()
        suggestion = await self._latest(LlmScore, answer.id)
        job = await self._latest(ScoringJob, answer.id)
        return AnswerDetail(
            answer=answer,
            question=await self.db.get(Question, answer.question_id),
            position=stack.index(answer.question_id) + 1 if answer.question_id in stack else 0,
            question_count=len(stack), role=await self.db.get(PositionRole, answer.role_id),
            candidate=await self.db.get(Candidate, answer.candidate_id),
            session_status=InterviewService.status_of(session), earlier_versions=list(earlier),
            suggestion=suggestion, job=job, score_history=await self.score_history(answer.id),
            job_can_retry=job is not None and retry_block(
                job, answer, suggestion is not None and suggestion.job_id == job.id) is None,
        )

    async def _latest[T: (LlmScore, ScoringJob)](self, model: type[T], answer_id: str) -> T | None:
        return await self.db.scalar(select(model).where(model.answer_id == answer_id)
                                    .order_by(model.created_at.desc()).limit(1))

    async def score_history(self, answer_id: str) -> list[ScoreEventView]:
        rows = await self.db.execute(
            select(HrScoreEvent, User.user_name).join(User, User.id == HrScoreEvent.hr_user_id)
            .where(HrScoreEvent.answer_id == answer_id).order_by(HrScoreEvent.created_at.desc()))
        return [ScoreEventView(event, name) for event, name in rows.all()]
