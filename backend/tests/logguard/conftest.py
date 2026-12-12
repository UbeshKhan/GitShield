"""Pytest configuration for LogGuard backend tests (GitShield integration).

The LogGuard tests were originally run from ``backend/`` so ``import app``
resolved. Inside GitShield they live at ``backend/tests/logguard/`` and run
under GitShield's pytest config (``pythonpath = ["backend"]``), so
``import app.logguard...`` resolves the same way.

One integration concern: GitShield's ``backend/tests/conftest.py`` points
``DATABASE_PATH`` at a session temp dir and sets ``AI_PROVIDER=mock``. The
LogGuard module reads its own ``database_url`` from settings; we point it at
a session-local temp file here so importing the app never touches a real
``logguard.db``. Individual tests that build their own engine (most of them)
are unaffected.
"""
from __future__ import annotations

import os
import tempfile

_TMP = tempfile.mkdtemp(prefix="logguard-tests-")
os.environ.setdefault("LOGGUARD_DATABASE_URL", f"sqlite:///{_TMP}/logguard.db")
# NOTE: deliberately do NOT set API_AUTH_KEY here. The LogGuard tests set it
# themselves via monkeypatch (see test_api_contracts.py fixture), and setting
# it globally would enable GitShield's require_auth for the whole suite,
# breaking GitShield tests that expect open access.
