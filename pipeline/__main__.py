"""CLI entrypoint for the evaluation pipeline steps.

Invoked by the Airflow DAG as ``uv run python -m pipeline <step>`` so each step
runs in the project venv (which has mini-swe-agent / swebench / mlflow), while
the DAG itself runs in Airflow's separate environment.

Steps:
    prepare    --params-json '<json>'   build config.json, print the run_id
    run-agent  --run-dir runs/<id>      run the mini-swe-agent batch
    run-eval   --run-dir runs/<id>      run the SWE-bench evaluation harness
    summarize  --run-dir runs/<id>      metrics.json + manifest.json + MLflow
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from pipeline import PROJECT_ROOT, RUNS_ROOT
from pipeline.config import RunConfig, build_run_config, prepare_run_dir


def _load_env() -> None:
    """Load .env (e.g. NEBIUS_API_KEY) so steps work regardless of how the
    Airflow process was launched."""
    try:
        from dotenv import load_dotenv

        load_dotenv(PROJECT_ROOT / ".env")
    except ImportError:
        pass


def cmd_prepare(args: argparse.Namespace) -> None:
    params = json.loads(args.params_json) if args.params_json else {}
    # Individual flags override the JSON blob; both are supported so the DAG can
    # template one flag per param (cleaner than quoting JSON in a Docker command).
    overrides = {
        "run_id": args.run_id,
        "subset": args.subset,
        "split": args.split,
        "workers": args.workers,
        "model": args.model,
        "task_slice": args.task_slice,
        "cost_limit": args.cost_limit,
    }
    params.update({k: v for k, v in overrides.items() if v is not None})
    cfg = build_run_config(params)
    run_dir = prepare_run_dir(cfg, RUNS_ROOT)
    print(f"[prepare] run_dir={run_dir}", file=sys.stderr, flush=True)
    # stdout is the machine-readable contract: just the run_id.
    print(cfg.run_id)


def cmd_run_agent(args: argparse.Namespace) -> None:
    from pipeline.agent import run_agent_batch

    run_dir = Path(args.run_dir)
    cfg = RunConfig.load(run_dir)
    run_agent_batch(cfg, run_dir)


def cmd_run_eval(args: argparse.Namespace) -> None:
    from pipeline.eval import run_swebench_eval

    run_dir = Path(args.run_dir)
    cfg = RunConfig.load(run_dir)
    preds_path = run_dir / "run-agent" / "preds.json"
    run_swebench_eval(cfg, preds_path, run_dir)


def cmd_summarize(args: argparse.Namespace) -> None:
    from pipeline.manifest import build_manifest
    from pipeline.metrics import collect_metrics

    run_dir = Path(args.run_dir)
    cfg = RunConfig.load(run_dir)
    metrics = collect_metrics(run_dir)
    build_manifest(run_dir, cfg, metrics)
    if not args.no_mlflow:
        from pipeline.mlflow_log import log_mlflow_run

        log_mlflow_run(cfg, metrics, run_dir)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="pipeline", description=__doc__)
    sub = parser.add_subparsers(dest="step", required=True)

    p_prepare = sub.add_parser("prepare", help="build config.json, print run_id")
    p_prepare.add_argument("--params-json", default="", help="JSON dict of Airflow params")
    p_prepare.add_argument("--run-id")
    p_prepare.add_argument("--subset")
    p_prepare.add_argument("--split")
    p_prepare.add_argument("--workers", type=int)
    p_prepare.add_argument("--model")
    p_prepare.add_argument("--task-slice")
    p_prepare.add_argument("--cost-limit", type=float)
    p_prepare.set_defaults(func=cmd_prepare)

    p_agent = sub.add_parser("run-agent", help="run the mini-swe-agent batch")
    p_agent.add_argument("--run-dir", required=True)
    p_agent.set_defaults(func=cmd_run_agent)

    p_eval = sub.add_parser("run-eval", help="run the SWE-bench evaluation")
    p_eval.add_argument("--run-dir", required=True)
    p_eval.set_defaults(func=cmd_run_eval)

    p_sum = sub.add_parser("summarize", help="metrics + manifest + mlflow")
    p_sum.add_argument("--run-dir", required=True)
    p_sum.add_argument("--no-mlflow", action="store_true", help="skip MLflow logging")
    p_sum.set_defaults(func=cmd_summarize)

    return parser


def main(argv: list[str] | None = None) -> None:
    _load_env()
    args = build_parser().parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
