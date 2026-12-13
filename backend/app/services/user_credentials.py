"""Per-user AI credential storage.

Users may supply their own Gemini or Groq API key. The key is encrypted with
Fernet before it is written to ``user_credentials`` and is never returned by
an API. The project's Adaption key is deliberately not accepted here: it
belongs to the backend environment only.
"""

from __future__ import annotations

import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken

from ..config import Settings
from ..storage import Database

#: Providers whose keys may be supplied by a signed-in user.
USER_KEY_PROVIDERS = frozenset({"gemini", "groq"})


class CredentialStorageError(RuntimeError):
    """Base class for credential storage failures (never includes the key)."""


class CredentialEncryptionUnavailable(CredentialStorageError):
    """The backend has no master key, so user credentials cannot be stored."""


class CredentialDecryptionError(CredentialStorageError):
    """A stored credential cannot be decrypted with the configured key."""


def _fernet(settings: Settings) -> Fernet:
    secret = (settings.credential_encryption_key or "").strip()
    if not secret:
        raise CredentialEncryptionUnavailable(
            "Credential encryption is not configured on the backend. "
            "Set GITSHIELD_CREDENTIAL_ENCRYPTION_KEY and restart the service."
        )
    # Accept any strong passphrase: derive the 32-byte Fernet key with SHA-256.
    derived = hashlib.sha256(secret.encode("utf-8")).digest()
    return Fernet(base64.urlsafe_b64encode(derived))


def encrypt_credential(settings: Settings, api_key: str) -> str:
    """Encrypt a user-supplied key for storage."""
    return _fernet(settings).encrypt(api_key.encode("utf-8")).decode("ascii")


def decrypt_credential(settings: Settings, token: str) -> str:
    """Decrypt a stored credential, with a non-secret error on failure."""
    try:
        return _fernet(settings).decrypt(token.encode("ascii")).decode("utf-8")
    except (InvalidToken, ValueError) as exc:
        raise CredentialDecryptionError(
            "The saved credential cannot be decrypted with the current backend "
            "key. Re-save the API key in Settings."
        ) from exc


def get_stored_credential(
    db: Database,
    settings: Settings,
    user_id: str,
    provider: str,
) -> str | None:
    """Return the decrypted key for one user/provider, or ``None``."""
    if provider not in USER_KEY_PROVIDERS:
        return None
    token = db.get_user_credential(user_id, provider)
    if not token:
        return None
    return decrypt_credential(settings, token)


def save_user_credential(
    db: Database,
    settings: Settings,
    user_id: str,
    provider: str,
    api_key: str,
) -> None:
    """Encrypt and persist a key for exactly one user."""
    if provider not in USER_KEY_PROVIDERS:
        raise ValueError(f"{provider!r} keys cannot be supplied by users")
    db.set_user_credential(user_id, provider, encrypt_credential(settings, api_key))


def user_has_credential(db: Database, user_id: str, provider: str) -> bool:
    """Whether a user has saved a key for ``provider`` (no decryption)."""
    if provider not in USER_KEY_PROVIDERS:
        return False
    return db.has_user_credential(user_id, provider)
