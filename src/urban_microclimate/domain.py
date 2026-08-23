"""Synthetic DEM/building/weather inputs for a voxelized urban domain."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib

import numpy as np

from .config import SimulationConfig


@dataclass
class Domain:
    dem_m: np.ndarray
    building_height_m: np.ndarray
    solid: np.ndarray
    air: np.ndarray
    surface: np.ndarray
    vegetation_fraction: np.ndarray
    air_temperature_c: np.ndarray
    surface_temperature_c: np.ndarray
    relative_humidity: np.ndarray
    surface_water_kg_m2: np.ndarray
    wind_m_s: np.ndarray

    def arrays_for_hash(self) -> dict[str, np.ndarray]:
        return {
            "dem_m": self.dem_m,
            "building_height_m": self.building_height_m,
            "solid": self.solid,
            "vegetation_fraction": self.vegetation_fraction,
            "air_temperature_c": self.air_temperature_c,
            "surface_temperature_c": self.surface_temperature_c,
            "relative_humidity": self.relative_humidity,
            "surface_water_kg_m2": self.surface_water_kg_m2,
            "wind_m_s": self.wind_m_s,
        }


def hash_arrays(arrays: dict[str, np.ndarray]) -> tuple[str, dict[str, str]]:
    overall = hashlib.sha256()
    per_array: dict[str, str] = {}
    for name in sorted(arrays):
        array = np.ascontiguousarray(arrays[name])
        digest = hashlib.sha256()
        metadata = f"{name}|{array.dtype.str}|{array.shape}".encode()
        digest.update(metadata)
        digest.update(array.tobytes())
        per_array[name] = digest.hexdigest()
        overall.update(metadata)
        overall.update(array.tobytes())
    return overall.hexdigest(), per_array


def generate_synthetic_domain(config: SimulationConfig) -> Domain:
    """Create deterministic, auditable synthetic fields from ``config.seed``."""
    config.validate()
    g, s = config.grid, config.inputs
    rng = np.random.default_rng(config.seed)
    yy, xx = np.meshgrid(
        np.linspace(0.0, 1.0, g.ny), np.linspace(0.0, 1.0, g.nx), indexing="ij"
    )
    dem = s.base_elevation_m + s.dem_amplitude_m * (
        0.50 * np.sin(2 * np.pi * xx) * np.cos(2 * np.pi * yy) + 0.50 * xx
    )
    dem = np.maximum(0.0, dem)

    building = np.zeros((g.ny, g.nx), dtype=float)
    target_cells = int(round(s.building_fraction * g.nx * g.ny))
    attempts = 0
    while np.count_nonzero(building) < target_cells and attempts < g.nx * g.ny * 4:
        attempts += 1
        width = int(rng.integers(1, max(2, g.nx // 6 + 1)))
        depth = int(rng.integers(1, max(2, g.ny // 6 + 1)))
        x0 = int(rng.integers(0, max(1, g.nx - width + 1)))
        y0 = int(rng.integers(0, max(1, g.ny - depth + 1)))
        height = float(rng.uniform(s.building_min_height_m, s.building_max_height_m))
        building[y0 : y0 + depth, x0 : x0 + width] = height

    z_centres = (np.arange(g.nz, dtype=float) + 0.5) * g.dz_m
    obstruction_height = dem + building
    solid = z_centres[:, None, None] <= obstruction_height[None, :, :]
    air = ~solid
    if not np.any(air):
        raise ValueError("synthetic terrain/buildings occupy the complete vertical domain")

    surface = np.zeros_like(air)
    for y in range(g.ny):
        for x in range(g.nx):
            air_levels = np.flatnonzero(air[:, y, x])
            if air_levels.size:
                surface[air_levels[0], y, x] = True

    vegetation_2d = np.where(building > 0, 0.0, s.vegetation_fraction)
    vegetation = np.broadcast_to(vegetation_2d, air.shape).copy()
    lapse = 0.0065 * z_centres[:, None, None]
    urban_offset = 0.8 * (building > 0)[None, :, :]
    air_temperature = s.initial_air_temperature_c - lapse + urban_offset
    air_temperature = np.broadcast_to(air_temperature, air.shape).astype(float).copy()
    air_temperature[solid] = s.initial_air_temperature_c

    surface_temperature = np.full(air.shape, s.initial_surface_temperature_c, dtype=float)
    surface_temperature += 1.5 * np.broadcast_to((building > 0)[None, :, :], air.shape)
    humidity = np.full(air.shape, s.initial_relative_humidity, dtype=float)
    water = np.zeros(air.shape, dtype=float)
    water[surface] = s.initial_surface_water_kg_m2
    # Configuration uses the conventional (x, y, z) vector order while array
    # axes are (z, y, x); store components in array-axis order for transport.
    wind = np.zeros((3,) + air.shape, dtype=float)
    for axis, speed in enumerate((s.wind_m_s[2], s.wind_m_s[1], s.wind_m_s[0])):
        wind[axis, air] = speed

    return Domain(
        dem_m=dem,
        building_height_m=building,
        solid=solid,
        air=air,
        surface=surface,
        vegetation_fraction=vegetation,
        air_temperature_c=air_temperature,
        surface_temperature_c=surface_temperature,
        relative_humidity=humidity,
        surface_water_kg_m2=water,
        wind_m_s=wind,
    )
