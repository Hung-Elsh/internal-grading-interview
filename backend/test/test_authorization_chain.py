"""Unit tests for the authorization Chain of Responsibility (no DB/Redis needed)."""

from typing import Any

import pytest

from app.api.authorization import AuthContext, AuthorizationHandler, RequirePermission, chain
from app.core.errors import PermissionDenied
from app.services.permissions import PermissionFlags


class Recorder(AuthorizationHandler):
    def __init__(self, name: str, calls: list[str], fail: bool = False) -> None:
        super().__init__()
        self.name, self.calls, self.fail = name, calls, fail

    async def check(self, ctx: AuthContext) -> None:
        self.calls.append(self.name)
        if self.fail:
            raise PermissionDenied(self.name)


def _ctx(**kwargs: Any) -> AuthContext:
    return AuthContext(request=None, db=None, redis=None, **kwargs)  # type: ignore[arg-type]


async def test_handlers_run_in_order() -> None:
    calls: list[str] = []

    await chain(Recorder("a", calls), Recorder("b", calls), Recorder("c", calls)).handle(_ctx())

    assert calls == ["a", "b", "c"]


async def test_chain_stops_at_first_failing_handler() -> None:
    calls: list[str] = []
    policy = chain(Recorder("a", calls), Recorder("b", calls, fail=True), Recorder("c", calls))

    with pytest.raises(PermissionDenied):
        await policy.handle(_ctx())

    assert calls == ["a", "b"]  # "c" (and the endpoint) never run


@pytest.mark.parametrize("permissions,allowed", [
    ({"scores": PermissionFlags(write=True)}, True),
    ({"scores": PermissionFlags(read=True)}, False),
    ({}, False),
])
async def test_require_permission(permissions: dict[str, PermissionFlags], allowed: bool) -> None:
    handler = RequirePermission("scores", "write")

    if allowed:
        await handler.handle(_ctx(permissions=permissions))
    else:
        with pytest.raises(PermissionDenied, match="scores.write"):
            await handler.handle(_ctx(permissions=permissions))
