"""Pretty-print a saved trace JSON file as a timeline.

Usage:
    python scripts/trace_viewer.py traces/trace-20260601T120000Z.json
"""

import json
import sys
from pathlib import Path

from rich.console import Console
from rich.panel import Panel
from rich.table import Table


def render(trace_path: Path) -> None:
    data = json.loads(trace_path.read_text())
    summary = data["summary"]
    events = data["events"]

    console = Console()

    table = Table(title="Trace Summary", border_style="cyan", show_header=False)
    table.add_column("metric", style="dim")
    table.add_column("value")
    for k, v in summary.items():
        table.add_row(k, str(v))
    console.print(table)

    console.print()
    for event in events:
        kind = event["kind"]
        iteration = event["iteration"]
        duration = event["duration_ms"]
        payload = event["payload"]

        if kind == "llm_call":
            calls = payload.get("tool_calls") or []
            body = (
                f"model: {payload['model']}\n"
                f"tokens: {payload['prompt_tokens']} in / {payload['completion_tokens']} out\n"
                f"cost: ${payload['cost_usd']:.6f}\n"
                f"finish: {payload['finish_reason']}\n"
                f"tool_calls: {len(calls)}"
            )
            if payload.get("content"):
                body += f"\n\ncontent: {payload['content'][:200]}"
            console.print(
                Panel(body, title=f"#{iteration} llm_call ({duration:.0f}ms)", border_style="blue")
            )

        elif kind == "tool_call":
            body = (
                f"name: {payload['name']}\n"
                f"args: {json.dumps(payload['arguments'])}\n"
                f"output ({payload['output_chars']} chars):\n{payload['output_preview']}"
            )
            console.print(
                Panel(
                    body, title=f"#{iteration} tool_call ({duration:.0f}ms)", border_style="green"
                )
            )

        elif kind == "tool_error":
            body = f"name: {payload['name']}\nargs: {json.dumps(payload['arguments'])}\n\nerror: {payload['error']}"
            console.print(
                Panel(body, title=f"#{iteration} tool_error ({duration:.0f}ms)", border_style="red")
            )

        elif kind == "early_stop":
            console.print(
                Panel(
                    f"reason: {payload['reason']}",
                    title=f"#{iteration} early_stop",
                    border_style="yellow",
                )
            )

        elif kind == "final":
            console.print(
                Panel(
                    payload["answer"],
                    title=f"#{iteration} final answer",
                    border_style="bold green",
                )
            )


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__)
        return 1
    path = Path(sys.argv[1])
    if not path.exists():
        print(f"Trace not found: {path}")
        return 1
    render(path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
