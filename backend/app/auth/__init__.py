"""Authentication helpers.

Supabase Auth is the canonical identity provider. Only JWT verification and
profile mapping are exported here; the legacy bcrypt/session modules remain on
disk but are no longer imported by the application.
"""

from .supabase import (
    TokenError,
    clear_jwks_cache,
    profile_from_claims,
    verify_access_token,
)

__all__ = [
    "TokenError",
    "clear_jwks_cache",
    "profile_from_claims",
    "verify_access_token",
]
