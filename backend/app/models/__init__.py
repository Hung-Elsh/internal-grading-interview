"""Import every model so Base.metadata is complete (Alembic, create_all) and hooks register."""

from app.models import computed  # noqa: F401  (registers computed-field hooks)
from app.models.base import Base
from app.models.identity import Permission, User, UserPermission
from app.models.interview import Answer, AnswerSession, Candidate, PositionRole, Question, RoleQuestion
from app.models.records import Mail, PipelineLog
from app.models.scoring import (
    CandidateResult,
    HrReferenceScore,
    HrScoreEvent,
    LlmScore,
    ScoringJob,
    ScoringSheet,
)

__all__ = [
    "Answer",
    "AnswerSession",
    "Base",
    "Candidate",
    "CandidateResult",
    "HrReferenceScore",
    "HrScoreEvent",
    "LlmScore",
    "Mail",
    "Permission",
    "PipelineLog",
    "PositionRole",
    "Question",
    "RoleQuestion",
    "ScoringJob",
    "ScoringSheet",
    "User",
    "UserPermission",
]
