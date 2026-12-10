"""UT1: Unit tests for TankSimulator, controller hysteresis, noise, and CSV/metadata I/O."""

from __future__ import annotations

import json

from simulator import (
    TankConfig,
    TankSimulator,
    load_readings_csv,
    simulate_run,
    write_readings_csv,
    write_run_metadata,
)


def test_ut1_simulator_reproducibility_and_shape() -> None:
    r1 = simulate_run(seed=42, duration_s=120)
    r2 = simulate_run(seed=42, duration_s=120)
    r3 = simulate_run(seed=99, duration_s=120)

    assert len(r1) == 120
    assert r1 == r2
    assert r1 != r3
    assert [r.t for r in r1] == list(range(120))


def test_ut1_simulator_physics_clamping_and_hysteresis() -> None:
    cfg = TankConfig(seed=7, duration_s=1800, level_noise_std=0.0, flow_noise_std=0.0)
    readings = TankSimulator(cfg).run()

    for rec in readings:
        assert 0.0 <= rec.level <= cfg.height
        assert cfg.outflow_min - 1e-6 <= rec.outflow <= cfg.outflow_max + 1e-6
        assert rec.pump_state in (0, 1)
        if rec.pump_state == 1:
            assert abs(rec.inflow - cfg.pump_flow) < 1e-6
        else:
            assert rec.inflow == 0.0

    # Ensure both pump states (ON and OFF) occur over a 30-min cycle
    states = {r.pump_state for r in readings}
    assert states == {0, 1}


def test_ut1_csv_and_metadata_round_trip(tmp_path) -> None:
    cfg = TankConfig(seed=11, duration_s=60)
    readings = TankSimulator(cfg).run()
    csv_path = tmp_path / "clean.csv"
    meta_path = tmp_path / "meta.json"

    write_readings_csv(readings, csv_path)
    write_run_metadata("run_ut1", cfg, meta_path)

    loaded = load_readings_csv(csv_path)
    assert loaded == readings

    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    assert meta["run_id"] == "run_ut1"
    assert meta["config"]["seed"] == 11
    assert meta["config"]["duration_s"] == 60
