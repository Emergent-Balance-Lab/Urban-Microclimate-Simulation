"""Simplified explicit multi-field voxel/cellular-automaton model."""

from __future__ import annotations

from dataclasses import dataclass
import math
import time
from typing import Any

import numpy as np

from .aggregation import aggregate_internal_steps
from .config import SimulationConfig
from .domain import Domain
from .forcing import Forcing, forcing_at


@dataclass
class SimulationResult:
    metrics: list[dict[str, float | int]]
    stability: dict[str, float | int | bool]
    cumulative_evaporation_kg_m2: np.ndarray
    water_budget: dict[str, Any]
    surface_energy_budget: dict[str, Any]
    aggregates: dict[str, dict[str, Any]]


def _masked_laplacian(field: np.ndarray, air: np.ndarray, spacing: tuple[float, ...]) -> np.ndarray:
    result = np.zeros_like(field)
    for axis, step in enumerate(spacing):
        for shift in (-1, 1):
            neighbor = np.roll(field, shift, axis=axis)
            neighbor_air = np.roll(air, shift, axis=axis)
            boundary = [slice(None)] * field.ndim
            boundary[axis] = 0 if shift == 1 else -1
            neighbor_air[tuple(boundary)] = False
            usable = air & neighbor_air
            result[usable] += (neighbor[usable] - field[usable]) / (step * step)
    return result


def _masked_upwind(
    field: np.ndarray,
    air: np.ndarray,
    wind: np.ndarray,
    spacing: tuple[float, ...],
) -> np.ndarray:
    tendency = np.zeros_like(field)
    for axis, step in enumerate(spacing):
        velocity = wind[axis]
        lower = np.roll(field, 1, axis=axis)
        upper = np.roll(field, -1, axis=axis)
        lower_air = np.roll(air, 1, axis=axis)
        upper_air = np.roll(air, -1, axis=axis)
        lower_boundary = [slice(None)] * field.ndim
        upper_boundary = [slice(None)] * field.ndim
        lower_boundary[axis] = 0
        upper_boundary[axis] = -1
        lower_air[tuple(lower_boundary)] = False
        upper_air[tuple(upper_boundary)] = False
        positive = air & lower_air & (velocity >= 0)
        negative = air & upper_air & (velocity < 0)
        tendency[positive] -= velocity[positive] * (field[positive] - lower[positive]) / step
        tendency[negative] -= velocity[negative] * (upper[negative] - field[negative]) / step
    return tendency


def _saturation_specific_humidity(temperature_c: np.ndarray) -> np.ndarray:
    # Tetens saturation-vapour-pressure approximation at 101.325 kPa.
    clipped = np.clip(temperature_c, -40.0, 60.0)
    vapor_kpa = 0.61078 * np.exp(17.2694 * clipped / (clipped + 237.29))
    return 0.622 * vapor_kpa / (101.325 - 0.378 * vapor_kpa)


class UrbanMicroclimateModel:
    """Evolve a synthetic urban voxel field with simplified local equations."""

    def __init__(self, config: SimulationConfig, domain: Domain):
        self.config = config
        self.domain = domain
        self.stability = config.stability_report()
        self.elapsed_seconds = 0.0
        self.cumulative_evaporation = np.zeros_like(domain.surface_water_kg_m2)
        self.surface_cell_count = int(np.count_nonzero(domain.surface))
        if self.surface_cell_count < 1:
            raise ValueError("domain has no active surface cells")
        self.surface_cell_area_m2 = config.grid.dx_m * config.grid.dy_m
        self.surface_area_m2 = self.surface_cell_count * self.surface_cell_area_m2
        self.initial_surface_storage_kg = float(
            np.sum(domain.surface_water_kg_m2[domain.surface]) * self.surface_cell_area_m2
        )
        self.initial_surface_temperature_c = domain.surface_temperature_c[domain.surface].copy()
        self.internal_diagnostics: list[dict[str, Any]] = []

    @staticmethod
    def _assert_finite_forcing(forcing: Forcing, context: str) -> None:
        values = {
            "cloud_fraction": forcing.cloud_fraction,
            "rain_mm_h": forcing.rain_mm_h,
            "solar_w_m2": forcing.solar_w_m2,
            "background_air_temperature_c": forcing.background_air_temperature_c,
        }
        for name, value in values.items():
            if not math.isfinite(float(value)):
                raise FloatingPointError(f"non-finite forcing {name} at {context}")

    def _assert_finite_state(
        self,
        context: str,
        evaporation_rate: np.ndarray | None = None,
    ) -> None:
        d = self.domain
        arrays = {
            "air_temperature_c": d.air_temperature_c,
            "surface_temperature_c": d.surface_temperature_c,
            "relative_humidity": d.relative_humidity,
            "surface_water_kg_m2": d.surface_water_kg_m2,
            "wind_m_s": d.wind_m_s,
            "cumulative_evaporation_kg_m2": self.cumulative_evaporation,
        }
        if evaporation_rate is not None:
            arrays["evaporation_rate_kg_m2_s"] = evaporation_rate
        for name, array in arrays.items():
            if not np.all(np.isfinite(array)):
                raise FloatingPointError(f"non-finite state {name} at {context}")
        if not math.isfinite(self.elapsed_seconds):
            raise FloatingPointError(f"non-finite elapsed_seconds at {context}")
        if np.any(d.surface_water_kg_m2[d.surface] < -1.0e-12):
            raise FloatingPointError(f"negative surface water at {context}")
        if np.any(self.cumulative_evaporation[d.surface] < -1.0e-12):
            raise FloatingPointError(f"negative cumulative evaporation at {context}")

    @staticmethod
    def _assert_finite_metric(metric: dict[str, float | int], context: str) -> None:
        for name, value in metric.items():
            if not math.isfinite(float(value)):
                raise FloatingPointError(f"non-finite metric {name} at {context}")

    @staticmethod
    def _assert_finite_nested(value: Any, context: str) -> None:
        if isinstance(value, dict):
            for name, item in value.items():
                UrbanMicroclimateModel._assert_finite_nested(item, f"{context}.{name}")
        elif isinstance(value, list):
            for index, item in enumerate(value):
                UrbanMicroclimateModel._assert_finite_nested(item, f"{context}[{index}]")
        elif isinstance(value, (int, float)) and not isinstance(value, bool):
            if not math.isfinite(float(value)):
                raise FloatingPointError(f"non-finite diagnostic at {context}")

    def _evaporation_rate(self, forcing: Forcing) -> np.ndarray:
        d = self.domain
        p = self.config.physics
        saturation = _saturation_specific_humidity(d.surface_temperature_c)
        actual = np.clip(d.relative_humidity, 0.0, 1.0) * saturation
        vapor_deficit = np.maximum(0.0, saturation - actual)
        wind_speed = np.sqrt(np.sum(d.wind_m_s * d.wind_m_s, axis=0))
        aerodynamic = 1.0 + 0.25 * wind_speed
        wetness = np.clip(d.surface_water_kg_m2 / 0.25, 0.0, 1.0)
        vegetation = d.vegetation_fraction
        availability = np.maximum(wetness, vegetation * p.evapotranspiration_multiplier)
        rate = p.evaporation_coefficient_kg_m2_s * aerodynamic * vapor_deficit * availability
        rate *= d.surface
        return rate

    def _internal_step(
        self,
        dt: float,
        forcing: Forcing,
        external_step: int,
        internal_step: int,
    ) -> tuple[np.ndarray, dict[str, Any]]:
        d, p, g = self.domain, self.config.physics, self.config.grid
        spacing = (g.dz_m, g.dy_m, g.dx_m)
        temperature = d.air_temperature_c
        humidity = d.relative_humidity
        air_temperature_before = temperature[d.air].copy()
        humidity_before = humidity[d.air].copy()
        evap_rate = self._evaporation_rate(forcing)
        start_seconds = self.elapsed_seconds
        initial_storage_kg = float(
            np.sum(d.surface_water_kg_m2[d.surface]) * self.surface_cell_area_m2
        )

        available_rate = np.divide(
            d.surface_water_kg_m2,
            dt,
            out=np.zeros_like(d.surface_water_kg_m2),
            where=d.surface,
        )
        # Vegetation can supply transpired water in this prototype; bare-surface
        # evaporation is capped by its explicit surface reservoir.
        vegetation_supply = d.surface & (d.vegetation_fraction > 0)
        evap_rate = np.where(vegetation_supply, evap_rate, np.minimum(evap_rate, available_rate))

        temp_tendency = p.air_thermal_diffusivity_m2_s * _masked_laplacian(
            temperature, d.air, spacing
        ) + _masked_upwind(temperature, d.air, d.wind_m_s, spacing)
        temp_tendency[d.surface] += (
            d.surface_temperature_c[d.surface] - temperature[d.surface]
        ) / p.surface_exchange_timescale_s
        # Weak nudging on open top cells supplies a deterministic lateral-scale
        # background without pretending to resolve the atmospheric boundary layer.
        top_air = d.air[-1]
        temp_tendency[-1][top_air] += (
            forcing.background_air_temperature_c - temperature[-1][top_air]
        ) / p.surface_radiative_timescale_s

        humidity_tendency = p.humidity_diffusivity_m2_s * _masked_laplacian(
            humidity, d.air, spacing
        ) + _masked_upwind(humidity, d.air, d.wind_m_s, spacing)
        local_saturation = np.maximum(
            _saturation_specific_humidity(temperature[d.surface]), 1.0e-5
        )
        humidity_tendency[d.surface] += evap_rate[d.surface] / (
            p.air_density_kg_m3 * p.humidity_mixing_depth_m * local_saturation
        )
        if forcing.rain_mm_h > 0:
            humidity_tendency[d.surface] += (1.0 - humidity[d.surface]) / 1800.0

        temperature[d.air] += dt * temp_tendency[d.air]
        humidity[d.air] = np.clip(humidity[d.air] + dt * humidity_tendency[d.air], 0.02, 1.0)

        surface_before = d.surface_temperature_c[d.surface].copy()
        solar_tendency = np.full(
            surface_before.shape,
            p.solar_gain_k_per_w_m2_s * forcing.solar_w_m2,
            dtype=float,
        )
        background_tendency = (
            forcing.background_air_temperature_c - surface_before
        ) / p.surface_radiative_timescale_s
        air_surface_tendency = (
            temperature[d.surface] - surface_before
        ) / p.surface_exchange_timescale_s
        latent_tendency = -(
            evap_rate[d.surface] * p.latent_heat_j_kg / p.surface_heat_capacity_j_m2_k
        )
        rain_tendency = np.zeros_like(surface_before)
        if forcing.rain_mm_h > 0:
            rain_tendency = (temperature[d.surface] - surface_before) / 900.0
        net_surface_tendency = (
            solar_tendency
            + background_tendency
            + air_surface_tendency
            + latent_tendency
            + rain_tendency
        )
        d.surface_temperature_c[d.surface] = surface_before + dt * net_surface_tendency

        rain_input = forcing.rain_mm_h / 3600.0 * dt
        d.surface_water_kg_m2[d.surface] += rain_input
        bare = d.surface & ~vegetation_supply
        d.surface_water_kg_m2[bare] = np.maximum(
            0.0, d.surface_water_kg_m2[bare] - evap_rate[bare] * dt
        )
        # Overflow is explicitly diagnosed before applying the bounded bucket.
        overflow = np.zeros_like(d.surface_water_kg_m2)
        overflow[d.surface] = np.maximum(d.surface_water_kg_m2[d.surface] - 5.0, 0.0)
        d.surface_water_kg_m2[d.surface] -= overflow[d.surface]
        self.cumulative_evaporation[d.surface] += evap_rate[d.surface] * dt

        area = self.surface_cell_area_m2
        precipitation_kg = rain_input * self.surface_cell_count * area
        bare_evaporation_kg = float(np.sum(evap_rate[bare]) * dt * area)
        vegetation_evaporation_kg = float(np.sum(evap_rate[vegetation_supply]) * dt * area)
        total_evaporation_kg = bare_evaporation_kg + vegetation_evaporation_kg
        runoff_kg = float(np.sum(overflow[d.surface]) * area)
        final_storage_kg = float(np.sum(d.surface_water_kg_m2[d.surface]) * area)
        explicit_residual_kg = (
            initial_storage_kg
            + precipitation_kg
            - bare_evaporation_kg
            - runoff_kg
            - final_storage_kg
        )
        augmented_residual_kg = (
            initial_storage_kg
            + precipitation_kg
            + vegetation_evaporation_kg
            - total_evaporation_kg
            - runoff_kg
            - final_storage_kg
        )

        joule_factor = p.surface_heat_capacity_j_m2_k * area
        energy_terms_j = {
            "solar_gain_j": float(np.sum(solar_tendency) * dt * joule_factor),
            "background_relaxation_j": float(
                np.sum(background_tendency) * dt * joule_factor
            ),
            "air_surface_exchange_j": float(
                np.sum(air_surface_tendency) * dt * joule_factor
            ),
            "latent_cooling_j": float(np.sum(latent_tendency) * dt * joule_factor),
            "rain_exchange_j": float(np.sum(rain_tendency) * dt * joule_factor),
        }
        storage_change_j = float(
            np.sum(d.surface_temperature_c[d.surface] - surface_before) * joule_factor
        )
        energy_residual_j = storage_change_j - sum(energy_terms_j.values())

        surface_count = self.surface_cell_count
        surface_area = self.surface_area_m2
        diagnostic: dict[str, Any] = {
            "external_step": external_step,
            "internal_step": internal_step,
            "start_seconds": start_seconds,
            "end_seconds": start_seconds + dt,
            "duration_seconds": dt,
            "air_temperature_mean_c": float(np.mean(d.air_temperature_c[d.air])),
            "air_temperature_min_c": float(
                min(np.min(air_temperature_before), np.min(d.air_temperature_c[d.air]))
            ),
            "air_temperature_max_c": float(
                max(np.max(air_temperature_before), np.max(d.air_temperature_c[d.air]))
            ),
            "surface_temperature_mean_c": float(np.mean(d.surface_temperature_c[d.surface])),
            "surface_temperature_min_c": float(
                min(np.min(surface_before), np.min(d.surface_temperature_c[d.surface]))
            ),
            "surface_temperature_max_c": float(
                max(np.max(surface_before), np.max(d.surface_temperature_c[d.surface]))
            ),
            "relative_humidity_mean": float(np.mean(d.relative_humidity[d.air])),
            "relative_humidity_min": float(
                min(np.min(humidity_before), np.min(d.relative_humidity[d.air]))
            ),
            "relative_humidity_max": float(
                max(np.max(humidity_before), np.max(d.relative_humidity[d.air]))
            ),
            "evaporation_rate_mean_kg_m2_s": float(np.sum(evap_rate) / surface_count),
            "precipitation_rate_kg_m2_s": forcing.rain_mm_h / 3600.0,
            "runoff_rate_mean_kg_m2_s": runoff_kg / surface_area / dt,
            "solar_w_m2": forcing.solar_w_m2,
            "initial_surface_storage_kg": initial_storage_kg,
            "precipitation_input_kg": precipitation_kg,
            "bare_evaporation_kg": bare_evaporation_kg,
            "vegetation_transpiration_external_supply_kg": vegetation_evaporation_kg,
            "total_evaporation_kg": total_evaporation_kg,
            "bucket_overflow_runoff_kg": runoff_kg,
            "final_surface_storage_kg": final_storage_kg,
            "explicit_bucket_residual_kg": explicit_residual_kg,
            "augmented_water_residual_kg": augmented_residual_kg,
            "precipitation_input_mean_kg_m2": precipitation_kg / surface_area,
            "bare_evaporation_mean_kg_m2": bare_evaporation_kg / surface_area,
            "vegetation_transpiration_external_supply_mean_kg_m2": (
                vegetation_evaporation_kg / surface_area
            ),
            "total_evaporation_mean_kg_m2": total_evaporation_kg / surface_area,
            "bucket_overflow_runoff_mean_kg_m2": runoff_kg / surface_area,
            **energy_terms_j,
            "surface_storage_change_j": storage_change_j,
            "surface_energy_residual_j": energy_residual_j,
        }
        for name, value in energy_terms_j.items():
            diagnostic[name.replace("_j", "_mean_j_m2")] = value / surface_area
        diagnostic["surface_storage_change_mean_j_m2"] = storage_change_j / surface_area
        diagnostic["surface_energy_residual_mean_j_m2"] = energy_residual_j / surface_area
        self._assert_finite_nested(diagnostic, "internal diagnostic")
        return evap_rate, diagnostic

    def _water_budget(self) -> dict[str, Any]:
        step_fields = (
            "external_step",
            "internal_step",
            "start_seconds",
            "end_seconds",
            "duration_seconds",
            "initial_surface_storage_kg",
            "precipitation_input_kg",
            "bare_evaporation_kg",
            "vegetation_transpiration_external_supply_kg",
            "total_evaporation_kg",
            "bucket_overflow_runoff_kg",
            "final_surface_storage_kg",
            "explicit_bucket_residual_kg",
            "augmented_water_residual_kg",
        )
        steps = [{name: step[name] for name in step_fields} for step in self.internal_diagnostics]
        sum_fields = (
            "precipitation_input_kg",
            "bare_evaporation_kg",
            "vegetation_transpiration_external_supply_kg",
            "total_evaporation_kg",
            "bucket_overflow_runoff_kg",
        )
        totals = {name: float(sum(step[name] for step in steps)) for name in sum_fields}
        final_storage = float(
            np.sum(self.domain.surface_water_kg_m2[self.domain.surface])
            * self.surface_cell_area_m2
        )
        explicit_residual = (
            self.initial_surface_storage_kg
            + totals["precipitation_input_kg"]
            - totals["bare_evaporation_kg"]
            - totals["bucket_overflow_runoff_kg"]
            - final_storage
        )
        augmented_residual = (
            self.initial_surface_storage_kg
            + totals["precipitation_input_kg"]
            + totals["vegetation_transpiration_external_supply_kg"]
            - totals["total_evaporation_kg"]
            - totals["bucket_overflow_runoff_kg"]
            - final_storage
        )
        summary_kg = {
            "initial_explicit_surface_storage_kg": self.initial_surface_storage_kg,
            **totals,
            "final_explicit_surface_storage_kg": final_storage,
            "explicit_bucket_residual_kg": explicit_residual,
            "augmented_water_residual_kg": augmented_residual,
            "max_abs_step_residual_kg": max(
                (abs(float(step["explicit_bucket_residual_kg"])) for step in steps),
                default=0.0,
            ),
        }
        mean = {name.replace("_kg", "_mean_kg_m2"): value / self.surface_area_m2 for name, value in summary_kg.items()}
        return {
            "scope": (
                "Global explicit surface-water bucket. Vegetation transpiration is an "
                "external implicit supply and is not withdrawn from explicit storage."
            ),
            "equations": {
                "explicit_bucket": "S_final = S_initial + P - E_bare - runoff - residual",
                "augmented": (
                    "S_final = S_initial + P + vegetation_external_supply "
                    "- (E_bare + E_vegetation) - runoff - residual"
                ),
            },
            "precipitation_conversion": "1 mm liquid water is treated as 1 kg m-2",
            "units": {"totals": "kg", "surface_means": "kg m-2", "time": "s"},
            "surface_area_m2": self.surface_area_m2,
            "summary_total_kg": summary_kg,
            "summary_surface_mean_kg_m2": mean,
            "steps": steps,
        }

    def _surface_energy_budget(self) -> dict[str, Any]:
        energy_fields = (
            "solar_gain_j",
            "background_relaxation_j",
            "air_surface_exchange_j",
            "latent_cooling_j",
            "rain_exchange_j",
            "surface_storage_change_j",
            "surface_energy_residual_j",
        )
        common = ("external_step", "internal_step", "start_seconds", "end_seconds", "duration_seconds")
        steps = [
            {name: step[name] for name in common + energy_fields}
            for step in self.internal_diagnostics
        ]
        cumulative = {name: float(sum(step[name] for step in steps)) for name in energy_fields}
        direct_storage_change_j = float(
            np.sum(
                self.domain.surface_temperature_c[self.domain.surface]
                - self.initial_surface_temperature_c
            )
            * self.config.physics.surface_heat_capacity_j_m2_k
            * self.surface_cell_area_m2
        )
        cumulative["surface_storage_change_j"] = direct_storage_change_j
        cumulative["surface_energy_residual_j"] = direct_storage_change_j - sum(
            cumulative[name]
            for name in (
                "solar_gain_j",
                "background_relaxation_j",
                "air_surface_exchange_j",
                "latent_cooling_j",
                "rain_exchange_j",
            )
        )
        duration = sum(float(step["duration_seconds"]) for step in steps)
        surface_mean = {
            name.replace("_j", "_mean_j_m2"): value / self.surface_area_m2
            for name, value in cumulative.items()
        }
        time_mean_flux = {
            name.replace("_j", "_time_mean_w_m2"): value / self.surface_area_m2 / duration
            for name, value in cumulative.items()
        }
        return {
            "scope": (
                "Closure of the simplified surface-temperature update only; excludes "
                "atmospheric transport, full radiation, soil, building, and total-domain energy."
            ),
            "storage_change_method": (
                "Summary storage change is computed directly from final minus initial surface "
                "temperature; per-step storage changes are computed from each actual update."
            ),
            "sign_convention": "positive terms add energy to the represented surface store",
            "units": {
                "cumulative": "J",
                "surface_means": "J m-2",
                "time_mean_fluxes": "W m-2",
                "time": "s",
            },
            "surface_area_m2": self.surface_area_m2,
            "duration_seconds": duration,
            "cumulative_total_j": cumulative,
            "cumulative_surface_mean_j_m2": surface_mean,
            "time_mean_flux_w_m2": time_mean_flux,
            "max_abs_step_residual_j": max(
                (abs(float(step["surface_energy_residual_j"])) for step in steps), default=0.0
            ),
            "steps": steps,
        }

    def _metric(self, step: int, forcing: Forcing, evap_rate: np.ndarray) -> dict[str, float | int]:
        d = self.domain
        air_values = d.air_temperature_c[d.air]
        surface_values = d.surface_temperature_c[d.surface]
        surface_count = max(1, int(np.count_nonzero(d.surface)))
        metric: dict[str, float | int] = {
            "step": step,
            "elapsed_seconds": self.elapsed_seconds,
            "air_temperature_mean_c": float(np.mean(air_values)),
            "air_temperature_min_c": float(np.min(air_values)),
            "air_temperature_max_c": float(np.max(air_values)),
            "surface_temperature_mean_c": float(np.mean(surface_values)),
            "relative_humidity_mean": float(np.mean(d.relative_humidity[d.air])),
            "evaporation_rate_mean_kg_m2_s": float(np.sum(evap_rate) / surface_count),
            "cumulative_evaporation_mean_kg_m2": float(
                np.sum(self.cumulative_evaporation) / surface_count
            ),
            "cloud_fraction": forcing.cloud_fraction,
            "rain_mm_h": forcing.rain_mm_h,
            "solar_w_m2": forcing.solar_w_m2,
        }
        self._assert_finite_metric(metric, f"external step {step}")
        return metric

    @staticmethod
    def _check_deadline(deadline_monotonic: float | None, context: str) -> None:
        if deadline_monotonic is not None and time.monotonic() >= deadline_monotonic:
            raise TimeoutError(f"cooperative wall-clock deadline exceeded at {context}")

    def run(self, deadline_monotonic: float | None = None) -> SimulationResult:
        metrics: list[dict[str, float | int]] = []
        internal_count = int(self.stability["internal_substeps"])
        dt = float(self.stability["internal_step_seconds"])
        self._assert_finite_state("initial state")
        initial_forcing = forcing_at(self.config, 0.0)
        self._assert_finite_forcing(initial_forcing, "initial state")
        initial_evaporation = self._evaporation_rate(initial_forcing)
        self._assert_finite_state("initial diagnostics", initial_evaporation)
        metrics.append(self._metric(0, initial_forcing, initial_evaporation))
        for external_step in range(1, self.config.time.steps + 1):
            last_evap = np.zeros_like(self.domain.surface_water_kg_m2)
            for internal_step in range(1, internal_count + 1):
                context = f"external step {external_step}, internal step {internal_step}"
                self._check_deadline(deadline_monotonic, context)
                global_internal_index = (external_step - 1) * internal_count + internal_step - 1
                self.elapsed_seconds = global_internal_index * dt
                forcing = forcing_at(self.config, self.elapsed_seconds + 0.5 * dt)
                self._assert_finite_forcing(forcing, context)
                last_evap, diagnostic = self._internal_step(
                    dt, forcing, external_step, internal_step
                )
                self.internal_diagnostics.append(diagnostic)
                self.elapsed_seconds = (global_internal_index + 1) * dt
                self._assert_finite_state(context, last_evap)
                self._check_deadline(deadline_monotonic, f"{context} completion")
            # Preserve exact user-facing external clock boundaries.
            self.elapsed_seconds = external_step * self.config.time.step_seconds
            endpoint_forcing = forcing_at(self.config, self.elapsed_seconds)
            self._assert_finite_forcing(endpoint_forcing, f"external step {external_step} endpoint")
            metrics.append(self._metric(external_step, endpoint_forcing, last_evap))
        self._assert_finite_state("completed simulation")
        for index, metric in enumerate(metrics):
            self._assert_finite_metric(metric, f"completed metrics row {index}")
        water_budget = self._water_budget()
        energy_budget = self._surface_energy_budget()
        aggregates = aggregate_internal_steps(self.internal_diagnostics)
        self._assert_finite_nested(water_budget, "completed water budget")
        self._assert_finite_nested(energy_budget, "completed surface energy budget")
        self._assert_finite_nested(aggregates, "completed aggregate products")
        return SimulationResult(
            metrics,
            self.stability,
            self.cumulative_evaporation.copy(),
            water_budget,
            energy_budget,
            aggregates,
        )

    def state_arrays(self) -> dict[str, np.ndarray]:
        d = self.domain
        return {
            "air_temperature_c": d.air_temperature_c,
            "surface_temperature_c": d.surface_temperature_c,
            "relative_humidity": d.relative_humidity,
            "surface_water_kg_m2": d.surface_water_kg_m2,
            "cumulative_evaporation_kg_m2": self.cumulative_evaporation,
            "solid_mask": d.solid,
            "surface_mask": d.surface,
        }
