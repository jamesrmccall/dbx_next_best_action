import os
from dataclasses import dataclass


def _env_bool(name: str, default: bool) -> bool:
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "y", "on"}


@dataclass(frozen=True)
class RuntimeSettings:
    catalog: str
    schema: str
    warehouse_id: str
    serving_endpoint: str
    model: str
    experiment_id: str | None
    experiment_name: str
    allow_fallback: bool
    disable_openai_tracing: bool


def get_settings() -> RuntimeSettings:
    serving_endpoint = os.environ.get("SERVING_ENDPOINT", "")
    model = serving_endpoint or os.environ.get("NBA_MODEL", "databricks-gpt-5-2")
    return RuntimeSettings(
        catalog=os.environ.get("NBA_CATALOG", "main"),
        schema=os.environ.get("NBA_SCHEMA", "nba_demo"),
        warehouse_id=os.environ.get("DATABRICKS_WAREHOUSE_ID", ""),
        serving_endpoint=serving_endpoint,
        model=model,
        experiment_id=os.environ.get("NBA_MLFLOW_EXPERIMENT_ID"),
        experiment_name=os.environ.get("NBA_MLFLOW_EXPERIMENT", "/Shared/nba-demo"),
        allow_fallback=_env_bool("NBA_ALLOW_FALLBACK", False),
        disable_openai_tracing=_env_bool("NBA_DISABLE_OPENAI_TRACING", True),
    )
