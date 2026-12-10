"""Injects 6 anomaly types (4 Corrupted, 2 Manipulated) and writes ground-truth labels."""

from __future__ import annotations

import csv
import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Iterable, Sequence

import numpy as np

from simulator.tank import ReadingRecord

ANOMALY_CATEGORIES: dict[str, str] = {
    "spike": "Corrupted",
    "frozen": "Corrupted",
    "drift": "Corrupted",
    "out_of_range": "Corrupted",
    "replay": "Manipulated",
    "stealthy_bias": "Manipulated",
}

ANOMALY_TYPES = tuple(ANOMALY_CATEGORIES.keys())
VALID_SENSORS = ("level", "inflow", "outflow", "pump_state")
LABEL_CSV_FIELDNAMES = [
    "run_id",
    "sensor",
    "anomaly_type",
    "category",
    "start_t",
    "end_t",
    "params_json",
]


@dataclass(slots=True)
class AnomalySpec:
    """Specification for injecting a single anomaly window."""

    anomaly_type: str
    sensor: str = "level"
    start_t: int = 0
    duration_s: int = 1
    params: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.anomaly_type not in ANOMALY_CATEGORIES:
            raise ValueError(
                f"Unknown anomaly_type '{self.anomaly_type}'. Expected one of {ANOMALY_TYPES}."
            )
        if self.sensor not in VALID_SENSORS and self.sensor != "all":
            raise ValueError(f"Invalid sensor '{self.sensor}'.")
        if self.start_t < 0:
            raise ValueError("start_t must be >= 0.")
        if self.duration_s <= 0:
            raise ValueError("duration_s must be > 0.")


@dataclass(slots=True)
class InjectedLabel:
    """Ground-truth label for an injected anomaly interval [start_t, end_t] (inclusive)."""

    run_id: str
    sensor: str
    anomaly_type: str
    category: str
    start_t: int
    end_t: int
    params: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "sensor": self.sensor,
            "anomaly_type": self.anomaly_type,
            "category": self.category,
            "start_t": self.start_t,
            "end_t": self.end_t,
            "params_json": json.dumps(self.params, sort_keys=True),
        }


def _clone_readings(readings: Sequence[ReadingRecord]) -> list[ReadingRecord]:
    return [
        ReadingRecord(
            t=r.t,
            level=r.level,
            inflow=r.inflow,
            outflow=r.outflow,
            pump_state=r.pump_state,
        )
        for r in readings
    ]


class AnomalyInjector:
    """Applies fault and manipulation anomalies to simulated readings with seed reproducibility."""

    def __init__(self, seed: int = 101) -> None:
        self.seed = seed
        self.rng = np.random.default_rng(seed)

    def inject(
        self,
        readings: Sequence[ReadingRecord],
        specs: Sequence[AnomalySpec],
        run_id: str = "run_001",
    ) -> tuple[list[ReadingRecord], list[InjectedLabel]]:
        """Return modified readings and ground-truth labels without mutating the input."""
        if not readings:
            raise ValueError("Cannot inject anomalies into an empty readings sequence.")

        corrupted = _clone_readings(readings)
        labels: list[InjectedLabel] = []
        n = len(corrupted)

        for spec in specs:
            if spec.start_t >= n:
                raise ValueError(
                    f"Anomaly start_t={spec.start_t} exceeds readings length {n}."
                )
            end_t = min(n - 1, spec.start_t + spec.duration_s - 1)
            category = ANOMALY_CATEGORIES[spec.anomaly_type]

            applied_params = self._apply_one(corrupted, spec, end_t)
            labels.append(
                InjectedLabel(
                    run_id=run_id,
                    sensor=spec.sensor,
                    anomaly_type=spec.anomaly_type,
                    category=category,
                    start_t=spec.start_t,
                    end_t=end_t,
                    params=applied_params,
                )
            )

        return corrupted, labels

    def _apply_one(
        self,
        data: list[ReadingRecord],
        spec: AnomalySpec,
        end_t: int,
    ) -> dict[str, Any]:
        atype = spec.anomaly_type
        sensor = spec.sensor
        start_t = spec.start_t
        params = dict(spec.params)

        if atype == "spike":
            # 3-10x normal step for 1-3 s, then returns to normal
            normal_step = 0.020 if sensor == "level" else 0.005
            mult = float(params.get("multiplier", self.rng.uniform(4.0, 9.0)))
            direction = int(params.get("direction", self.rng.choice([-1, 1])))
            delta = float(params.get("delta", direction * mult * normal_step))
            for idx in range(start_t, end_t + 1):
                val = getattr(data[idx], sensor)
                setattr(data[idx], sensor, round(float(val) + delta, 6))
            return {"multiplier": round(mult, 3), "delta": round(delta, 6)}

        if atype == "frozen":
            # Repeats last value before start_t (or at start_t) for 60-300 s
            anchor_idx = max(0, start_t - 1)
            frozen_val = getattr(data[anchor_idx], sensor)
            for idx in range(start_t, end_t + 1):
                setattr(data[idx], sensor, frozen_val)
            return {"frozen_value": frozen_val, "duration_s": end_t - start_t + 1}

        if atype == "drift":
            # Slow offset drift (~0.001 m/s for level) for up to 300 s
            default_rate = 0.001 if sensor == "level" else 0.0001
            rate = float(params.get("rate_per_s", default_rate))
            direction = int(params.get("direction", 1))
            signed_rate = rate * direction
            for step, idx in enumerate(range(start_t, end_t + 1), start=1):
                val = getattr(data[idx], sensor)
                setattr(data[idx], sensor, round(float(val) + signed_rate * step, 6))
            return {"rate_per_s": signed_rate, "duration_s": end_t - start_t + 1}

        if atype == "out_of_range":
            # Physically impossible value (e.g., negative level or > 2.0 m) for 1-10 s
            if "value" in params:
                bad_val = float(params["value"])
            elif sensor == "level":
                bad_val = float(self.rng.choice([-0.45, 2.45]))
            elif sensor in ("inflow", "outflow"):
                bad_val = -0.05
            else:
                bad_val = 2
            for idx in range(start_t, end_t + 1):
                setattr(data[idx], sensor, bad_val)
            return {"value": bad_val}

        if atype == "replay":
            # Re-sends an earlier window of normal readings for 120-600 s
            length = end_t - start_t + 1
            if start_t < 10:
                raise ValueError("Replay requires an earlier window before start_t.")
            default_src = max(0, start_t - length - 60)
            src_start = int(params.get("source_start_t", default_src))
            if src_start + length > start_t:
                src_start = max(0, start_t - length)
            target_sensors = (
                list(VALID_SENSORS) if sensor == "all" else [sensor]
            )
            # Snapshot earlier slice before overwriting
            snapshot = [
                {s: getattr(data[src_start + (k % max(1, start_t - src_start))], s) for s in target_sensors}
                for k in range(length)
            ]
            for k, idx in enumerate(range(start_t, end_t + 1)):
                for s in target_sensors:
                    setattr(data[idx], s, snapshot[k][s])
            return {"source_start_t": src_start, "duration_s": length, "sensors": target_sensors}

        if atype == "stealthy_bias":
            # Gradual small offset within normal rate/range limits to test rule boundaries
            # Ramp gently over ramp_s so 1-s change stays tiny (< 0.001 m/s), capped at max_bias
            default_bias = 0.035 if sensor == "level" else 0.0015
            max_bias = float(params.get("max_bias", default_bias))
            ramp_s = int(params.get("ramp_s", min(60, max(10, (end_t - start_t + 1) // 3))))
            direction = int(params.get("direction", 1))
            for k, idx in enumerate(range(start_t, end_t + 1), start=1):
                factor = min(1.0, k / max(1, ramp_s))
                offset = direction * max_bias * factor
                val = getattr(data[idx], sensor)
                setattr(data[idx], sensor, round(float(val) + offset, 6))
            return {"max_bias": direction * max_bias, "ramp_s": ramp_s}

        raise ValueError(f"Unsupported anomaly_type: {atype}")


def inject_standard_suite(
    readings: Sequence[ReadingRecord],
    run_id: str,
    seed: int = 101,
    include_types: Sequence[str] | None = None,
) -> tuple[list[ReadingRecord], list[InjectedLabel]]:
    """Inject a reproducible suite of non-overlapping anomalies across the run."""
    n = len(readings)
    if n < 600:
        raise ValueError("Standard suite requires at least 600 seconds of readings.")

    selected = set(include_types or ANOMALY_TYPES)
    rng = np.random.default_rng(seed)

    # Place anomalies cleanly in separate regions of a 3600s (or >=600s) run
    scale = n / 3600.0
    candidate_specs: list[AnomalySpec] = []

    if "spike" in selected:
        candidate_specs.append(
            AnomalySpec(
                anomaly_type="spike",
                sensor="level",
                start_t=int(180 * scale),
                duration_s=int(rng.integers(1, 4)),
                params={"multiplier": float(rng.uniform(4.5, 8.5)), "direction": 1},
            )
        )
    if "out_of_range" in selected:
        candidate_specs.append(
            AnomalySpec(
                anomaly_type="out_of_range",
                sensor="level",
                start_t=int(420 * scale),
                duration_s=int(rng.integers(2, 8)),
                params={"value": -0.35},
            )
        )
    if "frozen" in selected:
        dur = min(180, max(60, int(120 * scale)))
        candidate_specs.append(
            AnomalySpec(
                anomaly_type="frozen",
                sensor="level",
                start_t=int(750 * scale),
                duration_s=dur,
            )
        )
    if "drift" in selected:
        dur = min(240, max(90, int(180 * scale)))
        candidate_specs.append(
            AnomalySpec(
                anomaly_type="drift",
                sensor="level",
                start_t=int(1200 * scale),
                duration_s=dur,
                params={"rate_per_s": 0.001, "direction": 1},
            )
        )
    if "replay" in selected:
        dur = min(240, max(120, int(180 * scale)))
        start_t = int(1800 * scale)
        src_t = max(60, start_t - 450)
        candidate_specs.append(
            AnomalySpec(
                anomaly_type="replay",
                sensor="level",
                start_t=start_t,
                duration_s=dur,
                params={"source_start_t": src_t},
            )
        )
    if "stealthy_bias" in selected:
        dur = min(240, max(90, int(180 * scale)))
        candidate_specs.append(
            AnomalySpec(
                anomaly_type="stealthy_bias",
                sensor="level",
                start_t=int(2500 * scale),
                duration_s=dur,
                params={"max_bias": 0.035, "ramp_s": 40, "direction": 1},
            )
        )

    injector = AnomalyInjector(seed=seed)
    return injector.inject(readings, candidate_specs, run_id=run_id)


def write_labels_csv(labels: Iterable[InjectedLabel], path: str | Path) -> Path:
    """Write ground-truth anomaly labels to CSV."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=LABEL_CSV_FIELDNAMES)
        writer.writeheader()
        for label in labels:
            writer.writerow(label.to_dict())
    return target


def load_labels_csv(path: str | Path) -> list[InjectedLabel]:
    """Load ground-truth anomaly labels from CSV."""
    source = Path(path)
    items: list[InjectedLabel] = []
    with source.open("r", newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        for row in reader:
            raw_params = row.get("params_json") or "{}"
            items.append(
                InjectedLabel(
                    run_id=row["run_id"],
                    sensor=row["sensor"],
                    anomaly_type=row["anomaly_type"],
                    category=row["category"],
                    start_t=int(row["start_t"]),
                    end_t=int(row["end_t"]),
                    params=json.loads(raw_params),
                )
            )
    return items


def write_labels_json(labels: Iterable[InjectedLabel], path: str | Path) -> Path:
    """Write ground-truth anomaly labels to JSON."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = [asdict(lbl) for lbl in labels]
    with target.open("w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=2)
    return target
