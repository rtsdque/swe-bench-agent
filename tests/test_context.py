from agent.context import ContextManager


def _turn(idx: int, tool_name: str = "read_file", path: str = "a.py"):
    """One assistant tool_use + matching user tool_result, as the API would shape them."""
    assistant = {
        "role": "assistant",
        "content": [{"type": "tool_use", "id": f"toolu_{idx}", "name": tool_name, "input": {"path": path}}],
    }
    user = {
        "role": "user",
        "content": [{"type": "tool_result", "tool_use_id": f"toolu_{idx}", "content": f"body-{idx}" * 50, "is_error": False}],
    }
    return assistant, user


def test_should_compact_respects_threshold():
    ctx = ContextManager(compaction_threshold=0.75, context_window=1000)
    assert not ctx.should_compact(700)
    assert ctx.should_compact(750)
    assert ctx.should_compact(999)


def test_compact_collapses_old_turns_but_keeps_recent_verbatim():
    ctx = ContextManager(keep_recent_turns=2)
    messages = [{"role": "user", "content": "initial task"}]
    for i in range(5):
        a, u = _turn(i)
        messages.append(a)
        messages.append(u)

    result = ctx.compact(messages)

    # 5 turns total, keep_recent_turns=2 -> turns 0,1,2 should be collapsed; 3,4 kept verbatim
    collapsed_bodies = []
    kept_bodies = []
    for m in result.messages:
        if m["role"] != "user" or not isinstance(m["content"], list):
            continue
        for block in m["content"]:
            if block.get("type") != "tool_result":
                continue
            if block["content"].startswith("[collapsed:"):
                collapsed_bodies.append(block)
            else:
                kept_bodies.append(block)

    assert result.num_collapsed == 3
    assert len(kept_bodies) == 2
    assert kept_bodies[-1]["tool_use_id"] == "toolu_4"
    assert kept_bodies[-2]["tool_use_id"] == "toolu_3"
    # placeholder references the original tool name, not a generic message
    assert "read_file" in collapsed_bodies[0]["content"]


def test_compact_is_idempotent_does_not_recollapse():
    ctx = ContextManager(keep_recent_turns=1)
    messages = [{"role": "user", "content": "initial task"}]
    for i in range(3):
        a, u = _turn(i)
        messages.append(a)
        messages.append(u)

    first = ctx.compact(messages)
    assert first.num_collapsed == 2

    second = ctx.compact(first.messages)
    assert second.num_collapsed == 0  # already collapsed, nothing new to shrink


def test_compact_noop_when_under_keep_recent_turns():
    ctx = ContextManager(keep_recent_turns=10)
    messages = [{"role": "user", "content": "initial task"}]
    a, u = _turn(0)
    messages.append(a)
    messages.append(u)

    result = ctx.compact(messages)
    assert result.num_collapsed == 0
    assert result.messages == messages
