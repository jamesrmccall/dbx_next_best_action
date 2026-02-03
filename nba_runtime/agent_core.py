import json
import os
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, Generator

import mlflow
from databricks.sdk import WorkspaceClient

from nba_runtime.config import get_settings
from nba_runtime.schemas import GenerationMode, parse_generation_output
from nba_runtime.sql_tools import (
    ucf_email_personalization,
    ucf_hcp_segment,
    ucf_hcp_signals,
    ucf_next_best_action,
)

try:
    from agents import Agent, Runner
    try:
        from agents import set_default_openai_client
    except ImportError:  # pragma: no cover
        set_default_openai_client = None
    AGENTS_SDK_AVAILABLE = True
except ImportError:  # pragma: no cover
    AGENTS_SDK_AVAILABLE = False
    Agent = None  # type: ignore[assignment]
    Runner = None  # type: ignore[assignment]
    set_default_openai_client = None  # type: ignore[assignment]

_OPENAI_CLIENT_CONFIGURED = False
_TRACING_CONFIGURED = False

EVENT_RUN_STARTED = "run_started"
EVENT_TOOL_CALL_STARTED = "tool_call_started"
EVENT_TOOL_CALL_OUTPUT = "tool_call_output"
EVENT_TOOL_CALL_COMPLETED = "tool_call_completed"
EVENT_ASSISTANT_DELTA = "assistant_delta"
EVENT_FINAL_OUTPUT = "final_output"
EVENT_RUN_FAILED = "run_failed"
EVENT_RUN_COMPLETED = "run_completed"


def _instructions_for(mode: GenerationMode) -> str:
    if mode == "email":
        return (
            "You draft personalized emails for pharma sales reps. "
            "Use the provided JSON context and return JSON with keys: subject, greeting, body, cta, closing."
        )
    return (
        "You are an NBA assistant for pharma sales reps. "
        "Use the provided JSON context and return JSON with keys: action, confidence, rationale, talking_points. "
        "Use 3-5 talking points."
    )


def build_agent(mode: GenerationMode) -> Agent:
    if not AGENTS_SDK_AVAILABLE or Agent is None:
        raise RuntimeError("OpenAI Agents SDK is not available.")
    settings = get_settings()
    return Agent(
        name=f"nba_agent_{mode}",
        instructions=_instructions_for(mode),
        model=settings.model,
        tools=[],
    )


def generate_stream(
    hcp_id: str, mode: GenerationMode, action_hint: str | None = None
) -> Generator[Dict[str, Any], None, None]:
    run_id = str(uuid.uuid4())
    started_at = _now_iso()

    yield {"event": EVENT_RUN_STARTED, "data": {"run_id": run_id, "hcp_id": hcp_id, "mode": mode, "started_at": started_at}}

    tool_context: Dict[str, Any] = {}
    try:
        for event in _gather_tool_context(hcp_id, mode, action_hint):
            yield event
            if event["event"] == EVENT_TOOL_CALL_OUTPUT:
                tool_context[event["data"]["tool_name"]] = event["data"].get("output")
    except Exception as exc:
        error_payload = {
            "run_id": run_id,
            "error_code": "tool_call_failed",
            "message": str(exc),
        }
        yield {"event": EVENT_RUN_FAILED, "data": error_payload}
        return

    try:
        parsed_output, raw_text = _generate_structured_output(hcp_id, mode, action_hint, tool_context)
        for index, chunk in enumerate(_chunk_text(raw_text or json.dumps(parsed_output), size=80)):
            yield {
                "event": EVENT_ASSISTANT_DELTA,
                "data": {"run_id": run_id, "mode": mode, "index": index, "delta": chunk},
            }

        yield {
            "event": EVENT_FINAL_OUTPUT,
            "data": {"run_id": run_id, "mode": mode, "output": parsed_output, "raw": raw_text},
        }
        yield {
            "event": EVENT_RUN_COMPLETED,
            "data": {"run_id": run_id, "mode": mode, "completed_at": _now_iso()},
        }
    except Exception as exc:
        yield {
            "event": EVENT_RUN_FAILED,
            "data": {"run_id": run_id, "error_code": "generation_failed", "message": str(exc)},
        }


def run_agent(hcp_id: str, mode: GenerationMode, action_hint: str | None = None) -> Dict[str, Any]:
    final_output: Dict[str, Any] | None = None
    run_error: str | None = None

    for event in generate_stream(hcp_id=hcp_id, mode=mode, action_hint=action_hint):
        if event["event"] == EVENT_FINAL_OUTPUT:
            final_output = event["data"]["output"]
        if event["event"] == EVENT_RUN_FAILED:
            run_error = event["data"].get("message", "Generation failed")

    if run_error:
        raise RuntimeError(run_error)
    if final_output is None:
        raise RuntimeError("No output was generated")
    return final_output


def _gather_tool_context(
    hcp_id: str, mode: GenerationMode, action_hint: str | None
) -> Generator[Dict[str, Any], None, None]:
    tools = [
        ("get_hcp_signals", ucf_hcp_signals),
        ("get_hcp_segment", ucf_hcp_segment),
    ]
    if mode == "nba":
        tools.append(("get_next_best_action", ucf_next_best_action))
    else:
        tools.append(("get_email_personalization", ucf_email_personalization))
        if not action_hint:
            tools.append(("get_next_best_action", ucf_next_best_action))

    for tool_name, tool_fn in tools:
        yield {
            "event": EVENT_TOOL_CALL_STARTED,
            "data": {"tool_name": tool_name, "args": {"hcp_id": hcp_id}},
        }
        output = tool_fn(hcp_id)
        yield {
            "event": EVENT_TOOL_CALL_OUTPUT,
            "data": {"tool_name": tool_name, "output": output},
        }
        yield {
            "event": EVENT_TOOL_CALL_COMPLETED,
            "data": {"tool_name": tool_name, "status": "ok"},
        }


def _generate_structured_output(
    hcp_id: str, mode: GenerationMode, action_hint: str | None, tool_context: Dict[str, Any]
) -> tuple[Dict[str, Any], str]:
    settings = get_settings()
    mlflow.set_experiment(settings.experiment_name)

    raw_output = _run_model(hcp_id, mode, action_hint, tool_context)
    parsed, raw_text = parse_generation_output(mode, raw_output)
    return parsed, raw_text or ""


def _run_model(
    hcp_id: str, mode: GenerationMode, action_hint: str | None, tool_context: Dict[str, Any]
) -> Dict[str, Any] | str:
    settings = get_settings()
    _configure_tracing()

    if not AGENTS_SDK_AVAILABLE or Runner is None or not _configure_openai_client():
        if settings.allow_fallback:
            return _fallback_response(mode, action_hint, tool_context)
        raise RuntimeError("Model client is not configured. Configure serving endpoint and model auth.")

    agent = build_agent(mode)
    prompt_payload = {"hcp_id": hcp_id, "mode": mode, "action_hint": action_hint, "context": tool_context}
    prompt = (
        "Generate a JSON response from this payload. Do not use markdown fences.\n"
        f"{json.dumps(prompt_payload)}"
    )

    try:
        result = Runner.run_sync(agent, prompt)
    except Exception as exc:
        if settings.allow_fallback:
            return _fallback_response(mode, action_hint, tool_context)
        raise RuntimeError(f"Model execution failed: {exc}") from exc

    output_text = result.output_text if hasattr(result, "output_text") else str(result)
    try:
        decoded = json.loads(output_text)
        if isinstance(decoded, dict):
            return decoded
    except json.JSONDecodeError:
        pass
    return output_text


def _fallback_response(
    mode: GenerationMode, action_hint: str | None, tool_context: Dict[str, Any]
) -> Dict[str, Any]:
    if mode == "email":
        personalization = tool_context.get("get_email_personalization", {})
        first_name = personalization.get("first_name", "Doctor")
        top_brand = personalization.get("top_brand", "our therapy")
        action_text = (action_hint or "follow-up").lower()
        return {
            "subject": f"Quick follow-up regarding {top_brand}",
            "greeting": f"Hi Dr. {first_name},",
            "body": "I wanted to share a concise update tailored to your recent signals and specialty focus.",
            "cta": f"Would a short {action_text} next week be helpful?",
            "closing": "Best regards,\nYour Lilly field team",
        }

    nba = tool_context.get("get_next_best_action", {})
    signals = tool_context.get("get_hcp_signals", {})
    segment = tool_context.get("get_hcp_segment", {})
    return {
        "action": nba.get("action", "Email"),
        "confidence": nba.get("confidence", 0.6),
        "rationale": nba.get("rationale", "Based on recent prescribing and engagement signals."),
        "talking_points": [
            f"Segment: {segment.get('segment', 'Stable')}",
            f"TRx (3m): {signals.get('trx_last_3m', 0)}",
            f"Intent form fills (3m): {signals.get('form_fills_last_3m', 0)}",
        ],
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


def _configure_tracing() -> None:
    global _TRACING_CONFIGURED
    if _TRACING_CONFIGURED:
        return

    settings = get_settings()
    if settings.disable_openai_tracing:
        os.environ.setdefault("OPENAI_AGENTS_DISABLE_TRACING", "1")
        if AGENTS_SDK_AVAILABLE:  # pragma: no cover - depends on installed SDK
            try:
                import agents

                if hasattr(agents, "set_tracing_disabled"):
                    agents.set_tracing_disabled(True)
            except Exception:
                pass
        print("OpenAI Agents tracing disabled in app runtime; using MLflow tracing.")
    else:
        print("OpenAI Agents tracing enabled in app runtime.")

    _TRACING_CONFIGURED = True


def _chunk_text(text: str, size: int) -> list[str]:
    if not text:
        return []
    return [text[i : i + size] for i in range(0, len(text), size)]


def _now_iso() -> str:
    return datetime.now(tz=timezone.utc).isoformat()
