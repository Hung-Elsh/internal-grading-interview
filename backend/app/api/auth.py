"""HR sign-in endpoints: login, logout, current user."""

from fastapi import APIRouter, Depends, Response, status

from app.api.authorization import AuthContext, authorize, hr, public
from app.api.cookies import HR_COOKIE, clear_session_cookie, set_session_cookie
from app.api.deps import get_hr_auth_service
from app.models import User
from app.schemas.auth import HrUserOut, LoginRequest, PermissionOut
from app.services.hr_auth import HrAuthService
from app.services.permissions import PermissionFlags

router = APIRouter(prefix="/auth", tags=["hr-auth"])


def _user_out(user: User, permissions: dict[str, PermissionFlags]) -> HrUserOut:
    return HrUserOut(id=user.id, user_name=user.user_name, email=user.email,
                     permissions={name: PermissionOut(**vars(flags)) for name, flags in permissions.items()})


@router.post("/login", response_model=HrUserOut)
async def login(body: LoginRequest, response: Response,
                _: AuthContext = Depends(authorize(public())),
                service: HrAuthService = Depends(get_hr_auth_service)) -> HrUserOut:
    result = await service.login(body.email, body.password)
    set_session_cookie(response, HR_COOKIE, result.session)
    return _user_out(result.user, result.permissions)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(response: Response, auth: AuthContext = Depends(authorize(hr())),
                 service: HrAuthService = Depends(get_hr_auth_service)) -> None:
    await service.logout(auth.session_claims)
    clear_session_cookie(response, HR_COOKIE)


@router.get("/me", response_model=HrUserOut)
async def me(auth: AuthContext = Depends(authorize(hr()))) -> HrUserOut:
    return _user_out(auth.current_user, auth.permissions)
