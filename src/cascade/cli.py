"""Cascade CLI entry point.

Usage:
    cascade ask "How does authentication work in this repo?" --workspace ./myrepo
    cascade ask "Where is the database connection set up?" -w ./myrepo --save-trace
"""

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.markup import escape
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from cascade.agent import Agent
from cascade.config import get_settings
from cascade.logging_config import configure_logging
from cascade.trace import compare_trace_summaries

app = typer.Typer(
    name="cascade",
    help="An observable, cost-aware tool-calling agent for navigating code repositories.",
    add_completion=False,
)
console = Console()


@app.command()
def ask(
    goal: Annotated[str, typer.Argument(help="Repository question")],
    workspace: Annotated[
        Path | None,
        typer.Option("--workspace", "-w", exists=True, file_okay=False, resolve_path=True),
    ] = None,
    save_trace: Annotated[bool, typer.Option("--save-trace")] = False,
    show_trace: Annotated[bool, typer.Option("--show-trace")] = False,
    verbose: Annotated[bool, typer.Option("--verbose", "-v")] = False,
) -> None:
    """Ask about a local workspace."""
    if verbose:
        import os

        os.environ["CASCADE_LOG_LEVEL"] = "DEBUG"
        get_settings.cache_clear()
    configure_logging()
    settings = get_settings()
    workspace = (workspace or settings.default_workspace).resolve()
    if not workspace.is_dir():
        raise typer.BadParameter("Choose an existing workspace directory")
    if not settings.openai_api_key.strip():
        raise typer.BadParameter("Set OPENAI_API_KEY before using ask")

    console.print(
        Panel.fit(
            f"[bold]Goal:[/bold] {escape(goal)}\n"
            f"[bold]Workspace:[/bold] {escape(str(workspace))}\n"
            f"[dim]Max iterations: {settings.max_iterations} · "
            f"Stop threshold: ${settings.max_cost_usd:.2f}[/dim]",
            title="cascade",
            border_style="cyan",
        )
    )

    agent = Agent(workspace=workspace)
    result = agent.run(goal)

    # Print the answer.
    panel_style = "green" if result.completed else "yellow"
    console.print(
        Panel(
            Text(result.answer),
            title=f"Answer ({result.stop_reason})",
            border_style=panel_style,
        )
    )

    # Optionally show the trace summary.
    summary = result.trace.summary()
    if show_trace or not result.completed:
        table = Table(title="Execution Summary", show_header=False, border_style="dim")
        table.add_column("metric", style="dim")
        table.add_column("value")
        for k, v in summary.items():
            table.add_row(k, str(v))
        console.print(table)

    # Optionally persist the trace.
    if save_trace:
        traces_dir = Path("traces")
        traces_dir.mkdir(exist_ok=True)
        ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        trace_path = traces_dir / f"trace-{ts}.json"
        result.trace.save(trace_path)
        console.print(f"[dim]Trace saved to {trace_path}[/dim]")

    if not result.completed:
        raise typer.Exit(code=1)


@app.command()
def tools() -> None:
    """List the tools available to the agent."""
    configure_logging()
    workspace = Path(".").resolve()
    registry = Agent._default_registry(workspace)
    table = Table(title="Available Tools", border_style="cyan")
    table.add_column("name", style="bold")
    table.add_column("description", style="dim")
    for tool_name in registry.names():
        tool = registry.get(tool_name)
        if tool is not None:
            table.add_row(tool.name, tool.description)
    console.print(table)


@app.command()
def compare(baseline: Path, candidate: Path) -> None:
    """Compare two saved JSON traces, candidate minus baseline."""
    try:
        left, right = [
            json.loads(p.read_text(encoding="utf-8"))["summary"] for p in (baseline, candidate)
        ]
        console.print_json(data=compare_trace_summaries(left, right))
    except (OSError, KeyError, TypeError, ValueError) as exc:
        raise typer.BadParameter("Expected two readable Cascade trace files") from exc


if __name__ == "__main__":
    app()
