"""Deterministic cloud, rain, solar, and background-temperature forcing."""

from __future__ import annotations

from dataclasses import dataclass
import math

from .config import SimulationConfig


@dataclass(frozen=True)
class Forcing:
    cloud_fraction: float
    rain_mm_h: float
    solar_w_m2: float
    background_air_temperature_c: float


def forcing_at(config: SimulationConfig, elapsed_seconds: float) -> Forcing:
    f = config.forcing
    period_s = f.cloud_period_hours * 3600.0
    cloud = f.cloud_mean + f.cloud_amplitude * math.sin(2 * math.pi * elapsed_seconds / period_s)
    cloud = min(1.0, max(0.0, cloud))

    total_s = config.time.step_seconds * config.time.steps
    progress = 0.0 if total_s == 0 else elapsed_seconds / total_s
    rain_end = f.rain_start_fraction + f.rain_duration_fraction
    raining = f.rain_duration_fraction > 0 and f.rain_start_fraction <= progress < rain_end
    rain = f.rain_peak_mm_h if raining else 0.0

    # A 24 h idealized solar cycle, peaking at simulated midday.  The cloud
    # fraction attenuates shortwave input but is not a radiative-transfer model.
    day_phase = (elapsed_seconds / 86400.0 + 0.25) % 1.0
    clear_sky = max(0.0, math.sin(math.pi * day_phase))
    solar = f.solar_peak_w_m2 * clear_sky * (1.0 - 0.75 * cloud)
    background = f.background_air_temperature_c + 2.0 * math.sin(2 * math.pi * day_phase)
    return Forcing(cloud, rain, solar, background)
