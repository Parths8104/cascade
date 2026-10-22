"""Tool interface and registry.

A Tool bundles:
  - a name (function name as seen by the LLM)
  - a description (what the LLM reads to decide when to use it)
  - a Pydantic input schema (validates LLM-supplied arguments)
  - an execute() method (runs the tool, returns a string)

The Pydantic schema is the load-bearing piece. Without strict validation,
LLMs will eventually emit malformed JSON, wrong types, or missing fields
and the whole loop blows up at runtime. With validation, errors become
structured ToolError objects that the LLM can read and recover from on
the next iteration.
"""

from abc import ABC, abstractmethod
from typing import Any, Generic, TypeVar

from pydantic import BaseModel, ValidationError

from cascade.logging_config import get_logger

log = get_logger(__name__)

ArgsT = TypeVar("ArgsT", bound=BaseModel)


class ToolError(Exception):
    """A controlled tool failure. The agent loop catches these and feeds
    the error message back to the LLM so it can self-correct."""


class Tool(ABC, Generic[ArgsT]):
    """Base class for all tools.

    Subclasses must set `name`, `description`, and `args_model` as class
    attributes, then implement `_execute(args)`.
    """

    name: str
    description: str
    args_model: type[ArgsT]

    def __init_subclass__(cls, **kwargs: Any) -> None:
        super().__init_subclass__(**kwargs)

        # Fail fast if a subclass forgets to declare required attributes.
        for attr in ("name", "description", "args_model"):
            if not hasattr(cls, attr) or getattr(cls, attr) is None:
                raise TypeError(
                    f"{cls.__name__} must declare class attribute '{attr}'"
                )

    def run(self, raw_args: dict[str, Any]) -> str:
        """Validate raw args and dispatch to `_execute`.

        Returns the tool's output as a string. Raises ToolError on
        validation failure or tool-internal errors.
        """
        try:
            args = self.args_model.model_validate(raw_args)
        except ValidationError as e:
            raise ToolError(
                f"Invalid arguments for {self.name}: {e}"
            ) from e

        log.debug(
            "tool_run",
            name=self.name,
            args=raw_args,
        )

        try:
            return self._execute(args)
        except ToolError:
            raise
        except Exception as e:
            log.warning(
                "tool_unexpected_error",
                name=self.name,
                error=str(e),
            )
            raise ToolError(
                f"Tool '{self.name}' failed: {e}"
            ) from e

    @abstractmethod
    def _execute(self, args: ArgsT) -> str:
        """Run the tool with validated args. Subclasses implement this."""
        raise NotImplementedError

    def to_openai_schema(self) -> dict[str, Any]:
        """Return the OpenAI Chat Completions tool schema for this tool."""
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.args_model.model_json_schema(),
            },
        }


class ToolRegistry:
    """A name-indexed collection of Tool instances."""

    def __init__(self, tools: list[Tool[Any]] | None = None) -> None:
        self._tools: dict[str, Tool[Any]] = {}

        for tool in tools or []:
            self.register(tool)

    def register(self, tool: Tool[Any]) -> None:
        if tool.name in self._tools:
            raise ValueError(
                f"Tool '{tool.name}' is already registered"
            )

        self._tools[tool.name] = tool

    def get(self, name: str) -> Tool[Any] | None:
        return self._tools.get(name)

    def names(self) -> list[str]:
        return list(self._tools.keys())

    def to_openai_tools(self) -> list[dict[str, Any]]:
        """Serialize all registered tools to the OpenAI tools array format."""
        return [
            tool.to_openai_schema()
            for tool in self._tools.values()
        ]
