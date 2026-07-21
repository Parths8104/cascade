# Cascade

> An observable, cost-aware tool-calling agent for navigating code repositories.

![Python](https://img.shields.io/badge/python-3.10%2B-blue)
![License](https://img.shields.io/badge/license-MIT-green)
![Tests](https://img.shields.io/badge/tests-passing-brightgreen)

## Architecture at a glance

```mermaid
flowchart TB
    U[User Goal<br/>e.g. how does auth work?] --> CLI[Typer CLI]
    CLI --> A[Agent Loop]

    subgraph AgentLoop["🔁 Think · Act · Observe"]
        A --> B{cost < budget?<br/>iter < max?}
        B -- yes --> C[LLM Chat Call<br/>with tools schema]
        C --> D{tool calls?}
        D -- no --> E[Final Answer]
        D -- yes --> F[Execute each tool]
        F --> G[Append results<br/>to messages]
        G --> B
        B -- no --> H[Early Stop<br/>cost_limit / iter_limit]
    end

    F --> T1[list_files]
    F --> T2[read_file]
    F --> T3[search_code]

    subgraph Safety["🛡️ Safety Layer"]
        T1 --> S[safe_resolve<br/>workspace sandboxing]
        T2 --> S
        T3 --> S
        S --> WS[(Workspace<br/>files only)]
    end

    subgraph Observability["📊 Observability"]
        C -.records.-> TR[Execution Trace]
        F -.records.-> TR
        H -.records.-> TR
        E -.records.-> TR
        TR --> RPT[JSON report<br/>tokens · cost · latency]
    end

    style U fill:#e1f5ff,stroke:#333,color:#000
    style E fill:#d4edda,stroke:#333,color:#000
    style H fill:#f8d7da,stroke:#333,color:#000
    style WS fill:#fff3cd,stroke:#333,color:#000
```

## How the agent loop reasons

```mermaid
sequenceDiagram
    autonumber
    participant U as User
    participant A as Agent
    participant L as OpenAI LLM
    participant T as Tools
    participant TR as Trace

    U->>A: "How does auth work in this repo?"
    A->>L: chat(system + goal, tools=[list, read, search])
    L-->>A: tool_call: list_files(**/*.py)
    A->>T: execute list_files
    T-->>A: [auth.py, db.py, ...]
    A->>TR: record tool_call

    A->>L: chat(previous + tool result)
    L-->>A: tool_call: search_code("def login")
    A->>T: execute search_code
    T-->>A: auth.py:30: def login(...)
    A->>TR: record tool_call

    A->>L: chat(previous + tool result)
    L-->>A: tool_call: read_file(auth.py, lines 25-50)
    A->>T: execute read_file
    T-->>A: (file contents)
    A->>TR: record tool_call

    A->>L: chat(previous + tool result)
    L-->>A: final answer with citations
    A->>TR: record final
    A-->>U: Answer + full trace
```

## Three safety rails

Every agent goal runs inside three independent hard limits. Any one of them can stop the loop before it burns budget or spirals into a runaway. Full rationale in [ADR-0002](./docs/decisions/0002-cost-and-iteration-limits.md).

| Rail | Default | What it catches |
|---|:---:|---|
| **Max iterations** | 15 | Agent stuck in a think-act-think loop |
| **Max cost (USD)** | $1.00 | Runaway spend on any single goal |
| **Max tool output** | 8000 chars | One giant file blowing the context window |

## Why typed tools?

Every tool declares a Pydantic model for its arguments. The OpenAI function-calling schema is generated from that model — one source of truth for both validation and the LLM-facing schema, so they can never drift. Full rationale in [ADR-0001](./docs/decisions/0001-tool-interface.md).

```
┌─────────────────┐   generates    ┌──────────────────┐
│  Pydantic Model │ ─────────────▶ │  OpenAI Schema   │
│                 │                │                  │
│  path: str      │                │  "parameters":   │
│  start_line: int│                │    { path, ... } │
└─────────────────┘                └──────────────────┘
        │
        │ validates
        ▼
┌─────────────────┐
│  Tool.run(args) │
│  → dispatches   │
│    to _execute  │
└─────────────────┘
```

Cascade is a code-aware AI agent: give it a goal like *"how does authentication work in this repo?"* and it uses tools to list files, search for symbols, and read code until it can answer concretely. Every step is traced, every dollar is tracked, and every tool call is sandboxed inside the workspace you point it at.

The system is built around four ideas most agent demos skip:

1. **Tools are typed.** Every tool declares a Pydantic args model. The OpenAI tool schema is generated from that model — there is exactly one source of truth, so the validator and the schema can't drift. ([ADR-0001](./docs/decisions/0001-tool-interface.md))
2. **The loop has safety rails.** Three independent limits — max iterations, max cost in USD, max tool-output size — bound the worst case. No single buggy goal can burn $50 of API credit. ([ADR-0002](./docs/decisions/0002-cost-and-iteration-limits.md))
3. **Failures are recoverable, not fatal.** When a tool errors (bad path, malformed args, file too big), the error message is fed back to the LLM and the loop continues. The agent self-corrects rather than crashing.
4. **Everything is traced.** Every LLM call, tool call, error, and decision is appended to a structured trace with tokens, cost, and latency. Traces serialize to JSON for offline debugging — essential for working with non-deterministic agents.

## What's in here

```
cascade/
├── src/cascade/
│   ├── agent.py             the think-act-observe loop
│   ├── prompts.py           agent system prompt
│   ├── config.py            env-driven Pydantic settings
│   ├── logging_config.py    structlog setup
│   ├── tools/
│   │   ├── base.py          Tool[ArgsT] interface · ToolRegistry · ToolError
│   │   ├── safety.py        path sandboxing (safe_resolve)
│   │   └── file_ops.py      list_files · read_file · search_code
│   ├── llm/
│   │   ├── client.py        OpenAI client wrapper with bounded retries
│   │   └── pricing.py       per-model token pricing for cost tracking
│   ├── trace.py             execution trace + JSON serialization
│   └── cli.py               Typer CLI (`cascade ask`, `cascade tools`)
├── examples/sample_repo/    tiny demo repo to point Cascade at
├── tests/                   pytest unit tests (mocked LLM)
├── docs/decisions/          ADRs
├── scripts/
│   ├── demo.sh              end-to-end demo runner
│   └── trace_viewer.py      pretty-print saved trace JSON
└── Dockerfile               containerized CLI
```

## Quick start

### 1. Install

```bash
git clone https://github.com/Parths8104/cascade.git
cd cascade
python -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
```

### 2. Configure

```bash
cp .env.example .env
# Edit .env and set OPENAI_API_KEY=sk-...
```

### 3. Ask a question about a codebase

```bash
cascade ask "How does authentication work in this codebase?" \
  --workspace examples/sample_repo \
  --show-trace
```

Expected output (roughly):

```
╭──── cascade ────────────────────────────────────────╮
│ Goal: How does authentication work in this codebase?│
│ Workspace: examples/sample_repo                     │
│ Max iterations: 15 · Max cost: $1.00                │
╰─────────────────────────────────────────────────────╯

╭──── Answer (final) ─────────────────────────────────╮
│ Authentication uses a session-token model:          │
│                                                     │
│ 1. `login(user_id, password, expected_hash, salt)`  │
│    at auth.py:30 hashes the password with the salt  │
│    (auth.py:25) and compares against expected_hash. │
│                                                     │
│ 2. On success, a 32-char URL-safe token is          │
│    generated (auth.py:38) and stored in the         │
│    in-memory `_sessions` dict with a 24-hour        │
│    expiry (auth.py:39).                             │
│                                                     │
│ 3. `get_session(token)` (auth.py:46) returns the    │
│    session or None if missing/expired.              │
│                                                     │
│ Note: passwords use plain SHA-256 — auth.py:24      │
│ explicitly comments that real apps should use       │
│ bcrypt or argon2.                                   │
╰─────────────────────────────────────────────────────╯

       Execution Summary
  ─────────────────────────────────
              events  6
          iterations  3
   total_prompt_tokens  4127
 total_completion_tok.  342
       total_cost_usd  0.000824
       wall_clock_sec  4.21
```

### 4. List available tools

```bash
cascade tools
```

### 5. Save and inspect a trace

```bash
cascade ask "Where are database connections managed?" -w examples/sample_repo --save-trace
python scripts/trace_viewer.py traces/trace-*.json
```

## Running with Docker

```bash
docker build -t cascade .
docker run --rm -v "$(pwd)/examples/sample_repo:/workspace" \
  --env-file .env cascade \
  ask "How does auth work?" --workspace /workspace
```

## Running the tests

```bash
pytest tests/ -v
```

Tests use mocked LLM responses, so no API credit is consumed. Unit tests cover:

- Path sandboxing (parent traversal, absolute paths, symlink resolution)
- Tool execution (validation errors, missing files, encoding errors)
- Trace recording (token accumulation, cost calculation, JSON serialization)
- The agent loop (text-only response, tool calls, unknown tool, invalid JSON args, iteration limit, recovery from tool errors)

CI runs the test suite on Python 3.10, 3.11, and 3.12 ([workflow](./.github/workflows/ci.yml)).

## Architecture

See [ARCHITECTURE.md](./ARCHITECTURE.md) for the full diagram, the data flow through the agent loop, and how each failure mode is handled.

Key design decisions are recorded as ADRs:
- [ADR-0001 — Pydantic-schema tool interface](./docs/decisions/0001-tool-interface.md)
- [ADR-0002 — Three safety rails for the agent loop](./docs/decisions/0002-cost-and-iteration-limits.md)

## What's deliberately not in v1

These are sketched in [ARCHITECTURE.md](./ARCHITECTURE.md) for the path forward:

- **Streaming output** — non-streaming keeps trace recording simple; streaming would require deltas accumulation.
- **Cost-aware model routing** — currently uses one model for all calls. A router could send simple lookup steps to a cheap model and final synthesis to a stronger one.
- **More tools** — running tests, applying patches, calling external APIs.
- **Multi-turn conversational mode** — each `cascade ask` is currently one isolated run.
- **Async parallel tool execution** — independent tool calls in a single turn could run concurrently.

## License

MIT — see [LICENSE](./LICENSE).

## Author

Built by [Parth Sojitra](https://github.com/Parths8104). Reach me at psojitraswe@gmail.com or via [LinkedIn](https://www.linkedin.com/in/parth-sojitra-84098427b/).
