"""Configurable coding-agent evaluation pipeline (DockerOperator).

run-agent -> run-evaluation workflow: run mini-swe-agent on a subset of
SWE-bench instances, evaluate the produced patches, and write a reproducible
``runs/<run-id>/`` folder + an MLflow run.

Each step runs in the ``mlops-pipeline`` runner image via DockerOperator,
launched on the host Docker daemon (mounted socket). The step containers in
turn spawn SWE-bench containers on the same daemon (Docker-out-of-Docker), and
share state through the host-mounted ``runs/`` directory.

Designed to run under the docker-compose deployment in this repo (it needs the
Docker provider + the env vars set in docker-compose.yaml).
"""

import os
from datetime import datetime

from airflow.providers.docker.operators.docker import DockerOperator
from airflow.sdk import Param, dag
from docker.types import Mount

# Wiring provided by docker-compose.yaml (with safe defaults for parse-time).
PIPELINE_IMAGE = os.environ.get("PIPELINE_IMAGE", "mlops-pipeline:latest")
HOST_PROJECT_DIR = os.environ.get("HOST_PROJECT_DIR", "")
COMPOSE_NETWORK = os.environ.get("COMPOSE_NETWORK", "mlops-net")
DOCKER_URL = os.environ.get("DOCKER_URL", "unix://var/run/docker.sock")
MLFLOW_TRACKING_URI = os.environ.get("MLFLOW_TRACKING_URI", "http://mlflow:5000")
MLFLOW_EXPERIMENT = os.environ.get("MLFLOW_EXPERIMENT", "swebench-eval")

# Inside the runner image the repo lives at /mlops-assignment (see Dockerfile).
CONTAINER_WORKDIR = "/mlops-assignment"
CONTAINER_RUNS = f"{CONTAINER_WORKDIR}/runs"

# `uv run --no-sync` runs the pipeline CLI in the pre-built project venv
# (no PATH setup needed in the image, no re-sync at task time).
PIPELINE = ["uv", "run", "--no-sync", "python", "-m", "pipeline"]

# Run id is derived once per DAG run (ts_nodash is constant across a run's
# tasks), unless the run_id param is supplied. No colons -> safe as a dir name
# and a SWE-bench run id.
RUN_ID = "{{ params.run_id or (params.subset ~ '-' ~ params.split ~ '-' ~ ts_nodash) }}"

PARAMS = {
    "split": Param("test", type="string", description="SWE-bench split, e.g. test/dev"),
    "subset": Param(
        "verified",
        type="string",
        enum=["verified", "lite", "full", "multimodal", "multilingual", "_test"],
        description="SWE-bench subset (maps to a HuggingFace dataset)",
    ),
    "workers": Param(1, type="integer", minimum=1, description="Parallel workers for agent + eval"),
    "model": Param(
        "nebius/moonshotai/Kimi-K2.6", type="string", description="Model id passed to the agent"
    ),
    "task_slice": Param(
        "0:1", type="string", description="Python slice over the instance list, e.g. 0:3"
    ),
    # type must allow null, else the UI marks the empty field "required".
    "run_id": Param(
        None, type=["null", "string"], description="Optional run id; auto-generated when empty"
    ),
    "cost_limit": Param(
        0, type="number", minimum=0, description="Per-agent cost cap (0 = use config default)"
    ),
}


def _step(task_id: str, command: list[str]) -> DockerOperator:
    """A pipeline step as a DockerOperator on the host daemon."""
    return DockerOperator(
        task_id=task_id,
        image=PIPELINE_IMAGE,
        command=command,
        working_dir=CONTAINER_WORKDIR,
        docker_url=DOCKER_URL,
        network_mode=COMPOSE_NETWORK,
        auto_remove="force",
        mount_tmp_dir=False,
        # Host paths: these containers run on the host daemon, not in compose.
        mounts=[
            Mount(source=f"{HOST_PROJECT_DIR}/runs", target=CONTAINER_RUNS, type="bind"),
            Mount(source="/var/run/docker.sock", target="/var/run/docker.sock", type="bind"),
        ],
        environment={
            "MSWEA_COST_TRACKING": "ignore_errors",
            "MLFLOW_TRACKING_URI": MLFLOW_TRACKING_URI,
            "MLFLOW_EXPERIMENT": MLFLOW_EXPERIMENT,
            "NEBIUS_API_KEY": os.environ.get("NEBIUS_API_KEY", ""),
        },
        retries=1,
    )


@dag(
    dag_id="evaluate_agent",
    description="Run mini-swe-agent on SWE-bench and evaluate the patches",
    start_date=datetime(2024, 1, 1),
    schedule=None,
    catchup=False,
    params=PARAMS,
    tags=["swe-bench", "mini-swe-agent", "evaluation"],
)
def evaluate_agent():
    prepare_run = _step(
        "prepare_run",
        PIPELINE + [
            "prepare",
            "--run-id", RUN_ID,
            "--subset", "{{ params.subset }}",
            "--split", "{{ params.split }}",
            "--workers", "{{ params.workers }}",
            "--model", "{{ params.model }}",
            "--task-slice", "{{ params.task_slice }}",
            "--cost-limit", "{{ params.cost_limit }}",
        ],
    )
    run_agent = _step(
        "run_agent",
        PIPELINE + ["run-agent", "--run-dir", f"runs/{RUN_ID}"],
    )
    run_eval = _step(
        "run_eval",
        PIPELINE + ["run-eval", "--run-dir", f"runs/{RUN_ID}"],
    )
    summarize_and_log = _step(
        "summarize_and_log",
        PIPELINE + ["summarize", "--run-dir", f"runs/{RUN_ID}"],
    )

    prepare_run >> run_agent >> run_eval >> summarize_and_log


evaluate_agent()
