"""Password and token hashing helpers."""

import hashlib
import secrets

from argon2 import PasswordHasher

_password_hasher = PasswordHasher()


def hash_password(password: str) -> str:
    return _password_hasher.hash(password)


def hash_token(token: str) -> str:
    """SHA-256 of a magic-link token. Tokens are high-entropy, so a fast hash is enough."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def generate_token() -> str:
    return secrets.token_urlsafe(32)
