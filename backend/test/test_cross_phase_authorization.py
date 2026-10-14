"""Cross-phase Chain-of-Responsibility tests.

A2 (sessions, revocation, link binding, scopes) x A3 (portal endpoints) x A4 (HR pages) x A5 (AI
scoring jobs, HR transcripts): every route runs its authorization chain first; a rejected request
never reaches the endpoint, touches data, or queues a scoring job.
"""

import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest
from sqlalchemy import func, select

from app.core.config import get_settings
from app.core.db import get_sessionmaker
from app.core.redis import get_redis
from app.core.security import hash_token
from app.main import app
from app.models import Answer, AnswerSession, Candidate, ScoringJob
from test.conftest import requires_db
from test.portal_helpers import M4A, PortalCandidate, create_candidate, delete_candidate

pytestmark = [requires_db, pytest.mark.usefixtures("seeded")]

DEV_PASSWORD = "DevOnly-ChangeMe-2026"  # DEV ONLY seed password
ROLE = "sales-executive"


async def _call(method: str, path: str, cookie: str | None = None, **kwargs: object) -> httpx.Response:
    """Fresh client per call: no cookie jar, so each request carries exactly one identity."""
    headers = {"Cookie": cookie} if cookie else {}
    headers |= kwargs.pop("headers", {})  # type: ignore[arg-type]
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        return await client.request(method, path, headers=headers, **kwargs)  # type: ignore[arg-type]


async def _portal_token(candidate: PortalCandidate) -> str:
    response = await _call("POST", "/api/portal/session", json={"token": candidate.token})
    assert response.status_code == 200, response.text
    return response.cookies["portal_session"]


async def _hr_token(email: str) -> str:
    response = await _call("POST", "/api/auth/login", json={"email": email, "password": DEV_PASSWORD})
    assert response.status_code == 200, response.text
    return response.cookies["hr_session"]


async def _update_candidate(candidate_id: str, **values: object) -> None:
    async with get_sessionmaker()() as db:
        row = await db.get(Candidate, candidate_id)
        for key, value in values.items():
            setattr(row, key, value)
        await db.commit()


@dataclass(frozen=True)
class Identities:
    cookies: dict[str, str | None]  # identity name -> Cookie header
    candidates: list[PortalCandidate]


@pytest.fixture(scope="module")
async def identities() -> AsyncIterator[Identities]:
    """Every kind of caller the chain must tell apart, built once for the module."""
    await get_redis().flushdb()
    valid, expired, reissued, logged_out = [await create_candidate() for _ in range(4)]
    hr = await _hr_token("lan.pham@example.com")
    hr_logged_out = await _hr_token("hr.admin@example.com")
    await _call("POST", "/api/auth/logout", cookie=f"hr_session={hr_logged_out}")
    hr_admin = await _hr_token("hr.admin@example.com")  # a new, separate session for the same user
    tokens = {name: await _portal_token(c) for name, c in
              {"valid": valid, "expired": expired, "reissued": reissued, "logged_out": logged_out}.items()}
    await _call("POST", "/api/portal/logout", cookie=f"portal_session={tokens['logged_out']}")
    await _update_candidate(expired.id, token_expires_at=datetime.now(UTC) - timedelta(minutes=1))
    await _update_candidate(reissued.id, access_token=hash_token(f"reissued-{uuid.uuid4().hex}"))
    cookies = {
        "anonymous": None,
        "tampered": "portal_session=not.a.jwt; hr_session=not.a.jwt",
        "hr": f"hr_session={hr}",  # lan.pham: answers r, scores rwc, scoring_jobs rw, results r
        "hr_admin": f"hr_session={hr_admin}",  # every permission
        "hr_logged_out": f"hr_session={hr_logged_out}",
        "hr_token_as_portal_cookie": f"portal_session={hr}",
        "candidate": f"portal_session={tokens['valid']}",
        "candidate_token_as_hr_cookie": f"hr_session={tokens['valid']}",
        "candidate_link_expired": f"portal_session={tokens['expired']}",
        "candidate_link_reissued": f"portal_session={tokens['reissued']}",
        "candidate_logged_out": f"portal_session={tokens['logged_out']}",
    }
    yield Identities(cookies, [valid, expired, reissued, logged_out])
    for candidate in (valid, expired, reissued, logged_out):
        await delete_candidate(candidate)


# (method, path, request kwargs). Logout routes are excluded from "allowed" runs: they would
# revoke the shared identity. Their allowed path is covered in test_auth_flow.py.
PUBLIC_ROUTES = [
    ("GET", "/api/health", {}),
    ("POST", "/api/auth/login", {"json": {}}),
    ("POST", "/api/portal/session", {"json": {}}),
]
HR_ROUTES = [("GET", "/api/auth/me", {})]
CANDIDATE_ROUTES = [
    ("GET", "/api/portal/me", {}),
    ("GET", "/api/portal/roles", {}),
    ("POST", "/api/portal/sessions", {"json": {"role_id": ROLE}}),
    ("GET", "/api/portal/questions", {"params": {"role": ROLE, "index": 1}}),
    ("POST", "/api/portal/answers", {"headers": {"Idempotency-Key": "k" * 16},
                                     "data": {"role_id": ROLE, "question_id": "Q1", "answer_type": "text",
                                              "text": "x"}}),
    ("POST", f"/api/portal/sessions/{ROLE}/submit", {}),
    ("GET", "/api/portal/results", {"params": {"role": ROLE}}),
]
LOGOUT_ROUTES = [("POST", "/api/auth/logout", "hr"), ("POST", "/api/portal/logout", "candidate")]

ALL_IDENTITIES = ["anonymous", "tampered", "hr", "hr_admin", "hr_logged_out", "hr_token_as_portal_cookie", "candidate",
                  "candidate_token_as_hr_cookie", "candidate_link_expired", "candidate_link_reissued",
                  "candidate_logged_out"]
DENIED = {401, 403}


def _route_id(route: tuple) -> str:
    return f"{route[0]} {route[1]}"


# ---------------- the matrix ----------------

@pytest.mark.parametrize("route", PUBLIC_ROUTES, ids=_route_id)
@pytest.mark.parametrize("who", ALL_IDENTITIES)
async def test_public_routes_never_block_on_identity(identities: Identities, route: tuple, who: str) -> None:
    method, path, kwargs = route

    response = await _call(method, path, identities.cookies[who], **kwargs)

    assert response.status_code not in DENIED  # 200/422 depending on the body, never an auth error


@pytest.mark.parametrize("route", HR_ROUTES, ids=_route_id)
@pytest.mark.parametrize("who", ALL_IDENTITIES)
async def test_hr_routes_admit_only_an_active_hr_session(identities: Identities, route: tuple, who: str) -> None:
    method, path, kwargs = route

    response = await _call(method, path, identities.cookies[who], **kwargs)

    if who in HR_USERS:
        assert response.status_code == 200
    else:
        assert response.status_code == 401, f"{who} must be rejected by the chain"


# A4 HR routes: (method, path, kwargs, required permission). Allowed calls are built to pass the
# chain and then stop in the endpoint (422 body / 404 id), so the matrix never changes data.
HR_A4_ROUTES = [
    ("GET", "/api/hr/roles", {}, "answers.read"),
    ("GET", "/api/hr/answers/tree", {}, "answers.read"),
    ("GET", "/api/hr/answers/A001", {}, "answers.read"),
    ("GET", "/api/hr/answers/A001/audio", {}, "answers.read"),
    ("POST", "/api/hr/answers/A001/scores", {"json": {"score": 9}}, "scores.create"),
    ("GET", "/api/hr/candidates", {}, "candidates.read"),
    ("POST", "/api/hr/candidates/NO-SUCH-CANDIDATE/link", {}, "candidates.write"),
    ("GET", "/api/hr/candidates/C2041/result", {"params": {"role": "backend-engineer"}}, "results.read"),
    ("POST", "/api/hr/candidates/C2041/result", {"json": {}}, "results.create"),
]
# A5: AI scoring jobs and HR transcripts (same rule: allowed calls stop at a 404/422, no data changes).
HR_A5_ROUTES = [
    ("GET", "/api/hr/jobs", {"params": {"status": "not-a-status"}}, "scoring_jobs.read"),
    ("POST", "/api/hr/jobs/NO-SUCH-JOB/retry", {}, "scoring_jobs.write"),
    ("PUT", "/api/hr/answers/A031/transcript", {"json": {}}, "answers.write"),
]
GRANTS = {
    "hr": {"answers.read", "scores.read", "scores.write", "scores.create", "scoring_jobs.read",
           "scoring_jobs.write", "results.read"},
    "hr_admin": {f"{p}.{a}" for p in ("answers", "scores", "scoring_jobs", "results", "users", "candidates")
                 for a in ("read", "write", "create", "delete")},
}
HR_USERS = set(GRANTS)


@pytest.mark.parametrize("route", HR_A4_ROUTES + HR_A5_ROUTES, ids=_route_id)
@pytest.mark.parametrize("who", ALL_IDENTITIES)
async def test_hr_routes_check_session_then_permission(identities: Identities, route: tuple, who: str) -> None:
    method, path, kwargs, permission = route

    response = await _call(method, path, identities.cookies[who], **kwargs)

    if who not in HR_USERS:
        assert response.status_code == 401, f"{who}: no live HR session -> chain stops at authentication"
    elif permission not in GRANTS[who]:
        assert response.status_code == 403, f"{who} lacks {permission} -> chain stops at RequirePermission"
        assert response.json()["detail"] == f"Missing permission: {permission}"
    else:
        assert response.status_code not in DENIED, f"{who} has {permission} -> reaches the endpoint"


async def test_session_failure_wins_over_missing_permission(identities: Identities) -> None:
    """Chain order: authentication is checked before permissions, so a dead session is 401, never 403."""
    response = await _call("GET", "/api/hr/candidates", identities.cookies["hr_logged_out"])

    assert response.status_code == 401


@pytest.mark.parametrize("route", CANDIDATE_ROUTES, ids=_route_id)
@pytest.mark.parametrize("who", ALL_IDENTITIES)
async def test_candidate_routes_admit_only_a_live_portal_session(identities: Identities, route: tuple,
                                                                 who: str) -> None:
    method, path, kwargs = route

    response = await _call(method, path, identities.cookies[who], **kwargs)

    if who == "candidate":
        assert response.status_code not in DENIED  # reaches the endpoint (200/201/409/... by business rules)
    else:
        assert response.status_code == 401, f"{who} must be rejected by the chain"


OWNERS = {"hr": HR_USERS, "candidate": {"candidate"}}  # live sessions that logout would really revoke
LOGOUT_CASES = [(method, path, who) for method, path, owner in LOGOUT_ROUTES
                for who in ALL_IDENTITIES if who not in OWNERS[owner]]


@pytest.mark.parametrize("method,path,who", LOGOUT_CASES, ids=lambda v: str(v))
async def test_logout_routes_reject_everyone_without_a_live_session(identities: Identities, method: str,
                                                                    path: str, who: str) -> None:
    response = await _call(method, path, identities.cookies[who])

    assert response.status_code == 401


# ---------------- chain order & short-circuit ----------------

async def test_chain_runs_before_request_validation() -> None:
    """Anonymous + malformed request: the chain answers first (401), not validation (422)."""
    response = await _call("POST", "/api/portal/answers", data={"answer_type": "not-a-type"})

    assert response.status_code == 401


async def test_rejected_upload_never_reaches_storage_or_db(identities: Identities, tmp_path: Path,
                                                           monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "audio_storage_dir", tmp_path)
    before = await _answer_count()

    for who in ("anonymous", "hr", "candidate_link_expired", "candidate_link_reissued", "candidate_logged_out"):
        response = await _call(
            "POST", "/api/portal/answers", identities.cookies[who], headers={"Idempotency-Key": uuid.uuid4().hex},
            data={"role_id": ROLE, "question_id": "Q1", "answer_type": "audio"},
            files={"audio": ("a.m4a", M4A, "audio/mp4")})
        assert response.status_code == 401

    assert list(tmp_path.iterdir()) == []
    assert await _answer_count() == before


async def test_rejected_identities_never_queue_scoring_jobs(identities: Identities) -> None:
    """A2 x A3 x A5: a submission or transcript the chain rejects creates no job and no suggestion."""
    before = await _job_count()

    for who in ("anonymous", "tampered", "hr", "candidate_link_expired", "candidate_link_reissued",
                "candidate_logged_out"):
        submit = await _call("POST", "/api/portal/answers", identities.cookies[who],
                             headers={"Idempotency-Key": uuid.uuid4().hex},
                             data={"role_id": ROLE, "question_id": "Q1", "answer_type": "text", "text": "x"})
        assert submit.status_code == 401
    for who in ("anonymous", "candidate", "hr"):  # hr = lan.pham: no answers.write
        transcript = await _call("PUT", "/api/hr/answers/A031/transcript", identities.cookies[who],
                                 json={"transcript": "typed by someone without the right"})
        assert transcript.status_code in DENIED

    assert await _job_count() == before


async def test_portal_session_cannot_be_started_by_a_rejected_identity(identities: Identities) -> None:
    expired = identities.candidates[1]

    await _call("POST", "/api/portal/sessions", identities.cookies["candidate_link_expired"], json={"role_id": ROLE})

    async with get_sessionmaker()() as db:
        count = await db.scalar(select(func.count()).select_from(AnswerSession)
                                .where(AnswerSession.candidate_id == expired.id))
    assert count == 0


# ---------------- A2 events in the middle of an A3 flow ----------------

@pytest.mark.parametrize("event", ["link_expires", "link_reissued"])
async def test_a2_revocation_mid_interview_blocks_further_a3_writes(event: str) -> None:
    candidate = await create_candidate()
    try:
        cookie = f"portal_session={await _portal_token(candidate)}"
        await _call("POST", "/api/portal/sessions", cookie, json={"role_id": ROLE})
        first = await _call("POST", "/api/portal/answers", cookie, headers={"Idempotency-Key": uuid.uuid4().hex},
                            data={"role_id": ROLE, "question_id": "Q1", "answer_type": "text", "text": "kept"})
        assert first.status_code == 201

        if event == "link_expires":
            await _update_candidate(candidate.id, token_expires_at=datetime.now(UTC) - timedelta(seconds=1))
        else:
            await _update_candidate(candidate.id, access_token=hash_token(uuid.uuid4().hex))

        blocked = await _call("POST", "/api/portal/answers", cookie, headers={"Idempotency-Key": uuid.uuid4().hex},
                              data={"role_id": ROLE, "question_id": "Q2", "answer_type": "text", "text": "lost"})
        read = await _call("GET", "/api/portal/questions", cookie, params={"role": ROLE, "index": 1})

        assert (blocked.status_code, read.status_code) == (401, 401)
        async with get_sessionmaker()() as db:
            texts = (await db.scalars(select(Answer.transcript).where(Answer.candidate_id == candidate.id))).all()
        assert texts == ["kept"]  # earlier work is preserved; nothing written after revocation
    finally:
        await delete_candidate(candidate)


async def test_hr_logout_does_not_affect_candidate_sessions(identities: Identities) -> None:
    """Revocation is per session (jti): one identity's logout never revokes another's."""
    hr = await _hr_token("minh.tran@example.com")
    await _call("POST", "/api/auth/logout", cookie=f"hr_session={hr}")

    response = await _call("GET", "/api/portal/me", identities.cookies["candidate"])

    assert response.status_code == 200


async def _job_count() -> int:
    async with get_sessionmaker()() as db:
        return int(await db.scalar(select(func.count()).select_from(ScoringJob)) or 0)


async def _answer_count() -> int:
    async with get_sessionmaker()() as db:
        return int(await db.scalar(select(func.count()).select_from(Answer)) or 0)
