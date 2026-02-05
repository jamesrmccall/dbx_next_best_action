import os
from contextlib import contextmanager
from types import SimpleNamespace

import pytest

agent_core = pytest.importorskip("nba_runtime.agent_core")


def test_run_agent_with_optional_streaming_skips_streamed_without_running_loop(monkeypatch) -> None:
    calls = {"streamed": 0, "sync": 0}

    class _RunnerStub:
        @staticmethod
        def run_streamed(_agent, _prompt):
            calls["streamed"] += 1
            raise AssertionError("run_streamed should not be called in sync runtime")

        @staticmethod
        def run_sync(_agent, _prompt):
            calls["sync"] += 1
            return {"output_text": '{"ok": true}'}

    monkeypatch.setattr(agent_core, "Runner", _RunnerStub)
    monkeypatch.setattr(agent_core, "_has_running_event_loop", lambda: False)

    result, streamed_text, used_streaming, reason = agent_core._run_agent_with_optional_streaming(
        agent=object(),
        prompt="test",
        emit_assistant_delta=lambda _delta: None,
    )

    assert result == {"output_text": '{"ok": true}'}
    assert streamed_text == ""
    assert used_streaming is False
    assert reason == "streaming_skipped_no_running_event_loop"
    assert calls["streamed"] == 0
    assert calls["sync"] == 1


def test_trace_payload_budget_transitions_to_degraded_mode(monkeypatch) -> None:
    settings = SimpleNamespace(
        trace_payload_max_chars=48,
        trace_degraded_field_max_chars=12,
        trace_payload_debug=False,
    )
    monkeypatch.setattr(agent_core, "get_settings", lambda: settings)

    token = agent_core._begin_trace_budget()
    try:
        summarized = agent_core._summarize_for_trace("x" * 120, max_chars=80)
        tags = agent_core._trace_payload_trace_tags()
        attrs = agent_core._trace_payload_span_attributes()
    finally:
        agent_core._end_trace_budget(token)

    assert isinstance(summarized, str)
    assert summarized.startswith("x" * 12)
    assert tags["trace_payload_degraded"] == "true"
    assert int(tags["trace_payload_chars_estimate"]) >= 120
    assert attrs["trace_payload_degraded"] is True
    assert attrs["trace_payload_max_chars"] == 48
    assert attrs["trace_payload_degraded_field_max_chars"] == 12


def test_configure_tracing_does_not_call_autolog_when_disabled(monkeypatch) -> None:
    autolog_calls: list[str] = []

    class _OpenAIStub:
        @staticmethod
        def autolog():
            autolog_calls.append("called")

    mlflow_stub = SimpleNamespace(openai=_OpenAIStub())
    settings = SimpleNamespace(enable_openai_autolog=False, disable_openai_tracing=False)

    monkeypatch.setattr(agent_core, "mlflow", mlflow_stub)
    monkeypatch.setattr(agent_core, "get_settings", lambda: settings)
    monkeypatch.setattr(agent_core, "_TRACING_CONFIGURED", False)

    agent_core._configure_tracing()

    assert autolog_calls == []


def test_compose_chat_messages_for_trace_compacts_tool_output() -> None:
    base_messages = [
        {"role": "system", "content": "system prompt"},
        {"role": "user", "content": "user prompt"},
    ]
    tool_events = [
        {
            "event": agent_core.EVENT_TOOL_CALL_STARTED,
            "data": {"tool_name": "get_hcp_signals", "tool_call_id": "tc_1", "args": {"hcp_id": "HCP-1"}},
        },
        {
            "event": agent_core.EVENT_TOOL_CALL_OUTPUT,
            "data": {
                "tool_name": "get_hcp_signals",
                "tool_call_id": "tc_1",
                "output": {"payload": "z" * 5000},
            },
        },
    ]

    messages = agent_core._compose_chat_messages_for_trace(
        base_messages=base_messages,
        tool_events=tool_events,
        assistant_output={"action": "Call"},
    )

    tool_messages = [message for message in messages if message.get("role") == "tool"]
    assert len(tool_messages) == 1
    compacted_content = tool_messages[0]["content"]
    assert "output_preview" in compacted_content
    assert "output_chars_estimate" in compacted_content
    assert "output_compacted" in compacted_content
    assert "z" * 2000 not in compacted_content


def test_to_chat_content_honors_degraded_field_limit(monkeypatch) -> None:
    settings = SimpleNamespace(
        trace_payload_max_chars=32,
        trace_degraded_field_max_chars=6,
        trace_payload_debug=False,
    )
    monkeypatch.setattr(agent_core, "get_settings", lambda: settings)

    token = agent_core._begin_trace_budget()
    try:
        _ = agent_core._summarize_for_trace("a" * 80, max_chars=40)
        compacted = agent_core._to_chat_content("b" * 30, max_chars=20)
        attrs = agent_core._trace_payload_span_attributes()
    finally:
        agent_core._end_trace_budget(token)

    assert attrs["trace_payload_degraded"] is True
    assert compacted.startswith("b" * 6)


def test_run_generation_pipeline_configures_tracing_before_root_span(monkeypatch) -> None:
    call_order: list[str] = []

    monkeypatch.setattr(agent_core, "_configure_tracing", lambda: call_order.append("configure"))
    monkeypatch.setattr(agent_core, "_begin_trace_budget", lambda: None)
    monkeypatch.setattr(agent_core, "_end_trace_budget", lambda _token: None)
    monkeypatch.setattr(agent_core, "_set_span_inputs", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(agent_core, "_set_span_outputs", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(agent_core, "_set_span_attributes", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(agent_core, "_update_current_trace", lambda **_kwargs: None)
    monkeypatch.setattr(
        agent_core,
        "_generate_structured_output",
        lambda **_kwargs: ({"action": "Email"}, '{"action":"Email"}', {}),
    )

    @contextmanager
    def _fake_trace_span(_name: str, span_type: str | None = None):
        del span_type
        call_order.append("span")
        yield None

    monkeypatch.setattr(agent_core, "_trace_span", _fake_trace_span)

    parsed_output, raw_text, run_error, assistant_streamed = agent_core._run_generation_pipeline(
        run_id="run-1",
        hcp_id="HCP-1",
        mode="nba",
        action_hint=None,
        started_at="2026-02-05T00:00:00Z",
        emit_event=lambda _event: None,
    )

    assert parsed_output == {"action": "Email"}
    assert raw_text == '{"action":"Email"}'
    assert run_error is None
    assert assistant_streamed is False
    assert call_order[0] == "configure"
    assert "span" in call_order


def test_configure_mlflow_tracing_sets_experiment_id_env_and_skips_destination(monkeypatch) -> None:
    set_destination_calls: list[str] = []

    class _TracingStub:
        @staticmethod
        def set_destination(_destination):
            set_destination_calls.append("called")

    experiment = SimpleNamespace(experiment_id="987654")
    mlflow_stub = SimpleNamespace(
        set_experiment=lambda **_kwargs: None,
        get_experiment_by_name=lambda _name: experiment,
        tracing=_TracingStub(),
    )
    settings = SimpleNamespace(experiment_id=None, experiment_name="/Shared/nba-demo")

    monkeypatch.setattr(agent_core, "mlflow", mlflow_stub)
    monkeypatch.setattr(agent_core, "get_settings", lambda: settings)
    monkeypatch.setattr(agent_core, "_configure_mlflow_tracking_uri", lambda: None)
    monkeypatch.setattr(agent_core, "_MLFLOW_TRACING_CONFIGURED", False)
    monkeypatch.delenv("MLFLOW_EXPERIMENT_ID", raising=False)

    agent_core._configure_mlflow_tracing()

    assert os.environ.get("MLFLOW_EXPERIMENT_ID") == "987654"
    assert set_destination_calls == []
