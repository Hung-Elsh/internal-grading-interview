"""Session cookie transport (HTTP concern only)."""

from fastapi import Response

from app.core.config import get_settings
from app.services.session import IssuedSession

HR_COOKIE = "hr_session"
PORTAL_COOKIE = "portal_session"
COOKIE_PATH = "/api"


def set_session_cookie(response: Response, name: str, session: IssuedSession) -> None:
    response.set_cookie(name, session.token, expires=session.claims.expires_at, path=COOKIE_PATH,
                        httponly=True, samesite="strict", secure=get_settings().cookie_secure)


def clear_session_cookie(response: Response, name: str) -> None:
    response.delete_cookie(name, path=COOKIE_PATH, httponly=True, samesite="strict",
                           secure=get_settings().cookie_secure)
