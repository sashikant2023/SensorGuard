"""Abstract base class for SensorGuard detection rules."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Sequence

from detection.models import Alert
from simulator.tank import ReadingRecord


class Rule(ABC):
    """Abstract base class for all reading/window-based anomaly checks."""

    rule_id: str
    name: str
    sensor: str
    threshold: float
    enabled: bool

    def __init__(
        self,
        rule_id: str,
        name: str,
        sensor: str,
        threshold: float,
        enabled: bool = True,
    ) -> None:
        self.rule_id = rule_id
        self.name = name
        self.sensor = sensor
        self.threshold = float(threshold)
        self.enabled = bool(enabled)

    @abstractmethod
    def check(self, window: Sequence[ReadingRecord]) -> Alert | None:
        """Evaluate the sliding window (latest reading at window[-1]) and return Alert or None."""

    @abstractmethod
    def reason(self, value: float) -> str:
        """Return a clear, plain-language explanation for why the alert fired."""
