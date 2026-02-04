# Databricks notebook source
import os
from pathlib import Path


def resolve_repo_root() -> Path:
    # 1) Use bundle root if provided by Databricks
    bundle_root = os.environ.get("DATABRICKS_BUNDLE_ROOT")
    if bundle_root:
        return Path(bundle_root)

    # 2) Use file location when running as a .py notebook
    try:
        here = Path(__file__).resolve()
        for parent in [here.parent, *here.parents]:
            if (parent / "bundle.yaml").exists():
                return parent
    except NameError:
        pass

    # 3) Walk up from current working directory
    cwd = Path.cwd()
    for parent in [cwd, *cwd.parents]:
        if (parent / "bundle.yaml").exists():
            return parent

    # 4) Final fallback: assume repo is at CWD
    return cwd


repo_root = resolve_repo_root()

# COMMAND ----------

# Create tables
catalog = os.environ.get("NBA_CATALOG", "main")
schema = os.environ.get("NBA_SCHEMA", "nba_demo")
spark.sql(f"CREATE SCHEMA IF NOT EXISTS {catalog}.{schema}")
spark.sql(f"USE CATALOG {catalog}")
spark.sql(f"USE SCHEMA {schema}")

sql_path = repo_root / "sql" / "create_tables.sql"
with open(sql_path, "r", encoding="utf-8") as f:
    ddl_lines = [line for line in f if not line.lstrip().startswith("--")]

ddl = "\n".join(ddl_lines)
def split_sql(sql_text: str) -> list[str]:
    statements = []
    current = []
    in_single = False
    i = 0
    while i < len(sql_text):
        ch = sql_text[i]
        if ch == "'":
            current.append(ch)
            if in_single:
                if i + 1 < len(sql_text) and sql_text[i + 1] == "'":
                    current.append("'")
                    i += 1
                else:
                    in_single = False
            else:
                in_single = True
        elif ch == ";" and not in_single:
            stmt = "".join(current).strip()
            if stmt:
                statements.append(stmt)
            current = []
        else:
            current.append(ch)
        i += 1
    stmt = "".join(current).strip()
    if stmt:
        statements.append(stmt)
    return statements


for statement in split_sql(ddl):
    spark.sql(statement)

# COMMAND ----------

# Generate synthetic data
os.environ.setdefault("NBA_CATALOG", "main")
os.environ.setdefault("NBA_SCHEMA", "nba_demo")
os.environ.setdefault("NBA_SEED_CONFIG", str(repo_root / "data" / "seed_config.json"))

# Import generator
import sys
sys.path.append(str(repo_root))
from data.generate_synth_data import main as generate

generate()

# COMMAND ----------

# Build gold tables
gold_sql_path = repo_root / "sql" / "create_gold_tables.sql"
with open(gold_sql_path, "r", encoding="utf-8") as f:
    gold_lines = [line for line in f if not line.lstrip().startswith("--")]

gold_sql = "\n".join(gold_lines)
for idx, statement in enumerate(split_sql(gold_sql), start=1):
    print(f"Running gold SQL statement {idx}:")
    print(statement)
    spark.sql(statement)

# COMMAND ----------

# Create/replace functions
functions_dir = repo_root / "sql" / "functions"
for path in sorted(functions_dir.glob("*.sql")):
    with open(path, "r", encoding="utf-8") as f:
        func_sql = f.read()
    spark.sql(func_sql)

# COMMAND ----------

# Ensure MLflow experiment exists for tracing
try:
    import mlflow

    mlflow.set_tracking_uri(os.environ.get("MLFLOW_TRACKING_URI", "databricks"))
    experiment_name = os.environ.get("NBA_MLFLOW_EXPERIMENT", "/Shared/nba-demo")
    experiment = mlflow.get_experiment_by_name(experiment_name)
    if experiment is None:
        experiment_id = mlflow.create_experiment(experiment_name)
        print(f"Created MLflow experiment '{experiment_name}' (id={experiment_id}).")
    else:
        experiment_id = experiment.experiment_id
        print(f"MLflow experiment already exists '{experiment_name}' (id={experiment_id}).")

    print("Set NBA_MLFLOW_EXPERIMENT_ID to this value in app settings:")
    print(experiment_id)
except Exception as exc:
    print(f"Warning: unable to create/resolve MLflow experiment for tracing: {exc}")
