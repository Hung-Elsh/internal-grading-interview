"""Liveness/readiness endpoint: reports Postgres and Redis reachability."""

import asyncio
import logging
from collections.abc import Coroutine
from typing import Any, Literal

from arq.connections import RedisSettings, create_pool
from fastapi import APIRouter, Response, status
from pydantic import BaseModel
from redis.exceptions import RedisError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import get_settings
from app.core.db import get_engine

logger = logging.getLogger(__name__)
router = APIRouter(tags=["health"])

CheckResult = Literal["ok", "error"]


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    checks: dict[str, CheckResult]


async def check_database() -> CheckResult:
    try:
        async with get_engine().connect() as conn:
            await conn.execute(text("SELECT 1"))
        return "ok"
    except (SQLAlchemyError, OSError) as exc:
        logger.warning("Database health check failed: %s", type(exc).__name__)
        return "error"


async def check_redis() -> CheckResult:
    redis_settings = RedisSettings.from_dsn(get_settings().redis_url)
    redis_settings.conn_retries = 0  # fail fast; the caller enforces the timeout
    try:
        pool = await create_pool(redis_settings)
        try:
            await pool.ping()
        finally:
            await pool.aclose()
        return "ok"
    except (RedisError, OSError) as exc:
        logger.warning("Redis health check failed: %s", type(exc).__name__)
        return "error"


async def _with_timeout(check_name: str, coro: Coroutine[Any, Any, CheckResult]) -> CheckResult:
    try:
        return await asyncio.wait_for(coro, timeout=get_settings().health_timeout_seconds)
    except TimeoutError:
        logger.warning("%s health check timed out", check_name)
        return "error"


@router.get("/health", response_model=HealthResponse)
async def health(response: Response) -> HealthResponse:
    database, redis = await asyncio.gather(
        _with_timeout("Database", check_database()),
        _with_timeout("Redis", check_redis()),
    )
    checks: dict[str, CheckResult] = {"database": database, "redis": redis}
    healthy = all(result == "ok" for result in checks.values())
    if not healthy:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return HealthResponse(status="ok" if healthy else "degraded", checks=checks)
