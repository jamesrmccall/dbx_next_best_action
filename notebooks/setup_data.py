# Databricks notebook source
import os
from pathlib import Path

# Resolve repo root (assumes notebook is run from the repo directory or a Databricks Repo mount)
repo_root = Path(os.getcwd())
if not (repo_root / "data").exists():
    # Fallback: adjust this path if you run from a Databricks Repo
    repo_root = Path("/Workspace/Repos/<user>/dbx_next_best_action")

# COMMAND ----------

# Create tables
sql_path = repo_root / "sql" / "create_tables.sql"
with open(sql_path, "r", encoding="utf-8") as f:
    ddl = f.read()

for statement in [s.strip() for s in ddl.split(";") if s.strip()]:
    spark.sql(statement)

# COMMAND ----------

# Create/replace functions
functions_dir = repo_root / "sql" / "functions"
for path in sorted(functions_dir.glob("*.sql")):
    with open(path, "r", encoding="utf-8") as f:
        func_sql = f.read()
    spark.sql(func_sql)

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
