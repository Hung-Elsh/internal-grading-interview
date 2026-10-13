"""Imported operational records: HR inbox mails and the hiring pipeline log."""

from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, String, Text, false
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base
from app.models.enums import CvTier, PipelineOutcome, pg_enum


class Mail(Base):
    __tablename__ = "mails"
    id_prefix = "mail"

    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    sender_id: Mapped[str | None] = mapped_column(ForeignKey("candidates.id"))  # matched by email
    from_name: Mapped[str | None] = mapped_column(String(50))  # computed from sender_id
    from_address: Mapped[str] = mapped_column(String(100))
    to_address: Mapped[str] = mapped_column(String(100))
    subject: Mapped[str] = mapped_column(String(100))
    body_preview: Mapped[str | None] = mapped_column(Text)
    # True for mails the app "sent" through the mocked mailer.
    is_mock: Mapped[bool] = mapped_column(Boolean, server_default=false(), default=False)


class PipelineLog(Base):
    __tablename__ = "pipeline_logs"
    id_prefix = "pl"

    candidate_id: Mapped[str] = mapped_column(ForeignKey("candidates.id"))
    candidate_name: Mapped[str | None] = mapped_column(String(50))  # computed
    candidate_email: Mapped[str | None] = mapped_column(String(50))  # computed
    role_id: Mapped[str] = mapped_column(ForeignKey("position_roles.id"))  # resolved from role
    role: Mapped[str | None] = mapped_column(String(50))  # computed from role_id
    applied_on: Mapped[date] = mapped_column(Date)
    cv_tier: Mapped[CvTier | None] = mapped_column(pg_enum(CvTier, "cv_tier"))
    invited_on: Mapped[date | None] = mapped_column(Date)
    answers_submitted_on: Mapped[date | None] = mapped_column(Date)
    outcome: Mapped[PipelineOutcome] = mapped_column(pg_enum(PipelineOutcome, "pipeline_outcome"))
    outcome_on: Mapped[date | None] = mapped_column(Date)
