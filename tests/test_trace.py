"""Tests for trace recording and cost tracking."""

import json
from pathlib import Path

from cascade.llm.pricing import PRICING, cost_for
from cascade.trace import Trace


def test_cost_for_known_model() -> None:
    cost = cost_for("gpt-4o-mini", prompt_tokens=1000, completion_tokens=500)
    expected = 1000 * PRICING["gpt-4o-mini"]["input"] + 500 * PRICING["gpt-4o-mini"]["output"]
    assert cost == expected


def test_cost_for_unknown_model_returns_zero() -> None:
    assert cost_for("nonexistent-model-9000", 1000, 500) == 0.0


def test_trace_accumulates_tokens_and_cost() -> None:
    trace = Trace(goal="test", workspace="/tmp")
    trace.record_llm(
        iteration=1,
        duration_ms=100.0,
        model="gpt-4o-mini",
        prompt_tokens=1000,
        completion_tokens=500,
        content="",
        tool_calls=[],
        finish_reason="stop",
    )
    trace.record_llm(
        iteration=2,
        duration_ms=120.0,
        model="gpt-4o-mini",
        prompt_tokens=2000,
        completion_tokens=300,
        content="",
        tool_calls=[],
        finish_reason="stop",
    )
    assert trace.total_prompt_tokens == 3000
    assert trace.total_completion_tokens == 800
    assert trace.total_cost_usd > 0


def test_trace_records_tool_calls() -> None:
    trace = Trace(goal="test", workspace="/tmp")
    trace.record_tool(
        iteration=1,
        duration_ms=10.0,
        name="list_files",
        arguments={"pattern": "*.py"},
        output="file1.py\nfile2.py",
    )
    events = [e for e in trace.events if e.kind == "tool_call"]
    assert len(events) == 1
    assert events[0].payload["name"] == "list_files"


def test_trace_records_tool_errors_separately() -> None:
    trace = Trace(goal="test", workspace="/tmp")
    trace.record_tool_error(
        iteration=1,
        duration_ms=5.0,
        name="read_file",
        arguments={"path": "missing.py"},
        error="File not found",
    )
    assert any(e.kind == "tool_error" for e in trace.events)
    assert not any(e.kind == "tool_call" for e in trace.events)


def test_trace_summary_includes_key_metrics() -> None:
    trace = Trace(goal="test goal", workspace="/tmp")
    trace.record_llm(
        iteration=1,
        duration_ms=100.0,
        model="gpt-4o-mini",
        prompt_tokens=100,
        completion_tokens=50,
        content="",
        tool_calls=[],
        finish_reason="stop",
    )
    summary = trace.summary()
    assert summary["goal"] == "test goal"
    assert summary["total_prompt_tokens"] == 100
    assert summary["total_completion_tokens"] == 50
    assert summary["iterations"] == 1
    assert summary["total_cost_usd"] > 0


def test_trace_serializes_to_json(tmp_path: Path) -> None:
    trace = Trace(goal="serialize test", workspace="/tmp")
    trace.record_llm(
        iteration=1,
        duration_ms=100.0,
        model="gpt-4o-mini",
        prompt_tokens=100,
        completion_tokens=50,
        content="hello",
        tool_calls=[],
        finish_reason="stop",
    )
    path = tmp_path / "trace.json"
    trace.save(path)

    assert path.exists()
    data = json.loads(path.read_text())
    assert data["summary"]["goal"] == "serialize test"
    assert len(data["events"]) == 1
