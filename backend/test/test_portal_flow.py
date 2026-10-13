"""Flow tests for the candidate portal (A3) against the real DB + Redis."""

import re
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest
from sqlalchemy import func, select

from app.core.config import get_settings
from app.core.db import get_sessionmaker
from app.models import Answer, AnswerSession, CandidateResult, Mail
from app.models.enums import ResultOutcome
from test.conftest import requires_db
from test.portal_helpers import (
    PortalCandidate,
    audio_answer,
    candidate_fixture,
    create_candidate,
    delete_candidate,
    sign_in,
    text_answer,
)

pytestmark = [requires_db, pytest.mark.usefixtures("seeded", "clean_redis")]

ROLE = "sales-executive"  # Q1-Q6
BACKEND = "backend-engineer"  # Q1-Q6 + BE-Q7


@pytest.fixture
async def cand(client: httpx.AsyncClient) -> AsyncIterator[PortalCandidate]:
    async for candidate in candidate_fixture():
        await sign_in(client, candidate)
        yield candidate


@pytest.fixture(autouse=True)
def upload_dir(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    monkeypatch.setattr(get_settings(), "audio_storage_dir", tmp_path)
    return tmp_path


def _key() -> dict[str, str]:
    return {"Idempotency-Key": uuid.uuid4().hex}


async def _start(client: httpx.AsyncClient, role: str = ROLE) -> dict:
    response = await client.post("/api/portal/sessions", json={"role_id": role})
    assert response.status_code == 200, response.text
    return response.json()


async def _count(model: type, **where: str) -> int:
    async with get_sessionmaker()() as db:
        stmt = select(func.count()).select_from(model)
        for column, value in where.items():
            stmt = stmt.where(getattr(model, column) == value)
        return int(await db.scalar(stmt) or 0)


# ---------------- roles & sessions ----------------

async def test_roles_list_shows_progress_per_role(client: httpx.AsyncClient, cand: PortalCandidate) -> None:
    roles = {r["role_id"]: r for r in (await client.get("/api/portal/roles")).json()}

    assert len(roles) == 5
    assert roles[BACKEND]["question_count"] == 7 and roles[ROLE]["question_count"] == 6
    assert {r["status"] for r in roles.values()} == {"not_started"}


async def test_start_session_is_idempotent(client: httpx.AsyncClient, cand: PortalCandidate) -> None:
    first, second = await _start(client), await _start(client)

    assert first == second == {"role_id": ROLE, "role_name": "Sales Executive", "status": "in_progress",
                               "question_count": 6, "answered_count": 0, "next_index": 1}
    assert await _count(AnswerSession, candidate_id=cand.id) == 1


async def test_unknown_role_is_404(client: httpx.AsyncClient, cand: PortalCandidate) -> None:
    assert (await client.post("/api/portal/sessions", json={"role_id": "astronaut"})).status_code == 404


# ---------------- questions ----------------

async def test_question_requires_started_session(client: httpx.AsyncClient, cand: PortalCandidate) -> None:
    response = await client.get("/api/portal/questions", params={"role": ROLE, "index": 1})

    assert response.status_code == 409


async def test_reload_returns_the_same_question_and_saved_answer(client: httpx.AsyncClient,
                                                                 cand: PortalCandidate) -> None:
    await _start(client)
    first = (await client.get("/api/portal/questions", params={"role": ROLE, "index": 2})).json()
    await client.post("/api/portal/answers", headers=_key(), **text_answer(ROLE, "Q2", "My answer"))
    reloaded = (await client.get("/api/portal/questions", params={"role": ROLE, "index": 2})).json()

    assert first["question"] == reloaded["question"] and first["question"]["id"] == "Q2"
    assert (first["index"], first["total"], first["answer"]) == (2, 6, None)
    assert reloaded["answer"]["text"] == "My answer"
    assert "rubric" not in str(reloaded)  # grading guide is never shown to candidates


@pytest.mark.parametrize("index,status", [(7, 404), (0, 422)])
async def test_question_index_out_of_range(client: httpx.AsyncClient, cand: PortalCandidate,
                                           index: int, status: int) -> None:
    await _start(client)

    response = await client.get("/api/portal/questions", params={"role": ROLE, "index": index})

    assert response.status_code == status


async def test_backend_role_has_its_own_seventh_question(client: httpx.AsyncClient, cand: PortalCandidate) -> None:
    await _start(client, BACKEND)

    q7 = (await client.get("/api/portal/questions", params={"role": BACKEND, "index": 7})).json()

    assert q7["question"]["id"] == "BE-Q7"


# ---------------- answers ----------------

async def test_double_submit_with_same_key_creates_one_row(client: httpx.AsyncClient, cand: PortalCandidate) -> None:
    await _start(client)
    headers = _key()

    first = await client.post("/api/portal/answers", headers=headers, **text_answer(ROLE, "Q1", "Answer"))
    replay = await client.post("/api/portal/answers", headers=headers, **text_answer(ROLE, "Q1", "Answer"))

    assert (first.status_code, replay.status_code) == (201, 200)
    assert first.json()["id"] == replay.json()["id"]
    assert await _count(Answer, candidate_id=cand.id) == 1


async def test_same_content_with_new_key_is_not_a_second_answer(client: httpx.AsyncClient,
                                                                cand: PortalCandidate) -> None:
    await _start(client)

    first = await client.post("/api/portal/answers", headers=_key(), **text_answer(ROLE, "Q1", "Same"))
    again = await client.post("/api/portal/answers", headers=_key(), **text_answer(ROLE, "Q1", "  Same  "))

    assert again.status_code == 200 and again.json()["id"] == first.json()["id"]
    assert await _count(Answer, candidate_id=cand.id) == 1


async def test_changed_answer_supersedes_the_previous_one(client: httpx.AsyncClient, cand: PortalCandidate) -> None:
    await _start(client)

    old = (await client.post("/api/portal/answers", headers=_key(), **text_answer(ROLE, "Q3", "v1"))).json()
    new = (await client.post("/api/portal/answers", headers=_key(), **text_answer(ROLE, "Q3", "v2"))).json()

    async with get_sessionmaker()() as db:
        states = dict((await db.execute(select(Answer.id, Answer.submission_state)
                                        .where(Answer.candidate_id == cand.id))).all())
    assert states == {old["id"]: "superseded", new["id"]: "counted"}
    roles = {r["role_id"]: r for r in (await client.get("/api/portal/roles")).json()}
    assert roles[ROLE]["answered_count"] == 1


async def test_reusing_a_key_for_different_content_is_409(client: httpx.AsyncClient, cand: PortalCandidate) -> None:
    await _start(client)
    headers = _key()
    await client.post("/api/portal/answers", headers=headers, **text_answer(ROLE, "Q1", "one"))

    response = await client.post("/api/portal/answers", headers=headers, **text_answer(ROLE, "Q1", "two"))

    assert response.status_code == 409


@pytest.mark.parametrize("text,message", [("   ", "empty"), ("x" * 10_001, "longer than")], ids=["blank", "too-long"])
async def test_invalid_text_is_422(client: httpx.AsyncClient, cand: PortalCandidate, text: str, message: str) -> None:
    await _start(client)

    response = await client.post("/api/portal/answers", headers=_key(), **text_answer(ROLE, "Q1", text))

    assert response.status_code == 422 and message in response.json()["detail"]


async def test_audio_answer_is_stored(client: httpx.AsyncClient, cand: PortalCandidate, upload_dir: Path) -> None:
    await _start(client)

    response = await client.post("/api/portal/answers", headers=_key(), **audio_answer(ROLE, "Q4"))

    assert response.status_code == 201
    body = response.json()
    assert (body["answer_type"], body["has_audio"], body["text"]) == ("audio", True, None)
    (stored,) = list(upload_dir.iterdir())
    name = re.fullmatch(r"test-[0-9a-f]{10}-(\d{14})\.m4a", stored.name)  # <candidate-name>-<UTC second>
    assert name is not None, stored.name


@pytest.mark.parametrize("name,data,ctype", [("a.exe", b"MZ" * 40, "application/octet-stream"),
                                             ("a.m4a", b"<script>alert(1)</script>", "audio/mp4")],
                         ids=["exe", "fake-m4a"])
async def test_bad_audio_file_is_422_and_nothing_is_kept(client: httpx.AsyncClient, cand: PortalCandidate,
                                                         upload_dir: Path, name: str, data: bytes,
                                                         ctype: str) -> None:
    await _start(client)

    response = await client.post("/api/portal/answers", headers=_key(),
                                 **audio_answer(ROLE, "Q4", data=data, name=name, content_type=ctype))

    assert response.status_code == 422
    assert list(upload_dir.iterdir()) == []
    assert await _count(Answer, candidate_id=cand.id) == 0


async def test_missing_idempotency_key_is_422(client: httpx.AsyncClient, cand: PortalCandidate) -> None:
    await _start(client)

    response = await client.post("/api/portal/answers", **text_answer(ROLE, "Q1", "x"))

    assert response.status_code == 422


async def test_question_from_another_role_is_404(client: httpx.AsyncClient, cand: PortalCandidate) -> None:
    await _start(client)

    response = await client.post("/api/portal/answers", headers=_key(), **text_answer(ROLE, "BE-Q7", "x"))

    assert response.status_code == 404


# ---------------- finish, mails, results ----------------

async def _answer_all(client: httpx.AsyncClient, role: str = ROLE) -> None:
    for i in range(1, 7):
        response = await client.post("/api/portal/answers", headers=_key(), **text_answer(role, f"Q{i}", f"a{i}"))
        assert response.status_code == 201


async def test_finish_requires_every_question(client: httpx.AsyncClient, cand: PortalCandidate) -> None:
    await _start(client)
    await client.post("/api/portal/answers", headers=_key(), **text_answer(ROLE, "Q1", "only one"))

    response = await client.post(f"/api/portal/sessions/{ROLE}/submit")

    assert response.status_code == 409 and "[2, 3, 4, 5, 6]" in response.json()["detail"]


async def test_finish_locks_the_session_and_sends_mock_mails(client: httpx.AsyncClient,
                                                             cand: PortalCandidate) -> None:
    await _start(client)
    await _answer_all(client)

    finished = await client.post(f"/api/portal/sessions/{ROLE}/submit")
    again = await client.post(f"/api/portal/sessions/{ROLE}/submit")
    late = await client.post("/api/portal/answers", headers=_key(), **text_answer(ROLE, "Q1", "late edit"))

    assert finished.json()["status"] == again.json()["status"] == "submitted"
    assert late.status_code == 409
    async with get_sessionmaker()() as db:
        mails = (await db.scalars(select(Mail).where(Mail.to_address == cand.email))).all()
    assert len(mails) == 7 and all(m.is_mock for m in mails)  # 6 "received" + 1 "submitted"
    assert sum("submitted" in m.subject for m in mails) == 1


async def test_result_is_pending_until_hr_publishes(client: httpx.AsyncClient, cand: PortalCandidate) -> None:
    pending = (await client.get("/api/portal/results", params={"role": ROLE})).json()
    async with get_sessionmaker()() as db:
        db.add(CandidateResult(candidate_id=cand.id, role_id=ROLE, outcome=ResultOutcome.ADVANCED,
                               reason="Clear, specific answers.", published_by="U-HR-ADMIN",
                               published_at=datetime.now(UTC)))
        await db.commit()

    published = (await client.get("/api/portal/results", params={"role": ROLE})).json()

    assert (pending["status"], pending["outcome"]) == ("pending", None)
    assert (published["status"], published["outcome"], published["reason"]) == (
        "published", "advanced", "Clear, specific answers.")


async def test_candidates_cannot_see_each_others_sessions(client: httpx.AsyncClient, cand: PortalCandidate) -> None:
    await _start(client)
    await client.post("/api/portal/answers", headers=_key(), **text_answer(ROLE, "Q1", "private"))
    other = await create_candidate()
    try:
        await sign_in(client, other)  # cookie now belongs to the other candidate
        response = await client.get("/api/portal/questions", params={"role": ROLE, "index": 1})
        roles = (await client.get("/api/portal/roles")).json()
    finally:
        await delete_candidate(other)

    assert response.status_code == 409  # other candidate has no session for this role
    assert all(r["answered_count"] == 0 for r in roles)
