import os
from dataclasses import dataclass


def _env_bool(name: str, default: bool) -> bool:
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "y", "on"}


def _env_int(name: str, default: int, *, minimum: int = 1) -> int:
    value = os.environ.get(name)
    if value is None:
        return max(default, minimum)
    try:
        parsed = int(value.strip())
    except (TypeError, ValueError):
        return max(default, minimum)
    return max(parsed, minimum)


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
    enable_openai_autolog: bool
    trace_payload_max_chars: int
    trace_degraded_field_max_chars: int
    trace_payload_debug: bool


def get_settings() -> RuntimeSettings:
    serving_endpoint = os.environ.get("SERVING_ENDPOINT", "")
    model = serving_endpoint or os.environ.get("NBA_MODEL", "databricks-gpt-5-2")
    experiment_id = os.environ.get("NBA_MLFLOW_EXPERIMENT_ID") or os.environ.get("MLFLOW_EXPERIMENT_ID")
    return RuntimeSettings(
        catalog=os.environ.get("NBA_CATALOG", "main"),
        schema=os.environ.get("NBA_SCHEMA", "nba_demo"),
        warehouse_id=os.environ.get("DATABRICKS_WAREHOUSE_ID", ""),
        serving_endpoint=serving_endpoint,
        model=model,
        experiment_id=experiment_id,
        experiment_name=os.environ.get("NBA_MLFLOW_EXPERIMENT", "/Shared/nba-demo"),
        allow_fallback=_env_bool("NBA_ALLOW_FALLBACK", False),
        disable_openai_tracing=_env_bool("NBA_DISABLE_OPENAI_TRACING", True),
        enable_openai_autolog=_env_bool("NBA_ENABLE_OPENAI_AUTOLOG", False),
        trace_payload_max_chars=_env_int("NBA_TRACE_PAYLOAD_MAX_CHARS", 49152, minimum=1024),
        trace_degraded_field_max_chars=_env_int("NBA_TRACE_DEGRADED_FIELD_MAX_CHARS", 1200, minimum=128),
        trace_payload_debug=_env_bool("NBA_TRACE_PAYLOAD_DEBUG", False),
    )
