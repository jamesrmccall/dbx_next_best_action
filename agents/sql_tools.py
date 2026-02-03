import json
import time
from dataclasses import dataclass
from typing import Any, Dict

from databricks.sdk import WorkspaceClient

from agents.config import CATALOG, SCHEMA, WAREHOUSE_ID


@dataclass
class SqlResult:
    data: Dict[str, Any]


def _get_client() -> WorkspaceClient:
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
        raise ValueError("DATABRICKS_WAREHOUSE_ID is required to execute SQL")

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
    statement = f\"\"\"\n+    SELECT\n+      p.hcp_id,\n+      concat(p.first_name, ' ', p.last_name) AS name,\n+      p.specialty,\n+      p.institution,\n+      coalesce(i.last_interaction_sentiment, 'neutral') AS lastInteraction,\n+      get_json_object(ucf_hcp_segment(p.hcp_id), '$.segment') AS segment\n+    FROM {CATALOG}.{SCHEMA}.sales_rep_patch sp\n+    JOIN {CATALOG}.{SCHEMA}.hcp_profile p ON sp.hcp_id = p.hcp_id\n+    LEFT JOIN (\n+      SELECT hcp_id, max_by(last_interaction_sentiment, month) AS last_interaction_sentiment\n+      FROM {CATALOG}.{SCHEMA}.hcp_monthly_interactions\n+      GROUP BY hcp_id\n+    ) i ON p.hcp_id = i.hcp_id\n+    WHERE sp.rep_id = '{rep_id}'\n+    LIMIT {limit}\n+    \"\"\"\n+    result = execute_sql(statement)\n+    return _rows_as_dicts(result)\n*** End Patch"}}
