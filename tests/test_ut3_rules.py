"""UT3: Unit tests for individual rules R1-R5."""

from __future__ import annotations

from detection import (
    MassBalanceRule,
    PumpStateRule,
    RangeRule,
    RateOfChangeRule,
    Rule,
    StuckValueRule,
)
from simulator.tank import ReadingRecord


def _normal_window(n: int = 40) -> list[ReadingRecord]:
    # Realistic active tank filling at +0.010 m/s
    return [
        ReadingRecord(
            t=t,
            level=round(1.0 + 0.010 * t, 6),
            inflow=0.020,
            outflow=0.010,
            pump_state=1,
        )
        for t in range(n)
    ]


def test_ut3_r1_range_rule() -> None:
    rule = RangeRule(sensor="level", min_value=0.0, max_value=2.0)
    assert isinstance(rule, Rule)
    window = _normal_window(5)
    assert rule.check(window) is None

    window.append(ReadingRecord(t=5, level=-0.25, inflow=0.020, outflow=0.010, pump_state=1))
    alert = rule.check(window)
    assert alert is not None
    assert alert.rule_id == "R1"
    assert "below physical minimum" in alert.reason


def test_ut3_r2_rate_of_change_rule() -> None:
    rule = RateOfChangeRule(sensor="level", max_rate=0.05)
    window = _normal_window(5)
    assert rule.check(window) is None

    window.append(ReadingRecord(t=5, level=window[-1].level + 0.15, inflow=0.020, outflow=0.010, pump_state=1))
    alert = rule.check(window)
    assert alert is not None
    assert alert.rule_id == "R2"
    assert "exceeding maximum allowed rate" in alert.reason


def test_ut3_r3_stuck_value_rule() -> None:
    rule = StuckValueRule(sensor="level", window_s=30)
    normal = _normal_window(35)
    assert rule.check(normal) is None

    stuck = [
        ReadingRecord(t=t, level=1.15, inflow=0.020, outflow=0.010, pump_state=1)
        for t in range(30)
    ]
    alert = rule.check(stuck)
    assert alert is not None
    assert alert.rule_id == "R3"
    assert "stuck" in alert.reason.lower()


def test_ut3_r4_mass_balance_rule() -> None:
    rule = MassBalanceRule(sensor="level", tolerance=0.02, window_s=10)
    window = _normal_window(15)
    assert rule.check(window) is None

    # Inject a 0.08 m discrepancy on the latest reading
    last = window[-1]
    window[-1] = ReadingRecord(
        t=last.t,
        level=last.level + 0.08,
        inflow=last.inflow,
        outflow=last.outflow,
        pump_state=last.pump_state,
    )
    alert = rule.check(window)
    assert alert is not None
    assert alert.rule_id == "R4"
    assert "volume balance" in alert.reason.lower()


def test_ut3_r5_pump_state_rule_and_disabled_flag() -> None:
    rule = PumpStateRule(sensor="inflow", epsilon=0.005)
    assert rule.check([ReadingRecord(t=0, level=1.0, inflow=0.020, outflow=0.012, pump_state=1)]) is None
    assert rule.check([ReadingRecord(t=1, level=1.0, inflow=0.0002, outflow=0.012, pump_state=0)]) is None

    # Pump OFF with positive inflow
    a1 = rule.check([ReadingRecord(t=2, level=1.0, inflow=0.019, outflow=0.012, pump_state=0)])
    assert a1 is not None and a1.rule_id == "R5"

    # Pump ON with ~0 inflow
    a2 = rule.check([ReadingRecord(t=3, level=1.0, inflow=0.0001, outflow=0.012, pump_state=1)])
    assert a2 is not None and a2.rule_id == "R5"

    # Disabled rule returns None
    rule.enabled = False
    assert rule.check([ReadingRecord(t=4, level=1.0, inflow=0.019, outflow=0.012, pump_state=0)]) is None


def test_ut3_t14_mass_balance_uses_actual_sample_intervals() -> None:
    rule = MassBalanceRule(tolerance=0.001, window_s=2, area=2.0, dt=1.0)
    # Two five-second intervals, with level change equal to the integrated
    # net flow: (0.02 - 0.01) * 10 / 2 = 0.05 m.
    window = [
        ReadingRecord(t=0, level=1.00, inflow=0.02, outflow=0.01, pump_state=1),
        ReadingRecord(t=5, level=1.025, inflow=0.02, outflow=0.01, pump_state=1),
        ReadingRecord(t=10, level=1.05, inflow=0.02, outflow=0.01, pump_state=1),
    ]
    assert rule.check(window) is None


def test_ut3_t14_rule_configuration_rejects_invalid_thresholds() -> None:
    import pytest

    with pytest.raises(ValueError):
        RangeRule(min_value=2.0, max_value=0.0)
    with pytest.raises(ValueError):
        RateOfChangeRule(max_rate=-1.0)
    with pytest.raises(ValueError):
        MassBalanceRule(area=0.0)
