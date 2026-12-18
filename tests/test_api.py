import pytest
from fastapi.testclient import TestClient

from prism_dedup.main import app

client = TestClient(app)


def alert(i, **kw):
    base = {"alert_id": str(i), "source": "newswire", "ticker": "ABC", "company": "ABC Corp",
            "event_type": "insider_trade", "headline": "ABC Corp CFO sells 12,000 shares",
            "published_at": "2026-12-09T10:00:00+00:00"}
    return {**base, **kw}


def test_health():
    assert client.get("/health").json()["status"] == "ok"


def test_dedup_merges_and_keeps_distinct_events_apart():
    payload = {"alerts": [
        alert(1, source="filing", actor="CFO", amount_cr=1.2),
        alert(2, headline="CFO sells 12,000 shares of ABC Corp", published_at="2026-12-09T11:00:00+00:00", actor="CFO", amount_cr=1.2),
        alert(3, headline="ABC Corp CTO sells 8,000 shares", source="filing", actor="CTO", amount_cr=0.8),
    ]}
    body = client.post("/v1/dedup", json=payload).json()
    assert body["stats"]["alerts_in"] == 3 and body["stats"]["events_out"] == 2
    assert {e["n_alerts"] for e in body["events"]} == {2, 1}
    assert all(e["reasons"] for e in body["events"])


def test_naive_timestamps_are_accepted():
    payload = {"alerts": [alert(1), alert(2, published_at="2026-12-09T10:30:00", source="x")]}
    assert client.post("/v1/dedup", json=payload).status_code == 200


@pytest.mark.parametrize("payload", [
    {"alerts": []},
    {"alerts": [{"alert_id": "x"}]},
    {"alerts": [alert(1)], "threshold": 5},
    {"alerts": [alert(1), alert(1)]},
])
def test_bad_input_is_rejected_with_422(payload):
    assert client.post("/v1/dedup", json=payload).status_code == 422


def test_demo_endpoint_reports_quality():
    body = client.get("/v1/demo?seed=7").json()
    assert body["service"]["precision"] >= 0.99
    assert body["service"]["recall"] > body["baseline_exact_headline"]["recall"]
    assert client.get("/v1/demo?seed=-1").status_code == 422


def test_metrics_exposes_counters():
    client.get("/health")
    text = client.get("/metrics").text
    assert "prism_dedup_requests_total" in text and "prism_dedup_alerts_in_total" in text
