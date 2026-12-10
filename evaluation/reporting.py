"""CSV table and matplotlib chart generators for SensorGuard experiments."""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Any, Mapping, Sequence

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt


def export_summary_csv(rows: Sequence[Mapping[str, Any]], path: str | Path) -> Path:
    """Write aggregated experiment summary rows to a CSV file."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        target.write_text("", encoding="utf-8")
        return target

    fieldnames = list(rows[0].keys())
    with target.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)
    return target


def generate_experiment_charts(
    results_by_exp: Mapping[str, Sequence[Any]],
    output_dir: str | Path,
) -> list[Path]:
    """Generate PNG charts for E2 (C vs B), E4 (threshold sweep), and E5 (per-anomaly)."""
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    generated: list[Path] = []

    if "E2" in results_by_exp and results_by_exp["E2"]:
        rows = results_by_exp["E2"]
        labels = [r.check_name for r in rows]
        prec = [r.precision.mean for r in rows]
        rec = [r.recall.mean for r in rows]
        f1 = [r.f1_score.mean for r in rows]

        x = range(len(labels))
        width = 0.25
        fig, ax = plt.subplots(figsize=(7, 4.5))
        ax.bar([i - width for i in x], prec, width, label="Precision")
        ax.bar(x, rec, width, label="Recall")
        ax.bar([i + width for i in x], f1, width, label="F1 Score")
        ax.set_xticks(list(x))
        ax.set_xticklabels(labels)
        ax.set_ylim(0, 1.05)
        ax.set_title("E2: Combined (C) vs Z-Score Baseline (B)")
        ax.set_ylabel("Score")
        ax.legend()
        fig.tight_layout()
        p = out / "e2_combined_vs_baseline.png"
        fig.savefig(p, dpi=150)
        plt.close(fig)
        generated.append(p)

    if "E4" in results_by_exp and results_by_exp["E4"]:
        rows = results_by_exp["E4"]
        fig, ax = plt.subplots(figsize=(7, 4.5))
        for check in ("C", "B"):
            sub = sorted(
                [r for r in rows if r.check_name == check],
                key=lambda r: r.threshold_level,
            )
            if sub:
                ax.plot(
                    [r.threshold_level for r in sub],
                    [r.f1_score.mean for r in sub],
                    marker="o",
                    label=f"{check} F1",
                )
        ax.set_title("E4: Threshold Sensitivity Sweep (Calibration Seeds)")
        ax.set_xlabel("Threshold Scale Multiplier")
        ax.set_ylabel("Mean F1 Score")
        ax.set_ylim(0, 1.05)
        ax.legend()
        fig.tight_layout()
        p = out / "e4_threshold_sweep.png"
        fig.savefig(p, dpi=150)
        plt.close(fig)
        generated.append(p)

    if "E5" in results_by_exp and results_by_exp["E5"]:
        rows = results_by_exp["E5"]
        anomalies = list(dict.fromkeys(r.group for r in rows))
        c_scores = [
            next((r.f1_score.mean for r in rows if r.group == a and r.check_name == "C"), 0.0)
            for a in anomalies
        ]
        b_scores = [
            next((r.f1_score.mean for r in rows if r.group == a and r.check_name == "B"), 0.0)
            for a in anomalies
        ]
        x = range(len(anomalies))
        width = 0.35
        fig, ax = plt.subplots(figsize=(9, 4.5))
        ax.bar([i - width / 2 for i in x], c_scores, width, label="Combined (C)")
        ax.bar([i + width / 2 for i in x], b_scores, width, label="Baseline (B)")
        ax.set_xticks(list(x))
        ax.set_xticklabels(anomalies, rotation=20, ha="right")
        ax.set_ylim(0, 1.05)
        ax.set_title("E5: Per-Anomaly F1 Breakdown")
        ax.set_ylabel("Mean F1 Score")
        ax.legend()
        fig.tight_layout()
        p = out / "e5_per_anomaly_breakdown.png"
        fig.savefig(p, dpi=150)
        plt.close(fig)
        generated.append(p)

    return generated
