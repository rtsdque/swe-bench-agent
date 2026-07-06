import json

from agent.scaffolding.planner import make_plan
from agent.scaffolding.localizer import localize
from agent.scaffolding.verifier import VerifyingSubmitTool
from agent.tools.base import ExecResult

from tests.fakes import FakeLLMClient, FakeSandbox, FakeTextBlock, FakeToolUseBlock, make_response


def test_make_plan_returns_text_and_logs_cost():
    llm = FakeLLMClient([make_response([FakeTextBlock(text="Likely in foo.py, check the parser.")], cost_usd=0.02)])
    logged = []

    class FakeTrajectory:
        def log(self, event_type, **fields):
            logged.append((event_type, fields))

    plan = make_plan(llm, "Parsing crashes on empty input", trajectory=FakeTrajectory())

    assert "foo.py" in plan
    assert logged[0][0] == "planner"
    assert logged[0][1]["cost_usd"] == 0.02


def test_localize_parses_report_findings_into_file_list():
    sandbox = FakeSandbox()
    findings = {"files": [{"path": "foo/bar.py", "reason": "defines the parser"}]}
    response = make_response([
        FakeToolUseBlock(id="t1", name="report_findings", input={"files": findings["files"]})
    ])
    llm = FakeLLMClient([response])

    result = localize(llm, sandbox, "Parsing crashes on empty input")

    assert len(result.files) == 1
    assert result.files[0]["path"] == "foo/bar.py"
    assert "foo/bar.py" in result.as_context_block()


def test_localize_empty_findings_list_is_rejected_by_tool_and_loop_keeps_going_then_hits_cap():
    sandbox = FakeSandbox()
    # model repeatedly calls report_findings with an empty list, which the tool itself
    # rejects (is_error=True) -- this should never register as a clean stop.
    response = make_response([FakeToolUseBlock(id="t1", name="report_findings", input={"files": []})])
    llm = FakeLLMClient([response])

    result = localize(llm, sandbox, "some bug", max_iterations=6)

    assert result.files == []  # never got a successful report


def test_verifying_submit_blocks_when_test_command_missing():
    sandbox = FakeSandbox()
    tool = VerifyingSubmitTool(sandbox)
    result = tool.run(summary="fixed it", test_command="")
    assert result.is_error
    assert "requires test_command" in result.content


def test_verifying_submit_blocks_when_tests_fail():
    sandbox = FakeSandbox(
        command_responses={
            "pytest tests/test_foo.py": ExecResult(stdout="1 failed", stderr="", exit_code=1),
        }
    )
    tool = VerifyingSubmitTool(sandbox)
    result = tool.run(summary="fixed it", test_command="pytest tests/test_foo.py")
    assert result.is_error
    assert "self-verification failed" in result.content
    assert sandbox.diff_output not in result.content  # never got to the diff step


def test_verifying_submit_succeeds_when_tests_pass():
    sandbox = FakeSandbox(
        command_responses={
            "pytest tests/test_foo.py": ExecResult(stdout="1 passed", stderr="", exit_code=0),
        },
        diff_output="diff --git a/foo.py b/foo.py\n+fix\n",
    )
    tool = VerifyingSubmitTool(sandbox)
    result = tool.run(summary="fixed it", test_command="pytest tests/test_foo.py")
    assert not result.is_error
    assert "diff --git a/foo.py" in result.content
