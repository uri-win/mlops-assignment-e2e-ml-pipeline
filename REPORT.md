<!-- markdownlint-disable MD013 -->
# Report — Evaluation pipeline for coding-agent experiments

An Airflow pipeline that runs [mini-swe-agent](https://github.com/SWE-agent/mini-swe-agent)
on a subset of [SWE-bench](https://www.swebench.com/) instances, evaluates the
produced patches with the SWE-bench harness, writes a self-contained
`runs/<run-id>/` folder, and logs parameters, metrics, and artifact references
to MLflow so runs can be compared.

Deployed with `docker compose` (Airflow + MLflow). Agent and evaluation steps
run in isolated containers via `DockerOperator`.

---

## Architecture

```
Airflow DAG: evaluate_agent  (schedule=None, params-driven)

  prepare_run ─▶ run_agent ─▶ run_eval ─▶ summarize_and_log
     │              │            │              │
  config.json   preds.json   run-eval/     metrics.json
                trajectories/  logs+reports  manifest.json + MLflow run
```

- **Each task is a `DockerOperator`** that runs the `mlops-pipeline` image on the
  **host** Docker daemon (mounted `/var/run/docker.sock`). The step containers in
  turn launch the SWE-bench per-instance containers on that same daemon
  (Docker-out-of-Docker). All steps share state through the host-mounted
  `runs/` directory, so a step writes a file and the next step reads it.
- **One run id per DAG run.** `prepare_run` derives it from the params
  (`<subset>-<split>-<ts_nodash>`, or an explicit `run_id` param) and every
  downstream task is pointed at `runs/<run-id>/`.
- **`pipeline/` package** holds the actual logic, invoked as
  `python -m pipeline <step>` so the heavy deps (mini-swe-agent, swebench,
  mlflow) live in the project venv, not the Airflow runtime:
  - [pipeline/config.py](pipeline/config.py) — typed `RunConfig`, run-dir layout, subset→dataset map.
  - [pipeline/agent.py](pipeline/agent.py) — wraps `mini-extra swebench` (the batch agent runner).
  - [pipeline/eval.py](pipeline/eval.py) — wraps `swebench.harness.run_evaluation`.
  - [pipeline/metrics.py](pipeline/metrics.py) — distills the eval summary + trajectories into `metrics.json`.
  - [pipeline/manifest.py](pipeline/manifest.py) — writes `manifest.json` (the index of the run).
  - [pipeline/mlflow_log.py](pipeline/mlflow_log.py) — logs params/metrics/artifacts to MLflow.
- **Compose services** ([docker-compose.yaml](docker-compose.yaml)): Airflow
  (LocalExecutor) + Postgres + an MLflow tracking server. The runner image is
  built from [Dockerfile](Dockerfile); the Airflow image (stock + Docker
  provider) from [Dockerfile.airflow](Dockerfile.airflow).

The DAG is [dags/evaluate_agent.py](dags/evaluate_agent.py). Params: `split`,
`subset`, `workers` (required) and `model`, `task_slice`, `run_id`, `cost_limit`
(optional) — no experiment values are hard-coded.

---

## Deploy

```bash
cp .env.example .env          # then set NEBIUS_API_KEY (inference) + the env below
make compose-up               # builds images, starts Airflow (8080) + MLflow (5000)
```

Required `.env` values on a Linux VM (see [.env.example](.env.example)):

| Key | Why |
|---|---|
| `NEBIUS_API_KEY` | inference credential for the agent |
| `AIRFLOW_UID` | must equal `id -u` so containers can write the bind-mounted `logs/` and `runs/` |
| `DOCKER_GID` | host `getent group docker` gid, so the scheduler can use the Docker socket |

MLflow's Host-header allow-list (`MLFLOW_SERVER_ALLOWED_HOSTS`) is set on the
`mlflow` service so the DAG can log to `http://mlflow:5000` — MLflow 3 otherwise
rejects it as a DNS-rebinding attempt.

Easy-mode alternative (no Docker): `bash run-airflow-standalone.sh` runs Airflow
standalone; the steps then run as local subprocesses in the project venv.

---

## Trigger a run

1. Open the Airflow UI at http://localhost:8080 (`airflow` / `airflow`).
2. Enable `evaluate_agent`, click **Trigger DAG w/ config**, and set params, e.g.:

   ```json
   { "subset": "verified", "split": "test", "task_slice": "0:3", "workers": 3 }
   ```

3. Watch the four tasks go green.

> Trigger from the UI (it sets a `logical_date`, which `ts_nodash` in the run-id
> template needs). Via CLI, pass one explicitly:
> `airflow dags trigger evaluate_agent -l "$(date -u +%FT%T+00:00)" -c '{...}'`.

---

## Run artifact layout

Everything needed to reconstruct a run lives under one folder — hand someone
`runs/<run-id>/` and they have the whole picture:

```
runs/<run-id>/
├── config.json                       # frozen RunConfig — the source of truth
├── run-agent/
│   ├── config_override.yaml          # merged onto builtin swebench.yaml (pull_timeout, cost_limit)
│   ├── preds.json                    # canonical SWE-bench predictions (patches)
│   └── trajectories/
│       ├── <instance_id>/<instance_id>.traj.json   # full agent trajectory
│       ├── preds.json
│       ├── minisweagent.log
│       └── exit_statuses_*.yaml
├── run-eval/
│   ├── <model>.<run_id>.json         # raw SWE-bench harness summary
│   ├── logs/run_evaluation/...        # per-instance build + test output
│   └── reports/summary.json          # canonical copy of the summary
├── metrics.json                      # distilled, MLflow-friendly metrics
└── manifest.json                     # index: config + metrics + artifact pointers
```

A trimmed example run is committed under
[runs/verified-test-20260704T113819/](runs/verified-test-20260704T113819/).

---

## MLflow tracking

Each run logs to the `swebench-eval` experiment (http://localhost:5000):

- **Params**: `run_id`, `subset`, `split`, `workers`, `model`, `task_slice`,
  `cost_limit`, `dataset_name`.
- **Metrics**: `total/submitted/completed/resolved/unresolved/empty_patch/error`
  instance counts, `resolved_rate`, `agent_total_cost`, `agent_api_calls`,
  `trajectories`.
- **Tags**: `artifacts_path` (the run folder), `pipeline_run_id`.
- **Artifacts**: `config.json`, `metrics.json`, `manifest.json`, and the eval
  `summary.json` attached directly (small files only — never trajectories).

![MLflow runs](screenshots/mlflow_runs.png)

---

## Completed run

`run_id = verified-test-20260704T113819` — SWE-bench Verified, `test` split,
`nebius/moonshotai/Kimi-K2.6`, first 3 instances (`task_slice 0:3`), 3 workers.
Pipeline commit `effcc2c`.

| Metric | Value |
|---|---:|
| Instances submitted | 3 |
| Completed | 3 |
| **Resolved** | **1** |
| Unresolved | 2 |
| Empty patch / errors | 0 / 0 |
| **Resolved rate** | **33.3%** (1/3) |
| Agent API calls | 128 |
| Trajectories | 3 |

- **Resolved**: `astropy__astropy-12907` — the agent produced the correct
  one-line fix in `astropy/modeling/separable.py` (`_cstack`), verified by
  SWE-bench's real unit tests.
- **Unresolved**: `astropy__astropy-13033`, `astropy__astropy-13236` — patched
  but the tests did not pass. Full trajectories are in
  [run-agent/trajectories/](runs/verified-test-20260704T113819/run-agent/trajectories/)
  for inspection.
- `agent_total_cost` is `0.0` because Nebius doesn't report per-call cost here
  (`MSWEA_COST_TRACKING=ignore_errors`); `agent_api_calls` (128) is the real
  effort signal.

Compared side by side in MLflow with the earlier single-instance run
(`verified-test-20260704T094103`, `task_slice 0:1`, 1/1 resolved).


![Airflow DAG](screenshots/airflow_dag.png)

Numbers are read straight from the committed
[metrics.json](runs/verified-test-20260704T113819/metrics.json) /
[summary.json](runs/verified-test-20260704T113819/run-eval/reports/summary.json).

---

## Reproduce / rerun

- **Same experiment**: trigger `evaluate_agent` again with the same params (or set
  an explicit `run_id`).
- **From a run folder**: `config.json` is the source of truth. Re-run any step
  against an existing run dir:

  ```bash
  python -m pipeline run-agent  --run-dir runs/<run-id>
  python -m pipeline run-eval   --run-dir runs/<run-id>
  python -m pipeline summarize  --run-dir runs/<run-id>     # add --no-mlflow to skip logging
  ```

---

## Environment gotchas (so a fresh clone works first try)

- **`AIRFLOW_UID` must match the host uid.** The container defaults to `50000`;
  if the bind-mounted `logs/` is owned by another uid the dag-processor
  crash-loops on a `PermissionError` and the UI shows *"0 Dags found"*.
- **`DOCKER_GID` must be the host docker group gid** or the scheduler can't use
  the socket to launch `DockerOperator` tasks.
- **`MLFLOW_SERVER_ALLOWED_HOSTS`** must include `mlflow:5000` (+ localhost), or
  MLflow 3 returns 403 to the DAG's logging calls.

---

## Future work: remote artifact storage (S3 / Object Storage)

Runs are currently durable on the VM under `runs/<run-id>/` and referenced from
`manifest.json` and the MLflow `artifacts_path` tag. The intended production step
is `log-artifacts-to-s3`: after `summarize_and_log`, sync `runs/<run-id>/` to an
S3-compatible bucket (e.g. Nebius Object Storage via `boto3` with a custom
`endpoint_url`) and record the resulting `s3://…/<run-id>` URI in `manifest.json`
and on the MLflow run. This was scaffolded and then deferred (it was blocked on
Object Storage IAM in this environment); the manifest already carries a single
`artifacts_uri` field designed to hold that remote URI.
