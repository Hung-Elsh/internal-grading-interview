"""Password hashing, magic-link token hashing, and signed session tokens (JWT)."""

import hashlib
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from app.core.config import get_settings

SessionScope = Literal["internal", "portal"]
JWT_ALGORITHM = "HS256"

_password_hasher = PasswordHasher()
# Verified when the email is unknown, so response time does not reveal which emails exist.
_DUMMY_HASH = _password_hasher.hash(secrets.token_urlsafe(16))


class InvalidSessionError(Exception):
    """Session token is missing, malformed, expired, or for the wrong scope."""


@dataclass(frozen=True)
class SessionClaims:
    subject: str
    scope: SessionScope
    jti: str
    expires_at: datetime
    token_binding: str | None = None  # portal: ties the session to the current magic link


def hash_password(password: str) -> str:
    return _password_hasher.hash(password)


def verify_password(password_hash: str | None, password: str) -> bool:
    try:
        return _password_hasher.verify(password_hash or _DUMMY_HASH, password) and password_hash is not None
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def hash_token(token: str) -> str:
    """SHA-256 of a magic-link token. Tokens are high-entropy, so a fast hash is enough."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def content_hash(content: str | bytes) -> str:
    """SHA-256 hex digest of answer content (dedupe / idempotency, not security)."""
    data = content.encode("utf-8") if isinstance(content, str) else content
    return hashlib.sha256(data).hexdigest()


def generate_token() -> str:
    return secrets.token_urlsafe(32)


def create_session_token(subject: str, scope: SessionScope, ttl: timedelta,
                         not_after: datetime | None = None, token_binding: str | None = None) -> SessionClaims:
    """Return claims; encode them with encode_session_token. Expiry never exceeds not_after."""
    now = datetime.now(UTC)
    expires_at = now + ttl if not_after is None else min(now + ttl, not_after)
    return SessionClaims(subject, scope, uuid.uuid4().hex, expires_at, token_binding)


def encode_session_token(claims: SessionClaims) -> str:
    payload = {"sub": claims.subject, "scope": claims.scope, "jti": claims.jti,
               "exp": claims.expires_at, "iat": datetime.now(UTC)}
    if claims.token_binding:
        payload["tkb"] = claims.token_binding
    return jwt.encode(payload, get_settings().jwt_secret.get_secret_value(), algorithm=JWT_ALGORITHM)


def decode_session_token(token: str, expected_scope: SessionScope) -> SessionClaims:
    try:
        payload = jwt.decode(token, get_settings().jwt_secret.get_secret_value(),
                             algorithms=[JWT_ALGORITHM], options={"require": ["sub", "scope", "jti", "exp"]})
    except jwt.PyJWTError as exc:
        raise InvalidSessionError(type(exc).__name__) from exc
    if payload["scope"] != expected_scope:
        raise InvalidSessionError("wrong scope")
    return SessionClaims(payload["sub"], payload["scope"], payload["jti"],
                         datetime.fromtimestamp(payload["exp"], UTC), payload.get("tkb"))
