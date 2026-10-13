"""Request/response bodies for HR sign-in and the candidate portal session."""

from pydantic import BaseModel, Field


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=50)
    password: str = Field(min_length=1, max_length=200)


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

    token: str = Field(min_length=16, max_length=200)


class CandidateOut(BaseModel):
    id: str
    candidate_name: str
