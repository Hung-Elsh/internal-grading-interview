"""Flow tests for HR sign-in, permissions, and the candidate portal session (real DB + Redis)."""

import json
import logging

import httpx
import pytest
from fastapi import Depends, FastAPI

from app.api.authorization import AuthContext, authorize, hr
from app.core.db import get_sessionmaker
from app.core.errors import register_error_handlers
from app.core.security import hash_token
from app.models import Candidate
from test.conftest import requires_db

pytestmark = [requires_db, pytest.mark.usefixtures("seeded", "clean_redis")]

DEV_PASSWORD = "DevOnly-ChangeMe-2026"  # DEV ONLY seed password (backend/app/seed/data/users.json)
VALID_TOKEN = "dev-only-token-C9001-do-not-use-in-prod"
EXPIRED_TOKEN = "dev-only-token-C9002-expired"


async def _login(client: httpx.AsyncClient, email: str, password: str = DEV_PASSWORD) -> httpx.Response:
    return await client.post("/api/auth/login", json={"email": email, "password": password})


# ---------------- HR sign-in ----------------

async def test_login_sets_hardened_cookie_and_me_returns_permissions(client: httpx.AsyncClient) -> None:
    response = await _login(client, "lan.pham@example.com")

    assert response.status_code == 200
    set_cookie = response.headers["set-cookie"].lower()
    assert "hr_session=" in set_cookie
    assert all(flag in set_cookie for flag in ("httponly", "samesite=strict", "path=/api"))
    me = await client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json()["user_name"] == "lan.pham"
    assert me.json()["permissions"]["scores"] == {"read": True, "write": True, "create": True, "delete": False}


@pytest.mark.parametrize("email,password", [("lan.pham@example.com", "wrong-password"),
                                            ("nobody@example.com", DEV_PASSWORD)])
async def test_bad_credentials_get_the_same_generic_401(client: httpx.AsyncClient, email: str,
                                                        password: str) -> None:
    response = await _login(client, email, password)

    assert response.status_code == 401
    assert response.json() == {"detail": "Invalid email or password"}
    assert "set-cookie" not in response.headers


async def test_login_locks_after_repeated_failures(client: httpx.AsyncClient) -> None:
    for _ in range(5):
        assert (await _login(client, "minh.tran@example.com", "wrong")).status_code == 401

    locked = await _login(client, "minh.tran@example.com")  # correct password, still locked

    assert locked.status_code == 429


async def test_me_without_or_with_tampered_cookie_is_401(client: httpx.AsyncClient) -> None:
    assert (await client.get("/api/auth/me")).status_code == 401
    tampered = await client.get("/api/auth/me", headers={"Cookie": "hr_session=not.a.jwt"})
    assert tampered.status_code == 401


async def test_logout_revokes_the_session(client: httpx.AsyncClient) -> None:
    token = (await _login(client, "hr.admin@example.com")).cookies["hr_session"]

    assert (await client.post("/api/auth/logout")).status_code == 204
    replay = await client.get("/api/auth/me", headers={"Cookie": f"hr_session={token}"})
    assert replay.status_code == 401


# ---------------- permissions ----------------

def _permission_probe_app() -> FastAPI:
    probe = FastAPI()
    register_error_handlers(probe)

    @probe.get("/api/probe")
    async def probe_route(auth: AuthContext = Depends(authorize(hr(("users", "delete"))))) -> dict[str, str]:
        return {"user": auth.current_user.user_name}

    return probe


@pytest.mark.parametrize("email,expected", [("hr.admin@example.com", 200), ("cto@example.com", 403)])
async def test_require_permission(client: httpx.AsyncClient, email: str, expected: int) -> None:
    token = (await _login(client, email)).cookies["hr_session"]
    transport = httpx.ASGITransport(app=_permission_probe_app())
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as probe:
        response = await probe.get("/api/probe", headers={"Cookie": f"hr_session={token}"})

    assert response.status_code == expected
    if expected == 403:
        assert response.json() == {"detail": "Missing permission: users.delete"}


# ---------------- candidate portal ----------------

async def test_portal_link_exchange_sets_cookie_and_me_works(client: httpx.AsyncClient) -> None:
    response = await client.post("/api/portal/session", json={"token": VALID_TOKEN})

    assert response.status_code == 200
    assert response.json() == {"id": "C9001", "candidate_name": "Test Candidate One"}
    assert "portal_session=" in response.headers["set-cookie"]
    assert (await client.get("/api/portal/me")).json()["id"] == "C9001"


@pytest.mark.parametrize("token", ["x" * 32, EXPIRED_TOKEN])
async def test_wrong_or_expired_link_is_rejected(client: httpx.AsyncClient, token: str) -> None:
    response = await client.post("/api/portal/session", json={"token": token})

    assert response.status_code == 401
    assert response.json() == {"detail": "This interview link is invalid or has expired"}


async def test_sessions_cannot_cross_scopes(client: httpx.AsyncClient) -> None:
    hr_token = (await _login(client, "hr.admin@example.com")).cookies["hr_session"]
    portal_token = (await client.post("/api/portal/session", json={"token": VALID_TOKEN})).cookies["portal_session"]

    as_portal = await client.get("/api/portal/me", headers={"Cookie": f"portal_session={hr_token}"})
    as_hr = await client.get("/api/auth/me", headers={"Cookie": f"hr_session={portal_token}"})

    assert (as_portal.status_code, as_hr.status_code) == (401, 401)


async def test_reissuing_the_link_revokes_existing_portal_sessions(client: httpx.AsyncClient) -> None:
    session_token = (await client.post("/api/portal/session", json={"token": VALID_TOKEN})).cookies["portal_session"]
    cookie = {"Cookie": f"portal_session={session_token}"}
    async with get_sessionmaker()() as db:
        candidate = await db.get(Candidate, "C9001")
        original = candidate.access_token
        candidate.access_token = hash_token("a-brand-new-link-token-for-C9001")
        await db.commit()
        try:
            assert (await client.get("/api/portal/me", headers=cookie)).status_code == 401
        finally:
            candidate.access_token = original
            await db.commit()


async def test_portal_logout_revokes_the_session(client: httpx.AsyncClient) -> None:
    token = (await client.post("/api/portal/session", json={"token": VALID_TOKEN})).cookies["portal_session"]

    assert (await client.post("/api/portal/logout")).status_code == 204
    assert (await client.get("/api/portal/me", headers={"Cookie": f"portal_session={token}"})).status_code == 401


async def test_magic_link_token_never_appears_in_logs_or_responses(
    client: httpx.AsyncClient, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)

    responses = [await client.post("/api/portal/session", json={"token": t}) for t in (VALID_TOKEN, EXPIRED_TOKEN)]
    responses.append(await client.get("/api/portal/me"))

    for secret in (VALID_TOKEN, EXPIRED_TOKEN):
        assert secret not in caplog.text
        for response in responses:
            assert secret not in response.text
            assert secret not in json.dumps(dict(response.headers))
