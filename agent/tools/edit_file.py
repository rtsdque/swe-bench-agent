"""String-replace edit with uniqueness validation.

Mirrors the "old_string must match exactly once" contract used by Claude Code's own
Edit tool: refusing an ambiguous match forces the model to include enough
surrounding context to pin down the edit, rather than us guessing which occurrence
it meant. Reads/writes go through the sandbox's byte-level file transfer, not a
shelled-out command, so file content never touches shell parsing.
"""
from __future__ import annotations

from agent.tools.base import Tool, ToolResult


class EditFileTool(Tool):
    name = "edit_file"
    description = (
        "Replace an exact string in a file with a new string. `old_string` must "
        "appear exactly once in the file (include enough surrounding lines to make "
        "it unique) unless replace_all is set. Fails without writing if old_string "
        "isn't found or isn't unique."
    )
    input_schema = {
        "type": "object",
        "properties": {
            "path": {"type": "string", "description": "Repo-relative or absolute path to the file"},
            "old_string": {"type": "string", "description": "Exact text to replace (must be unique in the file unless replace_all)"},
            "new_string": {"type": "string", "description": "Text to replace it with"},
            "replace_all": {"type": "boolean", "description": "Replace every occurrence instead of requiring uniqueness (default false)"},
        },
        "required": ["path", "old_string", "new_string"],
    }

    def run(self, path: str, old_string: str, new_string: str, replace_all: bool = False) -> ToolResult:
        if old_string == new_string:
            return ToolResult(content="error: old_string and new_string are identical, nothing to do", is_error=True)

        try:
            raw = self.sandbox.read_file_bytes(path)
        except FileNotFoundError:
            return ToolResult(content=f"error: {path} does not exist", is_error=True)
        except IsADirectoryError:
            return ToolResult(content=f"error: {path} is a directory", is_error=True)
        except OSError as e:
            return ToolResult(content=f"error: could not read {path}: {e}", is_error=True)

        text = raw.decode("utf-8", errors="replace")
        count = text.count(old_string)

        if count == 0:
            return ToolResult(
                content=f"error: old_string not found in {path}. Re-read the file to confirm the exact text.",
                is_error=True,
            )
        if count > 1 and not replace_all:
            return ToolResult(
                content=(
                    f"error: old_string appears {count} times in {path}, not unique. "
                    "Include more surrounding context to make it match exactly one location, "
                    "or pass replace_all=true if you intend to replace every occurrence."
                ),
                is_error=True,
            )

        new_text = text.replace(old_string, new_string) if replace_all else text.replace(old_string, new_string, 1)
        self.sandbox.write_file_bytes(path, new_text.encode("utf-8"))

        replaced = count if replace_all else 1
        return ToolResult(content=f"ok: replaced {replaced} occurrence(s) in {path}")
