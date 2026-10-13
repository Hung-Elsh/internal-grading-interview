"""Shared seed state: session, report, id lookups, and an in-memory upsert helper."""

from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Base, Candidate, PositionRole, Question, User
from app.seed.report import SeedReport


class Upserter:
    """Insert-or-update by primary key against rows pre-loaded in one query.

    Assigning an unchanged value does not dirty the row, so re-seeding is a no-op.
    """

    def __init__(self, session: AsyncSession, model: type[Base], existing: dict[str, Base]) -> None:
        self.session = session
        self.model = model
        self.existing = existing

    @classmethod
    async def load(cls, session: AsyncSession, model: type[Base]) -> "Upserter":
        rows = (await session.scalars(select(model))).all()
        return cls(session, model, {row.id: row for row in rows})

    def put(self, row_id: str, values: dict[str, Any], insert_only: dict[str, Any] | None = None) -> Base:
        obj = self.existing.get(row_id)
        if obj is None:
            obj = self.model(id=row_id, **values, **(insert_only or {}))
            self.session.add(obj)
            self.existing[row_id] = obj
        else:
            for key, value in values.items():
                setattr(obj, key, value)
        return obj


@dataclass
class SeedContext:
    session: AsyncSession
    report: SeedReport = field(default_factory=SeedReport)
    role_ids: dict[str, str] = field(default_factory=dict)  # role_name -> id
    question_ids: set[str] = field(default_factory=set)
    user_ids_by_email: dict[str, str] = field(default_factory=dict)  # lower(email) -> id
    user_ids_by_name: dict[str, str] = field(default_factory=dict)  # casefold(user_name) -> id
    candidate_ids_by_email: dict[str, str] = field(default_factory=dict)  # lower(email) -> id

    async def refresh_lookups(self) -> None:
        await self.session.flush()
        roles = (await self.session.execute(select(PositionRole.id, PositionRole.role_name))).all()
        self.role_ids = {name: role_id for role_id, name in roles}
        self.question_ids = set((await self.session.scalars(select(Question.id))).all())
        users = (await self.session.execute(select(User.id, User.email, User.user_name))).all()
        self.user_ids_by_email = {email.lower(): uid for uid, email, _ in users}
        self.user_ids_by_name = {name.casefold(): uid for uid, _, name in users}
        candidates = (await self.session.execute(select(Candidate.id, Candidate.email))).all()
        self.candidate_ids_by_email = {email.lower(): cid for cid, email in candidates}

    def resolve_role(self, role_name: str) -> str:
        """Required derived FK: unresolvable means the row is invalid."""
        try:
            return self.role_ids[role_name]
        except KeyError:
            raise ValueError(f"unknown role {role_name!r}") from None
