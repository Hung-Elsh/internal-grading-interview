"""Guard: every API route must declare an authorization policy (authorize(...))."""

from fastapi.dependencies.models import Dependant
from fastapi.routing import APIRoute
from starlette.routing import BaseRoute

from app.main import app


def _has_policy(dependant: Dependant) -> bool:
    for dep in dependant.dependencies:
        if dep.call is not None and dep.call.__qualname__.startswith("authorize.<locals>"):
            return True
        if _has_policy(dep):
            return True
    return False


def _api_routes(routes: list[BaseRoute]) -> list[APIRoute]:
    """Flatten routers; FastAPI wraps included routers lazily (route.original_router)."""
    found: list[APIRoute] = []
    for route in routes:
        if isinstance(route, APIRoute):
            found.append(route)
        elif (included := getattr(route, "original_router", None)) is not None:
            found.extend(_api_routes(included.routes))
    return found


def test_every_api_route_declares_an_authorization_policy() -> None:
    routes = _api_routes(app.routes)
    missing = [f"{sorted(r.methods)} {r.path}" for r in routes if not _has_policy(r.dependant)]

    assert routes, "no API routes found"
    assert missing == [], f"routes without authorize(...): {missing}"


def test_guard_detects_a_route_without_policy() -> None:
    from fastapi import Depends, FastAPI

    from app.api.authorization import AuthContext, authorize, public

    probe = FastAPI()

    @probe.get("/open")
    async def open_route() -> None: ...

    @probe.get("/guarded")
    async def guarded_route(_: AuthContext = Depends(authorize(public()))) -> None: ...

    by_path = {r.path: _has_policy(r.dependant) for r in _api_routes(probe.routes)}
    assert by_path == {"/open": False, "/guarded": True}
