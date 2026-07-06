"""Runs the same task under a scaffolding variant (localizer off, verifier off) and
keeps its trajectory/patch output isolated under data/{trajectories,patches}/<variant>/
so it never overwrites the control run's data -- the whole point is comparing them.
"""
from __future__ import annotations

import copy
from pathlib import Path

from agent.llm import load_config
from harness.run_task import RunTaskResult, run_task

REPO_ROOT = Path(__file__).resolve().parent.parent


def run_variant(instance_id: str, variant_name: str, scaffolding_overrides: dict) -> RunTaskResult:
    config = load_config()
    config = copy.deepcopy(config)
    config["scaffolding"].update(scaffolding_overrides)

    trajectories_dir = REPO_ROOT / "data" / "trajectories" / variant_name
    patches_dir = REPO_ROOT / "data" / "patches" / variant_name

    return run_task(
        instance_id,
        config=config,
        trajectories_dir=trajectories_dir,
        patches_dir=patches_dir,
    )


VARIANTS = {
    "no_localizer": {"use_localizer": False},
    "no_verifier": {"use_verifier": False},
}
