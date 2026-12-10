"""Dashboard views and JSON API endpoints for SensorGuard."""

from __future__ import annotations

import csv
import json
from collections import defaultdict
from typing import Any

from django.contrib import messages
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from sensorguard.models import Alert, Reading, Result, Rule, Run, Sensor
from sensorguard.services import (
    evaluate_run_in_db,
    ingest_dataset,
    seed_default_sensors_and_rules,
)


def _get_selected_run(request: HttpRequest) -> Run | None:
    run_id = request.GET.get("run_id") or request.POST.get("run_id")
    if run_id:
        return Run.objects.filter(run_id=run_id).first()
    return Run.objects.order_by("-created_at", "-id").first()


def _build_live_payload(run: Run, end_t: int | None = None) -> dict[str, Any]:
    """Assemble latest sensor values, 10-minute chart series, and active alerts."""
    max_row = Reading.objects.filter(run=run).order_by("-t").values_list("t", flat=True).first()
    if max_row is None:
        return {
            "run_id": run.run_id,
            "current_t": 0,
            "sensors": [],
            "chart": {"labels": [], "level": [], "alert_points": []},
            "active_alerts": [],
            "total_open_alerts": 0,
        }

    current_t = min(max_row, end_t) if end_t is not None else max_row
    window_start = max(0, current_t - 599)

    rows = (
        Reading.objects.filter(run=run, t__gte=window_start, t__lte=current_t)
        .select_related("sensor")
        .order_by("t")
        .values_list("t", "sensor__name", "value")
    )
    series_by_t: dict[int, dict[str, float]] = defaultdict(dict)
    for t_val, sensor_name, val in rows:
        series_by_t[t_val][sensor_name] = val

    sorted_ts = sorted(series_by_t.keys())
    latest_vals = series_by_t[sorted_ts[-1]] if sorted_ts else {}

    open_alerts_qs = (
        Alert.objects.filter(run=run, acknowledged=False, t__lte=current_t)
        .select_related("rule", "sensor")
        .order_by("-t", "-id")
    )
    open_alerts = list(open_alerts_qs[:50])
    alerted_sensors = {a.sensor.name for a in open_alerts_qs if a.sensor is not None}
    system_has_alert = open_alerts_qs.exists()

    sensors_db = list(Sensor.objects.order_by("id"))
    sensor_cards = []
    for s in sensors_db:
        val = latest_vals.get(s.name, 0.0)
        is_alert = s.name in alerted_sensors or (s.name == "level" and system_has_alert and not alerted_sensors)
        sensor_cards.append(
            {
                "name": s.name,
                "unit": s.unit,
                "value": round(val, 4) if s.name != "pump_state" else int(round(val)),
                "status": "ALERT" if is_alert else "OK",
                "min_valid": s.min_valid,
                "max_valid": s.max_valid,
            }
        )

    open_alert_ts = {a.t for a in open_alerts_qs if a.t >= window_start}
    level_series = [round(series_by_t[t].get("level", 0.0), 4) for t in sorted_ts]
    alert_points = [
        round(series_by_t[t].get("level", 0.0), 4) if t in open_alert_ts else None
        for t in sorted_ts
    ]

    active_alerts_data = [
        {
            "id": a.id,
            "t": a.t,
            "rule_code": a.rule.code,
            "rule_name": a.rule.name,
            "sensor": a.sensor.name if a.sensor else "system",
            "value": round(a.value, 4),
            "threshold": round(a.threshold, 4),
            "severity": a.severity,
            "reason": a.reason,
        }
        for a in open_alerts
    ]

    return {
        "run_id": run.run_id,
        "current_t": current_t,
        "sensors": sensor_cards,
        "chart": {
            "labels": sorted_ts,
            "level": level_series,
            "alert_points": alert_points,
        },
        "active_alerts": active_alerts_data,
        "total_open_alerts": open_alerts_qs.count(),
    }


@require_GET
def live_dashboard(request: HttpRequest) -> HttpResponse:
    """Live monitoring page with sensor cards, 10-min chart, and active alerts."""
    seed_default_sensors_and_rules()
    runs = list(Run.objects.order_by("-created_at", "-id"))
    selected_run = _get_selected_run(request)
    payload = _build_live_payload(selected_run) if selected_run else None
    return render(
        request,
        "sensorguard/live.html",
        {
            "active_nav": "live",
            "runs": runs,
            "selected_run": selected_run,
            "live_payload": payload,
            "live_payload_json": json.dumps(payload) if payload else "null",
        },
    )


@require_GET
def api_live_state(request: HttpRequest) -> JsonResponse:
    """JSON polling endpoint (~2 s) for Live dashboard."""
    run = _get_selected_run(request)
    if run is None:
        return JsonResponse({"error": "No simulation run available."}, status=404)
    end_t_raw = request.GET.get("t")
    end_t = int(end_t_raw) if end_t_raw and end_t_raw.isdigit() else None
    return JsonResponse(_build_live_payload(run, end_t=end_t))


@require_POST
def api_generate_sample_run(request: HttpRequest) -> HttpResponse:
    """Generate and ingest a default 1-hour sample run with anomalies."""
    run_id = f"sample_run_{int(timezone.now().timestamp())}"
    run = ingest_dataset(
        run_id=run_id,
        generate=True,
        seed=42,
        duration_s=900,
        inject_anomalies=True,
        run_checks=True,
        check_mode="C",
    )
    messages.success(request, f"Generated sample run '{run.run_id}' with {run.alerts.count()} alerts.")
    return redirect(f"/?run_id={run.run_id}")


@require_POST
def api_acknowledge_alert(request: HttpRequest, alert_id: int) -> HttpResponse:
    """Acknowledge an alert via JSON fetch or standard form POST."""
    alert = get_object_or_404(Alert, pk=alert_id)
    alert.acknowledged = True
    alert.acknowledged_at = timezone.now()
    alert.save(update_fields=["acknowledged", "acknowledged_at"])

    if request.headers.get("X-Requested-With") == "XMLHttpRequest" or "application/json" in request.headers.get("Accept", ""):
        return JsonResponse({"status": "ok", "id": alert.id, "acknowledged": True})

    next_url = request.POST.get("next") or request.META.get("HTTP_REFERER") or "/alerts/"
    return redirect(next_url)


@require_POST
def api_acknowledge_all_alerts(request: HttpRequest) -> HttpResponse:
    """Acknowledge all open alerts for a run."""
    run_id = request.POST.get("run_id")
    qs = Alert.objects.filter(acknowledged=False)
    if run_id:
        qs = qs.filter(run__run_id=run_id)
    updated = qs.update(acknowledged=True, acknowledged_at=timezone.now())

    if request.headers.get("X-Requested-With") == "XMLHttpRequest" or "application/json" in request.headers.get("Accept", ""):
        return JsonResponse({"status": "ok", "acknowledged_count": updated})

    messages.success(request, f"Acknowledged {updated} alert(s).")
    next_url = request.POST.get("next") or request.META.get("HTTP_REFERER") or "/alerts/"
    return redirect(next_url)


@require_GET
def alerts_view(request: HttpRequest) -> HttpResponse:
    """Alert history and acknowledgement page."""
    seed_default_sensors_and_rules()
    runs = list(Run.objects.order_by("-created_at", "-id"))
    rules = list(Rule.objects.order_by("code"))

    qs = Alert.objects.select_related("run", "rule", "sensor").order_by("-t", "-id")
    run_filter = request.GET.get("run_id", "")
    rule_filter = request.GET.get("rule", "")
    status_filter = request.GET.get("status", "all")

    if run_filter:
        qs = qs.filter(run__run_id=run_filter)
    if rule_filter:
        qs = qs.filter(rule__code=rule_filter)
    if status_filter == "open":
        qs = qs.filter(acknowledged=False)
    elif status_filter == "acknowledged":
        qs = qs.filter(acknowledged=True)

    return render(
        request,
        "sensorguard/alerts.html",
        {
            "active_nav": "alerts",
            "alerts": list(qs[:250]),
            "total_count": qs.count(),
            "runs": runs,
            "rules": rules,
            "run_filter": run_filter,
            "rule_filter": rule_filter,
            "status_filter": status_filter,
        },
    )


def rules_view(request: HttpRequest) -> HttpResponse:
    """View and edit detection rule thresholds and enabled flags."""
    seed_default_sensors_and_rules()
    rules = list(Rule.objects.select_related("sensor").order_by("code"))

    if request.method == "POST":
        for rule in rules:
            thresh_raw = request.POST.get(f"threshold_{rule.code}")
            sec_raw = request.POST.get(f"secondary_{rule.code}")
            win_raw = request.POST.get(f"window_{rule.code}")
            enabled_val = request.POST.get(f"enabled_{rule.code}") == "on"

            try:
                if thresh_raw is not None and thresh_raw.strip() != "":
                    rule.threshold = float(thresh_raw)
                if sec_raw is not None and sec_raw.strip() != "":
                    rule.secondary_threshold = float(sec_raw)
                if win_raw is not None and win_raw.strip() != "":
                    rule.window_s = max(1, int(float(win_raw)))
                rule.enabled = enabled_val
                rule.save()
            except ValueError:
                messages.error(request, f"Invalid numeric value for rule {rule.code}.")
                return redirect("rules")

        messages.success(request, "Rule thresholds and enabled flags saved to database.")
        return redirect("rules")

    return render(
        request,
        "sensorguard/rules.html",
        {
            "active_nav": "rules",
            "rules": rules,
        },
    )


@require_POST
def rules_reset_view(request: HttpRequest) -> HttpResponse:
    """Reset all rules in DB back to their default thresholds and enabled=True."""
    seed_default_sensors_and_rules()
    for rule in Rule.objects.all():
        rule.reset_to_default()
    messages.success(request, "All rules reset to default configuration.")
    return redirect("rules")


def experiments_view(request: HttpRequest) -> HttpResponse:
    """Select run/check, trigger evaluation, view results table & chart."""
    seed_default_sensors_and_rules()
    runs = list(Run.objects.order_by("-created_at", "-id"))
    selected_run = _get_selected_run(request)
    check_choices = ["C", "B", "R1", "R2", "R3", "R4", "R5", "all"]

    if request.method == "POST":
        run_id = request.POST.get("run_id")
        check_name = request.POST.get("check_name", "C")
        run = get_object_or_404(Run, run_id=run_id)
        if check_name == "all":
            for code in ("R1", "R2", "R3", "R4", "R5", "C", "B"):
                evaluate_run_in_db(run, check_name=code, persist_alerts=(code == "C"), replace_existing_alerts=(code == "C"))
            messages.success(request, f"Evaluated all checks (R1-R5, C, B) on '{run.run_id}'.")
        else:
            evaluate_run_in_db(run, check_name=check_name, persist_alerts=True)
            messages.success(request, f"Evaluated check '{check_name}' on '{run.run_id}'.")
        return redirect(f"/experiments/?run_id={run.run_id}")

    results_qs = Result.objects.select_related("run").order_by("-created_at", "check_name")
    if selected_run:
        run_results = list(results_qs.filter(run=selected_run)[:50])
    else:
        run_results = list(results_qs[:50])

    # Latest result per check_name for Chart.js comparison
    latest_by_check: dict[str, Result] = {}
    for res in reversed(run_results):
        latest_by_check[res.check_name] = res
    chart_checks = [c for c in ("R1", "R2", "R3", "R4", "R5", "C", "B") if c in latest_by_check]
    chart_payload = {
        "labels": chart_checks,
        "precision": [round(latest_by_check[c].precision, 4) for c in chart_checks],
        "recall": [round(latest_by_check[c].recall, 4) for c in chart_checks],
        "f1": [round(latest_by_check[c].f1_score, 4) for c in chart_checks],
    }

    return render(
        request,
        "sensorguard/experiments.html",
        {
            "active_nav": "experiments",
            "runs": runs,
            "selected_run": selected_run,
            "check_choices": check_choices,
            "results": run_results,
            "chart_payload_json": json.dumps(chart_payload),
        },
    )


@require_GET
def export_results_csv(request: HttpRequest) -> HttpResponse:
    """Export Result table rows as downloadable CSV."""
    run_id = request.GET.get("run_id")
    qs = Result.objects.select_related("run").order_by("-created_at", "check_name")
    if run_id:
        qs = qs.filter(run__run_id=run_id)

    response = HttpResponse(content_type="text/csv")
    filename = f"sensorguard_results_{run_id or 'all'}.csv"
    response["Content-Disposition"] = f'attachment; filename="{filename}"'

    writer = csv.writer(response)
    writer.writerow([
        "run_id",
        "check_name",
        "tp",
        "fp",
        "fn",
        "tn",
        "precision",
        "recall",
        "false_alarm_rate",
        "f1_score",
        "mean_delay_s",
        "event_detection_rate",
        "processing_ms_per_reading",
        "created_at",
    ])
    for r in qs:
        writer.writerow([
            r.run.run_id,
            r.check_name,
            r.tp,
            r.fp,
            r.fn,
            r.tn,
            r.precision,
            r.recall,
            r.false_alarm_rate,
            r.f1_score,
            r.mean_delay_s if r.mean_delay_s is not None else "",
            r.event_detection_rate,
            r.processing_ms_per_reading,
            r.created_at.isoformat(),
        ])
    return response
