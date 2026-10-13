"""Dependency providers: DB session, Redis, and service instances for endpoints."""

from collections.abc import AsyncIterator

from fastapi import Depends
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.db import get_engine, get_sessionmaker
from app.core.redis import get_redis
from app.services.health import HealthService
from app.services.hr_auth import HrAuthService, LoginThrottle
from app.services.permissions import PermissionService
from app.services.portal_auth import PortalAuthService
from app.services.session import SessionService


async def get_db() -> AsyncIterator[AsyncSession]:
    async with get_sessionmaker()() as session:
        yield session


def redis_client() -> Redis:
    return get_redis()


def get_session_service(redis: Redis = Depends(redis_client)) -> SessionService:
    return SessionService(redis)


def get_permission_service(db: AsyncSession = Depends(get_db)) -> PermissionService:
    return PermissionService(db)


def get_hr_auth_service(db: AsyncSession = Depends(get_db), redis: Redis = Depends(redis_client),
                        sessions: SessionService = Depends(get_session_service),
                        permissions: PermissionService = Depends(get_permission_service)) -> HrAuthService:
    return HrAuthService(db, sessions, permissions, LoginThrottle(redis, get_settings()))


def get_portal_auth_service(db: AsyncSession = Depends(get_db),
                            sessions: SessionService = Depends(get_session_service)) -> PortalAuthService:
    return PortalAuthService(db, sessions)


def get_health_service() -> HealthService:
    return HealthService(get_engine(), get_settings())
