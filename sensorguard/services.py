"""Service layer bridging simulator/injector/detection/evaluation with Django ORM."""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path
from typing import Sequence

from django.db import transaction

from detection.engine import ChecksEngine
from detection.models import Alert as EngineAlert
from detection.rules import (
    MassBalanceRule,
    PumpStateRule,
    RangeRule,
    RateOfChangeRule,
    StuckValueRule,
    ZScoreBaseline,
)
from evaluation.metrics import EvaluationMetrics, evaluate_predictions
from injector.anomalies import InjectedLabel, inject_standard_suite, load_labels_csv
from sensorguard.models import Alert, InjectedEvent, Reading, Result, Rule, Run, Sensor
from simulator.io import load_readings_csv
from simulator.tank import ReadingRecord, TankConfig, TankSimulator

DEFAULT_SENSORS = [
    {
        "name": "level",
        "unit": "m",
        "min_valid": 0.0,
        "max_valid": 2.0,
        "description": "Water level inside tank (physical bounds 0.0-2.0 m)",
    },
    {
        "name": "inflow",
        "unit": "m³/s",
        "min_valid": 0.0,
        "max_valid": 0.030,
        "description": "Pump inlet volumetric flow rate",
    },
    {
        "name": "outflow",
        "unit": "m³/s",
        "min_valid": 0.0,
        "max_valid": 0.035,
        "description": "Demand outlet volumetric flow rate",
    },
    {
        "name": "pump_state",
        "unit": "state",
        "min_valid": 0.0,
        "max_valid": 1.0,
        "description": "Hysteresis pump state (0=OFF, 1=ON)",
    },
]


def seed_default_sensors_and_rules() -> None:
    """Idempotently populate default Sensor and Rule records."""
    sensor_map: dict[str, Sensor] = {}
    for spec in DEFAULT_SENSORS:
        sensor_obj, _ = Sensor.objects.get_or_create(
            name=spec["name"],
            defaults={
                "unit": spec["unit"],
                "min_valid": spec["min_valid"],
                "max_valid": spec["max_valid"],
                "description": spec["description"],
            },
        )
        sensor_map[spec["name"]] = sensor_obj

    default_rules = [
        {
            "code": "R1",
            "name": "Range Check",
            "sensor": sensor_map["level"],
            "threshold": 2.0,
            "secondary_threshold": 0.0,
            "window_s": 1,
            "params_json": {"min_value": 0.0, "max_value": 2.0},
            "description": "Alert if level < min_value (0.0 m) or > max_value (2.0 m).",
        },
        {
            "code": "R2",
            "name": "Rate of Change Check",
            "sensor": sensor_map["level"],
            "threshold": 0.05,
            "secondary_threshold": None,
            "window_s": 1,
            "params_json": {},
            "description": "Alert if 1-second level change exceeds max_rate (0.05 m/s).",
        },
        {
            "code": "R3",
            "name": "Stuck Value Check",
            "sensor": sensor_map["level"],
            "threshold": 30.0,
            "secondary_threshold": 1e-6,
            "window_s": 30,
            "params_json": {"epsilon": 1e-6},
            "description": "Alert if level stays unchanged over 30 s while tank is active.",
        },
        {
            "code": "R4",
            "name": "Mass Balance Check",
            "sensor": sensor_map["level"],
            "threshold": 0.02,
            "secondary_threshold": None,
            "window_s": 10,
            "params_json": {"area": 1.0, "dt": 1.0},
            "description": "Alert if 10 s level change deviates from volume balance beyond ±0.02 m.",
        },
        {
            "code": "R5",
            "name": "Pump-Flow Consistency Check",
            "sensor": sensor_map["inflow"],
            "threshold": 0.005,
            "secondary_threshold": None,
            "window_s": 1,
            "params_json": {},
            "description": "Alert if pump state contradicts measured inflow beyond tolerance ε.",
        },
        {
            "code": "C",
            "name": "Combined Checks (R1-R5)",
            "sensor": None,
            "threshold": 1.0,
            "secondary_threshold": None,
            "window_s": 30,
            "params_json": {},
            "description": "Fires if any enabled rule among R1-R5 fires.",
        },
        {
            "code": "B",
            "name": "Z-Score Baseline",
            "sensor": sensor_map["level"],
            "threshold": 3.0,
            "secondary_threshold": None,
            "window_s": 60,
            "params_json": {"min_samples": 30},
            "description": "Alert if |z| > 3.0 over a 60 s rolling window.",
        },
    ]

    for r in default_rules:
        Rule.objects.get_or_create(
            code=r["code"],
            defaults={
                "name": r["name"],
                "sensor": r["sensor"],
                "threshold": r["threshold"],
                "secondary_threshold": r["secondary_threshold"],
                "window_s": r["window_s"],
                "params_json": r["params_json"],
                "enabled": True,
                "description": r["description"],
                "default_threshold": r["threshold"],
                "default_secondary_threshold": r["secondary_threshold"],
                "default_window_s": r["window_s"],
                "default_params_json": dict(r["params_json"]),
            },
        )


def build_engine_from_db() -> ChecksEngine:
    """Construct a ChecksEngine reflecting the current DB Rule thresholds and enabled flags."""
    seed_default_sensors_and_rules()
    rules_by_code = {r.code: r for r in Rule.objects.select_related("sensor").all()}

    r1_db = rules_by_code["R1"]
    r2_db = rules_by_code["R2"]
    r3_db = rules_by_code["R3"]
    r4_db = rules_by_code["R4"]
    r5_db = rules_by_code["R5"]
    b_db = rules_by_code["B"]

    min_val = (
        r1_db.secondary_threshold
        if r1_db.secondary_threshold is not None
        else float(r1_db.params_json.get("min_value", 0.0))
    )
    r1 = RangeRule(
        sensor=r1_db.sensor.name if r1_db.sensor else "level",
        min_value=min_val,
        max_value=r1_db.threshold,
        enabled=r1_db.enabled,
    )
    r2 = RateOfChangeRule(
        sensor=r2_db.sensor.name if r2_db.sensor else "level",
        max_rate=r2_db.threshold,
        enabled=r2_db.enabled,
    )
    r3 = StuckValueRule(
        sensor=r3_db.sensor.name if r3_db.sensor else "level",
        window_s=max(2, int(r3_db.window_s or r3_db.threshold)),
        epsilon=float(r3_db.params_json.get("epsilon", 1e-6)),
        enabled=r3_db.enabled,
    )
    r4 = MassBalanceRule(
        sensor=r4_db.sensor.name if r4_db.sensor else "level",
        tolerance=r4_db.threshold,
        window_s=max(1, int(r4_db.window_s)),
        area=float(r4_db.params_json.get("area", 1.0)),
        dt=float(r4_db.params_json.get("dt", 1.0)),
        enabled=r4_db.enabled,
    )
    r5 = PumpStateRule(
        sensor=r5_db.sensor.name if r5_db.sensor else "inflow",
        epsilon=r5_db.threshold,
        enabled=r5_db.enabled,
    )
    b = ZScoreBaseline(
        sensor=b_db.sensor.name if b_db.sensor else "level",
        z_threshold=b_db.threshold,
        window_s=max(5, int(b_db.window_s)),
        min_samples=int(b_db.params_json.get("min_samples", 30)),
        enabled=b_db.enabled,
    )
    return ChecksEngine(rules=[r1, r2, r3, r4, r5], baseline=b)


def load_readings_for_run(run: Run) -> list[ReadingRecord]:
    """Pivot normalized DB Reading rows for a Run into 1 Hz ReadingRecord sequence."""
    rows = (
        Reading.objects.filter(run=run)
        .select_related("sensor")
        .order_by("t")
        .values_list("t", "sensor__name", "value")
    )
    buckets: dict[int, dict[str, float]] = defaultdict(dict)
    for t, sensor_name, value in rows:
        buckets[t][sensor_name] = value

    records: list[ReadingRecord] = []
    for t in sorted(buckets.keys()):
        b = buckets[t]
        records.append(
            ReadingRecord(
                t=t,
                level=float(b.get("level", 0.0)),
                inflow=float(b.get("inflow", 0.0)),
                outflow=float(b.get("outflow", 0.0)),
                pump_state=int(round(b.get("pump_state", 0.0))),
            )
        )
    return records


def load_labels_for_run(run: Run) -> list[InjectedLabel]:
    """Load InjectedEvent rows for a Run as InjectedLabel dataclasses."""
    events = InjectedEvent.objects.filter(run=run).select_related("sensor").order_by("start_t")
    return [
        InjectedLabel(
            run_id=run.run_id,
            sensor=ev.sensor.name if ev.sensor else "level",
            anomaly_type=ev.anomaly_type,
            category=ev.category,
            start_t=ev.start_t,
            end_t=ev.end_t,
            params=ev.params_json or {},
        )
        for ev in events
    ]


def _persist_alerts(run: Run, engine_alerts: Sequence[EngineAlert]) -> int:
    sensor_map = {s.name: s for s in Sensor.objects.all()}
    rule_map = {r.code: r for r in Rule.objects.all()}
    alert_objs = [
        Alert(
            run=run,
            t=a.t,
            rule=rule_map[a.rule_id],
            sensor=sensor_map.get(a.sensor),
            value=a.value,
            threshold=a.threshold,
            severity=a.severity,
            reason=a.reason,
            acknowledged=a.acknowledged,
        )
        for a in engine_alerts
        if a.rule_id in rule_map
    ]
    if alert_objs:
        Alert.objects.bulk_create(alert_objs, batch_size=1000)
    return len(alert_objs)


def evaluate_run_in_db(
    run: Run,
    check_name: str = "C",
    persist_alerts: bool = True,
    replace_existing_alerts: bool = False,
) -> tuple[Result, EvaluationMetrics]:
    """Run ChecksEngine on DB readings for a Run and persist Result (and Alerts)."""
    seed_default_sensors_and_rules()
    readings = load_readings_for_run(run)
    if not readings:
        raise ValueError(f"Run '{run.run_id}' has no readings to evaluate.")
    labels = load_labels_for_run(run)
    engine = build_engine_from_db()

    alerts, ms_per_reading = engine.evaluate_stream(readings, mode=check_name)
    metrics = evaluate_predictions(
        total_readings=len(readings),
        labels=labels,
        alerts=alerts,
        processing_ms_per_reading=ms_per_reading,
        check_name=check_name,
    )

    with transaction.atomic():
        if persist_alerts:
            if replace_existing_alerts:
                Alert.objects.filter(run=run).delete()
            else:
                rule_obj = Rule.objects.filter(code=check_name).first()
                if rule_obj is not None:
                    Alert.objects.filter(run=run, rule=rule_obj).delete()
            _persist_alerts(run, alerts)

        result_obj = Result.objects.create(
            run=run,
            check_name=check_name,
            tp=metrics.tp,
            fp=metrics.fp,
            fn=metrics.fn,
            tn=metrics.tn,
            precision=metrics.precision,
            recall=metrics.recall,
            false_alarm_rate=metrics.false_alarm_rate,
            f1_score=metrics.f1_score,
            mean_delay_s=metrics.mean_delay_s,
            event_detection_rate=metrics.event_detection_rate,
            processing_ms_per_reading=metrics.processing_ms_per_reading,
        )

    return result_obj, metrics


def ingest_dataset(
    run_id: str,
    readings_csv: str | Path | None = None,
    labels_csv: str | Path | None = None,
    generate: bool = False,
    seed: int = 42,
    duration_s: int = 3600,
    inject_anomalies: bool = True,
    is_calibration: bool = False,
    run_checks: bool = True,
    check_mode: str = "C",
) -> Run:
    """Ingest CSV files or freshly generated simulated data into PostgreSQL/SQLite."""
    seed_default_sensors_and_rules()
    sensor_map = {s.name: s for s in Sensor.objects.all()}

    if readings_csv is not None:
        readings = load_readings_csv(readings_csv)
        labels = load_labels_csv(labels_csv) if labels_csv else []
        config_dict = {"source": str(readings_csv), "seed": seed, "duration_s": len(readings)}
    elif generate:
        cfg = TankConfig(seed=seed, duration_s=duration_s)
        clean = TankSimulator(cfg).run()
        if inject_anomalies:
            readings, labels = inject_standard_suite(clean, run_id=run_id, seed=seed + 1000)
        else:
            readings, labels = clean, []
        config_dict = cfg.to_dict()
    else:
        raise ValueError("Provide readings_csv or set generate=True.")

    with transaction.atomic():
        Run.objects.filter(run_id=run_id).delete()
        run = Run.objects.create(
            run_id=run_id,
            seed=seed,
            duration_s=len(readings),
            config_json=config_dict,
            is_calibration=is_calibration,
        )

        reading_objs: list[Reading] = []
        for rec in readings:
            reading_objs.append(
                Reading(run=run, sensor=sensor_map["level"], t=rec.t, value=rec.level)
            )
            reading_objs.append(
                Reading(run=run, sensor=sensor_map["inflow"], t=rec.t, value=rec.inflow)
            )
            reading_objs.append(
                Reading(run=run, sensor=sensor_map["outflow"], t=rec.t, value=rec.outflow)
            )
            reading_objs.append(
                Reading(
                    run=run,
                    sensor=sensor_map["pump_state"],
                    t=rec.t,
                    value=float(rec.pump_state),
                )
            )
        Reading.objects.bulk_create(reading_objs, batch_size=5000)

        event_objs = [
            InjectedEvent(
                run=run,
                sensor=sensor_map.get(lbl.sensor),
                anomaly_type=lbl.anomaly_type,
                category=lbl.category,
                start_t=lbl.start_t,
                end_t=lbl.end_t,
                params_json=lbl.params,
            )
            for lbl in labels
        ]
        if event_objs:
            InjectedEvent.objects.bulk_create(event_objs)

    if run_checks:
        evaluate_run_in_db(
            run,
            check_name=check_mode,
            persist_alerts=True,
            replace_existing_alerts=True,
        )

    return run
