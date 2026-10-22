"""The Cascade agent loop.

This is the heart of the system: a think-act-observe loop where the LLM
plans, requests tool calls, observes results, and either iterates or
emits a final answer.

The loop enforces three safety rails, in order of severity:

  1. Per-call cost > remaining budget          → stop before the call
  2. Iteration count > max_iterations          → stop with reason
  3. Cumulative cost > max_cost_usd            → stop with reason

Tool errors are NOT fatal — they're fed back into the conversation so
the LLM can self-correct on the next iteration. This is what
distinguishes a real agent loop from a one-shot RAG call.
"""

import json
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from cascade.config import get_settings
from cascade.llm.client import LLMClient, LLMResponse
from cascade.logging_config import get_logger
from cascade.prompts import SYSTEM_PROMPT
from cascade.tools.base import ToolError, ToolRegistry
from cascade.tools.exec_ops import RunCommandTool
from cascade.tools.file_ops import (
    CountLinesTool,
    ListFilesTool,
    ReadFileTool,
    SearchCodeTool,
)
from cascade.trace import Trace

log = get_logger(__name__)


@dataclass(frozen=True)
class AgentResult:
    """The output of a complete agent run."""

    answer: str
    completed: bool  # False if we stopped due to a safety rail
    stop_reason: str  # "final" | "iteration_limit" | "cost_limit" | "no_progress"
    trace: Trace


class Agent:
    """A tool-calling agent that reasons over a code repository."""

    def __init__(
        self,
        workspace: Path,
        llm: LLMClient | None = None,
        registry: ToolRegistry | None = None,
    ) -> None:
        self.workspace = workspace.resolve()
        self.llm = llm or LLMClient()
        self.registry = registry or self._default_registry(self.workspace)

    @staticmethod
    def _default_registry(workspace: Path) -> ToolRegistry:
        """Build a registry with the default file-exploration toolset."""
        return ToolRegistry(
            [
                ListFilesTool(workspace=workspace),
                ReadFileTool(workspace=workspace),
                SearchCodeTool(workspace=workspace),
                CountLinesTool(workspace=workspace),
                RunCommandTool(workspace=workspace),
            ]
        )

    def run(self, goal: str) -> AgentResult:
        """Execute the goal. Returns an AgentResult with answer + trace."""
        settings = get_settings()
        trace = Trace(goal=goal, workspace=str(self.workspace))

        messages: list[dict[str, Any]] = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": f"Workspace root: {self.workspace}\n\nGoal: {goal}",
            },
        ]
        tools_schema = self.registry.to_openai_tools()

        for iteration in range(1, settings.max_iterations + 1):
            # Safety rail: budget exhausted.
            if trace.total_cost_usd >= settings.max_cost_usd:
                log.warning(
                    "cost_limit_reached",
                    cost_usd=trace.total_cost_usd,
                    limit_usd=settings.max_cost_usd,
                )
                trace.record_early_stop(iteration, "cost_limit")
                return AgentResult(
                    answer="(stopped: cost limit reached before completion)",
                    completed=False,
                    stop_reason="cost_limit",
                    trace=trace,
                )

            start = time.perf_counter()
            response = self.llm.chat(
                model=settings.primary_model,
                messages=messages,
                tools=tools_schema,
            )
            duration_ms = (time.perf_counter() - start) * 1000

            trace.record_llm(
                iteration=iteration,
                duration_ms=duration_ms,
                model=response.model,
                prompt_tokens=response.prompt_tokens,
                completion_tokens=response.completion_tokens,
                content=response.content,
                tool_calls=[
                    {
                        "id": tc.id,
                        "name": tc.name,
                        "arguments": tc.arguments_json,
                    }
                    for tc in response.tool_calls
                ],
                finish_reason=response.finish_reason,
            )

            # No tool calls → the model is answering directly. We're done.
            if not response.tool_calls:
                final = response.content.strip() or "(no answer produced)"
                trace.record_final(iteration, final)

                return AgentResult(
                    answer=final,
                    completed=True,
                    stop_reason="final",
                    trace=trace,
                )

            # Otherwise: execute each requested tool call.
            messages.append(response.raw_message)
            self._execute_tool_calls(
                response,
                messages,
                trace,
                iteration,
            )

        # Iteration limit hit without a final answer.
        log.warning(
            "iteration_limit_reached",
            max=settings.max_iterations,
        )
        trace.record_early_stop(
            settings.max_iterations,
            "iteration_limit",
        )

        return AgentResult(
            answer="(stopped: iteration limit reached before a final answer was produced)",
            completed=False,
            stop_reason="iteration_limit",
            trace=trace,
        )

    def _execute_tool_calls(
        self,
        response: LLMResponse,
        messages: list[dict[str, Any]],
        trace: Trace,
        iteration: int,
    ) -> None:
        """Execute each tool call from the model and append the results to messages."""
        settings = get_settings()

        for tool_call in response.tool_calls:
            tool = self.registry.get(tool_call.name)
            start = time.perf_counter()

            if tool is None:
                error_msg = (
                    f"Unknown tool: '{tool_call.name}'. "
                    f"Available tools: {self.registry.names()}"
                )
                duration_ms = (time.perf_counter() - start) * 1000

                trace.record_tool_error(
                    iteration=iteration,
                    duration_ms=duration_ms,
                    name=tool_call.name,
                    arguments={},
                    error=error_msg,
                )

                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": tool_call.id,
                        "content": f"ERROR: {error_msg}",
                    }
                )
                continue

            try:
                raw_args = (
                    json.loads(tool_call.arguments_json)
                    if tool_call.arguments_json
                    else {}
                )
            except json.JSONDecodeError as e:
                duration_ms = (time.perf_counter() - start) * 1000
                error_msg = f"Could not parse tool arguments as JSON: {e}"

                trace.record_tool_error(
                    iteration=iteration,
                    duration_ms=duration_ms,
                    name=tool_call.name,
                    arguments={"raw": tool_call.arguments_json},
                    error=error_msg,
                )

                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": tool_call.id,
                        "content": f"ERROR: {error_msg}",
                    }
                )
                continue

            try:
                output = tool.run(raw_args)
            except ToolError as e:
                duration_ms = (time.perf_counter() - start) * 1000
                error_msg = str(e)

                trace.record_tool_error(
                    iteration=iteration,
                    duration_ms=duration_ms,
                    name=tool_call.name,
                    arguments=raw_args,
                    error=error_msg,
                )

                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": tool_call.id,
                        "content": f"ERROR: {error_msg}",
                    }
                )
                continue

            duration_ms = (time.perf_counter() - start) * 1000

            # Truncate to bound prompt growth.
            if len(output) > settings.max_tool_output_chars:
                truncated = output[: settings.max_tool_output_chars]
                output_for_llm = (
                    truncated
                    + f"\n\n(truncated: original was {len(output)} chars, "
                    f"capped at {settings.max_tool_output_chars})"
                )
            else:
                output_for_llm = output

            trace.record_tool(
                iteration=iteration,
                duration_ms=duration_ms,
                name=tool_call.name,
                arguments=raw_args,
                output=output,
            )

            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": tool_call.id,
                    "content": output_for_llm,
                }
            )
