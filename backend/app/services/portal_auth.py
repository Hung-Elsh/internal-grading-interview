"""Candidate portal: magic-link validation and portal sessions bound to the current link."""

import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.errors import NotAuthenticated
from app.core.security import SessionClaims, hash_token
from app.models import Candidate
from app.services.session import IssuedSession, SessionService

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class PortalLogin:
    candidate: Candidate
    session: IssuedSession


class PortalAuthService:
    INVALID_LINK = "This interview link is invalid or has expired"
    TOKEN_BINDING_LENGTH = 16

    def __init__(self, db: AsyncSession, sessions: SessionService, settings: Settings | None = None) -> None:
        self.db = db
        self.sessions = sessions
        self.settings = settings or get_settings()

    @classmethod
    def token_binding(cls, candidate: Candidate) -> str:
        """Fingerprint of the current link hash; reissuing the link revokes old sessions."""
        return candidate.access_token[: cls.TOKEN_BINDING_LENGTH]

    @staticmethod
    def link_is_valid(candidate: Candidate, now: datetime | None = None) -> bool:
        expires = candidate.token_expires_at
        return expires is not None and expires > (now or datetime.now(UTC))

    async def start_session(self, token: str) -> PortalLogin:
        candidate = await self.db.scalar(select(Candidate).where(Candidate.access_token == hash_token(token)))
        if candidate is None or not self.link_is_valid(candidate):
            logger.info("Portal link rejected")  # never log the token itself
            raise NotAuthenticated(self.INVALID_LINK)
        ttl = timedelta(minutes=self.settings.portal_session_ttl_minutes)
        session = self.sessions.issue(candidate.id, "portal", ttl, not_after=candidate.token_expires_at,
                                      token_binding=self.token_binding(candidate))
        logger.info("Portal session started candidate_id=%s", candidate.id)
        return PortalLogin(candidate, session)

    async def load_session_candidate(self, claims: SessionClaims) -> Candidate:
        """The session dies with its link: expired, or reissued (binding no longer matches)."""
        candidate = await self.db.get(Candidate, claims.subject)
        if (candidate is None or not self.link_is_valid(candidate)
                or claims.token_binding != self.token_binding(candidate)):
            raise NotAuthenticated()
        return candidate

    async def logout(self, claims: SessionClaims) -> None:
        await self.sessions.revoke(claims)
