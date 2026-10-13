"""Request authorization as a Chain of Responsibility.

Every endpoint declares a policy: `auth: AuthContext = Depends(authorize(<policy>))`.
A policy is a chain of small handlers; each checks one thing, enriches the context, and
passes it on, or stops the request by raising an AppError (401/403/503).
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

from fastapi import Depends, Request
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.cookies import HR_COOKIE, PORTAL_COOKIE
from app.api.deps import get_db, redis_client
from app.core.errors import NotAuthenticated, PermissionDenied
from app.core.security import SessionClaims, SessionScope
from app.models import Candidate, User
from app.services.permissions import Action, PermissionFlags, PermissionService
from app.services.portal_auth import PortalAuthService
from app.services.session import SessionService


@dataclass
class AuthContext:
    request: Request
    db: AsyncSession
    redis: Redis
    claims: SessionClaims | None = None
    user: User | None = None
    permissions: dict[str, PermissionFlags] = field(default_factory=dict)
    candidate: Candidate | None = None

    @property
    def session_claims(self) -> SessionClaims:
        if self.claims is None:
            raise NotAuthenticated()
        return self.claims

    @property
    def current_user(self) -> User:
        if self.user is None:
            raise NotAuthenticated()
        return self.user

    @property
    def current_candidate(self) -> Candidate:
        if self.candidate is None:
            raise NotAuthenticated()
        return self.candidate


class AuthorizationHandler:
    """One link in the chain. Subclasses implement `check`."""

    def __init__(self) -> None:
        self._next: AuthorizationHandler | None = None

    def then(self, handler: "AuthorizationHandler") -> "AuthorizationHandler":
        self._next = handler
        return handler

    async def handle(self, ctx: AuthContext) -> None:
        await self.check(ctx)
        if self._next is not None:
            await self._next.handle(ctx)

    async def check(self, ctx: AuthContext) -> None:
        raise NotImplementedError


class AllowAnonymous(AuthorizationHandler):
    """Explicit marker for public endpoints (login, magic-link exchange, health)."""

    async def check(self, ctx: AuthContext) -> None:
        return None


class RequireSessionCookie(AuthorizationHandler):
    def __init__(self, cookie: str, scope: SessionScope) -> None:
        super().__init__()
        self.cookie, self.scope = cookie, scope

    async def check(self, ctx: AuthContext) -> None:
        ctx.claims = SessionService(ctx.redis).read(ctx.request.cookies.get(self.cookie), self.scope)


class RequireActiveSession(AuthorizationHandler):
    async def check(self, ctx: AuthContext) -> None:
        await SessionService(ctx.redis).ensure_active(ctx.session_claims)


class LoadHrUser(AuthorizationHandler):
    async def check(self, ctx: AuthContext) -> None:
        ctx.user = await ctx.db.get(User, ctx.session_claims.subject)
        if ctx.user is None:
            raise NotAuthenticated()
        ctx.permissions = await PermissionService(ctx.db).load(ctx.user.id)


class RequirePermission(AuthorizationHandler):
    def __init__(self, name: str, action: Action) -> None:
        super().__init__()
        self.name, self.action = name, action

    async def check(self, ctx: AuthContext) -> None:
        flags = ctx.permissions.get(self.name)
        if flags is None or not flags.allows(self.action):
            raise PermissionDenied(f"Missing permission: {self.name}.{self.action}")


class LoadCandidate(AuthorizationHandler):
    async def check(self, ctx: AuthContext) -> None:
        sessions = SessionService(ctx.redis)
        ctx.candidate = await PortalAuthService(ctx.db, sessions).load_session_candidate(ctx.session_claims)


def chain(*handlers: AuthorizationHandler) -> AuthorizationHandler:
    for current, following in zip(handlers, handlers[1:]):
        current.then(following)
    return handlers[0]


# ---- policies ----

def public() -> AuthorizationHandler:
    return AllowAnonymous()


def hr(permission: tuple[str, Action] | None = None) -> AuthorizationHandler:
    """Signed-in HR user, optionally holding `permission`, e.g. hr(("scores", "write"))."""
    handlers: list[AuthorizationHandler] = [
        RequireSessionCookie(HR_COOKIE, "internal"), RequireActiveSession(), LoadHrUser(),
    ]
    if permission is not None:
        handlers.append(RequirePermission(*permission))
    return chain(*handlers)


def candidate() -> AuthorizationHandler:
    return chain(RequireSessionCookie(PORTAL_COOKIE, "portal"), RequireActiveSession(), LoadCandidate())


def authorize(policy: AuthorizationHandler) -> Callable[..., Awaitable[AuthContext]]:
    """FastAPI dependency running `policy` before the endpoint body executes."""

    async def dependency(request: Request, db: AsyncSession = Depends(get_db),
                         redis: Redis = Depends(redis_client)) -> AuthContext:
        ctx = AuthContext(request, db, redis)
        await policy.handle(ctx)
        return ctx

    return dependency
