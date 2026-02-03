import json
import os
import time
from typing import Any, Dict

from databricks.sdk import WorkspaceClient

from nba_runtime.config import CATALOG, SCHEMA, WAREHOUSE_ID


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


def execute_sql(statement: str) -> Dict[str, Any]:
    client = _get_client()
    if not WAREHOUSE_ID:
        raise ValueError(
            "DATABRICKS_WAREHOUSE_ID is required to execute SQL. "
            "Bind app resource 'sql_warehouse' in Databricks App settings."
        )

    resp = client.statement_execution.execute_statement(
        warehouse_id=WAREHOUSE_ID,
        statement=statement,
        catalog=CATALOG,
        schema=SCHEMA,
    )

    result = _await_statement(client, resp.statement_id)
    if result.get("status", {}).get("state") != "SUCCEEDED":
        raise RuntimeError(f"SQL failed: {result.get('status')}")
    return result


def _rows_as_dicts(result: Dict[str, Any]) -> list[Dict[str, Any]]:
    schema = result.get("result", {}).get("schema", [])
    columns = [col.get("name") for col in schema]
    rows = result.get("result", {}).get("data_array", [])
    return [dict(zip(columns, row)) for row in rows]


def call_uc_function(function_name: str, hcp_id: str) -> Dict[str, Any]:
    statement = f"SELECT {function_name}('{hcp_id}') AS result"
    result = execute_sql(statement)
    data = result.get("result", {}).get("data_array", [])
    if not data:
        return {}
    json_str = data[0][0]
    if not json_str:
        return {}
    return json.loads(json_str)


def ucf_hcp_signals(hcp_id: str) -> Dict[str, Any]:
    return call_uc_function(f"{CATALOG}.{SCHEMA}.ucf_hcp_signals", hcp_id)


def ucf_hcp_segment(hcp_id: str) -> Dict[str, Any]:
    return call_uc_function(f"{CATALOG}.{SCHEMA}.ucf_hcp_segment", hcp_id)


def ucf_next_best_action(hcp_id: str) -> Dict[str, Any]:
    return call_uc_function(f"{CATALOG}.{SCHEMA}.ucf_next_best_action", hcp_id)


def ucf_email_personalization(hcp_id: str) -> Dict[str, Any]:
    return call_uc_function(f"{CATALOG}.{SCHEMA}.ucf_email_personalization", hcp_id)


def fetch_contacts(rep_id: str, limit: int = 200) -> list[Dict[str, Any]]:
    safe_rep_id = rep_id.replace("'", "''")
    query_with_segment = f"""
    SELECT
      p.hcp_id,
      concat(p.first_name, ' ', p.last_name) AS name,
      p.specialty,
      p.institution,
      coalesce(i.last_interaction_sentiment, 'neutral') AS lastInteraction,
      get_json_object(ucf_hcp_segment(p.hcp_id), '$.segment') AS segment
    FROM {CATALOG}.{SCHEMA}.sales_rep_patch sp
    JOIN {CATALOG}.{SCHEMA}.hcp_profile p ON sp.hcp_id = p.hcp_id
    LEFT JOIN (
      SELECT hcp_id, max_by(last_interaction_sentiment, month) AS last_interaction_sentiment
      FROM {CATALOG}.{SCHEMA}.hcp_monthly_interactions
      GROUP BY hcp_id
    ) i ON p.hcp_id = i.hcp_id
    WHERE sp.rep_id = '{safe_rep_id}'
    LIMIT {limit}
    """

    query_without_segment = f"""
    SELECT
      p.hcp_id,
      concat(p.first_name, ' ', p.last_name) AS name,
      p.specialty,
      p.institution,
      coalesce(i.last_interaction_sentiment, 'neutral') AS lastInteraction,
      'Unknown' AS segment
    FROM {CATALOG}.{SCHEMA}.sales_rep_patch sp
    JOIN {CATALOG}.{SCHEMA}.hcp_profile p ON sp.hcp_id = p.hcp_id
    LEFT JOIN (
      SELECT hcp_id, max_by(last_interaction_sentiment, month) AS last_interaction_sentiment
      FROM {CATALOG}.{SCHEMA}.hcp_monthly_interactions
      GROUP BY hcp_id
    ) i ON p.hcp_id = i.hcp_id
    WHERE sp.rep_id = '{safe_rep_id}'
    LIMIT {limit}
    """

    query_fallback_any_patch = f"""
    SELECT
      p.hcp_id,
      concat(p.first_name, ' ', p.last_name) AS name,
      p.specialty,
      p.institution,
      'neutral' AS lastInteraction,
      'Unknown' AS segment
    FROM {CATALOG}.{SCHEMA}.sales_rep_patch sp
    JOIN {CATALOG}.{SCHEMA}.hcp_profile p ON sp.hcp_id = p.hcp_id
    LIMIT {limit}
    """

    query_fallback_profile = f"""
    SELECT
      p.hcp_id,
      concat(p.first_name, ' ', p.last_name) AS name,
      p.specialty,
      p.institution,
      'neutral' AS lastInteraction,
      'Unknown' AS segment
    FROM {CATALOG}.{SCHEMA}.hcp_profile p
    LIMIT {limit}
    """

    for idx, statement in enumerate(
        [query_with_segment, query_without_segment, query_fallback_any_patch, query_fallback_profile]
    ):
        try:
            rows = _rows_as_dicts(execute_sql(statement))
            if rows:
                return rows
        except Exception:
            if idx == 3:
                raise
            continue
    return []
