import json
import os
import time
from typing import Any, Dict

from databricks.sdk import WorkspaceClient

from nba_runtime.config import get_settings

REQUIRED_TABLES = [
    "hcp_profile",
    "sales_rep_patch",
    "hcp_signals_gold",
    "hcp_segment_gold",
    "hcp_nba_gold",
    "hcp_email_personalization_gold",
]

REQUIRED_FUNCTIONS = [
    "ucf_hcp_signals",
    "ucf_hcp_segment",
    "ucf_next_best_action",
    "ucf_email_personalization",
]

_HEALTH_CACHE: Dict[str, Any] | None = None
_HEALTH_CACHE_TS = 0.0


def _get_client() -> WorkspaceClient:
    host = os.environ.get("DATABRICKS_HOST", "")
    if host and not host.startswith("http://") and not host.startswith("https://"):
        host = f"https://{host}"

    client_id = os.environ.get("DATABRICKS_CLIENT_ID")
    client_secret = os.environ.get("DATABRICKS_CLIENT_SECRET")

    if host and client_id and client_secret:
        return WorkspaceClient(host=host, client_id=client_id, client_secret=client_secret)
    if host:
        return WorkspaceClient(host=host)
    return WorkspaceClient()


def _await_statement(client: WorkspaceClient, statement_id: str, timeout_s: int = 60) -> Dict[str, Any]:
    start = time.time()
    while True:
        resp = client.statement_execution.get_statement(statement_id)
        if resp.status and resp.status.state in {"SUCCEEDED", "FAILED", "CANCELED"}:
            return resp.as_dict()
        if time.time() - start > timeout_s:
            raise TimeoutError("Statement execution timed out")
        time.sleep(1)


def execute_sql(statement: str, *, timeout_s: int = 60) -> Dict[str, Any]:
    settings = get_settings()
    if not settings.warehouse_id:
        raise ValueError(
            "DATABRICKS_WAREHOUSE_ID is required to execute SQL. "
            "Bind app resource 'sql_warehouse' in Databricks App settings."
        )

    client = _get_client()
    resp = client.statement_execution.execute_statement(
        warehouse_id=settings.warehouse_id,
        statement=statement,
        catalog=settings.catalog,
        schema=settings.schema,
    )

    result = _await_statement(client, resp.statement_id, timeout_s=timeout_s)
    if result.get("status", {}).get("state") != "SUCCEEDED":
        raise RuntimeError(f"SQL failed: {result.get('status')}")
    return result


def _rows_as_dicts(result: Dict[str, Any]) -> list[Dict[str, Any]]:
    schema = result.get("result", {}).get("schema", [])
    columns = [col.get("name") for col in schema]
    rows = result.get("result", {}).get("data_array", [])
    return [dict(zip(columns, row)) for row in rows]


def _escape_single_quotes(value: str) -> str:
    return value.replace("'", "''")


def _call_function(function_name: str, hcp_id: str) -> Dict[str, Any]:
    escaped_id = _escape_single_quotes(hcp_id)
    statement = f"SELECT {function_name}('{escaped_id}') AS result"
    result = execute_sql(statement)
    data = result.get("result", {}).get("data_array", [])
    if not data:
        return {}

    json_str = data[0][0]
    if not json_str:
        return {}

    try:
        parsed = json.loads(json_str)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"{function_name} returned invalid JSON") from exc

    if not isinstance(parsed, dict):
        raise RuntimeError(f"{function_name} returned non-object JSON payload")
    return parsed


def _qualified_function(function_name: str) -> str:
    settings = get_settings()
    return f"{settings.catalog}.{settings.schema}.{function_name}"


def ucf_hcp_signals(hcp_id: str) -> Dict[str, Any]:
    return _call_function(_qualified_function("ucf_hcp_signals"), hcp_id)


def ucf_hcp_segment(hcp_id: str) -> Dict[str, Any]:
    return _call_function(_qualified_function("ucf_hcp_segment"), hcp_id)


def ucf_next_best_action(hcp_id: str) -> Dict[str, Any]:
    return _call_function(_qualified_function("ucf_next_best_action"), hcp_id)


def ucf_email_personalization(hcp_id: str) -> Dict[str, Any]:
    return _call_function(_qualified_function("ucf_email_personalization"), hcp_id)


def fetch_contacts(rep_id: str, limit: int = 200) -> list[Dict[str, Any]]:
    settings = get_settings()
    safe_rep_id = _escape_single_quotes(rep_id)
    statement = f"""
    SELECT
      p.hcp_id,
      concat(p.first_name, ' ', p.last_name) AS name,
      p.specialty,
      p.institution,
      coalesce(i.last_interaction_sentiment, 'neutral') AS lastInteraction,
      coalesce(seg.segment, 'Unknown') AS segment
    FROM {settings.catalog}.{settings.schema}.sales_rep_patch sp
    JOIN {settings.catalog}.{settings.schema}.hcp_profile p ON sp.hcp_id = p.hcp_id
    LEFT JOIN (
      SELECT hcp_id, max_by(last_interaction_sentiment, month) AS last_interaction_sentiment
      FROM {settings.catalog}.{settings.schema}.hcp_monthly_interactions
      GROUP BY hcp_id
    ) i ON p.hcp_id = i.hcp_id
    LEFT JOIN {settings.catalog}.{settings.schema}.hcp_segment_gold seg ON p.hcp_id = seg.hcp_id
    WHERE sp.rep_id = '{safe_rep_id}'
    LIMIT {int(limit)}
    """
    return _rows_as_dicts(execute_sql(statement))


def check_health(*, force_refresh: bool = False, ttl_seconds: int = 30) -> Dict[str, Any]:
    global _HEALTH_CACHE, _HEALTH_CACHE_TS
    now = time.time()
    if not force_refresh and _HEALTH_CACHE is not None and (now - _HEALTH_CACHE_TS) < ttl_seconds:
        return _HEALTH_CACHE

    settings = get_settings()
    missing_config: list[str] = []
    if not settings.warehouse_id:
        missing_config.append("DATABRICKS_WAREHOUSE_ID(sql_warehouse)")
    if not settings.serving_endpoint:
        missing_config.append("SERVING_ENDPOINT(serving_endpoint)")

    sql_ok = False
    missing_objects: list[str] = []
    object_check_error: str | None = None

    if "DATABRICKS_WAREHOUSE_ID(sql_warehouse)" not in missing_config:
        try:
            execute_sql("SELECT 1 AS ok", timeout_s=20)
            sql_ok = True
            missing_objects = _check_required_objects()
        except Exception as exc:  # pragma: no cover - depends on workspace runtime
            object_check_error = str(exc)

    model_ok = "SERVING_ENDPOINT(serving_endpoint)" not in missing_config
    tables_ok = sql_ok and not missing_objects

    details: Dict[str, Any] = {}
    if missing_objects:
        details["missing_objects"] = missing_objects
    if object_check_error:
        details["sql_error"] = object_check_error

    health = {
        "warehouse_bound": "DATABRICKS_WAREHOUSE_ID(sql_warehouse)" not in missing_config,
        "serving_endpoint_bound": "SERVING_ENDPOINT(serving_endpoint)" not in missing_config,
        "sql_ok": sql_ok,
        "tables_ok": tables_ok,
        "model_ok": model_ok,
        "missing_config": missing_config,
        "details": details,
    }
    _HEALTH_CACHE = health
    _HEALTH_CACHE_TS = now
    return health


def _check_required_objects() -> list[str]:
    settings = get_settings()
    missing: list[str] = []

    for table_name in REQUIRED_TABLES:
        escaped = _escape_single_quotes(table_name.lower())
        statement = f"""
        SELECT 1
        FROM {settings.catalog}.information_schema.tables
        WHERE lower(table_schema) = lower('{_escape_single_quotes(settings.schema)}')
          AND lower(table_name) = '{escaped}'
        LIMIT 1
        """
        rows = _rows_as_dicts(execute_sql(statement, timeout_s=20))
        if not rows:
            missing.append(f"table:{table_name}")

    for function_name in REQUIRED_FUNCTIONS:
        escaped = _escape_single_quotes(function_name.lower())
        statement = f"""
        SELECT 1
        FROM {settings.catalog}.information_schema.routines
        WHERE lower(routine_schema) = lower('{_escape_single_quotes(settings.schema)}')
          AND lower(routine_name) = '{escaped}'
        LIMIT 1
        """
        rows = _rows_as_dicts(execute_sql(statement, timeout_s=20))
        if not rows:
            missing.append(f"function:{function_name}")

    return missing
