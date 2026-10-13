"""Test environment: TEST_DATABASE_URL and Redis DB 15, set before any client is created."""

import asyncio
import os
from collections.abc import AsyncIterator
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import httpx
import pytest
from alembic import command
from alembic.config import Config

from app.core.config import BACKEND_DIR, Settings, get_settings
from app.core.db import get_engine, get_sessionmaker
from app.core.redis import get_redis

_settings = Settings()
TEST_DATABASE_URL = _settings.test_database_url
TEST_REDIS_DB = 15


def _redis_test_url(url: str) -> str:
    parts = urlsplit(url)
    return urlunsplit(parts._replace(path=f"/{TEST_REDIS_DB}"))


if TEST_DATABASE_URL:
    os.environ["DATABASE_URL"] = TEST_DATABASE_URL
# Throttle/revocation keys from tests never touch the dev Redis database.
os.environ["REDIS_URL"] = _redis_test_url(_settings.redis_url)
for _cached in (get_settings, get_engine, get_sessionmaker, get_redis):
    _cached.cache_clear()

requires_db = pytest.mark.skipif(not TEST_DATABASE_URL, reason="TEST_DATABASE_URL not set")


def _migrate_fresh() -> None:
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.attributes["database_url"] = TEST_DATABASE_URL
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")


@pytest.fixture(scope="session")
def audio_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return tmp_path_factory.mktemp("audio")


@pytest.fixture(scope="session")
async def seeded(audio_dir: Path) -> None:
    """Fresh schema via the real migration, then one committed seed run."""
    from app.seed.runner import SeedPaths, run_seed

    # Alembic's async env.py calls asyncio.run(); run it off the test event loop.
    await asyncio.to_thread(_migrate_fresh)
    async with get_sessionmaker()() as session:
        await run_seed(session, SeedPaths(), audio_dir, get_settings().hr_inbox_address)
        await session.commit()


@pytest.fixture
async def clean_redis() -> AsyncIterator[None]:
    await get_redis().flushdb()
    yield
    await get_redis().flushdb()


@pytest.fixture
async def client() -> AsyncIterator[httpx.AsyncClient]:
    from app.main import app

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as http:
        yield http
