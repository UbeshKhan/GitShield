"""Incident ownership: a signed-in user never sees another user's incidents.

System incidents (``owner_id IS NULL``) stay visible to API-key clients and to
signed-in users. Legacy rows are not reassigned.
"""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.logguard.api.dependencies import rate_limiter
from app.logguard.config import get_settings
from app.logguard.main import create_app
from app.logguard.storage.database import (
    init_db,
    make_engine,
    make_session_factory,
    session_scope,
)
from app.logguard.storage.models import DetectionEvidenceRow, IncidentRow, utcnow
from app.logguard.storage.repository import StorageRepository
from tests.auth_utils import bearer, make_token

USER_A = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
USER_B = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
DEFAULT_PIPELINE_ID = "550e8400-e29b-41d4-a716-446655440010"


@pytest.fixture()
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("API_AUTH_KEY", "test-write-key")
    get_settings.cache_clear()
    rate_limiter.reset()
    engine = make_engine(f"sqlite:///{tmp_path / 'ownership.db'}")
    init_db(engine)
    factory = make_session_factory(engine)
    with session_scope(factory) as session:
        StorageRepository(session).ensure_default_pipeline()
        for owner, label in ((USER_A, "A"), (USER_B, "B"), (None, "system")):
            row = IncidentRow(
                id=uuid.uuid4().hex,
                pipeline_id=DEFAULT_PIPELINE_ID,
                batch_id=uuid.uuid4().hex,
                detected_at=utcnow(),
                status="open",
                priority="high",
                owner_id=owner,
            )
            row.evidence.append(
                DetectionEvidenceRow(
                    id=uuid.uuid4().hex,
                    incident_id=row.id,
                    type="loss",
                    description=f"evidence {label}",
                    metrics={},
                    timestamp=utcnow(),
                )
            )
            session.add(row)
    application = create_app()
    application.state.engine = engine
    application.state.session_factory = factory
    return application


@pytest.fixture()
def client(app):
    with TestClient(app, raise_server_exceptions=False) as c:
        yield c


def _ids(client, headers=None) -> set[str]:
    response = client.get("/api/v1/incidents", headers=headers or {})
    assert response.status_code == 200, response.text
    return {uuid.UUID(row["id"]).hex for row in response.json()}


def _incident_ids(app) -> dict[str | None, set[str]]:
    with session_scope(app.state.session_factory) as session:
        rows = session.execute(select(IncidentRow.id, IncidentRow.owner_id)).all()
    result: dict[str | None, set[str]] = {USER_A: set(), USER_B: set(), None: set()}
    for incident_id, owner in rows:
        result[owner].add(incident_id)
    return result


def test_anonymous_client_sees_only_system_incidents(client, app):
    ids = _incident_ids(app)
    assert _ids(client) == ids[None]


def test_user_sees_own_and_system_incidents_only(client, app):
    ids = _incident_ids(app)
    a_headers = bearer(make_token(sub=USER_A, email="a@example.com"))
    b_headers = bearer(make_token(sub=USER_B, email="b@example.com"))

    a_visible = _ids(client, a_headers)
    assert ids[USER_A] <= a_visible
    assert ids[None] <= a_visible
    assert not (ids[USER_B] & a_visible)

    b_visible = _ids(client, b_headers)
    assert ids[USER_B] <= b_visible
    assert not (ids[USER_A] & b_visible)


def test_other_users_incident_detail_is_404(client, app):
    ids = _incident_ids(app)
    other = next(iter(ids[USER_B]))
    headers = bearer(make_token(sub=USER_A, email="a@example.com"))
    assert client.get(f"/api/v1/incidents/{other}", headers=headers).status_code == 404
    # The owner can read it.
    own = bearer(make_token(sub=USER_B, email="b@example.com"))
    assert client.get(f"/api/v1/incidents/{other}", headers=own).status_code == 200


def test_dashboard_counts_are_scoped(client, app):
    ids = _incident_ids(app)
    a_headers = bearer(make_token(sub=USER_A, email="a@example.com"))
    summary = client.get("/api/v1/dashboard/summary", headers=a_headers).json()
    assert summary["total_incidents"] == len(ids[USER_A]) + len(ids[None])


def test_invalid_token_is_rejected(client):
    response = client.get("/api/v1/incidents", headers=bearer("not-a-token"))
    assert response.status_code == 401
