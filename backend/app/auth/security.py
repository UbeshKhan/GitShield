"""Password hashing and session-token helpers.

Passwords are hashed with bcrypt. bcrypt only looks at the first 72 bytes of
a password, so registration rejects longer passwords instead of silently
truncating them.
"""

from __future__ import annotations

import hashlib
import secrets

import bcrypt

BCRYPT_ROUNDS = 12
MAX_PASSWORD_BYTES = 72
MIN_PASSWORD_LENGTH = 8


class PasswordTooLong(ValueError):
    """Raised when a password exceeds bcrypt's 72-byte input limit."""


def hash_password(password: str) -> str:
    """Return a bcrypt hash for ``password`` (never the plaintext)."""
    raw = password.encode("utf-8")
    if len(raw) > MAX_PASSWORD_BYTES:
        raise PasswordTooLong("password must be at most 72 bytes")
    return bcrypt.hashpw(raw, bcrypt.gensalt(rounds=BCRYPT_ROUNDS)).decode("ascii")


def verify_password(password: str, password_hash: str) -> bool:
    """Check a password against its bcrypt hash (constant-time inside bcrypt)."""
    if not password or not password_hash:
        return False
    try:
        raw = password.encode("utf-8")
        if len(raw) > MAX_PASSWORD_BYTES:
            return False
        return bcrypt.checkpw(raw, password_hash.encode("ascii"))
    except (ValueError, TypeError):
        return False


def new_session_token() -> str:
    """Return a random session token. Only its hash is stored server-side."""
    return secrets.token_urlsafe(32)


def token_hash(token: str) -> str:
    """Hash a session token before storing or looking it up."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()
