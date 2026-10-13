"""LLM scoring jobs/suggestions, HR scores, published results, and imported score records."""

from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    false,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base
from app.models.enums import JobStatus, ResultOutcome, pg_enum


class ScoringJob(Base):
    __tablename__ = "scoring_jobs"
    # One job per answer content + prompt version: resubmitting identical content never re-scores.
    __table_args__ = (UniqueConstraint("answer_id", "content_hash", "prompt_version"),)
    id_prefix = "job"

    answer_id: Mapped[str] = mapped_column(ForeignKey("answers.id", ondelete="CASCADE"))
    status: Mapped[JobStatus] = mapped_column(pg_enum(JobStatus, "job_status"), default=JobStatus.QUEUED)
    attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    last_error: Mapped[str | None] = mapped_column(Text)
    content_hash: Mapped[str] = mapped_column(String(64))
    prompt_version: Mapped[str] = mapped_column(String(20))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class LlmScore(Base):
    """A validated LLM suggestion. Rows exist only for valid scores; failures have none."""

    __tablename__ = "llm_scores"
    __table_args__ = (CheckConstraint("score BETWEEN 1 AND 4", name="score_range"),)
    id_prefix = "llm"

    job_id: Mapped[str] = mapped_column(ForeignKey("scoring_jobs.id", ondelete="CASCADE"), unique=True)
    answer_id: Mapped[str] = mapped_column(ForeignKey("answers.id", ondelete="CASCADE"))
    score: Mapped[int] = mapped_column(Integer)
    level_reasons: Mapped[list[Any]]
    reason: Mapped[str] = mapped_column(Text)
    injection_suspected: Mapped[bool] = mapped_column(Boolean, server_default=false(), default=False)
    model: Mapped[str] = mapped_column(String(100))
    prompt_version: Mapped[str] = mapped_column(String(20))
    raw_response: Mapped[dict[str, Any] | None]


class HrScoreEvent(Base):
    """History of HR scores; the latest one is mirrored to answers.score/reason."""

    __tablename__ = "hr_score_events"
    __table_args__ = (CheckConstraint("score BETWEEN 1 AND 4", name="score_range"),)
    id_prefix = "hrs"

    answer_id: Mapped[str] = mapped_column(ForeignKey("answers.id", ondelete="CASCADE"))
    hr_user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    score: Mapped[int] = mapped_column(Integer)
    reason: Mapped[str] = mapped_column(Text)


class CandidateResult(Base):
    """Overall result + reason HR publishes to the candidate's result page."""

    __tablename__ = "candidate_results"
    __table_args__ = (UniqueConstraint("candidate_id", "role_id"),)
    id_prefix = "res"

    candidate_id: Mapped[str] = mapped_column(ForeignKey("candidates.id"))
    role_id: Mapped[str] = mapped_column(ForeignKey("position_roles.id"))
    outcome: Mapped[ResultOutcome] = mapped_column(pg_enum(ResultOutcome, "result_outcome"))
    average_score: Mapped[Decimal | None] = mapped_column(Numeric(3, 2))
    reason: Mapped[str] = mapped_column(Text)
    published_by: Mapped[str] = mapped_column(ForeignKey("users.id"))
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class HrReferenceScore(Base):
    __tablename__ = "hr_reference_scores"
    __table_args__ = (CheckConstraint("score BETWEEN 1 AND 4", name="score_range"),)
    id_prefix = "ref"

    answer_id: Mapped[str] = mapped_column(ForeignKey("answers.id"))
    question_id: Mapped[str] = mapped_column(ForeignKey("questions.id"))
    hr_id: Mapped[str] = mapped_column(ForeignKey("users.id"))  # resolved from scored_by
    scored_by: Mapped[str | None] = mapped_column(String(50))  # computed from hr_id
    score: Mapped[int] = mapped_column(Integer)


class ScoringSheet(Base):
    """Historical two-scorer sheet. id is the sheet's answer_ref (e.g. S0001)."""

    __tablename__ = "scoring_sheets"
    __table_args__ = (
        CheckConstraint("score_1 BETWEEN 1 AND 4", name="score_1_range"),
        CheckConstraint("score_2 BETWEEN 1 AND 4", name="score_2_range"),
    )
    id_prefix = "ss"

    candidate_id: Mapped[str] = mapped_column(ForeignKey("candidates.id"))
    role_id: Mapped[str] = mapped_column(ForeignKey("position_roles.id"))  # resolved from role
    role: Mapped[str | None] = mapped_column(String(50))  # computed from role_id
    question_id: Mapped[str] = mapped_column(ForeignKey("questions.id"))
    scored_on: Mapped[date] = mapped_column(Date)
    scorer_1: Mapped[str] = mapped_column(ForeignKey("users.id"))
    score_1: Mapped[int] = mapped_column(Integer)
    scorer_2: Mapped[str] = mapped_column(ForeignKey("users.id"))
    score_2: Mapped[int] = mapped_column(Integer)
