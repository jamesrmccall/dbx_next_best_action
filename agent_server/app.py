from __future__ import annotations

from pathlib import Path
import json
import re
from typing import Any, Dict, Optional

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from nba_runtime.agent_core import run_agent
from nba_runtime.sql_tools import fetch_contacts, ucf_hcp_signals, ucf_hcp_segment
from agent_server.agent import get_agent

app = FastAPI(title="NBA Agent App")

DEFAULT_REP_ID = "REP-001"


class ResponsesInvocation(BaseModel):
    input: Optional[list[Dict[str, Any]]] = None
    stream: Optional[bool] = None
    hcp_id: Optional[str] = None
    mode: Optional[str] = None
    action_hint: Optional[str] = None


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


@app.get("/api/nba")
def nba(hcp_id: str):
    try:
        return run_agent(hcp_id, mode="nba")
    except Exception:
        return {
            "action": "Email",
            "confidence": 0.5,
            "rationale": "Fallback recommendation because live model/tool call failed.",
            "talking_points": [
                "Highlight recent evidence updates.",
                "Offer concise summary based on specialty.",
                "Propose a short follow-up call.",
            ],
        }


@app.get("/api/email")
def email(hcp_id: str, action_hint: Optional[str] = None):
    try:
        return run_agent(hcp_id, mode="email", action_hint=action_hint)
    except Exception:
        return {
            "subject": "Quick follow-up",
            "greeting": "Hi Doctor,",
            "body": "I wanted to share a concise update and offer any information relevant to your practice.",
            "cta": "Would you be open to a short follow-up next week?",
            "closing": "Best regards,\\nYour Lilly field team",
        }


@app.get("/api/contacts")
def contacts(rep_id: Optional[str] = None):
    try:
        rows = fetch_contacts(rep_id or DEFAULT_REP_ID)
        print(f"/api/contacts returned {len(rows)} rows for rep_id={rep_id or DEFAULT_REP_ID}")
        return rows
    except Exception as exc:
        print(f"/api/contacts failed: {exc}")
        return []


@app.get("/api/signals")
def signals(hcp_id: str):
    try:
        signals_data = ucf_hcp_signals(hcp_id)
        segment_data = ucf_hcp_segment(hcp_id)
        return {**signals_data, **segment_data}
    except Exception:
        return {"hcp_id": hcp_id, "segment": "Unknown"}


def _mount_static() -> None:
    root = Path(__file__).resolve().parents[1]
    dist_dir = root / "app" / "dist"
    if dist_dir.exists():
        app.mount("/", StaticFiles(directory=dist_dir, html=True), name="static")
        return
    # Fallback to source index for local dev previews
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
        # Responses API content blocks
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
            match = re.search(r"(HCP-\\d{5})", content)
            return (match.group(1) if match else None), default_mode, default_action

    return None, default_mode, default_action


_mount_static()
