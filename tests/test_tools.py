"""Tests for file-operation tools."""

from pathlib import Path

import pytest

from cascade.tools.base import ToolError, ToolRegistry
from cascade.tools.file_ops import ListFilesTool, ReadFileTool, SearchCodeTool


def test_list_files_default_pattern(workspace: Path) -> None:
    tool = ListFilesTool(workspace=workspace)
    out = tool.run({})
    assert "src/auth.py" in out or "src\\auth.py" in out
    assert "README.md" in out


def test_list_files_with_pattern(workspace: Path) -> None:
    tool = ListFilesTool(workspace=workspace)
    out = tool.run({"pattern": "**/*.py"})
    assert "auth.py" in out
    assert "db.py" in out
    assert "README.md" not in out


def test_list_files_no_matches(workspace: Path) -> None:
    tool = ListFilesTool(workspace=workspace)
    out = tool.run({"pattern": "**/*.nonexistent"})
    assert "No files matched" in out


def test_read_file_full(workspace: Path) -> None:
    tool = ReadFileTool(workspace=workspace)
    out = tool.run({"path": "src/auth.py"})
    assert "def login" in out
    assert "lines 1-" in out


def test_read_file_line_range(workspace: Path) -> None:
    tool = ReadFileTool(workspace=workspace)
    out = tool.run({"path": "src/auth.py", "start_line": 3, "end_line": 4})
    assert "def login" in out
    assert "lines 3-4" in out


def test_read_file_missing_raises_tool_error(workspace: Path) -> None:
    tool = ReadFileTool(workspace=workspace)
    with pytest.raises(ToolError, match="File not found"):
        tool.run({"path": "src/missing.py"})


def test_read_file_escape_raises_tool_error(workspace: Path) -> None:
    tool = ReadFileTool(workspace=workspace)
    with pytest.raises(ToolError, match="outside the workspace"):
        tool.run({"path": "../../../etc/passwd"})


def test_read_file_invalid_args_raises_tool_error(workspace: Path) -> None:
    tool = ReadFileTool(workspace=workspace)
    with pytest.raises(ToolError, match="Invalid arguments"):
        tool.run({"path": "src/auth.py", "start_line": 0})  # ge=1 constraint


def test_search_code_finds_matches(workspace: Path) -> None:
    tool = SearchCodeTool(workspace=workspace)
    out = tool.run({"query": "def login"})
    assert "auth.py" in out
    assert "def login" in out


def test_search_code_case_insensitive(workspace: Path) -> None:
    tool = SearchCodeTool(workspace=workspace)
    out = tool.run({"query": "DEF LOGIN"})
    assert "auth.py" in out


def test_search_code_pattern_restricts_files(workspace: Path) -> None:
    tool = SearchCodeTool(workspace=workspace)
    out = tool.run({"query": "Sample", "pattern": "**/*.py"})
    assert "No matches" in out


def test_registry_rejects_duplicate_names(workspace: Path) -> None:
    registry = ToolRegistry()
    registry.register(ListFilesTool(workspace=workspace))
    with pytest.raises(ValueError, match="already registered"):
        registry.register(ListFilesTool(workspace=workspace))


def test_registry_returns_none_for_unknown(workspace: Path) -> None:
    registry = ToolRegistry()
    assert registry.get("nonexistent") is None


def test_registry_emits_openai_schema(workspace: Path) -> None:
    registry = ToolRegistry([ListFilesTool(workspace=workspace)])
    schemas = registry.to_openai_tools()
    assert len(schemas) == 1
    assert schemas[0]["type"] == "function"
    assert schemas[0]["function"]["name"] == "list_files"
    assert "parameters" in schemas[0]["function"]
