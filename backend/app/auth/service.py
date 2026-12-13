"""User registration, login and session handling."""

from __future__ import annotations

import re
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from ..storage import Database
from .security import (
    MAX_PASSWORD_BYTES,
    MIN_PASSWORD_LENGTH,
    PasswordTooLong,
    hash_password,
    new_session_token,
    token_hash,
    verify_password,
)

SESSION_TTL_SECONDS = 7 * 24 * 3600

_EMAIL_RE = re.compile(r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+$")
_NAME_MAX = 80
_EMAIL_MAX = 254


class AuthError(Exception):
    """A validation or authentication failure with an HTTP status."""

    def __init__(self, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.status = status


def normalize_email(email: str) -> str:
    """Trim and lowercase an email address for storage and lookup."""
    return (email or "").strip().lower()


def validate_registration(name: str, email: str, password: str) -> tuple[str, str]:
    """Validate and normalize registration fields.

    Returns (clean_name, normalized_email). Raises :class:`AuthError` with a
    safe message on invalid input.
    """
    clean_name = (name or "").strip()
    if not clean_name:
        raise AuthError("Name is required")
    if len(clean_name) > _NAME_MAX:
        raise AuthError(f"Name must be at most {_NAME_MAX} characters")

    clean_email = normalize_email(email)
    if not clean_email:
        raise AuthError("Email is required")
    if len(clean_email) > _EMAIL_MAX or not _EMAIL_RE.match(clean_email):
        raise AuthError("Enter a valid email address")
    if ".." in clean_email or clean_email.startswith("."):
        raise AuthError("Enter a valid email address")

    if not password:
        raise AuthError("Password is required")
    if len(password) < MIN_PASSWORD_LENGTH:
        raise AuthError(f"Password must be at least {MIN_PASSWORD_LENGTH} characters")
    if len(password.encode("utf-8")) > MAX_PASSWORD_BYTES:
        raise AuthError("Password is too long (maximum 72 bytes)")
    return clean_name, clean_email


def public_user(row: dict[str, Any] | None) -> dict[str, Any] | None:
    """Strip sensitive columns before a user leaves the backend."""
    if not row:
        return None
    return {
        "id": row["id"],
        "name": row["name"],
        "email": row["email"],
        "created_at": row.get("created_at"),
    }


def register_user(db: Database, *, name: str, email: str, password: str) -> dict[str, Any]:
    """Create a user; reject duplicate email addresses."""
    clean_name, clean_email = validate_registration(name, email, password)
    if db.get_user_by_email(clean_email):
        raise AuthError(
            "An account with this email already exists. Please sign in instead.", status=409
        )
    try:
        password_hash = hash_password(password)
    except PasswordTooLong as exc:
        raise AuthError(str(exc)) from exc
    user_id = uuid.uuid4().hex
    db.create_user(
        user_id=user_id,
        name=clean_name,
        email=clean_email,
        password_hash=password_hash,
    )
    return public_user(db.get_user_by_id(user_id)) or {}


def authenticate_user(db: Database, *, email: str, password: str) -> dict[str, Any] | None:
    """Return the user when the email/password pair is valid, else None."""
    row = db.get_user_by_email(normalize_email(email))
    if row is None:
        # Hash a dummy value so a missing account costs the same time.
        verify_password("not-the-password", "$2b$12$" + "x" * 53)
        return None
    if not verify_password(password, row["password_hash"]):
        return None
    return public_user(row)


def create_session(db: Database, user_id: str) -> str:
    """Create a server-side session and return the raw cookie token."""
    token = new_session_token()
    expires = datetime.now(UTC) + timedelta(seconds=SESSION_TTL_SECONDS)
    db.create_session(
        token_hash=token_hash(token),
        user_id=user_id,
        expires_at=expires.isoformat(),
    )
    return token


def user_for_session(db: Database, token: str | None) -> dict[str, Any] | None:
    """Resolve the user for a raw session token; expired sessions are removed."""
    if not token:
        return None
    row = db.get_session(token_hash(token))
    if row is None:
        return None
    try:
        expires = datetime.fromisoformat(row["expires_at"])
    except (TypeError, ValueError):
        db.delete_session(token_hash(token))
        return None
    if expires <= datetime.now(UTC):
        db.delete_session(token_hash(token))
        return None
    return public_user(db.get_user_by_id(row["user_id"]))


def destroy_session(db: Database, token: str | None) -> None:
    """Delete a single session (logout). Safe when the token is absent."""
    if token:
        db.delete_session(token_hash(token))
