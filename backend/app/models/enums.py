"""Enumerations stored as Postgres enum types (by value)."""

import enum

from sqlalchemy import Enum


class PermissionScope(enum.StrEnum):
    INTERNAL = "internal"
    PORTAL = "portal"


class AnswerType(enum.StrEnum):
    TEXT = "text"
    AUDIO = "audio"


class TranscriptSource(enum.StrEnum):
    CANDIDATE = "candidate"
    DATASET = "dataset"
    HR = "hr"


class SubmissionState(enum.StrEnum):
    COUNTED = "counted"
    SUPERSEDED = "superseded"


class JobStatus(enum.StrEnum):
    QUEUED = "queued"
    SCORED = "scored"
    FAILED = "failed"
    NEEDS_A_PERSON = "needs_a_person"


class CvTier(enum.StrEnum):
    TIER_1 = "Tier 1"
    TIER_2 = "Tier 2"
    TIER_3 = "Tier 3"


class PipelineOutcome(enum.StrEnum):
    NOT_INVITED = "not_invited"
    NO_ANSWERS_RECEIVED = "no_answers_received"
    AWAITING_DECISION = "awaiting_decision"
    ADVANCED = "advanced"
    REJECTED = "rejected"
    WITHDREW = "withdrew"


class ResultOutcome(enum.StrEnum):
    ADVANCED = "advanced"
    REJECTED = "rejected"


def pg_enum(enum_cls: type[enum.Enum], name: str) -> Enum:
    """Postgres enum storing member values (e.g. 'Tier 1'), not member names."""
    return Enum(enum_cls, name=name, values_callable=lambda cls: [m.value for m in cls])
