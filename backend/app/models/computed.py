"""Stored computed columns: filled from the linked row on every write, null if unresolvable.

Renaming a role/candidate/user re-syncs the rows that copy its name.
"""

from dataclasses import dataclass
from typing import Any

from sqlalchemy import Connection, event, inspect, select, update
from sqlalchemy.orm import InstrumentedAttribute

from app.models.base import Base
from app.models.identity import User
from app.models.interview import Answer, Candidate, PositionRole
from app.models.records import Mail, PipelineLog
from app.models.scoring import HrReferenceScore, ScoringSheet


@dataclass(frozen=True)
class ComputedField:
    target: str  # computed column on the owning model
    fk: str  # FK column on the owning model
    source: InstrumentedAttribute[Any]  # column on the referenced model


ROLE_NAME = ComputedField("role", "role_id", PositionRole.role_name)

COMPUTED_FIELDS: dict[type[Base], list[ComputedField]] = {
    Answer: [ROLE_NAME],
    ScoringSheet: [ROLE_NAME],
    PipelineLog: [
        ROLE_NAME,
        ComputedField("candidate_name", "candidate_id", Candidate.candidate_name),
        ComputedField("candidate_email", "candidate_id", Candidate.email),
    ],
    HrReferenceScore: [ComputedField("scored_by", "hr_id", User.user_name)],
    Mail: [ComputedField("from_name", "sender_id", Candidate.candidate_name)],
}


def _lookup(connection: Connection, field: ComputedField, fk_value: str | None) -> str | None:
    if fk_value is None:
        return None
    source_model = field.source.class_
    stmt = select(field.source).where(source_model.id == fk_value)
    return connection.execute(stmt).scalar_one_or_none()


def fill_computed(connection: Connection, target: Base) -> None:
    for field in COMPUTED_FIELDS.get(type(target), []):
        setattr(target, field.target, _lookup(connection, field, getattr(target, field.fk)))


def _on_write(_mapper: Any, connection: Connection, target: Base) -> None:
    fill_computed(connection, target)


for _model in COMPUTED_FIELDS:
    event.listen(_model, "before_insert", _on_write)
    event.listen(_model, "before_update", _on_write)


def _resync_dependents(connection: Connection, source_target: Base) -> None:
    """After a source row changes, rewrite the computed copies that reference it."""
    state = inspect(source_target)
    for model, fields in COMPUTED_FIELDS.items():
        for field in fields:
            if field.source.class_ is not type(source_target):
                continue
            if not state.attrs[field.source.key].history.has_changes():
                continue
            fk_column = getattr(model, field.fk)
            connection.execute(
                update(model)
                .where(fk_column == source_target.id)
                .values({field.target: getattr(source_target, field.source.key)})
            )


def _on_source_update(_mapper: Any, connection: Connection, target: Base) -> None:
    _resync_dependents(connection, target)


for _source in (PositionRole, Candidate, User):
    event.listen(_source, "after_update", _on_source_update)
