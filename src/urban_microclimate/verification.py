"""Read-only integrity verification for a saved run directory."""

from __future__ import annotations

import base64
import binascii
import json
import math
from pathlib import Path
import re
from typing import Any

import numpy as np

from .artifacts import (
    canonical_json_bytes,
    sha256_bytes,
    sha256_file,
    sha256_source_entries,
    sha256_source_tree,
)
from .domain import hash_arrays


_RUN_ID_PATTERN = re.compile(r"^micro-[0-9TZ]+-[0-9a-f]{6}$")
_SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")
_MAX_SOURCE_SNAPSHOT_FILES = 512
_MAX_SOURCE_SNAPSHOT_BYTES = 32 * 1024 * 1024


def _check_finite_json(value: Any, location: str, errors: list[str]) -> None:
    if isinstance(value, dict):
        for key, item in value.items():
            _check_finite_json(item, f"{location}.{key}", errors)
    elif isinstance(value, list):
        for index, item in enumerate(value):
            _check_finite_json(item, f"{location}[{index}]", errors)
    elif isinstance(value, (int, float)) and not isinstance(value, bool):
        try:
            finite = math.isfinite(float(value))
        except (OverflowError, TypeError, ValueError):
            finite = False
        if not finite:
            errors.append(f"non-finite JSON number at {location}")


def _safe_artifact(run_root: Path, relative_value: Any) -> tuple[Path | None, str | None]:
    if not isinstance(relative_value, str) or not relative_value or "\\" in relative_value:
        return None, "artifact path must be a non-empty POSIX relative path"
    relative = Path(relative_value)
    if relative.is_absolute() or ".." in relative.parts or relative.as_posix() != relative_value:
        return None, f"unsafe artifact path: {relative_value!r}"
    candidate = run_root / relative
    cursor = run_root
    for part in relative.parts:
        cursor = cursor / part
        if cursor.is_symlink():
            return None, f"artifact path contains a symbolic link: {relative_value}"
    try:
        resolved = candidate.resolve(strict=True)
    except FileNotFoundError:
        return None, f"artifact does not exist: {relative_value}"
    if resolved.parent != run_root and run_root not in resolved.parents:
        return None, f"artifact escapes run directory: {relative_value}"
    if not resolved.is_file():
        return None, f"artifact is not a regular file: {relative_value}"
    return resolved, None


def _verify_source_snapshot(
    path: Path, expected_code_hash: Any, errors: list[str]
) -> str | None:
    """Verify a bounded JSON source snapshot without writing or extracting files."""
    try:
        snapshot = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        errors.append(f"source snapshot cannot be read: {type(exc).__name__}: {exc}")
        return None
    if not isinstance(snapshot, dict):
        errors.append("source snapshot root is not an object")
        return None
    if snapshot.get("schema_version") != "1.0":
        errors.append("source snapshot schema_version is unsupported")
    if snapshot.get("algorithm_id") != "urban-microclimate-python-tree-v1":
        errors.append("source snapshot algorithm_id is unsupported")
    if snapshot.get("encoding") != "base64 exact bytes; no archive extraction":
        errors.append("source snapshot encoding declaration is unsupported")
    files = snapshot.get("files")
    if not isinstance(files, list) or not files:
        errors.append("source snapshot files must be a non-empty list")
        return None
    if len(files) > _MAX_SOURCE_SNAPSHOT_FILES:
        errors.append("source snapshot contains too many files")
        return None

    entries: list[tuple[str, bytes]] = []
    total_bytes = 0
    previous: str | None = None
    for index, item in enumerate(files):
        if not isinstance(item, dict):
            errors.append(f"source snapshot files[{index}] is not an object")
            continue
        relative_value = item.get("path")
        if not isinstance(relative_value, str):
            errors.append(f"source snapshot files[{index}].path is not a string")
            continue
        relative = Path(relative_value)
        if (
            not relative_value
            or "\\" in relative_value
            or relative.is_absolute()
            or ".." in relative.parts
            or relative.as_posix() != relative_value
            or relative.suffix != ".py"
        ):
            errors.append(f"unsafe source snapshot path: {relative_value!r}")
            continue
        if previous is not None and relative_value <= previous:
            errors.append("source snapshot paths are not unique and strictly sorted")
            continue
        previous = relative_value
        encoded = item.get("content_base64")
        if not isinstance(encoded, str):
            errors.append(f"source snapshot content is not base64 text: {relative_value}")
            continue
        try:
            content = base64.b64decode(encoded, validate=True)
        except (ValueError, binascii.Error) as exc:
            errors.append(f"invalid source snapshot base64: {relative_value}: {exc}")
            continue
        total_bytes += len(content)
        if total_bytes > _MAX_SOURCE_SNAPSHOT_BYTES:
            errors.append("source snapshot decoded bytes exceed verifier limit")
            return None
        if item.get("size_bytes") != len(content):
            errors.append(f"source snapshot size mismatch: {relative_value}")
        if item.get("sha256") != sha256_bytes(content):
            errors.append(f"source snapshot file hash mismatch: {relative_value}")
        entries.append((relative_value, content))

    if snapshot.get("file_count") != len(files):
        errors.append("source snapshot file_count mismatch")
    if snapshot.get("total_source_bytes") != total_bytes:
        errors.append("source snapshot total_source_bytes mismatch")
    if len(entries) != len(files):
        return None
    try:
        actual = sha256_source_entries(entries)
    except Exception as exc:
        errors.append(f"source snapshot aggregate hash failed: {type(exc).__name__}: {exc}")
        return None
    if snapshot.get("code_sha256") != actual:
        errors.append("source snapshot code_sha256 mismatch")
    if expected_code_hash != actual:
        errors.append("code_sha256 mismatch: embedded source snapshot does not match manifest")
    return actual


def verify_run(run_dir: Path, package_root: Path | None = None) -> dict[str, Any]:
    """Recompute manifest-bound hashes, paths, sizes, and finite-value gates."""
    root = run_dir.resolve()
    errors: list[str] = []
    checks: dict[str, Any] = {}
    manifest_path = root / "manifest.json"
    if not root.is_dir():
        return {"status": "FAILED", "run_dir": str(root), "checks": {}, "errors": ["run directory does not exist"]}
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except Exception as exc:
        return {
            "status": "FAILED",
            "run_dir": str(root),
            "checks": {},
            "errors": [f"manifest cannot be read: {type(exc).__name__}: {exc}"],
        }
    if not isinstance(manifest, dict):
        errors.append("manifest root is not an object")
        manifest = {}
    _check_finite_json(manifest, "manifest", errors)
    run_id = manifest.get("run_id")
    if not isinstance(run_id, str) or not _RUN_ID_PATTERN.fullmatch(run_id):
        errors.append("manifest run_id is not canonical")
    elif run_id != root.name:
        errors.append("manifest run_id does not match the run directory name")
    if manifest.get("status") not in {"RUNNING", "COMPLETE", "FAILED"}:
        errors.append("manifest status is not recognized")
    if manifest.get("status") == "COMPLETE":
        for field in ("code_sha256", "config_sha256", "input_sha256"):
            value = manifest.get(field)
            if not isinstance(value, str) or not _SHA256_PATTERN.fullmatch(value):
                errors.append(f"complete manifest has invalid {field}")

    evidence = manifest.get("evidence_index", [])
    if not isinstance(evidence, list):
        errors.append("evidence_index is not a list")
        evidence = []
    verified_paths: dict[str, Path] = {}
    for index, item in enumerate(evidence):
        if not isinstance(item, dict):
            errors.append(f"evidence_index[{index}] is not an object")
            continue
        relative = item.get("path")
        if relative in verified_paths:
            errors.append(f"duplicate evidence path: {relative}")
            continue
        artifact, path_error = _safe_artifact(root, relative)
        if path_error:
            errors.append(path_error)
            continue
        assert artifact is not None and isinstance(relative, str)
        verified_paths[relative] = artifact
        if artifact.stat().st_size != item.get("size_bytes"):
            errors.append(f"evidence size mismatch: {relative}")
        if sha256_file(artifact) != item.get("sha256"):
            errors.append(f"evidence sha256 mismatch: {relative}")
    checks["evidence_files_verified"] = len(verified_paths)

    code_root = package_root.resolve() if package_root is not None else Path(__file__).resolve().parent
    snapshot_candidates = [
        path
        for item, path in (
            (item, verified_paths.get(item.get("path")))
            for item in evidence
            if isinstance(item, dict)
        )
        if item.get("kind") == "python_source_snapshot" and path is not None
    ]
    if len(snapshot_candidates) > 1:
        errors.append("Python source snapshot evidence is ambiguous")
    elif len(snapshot_candidates) == 1:
        embedded_hash = _verify_source_snapshot(
            snapshot_candidates[0], manifest.get("code_sha256"), errors
        )
        checks["code_verification_mode"] = "embedded_source_snapshot"
        checks["code_sha256"] = embedded_hash
        try:
            current_hash = sha256_source_tree(code_root)
            checks["current_checkout_code_sha256"] = current_hash
            checks["current_checkout_matches_run"] = current_hash == manifest.get("code_sha256")
        except Exception as exc:
            checks["current_checkout_code_sha256"] = None
            checks["current_checkout_matches_run"] = None
            checks["current_checkout_check_error"] = f"{type(exc).__name__}: {exc}"
    else:
        checks["code_verification_mode"] = "legacy_current_checkout_fallback"
        try:
            current_hash = sha256_source_tree(code_root)
            checks["code_sha256"] = current_hash
            checks["current_checkout_code_sha256"] = current_hash
            checks["current_checkout_matches_run"] = current_hash == manifest.get("code_sha256")
            if current_hash != manifest.get("code_sha256"):
                errors.append("code_sha256 mismatch")
        except Exception as exc:
            errors.append(f"code hash could not be recomputed: {type(exc).__name__}: {exc}")

    source_candidates = [
        path for item, path in ((item, verified_paths.get(item.get("path"))) for item in evidence if isinstance(item, dict))
        if item.get("kind") == "source_config" and path is not None
    ]
    if manifest.get("source_config_sha256") is not None:
        if len(source_candidates) != 1:
            errors.append("source config evidence is missing or ambiguous")
        elif sha256_file(source_candidates[0]) != manifest.get("source_config_sha256"):
            errors.append("source_config_sha256 mismatch")

    normalized_path = verified_paths.get("config.normalized.json")
    if manifest.get("config_sha256") is not None:
        if normalized_path is None:
            errors.append("normalized config evidence is missing")
        else:
            try:
                normalized = json.loads(normalized_path.read_text(encoding="utf-8"))
                actual = sha256_bytes(canonical_json_bytes(normalized))
                checks["config_sha256"] = actual
                if actual != manifest.get("config_sha256"):
                    errors.append("config_sha256 mismatch")
            except Exception as exc:
                errors.append(f"normalized config cannot be verified: {type(exc).__name__}: {exc}")

    initial_path = verified_paths.get("initial_inputs.npz")
    if manifest.get("input_sha256") is not None:
        if initial_path is None:
            errors.append("initial input evidence is missing")
        else:
            try:
                with np.load(initial_path, allow_pickle=False) as archive:
                    arrays = {name: archive[name] for name in archive.files}
                actual_input, actual_per_array = hash_arrays(arrays)
                checks["input_sha256"] = actual_input
                if actual_input != manifest.get("input_sha256"):
                    errors.append("input_sha256 mismatch")
                if actual_per_array != manifest.get("input_hashes"):
                    errors.append("input_hashes mismatch")
            except Exception as exc:
                errors.append(f"initial input archive cannot be verified: {type(exc).__name__}: {exc}")

    for relative, artifact in verified_paths.items():
        suffix = artifact.suffix.lower()
        try:
            if suffix == ".json":
                parsed = json.loads(artifact.read_text(encoding="utf-8"))
                _check_finite_json(parsed, relative, errors)
            elif suffix == ".npz":
                with np.load(artifact, allow_pickle=False) as archive:
                    for name in archive.files:
                        array = archive[name]
                        if array.dtype.kind in "fc" and not np.all(np.isfinite(array)):
                            errors.append(f"non-finite NPZ array: {relative}:{name}")
        except Exception as exc:
            errors.append(f"artifact content cannot be verified {relative}: {type(exc).__name__}: {exc}")

    return {
        "status": "VERIFIED" if not errors else "FAILED",
        "run_dir": str(root),
        "run_id": manifest.get("run_id"),
        "manifest_status": manifest.get("status"),
        "checks": checks,
        "errors": errors,
    }
