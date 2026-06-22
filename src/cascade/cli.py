"""Cascade CLI entry point.

Usage:
    cascade ask "How does authentication work in this repo?" --workspace ./myrepo
    cascade ask "Where is the database connection set up?" -w ./myrepo --save-trace
"""

from datetime import datetime, timezone
from pathlib import Path

import typer
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from cascade.agent import Agent
from cascade.config import get_settings
from cascade.logging_config import configure_logging

app = typer.Typer(
    name="cascade",
    help="An observable, cost-aware tool-calling agent for navigating code repositories.",
    add_completion=False,
)
console = Console()


@app.command()
def ask(
    goal: str = typer.Argument(..., help="The question or task to give the agent."),
    workspace: Path = typer.Option(
        Path("."),
        "--workspace",
        "-w",
        help="Path to the workspace root (the repo the agent can access).",
        exists=True,
        file_okay=False,
        dir_okay=True,
        resolve_path=True,
    ),
    save_trace: bool = typer.Option(
        False,
        "--save-trace",
        help="Save the full execution trace as JSON to ./traces/.",
    ),
    show_trace: bool = typer.Option(
        False,
        "--show-trace",
        help="Print a summary of the execution trace after the answer.",
    ),
    verbose: bool = typer.Option(
        False,
        "--verbose",
        "-v",
        help="Enable debug-level logging for this run.",
    ),
) -> None:
    """Ask Cascade a question about the workspace."""
    if verbose:
        import os
        os.environ["CASCADE_LOG_LEVEL"] = "DEBUG"
        get_settings.cache_clear()
    configure_logging()
    settings = get_settings()

    console.print(
        Panel.fit(
            f"[bold]Goal:[/bold] {goal}\n"
            f"[bold]Workspace:[/bold] {workspace}\n"
            f"[dim]Max iterations: {settings.max_iterations} · "
            f"Max cost: ${settings.max_cost_usd:.2f}[/dim]",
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
            result.answer,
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
        ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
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
    agent = Agent(workspace=workspace)

    table = Table(title="Available Tools", border_style="cyan")
    table.add_column("name", style="bold")
    table.add_column("description", style="dim")
    for tool_name in agent.registry.names():
        tool = agent.registry.get(tool_name)
        if tool is not None:
            table.add_row(tool.name, tool.description)
    console.print(table)


if __name__ == "__main__":
    app()
