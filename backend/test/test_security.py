from datetime import UTC, datetime, timedelta

import jwt
import pytest

from app.core.config import get_settings
from app.core.security import (
    InvalidSessionError,
    create_session_token,
    decode_session_token,
    encode_session_token,
    hash_password,
    verify_password,
)
from app.services.permissions import PermissionFlags


def test_password_hash_round_trip() -> None:
    hashed = hash_password("s3cret-pass")

    assert hashed != "s3cret-pass"
    assert verify_password(hashed, "s3cret-pass")
    assert not verify_password(hashed, "wrong")


def test_verify_password_unknown_user_or_bad_hash_is_false() -> None:
    assert not verify_password(None, "anything")
    assert not verify_password("not-an-argon2-hash", "anything")


def test_session_token_round_trip() -> None:
    claims = create_session_token("U-1", "internal", timedelta(minutes=5))

    decoded = decode_session_token(encode_session_token(claims), "internal")

    assert (decoded.subject, decoded.scope, decoded.jti) == ("U-1", "internal", claims.jti)


def test_session_token_wrong_scope_is_rejected() -> None:
    token = encode_session_token(create_session_token("C-1", "portal", timedelta(minutes=5)))

    with pytest.raises(InvalidSessionError, match="wrong scope"):
        decode_session_token(token, "internal")


def test_expired_and_tampered_tokens_are_rejected() -> None:
    expired = create_session_token("U-1", "internal", timedelta(minutes=5),
                                   not_after=datetime.now(UTC) - timedelta(seconds=1))
    forged = jwt.encode({"sub": "U-1", "scope": "internal", "jti": "x", "exp": datetime.now(UTC) + timedelta(hours=1)},
                        "a-different-secret-that-is-long-enough!!", algorithm="HS256")

    with pytest.raises(InvalidSessionError):
        decode_session_token(encode_session_token(expired), "internal")
    with pytest.raises(InvalidSessionError):
        decode_session_token(forged, "internal")


def test_portal_session_never_outlives_the_magic_link() -> None:
    link_expiry = datetime.now(UTC) + timedelta(minutes=10)

    claims = create_session_token("C-1", "portal", timedelta(hours=4), not_after=link_expiry)

    assert claims.expires_at == link_expiry


def test_unsigned_alg_none_token_is_rejected() -> None:
    token = jwt.encode({"sub": "U-1", "scope": "internal", "jti": "x",
                        "exp": datetime.now(UTC) + timedelta(hours=1)}, key=None, algorithm="none")

    with pytest.raises(InvalidSessionError):
        decode_session_token(token, "internal")


def test_permission_flags_allow_only_granted_actions() -> None:
    flags = PermissionFlags(read=True, write=False)

    assert flags.allows("read")
    assert not flags.allows("write")


def test_jwt_secret_is_long_enough() -> None:
    assert len(get_settings().jwt_secret.get_secret_value()) >= 32
