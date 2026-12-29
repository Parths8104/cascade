"""Execution trace recording.

Every step the agent takes (LLM call, tool invocation, error) is appended
as a structured event. The trace is the durable record of what happened
and why — essential for debugging non-deterministic agent behavior in
production.

Traces serialize to JSON. A `trace_viewer.py` script renders them as
a human-readable timeline.
"""

import json
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Literal

from cascade.llm.pricing import cost_for

EventKind = Literal["llm_call", "tool_call", "tool_error", "early_stop", "final"]


@dataclass(frozen=True)
class TraceEvent:
    """A single recorded event in the agent's execution."""

    iteration: int
    kind: EventKind
    timestamp: float
    duration_ms: float
    payload: dict[str, Any]


@dataclass
class Trace:
    """A mutable, append-only record of an agent run."""

    goal: str
    workspace: str
    started_at: float = field(default_factory=time.time)
    events: list[TraceEvent] = field(default_factory=list)
    total_prompt_tokens: int = 0
    total_completion_tokens: int = 0
    total_cost_usd: float = 0.0

    ended_at: float | None = None

    def record_llm(
        self,
        iteration: int,
        duration_ms: float,
        model: str,
        prompt_tokens: int,
        completion_tokens: int,
        content: str,
        tool_calls: list[dict[str, Any]],
        finish_reason: str,
    ) -> None:
        cost = cost_for(model, prompt_tokens, completion_tokens)
        self.total_prompt_tokens += prompt_tokens
        self.total_completion_tokens += completion_tokens
        self.total_cost_usd += cost

        self.events.append(
            TraceEvent(
                iteration=iteration,
                kind="llm_call",
                timestamp=time.time(),
                duration_ms=duration_ms,
                payload={
                    "model": model,
                    "prompt_tokens": prompt_tokens,
                    "completion_tokens": completion_tokens,
                    "cost_usd": round(cost, 6),
                    "content": content,
                    "tool_calls": tool_calls,
                    "finish_reason": finish_reason,
                },
            )
        )

    def record_tool(
        self,
        iteration: int,
        duration_ms: float,
        name: str,
        arguments: dict[str, Any],
        output: str,
    ) -> None:
        self.events.append(
            TraceEvent(
                iteration=iteration,
                kind="tool_call",
                timestamp=time.time(),
                duration_ms=duration_ms,
                payload={
                    "name": name,
                    "arguments": arguments,
                    "output_preview": output[:500],
                    "output_chars": len(output),
                },
            )
        )

    def record_tool_error(
        self,
        iteration: int,
        duration_ms: float,
        name: str,
        arguments: dict[str, Any],
        error: str,
    ) -> None:
        self.events.append(
            TraceEvent(
                iteration=iteration,
                kind="tool_error",
                timestamp=time.time(),
                duration_ms=duration_ms,
                payload={
                    "name": name,
                    "arguments": arguments,
                    "error": error,
                },
            )
        )

    def record_early_stop(self, iteration: int, reason: str) -> None:
        self.ended_at = time.time()
        self.events.append(
            TraceEvent(
                iteration=iteration,
                kind="early_stop",
                timestamp=time.time(),
                duration_ms=0.0,
                payload={"reason": reason},
            )
        )

    def record_final(self, iteration: int, answer: str) -> None:
        self.ended_at = time.time()
        self.events.append(
            TraceEvent(
                iteration=iteration,
                kind="final",
                timestamp=time.time(),
                duration_ms=0.0,
                payload={"answer": answer},
            )
        )

    def summary(self) -> dict[str, Any]:
        return {
            "goal": self.goal,
            "workspace": self.workspace,
            "events": len(self.events),
            "iterations": max((e.iteration for e in self.events), default=0),
            "total_prompt_tokens": self.total_prompt_tokens,
            "total_completion_tokens": self.total_completion_tokens,
            "total_cost_usd": round(self.total_cost_usd, 6),
            "wall_clock_sec": round((self.ended_at or time.time()) - self.started_at, 2),
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            "summary": self.summary(),
            "events": [asdict(e) for e in self.events],
        }

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.to_dict(), indent=2))


def compare_trace_summaries(
    baseline: dict[str, Any],
    candidate: dict[str, Any],
) -> dict[str, float | int]:
    """Compare two trace summaries using candidate - baseline deltas."""

    return {
        "events_delta": candidate["events"] - baseline["events"],
        "iterations_delta": candidate["iterations"] - baseline["iterations"],
        "prompt_tokens_delta": (candidate["total_prompt_tokens"] - baseline["total_prompt_tokens"]),
        "completion_tokens_delta": (
            candidate["total_completion_tokens"] - baseline["total_completion_tokens"]
        ),
        "cost_usd_delta": round(
            candidate["total_cost_usd"] - baseline["total_cost_usd"],
            6,
        ),
        "wall_clock_sec_delta": round(
            candidate["wall_clock_sec"] - baseline["wall_clock_sec"],
            2,
        ),
    }
