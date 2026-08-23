"""Optional synchronous FastAPI wrapper around the deterministic CLI engine.

The API is intentionally small.  It is suitable for a bounded prototype on a
trusted network, not public production deployment: it has no authentication,
queue, resource quota, or distributed scheduler.
"""

from __future__ import annotations

import json
from pathlib import Path
import re
import tempfile
from typing import Any

from . import __version__
from .cli import MODEL_SCOPE, execute


_RUN_ID = re.compile(r"^micro-[0-9TZ]+-[0-9a-f]{6}$")


def read_result_metadata(output_root: Path, run_id: str) -> dict[str, Any]:
    """Read one run manifest without allowing path traversal."""
    if not _RUN_ID.fullmatch(run_id):
        raise ValueError("invalid run_id")
    root = output_root.resolve()
    manifest_path = (root / run_id / "manifest.json").resolve()
    if manifest_path.parent.parent != root:
        raise ValueError("invalid run path")
    if not manifest_path.is_file():
        raise FileNotFoundError(run_id)
    return json.loads(manifest_path.read_text(encoding="utf-8"))


def create_app(output_root: Path | str = Path("runs")):
    """Create the optional FastAPI application.

    Importing the numerical package does not require FastAPI.  Calling this
    factory without the service extra raises a concise installation error.
    """
    try:
        from fastapi import FastAPI, HTTPException
    except ImportError as exc:  # pragma: no cover - depends on environment
        raise RuntimeError(
            "FastAPI is not installed; install with `pip install -e '.[service]'`"
        ) from exc

    root = Path(output_root).resolve()
    root.mkdir(parents=True, exist_ok=True)
    app = FastAPI(title="Urban Microclimate MVP", version=__version__)

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "model_scope": MODEL_SCOPE}

    @app.post("/runs")
    def submit_synthetic_run(config: dict[str, Any]) -> dict[str, Any]:
        # The same parser, validator, stability gates, and artifact writer as
        # the CLI are used.  Execution is synchronous by design in this MVP.
        request_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w", suffix=".json", prefix="microclimate-request-", delete=False, encoding="utf-8"
            ) as handle:
                json.dump(config, handle)
                request_path = Path(handle.name)
            run_dir = execute(request_path, root)
            return read_result_metadata(root, run_dir.name)
        except (ValueError, TypeError, json.JSONDecodeError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"run failed: {type(exc).__name__}: {exc}") from exc
        finally:
            if request_path is not None:
                request_path.unlink(missing_ok=True)

    @app.get("/runs/{run_id}")
    def result_metadata(run_id: str) -> dict[str, Any]:
        try:
            return read_result_metadata(root, run_id)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail="run not found") from exc

    return app
