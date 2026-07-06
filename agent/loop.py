"""The agentic loop.

Stop conditions, in priority order (see plan for full rationale):
  1. Explicit `submit` tool call with a non-empty diff — the only "clean" stop.
  2. max_iterations reached -> gave_up_max_iterations
  3. cumulative cost >= max_cost_usd -> gave_up_budget_exceeded
  4. No-progress guard: same (tool_name, input) repeated `no_progress_repeat_threshold`
     times in a row -> one corrective nudge, then stuck_loop if it repeats again
  5. Stall guard: `stall_threshold` consecutive responses with no tool_use at all
     (model talking instead of acting) -> stalled

We never treat "the model stopped calling tools" by itself as success — that
conflates genuine completion with the model getting confused (see plan).
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from enum import Enum

from agent.context import ContextManager
from agent.llm import LLMClient
from agent.tools.base import ToolRegistry


class StopReason(str, Enum):
    SUBMITTED = "submitted"
    MAX_ITERATIONS = "gave_up_max_iterations"
    BUDGET_EXCEEDED = "gave_up_budget_exceeded"
    STUCK_LOOP = "stuck_loop"
    STALLED = "stalled"


@dataclass
class LoopConfig:
    max_iterations: int = 40
    max_cost_usd: float = 2.0
    no_progress_repeat_threshold: int = 3
    stall_threshold: int = 3
    # The tool whose successful call is the clean stop condition. Defaults to the
    # main edit loop's "submit"; localizer.py reuses this loop with "report_findings"
    # instead, so the state machine (caps, no-progress guard, stall guard) isn't
    # duplicated for a second, smaller read-only loop.
    stop_tool_name: str = "submit"


@dataclass
class LoopResult:
    stop_reason: StopReason
    result: str | None  # raw content returned by the stop tool (a patch for "submit", JSON for "report_findings", etc)
    num_iterations: int
    cost_usd: float
    messages: list


def _tool_calls_signature(tool_use_blocks: list) -> str:
    canonical = json.dumps(
        sorted([{"name": b.name, "input": b.input} for b in tool_use_blocks], key=lambda x: x["name"]),
        sort_keys=True,
        default=str,
    )
    return hashlib.sha256(canonical.encode()).hexdigest()


def _serialize_content(content: list) -> list:
    return [b.model_dump() if hasattr(b, "model_dump") else b for b in content]


class NullTrajectory:
    """No-op trajectory sink, used when logging isn't wired up (e.g. unit tests)."""

    def log(self, event_type: str, **fields) -> None:
        pass


class AgentLoop:
    def __init__(
        self,
        llm: LLMClient,
        tools: ToolRegistry,
        context_mgr: ContextManager,
        config: LoopConfig | None = None,
        trajectory=None,
    ):
        self.llm = llm
        self.tools = tools
        self.context_mgr = context_mgr
        self.config = config or LoopConfig()
        self.trajectory = trajectory or NullTrajectory()

    def run(self, system_prompt: str, initial_user_content: str) -> LoopResult:
        messages: list = [{"role": "user", "content": initial_user_content}]
        self.trajectory.log("system", content=system_prompt)
        self.trajectory.log("user", content=initial_user_content)

        stall_count = 0
        previous_signature: str | None = None
        repeat_streak = 0
        already_nudged_for_repeat = False
        last_input_tokens = 0
        iteration = 0

        while True:
            if iteration >= self.config.max_iterations:
                return self._finish(StopReason.MAX_ITERATIONS, None, iteration, messages)
            if self.llm.cumulative_cost_usd >= self.config.max_cost_usd:
                return self._finish(StopReason.BUDGET_EXCEEDED, None, iteration, messages)
            iteration += 1

            if self.context_mgr.should_compact(last_input_tokens):
                compaction = self.context_mgr.compact(messages)
                messages = compaction.messages
                self.trajectory.log("compaction", num_collapsed=compaction.num_collapsed)

            response = self.llm.call(system=system_prompt, messages=messages, tools=self.tools.api_schemas())
            last_input_tokens = response.usage.input_tokens
            self.trajectory.log(
                "assistant",
                content=_serialize_content(response.content),
                usage=vars(response.usage),
                cost_usd=response.cost_usd,
                stop_reason=response.stop_reason,
            )
            messages.append({"role": "assistant", "content": response.content})

            tool_use_blocks = [b for b in response.content if getattr(b, "type", None) == "tool_use"]

            if not tool_use_blocks:
                stall_count += 1
                if stall_count >= self.config.stall_threshold:
                    return self._finish(StopReason.STALLED, None, iteration, messages)
                nudge = f"If you are done, call `{self.config.stop_tool_name}`. Otherwise continue working using the available tools."
                messages.append({"role": "user", "content": nudge})
                self.trajectory.log("user", content=nudge)
                continue

            stall_count = 0

            signature = _tool_calls_signature(tool_use_blocks)
            if signature == previous_signature:
                repeat_streak += 1
            else:
                repeat_streak = 0
                already_nudged_for_repeat = False
            previous_signature = signature

            tool_result_blocks = []
            stop_result = None
            for block in tool_use_blocks:
                tool = self.tools.get(block.name)
                if tool is None:
                    result_text, is_error = f"error: unknown tool {block.name!r}", True
                else:
                    tool_result = tool.run(**block.input)
                    result_text, is_error = tool_result.content, tool_result.is_error

                self.trajectory.log("tool_call", tool_name=block.name, tool_input=block.input)
                self.trajectory.log("tool_result", tool_name=block.name, content=result_text, is_error=is_error)

                tool_result_blocks.append({
                    "type": "tool_result",
                    "tool_use_id": block.id,
                    "content": result_text,
                    "is_error": is_error,
                })

                if block.name == self.config.stop_tool_name and not is_error:
                    stop_result = result_text

            if stop_result is not None:
                messages.append({"role": "user", "content": tool_result_blocks})
                return self._finish(StopReason.SUBMITTED, stop_result, iteration, messages)

            if repeat_streak >= self.config.no_progress_repeat_threshold:
                if already_nudged_for_repeat:
                    messages.append({"role": "user", "content": tool_result_blocks})
                    return self._finish(StopReason.STUCK_LOOP, None, iteration, messages)
                nudge_text = (
                    "You've repeated the same tool call several times without new information. "
                    "Stop and reconsider your approach — re-read the relevant file(s) if your "
                    f"mental model of the code may be stale, or call `{self.config.stop_tool_name}` if you believe you're done."
                )
                tool_result_blocks.append({"type": "text", "text": nudge_text})
                already_nudged_for_repeat = True

            messages.append({"role": "user", "content": tool_result_blocks})

        # unreachable

    def _finish(self, stop_reason: StopReason, result: str | None, num_iterations: int, messages: list) -> LoopResult:
        self.trajectory.log("stop", stop_reason=stop_reason.value, cost_usd=self.llm.cumulative_cost_usd)
        return LoopResult(
            stop_reason=stop_reason,
            result=result,
            num_iterations=num_iterations,
            cost_usd=self.llm.cumulative_cost_usd,
            messages=messages,
        )
