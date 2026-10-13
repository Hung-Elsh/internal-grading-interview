import asyncio

import httpx
import pytest

from app.core.config import get_settings
from app.core.db import get_engine
from app.main import app
from app.services.health import HealthService


async def _get_health() -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        return await client.get("/api/health")


async def _ok(_self: HealthService) -> str:
    return "ok"


async def _error(_self: HealthService) -> str:
    return "error"


async def test_health_ok_when_all_checks_pass(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(HealthService, "check_database", _ok)
    monkeypatch.setattr(HealthService, "check_redis", _ok)

    response = await _get_health()

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "checks": {"database": "ok", "redis": "ok"}}


async def test_health_503_when_a_check_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(HealthService, "check_database", _error)
    monkeypatch.setattr(HealthService, "check_redis", _ok)

    response = await _get_health()

    assert response.status_code == 503
    assert response.json()["status"] == "degraded"
    assert response.json()["checks"]["database"] == "error"


async def test_health_check_timeout_reports_error(monkeypatch: pytest.MonkeyPatch) -> None:
    async def _hang(_self: HealthService) -> str:
        await asyncio.sleep(10)
        return "ok"

    monkeypatch.setattr(HealthService, "check_database", _ok)
    monkeypatch.setattr(HealthService, "check_redis", _hang)
    monkeypatch.setattr(get_settings(), "health_timeout_seconds", 0.05)

    response = await _get_health()

    assert response.status_code == 503
    assert response.json()["checks"]["redis"] == "error"


async def test_redis_check_against_local_redis() -> None:
    """Integration: requires the local Redis (WSL) from the README to be running."""
    assert await HealthService(get_engine(), get_settings()).check_redis() == "ok"
