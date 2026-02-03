from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, Optional

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from agents.agent_core import run_agent
from agents.sql_tools import fetch_contacts
from agent_server.agent import get_agent

app = FastAPI(title="NBA Agent App")

DEFAULT_REP_ID = "REP-001"


class InvocationRequest(BaseModel):
    hcp_id: str
    mode: str = "nba"
    action_hint: Optional[str] = None


@app.post("/invocations")
def invocations(request: InvocationRequest) -> Dict[str, Any]:
    agent = get_agent()
    output = agent.predict(None, request.dict())
    return {"output": output}


@app.get("/api/nba")
def nba(hcp_id: str):
    return run_agent(hcp_id, mode="nba")


@app.get("/api/email")
def email(hcp_id: str, action_hint: Optional[str] = None):
    return run_agent(hcp_id, mode="email", action_hint=action_hint)


@app.get("/api/contacts")
def contacts(rep_id: Optional[str] = None):
    return fetch_contacts(rep_id or DEFAULT_REP_ID)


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


_mount_static()
