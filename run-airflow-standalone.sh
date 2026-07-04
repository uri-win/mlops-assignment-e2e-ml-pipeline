set -euo pipefail

# Load project env (NEBIUS_API_KEY, MLFLOW_TRACKING_URI, ...) so the values
# propagate to Airflow tasks and the pipeline subprocesses they spawn.
if [ -f .env ]; then
  set -a
  # shellcheck disable=SC1091
  . ./.env
  set +a
fi

export AIRFLOW_HOME=~/airflow
export AIRFLOW__CORE__DAGS_FOLDER=$(pwd)/dags
export AIRFLOW__CORE__LOAD_EXAMPLES=false

mkdir -p $AIRFLOW_HOME

echo '{"admin": "admin"}' > $AIRFLOW_HOME/simple_auth_manager_passwords.json.generated

# Pin the Airflow version so the DAG's import surface (Airflow 3.x) is stable.
# Include the Docker provider so DockerOperator DAGs (evaluate_agent) parse
# without import errors even in standalone mode.
uv tool run --from "apache-airflow==3.2.2" \
  --with apache-airflow-providers-docker \
  airflow standalone
