"""Tests for the Agent loop using a mock LLM."""

import json
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest

from cascade.agent import Agent
from cascade.llm.client import LLMResponse, ToolCall


def _llm_response(
    content: str = "",
    tool_calls: list[ToolCall] | None = None,
    finish_reason: str = "stop",
) -> LLMResponse:
    """Build a synthetic LLMResponse for tests."""
    return LLMResponse(
        content=content,
        tool_calls=tool_calls or [],
        finish_reason=finish_reason,
        model="gpt-4o-mini",
        prompt_tokens=100,
        completion_tokens=50,
        raw_message={"role": "assistant", "content": content or None, "tool_calls": []},
    )


def test_agent_stops_immediately_on_text_only_response(workspace: Path) -> None:
    mock_llm = MagicMock()
    mock_llm.chat.return_value = _llm_response(content="The answer is 42.")

    agent = Agent(workspace=workspace, llm=mock_llm)
    result = agent.run("What is the answer?")

    assert result.completed is True
    assert result.stop_reason == "final"
    assert "42" in result.answer
    assert mock_llm.chat.call_count == 1


def test_agent_executes_tool_calls_then_answers(workspace: Path) -> None:
    """Agent: turn 1 calls list_files; turn 2 produces a final answer."""
    mock_llm = MagicMock()

    tool_call = ToolCall(
        id="call_1",
        name="list_files",
        arguments_json=json.dumps({"pattern": "**/*.py"}),
    )

    mock_llm.chat.side_effect = [
        _llm_response(tool_calls=[tool_call], finish_reason="tool_calls"),
        _llm_response(content="There are two Python files: auth.py and db.py."),
    ]

    agent = Agent(workspace=workspace, llm=mock_llm)
    result = agent.run("What Python files exist?")

    assert result.completed is True
    assert result.stop_reason == "final"
    assert mock_llm.chat.call_count == 2

    # Confirm the trace shows both an llm_call event and a tool_call event.
    kinds = [e.kind for e in result.trace.events]
    assert "llm_call" in kinds
    assert "tool_call" in kinds
    assert "final" in kinds


def test_agent_handles_unknown_tool_gracefully(workspace: Path) -> None:
    """If the model calls a nonexistent tool, the loop continues with an
    error message rather than crashing."""
    mock_llm = MagicMock()

    bad_call = ToolCall(id="call_x", name="not_a_real_tool", arguments_json="{}")
    mock_llm.chat.side_effect = [
        _llm_response(tool_calls=[bad_call], finish_reason="tool_calls"),
        _llm_response(content="OK I'll stop now."),
    ]

    agent = Agent(workspace=workspace, llm=mock_llm)
    result = agent.run("test")

    assert result.completed is True
    assert any(e.kind == "tool_error" for e in result.trace.events)


def test_agent_handles_invalid_tool_args(workspace: Path) -> None:
    """Pydantic validation failure on tool args becomes a recoverable error."""
    mock_llm = MagicMock()

    # start_line=0 violates the ge=1 constraint.
    bad_args = ToolCall(
        id="call_y",
        name="read_file",
        arguments_json=json.dumps({"path": "src/auth.py", "start_line": 0}),
    )
    mock_llm.chat.side_effect = [
        _llm_response(tool_calls=[bad_args], finish_reason="tool_calls"),
        _llm_response(content="I'll give up gracefully."),
    ]

    agent = Agent(workspace=workspace, llm=mock_llm)
    result = agent.run("test")

    assert result.completed is True
    tool_errors = [e for e in result.trace.events if e.kind == "tool_error"]
    assert len(tool_errors) == 1
    assert "Invalid arguments" in tool_errors[0].payload["error"]


def test_agent_stops_on_iteration_limit(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Agent that loops forever (always wants another tool) must hit the cap."""
    monkeypatch.setenv("CASCADE_MAX_ITERATIONS", "3")
    monkeypatch.setenv("CASCADE_MAX_COST_USD", "100")
    from cascade import config

    config.get_settings.cache_clear()

    mock_llm = MagicMock()
    looping_call = ToolCall(
        id="loop",
        name="list_files",
        arguments_json=json.dumps({"pattern": "**/*"}),
    )
    mock_llm.chat.return_value = _llm_response(
        tool_calls=[looping_call], finish_reason="tool_calls"
    )

    agent = Agent(workspace=workspace, llm=mock_llm)
    result = agent.run("loop forever")

    assert result.completed is False
    assert result.stop_reason == "iteration_limit"
    assert mock_llm.chat.call_count == 3


def test_agent_invalid_json_args_recovers(workspace: Path) -> None:
    """If the model emits malformed JSON, the loop reports the error and continues."""
    mock_llm = MagicMock()

    malformed = ToolCall(
        id="malformed",
        name="list_files",
        arguments_json="{this is not json",
    )
    mock_llm.chat.side_effect = [
        _llm_response(tool_calls=[malformed], finish_reason="tool_calls"),
        _llm_response(content="Recovered."),
    ]

    agent = Agent(workspace=workspace, llm=mock_llm)
    result = agent.run("test")

    assert result.completed is True
    errors = [e for e in result.trace.events if e.kind == "tool_error"]
    assert len(errors) == 1
    assert "JSON" in errors[0].payload["error"]


def test_agent_records_tool_outputs_in_trace(workspace: Path) -> None:
    mock_llm = MagicMock()

    tool_call = ToolCall(
        id="call_1",
        name="list_files",
        arguments_json=json.dumps({"pattern": "**/*.py"}),
    )
    mock_llm.chat.side_effect = [
        _llm_response(tool_calls=[tool_call], finish_reason="tool_calls"),
        _llm_response(content="done"),
    ]

    agent = Agent(workspace=workspace, llm=mock_llm)
    result = agent.run("test")

    tool_events: list[Any] = [e for e in result.trace.events if e.kind == "tool_call"]
    assert len(tool_events) == 1
    # The output preview should contain at least one of the .py files.
    preview = tool_events[0].payload["output_preview"]
    assert ".py" in preview
