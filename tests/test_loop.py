from agent.context import ContextManager
from agent.loop import AgentLoop, LoopConfig, StopReason
from agent.tools import build_main_loop_toolset
from agent.tools.submit import extract_patch

from tests.fakes import FakeLLMClient, FakeSandbox, FakeToolUseBlock, FakeTextBlock, make_response


def _make_loop(llm, sandbox, **config_kwargs):
    tools = build_main_loop_toolset(sandbox)
    ctx = ContextManager(keep_recent_turns=100)  # effectively disable compaction for these tests
    config = LoopConfig(**config_kwargs)
    return AgentLoop(llm=llm, tools=tools, context_mgr=ctx, config=config)


def test_submit_stops_loop_with_patch():
    sandbox = FakeSandbox(diff_output="diff --git a/foo.py b/foo.py\n+fix\n")
    response = make_response([FakeToolUseBlock(id="t1", name="submit", input={"summary": "fixed the bug"})])
    llm = FakeLLMClient([response])
    loop = _make_loop(llm, sandbox, max_iterations=10)

    result = loop.run(system_prompt="sys", initial_user_content="fix the bug")

    assert result.stop_reason == StopReason.SUBMITTED
    assert result.num_iterations == 1
    assert "diff --git a/foo.py" in extract_patch(result.result)


def test_max_iterations_gives_up():
    sandbox = FakeSandbox()
    # never submits — always reads the same file
    response = make_response([FakeToolUseBlock(id="t1", name="read_file", input={"path": "/testbed/a.py"})])
    llm = FakeLLMClient([response])
    loop = _make_loop(llm, sandbox, max_iterations=3, no_progress_repeat_threshold=100)  # disable no-progress guard for this test

    result = loop.run(system_prompt="sys", initial_user_content="fix the bug")

    assert result.stop_reason == StopReason.MAX_ITERATIONS
    assert result.num_iterations == 3


def test_budget_exceeded_stops_loop():
    sandbox = FakeSandbox()
    response = make_response(
        [FakeToolUseBlock(id="t1", name="read_file", input={"path": "/testbed/a.py"})],
        cost_usd=0.5,
    )
    llm = FakeLLMClient([response])
    loop = _make_loop(llm, sandbox, max_iterations=100, max_cost_usd=1.0, no_progress_repeat_threshold=100)

    result = loop.run(system_prompt="sys", initial_user_content="fix the bug")

    assert result.stop_reason == StopReason.BUDGET_EXCEEDED
    # 0.5/call -> stops once cumulative >= 1.0, i.e. after the 2nd call
    assert result.num_iterations == 2


def test_stuck_loop_after_repeated_identical_tool_calls():
    sandbox = FakeSandbox()
    # always the exact same edit_file call, which will always fail the same way (string not found)
    response = make_response(
        [FakeToolUseBlock(id="t1", name="edit_file", input={"path": "/testbed/a.py", "old_string": "x", "new_string": "y"})]
    )
    llm = FakeLLMClient([response])
    loop = _make_loop(llm, sandbox, max_iterations=100, no_progress_repeat_threshold=3)

    result = loop.run(system_prompt="sys", initial_user_content="fix the bug")

    assert result.stop_reason == StopReason.STUCK_LOOP
    # streak: iter1 repeat=0, iter2 repeat=1, iter3 repeat=2, iter4 repeat=3->nudge, iter5 repeat=4->stop
    assert result.num_iterations == 5


def test_stalled_after_repeated_plain_text_responses():
    sandbox = FakeSandbox()
    response = make_response([FakeTextBlock(text="I'm thinking about this...")])
    llm = FakeLLMClient([response])
    loop = _make_loop(llm, sandbox, max_iterations=100, stall_threshold=3)

    result = loop.run(system_prompt="sys", initial_user_content="fix the bug")

    assert result.stop_reason == StopReason.STALLED
    assert result.num_iterations == 3


def test_different_tool_calls_do_not_trigger_stuck_loop():
    sandbox = FakeSandbox(files={"/testbed/a.py": b"x = 1\n"})
    responses = [
        make_response([FakeToolUseBlock(id="t1", name="read_file", input={"path": "/testbed/a.py"})]),
        make_response([FakeToolUseBlock(id="t2", name="read_file", input={"path": "/testbed/a.py", "offset": 2})]),
        make_response([FakeToolUseBlock(id="t3", name="submit", input={"summary": "done"})]),
    ]
    llm = FakeLLMClient(responses)
    loop = _make_loop(llm, sandbox, max_iterations=10, no_progress_repeat_threshold=3)

    result = loop.run(system_prompt="sys", initial_user_content="fix the bug")

    assert result.stop_reason == StopReason.SUBMITTED
    assert result.num_iterations == 3
