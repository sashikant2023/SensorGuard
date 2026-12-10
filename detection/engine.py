"""ChecksEngine orchestrating R1-R5, Combined (C), and Z-score baseline (B)."""

from __future__ import annotations

import time
from typing import Sequence

from detection.base import Rule
from detection.models import Alert
from detection.rules import (
    CombinedRule,
    MassBalanceRule,
    PumpStateRule,
    RangeRule,
    RateOfChangeRule,
    StuckValueRule,
    ZScoreBaseline,
)
from simulator.tank import ReadingRecord


def build_default_rules(scale: float = 1.0) -> dict[str, Rule]:
    """Build default rule instances; scale > 1.0 loosens thresholds, < 1.0 tightens."""
    r1 = RangeRule(sensor="level", min_value=0.0, max_value=2.0)
    r2 = RateOfChangeRule(sensor="level", max_rate=0.05 * scale)
    r3 = StuckValueRule(sensor="level", window_s=max(5, int(round(30 * scale))))
    r4 = MassBalanceRule(sensor="level", tolerance=0.02 * scale, window_s=10)
    r5 = PumpStateRule(sensor="inflow", epsilon=0.005 * scale)
    b = ZScoreBaseline(sensor="level", z_threshold=3.0 * scale, window_s=60)
    c = CombinedRule(rules=[r1, r2, r3, r4, r5])
    return {
        "R1": r1,
        "R2": r2,
        "R3": r3,
        "R4": r4,
        "R5": r5,
        "C": c,
        "B": b,
    }


class ChecksEngine:
    """Runs configured detection checks over streaming or batched sensor readings."""

    def __init__(
        self,
        rules: Sequence[Rule] | None = None,
        baseline: ZScoreBaseline | None = None,
        window_size: int = 120,
    ) -> None:
        if rules is None:
            defaults = build_default_rules()
            self.rules: list[Rule] = [defaults[k] for k in ("R1", "R2", "R3", "R4", "R5")]
            self.baseline: ZScoreBaseline = defaults["B"]  # type: ignore[assignment]
        else:
            self.rules = list(rules)
            self.baseline = baseline or ZScoreBaseline()
        self.window_size = max(window_size, 70)

    def get_rule(self, code: str) -> Rule | None:
        """Retrieve a rule by rule_id (R1-R5, C, B)."""
        if code == "B":
            return self.baseline
        if code == "C":
            return CombinedRule(rules=self.rules)
        for rule in self.rules:
            if rule.rule_id == code:
                return rule
        return None

    def evaluate_reading(
        self,
        window: Sequence[ReadingRecord],
        mode: str = "R1-R5",
    ) -> list[Alert]:
        """Evaluate a single latest reading given its trailing window."""
        if not window:
            return []
        seq = window if isinstance(window, (list, tuple)) else list(window)

        if mode == "B":
            alert = self.baseline.check(seq)
            return [alert] if alert is not None else []

        if mode == "C":
            combined = CombinedRule(rules=self.rules)
            alert = combined.check(seq)
            return [alert] if alert is not None else []

        if mode in {"R1", "R2", "R3", "R4", "R5"}:
            rule = self.get_rule(mode)
            if rule is None:
                raise ValueError(f"Unknown rule code: {mode}")
            alert = rule.check(seq)
            return [alert] if alert is not None else []

        alerts: list[Alert] = []
        for rule in self.rules:
            alert = rule.check(seq)
            if alert is not None:
                alerts.append(alert)
        if mode == "all":
            b_alert = self.baseline.check(seq)
            if b_alert is not None:
                alerts.append(b_alert)
        return alerts

    def evaluate_stream(
        self,
        readings: Sequence[ReadingRecord],
        mode: str = "C",
    ) -> tuple[list[Alert], float]:
        """Stream all readings through the engine and return (alerts, ms_per_reading)."""
        if not readings:
            return [], 0.0

        seq = readings if isinstance(readings, (list, tuple)) else list(readings)
        alerts: list[Alert] = []

        t0 = time.perf_counter()
        for idx in range(len(seq)):
            start = max(0, idx - self.window_size + 1)
            window = seq[start : idx + 1]
            alerts.extend(self.evaluate_reading(window, mode=mode))
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        ms_per_reading = elapsed_ms / len(seq)
        return alerts, ms_per_reading
