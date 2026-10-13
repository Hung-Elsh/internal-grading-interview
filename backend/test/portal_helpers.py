"""Shared helpers for portal tests: a throwaway candidate with a valid magic link."""

import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import httpx
from sqlalchemy import delete

from app.core.db import get_sessionmaker
from app.core.security import generate_token, hash_token
from app.models import Answer, AnswerSession, Candidate, CandidateResult, Mail

M4A = b"\x00\x00\x00\x20ftypM4A " + b"\x00" * 64


@dataclass(frozen=True)
class PortalCandidate:
    id: str
    email: str
    token: str


async def create_candidate(expires_in: timedelta = timedelta(days=1)) -> PortalCandidate:
    suffix = uuid.uuid4().hex[:10]
    candidate = PortalCandidate(f"CT-{suffix}", f"ct-{suffix}@example.com", generate_token())
    async with get_sessionmaker()() as db:
        db.add(Candidate(id=candidate.id, candidate_name=f"Test {suffix}", email=candidate.email,
                         access_token=hash_token(candidate.token),
                         token_expires_at=datetime.now(UTC) + expires_in))
        await db.commit()
    return candidate


async def delete_candidate(candidate: PortalCandidate) -> None:
    async with get_sessionmaker()() as db:
        await db.execute(delete(Mail).where(Mail.to_address == candidate.email))
        await db.execute(delete(CandidateResult).where(CandidateResult.candidate_id == candidate.id))
        await db.execute(delete(Answer).where(Answer.candidate_id == candidate.id))
        await db.execute(delete(AnswerSession).where(AnswerSession.candidate_id == candidate.id))
        await db.execute(delete(Candidate).where(Candidate.id == candidate.id))
        await db.commit()


async def candidate_fixture() -> AsyncIterator[PortalCandidate]:
    candidate = await create_candidate()
    try:
        yield candidate
    finally:
        await delete_candidate(candidate)


async def sign_in(client: httpx.AsyncClient, candidate: PortalCandidate) -> None:
    response = await client.post("/api/portal/session", json={"token": candidate.token})
    assert response.status_code == 200, response.text


def text_answer(role: str, question: str, text: str) -> dict[str, dict[str, str]]:
    return {"data": {"role_id": role, "question_id": question, "answer_type": "text", "text": text}}


def audio_answer(role: str, question: str, data: bytes = M4A, name: str = "answer.m4a",
                 content_type: str = "audio/mp4") -> dict[str, object]:
    return {"data": {"role_id": role, "question_id": question, "answer_type": "audio"},
            "files": {"audio": (name, data, content_type)}}
