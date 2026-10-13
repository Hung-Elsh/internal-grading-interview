"""Liveness/readiness endpoint: reports Postgres and Redis reachability."""

from typing import Literal

from fastapi import APIRouter, Depends, Response, status
from pydantic import BaseModel

from app.api.authorization import AuthContext, authorize, public
from app.api.deps import get_health_service
from app.services.health import CheckResult, HealthService

router = APIRouter(tags=["health"])


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    checks: dict[str, CheckResult]


@router.get("/health", response_model=HealthResponse)
async def health(response: Response, _: AuthContext = Depends(authorize(public())),
                 service: HealthService = Depends(get_health_service)) -> HealthResponse:
    report = await service.report()
    if not report.healthy:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return HealthResponse(status="ok" if report.healthy else "degraded", checks=report.checks)
