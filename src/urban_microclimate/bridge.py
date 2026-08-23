"""Controlled bridge from target RunRequest/Scenario objects to the synthetic MVP."""

from __future__ import annotations

from datetime import datetime, timezone
import json
import math
from pathlib import Path
import re
import time
from typing import Any

from .artifacts import canonical_json_bytes, evidence_entry, sha256_bytes, write_json
from .config import SimulationConfig


BRIDGE_SCOPE = (
    "Only an explicitly bounded_synthetic RunRequest and Scenario may enter the synthetic "
    "MVP. preflight_only and real-data scenarios are never simulated by this bridge."
)
_REQUEST_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{2,127}$")
_SCENARIO_ID = re.compile(r"^[a-z0-9][a-z0-9._-]{2,63}$")


def _check_bounded_request_contract(request: dict[str, Any]) -> None:
    allowed = {
        "schema_version",
        "request_id",
        "scenario_ref",
        "config_ref",
        "execution_eligibility",
        "mode",
        "seed",
        "resource_limits",
        "requested_outputs",
        "approval",
    }
    unknown = set(request) - allowed
    if unknown:
        raise ValueError(f"RunRequest has unknown keys: {sorted(unknown)}")
    if request.get("schema_version") != "0.1.0":
        raise ValueError("RunRequest schema_version must be 0.1.0")
    request_id = request.get("request_id")
    if not isinstance(request_id, str) or not _REQUEST_ID.fullmatch(request_id):
        raise ValueError("RunRequest request_id is invalid")
    approval = request.get("approval")
    if not isinstance(approval, dict) or set(approval) != {"required", "approval_ref"}:
        raise ValueError("RunRequest approval must contain only required and approval_ref")
    if approval.get("required") is not False or approval.get("approval_ref") is not None:
        raise ValueError("bounded synthetic request must not claim or require formal approval")
    limits = request.get("resource_limits")
    if not isinstance(limits, dict):
        raise ValueError("resource_limits must be an object")
    if set(limits) - {"max_wall_seconds", "max_memory_gb", "max_disk_gb", "max_cells", "gpu_count"}:
        raise ValueError("resource_limits contains unknown keys")
    requested = request.get("requested_outputs")
    if (
        not isinstance(requested, list)
        or any(not isinstance(value, str) for value in requested)
        or len(requested) != len(set(requested))
    ):
        raise ValueError("requested_outputs must be a unique JSON list")


def _json_object(path: Path, label: str) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"{label} root must be an object")
    stack: list[tuple[str, Any]] = [(label, value)]
    while stack:
        location, item = stack.pop()
        if isinstance(item, dict):
            stack.extend((f"{location}.{key}", child) for key, child in item.items())
        elif isinstance(item, list):
            stack.extend((f"{location}[{index}]", child) for index, child in enumerate(item))
        elif isinstance(item, (int, float)) and not isinstance(item, bool):
            if not math.isfinite(float(item)):
                raise ValueError(f"non-finite JSON number at {location}")
    return value


def _project_ref(project_root: Path, value: Any, label: str) -> Path:
    if not isinstance(value, str) or not value or "\\" in value:
        raise ValueError(f"{label} must be a non-empty project-root-relative POSIX path")
    relative = Path(value)
    if relative.is_absolute() or ".." in relative.parts or relative.as_posix() != value:
        raise ValueError(f"unsafe {label}: {value!r}")
    candidate = project_root / relative
    cursor = project_root
    for part in relative.parts:
        cursor = cursor / part
        if cursor.is_symlink():
            raise ValueError(f"{label} path must not contain a symbolic link")
    resolved_root = project_root.resolve()
    resolved = candidate.resolve(strict=True)
    if resolved_root not in resolved.parents:
        raise ValueError(f"{label} escapes project root")
    if not resolved.is_file():
        raise ValueError(f"{label} is not a regular file")
    return resolved


def _strict_positive_number(value: Any, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{label} must be a JSON number")
    result = float(value)
    if not math.isfinite(result) or result <= 0:
        raise ValueError(f"{label} must be finite and positive")
    return result


def _strict_positive_int(value: Any, label: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ValueError(f"{label} must be a positive JSON integer")
    return value


def _domain_memory_lower_bound_bytes(config: SimulationConfig) -> int:
    """Count persistent domain/model ndarray payload only, excluding all overhead."""
    cells = config.grid.nx * config.grid.ny * config.grid.nz
    horizontal = config.grid.nx * config.grid.ny
    # 2 horizontal float64 arrays; 3 voxel bool arrays; 8 voxel float64
    # components (5 scalar fields + 3 wind); one model cumulative float64.
    return 2 * horizontal * 8 + 3 * cells + 9 * cells * 8


def _check_scenario_compatibility(
    scenario: dict[str, Any], request: dict[str, Any], config: SimulationConfig
) -> None:
    allowed = {
        "schema_version",
        "scenario_id",
        "description",
        "contract_status",
        "execution_eligibility",
        "domain",
        "time",
        "assets",
        "forcing",
        "outputs",
        "provenance",
    }
    unknown = set(scenario) - allowed
    if unknown:
        raise ValueError(f"bounded synthetic Scenario has unknown keys: {sorted(unknown)}")
    if scenario.get("schema_version") != "0.1.0":
        raise ValueError("Scenario schema_version must be 0.1.0")
    scenario_id = scenario.get("scenario_id")
    if not isinstance(scenario_id, str) or not _SCENARIO_ID.fullmatch(scenario_id):
        raise ValueError("Scenario scenario_id is invalid")
    if scenario.get("contract_status") != "active_bridge_contract":
        raise ValueError("bounded synthetic Scenario must use contract_status=active_bridge_contract")
    assets = scenario.get("assets")
    forcing = scenario.get("forcing")
    if not isinstance(assets, dict) or not isinstance(forcing, dict):
        raise ValueError("bounded synthetic Scenario requires inline synthetic assets and forcing")
    declared_assets = [*assets.values(), *forcing.values()]
    for asset in declared_assets:
        if not isinstance(asset, dict):
            raise ValueError("bounded synthetic asset declarations must be objects")
        uri = asset.get("uri")
        if not isinstance(uri, str) or not uri.startswith("synthetic://builtin/"):
            raise ValueError("bounded synthetic Scenario cannot reference real/local asset URIs")
        if asset.get("source_uri") is not None:
            raise ValueError("bounded synthetic Scenario assets must not declare real source_uri")
    domain = scenario.get("domain")
    if not isinstance(domain, dict) or not isinstance(domain.get("grid"), dict):
        raise ValueError("Scenario domain.grid is missing")
    grid = domain["grid"]
    for name, expected in (
        ("dx_m", config.grid.dx_m),
        ("dy_m", config.grid.dy_m),
        ("dz_m", config.grid.dz_m),
    ):
        value = _strict_positive_number(grid.get(name), f"Scenario domain.grid.{name}")
        if not math.isclose(value, expected, rel_tol=0.0, abs_tol=1.0e-12):
            raise ValueError(f"Scenario {name} does not match runtime config")
    cells = config.grid.nx * config.grid.ny * config.grid.nz
    scenario_max_cells = _strict_positive_int(
        grid.get("max_cells"), "Scenario domain.grid.max_cells"
    )
    if cells > scenario_max_cells:
        raise ValueError("runtime config cells exceed Scenario domain.grid.max_cells")
    bounds = domain.get("bounds_m")
    if not isinstance(bounds, dict):
        raise ValueError("Scenario domain.bounds_m is missing")
    for low_name, high_name, count, spacing in (
        ("xmin", "xmax", config.grid.nx, config.grid.dx_m),
        ("ymin", "ymax", config.grid.ny, config.grid.dy_m),
        ("zmin", "zmax", config.grid.nz, config.grid.dz_m),
    ):
        low = bounds.get(low_name)
        high = bounds.get(high_name)
        if any(isinstance(value, bool) or not isinstance(value, (int, float)) for value in (low, high)):
            raise ValueError(f"Scenario bounds {low_name}/{high_name} must be numbers")
        extent = float(high) - float(low)
        if not math.isfinite(extent) or not math.isclose(
            extent, count * spacing, rel_tol=0.0, abs_tol=1.0e-9
        ):
            raise ValueError(f"Scenario {low_name}/{high_name} extent does not match runtime grid")
    scenario_time = scenario.get("time")
    if not isinstance(scenario_time, dict):
        raise ValueError("Scenario time is missing")
    try:
        start = datetime.fromisoformat(str(scenario_time["start"]).replace("Z", "+00:00"))
        end = datetime.fromisoformat(str(scenario_time["end"]).replace("Z", "+00:00"))
    except (KeyError, ValueError) as exc:
        raise ValueError("Scenario start/end must be ISO date-times") from exc
    if start.tzinfo is None or end.tzinfo is None:
        raise ValueError("Scenario start/end must include timezone offsets")
    duration = (end - start).total_seconds()
    expected_duration = config.time.step_seconds * config.time.steps
    if not math.isclose(duration, expected_duration, rel_tol=0.0, abs_tol=1.0e-9):
        raise ValueError("Scenario duration does not match runtime config duration")
    outputs = scenario.get("outputs", {}).get("core_metrics", [])
    requested = request.get("requested_outputs")
    if not isinstance(outputs, list) or not isinstance(requested, list):
        raise ValueError("Scenario/request output lists are missing")
    physical_requested = {
        value for value in requested if value not in {"diagnostics", "evidence_bundle"}
    }
    if not physical_requested.issubset(set(outputs)):
        raise ValueError("RunRequest physical outputs are not declared by Scenario")


def _normalise_evidence_bundle(
    run_dir: Path,
    manifest: dict[str, Any],
    scenario: dict[str, Any],
    scenario_hash: str,
    request: dict[str, Any],
) -> dict[str, Any]:
    metrics_path = run_dir / "metrics.json"
    metrics_rows = json.loads(metrics_path.read_text(encoding="utf-8"))
    final = metrics_rows[-1]
    water = json.loads((run_dir / "water_budget.json").read_text(encoding="utf-8"))
    energy = json.loads((run_dir / "surface_energy_budget.json").read_text(encoding="utf-8"))
    stability = manifest.get("stability") or {}
    scenario_time = scenario.get("time", {})
    time_window = {
        "start": scenario_time.get("start", manifest["created_at_utc"]),
        "end": scenario_time.get("end", manifest["completed_at_utc"]),
    }
    metric_specs = (
        ("air_temperature_mean_k", "air_temperature_mean_c", "air_temperature", "K", "domain", 273.15),
        ("surface_temperature_mean_k", "surface_temperature_mean_c", "surface_temperature", "K", "surface", 273.15),
        ("evaporation_rate_mean_kg_m2_s", "evaporation_rate_mean_kg_m2_s", "evaporation_flux", "kg m-2 s-1", "surface", 0.0),
        ("cumulative_evaporation_depth_mm", "cumulative_evaporation_mean_kg_m2", "evaporation_depth", "mm", "surface", 0.0),
    )
    metrics = []
    for metric_id, source_key, name, unit, support, offset in metric_specs:
        metrics.append(
            {
                "metric_id": metric_id,
                "name": name,
                "value": final[source_key] + offset,
                "unit": unit,
                "statistic": "final model-reported domain/surface mean",
                "time_window": time_window,
                "spatial_support": support,
                "quality_flag": "not_evaluated",
                "artifact_refs": [],
            }
        )
    artifacts = []
    for index, item in enumerate(manifest.get("evidence_index", [])):
        artifacts.append(
            {
                "artifact_id": f"artifact_{index:03d}",
                "role": item.get("kind", "evidence"),
                "uri": item["path"],
                "sha256": item["sha256"],
                "media_type": {
                    ".json": "application/json",
                    ".csv": "text/csv",
                    ".npz": "application/x-npz",
                }.get(Path(item["path"]).suffix.lower(), "application/octet-stream"),
            }
        )
    metrics_artifact_ids = [
        artifact["artifact_id"] for artifact in artifacts if artifact["uri"] == "metrics.json"
    ]
    for metric in metrics:
        metric["artifact_refs"] = metrics_artifact_ids
    water_residual = water["summary_total_kg"]["augmented_water_residual_kg"]
    energy_residual = energy["cumulative_total_j"]["surface_energy_residual_j"]
    return {
        "schema_version": "0.1.0",
        "run_id": manifest["run_id"],
        "status": "SUCCEEDED",
        "manifest": {
            "scenario_hash": scenario_hash,
            "config_hash": manifest["config_sha256"],
            "code_hash": manifest["code_sha256"],
            "input_hashes": manifest["input_hashes"],
            "seed": manifest["seed"],
            "started_at": manifest["created_at_utc"],
            "finished_at": manifest["completed_at_utc"],
            "solver_mode": "bounded_synthetic_simplified_voxel_prototype",
            "hardware": {"gpu_count": 0, "execution": "single_process_python_numpy"},
        },
        "metrics": metrics,
        "diagnostics": {
            "finite_values": True,
            "max_cfl": stability.get("advection_cfl"),
            "max_diffusion_number": max(
                float(stability.get("thermal_diffusion_number", 0.0)),
                float(stability.get("humidity_diffusion_number", 0.0)),
            ),
            "water_balance_residual": water_residual,
            "energy_balance_residual": energy_residual,
            "validation_level": "V0",
            "checks": [
                {"check": "runtime_finite_value_gates", "result": "pass"},
                {"check": "explicit_stability_substepping", "result": "pass"},
                {"check": "manifest_bound_artifact_hashes", "result": "recorded"},
            ],
        },
        "artifacts": artifacts,
        "evidence_index": [
            {
                "claim_id": "bounded_synthetic_temperature_evaporation_outputs",
                "metric_ids": [item["metric_id"] for item in metrics],
                "artifact_ids": metrics_artifact_ids,
                "scope": "bounded deterministic synthetic engineering run only",
                "limitations": [
                    "not scientifically validated",
                    "not real-city input or forecast evidence",
                ],
            }
        ],
        "limitations": [
            BRIDGE_SCOPE,
            "The EvidenceBundle excludes its own bytes to avoid a circular self-hash.",
            "This is not validated CFD, a weather forecast, or real-city evidence.",
            *scenario.get("provenance", {}).get("limitations", []),
        ],
    }


def execute_run_request(
    request_path: Path,
    output_root: Path,
    project_root: Path,
) -> dict[str, Any]:
    """Validate gates, run only bounded synthetic input, and retain both evidence formats."""
    created_run_dir: Path | None = None
    try:
        request = _json_object(request_path, "RunRequest")
        if request.get("execution_eligibility") != "bounded_synthetic":
            return {
                "status": "REFUSED_PREFLIGHT_ONLY_NOT_SIMULATION",
                "outcome": "FAILED_SAFE",
                "request_id": request.get("request_id"),
                "execution_eligibility": request.get("execution_eligibility"),
                "errors": [
                    "RunRequest is not explicitly bounded_synthetic; no simulation was started"
                ],
            }
        if request.get("mode") != "bounded_test":
            raise ValueError("bridge accepts mode=bounded_test only")
        _check_bounded_request_contract(request)
        scenario_path = _project_ref(project_root, request.get("scenario_ref"), "scenario_ref")
        scenario = _json_object(scenario_path, "Scenario")
        scenario_eligibility = scenario.get("execution_eligibility")
        if scenario_eligibility != "bounded_synthetic":
            return {
                "status": "REFUSED_PREFLIGHT_ONLY_NOT_SIMULATION",
                "outcome": "FAILED_SAFE",
                "request_id": request.get("request_id"),
                "scenario_id": scenario.get("scenario_id"),
                "execution_eligibility": scenario_eligibility,
                "errors": [
                    "real/preflight-only assets cannot enter the synthetic runner; use asset-preflight"
                ],
            }
        config_path = _project_ref(project_root, request.get("config_ref"), "config_ref")
        from .cli import _load_config, _enforce_deadline, _enforce_disk_budget, execute

        config, _ = _load_config(config_path)
        _check_scenario_compatibility(scenario, request, config)
        seed = request.get("seed")
        if isinstance(seed, bool) or not isinstance(seed, int) or not 0 <= seed <= 4294967295:
            raise ValueError("seed must be a uint32 JSON integer")
        if seed != config.seed:
            raise ValueError("RunRequest seed must equal runtime config seed")
        limits = request.get("resource_limits")
        if not isinstance(limits, dict):
            raise ValueError("resource_limits must be an object")
        max_cells = _strict_positive_int(limits.get("max_cells"), "max_cells")
        max_wall_seconds = _strict_positive_int(
            limits.get("max_wall_seconds"), "max_wall_seconds"
        )
        max_memory_gb = _strict_positive_number(limits.get("max_memory_gb"), "max_memory_gb")
        max_disk_gb = _strict_positive_number(limits.get("max_disk_gb"), "max_disk_gb")
        cells = config.grid.nx * config.grid.ny * config.grid.nz
        if cells > max_cells:
            raise ValueError(f"exact grid cells {cells} exceed max_cells {max_cells}")
        memory_lower_bound = _domain_memory_lower_bound_bytes(config)
        memory_limit_bytes = int(max_memory_gb * 1_000_000_000)
        if memory_lower_bound > memory_limit_bytes:
            raise ValueError(
                f"deterministic ndarray memory lower bound {memory_lower_bound} bytes exceeds "
                f"max_memory_gb {max_memory_gb}"
            )
        max_disk_bytes = int(max_disk_gb * 1_000_000_000)
        # This is an exact fixed-input lower bound, not a prediction of final output size.
        fixed_input_bytes = request_path.stat().st_size + scenario_path.stat().st_size + config_path.stat().st_size
        if fixed_input_bytes > max_disk_bytes:
            raise ValueError(
                f"fixed request/scenario/config bytes {fixed_input_bytes} exceed disk budget"
            )
        started = time.monotonic()
        deadline = started + max_wall_seconds
        run_dir = execute(
            config_path,
            output_root,
            deadline_monotonic=deadline,
            max_disk_bytes=max_disk_bytes,
        )
        created_run_dir = run_dir
        manifest_path = run_dir / "manifest.json"
        manifest = _json_object(manifest_path, "run manifest")
        scenario_hash = sha256_bytes(canonical_json_bytes(scenario))
        bundle = _normalise_evidence_bundle(run_dir, manifest, scenario, scenario_hash, request)
        bundle_path = run_dir / "evidence_bundle.json"
        write_json(bundle_path, bundle)
        _enforce_disk_budget(run_dir, max_disk_bytes)
        _enforce_deadline(deadline, "EvidenceBundle normalization")
        manifest["evidence_index"].append(
            evidence_entry(run_dir, bundle_path, "target_evidence_bundle")
        )
        manifest["bridge"] = {
            "request_id": request.get("request_id"),
            "scenario_id": scenario.get("scenario_id"),
            "scenario_sha256": scenario_hash,
            "execution_eligibility": "bounded_synthetic",
            "exact_grid_cells": cells,
            "memory_lower_bound_bytes": memory_lower_bound,
            "memory_estimate_scope": (
                "deterministic persistent ndarray payload lower bound only; excludes Python, "
                "temporary arrays, diagnostics, compression, and process overhead"
            ),
            "fixed_input_bytes_lower_bound": fixed_input_bytes,
            "max_wall_seconds": max_wall_seconds,
            "wall_control": "cooperative monotonic deadline checked at every internal step",
            "max_disk_bytes": max_disk_bytes,
            "disk_control": "actual run-directory regular bytes checked after each artifact write",
            "quota_scope": "in-process cooperative controls, not container-level hard quotas",
            "bridge_elapsed_seconds": time.monotonic() - started,
        }
        write_json(manifest_path, manifest)
        _enforce_disk_budget(run_dir, max_disk_bytes)
        _enforce_deadline(deadline, "bridge manifest completion")
        return {
            "status": "COMPLETE",
            "outcome": "SUCCEEDED",
            "run_id": manifest["run_id"],
            "run_dir": str(run_dir),
            "evidence_bundle": str(bundle_path),
            "resource_controls": manifest["bridge"],
            "errors": [],
        }
    except Exception as exc:
        run_dir = created_run_dir or getattr(exc, "run_dir", None)
        if run_dir is not None:
            manifest_path = Path(run_dir) / "manifest.json"
            try:
                failed_manifest = _json_object(manifest_path, "run manifest")
                bundle_path = Path(run_dir) / "evidence_bundle.json"
                indexed_paths = {
                    item.get("path")
                    for item in failed_manifest.get("evidence_index", [])
                    if isinstance(item, dict)
                }
                if bundle_path.is_file() and "evidence_bundle.json" not in indexed_paths:
                    failed_manifest.setdefault("evidence_index", []).append(
                        evidence_entry(Path(run_dir), bundle_path, "target_evidence_bundle_failed_boundary")
                    )
                failed_manifest.update(
                    {
                        "status": "FAILED",
                        "completed_at_utc": datetime.now(timezone.utc).isoformat(),
                        "failure_reason": f"{type(exc).__name__}: {exc}",
                    }
                )
                write_json(manifest_path, failed_manifest)
            except Exception:
                # Preserve the original exception and whatever evidence was already written.
                pass
        return {
            "status": "FAILED_SAFE",
            "outcome": "FAILED",
            "run_dir": None if run_dir is None else str(run_dir),
            "errors": [f"{type(exc).__name__}: {exc}"],
            "scope": BRIDGE_SCOPE,
            "at_utc": datetime.now(timezone.utc).isoformat(),
        }
