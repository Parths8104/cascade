"""Bounded file tools for a trusted, stationary workspace."""

from collections.abc import Iterator
from pathlib import Path

from pydantic import BaseModel, Field

from cascade.tools.base import Tool, ToolError
from cascade.tools.safety import WorkspaceEscapeError, safe_resolve

# Per-read byte cap. The agent loop separately truncates tool outputs at
# the prompt-assembly stage, but enforcing a tighter cap here gives a
# clearer error message when the LLM tries to read a giant file.
MAX_READ_BYTES = 200_000


def _files(workspace: Path, pattern: str) -> Iterator[Path]:
    if Path(pattern).anchor or ".." in Path(pattern).parts:
        raise ToolError("Expected a workspace-relative pattern without parent traversal")
    root = workspace.resolve()
    for candidate in sorted(root.glob(pattern)):
        try:
            resolved = safe_resolve(root, str(candidate.relative_to(root)))
            if candidate == resolved and resolved.is_file():
                yield resolved
        except (WorkspaceEscapeError, OSError, RuntimeError):
            continue


class ListFilesArgs(BaseModel):
    pattern: str = Field(
        default="**/*",
        description=(
            "Glob pattern (relative to workspace root) of files to list. "
            "Examples: '**/*.py', 'src/**/*.ts', '*.md'."
        ),
    )
    max_results: int = Field(
        default=200,
        ge=1,
        le=1000,
        description="Maximum number of paths to return.",
    )


class ListFilesTool(Tool[ListFilesArgs]):
    name = "list_files"
    description = (
        "List files in the workspace matching a glob pattern. Use this to "
        "discover the structure of the codebase before reading specific files."
    )
    args_model = ListFilesArgs

    def __init__(self, workspace: Path) -> None:
        self.workspace = workspace.resolve()

    def _execute(self, args: ListFilesArgs) -> str:
        # Glob patterns are evaluated relative to workspace; they cannot
        # escape because we list under the workspace path object.
        files = list(_files(self.workspace, args.pattern))

        if not files:
            return f"No files matched pattern '{args.pattern}'."

        truncated = files[: args.max_results]
        lines = [str(p.relative_to(self.workspace)) for p in truncated]
        suffix = (
            f"\n\n(showing {len(truncated)} of {len(files)} matches — narrow the pattern to see more)"
            if len(files) > args.max_results
            else ""
        )
        return "\n".join(lines) + suffix


class ReadFileArgs(BaseModel):
    path: str = Field(..., description="Path to the file, relative to the workspace root.")
    start_line: int = Field(
        default=1,
        ge=1,
        description="1-indexed line to start reading from (inclusive).",
    )
    end_line: int | None = Field(
        default=None,
        ge=1,
        description="1-indexed line to stop at (inclusive). Omit to read until EOF.",
    )


class ReadFileTool(Tool[ReadFileArgs]):
    name = "read_file"
    description = (
        "Read the contents of a file, optionally restricted to a line range. "
        "Prefer reading specific ranges over whole files when possible to "
        "preserve context window space."
    )
    args_model = ReadFileArgs

    def __init__(self, workspace: Path) -> None:
        self.workspace = workspace.resolve()

    def _execute(self, args: ReadFileArgs) -> str:
        try:
            path = safe_resolve(self.workspace, args.path)
        except WorkspaceEscapeError as e:
            raise ToolError(str(e)) from e

        if not path.exists():
            raise ToolError(f"File not found: {args.path}")
        if not path.is_file():
            raise ToolError(f"Not a regular file: {args.path}")

        size = path.stat().st_size
        if args.end_line is not None and args.end_line < args.start_line:
            raise ToolError("end_line precedes start_line")
        if size > MAX_READ_BYTES:
            raise ToolError(
                f"File '{args.path}' is {size} bytes (limit {MAX_READ_BYTES}). "
                f"Choose a smaller file."
            )

        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError as e:
            raise ToolError(f"File '{args.path}' is not valid UTF-8: {e}") from e

        lines = text.splitlines()
        if args.start_line > len(lines):
            return f"(file has {len(lines)} lines; start_line {args.start_line} is past EOF)"

        end = args.end_line if args.end_line is not None else len(lines)
        end = min(end, len(lines))
        selected = lines[args.start_line - 1 : end]

        header = f"# {args.path} (lines {args.start_line}-{end} of {len(lines)})\n"
        return header + "\n".join(selected)


class SearchCodeArgs(BaseModel):
    query: str = Field(..., min_length=1, description="Substring to search for (case-insensitive).")
    pattern: str = Field(
        default="**/*",
        description="Glob pattern restricting which files to search.",
    )
    max_results: int = Field(default=50, ge=1, le=500)


class SearchCodeTool(Tool[SearchCodeArgs]):
    name = "search_code"
    description = (
        "Search files in the workspace for a substring (case-insensitive). "
        "Returns matching file paths with the matching line numbers and "
        "surrounding context. Use this to find where a function is defined, "
        "where a variable is referenced, or where an error message originates."
    )
    args_model = SearchCodeArgs

    def __init__(self, workspace: Path) -> None:
        self.workspace = workspace.resolve()

    def _execute(self, args: SearchCodeArgs) -> str:
        query_lower = args.query.lower()
        hits: list[str] = []

        for path in _files(self.workspace, args.pattern):
            if not path.is_file():
                continue
            if path.stat().st_size > MAX_READ_BYTES:
                continue  # skip giant binary-ish files
            try:
                text = path.read_text(encoding="utf-8")
            except (UnicodeDecodeError, OSError):
                continue  # skip binary files quietly

            rel = path.relative_to(self.workspace)
            for lineno, line in enumerate(text.splitlines(), start=1):
                if query_lower in line.lower():
                    hits.append(f"{rel}:{lineno}: {line.strip()}")
                    if len(hits) >= args.max_results:
                        break
            if len(hits) >= args.max_results:
                break

        if not hits:
            return f"No matches for '{args.query}' in '{args.pattern}'."

        return "\n".join(hits)


class CountLinesArgs(BaseModel):
    path: str = Field(..., description="Path to the file, relative to the workspace root.")


class CountLinesTool(Tool[CountLinesArgs]):
    name = "count_lines"
    description = (
        "Return the number of lines in a file. Useful for deciding whether to "
        "read the whole file or request a line range, and for quick size checks "
        "without pulling the file contents into the context window."
    )
    args_model = CountLinesArgs

    def __init__(self, workspace: Path) -> None:
        self.workspace = workspace.resolve()

    def _execute(self, args: CountLinesArgs) -> str:
        try:
            path = safe_resolve(self.workspace, args.path)
        except WorkspaceEscapeError as e:
            raise ToolError(str(e)) from e

        if not path.exists():
            raise ToolError(f"File not found: {args.path}")
        if not path.is_file():
            raise ToolError(f"Not a regular file: {args.path}")

        # Count lines without loading the whole file into memory — matters
        # for large files where a full read would blow the byte cap that
        # ReadFileTool enforces.
        try:
            if path.stat().st_size > MAX_READ_BYTES:
                raise ToolError("File exceeds the size limit")
            with path.open("r", encoding="utf-8") as f:
                line_count = sum(1 for _ in f)
        except UnicodeDecodeError as e:
            raise ToolError(f"File '{args.path}' is not valid UTF-8: {e}") from e

        return f"{args.path}: {line_count} lines"
