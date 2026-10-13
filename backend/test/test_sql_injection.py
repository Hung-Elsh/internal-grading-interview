"""SQL injection tests for every user-controlled input (A2/A3; extend for A4, A5).

Each payload is sent to each injection point. A safe API answers with a normal 4xx/2xx (never
500), never bypasses auth, never stalls (time-based payloads), stores text answers literally,
and leaves the rest of the database byte-for-byte unchanged.
"""

import hashlib
import re
import time
import uuid
from collections.abc import AsyncIterator
from pathlib import Path

import httpx
import pytest
from sqlalchemy import text

from app.core.config import BACKEND_DIR
from app.core.db import get_sessionmaker
from app.main import app
from test.conftest import requires_db
from test.portal_helpers import PortalCandidate, create_candidate, delete_candidate

pytestmark = [requires_db, pytest.mark.usefixtures("seeded", "clean_redis")]

PAYLOADS = [
    "' OR '1'='1",
    "' OR 1=1 --",
    "admin@example.com'--",
    "'; DROP TABLE answers; --",
    "'; UPDATE users SET password='x'; --",
    "' UNION SELECT id, password FROM users --",
    "1; SELECT pg_sleep(3) --",
    "' OR pg_sleep(3) IS NULL --",
    "\" OR \"\"=\"",
    "%' OR '%'='",
    "\\'; DELETE FROM candidates; --",
    "Robert'); DROP TABLE candidates;--",
    "abc\x00def",  # NUL byte: Postgres rejects it in text; must be a 4xx, not a 500
]
PAYLOAD_IDS = [f"p{i}" for i in range(len(PAYLOADS))]
ROLE = "sales-executive"
MAX_SECONDS = 2.0  # pg_sleep(3) must never execute

# Tables whose content no request in this suite may change.
INTEGRITY_QUERIES = {
    "users": "SELECT id, user_name, email, password FROM users ORDER BY id",
    "user_permissions": 'SELECT user_id, permission_id, "read", "write", "create", "delete" '
                        "FROM user_permissions ORDER BY id",
    "candidates": "SELECT id, candidate_name, email, access_token FROM candidates "
                  "WHERE id NOT LIKE 'CT-%' ORDER BY id",
    "questions": "SELECT id, question_text FROM questions ORDER BY id",
    "position_roles": "SELECT id, role_name FROM position_roles ORDER BY id",
    "seed_answers": "SELECT id, transcript, submission_state FROM answers WHERE id ~ '^A[0-9]+$' ORDER BY id",
}


async def _fingerprint() -> dict[str, str]:
    async with get_sessionmaker()() as db:
        result = {}
        for name, sql in INTEGRITY_QUERIES.items():
            rows = (await db.execute(text(sql))).all()
            result[name] = hashlib.sha256(repr(rows).encode()).hexdigest()
        return result


@pytest.fixture(scope="module")
async def baseline() -> dict[str, str]:
    return await _fingerprint()


@pytest.fixture
async def cand_client() -> AsyncIterator[tuple[httpx.AsyncClient, PortalCandidate]]:
    candidate = await create_candidate()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        assert (await client.post("/api/portal/session", json={"token": candidate.token})).status_code == 200
        assert (await client.post("/api/portal/sessions", json={"role_id": ROLE})).status_code == 200
        try:
            yield client, candidate
        finally:
            await delete_candidate(candidate)


@pytest.fixture
async def anon_client() -> AsyncIterator[httpx.AsyncClient]:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        yield client


async def _timed(coro) -> httpx.Response:  # type: ignore[no-untyped-def]
    started = time.perf_counter()
    response = await coro
    assert time.perf_counter() - started < MAX_SECONDS, "request stalled: time-based injection?"
    return response


def _assert_safe(response: httpx.Response, *, allowed: set[int]) -> None:
    assert response.status_code != 500, response.text
    assert response.status_code in allowed, f"{response.status_code}: {response.text}"


# ---------------- A2: public inputs ----------------

@pytest.mark.parametrize("payload", PAYLOADS, ids=PAYLOAD_IDS)
@pytest.mark.parametrize("field", ["email", "password"])
async def test_login_fields(anon_client: httpx.AsyncClient, baseline: dict[str, str], payload: str,
                            field: str) -> None:
    body = {"email": "hr.admin@example.com", "password": "wrong"} | {field: payload}

    response = await _timed(anon_client.post("/api/auth/login", json=body))

    _assert_safe(response, allowed={401, 422})  # never 200: no auth bypass
    assert "hr_session" not in response.cookies
    assert await _fingerprint() == baseline


@pytest.mark.parametrize("payload", PAYLOADS, ids=PAYLOAD_IDS)
async def test_magic_link_token(anon_client: httpx.AsyncClient, baseline: dict[str, str], payload: str) -> None:
    response = await _timed(anon_client.post("/api/portal/session", json={"token": payload.ljust(16, "x")}))

    _assert_safe(response, allowed={401, 422})
    assert "portal_session" not in response.cookies
    assert await _fingerprint() == baseline


# ---------------- A3: candidate inputs ----------------

@pytest.mark.parametrize("payload", PAYLOADS, ids=PAYLOAD_IDS)
async def test_role_id_in_body_query_and_path(cand_client: tuple[httpx.AsyncClient, PortalCandidate],
                                              baseline: dict[str, str], payload: str) -> None:
    client, _ = cand_client
    requests = [
        client.post("/api/portal/sessions", json={"role_id": payload}),
        client.get("/api/portal/questions", params={"role": payload, "index": 1}),
        client.get("/api/portal/results", params={"role": payload}),
        client.post(f"/api/portal/sessions/{httpx.URL(payload).raw_path.decode()}/submit")
        if "\x00" not in payload else client.post("/api/portal/sessions/%00/submit"),
    ]
    for request in requests:
        _assert_safe(await _timed(request), allowed={404, 409, 422})
    assert await _fingerprint() == baseline


@pytest.mark.parametrize("payload", PAYLOADS, ids=PAYLOAD_IDS)
@pytest.mark.parametrize("field", ["role_id", "question_id"])
async def test_answer_identifier_fields(cand_client: tuple[httpx.AsyncClient, PortalCandidate],
                                        baseline: dict[str, str], payload: str, field: str) -> None:
    client, _ = cand_client
    form = {"role_id": ROLE, "question_id": "Q1", "answer_type": "text", "text": "fine"} | {field: payload}

    response = await _timed(client.post("/api/portal/answers", headers={"Idempotency-Key": uuid.uuid4().hex},
                                        data=form))

    _assert_safe(response, allowed={404, 409, 422})
    assert await _fingerprint() == baseline


@pytest.mark.parametrize("payload", PAYLOADS, ids=PAYLOAD_IDS)
async def test_idempotency_key_header(cand_client: tuple[httpx.AsyncClient, PortalCandidate],
                                      baseline: dict[str, str], payload: str) -> None:
    client, _ = cand_client
    key = payload.ljust(8, "x").replace("\x00", "\\0")  # HTTP headers cannot carry NUL bytes

    response = await _timed(client.post("/api/portal/answers", headers={"Idempotency-Key": key},
                                        data={"role_id": ROLE, "question_id": "Q1", "answer_type": "text",
                                              "text": "header test"}))

    _assert_safe(response, allowed={201, 422})
    assert await _fingerprint() == baseline


@pytest.mark.parametrize("payload", [p for p in PAYLOADS if "\x00" not in p], ids=PAYLOAD_IDS[:-1])
async def test_text_answer_is_stored_literally(cand_client: tuple[httpx.AsyncClient, PortalCandidate],
                                               baseline: dict[str, str], payload: str) -> None:
    client, _ = cand_client

    saved = await _timed(client.post("/api/portal/answers", headers={"Idempotency-Key": uuid.uuid4().hex},
                                     data={"role_id": ROLE, "question_id": "Q1", "answer_type": "text",
                                           "text": payload}))
    reloaded = await client.get("/api/portal/questions", params={"role": ROLE, "index": 1})

    _assert_safe(saved, allowed={201})
    assert reloaded.json()["answer"]["text"] == payload.strip()  # data, not code
    assert await _fingerprint() == baseline


async def test_text_answer_with_nul_byte_is_rejected_cleanly(
        cand_client: tuple[httpx.AsyncClient, PortalCandidate], baseline: dict[str, str]) -> None:
    client, _ = cand_client

    response = await client.post("/api/portal/answers", headers={"Idempotency-Key": uuid.uuid4().hex},
                                 data={"role_id": ROLE, "question_id": "Q1", "answer_type": "text",
                                       "text": "before\x00after"})

    _assert_safe(response, allowed={422})
    assert await _fingerprint() == baseline


@pytest.mark.parametrize("payload", PAYLOADS, ids=PAYLOAD_IDS)
async def test_audio_filename(cand_client: tuple[httpx.AsyncClient, PortalCandidate], baseline: dict[str, str],
                              payload: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "audio_storage_dir", tmp_path)
    client, _ = cand_client
    m4a = b"\x00\x00\x00\x20ftypM4A " + b"\x00" * 64

    response = await _timed(client.post(
        "/api/portal/answers", headers={"Idempotency-Key": uuid.uuid4().hex},
        data={"role_id": ROLE, "question_id": "Q2", "answer_type": "audio"},
        files={"audio": (f"{payload}.m4a".replace("\x00", ""), m4a, "audio/mp4")}))

    _assert_safe(response, allowed={201, 422})
    assert all(re.fullmatch(r"[a-z0-9-]+-\d{14}(-\d+)?\.m4a", p.name) for p in tmp_path.iterdir())
    assert await _fingerprint() == baseline


# ---------------- static guard ----------------

RAW_SQL_PATTERNS = [
    re.compile(r"""(text|execute|exec_driver_sql)\(\s*f["']"""),  # f-string SQL
    re.compile(r"""(text|execute|exec_driver_sql)\(\s*["'][^"']*["']\s*(%|\.format\()"""),  # % / .format
]
# CREATE DATABASE cannot take bind parameters; the identifier comes from our own config and is quoted.
ALLOWED_FILES = {Path("app/scripts/create_databases.py")}


def test_app_code_never_builds_sql_from_strings() -> None:
    offenders = []
    for path in sorted((BACKEND_DIR / "app").rglob("*.py")):
        relative = path.relative_to(BACKEND_DIR)
        if relative in ALLOWED_FILES:
            continue
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            if any(p.search(line) for p in RAW_SQL_PATTERNS):
                offenders.append(f"{relative}:{number}: {line.strip()}")

    assert offenders == [], "Use bound parameters / the ORM, never string-built SQL:\n" + "\n".join(offenders)
