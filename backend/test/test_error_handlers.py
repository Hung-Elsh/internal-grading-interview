"""Input boundary + DB safety net: bad client data is a 4xx, never an unhandled 500."""

import httpx
import pytest
from fastapi import FastAPI
from pydantic import BaseModel, ValidationError
from sqlalchemy.exc import DBAPIError

from app.core.errors import register_error_handlers
from app.schemas.types import NoNul, reject_nul
from test.test_sql_injection import RAW_SQL_PATTERNS


class _Orig(Exception):
    def __init__(self, sqlstate: str) -> None:
        super().__init__(sqlstate)
        self.sqlstate = sqlstate


def _probe(sqlstate: str) -> FastAPI:
    probe = FastAPI()
    register_error_handlers(probe)

    @probe.get("/boom")
    async def boom() -> None:
        raise DBAPIError("SELECT 1", {}, _Orig(sqlstate))

    return probe


@pytest.mark.parametrize("sqlstate,status", [("22021", 422), ("22P02", 422), ("23505", 500), ("42601", 500)])
async def test_database_errors_map_by_sqlstate_class(sqlstate: str, status: int) -> None:
    transport = httpx.ASGITransport(app=_probe(sqlstate), raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        response = await client.get("/boom")

    assert response.status_code == status
    assert "SELECT" not in response.text and sqlstate not in response.text  # no SQL details leak


def test_reject_nul() -> None:
    assert reject_nul("plain text") == "plain text"
    with pytest.raises(ValueError, match="NUL"):
        reject_nul("a\x00b")


def test_no_nul_works_as_annotated_constraint() -> None:
    from typing import Annotated

    class Body(BaseModel):
        value: Annotated[str, NoNul]

    assert Body(value="ok").value == "ok"
    with pytest.raises(ValidationError):
        Body(value="bad\x00")


@pytest.mark.parametrize("line,flagged", [
    ('await db.execute(text(f"SELECT * FROM users WHERE email = \'{email}\'"))', True),
    ("conn.execute(f'DELETE FROM answers WHERE id = {answer_id}')", True),
    ('db.execute(text("SELECT * FROM t WHERE id = %s" % answer_id))', True),
    ('db.execute(text("SELECT * FROM t WHERE id = {}".format(answer_id)))', True),
    ('db.execute(text("SELECT * FROM t WHERE id = :id"), {"id": answer_id})', False),
    ("db.scalar(select(User).where(User.email == email))", False),
])
def test_static_guard_patterns(line: str, flagged: bool) -> None:
    assert any(p.search(line) for p in RAW_SQL_PATTERNS) is flagged
