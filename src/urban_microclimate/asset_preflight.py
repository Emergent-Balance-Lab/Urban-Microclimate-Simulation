"""Read-only integrity preflight for declared local and remote data assets."""

from __future__ import annotations

import csv
import json
import math
from pathlib import Path
import re
from typing import Any
from urllib.parse import urlsplit
import zipfile

import numpy as np

from .artifacts import sha256_file


PREFLIGHT_STATUS = "PREFLIGHT_ONLY_NOT_SIMULATION"
_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_MEDIA_BY_SUFFIX = {
    ".json": {"application/json"},
    ".geojson": {"application/geo+json", "application/json"},
    ".csv": {"text/csv", "application/csv"},
    ".npy": {"application/x-npy", "application/octet-stream"},
    ".npz": {"application/x-npz", "application/octet-stream"},
}


def _check_content_summary(summary: Any, errors: list[str]) -> None:
    if not isinstance(summary, dict):
        return
    feature_count = summary.get("feature_count")
    if feature_count is not None and (
        isinstance(feature_count, bool) or not isinstance(feature_count, int) or feature_count < 0
    ):
        errors.append("content_summary.feature_count must be a nonnegative integer or null")
    dimensions = summary.get("raster_dimensions")
    if dimensions is not None and (
        not isinstance(dimensions, list)
        or len(dimensions) < 2
        or any(isinstance(value, bool) or not isinstance(value, int) or value < 1 for value in dimensions)
    ):
        errors.append("content_summary.raster_dimensions must contain at least two positive integers")
    completeness = summary.get("attribute_completeness")
    if not isinstance(completeness, list):
        errors.append("content_summary.attribute_completeness must be a list")
        return
    for index, entry in enumerate(completeness):
        label = f"content_summary.attribute_completeness[{index}]"
        if not isinstance(entry, dict):
            errors.append(f"{label} must be an object")
            continue
        non_null = entry.get("non_null_count")
        total = entry.get("total_count")
        fraction = entry.get("fraction")
        for name, value in (("non_null_count", non_null), ("total_count", total)):
            if value is not None and (
                isinstance(value, bool) or not isinstance(value, int) or value < 0
            ):
                errors.append(f"{label}.{name} must be a nonnegative integer or null")
        if fraction is not None and (
            isinstance(fraction, bool)
            or not isinstance(fraction, (int, float))
            or not math.isfinite(float(fraction))
            or not 0.0 <= float(fraction) <= 1.0
        ):
            errors.append(f"{label}.fraction must be finite in [0,1] or null")
        if isinstance(non_null, int) and not isinstance(non_null, bool) and isinstance(total, int) and not isinstance(total, bool):
            if non_null > total:
                errors.append(f"{label}.non_null_count exceeds total_count")
            if fraction is not None and 0 <= non_null <= total:
                expected = 0.0 if total == 0 else non_null / total
                if not math.isclose(float(fraction), expected, rel_tol=1.0e-12, abs_tol=1.0e-12):
                    errors.append(f"{label}.fraction is inconsistent with counts")


def _finite_json(value: Any, location: str, errors: list[str]) -> None:
    if isinstance(value, dict):
        for key, item in value.items():
            _finite_json(item, f"{location}.{key}", errors)
    elif isinstance(value, list):
        for index, item in enumerate(value):
            _finite_json(item, f"{location}[{index}]", errors)
    elif isinstance(value, (int, float)) and not isinstance(value, bool):
        if not math.isfinite(float(value)):
            errors.append(f"non-finite JSON number at {location}")


def _safe_local(root: Path, value: Any) -> tuple[Path | None, str | None]:
    if not isinstance(value, str) or not value or "\\" in value:
        return None, "local_path must be a non-empty POSIX relative path"
    relative = Path(value)
    if relative.is_absolute() or ".." in relative.parts or relative.as_posix() != value:
        return None, f"unsafe local_path: {value!r}"
    candidate = root / relative
    cursor = root
    for part in relative.parts:
        cursor = cursor / part
        if cursor.is_symlink():
            return None, f"local asset path contains a symbolic link: {value}"
    try:
        resolved = candidate.resolve(strict=True)
    except FileNotFoundError:
        return None, f"local asset does not exist: {value}"
    resolved_root = root.resolve()
    if resolved != resolved_root and resolved_root not in resolved.parents:
        return None, f"local asset escapes asset root: {value}"
    if not resolved.is_file():
        return None, f"local asset is not a regular file: {value}"
    return resolved, None


def _check_numeric_array(array: np.ndarray, label: str, errors: list[str]) -> None:
    if array.dtype.hasobject:
        errors.append(f"object dtype is not allowed: {label}")
    elif array.dtype.kind in "fc" and not np.all(np.isfinite(array)):
        errors.append(f"non-finite numeric array: {label}")


def _check_content(path: Path, max_asset_bytes: int, errors: list[str]) -> dict[str, Any]:
    suffix = path.suffix.lower()
    details: dict[str, Any] = {"content_check": "basic_finite_check_not_semantic_validation"}
    if suffix in {".json", ".geojson"}:
        value = json.loads(path.read_text(encoding="utf-8"))
        _finite_json(value, path.name, errors)
        if isinstance(value, dict):
            for key in ("features", "observations", "samples"):
                if isinstance(value.get(key), list):
                    details["observed_feature_count"] = len(value[key])
                    break
            if (
                isinstance(value.get("grid_shape"), list)
                and len(value["grid_shape"]) >= 2
                and all(isinstance(item, int) and not isinstance(item, bool) for item in value["grid_shape"])
            ):
                details["observed_raster_dimensions"] = value["grid_shape"]
    elif suffix == ".csv":
        rows = 0
        with path.open("r", newline="", encoding="utf-8") as handle:
            reader = csv.reader(handle)
            expected_columns: int | None = None
            for row_index, row in enumerate(reader):
                rows += 1
                if expected_columns is None:
                    expected_columns = len(row)
                    if expected_columns == 0:
                        errors.append("CSV first row is empty")
                elif len(row) != expected_columns:
                    errors.append(f"CSV row {row_index + 1} has inconsistent column count")
                for column_index, cell in enumerate(row):
                    stripped = cell.strip()
                    if not stripped:
                        continue
                    try:
                        numeric = float(stripped)
                    except ValueError:
                        continue
                    if not math.isfinite(numeric):
                        errors.append(
                            f"non-finite CSV numeric cell at row {row_index + 1}, "
                            f"column {column_index + 1}"
                        )
        details["csv_rows"] = rows
    elif suffix == ".npy":
        array = np.load(path, allow_pickle=False, mmap_mode="r")
        _check_numeric_array(array, path.name, errors)
        details["arrays"] = [{"name": "array", "shape": list(array.shape), "dtype": str(array.dtype)}]
    elif suffix == ".npz":
        with zipfile.ZipFile(path) as archive:
            infos = archive.infolist()
            if len(infos) > 1024:
                errors.append("NPZ contains too many members")
            uncompressed = 0
            for info in infos:
                member = Path(info.filename)
                if member.is_absolute() or ".." in member.parts or "\\" in info.filename:
                    errors.append(f"unsafe NPZ member path: {info.filename!r}")
                if info.flag_bits & 0x1:
                    errors.append(f"encrypted NPZ member is not allowed: {info.filename}")
                uncompressed += info.file_size
            if uncompressed > max_asset_bytes:
                errors.append(
                    f"NPZ uncompressed bytes {uncompressed} exceed per-asset limit {max_asset_bytes}"
                )
        arrays = []
        if not errors:
            with np.load(path, allow_pickle=False) as archive:
                for name in archive.files:
                    array = archive[name]
                    _check_numeric_array(array, f"{path.name}:{name}", errors)
                    arrays.append({"name": name, "shape": list(array.shape), "dtype": str(array.dtype)})
        details["arrays"] = arrays
    else:
        details["content_check"] = "bytes_hash_media_only_for_unrecognized_suffix"
    return details


def preflight_asset_manifest(
    manifest_path: Path,
    *,
    asset_root: Path | None = None,
    max_asset_bytes: int = 64 * 1024 * 1024,
    max_total_bytes: int = 256 * 1024 * 1024,
    fetch: bool = False,
) -> dict[str, Any]:
    """Inspect asset metadata and local files without starting a simulation."""
    errors: list[str] = []
    results: list[dict[str, Any]] = []
    if fetch:
        errors.append("--fetch is not implemented; no remote content was downloaded")
    if max_asset_bytes < 1 or max_total_bytes < 1:
        errors.append("byte limits must be positive")
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except Exception as exc:
        return {
            "status": PREFLIGHT_STATUS,
            "outcome": "FAILED",
            "manifest": str(manifest_path),
            "assets": [],
            "errors": [f"manifest cannot be read: {type(exc).__name__}: {exc}"],
        }
    if not isinstance(manifest, dict):
        errors.append("asset manifest root must be an object")
        manifest = {}
    _finite_json(manifest, "manifest", errors)
    if manifest.get("path_base") != "manifest_directory":
        errors.append("path_base must be manifest_directory")
    if manifest.get("execution_eligibility") not in {"preflight_only", "runtime_eligible"}:
        errors.append("asset manifest execution_eligibility is invalid")
    assets = manifest.get("assets")
    if not isinstance(assets, list):
        errors.append("asset manifest assets must be a list")
        assets = []
    root = (asset_root or manifest_path.parent).resolve()
    total_local_bytes = 0
    seen: set[str] = set()
    for index, asset in enumerate(assets):
        item_errors: list[str] = []
        if not isinstance(asset, dict):
            errors.append(f"assets[{index}] is not an object")
            continue
        asset_id = asset.get("asset_id")
        if not isinstance(asset_id, str) or not asset_id:
            item_errors.append("asset_id must be a non-empty string")
            asset_id = f"assets[{index}]"
        elif asset_id in seen:
            item_errors.append("duplicate asset_id")
        seen.add(str(asset_id))
        local_value = asset.get("local_path")
        source_uri = asset.get("source_uri")
        if not isinstance(asset.get("role"), str) or not asset.get("role"):
            item_errors.append("role must be a non-empty string")
        if not isinstance(asset.get("media_type"), str) or not asset.get("media_type"):
            item_errors.append("media_type must be a non-empty string")
        if asset.get("release") is not None and not isinstance(asset.get("release"), str):
            item_errors.append("release must be a string or null")
        for object_field in ("query", "spatial", "temporal", "license", "quality", "content_summary"):
            if not isinstance(asset.get(object_field), dict):
                item_errors.append(f"{object_field} metadata must be an object")
        for list_field in ("variables", "limitations"):
            if not isinstance(asset.get(list_field), list) or not asset.get(list_field):
                item_errors.append(f"{list_field} metadata must be a non-empty list")
        _check_content_summary(asset.get("content_summary"), item_errors)
        result: dict[str, Any] = {
            "asset_id": asset_id,
            "role": asset.get("role"),
            "mode": "local" if local_value is not None else "remote_metadata_only",
            "errors": item_errors,
            "release": asset.get("release"),
            "content_summary": asset.get("content_summary"),
        }
        if local_value is None:
            if asset.get("download_status") != "not_downloaded":
                item_errors.append("null local_path requires download_status=not_downloaded")
            if asset.get("bytes") is not None or asset.get("sha256") is not None:
                item_errors.append("not-downloaded remote metadata must have null bytes and sha256")
            parsed = urlsplit(source_uri) if isinstance(source_uri, str) else None
            if parsed is None or parsed.scheme.lower() != "https" or not parsed.netloc:
                item_errors.append("remote source_uri must be an absolute HTTPS URL")
            if parsed is not None and (parsed.username is not None or parsed.password is not None):
                item_errors.append("remote source_uri must not contain credentials")
            result["downloaded"] = False
            result["content_check"] = "metadata_only_no_network_request"
        else:
            if asset.get("download_status") not in {"downloaded_unverified", "verified_local"}:
                item_errors.append("local asset has incompatible download_status")
            path, path_error = _safe_local(root, local_value)
            if path_error:
                item_errors.append(path_error)
            elif path is not None:
                actual_size = path.stat().st_size
                total_local_bytes += actual_size
                result.update(
                    {
                        "resolved_path": str(path),
                        "size_bytes": actual_size,
                        "sha256": sha256_file(path),
                    }
                )
                if actual_size > max_asset_bytes:
                    item_errors.append(
                        f"asset bytes {actual_size} exceed per-asset limit {max_asset_bytes}"
                    )
                declared_size = asset.get("bytes")
                if isinstance(declared_size, bool) or not isinstance(declared_size, int):
                    item_errors.append("local asset bytes metadata must be an integer")
                elif declared_size != actual_size:
                    item_errors.append("local asset bytes metadata mismatch")
                declared_hash = asset.get("sha256")
                if not isinstance(declared_hash, str) or not _SHA256.fullmatch(declared_hash):
                    item_errors.append("local asset sha256 metadata is invalid")
                elif declared_hash != result["sha256"]:
                    item_errors.append("local asset sha256 metadata mismatch")
                media_type = asset.get("media_type")
                allowed = _MEDIA_BY_SUFFIX.get(path.suffix.lower())
                if not isinstance(media_type, str) or not media_type:
                    item_errors.append("local asset media_type metadata is missing")
                elif allowed is not None and media_type.lower() not in allowed:
                    item_errors.append(
                        f"media_type {media_type!r} is inconsistent with {path.suffix.lower()}"
                    )
                if actual_size <= max_asset_bytes:
                    try:
                        result.update(_check_content(path, max_asset_bytes, item_errors))
                    except Exception as exc:
                        item_errors.append(
                            f"local content check failed: {type(exc).__name__}: {exc}"
                        )
                summary = asset.get("content_summary")
                if isinstance(summary, dict):
                    if (
                        "observed_feature_count" in result
                        and summary.get("feature_count") != result["observed_feature_count"]
                    ):
                        item_errors.append("content_summary.feature_count does not match parsed content")
                    if (
                        "observed_raster_dimensions" in result
                        and summary.get("raster_dimensions") != result["observed_raster_dimensions"]
                    ):
                        item_errors.append("content_summary.raster_dimensions does not match parsed content")
        if item_errors:
            errors.extend(f"{asset_id}: {message}" for message in item_errors)
        results.append(result)
    if total_local_bytes > max_total_bytes:
        errors.append(
            f"total local bytes {total_local_bytes} exceed total limit {max_total_bytes}"
        )
    return {
        "status": PREFLIGHT_STATUS,
        "outcome": "PASSED" if not errors else "FAILED",
        "manifest": str(manifest_path.resolve()),
        "manifest_id": manifest.get("manifest_id"),
        "execution_eligibility": manifest.get("execution_eligibility", manifest.get("status")),
        "asset_root": str(root),
        "limits": {
            "max_asset_bytes": max_asset_bytes,
            "max_total_bytes": max_total_bytes,
            "remote_fetch": "disabled_not_implemented",
        },
        "local_bytes_checked": total_local_bytes,
        "assets": results,
        "errors": errors,
    }
