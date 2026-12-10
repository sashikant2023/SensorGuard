"""UT4: Unit tests for Combined (C), Z-score baseline (B), and ChecksEngine latency."""

from __future__ import annotations

from detection import ChecksEngine, ZScoreBaseline
from injector import AnomalyInjector, AnomalySpec
from simulator import TankConfig, TankSimulator
from simulator.tank import ReadingRecord


def test_ut4_combined_rule_fires_when_any_r1_r5_fires() -> None:
    engine = ChecksEngine()
    readings = [
        ReadingRecord(t=t, level=1.0 + 0.01 * t, inflow=0.02, outflow=0.01, pump_state=1)
        for t in range(15)
    ]
    # Normal step -> no combined alert
    assert engine.evaluate_reading(readings, mode="C") == []

    # Out-of-range level triggers R1 inside Combined (C)
    readings.append(ReadingRecord(t=15, level=-0.4, inflow=0.02, outflow=0.01, pump_state=1))
    alerts = engine.evaluate_reading(readings, mode="C")
    assert len(alerts) == 1
    assert alerts[0].rule_id == "C"
    assert "[R1]" in alerts[0].reason


def test_ut4_zscore_baseline_detects_spike_and_handles_zero_std() -> None:
    baseline = ZScoreBaseline(sensor="level", z_threshold=3.0, window_s=60, min_samples=30)

    # Constant prior window (zero std) -> no false alarm on same value, flags large jump
    const_window = [
        ReadingRecord(t=t, level=1.0, inflow=0.02, outflow=0.01, pump_state=1)
        for t in range(40)
    ]
    assert baseline.check(const_window) is None

    const_window.append(ReadingRecord(t=40, level=1.5, inflow=0.02, outflow=0.01, pump_state=1))
    alert = baseline.check(const_window)
    assert alert is not None and alert.rule_id == "B"


def test_ut4_engine_stream_latency_under_100ms_per_reading() -> None:
    clean = TankSimulator(TankConfig(seed=42, duration_s=3600)).run()
    injected, _ = AnomalyInjector(seed=42).inject(
        clean,
        [AnomalySpec("spike", "level", start_t=500, duration_s=2)],
        run_id="lat_test",
    )
    engine = ChecksEngine()
    alerts_c, ms_c = engine.evaluate_stream(injected, mode="C")
    alerts_b, ms_b = engine.evaluate_stream(injected, mode="B")

    assert len(alerts_c) >= 1
    assert len(alerts_b) >= 1
    assert ms_c < 100.0
    assert ms_b < 100.0
