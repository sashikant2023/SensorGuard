"""UT5: Unit tests for strict reading-by-reading evaluator (no point adjustment)."""

from __future__ import annotations

from detection.models import Alert
from evaluation.metrics import evaluate_predictions
from injector.anomalies import InjectedLabel


def test_ut5_strict_reading_by_reading_no_point_adjustment() -> None:
    labels = [
        InjectedLabel(
            run_id="ut5",
            sensor="level",
            anomaly_type="frozen",
            category="Corrupted",
            start_t=10,
            end_t=19,  # 10 anomalous readings
        )
    ]
    # Only 2 readings inside the 10-reading event alerted, plus 1 false positive at t=50
    alerts = [
        Alert(t=12, rule_id="R3", rule_name="Stuck", sensor="level", value=1.0, threshold=30.0, reason="stuck"),
        Alert(t=15, rule_id="R3", rule_name="Stuck", sensor="level", value=1.0, threshold=30.0, reason="stuck"),
        Alert(t=50, rule_id="R4", rule_name="Balance", sensor="level", value=0.03, threshold=0.02, reason="fp"),
    ]

    m = evaluate_predictions(total_readings=100, labels=labels, alerts=alerts, processing_ms_per_reading=0.05)

    # Strictly reading-by-reading: TP=2, FN=8 (NOT point-adjusted to TP=10!), FP=1, TN=89
    assert m.tp == 2
    assert m.fn == 8
    assert m.fp == 1
    assert m.tn == 89
    assert abs(m.precision - (2 / 3)) < 1e-5
    assert abs(m.recall - 0.2) < 1e-5
    assert abs(m.false_alarm_rate - (1 / 90)) < 1e-5
    # Event detection rate is reported separately (1/1 = 1.0) with delay = 12 - 10 = 2 s
    assert m.event_detection_rate == 1.0
    assert m.mean_delay_s == 2.0
