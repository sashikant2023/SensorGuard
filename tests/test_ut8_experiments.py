"""UT8: Tests for E1-E6 experiment runner, seed isolation, aggregation, and charts."""

from __future__ import annotations

import pytest

from evaluation import ExperimentRunner


def test_ut8_calibration_and_eval_seeds_must_be_disjoint() -> None:
    with pytest.raises(ValueError, match="disjoint"):
        ExperimentRunner(calibration_seeds=(1, 2), evaluation_seeds=(2, 3))


def test_ut8_run_e1_to_e6_and_export_artifacts(tmp_path) -> None:
    runner = ExperimentRunner(
        calibration_seeds=(101, 102),
        evaluation_seeds=(201, 202),
        threshold_levels=(0.6, 0.8, 1.0, 1.25, 1.5),
        duration_s=650,
    )
    results = runner.run_all(output_dir=tmp_path)

    assert set(results.keys()) == {"E1", "E2", "E3", "E4", "E5", "E6"}

    # E4 has 5 threshold levels x 2 checks (C, B) = 10 rows
    assert len(results["E4"]) == 10

    # E6 latency is strictly < 100 ms/reading
    for row in results["E6"]:
        assert row.processing_ms_per_reading.max < 100.0

    # Verify aggregated CSV tables and matplotlib PNG charts exist
    assert (tmp_path / "tables" / "experiments_summary.csv").exists()
    assert (tmp_path / "tables" / "e2_summary.csv").exists()
    assert (tmp_path / "charts" / "e2_combined_vs_baseline.png").exists()
    assert (tmp_path / "charts" / "e4_threshold_sweep.png").exists()
    assert (tmp_path / "charts" / "e5_per_anomaly_breakdown.png").exists()
