"""Candidate portal session endpoints: exchange the magic-link token for an httpOnly cookie."""

from fastapi import APIRouter, Depends, Response, status

from app.api.authorization import AuthContext, authorize, candidate, public
from app.api.cookies import PORTAL_COOKIE, clear_session_cookie, set_session_cookie
from app.api.deps import get_portal_auth_service
from app.schemas.auth import CandidateOut, PortalSessionRequest
from app.services.portal_auth import PortalAuthService

router = APIRouter(prefix="/portal", tags=["portal-auth"])


@router.post("/session", response_model=CandidateOut)
async def start_session(body: PortalSessionRequest, response: Response,
                        _: AuthContext = Depends(authorize(public())),
                        service: PortalAuthService = Depends(get_portal_auth_service)) -> CandidateOut:
    result = await service.start_session(body.token)
    set_session_cookie(response, PORTAL_COOKIE, result.session)
    return CandidateOut(id=result.candidate.id, candidate_name=result.candidate.candidate_name)


@router.get("/me", response_model=CandidateOut)
async def me(auth: AuthContext = Depends(authorize(candidate()))) -> CandidateOut:
    return CandidateOut(id=auth.current_candidate.id, candidate_name=auth.current_candidate.candidate_name)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(response: Response, auth: AuthContext = Depends(authorize(candidate())),
                 service: PortalAuthService = Depends(get_portal_auth_service)) -> None:
    await service.logout(auth.session_claims)
    clear_session_cookie(response, PORTAL_COOKIE)
