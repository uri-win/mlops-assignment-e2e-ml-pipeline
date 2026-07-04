"""run_agent step: run the mini-swe-agent batch and collect predictions.

Wraps ``mini-extra swebench`` (the batch runner). Writes trajectories +
preds.json into ``runs/<run-id>/run-agent/``.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import yaml

from pipeline import PROJECT_ROOT
from pipeline.config import RunConfig

# mini-swe-agent's DockerEnvironment defaults to a 120s image-pull timeout,
# which fails on cold caches / slow networks / cross-arch emulation of the
# multi-GB SWE-bench images. Give it room; override via env if needed.
DEFAULT_PULL_TIMEOUT = int(os.getenv("PIPELINE_PULL_TIMEOUT", "1800"))


def _builtin_config_path() -> Path:
    """Absolute path to mini-swe-agent's builtin benchmarks/swebench.yaml.

    The sample script referenced ``mini-swe-agent/src/...`` which does not
    exist here, so we resolve the config from the installed package instead.
    """
    from minisweagent.run.benchmarks.swebench import DEFAULT_CONFIG_FILE

    return Path(DEFAULT_CONFIG_FILE)


def _write_config_override(run_agent_dir: Path, cfg: RunConfig) -> Path:
    """Write the config merged on top of the builtin swebench.yaml via ``-c``.

    - ``environment.pull_timeout``: allow slow first-time image pulls.
    - ``agent.cost_limit``: per-agent cost cap, only when a positive limit is
      set (the batch CLI has no ``--cost-limit`` flag, so we express it here).

    Snapshotted into the run dir for provenance.
    """
    override: dict = {"environment": {"pull_timeout": DEFAULT_PULL_TIMEOUT}}
    if cfg.cost_limit and cfg.cost_limit > 0:
        override["agent"] = {"cost_limit": cfg.cost_limit}
    path = run_agent_dir / "config_override.yaml"
    path.write_text(yaml.safe_dump(override, sort_keys=False))
    return path


def run_agent_batch(cfg: RunConfig, run_dir: Path) -> Path:
    """Run the agent batch; return the path to the canonical preds.json."""
    run_dir = Path(run_dir)
    run_agent_dir = run_dir / "run-agent"
    trajectories_dir = run_agent_dir / "trajectories"
    run_agent_dir.mkdir(parents=True, exist_ok=True)

    # Passing -c replaces the default config entirely, so we re-supply the
    # builtin and merge our override on top of it.
    override = _write_config_override(run_agent_dir, cfg)
    config_flags = ["-c", str(_builtin_config_path()), "-c", str(override)]

    cmd = [
        "mini-extra",
        "swebench",
        "--subset",
        cfg.subset,
        "--split",
        cfg.split,
        "--model",
        cfg.model,
        "--slice",
        cfg.task_slice,
        "--workers",
        str(cfg.workers),
        "-o",
        str(trajectories_dir),
        *config_flags,
    ]

    env = {**os.environ, "MSWEA_COST_TRACKING": "ignore_errors"}
    print(f"[run_agent] {' '.join(cmd)}", flush=True)
    subprocess.run(cmd, cwd=PROJECT_ROOT, env=env, check=True)

    # The batch runner writes preds.json inside the -o dir. Promote it to the
    # canonical run-agent/preds.json location documented in the run layout.
    produced = trajectories_dir / "preds.json"
    if not produced.exists():
        raise FileNotFoundError(f"Agent run did not produce {produced}")
    canonical = run_agent_dir / "preds.json"
    shutil.copyfile(produced, canonical)
    print(f"[run_agent] predictions -> {canonical}", flush=True)
    return canonical
