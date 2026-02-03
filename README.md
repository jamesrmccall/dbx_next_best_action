# Databricks Next Best Action (NBA) Demo

This repo contains an end-to-end MVP for a Pharma sales "Next Best Action" (NBA) demo on Databricks.
It uses Unity Catalog for synthetic data, SQL functions as agent tools, the OpenAI Agents SDK within
Databricks' agent framework, MLflow tracing, and a lightweight Databricks App (React) cockpit.

## What's Included

- Unity Catalog tables with synthetic 2025 HCP data
- Unity Catalog SQL functions that return JSON for agent tools
- One unified agent used for NBA + email modes (OpenAI Agents SDK)
- MLflow `ResponsesAgent` wrapping for tracing (mode-driven prompts)
- A React Databricks App for reps (My Contacts + HCP detail)

## Quick Start (Databricks)

1. Configure bundle variables (catalog, schema, warehouse, model endpoint).
2. Deploy the bundle.
3. Run the setup notebook/job to create tables and load synthetic data.
4. Launch the app and test the NBA/email flows.

Bundle variables to set:

- `var.existing_cluster_id`
- `var.warehouse_id`
- `var.catalog`
- `var.schema`
- `var.model`

## Local Dev (optional)

Run the agent API server:

```bash
python -m uvicorn agents.server:app --reload
```

Run the app:

```bash
cd app
npm install
npm run dev
```

## Databricks App Deploy

`app.yaml` provides a Databricks App entrypoint that runs `agent_server.app:app`.
The server exposes `/invocations` for agent execution and `/api/*` for the UI.

## Configuration

Environment variables used by agent code:

- `DATABRICKS_HOST`
- `DATABRICKS_TOKEN`
- `DATABRICKS_WAREHOUSE_ID`
- `NBA_CATALOG` (default: `main`)
- `NBA_SCHEMA` (default: `nba_demo`)
- `NBA_MODEL` (default: `databricks-gpt-5-2`)

For OpenAI Agents SDK, ensure the OpenAI-compatible client is configured to point at the
Databricks serving endpoint. If you use `databricks-openai`, set the endpoint and auth according
to the workspace setup.

## Repo Structure

- `bundle.yaml`: Databricks Asset Bundle definition
- `sql/`: DDL + functions
- `data/`: synthetic data generator
- `agents/`: agent runtime and tools
- `notebooks/`: setup notebook for data
- `app/`: React Databricks App

## Notes

This demo uses fully synthetic data and is intended for internal enablement or demo purposes only.
