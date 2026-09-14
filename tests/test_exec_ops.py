"""Tests for RunCommandTool."""

from pathlib import Path

import pytest

from cascade.tools.base import ToolError
from cascade.tools.exec_ops import (
    DEFAULT_ALLOWED_COMMANDS,
    MAX_OUTPUT_CHARS,
    RunCommandTool,
    _truncate,
)


def test_allowlist_rejects_unknown_command(workspace: Path) -> None:
    tool = RunCommandTool(workspace=workspace)
    with pytest.raises(ToolError, match="not in the allowlist"):
        tool.run({"command": "rm", "args": ["-rf", "/"]})


def test_allowlist_rejects_shell_metacharacters_as_command(workspace: Path) -> None:
    """Command names containing shell metacharacters must be rejected.

    The allowlist check is a whole-string match, so `ls; rm -rf /` isn't
    the command `ls` — it's an unknown command that gets refused.
    """
    tool = RunCommandTool(workspace=workspace)
    with pytest.raises(ToolError, match="not in the allowlist"):
        tool.run({"command": "ls; rm -rf /"})


def test_echo_runs_successfully(workspace: Path) -> None:
    tool = RunCommandTool(workspace=workspace)
    result = tool.run({"command": "echo", "args": ["hello", "world"]})

    assert "exit_code: 0" in result
    assert "hello world" in result


def test_custom_allowlist_overrides_default(workspace: Path) -> None:
    tool = RunCommandTool(workspace=workspace, allowed_commands=frozenset({"echo"}))

    # echo works
    result = tool.run({"command": "echo", "args": ["ok"]})
    assert "ok" in result

    # ls is in the DEFAULT allowlist but not this custom one
    with pytest.raises(ToolError, match="not in the allowlist"):
        tool.run({"command": "ls"})


def test_default_allowlist_contains_expected_commands() -> None:
    expected = {"python", "pytest", "ls", "cat", "grep", "echo"}
    assert expected.issubset(DEFAULT_ALLOWED_COMMANDS)


def test_missing_binary_raises_tool_error(workspace: Path) -> None:
    """A command on the allowlist but not installed should raise cleanly."""
    tool = RunCommandTool(
        workspace=workspace,
        allowed_commands=frozenset({"definitely-not-installed-xyz"}),
    )
    with pytest.raises(ToolError, match="not installed"):
        tool.run({"command": "definitely-not-installed-xyz"})


def test_timeout_enforced(workspace: Path) -> None:
    """A command that runs longer than the timeout is terminated."""
    tool = RunCommandTool(
        workspace=workspace,
        allowed_commands=frozenset({"python", "python3"}),
    )
    # Sleep 5s with a 1s timeout — should get killed.
    import shutil

    python = "python3" if shutil.which("python3") else "python"
    with pytest.raises(ToolError, match="exceeded"):
        tool.run(
            {
                "command": python,
                "args": ["-c", "import time; time.sleep(5)"],
                "timeout_sec": 1,
            }
        )


def test_invalid_timeout_rejected_by_schema(workspace: Path) -> None:
    """The Pydantic model caps timeouts before subprocess is invoked."""
    tool = RunCommandTool(workspace=workspace)
    with pytest.raises(ToolError, match="Invalid arguments"):
        tool.run({"command": "echo", "timeout_sec": 999})  # over MAX_TIMEOUT_SEC


def test_output_truncation_marker() -> None:
    """Output longer than the cap gets truncated with an explicit marker."""
    long_text = "x" * (MAX_OUTPUT_CHARS + 500)
    truncated = _truncate(long_text)

    assert len(truncated) < len(long_text) + 200  # cap + short marker
    assert "truncated" in truncated
    assert truncated.startswith("x" * 100)


def test_output_below_cap_is_unchanged() -> None:
    short = "hello"
    assert _truncate(short) == short


def test_nonzero_exit_code_returned_not_raised(workspace: Path) -> None:
    """A command that exits non-zero returns the exit code in output, doesn't raise.

    This is deliberate — the agent needs to see failed commands (e.g. failing
    tests) to reason about them, not have the loop crash.
    """
    import shutil

    python = "python3" if shutil.which("python3") else "python"
    tool = RunCommandTool(workspace=workspace, allowed_commands=frozenset({python}))
    result = tool.run({"command": python, "args": ["-c", "import sys; sys.exit(2)"]})

    assert "exit_code: 2" in result
