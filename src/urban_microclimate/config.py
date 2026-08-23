"""Configuration parsing and numerical stability checks."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import math
from typing import Any, Mapping


_UNIT_SECONDS = {"minute": 60.0, "hour": 3600.0, "day": 86400.0}

_SECTION_TYPES: dict[str, dict[str, str]] = {
    "grid": {
        "nx": "integer",
        "ny": "integer",
        "nz": "integer",
        "dx_m": "number",
        "dy_m": "number",
        "dz_m": "number",
    },
    "time": {
        "value": "number",
        "unit": "string",
        "steps": "integer",
        "auto_substep": "boolean",
        "max_internal_substeps": "integer",
    },
    "inputs": {
        "base_elevation_m": "number",
        "dem_amplitude_m": "number",
        "building_fraction": "number",
        "building_min_height_m": "number",
        "building_max_height_m": "number",
        "initial_air_temperature_c": "number",
        "initial_surface_temperature_c": "number",
        "initial_relative_humidity": "number",
        "initial_surface_water_kg_m2": "number",
        "vegetation_fraction": "number",
        "wind_m_s": "number_array_3",
    },
    "forcing": {
        "solar_peak_w_m2": "number",
        "cloud_mean": "number",
        "cloud_amplitude": "number",
        "cloud_period_hours": "number",
        "rain_peak_mm_h": "number",
        "rain_start_fraction": "number",
        "rain_duration_fraction": "number",
        "background_air_temperature_c": "number",
    },
    "physics": {
        "air_thermal_diffusivity_m2_s": "number",
        "humidity_diffusivity_m2_s": "number",
        "cfl_limit": "number",
        "diffusion_limit": "number",
        "surface_exchange_timescale_s": "number",
        "surface_radiative_timescale_s": "number",
        "solar_gain_k_per_w_m2_s": "number",
        "evaporation_coefficient_kg_m2_s": "number",
        "evapotranspiration_multiplier": "number",
        "latent_heat_j_kg": "number",
        "surface_heat_capacity_j_m2_k": "number",
        "humidity_mixing_depth_m": "number",
        "air_density_kg_m3": "number",
    },
}


def _require_runtime_type(path: str, value: Any, expected: str) -> None:
    """Enforce JSON/YAML runtime types without lossy coercion."""
    if expected == "integer":
        valid = isinstance(value, int) and not isinstance(value, bool)
    elif expected == "number":
        valid = isinstance(value, (int, float)) and not isinstance(value, bool)
    elif expected == "boolean":
        valid = isinstance(value, bool)
    elif expected == "string":
        valid = isinstance(value, str)
    elif expected == "number_array_3":
        valid = (
            isinstance(value, list)
            and len(value) == 3
            and all(
                isinstance(component, (int, float)) and not isinstance(component, bool)
                for component in value
            )
        )
    else:  # pragma: no cover - module-owned specification invariant
        raise RuntimeError(f"unknown runtime type specification: {expected}")
    if not valid:
        readable = {
            "integer": "an integer",
            "number": "a number",
            "boolean": "a boolean",
            "string": "a string",
            "number_array_3": "an array of exactly 3 numbers",
        }[expected]
        raise ValueError(f"{path} must be {readable}; implicit type coercion is not allowed")


def _require_finite(label: str, values: tuple[float | int, ...]) -> None:
    """Reject NaN/Inf before range comparisons can silently accept them."""
    try:
        finite = all(math.isfinite(float(value)) for value in values)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{label} values must be numeric") from exc
    if not finite:
        # Keep non-finite numerical input distinguishable from an ordinary
        # domain/range error.  execute() preserves this as a FAILED run.
        raise FloatingPointError(f"{label} values must be finite")


@dataclass(frozen=True)
class GridConfig:
    nx: int = 18
    ny: int = 18
    nz: int = 8
    dx_m: float = 20.0
    dy_m: float = 20.0
    dz_m: float = 5.0


@dataclass(frozen=True)
class TimeConfig:
    value: float = 10.0
    unit: str = "minute"
    steps: int = 12
    auto_substep: bool = True
    max_internal_substeps: int = 10000

    @property
    def step_seconds(self) -> float:
        try:
            return self.value * _UNIT_SECONDS[self.unit]
        except KeyError as exc:
            raise ValueError("time.unit must be minute, hour, or day") from exc


@dataclass(frozen=True)
class SyntheticInputConfig:
    base_elevation_m: float = 1.0
    dem_amplitude_m: float = 2.0
    building_fraction: float = 0.14
    building_min_height_m: float = 5.0
    building_max_height_m: float = 18.0
    initial_air_temperature_c: float = 27.0
    initial_surface_temperature_c: float = 30.0
    initial_relative_humidity: float = 0.60
    initial_surface_water_kg_m2: float = 0.30
    vegetation_fraction: float = 0.20
    wind_m_s: tuple[float, float, float] = (0.8, 0.2, 0.0)


@dataclass(frozen=True)
class ForcingConfig:
    solar_peak_w_m2: float = 650.0
    cloud_mean: float = 0.35
    cloud_amplitude: float = 0.20
    cloud_period_hours: float = 6.0
    rain_peak_mm_h: float = 2.5
    rain_start_fraction: float = 0.40
    rain_duration_fraction: float = 0.20
    background_air_temperature_c: float = 26.0


@dataclass(frozen=True)
class PhysicsConfig:
    air_thermal_diffusivity_m2_s: float = 0.08
    humidity_diffusivity_m2_s: float = 0.05
    cfl_limit: float = 0.45
    diffusion_limit: float = 0.45
    surface_exchange_timescale_s: float = 1200.0
    surface_radiative_timescale_s: float = 7200.0
    solar_gain_k_per_w_m2_s: float = 0.000006
    evaporation_coefficient_kg_m2_s: float = 0.0012
    evapotranspiration_multiplier: float = 1.6
    latent_heat_j_kg: float = 2_450_000.0
    surface_heat_capacity_j_m2_k: float = 300_000.0
    humidity_mixing_depth_m: float = 10.0
    air_density_kg_m3: float = 1.2


@dataclass(frozen=True)
class SimulationConfig:
    name: str = "synthetic_block"
    seed: int = 42
    grid: GridConfig = field(default_factory=GridConfig)
    time: TimeConfig = field(default_factory=TimeConfig)
    inputs: SyntheticInputConfig = field(default_factory=SyntheticInputConfig)
    forcing: ForcingConfig = field(default_factory=ForcingConfig)
    physics: PhysicsConfig = field(default_factory=PhysicsConfig)

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> "SimulationConfig":
        if not isinstance(raw, Mapping):
            raise ValueError("configuration root must be an object/mapping")
        known = {"name", "seed", "grid", "time", "inputs", "forcing", "physics"}
        unknown = set(raw) - known
        if unknown:
            raise ValueError(f"unknown top-level configuration keys: {sorted(unknown)}")
        kwargs: dict[str, Any] = {}
        if "name" in raw:
            _require_runtime_type("name", raw["name"], "string")
            kwargs["name"] = raw["name"]
        if "seed" in raw:
            _require_runtime_type("seed", raw["seed"], "integer")
            kwargs["seed"] = raw["seed"]
        sections = {
            "grid": GridConfig,
            "time": TimeConfig,
            "inputs": SyntheticInputConfig,
            "forcing": ForcingConfig,
            "physics": PhysicsConfig,
        }
        for key, section_type in sections.items():
            if key in raw:
                if not isinstance(raw[key], Mapping):
                    raise ValueError(f"{key} must be an object/mapping")
                values = dict(raw[key])
                unknown_section_keys = set(values) - set(_SECTION_TYPES[key])
                if unknown_section_keys:
                    raise ValueError(
                        f"unknown {key} configuration keys: {sorted(unknown_section_keys)}"
                    )
                for field_name, field_value in values.items():
                    _require_runtime_type(
                        f"{key}.{field_name}", field_value, _SECTION_TYPES[key][field_name]
                    )
                if key == "inputs" and "wind_m_s" in values:
                    values["wind_m_s"] = tuple(values["wind_m_s"])
                try:
                    kwargs[key] = section_type(**values)
                except TypeError as exc:
                    raise ValueError(f"invalid {key} configuration: {exc}") from exc
        config = cls(**kwargs)
        config.validate()
        return config

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def validate(self) -> None:
        g, t, i, f, p = self.grid, self.time, self.inputs, self.forcing, self.physics
        _require_finite("seed", (self.seed,))
        if self.seed < 0:
            raise ValueError("seed cannot be negative")
        _require_finite("grid spacing", (g.dx_m, g.dy_m, g.dz_m))
        _require_finite("time", (t.value, t.steps, t.max_internal_substeps))
        _require_finite(
            "synthetic input",
            (
                i.base_elevation_m,
                i.dem_amplitude_m,
                i.building_fraction,
                i.building_min_height_m,
                i.building_max_height_m,
                i.initial_air_temperature_c,
                i.initial_surface_temperature_c,
                i.initial_relative_humidity,
                i.initial_surface_water_kg_m2,
                i.vegetation_fraction,
                *i.wind_m_s,
            ),
        )
        _require_finite(
            "forcing",
            (
                f.solar_peak_w_m2,
                f.cloud_mean,
                f.cloud_amplitude,
                f.cloud_period_hours,
                f.rain_peak_mm_h,
                f.rain_start_fraction,
                f.rain_duration_fraction,
                f.background_air_temperature_c,
            ),
        )
        _require_finite(
            "physics",
            (
                p.air_thermal_diffusivity_m2_s,
                p.humidity_diffusivity_m2_s,
                p.cfl_limit,
                p.diffusion_limit,
                p.surface_exchange_timescale_s,
                p.surface_radiative_timescale_s,
                p.solar_gain_k_per_w_m2_s,
                p.evaporation_coefficient_kg_m2_s,
                p.evapotranspiration_multiplier,
                p.latent_heat_j_kg,
                p.surface_heat_capacity_j_m2_k,
                p.humidity_mixing_depth_m,
                p.air_density_kg_m3,
            ),
        )
        if min(g.nx, g.ny) < 3 or g.nz < 2:
            raise ValueError("grid must be at least 3 x 3 x 2")
        if min(g.dx_m, g.dy_m, g.dz_m) <= 0:
            raise ValueError("grid spacing must be positive")
        if t.value <= 0 or t.steps < 1 or t.max_internal_substeps < 1:
            raise ValueError("time value, steps, and max_internal_substeps must be positive")
        _ = t.step_seconds
        if not 0 <= i.building_fraction <= 0.75:
            raise ValueError("building_fraction must be in [0, 0.75]")
        if not 0 <= i.initial_relative_humidity <= 1:
            raise ValueError("initial_relative_humidity must be in [0, 1]")
        if i.initial_surface_water_kg_m2 < 0:
            raise ValueError("initial_surface_water_kg_m2 cannot be negative")
        if not 0 <= i.vegetation_fraction <= 1:
            raise ValueError("vegetation_fraction must be in [0, 1]")
        if len(i.wind_m_s) != 3:
            raise ValueError("wind_m_s must contain exactly three components")
        if i.dem_amplitude_m < 0:
            raise ValueError("dem_amplitude_m cannot be negative")
        if i.building_min_height_m < 0 or i.building_max_height_m < i.building_min_height_m:
            raise ValueError("invalid building height range")
        if not 0 <= f.cloud_mean <= 1 or not 0 <= f.cloud_amplitude <= 1:
            raise ValueError("cloud fractions must be in [0, 1]")
        if f.solar_peak_w_m2 < 0 or f.cloud_period_hours <= 0 or f.rain_peak_mm_h < 0:
            raise ValueError("forcing periods/rates must be valid")
        if not 0 <= f.rain_start_fraction <= 1 or not 0 <= f.rain_duration_fraction <= 1:
            raise ValueError("rain timing fractions must be in [0, 1]")
        if min(p.air_thermal_diffusivity_m2_s, p.humidity_diffusivity_m2_s) < 0:
            raise ValueError("diffusivities cannot be negative")
        if p.solar_gain_k_per_w_m2_s < 0:
            raise ValueError("solar_gain_k_per_w_m2_s cannot be negative")
        if p.evaporation_coefficient_kg_m2_s < 0:
            raise ValueError("evaporation_coefficient_kg_m2_s cannot be negative")
        if p.evapotranspiration_multiplier < 0:
            raise ValueError("evapotranspiration_multiplier cannot be negative")
        if not 0 < p.cfl_limit <= 1 or not 0 < p.diffusion_limit <= 0.5:
            raise ValueError("stability limits are outside safe explicit ranges")
        if min(
            p.surface_exchange_timescale_s,
            p.surface_radiative_timescale_s,
            p.latent_heat_j_kg,
            p.surface_heat_capacity_j_m2_k,
            p.humidity_mixing_depth_m,
            p.air_density_kg_m3,
        ) <= 0:
            raise ValueError("physics timescales, capacity, depth, and density must be positive")

    def stability_report(self) -> dict[str, float | int | bool]:
        """Return an explicit-step bound and the required internal subdivision.

        The external time step may represent minutes, hours, or days.  Stable
        internal steps are used when ``auto_substep`` is true.
        """
        self.validate()
        g, i, p = self.grid, self.inputs, self.physics
        spacings = (g.dx_m, g.dy_m, g.dz_m)
        adv_sum = sum(abs(v) / h for v, h in zip(i.wind_m_s, spacings))
        adv_bound = math.inf if adv_sum == 0 else p.cfl_limit / adv_sum
        inverse_square_sum = sum(1.0 / (h * h) for h in spacings)
        max_diff = max(p.air_thermal_diffusivity_m2_s, p.humidity_diffusivity_m2_s)
        diffusion_bound = (
            math.inf if max_diff == 0 else p.diffusion_limit / (max_diff * inverse_square_sum)
        )
        exchange_bound = 0.45 * min(
            p.surface_exchange_timescale_s, p.surface_radiative_timescale_s
        )
        stable_dt = min(adv_bound, diffusion_bound, exchange_bound)
        required = max(1, math.ceil(self.time.step_seconds / stable_dt))
        if required > self.time.max_internal_substeps:
            raise ValueError(
                f"required internal substeps ({required}) exceed max_internal_substeps "
                f"({self.time.max_internal_substeps})"
            )
        if required > 1 and not self.time.auto_substep:
            raise ValueError(
                f"configured step {self.time.step_seconds:g}s is unstable; "
                f"enable auto_substep or use <= {stable_dt:g}s"
            )
        internal_dt = self.time.step_seconds / required
        return {
            "external_step_seconds": self.time.step_seconds,
            "stable_step_bound_seconds": stable_dt,
            "internal_substeps": required,
            "internal_step_seconds": internal_dt,
            "auto_substep_used": required > 1,
            "advection_cfl": internal_dt * adv_sum,
            "thermal_diffusion_number": internal_dt
            * p.air_thermal_diffusivity_m2_s
            * inverse_square_sum,
            "humidity_diffusion_number": internal_dt
            * p.humidity_diffusivity_m2_s
            * inverse_square_sum,
        }
