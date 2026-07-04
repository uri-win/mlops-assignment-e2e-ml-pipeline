"""collect_metrics step: distill the SWE-bench summary into metrics.json.

Pure stdlib. Reads the run-eval summary + agent trajectories and produces a
flat, typed, MLflow-friendly metrics object.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from pipeline.config import write_json


@dataclass
class RunMetrics:
    """Headline metrics for a run, serialized to ``metrics.json``."""

    total_instances: int
    submitted_instances: int
    completed_instances: int
    resolved_instances: int
    unresolved_instances: int
    empty_patch_instances: int
    error_instances: int
    resolved_rate: float
    agent_total_cost: float
    agent_api_calls: int
    trajectories: int
    resolved_ids: list[str] = field(default_factory=list)
    unresolved_ids: list[str] = field(default_factory=list)
    submitted_ids: list[str] = field(default_factory=list)
    error_ids: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def numeric(self) -> dict[str, float]:
        """The scalar fields, for MLflow ``log_metrics``."""
        return {
            k: float(v)
            for k, v in asdict(self).items()
            if isinstance(v, (int, float)) and not isinstance(v, bool)
        }


@dataclass
class _AgentCost:
    agent_total_cost: float
    agent_api_calls: int
    trajectories: int


def _load_json(path: Path) -> Any:
    return json.loads(Path(path).read_text())


def _agent_cost(run_dir: Path) -> _AgentCost:
    """Sum instance_cost / api_calls across all agent trajectories."""
    total_cost = 0.0
    total_calls = 0
    n = 0
    traj_root = run_dir / "run-agent" / "trajectories"
    for traj in traj_root.glob("*/*.traj.json"):
        try:
            stats = _load_json(traj).get("info", {}).get("model_stats", {}) or {}
        except (json.JSONDecodeError, OSError):
            continue
        total_cost += float(stats.get("instance_cost", 0) or 0)
        total_calls += int(stats.get("api_calls", 0) or 0)
        n += 1
    return _AgentCost(agent_total_cost=total_cost, agent_api_calls=total_calls, trajectories=n)


def collect_metrics(run_dir: Path) -> RunMetrics:
    """Parse eval outputs into metrics.json and return the typed metrics."""
    run_dir = Path(run_dir)
    summary = _load_json(run_dir / "run-eval" / "reports" / "summary.json")

    submitted = int(summary.get("submitted_instances", 0))
    resolved = int(summary.get("resolved_instances", 0))
    resolved_rate = round(resolved / submitted, 4) if submitted else 0.0
    cost = _agent_cost(run_dir)

    metrics = RunMetrics(
        total_instances=int(summary.get("total_instances", 0)),
        submitted_instances=submitted,
        completed_instances=int(summary.get("completed_instances", 0)),
        resolved_instances=resolved,
        unresolved_instances=int(summary.get("unresolved_instances", 0)),
        empty_patch_instances=int(summary.get("empty_patch_instances", 0)),
        error_instances=int(summary.get("error_instances", 0)),
        resolved_rate=resolved_rate,
        agent_total_cost=cost.agent_total_cost,
        agent_api_calls=cost.agent_api_calls,
        trajectories=cost.trajectories,
        resolved_ids=sorted(summary.get("resolved_ids", [])),
        unresolved_ids=sorted(summary.get("unresolved_ids", [])),
        submitted_ids=sorted(summary.get("submitted_ids", [])),
        error_ids=sorted(summary.get("error_ids", [])),
    )

    write_json(run_dir / "metrics.json", metrics.to_dict())
    print(f"[metrics] resolved {resolved}/{submitted} (rate {metrics.resolved_rate})", flush=True)
    return metrics
