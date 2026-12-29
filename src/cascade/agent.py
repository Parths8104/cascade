"""Run bounded model turns, trace usage and recover from controlled tool errors."""

import json
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from openai import APIError

from cascade.config import get_settings
from cascade.llm.client import LLMClient, LLMResponse
from cascade.llm.pricing import PRICING
from cascade.logging_config import get_logger
from cascade.prompts import SYSTEM_PROMPT
from cascade.tools.base import ToolError, ToolRegistry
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
    stop_reason: str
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

        def stop(iteration: int, reason: str) -> AgentResult:
            trace.record_early_stop(iteration, reason)
            return AgentResult(f"(stopped: {reason})", False, reason, trace)

        if settings.primary_model not in PRICING:
            return stop(0, "unpriced_model")
        for iteration in range(1, settings.max_iterations + 1):
            start = time.perf_counter()
            try:
                response = self.llm.chat(
                    model=settings.primary_model,
                    messages=messages,
                    tools=tools_schema,
                )
            except APIError as exc:
                log.warning("provider_failure", error_type=type(exc).__name__)
                return stop(iteration, "provider_error")
            except (ValueError, IndexError, AttributeError):
                return stop(iteration, "invalid_response")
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

            if response.prompt_tokens + response.completion_tokens <= 0:
                return stop(iteration, "missing_usage")
            if response.model not in PRICING:
                return stop(iteration, "unpriced_model")
            if trace.total_cost_usd >= settings.max_cost_usd:
                return stop(iteration, "cost_limit")
            if not response.tool_calls:
                final = response.content.strip()
                if response.finish_reason != "stop" or not final:
                    return stop(iteration, "incomplete_response")
                trace.record_final(iteration, final)

                return AgentResult(
                    answer=final,
                    completed=True,
                    stop_reason="final",
                    trace=trace,
                )

            if response.finish_reason != "tool_calls":
                return stop(iteration, "incomplete_response")
            ids = [tc.id for tc in response.tool_calls]
            if len(ids) != len(set(ids)) or not all(ids):
                return stop(iteration, "invalid_response")
            # Append the assistant message before any corresponding tool results.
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
                    f"Unknown tool: '{tool_call.name}'. Available tools: {self.registry.names()}"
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
                raw_args = json.loads(tool_call.arguments_json) if tool_call.arguments_json else {}
                if not isinstance(raw_args, dict):
                    raise ValueError("tool input must be a JSON object")
            except (ValueError, TypeError) as e:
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
                    truncated + f"\n\n(truncated: original was {len(output)} chars, "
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
