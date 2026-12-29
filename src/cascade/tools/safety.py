"""Path sandboxing for filesystem tools.

The agent receives free-form strings from the LLM. Without sandboxing, a
prompt-injected or simply confused LLM could read /etc/passwd, ~/.ssh/,
or other sensitive paths. Every filesystem tool must resolve user-
supplied paths through `safe_resolve()` before touching the disk.

Defense relies on resolving symlinks and confirming the resolved path
remains inside the workspace root.
"""

from pathlib import Path


class WorkspaceEscapeError(Exception):
    """Raised when a requested path resolves outside the workspace root."""


def safe_resolve(workspace: Path, requested: str) -> Path:
    """Resolve `requested` against `workspace`, refusing any path that
    escapes the workspace.

    Args:
        workspace: Absolute path to the workspace root.
        requested: User/LLM-supplied path, relative or absolute.

    Returns:
        Absolute, resolved Path that is guaranteed to be inside `workspace`.

    Raises:
        WorkspaceEscapeError: If the resolved path is outside the workspace.
    """
    workspace_abs = workspace.resolve(strict=False)

    # Treat absolute paths supplied by the LLM as requests relative to the
    # workspace root. Most agents incorrectly emit paths like "/src/main.py"
    # when they mean "src/main.py"; we accept the friendly interpretation
    # rather than failing on a slash.
    candidate_str = requested.lstrip("/\\")
    candidate = (workspace_abs / candidate_str).resolve(strict=False)

    # `is_relative_to` correctly handles symlink resolution differences
    # across Python versions, but we must compare resolved forms.
    try:
        candidate.relative_to(workspace_abs)
    except ValueError as e:
        raise WorkspaceEscapeError(
            f"Path '{requested}' resolves to '{candidate}', which is outside "
            f"the workspace root '{workspace_abs}'."
        ) from e

    for part in candidate.relative_to(workspace_abs).parts:
        name = part.lower()
        if (
            name in {".git", ".ssh", ".aws", ".venv", "traces", "id_rsa", "id_ed25519"}
            or name.startswith(".env")
            or name.endswith((".pem", ".key"))
        ):
            raise WorkspaceEscapeError("Restricted workspace path")
    return candidate
