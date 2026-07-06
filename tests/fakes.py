"""Fake sandbox/LLM stand-ins so agent core logic is testable without Docker or a
live Anthropic API call."""
from __future__ import annotations

from dataclasses import dataclass, field

from agent.llm import LLMResponse, Usage
from agent.tools.base import ExecResult


class FakeSandbox:
    """In-memory filesystem + canned exec responses."""

    def __init__(
        self,
        files: dict[str, bytes] | None = None,
        diff_output: str = "diff --git a/x b/x\n+1\n",
        command_responses: dict[str, ExecResult] | None = None,
    ):
        self.files = dict(files or {})
        self.repo_path = "/testbed"
        self.diff_output = diff_output
        self.command_responses = command_responses or {}
        self.exec_calls: list[str] = []

    def exec(self, command: str, timeout: int | None = None) -> ExecResult:
        self.exec_calls.append(command)
        if command in self.command_responses:
            return self.command_responses[command]
        if "git diff" in command:
            return ExecResult(stdout=self.diff_output, stderr="", exit_code=0)
        return ExecResult(stdout="", stderr="", exit_code=0)

    def read_file_bytes(self, path: str) -> bytes:
        if path not in self.files:
            raise FileNotFoundError(path)
        return self.files[path]

    def write_file_bytes(self, path: str, content: bytes) -> None:
        self.files[path] = content


@dataclass
class FakeToolUseBlock:
    id: str
    name: str
    input: dict
    type: str = "tool_use"


@dataclass
class FakeTextBlock:
    text: str
    type: str = "text"


def make_response(content: list, cost_usd: float = 0.001, input_tokens: int = 100, output_tokens: int = 50) -> LLMResponse:
    stop_reason = "tool_use" if any(getattr(b, "type", None) == "tool_use" for b in content) else "end_turn"
    return LLMResponse(
        raw=None,
        usage=Usage(input_tokens=input_tokens, output_tokens=output_tokens),
        cost_usd=cost_usd,
        stop_reason=stop_reason,
        content=content,
    )


class FakeLLMClient:
    """Replays a fixed list of responses; repeats the last one if exhausted."""

    def __init__(self, responses: list[LLMResponse]):
        self._responses = responses
        self.call_count = 0
        self.cumulative_cost_usd = 0.0

    def call(self, system: str, messages: list, tools: list) -> LLMResponse:
        idx = min(self.call_count, len(self._responses) - 1)
        response = self._responses[idx]
        self.call_count += 1
        self.cumulative_cost_usd += response.cost_usd
        return response
