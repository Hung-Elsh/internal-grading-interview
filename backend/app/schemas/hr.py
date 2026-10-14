"""HR request/response bodies."""

from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any

from pydantic import BaseModel, Field

from app.models import Answer, CandidateResult, LlmScore, ScoringJob
from app.models.enums import AnswerType, JobStatus, ResultOutcome, SubmissionState
from app.schemas.types import NoNul
from app.services.candidate_links import CandidateEntry, IssuedLink, LinkStatus
from app.services.hr_results import ResultSummary
from app.services.hr_review import AnswerDetail, ScoreEventView, TreeRole
from app.services.interview import SessionStatus
from app.services.scoring_jobs import JobEntry, JobPage

Reason = Annotated[str, Field(min_length=1, max_length=2000), NoNul]


# ---------------- tree ----------------

class RoleOut(BaseModel):
    role_id: str
    role_name: str


class TreeAnswerOut(BaseModel):
    answer_id: str
    question_id: str
    position: int
    answer_type: AnswerType
    score: int | None
    suggested_score: int | None
    job_status: JobStatus | None


class TreeCandidateOut(BaseModel):
    candidate_id: str
    candidate_name: str
    session_status: SessionStatus
    question_count: int
    scored_count: int
    answers: list[TreeAnswerOut]


class TreeRoleOut(BaseModel):
    role_id: str
    role_name: str
    candidates: list[TreeCandidateOut]

    @classmethod
    def of(cls, role: TreeRole) -> "TreeRoleOut":
        return cls(role_id=role.role_id, role_name=role.role_name, candidates=[
            TreeCandidateOut(candidate_id=c.candidate_id, candidate_name=c.candidate_name,
                             session_status=c.session_status, question_count=c.question_count,
                             scored_count=c.scored_count,
                             answers=[TreeAnswerOut(**vars(a)) for a in c.answers])
            for c in role.candidates])


# ---------------- answer detail ----------------

class AnswerVersionOut(BaseModel):
    id: str
    answer_type: AnswerType
    text: str | None
    has_audio: bool
    submitted_at: datetime
    submission_state: SubmissionState

    @classmethod
    def of(cls, answer: Answer) -> "AnswerVersionOut":
        return cls(id=answer.id, answer_type=answer.answer_type, text=answer.transcript,
                   has_audio=answer.audio_path is not None, submitted_at=answer.submitted_at,
                   submission_state=answer.submission_state)


class SuggestionOut(BaseModel):
    score: int
    reason: str
    level_reasons: list[Any]
    injection_suspected: bool
    model: str
    created_at: datetime

    @classmethod
    def of(cls, s: LlmScore) -> "SuggestionOut":
        return cls(score=s.score, reason=s.reason, level_reasons=s.level_reasons,
                   injection_suspected=s.injection_suspected, model=s.model, created_at=s.created_at)


class JobOut(BaseModel):
    id: str
    status: JobStatus
    attempts: int
    last_error: str | None
    can_retry: bool  # decided by the server (ScoringJobService.retry rules), never by the browser

    @classmethod
    def of(cls, job: ScoringJob, can_retry: bool) -> "JobOut":
        return cls(id=job.id, status=job.status, attempts=job.attempts, last_error=job.last_error,
                   can_retry=can_retry)


class ScoreEventOut(BaseModel):
    score: int
    reason: str
    scorer: str
    created_at: datetime

    @classmethod
    def of(cls, view: ScoreEventView) -> "ScoreEventOut":
        return cls(score=view.event.score, reason=view.event.reason, scorer=view.scorer_name,
                   created_at=view.event.created_at)


class AnswerDetailOut(BaseModel):
    answer: AnswerVersionOut
    duration_seconds: int | None
    question: dict[str, Any]  # id, text, rubric
    position: int
    question_count: int
    role: dict[str, str]
    candidate: dict[str, str]
    session_status: SessionStatus
    earlier_versions: list[AnswerVersionOut]
    suggestion: SuggestionOut | None
    job: JobOut | None
    current_score: int | None
    current_reason: str | None
    score_history: list[ScoreEventOut]

    @classmethod
    def of(cls, d: AnswerDetail) -> "AnswerDetailOut":
        return cls(
            answer=AnswerVersionOut.of(d.answer), duration_seconds=d.answer.duration_seconds,
            question={"id": d.question.id, "text": d.question.question_text, "rubric": d.question.rubric},
            position=d.position, question_count=d.question_count,
            role={"id": d.role.id, "name": d.role.role_name},
            candidate={"id": d.candidate.id, "name": d.candidate.candidate_name, "email": d.candidate.email},
            session_status=d.session_status,
            earlier_versions=[AnswerVersionOut.of(a) for a in d.earlier_versions],
            suggestion=SuggestionOut.of(d.suggestion) if d.suggestion else None,
            job=JobOut.of(d.job, d.job_can_retry) if d.job else None,
            current_score=d.answer.score, current_reason=d.answer.reason,
            score_history=[ScoreEventOut.of(e) for e in d.score_history],
        )


class ScoreRequest(BaseModel):
    score: Annotated[int, Field(ge=1, le=4)]
    reason: Reason


class TranscriptRequest(BaseModel):
    transcript: Annotated[str, Field(min_length=1, max_length=10_000), NoNul]


# ---------------- scoring jobs ----------------

class JobEntryOut(BaseModel):
    id: str
    answer_id: str
    candidate_name: str
    role: str | None
    question_id: str
    status: JobStatus
    attempts: int
    last_error: str | None
    prompt_version: str
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    can_retry: bool

    @classmethod
    def of(cls, e: JobEntry) -> "JobEntryOut":
        j = e.job
        return cls(id=j.id, answer_id=j.answer_id, candidate_name=e.candidate_name, role=e.role_name,
                   question_id=e.question_id, status=j.status, attempts=j.attempts, last_error=j.last_error,
                   prompt_version=j.prompt_version, created_at=j.created_at, started_at=j.started_at,
                   finished_at=j.finished_at, can_retry=e.can_retry)


class JobPageOut(BaseModel):
    items: list[JobEntryOut]
    total: int
    page: int
    page_size: int

    @classmethod
    def of(cls, p: JobPage) -> "JobPageOut":
        return cls(items=[JobEntryOut.of(e) for e in p.entries], total=p.total, page=p.page, page_size=p.page_size)


# ---------------- candidates, links, results ----------------

class CandidateEntryOut(BaseModel):
    id: str
    candidate_name: str
    email: str
    link_status: LinkStatus
    link_expires_at: datetime | None

    @classmethod
    def of(cls, entry: CandidateEntry) -> "CandidateEntryOut":
        c = entry.candidate
        return cls(id=c.id, candidate_name=c.candidate_name, email=c.email, link_status=entry.link_status,
                   link_expires_at=c.token_expires_at)


class IssuedLinkOut(BaseModel):
    candidate_id: str
    url: str  # shown to HR once; not stored anywhere
    expires_at: datetime

    @classmethod
    def of(cls, link: IssuedLink) -> "IssuedLinkOut":
        return cls(candidate_id=link.candidate.id, url=link.url, expires_at=link.expires_at)


class PublishedResultOut(BaseModel):
    outcome: ResultOutcome
    reason: str
    published_at: datetime

    @classmethod
    def of(cls, r: CandidateResult) -> "PublishedResultOut":
        return cls(outcome=r.outcome, reason=r.reason, published_at=r.published_at)


class ResultSummaryOut(BaseModel):
    candidate: dict[str, str]
    role: dict[str, str]
    session_status: SessionStatus
    question_count: int
    answered_count: int
    scored_count: int
    average_score: Decimal | None
    suggested_outcome: ResultOutcome | None
    ready_to_publish: bool
    published: PublishedResultOut | None

    @classmethod
    def of(cls, s: ResultSummary) -> "ResultSummaryOut":
        return cls(candidate={"id": s.candidate.id, "name": s.candidate.candidate_name},
                   role={"id": s.role.id, "name": s.role.role_name}, session_status=s.session_status,
                   question_count=s.question_count, answered_count=s.answered_count, scored_count=s.scored_count,
                   average_score=s.average_score, suggested_outcome=s.suggested_outcome,
                   ready_to_publish=s.ready_to_publish,
                   published=PublishedResultOut.of(s.published) if s.published else None)


class PublishRequest(BaseModel):
    role_id: Annotated[str, Field(min_length=1, max_length=100), NoNul]
    outcome: ResultOutcome
    reason: Reason
