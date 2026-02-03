import os
import json
from typing import Any, Dict

import mlflow
from databricks.sdk import WorkspaceClient

from nba_runtime.config import EXPERIMENT_NAME, MODEL
from nba_runtime.sql_tools import (
    ucf_email_personalization,
    ucf_hcp_segment,
    ucf_hcp_signals,
    ucf_next_best_action,
)

try:
    from agents import Agent, Runner, function_tool
    try:
        from agents import set_default_openai_client
    except ImportError:  # pragma: no cover
        set_default_openai_client = None
    AGENTS_SDK_AVAILABLE = True
except ImportError as exc:  # pragma: no cover
    AGENTS_SDK_AVAILABLE = False

    def function_tool(func):  # type: ignore[no-redef]
        return func

    Agent = None  # type: ignore[assignment]
    Runner = None  # type: ignore[assignment]
    set_default_openai_client = None  # type: ignore[assignment]

_OPENAI_CLIENT_CONFIGURED = False


@function_tool
def get_hcp_signals(hcp_id: str) -> Dict[str, Any]:
    return ucf_hcp_signals(hcp_id)


@function_tool
def get_hcp_segment(hcp_id: str) -> Dict[str, Any]:
    return ucf_hcp_segment(hcp_id)


@function_tool
def get_next_best_action(hcp_id: str) -> Dict[str, Any]:
    return ucf_next_best_action(hcp_id)


@function_tool
def get_email_personalization(hcp_id: str) -> Dict[str, Any]:
    return ucf_email_personalization(hcp_id)


def _instructions_for(mode: str) -> str:
    if mode == "email":
        return (
            "You draft personalized emails for pharma sales reps. "
            "Use tool outputs to craft a polite, concise email. "
            "Return JSON with keys: subject, greeting, body, cta, closing."
        )
    return (
        "You are an NBA assistant for pharma sales reps. "
        "Use tool outputs to recommend the next best action for the HCP. "
        "Return a concise JSON object with keys: action, confidence, rationale, talking_points. "
        "Use 3-5 talking points."
    )


def build_agent(mode: str) -> Agent:
    if not AGENTS_SDK_AVAILABLE or Agent is None:
        raise RuntimeError("OpenAI Agents SDK is not available.")
    tools = [get_hcp_signals, get_hcp_segment, get_next_best_action, get_email_personalization]
    return Agent(
        name=f"nba_agent_{mode}",
        instructions=_instructions_for(mode),
        model=MODEL,
        tools=tools,
    )


def run_agent(hcp_id: str, mode: str, action_hint: str | None = None) -> Dict[str, Any]:
    mlflow.set_experiment(EXPERIMENT_NAME)
    if not AGENTS_SDK_AVAILABLE or Runner is None or not _configure_openai_client():
        return _fallback_response(hcp_id, mode, action_hint)

    agent = build_agent(mode)

    prompt = f"Generate a response for HCP {hcp_id}."
    if mode == "nba":
        prompt = f"Recommend next best action for HCP {hcp_id}."
    elif mode == "email":
        prompt = f"Draft an outreach email for HCP {hcp_id}."
        if action_hint:
            prompt += f" Suggested action: {action_hint}."

    try:
        result = Runner.run_sync(agent, prompt)
    except Exception:
        return _fallback_response(hcp_id, mode, action_hint)
    output_text = result.output_text if hasattr(result, "output_text") else str(result)
    try:
        return json.loads(output_text)
    except json.JSONDecodeError:
        return {"raw": output_text}


def _fallback_response(hcp_id: str, mode: str, action_hint: str | None = None) -> Dict[str, Any]:
    # Fallback mode allows app startup even if openai-agents is not installed.
    if mode == "email":
        facts = ucf_email_personalization(hcp_id)
        first_name = facts.get("first_name", "Doctor")
        top_brand = facts.get("top_brand", "our therapy")
        action_text = action_hint or "Email"
        return {
            "subject": f"Follow-up regarding {top_brand}",
            "greeting": f"Hi Dr. {first_name},",
            "body": (
                f"I wanted to follow up based on your recent activity and share concise updates "
                f"that may support your patients. We can tailor details to your specialty focus."
            ),
            "cta": f"If helpful, I can send a brief summary or schedule a short {action_text.lower()} next week.",
            "closing": "Best regards,\\nYour Lilly field team",
            "note": "Generated using fallback mode because model provider is not fully configured.",
        }

    nba = ucf_next_best_action(hcp_id)
    signals = ucf_hcp_signals(hcp_id)
    segment = ucf_hcp_segment(hcp_id)
    return {
        "action": nba.get("action", "Email"),
        "confidence": nba.get("confidence", 0.5),
        "rationale": nba.get("rationale", "Based on recent engagement and intent signals."),
        "talking_points": [
            f"Segment: {segment.get('segment', 'Stable')}",
            f"TRx (last 3m): {signals.get('trx_last_3m', 0)}",
            f"Intent form fills (last 3m): {signals.get('form_fills_last_3m', 0)}",
        ],
        "note": "Generated using fallback mode because model provider is not fully configured.",
    }


def _workspace_host() -> str:
    host = os.environ.get("DATABRICKS_HOST", "")
    if host and not host.startswith("http://") and not host.startswith("https://"):
        host = f"https://{host}"
    return host


def _oauth_access_token() -> str | None:
    host = _workspace_host()
    client_id = os.environ.get("DATABRICKS_CLIENT_ID")
    client_secret = os.environ.get("DATABRICKS_CLIENT_SECRET")
    if not host or not client_id or not client_secret:
        return None

    try:
        wc = WorkspaceClient(host=host, client_id=client_id, client_secret=client_secret)
        auth_headers = wc.config.authenticate()
        auth = auth_headers.get("Authorization", "")
        if auth.lower().startswith("bearer "):
            return auth.split(" ", 1)[1]
    except Exception:
        return None
    return None


def _configure_openai_client() -> bool:
    global _OPENAI_CLIENT_CONFIGURED
    if _OPENAI_CLIENT_CONFIGURED:
        return True
    if set_default_openai_client is None:
        return False

    host = _workspace_host()
    if not host:
        return False

    api_key = os.environ.get("OPENAI_API_KEY") or _oauth_access_token()
    if not api_key:
        return False

    try:
        from openai import AsyncOpenAI

        base_url = f"{host.rstrip('/')}/serving-endpoints"
        if "OPENAI_API_KEY" not in os.environ:
            os.environ["OPENAI_API_KEY"] = api_key
        set_default_openai_client(AsyncOpenAI(api_key=api_key, base_url=base_url))
        _OPENAI_CLIENT_CONFIGURED = True
        return True
    except Exception:
        return False
