"""Logging configuration utilities.

Redacts GitHub tokens and LLM API keys from log records so credentials are
never written to the console or log files.
"""

from __future__ import annotations

import logging
import re
import sys


def _sanitize(record: logging.LogRecord) -> logging.LogRecord:
    """Mask anything that looks like a secret in the rendered message."""
    text = record.getMessage()
    # Redact the configured secret values if they appear in the message.
    text = _mask_secrets(text)
    record.msg = text
    record.args = ()
    return record


_SECRET_VALUES: list[str] = []


def register_secret(value: str | None) -> None:
    """Register a secret value so it gets redacted from logs."""
    if value and len(value) >= 8:
        _SECRET_VALUES.append(value)


def _mask_secrets(text: str) -> str:
    for secret in _SECRET_VALUES:
        if secret in text:
            text = text.replace(secret, "[REDACTED]")
    # Generic patterns (best effort).
    text = re.sub(r"(?i)(ghp|gho|ghs|ghu|ghr)_[A-Za-z0-9]{16,}", r"\1_[REDACTED]", text)
    text = re.sub(r"(?i)(sk-[A-Za-z0-9_-]{20,})", "sk-[REDACTED]", text)
    return text


class SecretFilter(logging.Filter):
    """Logging filter that runs the sanitiser over each record."""

    def filter(self, record: logging.LogRecord) -> bool:
        record = _sanitize(record)
        return True


def configure_logging(level: str = "INFO", debug: bool = False) -> None:
    """Configure root logging with a single human-readable format."""
    root = logging.getLogger()
    root.setLevel(logging.DEBUG)

    for handler in list(root.handlers):
        root.removeHandler(handler)

    handler = logging.StreamHandler(sys.stderr)
    handler.setLevel(logging.DEBUG if debug else getattr(logging, level.upper(), logging.INFO))
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)-7s %(name)s :: %(message)s"))
    handler.addFilter(SecretFilter())
    root.addHandler(handler)

    # Keep third-party loggers at a sane level.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
