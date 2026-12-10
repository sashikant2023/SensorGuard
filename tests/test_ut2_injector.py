"""UT2: Unit tests for 6-type AnomalyInjector and ground-truth label writer."""

from __future__ import annotations

from injector import (
    ANOMALY_CATEGORIES,
    ANOMALY_TYPES,
    AnomalyInjector,
    AnomalySpec,
    inject_standard_suite,
    load_labels_csv,
    write_labels_csv,
    write_labels_json,
)
from simulator import TankConfig, TankSimulator


def test_ut2_all_six_anomalies_and_labels(tmp_path) -> None:
    clean = TankSimulator(TankConfig(seed=21, duration_s=1200, level_noise_std=0.002)).run()
    clean_copy = [r.to_dict() for r in clean]

    specs = [
        AnomalySpec("spike", "level", start_t=50, duration_s=2, params={"multiplier": 6.0, "direction": 1}),
        AnomalySpec("frozen", "level", start_t=120, duration_s=90),
        AnomalySpec("drift", "level", start_t=300, duration_s=120, params={"rate_per_s": 0.001}),
        AnomalySpec("out_of_range", "level", start_t=500, duration_s=5, params={"value": -0.5}),
        AnomalySpec("replay", "level", start_t=700, duration_s=150, params={"source_start_t": 510}),
        AnomalySpec("stealthy_bias", "level", start_t=950, duration_s=120, params={"max_bias": 0.03, "ramp_s": 30}),
    ]

    injector = AnomalyInjector(seed=21)
    corrupted, labels = injector.inject(clean, specs, run_id="ut2_run")

    # Input clean sequence was not mutated
    assert [r.to_dict() for r in clean] == clean_copy
    assert len(labels) == 6
    assert {l.anomaly_type for l in labels} == set(ANOMALY_TYPES)

    # Verify 4 Corrupted and 2 Manipulated categories
    corrupted_count = sum(1 for l in labels if l.category == "Corrupted")
    manipulated_count = sum(1 for l in labels if l.category == "Manipulated")
    assert corrupted_count == 4
    assert manipulated_count == 2
    for l in labels:
        assert l.category == ANOMALY_CATEGORIES[l.anomaly_type]

    # Verify frozen values are strictly constant
    frozen_vals = {corrupted[t].level for t in range(120, 210)}
    assert len(frozen_vals) == 1

    # Verify out-of-range values
    for t in range(500, 505):
        assert corrupted[t].level == -0.5

    # Verify replay copied from source window
    for offset in range(150):
        assert corrupted[700 + offset].level == clean[510 + offset].level

    # Verify CSV + JSON label persistence
    csv_path = tmp_path / "labels.csv"
    json_path = tmp_path / "labels.json"
    write_labels_csv(labels, csv_path)
    write_labels_json(labels, json_path)
    loaded = load_labels_csv(csv_path)
    assert len(loaded) == 6
    assert loaded[0].run_id == "ut2_run"


def test_ut2_standard_suite_reproducibility() -> None:
    clean = TankSimulator(TankConfig(seed=33, duration_s=3600)).run()
    r_a, lbl_a = inject_standard_suite(clean, run_id="suite_a", seed=55)
    r_b, lbl_b = inject_standard_suite(clean, run_id="suite_a", seed=55)
    assert r_a == r_b
    assert lbl_a == lbl_b
    assert len(lbl_a) == 6
