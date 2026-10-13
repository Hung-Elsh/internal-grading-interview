"""Candidate directory for HR, and issuing magic links (the raw token is returned once, never stored)."""

import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import NotFound
from app.core.security import generate_token, hash_token
from app.core.text import LIKE_ESCAPE, like_pattern
from app.models import Candidate
from app.services.mailer import MockMailer
from app.services.portal_auth import PortalAuthService

logger = logging.getLogger(__name__)

LinkStatus = Literal["active", "expired", "none"]


@dataclass(frozen=True)
class CandidateEntry:
    candidate: Candidate
    link_status: LinkStatus


@dataclass(frozen=True)
class IssuedLink:
    candidate: Candidate
    url: str
    expires_at: datetime


class CandidateLinkService:
    SEARCH_LIMIT = 50

    def __init__(self, db: AsyncSession, mailer: MockMailer, settings: Settings) -> None:
        self.db = db
        self.mailer = mailer
        self.settings = settings

    @staticmethod
    def link_status(candidate: Candidate) -> LinkStatus:
        if candidate.token_expires_at is None:
            return "none"
        return "active" if PortalAuthService.link_is_valid(candidate) else "expired"

    async def search(self, term: str | None) -> list[CandidateEntry]:
        stmt = select(Candidate).order_by(Candidate.candidate_name).limit(self.SEARCH_LIMIT)
        if term and term.strip():
            pattern = like_pattern(term.strip())
            stmt = stmt.where(or_(Candidate.candidate_name.ilike(pattern, escape=LIKE_ESCAPE),
                                  Candidate.email.ilike(pattern, escape=LIKE_ESCAPE),
                                  Candidate.id.ilike(pattern, escape=LIKE_ESCAPE)))
        return [CandidateEntry(c, self.link_status(c)) for c in (await self.db.scalars(stmt)).all()]

    async def issue_link(self, candidate_id: str) -> IssuedLink:
        """New token: the old link and every session opened with it stop working immediately."""
        candidate = await self.db.get(Candidate, candidate_id)
        if candidate is None:
            raise NotFound("Candidate not found")
        token = generate_token()
        candidate.access_token = hash_token(token)
        candidate.token_expires_at = datetime.now(UTC) + timedelta(days=self.settings.link_ttl_days)
        # MOCK mail: in production the link itself would be emailed; it is never written to the DB.
        await self.mailer.send(candidate, "Your interview link",
                               "HR sent you a new interview link. Earlier links no longer work.")
        await self.db.commit()
        logger.info("Magic link issued candidate_id=%s", candidate.id)
        url = f"{self.settings.portal_base_url.rstrip('/')}/interview#t={token}"
        return IssuedLink(candidate, url, candidate.token_expires_at)
