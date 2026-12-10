"""Alert dataclass emitted by detection rules."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(slots=True)
class Alert:
    """Represents a single anomaly alert emitted at reading timestamp t."""

    t: int
    rule_id: str
    rule_name: str
    sensor: str
    value: float
    threshold: float
    reason: str
    severity: str = "warning"
    acknowledged: bool = False

    def to_dict(self) -> dict[str, object]:
        return {
            "t": self.t,
            "rule_id": self.rule_id,
            "rule_name": self.rule_name,
            "sensor": self.sensor,
            "value": self.value,
            "threshold": self.threshold,
            "reason": self.reason,
            "severity": self.severity,
            "acknowledged": self.acknowledged,
        }
