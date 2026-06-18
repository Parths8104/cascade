"""Tests for workspace sandboxing."""

from pathlib import Path

import pytest

from cascade.tools.safety import WorkspaceEscapeError, safe_resolve


def test_resolve_simple_relative_path(workspace: Path) -> None:
    result = safe_resolve(workspace, "src/auth.py")
    assert result == (workspace / "src" / "auth.py").resolve()


def test_resolve_dot_slash_prefix(workspace: Path) -> None:
    result = safe_resolve(workspace, "./README.md")
    assert result == (workspace / "README.md").resolve()


def test_absolute_path_treated_as_relative_to_workspace(workspace: Path) -> None:
    """LLMs commonly emit "/src/foo.py" when meaning workspace-relative."""
    result = safe_resolve(workspace, "/src/auth.py")
    assert result == (workspace / "src" / "auth.py").resolve()


def test_parent_traversal_is_rejected(workspace: Path) -> None:
    with pytest.raises(WorkspaceEscapeError):
        safe_resolve(workspace, "../etc/passwd")


def test_deeply_nested_parent_traversal_is_rejected(workspace: Path) -> None:
    with pytest.raises(WorkspaceEscapeError):
        safe_resolve(workspace, "src/../../etc/passwd")


def test_absolute_escape_rejected(workspace: Path) -> None:
    """An absolute path starting with /etc shouldn't reach /etc — it should
    be reinterpreted as workspace/etc/passwd (which doesn't exist but
    that's a different error)."""
    result = safe_resolve(workspace, "/etc/passwd")
    # Should resolve INSIDE the workspace, not at the real /etc.
    assert str(result).startswith(str(workspace.resolve()))


def test_workspace_root_itself_is_valid(workspace: Path) -> None:
    result = safe_resolve(workspace, ".")
    assert result == workspace.resolve()
