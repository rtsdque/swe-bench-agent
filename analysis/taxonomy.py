"""Rule-based failure taxonomy over run_task results.

Categories derivable for free from the loop's own stop_reason + official grading
result, no LLM judge needed:
  - resolved
  - wrong_fix: submitted a patch, but official grading says unresolved
  - gave_up_budget / gave_up_iterations: hit a hard cap without submitting
  - stuck_loop / stalled: the no-progress or stall guard fired

"wrong_fix" is a catch-all -- it can mean many different underlying things (wrong
file, right file wrong change, broke a different test, incomplete fix). Telling
those apart reliably needs a human or an LLM-judge reading the trajectory; for an
N=8 batch, manual review is more reliable than delegating judgment to another model
call, so that distinction is recorded via the `note` field rather than automated here.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass
class TaxonomyEntry:
    instance_id: str
    resolved: bool
    stop_reason: str
    cost_usd: float
    category: str
    note: str = ""


def classify(instance_id: str, resolved: bool, stop_reason: str, cost_usd: float, note: str = "") -> TaxonomyEntry:
    if resolved:
        category = "resolved"
    elif stop_reason == "submitted":
        category = "wrong_fix"
    elif stop_reason == "gave_up_budget_exceeded":
        category = "gave_up_budget"
    elif stop_reason == "gave_up_max_iterations":
        category = "gave_up_iterations"
    elif stop_reason == "stuck_loop":
        category = "stuck_loop"
    elif stop_reason == "stalled":
        category = "stalled"
    else:
        category = "unknown"
    return TaxonomyEntry(
        instance_id=instance_id, resolved=resolved, stop_reason=stop_reason,
        cost_usd=cost_usd, category=category, note=note,
    )


def summarize_counts(entries: list) -> dict:
    counts: dict = {}
    for e in entries:
        counts[e.category] = counts.get(e.category, 0) + 1
    return counts
