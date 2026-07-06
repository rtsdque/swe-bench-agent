"""Tool interface + registry.

Every tool executes against a `Sandbox` (see sandbox/manager.py's protocol below) so
tools never touch the host filesystem directly — everything happens via `docker exec`
in the task's worker container.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, Protocol


class SandboxProtocol(Protocol):
    """What a tool needs from the sandbox. Defined here (not in sandbox/) so tools
    stay importable/testable without a real Docker dependency — tests can pass a fake.

    File content (read_file_bytes/write_file_bytes) is transferred via Docker's
    tar-based put_archive/get_archive API rather than shell-interpolated into an
    `exec` command — that keeps model-generated file content (which edit_file writes
    back verbatim) out of shell parsing entirely, avoiding command injection.
    """

    repo_path: str  # e.g. "/testbed" — where the task's repo checkout lives in-container

    def exec(self, command: str, timeout: int | None = None) -> "ExecResult": ...

    def read_file_bytes(self, path: str) -> bytes: ...

    def write_file_bytes(self, path: str, content: bytes) -> None: ...


@dataclass
class ExecResult:
    stdout: str
    stderr: str
    exit_code: int


@dataclass
class ToolResult:
    """What a tool call returns to the loop. `is_error` lets the loop distinguish a
    legitimate error (fed back to the model as a tool_result with is_error=True) from
    a fatal harness failure."""

    content: str
    is_error: bool = False


class Tool(ABC):
    name: str
    description: str
    input_schema: dict[str, Any]

    def __init__(self, sandbox: SandboxProtocol):
        self.sandbox = sandbox

    @abstractmethod
    def run(self, **kwargs) -> ToolResult: ...

    def to_api_schema(self) -> dict:
        return {
            "name": self.name,
            "description": self.description,
            "input_schema": self.input_schema,
        }


class ToolRegistry:
    def __init__(self, tools: list[Tool]):
        self._tools = {t.name: t for t in tools}

    def api_schemas(self) -> list[dict]:
        return [t.to_api_schema() for t in self._tools.values()]

    def get(self, name: str) -> Tool | None:
        return self._tools.get(name)

    def names(self) -> list[str]:
        return list(self._tools.keys())
