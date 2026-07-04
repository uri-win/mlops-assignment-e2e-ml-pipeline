"""Coding-agent evaluation pipeline.

Helpers that turn the ad-hoc mini-swe-agent + SWE-bench scripts into a
configurable, reproducible run. Invoked from the Airflow DAG via
``uv run python -m pipeline <step>`` so the heavy dependencies
(mini-swe-agent, swebench, mlflow) stay in the project venv rather than the
Airflow runtime environment.

Keep this module import-light: importing ``pipeline`` must not drag in
mini-swe-agent / swebench / mlflow (those are imported lazily inside the
step modules that need them).
"""

from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
RUNS_ROOT = PROJECT_ROOT / "runs"
