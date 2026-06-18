# ADR-0002: Three Safety Rails for the Agent Loop

**Status:** accepted
**Date:** 2026-06-01

## Context

Tool-calling agents can fail in expensive ways:

- A model gets stuck in a loop reading the same file repeatedly.
- A model plans 100 tool calls when a human would have used 3.
- A model emits a runaway response that consumes the full context window.
- Tool outputs grow unboundedly, pushing prompt size — and cost —
  through the roof.

Without safety rails, a single buggy goal can burn $50 of API credit
before anyone notices. We need bounds.

## Decision

Three independent safety rails, checked in order:

### 1. `max_iterations` (default: 15)

Hard cap on think-act loop iterations per goal. Checked at the top of
each iteration. If hit, the agent returns
`AgentResult(completed=False, stop_reason="iteration_limit")`.

### 2. `max_cost_usd` (default: $1.00)

Hard cap on total cumulative LLM spend per goal. Checked at the top of
each iteration *before* making the LLM call. Computed from the running
sum of token costs via the `pricing.py` table.

### 3. `max_tool_output_chars` (default: 8000)

Tool outputs longer than this are truncated before being fed back to
the LLM, with an explicit `(truncated: original was N chars...)`
suffix so the model knows it didn't see the full output. This caps
per-iteration prompt growth.

## Considered alternatives

### Single "budget" knob

A single dollar limit covers cost but doesn't catch infinite loops on a
free model or with a cached response. A single iteration limit catches
loops but doesn't bound spend on a single expensive call. **The three
rails together are robust to all three failure modes.**

### Time-based budget (wall-clock seconds)

Rejected because LLM latency varies dramatically across providers and
load conditions. Cost-and-iteration is a more meaningful budget for an
agent than wall-clock seconds.

### Letting the LLM self-impose limits via system prompt

Tried in early iterations. The model would often ignore "use at most 5
tool calls" instructions when it was confused — exactly the situation
where the limit matters most. Hard external limits in code are
non-negotiable; soft limits in prompts are advisory.

## Consequences

**Positive:**
- Bounded worst case for runaway goals. The default config caps spend
  at $1 per goal, which is enough for honest exploration but stops
  catastrophic loops.
- Each limit catches a different failure mode independently, so a bug
  that defeats one limit (e.g. a free model bypasses cost) still hits
  another (the iteration cap).
- Truncation gives the LLM useful feedback ("you exceeded the cap, try
  a narrower read") rather than silently losing data.

**Negative:**
- Defaults are conservative — some legitimate goals genuinely need more
  than 15 iterations. Users override via env vars when they know they
  want a longer run. Documented in the README.
- The cost check uses the *prior* iteration's cumulative cost, so the
  current iteration's call can technically push slightly over the
  limit before being caught at the next check. Acceptable: the overshoot
  is at most one call's worth, which is small compared to the limit.

## Future extension

Per-tool rate limits (e.g. "at most 5 `read_file` calls per goal")
would catch a finer class of bug — an agent that gets the right
*number* of iterations but uses them inefficiently. Sketched as a
future addition; not in v1.
