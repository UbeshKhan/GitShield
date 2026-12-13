"""Identity endpoint backed by Supabase Auth.

Signup, login, logout, session restoration and token refresh happen in the
browser through the Supabase client. The backend does not issue or store
passwords or sessions. This router only reports the identity of a verified
access token so clients can confirm the backend sees the same user.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends

from ..dependencies import current_user, require_user

router = APIRouter(prefix="/auth", tags=["authentication"])


@router.get("/me")
def get_me(user: dict | None = Depends(current_user)) -> dict:
    """Return the user from the verified token. Never returns tokens."""
    if user is None:
        return {"authenticated": False, "user": None}
    return {"authenticated": True, "user": user}


@router.get("/protected-example", include_in_schema=False)
def protected_example(user: dict = Depends(require_user)) -> dict:
    """Small authenticated probe used by tests and health checks."""
    return {"authenticated": True, "user_id": user["id"]}
