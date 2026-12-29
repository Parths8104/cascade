# How a turn works

`Agent.run` holds the conversation for a single goal. `LLMClient.chat` maps a provider response to a normalized message, optional tool calls and usage. The original assistant message is preserved for the next provider request. Each tool response carries the original call ID.

## Control flow

A valid nonempty response with the stop finish reason ends the run. A tool request can contain several calls. The loop validates their IDs, decodes JSON objects and calls the registered Pydantic schema before executing each operation. A controlled failure returns an error observation. Transport failure, missing usage, invalid completion, unpriced configuration, excessive observed cost or exhausted iterations prevent a successful result.

## Evidence

The trace includes timer values, model name, token counts, tool arguments, output character counts, previews and the final response or stop reason. Deltas are candidate minus baseline. Compare runs on an identical repository revision and question, then score whether the cited path and line support the claim. Trace length alone says little about answer quality.

## Boundaries

The model sees four read-only tools. File size and response caps reduce prompt growth. A model can still request many files. Use an isolated copy containing only material that can be shared. The command helper remains a separate trusted-code extension.
