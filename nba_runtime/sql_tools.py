import json
import logging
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
logger = logging.getLogger(__name__)
WAREHOUSE_BINDING_LABEL = "DATABRICKS_WAREHOUSE_ID(sql-warehouse)"
SERVING_BINDING_LABEL = "SERVING_ENDPOINT(serving-endpoint)"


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


def _await_statement(
    client: WorkspaceClient, statement_id: str, timeout_s: int = 60, statement_preview: str = ""
) -> Dict[str, Any]:
    start = time.time()
    last_state = "PENDING"
    while True:
        resp = client.statement_execution.get_statement(statement_id)
        if resp.status and resp.status.state:
            last_state = _normalize_state(resp.status.state)
        if resp.status and _normalize_state(resp.status.state) in {"SUCCEEDED", "FAILED", "CANCELED"}:
            return resp.as_dict()
        if time.time() - start > timeout_s:
            message = (
                f"Statement execution timed out after {timeout_s}s "
                f"(statement_id={statement_id}, last_state={last_state}, statement='{statement_preview}')"
            )
            logger.error(message)
            raise TimeoutError(message)
        time.sleep(1)


def execute_sql(statement: str, *, timeout_s: int = 60) -> Dict[str, Any]:
    settings = get_settings()
    if not settings.warehouse_id:
        raise ValueError(
            "DATABRICKS_WAREHOUSE_ID is required to execute SQL. "
            "Bind app resource 'sql-warehouse' in Databricks App settings."
        )

    client = _get_client()
    statement_preview = _preview_sql(statement)
    started = time.time()
    try:
        resp = client.statement_execution.execute_statement(
            warehouse_id=settings.warehouse_id,
            statement=statement,
            catalog=settings.catalog,
            schema=settings.schema,
        )
    except Exception as exc:
        logger.exception(
            "Failed to submit SQL statement (warehouse=%s, catalog=%s, schema=%s, statement='%s')",
            settings.warehouse_id,
            settings.catalog,
            settings.schema,
            statement_preview,
        )
        raise

    result = _await_statement(
        client,
        resp.statement_id,
        timeout_s=timeout_s,
        statement_preview=statement_preview,
    )
    state = _normalize_state(result.get("status", {}).get("state"))
    if state != "SUCCEEDED":
        status = result.get("status")
        message = (
            f"SQL failed (statement_id={resp.statement_id}, status={status}, statement='{statement_preview}')"
        )
        logger.error(message)
        raise RuntimeError(message)
    elapsed_ms = int((time.time() - started) * 1000)
    logger.info("SQL succeeded (statement_id=%s, elapsed_ms=%s)", resp.statement_id, elapsed_ms)
    return result


def _rows_as_dicts(result: Dict[str, Any]) -> list[Dict[str, Any]]:
    columns = _extract_columns(result)
    rows = _extract_rows(result)
    if not rows:
        return []

    first_row = rows[0]
    if isinstance(first_row, dict):
        return [dict(row) for row in rows if isinstance(row, dict)]

    mapped_rows: list[Dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, list):
            continue
        if columns:
            mapped_rows.append(dict(zip(columns, row)))
        else:
            mapped_rows.append({f"col_{idx}": value for idx, value in enumerate(row)})

    if mapped_rows and not columns:
        logger.warning(
            "SQL result had rows but no schema columns; using col_N fallback keys. "
            "Manifest keys=%s result keys=%s",
            list((result.get("manifest") or {}).keys()),
            list((result.get("result") or {}).keys()),
        )
    return mapped_rows


def _extract_rows(result: Dict[str, Any]) -> list[Any]:
    result_section = result.get("result") or {}
    rows = result_section.get("data_array")
    if isinstance(rows, list):
        return rows

    typed_rows = result_section.get("data_typed_array")
    if isinstance(typed_rows, list):
        normalized: list[list[Any]] = []
        for typed_row in typed_rows:
            if isinstance(typed_row, list):
                normalized_row = []
                for value in typed_row:
                    if isinstance(value, dict) and "str" in value:
                        normalized_row.append(value.get("str"))
                    elif isinstance(value, dict) and "value" in value:
                        normalized_row.append(value.get("value"))
                    else:
                        normalized_row.append(value)
                normalized.append(normalized_row)
        return normalized
    return []


def _extract_columns(result: Dict[str, Any]) -> list[str]:
    result_section = result.get("result") or {}
    schema = result_section.get("schema")

    if isinstance(schema, list):
        columns = []
        for column in schema:
            if not isinstance(column, dict):
                continue
            name = column.get("name") or column.get("column_name") or column.get("field")
            if name is not None:
                columns.append(str(name))
        if columns:
            return columns

    if isinstance(schema, dict):
        schema_columns = schema.get("columns") or schema.get("fields") or []
        columns = []
        for column in schema_columns:
            if not isinstance(column, dict):
                continue
            name = (
                column.get("name")
                or column.get("column_name")
                or column.get("fieldName")
                or column.get("field")
            )
            if name is not None:
                columns.append(str(name))
        if columns:
            return columns

    manifest = result.get("manifest") or {}
    manifest_schema = manifest.get("schema") or {}
    manifest_columns = manifest_schema.get("columns") or []
    columns = []
    for column in manifest_columns:
        if not isinstance(column, dict):
            continue
        name = (
            column.get("name")
            or column.get("column_name")
            or column.get("fieldName")
            or column.get("field")
        )
        if name is not None:
            columns.append(str(name))
    return columns


def _value_case_insensitive(row: Dict[str, Any], key: str) -> Any:
    target = key.lower()
    for row_key, value in row.items():
        if str(row_key).lower() == target:
            return value
    return None


def _first_value(row: Dict[str, Any]) -> Any:
    if not row:
        return None
    return next(iter(row.values()))


def _as_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _as_int(value: Any) -> int | None:
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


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
      CASE
        WHEN sig.last_touch_date IS NULL THEN 'No touchpoints logged'
        WHEN sig.days_since_last_touch <= 0 THEN 'Touched today'
        WHEN sig.days_since_last_touch = 1 THEN '1 day ago'
        ELSE concat(cast(sig.days_since_last_touch as string), ' days ago')
      END AS lastInteraction,
      coalesce(seg.segment, 'Unknown') AS segment,
      sp.territory AS territory,
      sig.priority_score,
      sig.intent_score,
      sig.risk_score,
      sig.risk_band,
      cast(sig.last_touch_date as string) AS last_touch_date,
      sig.days_since_last_touch,
      sig.preferred_channel,
      cast(sig.next_event_date as string) AS next_event_date
    FROM {settings.catalog}.{settings.schema}.sales_rep_patch sp
    JOIN {settings.catalog}.{settings.schema}.hcp_profile p ON sp.hcp_id = p.hcp_id
    LEFT JOIN {settings.catalog}.{settings.schema}.hcp_signals_gold sig ON p.hcp_id = sig.hcp_id
    LEFT JOIN {settings.catalog}.{settings.schema}.hcp_segment_gold seg ON p.hcp_id = seg.hcp_id
    WHERE sp.rep_id = '{safe_rep_id}'
    ORDER BY coalesce(sig.priority_score, 0) DESC, p.last_name ASC
    LIMIT {int(limit)}
    """
    rows = _rows_as_dicts(execute_sql(statement))
    contacts: list[Dict[str, Any]] = []
    for row in rows:
        hcp_id = _value_case_insensitive(row, "hcp_id")
        if hcp_id is None:
            continue
        contact = {
            "hcp_id": str(hcp_id),
            "name": _value_case_insensitive(row, "name") or "",
            "specialty": _value_case_insensitive(row, "specialty") or "",
            "institution": _value_case_insensitive(row, "institution") or "",
            "lastInteraction": (
                _value_case_insensitive(row, "lastInteraction")
                or _value_case_insensitive(row, "last_interaction")
                or "No touchpoints logged"
            ),
            "segment": _value_case_insensitive(row, "segment") or "Unknown",
            "territory": _value_case_insensitive(row, "territory") or "",
            "priority_score": _as_float(_value_case_insensitive(row, "priority_score")),
            "intent_score": _as_float(_value_case_insensitive(row, "intent_score")),
            "risk_score": _as_float(_value_case_insensitive(row, "risk_score")),
            "risk_band": _value_case_insensitive(row, "risk_band") or "",
            "last_touch_date": _value_case_insensitive(row, "last_touch_date") or "",
            "days_since_last_touch": _as_int(_value_case_insensitive(row, "days_since_last_touch")),
            "preferred_channel": _value_case_insensitive(row, "preferred_channel") or "",
            "next_event_date": _value_case_insensitive(row, "next_event_date") or "",
        }
        contacts.append(contact)
    logger.info("Fetched contacts for rep_id=%s count=%s", rep_id, len(contacts))
    return contacts


def fetch_sales_reps(limit: int = 250) -> list[Dict[str, Any]]:
    settings = get_settings()
    statement = f"""
    SELECT rep_id, max(rep_name) AS rep_name
    FROM {settings.catalog}.{settings.schema}.sales_rep_patch
    GROUP BY rep_id
    ORDER BY rep_id
    LIMIT {int(limit)}
    """
    rows = _rows_as_dicts(execute_sql(statement))
    reps: list[Dict[str, Any]] = []
    for row in rows:
        rep_id = _value_case_insensitive(row, "rep_id")
        if rep_id is None:
            continue
        reps.append(
            {
                "rep_id": str(rep_id),
                "rep_name": _value_case_insensitive(row, "rep_name") or "",
            }
        )
    logger.info("Fetched sales reps count=%s", len(reps))
    return reps


def check_health(*, force_refresh: bool = False, ttl_seconds: int = 30) -> Dict[str, Any]:
    global _HEALTH_CACHE, _HEALTH_CACHE_TS
    now = time.time()
    if not force_refresh and _HEALTH_CACHE is not None and (now - _HEALTH_CACHE_TS) < ttl_seconds:
        return _HEALTH_CACHE

    settings = get_settings()
    missing_config: list[str] = []
    if not settings.warehouse_id:
        missing_config.append(WAREHOUSE_BINDING_LABEL)
    if not settings.serving_endpoint:
        missing_config.append(SERVING_BINDING_LABEL)

    sql_ok = False
    missing_objects: list[str] = []
    object_check_error: str | None = None

    if WAREHOUSE_BINDING_LABEL not in missing_config:
        try:
            execute_sql("SELECT 1 AS ok", timeout_s=45)
            sql_ok = True
            missing_objects = _check_required_objects()
        except Exception as exc:  # pragma: no cover - depends on workspace runtime
            object_check_error = str(exc)
            logger.exception("Health SQL checks failed: %s", object_check_error)

    model_ok = SERVING_BINDING_LABEL not in missing_config
    tables_ok = sql_ok and not missing_objects and not object_check_error

    details: Dict[str, Any] = {}
    details["catalog"] = settings.catalog
    details["schema"] = settings.schema
    if missing_objects:
        details["missing_objects"] = missing_objects
    if object_check_error:
        details["sql_error"] = object_check_error

    health = {
        "warehouse_bound": WAREHOUSE_BINDING_LABEL not in missing_config,
        "serving_endpoint_bound": SERVING_BINDING_LABEL not in missing_config,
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
    table_names_sql = ", ".join([f"'{_escape_single_quotes(name.lower())}'" for name in REQUIRED_TABLES])
    routine_names_sql = ", ".join([f"'{_escape_single_quotes(name.lower())}'" for name in REQUIRED_FUNCTIONS])

    table_statement = f"""
    SELECT lower(table_name) AS object_name
    FROM {settings.catalog}.information_schema.tables
    WHERE lower(table_schema) = lower('{_escape_single_quotes(settings.schema)}')
      AND lower(table_name) IN ({table_names_sql})
    """

    routine_statement = f"""
    SELECT lower(routine_name) AS object_name
    FROM {settings.catalog}.information_schema.routines
    WHERE lower(routine_schema) = lower('{_escape_single_quotes(settings.schema)}')
      AND lower(routine_name) IN ({routine_names_sql})
    """

    try:
        found_tables = set()
        for row in _rows_as_dicts(execute_sql(table_statement, timeout_s=30)):
            value = _value_case_insensitive(row, "object_name")
            if value is None:
                value = _first_value(row)
            if value is not None:
                found_tables.add(str(value).lower())
    except Exception as exc:
        raise RuntimeError(f"Failed while checking required tables: {exc}") from exc

    # Some workspaces restrict INFORMATION_SCHEMA visibility for app principals.
    # If metadata comes back empty, fall back to direct object probes.
    if not found_tables:
        logger.warning(
            "information_schema.tables returned 0 rows for %s.%s; probing tables directly",
            settings.catalog,
            settings.schema,
        )
        for table_name in REQUIRED_TABLES:
            if not _probe_table_exists(settings.catalog, settings.schema, table_name):
                missing.append(f"table:{table_name}")
    else:
        for table_name in REQUIRED_TABLES:
            if table_name.lower() not in found_tables:
                missing.append(f"table:{table_name}")

    try:
        found_routines = set()
        for row in _rows_as_dicts(execute_sql(routine_statement, timeout_s=30)):
            value = _value_case_insensitive(row, "object_name")
            if value is None:
                value = _first_value(row)
            if value is not None:
                found_routines.add(str(value).lower())
    except Exception as exc:
        raise RuntimeError(f"Failed while checking required functions: {exc}") from exc

    if not found_routines:
        logger.warning(
            "information_schema.routines returned 0 rows for %s.%s; probing functions directly",
            settings.catalog,
            settings.schema,
        )
        for function_name in REQUIRED_FUNCTIONS:
            if not _probe_function_exists(settings.catalog, settings.schema, function_name):
                missing.append(f"function:{function_name}")
    else:
        for function_name in REQUIRED_FUNCTIONS:
            if function_name.lower() not in found_routines:
                missing.append(f"function:{function_name}")

    return missing


def _preview_sql(statement: str, limit: int = 220) -> str:
    single_line = " ".join(statement.split())
    if len(single_line) <= limit:
        return single_line
    return f"{single_line[:limit]}..."


def _normalize_state(value: Any) -> str:
    if value is None:
        return "UNKNOWN"
    text = str(value)
    if "." in text:
        text = text.split(".")[-1]
    return text.upper()


def _probe_table_exists(catalog: str, schema: str, table_name: str) -> bool:
    statement = f"SELECT 1 FROM {catalog}.{schema}.{table_name} LIMIT 1"
    try:
        execute_sql(statement, timeout_s=30)
        return True
    except Exception as exc:
        logger.warning("Table probe failed for %s.%s.%s: %s", catalog, schema, table_name, exc)
        return False


def _probe_function_exists(catalog: str, schema: str, function_name: str) -> bool:
    statement = f"DESCRIBE FUNCTION {catalog}.{schema}.{function_name}"
    try:
        execute_sql(statement, timeout_s=30)
        return True
    except Exception as exc:
        logger.warning("Function probe failed for %s.%s.%s: %s", catalog, schema, function_name, exc)
        return False
