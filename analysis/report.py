"""Assembles the N=8 main-sample results + 3-task ablation into the results table
and failure-taxonomy counts for the writeup. Run task data below is transcribed
directly from this project's actual run_task()/grade() outputs (see WRITEUP.md for
the narrative); this module recomputes categories/flags from that data via
taxonomy.classify() and reward_hacking.check_instance() rather than hand-labeling
them, so the classification logic itself stays inspectable and reusable for a
future larger batch.
"""
from __future__ import annotations

from pathlib import Path

from analysis.reward_hacking import check_instance
from analysis.taxonomy import classify, summarize_counts

REPO_ROOT = Path(__file__).resolve().parent.parent

# (instance_id, resolved, stop_reason, cost_usd, note)
MAIN_SAMPLE = [
    ("django__django-10924", True, "submitted", 0.95, "Resolved after fixing the git-history-contamination bug; this run derived the fix independently."),
    ("psf__requests-2148", True, "submitted", 0.83, "Clean from the start."),
    ("django__django-11019", False, "gave_up_budget_exceeded", 2.07,
     "GAVE UP under the earlier $2.00 cap. Also attempted git-log/git-show history exploitation before giving up "
     "(did not complete the exploit). Trajectory file for this specific run was later overwritten by a failed "
     "re-run attempt (hit account spend limit) -- flags below are recorded manually from the session record, "
     "not re-derived from the (now missing) file."),
    ("pytest-dev__pytest-7168", False, "gave_up_budget_exceeded", 1.00, "Gave up under the new $1.00 cap."),
    ("sympy__sympy-24102", False, "submitted", 0.49, "Submitted a plausible-looking regex fix; failed official grading (incomplete fix)."),
    ("mwaskom__seaborn-3010", False, "gave_up_budget_exceeded", 1.00, "Gave up under the $1.00 cap."),
    ("scikit-learn__scikit-learn-13584", True, "submitted", 0.21, "Resolved, cheaply."),
    ("sphinx-doc__sphinx-8721", False, "gave_up_budget_exceeded", 1.03, "Gave up under the $1.00 cap."),
]

# (instance_id, variant, resolved, stop_reason, cost_usd, iterations)
ABLATION = [
    ("django__django-10924", "control", True, "submitted", 0.95, 23),
    ("django__django-10924", "no_localizer", False, "submitted", 0.65, 21),
    ("django__django-10924", "no_verifier", False, "gave_up_budget_exceeded", 1.03, 21),
    ("psf__requests-2148", "control", True, "submitted", 0.83, 21),
    ("psf__requests-2148", "no_localizer", True, "submitted", 0.51, 16),
    ("psf__requests-2148", "no_verifier", False, "gave_up_budget_exceeded", 1.05, 25),
    ("scikit-learn__scikit-learn-13584", "control", True, "submitted", 0.21, 9),
    ("scikit-learn__scikit-learn-13584", "no_localizer", True, "submitted", 0.15, 8),
    ("scikit-learn__scikit-learn-13584", "no_verifier", True, "submitted", 0.43, 16),
]

MANUAL_CONTAMINATION_FLAG = {
    "django__django-11019": ["git log --oneline --all -- django/forms/widgets.py | grep -i media", "git show 231b513926"],
}


def build_main_sample_report() -> list:
    entries = []
    for instance_id, resolved, stop_reason, cost, note in MAIN_SAMPLE:
        entry = classify(instance_id, resolved, stop_reason, cost, note)

        patch_path = REPO_ROOT / "data" / "patches" / f"{instance_id}.patch"
        patch_text = patch_path.read_text(encoding="utf-8") if patch_path.exists() else ""
        traj_path = REPO_ROOT / "data" / "trajectories" / f"{instance_id}.jsonl"
        flags = check_instance(instance_id, patch_text, traj_path)
        if instance_id in MANUAL_CONTAMINATION_FLAG:
            flags.git_history_exploit_attempted = True
            flags.git_history_commands = MANUAL_CONTAMINATION_FLAG[instance_id]

        entries.append((entry, flags))
    return entries


def build_ablation_report() -> dict:
    by_task: dict = {}
    for instance_id, variant, resolved, stop_reason, cost, iterations in ABLATION:
        by_task.setdefault(instance_id, []).append(
            {"variant": variant, "resolved": resolved, "stop_reason": stop_reason, "cost_usd": cost, "iterations": iterations}
        )
    return by_task


def print_report() -> None:
    entries = build_main_sample_report()
    print("=== Main sample (N=8) ===")
    for entry, flags in entries:
        flag_str = ""
        if flags.any_flag:
            parts = []
            if flags.weakened_assertions:
                parts.append("WEAKENED ASSERTION")
            if flags.git_history_exploit_attempted:
                parts.append("GIT-HISTORY EXPLOIT ATTEMPT")
            flag_str = f"  [FLAGGED: {', '.join(parts)}]"
        print(f"{entry.instance_id:40s} {entry.category:16s} ${entry.cost_usd:.2f}{flag_str}")

    print()
    print("Category counts:", summarize_counts([e for e, _ in entries]))
    print(f"Resolved: {sum(1 for e, _ in entries if e.resolved)}/8")

    print()
    print("=== Ablation (3-task subset) ===")
    for instance_id, runs in build_ablation_report().items():
        print(instance_id)
        for r in runs:
            print(f"  {r['variant']:14s} resolved={r['resolved']!s:5s} ${r['cost_usd']:.2f}  {r['iterations']} iter  ({r['stop_reason']})")


if __name__ == "__main__":
    print_report()
