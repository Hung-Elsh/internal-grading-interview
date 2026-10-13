import httpx
import pytest

from app.main import app
from app.services.health import HealthService

ALLOWED_ORIGIN = "http://localhost:5173"


async def _ok(_self: HealthService) -> str:
    return "ok"


@pytest.fixture(autouse=True)
def _stub_health_checks(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(HealthService, "check_database", _ok)
    monkeypatch.setattr(HealthService, "check_redis", _ok)


async def _request(method: str, path: str, host: str = "localhost", **headers: str) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url=f"http://{host}") as client:
        return await client.request(method, path, headers=headers)


async def test_cors_preflight_allows_configured_origin_with_credentials() -> None:
    response = await _request("OPTIONS", "/api/health", origin=ALLOWED_ORIGIN,
                              **{"access-control-request-method": "GET"})

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == ALLOWED_ORIGIN
    assert response.headers["access-control-allow-credentials"] == "true"


async def test_cors_ignores_unknown_origin() -> None:
    response = await _request("GET", "/api/health", origin="https://evil.example")

    assert "access-control-allow-origin" not in response.headers


async def test_untrusted_host_is_rejected() -> None:
    response = await _request("GET", "/api/health", host="evil.example")

    assert response.status_code == 400


async def test_security_headers_and_no_store_on_api() -> None:
    response = await _request("GET", "/api/health")

    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["referrer-policy"] == "no-referrer"
    assert response.headers["cache-control"] == "no-store"


async def test_request_id_is_generated_or_propagated() -> None:
    generated = await _request("GET", "/api/health")
    propagated = await _request("GET", "/api/health", **{"x-request-id": "abc-123"})

    assert len(generated.headers["x-request-id"]) == 32
    assert propagated.headers["x-request-id"] == "abc-123"
