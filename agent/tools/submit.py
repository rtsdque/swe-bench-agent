"""The explicit "I'm done" tool — the only clean stop condition for the loop.

We deliberately require a tool call to end the episode rather than inferring
completion from "the model stopped calling tools," which conflates genuine
completion with the model getting confused and narrating instead of acting (see
plan: stop-condition design). loop.py checks for this tool by name and, when called,
extracts the working tree's diff as the candidate patch and halts — it does not feed
the result back for another turn.
"""
from __future__ import annotations

from agent.tools.base import Tool, ToolResult


class SubmitTool(Tool):
    name = "submit"
    description = (
        "Call this when you believe the fix is complete and you're ready to submit "
        "your changes as the final patch. This ends the task — no further tool calls "
        "will be made after this. Only call it once you're confident in the fix."
    )
    input_schema = {
        "type": "object",
        "properties": {
            "summary": {"type": "string", "description": "Brief summary of the fix and why you believe it's correct"},
        },
        "required": ["summary"],
    }

    def run(self, summary: str = "") -> ToolResult:
        result = self.sandbox.exec("git diff --no-color")
        if result.exit_code != 0:
            return ToolResult(content=f"error: could not extract diff: {result.stderr.strip()}", is_error=True)
        patch = result.stdout
        if not patch.strip():
            return ToolResult(
                content="warning: submit called but `git diff` is empty — no changes were made to the working tree.",
                is_error=True,
            )
        return ToolResult(content=f"submitted. summary: {summary}\n\n--- patch ---\n{patch}")


def extract_patch(submit_result_text: str) -> str:
    """Pull just the diff out of a submit tool's result text. Used by callers
    (harness/run_task.py) after AgentLoop.run() returns with StopReason.SUBMITTED —
    loop.py itself stays agnostic to submit-specific formatting."""
    marker = "--- patch ---\n"
    idx = submit_result_text.find(marker)
    return submit_result_text[idx + len(marker):] if idx != -1 else submit_result_text
