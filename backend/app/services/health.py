"""Readiness checks for Postgres and Redis."""

import asyncio
import logging
from collections.abc import Coroutine
from dataclasses import dataclass
from typing import Any, Literal

from arq.connections import RedisSettings, create_pool
from redis.exceptions import RedisError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.config import Settings

logger = logging.getLogger(__name__)

CheckResult = Literal["ok", "error"]


@dataclass(frozen=True)
class HealthReport:
    checks: dict[str, CheckResult]

    @property
    def healthy(self) -> bool:
        return all(result == "ok" for result in self.checks.values())


class HealthService:
    def __init__(self, engine: AsyncEngine, settings: Settings) -> None:
        self.engine = engine
        self.settings = settings

    async def check_database(self) -> CheckResult:
        try:
            async with self.engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
            return "ok"
        except (SQLAlchemyError, OSError) as exc:
            logger.warning("Database health check failed: %s", type(exc).__name__)
            return "error"

    async def check_redis(self) -> CheckResult:
        redis_settings = RedisSettings.from_dsn(self.settings.redis_url)
        redis_settings.conn_retries = 0  # fail fast; the timeout is enforced by _with_timeout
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

    async def report(self) -> HealthReport:
        database, redis = await asyncio.gather(
            self._with_timeout("Database", self.check_database()),
            self._with_timeout("Redis", self.check_redis()),
        )
        return HealthReport({"database": database, "redis": redis})

    async def _with_timeout(self, name: str, coro: Coroutine[Any, Any, CheckResult]) -> CheckResult:
        try:
            return await asyncio.wait_for(coro, timeout=self.settings.health_timeout_seconds)
        except TimeoutError:
            logger.warning("%s health check timed out", name)
            return "error"
