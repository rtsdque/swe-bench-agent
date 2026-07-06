from agent.tools.base import Tool, ToolRegistry, ToolResult, ExecResult, SandboxProtocol
from agent.tools.read_file import ReadFileTool
from agent.tools.edit_file import EditFileTool
from agent.tools.bash_tool import BashTool
from agent.tools.search import GrepTool, GlobTool
from agent.tools.run_tests import RunTestsTool
from agent.tools.submit import SubmitTool
from agent.tools.report_findings import ReportFindingsTool

__all__ = [
    "Tool", "ToolRegistry", "ToolResult", "ExecResult", "SandboxProtocol",
    "ReadFileTool", "EditFileTool", "BashTool", "GrepTool", "GlobTool",
    "RunTestsTool", "SubmitTool", "ReportFindingsTool",
    "build_main_loop_toolset", "build_localizer_toolset",
]


def build_main_loop_toolset(sandbox, read_file_max_tokens: int = 4000, submit_tool: Tool | None = None) -> ToolRegistry:
    """The full toolset available to the main edit/verify loop.

    `submit_tool` defaults to the plain SubmitTool; pass a
    `agent.scaffolding.verifier.VerifyingSubmitTool(sandbox)` instead to enable the
    self-verification ablation lever without this module needing to import
    agent.scaffolding (which would create a circular import).
    """
    return ToolRegistry([
        ReadFileTool(sandbox, max_tokens=read_file_max_tokens),
        EditFileTool(sandbox),
        BashTool(sandbox),
        GrepTool(sandbox),
        GlobTool(sandbox),
        RunTestsTool(sandbox),
        submit_tool or SubmitTool(sandbox),
    ])


def build_localizer_toolset(sandbox, read_file_max_tokens: int = 4000) -> ToolRegistry:
    """Read-only subset for the localization step — no edits, no submit."""
    return ToolRegistry([
        ReadFileTool(sandbox, max_tokens=read_file_max_tokens),
        GrepTool(sandbox),
        GlobTool(sandbox),
        ReportFindingsTool(sandbox),
    ])
