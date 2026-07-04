"""Log a run's params, metrics, and artifact references to MLflow.

Defaults to a local sqlite backend (``sqlite:///<project>/mlflow.db``) with a
project-local artifact dir, so Phase 1 needs no running server. (MLflow 3
deprecated the plain ``file://`` store.) Set ``MLFLOW_TRACKING_URI`` to point
at a real tracking server (Phase 3 docker-compose) without changing this code.
"""

from __future__ import annotations

import os
from pathlib import Path

from pipeline import PROJECT_ROOT
from pipeline.config import RunConfig
from pipeline.metrics import RunMetrics

# Config fields logged as MLflow params.
_PARAM_KEYS = (
    "run_id",
    "subset",
    "split",
    "workers",
    "model",
    "task_slice",
    "cost_limit",
    "dataset_name",
)

# Small files worth attaching directly to the MLflow run (never trajectories
# or per-instance logs, which can be large).
_ARTIFACT_FILES = (
    "config.json",
    "metrics.json",
    "manifest.json",
    "run-eval/reports/summary.json",
)


def _tracking_uri() -> str:
    return os.getenv("MLFLOW_TRACKING_URI") or f"sqlite:///{PROJECT_ROOT / 'mlflow.db'}"


def _ensure_experiment(mlflow, name: str, tracking_uri: str) -> None:
    """Create the experiment if it's new.

    For a local (file/sqlite) backend we pin a project-local artifact dir; for
    a remote tracking server we let the server decide the artifact root (it
    proxies artifact uploads over HTTP), so no local path is imposed.
    """
    if mlflow.get_experiment_by_name(name) is None:
        kwargs = {}
        if not tracking_uri.startswith("http"):
            kwargs["artifact_location"] = f"file://{PROJECT_ROOT / 'mlartifacts'}"
        mlflow.create_experiment(name, **kwargs)
    mlflow.set_experiment(name)


def log_mlflow_run(cfg: RunConfig, metrics: RunMetrics, run_dir: Path) -> str:
    """Log one MLflow run; return the MLflow run_id."""
    import mlflow

    run_dir = Path(run_dir)
    cfg_dict = cfg.to_dict()
    tracking_uri = _tracking_uri()
    mlflow.set_tracking_uri(tracking_uri)
    _ensure_experiment(mlflow, os.getenv("MLFLOW_EXPERIMENT", "swebench-eval"), tracking_uri)

    with mlflow.start_run(run_name=cfg.run_id) as active:
        mlflow.log_params({k: cfg_dict[k] for k in _PARAM_KEYS if cfg_dict.get(k) is not None})
        mlflow.log_metrics(metrics.numeric())
        mlflow.set_tag("artifacts_path", str(run_dir.resolve()))
        mlflow.set_tag("pipeline_run_id", cfg.run_id)

        for rel in _ARTIFACT_FILES:
            path = run_dir / rel
            if path.exists():
                mlflow.log_artifact(str(path))

        mlflow_run_id = active.info.run_id

    print(f"[mlflow] logged run {mlflow_run_id} to {_tracking_uri()}", flush=True)
    return mlflow_run_id
