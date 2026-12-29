import subprocess
from pathlib import Path

from pydantic import BaseModel, Field

from cascade.logging_config import get_logger
from cascade.tools.base import Tool, ToolError

log = get_logger(__name__)

# This optional trusted-code utility is excluded from the model's default registry.
DEFAULT_ALLOWED_COMMANDS: frozenset[str] = frozenset({"echo", "pwd"})

# Hard limits enforced regardless of caller-supplied values.
MAX_TIMEOUT_SEC = 60
MAX_OUTPUT_CHARS = 10_000


class RunCommandArgs(BaseModel):
    command: str = Field(
        ...,
        description=(
            "The executable to run (e.g. 'pytest', 'python'). Must be in the "
            "allowlist; commands outside it will be rejected."
        ),
    )
    args: list[str] = Field(
        default_factory=list,
        description="Positional arguments passed to the command as a list (no shell).",
    )
    timeout_sec: int = Field(
        default=30,
        ge=1,
        le=MAX_TIMEOUT_SEC,
        description=f"Wall-clock timeout in seconds. Hard-capped at {MAX_TIMEOUT_SEC}.",
    )


class RunCommandTool(Tool[RunCommandArgs]):
    name = "run_command"
    description = "Run an explicitly allowed executable. Trusted local use only."
    args_model = RunCommandArgs

    def __init__(
        self,
        workspace: Path,
        allowed_commands: frozenset[str] | None = None,
    ) -> None:
        self.workspace = workspace
        self.allowed_commands = (
            DEFAULT_ALLOWED_COMMANDS if allowed_commands is None else allowed_commands
        )

    def _execute(self, args: RunCommandArgs) -> str:
        if args.command not in self.allowed_commands:
            raise ToolError(
                f"Command '{args.command}' is not in the allowlist. "
                f"Allowed: {sorted(self.allowed_commands)}"
            )

        argv = [args.command, *args.args]
        log.debug("run_command", argv=argv, cwd=str(self.workspace))

        try:
            result = subprocess.run(
                argv,
                stdin=subprocess.DEVNULL,
                cwd=self.workspace,
                capture_output=True,
                text=True,
                timeout=args.timeout_sec,
                check=False,
                # shell=False is the default; naming it here as an anchor
                # for anyone reviewing this code for security. NEVER flip.
                shell=False,
            )
        except subprocess.TimeoutExpired as e:
            raise ToolError(
                f"Command '{args.command}' exceeded {args.timeout_sec}s timeout and was terminated."
            ) from e
        except FileNotFoundError as e:
            # Command was on the allowlist but not installed on this system.
            raise ToolError(f"Command '{args.command}' is not installed on this system: {e}") from e

        stdout = _truncate(result.stdout)
        stderr = _truncate(result.stderr)

        return (
            f"exit_code: {result.returncode}\n"
            f"--- stdout ---\n{stdout or '(empty)'}\n"
            f"--- stderr ---\n{stderr or '(empty)'}"
        )


def _truncate(text: str) -> str:
    """Cap `text` at MAX_OUTPUT_CHARS with an explicit truncation marker."""
    if len(text) <= MAX_OUTPUT_CHARS:
        return text
    return (
        text[:MAX_OUTPUT_CHARS]
        + f"\n\n(truncated: original was {len(text)} chars, capped at {MAX_OUTPUT_CHARS})"
    )
