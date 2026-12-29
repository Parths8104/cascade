"""Exercise the real tools and trace format with scripted model responses."""

import json
from pathlib import Path

from cascade.agent import Agent
from cascade.llm.client import LLMResponse, ToolCall


class Scripted:
    def chat(self, model, messages, tools):
        if messages[-1]["role"] != "tool":
            args = json.dumps({"query": "def login(", "pattern": "**/*.py"})
            return LLMResponse(
                "",
                [ToolCall("lookup", "search_code", args)],
                "tool_calls",
                model,
                50,
                10,
                {
                    "role": "assistant",
                    "tool_calls": [
                        {
                            "type": "function",
                            "id": "lookup",
                            "function": {"name": "search_code", "arguments": args},
                        }
                    ],
                },
            )
        result = messages[-1]
        if result["tool_call_id"] != "lookup" or "def login(" not in result["content"]:
            raise ValueError("Expected a login definition")
        return LLMResponse(
            "Found " + result["content"], [], "stop", model, 90, 15, {"role": "assistant"}
        )


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    result = Agent(workspace=root / "examples/sample_repo", llm=Scripted()).run("Find login")
    print("Offline replay. Token counts are fixture values.")
    print(result.answer)
    if not result.completed:
        raise SystemExit(1)
    result.trace.save(Path("traces/offline.json"))
