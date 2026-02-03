from typing import Optional

from fastapi import FastAPI

from nba_runtime.email_agent import run_email_agent
from nba_runtime.nba_agent import run_nba_agent
from nba_runtime.sql_tools import fetch_contacts

app = FastAPI(title="NBA Agent API")

DEFAULT_REP_ID = "REP-001"


@app.get("/api/nba")
def nba(hcp_id: str):
    return run_nba_agent(hcp_id)


@app.get("/api/email")
def email(hcp_id: str, action_hint: Optional[str] = None):
    return run_email_agent(hcp_id, action_hint)


@app.get("/api/contacts")
def contacts(rep_id: Optional[str] = None):
    return fetch_contacts(rep_id or DEFAULT_REP_ID)
