"""Command-line entry point for bounded prototype simulations."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import platform
import sys
import time
import traceback
from typing import Any

import numpy as np

from . import __version__
from .artifacts import (
    build_source_snapshot,
    canonical_json_bytes,
    evidence_entry,
    reserve_run_dir,
    sha256_bytes,
    sha256_source_tree,
    write_json,
    write_metrics_csv,
)
from .config import SimulationConfig
from .domain import generate_synthetic_domain, hash_arrays
from .model import UrbanMicroclimateModel
from .verification import verify_run


MODEL_SCOPE = (
    "Deterministic research prototype using simplified explicit voxel transport "
    "and surface-budget equations; not validated CFD or a forecasting product."
)


def _load_config(path: Path) -> tuple[SimulationConfig, dict[str, Any]]:
    text = path.read_text(encoding="utf-8")
    suffix = path.suffix.lower()
    if suffix in {".yaml", ".yml"}:
        try:
            import yaml
        except ImportError as exc:
            raise RuntimeError(
                "YAML runtime config requires PyYAML; install the declared project dependencies"
            ) from exc
        raw = yaml.safe_load(text)
        format_name = "YAML"
    elif suffix == ".json":
        raw = json.loads(text)
        format_name = "JSON"
    else:
        raise ValueError("runtime config filename must end in .json, .yaml, or .yml")
    if not isinstance(raw, dict):
        raise ValueError(f"{format_name} runtime configuration root must be an object/mapping")
    try:
        config = SimulationConfig.from_dict(raw)
    except (ValueError, TypeError) as exc:
        raise ValueError(
            f"{format_name} parsed successfully but is not compatible with the synthetic MVP "
            f"runtime structure: {exc}"
        ) from exc
    return config, raw


def _manifest_base(
    run_id: str,
    config: SimulationConfig | None,
    config_hash: str | None,
    source_config: Path,
) -> dict[str, Any]:
    return {
        "schema_version": "0.1",
        "run_id": run_id,
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "status": "RUNNING",
        "failure_reason": None,
        "model_scope": MODEL_SCOPE,
        "seed": None if config is None else config.seed,
        "source_config": str(source_config.resolve()),
        "source_config_sha256": None,
        "config_sha256": config_hash,
        "code_sha256": None,
        "code_hash_scope": "urban_microclimate package tree, regular *.py files only",
        "code_hash_algorithm": (
            "SHA-256 urban-microclimate-python-tree-v1 over sorted relative POSIX path "
            "and unsigned 8-byte lengths plus exact file bytes"
        ),
        "input_sha256": None,
        "input_hashes": {},
        "stability": None,
        "software": {
            "package": "urban-microclimate-mvp",
            "version": __version__,
            "python": platform.python_version(),
            "numpy": np.__version__,
        },
        "evidence_index": [],
    }


def _run_dir_regular_bytes(run_dir: Path) -> int:
    total = 0
    for path in run_dir.rglob("*"):
        if path.is_symlink():
            raise RuntimeError(f"run directory contains a symbolic link: {path.name}")
        if path.is_file():
            total += path.stat().st_size
    return total


def _enforce_disk_budget(run_dir: Path, max_disk_bytes: int | None) -> int:
    actual = _run_dir_regular_bytes(run_dir)
    if max_disk_bytes is not None and actual > max_disk_bytes:
        raise RuntimeError(
            f"actual run-directory bytes {actual} exceed max_disk_bytes {max_disk_bytes}"
        )
    return actual


def _enforce_deadline(deadline_monotonic: float | None, context: str) -> None:
    if deadline_monotonic is not None and time.monotonic() >= deadline_monotonic:
        raise TimeoutError(f"cooperative wall-clock deadline exceeded at {context}")


def execute(
    config_path: Path,
    output_root: Path,
    *,
    deadline_monotonic: float | None = None,
    max_disk_bytes: int | None = None,
) -> Path:
    if deadline_monotonic is not None and (
        isinstance(deadline_monotonic, bool)
        or not isinstance(deadline_monotonic, (int, float))
        or not np.isfinite(deadline_monotonic)
    ):
        raise ValueError("deadline_monotonic must be a finite monotonic timestamp")
    if max_disk_bytes is not None and (
        isinstance(max_disk_bytes, bool) or not isinstance(max_disk_bytes, int) or max_disk_bytes < 1
    ):
        raise ValueError("max_disk_bytes must be a positive integer when supplied")
    run_id, run_dir = reserve_run_dir(output_root)
    manifest_path = run_dir / "manifest.json"
    manifest = _manifest_base(run_id, None, None, config_path)
    manifest["resource_controls"] = {
        "cooperative_deadline_supplied": deadline_monotonic is not None,
        "max_disk_bytes": max_disk_bytes,
        "scope": (
            "cooperative in-process deadline and actual run-directory byte checks; "
            "not container-level hard quotas"
        ),
    }
    evidence: list[dict[str, Any]] = []
    try:
        _enforce_deadline(deadline_monotonic, "run initialization")
        write_json(manifest_path, manifest)
        _enforce_disk_budget(run_dir, max_disk_bytes)
        package_root = Path(__file__).resolve().parent
        embedded_source = build_source_snapshot(package_root)
        initial_code_hash = str(embedded_source["code_sha256"])
        manifest["code_sha256"] = initial_code_hash
        source_tree_snapshot = run_dir / "source_snapshot.json"
        write_json(source_tree_snapshot, embedded_source)
        _enforce_disk_budget(run_dir, max_disk_bytes)
        evidence.append(
            evidence_entry(run_dir, source_tree_snapshot, "python_source_snapshot")
        )
        source_bytes = config_path.read_bytes()
        manifest["source_config_sha256"] = sha256_bytes(source_bytes)
        source_suffix = config_path.suffix.lower()
        if source_suffix not in {".json", ".yaml", ".yml"}:
            source_suffix = ".txt"
        source_snapshot = run_dir / f"source_config{source_suffix}"
        source_snapshot.write_bytes(source_bytes)
        _enforce_disk_budget(run_dir, max_disk_bytes)
        evidence.append(evidence_entry(run_dir, source_snapshot, "source_config"))
        config, _raw = _load_config(config_path)
        normalized = config.to_dict()
        config_bytes = canonical_json_bytes(normalized)
        config_hash = sha256_bytes(config_bytes)
        manifest.update({"seed": config.seed, "config_sha256": config_hash})
        write_json(manifest_path, manifest)
        _enforce_disk_budget(run_dir, max_disk_bytes)
        config_snapshot = run_dir / "config.normalized.json"
        write_json(config_snapshot, normalized)
        _enforce_disk_budget(run_dir, max_disk_bytes)
        evidence.append(evidence_entry(run_dir, config_snapshot, "normalized_config"))

        domain = generate_synthetic_domain(config)
        _enforce_deadline(deadline_monotonic, "synthetic domain generation")
        input_hash, input_hashes = hash_arrays(domain.arrays_for_hash())
        initial_path = run_dir / "initial_inputs.npz"
        np.savez_compressed(initial_path, **domain.arrays_for_hash())
        _enforce_disk_budget(run_dir, max_disk_bytes)
        evidence.append(evidence_entry(run_dir, initial_path, "synthetic_input_fields"))
        input_summary_path = run_dir / "input_summary.json"
        write_json(
            input_summary_path,
            {
                "input_sha256": input_hash,
                "input_hashes": input_hashes,
                "grid_shape_zyx": list(domain.air.shape),
                "air_cells": int(np.count_nonzero(domain.air)),
                "solid_cells": int(np.count_nonzero(domain.solid)),
                "surface_cells": int(np.count_nonzero(domain.surface)),
                "synthetic": True,
            },
        )
        _enforce_disk_budget(run_dir, max_disk_bytes)
        evidence.append(evidence_entry(run_dir, input_summary_path, "input_summary"))

        model = UrbanMicroclimateModel(config, domain)
        result = model.run(deadline_monotonic=deadline_monotonic)
        _enforce_deadline(deadline_monotonic, "model completion")
        metrics_json = run_dir / "metrics.json"
        metrics_csv = run_dir / "metrics.csv"
        write_json(metrics_json, result.metrics)
        _enforce_disk_budget(run_dir, max_disk_bytes)
        write_metrics_csv(metrics_csv, result.metrics)
        _enforce_disk_budget(run_dir, max_disk_bytes)
        evidence.append(evidence_entry(run_dir, metrics_json, "temperature_evaporation_metrics"))
        evidence.append(evidence_entry(run_dir, metrics_csv, "temperature_evaporation_table"))
        final_state = run_dir / "final_state.npz"
        np.savez_compressed(final_state, **model.state_arrays())
        _enforce_disk_budget(run_dir, max_disk_bytes)
        evidence.append(evidence_entry(run_dir, final_state, "final_voxel_state"))

        water_budget_path = run_dir / "water_budget.json"
        energy_budget_path = run_dir / "surface_energy_budget.json"
        aggregates_path = run_dir / "aggregates.json"
        write_json(water_budget_path, result.water_budget)
        _enforce_disk_budget(run_dir, max_disk_bytes)
        write_json(energy_budget_path, result.surface_energy_budget)
        _enforce_disk_budget(run_dir, max_disk_bytes)
        write_json(aggregates_path, result.aggregates)
        _enforce_disk_budget(run_dir, max_disk_bytes)
        evidence.append(evidence_entry(run_dir, water_budget_path, "global_water_budget"))
        evidence.append(
            evidence_entry(run_dir, energy_budget_path, "simplified_surface_energy_budget")
        )
        evidence.append(evidence_entry(run_dir, aggregates_path, "minute_hour_day_aggregates"))
        for scale, product in result.aggregates.items():
            aggregate_csv = run_dir / f"aggregates_{scale}.csv"
            write_metrics_csv(aggregate_csv, product["records"])
            _enforce_disk_budget(run_dir, max_disk_bytes)
            evidence.append(
                evidence_entry(run_dir, aggregate_csv, f"{scale}_aggregate_table")
            )

        final_code_hash = sha256_source_tree(package_root)
        _enforce_deadline(deadline_monotonic, "artifact and source-hash completion")
        if final_code_hash != initial_code_hash:
            raise RuntimeError("Python source tree changed during the simulation run")

        manifest.update(
            {
                "status": "COMPLETE",
                "completed_at_utc": datetime.now(timezone.utc).isoformat(),
                "input_sha256": input_hash,
                "input_hashes": input_hashes,
                "code_sha256": final_code_hash,
                "stability": result.stability,
                "evidence_index": evidence,
            }
        )
        write_json(manifest_path, manifest)
        _enforce_disk_budget(run_dir, max_disk_bytes)
        return run_dir
    except Exception as exc:
        manifest.update(
            {
                "status": "FAILED",
                "completed_at_utc": datetime.now(timezone.utc).isoformat(),
                "failure_reason": f"{type(exc).__name__}: {exc}",
                "evidence_index": evidence,
            }
        )
        write_json(manifest_path, manifest)
        # Attach the run directory so callers can locate the preserved failed
        # manifest without parsing stderr.
        setattr(exc, "run_dir", run_dir)
        raise


def doctor(config_path: Path) -> dict[str, Any]:
    config, _raw = _load_config(config_path)
    domain = generate_synthetic_domain(config)
    input_hash, _ = hash_arrays(domain.arrays_for_hash())
    return {
        "status": "OK",
        "model_scope": MODEL_SCOPE,
        "config": str(config_path.resolve()),
        "seed": config.seed,
        "input_sha256": input_hash,
        "grid_shape_zyx": list(domain.air.shape),
        "stability": config.stability_report(),
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="urban-microclimate")
    subparsers = parser.add_subparsers(dest="command", required=True)
    doctor_parser = subparsers.add_parser("doctor", help="validate configuration and stability")
    doctor_parser.add_argument("--config", type=Path, required=True)
    run_parser = subparsers.add_parser("run", help="run the deterministic prototype")
    run_parser.add_argument("--config", type=Path, required=True)
    run_parser.add_argument("--output-dir", type=Path, default=Path("runs"))
    verify_parser = subparsers.add_parser("verify", help="recompute hashes and finite-value gates")
    verify_parser.add_argument("--run-dir", type=Path, required=True)
    preflight_parser = subparsers.add_parser(
        "asset-preflight", help="read-only asset manifest/path/hash/finite-value checks"
    )
    preflight_parser.add_argument("--manifest", type=Path, required=True)
    preflight_parser.add_argument("--asset-root", type=Path)
    preflight_parser.add_argument("--max-asset-bytes", type=int, default=64 * 1024 * 1024)
    preflight_parser.add_argument("--max-total-bytes", type=int, default=256 * 1024 * 1024)
    preflight_parser.add_argument(
        "--fetch", action="store_true", help="reserved; currently refuses without downloading"
    )
    bridge_parser = subparsers.add_parser(
        "bridge-run", help="execute an explicitly bounded synthetic RunRequest/Scenario"
    )
    bridge_parser.add_argument("--request", type=Path, required=True)
    bridge_parser.add_argument("--project-root", type=Path, default=Path("."))
    bridge_parser.add_argument("--output-dir", type=Path, default=Path("runs"))
    pilot_parser = subparsers.add_parser(
        "pilot-adapt", help="offline Shipai real-data normalization/QC; never runs the model"
    )
    pilot_parser.add_argument("--manifest", type=Path, required=True)
    pilot_parser.add_argument("--project-root", type=Path, default=Path("."))
    pilot_parser.add_argument(
        "--output-dir",
        type=Path,
        help="optional existing directory for fixed-name normalized bundle and QC report",
    )
    height_parser = subparsers.add_parser(
        "height-candidate-adapt",
        help="offline 3D-GloBFP/Overture candidate overlap QC; never writes target heights",
    )
    height_parser.add_argument("--candidate", type=Path, required=True)
    height_parser.add_argument("--project-root", type=Path, default=Path("."))
    height_parser.add_argument(
        "--output-dir",
        type=Path,
        help="optional existing directory; fixed artifacts are exclusive-created",
    )
    sensitivity_parser = subparsers.add_parser(
        "sensitivity-doctor",
        help="read-only frozen target sensitivity contract/resource preflight",
    )
    sensitivity_parser.add_argument("--spec", type=Path, required=True)
    sensitivity_parser.add_argument("--result", type=Path)
    sensitivity_parser.add_argument("--project-root", type=Path, default=Path("."))
    serve_parser = subparsers.add_parser("serve", help="serve the optional synchronous HTTP API")
    serve_parser.add_argument("--host", default="127.0.0.1")
    serve_parser.add_argument("--port", type=int, default=8000)
    serve_parser.add_argument("--output-dir", type=Path, default=Path("runs"))
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "serve":
            try:
                import uvicorn
            except ImportError as exc:
                raise RuntimeError(
                    "service dependencies are missing; install with "
                    "`pip install -e '.[service]'`"
                ) from exc
            from .service import create_app

            uvicorn.run(create_app(args.output_dir), host=args.host, port=args.port)
            return 0
        if args.command == "doctor":
            print(json.dumps(doctor(args.config), indent=2, sort_keys=True))
            return 0
        if args.command == "verify":
            report = verify_run(args.run_dir)
            print(json.dumps(report, indent=2, sort_keys=True))
            return 0 if report["status"] == "VERIFIED" else 3
        if args.command == "asset-preflight":
            from .asset_preflight import preflight_asset_manifest

            report = preflight_asset_manifest(
                args.manifest,
                asset_root=args.asset_root,
                max_asset_bytes=args.max_asset_bytes,
                max_total_bytes=args.max_total_bytes,
                fetch=args.fetch,
            )
            print(json.dumps(report, indent=2, sort_keys=True))
            return 0 if report["outcome"] == "PASSED" else 4
        if args.command == "bridge-run":
            from .bridge import execute_run_request

            report = execute_run_request(args.request, args.output_dir, args.project_root)
            print(json.dumps(report, indent=2, sort_keys=True))
            return 0 if report["outcome"] == "SUCCEEDED" else 5
        if args.command == "pilot-adapt":
            from .pilot_adapter import (
                PilotAdapterError,
                adapt_shipai_pilot,
                write_adapter_artifacts,
            )

            try:
                report = adapt_shipai_pilot(args.manifest, args.project_root)
                if args.output_dir is not None:
                    report["artifact_output"] = write_adapter_artifacts(
                        report, args.output_dir
                    )
            except (PilotAdapterError, OSError) as exc:
                print(
                    json.dumps(
                        {
                            "adapter_status": "QC_FAILED",
                            "simulation_eligibility": "BLOCKED_QC_FAILURE",
                            "network_access_performed": False,
                            "model_invoked": False,
                            "run_created": False,
                            "errors": [str(exc)],
                        },
                        indent=2,
                        sort_keys=True,
                    )
                )
                return 7
            print(json.dumps(report, indent=2, sort_keys=True))
            return 6
        if args.command == "height-candidate-adapt":
            from .height_candidate_adapter import (
                HeightCandidateError,
                adapt_height_candidate,
                write_height_candidate_artifacts,
            )

            try:
                report = adapt_height_candidate(args.candidate, args.project_root)
                if args.output_dir is not None:
                    report["artifact_output"] = write_height_candidate_artifacts(
                        report, args.output_dir
                    )
                # The full source geometries are an optional artifact, not useful
                # in terminal output. Their exact digest/bytes remain reported.
                report.pop("source_footprint_subset", None)
            except (HeightCandidateError, OSError) as exc:
                print(
                    json.dumps(
                        {
                            "adapter_status": "QC_FAILED",
                            "simulation_eligibility": "BLOCKED_CANDIDATE_ONLY",
                            "network_access_performed": False,
                            "model_invoked": False,
                            "run_created": False,
                            "target_writeback_performed": False,
                            "errors": [str(exc)],
                        },
                        indent=2,
                        sort_keys=True,
                    )
                )
                return 9
            print(json.dumps(report, indent=2, sort_keys=True))
            return 8
        if args.command == "sensitivity-doctor":
            from .sensitivity_doctor import (
                SensitivityDoctorError,
                failure_report,
                sensitivity_doctor,
            )

            try:
                report = sensitivity_doctor(args.spec, args.project_root, args.result)
            except (SensitivityDoctorError, OSError) as exc:
                print(json.dumps(failure_report(exc), indent=2, sort_keys=True))
                return 10
            print(json.dumps(report, indent=2, sort_keys=True))
            return 0
        run_dir = execute(args.config, args.output_dir)
        manifest = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
        print(json.dumps({"run_id": manifest["run_id"], "status": manifest["status"], "run_dir": str(run_dir)}, indent=2))
        return 0
    except Exception as exc:
        print(f"ERROR: {type(exc).__name__}: {exc}", file=sys.stderr)
        if "--debug" in sys.argv:
            traceback.print_exc()
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
