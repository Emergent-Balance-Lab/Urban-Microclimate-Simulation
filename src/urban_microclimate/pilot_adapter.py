"""Deterministic offline QC/normalization for the controlled Shipai pilot assets.

This adapter deliberately stops before voxelization or numerical simulation.
It never performs network access and never imputes missing building heights.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
import json
import math
import os
from pathlib import Path
from typing import Any, Iterable

from .artifacts import canonical_json_bytes, sha256_bytes, sha256_file, write_json
from .asset_preflight import preflight_asset_manifest


ADAPTER_STATUS = "QC_COMPLETE_SIMULATION_BLOCKED"
SIMULATION_ELIGIBILITY = "BLOCKED_MISSING_BUILDING_HEIGHTS"
DAILY_PRECIP_TOLERANCE_MM = 0.01
_EXPECTED_ROLES = {"dem", "buildings", "land_cover", "meteorology", "cloud", "precipitation"}
_FORCING_ROLES = ("meteorology", "cloud", "precipitation")
_SUPPORTING_SOURCE_NAMES = (
    "copernicus_glo90_elevation_raw.json",
    "nasa_power_daily_precip_crosscheck_20240601_20240602.json",
    "nasa_power_hourly_raw.json",
    "overture_land_cover_bbox_intersections_raw.geojson",
)


class PilotAdapterError(ValueError):
    """Fail-closed controlled-input or QC error."""


def _load_json(path: Path, label: str) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise PilotAdapterError(f"{label} cannot be parsed: {type(exc).__name__}: {exc}") from exc
    if not isinstance(value, dict):
        raise PilotAdapterError(f"{label} root must be an object")
    _assert_finite_json(value, label)
    return value


def _assert_finite_json(value: Any, location: str) -> None:
    if isinstance(value, dict):
        for key, item in value.items():
            _assert_finite_json(item, f"{location}.{key}")
    elif isinstance(value, list):
        for index, item in enumerate(value):
            _assert_finite_json(item, f"{location}[{index}]")
    elif isinstance(value, (int, float)) and not isinstance(value, bool):
        if not math.isfinite(float(value)):
            raise PilotAdapterError(f"non-finite number at {location}")


def _contained_regular_file(path: Path, root: Path, label: str) -> Path:
    root_resolved = root.resolve()
    if ".." in path.parts:
        raise PilotAdapterError(f"{label} must not contain parent traversal")
    lexical = Path(os.path.abspath(path))
    try:
        lexical_relative = lexical.relative_to(root_resolved)
    except ValueError as exc:
        raise PilotAdapterError(f"{label} lexical path escapes project root") from exc
    cursor = root_resolved
    for part in lexical_relative.parts:
        cursor = cursor / part
        if cursor.is_symlink():
            raise PilotAdapterError(f"{label} path contains a symbolic link")
    try:
        resolved = lexical.resolve(strict=True)
    except FileNotFoundError as exc:
        raise PilotAdapterError(f"{label} does not exist") from exc
    if root_resolved not in resolved.parents:
        raise PilotAdapterError(f"{label} escapes project root")
    if not resolved.is_file():
        raise PilotAdapterError(f"{label} is not a regular file")
    return resolved


def _project_relative(path: Path, project_root: Path) -> str:
    return path.resolve().relative_to(project_root.resolve()).as_posix()


def _utc_timestamp(value: Any, label: str) -> tuple[datetime, str]:
    if not isinstance(value, str):
        raise PilotAdapterError(f"{label} must be an ISO timestamp string")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise PilotAdapterError(f"{label} is not a valid ISO timestamp") from exc
    if parsed.tzinfo is None or parsed.utcoffset() != timedelta(0):
        raise PilotAdapterError(f"{label} must be UTC")
    normalized = parsed.astimezone(timezone.utc)
    return normalized, normalized.strftime("%Y-%m-%dT%H:%M:%SZ")


def _number(record: dict[str, Any], name: str, label: str) -> float:
    value = record.get(name)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise PilotAdapterError(f"{label}.{name} must be numeric")
    result = float(value)
    if not math.isfinite(result):
        raise PilotAdapterError(f"{label}.{name} must be finite")
    return result


def _load_role_assets(
    manifest: dict[str, Any], manifest_dir: Path, project_root: Path
) -> tuple[dict[str, dict[str, Any]], dict[str, Path]]:
    assets = manifest.get("assets")
    if not isinstance(assets, list):
        raise PilotAdapterError("manifest assets must be a list")
    by_role: dict[str, dict[str, Any]] = {}
    paths: dict[str, Path] = {}
    for asset in assets:
        if not isinstance(asset, dict):
            raise PilotAdapterError("manifest asset must be an object")
        role = asset.get("role")
        if role in by_role:
            raise PilotAdapterError(f"manifest has duplicate role {role!r}")
        if role not in _EXPECTED_ROLES:
            raise PilotAdapterError(f"manifest has unsupported role {role!r}")
        local_path = asset.get("local_path")
        if not isinstance(local_path, str):
            raise PilotAdapterError(f"asset role {role} has no local_path")
        relative = Path(local_path)
        if (
            not local_path
            or "\\" in local_path
            or relative.is_absolute()
            or ".." in relative.parts
            or relative.as_posix() != local_path
        ):
            raise PilotAdapterError(f"asset role {role} has unsafe local_path")
        path = _contained_regular_file(manifest_dir / relative, project_root, f"{role} asset")
        by_role[role] = asset
        paths[role] = path
    if set(by_role) != _EXPECTED_ROLES:
        raise PilotAdapterError(
            f"manifest roles mismatch: expected {sorted(_EXPECTED_ROLES)}, got {sorted(by_role)}"
        )
    return by_role, paths


def _forcing_observations(path: Path, role: str) -> tuple[dict[str, Any], dict[datetime, dict[str, Any]]]:
    data = _load_json(path, f"{role} asset")
    if data.get("asset_role") != role:
        raise PilotAdapterError(f"{role} asset_role metadata mismatch")
    if data.get("time_standard") != "UTC":
        raise PilotAdapterError(f"{role} time_standard must be UTC")
    if data.get("preflight_only") is not True:
        raise PilotAdapterError(f"{role} must remain preflight_only")
    observations = data.get("observations")
    if not isinstance(observations, list) or len(observations) != 48:
        raise PilotAdapterError(f"{role} must contain exactly 48 observations")
    if data.get("observation_count") != len(observations):
        raise PilotAdapterError(f"{role} observation_count mismatch")
    indexed: dict[datetime, dict[str, Any]] = {}
    fill_value = data.get("fill_value")
    if isinstance(fill_value, bool) or not isinstance(fill_value, (int, float)):
        raise PilotAdapterError(f"{role} fill_value metadata must be numeric")
    fill = float(fill_value)
    for index, record in enumerate(observations):
        if not isinstance(record, dict):
            raise PilotAdapterError(f"{role} observation {index} is not an object")
        timestamp, _ = _utc_timestamp(record.get("time_utc"), f"{role}[{index}].time_utc")
        if timestamp in indexed:
            raise PilotAdapterError(f"{role} has duplicate timestamp {timestamp.isoformat()}")
        for name, value in record.items():
            if name != "time_utc" and isinstance(value, (int, float)) and not isinstance(value, bool):
                if float(value) == fill:
                    raise PilotAdapterError(f"{role} observation {index}.{name} equals fill value")
        indexed[timestamp] = record
    ordered = sorted(indexed)
    for index in range(1, len(ordered)):
        if ordered[index] - ordered[index - 1] != timedelta(hours=1):
            raise PilotAdapterError(f"{role} timestamps are not consecutive hourly UTC")
    return data, indexed


def _validate_forcing_units(
    meteorology: dict[str, Any], cloud: dict[str, Any], precipitation: dict[str, Any]
) -> None:
    expected = {
        "meteorology": {"T2M": "C", "RH2M": "%", "WS10M": "m/s", "WD10M": "Degrees"},
        "cloud": {"CLOUD_AMT": "%", "ALLSKY_SFC_SW_DWN": "W m-2"},
        "precipitation": {"PRECTOTCORR": "mm/day"},
    }
    for role, data in (
        ("meteorology", meteorology),
        ("cloud", cloud),
        ("precipitation", precipitation),
    ):
        variables = data.get("variables")
        if not isinstance(variables, dict):
            raise PilotAdapterError(f"{role} variables metadata is missing")
        for name, unit in expected[role].items():
            metadata = variables.get(name)
            if not isinstance(metadata, dict) or metadata.get("units") != unit:
                raise PilotAdapterError(f"{role} {name} unit must be exactly {unit!r}")


def _daily_precip_crosscheck(
    precipitation_records: dict[datetime, dict[str, Any]],
    daily_source: dict[str, Any],
) -> tuple[list[dict[str, Any]], dict[str, float]]:
    header = daily_source.get("header")
    parameters = daily_source.get("parameters")
    if not isinstance(header, dict) or header.get("time_standard") != "UTC":
        raise PilotAdapterError("daily precipitation source must declare UTC")
    if (
        not isinstance(parameters, dict)
        or not isinstance(parameters.get("PRECTOTCORR"), dict)
        or parameters["PRECTOTCORR"].get("units") != "mm/day"
    ):
        raise PilotAdapterError("daily PRECTOTCORR metadata must declare mm/day")
    try:
        daily_values = daily_source["properties"]["parameter"]["PRECTOTCORR"]
    except (KeyError, TypeError) as exc:
        raise PilotAdapterError("daily PRECTOTCORR values are missing") from exc
    if not isinstance(daily_values, dict):
        raise PilotAdapterError("daily PRECTOTCORR values must be an object")

    hourly_depth_by_day: dict[str, float] = defaultdict(float)
    hourly_source_sum_by_day: dict[str, float] = defaultdict(float)
    hourly_count_by_day: Counter[str] = Counter()
    hourly_depth: dict[str, float] = {}
    for timestamp in sorted(precipitation_records):
        record = precipitation_records[timestamp]
        rate = _number(record, "PRECTOTCORR", "precipitation observation")
        if rate < 0:
            raise PilotAdapterError("PRECTOTCORR cannot be negative")
        depth = rate / 24.0
        day = timestamp.strftime("%Y%m%d")
        hourly_depth_by_day[day] += depth
        hourly_source_sum_by_day[day] += rate
        hourly_count_by_day[day] += 1
        hourly_depth[timestamp.strftime("%Y-%m-%dT%H:%M:%SZ")] = depth

    if set(hourly_depth_by_day) != set(daily_values):
        raise PilotAdapterError("hourly and daily precipitation dates do not match")
    checks: list[dict[str, Any]] = []
    for day in sorted(hourly_depth_by_day):
        if hourly_count_by_day[day] != 24:
            raise PilotAdapterError(f"precipitation day {day} does not contain 24 hourly values")
        daily_value = daily_values[day]
        if isinstance(daily_value, bool) or not isinstance(daily_value, (int, float)):
            raise PilotAdapterError(f"daily precipitation {day} is not numeric")
        reference = float(daily_value)
        if not math.isfinite(reference) or reference < 0:
            raise PilotAdapterError(f"daily precipitation {day} must be finite and nonnegative")
        derived = hourly_depth_by_day[day]
        residual = derived - reference
        passed = abs(residual) <= DAILY_PRECIP_TOLERANCE_MM
        checks.append(
            {
                "utc_date": f"{day[:4]}-{day[4:6]}-{day[6:8]}",
                "hourly_record_count": 24,
                "hourly_source_sum_mm_per_day": hourly_source_sum_by_day[day],
                "converted_hourly_depth_sum_mm": derived,
                "daily_api_depth_mm": reference,
                "residual_mm": residual,
                "absolute_residual_mm": abs(residual),
                "pass": passed,
            }
        )
        if not passed:
            raise PilotAdapterError(
                f"hourly/daily precipitation mismatch on {day}: residual {residual} mm"
            )
    return checks, hourly_depth


def _normalise_forcing(
    meteorology: dict[datetime, dict[str, Any]],
    cloud: dict[datetime, dict[str, Any]],
    precipitation: dict[datetime, dict[str, Any]],
    hourly_precip_depth: dict[str, float],
) -> list[dict[str, Any]]:
    if set(meteorology) != set(cloud) or set(meteorology) != set(precipitation):
        raise PilotAdapterError("forcing sources do not have identical UTC timestamps")
    records: list[dict[str, Any]] = []
    for timestamp in sorted(meteorology):
        met = meteorology[timestamp]
        cld = cloud[timestamp]
        rain = precipitation[timestamp]
        temperature_c = _number(met, "T2M", "meteorology")
        rh_percent = _number(met, "RH2M", "meteorology")
        wind_speed = _number(met, "WS10M", "meteorology")
        direction_from = _number(met, "WD10M", "meteorology")
        cloud_percent = _number(cld, "CLOUD_AMT", "cloud")
        shortwave = _number(cld, "ALLSKY_SFC_SW_DWN", "cloud")
        precipitation_rate = _number(rain, "PRECTOTCORR", "precipitation")
        if temperature_c <= -273.15:
            raise PilotAdapterError("T2M must convert to a positive Kelvin value")
        if not 0.0 <= rh_percent <= 100.0:
            raise PilotAdapterError("RH2M must be in [0,100] percent")
        if wind_speed < 0.0:
            raise PilotAdapterError("WS10M must be nonnegative")
        if not 0.0 <= direction_from < 360.0:
            raise PilotAdapterError("WD10M direction-from must be in [0,360) degrees")
        if not 0.0 <= cloud_percent <= 100.0:
            raise PilotAdapterError("CLOUD_AMT must be in [0,100] percent")
        if shortwave < 0.0 or precipitation_rate < 0.0:
            raise PilotAdapterError("shortwave and precipitation must be nonnegative")
        theta = math.radians(direction_from)
        u_east = -wind_speed * math.sin(theta)
        v_north = -wind_speed * math.cos(theta)
        time_utc = timestamp.strftime("%Y-%m-%dT%H:%M:%SZ")
        records.append(
            {
                "time_utc": time_utc,
                "air_temperature_K": temperature_c + 273.15,
                "relative_humidity_fraction": rh_percent / 100.0,
                "wind_speed_m_s": wind_speed,
                "wind_direction_from_deg": direction_from,
                "wind_u_east_m_s": 0.0 if abs(u_east) < 1.0e-15 else u_east,
                "wind_v_north_m_s": 0.0 if abs(v_north) < 1.0e-15 else v_north,
                "cloud_fraction": cloud_percent / 100.0,
                "surface_shortwave_w_m2": shortwave,
                "precipitation_depth_mm": hourly_precip_depth[time_utc],
                "source_values": {
                    "T2M_C": temperature_c,
                    "RH2M_percent": rh_percent,
                    "WS10M_m_s": wind_speed,
                    "WD10M_direction_from_deg": direction_from,
                    "CLOUD_AMT_percent": cloud_percent,
                    "ALLSKY_SFC_SW_DWN_W_m2": shortwave,
                    "PRECTOTCORR_mm_per_day": precipitation_rate,
                },
            }
        )
    return records


def _coordinate_pairs(value: Any) -> Iterable[tuple[float, float]]:
    if (
        isinstance(value, list)
        and len(value) >= 2
        and all(isinstance(item, (int, float)) and not isinstance(item, bool) for item in value[:2])
    ):
        yield float(value[0]), float(value[1])
    elif isinstance(value, list):
        for item in value:
            yield from _coordinate_pairs(item)


def _geojson_qc(
    data: dict[str, Any], expected_count: int, bbox: dict[str, float], *, require_within_bbox: bool
) -> dict[str, Any]:
    if data.get("type") != "FeatureCollection":
        raise PilotAdapterError("GeoJSON root must be FeatureCollection")
    features = data.get("features")
    if not isinstance(features, list) or len(features) != expected_count:
        raise PilotAdapterError("GeoJSON feature count mismatch")
    ids: set[str] = set()
    geometry_types: Counter[str] = Counter()
    vertex_count = 0
    out_of_bbox = 0
    geometry_hashes: Counter[str] = Counter()
    for index, feature in enumerate(features):
        if not isinstance(feature, dict) or feature.get("type") != "Feature":
            raise PilotAdapterError(f"GeoJSON feature {index} is invalid")
        feature_id = feature.get("id")
        if not isinstance(feature_id, str) or not feature_id or feature_id in ids:
            raise PilotAdapterError(f"GeoJSON feature {index} has missing/duplicate id")
        ids.add(feature_id)
        geometry = feature.get("geometry")
        if not isinstance(geometry, dict) or geometry.get("type") not in {"Polygon", "MultiPolygon"}:
            raise PilotAdapterError(f"GeoJSON feature {index} geometry must be Polygon/MultiPolygon")
        geometry_types[str(geometry["type"])] += 1
        coordinates = geometry.get("coordinates")
        pairs = list(_coordinate_pairs(coordinates))
        if not pairs or any(not math.isfinite(x) or not math.isfinite(y) for x, y in pairs):
            raise PilotAdapterError(f"GeoJSON feature {index} has invalid coordinates")
        vertex_count += len(pairs)
        for x, y in pairs:
            if not (bbox["west"] <= x <= bbox["east"] and bbox["south"] <= y <= bbox["north"]):
                out_of_bbox += 1
        geometry_hashes[sha256_bytes(canonical_json_bytes(geometry))] += 1
    if require_within_bbox and out_of_bbox:
        raise PilotAdapterError(f"GeoJSON has {out_of_bbox} coordinates outside pilot bbox")
    return {
        "feature_count": len(features),
        "unique_id_count": len(ids),
        "geometry_types": dict(sorted(geometry_types.items())),
        "vertex_count": vertex_count,
        "coordinates_outside_pilot_bbox": out_of_bbox,
        "duplicate_geometry_groups": sum(1 for count in geometry_hashes.values() if count > 1),
    }


def _spatial_qc(
    dem_path: Path,
    buildings_path: Path,
    land_cover_path: Path,
    manifest: dict[str, Any],
) -> dict[str, Any]:
    bbox = manifest.get("area_of_interest", {}).get("bbox_wgs84")
    if not isinstance(bbox, dict) or set(bbox) != {"west", "south", "east", "north"}:
        raise PilotAdapterError("manifest pilot bbox is invalid")
    bbox_float: dict[str, float] = {}
    for name, value in bbox.items():
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise PilotAdapterError(f"manifest pilot bbox {name} must be numeric")
        number = float(value)
        if not math.isfinite(number):
            raise PilotAdapterError(f"manifest pilot bbox {name} must be finite")
        bbox_float[name] = number
    if not (
        -180.0 <= bbox_float["west"] < bbox_float["east"] <= 180.0
        and -90.0 <= bbox_float["south"] < bbox_float["north"] <= 90.0
    ):
        raise PilotAdapterError("manifest pilot bbox bounds/order are invalid")

    dem = _load_json(dem_path, "DEM")
    samples = dem.get("samples")
    shape = dem.get("grid_shape")
    if shape != [7, 7] or not isinstance(samples, list) or len(samples) != 49:
        raise PilotAdapterError("DEM must be the declared 7x7/49-sample grid")
    grid_cells: set[tuple[int, int]] = set()
    elevations: list[float] = []
    for index, sample in enumerate(samples):
        if not isinstance(sample, dict):
            raise PilotAdapterError(f"DEM sample {index} is invalid")
        row = sample.get("row")
        column = sample.get("column")
        if (
            isinstance(row, bool)
            or not isinstance(row, int)
            or isinstance(column, bool)
            or not isinstance(column, int)
            or not 0 <= row < 7
            or not 0 <= column < 7
        ):
            raise PilotAdapterError(f"DEM sample {index} has invalid row/column")
        grid_cells.add((row, column))
        elevation = _number(sample, "elevation_m", f"DEM sample {index}")
        longitude = _number(sample, "longitude", f"DEM sample {index}")
        latitude = _number(sample, "latitude", f"DEM sample {index}")
        if not (
            bbox_float["west"] <= longitude <= bbox_float["east"]
            and bbox_float["south"] <= latitude <= bbox_float["north"]
        ):
            raise PilotAdapterError(f"DEM sample {index} is outside pilot bbox")
        elevations.append(elevation)
    if len(grid_cells) != 49:
        raise PilotAdapterError("DEM row/column cells are not unique and complete")

    buildings = _load_json(buildings_path, "buildings")
    building_geo = _geojson_qc(buildings, 65, bbox_float, require_within_bbox=False)
    building_features = buildings["features"]
    heights = [feature.get("properties", {}).get("height_m") for feature in building_features]
    floors = [feature.get("properties", {}).get("num_floors") for feature in building_features]
    height_non_null = sum(value is not None for value in heights)
    floor_non_null = sum(value is not None for value in floors)
    for value in heights:
        if value is not None and (
            isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(float(value)) or value <= 0
        ):
            raise PilotAdapterError("building height values must be finite positive numbers or null")
    for value in floors:
        if value is not None and (
            isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(float(value)) or value <= 0
        ):
            raise PilotAdapterError("building floor values must be finite positive numbers or null")
    if height_non_null != 0 or floor_non_null != 2:
        raise PilotAdapterError(
            f"controlled building completeness drifted: height {height_non_null}/65, floors {floor_non_null}/65"
        )

    land_cover = _load_json(land_cover_path, "land cover")
    land_geo = _geojson_qc(land_cover, 2, bbox_float, require_within_bbox=True)
    subtypes = Counter(
        str(feature.get("properties", {}).get("subtype")) for feature in land_cover["features"]
    )
    return {
        "dem": {
            "status": "PASS_WITH_RESOLUTION_LIMITATION",
            "sample_count": 49,
            "grid_shape": [7, 7],
            "elevation_min_m": min(elevations),
            "elevation_max_m": max(elevations),
            "native_resolution_m": dem.get("native_resolution_m"),
            "interpretation": "coarse source DSM point samples; not voxel observations",
        },
        "buildings": {
            "status": SIMULATION_ELIGIBILITY,
            **building_geo,
            "height_non_null": height_non_null,
            "height_total": 65,
            "num_floors_non_null": floor_non_null,
            "num_floors_total": 65,
            "imputation_performed": False,
        },
        "land_cover": {
            "status": "PASS_WITH_SEMANTIC_LIMITATION",
            **land_geo,
            "subtype_counts": dict(sorted(subtypes.items())),
            "rasterization_performed": False,
            "interpretation": "broad overlapping source polygons; not calibrated voxel materials",
        },
    }


def _supporting_sources(manifest_dir: Path, project_root: Path) -> dict[str, Path]:
    source_dir = manifest_dir / "source"
    result = {}
    for name in _SUPPORTING_SOURCE_NAMES:
        path = _contained_regular_file(source_dir / name, project_root, f"supporting source {name}")
        result[name] = path
    return result


def adapt_shipai_pilot(manifest_path: Path, project_root: Path) -> dict[str, Any]:
    """Return deterministic normalized/QC objects without executing the model."""
    root = project_root.resolve()
    manifest_candidate = manifest_path if manifest_path.is_absolute() else root / manifest_path
    manifest_resolved = _contained_regular_file(manifest_candidate, root, "pilot manifest")
    manifest = _load_json(manifest_resolved, "pilot manifest")
    if manifest.get("manifest_id") != "shipai-pilot-local-assets-20260812":
        raise PilotAdapterError("unsupported pilot manifest_id")
    if manifest.get("execution_eligibility") != "preflight_only":
        raise PilotAdapterError("pilot manifest must remain preflight_only")
    preflight = preflight_asset_manifest(manifest_resolved)
    if preflight.get("outcome") != "PASSED":
        raise PilotAdapterError(f"asset preflight failed: {preflight.get('errors')}")
    manifest_dir = manifest_resolved.parent
    assets, asset_paths = _load_role_assets(manifest, manifest_dir, root)
    supporting = _supporting_sources(manifest_dir, root)

    hourly_raw_hash = sha256_file(supporting["nasa_power_hourly_raw.json"])
    for role in _FORCING_ROLES:
        source = _load_json(asset_paths[role], f"{role} asset source hash")
        if source.get("source_raw_sha256") != hourly_raw_hash:
            raise PilotAdapterError(f"{role} source_raw_sha256 mismatch")
    dem_source_hash = sha256_file(supporting["copernicus_glo90_elevation_raw.json"])
    dem_source = _load_json(asset_paths["dem"], "DEM source hash")
    if dem_source.get("source_asset_sha256") != dem_source_hash:
        raise PilotAdapterError("DEM source_asset_sha256 mismatch")
    land_source_hash = sha256_file(supporting["overture_land_cover_bbox_intersections_raw.geojson"])
    land_source = _load_json(asset_paths["land_cover"], "land-cover source hash")
    if land_source.get("provenance", {}).get("source_asset_sha256") != land_source_hash:
        raise PilotAdapterError("land-cover source_asset_sha256 mismatch")

    met_data, met_records = _forcing_observations(asset_paths["meteorology"], "meteorology")
    cloud_data, cloud_records = _forcing_observations(asset_paths["cloud"], "cloud")
    rain_data, rain_records = _forcing_observations(asset_paths["precipitation"], "precipitation")
    _validate_forcing_units(met_data, cloud_data, rain_data)
    daily_path = supporting["nasa_power_daily_precip_crosscheck_20240601_20240602.json"]
    daily_source = _load_json(daily_path, "daily precipitation crosscheck")
    precipitation_checks, hourly_depth = _daily_precip_crosscheck(rain_records, daily_source)
    forcing_records = _normalise_forcing(
        met_records, cloud_records, rain_records, hourly_depth
    )
    spatial = _spatial_qc(
        asset_paths["dem"], asset_paths["buildings"], asset_paths["land_cover"], manifest
    )

    source_assets = []
    for role in sorted(assets):
        asset = assets[role]
        path = asset_paths[role]
        source_assets.append(
            {
                "asset_id": asset["asset_id"],
                "project_root_relative_path": _project_relative(path, root),
                "sha256": sha256_file(path),
                "bytes": path.stat().st_size,
                "role": role,
                "native_resolution": asset.get("spatial", {}).get("native_resolution"),
            }
        )
    source_assets.append(
        {
            "asset_id": "nasa-power-daily-precipitation-crosscheck-20240601-02",
            "project_root_relative_path": _project_relative(daily_path, root),
            "sha256": sha256_file(daily_path),
            "bytes": daily_path.stat().st_size,
            "role": "precipitation_daily_crosscheck",
            "native_resolution": "NASA POWER/MERRA2 daily point product",
        }
    )
    manifest_hash = sha256_file(manifest_resolved)
    bundle_id = f"shipai-pilot-normalized-{manifest_hash[:16]}"
    cross_temporal_check = {
        "timezone": "UTC",
        "grouping": "UTC calendar day",
        "hourly_aggregation": "sum(source_value_mm_per_day / 24)",
        "daily_reference": "NASA POWER Daily API PRECTOTCORR mm/day",
        "residual_definition": "converted_hourly_depth_sum_mm - daily_api_depth_mm",
        "tolerance": {
            "absolute": DAILY_PRECIP_TOLERANCE_MM,
            "unit": "mm/day",
            "comparison": "abs(residual) <= tolerance",
            "basis": "conservative combination of up to 0.005 mm/day hourly-rate rounding after aggregation and up to 0.005 mm/day Daily API rounding",
        },
        "results": precipitation_checks,
        "all_pass": all(item["pass"] for item in precipitation_checks),
    }
    qc_checks = [
        {"check_id": "local_asset_integrity", "status": "PASS", "details": "six local assets passed safe-path, bytes, SHA-256, media, parse, and finite checks"},
        {"check_id": "forcing_48_consecutive_utc_hours", "status": "PASS", "details": "meteorology, cloud, and precipitation share 48 consecutive hourly UTC timestamps"},
        {"check_id": "precipitation_cross_temporal", "status": "PASS", "details": "both UTC days pass the inclusive 0.01 mm/day hourly-to-daily residual tolerance"},
        {"check_id": "dem_spatial_qc", "status": "WARN", "details": "49 finite 7x7 GLO-90 point samples are coarse DSM boundary data, not voxel observations"},
        {"check_id": "land_cover_spatial_qc", "status": "WARN", "details": "two clipped urban polygons have duplicate full-cover geometry and were not rasterized"},
        {"check_id": "building_height_admission", "status": "FAIL_BLOCKING", "details": "0/65 heights and only 2/65 floor counts; no silent imputation is permitted"},
        {"check_id": "offline_no_network", "status": "PASS", "details": "adapter consumed saved bytes only and contains no network code path"},
        {"check_id": "no_model_or_run", "status": "PASS", "details": "numerical model was not invoked and no run directory was created"},
    ]
    limitations = [
        "QC/normalization only; no numerical model, voxelization, interpolation, or run creation occurred.",
        "All 65 building footprints lack height; the two floor-count values are not used to impute height.",
        "POWER point forcing and GLO-90 DSM are regional/coarse boundary candidates, not street or voxel observations.",
        "Land-cover polygons are broad and overlapping; no material/vegetation parameter calibration or rasterization occurred.",
        "GeoJSON valid_geometry_count denotes basic nonempty Polygon/MultiPolygon and finite-coordinate checks, not GEOS topology validation.",
        "Daily precipitation agreement validates this deterministic unit conversion for these saved bytes only; it is not rain-gauge validation.",
    ]
    bundle = {
        "schema_version": "0.1.0",
        "bundle_id": bundle_id,
        "adapter_status": ADAPTER_STATUS,
        "simulation_eligibility": SIMULATION_ELIGIBILITY,
        "temporal": {
            "start": forcing_records[0]["time_utc"],
            "end": forcing_records[-1]["time_utc"],
            "timezone": "UTC",
            "interval": "PT1H",
            "record_count": len(forcing_records),
        },
        "source_assets": source_assets,
        "forcing_records": forcing_records,
        "units": {
            "air_temperature_K": "K",
            "relative_humidity_fraction": "1",
            "wind_speed_m_s": "m s-1",
            "wind_direction_from_deg": "degree clockwise from north, direction-from",
            "wind_u_east_m_s": "m s-1, positive eastward",
            "wind_v_north_m_s": "m s-1, positive northward",
            "cloud_fraction": "1",
            "surface_shortwave_w_m2": "W m-2",
            "precipitation_depth_mm": "mm per one-hour interval",
        },
        "transformations": [
            {"output_field": "air_temperature_K", "source_field": "T2M", "source_units": "C", "output_units": "K", "formula": "T_K = T_C + 273.15", "preserve_source_value": True},
            {"output_field": "relative_humidity_fraction", "source_field": "RH2M", "source_units": "%", "output_units": "1", "formula": "RH_fraction = RH_percent / 100", "preserve_source_value": True},
            {"output_field": "wind_u_east_m_s", "source_field": "WD10M+WS10M", "source_units": "degree direction-from and m s-1", "output_units": "m s-1", "formula": "u_east = -wind_speed * sin(direction_from_deg)", "preserve_source_value": True},
            {"output_field": "wind_v_north_m_s", "source_field": "WD10M+WS10M", "source_units": "degree direction-from and m s-1", "output_units": "m s-1", "formula": "v_north = -wind_speed * cos(direction_from_deg)", "preserve_source_value": True},
            {"output_field": "cloud_fraction", "source_field": "CLOUD_AMT", "source_units": "%", "output_units": "1", "formula": "cloud_fraction = CLOUD_AMT_percent / 100", "preserve_source_value": True},
            {"output_field": "precipitation_depth_mm", "source_field": "PRECTOTCORR", "source_units": "mm/day", "output_units": "mm per one-hour interval", "formula": "precipitation_depth_mm = PRECTOTCORR_mm_per_day / 24", "preserve_source_value": True},
        ],
        "precipitation_crosscheck": cross_temporal_check,
        "spatial_support": {
            "forcing_support": "single regional NASA POWER point",
            "dem_native_resolution": "Copernicus GLO-90 approximately 90 m",
            "target_grid_resolution": "not selected or generated by this adapter",
            "interpretation": "BOUNDARY_FORCING_NOT_VOXEL_RESOLUTION_OBSERVATION",
        },
        "building_geometry_gate": {
            "feature_count": 65,
            "height_non_null_count": 0,
            "height_fraction": 0.0,
            "floors_non_null_count": 2,
            "floors_fraction": 2.0 / 65.0,
            "required_for_voxelization": "documented per-building height or approved uncertainty strategy",
            "gate_status": "FAIL_CLOSED",
            "failure_reason": "BUILDING_HEIGHTS_MISSING_65_OF_65",
        },
        "qc_checks": qc_checks,
        "spatial_qc": {
            "dem": {
                "sample_count": 49,
                "finite_count": 49,
                "grid_shape": [7, 7],
                "elevation_min_m": spatial["dem"]["elevation_min_m"],
                "elevation_max_m": spatial["dem"]["elevation_max_m"],
                "native_resolution": "Copernicus GLO-90 approximately 90 m",
                "upsampled_to_voxel_grid": False,
            },
            "buildings": {
                "feature_count": 65,
                "valid_geometry_count": 65,
                "height_non_null_count": 0,
                "floors_non_null_count": 2,
                "silent_height_imputation": False,
            },
            "land_cover": {
                "feature_count": 2,
                "valid_geometry_count": 2,
                "clipped_to_pilot_bbox": True,
                "rasterized_to_voxel_grid": False,
                "subtypes": sorted(spatial["land_cover"]["subtype_counts"]),
            },
        },
        "artifacts": [],
        "limitations": limitations,
    }
    report = {
        "schema_version": "0.1.0",
        "adapter_id": f"shipai-pilot-precip-{manifest_hash[:16]}",
        "adapter_kind": "nasa_power_hourly_precipitation",
        "adapter_status": ADAPTER_STATUS,
        "execution_scope": "OFFLINE_BOUNDED_ADAPTER",
        "source_assets": [
            {
                "source_role": "hourly_raw",
                "project_root_relative_path": _project_relative(supporting["nasa_power_hourly_raw.json"], root),
                "sha256": hourly_raw_hash,
                "bytes": supporting["nasa_power_hourly_raw.json"].stat().st_size,
                "media_type": "application/json",
                "variable": "PRECTOTCORR",
                "reported_units": "mm/day",
                "temporal_resolution": "PT1H",
            },
            {
                "source_role": "hourly_normalized_preflight",
                "project_root_relative_path": _project_relative(asset_paths["precipitation"], root),
                "sha256": sha256_file(asset_paths["precipitation"]),
                "bytes": asset_paths["precipitation"].stat().st_size,
                "media_type": "application/json",
                "variable": "PRECTOTCORR",
                "reported_units": "mm/day",
                "temporal_resolution": "PT1H",
            },
            {
                "source_role": "daily_crosscheck_raw",
                "project_root_relative_path": _project_relative(daily_path, root),
                "sha256": sha256_file(daily_path),
                "bytes": daily_path.stat().st_size,
                "media_type": "application/json",
                "variable": "PRECTOTCORR",
                "reported_units": "mm/day",
                "temporal_resolution": "P1D",
            },
        ],
        "documentation_conflict": {
            "official_documentation_uri": "https://power.larc.nasa.gov/docs/services/api/temporal/hourly/",
            "documented_hourly_units": "mm/hour",
            "response_metadata_units": "mm/day",
            "decision": "PRESERVE_RESPONSE_METADATA_AND_VALIDATE_AS_HOURLY_MEAN_RATE",
        },
        "transformations": [
            {
                "transformation_id": "power_mm_per_day_rate_to_hourly_depth",
                "source_variable": "PRECTOTCORR",
                "source_units": "mm/day",
                "source_value_semantics": "hourly_mean_rate_expressed_as_mm_per_day",
                "formula": "hourly_depth_mm = source_value_mm_per_day / 24",
                "divisor": 24,
                "output_field": "precipitation_depth_mm",
                "output_units": "mm per one-hour interval",
                "output_interval": "PT1H",
                "guardrails": ["reject_fill_value", "reject_negative", "require_24_records_per_utc_day", "preserve_source_value"],
            }
        ],
        "cross_temporal_check": cross_temporal_check,
        "admission": {
            "normalized_forcing_allowed": True,
            "real_simulation_allowed": False,
            "simulation_eligibility": SIMULATION_ELIGIBILITY,
            "reasons": [
                "building height completeness is 0/65 and floor completeness is 2/65",
                "no approved height imputation or uncertainty strategy exists",
            ],
        },
        "limitations": limitations,
    }
    _assert_finite_json(bundle, "normalized bundle")
    _assert_finite_json(report, "QC report")
    return {"normalized_bundle": bundle, "qc_report": report}


def write_adapter_artifacts(result: dict[str, Any], output_dir: Path) -> dict[str, Any]:
    """Write two fixed-name artifacts into an explicit existing non-symlink directory."""
    lexical = Path(os.path.abspath(output_dir))
    cursor = Path(lexical.anchor)
    for part in lexical.parts[1:]:
        cursor = cursor / part
        if cursor.is_symlink():
            raise PilotAdapterError("--output-dir path must not contain symbolic links")
    if not lexical.exists() or not lexical.is_dir():
        raise PilotAdapterError("--output-dir must be an existing non-symlink directory")
    root = lexical.resolve()
    qc_path = root / "pilot_qc_report.json"
    bundle_path = root / "pilot_normalized_bundle.json"
    for path in (qc_path, bundle_path):
        if path.exists() or path.is_symlink():
            raise PilotAdapterError(f"refusing to overwrite output artifact {path.name}")
    report = result["qc_report"]
    bundle = result["normalized_bundle"]
    write_json(qc_path, report)
    bundle["artifacts"] = [
        {
            "artifact_id": "pilot_qc_report",
            "bundle_relative_path": "pilot_qc_report.json",
            "sha256": sha256_file(qc_path),
            "bytes": qc_path.stat().st_size,
            "media_type": "application/json",
        }
    ]
    bundle["limitations"].append(
        "The normalized bundle excludes its own hash to avoid circular self-reference."
    )
    write_json(bundle_path, bundle)
    return {
        "output_dir": str(root),
        "artifacts": [
            {
                "path": "pilot_qc_report.json",
                "sha256": sha256_file(qc_path),
                "bytes": qc_path.stat().st_size,
            },
            {
                "path": "pilot_normalized_bundle.json",
                "sha256": sha256_file(bundle_path),
                "bytes": bundle_path.stat().st_size,
            },
        ],
    }
