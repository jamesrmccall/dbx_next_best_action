from typing import Any, Dict

from nba_runtime.agent_core import run_agent


def run_nba_agent(hcp_id: str) -> Dict[str, Any]:
    return run_agent(hcp_id, mode="nba")
