"""Token pricing for OpenAI models.

Prices in USD per token. These values must be updated when OpenAI
changes its pricing; the cost-tracking output is only as accurate as
this table.

If a model isn't in the table, cost is reported as 0 and a warning is
logged once — better to under-report than to crash the loop on a known
unknown.
"""

from cascade.logging_config import get_logger

log = get_logger(__name__)

# USD per token. Source: https://openai.com/api/pricing/
# Last reviewed: 2026-06.
PRICING: dict[str, dict[str, float]] = {
    "gpt-4o-mini": {
        "input": 0.15 / 1_000_000,
        "output": 0.60 / 1_000_000,
    },
    "gpt-4o": {
        "input": 2.50 / 1_000_000,
        "output": 10.00 / 1_000_000,
    },
    "gpt-4-turbo": {
        "input": 10.00 / 1_000_000,
        "output": 30.00 / 1_000_000,
    },
}

_warned_unknown: set[str] = set()


def cost_for(model: str, prompt_tokens: int, completion_tokens: int) -> float:
    """Return USD cost for one LLM call. Returns 0.0 if model is unknown."""
    rates = PRICING.get(model)
    if rates is None:
        if model not in _warned_unknown:
            log.warning("unknown_model_pricing", model=model)
            _warned_unknown.add(model)
        return 0.0
    return prompt_tokens * rates["input"] + completion_tokens * rates["output"]
