import json
from typing import Any, Dict

import mlflow

from agents.config import EXPERIMENT_NAME, MODEL
from agents.sql_tools import (
    ucf_email_personalization,
    ucf_hcp_segment,
    ucf_hcp_signals,
    ucf_next_best_action,
)

try:
    from agents import Agent, Runner, function_tool
except ImportError as exc:  # pragma: no cover
    raise ImportError(
        "OpenAI Agents SDK is required. Install the `openai-agents` package."
    ) from exc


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
    tools = [get_hcp_signals, get_hcp_segment, get_next_best_action, get_email_personalization]
    return Agent(
        name=f"nba_agent_{mode}",
        instructions=_instructions_for(mode),
        model=MODEL,
        tools=tools,
    )


def run_agent(hcp_id: str, mode: str, action_hint: str | None = None) -> Dict[str, Any]:
    mlflow.set_experiment(EXPERIMENT_NAME)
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
