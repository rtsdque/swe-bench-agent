"""Paginated file read. Never silently truncates: always tells the model exactly how
many lines it isn't seeing and how to ask for the rest, so a truncated first read
can't quietly cause a later edit_file mismatch (see plan: "context loss from truncation").

Reads bytes via the sandbox's tar-based file transfer (not a shelled-out `cat`), so
binary/weird-encoding files fail cleanly instead of getting mangled by shell capture.
"""
from __future__ import annotations

from agent.tools.base import Tool, ToolResult

DEFAULT_LIMIT = 2000
MAX_LINE_CHARS = 2000
# Rough chars-per-token proxy (~4) used only as a cheap safety net on top of the
# line-count cap above; exact accounting happens via LLMClient.count_tokens upstream.
CHARS_PER_TOKEN_ESTIMATE = 4


class ReadFileTool(Tool):
    name = "read_file"
    description = (
        "Read a file from the repo, with line numbers. Supports pagination via "
        "offset/limit for files longer than the default window. If the output says "
        "it was truncated, re-call with offset set past the last line you saw."
    )
    input_schema = {
        "type": "object",
        "properties": {
            "path": {"type": "string", "description": "Repo-relative or absolute path to the file"},
            "offset": {"type": "integer", "description": "1-indexed line number to start reading from (default 1)"},
            "limit": {"type": "integer", "description": f"Max lines to return (default {DEFAULT_LIMIT})"},
        },
        "required": ["path"],
    }

    def __init__(self, sandbox, max_tokens: int = 4000):
        super().__init__(sandbox)
        self.max_tokens = max_tokens

    def run(self, path: str, offset: int | None = None, limit: int | None = None) -> ToolResult:
        offset = max(1, offset or 1)
        limit = min(limit or DEFAULT_LIMIT, DEFAULT_LIMIT)

        try:
            raw = self.sandbox.read_file_bytes(path)
        except FileNotFoundError:
            return ToolResult(content=f"error: {path} does not exist", is_error=True)
        except IsADirectoryError:
            return ToolResult(content=f"error: {path} is a directory", is_error=True)
        except OSError as e:
            return ToolResult(content=f"error: could not read {path}: {e}", is_error=True)

        text = raw.decode("utf-8", errors="replace")
        lines = text.split("\n")
        # split() on a trailing-newline file adds one spurious empty element; drop it
        # so "total_lines" matches what `wc -l` / most editors would report.
        if lines and lines[-1] == "" and text.endswith("\n"):
            lines = lines[:-1]
        total_lines = len(lines)

        if offset > total_lines and total_lines > 0:
            return ToolResult(
                content=f"error: offset {offset} is past end of file ({total_lines} lines total)",
                is_error=True,
            )

        end = offset + limit - 1
        selected = lines[offset - 1:end]

        rendered = []
        char_budget = self.max_tokens * CHARS_PER_TOKEN_ESTIMATE
        chars_used = 0
        chars_truncated = False
        last_line_shown = offset - 1
        for i, line in enumerate(selected):
            line_no = offset + i
            if len(line) > MAX_LINE_CHARS:
                line = line[:MAX_LINE_CHARS] + "...<line truncated>"
            rendered_line = f"{line_no:6d}\t{line}"
            if chars_used + len(rendered_line) + 1 > char_budget and rendered:
                chars_truncated = True
                break
            rendered.append(rendered_line)
            chars_used += len(rendered_line) + 1
            last_line_shown = line_no

        footer = ""
        if chars_truncated:
            footer = (
                f"\n[truncated: output exceeded ~{self.max_tokens} tokens after line {last_line_shown} "
                f"of {total_lines}; re-call read_file(path={path!r}, offset={last_line_shown + 1}) to continue]"
            )
        elif end < total_lines:
            footer = (
                f"\n[{total_lines - end} more lines in file; "
                f"re-call read_file(path={path!r}, offset={end + 1}) to continue]"
            )

        header = f"{path} (lines {offset}-{min(end, total_lines, last_line_shown)} of {total_lines})\n"
        return ToolResult(content=header + "\n".join(rendered) + footer)
