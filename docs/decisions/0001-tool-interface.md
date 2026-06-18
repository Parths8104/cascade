# ADR-0001: Pydantic-Schema Tool Interface

**Status:** accepted
**Date:** 2026-06-01

## Context

OpenAI's tool-calling API requires each tool to declare a JSON schema
describing its arguments. The model emits a JSON string of arguments,
and the application must:

1. Parse the JSON.
2. Validate it against the schema.
3. Execute the tool.
4. Return a string result.

The question is how to structure this in code so that adding a new tool
is one file, not a sprawl of validation logic scattered across the
codebase.

## Decision

Define an abstract `Tool[ArgsT]` base class where each tool declares:

- `name: str` — the function name as seen by the LLM
- `description: str` — what the LLM reads to decide when to use it
- `args_model: type[BaseModel]` — a Pydantic model for the args
- `_execute(args)` — the implementation

A `run(raw_args: dict)` method on the base class validates the raw
arguments through `args_model.model_validate()` and dispatches to
`_execute()`. Pydantic's `.model_json_schema()` is used to generate the
OpenAI schema, so the schema and the validator are always in sync —
they're the same object.

## Considered alternatives

### 1. Hand-written JSON schemas + manual dict validation

**Rejected.** Two sources of truth (schema vs validator) drift the
moment you add a constraint. Pydantic gives both for free from one
class definition.

### 2. `@tool` decorator on free functions, inferring schema from type hints

**Rejected for now.** Decorator-based tool registration is clean for
simple tools, but breaks down when:
- Tools need shared state (the workspace path, in our case)
- Tool initialization has dependencies (e.g. an HTTP client)
- You want to mock a tool for tests

Classes solve all of these naturally. The trade-off is more lines per
tool, but the abstraction is more honest.

### 3. Use a framework like LangChain Tools

**Rejected.** Adds a heavy dependency and pulls in opinions about
agent orchestration that we don't share (e.g. LangChain agents'
deprecated ReAct text-parsing approach is worse than native OpenAI tool
calling). The hand-rolled interface here is ~100 lines and depends only
on Pydantic + OpenAI.

## Consequences

**Positive:**
- Adding a new tool is one file: subclass `Tool`, define an args model,
  implement `_execute`. Schema generation, validation, error handling,
  and OpenAI schema export are all automatic.
- All validation errors funnel through `ToolError`, which the agent
  loop catches and feeds back to the LLM. No tool failure crashes the
  loop.
- Strict typing throughout — `Tool[ArgsT]` is generic, so the IDE
  knows `args` inside `_execute()` is the specific model type, not
  `BaseModel`.

**Negative:**
- Slightly verbose for tools with no arguments — you still have to
  declare an empty `BaseModel` subclass. Acceptable cost for the
  uniformity gain.
- Pydantic's JSON schema output occasionally needs tweaking for
  OpenAI's exact preferred format (e.g. `additionalProperties`).
  We accept the small risk and adjust per-tool if needed.
