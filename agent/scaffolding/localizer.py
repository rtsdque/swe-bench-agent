"""Localization step: a mini read-only agentic loop (grep/glob/read_file only) that
explores the repo and returns a ranked candidate file list before the main loop
touches anything. Reuses AgentLoop with stop_tool_name="report_findings" instead of
duplicating the whole stop-condition state machine for a second loop.

This is the first ablation lever (scaffolding.use_localizer in configs/model.yaml):
when disabled, the main loop gets no pre-identified files and must localize inline
via its own grep/glob calls.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from agent.context import ContextManager
from agent.loop import AgentLoop, LoopConfig, StopReason
from agent.tools import build_localizer_toolset

_PROMPT_PATH = Path(__file__).resolve().parent.parent / "prompts" / "localizer_prompt.md"
_SYSTEM_PROMPT = (
    "You are localizing a bug in a codebase checked out at /testbed. "
    "You only have read-only tools and cannot make edits."
)


@dataclass
class LocalizerResult:
    files: list[dict] = field(default_factory=list)
    stop_reason: StopReason | None = None
    cost_usd: float = 0.0

    def as_context_block(self) -> str:
        if not self.files:
            return ""
        lines = ["Candidate files identified during localization (most relevant first):"]
        for f in self.files:
            lines.append(f"- {f.get('path')}: {f.get('reason', '')}")
        return "\n".join(lines)


def localize(llm, sandbox, problem_statement: str, max_iterations: int = 15, trajectory=None) -> LocalizerResult:
    template = _PROMPT_PATH.read_text(encoding="utf-8")
    prompt = template.format(problem_statement=problem_statement)

    tools = build_localizer_toolset(sandbox)
    context_mgr = ContextManager()
    config = LoopConfig(max_iterations=max_iterations, stop_tool_name="report_findings")
    loop = AgentLoop(llm=llm, tools=tools, context_mgr=context_mgr, config=config, trajectory=trajectory)

    result = loop.run(system_prompt=_SYSTEM_PROMPT, initial_user_content=prompt)

    files: list[dict] = []
    if result.stop_reason == StopReason.SUBMITTED and result.result:
        try:
            files = json.loads(result.result).get("files", [])
        except json.JSONDecodeError:
            files = []

    return LocalizerResult(files=files, stop_reason=result.stop_reason, cost_usd=result.cost_usd)
