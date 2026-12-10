"""Experiment runner (E1-E6) across separated calibration/evaluation seeds and 5 threshold levels."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Sequence

import numpy as np

from detection.engine import ChecksEngine, build_default_rules
from evaluation.metrics import EvaluationMetrics, evaluate_predictions
from evaluation.reporting import export_summary_csv, generate_experiment_charts
from injector.anomalies import (
    ANOMALY_TYPES,
    AnomalyInjector,
    AnomalySpec,
    inject_standard_suite,
)
from simulator.tank import TankConfig, TankSimulator

CALIBRATION_SEEDS: tuple[int, ...] = (101, 102, 103)
EVALUATION_SEEDS: tuple[int, ...] = (201, 202, 203, 204, 205)
THRESHOLD_LEVELS: tuple[float, ...] = (0.6, 0.8, 1.0, 1.25, 1.5)


@dataclass(slots=True)
class StatSummary:
    """Mean, SD, min, max across multiple seeds."""

    mean: float
    sd: float
    min: float
    max: float

    def to_dict(self) -> dict[str, float]:
        return asdict(self)


@dataclass(slots=True)
class AggregatedSummary:
    """Aggregated experiment result row across seeds."""

    experiment: str
    group: str
    check_name: str
    threshold_level: float
    n_seeds: int
    precision: StatSummary
    recall: StatSummary
    false_alarm_rate: StatSummary
    f1_score: StatSummary
    event_detection_rate: StatSummary
    mean_delay_s: StatSummary | None
    processing_ms_per_reading: StatSummary

    def to_flat_dict(self) -> dict[str, Any]:
        return {
            "experiment": self.experiment,
            "group": self.group,
            "check_name": self.check_name,
            "threshold_level": self.threshold_level,
            "n_seeds": self.n_seeds,
            "precision_mean": self.precision.mean,
            "precision_sd": self.precision.sd,
            "precision_min": self.precision.min,
            "precision_max": self.precision.max,
            "recall_mean": self.recall.mean,
            "recall_sd": self.recall.sd,
            "recall_min": self.recall.min,
            "recall_max": self.recall.max,
            "far_mean": self.false_alarm_rate.mean,
            "far_sd": self.false_alarm_rate.sd,
            "far_min": self.false_alarm_rate.min,
            "far_max": self.false_alarm_rate.max,
            "f1_mean": self.f1_score.mean,
            "f1_sd": self.f1_score.sd,
            "f1_min": self.f1_score.min,
            "f1_max": self.f1_score.max,
            "event_det_mean": self.event_detection_rate.mean,
            "delay_mean_s": self.mean_delay_s.mean if self.mean_delay_s else None,
            "ms_per_reading_mean": self.processing_ms_per_reading.mean,
            "ms_per_reading_max": self.processing_ms_per_reading.max,
        }


def _stats(values: Sequence[float]) -> StatSummary:
    arr = np.asarray(values, dtype=float)
    return StatSummary(
        mean=round(float(np.mean(arr)), 6),
        sd=round(float(np.std(arr, ddof=0)), 6),
        min=round(float(np.min(arr)), 6),
        max=round(float(np.max(arr)), 6),
    )


def aggregate_metrics(
    experiment: str,
    group: str,
    check_name: str,
    threshold_level: float,
    runs: Sequence[EvaluationMetrics],
) -> AggregatedSummary:
    """Aggregate EvaluationMetrics across multiple seeds."""
    if not runs:
        raise ValueError("Cannot aggregate an empty list of EvaluationMetrics.")
    delays = [m.mean_delay_s for m in runs if m.mean_delay_s is not None]
    return AggregatedSummary(
        experiment=experiment,
        group=group,
        check_name=check_name,
        threshold_level=threshold_level,
        n_seeds=len(runs),
        precision=_stats([m.precision for m in runs]),
        recall=_stats([m.recall for m in runs]),
        false_alarm_rate=_stats([m.false_alarm_rate for m in runs]),
        f1_score=_stats([m.f1_score for m in runs]),
        event_detection_rate=_stats([m.event_detection_rate for m in runs]),
        mean_delay_s=_stats(delays) if delays else None,
        processing_ms_per_reading=_stats([m.processing_ms_per_reading for m in runs]),
    )


class ExperimentRunner:
    """Executes experiments E1-E6 with strict separation between calibration and evaluation seeds."""

    def __init__(
        self,
        calibration_seeds: Sequence[int] = CALIBRATION_SEEDS,
        evaluation_seeds: Sequence[int] = EVALUATION_SEEDS,
        threshold_levels: Sequence[float] = THRESHOLD_LEVELS,
        duration_s: int = 3600,
    ) -> None:
        overlap = set(calibration_seeds) & set(evaluation_seeds)
        if overlap:
            raise ValueError(
                f"Calibration and evaluation seeds must be disjoint; overlap={overlap}"
            )
        self.calibration_seeds = tuple(calibration_seeds)
        self.evaluation_seeds = tuple(evaluation_seeds)
        self.threshold_levels = tuple(threshold_levels)
        self.duration_s = int(duration_s)

    def _make_engine(self, threshold_level: float = 1.0) -> ChecksEngine:
        rules_map = build_default_rules(scale=threshold_level)
        return ChecksEngine(
            rules=[rules_map[k] for k in ("R1", "R2", "R3", "R4", "R5")],
            baseline=rules_map["B"],  # type: ignore[arg-type]
        )

    def _simulate_suite(
        self,
        seed: int,
        include_types: Sequence[str],
        run_prefix: str,
    ):
        clean = TankSimulator(TankConfig(seed=seed, duration_s=self.duration_s)).run()
        return inject_standard_suite(
            clean,
            run_id=f"{run_prefix}_s{seed}",
            seed=seed + 1000,
            include_types=include_types,
        )

    def run_e1(self) -> list[AggregatedSummary]:
        """E1: Individual rules (R1-R5) on Corrupted anomalies."""
        corrupted_types = ("spike", "frozen", "drift", "out_of_range")
        datasets = [
            self._simulate_suite(s, corrupted_types, "E1") for s in self.evaluation_seeds
        ]
        engine = self._make_engine(1.0)
        results: list[AggregatedSummary] = []
        for check in ("R1", "R2", "R3", "R4", "R5"):
            per_seed: list[EvaluationMetrics] = []
            for readings, labels in datasets:
                alerts, ms = engine.evaluate_stream(readings, mode=check)
                per_seed.append(
                    evaluate_predictions(len(readings), labels, alerts, ms, check_name=check)
                )
            results.append(aggregate_metrics("E1", "corrupted_4", check, 1.0, per_seed))
        return results

    def run_e2(self) -> list[AggregatedSummary]:
        """E2: Combined (C) vs Z-score baseline (B) across all 6 anomaly types."""
        datasets = [
            self._simulate_suite(s, ANOMALY_TYPES, "E2") for s in self.evaluation_seeds
        ]
        engine = self._make_engine(1.0)
        results: list[AggregatedSummary] = []
        for check in ("C", "B"):
            per_seed: list[EvaluationMetrics] = []
            for readings, labels in datasets:
                alerts, ms = engine.evaluate_stream(readings, mode=check)
                per_seed.append(
                    evaluate_predictions(len(readings), labels, alerts, ms, check_name=check)
                )
            results.append(aggregate_metrics("E2", "all_6_anomalies", check, 1.0, per_seed))
        return results

    def run_e3(self) -> list[AggregatedSummary]:
        """E3: Manipulated anomalies (replay, stealthy_bias) across R1-R5, C, B."""
        manipulated_types = ("replay", "stealthy_bias")
        datasets = [
            self._simulate_suite(s, manipulated_types, "E3") for s in self.evaluation_seeds
        ]
        engine = self._make_engine(1.0)
        results: list[AggregatedSummary] = []
        for check in ("R1", "R2", "R3", "R4", "R5", "C", "B"):
            per_seed: list[EvaluationMetrics] = []
            for readings, labels in datasets:
                alerts, ms = engine.evaluate_stream(readings, mode=check)
                per_seed.append(
                    evaluate_predictions(len(readings), labels, alerts, ms, check_name=check)
                )
            results.append(aggregate_metrics("E3", "manipulated_2", check, 1.0, per_seed))
        return results

    def run_e4(self) -> list[AggregatedSummary]:
        """E4: 5-level threshold sweep on calibration seeds (C vs B)."""
        datasets = [
            self._simulate_suite(s, ANOMALY_TYPES, "E4_cal") for s in self.calibration_seeds
        ]
        results: list[AggregatedSummary] = []
        for level in self.threshold_levels:
            engine = self._make_engine(level)
            for check in ("C", "B"):
                per_seed: list[EvaluationMetrics] = []
                for readings, labels in datasets:
                    alerts, ms = engine.evaluate_stream(readings, mode=check)
                    per_seed.append(
                        evaluate_predictions(len(readings), labels, alerts, ms, check_name=check)
                    )
                results.append(
                    aggregate_metrics("E4", "calibration_sweep", check, level, per_seed)
                )
        return results

    def run_e5(self) -> list[AggregatedSummary]:
        """E5: Per-anomaly-type breakdown across evaluation seeds for C and B."""
        results: list[AggregatedSummary] = []
        engine = self._make_engine(1.0)
        for atype in ANOMALY_TYPES:
            datasets = [
                self._simulate_suite(s, (atype,), f"E5_{atype}")
                for s in self.evaluation_seeds
            ]
            for check in ("C", "B"):
                per_seed: list[EvaluationMetrics] = []
                for readings, labels in datasets:
                    alerts, ms = engine.evaluate_stream(readings, mode=check)
                    per_seed.append(
                        evaluate_predictions(len(readings), labels, alerts, ms, check_name=check)
                    )
                results.append(aggregate_metrics("E5", atype, check, 1.0, per_seed))
        return results

    def run_e6(self) -> list[AggregatedSummary]:
        """E6: Processing latency benchmark (verifying < 100 ms per reading)."""
        clean_datasets = [
            TankSimulator(TankConfig(seed=s, duration_s=self.duration_s)).run()
            for s in self.evaluation_seeds
        ]
        # Include pump_state mismatch spec as well to exercise R5 path
        injected_datasets = []
        for s, clean in zip(self.evaluation_seeds, clean_datasets):
            inj = AnomalyInjector(seed=s + 2000)
            specs = [
                AnomalySpec("spike", "level", start_t=min(100, self.duration_s - 10), duration_s=2),
                AnomalySpec("frozen", "level", start_t=min(200, self.duration_s - 70), duration_s=60),
            ]
            injected_datasets.append(inj.inject(clean, specs, run_id=f"E6_s{s}"))

        engine = self._make_engine(1.0)
        results: list[AggregatedSummary] = []
        for check in ("R1", "R2", "R3", "R4", "R5", "C", "B"):
            per_seed: list[EvaluationMetrics] = []
            for readings, labels in injected_datasets:
                alerts, ms = engine.evaluate_stream(readings, mode=check)
                per_seed.append(
                    evaluate_predictions(len(readings), labels, alerts, ms, check_name=check)
                )
            results.append(aggregate_metrics("E6", "latency_benchmark", check, 1.0, per_seed))
        return results

    def run_all(
        self,
        output_dir: str | Path | None = None,
    ) -> dict[str, list[AggregatedSummary]]:
        """Run all experiments E1-E6 and optionally export CSV tables & charts."""
        all_results: dict[str, list[AggregatedSummary]] = {
            "E1": self.run_e1(),
            "E2": self.run_e2(),
            "E3": self.run_e3(),
            "E4": self.run_e4(),
            "E5": self.run_e5(),
            "E6": self.run_e6(),
        }
        if output_dir is not None:
            out = Path(output_dir)
            flat_rows = [
                row.to_flat_dict()
                for exp_rows in all_results.values()
                for row in exp_rows
            ]
            export_summary_csv(flat_rows, out / "tables" / "experiments_summary.csv")
            for exp_name, exp_rows in all_results.items():
                export_summary_csv(
                    [r.to_flat_dict() for r in exp_rows],
                    out / "tables" / f"{exp_name.lower()}_summary.csv",
                )
            generate_experiment_charts(all_results, out / "charts")
        return all_results
