"""Roles, questions, candidates, answer sessions and answers."""

from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base
from app.models.enums import AnswerType, SubmissionState, TranscriptSource, pg_enum


class PositionRole(Base):
    __tablename__ = "position_roles"
    id_prefix = "role"

    role_name: Mapped[str] = mapped_column(String(50), unique=True)


class Question(Base):
    __tablename__ = "questions"
    id_prefix = "q"

    code: Mapped[str] = mapped_column(String(20), unique=True)
    question_text: Mapped[str] = mapped_column(Text)
    # Grading guide: {"1": "...", "2": "...", "3": "...", "4": "..."}
    rubric: Mapped[dict[str, Any]]


class RoleQuestion(Base):
    """Question stack per role. Replaces questions.position_role_id (questions are shared)."""

    __tablename__ = "role_questions"
    __table_args__ = (
        UniqueConstraint("role_id", "position"),
        UniqueConstraint("role_id", "question_id"),
        CheckConstraint("position >= 1", name="position_positive"),
    )
    id_prefix = "rq"

    role_id: Mapped[str] = mapped_column(ForeignKey("position_roles.id", ondelete="CASCADE"))
    question_id: Mapped[str] = mapped_column(ForeignKey("questions.id", ondelete="CASCADE"))
    position: Mapped[int] = mapped_column(Integer)


class Candidate(Base):
    __tablename__ = "candidates"
    id_prefix = "cand"

    candidate_name: Mapped[str] = mapped_column(String(50))
    email: Mapped[str] = mapped_column(String(50), unique=True)
    # SHA-256 hash of the magic-link token; the raw token is never stored.
    access_token: Mapped[str] = mapped_column(Text)
    token_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AnswerSession(Base):
    __tablename__ = "answer_sessions"
    __table_args__ = (UniqueConstraint("candidate_id", "role_id"),)
    id_prefix = "ses"

    candidate_id: Mapped[str] = mapped_column(ForeignKey("candidates.id"))
    role_id: Mapped[str] = mapped_column(ForeignKey("position_roles.id"))
    open_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Answer(Base):
    __tablename__ = "answers"
    __table_args__ = (
        UniqueConstraint("answer_session_id", "idempotency_key"),
        CheckConstraint("score BETWEEN 1 AND 4", name="score_range"),
        # Exactly one counted submission per question in a session ("latest counts").
        Index(
            "uq_answers_counted_per_question",
            "answer_session_id",
            "question_id",
            unique=True,
            postgresql_where="submission_state = 'counted'",
        ),
    )
    id_prefix = "ans"

    answer_session_id: Mapped[str] = mapped_column(ForeignKey("answer_sessions.id"))
    candidate_id: Mapped[str] = mapped_column(ForeignKey("candidates.id"))
    role_id: Mapped[str] = mapped_column(ForeignKey("position_roles.id"))
    role: Mapped[str | None] = mapped_column(String(50))  # computed from role_id
    question_id: Mapped[str] = mapped_column(ForeignKey("questions.id"))
    submitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    duration_seconds: Mapped[int | None] = mapped_column(Integer)
    answer_type: Mapped[AnswerType] = mapped_column(pg_enum(AnswerType, "answer_type"))
    transcript: Mapped[str | None] = mapped_column(Text)
    transcript_source: Mapped[TranscriptSource | None] = mapped_column(
        pg_enum(TranscriptSource, "transcript_source")
    )
    audio_path: Mapped[str | None] = mapped_column(Text)
    score: Mapped[int | None] = mapped_column(Integer)  # latest HR score
    reason: Mapped[str | None] = mapped_column(Text)
    grading_hr_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    submission_state: Mapped[SubmissionState] = mapped_column(
        pg_enum(SubmissionState, "submission_state"), default=SubmissionState.COUNTED
    )
    idempotency_key: Mapped[str | None] = mapped_column(String(100))
    content_hash: Mapped[str | None] = mapped_column(String(64))
