"""Candidate portal request/response bodies."""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field

from app.models import Answer
from app.models.enums import AnswerType, ResultOutcome, SubmissionState
from app.schemas.types import NoNul
from app.services.interview import QuestionView, SessionStatus, SessionView
from app.services.results import ResultView


class StartSessionRequest(BaseModel):
    role_id: Annotated[str, Field(min_length=1, max_length=100), NoNul]


class SessionOut(BaseModel):
    role_id: str
    role_name: str
    status: SessionStatus
    question_count: int
    answered_count: int
    next_index: int

    @classmethod
    def of(cls, view: SessionView) -> "SessionOut":
        return cls(role_id=view.role_id, role_name=view.role_name, status=view.status,
                   question_count=view.question_count, answered_count=view.answered_count,
                   next_index=view.next_index)


class AnswerOut(BaseModel):
    id: str
    question_id: str
    answer_type: AnswerType
    text: str | None  # text answers only; audio stays on the server
    has_audio: bool
    submitted_at: datetime
    submission_state: SubmissionState

    @classmethod
    def of(cls, answer: Answer) -> "AnswerOut":
        return cls(id=answer.id, question_id=answer.question_id, answer_type=answer.answer_type,
                   text=answer.transcript if answer.answer_type is AnswerType.TEXT else None,
                   has_audio=answer.audio_path is not None, submitted_at=answer.submitted_at,
                   submission_state=answer.submission_state)


class QuestionBody(BaseModel):
    id: str
    text: str


class QuestionOut(BaseModel):
    role_id: str
    index: int
    total: int
    question: QuestionBody
    answer: AnswerOut | None
    session_status: SessionStatus

    @classmethod
    def of(cls, view: QuestionView) -> "QuestionOut":
        return cls(role_id=view.role_id, index=view.index, total=view.total,
                   question=QuestionBody(id=view.question.id, text=view.question.question_text),
                   answer=AnswerOut.of(view.answer) if view.answer else None,
                   session_status=view.session_status)


class ResultOut(BaseModel):
    role_id: str
    role_name: str
    session_status: SessionStatus
    status: Literal["pending", "published"]
    outcome: ResultOutcome | None
    reason: str | None
    published_at: datetime | None

    @classmethod
    def of(cls, view: ResultView) -> "ResultOut":
        return cls(role_id=view.role_id, role_name=view.role_name, session_status=view.session_status,
                   status=view.status, outcome=view.outcome, reason=view.reason,
                   published_at=view.published_at)
