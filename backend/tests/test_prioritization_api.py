"""CP-17 API tests: GET /reports/{report_id}/priority."""

from __future__ import annotations

from app.services import build_report_from_finding_dicts


def _make_report(client, service) -> str:
    out = service.execute("demo", "repo")
    return out.report.id


def test_priority_endpoint_200_and_schema(client, service):
    report_id = _make_report(client, service)
    res = client.get(f"/reports/{report_id}/priority")
    assert res.status_code == 200, res.text
    body = res.json()

    assert body["report_id"] == report_id
    assert body["total_findings"] >= 1
    assert body["top_priority"] is not None
    assert body["findings"]
    assert body["total_findings"] == len(body["findings"])

    # Deterministic order: non-increasing scores.
    scores = [f["score"] for f in body["findings"]]
    assert scores == sorted(scores, reverse=True)

    for f in body["findings"]:
        assert {"finding_id", "title", "severity", "category", "score", "bucket",
                "factors", "evidence", "unknown_factors", "rationale"} <= set(f)
        assert 0.0 <= f["score"] <= 100.0
        assert f["bucket"] in ("immediate", "urgent", "planned", "monitor", "deferred")
        for factor in f["factors"]:
            assert factor["basis"]
        # unknown factors are always recorded
        joined = "\n".join(f["unknown_factors"])
        assert "exploit availability: unknown" in joined
        assert "reachability: unknown" in joined
        assert "CVSS: unknown" in joined
        assert "deployment exposure: unknown" in joined

    # Legend + notes present so consumers know what the score means / does not.
    assert body["scoring_notes"]
    assert body["unknown_factors_legend"]


def test_priority_top_is_critical_scanner(client, service):
    report_id = _make_report(client, service)
    body = client.get(f"/reports/{report_id}/priority").json()
    top = body["findings"][0]
    # The sample repo has a critical scanner SQL-injection finding (0.80
    # confidence): 50 + 16 + 10 = 76 -> immediate.
    assert top["severity"] == "critical"
    assert top["bucket"] == "immediate"
    assert body["top_priority"] == top["bucket"]


def test_priority_advisory_factor_present(client, service):
    report_id = _make_report(client, service)
    body = client.get(f"/reports/{report_id}/priority").json()
    # requirements.txt pins requests==2.4.1 -> embedded KB advisory
    # (CVE-2018-18612/18613). At least one finding must carry the
    # confirmed-known-vulnerability factor.
    advisory = [
        f for f in body["findings"]
        if any(fac["name"] == "known_vulnerability_advisory" for fac in f["factors"])
    ]
    assert advisory, "expected at least one advisory-anchored finding"
    for f in advisory:
        assert "CVE-" in " ".join(f["evidence"]) or any(
            "CVE-" in fac["basis"] for fac in f["factors"]
        )


def test_priority_unknown_report_404(client):
    assert client.get("/reports/nope/priority").status_code == 404


def test_priority_empty_report(client, service):
    rep = build_report_from_finding_dicts(repository="o/r", raw_findings=[])
    service.reports.save(rep, user_id=service.user_id)
    res = client.get(f"/reports/{rep.id}/priority")
    assert res.status_code == 200
    body = res.json()
    assert body["total_findings"] == 0
    assert body["findings"] == []
    assert body["top_priority"] is None
