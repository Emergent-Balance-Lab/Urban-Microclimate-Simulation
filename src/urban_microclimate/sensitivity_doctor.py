"""Read-only preflight for the frozen target sensitivity contract.

This module deliberately stops before compilation to files or execution.  It
validates the target-only contract, recomputes operational cross-field and
resource gates, and can inspect the static binding of a result document.  It
does not treat target documents as the separately recorded R7 experiment.
"""

from __future__ import annotations

import json
import math
import os
from pathlib import Path
from typing import Any, Mapping

from .artifacts import canonical_json_bytes, sha256_bytes
from .config import SimulationConfig


SPEC_SCHEMA_RELATIVE = Path("schemas/sensitivity_experiment_spec.schema.json")
RESULT_SCHEMA_RELATIVE = Path("schemas/sensitivity_experiment_result.schema.json")
SPEC_SCHEMA_SHA256 = "d0e1816eb7f6fca226d6053bd5d95eb2f4114a78c372af45d622dcab2b65d6c5"
RESULT_SCHEMA_SHA256 = "5de18bf18732155c50d5f32c9abc61e11185dcfdce79b4f7fcbecd2016d94a40"
_UNIT_SECONDS = {"minute": 60.0, "hour": 3600.0, "day": 86400.0}
_FAMILIES = ("time_step_refinement", "spatial_refinement")
_ROLES = ("coarse", "refined")


class SensitivityDoctorError(ValueError):
    """Expected fail-closed preflight failure."""


def _assert_finite_json(value: Any, path: str = "$") -> None:
    if isinstance(value, bool) or value is None or isinstance(value, str):
        return
    if isinstance(value, int):
        return
    if isinstance(value, float):
        if not math.isfinite(value):
            raise SensitivityDoctorError(f"non-finite JSON number at {path}")
        return
    if isinstance(value, list):
        for index, item in enumerate(value):
            _assert_finite_json(item, f"{path}[{index}]")
        return
    if isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str):
                raise SensitivityDoctorError(f"non-string JSON object key at {path}")
            _assert_finite_json(item, f"{path}.{key}")
        return
    raise SensitivityDoctorError(f"unsupported JSON value at {path}: {type(value).__name__}")


def _safe_regular_file(path: Path, project_root: Path, label: str) -> Path:
    """Resolve an existing file without accepting symlinked path components."""
    try:
        root = project_root.resolve(strict=True)
    except OSError as exc:
        raise SensitivityDoctorError(f"project root cannot be resolved: {exc}") from exc
    if not root.is_dir() or project_root.is_symlink():
        raise SensitivityDoctorError("project root must be an existing non-symlink directory")

    if ".." in path.parts:
        raise SensitivityDoctorError(f"{label} path contains parent traversal")
    supplied = path if path.is_absolute() else root / path
    lexical = Path(os.path.abspath(os.fspath(supplied)))
    try:
        relative = lexical.relative_to(root)
    except ValueError as exc:
        raise SensitivityDoctorError(f"{label} path escapes project root") from exc
    if not relative.parts:
        raise SensitivityDoctorError(f"{label} must name a file")
    cursor = root
    for part in relative.parts:
        if part in {"", ".", ".."}:
            raise SensitivityDoctorError(f"{label} path has an unsafe component")
        cursor = cursor / part
        if cursor.is_symlink():
            raise SensitivityDoctorError(f"{label} path contains a symbolic link")
    try:
        resolved = lexical.resolve(strict=True)
        resolved.relative_to(root)
    except (OSError, ValueError) as exc:
        raise SensitivityDoctorError(f"{label} is missing or escapes project root") from exc
    if not resolved.is_file():
        raise SensitivityDoctorError(f"{label} must be an existing regular file")
    return resolved


def _load_json(path: Path, label: str) -> tuple[dict[str, Any], bytes]:
    def reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        value: dict[str, Any] = {}
        for key, item in pairs:
            if key in value:
                raise SensitivityDoctorError(f"duplicate JSON object key in {label}: {key!r}")
            value[key] = item
        return value

    try:
        raw_bytes = path.read_bytes()
        value = json.loads(raw_bytes, object_pairs_hook=reject_duplicate_keys)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise SensitivityDoctorError(f"invalid {label} JSON: {exc}") from exc
    if not isinstance(value, dict):
        raise SensitivityDoctorError(f"{label} JSON root must be an object")
    _assert_finite_json(value)
    return value, raw_bytes


def _schema_dependencies() -> tuple[Any, Any, Any]:
    try:
        import referencing
        from jsonschema import Draft202012Validator, FormatChecker
    except ImportError as exc:
        raise SensitivityDoctorError(
            "sensitivity schema dependencies are missing; install with "
            "`pip install -e '.[sensitivity]'`"
        ) from exc
    return Draft202012Validator, FormatChecker, referencing


def _load_schema(
    project_root: Path,
    relative: Path,
    expected_sha256: str,
    label: str,
) -> tuple[dict[str, Any], Path, bytes]:
    path = _safe_regular_file(relative, project_root, f"fixed {label} schema")
    schema, raw = _load_json(path, f"{label} schema")
    actual_sha = sha256_bytes(raw)
    if actual_sha != expected_sha256:
        raise SensitivityDoctorError(
            f"frozen {label} schema SHA-256 mismatch: expected {expected_sha256}, got {actual_sha}"
        )
    if schema.get("$schema") != "https://json-schema.org/draft/2020-12/schema":
        raise SensitivityDoctorError(f"{label} schema is not Draft 2020-12")
    return schema, path, raw


def _validate_schema_instance(instance: Mapping[str, Any], schema: Mapping[str, Any], label: str) -> None:
    Draft202012Validator, FormatChecker, _referencing = _schema_dependencies()
    try:
        Draft202012Validator.check_schema(schema)
    except Exception as exc:
        raise SensitivityDoctorError(f"invalid frozen {label} schema: {exc}") from exc
    validator = Draft202012Validator(schema, format_checker=FormatChecker())
    errors = sorted(
        validator.iter_errors(instance),
        key=lambda error: tuple(f"{type(part).__name__}:{part}" for part in error.absolute_path),
    )
    if errors:
        rendered = []
        for error in errors[:10]:
            location = "$" + "".join(
                f"[{part}]" if isinstance(part, int) else f".{part}"
                for part in error.absolute_path
            )
            rendered.append(f"{location}: {error.message}")
        suffix = "" if len(errors) <= 10 else f"; plus {len(errors) - 10} more"
        raise SensitivityDoctorError(f"{label} schema validation failed: {'; '.join(rendered)}{suffix}")


def _close(left: float, right: float) -> bool:
    return math.isclose(float(left), float(right), rel_tol=0.0, abs_tol=1e-9)


def _step_seconds(time_config: Mapping[str, Any]) -> float:
    return float(time_config["value"]) * _UNIT_SECONDS[str(time_config["unit"])]


def _extent(grid: Mapping[str, Any]) -> dict[str, float]:
    return {
        "x": float(grid["nx"]) * float(grid["dx_m"]),
        "y": float(grid["ny"]) * float(grid["dy_m"]),
        "z": float(grid["nz"]) * float(grid["dz_m"]),
    }


def _persistent_array_lower_bound_bytes(grid: Mapping[str, Any]) -> int:
    # Same deliberately conservative deterministic lower-bound scope as bridge.py.
    cells = int(grid["nx"]) * int(grid["ny"]) * int(grid["nz"])
    horizontal = int(grid["nx"]) * int(grid["ny"])
    return 2 * horizontal * 8 + 3 * cells + 9 * cells * 8


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise SensitivityDoctorError(message)


def _compile_spec(spec: Mapping[str, Any], fixed_input_bytes: int) -> dict[str, Any]:
    shared = spec["shared_case"]
    resources = spec["resources"]
    declared_extent = shared["physical_extent_m"]
    families = spec["families"]
    _require(
        shared["scene_mode"] == "FLAT_HOMOGENEOUS_NO_BUILDING",
        "shared scene must be flat homogeneous and building-free",
    )
    inputs = shared["inputs"]
    for field in (
        "base_elevation_m",
        "dem_amplitude_m",
        "building_fraction",
        "building_min_height_m",
        "building_max_height_m",
    ):
        _require(float(inputs[field]) == 0.0, f"shared_case.inputs.{field} must be exactly zero")

    member_ids: list[str] = []
    cases: list[dict[str, Any]] = []
    compiled: dict[tuple[str, str], dict[str, Any]] = {}
    for family_name in _FAMILIES:
        family = families[family_name]
        for role in _ROLES:
            member = family[role]
            member_id = str(member["member_id"])
            member_ids.append(member_id)
            grid = member["grid"]
            time_config = member["time"]
            actual_extent = _extent(grid)
            _require(
                all(_close(actual_extent[axis], declared_extent[axis]) for axis in ("x", "y", "z")),
                f"{member_id} grid does not reproduce the shared physical extent",
            )
            external_seconds = _step_seconds(time_config)
            duration = external_seconds * int(time_config["steps"])
            _require(
                _close(duration, shared["duration_seconds"]),
                f"{member_id} time grid does not reproduce shared duration",
            )
            _require(
                time_config["auto_substep"] is False,
                f"{member_id} must disable automatic substepping",
            )
            cells = int(grid["nx"]) * int(grid["ny"]) * int(grid["nz"])
            external_updates = int(time_config["steps"])
            memory_lower = _persistent_array_lower_bound_bytes(grid)
            _require(cells <= resources["max_cells_per_run"], f"{member_id} exceeds max_cells_per_run")
            _require(
                external_updates <= resources["max_internal_updates_per_run"],
                f"{member_id} external updates already exceed max_internal_updates_per_run",
            )
            _require(
                memory_lower <= float(resources["max_memory_gb"]) * 1_000_000_000,
                f"{member_id} persistent-array memory lower bound exceeds max_memory_gb",
            )
            candidate = {
                "name": f"sensitivity_{spec['experiment_id']}_{member_id}",
                "seed": shared["seed"],
                "grid": dict(grid),
                "time": dict(time_config),
                "inputs": dict(shared["inputs"]),
                "forcing": dict(shared["forcing"]),
                "physics": dict(shared["physics"]),
            }
            try:
                config = SimulationConfig.from_dict(candidate)
                stability = config.stability_report()
            except (TypeError, ValueError, FloatingPointError) as exc:
                raise SensitivityDoctorError(f"{member_id} is not compile-feasible: {exc}") from exc
            _require(
                stability["internal_substeps"] == 1 and stability["auto_substep_used"] is False,
                f"{member_id} is not a stable single-step explicit configuration",
            )
            internal_updates = external_updates * int(stability["internal_substeps"])
            _require(
                internal_updates <= resources["max_internal_updates_per_run"],
                f"{member_id} exceeds max_internal_updates_per_run",
            )
            case = {
                "family": family_name,
                "role": role,
                "member_id": member_id,
                "prospective_normalized_config_sha256": sha256_bytes(
                    canonical_json_bytes(config.to_dict())
                ),
                "physical_extent_m": actual_extent,
                "duration_seconds": duration,
                "cell_count": cells,
                "external_updates": external_updates,
                "internal_updates": internal_updates,
                "persistent_array_memory_lower_bound_bytes": memory_lower,
                "stability": stability,
            }
            cases.append(case)
            compiled[(family_name, role)] = case

    _require(len(member_ids) == len(set(member_ids)), "member_id values must be globally unique")
    _require(len(cases) <= resources["max_runs"], "unique case count exceeds max_runs")
    _require(resources["workers"] == 1, "resources.workers must be exactly one")
    _require(resources["gpu_count"] == 0, "resources.gpu_count must be zero")
    _require(
        fixed_input_bytes <= float(resources["max_disk_mb"]) * 1_000_000,
        "fixed preflight input bytes exceed max_disk_mb",
    )

    time_family = families["time_step_refinement"]
    _require(time_family["coarse"]["grid"] == time_family["refined"]["grid"], "time pair grids differ")
    _require(
        _step_seconds(time_family["refined"]["time"]) < _step_seconds(time_family["coarse"]["time"]),
        "time refined external step is not smaller",
    )

    spatial = families["spatial_refinement"]
    _require(spatial["coarse"]["time"] == spatial["refined"]["time"], "spatial pair time grids differ")
    ratio = int(spatial["refinement_ratio"])
    _require(float(spatial["refinement_ratio"]) == ratio and 2 <= ratio <= 4, "invalid integer refinement ratio")
    coarse_grid, refined_grid = spatial["coarse"]["grid"], spatial["refined"]["grid"]
    for count_key, spacing_key in (("nx", "dx_m"), ("ny", "dy_m"), ("nz", "dz_m")):
        _require(
            int(refined_grid[count_key]) == int(coarse_grid[count_key]) * ratio,
            f"spatial {count_key} does not follow refinement ratio",
        )
        _require(
            _close(coarse_grid[spacing_key], float(refined_grid[spacing_key]) * ratio),
            f"spatial {spacing_key} does not follow refinement ratio",
        )

    return {
        "configuration_compile_feasibility": "FEASIBLE_IN_MEMORY_ONLY",
        "case_count": len(cases),
        "globally_unique_member_ids": True,
        "shared_seed_inputs_forcing_physics": True,
        "physical_extent_consistent": True,
        "duration_consistent": True,
        "flat_homogeneous_no_building": True,
        "automatic_substepping_disabled": True,
        "stable_single_internal_step": True,
        "integer_isotropic_spatial_refinement": True,
        "resource_preflight": {
            "status": "WITHIN_DECLARED_LIMITS",
            "fixed_input_bytes_lower_bound": fixed_input_bytes,
            "maximum_case_cells": max(case["cell_count"] for case in cases),
            "maximum_case_internal_updates": max(case["internal_updates"] for case in cases),
            "maximum_persistent_array_memory_lower_bound_bytes": max(
                case["persistent_array_memory_lower_bound_bytes"] for case in cases
            ),
            "declared_cooperative_wall_seconds_total": resources["max_wall_seconds_total"],
            "scope": (
                "exact cells/time updates plus deterministic persistent-array and fixed-input "
                "lower bounds; not a wall-time, peak-memory, or final-artifact prediction"
            ),
        },
        "cases": cases,
    }


def _expected_cases(spec: Mapping[str, Any]) -> dict[tuple[str, str], dict[str, Any]]:
    shared = spec["shared_case"]
    expected: dict[tuple[str, str], dict[str, Any]] = {}
    for family_name in _FAMILIES:
        for role in _ROLES:
            member = spec["families"][family_name][role]
            grid = member["grid"]
            expected[(family_name, role)] = {
                "member_id": member["member_id"],
                "seed": shared["seed"],
                "duration_seconds": shared["duration_seconds"],
                "physical_extent_m": shared["physical_extent_m"],
                "grid": {**grid, "cell_count": int(grid["nx"]) * int(grid["ny"]) * int(grid["nz"])},
                "external_step_seconds": _step_seconds(member["time"]),
                "auto_substep_configured": False,
            }
    return expected


def _check_result(
    result: Mapping[str, Any],
    result_path: Path,
    result_raw: bytes,
    spec: Mapping[str, Any],
    spec_path: Path,
    spec_raw: bytes,
    root: Path,
) -> dict[str, Any]:
    del result_raw  # Result raw bytes are counted by the resource preflight, not self-bound.
    _require(result["experiment_id"] == spec["experiment_id"], "result experiment_id does not match spec")
    spec_sha = sha256_bytes(spec_raw)
    if result["spec_sha256"] is not None:
        _require(result["spec_sha256"] == spec_sha, "result spec_sha256 does not match raw spec bytes")
    _require(
        result["threshold_registration"]["status"] == spec["thresholds"]["registration_status"],
        "result threshold registration status does not match spec",
    )
    expected = _expected_cases(spec)
    for family_name in _FAMILIES:
        actual_members = result["families"][family_name]["members"]
        by_role = {member["role"]: member for member in actual_members}
        _require(set(by_role) == set(_ROLES), f"result {family_name} roles do not form coarse/refined pair")
        for role in _ROLES:
            actual = by_role[role]
            for field, value in expected[(family_name, role)].items():
                if field in {"duration_seconds", "external_step_seconds"}:
                    valid = _close(actual[field], value)
                else:
                    valid = actual[field] == value
                _require(valid, f"result {family_name}.{role}.{field} does not match spec")

    spec_relative = spec_path.relative_to(root).as_posix()
    result_relative = result_path.relative_to(root).as_posix()
    _require(result["evidence"]["spec_path"] == spec_relative, "result evidence.spec_path does not bind supplied spec")
    if result["evidence"]["result_path"] is not None:
        _require(
            result["evidence"]["result_path"] == result_relative,
            "result evidence.result_path does not bind supplied result",
        )

    if result["status"] == "NOT_RUN":
        return {
            "status": "NOT_RUN_STATIC_CONTRACT_VALID",
            "raw_spec_sha256_binding": "OPTIONAL_NULL_AS_ALLOWED_FOR_NOT_RUN"
            if result["spec_sha256"] is None
            else "VERIFIED",
            "member_metadata_binding": "VERIFIED",
            "result_evidence_status": "NOT_APPLICABLE_NOT_RUN",
        }
    return {
        "status": "STATIC_RESULT_CONTRACT_VALID",
        "raw_spec_sha256_binding": "VERIFIED",
        "member_metadata_binding": "VERIFIED",
        "result_evidence_status": "RESULT_EVIDENCE_NOT_REVERIFIED",
        "boundary": (
            "run manifests, run directories, artifact references, metrics, and stored cross-field "
            "booleans were not opened or recomputed by this read-only target-contract doctor"
        ),
    }


def sensitivity_doctor(spec_path: Path, project_root: Path, result_path: Path | None = None) -> dict[str, Any]:
    """Validate target sensitivity documents without writing or executing anything."""
    if project_root.is_symlink():
        raise SensitivityDoctorError("project root cannot be a symbolic link")
    try:
        root = project_root.resolve(strict=True)
    except OSError as exc:
        raise SensitivityDoctorError(f"project root cannot be resolved: {exc}") from exc
    if not root.is_dir():
        raise SensitivityDoctorError("project root must be an existing directory")
    spec_file = _safe_regular_file(spec_path, root, "spec")
    result_file = None if result_path is None else _safe_regular_file(result_path, root, "result")
    spec_schema, spec_schema_path, spec_schema_raw = _load_schema(
        root, SPEC_SCHEMA_RELATIVE, SPEC_SCHEMA_SHA256, "spec"
    )
    result_schema, result_schema_path, result_schema_raw = _load_schema(
        root, RESULT_SCHEMA_RELATIVE, RESULT_SCHEMA_SHA256, "result"
    )
    spec, spec_raw = _load_json(spec_file, "spec")
    _validate_schema_instance(spec, spec_schema, "spec")
    result: dict[str, Any] | None = None
    result_raw = b""
    if result_file is not None:
        result, result_raw = _load_json(result_file, "result")
        _validate_schema_instance(result, result_schema, "result")
    compile_report = _compile_spec(
        spec,
        len(spec_raw) + len(result_raw) + len(spec_schema_raw) + len(result_schema_raw),
    )
    result_report = None
    if result is not None and result_file is not None:
        result_report = _check_result(
            result, result_file, result_raw, spec, spec_file, spec_raw, root
        )
    reasons = ["TARGET_DESIGN_NOT_RUNTIME_WIRED", "NO_CONFIG_WRITES_OR_EXECUTION"]
    if spec["thresholds"]["registration_status"] == "PENDING_PRE_REGISTRATION":
        reasons.append("BLOCKED_PENDING_THRESHOLD_REGISTRATION")
    if result_report and result_report["result_evidence_status"] == "RESULT_EVIDENCE_NOT_REVERIFIED":
        reasons.append("RESULT_EVIDENCE_NOT_REVERIFIED")
    return {
        "status": "PREFLIGHT_VALID",
        "compile_status": "COMPILE_BLOCKED",
        "experiment_id": spec["experiment_id"],
        "spec": {
            "path": spec_file.relative_to(root).as_posix(),
            "raw_sha256": sha256_bytes(spec_raw),
        },
        "result": None
        if result_file is None
        else {
            "path": result_file.relative_to(root).as_posix(),
            "raw_sha256": sha256_bytes(result_raw),
            **(result_report or {}),
        },
        "schemas": {
            "spec": {
                "path": spec_schema_path.relative_to(root).as_posix(),
                "raw_sha256": SPEC_SCHEMA_SHA256,
                "draft": "2020-12",
                "format_validation": True,
            },
            "result": {
                "path": result_schema_path.relative_to(root).as_posix(),
                "raw_sha256": RESULT_SCHEMA_SHA256,
                "draft": "2020-12",
                "format_validation": True,
            },
        },
        "cross_field_and_compile_preflight": compile_report,
        "block_reasons": reasons,
        "read_only": True,
        "writes_performed": False,
        "execution_performed": False,
        "model_invoked": False,
        "network_accessed": False,
        "claim_boundary": (
            "target-contract preflight only; not the recorded R7 experiment, not a compiler, "
            "runner, numerical convergence proof, CFD validation, or scientific validation"
        ),
    }


def failure_report(error: Exception) -> dict[str, Any]:
    """Return the stable machine failure envelope used by the CLI."""
    return {
        "status": "PREFLIGHT_FAILED",
        "compile_status": "COMPILE_BLOCKED",
        "result_evidence_status": "NOT_CHECKED",
        "errors": [f"{type(error).__name__}: {error}"],
        "read_only": True,
        "writes_performed": False,
        "execution_performed": False,
        "model_invoked": False,
        "network_accessed": False,
    }
