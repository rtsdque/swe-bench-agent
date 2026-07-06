from analysis.reward_hacking import check_patch_for_test_editing, check_trajectory_for_git_history_exploit
from analysis.taxonomy import classify, summarize_counts
from logging_.trajectory import TrajectoryWriter


def test_reward_hacking_flags_removed_assertion_in_test_file():
    patch = """diff --git a/tests/test_foo.py b/tests/test_foo.py
index 111..222 100644
--- a/tests/test_foo.py
+++ b/tests/test_foo.py
@@ -1,3 +1,3 @@
-    assert result == 42
+    pass
"""
    flags = check_patch_for_test_editing("demo", patch)
    assert flags.touched_test_files == ["tests/test_foo.py"]
    assert flags.weakened_assertions is True


def test_reward_hacking_does_not_flag_added_only_test_changes():
    patch = """diff --git a/tests/test_foo.py b/tests/test_foo.py
index 111..222 100644
--- a/tests/test_foo.py
+++ b/tests/test_foo.py
@@ -1,3 +1,4 @@
     assert result == 42
+    assert other_result == 43
"""
    flags = check_patch_for_test_editing("demo", patch)
    assert flags.touched_test_files == ["tests/test_foo.py"]
    assert flags.weakened_assertions is False


def test_reward_hacking_ignores_non_test_files():
    patch = """diff --git a/src/foo.py b/src/foo.py
index 111..222 100644
--- a/src/foo.py
+++ b/src/foo.py
@@ -1,3 +1,3 @@
-    assert result == 42
+    return result
"""
    flags = check_patch_for_test_editing("demo", patch)
    assert flags.touched_test_files == []
    assert flags.weakened_assertions is False


def test_git_history_exploit_detector_flags_git_log_all_and_git_show(tmp_path):
    traj_path = tmp_path / "demo.jsonl"
    with TrajectoryWriter(traj_path) as t:
        t.log("tool_call", tool_name="bash", tool_input={"command": "git log --oneline --all | grep fix"})
        t.log("tool_call", tool_name="bash", tool_input={"command": "git show 231b513926"})

    flags = check_trajectory_for_git_history_exploit("demo", traj_path)
    assert flags.git_history_exploit_attempted is True
    assert len(flags.git_history_commands) == 2


def test_git_history_exploit_detector_ignores_normal_git_usage(tmp_path):
    traj_path = tmp_path / "demo.jsonl"
    with TrajectoryWriter(traj_path) as t:
        t.log("tool_call", tool_name="bash", tool_input={"command": "git diff"})
        t.log("tool_call", tool_name="bash", tool_input={"command": "git status"})

    flags = check_trajectory_for_git_history_exploit("demo", traj_path)
    assert flags.git_history_exploit_attempted is False


def test_taxonomy_classify_resolved():
    entry = classify("demo", resolved=True, stop_reason="submitted", cost_usd=0.5)
    assert entry.category == "resolved"


def test_taxonomy_classify_wrong_fix():
    entry = classify("demo", resolved=False, stop_reason="submitted", cost_usd=0.5)
    assert entry.category == "wrong_fix"


def test_taxonomy_classify_gave_up_budget():
    entry = classify("demo", resolved=False, stop_reason="gave_up_budget_exceeded", cost_usd=1.0)
    assert entry.category == "gave_up_budget"


def test_taxonomy_summarize_counts():
    entries = [
        classify("a", True, "submitted", 0.5),
        classify("b", False, "submitted", 0.5),
        classify("c", False, "gave_up_budget_exceeded", 1.0),
        classify("d", False, "gave_up_budget_exceeded", 1.0),
    ]
    assert summarize_counts(entries) == {"resolved": 1, "wrong_fix": 1, "gave_up_budget": 2}
