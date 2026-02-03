from typing import Any, Dict

from nba_runtime.agent_core import run_agent


def run_email_agent(hcp_id: str, action_hint: str | None = None) -> Dict[str, Any]:
    return run_agent(hcp_id, mode="email", action_hint=action_hint)
