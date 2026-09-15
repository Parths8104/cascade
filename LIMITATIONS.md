# Limitations

Cascade is a working tool-calling agent, not a finished product. This
document is a plain list of what it deliberately doesn't do (yet, or
by design), so you know what you're getting before you point it at
something serious.

## What Cascade doesn't do

### 1. It can't modify anything

The default toolset is read-only: `list_files`, `read_file`,
`search_code`, `count_lines`. There is no `write_file`, no
`apply_patch`, no `edit`. The `run_command` tool exists and *can*
execute arbitrary allowlisted commands, but the default allowlist
(`ls`, `cat`, `pytest`, `python`, `grep`, etc.) doesn't include
anything that writes to the workspace.

If you want Cascade to make changes, you'll need to add a mutating
tool yourself. When you do, expect to think hard about undo, dry-run
mode, and diff previews before letting an LLM ship the change.

### 2. It has no memory between runs

Every `cascade ask` invocation starts fresh. There is no conversation
history, no persistent scratchpad, no learning from past sessions.
If you ask the same question twice, the agent re-derives the answer
from scratch — including re-listing files it already read last time.

Adding multi-turn conversational mode (`cascade chat` instead of
`ask`) is on the backlog. Persistence beyond that (learning what a
repo looks like across sessions) is a bigger project.

### 3. It can't access the network

Every tool operates on the local filesystem. There is no `fetch_url`
tool, no HTTP client, no ability to look at external docs or APIs.
If the answer requires knowledge outside the workspace, the agent
can only rely on what's baked into the LLM's training data.

### 4. It doesn't stream

The current implementation waits for each LLM response to complete
before parsing it. You see nothing until the full response arrives.
For fast questions with few tool calls this is fine; for long-running
goals it's a UX problem. Streaming was deliberately deferred — it
complicates trace recording and tool-call reassembly enough that
v1 uses request/response only.

### 5. Tool calls within a turn run sequentially

If the LLM emits three tool calls in one turn, they execute one at a
time. Independent calls (e.g. reading three unrelated files) could
run in parallel via `asyncio.gather`, but the current implementation
doesn't do that. Not a correctness issue; a latency one.

### 6. There's only one model

`Agent.run` uses `settings.primary_model` for every call. There's no
router that sends simple tool-driven steps to a cheap model and final
synthesis to a strong one. Cost-aware routing is on the backlog under
"model router."

### 7. Cascade is single-tenant, single-process

There's no multi-user isolation, no per-user rate limiting, no
persistent state that would need to be sharded. The agent lives
inside a single Python process. Running Cascade as a service for
multiple users would require adding auth, workspace isolation per
user, and per-user cost accounting.

### 8. The cost estimates are best-effort

Costs come from a small pricing table in `cascade/llm/pricing.py`.
If OpenAI changes prices, the table lags until someone updates it.
If a model isn't in the table, cost is reported as $0 with a warning.
Treat the numbers as ballpark, not billing-grade.

### 9. It won't help with tasks that don't fit the tool set

Cascade is designed for code-repo exploration. Ask it about the
weather, current events, or anything requiring capabilities its
tools don't cover, and it will (correctly) tell you it can't help.
This is a scoping decision, not a bug.

## What Cascade DOES do well

To keep this honest, the flip side:

- Read-and-reason about code repositories: mapping a codebase,
  finding definitions, explaining flow across files, summarizing
  what a module does.
- Running tests and reporting results back with reasoning about
  failures (via `run_command`).
- Producing structured execution traces you can inspect later
  (`--save-trace`) so you understand *why* it did what it did.
- Failing loudly and recoverably — bad paths, invalid args, missing
  files, and timeouts all surface as structured errors the agent can
  self-correct from.

## When you shouldn't use Cascade

- **Anything that requires writes you can't easily undo.** No write
  tools ship by default; if you add them, add undo first.
- **Anything time-sensitive that streaming would help with.** For a
  60-second reasoning trace, watching a wall of nothing until the
  final answer is not fun.
- **Anything that needs freshness from outside the repo.** The tools
  are local; the LLM's knowledge cutoff applies to anything else.
- **Anything security-sensitive with untrusted inputs.** Prompt
  injection through file contents is a real risk — a malicious file
  in the workspace could instruct the LLM to misbehave. The safety
  rails limit blast radius but don't eliminate it.

## Reporting a limitation I missed

If you hit a wall using Cascade and it's not documented here, open an
issue on the repo. "This is a limitation, not a bug" is a legitimate
issue type — the goal of this doc is to be honest about scope, and
that only works if it stays accurate.
