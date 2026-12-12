"""Security tests (Person 3) — blueprint §6, matrix §4.1 (Retry-After).

Covers secret redaction (helper + logging.Filter), evidence-based
security-informed prioritization by stage criticality (which does NOT alter
the deterministic detection-engine severity), and the 429 `Retry-After`
header contract on the rate limiter.
"""
from __future__ import annotations

import logging
import uuid

import pytest
from fastapi import HTTPException

from app.logguard.api.dependencies import RateLimiter
from app.logguard.intelligence.security import (
    CORE_STAGES,
    SecretRedactionFilter,
    assess_security_risk,
    redact_secrets,
)


# --- secret redaction -------------------------------------------------------

def test_redact_secrets_masks_key_assignment():
    out = redact_secrets("request failed api_key=abc123 token=xyz789")
    assert "abc123" not in out
    assert "xyz789" not in out


def test_redact_secrets_masks_bearer():
    out = redact_secrets("Authorization: Bearer eyJhbGciOi.x.y")
    assert "eyJhbGciOi" not in out


def test_redact_secrets_leaves_plain_ids():
    # Batch/incident UUIDs must not be clobbered.
    uid = str(uuid.uuid4())
    assert uid in redact_secrets(f"batch {uid} processed")


def test_redaction_filter_masks_log_record():
    f = SecretRedactionFilter()
    record = logging.LogRecord("svc", logging.INFO, "log line", 0, "api_key=SECRETVAL", (), None)
    f.filter(record)
    assert "SECRETVAL" not in str(record.msg)


def test_redaction_filter_is_a_logging_filter():
    assert isinstance(SecretRedactionFilter(), logging.Filter)


# --- 429 Retry-After --------------------------------------------------------

def test_rate_limiter_429_carries_retry_after():
    limiter = RateLimiter()
    limit = 2
    for _ in range(limit):
        limiter.check("1.1.1.1", "POST", limit)
    with pytest.raises(HTTPException) as excinfo:
        limiter.check("1.1.1.1", "POST", limit)
    assert excinfo.value.status_code == 429
    assert excinfo.value.headers is not None
    assert int(excinfo.value.headers["Retry-After"]) >= 1


def test_rate_limiter_per_key_isolates_ips():
    limiter = RateLimiter()
    limiter.check("1.1.1.1", "POST", 1)
    # A different IP is unaffected.
    assert limiter.try_check("2.2.2.2", "POST", 1) is True
    # The first IP is now exhausted.
    assert limiter.try_check("1.1.1.1", "POST", 1) is False


# --- security-informed prioritization (stage criticality) -------------------

def test_core_stages_are_storage_and_transmitter():
    assert CORE_STAGES == {"storage", "transmitter"}


def test_escalates_high_to_critical_for_core_loss():
    ev = [{"type": "transmission_loss", "metrics": {"stage": "transmitter", "loss_pct": 0.06}}]
    a = assess_security_risk("high", ev)
    assert a.effective_priority == "critical"
    assert a.escalated is True
    assert "transmitter" in a.core_stages_involved
    # The deterministic base priority is preserved, not overwritten.
    assert a.base_priority == "high"


def test_critical_at_core_is_not_a_new_escalation():
    ev = [{"type": "processing_loss", "metrics": {"stage": "storage", "loss_pct": 0.12}}]
    a = assess_security_risk("critical", ev)
    assert a.effective_priority == "critical"
    assert a.escalated is False


def test_medium_core_loss_is_not_escalated():
    ev = [{"type": "transmission_loss", "metrics": {"stage": "transmitter"}}]
    a = assess_security_risk("medium", ev)
    assert a.effective_priority == "medium"
    assert a.escalated is False
    assert a.core_stages_involved == ["transmitter"]


def test_non_core_loss_reports_no_involvement():
    ev = [{"type": "collection_loss", "metrics": {"stage": "collector"}}]
    a = assess_security_risk("high", ev)
    assert a.core_stages_involved == []
    assert a.escalated is False
    assert a.effective_priority == "high"


def test_multi_stage_loss_uses_detected_stages():
    ev = [
        {
            "type": "multi_stage_loss",
            "metrics": {"detected_stages": ["collector", "transmitter"], "stages": ["collector", "transmitter", "processor", "storage"]},
        }
    ]
    a = assess_security_risk("high", ev)
    assert "transmitter" in a.core_stages_involved
    assert a.effective_priority == "critical"


def test_assessment_does_not_mutate_input_evidence():
    ev = [{"type": "transmission_loss", "metrics": {"stage": "transmitter"}}]
    snapshot = {"type": ev[0]["type"], "metrics": dict(ev[0]["metrics"])}
    assess_security_risk("high", ev)
    assert ev == [snapshot]
