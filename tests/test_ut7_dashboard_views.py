"""UT7: Functional tests for Dashboard views, Rules persistence, Alerts ack, and CSV export."""

from __future__ import annotations

import pytest
from django.test import Client

from sensorguard.models import Alert, Result, Rule
from sensorguard.services import ingest_dataset


@pytest.mark.django_db
def test_ut7_dashboard_views_and_workflows() -> None:
    run = ingest_dataset(
        run_id="ut7_run",
        generate=True,
        seed=42,
        duration_s=650,
        inject_anomalies=True,
        run_checks=True,
        check_mode="C",
    )
    client = Client()

    # Live page & JSON polling endpoint
    resp = client.get(f"/?run_id={run.run_id}")
    assert resp.status_code == 200
    assert b"Live Telemetry" in resp.content

    live_json = client.get(f"/api/live/?run_id={run.run_id}")
    assert live_json.status_code == 200
    payload = live_json.json()
    assert payload["run_id"] == "ut7_run"
    assert len(payload["sensors"]) == 4
    assert len(payload["active_alerts"]) > 0

    # Acknowledge one alert via API
    first_alert_id = payload["active_alerts"][0]["id"]
    ack_resp = client.post(
        f"/api/alerts/{first_alert_id}/acknowledge/",
        HTTP_X_REQUESTED_WITH="XMLHttpRequest",
    )
    assert ack_resp.status_code == 200
    assert Alert.objects.get(pk=first_alert_id).acknowledged is True

    # Alerts page
    alerts_resp = client.get(f"/alerts/?run_id={run.run_id}&status=acknowledged")
    assert alerts_resp.status_code == 200
    assert b"Acknowledged" in alerts_resp.content

    # Rules page: modify R2 threshold and disable R5, then reset to defaults
    rules_get = client.get("/rules/")
    assert rules_get.status_code == 200

    post_data = {}
    for r in Rule.objects.all():
        post_data[f"threshold_{r.code}"] = "0.09" if r.code == "R2" else str(r.threshold)
        if r.secondary_threshold is not None:
            post_data[f"secondary_{r.code}"] = str(r.secondary_threshold)
        post_data[f"window_{r.code}"] = str(r.window_s)
        if r.code != "R5":
            post_data[f"enabled_{r.code}"] = "on"

    save_resp = client.post("/rules/", data=post_data)
    assert save_resp.status_code == 302
    assert Rule.objects.get(code="R2").threshold == 0.09
    assert Rule.objects.get(code="R5").enabled is False

    reset_resp = client.post("/rules/reset/")
    assert reset_resp.status_code == 302
    assert Rule.objects.get(code="R2").threshold == 0.05
    assert Rule.objects.get(code="R5").enabled is True

    # Experiments page: evaluate B and export CSV
    exp_resp = client.post("/experiments/", data={"run_id": run.run_id, "check_name": "B"})
    assert exp_resp.status_code == 302
    assert Result.objects.filter(run=run, check_name="B").exists()

    csv_resp = client.get(f"/experiments/export/?run_id={run.run_id}")
    assert csv_resp.status_code == 200
    assert "text/csv" in csv_resp["Content-Type"]
    csv_text = csv_resp.content.decode("utf-8")
    assert "precision,recall,false_alarm_rate" in csv_text
    assert "ut7_run" in csv_text
