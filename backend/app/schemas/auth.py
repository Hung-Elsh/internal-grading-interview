"""Request/response bodies for HR sign-in and the candidate portal session."""

from typing import Annotated

from pydantic import BaseModel, Field

from app.schemas.types import NoNul


class LoginRequest(BaseModel):
    email: Annotated[str, Field(min_length=3, max_length=50), NoNul]
    password: Annotated[str, Field(min_length=1, max_length=200), NoNul]


class PermissionOut(BaseModel):
    read: bool
    write: bool
    create: bool
    delete: bool


class HrUserOut(BaseModel):
    id: str
    user_name: str
    email: str
    permissions: dict[str, PermissionOut]


class PortalSessionRequest(BaseModel):
    """The magic-link token, read by the SPA from the URL fragment and sent in the body."""

    token: Annotated[str, Field(min_length=16, max_length=200), NoNul]


class CandidateOut(BaseModel):
    id: str
    candidate_name: str
