import asyncio
import contextvars
import json
import os
import queue
import threading
import time
import uuid
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, Dict, Generator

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
    from agents import Agent, Runner, function_tool
    try:
        from agents import set_default_openai_api, set_default_openai_client
    except ImportError:  # pragma: no cover
        set_default_openai_api = None
        set_default_openai_client = None
    try:
        from agents.tracing import set_trace_processors
    except ImportError:  # pragma: no cover
        set_trace_processors = None
    AGENTS_SDK_AVAILABLE = True
except ImportError:  # pragma: no cover
    AGENTS_SDK_AVAILABLE = False
    Agent = None  # type: ignore[assignment]
    Runner = None  # type: ignore[assignment]
    function_tool = None  # type: ignore[assignment]
    set_default_openai_api = None  # type: ignore[assignment]
    set_default_openai_client = None  # type: ignore[assignment]
    set_trace_processors = None  # type: ignore[assignment]

_OPENAI_CLIENT_CONFIGURED = False
_TRACING_CONFIGURED = False
_MLFLOW_TRACING_CONFIGURED = False

EVENT_RUN_STARTED = "run_started"
EVENT_TOOL_CALL_STARTED = "tool_call_started"
EVENT_TOOL_CALL_OUTPUT = "tool_call_output"
EVENT_TOOL_CALL_COMPLETED = "tool_call_completed"
EVENT_ASSISTANT_DELTA = "assistant_delta"
EVENT_FINAL_OUTPUT = "final_output"
EVENT_RUN_FAILED = "run_failed"
EVENT_RUN_COMPLETED = "run_completed"

SPAN_TYPE_CHAIN = "CHAIN"
SPAN_TYPE_RETRIEVER = "RETRIEVER"
SPAN_TYPE_CHAT_MODEL = "CHAT_MODEL"
SPAN_TYPE_PARSER = "PARSER"

CHAT_MESSAGES_ATTR = "mlflow.chat.messages"
CHAT_TOOLS_ATTR = "mlflow.chat.tools"


@dataclass(frozen=True)
class _ToolSpec:
    name: str
    fn: Callable[[str], Dict[str, Any]]
    description: str


@dataclass
class _AgentToolRuntime:
    run_id: str
    hcp_id: str
    mode: GenerationMode
    action_hint: str | None
    emit_event: Callable[[Dict[str, Any]], None]
    tool_context: Dict[str, Any] = field(default_factory=dict)


@dataclass
class _TraceBudgetState:
    max_chars: int
    degraded_field_max_chars: int
    debug: bool = False
    chars_estimate: int = 0
    degraded: bool = False

    def note_payload(self, payload_chars: int) -> None:
        if payload_chars <= 0:
            return
        self.chars_estimate += payload_chars
        if not self.degraded and self.chars_estimate > self.max_chars:
            self.degraded = True
            if self.debug:
                print(
                    "Trace payload budget exceeded; switching to degraded trace mode "
                    f"(estimate={self.chars_estimate}, budget={self.max_chars})."
                )

    def effective_limit(self, requested_max_chars: int) -> int:
        safe_requested = max(1, requested_max_chars)
        if not self.degraded:
            return safe_requested
        return max(1, min(safe_requested, self.degraded_field_max_chars))


_TRACE_BUDGET_STATE: contextvars.ContextVar[_TraceBudgetState | None] = contextvars.ContextVar(
    "nba_trace_budget_state",
    default=None,
)


def _instructions_for(mode: GenerationMode) -> str:
    if mode == "email":
        return (
            "You are an executive-caliber pharma field writing assistant. "
            "Always call the available tools first, synthesize recent behavior signals, and write with precision. "
            "Return strict JSON only with keys: subject, greeting, body, cta, closing. "
            "Tone must be concise, credible, and customer-ready. Avoid hype, vague claims, or generic filler."
        )
    return (
        "You are a senior next-best-action strategist for pharma field teams. "
        "Always call the available tools before responding, then produce a recommendation grounded in concrete evidence. "
        "Return strict JSON only with keys: action, confidence, rationale, talking_points. "
        "Use 3-5 talking points. Rationale should be one compact paragraph with business-ready language."
    )


def build_agent(mode: GenerationMode, tools: list[Any]) -> Agent:
    if not AGENTS_SDK_AVAILABLE or Agent is None:
        raise RuntimeError("OpenAI Agents SDK is not available.")
    settings = get_settings()
    return Agent(
        name=f"nba_agent_{mode}",
        instructions=_instructions_for(mode),
        model=settings.model,
        tools=tools,
    )


def generate_stream(
    hcp_id: str, mode: GenerationMode, action_hint: str | None = None
) -> Generator[Dict[str, Any], None, None]:
    run_id = str(uuid.uuid4())
    started_at = _now_iso()
    _configure_mlflow_tracing()
    yield {"event": EVENT_RUN_STARTED, "data": {"run_id": run_id, "hcp_id": hcp_id, "mode": mode, "started_at": started_at}}
    stream_queue: queue.Queue[Any] = queue.Queue()
    stream_done_sentinel = object()
    result_payload: Dict[str, Any] = {
        "parsed_output": {},
        "raw_text": "",
        "run_error": None,
        "assistant_streamed": False,
    }

    def _emit_stream_event(event: Dict[str, Any]) -> None:
        stream_queue.put(event)

    def _worker() -> None:
        parsed_output: Dict[str, Any] = {}
        raw_text = ""
        run_error: Dict[str, Any] | None = None
        assistant_streamed = False
        try:
            parsed_output, raw_text, run_error, assistant_streamed = _run_generation_pipeline(
                run_id=run_id,
                hcp_id=hcp_id,
                mode=mode,
                action_hint=action_hint,
                started_at=started_at,
                emit_event=_emit_stream_event,
            )
        except Exception as exc:
            run_error = {"run_id": run_id, "error_code": "generation_failed", "message": str(exc)}
        finally:
            result_payload["parsed_output"] = parsed_output
            result_payload["raw_text"] = raw_text
            result_payload["run_error"] = run_error
            result_payload["assistant_streamed"] = assistant_streamed
            stream_queue.put(stream_done_sentinel)

    worker = threading.Thread(target=_worker, name=f"nba-generate-{run_id[:8]}", daemon=True)
    worker.start()

    assistant_delta_count = 0
    while True:
        event = stream_queue.get()
        if event is stream_done_sentinel:
            break
        if isinstance(event, dict) and event.get("event") == EVENT_ASSISTANT_DELTA:
            assistant_delta_count += 1
        if isinstance(event, dict):
            yield event

    worker.join()

    parsed_output = result_payload["parsed_output"]
    raw_text = result_payload["raw_text"]
    run_error = result_payload["run_error"]
    assistant_streamed = bool(result_payload.get("assistant_streamed"))

    if run_error is not None:
        yield {"event": EVENT_RUN_FAILED, "data": run_error}
        return

    if assistant_delta_count == 0 and not assistant_streamed:
        print(f"No live assistant deltas observed for run_id={run_id}; emitting buffered output chunks.")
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


def _run_generation_pipeline(
    run_id: str,
    hcp_id: str,
    mode: GenerationMode,
    action_hint: str | None,
    started_at: str,
    emit_event: Callable[[Dict[str, Any]], None],
) -> tuple[Dict[str, Any], str, Dict[str, Any] | None, bool]:
    tool_events: list[Dict[str, Any]] = []
    assistant_streamed = False
    assistant_delta_index = 0
    trace_budget_token = _begin_trace_budget()
    trace_tags = {"run_id": run_id, "hcp_id": hcp_id, "mode": mode}
    if action_hint:
        trace_tags["action_hint"] = action_hint

    def _emit_tool_event(event: Dict[str, Any]) -> None:
        tool_events.append(event)
        emit_event(event)

    def _emit_assistant_delta(delta: str) -> None:
        nonlocal assistant_streamed, assistant_delta_index
        if not delta:
            return
        assistant_streamed = True
        emit_event(
            {
                "event": EVENT_ASSISTANT_DELTA,
                "data": {
                    "run_id": run_id,
                    "mode": mode,
                    "index": assistant_delta_index,
                    "delta": delta,
                },
            }
        )
        assistant_delta_index += 1

    try:
        with _trace_span("nba_agent.generate", span_type=SPAN_TYPE_CHAIN) as request_span:
            _set_span_inputs(
                request_span,
                {
                    "run_id": run_id,
                    "hcp_id": hcp_id,
                    "mode": mode,
                    "action_hint": action_hint,
                    "started_at": started_at,
                },
            )
            _set_span_attributes(request_span, _trace_payload_span_attributes())
            _update_current_trace(
                tags={**trace_tags, "status": "running", **_trace_payload_trace_tags()},
                request_preview=_truncate_for_trace(
                    json.dumps(
                        {
                            "run_id": run_id,
                            "hcp_id": hcp_id,
                            "mode": mode,
                            "action_hint": action_hint,
                        },
                        ensure_ascii=True,
                        default=str,
                    ),
                    max_chars=1000,
                ),
            )

            try:
                parsed_output, raw_text, _tool_context = _generate_structured_output(
                    run_id=run_id,
                    hcp_id=hcp_id,
                    mode=mode,
                    action_hint=action_hint,
                    emit_tool_event=_emit_tool_event,
                    emit_assistant_delta=_emit_assistant_delta,
                )
                _set_span_outputs(
                    request_span,
                    parsed_output,
                )
                _set_span_attributes(request_span, _trace_payload_span_attributes())
                _update_current_trace(
                    tags={**trace_tags, "status": "completed", **_trace_payload_trace_tags()},
                    response_preview=_truncate_for_trace(
                        json.dumps(parsed_output, ensure_ascii=True, default=str),
                        max_chars=1000,
                    ),
                )
                return parsed_output, raw_text, None, assistant_streamed
            except Exception as exc:
                _mark_span_error(request_span, exc)
                has_tool_error = any(
                    event.get("event") == EVENT_TOOL_CALL_COMPLETED
                    and isinstance(event.get("data"), dict)
                    and event["data"].get("status") == "error"
                    for event in tool_events
                )
                error_code = "tool_call_failed" if has_tool_error else "generation_failed"
                _set_span_attributes(request_span, _trace_payload_span_attributes())
                _update_current_trace(
                    tags={
                        **trace_tags,
                        "status": "failed",
                        "error_code": error_code,
                        **_trace_payload_trace_tags(),
                    },
                    response_preview=_truncate_for_trace(str(exc), max_chars=1000),
                )
                return {}, "", {"run_id": run_id, "error_code": error_code, "message": str(exc)}, assistant_streamed
    finally:
        _end_trace_budget(trace_budget_token)


def _select_tool_specs(mode: GenerationMode, action_hint: str | None) -> list[_ToolSpec]:
    specs = [
        _ToolSpec(
            name="get_hcp_signals",
            fn=ucf_hcp_signals,
            description="Fetch recent HCP prescribing, channel engagement, and intent metrics.",
        ),
        _ToolSpec(
            name="get_hcp_segment",
            fn=ucf_hcp_segment,
            description="Fetch the latest HCP segment classification.",
        ),
    ]
    if mode == "nba":
        specs.append(
            _ToolSpec(
                name="get_next_best_action",
                fn=ucf_next_best_action,
                description="Fetch the existing next-best-action recommendation from analytics.",
            )
        )
    else:
        specs.append(
            _ToolSpec(
                name="get_email_personalization",
                fn=ucf_email_personalization,
                description="Fetch personalization fields for drafting an HCP email.",
            )
        )
        if not action_hint:
            specs.append(
                _ToolSpec(
                    name="get_next_best_action",
                    fn=ucf_next_best_action,
                    description="Fetch the existing next-best-action recommendation from analytics.",
                )
            )
    return specs


def _build_runtime_tools(runtime: _AgentToolRuntime, specs: list[_ToolSpec]) -> list[Any]:
    if function_tool is None:
        return []

    tools: list[Any] = []
    for spec in specs:

        def _make_tool(local_spec: _ToolSpec):
            def _tool_impl() -> Dict[str, Any]:
                return _invoke_runtime_tool(runtime, local_spec)

            _tool_impl.__name__ = f"{local_spec.name}_tool"
            _tool_impl.__doc__ = local_spec.description
            return function_tool(
                _tool_impl,
                name_override=local_spec.name,
                description_override=local_spec.description,
            )

        tools.append(_make_tool(spec))
    return tools


def _emit_tool_event(runtime: _AgentToolRuntime, event_name: str, data: Dict[str, Any]) -> None:
    try:
        runtime.emit_event({"event": event_name, "data": data})
    except Exception:
        pass


def _invoke_runtime_tool(runtime: _AgentToolRuntime, spec: _ToolSpec) -> Dict[str, Any]:
    tool_call_id = str(uuid.uuid4())
    started_at = _now_iso()
    start_perf = time.perf_counter()
    args = {"hcp_id": runtime.hcp_id}
    _emit_tool_event(
        runtime,
        EVENT_TOOL_CALL_STARTED,
        {
            "tool_call_id": tool_call_id,
            "tool_name": spec.name,
            "args": args,
            "started_at": started_at,
        },
    )

    with _trace_span(f"tool.{spec.name}", span_type=SPAN_TYPE_RETRIEVER) as tool_span:
        _set_span_inputs(
            tool_span,
            {
                "tool_call_id": tool_call_id,
                "tool_name": spec.name,
                "args": args,
            },
        )
        try:
            output = spec.fn(runtime.hcp_id)
        except Exception as exc:
            _mark_span_error(tool_span, exc)
            duration_ms = int((time.perf_counter() - start_perf) * 1000)
            _emit_tool_event(
                runtime,
                EVENT_TOOL_CALL_COMPLETED,
                {
                    "tool_call_id": tool_call_id,
                    "tool_name": spec.name,
                    "status": "error",
                    "error_message": str(exc),
                    "duration_ms": duration_ms,
                    "completed_at": _now_iso(),
                },
            )
            raise
        _set_span_outputs(
            tool_span,
            _retriever_output(tool_name=spec.name, hcp_id=runtime.hcp_id, payload=output),
        )

    runtime.tool_context[spec.name] = output
    _emit_tool_event(
        runtime,
        EVENT_TOOL_CALL_OUTPUT,
        {
            "tool_call_id": tool_call_id,
            "tool_name": spec.name,
            "output": output,
        },
    )
    duration_ms = int((time.perf_counter() - start_perf) * 1000)
    _emit_tool_event(
        runtime,
        EVENT_TOOL_CALL_COMPLETED,
        {
            "tool_call_id": tool_call_id,
            "tool_name": spec.name,
            "status": "ok",
            "duration_ms": duration_ms,
            "completed_at": _now_iso(),
        },
    )
    return output


def _generate_structured_output(
    run_id: str,
    hcp_id: str,
    mode: GenerationMode,
    action_hint: str | None,
    emit_tool_event: Callable[[Dict[str, Any]], None],
    emit_assistant_delta: Callable[[str], None],
) -> tuple[Dict[str, Any], str, Dict[str, Any]]:
    with _trace_span("nba_agent.tools", span_type=SPAN_TYPE_CHAIN) as tools_span:
        _set_span_inputs(tools_span, {"hcp_id": hcp_id, "mode": mode, "action_hint": action_hint})
        raw_output, tool_context = _run_model(
            run_id=run_id,
            hcp_id=hcp_id,
            mode=mode,
            action_hint=action_hint,
            emit_tool_event=emit_tool_event,
            emit_assistant_delta=emit_assistant_delta,
        )
        _set_span_outputs(
            tools_span,
            {
                "tool_count": len(tool_context),
                "tool_names": sorted(tool_context.keys()),
            },
        )

    with _trace_span("nba_agent.parse_output", span_type=SPAN_TYPE_PARSER) as parse_span:
        _set_span_inputs(
            parse_span,
            {
                "mode": mode,
                "raw_output": _summarize_for_trace(raw_output, max_chars=3000),
            },
        )
        try:
            parsed, raw_text = parse_generation_output(mode, raw_output)
        except Exception as exc:
            _mark_span_error(parse_span, exc)
            raise
        _set_span_outputs(
            parse_span,
            {
                "mode": mode,
                "parsed_output": _summarize_for_trace(parsed, max_chars=3000),
                "parse_error": parsed.get("parse_error"),
            },
        )
        return parsed, raw_text or "", tool_context


def _run_model(
    run_id: str,
    hcp_id: str,
    mode: GenerationMode,
    action_hint: str | None,
    emit_tool_event: Callable[[Dict[str, Any]], None],
    emit_assistant_delta: Callable[[str], None],
) -> tuple[Dict[str, Any] | str, Dict[str, Any]]:
    settings = get_settings()
    _configure_tracing()
    tool_events_for_trace: list[Dict[str, Any]] = []

    def _emit_tool_event_with_trace(event: Dict[str, Any]) -> None:
        tool_events_for_trace.append(event)
        emit_tool_event(event)

    runtime = _AgentToolRuntime(
        run_id=run_id,
        hcp_id=hcp_id,
        mode=mode,
        action_hint=action_hint,
        emit_event=_emit_tool_event_with_trace,
    )
    tool_specs = _select_tool_specs(mode, action_hint)
    runtime_tools = _build_runtime_tools(runtime, tool_specs)
    prompt_payload = {"hcp_id": hcp_id, "mode": mode, "action_hint": action_hint}
    prompt = (
        "Use the available tools to gather live context for this HCP, then generate JSON only "
        "with no markdown fences.\n"
        f"{json.dumps(prompt_payload)}"
    )
    trace_messages = [
        {"role": "system", "content": _instructions_for(mode)},
        {"role": "user", "content": _summarize_for_trace(prompt, max_chars=2500)},
    ]
    with _trace_span("nba_agent.model", span_type=SPAN_TYPE_CHAT_MODEL) as model_span:
        _set_span_inputs(
            model_span,
            {
                "hcp_id": hcp_id,
                "mode": mode,
                "action_hint": action_hint,
                "available_tools": [spec.name for spec in tool_specs],
            },
        )
        _set_span_chat_messages(model_span, trace_messages)
        _set_span_chat_tools(
            model_span,
            [{"type": "function", "function": {"name": spec.name}} for spec in tool_specs],
        )

        def _set_model_chat_messages(final_output: Any) -> None:
            _set_span_chat_messages(
                model_span,
                _compose_chat_messages_for_trace(
                    base_messages=trace_messages,
                    tool_events=tool_events_for_trace,
                    assistant_output=final_output,
                ),
            )

        if not AGENTS_SDK_AVAILABLE or Runner is None or not _configure_openai_client():
            if settings.allow_fallback:
                fallback = _fallback_response(mode, action_hint, runtime.tool_context)
                _set_model_chat_messages(fallback)
                _set_span_attributes(
                    model_span,
                    {"fallback_used": True, "fallback_reason": "model_client_not_configured"},
                )
                _set_span_outputs(model_span, _chat_completion_output(fallback))
                return fallback, dict(runtime.tool_context)
            error = RuntimeError("Model client is not configured. Configure serving endpoint and model auth.")
            _mark_span_error(model_span, error)
            raise error

        _set_span_attributes(model_span, {"fallback_used": False})
        agent = build_agent(mode, runtime_tools)

        try:
            result, streamed_text, used_streaming, streaming_fallback_reason = _run_agent_with_optional_streaming(
                agent=agent,
                prompt=prompt,
                emit_assistant_delta=emit_assistant_delta,
            )
            model_attrs: Dict[str, Any] = {"streaming_enabled": used_streaming}
            if streaming_fallback_reason:
                model_attrs["streaming_fallback_reason"] = streaming_fallback_reason
            _set_span_attributes(model_span, model_attrs)
        except Exception as exc:
            if settings.allow_fallback:
                fallback = _fallback_response(mode, action_hint, runtime.tool_context)
                _set_model_chat_messages(fallback)
                _set_span_attributes(
                    model_span,
                    {
                        "fallback_used": True,
                        "fallback_reason": "model_execution_failed",
                        "fallback_trigger_error": str(exc),
                    },
                )
                _set_span_outputs(model_span, _chat_completion_output(fallback))
                return fallback, dict(runtime.tool_context)
            error = RuntimeError(f"Model execution failed: {exc}")
            _mark_span_error(model_span, error)
            raise error from exc

        required_tools = {spec.name for spec in tool_specs}
        invoked_tools = set(runtime.tool_context.keys())
        missing_tools = sorted(required_tools - invoked_tools)
        _set_span_attributes(
            model_span,
            {
                "tool_calls_expected": sorted(required_tools),
                "tool_calls_observed": sorted(invoked_tools),
            },
        )
        if missing_tools:
            error = RuntimeError(
                "Agent did not invoke required tools before generating output: "
                + ", ".join(missing_tools)
            )
            _mark_span_error(model_span, error)
            if settings.allow_fallback:
                fallback = _fallback_response(mode, action_hint, runtime.tool_context)
                _set_model_chat_messages(fallback)
                _set_span_attributes(
                    model_span,
                    {
                        "fallback_used": True,
                        "fallback_reason": "required_tool_calls_missing",
                    },
                )
                _set_span_outputs(model_span, _chat_completion_output(fallback))
                return fallback, dict(runtime.tool_context)
            raise error

        model_output = _extract_run_result_output(result)
        if isinstance(model_output, str) and model_output.startswith("RunResult:") and streamed_text.strip():
            model_output = streamed_text
        if isinstance(model_output, dict):
            _set_model_chat_messages(model_output)
            _set_span_outputs(model_span, _chat_completion_output(model_output))
            return model_output, dict(runtime.tool_context)

        output_text = str(model_output)
        try:
            decoded = json.loads(output_text)
            if isinstance(decoded, dict):
                _set_model_chat_messages(decoded)
                _set_span_outputs(model_span, _chat_completion_output(decoded))
                return decoded, dict(runtime.tool_context)
        except json.JSONDecodeError:
            pass
        _set_model_chat_messages(output_text)
        _set_span_outputs(model_span, _chat_completion_output(output_text))
        return output_text, dict(runtime.tool_context)


def _run_agent_with_optional_streaming(
    agent: Agent,
    prompt: str,
    emit_assistant_delta: Callable[[str], None],
) -> tuple[Any, str, bool, str | None]:
    if Runner is None:
        raise RuntimeError("OpenAI Agents SDK Runner is not available.")

    run_streamed = getattr(Runner, "run_streamed", None)
    if callable(run_streamed):
        if not _has_running_event_loop():
            result = Runner.run_sync(agent, prompt)
            return result, "", False, "streaming_skipped_no_running_event_loop"

        try:
            streamed_result = run_streamed(agent, prompt)
            if asyncio.iscoroutine(streamed_result):
                streamed_result = _run_async(streamed_result)
            streamed_text = _collect_streamed_output(
                streamed_result,
                emit_assistant_delta=emit_assistant_delta,
            )
            return streamed_result, streamed_text, True, None
        except Exception as exc:
            result = Runner.run_sync(agent, prompt)
            reason = f"{exc.__class__.__name__}: {exc}"
            print(f"Streaming fallback to run_sync: {reason}")
            return result, "", False, reason

    result = Runner.run_sync(agent, prompt)
    return result, "", False, None


def _collect_streamed_output(
    streamed_result: Any,
    *,
    emit_assistant_delta: Callable[[str], None],
) -> str:
    stream_events = getattr(streamed_result, "stream_events", None)

    async def _consume() -> str:
        chunks: list[str] = []
        if callable(stream_events):
            async for event in stream_events():
                delta = _extract_assistant_delta_from_stream_event(event)
                if not delta:
                    continue
                chunks.append(delta)
                emit_assistant_delta(delta)
            return "".join(chunks)

        text_stream = getattr(streamed_result, "text_stream", None)
        if callable(text_stream):
            async for chunk in text_stream():
                if not isinstance(chunk, str) or not chunk:
                    continue
                chunks.append(chunk)
                emit_assistant_delta(chunk)
            return "".join(chunks)

        return "".join(chunks)

    return _run_async(_consume())


def _extract_assistant_delta_from_stream_event(event: Any) -> str | None:
    if event is None:
        return None

    event_type = _get_event_value(event, "type")
    direct_delta = _coerce_delta_text(_get_event_value(event, "delta"))
    if direct_delta and _looks_like_text_delta_event(event_type):
        return direct_delta

    if _coerce_delta_text(_get_event_value(event, "text")) and _looks_like_text_delta_event(event_type):
        return _coerce_delta_text(_get_event_value(event, "text"))

    raw_event = _get_event_value(event, "data")
    if raw_event is None:
        return None

    raw_type = _get_event_value(raw_event, "type")
    raw_delta = _coerce_delta_text(_get_event_value(raw_event, "delta"))
    if raw_delta and _looks_like_text_delta_event(raw_type):
        return raw_delta

    raw_text = _coerce_delta_text(_get_event_value(raw_event, "text"))
    if raw_text and _looks_like_text_delta_event(raw_type):
        return raw_text
    return None


def _get_event_value(value: Any, key: str) -> Any:
    if isinstance(value, dict):
        return value.get(key)
    return getattr(value, key, None)


def _coerce_delta_text(value: Any) -> str | None:
    if isinstance(value, str) and value:
        return value
    return None


def _looks_like_text_delta_event(event_type: Any) -> bool:
    if not isinstance(event_type, str):
        return False
    normalized = event_type.lower()
    return "delta" in normalized and ("text" in normalized or "output_text" in normalized)


def _has_running_event_loop() -> bool:
    try:
        asyncio.get_running_loop()
        return True
    except RuntimeError:
        return False


def _run_async(coro: Any) -> Any:
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)

    result_box: Dict[str, Any] = {}
    error_box: Dict[str, Exception] = {}

    def _runner() -> None:
        try:
            result_box["value"] = asyncio.run(coro)
        except Exception as exc:
            error_box["error"] = exc

    thread = threading.Thread(target=_runner, name="nba-agent-async", daemon=True)
    thread.start()
    thread.join()
    if "error" in error_box:
        raise error_box["error"]
    return result_box.get("value")


def _fallback_response(
    mode: GenerationMode, action_hint: str | None, tool_context: Dict[str, Any]
) -> Dict[str, Any]:
    if mode == "email":
        personalization = tool_context.get("get_email_personalization", {})
        first_name = personalization.get("first_name", "Doctor")
        top_brand = personalization.get("top_brand", "our therapy")
        action_text = (action_hint or "follow-up").lower()
        return {
            "subject": f"Follow-up on recent {top_brand} patient-management signals",
            "greeting": f"Hi Dr. {first_name},",
            "body": (
                "Based on your recent engagement pattern, I wanted to share a focused update that aligns with "
                "the patient profile mix in your practice and the latest evidence priorities."
            ),
            "cta": f"Would a brief {action_text} next week be useful to review what is most relevant for your patients?",
            "closing": "Best regards,\nYour field medical team",
        }

    nba = tool_context.get("get_next_best_action", {})
    signals = tool_context.get("get_hcp_signals", {})
    segment = tool_context.get("get_hcp_segment", {})
    return {
        "action": nba.get("action", "Email"),
        "confidence": nba.get("confidence", 0.6),
        "rationale": nba.get(
            "rationale",
            "Recent engagement and prescribing signals indicate this is the most efficient next interaction for this account."
        ),
        "talking_points": [
            f"Segment: {segment.get('segment', 'Stable')}",
            f"TRx (3m): {signals.get('trx_last_3m', 0)}",
            f"Intent score: {signals.get('intent_score', 0)}",
            f"Days since last touch: {signals.get('days_since_last_touch', 'unknown')}",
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

    try:
        if callable(set_default_openai_api):
            set_default_openai_api("chat_completions")
    except Exception:
        pass

    # Prefer Databricks-native OpenAI bridge when available.
    try:
        from databricks_openai import AsyncDatabricksOpenAI

        set_default_openai_client(AsyncDatabricksOpenAI())
        _OPENAI_CLIENT_CONFIGURED = True
        return True
    except Exception:
        pass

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
    if settings.enable_openai_autolog:
        mlflow_openai = getattr(mlflow, "openai", None)
        autolog = getattr(mlflow_openai, "autolog", None)
        if callable(autolog):
            try:
                autolog()
            except Exception:
                pass
    else:
        print("MLflow OpenAI autolog disabled in app runtime; using manual span tracing only.")

    if settings.disable_openai_tracing:
        if callable(set_trace_processors):
            try:
                set_trace_processors([])
            except Exception:
                pass
        os.environ.setdefault("OPENAI_AGENTS_DISABLE_TRACING", "1")
        if AGENTS_SDK_AVAILABLE:  # pragma: no cover - depends on installed SDK
            try:
                import agents

                if hasattr(agents, "set_tracing_disabled"):
                    agents.set_tracing_disabled(True)
            except Exception:
                pass
        print("OpenAI Agents tracing disabled in app runtime; MLflow trace processors are active.")
    else:
        print("OpenAI Agents tracing enabled in app runtime.")

    _TRACING_CONFIGURED = True


def _configure_mlflow_tracing() -> None:
    global _MLFLOW_TRACING_CONFIGURED
    if _MLFLOW_TRACING_CONFIGURED:
        return

    settings = get_settings()
    _configure_mlflow_tracking_uri()
    experiment_id = settings.experiment_id

    try:
        if experiment_id:
            mlflow.set_experiment(experiment_id=experiment_id)
        else:
            experiment = mlflow.get_experiment_by_name(settings.experiment_name)
            if experiment is None:
                print(
                    "MLflow experiment is missing and will not be auto-created in app runtime. "
                    "Run setup_nba_data (or create it manually), then set NBA_MLFLOW_EXPERIMENT_ID."
                )
            else:
                experiment_id = str(experiment.experiment_id)
                mlflow.set_experiment(experiment_id=experiment_id)
    except Exception as exc:
        print(
            "Failed to resolve MLflow experiment "
            f"(name='{settings.experiment_name}', id='{settings.experiment_id}'): {exc}"
        )

    tracing_module = getattr(mlflow, "tracing", None)
    set_destination = getattr(tracing_module, "set_destination", None)
    if callable(set_destination):
        destination = _build_trace_destination(experiment_id)
        if destination is not None:
            try:
                set_destination(destination)
            except Exception as exc:
                print(f"Failed to set MLflow trace destination: {exc}")

    _MLFLOW_TRACING_CONFIGURED = True


def _configure_mlflow_tracking_uri() -> None:
    if os.environ.get("MLFLOW_TRACKING_URI"):
        return
    if os.environ.get("DATABRICKS_HOST"):
        try:
            mlflow.set_tracking_uri("databricks")
        except Exception as exc:
            print(f"Failed to set MLflow tracking URI to databricks: {exc}")


def _update_current_trace(
    *,
    tags: Dict[str, Any] | None = None,
    request_preview: str | None = None,
    response_preview: str | None = None,
) -> None:
    update_current_trace = getattr(mlflow, "update_current_trace", None)
    if not callable(update_current_trace):
        return

    kwargs: Dict[str, Any] = {}
    if tags:
        kwargs["tags"] = {key: str(value) for key, value in tags.items() if value is not None}
    if request_preview is not None:
        kwargs["request_preview"] = _truncate_for_trace(str(request_preview), max_chars=1200)
    if response_preview is not None:
        kwargs["response_preview"] = _truncate_for_trace(str(response_preview), max_chars=1200)
    if not kwargs:
        return

    try:
        update_current_trace(**kwargs)
    except TypeError:
        fallback_kwargs = {key: value for key, value in kwargs.items() if key == "tags"}
        if fallback_kwargs:
            try:
                update_current_trace(**fallback_kwargs)
            except Exception:
                pass
    except Exception:
        pass


def _build_trace_destination(experiment_id: str | None) -> Any:
    if not experiment_id:
        return None
    try:
        from mlflow.entities.trace_location import MlflowExperimentLocation

        return MlflowExperimentLocation(experiment_id=str(experiment_id))
    except Exception:
        return None


@contextmanager
def _trace_span(name: str, span_type: str | None = None):
    with _start_span_context(name=name, span_type=span_type) as span:
        _set_span_type(span, span_type)
        yield span


def _start_span_context(name: str, span_type: str | None):
    start_span = getattr(mlflow, "start_span", None)
    if not callable(start_span):
        tracing_module = getattr(mlflow, "tracing", None)
        start_span = getattr(tracing_module, "start_span", None)
    if not callable(start_span):
        return nullcontext(None)

    kwargs: Dict[str, Any] = {"name": name}
    if span_type:
        kwargs["span_type"] = span_type

    try:
        span_ctx = start_span(**kwargs)
    except Exception:
        try:
            span_ctx = start_span(name=name)
        except TypeError:
            try:
                span_ctx = start_span(name)
            except Exception:
                return nullcontext(None)
        except Exception:
            return nullcontext(None)

    if hasattr(span_ctx, "__enter__") and hasattr(span_ctx, "__exit__"):
        return span_ctx

    @contextmanager
    def _single_span():
        try:
            yield span_ctx
        finally:
            _call_method(span_ctx, "end")

    return _single_span()


def _set_span_inputs(span: Any, payload: Any) -> None:
    if span is None:
        return
    safe_payload = _summarize_for_trace(payload, max_chars=4000)
    if _call_method(span, "set_inputs", safe_payload):
        return
    _call_method(span, "set_input", safe_payload)


def _set_span_outputs(span: Any, payload: Any) -> None:
    if span is None:
        return
    safe_payload = _summarize_for_trace(payload, max_chars=4000)
    if _call_method(span, "set_outputs", safe_payload):
        return
    _call_method(span, "set_output", safe_payload)


def _set_span_chat_messages(span: Any, messages: Any) -> None:
    if span is None:
        return
    safe_messages = _summarize_for_trace(messages, max_chars=3500)
    tracing_module = getattr(mlflow, "tracing", None)
    helper = getattr(tracing_module, "set_span_chat_messages", None)
    if callable(helper):
        try:
            helper(span, safe_messages)
            return
        except TypeError:
            try:
                helper(safe_messages)
                return
            except Exception:
                pass
        except Exception:
            pass
    _set_span_attribute_raw(span, CHAT_MESSAGES_ATTR, safe_messages)


def _set_span_chat_tools(span: Any, tools: Any) -> None:
    if span is None:
        return
    safe_tools = _summarize_for_trace(tools, max_chars=2000)
    tracing_module = getattr(mlflow, "tracing", None)
    helper = getattr(tracing_module, "set_span_chat_tools", None)
    if callable(helper):
        try:
            helper(span, safe_tools)
            return
        except TypeError:
            try:
                helper(safe_tools)
                return
            except Exception:
                pass
        except Exception:
            pass
    _set_span_attribute_raw(span, CHAT_TOOLS_ATTR, safe_tools)


def _set_span_type(span: Any, span_type: str | None) -> None:
    if span is None or not span_type:
        return
    if _call_method(span, "set_span_type", span_type):
        return
    _set_span_attribute_raw(span, "mlflow.spanType", span_type)


def _set_span_attribute_raw(span: Any, key: str, value: Any) -> None:
    if span is None:
        return
    if _call_method(span, "set_attribute", key, value):
        return
    if _call_method(span, "set_attributes", {key: value}):
        return
    if _call_method(span, "set_tag", key, value):
        return
    _call_method(span, "set_tags", {key: _attribute_value(value)})


def _set_span_attributes(span: Any, attributes: Dict[str, Any]) -> None:
    if span is None or not attributes:
        return
    sanitized = {key: _attribute_value(value) for key, value in attributes.items()}
    if _call_method(span, "set_attributes", sanitized):
        return
    if _call_method(span, "set_tags", sanitized):
        return
    for key, value in sanitized.items():
        if _call_method(span, "set_attribute", key, value):
            continue
        _call_method(span, "set_tag", key, value)


def _compose_chat_messages_for_trace(
    base_messages: list[Dict[str, Any]],
    tool_events: list[Dict[str, Any]],
    assistant_output: Any,
) -> list[Dict[str, Any]]:
    messages: list[Dict[str, Any]] = [dict(message) for message in base_messages]

    for event in tool_events:
        if not isinstance(event, dict):
            continue
        event_name = event.get("event")
        data = event.get("data")
        if not isinstance(data, dict):
            continue

        tool_name = data.get("tool_name")
        tool_call_id = data.get("tool_call_id")
        if event_name == EVENT_TOOL_CALL_STARTED and isinstance(tool_name, str):
            messages.append(
                {
                    "role": "assistant",
                    "content": "",
                    "tool_calls": [
                        {
                            "id": str(tool_call_id or f"tool_call_{len(messages)}"),
                            "type": "function",
                            "function": {
                                "name": tool_name,
                                "arguments": _to_chat_content(data.get("args"), max_chars=400),
                            },
                        }
                    ],
                }
            )
            continue

        if event_name == EVENT_TOOL_CALL_OUTPUT:
            tool_message: Dict[str, Any] = {
                "role": "tool",
                "content": _to_chat_content(
                    _tool_output_preview_for_chat(data.get("output")),
                    max_chars=900,
                ),
            }
            if isinstance(tool_call_id, str):
                tool_message["tool_call_id"] = tool_call_id
            if isinstance(tool_name, str):
                tool_message["name"] = tool_name
            messages.append(tool_message)
            continue

        if event_name == EVENT_TOOL_CALL_COMPLETED and data.get("status") == "error":
            tool_message = {
                "role": "tool",
                "content": _to_chat_content(
                    {"error": data.get("error_message") or "Tool call failed"},
                    max_chars=500,
                ),
            }
            if isinstance(tool_call_id, str):
                tool_message["tool_call_id"] = tool_call_id
            if isinstance(tool_name, str):
                tool_message["name"] = tool_name
            messages.append(tool_message)

    messages.append({"role": "assistant", "content": _to_chat_content(assistant_output, max_chars=2200)})
    return messages


def _tool_output_preview_for_chat(output: Any) -> Dict[str, Any]:
    preview_max_chars = 700
    estimated_chars = _estimate_chars_for_trace_payload(output)
    return {
        "output_preview": _to_chat_content(output, max_chars=preview_max_chars),
        "output_chars_estimate": estimated_chars,
        "output_compacted": estimated_chars > preview_max_chars,
    }


def _to_chat_content(value: Any, *, max_chars: int) -> str:
    if isinstance(value, str):
        return _truncate_for_trace(value, max_chars=max_chars)
    try:
        text = json.dumps(value, ensure_ascii=True, default=str)
    except Exception:
        text = str(value)
    return _truncate_for_trace(text, max_chars=max_chars)


def _mark_span_error(span: Any, exc: Exception) -> None:
    if span is None:
        return
    _call_method(span, "record_exception", exc)
    _set_span_attributes(
        span,
        {
            "error": True,
            "error_type": exc.__class__.__name__,
            "error_message": str(exc),
        },
    )
    if _call_method(span, "set_status", "ERROR"):
        return
    _call_method(span, "set_status", status="ERROR")


def _extract_run_result_output(result: Any) -> Dict[str, Any] | str:
    final_output = getattr(result, "final_output", None)
    if final_output is not None:
        coerced = _coerce_result_payload(final_output)
        if coerced is not None:
            return coerced

    output_text = getattr(result, "output_text", None)
    if isinstance(output_text, str) and output_text.strip():
        return output_text

    output = getattr(result, "output", None)
    coerced_output = _coerce_result_payload(output)
    if coerced_output is not None:
        return coerced_output

    return str(result)


def _coerce_result_payload(value: Any) -> Dict[str, Any] | str | None:
    if value is None:
        return None
    if isinstance(value, dict):
        return value
    if isinstance(value, str):
        return value

    model_dump = getattr(value, "model_dump", None)
    if callable(model_dump):
        try:
            dumped = model_dump()
            if isinstance(dumped, dict):
                return dumped
            if isinstance(dumped, str):
                return dumped
        except Exception:
            pass

    to_dict = getattr(value, "dict", None)
    if callable(to_dict):
        try:
            dumped = to_dict()
            if isinstance(dumped, dict):
                return dumped
            if isinstance(dumped, str):
                return dumped
        except Exception:
            pass

    try:
        text = json.dumps(value, ensure_ascii=True, default=str)
        if text:
            return text
    except Exception:
        pass

    try:
        return str(value)
    except Exception:
        return None


def _retriever_output(tool_name: str, hcp_id: str, payload: Any) -> list[Any]:
    if isinstance(payload, str):
        page_content = payload
    else:
        try:
            page_content = json.dumps(payload, ensure_ascii=True, default=str)
        except Exception:
            page_content = str(payload)

    content = _truncate_for_trace(page_content, max_chars=3500)
    metadata = {"tool_name": tool_name, "hcp_id": hcp_id}
    try:
        from mlflow.entities import Document

        return [Document(id=f"{tool_name}:{hcp_id}", page_content=content, metadata=metadata)]
    except Exception:
        return [{"id": f"{tool_name}:{hcp_id}", "page_content": content, "metadata": metadata}]


def _chat_completion_output(payload: Any) -> Dict[str, Any]:
    if isinstance(payload, str):
        content = payload
    else:
        try:
            content = json.dumps(payload, ensure_ascii=True, default=str)
        except Exception:
            content = str(payload)

    return {
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": _truncate_for_trace(content, max_chars=2500)},
                "finish_reason": "stop",
            }
        ]
    }


def _call_method(target: Any, method_name: str, *args: Any, **kwargs: Any) -> bool:
    method = getattr(target, method_name, None)
    if not callable(method):
        return False
    try:
        method(*args, **kwargs)
        return True
    except TypeError:
        if kwargs:
            try:
                method(*args)
                return True
            except Exception:
                return False
        return False
    except Exception:
        return False


def _attribute_value(value: Any) -> Any:
    summarized = _summarize_for_trace(value, max_chars=1000)
    if isinstance(summarized, (str, int, float, bool)) or summarized is None:
        return summarized
    try:
        return json.dumps(summarized, ensure_ascii=True, default=str)
    except Exception:
        return str(summarized)


def _begin_trace_budget() -> contextvars.Token[_TraceBudgetState | None]:
    settings = get_settings()
    state = _TraceBudgetState(
        max_chars=max(1024, int(settings.trace_payload_max_chars)),
        degraded_field_max_chars=max(128, int(settings.trace_degraded_field_max_chars)),
        debug=bool(settings.trace_payload_debug),
    )
    return _TRACE_BUDGET_STATE.set(state)


def _end_trace_budget(token: contextvars.Token[_TraceBudgetState | None]) -> None:
    try:
        _TRACE_BUDGET_STATE.reset(token)
    except Exception:
        pass


def _trace_payload_trace_tags() -> Dict[str, str]:
    state = _TRACE_BUDGET_STATE.get()
    if state is None:
        return {}
    return {
        "trace_payload_degraded": "true" if state.degraded else "false",
        "trace_payload_chars_estimate": str(state.chars_estimate),
        "trace_payload_max_chars": str(state.max_chars),
    }


def _trace_payload_span_attributes() -> Dict[str, Any]:
    state = _TRACE_BUDGET_STATE.get()
    if state is None:
        return {}
    return {
        "trace_payload_degraded": state.degraded,
        "trace_payload_chars_estimate": state.chars_estimate,
        "trace_payload_max_chars": state.max_chars,
        "trace_payload_degraded_field_max_chars": state.degraded_field_max_chars,
    }


def _trace_payload_limit(*, payload_chars: int, max_chars: int) -> int:
    state = _TRACE_BUDGET_STATE.get()
    if state is None:
        return max(1, max_chars)
    state.note_payload(payload_chars)
    return state.effective_limit(max_chars)


def _estimate_chars_for_trace_payload(value: Any) -> int:
    if value is None:
        return 0
    if isinstance(value, str):
        return len(value)
    try:
        return len(json.dumps(value, ensure_ascii=True, default=str))
    except Exception:
        return len(str(value))


def _truncate_for_trace(value: str, *, max_chars: int) -> str:
    limit = _trace_payload_limit(payload_chars=len(value), max_chars=max_chars)
    return _truncate_text(value, max_chars=limit)


def _summarize_for_trace(value: Any, *, max_chars: int = 2000) -> Any:
    if isinstance(value, str):
        return _truncate_for_trace(value, max_chars=max_chars)
    if isinstance(value, (int, float, bool)):
        _trace_payload_limit(payload_chars=len(str(value)), max_chars=max_chars)
        return value
    if value is None:
        return value

    try:
        encoded = json.dumps(value, ensure_ascii=True, default=str)
    except Exception:
        encoded = str(value)

    limit = _trace_payload_limit(payload_chars=len(encoded), max_chars=max_chars)
    if len(encoded) <= limit:
        return value
    return _truncate_text(encoded, max_chars=limit)


def _truncate_text(value: str, *, max_chars: int) -> str:
    if len(value) <= max_chars:
        return value
    omitted = len(value) - max_chars
    return f"{value[:max_chars]}... [truncated {omitted} chars]"


def _chunk_text(text: str, size: int) -> list[str]:
    if not text:
        return []
    return [text[i : i + size] for i in range(0, len(text), size)]


def _now_iso() -> str:
    return datetime.now(tz=timezone.utc).isoformat()
