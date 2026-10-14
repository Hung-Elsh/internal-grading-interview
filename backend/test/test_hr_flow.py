"""Flow tests for HR pages (A4): tree, detail, audio, scoring, candidates/links, results."""

import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
import pytest
from sqlalchemy import delete, select, update

from app.core.db import get_sessionmaker
from app.core.errors import NotFound
from app.core.text import like_pattern
from app.main import app
from app.models import Answer, CandidateResult, HrScoreEvent, Mail
from app.seed.runner import SeedPaths
from app.services.audio_storage import AudioStorage
from test.conftest import requires_db
from test.portal_helpers import candidate_fixture, sign_in, text_answer

pytestmark = [requires_db, pytest.mark.usefixtures("seeded", "clean_redis")]

DEV_PASSWORD = "DevOnly-ChangeMe-2026"  # DEV ONLY seed password
ROLE = "sales-executive"


@pytest.fixture(autouse=True)
async def _reset_scores() -> AsyncIterator[None]:
    yield
    async with get_sessionmaker()() as db:
        await db.execute(delete(HrScoreEvent))
        await db.execute(delete(CandidateResult))
        await db.execute(update(Answer).values(score=None, reason=None, grading_hr_user_id=None))
        await db.commit()


@asynccontextmanager
async def _client_as(email: str) -> AsyncIterator[httpx.AsyncClient]:
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://localhost") as client:
        response = await client.post("/api/auth/login", json={"email": email, "password": DEV_PASSWORD})
        assert response.status_code == 200, response.text
        yield client


@pytest.fixture
async def admin() -> AsyncIterator[httpx.AsyncClient]:
    async with _client_as("hr.admin@example.com") as client:
        yield client


@pytest.fixture
async def lan() -> AsyncIterator[httpx.AsyncClient]:
    async with _client_as("lan.pham@example.com") as client:
        yield client


async def _score(client: httpx.AsyncClient, answer_id: str, score: int, reason: str = "Fits the guide") -> httpx.Response:
    return await client.post(f"/api/hr/answers/{answer_id}/scores", json={"score": score, "reason": reason})


# ---------------- tree ----------------

async def test_roles_list_for_the_filter(lan: httpx.AsyncClient) -> None:
    roles = (await lan.get("/api/hr/roles")).json()

    assert [r["role_name"] for r in roles] == sorted(r["role_name"] for r in roles)
    assert {r["role_id"] for r in roles} >= {"backend-engineer", ROLE}


async def test_tree_groups_by_role_and_candidate_with_counted_answers_only(lan: httpx.AsyncClient) -> None:
    tree = {r["role_id"]: r for r in (await lan.get("/api/hr/answers/tree")).json()}

    sales = {c["candidate_id"]: c for c in tree[ROLE]["candidates"]}
    assert [a["answer_id"] for a in sales["C2052"]["answers"]] == ["A023"]  # A022 superseded
    assert sales["C2052"]["question_count"] == 6 and sales["C2052"]["scored_count"] == 0
    assert set(tree) == {"backend-engineer", "customer-success-associate", "finance-analyst",
                         "marketing-coordinator", ROLE}


async def test_tree_filters_by_role_search_and_unscored(lan: httpx.AsyncClient) -> None:
    name = (await lan.get("/api/hr/answers/A001")).json()["candidate"]["name"]  # C2041
    only_sales = (await lan.get("/api/hr/answers/tree", params={"role": ROLE})).json()
    by_name = (await lan.get("/api/hr/answers/tree", params={"q": name.split()[-1].upper()})).json()
    wildcard = (await lan.get("/api/hr/answers/tree", params={"q": "%"})).json()

    assert [r["role_id"] for r in only_sales] == [ROLE]
    assert "C2041" in {c["candidate_id"] for r in by_name for c in r["candidates"]}  # case-insensitive
    assert wildcard == []  # "%" is matched literally, not as "everything"


async def test_unscored_filter_hides_fully_scored_candidates(lan: httpx.AsyncClient) -> None:
    for answer_id in ("A001", "A002"):  # C2041 has two answers
        assert (await _score(lan, answer_id, 3)).status_code == 201

    unscored = (await lan.get("/api/hr/answers/tree", params={"unscored": "true"})).json()

    assert "C2041" not in {c["candidate_id"] for r in unscored for c in r["candidates"]}


# ---------------- detail & audio ----------------

async def test_detail_shows_rubric_earlier_versions_and_no_ai_suggestion(lan: httpx.AsyncClient) -> None:
    detail = (await lan.get("/api/hr/answers/A023")).json()

    assert detail["question"]["id"] == "Q3" and set(detail["question"]["rubric"]) == {"1", "2", "3", "4"}
    assert [v["id"] for v in detail["earlier_versions"]] == ["A022"]
    assert (detail["suggestion"], detail["score_history"]) == (None, [])
    assert detail["job"]["status"] == "needs_a_person"  # imported answers are scored by a person
    assert (detail["candidate"]["id"], detail["position"], detail["question_count"]) == ("C2052", 3, 6)


async def test_unknown_answer_is_404(lan: httpx.AsyncClient) -> None:
    assert (await lan.get("/api/hr/answers/A999")).status_code == 404


async def test_audio_download_returns_the_recording(lan: httpx.AsyncClient, audio_dir: Path,
                                                    monkeypatch: pytest.MonkeyPatch) -> None:
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "audio_storage_dir", audio_dir)  # where the seed copied the pack audio

    response = await lan.get("/api/hr/answers/A031/audio")
    text_answer_audio = await lan.get("/api/hr/answers/A001/audio")

    assert response.status_code == 200
    assert response.content == (SeedPaths().pack_dir / "answers" / "A031.m4a").read_bytes()
    assert 'filename="A031.m4a"' in response.headers["content-disposition"]
    assert text_answer_audio.status_code == 404


@pytest.mark.parametrize("name", ["../.env", "..\\..\\backend\\.env", "/etc/passwd", "C:\\Windows\\win.ini", ""])
def test_audio_path_traversal_is_refused(tmp_path: Path, name: str) -> None:
    (tmp_path.parent / ".env").write_text("SECRET=1")

    with pytest.raises(NotFound):
        AudioStorage(tmp_path, 1024).path_for(name)


# ---------------- scoring ----------------

async def test_latest_hr_score_wins_and_history_keeps_both(lan: httpx.AsyncClient) -> None:
    first = await _score(lan, "A001", 3, "Clear contribution")
    async with _client_as("minh.tran@example.com") as minh:
        second = await _score(minh, "A001", 4, "Measured result and reflection")

    detail = second.json()
    assert (first.status_code, second.status_code) == (201, 201)
    assert (detail["current_score"], detail["current_reason"]) == (4, "Measured result and reflection")
    assert [(e["score"], e["scorer"]) for e in detail["score_history"]] == [(4, "minh.tran"), (3, "lan.pham")]


@pytest.mark.parametrize("body,status", [({"score": 5, "reason": "x"}, 422), ({"score": 0, "reason": "x"}, 422),
                                         ({"score": 3, "reason": "   "}, 422), ({"score": 3}, 422),
                                         ({"score": 3, "reason": "x" * 2001}, 422)])
async def test_invalid_scores_are_rejected(lan: httpx.AsyncClient, body: dict, status: int) -> None:
    response = await lan.post("/api/hr/answers/A001/scores", json=body)

    assert response.status_code == status


async def test_superseded_answer_cannot_be_scored(lan: httpx.AsyncClient) -> None:
    response = await _score(lan, "A022", 3)

    assert response.status_code == 409


# ---------------- permissions ----------------

@pytest.mark.parametrize("email,method,path,body,expected", [
    ("cto@example.com", "POST", "/api/hr/answers/A001/scores", {"score": 2, "reason": "ok"}, 201),
    ("cto@example.com", "POST", "/api/hr/candidates/C2041/result",
     {"role_id": "backend-engineer", "outcome": "advanced", "reason": "x"}, 403),
    ("lan.pham@example.com", "GET", "/api/hr/candidates", None, 403),
    ("lan.pham@example.com", "POST", "/api/hr/candidates/C2041/link", None, 403),
])
async def test_permissions_per_action(email: str, method: str, path: str, body: dict | None, expected: int) -> None:
    async with _client_as(email) as client:
        response = await client.request(method, path, json=body)

    assert response.status_code == expected, response.text


# ---------------- candidates & links ----------------

async def test_candidate_search_matches_literally(admin: httpx.AsyncClient) -> None:
    found = (await admin.get("/api/hr/candidates", params={"q": "C2041"})).json()
    wildcard = (await admin.get("/api/hr/candidates", params={"q": "_"})).json()

    assert [c["id"] for c in found] == ["C2041"] and found[0]["link_status"] == "none"
    assert wildcard == []
    assert like_pattern("a%b_c") == "%a\\%b\\_c%"


async def test_issued_link_signs_the_candidate_in_and_revokes_the_old_one(admin: httpx.AsyncClient) -> None:
    async for cand in candidate_fixture():
        old = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://localhost")
        async with old:
            await sign_in(old, cand)
            issued = (await admin.post(f"/api/hr/candidates/{cand.id}/link")).json()
            token = issued["url"].split("#t=", 1)[1]

            assert issued["url"].startswith("http://localhost:5173/interview#t=")
            assert (await old.get("/api/portal/me")).status_code == 401  # old session died with the old link
            assert (await old.post("/api/portal/session", json={"token": cand.token})).status_code == 401
            assert (await old.post("/api/portal/session", json={"token": token})).status_code == 200
        async with get_sessionmaker()() as db:
            bodies = (await db.scalars(select(Mail.body_preview).where(Mail.to_address == cand.email))).all()
        assert bodies and all(token not in (b or "") for b in bodies)  # the raw token is never stored


async def test_issue_link_for_unknown_candidate_is_404(admin: httpx.AsyncClient) -> None:
    assert (await admin.post("/api/hr/candidates/NOPE/link")).status_code == 404


# ---------------- results ----------------

async def test_publish_requires_submitted_and_fully_scored(admin: httpx.AsyncClient) -> None:
    response = await admin.post("/api/hr/candidates/C2041/result",
                                json={"role_id": "backend-engineer", "outcome": "advanced", "reason": "x"})

    assert response.status_code == 409


async def test_full_result_flow_reaches_the_candidate(admin: httpx.AsyncClient) -> None:
    async for cand in candidate_fixture():
        portal = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://localhost")
        async with portal:
            await sign_in(portal, cand)
            await portal.post("/api/portal/sessions", json={"role_id": ROLE})
            answer_ids = []
            for i in range(1, 7):
                r = await portal.post("/api/portal/answers", headers={"Idempotency-Key": uuid.uuid4().hex},
                                      **text_answer(ROLE, f"Q{i}", f"answer {i}"))
                answer_ids.append(r.json()["id"])
            await portal.post(f"/api/portal/sessions/{ROLE}/submit")
            for answer_id, score in zip(answer_ids, [3, 3, 4, 2, 3, 4]):
                assert (await _score(admin, answer_id, score)).status_code == 201

            summary = (await admin.get(f"/api/hr/candidates/{cand.id}/result", params={"role": ROLE})).json()
            published = await admin.post(f"/api/hr/candidates/{cand.id}/result",
                                         json={"role_id": ROLE, "outcome": "advanced", "reason": "Strong examples"})
            seen = (await portal.get("/api/portal/results", params={"role": ROLE})).json()

        assert (summary["average_score"], summary["suggested_outcome"], summary["ready_to_publish"]) == (
            "3.17", "advanced", True)
        assert published.status_code == 200 and published.json()["published"]["outcome"] == "advanced"
        assert (seen["status"], seen["outcome"], seen["reason"]) == ("published", "advanced", "Strong examples")
