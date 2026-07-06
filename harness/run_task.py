"""Runs one SWE-bench instance end-to-end: sandbox up -> (planner) -> (localizer) ->
main edit/verify loop -> extract patch -> sandbox teardown -> trajectory persisted.

This does NOT grade the patch — that's swebench_integration.py's job, run separately
in a fresh container so the agent's own rollout never contaminates the official score.
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path

from agent.context import ContextManager
from agent.llm import LLMClient, load_config
from agent.loop import AgentLoop, LoopConfig, StopReason
from agent.scaffolding.localizer import localize
from agent.scaffolding.planner import make_plan
from agent.scaffolding.verifier import VerifyingSubmitTool
from agent.tools import build_main_loop_toolset
from agent.tools.submit import SubmitTool, extract_patch
from harness.dataset import get_instance
from logging_.trajectory import TrajectoryWriter
from sandbox.manager import DockerSandbox

REPO_ROOT = Path(__file__).resolve().parent.parent
SYSTEM_PROMPT_PATH = REPO_ROOT / "agent" / "prompts" / "system_prompt.md"


@dataclass
class RunTaskResult:
    instance_id: str
    stop_reason: str
    patch: str | None
    cost_usd: float
    num_iterations: int
    wall_clock_seconds: float
    planner_cost_usd: float = 0.0
    localizer_cost_usd: float = 0.0
    localizer_files: list = None


def run_task(
    instance_id: str,
    config: dict | None = None,
    trajectories_dir: Path | None = None,
    patches_dir: Path | None = None,
) -> RunTaskResult:
    config = config or load_config()
    trajectories_dir = trajectories_dir or (REPO_ROOT / "data" / "trajectories")
    patches_dir = patches_dir or (REPO_ROOT / "data" / "patches")

    instance = get_instance(instance_id)
    llm = LLMClient(config=config)
    trajectory = TrajectoryWriter(trajectories_dir / f"{instance_id}.jsonl")

    try:
        trajectory.log("task_start", instance_id=instance_id, repo=instance.repo, base_commit=instance.base_commit)
        start_time = time.time()

        planner_cost = 0.0
        localizer_cost = 0.0
        localizer_files = []
        patch = None

        with DockerSandbox(instance_id, exec_timeout=config["sandbox"]["exec_timeout_seconds"]) as sandbox:
            context_parts = [f"Problem statement:\n{instance.problem_statement}"]

            if config["scaffolding"]["use_planner"]:
                plan = make_plan(llm, instance.problem_statement, trajectory=trajectory)
                planner_cost = llm.cumulative_cost_usd
                context_parts.append(f"\nInitial investigation plan (a hypothesis, may be wrong):\n{plan}")

            if config["scaffolding"]["use_localizer"]:
                localizer_result = localize(llm, sandbox, instance.problem_statement, trajectory=trajectory)
                localizer_cost = llm.cumulative_cost_usd - planner_cost
                localizer_files = localizer_result.files
                block = localizer_result.as_context_block()
                if block:
                    context_parts.append(f"\n{block}")

            submit_tool = VerifyingSubmitTool(sandbox) if config["scaffolding"]["use_verifier"] else SubmitTool(sandbox)
            tools = build_main_loop_toolset(
                sandbox,
                read_file_max_tokens=config["context"]["read_file_max_tokens"],
                submit_tool=submit_tool,
            )
            context_mgr = ContextManager(
                compaction_threshold=config["context"]["compaction_threshold"],
                keep_recent_turns=config["context"]["keep_recent_turns"],
            )
            loop_config = LoopConfig(
                max_iterations=config["loop"]["max_iterations"],
                max_cost_usd=config["loop"]["max_cost_usd"],
                no_progress_repeat_threshold=config["loop"]["no_progress_repeat_threshold"],
                stall_threshold=config["loop"]["stall_threshold"],
            )
            loop = AgentLoop(llm=llm, tools=tools, context_mgr=context_mgr, config=loop_config, trajectory=trajectory)

            system_prompt = SYSTEM_PROMPT_PATH.read_text(encoding="utf-8")
            loop_result = loop.run(system_prompt=system_prompt, initial_user_content="\n".join(context_parts))

            if loop_result.stop_reason == StopReason.SUBMITTED and loop_result.result:
                patch = extract_patch(loop_result.result)
                patches_dir.mkdir(parents=True, exist_ok=True)
                (patches_dir / f"{instance_id}.patch").write_text(patch, encoding="utf-8")

        wall_clock = time.time() - start_time
        trajectory.log(
            "task_end",
            stop_reason=loop_result.stop_reason.value,
            cost_usd=llm.cumulative_cost_usd,
            wall_clock_seconds=wall_clock,
        )

        return RunTaskResult(
            instance_id=instance_id,
            stop_reason=loop_result.stop_reason.value,
            patch=patch,
            cost_usd=llm.cumulative_cost_usd,
            num_iterations=loop_result.num_iterations,
            wall_clock_seconds=wall_clock,
            planner_cost_usd=planner_cost,
            localizer_cost_usd=localizer_cost,
            localizer_files=localizer_files,
        )
    finally:
        trajectory.close()
