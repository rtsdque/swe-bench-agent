"""Arbitrary shell command execution inside the task's worker container.

This is the highest-risk tool from a safety-of-execution standpoint (arbitrary
command), but it's *not* a sandbox-escape risk here since the whole point is it runs
inside the per-task Docker container, not the host.
"""
from __future__ import annotations

from agent.tools.base import Tool, ToolResult


class BashTool(Tool):
    name = "bash"
    description = (
        "Run a shell command in the repo's container. Working directory is the repo "
        "root unless the command changes it. Use for anything read_file/edit_file/grep "
        "don't cover (e.g. running a script, checking file existence, git log)."
    )
    input_schema = {
        "type": "object",
        "properties": {
            "command": {"type": "string", "description": "Shell command to execute"},
            "timeout": {"type": "integer", "description": "Timeout in seconds (default set by sandbox config)"},
        },
        "required": ["command"],
    }

    def run(self, command: str, timeout: int | None = None) -> ToolResult:
        result = self.sandbox.exec(command, timeout=timeout)
        output = result.stdout
        if result.stderr:
            output += ("\n" if output else "") + result.stderr
        output += f"\n[exit code: {result.exit_code}]"
        return ToolResult(content=output, is_error=(result.exit_code != 0))
