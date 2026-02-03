import os

CATALOG = os.environ.get("NBA_CATALOG", "main")
SCHEMA = os.environ.get("NBA_SCHEMA", "nba_demo")
WAREHOUSE_ID = os.environ.get("DATABRICKS_WAREHOUSE_ID", "")
MODEL = os.environ.get("SERVING_ENDPOINT") or os.environ.get("NBA_MODEL", "databricks-gpt-5-2")

EXPERIMENT_NAME = os.environ.get("NBA_MLFLOW_EXPERIMENT", "/Shared/nba-demo")
