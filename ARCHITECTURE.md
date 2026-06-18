# Architecture

This document covers how Cascade is structured, the responsibilities of
each module, and the agent loop's data flow.

## High-level diagram

```
              ┌──────────────────────────────────────────────────┐
              │                       CLI                         │
              │                  (Typer + Rich)                   │
              └────────────────────────┬─────────────────────────┘
                                       │
                                       ▼
              ┌──────────────────────────────────────────────────┐
              │                     Agent                         │
              │                                                   │
              │     think-act-observe loop with safety rails      │
              │     (max iterations · max cost · output cap)      │
              └──────┬──────────────────────────────┬────────────┘
                     │                              │
                     ▼                              ▼
        ┌────────────────────────┐  ┌────────────────────────────┐
        │      LLM Client        │  │       Tool Registry        │
        │                        │  │                            │
        │   OpenAI chat + tools  │  │  ListFilesTool             │
        │   bounded retries      │  │  ReadFileTool              │
        │   normalized response  │  │  SearchCodeTool            │
        └────────────────────────┘  │  (all sandboxed via safety)│
                     │              └────────────────────────────┘
                     │
                     ▼
        ┌────────────────────────────────────────────────────────┐
        │                        Trace                            │
        │                                                         │
        │  appends llm_call / tool_call / tool_error events       │
        │  accumulates tokens + cost from pricing table           │
        │  serializes to JSON for offline inspection              │
        └────────────────────────────────────────────────────────┘
```

## Module responsibilities

### `cascade.config`
Single source of truth for runtime configuration via Pydantic Settings.
All env vars are typed; no module reads `os.environ` directly.

### `cascade.logging_config`
Configures structlog. Pretty console output for interactive CLI use
(stderr is a TTY), JSON output when piped to log aggregators.

### `cascade.tools.safety`
`safe_resolve()` is the load-bearing function for filesystem safety.
Every filesystem tool routes user paths through it. Defense relies on
resolving symlinks and verifying the resolved path stays inside the
workspace root.

### `cascade.tools.base`
- **`Tool[ArgsT]`** — abstract base class; subclasses declare `name`,
  `description`, `args_model` (a Pydantic model), and `_execute()`.
- **`ToolRegistry`** — name-indexed collection; emits the OpenAI tools
  array via `to_openai_tools()`.
- **`ToolError`** — controlled-failure exception. The agent loop catches
  it and feeds the message back to the LLM for self-correction.

### `cascade.tools.file_ops`
- **`ListFilesTool`** — glob-based file listing.
- **`ReadFileTool`** — line-range reads with a hard byte cap.
- **`SearchCodeTool`** — case-insensitive substring search across files.

### `cascade.llm.client`
Wraps the OpenAI Chat Completions API. Returns a normalized
`LLMResponse` so the agent loop doesn't depend on the OpenAI SDK's
exact shapes. Bounded exponential backoff retries for transient errors.

### `cascade.llm.pricing`
Per-model USD/token rates and `cost_for()` helper. Unknown models cost
0 with a one-time warning (better to under-report than to crash).

### `cascade.trace`
`Trace` is a mutable, append-only record of one agent run. Three event
kinds: `llm_call`, `tool_call`, `tool_error` (plus `early_stop` and
`final`). Accumulates tokens + cost as events are recorded. Serializes
to JSON.

### `cascade.agent`
The think-act-observe loop. See "Data flow" below.

### `cascade.cli`
Typer-based CLI with two commands: `ask` (run a goal) and `tools` (list
available tools).

## Data flow: one agent run

```
goal + workspace
       │
       ▼
   Agent.run(goal)
       │
       ▼
  build [system, user] messages
  fetch tools_schema from registry
       │
       ▼
  ┌─────────────────────────────────────┐
  │  for iteration in 1..max:           │
  │                                     │
  │    check cost limit  ─── exceeded?  ──→ early_stop("cost_limit")
  │           │                         │
  │           ▼                         │
  │    LLM.chat(messages, tools)        │
  │           │                         │
  │           ▼                         │
  │    trace.record_llm(...)            │
  │           │                         │
  │           ▼                         │
  │    tool_calls? ─── no ──→ trace.record_final(content)
  │           │                          return AgentResult(completed=True)
  │           │ yes                     │
  │           ▼                         │
  │    for each tool_call:              │
  │      execute tool                   │
  │      trace.record_tool(...) or record_tool_error(...)
  │      append result to messages      │
  │                                     │
  └─────────────────────────────────────┘
       │
       ▼
  iteration limit hit  →  early_stop("iteration_limit")
                          return AgentResult(completed=False)
```

## Failure modes and how they're handled

| Failure | Where caught | Behavior |
|---|---|---|
| LLM emits unknown tool name | `Agent._execute_tool_calls` | tool_error message into messages — LLM self-corrects next iteration |
| Tool args fail Pydantic validation | `Tool.run` → `ToolError` | tool_error event recorded, error message fed back to LLM |
| Tool emits malformed JSON args | `Agent._execute_tool_calls` | JSON parse error fed back, no crash |
| Tool tries to escape workspace | `safety.safe_resolve` → `ToolError` | controlled error, LLM can pick a valid path |
| Tool reads a giant file | `file_ops.ReadFileTool` | ToolError with explicit "specify a line range" message |
| Transient OpenAI error (5xx, rate limit) | `LLMClient.chat` | exponential backoff retry, up to 4 attempts |
| Permanent OpenAI error (4xx) | `LLMClient.chat` | fail fast, propagate |
| Tool output > prompt cap | `Agent._execute_tool_calls` | truncated with explicit `(truncated...)` suffix |
| Total cost exceeds budget | `Agent.run` loop start | early_stop("cost_limit") before next call |
| Loop never converges | `Agent.run` loop limit | early_stop("iteration_limit") |
| Unknown model name (pricing) | `pricing.cost_for` | logged once, cost recorded as 0 |

## Where this would extend in production

These are sketched for the path forward:

- **Streaming output** — replace non-streaming `chat()` with a streaming
  client; trace recording would need to accumulate deltas. See
  [ADR-0002](./docs/decisions/0002-cost-and-iteration-limits.md).
- **Model routing** — currently uses `primary_model` for every call. A
  router could send simple lookup steps to a cheap model and final
  synthesis to a stronger one.
- **Additional tools** — running tests, running formatters, applying
  patches. Each is a new `Tool` subclass with a Pydantic args schema.
- **Multi-turn conversational mode** — currently each `ask` is one
  isolated run. Carrying messages forward would enable follow-up
  questions without re-discovering the codebase.
- **Async tool execution** — independent tool calls in a single turn
  could run in parallel via `asyncio.gather()`.
- **Persistent execution traces** — write traces to S3/CloudWatch with
  per-user partitions for offline analysis.
