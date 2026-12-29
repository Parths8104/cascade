# Cascade

Cascade answers questions about a local codebase. A model requests file operations, the agent validates the arguments, and the tool results become input to the next turn. You can inspect the sequence in a JSON trace.

## Run a local example

Use Python 3.12 from the repository root. On Windows PowerShell the activation command is `.\.venv\Scripts\Activate.ps1`.

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev]"
cascade tools
python scripts/local_demo.py
python scripts/trace_viewer.py traces/offline.json
cascade compare traces/offline.json traces/offline.json
python -m pytest -q
```

The replay uses two scripted model responses. The actual search tool finds `auth.py:32` in the sample project. The trace records a request, a tool result, a second request and a final answer. Comparing a trace to itself gives six zero deltas. Token counts are illustrative.

## Ask a live question

Copy `.env.example` to `.env` and set `OPENAI_API_KEY`. Use a model available to your account with rates in `src/cascade/llm/pricing.py`. Confirm those rates before interpreting costs.

```bash
cascade ask "Where is login defined and when does a session expire?" -w examples/sample_repo --show-trace --save-trace
```

The CLI prints the path to a timestamped JSON trace. Compare two saved files with `cascade compare BASELINE.json CANDIDATE.json`. A positive token or time delta means the candidate used more. Check answer quality separately.

## What happens during a run

- `src/cascade/agent.py` appends the assistant tool request before the matching tool responses. Malformed JSON, schema errors and unknown tools become observations the model can correct.
- `src/cascade/tools` exposes `list_files`, `read_file`, `search_code` and `count_lines`. Command execution is excluded from the default registry.
- `src/cascade/trace.py` records tool output previews, elapsed time, usage and the terminal event. The clock stops when the run finishes.
- The default loop allows 15 turns. It checks estimated spend after each response and stops before further tool work if the threshold has been reached. A single billable request can overshoot the threshold.

## Before sharing a trace

Use a disposable, trusted copy of a repository with secrets removed. File excerpts go to the hosted model. Traces can contain goals, paths, model responses, tool arguments and source snippets. Keep them private until reviewed.

Run `ruff check src tests scripts` and `mypy src`. Tests exercise malformed calls, file boundaries, stop reasons and trace comparison with scripted responses.

[Design](ARCHITECTURE.md) · [Limitations](LIMITATIONS.md) · [MIT license](LICENSE)
