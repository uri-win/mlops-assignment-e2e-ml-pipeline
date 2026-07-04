"""Run configuration and run-directory layout (pure stdlib).

This module is intentionally dependency-light so it can be imported anywhere
without pulling in mini-swe-agent / swebench / mlflow.
"""

from __future__ import annotations

import dataclasses
import json
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

# Map the ``--subset`` param to the HuggingFace dataset the SWE-bench harness
# evaluates against. Mirrors mini-swe-agent's DATASET_MAPPING, using the
# casing proven to work by scripts/swe-bench-eval.sh. Unknown subsets are
# passed through verbatim (so a full dataset path can also be supplied).
SUBSET_TO_DATASET = {
    "full": "princeton-nlp/SWE-bench",
    "verified": "princeton-nlp/SWE-bench_Verified",
    "lite": "princeton-nlp/SWE-bench_Lite",
    "multimodal": "princeton-nlp/SWE-bench_Multimodal",
    "multilingual": "swe-bench/SWE-bench_Multilingual",
    "smith": "SWE-bench/SWE-smith",
    "rebench": "nebius/SWE-rebench",
    "_test": "klieret/swe-bench-dummy-test-dataset",
}

DEFAULT_MODEL = "nebius/moonshotai/Kimi-K2.6"

# Params we accept, with their defaults. Anything not supplied falls back here.
PARAM_DEFAULTS: dict[str, Any] = {
    "split": "test",
    "subset": "verified",
    "workers": 1,
    "model": DEFAULT_MODEL,
    "task_slice": "0:1",
    "run_id": "",
    "cost_limit": 0,
}


def sanitize_model(model: str) -> str:
    """Match SWE-bench's model-name sanitization (slashes -> ``__``)."""
    return model.replace("/", "__")


def dataset_for_subset(subset: str) -> str:
    return SUBSET_TO_DATASET.get(subset, subset)


def _utc_timestamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")


def generate_run_id(subset: str, split: str, model: str) -> str:
    return f"{_utc_timestamp()}-{subset}-{split}-{sanitize_model(model)}"


@dataclass(frozen=True)
class RunConfig:
    """Durable, typed configuration for a single evaluation run.

    Serialized verbatim to ``config.json`` and re-read by every downstream
    step -- the single source of truth for what a run did.
    """

    run_id: str
    subset: str
    split: str
    workers: int
    model: str
    task_slice: str
    cost_limit: float
    dataset_name: str
    model_sanitized: str
    created_at: str

    @classmethod
    def from_params(cls, params: dict[str, Any] | None) -> "RunConfig":
        """Normalize raw Airflow params (the external dict boundary)."""
        merged = {**PARAM_DEFAULTS, **{k: v for k, v in (params or {}).items() if v is not None}}
        subset = str(merged["subset"])
        split = str(merged["split"])
        model = str(merged["model"])
        run_id = str(merged["run_id"]).strip() or generate_run_id(subset, split, model)
        return cls(
            run_id=run_id,
            subset=subset,
            split=split,
            workers=int(merged["workers"]),
            model=model,
            task_slice=str(merged["task_slice"]),
            cost_limit=float(merged["cost_limit"]),
            dataset_name=dataset_for_subset(subset),
            model_sanitized=sanitize_model(model),
            created_at=datetime.now(timezone.utc).isoformat(),
        )

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "RunConfig":
        known = {f.name for f in dataclasses.fields(cls)}
        return cls(**{k: v for k, v in data.items() if k in known})

    @classmethod
    def load(cls, run_dir: Path) -> "RunConfig":
        return cls.from_dict(json.loads((Path(run_dir) / "config.json").read_text()))

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def build_run_config(params: dict[str, Any] | None) -> RunConfig:
    """Convenience wrapper: raw params -> typed RunConfig."""
    return RunConfig.from_params(params)


def prepare_run_dir(cfg: RunConfig, runs_root: Path) -> Path:
    """Create ``runs/<run-id>/`` skeleton and write ``config.json``."""
    run_dir = Path(runs_root) / cfg.run_id
    (run_dir / "run-agent").mkdir(parents=True, exist_ok=True)
    (run_dir / "run-eval").mkdir(parents=True, exist_ok=True)
    write_json(run_dir / "config.json", cfg.to_dict())
    return run_dir


def write_json(path: Path, data: Any) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(data, indent=2, sort_keys=False) + "\n")
