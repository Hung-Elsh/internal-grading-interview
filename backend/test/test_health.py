import asyncio

import httpx
import pytest

from app.api import health
from app.main import app


async def _get_health() -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        return await client.get("/api/health")


async def _ok() -> str:
    return "ok"


async def _error() -> str:
    return "error"


async def test_health_ok_when_all_checks_pass(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(health, "check_database", _ok)
    monkeypatch.setattr(health, "check_redis", _ok)

    response = await _get_health()

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "checks": {"database": "ok", "redis": "ok"}}
    assert response.headers["referrer-policy"] == "no-referrer"


async def test_health_503_when_a_check_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(health, "check_database", _error)
    monkeypatch.setattr(health, "check_redis", _ok)

    response = await _get_health()

    assert response.status_code == 503
    assert response.json()["status"] == "degraded"
    assert response.json()["checks"]["database"] == "error"


async def test_health_check_timeout_reports_error(monkeypatch: pytest.MonkeyPatch) -> None:
    async def _hang() -> str:
        await asyncio.sleep(10)
        return "ok"

    monkeypatch.setattr(health, "check_database", _ok)
    monkeypatch.setattr(health, "check_redis", _hang)
    monkeypatch.setattr(health.get_settings(), "health_timeout_seconds", 0.05)

    response = await _get_health()

    assert response.status_code == 503
    assert response.json()["checks"]["redis"] == "error"


async def test_redis_check_against_local_redis() -> None:
    """Integration: requires the local Redis (WSL) from the README to be running."""
    assert await health.check_redis() == "ok"
