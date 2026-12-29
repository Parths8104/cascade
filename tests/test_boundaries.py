import json
from unittest.mock import Mock

import pytest
from typer.testing import CliRunner

from cascade.agent import Agent
from cascade.cli import app
from cascade.config import get_settings
from cascade.llm.client import LLMResponse, ToolCall
from cascade.tools.base import ToolError


def response(content="", calls=None, reason="stop"):
    return LLMResponse(
        content,
        calls or [],
        reason,
        "gpt-4o-mini",
        100,
        10,
        {"role": "assistant", "content": content},
    )


def test_default_file_boundary(workspace):
    registry = Agent._default_registry(workspace)
    assert registry.get("run_command") is None
    (workspace / ".env").write_text("sample config")
    assert ".env" not in registry.get("list_files").run({})
    with pytest.raises(ToolError):
        registry.get("read_file").run({"path": ".env"})
    with pytest.raises(ToolError):
        registry.get("search_code").run({"pattern": "../*", "query": "test"})


def test_link_is_skipped(workspace):
    outside = workspace.parent / "sibling.txt"
    outside.write_text("fixture-only")
    try:
        (workspace / "linked.txt").symlink_to(outside)
    except OSError:
        pytest.skip("Symlinks unavailable")
    registry = Agent._default_registry(workspace)
    assert "linked.txt" not in registry.get("search_code").run({"query": "fixture-only"})


def test_stop_before_tool_after_spend(workspace, monkeypatch):
    monkeypatch.setenv("CASCADE_MAX_COST_USD", "0.000001")
    get_settings.cache_clear()
    llm = Mock()
    llm.chat.return_value = response(
        calls=[ToolCall("id", "list_files", "{}")], reason="tool_calls"
    )
    result = Agent(workspace, llm=llm).run("list")
    assert result.stop_reason == "cost_limit"
    assert [e.kind for e in result.trace.events] == ["llm_call", "early_stop"]
    assert llm.chat.call_count == 1


def test_unpriced_model(workspace, monkeypatch):
    monkeypatch.setenv("CASCADE_PRIMARY_MODEL", "unpriced")
    get_settings.cache_clear()
    llm = Mock()
    assert Agent(workspace, llm=llm).run("goal").stop_reason == "unpriced_model"
    llm.chat.assert_not_called()


@pytest.mark.parametrize(("content", "reason"), [("partial", "length"), ("", "stop")])
def test_incomplete_response(workspace, content, reason):
    llm = Mock()
    llm.chat.return_value = response(content, reason=reason)
    assert Agent(workspace, llm=llm).run("goal").stop_reason == "incomplete_response"


def test_trace_replay_and_comparison(workspace, tmp_path):
    llm = Mock()
    llm.chat.side_effect = [
        response(
            calls=[ToolCall("1", "search_code", '{"query":"def login"}')], reason="tool_calls"
        ),
        response("src/auth.py"),
    ]
    trace = Agent(workspace, llm=llm).run("Where is login defined?").trace
    result = llm.chat.call_args.kwargs["messages"][-1]
    assert result["tool_call_id"] == "1" and "src/auth.py:3:" in result["content"]
    path = tmp_path / "trace.json"
    trace.save(path)
    out = CliRunner().invoke(app, ["compare", str(path), str(path)])
    assert out.exit_code == 0
    assert set(json.loads(out.stdout).values()) == {0}
    print([e.kind for e in trace.events], result["content"])


def test_cli_tools_without_key(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    get_settings.cache_clear()
    out = CliRunner().invoke(app, ["tools"])
    assert out.exit_code == 0 and "read_file" in out.stdout
