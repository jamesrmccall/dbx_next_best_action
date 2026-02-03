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
for statement in [s.strip() for s in ddl.split(";") if s.strip()]:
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
for idx, statement in enumerate([s.strip() for s in gold_sql.split(";") if s.strip()], start=1):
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
