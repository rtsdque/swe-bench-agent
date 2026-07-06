"""One-shot planning step: a single Sonnet 5 call over just the problem statement,
before any repo exploration. Output is injected as context into the main loop's
first user message — it's a hypothesis to guide investigation, not executed
directly or treated as ground truth.
"""
from __future__ import annotations

from pathlib import Path

from agent.llm import LLMClient

_PROMPT_PATH = Path(__file__).resolve().parent.parent / "prompts" / "planner_prompt.md"
_SYSTEM_PROMPT = "You are a careful senior software engineer sketching an initial investigation plan."


def make_plan(llm: LLMClient, problem_statement: str, trajectory=None) -> str:
    template = _PROMPT_PATH.read_text(encoding="utf-8")
    prompt = template.format(problem_statement=problem_statement)

    response = llm.call(system=_SYSTEM_PROMPT, messages=[{"role": "user", "content": prompt}], tools=[])
    text = "".join(b.text for b in response.content if getattr(b, "type", None) == "text")

    if trajectory is not None:
        trajectory.log("planner", content=text, cost_usd=response.cost_usd)
    return text
