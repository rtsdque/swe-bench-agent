"""SWE-bench Lite task metadata, loaded directly via `datasets` (not the `swebench`
package, which can't be imported on native Windows — see pyproject.toml note).
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from functools import lru_cache

import datasets

DATASET_NAME = "SWE-bench/SWE-bench_Lite"  # matches swebench.harness.run_evaluation's own default
DEFAULT_SPLIT = "test"


@dataclass
class SWEBenchInstance:
    instance_id: str
    repo: str
    base_commit: str
    problem_statement: str
    fail_to_pass: list = field(default_factory=list)
    pass_to_pass: list = field(default_factory=list)
    version: str = ""
    raw: dict = field(default_factory=dict)


@lru_cache(maxsize=4)
def _load_split(split: str = DEFAULT_SPLIT):
    return datasets.load_dataset(DATASET_NAME, split=split)


def get_instance(instance_id: str, split: str = DEFAULT_SPLIT) -> SWEBenchInstance:
    ds = _load_split(split)
    matches = ds.filter(lambda r: r["instance_id"] == instance_id)
    if len(matches) == 0:
        raise KeyError(f"instance {instance_id!r} not found in {DATASET_NAME}:{split}")
    return _row_to_instance(matches[0])


def list_instance_ids(split: str = DEFAULT_SPLIT) -> list:
    return list(_load_split(split)["instance_id"])


def _row_to_instance(row: dict) -> SWEBenchInstance:
    def _maybe_json(value):
        return json.loads(value) if isinstance(value, str) else list(value)

    return SWEBenchInstance(
        instance_id=row["instance_id"],
        repo=row["repo"],
        base_commit=row["base_commit"],
        problem_statement=row["problem_statement"],
        fail_to_pass=_maybe_json(row["FAIL_TO_PASS"]),
        pass_to_pass=_maybe_json(row["PASS_TO_PASS"]),
        version=row.get("version", ""),
        raw=dict(row),
    )
