"""Normalize complete responses and bound retries for rate limits and connection failures."""

import time
from dataclasses import dataclass
from typing import Any, cast

from openai import APIConnectionError, APIError, OpenAI, RateLimitError
from openai.types.chat import ChatCompletionMessageParam, ChatCompletionToolParam

from cascade.config import get_settings
from cascade.logging_config import get_logger

log = get_logger(__name__)

MAX_RETRIES = 4
INITIAL_BACKOFF_SEC = 1.0


@dataclass(frozen=True)
class ToolCall:
    """A single tool invocation the model wants to perform."""

    id: str
    name: str
    arguments_json: str  # raw JSON string; parsing happens in the tool layer


@dataclass(frozen=True)
class LLMResponse:
    """Normalized chat completion response."""

    content: str  # may be empty when the model only emits tool_calls
    tool_calls: list[ToolCall]
    finish_reason: str
    model: str
    prompt_tokens: int
    completion_tokens: int
    raw_message: dict[str, Any]  # for re-injection into the next turn


class LLMClient:
    """Wrapper over the OpenAI Chat Completions API."""

    def __init__(self) -> None:
        settings = get_settings()
        self.client = OpenAI(api_key=settings.openai_api_key, timeout=45.0, max_retries=0)

    def chat(
        self,
        model: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        temperature: float = 0.0,
    ) -> LLMResponse:
        """Make a chat completion call with bounded retries."""
        backoff = INITIAL_BACKOFF_SEC
        last_error: Exception | None = None

        for attempt in range(MAX_RETRIES):
            try:
                resp = self.client.chat.completions.create(
                    model=model,
                    messages=cast(list[ChatCompletionMessageParam], messages),
                    tools=cast(list[ChatCompletionToolParam], tools or []),
                    temperature=temperature,
                )
                return self._normalize(resp, model)
            except (RateLimitError, APIConnectionError) as e:
                last_error = e
                log.warning(
                    "llm_retry",
                    attempt=attempt + 1,
                    max_retries=MAX_RETRIES,
                    backoff_sec=backoff,
                    error_type=type(e).__name__,
                )
                if attempt + 1 < MAX_RETRIES:
                    time.sleep(backoff)
                backoff *= 2
            except APIError as e:
                # 4xx — won't succeed on retry. Fail fast.
                log.error("llm_permanent_error", error_type=type(e).__name__)
                raise

        assert last_error is not None
        raise last_error

    @staticmethod
    def _normalize(resp: Any, model: str) -> LLMResponse:
        choice = resp.choices[0]
        message = choice.message

        tool_calls: list[ToolCall] = []
        if message.tool_calls:
            for tc in message.tool_calls:
                tool_calls.append(
                    ToolCall(
                        id=tc.id,
                        name=tc.function.name,
                        arguments_json=tc.function.arguments,
                    )
                )

        # Persist the raw message dict for re-injection — the OpenAI API
        # requires the assistant message to be echoed back with any
        # subsequent tool result messages.
        raw_message = (
            message.model_dump(exclude_none=True)
            if hasattr(message, "model_dump")
            else dict(message)
        )

        usage = resp.usage
        return LLMResponse(
            content=message.content or "",
            tool_calls=tool_calls,
            finish_reason=choice.finish_reason or "unknown",
            model=model,
            prompt_tokens=usage.prompt_tokens if usage else 0,
            completion_tokens=usage.completion_tokens if usage else 0,
            raw_message=raw_message,
        )
