# Makefile for the coding-agent evaluation pipeline.
#
# Airflow lifecycle helpers. The actual launch is delegated to
# run-airflow-standalone.sh so there is a single source of truth for the
# Airflow environment (AIRFLOW_HOME, DAGS_FOLDER, auth, ...).

SHELL := /bin/bash

# Keep in sync with run-airflow-standalone.sh (AIRFLOW_HOME=~/airflow).
AIRFLOW_HOME ?= $(HOME)/airflow
AIRFLOW_PORT ?= 8080
AIRFLOW_LOG  := $(AIRFLOW_HOME)/standalone.log
AIRFLOW_PID  := $(AIRFLOW_HOME)/standalone.pid

.DEFAULT_GOAL := help

.PHONY: help
help: ## Show this help
	@grep -E '^[a-zA-Z0-9_-]+:.*?## .*$$' $(MAKEFILE_LIST) \
		| sort \
		| awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-18s\033[0m %s\n", $$1, $$2}'

.PHONY: airflow-run
airflow-run: ## Run Airflow standalone in the foreground (Ctrl-C to stop)
	@bash run-airflow-standalone.sh

.PHONY: airflow-start
airflow-start: ## Start Airflow standalone in the background
	@mkdir -p "$(AIRFLOW_HOME)"
	@if [ -f "$(AIRFLOW_PID)" ] && kill -0 "$$(cat "$(AIRFLOW_PID)")" 2>/dev/null; then \
		echo "Airflow already running (pid $$(cat "$(AIRFLOW_PID)"))."; \
		exit 0; \
	fi
	@echo "Starting Airflow standalone (AIRFLOW_HOME=$(AIRFLOW_HOME))..."
	@if command -v setsid >/dev/null 2>&1; then \
		setsid bash run-airflow-standalone.sh > "$(AIRFLOW_LOG)" 2>&1 < /dev/null & \
		echo $$! > "$(AIRFLOW_PID)"; \
	else \
		nohup bash run-airflow-standalone.sh > "$(AIRFLOW_LOG)" 2>&1 < /dev/null & \
		echo $$! > "$(AIRFLOW_PID)"; \
	fi
	@echo "Started (pid $$(cat "$(AIRFLOW_PID)")). Logs: $(AIRFLOW_LOG)"
	@echo "UI: http://localhost:$(AIRFLOW_PORT)  (login: admin / admin)"
	@echo "Tail logs with: make airflow-logs  |  Stop with: make airflow-stop"

.PHONY: airflow-stop
airflow-stop: ## Stop the background Airflow standalone
	@if [ -f "$(AIRFLOW_PID)" ]; then \
		PID=$$(cat "$(AIRFLOW_PID)"); \
		echo "Stopping Airflow (pid $$PID)..."; \
		kill -TERM -"$$PID" 2>/dev/null || kill -TERM "$$PID" 2>/dev/null || true; \
		sleep 2; \
		kill -KILL -"$$PID" 2>/dev/null || kill -KILL "$$PID" 2>/dev/null || true; \
		rm -f "$(AIRFLOW_PID)"; \
	fi
	@pkill -f "apache-airflow standalone" 2>/dev/null || true
	@pkill -f "airflow (standalone|scheduler|triggerer|dag-processor|api-server|webserver)" 2>/dev/null || true
	@echo "Airflow stopped."

.PHONY: airflow-restart
airflow-restart: airflow-stop airflow-start ## Restart the background Airflow standalone

.PHONY: airflow-status
airflow-status: ## Show whether Airflow is running
	@if [ -f "$(AIRFLOW_PID)" ] && kill -0 "$$(cat "$(AIRFLOW_PID)")" 2>/dev/null; then \
		echo "Airflow running (pid $$(cat "$(AIRFLOW_PID)"))."; \
	else \
		echo "Airflow not running (no live PID file)."; \
	fi
	@pgrep -fl "airflow standalone" 2>/dev/null || true

.PHONY: airflow-logs
airflow-logs: ## Tail the background Airflow log
	@touch "$(AIRFLOW_LOG)"
	@tail -f "$(AIRFLOW_LOG)"

# --- docker-compose deployment (Airflow + MLflow) ---
# HOST_PROJECT_DIR is the host absolute path used for DockerOperator bind mounts.
export HOST_PROJECT_DIR := $(CURDIR)
COMPOSE := docker compose

.PHONY: compose-build
compose-build: ## Build the Airflow + runner (mlops-pipeline) images
	@[ -f .env ] || { echo "Create .env first: cp .env.example .env"; exit 1; }
	@mkdir -p dags logs config plugins runs
	$(COMPOSE) build

.PHONY: compose-up
compose-up: ## Start Airflow + MLflow (initializes the DB on first run)
	@[ -f .env ] || { echo "Create .env first: cp .env.example .env"; exit 1; }
	@mkdir -p dags logs config plugins runs
	$(COMPOSE) up -d
	@echo "Airflow UI: http://localhost:8080 (airflow/airflow)  |  MLflow: http://localhost:5000"

.PHONY: compose-down
compose-down: ## Stop the compose stack (keep volumes)
	$(COMPOSE) down

.PHONY: compose-clean
compose-clean: ## Stop and remove volumes + images (full reset)
	$(COMPOSE) down --volumes --rmi local

.PHONY: compose-logs
compose-logs: ## Tail logs for all compose services
	$(COMPOSE) logs -f

.PHONY: compose-ps
compose-ps: ## Show compose service status
	$(COMPOSE) ps

.PHONY: compose-config
compose-config: ## Validate + render the compose config
	$(COMPOSE) config
