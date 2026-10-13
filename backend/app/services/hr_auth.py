"""HR sign-in: credential check, login throttling, session issue/revoke."""

import hashlib
import logging
from collections.abc import Awaitable
from dataclasses import dataclass
from datetime import timedelta

from redis.asyncio import Redis
from redis.exceptions import RedisError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.errors import DependencyUnavailable, NotAuthenticated, TooManyAttempts
from app.core.security import SessionClaims, verify_password
from app.models import User
from app.services.permissions import PermissionFlags, PermissionService
from app.services.session import IssuedSession, SessionService

logger = logging.getLogger(__name__)


class LoginThrottle:
    """Locks an email after N consecutive failures for a cool-down window (Redis counter)."""

    KEY_PREFIX = "auth:login_fail:"

    def __init__(self, redis: Redis, settings: Settings) -> None:
        self.redis = redis
        self.settings = settings

    def _key(self, email: str) -> str:
        return self.KEY_PREFIX + hashlib.sha256(email.strip().lower().encode()).hexdigest()

    async def ensure_not_locked(self, email: str) -> None:
        count = await self._call(self.redis.get(self._key(email)))
        if count is not None and int(count) >= self.settings.login_max_failures:
            raise TooManyAttempts()

    async def record_failure(self, email: str) -> None:
        key = self._key(email)
        async with self.redis.pipeline(transaction=True) as pipe:
            await self._call(pipe.incr(key).expire(key, self.settings.login_lockout_seconds).execute())

    async def clear(self, email: str) -> None:
        await self._call(self.redis.delete(self._key(email)))

    @staticmethod
    async def _call[T](awaitable: Awaitable[T]) -> T:
        try:
            return await awaitable
        except RedisError as exc:
            logger.error("Login throttle unavailable: %s", type(exc).__name__)
            raise DependencyUnavailable() from exc


@dataclass(frozen=True)
class HrLogin:
    user: User
    permissions: dict[str, PermissionFlags]
    session: IssuedSession


class HrAuthService:
    INVALID_CREDENTIALS = "Invalid email or password"

    def __init__(self, db: AsyncSession, sessions: SessionService, permissions: PermissionService,
                 throttle: LoginThrottle, settings: Settings | None = None) -> None:
        self.db = db
        self.sessions = sessions
        self.permissions = permissions
        self.throttle = throttle
        self.settings = settings or get_settings()

    async def authenticate(self, email: str, password: str) -> User | None:
        """Same work is done for unknown emails, so timing does not reveal which exist."""
        user = await self.db.scalar(select(User).where(func.lower(User.email) == email.strip().lower()))
        return user if verify_password(user.password if user else None, password) else None

    async def login(self, email: str, password: str) -> HrLogin:
        await self.throttle.ensure_not_locked(email)
        user = await self.authenticate(email, password)
        if user is None:
            await self.throttle.record_failure(email)
            logger.info("HR login failed")
            raise NotAuthenticated(self.INVALID_CREDENTIALS)
        await self.throttle.clear(email)
        ttl = timedelta(minutes=self.settings.hr_session_ttl_minutes)
        session = self.sessions.issue(user.id, "internal", ttl)
        logger.info("HR login user_id=%s", user.id)
        return HrLogin(user, await self.permissions.load(user.id), session)

    async def logout(self, claims: SessionClaims) -> None:
        await self.sessions.revoke(claims)
