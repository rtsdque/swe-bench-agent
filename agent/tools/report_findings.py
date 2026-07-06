"""The localizer's stop tool — same role as `submit` for the main loop, but reports a
ranked file list + rationale instead of a diff. Kept as its own tool (not repurposing
`submit`) since the two produce structurally different output.
"""
from __future__ import annotations

import json

from agent.tools.base import Tool, ToolResult


class ReportFindingsTool(Tool):
    name = "report_findings"
    description = (
        "Call this once you've identified which files are most likely relevant to "
        "the issue. Ends the localization step — no further exploration happens "
        "after this."
    )
    input_schema = {
        "type": "object",
        "properties": {
            "files": {
                "type": "array",
                "description": "Ranked list, most relevant first",
                "items": {
                    "type": "object",
                    "properties": {
                        "path": {"type": "string"},
                        "reason": {"type": "string", "description": "Why this file is likely relevant"},
                    },
                    "required": ["path", "reason"],
                },
            },
        },
        "required": ["files"],
    }

    def run(self, files: list) -> ToolResult:
        if not files:
            return ToolResult(content="error: files list is empty — identify at least one candidate file", is_error=True)
        return ToolResult(content=json.dumps({"files": files}))
