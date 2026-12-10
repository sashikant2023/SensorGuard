"""Strict reading-by-reading and event-level evaluation metrics."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any, Sequence

from detection.models import Alert
from injector.anomalies import InjectedLabel


@dataclass(slots=True)
class EvaluationMetrics:
    """Primary reading-by-reading metrics (no point adjustment) + event comparison."""

    check_name: str
    total_readings: int
    tp: int
    fp: int
    fn: int
    tn: int
    precision: float
    recall: float
    false_alarm_rate: float
    f1_score: float
    mean_delay_s: float | None
    event_detection_rate: float
    detected_events: int
    total_events: int
    processing_ms_per_reading: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def evaluate_predictions(
    total_readings: int,
    labels: Sequence[InjectedLabel],
    alerts: Sequence[Alert],
    processing_ms_per_reading: float = 0.0,
    check_name: str = "C",
) -> EvaluationMetrics:
    """Score alerts strictly reading-by-reading with zero point adjustment."""
    if total_readings <= 0:
        raise ValueError("total_readings must be > 0.")

    gt_positive: set[int] = set()
    for lbl in labels:
        lo = max(0, lbl.start_t)
        hi = min(total_readings - 1, lbl.end_t)
        gt_positive.update(range(lo, hi + 1))

    pred_positive: set[int] = {
        a.t for a in alerts if 0 <= a.t < total_readings
    }

    tp = len(gt_positive & pred_positive)
    fp = len(pred_positive - gt_positive)
    fn = len(gt_positive - pred_positive)
    tn = total_readings - tp - fp - fn

    precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    false_alarm_rate = fp / (fp + tn) if (fp + tn) > 0 else 0.0
    f1_score = (
        2.0 * precision * recall / (precision + recall)
        if (precision + recall) > 0
        else 0.0
    )

    # Event-level comparison (reported separately, never alters reading-level counts)
    alert_times = sorted(pred_positive)
    delays: list[int] = []
    detected_events = 0
    for lbl in labels:
        in_event = [t for t in alert_times if lbl.start_t <= t <= lbl.end_t]
        if in_event:
            detected_events += 1
            delays.append(in_event[0] - lbl.start_t)

    total_events = len(labels)
    event_detection_rate = detected_events / total_events if total_events > 0 else 0.0
    mean_delay_s = sum(delays) / len(delays) if delays else None

    return EvaluationMetrics(
        check_name=check_name,
        total_readings=total_readings,
        tp=tp,
        fp=fp,
        fn=fn,
        tn=tn,
        precision=round(precision, 6),
        recall=round(recall, 6),
        false_alarm_rate=round(false_alarm_rate, 6),
        f1_score=round(f1_score, 6),
        mean_delay_s=round(mean_delay_s, 3) if mean_delay_s is not None else None,
        event_detection_rate=round(event_detection_rate, 6),
        detected_events=detected_events,
        total_events=total_events,
        processing_ms_per_reading=round(processing_ms_per_reading, 6),
    )
