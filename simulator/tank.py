"""Single water tank physics model, hysteresis controller, and 1 Hz noise generator."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

import numpy as np


@dataclass(slots=True)
class TankConfig:
    """Configuration parameters for the 1 Hz water tank simulation."""

    area: float = 1.0
    height: float = 2.0
    initial_level: float = 1.0
    initial_pump_state: int = 1
    pump_flow: float = 0.020
    outflow_min: float = 0.010
    outflow_max: float = 0.025
    pump_on_threshold: float = 0.8
    pump_off_threshold: float = 1.6
    level_noise_std: float = 0.005
    flow_noise_std: float = 0.0005
    dt: float = 1.0
    duration_s: int = 3600
    seed: int = 42

    def __post_init__(self) -> None:
        numeric = {
            "area": self.area,
            "height": self.height,
            "initial_level": self.initial_level,
            "pump_flow": self.pump_flow,
            "outflow_min": self.outflow_min,
            "outflow_max": self.outflow_max,
            "pump_on_threshold": self.pump_on_threshold,
            "pump_off_threshold": self.pump_off_threshold,
            "level_noise_std": self.level_noise_std,
            "flow_noise_std": self.flow_noise_std,
            "dt": self.dt,
        }
        if not all(np.isfinite(value) for value in numeric.values()):
            raise ValueError("Tank configuration values must be finite.")
        if self.area <= 0:
            raise ValueError("Tank cross-section area must be positive.")
        if self.height <= 0:
            raise ValueError("Tank height must be positive.")
        if self.duration_s <= 0:
            raise ValueError("Simulation duration_s must be positive.")
        if self.dt <= 0:
            raise ValueError("Simulation dt must be positive.")
        if self.initial_level < 0 or self.initial_level > self.height:
            raise ValueError("initial_level must be within the tank height.")
        if self.pump_flow < 0 or self.level_noise_std < 0 or self.flow_noise_std < 0:
            raise ValueError("Flow and noise standard deviations must be non-negative.")
        if self.outflow_min < 0 or self.outflow_max < self.outflow_min:
            raise ValueError("Invalid outflow range.")
        if self.pump_on_threshold >= self.pump_off_threshold:
            raise ValueError("pump_on_threshold must be less than pump_off_threshold.")

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class ReadingRecord:
    """Single 1 Hz multi-sensor reading from the water tank."""

    t: int
    level: float
    inflow: float
    outflow: float
    pump_state: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "t": self.t,
            "level": self.level,
            "inflow": self.inflow,
            "outflow": self.outflow,
            "pump_state": self.pump_state,
        }


class TankSimulator:
    """Simulates a single water tank at 1 Hz with hysteresis pump control and Gaussian noise."""

    def __init__(self, config: TankConfig | None = None) -> None:
        self.config = config or TankConfig()

    def _generate_outflow_profile(self, rng: np.random.Generator) -> np.ndarray:
        """Generate a slowly varying demand profile within [outflow_min, outflow_max]."""
        n = self.config.duration_s
        mid = 0.5 * (self.config.outflow_min + self.config.outflow_max)
        amp = 0.35 * (self.config.outflow_max - self.config.outflow_min)
        phase = float(rng.uniform(0.0, 2.0 * np.pi))
        t_arr = np.arange(n, dtype=float)
        # Slow base demand cycle (~15-minute period) plus small smooth random walk
        base = mid + amp * np.sin(2.0 * np.pi * t_arr / 900.0 + phase)
        walk = np.zeros(n, dtype=float)
        drift = 0.0
        for i in range(1, n):
            drift = 0.995 * drift + float(rng.normal(0.0, 0.00012))
            walk[i] = drift
        profile = np.clip(base + walk, self.config.outflow_min, self.config.outflow_max)
        return profile

    def run(self) -> list[ReadingRecord]:
        """Execute the simulation and return 1 Hz readings."""
        cfg = self.config
        rng = np.random.default_rng(cfg.seed)
        outflow_profile = self._generate_outflow_profile(rng)

        true_level = float(np.clip(cfg.initial_level, 0.0, cfg.height))
        pump_state = 1 if cfg.initial_pump_state else 0

        level_noise = rng.normal(0.0, cfg.level_noise_std, size=cfg.duration_s)
        inflow_noise = rng.normal(0.0, cfg.flow_noise_std, size=cfg.duration_s)
        outflow_noise = rng.normal(0.0, cfg.flow_noise_std, size=cfg.duration_s)

        readings: list[ReadingRecord] = []
        for t in range(cfg.duration_s):
            # Hysteresis controller based on current tank level
            if true_level < cfg.pump_on_threshold:
                pump_state = 1
            elif true_level > cfg.pump_off_threshold:
                pump_state = 0

            true_inflow = cfg.pump_flow if pump_state == 1 else 0.0
            true_outflow = float(outflow_profile[t])

            # A reading at t describes the state and flows used for the interval
            # [t, t + dt).  Recording before the update keeps the telemetry
            # contract aligned with the volume-balance rule.
            measured_level = float(true_level + level_noise[t])
            measured_inflow = float(max(0.0, true_inflow + inflow_noise[t]))
            measured_outflow = float(max(0.0, true_outflow + outflow_noise[t]))

            readings.append(
                ReadingRecord(
                    t=t,
                    level=round(measured_level, 6),
                    inflow=round(measured_inflow, 6),
                    outflow=round(measured_outflow, 6),
                    pump_state=pump_state,
                )
            )

            # Volume balance update: delta_level = (inflow - outflow) * dt / area
            delta_level = (true_inflow - true_outflow) * cfg.dt / cfg.area
            true_level = float(np.clip(true_level + delta_level, 0.0, cfg.height))

        return readings


def simulate_run(
    seed: int = 42,
    duration_s: int = 3600,
    config: TankConfig | None = None,
) -> list[ReadingRecord]:
    """Convenience helper to run a tank simulation with given seed and duration."""
    if config is None:
        cfg = TankConfig(seed=seed, duration_s=duration_s)
    else:
        cfg = TankConfig(**{**config.to_dict(), "seed": seed, "duration_s": duration_s})
    return TankSimulator(cfg).run()
