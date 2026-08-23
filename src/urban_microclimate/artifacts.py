"""Immutable-style run directories, hashes, manifests, and evidence indexes."""

from __future__ import annotations

import base64
import csv
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import secrets
from typing import Any

import numpy as np


def canonical_json_bytes(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _source_tree_entries(package_root: Path) -> list[tuple[str, bytes]]:
    root = package_root.resolve()
    paths = sorted(
        (path for path in root.rglob("*.py") if path.is_file() and not path.is_symlink()),
        key=lambda path: path.relative_to(root).as_posix(),
    )
    if not paths:
        raise ValueError(f"no Python source files found below {root}")
    return [(path.relative_to(root).as_posix(), path.read_bytes()) for path in paths]


def sha256_source_entries(entries: list[tuple[str, bytes]]) -> str:
    """Apply the v1 deterministic source-tree hash to validated entries."""
    if not entries:
        raise ValueError("source entries cannot be empty")
    digest = hashlib.sha256(b"urban-microclimate-python-tree-v1\0")
    previous: str | None = None
    for relative_value, content in entries:
        relative = Path(relative_value)
        if (
            not relative_value
            or "\\" in relative_value
            or relative.is_absolute()
            or ".." in relative.parts
            or relative.as_posix() != relative_value
            or relative.suffix != ".py"
        ):
            raise ValueError(f"unsafe source snapshot path: {relative_value!r}")
        if previous is not None and relative_value <= previous:
            raise ValueError("source snapshot paths must be unique and strictly sorted")
        previous = relative_value
        relative_bytes = relative_value.encode("utf-8")
        digest.update(len(relative_bytes).to_bytes(8, "big"))
        digest.update(relative_bytes)
        digest.update(len(content).to_bytes(8, "big"))
        digest.update(content)
    return digest.hexdigest()


def sha256_source_tree(package_root: Path) -> str:
    """Hash the deterministic Python source tree rooted at ``package_root``.

    Algorithm ``urban-microclimate-python-tree-v1`` hashes a fixed domain
    separator followed by each sorted relative POSIX path, its unsigned
    8-byte content length, and its exact bytes.  Only regular ``*.py`` files
    below the resolved package directory are included; caches, environment
    metadata, tests, and run artifacts are deliberately outside the scope.
    """
    return sha256_source_entries(_source_tree_entries(package_root))


def build_source_snapshot(package_root: Path) -> dict[str, Any]:
    """Embed exact package source bytes in a non-extracting JSON snapshot."""
    entries = _source_tree_entries(package_root)
    files = []
    for relative, content in entries:
        files.append(
            {
                "path": relative,
                "size_bytes": len(content),
                "sha256": sha256_bytes(content),
                "content_base64": base64.b64encode(content).decode("ascii"),
            }
        )
    return {
        "schema_version": "1.0",
        "scope": "urban_microclimate package tree, regular non-symlink *.py files only",
        "algorithm_id": "urban-microclimate-python-tree-v1",
        "algorithm": (
            "SHA-256 urban-microclimate-python-tree-v1 over sorted relative POSIX path "
            "and unsigned 8-byte lengths plus exact file bytes"
        ),
        "encoding": "base64 exact bytes; no archive extraction",
        "file_count": len(files),
        "total_source_bytes": sum(item["size_bytes"] for item in files),
        "code_sha256": sha256_source_entries(entries),
        "files": files,
    }


def write_json(path: Path, value: Any) -> None:
    path.write_text(json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")


def new_run_id() -> str:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    return f"micro-{stamp}-{secrets.token_hex(3)}"


def reserve_run_dir(output_root: Path) -> tuple[str, Path]:
    output_root.mkdir(parents=True, exist_ok=True)
    for _ in range(20):
        run_id = new_run_id()
        run_dir = output_root / run_id
        try:
            run_dir.mkdir()
            return run_id, run_dir
        except FileExistsError:
            continue
    raise RuntimeError("could not reserve a unique run directory")


def write_metrics_csv(path: Path, metrics: list[dict[str, Any]]) -> None:
    if not metrics:
        raise ValueError("metrics cannot be empty")
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(metrics[0]))
        writer.writeheader()
        writer.writerows(metrics)


def evidence_entry(run_dir: Path, path: Path, kind: str) -> dict[str, Any]:
    return {
        "path": path.relative_to(run_dir).as_posix(),
        "kind": kind,
        "sha256": sha256_file(path),
        "size_bytes": path.stat().st_size,
    }
