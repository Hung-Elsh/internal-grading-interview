"""Flow tests: real migration + seed against TEST_DATABASE_URL (grading_test)."""

import asyncio
import json
import shutil
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import BACKEND_DIR, get_settings
from app.core.db import get_sessionmaker
from app.models import Answer, PositionRole
from app.seed.runner import SeedPaths, run_seed
from test.conftest import TEST_DATABASE_URL

pytestmark = pytest.mark.skipif(not TEST_DATABASE_URL, reason="TEST_DATABASE_URL not set")

EXPECTED_COUNTS = {
    "position_roles": 5, "questions": 7, "role_questions": 31, "users": 4, "candidates": 498,
    "answer_sessions": 18, "answers": 35, "pipeline_logs": 496, "scoring_sheets": 540,
    "hr_reference_scores": 10, "mails": 198,
}


def _migrate_fresh() -> None:
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.attributes["database_url"] = TEST_DATABASE_URL
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")


async def _seed(session: AsyncSession, audio_dir: Path, paths: SeedPaths | None = None):
    return await run_seed(session, paths or SeedPaths(), audio_dir, get_settings().hr_inbox_address)


async def _counts(session: AsyncSession) -> dict[str, int]:
    return {t: (await session.execute(text(f"SELECT count(*) FROM {t}"))).scalar_one() for t in EXPECTED_COUNTS}


@pytest.fixture(scope="module")
def audio_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return tmp_path_factory.mktemp("audio")


@pytest.fixture(scope="module")
async def seeded(audio_dir: Path) -> None:
    # Alembic's async env.py calls asyncio.run(); run it off the test event loop.
    await asyncio.to_thread(_migrate_fresh)
    async with get_sessionmaker()() as session:
        await _seed(session, audio_dir)
        await session.commit()


@pytest.fixture
async def session(seeded: None) -> AsyncIterator[AsyncSession]:
    async with get_sessionmaker()() as session:
        yield session
        await session.rollback()


async def test_seed_imports_expected_counts(session: AsyncSession, audio_dir: Path) -> None:
    assert await _counts(session) == EXPECTED_COUNTS
    assert sorted(p.name for p in audio_dir.iterdir()) == [f"A03{i}.m4a" for i in range(1, 6)]


async def test_reseed_is_idempotent(seeded: None, audio_dir: Path) -> None:
    async with get_sessionmaker()() as session:
        before = (await session.execute(select(func.max(Answer.updated_at)))).scalar_one()
        report = await _seed(session, audio_dir)
        await session.commit()
        after = (await session.execute(select(func.max(Answer.updated_at)))).scalar_one()
        assert await _counts(session) == EXPECTED_COUNTS
    assert before == after  # no row was rewritten
    assert report.total_rejected == 0


async def test_empty_answer_is_imported_as_given(session: AsyncSession) -> None:
    a007 = await session.get(Answer, "A007")

    assert a007 is not None
    assert (a007.answer_type, a007.transcript, a007.audio_path, a007.duration_seconds) == ("text", "", None, 0)


async def test_latest_duplicate_submission_counts(session: AsyncSession) -> None:
    rows = await session.execute(select(Answer.id, Answer.submission_state).where(Answer.id.in_(["A022", "A023"])))
    assert dict(rows.all()) == {"A022": "superseded", "A023": "counted"}


async def test_computed_fields_filled_or_null(session: AsyncSession) -> None:
    sql = {
        "answers_role_null": "SELECT count(*) FROM answers WHERE role IS NULL",
        "pipeline_null": "SELECT count(*) FROM pipeline_logs WHERE role IS NULL OR candidate_name IS NULL",
        "scored_by_cto": "SELECT count(*) FROM hr_reference_scores WHERE scored_by = 'CTO'",
        "mail_named": "SELECT count(*) FROM mails WHERE from_name IS NOT NULL AND sender_id IS NOT NULL",
        "mail_unnamed": "SELECT count(*) FROM mails WHERE from_name IS NULL AND sender_id IS NULL",
    }
    results = {k: (await session.execute(text(q))).scalar_one() for k, q in sql.items()}
    assert results == {"answers_role_null": 0, "pipeline_null": 0, "scored_by_cto": 10,
                       "mail_named": 82, "mail_unnamed": 116}


async def test_role_rename_resyncs_computed_copies(session: AsyncSession) -> None:
    role = await session.get(PositionRole, "backend-engineer")
    role.role_name = "Backend Engineer II"
    await session.flush()

    names = (await session.scalars(select(Answer.role).where(Answer.role_id == "backend-engineer"))).all()
    assert names and set(names) == {"Backend Engineer II"}


async def test_unresolvable_required_fk_rows_are_rejected(
    session: AsyncSession, tmp_path: Path, audio_dir: Path
) -> None:
    pack = tmp_path / "pack"
    shutil.copytree(SeedPaths().pack_dir, pack)
    answer = json.loads((pack / "answers" / "A001.json").read_text(encoding="utf-8"))
    (pack / "answers" / "A001.json").write_text(json.dumps(answer | {"role": "Astronaut"}), encoding="utf-8")
    refs = (pack / "hr_reference_scores.csv").read_text(encoding="utf-8")
    (pack / "hr_reference_scores.csv").write_text(refs.replace("A002,Q2,2,CTO", "A002,Q2,2,Nobody"), encoding="utf-8")

    report = await _seed(session, audio_dir, SeedPaths(pack_dir=pack, extra_dir=SeedPaths().extra_dir))

    assert "A001: unknown role 'Astronaut'" in report.files["answers/*.json"].rejected
    assert report.files["hr_reference_scores.csv"].rejected == [
        "A002: scored_by 'Nobody' does not match an HR user"
    ]
    assert report.files["hr_reference_scores.csv"].imported == 9
