"""Read-only search tools: grep (content) and glob (filename patterns).

Both shell out via sandbox.exec with shlex.quote around every interpolated argument.
This is safe because these arguments are search parameters chosen by the model, not
file content being written back — unlike edit_file, there's no reason to route these
through byte-level transfer.
"""
from __future__ import annotations

import shlex

from agent.tools.base import Tool, ToolResult

MAX_RESULT_LINES = 200


class GrepTool(Tool):
    name = "grep"
    description = (
        "Search file contents for a regex pattern. Returns up to "
        f"{MAX_RESULT_LINES} matching lines as 'path:line:content'."
    )
    input_schema = {
        "type": "object",
        "properties": {
            "pattern": {"type": "string", "description": "Extended regex pattern to search for"},
            "path": {"type": "string", "description": "Directory or file to search (default repo root)"},
            "file_glob": {"type": "string", "description": "Restrict to files matching this glob, e.g. '*.py' (default: all files)"},
        },
        "required": ["pattern"],
    }

    def run(self, pattern: str, path: str = ".", file_glob: str = "*") -> ToolResult:
        cmd = (
            f"grep -rnI -E --include={shlex.quote(file_glob)} "
            f"-e {shlex.quote(pattern)} {shlex.quote(path)} 2>/dev/null | head -n {MAX_RESULT_LINES}"
        )
        result = self.sandbox.exec(cmd)
        if not result.stdout.strip():
            return ToolResult(content="no matches")
        lines = result.stdout.rstrip("\n").split("\n")
        footer = f"\n[showing first {MAX_RESULT_LINES} matches, narrow your pattern/path for more]" if len(lines) >= MAX_RESULT_LINES else ""
        return ToolResult(content=result.stdout.rstrip("\n") + footer)


class GlobTool(Tool):
    name = "glob"
    description = (
        "Find files by name pattern (e.g. '*.py', 'test_*.py'). Searches recursively "
        f"under `path`. Returns up to {MAX_RESULT_LINES} paths."
    )
    input_schema = {
        "type": "object",
        "properties": {
            "pattern": {"type": "string", "description": "Filename glob, e.g. '*.py' or 'test_*.py'"},
            "path": {"type": "string", "description": "Directory to search under (default repo root)"},
        },
        "required": ["pattern"],
    }

    def run(self, pattern: str, path: str = ".") -> ToolResult:
        cmd = (
            f"find {shlex.quote(path)} -type f -name {shlex.quote(pattern)} 2>/dev/null "
            f"| sort | head -n {MAX_RESULT_LINES}"
        )
        result = self.sandbox.exec(cmd)
        if not result.stdout.strip():
            return ToolResult(content="no matches")
        lines = result.stdout.rstrip("\n").split("\n")
        footer = f"\n[showing first {MAX_RESULT_LINES} matches, narrow pattern/path for more]" if len(lines) >= MAX_RESULT_LINES else ""
        return ToolResult(content=result.stdout.rstrip("\n") + footer)
