"""run_eval step: evaluate predictions with the SWE-bench harness.

Wraps ``python -m swebench.harness.run_evaluation``. Because ``--report_dir``
is a no-op in swebench 4.1.0 (all output is written relative to CWD), we run
the harness with ``cwd=runs/<run-id>/run-eval/`` so its ``logs/`` tree and the
``<model>.<run_id>.json`` summary land inside the run folder.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

from pipeline.config import RunConfig


def _find_summary_json(run_eval_dir: Path, cfg: RunConfig) -> Path:
    """Locate the harness's top-level ``<model>.<run_id>.json`` summary."""
    expected = run_eval_dir / f"{cfg.model_sanitized}.{cfg.run_id}.json"
    if expected.exists():
        return expected
    # Fallback: the only top-level *.json the harness writes at CWD root.
    candidates = [p for p in run_eval_dir.glob("*.json") if p.is_file()]
    if len(candidates) == 1:
        return candidates[0]
    raise FileNotFoundError(
        f"Could not locate SWE-bench summary json in {run_eval_dir} "
        f"(expected {expected.name}, found {[p.name for p in candidates]})"
    )


def run_swebench_eval(cfg: RunConfig, preds_path: Path, run_dir: Path) -> Path:
    """Evaluate ``preds_path``; return the path to run-eval/reports/summary.json."""
    run_dir = Path(run_dir)
    run_eval_dir = run_dir / "run-eval"
    reports_dir = run_eval_dir / "reports"
    run_eval_dir.mkdir(parents=True, exist_ok=True)
    reports_dir.mkdir(parents=True, exist_ok=True)

    preds_abs = Path(preds_path).resolve()

    cmd = [
        sys.executable,
        "-m",
        "swebench.harness.run_evaluation",
        "--dataset_name",
        cfg.dataset_name,
        "--split",
        cfg.split,
        "--predictions_path",
        str(preds_abs),
        "--max_workers",
        str(cfg.workers),
        "--run_id",
        cfg.run_id,
    ]
    print(f"[run_eval] (cwd={run_eval_dir}) {' '.join(cmd)}", flush=True)
    subprocess.run(cmd, cwd=run_eval_dir, check=True)

    summary = _find_summary_json(run_eval_dir, cfg)
    canonical = reports_dir / "summary.json"
    shutil.copyfile(summary, canonical)
    print(f"[run_eval] summary -> {canonical}", flush=True)
    return canonical
