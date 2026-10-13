"""Signed session tokens: issue, read, revoke (revocation list in Redis)."""

import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from redis.asyncio import Redis
from redis.exceptions import RedisError

from app.core.errors import DependencyUnavailable, NotAuthenticated
from app.core.security import (
    InvalidSessionError,
    SessionClaims,
    SessionScope,
    create_session_token,
    decode_session_token,
    encode_session_token,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class IssuedSession:
    token: str
    claims: SessionClaims


class SessionService:
    REVOKED_PREFIX = "auth:revoked:"

    def __init__(self, redis: Redis) -> None:
        self.redis = redis

    def issue(self, subject: str, scope: SessionScope, ttl: timedelta, not_after: datetime | None = None,
              token_binding: str | None = None) -> IssuedSession:
        claims = create_session_token(subject, scope, ttl, not_after=not_after, token_binding=token_binding)
        return IssuedSession(encode_session_token(claims), claims)

    def read(self, token: str | None, scope: SessionScope) -> SessionClaims:
        if not token:
            raise NotAuthenticated()
        try:
            return decode_session_token(token, scope)
        except InvalidSessionError as exc:
            logger.info("Rejected %s session: %s", scope, exc)
            raise NotAuthenticated() from exc

    async def ensure_active(self, claims: SessionClaims) -> None:
        """Fails closed: if revocation cannot be checked, the request is refused."""
        try:
            revoked = await self.redis.exists(self.REVOKED_PREFIX + claims.jti)
        except RedisError as exc:
            logger.error("Session revocation check failed: %s", type(exc).__name__)
            raise DependencyUnavailable() from exc
        if revoked:
            raise NotAuthenticated()

    async def revoke(self, claims: SessionClaims) -> None:
        ttl = int((claims.expires_at - datetime.now(UTC)).total_seconds())
        if ttl <= 0:
            return
        try:
            await self.redis.set(self.REVOKED_PREFIX + claims.jti, "1", ex=ttl)
        except RedisError as exc:
            logger.error("Session revocation failed: %s", type(exc).__name__)
            raise DependencyUnavailable() from exc
