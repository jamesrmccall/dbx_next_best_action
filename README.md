# Databricks Next Best Action (NBA) Demo

This repo contains an end-to-end MVP for a Pharma sales "Next Best Action" (NBA) demo on Databricks.
It uses Unity Catalog for synthetic data, SQL functions as agent tools, the OpenAI Agents SDK within
Databricks' agent framework, MLflow tracing, and a lightweight Databricks App (React) cockpit.

## What's Included

- Unity Catalog tables with synthetic 2025 HCP data
- Gold aggregate tables (precomputed signals, segment, and NBA)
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

## End-to-End Deployment (Databricks)

1. Create or pick a SQL Warehouse and note its `DATABRICKS_WAREHOUSE_ID`.
2. Install the Databricks CLI and authenticate to your workspace.
3. A Databricks Asset Bundle (DAB) packages jobs, apps, and configs so you can deploy the stack as a unit.
4. From the repo root, validate and deploy the bundle (you can use `dev` out of the box). Example:

```bash
databricks bundle validate
databricks bundle deploy --target dev
databricks bundle run nba_cockpit --target dev
```

5. Set bundle variables for the target: `var.existing_cluster_id`, `var.warehouse_id`, `var.catalog`, `var.schema`, and `var.model`.
6. Run the `setup_nba_data` job to create tables, functions, and synthetic data.
7. In Databricks App settings, bind app resources:
   - resource key `serving-endpoint` for model inference
   - resource key `sql-warehouse` for SQL tool execution
8. Build the UI (optional). The app entrypoint will attempt to build the React UI if `app/dist` is missing.
9. Start the Databricks App and open it in the browser.

## Run This After Deploy (Required)

`bundle deploy` only creates or updates workspace resources. It does not create data, and it does not restart the app process.

1. Run the setup job to create tables, functions, and synthetic data:

```bash
databricks bundle run setup_nba_data --target dev
```

The setup job also creates the MLflow tracing experiment (if missing) and prints the experiment ID.

2. Start or restart the app:

```bash
databricks bundle run nba_cockpit --target dev
```

If you update the UI, redeploy the bundle or restart the app to pick up the latest build.

## Local Dev (optional)

Install Python dependencies:

```bash
python -m pip install -r requirements.txt
```

Run the app API server:

```bash
python -m uvicorn agent_server.app:app --reload --port 8000
```

Smoke test streaming:

```bash
curl -N -X POST http://localhost:8000/api/generate/stream \
  -H "Content-Type: application/json" \
  -d '{"hcp_id":"HCP-00001","mode":"nba"}'
```

Run the React app:

```bash
cd app
npm install
npm run dev
```

## Databricks App Deploy

`app.yaml` provides a Databricks App entrypoint that runs `agent_server.app:app`.
The server exposes `/invocations` for agent execution and `/api/*` for the UI.
It maps app resources to env vars via:

- `SERVING_ENDPOINT <- serving-endpoint`
- `DATABRICKS_WAREHOUSE_ID <- sql-warehouse`

Databricks App runtime already injects `DATABRICKS_HOST`, `DATABRICKS_CLIENT_ID`, and
`DATABRICKS_CLIENT_SECRET`, which this app uses for OAuth M2M auth.

The entrypoint will build the React app (`npm install` + `npm run build`) if `app/dist` is missing.

For deployed-app debugging:

```bash
databricks apps logs nba-cockpit --follow
databricks apps get nba-cockpit --output json
```

Runtime readiness endpoint:

- `GET /api/health` returns binding and data readiness checks (`warehouse_bound`, `sql_ok`, `tables_ok`, etc.).

Streaming generation endpoint:

- `POST /api/generate/stream` (SSE) accepts `{ "hcp_id": "HCP-00001", "mode": "nba|email", "action_hint": "optional" }`.
- Event sequence includes `run_started`, tool-call events, `assistant_delta`, `final_output`, and terminal run events.
- Each NBA/email request is also traced to MLflow (`NBA_MLFLOW_EXPERIMENT`) with structured spans for request, tools, model call, and output parsing.

Example `/invocations` payload:

```json
{
  "input": [
    {
      "role": "user",
      "content": "{\\"hcp_id\\": \\"HCP-00001\\", \\"mode\\": \\"nba\\"}"
    }
  ]
}
```

## Configuration

Environment variables used by agent code:

- `DATABRICKS_HOST`
- `DATABRICKS_CLIENT_ID`
- `DATABRICKS_CLIENT_SECRET`
- `DATABRICKS_WAREHOUSE_ID`
- `SERVING_ENDPOINT`
- `NBA_CATALOG` (default: `main`)
- `NBA_SCHEMA` (default: `nba_demo`)
- `NBA_MODEL` (defaults to `SERVING_ENDPOINT` if present)
- `NBA_MLFLOW_EXPERIMENT` (default: `/Shared/nba-demo`)
- `NBA_MLFLOW_EXPERIMENT_ID` (optional; recommended in app runtime to avoid experiment-name lookup/create behavior)
- `MLFLOW_EXPERIMENT_ID` (optional; preferred in Databricks Apps when bound from an experiment resource)
- `MLFLOW_TRACKING_URI` (set to `databricks` in Databricks App runtime)
- `NBA_DISABLE_OPENAI_TRACING` (default: `true`; keeps OpenAI Agents SDK native tracing disabled so manual MLflow spans remain authoritative)
- `NBA_ENABLE_OPENAI_AUTOLOG` (default: `false`; set to `true` only if you explicitly want `mlflow.openai.autolog()` in addition to manual spans)
- `NBA_TRACE_PAYLOAD_MAX_CHARS` (default: `49152`; request-level trace payload budget before automatic compact/degraded mode)
- `NBA_TRACE_DEGRADED_FIELD_MAX_CHARS` (default: `1200`; per-field cap once degraded mode is active)
- `NBA_TRACE_PAYLOAD_DEBUG` (default: `false`; logs when budget transitions to degraded mode)

For OpenAI Agents SDK, ensure the OpenAI-compatible client is configured to point at the
Databricks serving endpoint. If you use `databricks-openai`, set the endpoint and auth according
to the workspace setup.

## Repo Structure

- `bundle.yaml`: Databricks Asset Bundle definition
- `sql/`: DDL + functions
- `data/`: synthetic data generator
- `nba_runtime/`: agent runtime and tools
- `notebooks/`: setup notebook for data
- `app/`: React Databricks App

## Notes

This demo uses fully synthetic data and is intended for internal enablement or demo purposes only.

## Verify MLflow Tracing

1. Call either `/api/nba?hcp_id=HCP-00001` or `/api/email?hcp_id=HCP-00001`.
2. Open the MLflow experiment configured by `NBA_MLFLOW_EXPERIMENT`.
3. Confirm a trace appears for each request with child spans for:
   - `nba_agent.generate` (root request span)
   - `nba_agent.tools` and individual `tool.*` spans
   - `nba_agent.model`
   - `nba_agent.parse_output`
