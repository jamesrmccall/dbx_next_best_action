from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, Optional

from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from agent_server.agent import get_agent
from nba_runtime.agent_core import generate_stream, run_agent
from nba_runtime.schemas import GenerationMode
from nba_runtime.sql_tools import (
    check_health,
    fetch_contacts,
    fetch_sales_reps,
    ucf_hcp_segment,
    ucf_hcp_signals,
)
from nba_runtime.streaming import sse_event

app = FastAPI(title="NBA Agent App")

DEFAULT_REP_ID = "REP-001"


class ResponsesInvocation(BaseModel):
    input: Optional[list[Dict[str, Any]]] = None
    stream: Optional[bool] = None
    hcp_id: Optional[str] = None
    mode: Optional[str] = None
    action_hint: Optional[str] = None


class GenerationRequest(BaseModel):
    hcp_id: str
    mode: GenerationMode
    action_hint: Optional[str] = None


@app.on_event("startup")
def startup_log() -> None:
    health = check_health()
    status = "healthy" if _is_ready(health) else "degraded"
    print(
        "NBA app startup health: "
        f"status={status}, missing_config={health.get('missing_config', [])}, details={health.get('details', {})}"
    )


@app.post("/invocations")
def invocations(request: ResponsesInvocation) -> Dict[str, Any]:
    payload = request.dict()
    hcp_id = payload.get("hcp_id")
    mode = payload.get("mode") or "nba"
    action_hint = payload.get("action_hint")

    if not hcp_id and payload.get("input"):
        hcp_id, mode, action_hint = _extract_from_messages(payload["input"], mode, action_hint)

    if not hcp_id:
        output = {
            "message": "Please include an hcp_id in the request input (e.g., HCP-00001).",
            "expected_format": {"hcp_id": "HCP-00001", "mode": "nba|email"},
        }
        output_text = json.dumps(output)
        return {
            "output_text": output_text,
            "output": [
                {
                    "role": "assistant",
                    "content": [{"type": "output_text", "text": output_text}],
                }
            ],
        }

    agent = get_agent()
    output = agent.predict(None, {"hcp_id": hcp_id, "mode": mode, "action_hint": action_hint})
    output_text = json.dumps(output)
    return {
        "output_text": output_text,
        "output": [
            {
                "role": "assistant",
                "content": [{"type": "output_text", "text": output_text}],
            }
        ],
    }


@app.get("/api/health")
def health() -> Dict[str, Any]:
    status = check_health(force_refresh=True)
    if not _is_ready(status):
        print(
            "Health check degraded: "
            f"missing_config={status.get('missing_config', [])}, details={status.get('details', {})}"
        )
    return status


@app.get("/api/nba")
def nba(hcp_id: str):
    readiness = check_health()
    readiness_error = _readiness_error(readiness, require_model=True)
    if readiness_error:
        return _error_response(
            status_code=503,
            error_code="runtime_not_ready",
            message="Runtime readiness check failed",
            details=readiness_error,
        )
    try:
        return run_agent(hcp_id, mode="nba")
    except Exception as exc:
        return _error_response(
            status_code=502,
            error_code="nba_generation_failed",
            message="NBA generation failed",
            details={"exception": str(exc), "hcp_id": hcp_id},
        )


@app.get("/api/email")
def email(hcp_id: str, action_hint: Optional[str] = None):
    readiness = check_health()
    readiness_error = _readiness_error(readiness, require_model=True)
    if readiness_error:
        return _error_response(
            status_code=503,
            error_code="runtime_not_ready",
            message="Runtime readiness check failed",
            details=readiness_error,
        )
    try:
        return run_agent(hcp_id, mode="email", action_hint=action_hint)
    except Exception as exc:
        return _error_response(
            status_code=502,
            error_code="email_generation_failed",
            message="Email generation failed",
            details={"exception": str(exc), "hcp_id": hcp_id},
        )


@app.post("/api/generate/stream")
def generate_stream_endpoint(request: GenerationRequest):
    readiness = check_health()
    if not _is_ready(readiness):
        return _error_response(
            status_code=503,
            error_code="runtime_not_ready",
            message="Runtime readiness check failed",
            details=readiness,
        )

    def event_iter():
        for event in generate_stream(request.hcp_id, request.mode, request.action_hint):
            yield sse_event(event["event"], event["data"])

    return StreamingResponse(event_iter(), media_type="text/event-stream")


@app.get("/api/contacts")
def contacts(rep_id: Optional[str] = None):
    readiness = check_health()
    readiness_error = _readiness_error(readiness, require_model=False)
    if readiness_error:
        return _error_response(
            status_code=503,
            error_code="runtime_not_ready",
            message="Runtime readiness check failed",
            details=readiness_error,
        )
    try:
        rows = fetch_contacts(rep_id or DEFAULT_REP_ID)
        print(f"/api/contacts rep_id={rep_id or DEFAULT_REP_ID} rows={len(rows)}")
        return rows
    except Exception as exc:
        return _error_response(
            status_code=502,
            error_code="contacts_query_failed",
            message="Failed to load contacts from Databricks SQL",
            details={"exception": str(exc), "rep_id": rep_id or DEFAULT_REP_ID},
        )


@app.get("/api/reps")
def reps():
    readiness = check_health()
    readiness_error = _readiness_error(readiness, require_model=False)
    if readiness_error:
        return _error_response(
            status_code=503,
            error_code="runtime_not_ready",
            message="Runtime readiness check failed",
            details=readiness_error,
        )
    try:
        rows = fetch_sales_reps()
        print(f"/api/reps rows={len(rows)}")
        return rows
    except Exception as exc:
        return _error_response(
            status_code=502,
            error_code="reps_query_failed",
            message="Failed to load sales reps from Databricks SQL",
            details={"exception": str(exc)},
        )


@app.get("/api/signals")
def signals(hcp_id: str):
    readiness = check_health()
    readiness_error = _readiness_error(readiness, require_model=False)
    if readiness_error:
        return _error_response(
            status_code=503,
            error_code="runtime_not_ready",
            message="Runtime readiness check failed",
            details=readiness_error,
        )
    try:
        signals_data = ucf_hcp_signals(hcp_id)
        segment_data = ucf_hcp_segment(hcp_id)
        payload = {**signals_data, **segment_data}
        if not payload:
            return _error_response(
                status_code=404,
                error_code="signals_not_found",
                message="No signals were found for the selected HCP",
                details={"hcp_id": hcp_id},
            )
        return payload
    except Exception as exc:
        return _error_response(
            status_code=502,
            error_code="signals_query_failed",
            message="Failed to load HCP signals from Databricks SQL",
            details={"exception": str(exc), "hcp_id": hcp_id},
        )


def _mount_static() -> None:
    root = Path(__file__).resolve().parents[1]
    dist_dir = root / "app" / "dist"
    if dist_dir.exists():
        app.mount("/", StaticFiles(directory=dist_dir, html=True), name="static")
        return

    index_path = root / "app" / "index.html"
    if index_path.exists():

        @app.get("/")
        def root_index():
            return FileResponse(index_path)


def _extract_from_messages(
    messages: list[Dict[str, Any]], default_mode: str, default_action: Optional[str]
) -> tuple[Optional[str], str, Optional[str]]:
    if not messages:
        return None, default_mode, default_action

    last = messages[-1]
    content = last.get("content")
    if isinstance(content, list) and content:
        content = content[0].get("text") or content[0].get("content")

    if isinstance(content, dict):
        hcp_id = content.get("hcp_id")
        mode = content.get("mode", default_mode)
        action_hint = content.get("action_hint", default_action)
        return hcp_id, mode, action_hint

    if isinstance(content, str):
        try:
            parsed = json.loads(content)
            hcp_id = parsed.get("hcp_id")
            mode = parsed.get("mode", default_mode)
            action_hint = parsed.get("action_hint", default_action)
            return hcp_id, mode, action_hint
        except json.JSONDecodeError:
            match = re.search(r"(HCP-\d{5})", content)
            return (match.group(1) if match else None), default_mode, default_action

    return None, default_mode, default_action


def _is_ready(health: Dict[str, Any]) -> bool:
    return bool(
        health.get("warehouse_bound")
        and health.get("serving_endpoint_bound")
        and health.get("sql_ok")
        and health.get("tables_ok")
        and health.get("model_ok")
    )


def _readiness_error(health: Dict[str, Any], *, require_model: bool = True) -> Dict[str, Any] | None:
    checks = [health.get("warehouse_bound"), health.get("sql_ok"), health.get("tables_ok")]
    if require_model:
        checks.extend([health.get("serving_endpoint_bound"), health.get("model_ok")])
    if all(bool(item) for item in checks):
        return None
    return health


def _error_response(
    status_code: int, error_code: str, message: str, details: Dict[str, Any] | None = None
) -> JSONResponse:
    if status_code >= 500:
        print(f"API error: status={status_code}, code={error_code}, message={message}, details={details or {}}")
    return JSONResponse(
        status_code=status_code,
        content={"error_code": error_code, "message": message, "details": details or {}},
    )


_mount_static()
