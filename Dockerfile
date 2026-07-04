# Runner image for the pipeline steps (agent + eval + summarize) and for the
# MLflow server. Ubuntu + uv + the project venv + the Docker CLI (the steps
# launch SWE-bench containers on the host daemon via the mounted socket).
FROM ubuntu:24.04

RUN apt-get update && apt-get install -y \
    ca-certificates \
    curl \
    git \
    docker.io \
 && update-ca-certificates \
 && rm -rf /var/lib/apt/lists/*

COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/

WORKDIR /mlops-assignment

# Install dependencies only (not the project itself) for better layer caching;
# `python -m pipeline` runs from the copied source below, no package install
# needed.
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-install-project

# Commands are invoked via `uv run --no-sync ...`, which auto-discovers the
# project venv, so there's no need to put it on PATH here.
COPY pipeline pipeline/
COPY scripts scripts/

# Optional but useful if your script lacks executable bit or shebang issues:
RUN chmod +x scripts/*.sh
