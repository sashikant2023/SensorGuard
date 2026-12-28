"""Concrete detection rules R1-R5, Combined (C), and Z-score baseline (B)."""

from __future__ import annotations

import math
from typing import Sequence

from detection.base import Rule
from detection.models import Alert
from simulator.tank import ReadingRecord


class RangeRule(Rule):
    """R1: Alert if sensor reading falls outside [min_value, max_value]."""

    def __init__(
        self,
        sensor: str = "level",
        min_value: float = 0.0,
        max_value: float = 2.0,
        enabled: bool = True,
        rule_id: str = "R1",
        name: str = "Range Check",
    ) -> None:
        if min_value > max_value:
            raise ValueError("min_value must not exceed max_value.")
        super().__init__(
            rule_id=rule_id,
            name=name,
            sensor=sensor,
            threshold=max_value,
            enabled=enabled,
        )
        self.min_value = float(min_value)
        self.max_value = float(max_value)

    def check(self, window: Sequence[ReadingRecord]) -> Alert | None:
        if not self.enabled or not window:
            return None
        latest = window[-1]
        val = float(getattr(latest, self.sensor))
        if val < self.min_value or val > self.max_value:
            limit = self.min_value if val < self.min_value else self.max_value
            return Alert(
                t=latest.t,
                rule_id=self.rule_id,
                rule_name=self.name,
                sensor=self.sensor,
                value=val,
                threshold=limit,
                reason=self.reason(val),
                severity="critical",
            )
        return None

    def reason(self, value: float) -> str:
        if value < self.min_value:
            return (
                f"{self.sensor} reading {value:.4f} is below physical minimum "
                f"{self.min_value:.4f}."
            )
        return (
            f"{self.sensor} reading {value:.4f} exceeds physical maximum "
            f"{self.max_value:.4f}."
        )


class RateOfChangeRule(Rule):
    """R2: Alert if 1-second change exceeds max_rate."""

    def __init__(
        self,
        sensor: str = "level",
        max_rate: float = 0.05,
        enabled: bool = True,
        rule_id: str = "R2",
        name: str = "Rate of Change Check",
    ) -> None:
        if max_rate < 0:
            raise ValueError("max_rate must be non-negative.")
        super().__init__(
            rule_id=rule_id,
            name=name,
            sensor=sensor,
            threshold=max_rate,
            enabled=enabled,
        )

    def check(self, window: Sequence[ReadingRecord]) -> Alert | None:
        if not self.enabled or len(window) < 2:
            return None
        prev = window[-2]
        curr = window[-1]
        dt = curr.t - prev.t
        if dt <= 0:
            return None
        rate = abs(float(getattr(curr, self.sensor)) - float(getattr(prev, self.sensor))) / dt
        if rate > self.threshold:
            return Alert(
                t=curr.t,
                rule_id=self.rule_id,
                rule_name=self.name,
                sensor=self.sensor,
                value=round(rate, 6),
                threshold=self.threshold,
                reason=self.reason(rate),
                severity="high",
            )
        return None

    def reason(self, value: float) -> str:
        return (
            f"{self.sensor} changed at {value:.4f}/s, exceeding maximum allowed "
            f"rate of {self.threshold:.4f}/s."
        )


class StuckValueRule(Rule):
    """R3: Alert if reading is unchanged over a 30 s window while process is active."""

    def __init__(
        self,
        sensor: str = "level",
        window_s: int = 30,
        epsilon: float = 1e-6,
        enabled: bool = True,
        rule_id: str = "R3",
        name: str = "Stuck Value Check",
    ) -> None:
        if window_s < 2:
            raise ValueError("window_s must be at least 2 samples.")
        if epsilon < 0:
            raise ValueError("epsilon must be non-negative.")
        super().__init__(
            rule_id=rule_id,
            name=name,
            sensor=sensor,
            threshold=float(window_s),
            enabled=enabled,
        )
        self.window_s = int(window_s)
        self.epsilon = float(epsilon)

    def _process_should_change(self, tail: Sequence[ReadingRecord]) -> bool:
        if self.sensor == "level":
            # Tank level should change whenever net flow is non-zero
            return any(abs(r.inflow - r.outflow) > 0.0005 for r in tail)
        if self.sensor == "inflow":
            return any(r.pump_state == 1 for r in tail)
        return True

    def check(self, window: Sequence[ReadingRecord]) -> Alert | None:
        if not self.enabled or len(window) < self.window_s:
            return None
        tail = window[-self.window_s :]
        if not self._process_should_change(tail):
            return None

        vals = [float(getattr(r, self.sensor)) for r in tail]
        spread = max(vals) - min(vals)
        if spread <= self.epsilon:
            latest = tail[-1]
            return Alert(
                t=latest.t,
                rule_id=self.rule_id,
                rule_name=self.name,
                sensor=self.sensor,
                value=vals[-1],
                threshold=float(self.window_s),
                reason=self.reason(vals[-1]),
                severity="high",
            )
        return None

    def reason(self, value: float) -> str:
        return (
            f"{self.sensor} stayed stuck at {value:.4f} for {self.window_s} s "
            f"while the tank process was changing."
        )


class MassBalanceRule(Rule):
    """R4: Alert if 10 s measured level change deviates from volume balance beyond tolerance."""

    def __init__(
        self,
        sensor: str = "level",
        tolerance: float = 0.02,
        window_s: int = 10,
        area: float = 1.0,
        dt: float = 1.0,
        enabled: bool = True,
        rule_id: str = "R4",
        name: str = "Mass Balance Check",
    ) -> None:
        if tolerance < 0:
            raise ValueError("tolerance must be non-negative.")
        if window_s < 1:
            raise ValueError("window_s must be at least 1 second.")
        if area <= 0 or dt <= 0:
            raise ValueError("area and dt must be positive.")
        super().__init__(
            rule_id=rule_id,
            name=name,
            sensor=sensor,
            threshold=tolerance,
            enabled=enabled,
        )
        self.window_s = int(window_s)
        self.area = float(area)
        self.dt = float(dt)

    def check(self, window: Sequence[ReadingRecord]) -> Alert | None:
        if not self.enabled or len(window) < self.window_s + 1:
            return None
        interval = list(window[-self.window_s - 1 :])
        start_rec = interval[0]
        end_rec = interval[-1]
        measured_delta = end_rec.level - start_rec.level
        expected_delta = 0.0
        for previous, current in zip(interval, interval[1:]):
            elapsed = current.t - previous.t
            if elapsed <= 0:
                return None
            expected_delta += (previous.inflow - previous.outflow) * elapsed * self.dt / self.area
        residual = abs(measured_delta - expected_delta)
        if residual > self.threshold:
            return Alert(
                t=end_rec.t,
                rule_id=self.rule_id,
                rule_name=self.name,
                sensor=self.sensor,
                value=round(residual, 6),
                threshold=self.threshold,
                reason=(
                    f"10 s level change ({measured_delta:+.4f} m) disagrees with "
                    f"inflow-outflow volume balance ({expected_delta:+.4f} m) by "
                    f"{residual:.4f} m (tolerance ±{self.threshold:.4f} m)."
                ),
                severity="high",
            )
        return None

    def reason(self, value: float) -> str:
        return (
            f"Volume balance residual {value:.4f} m exceeds tolerance "
            f"±{self.threshold:.4f} m over {self.window_s} s."
        )


class PumpStateRule(Rule):
    """R5: Alert if pump_state contradicts measured inflow beyond tolerance epsilon."""

    def __init__(
        self,
        sensor: str = "inflow",
        epsilon: float = 0.005,
        enabled: bool = True,
        rule_id: str = "R5",
        name: str = "Pump-Flow Consistency Check",
    ) -> None:
        if epsilon < 0:
            raise ValueError("epsilon must be non-negative.")
        super().__init__(
            rule_id=rule_id,
            name=name,
            sensor=sensor,
            threshold=epsilon,
            enabled=enabled,
        )

    def check(self, window: Sequence[ReadingRecord]) -> Alert | None:
        if not self.enabled or not window:
            return None
        curr = window[-1]
        if curr.pump_state == 0 and curr.inflow > self.threshold:
            return Alert(
                t=curr.t,
                rule_id=self.rule_id,
                rule_name=self.name,
                sensor=self.sensor,
                value=curr.inflow,
                threshold=self.threshold,
                reason=(
                    f"Pump is OFF (0) while measured inflow is {curr.inflow:.4f} m³/s "
                    f"(above tolerance {self.threshold:.4f} m³/s)."
                ),
                severity="critical",
            )
        if curr.pump_state == 1 and curr.inflow < self.threshold:
            return Alert(
                t=curr.t,
                rule_id=self.rule_id,
                rule_name=self.name,
                sensor=self.sensor,
                value=curr.inflow,
                threshold=self.threshold,
                reason=(
                    f"Pump is ON (1) while measured inflow is {curr.inflow:.4f} m³/s "
                    f"(near zero, below {self.threshold:.4f} m³/s)."
                ),
                severity="critical",
            )
        return None

    def reason(self, value: float) -> str:
        return (
            f"Pump state disagrees with measured inflow ({value:.4f} m³/s, "
            f"tolerance {self.threshold:.4f} m³/s)."
        )


class ZScoreBaseline(Rule):
    """B: Alert if |z-score| > threshold (default 3.0) over a 60 s rolling window."""

    def __init__(
        self,
        sensor: str = "level",
        z_threshold: float = 3.0,
        window_s: int = 60,
        min_samples: int = 30,
        enabled: bool = True,
        rule_id: str = "B",
        name: str = "Z-Score Baseline",
    ) -> None:
        super().__init__(
            rule_id=rule_id,
            name=name,
            sensor=sensor,
            threshold=z_threshold,
            enabled=enabled,
        )
        self.window_s = int(window_s)
        self.min_samples = int(min_samples)

    def check(self, window: Sequence[ReadingRecord]) -> Alert | None:
        if not self.enabled or len(window) < self.min_samples + 1:
            return None
        curr = window[-1]
        history = window[-(self.window_s + 1) : -1]
        vals = [float(getattr(r, self.sensor)) for r in history]
        n = len(vals)
        mean = sum(vals) / n
        var = sum((x - mean) ** 2 for x in vals) / n
        std = math.sqrt(var)
        current_val = float(getattr(curr, self.sensor))
        if std < 1e-9:
            z = 0.0 if abs(current_val - mean) < 1e-6 else 100.0
        else:
            z = abs(current_val - mean) / std
        if z > self.threshold:
            return Alert(
                t=curr.t,
                rule_id=self.rule_id,
                rule_name=self.name,
                sensor=self.sensor,
                value=round(z, 4),
                threshold=self.threshold,
                reason=self.reason(z),
                severity="warning",
            )
        return None

    def reason(self, value: float) -> str:
        return (
            f"{self.sensor} z-score |z|={value:.2f} exceeds {self.threshold:.2f} "
            f"over {self.window_s} s rolling window."
        )


class CombinedRule(Rule):
    """C: Fires if any enabled rule in R1-R5 fires on the current window."""

    def __init__(
        self,
        rules: Sequence[Rule],
        enabled: bool = True,
        rule_id: str = "C",
        name: str = "Combined Checks (R1-R5)",
    ) -> None:
        super().__init__(
            rule_id=rule_id,
            name=name,
            sensor="system",
            threshold=1.0,
            enabled=enabled,
        )
        self.rules = list(rules)

    def check(self, window: Sequence[ReadingRecord]) -> Alert | None:
        if not self.enabled or not window:
            return None
        fired: list[Alert] = []
        for rule in self.rules:
            alert = rule.check(window)
            if alert is not None:
                fired.append(alert)
        if not fired:
            return None
        primary = fired[0]
        if len(fired) == 1:
            return Alert(
                t=primary.t,
                rule_id=self.rule_id,
                rule_name=self.name,
                sensor=primary.sensor,
                value=primary.value,
                threshold=primary.threshold,
                reason=f"[{primary.rule_id}] {primary.reason}",
                severity=primary.severity,
            )
        reasons = "; ".join(f"[{a.rule_id}] {a.reason}" for a in fired)
        return Alert(
            t=primary.t,
            rule_id=self.rule_id,
            rule_name=self.name,
            sensor=primary.sensor,
            value=primary.value,
            threshold=primary.threshold,
            reason=reasons,
            severity="critical",
        )

    def reason(self, value: float) -> str:
        return f"Combined rule triggered ({int(value)} sub-rule(s) violated)."
