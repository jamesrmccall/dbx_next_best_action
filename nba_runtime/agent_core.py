import json
from typing import Any, Dict

import mlflow

from nba_runtime.config import EXPERIMENT_NAME, MODEL
from nba_runtime.sql_tools import (
    ucf_email_personalization,
    ucf_hcp_segment,
    ucf_hcp_signals,
    ucf_next_best_action,
)

try:
    from agents import Agent, Runner, function_tool
    AGENTS_SDK_AVAILABLE = True
except ImportError as exc:  # pragma: no cover
    AGENTS_SDK_AVAILABLE = False

    def function_tool(func):  # type: ignore[no-redef]
        return func

    Agent = None  # type: ignore[assignment]
    Runner = None  # type: ignore[assignment]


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
    if not AGENTS_SDK_AVAILABLE or Runner is None:
        return _fallback_response(hcp_id, mode, action_hint)

    agent = build_agent(mode)

    prompt = f"Generate a response for HCP {hcp_id}."
    if mode == "nba":
        prompt = f"Recommend next best action for HCP {hcp_id}."
    elif mode == "email":
        prompt = f"Draft an outreach email for HCP {hcp_id}."
        if action_hint:
            prompt += f" Suggested action: {action_hint}."

    result = Runner.run_sync(agent, prompt)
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
            "note": "Generated using fallback mode because OpenAI Agents SDK is unavailable.",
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
        "note": "Generated using fallback mode because OpenAI Agents SDK is unavailable.",
    }
