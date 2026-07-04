"""Build manifest.json: a single index of everything in a run folder.

The manifest lets someone reconstruct the whole picture from one file: what
config produced the run, where the inputs/outputs live, headline metrics, and
where the full artifacts are stored (local now; an S3 URI in Phase 2).
"""

from __future__ import annotations

import subprocess
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pipeline.config import RunConfig, write_json
from pipeline.metrics import RunMetrics


@dataclass
class Artifacts:
    """Run-relative pointers to the important files (None when absent)."""

    config: str | None
    predictions: str | None
    trajectories: str | None
    eval_logs: str | None
    eval_summary: str | None
    metrics: str | None


@dataclass
class MetricsSummary:
    resolved_instances: int
    submitted_instances: int
    resolved_rate: float


@dataclass
class Manifest:
    run_id: str
    created_at: str
    manifest_written_at: str
    git_commit: str | None
    config: dict[str, Any]
    metrics: MetricsSummary
    artifacts: Artifacts
    # Local storage now; replaced with an s3:// URI once Phase 2 uploads the
    # run folder to Object Storage.
    artifacts_uri: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _git_commit() -> str | None:
    try:
        out = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=Path(__file__).resolve().parents[1],
            capture_output=True,
            text=True,
            check=True,
        )
        return out.stdout.strip()
    except (subprocess.CalledProcessError, FileNotFoundError):
        return None


def _rel_if_exists(run_dir: Path, rel: str) -> str | None:
    return rel if (run_dir / rel).exists() else None


def build_manifest(run_dir: Path, cfg: RunConfig, metrics: RunMetrics) -> Manifest:
    run_dir = Path(run_dir)

    manifest = Manifest(
        run_id=cfg.run_id,
        created_at=cfg.created_at,
        manifest_written_at=datetime.now(timezone.utc).isoformat(),
        git_commit=_git_commit(),
        config=cfg.to_dict(),
        metrics=MetricsSummary(
            resolved_instances=metrics.resolved_instances,
            submitted_instances=metrics.submitted_instances,
            resolved_rate=metrics.resolved_rate,
        ),
        artifacts=Artifacts(
            config=_rel_if_exists(run_dir, "config.json"),
            predictions=_rel_if_exists(run_dir, "run-agent/preds.json"),
            trajectories=_rel_if_exists(run_dir, "run-agent/trajectories"),
            eval_logs=_rel_if_exists(run_dir, "run-eval/logs"),
            eval_summary=_rel_if_exists(run_dir, "run-eval/reports/summary.json"),
            metrics=_rel_if_exists(run_dir, "metrics.json"),
        ),
        artifacts_uri=str(run_dir.resolve()),
    )

    write_json(run_dir / "manifest.json", manifest.to_dict())
    print(f"[manifest] -> {run_dir / 'manifest.json'}", flush=True)
    return manifest
