"""Token-budget tracking and deterministic conversation compaction.

Design choice (see plan): compaction is deterministic collapsing of old tool_result
bodies, not LLM-summarization. An LLM summary of "here's what happened in this old
read_file call" can silently drop or misstate a detail the model still needed —
for an honest eval, a placeholder that says "re-read if you need this" and costs a
few extra tokens is safer than a paraphrase that might be subtly wrong.

Compaction cost is tracked from the *previous* response's `usage.input_tokens`
(what the API actually charged for), not a separate count_tokens call — that number
is already free or otherwise already paid for it.
"""
from __future__ import annotations

from dataclasses import dataclass

# Claude Sonnet 5 standard context window (tokens). Kept as an explicit constant
# rather than queried from the API, so budget decisions are reproducible.
DEFAULT_CONTEXT_WINDOW = 200_000

COLLAPSE_MARKER = "[collapsed:"


@dataclass
class CompactionResult:
    messages: list
    num_collapsed: int


class ContextManager:
    def __init__(
        self,
        compaction_threshold: float = 0.75,
        keep_recent_turns: int = 6,
        context_window: int = DEFAULT_CONTEXT_WINDOW,
    ):
        self.compaction_threshold = compaction_threshold
        self.keep_recent_turns = keep_recent_turns
        self.context_window = context_window

    def should_compact(self, last_input_tokens: int) -> bool:
        return last_input_tokens >= self.context_window * self.compaction_threshold

    def compact(self, messages: list) -> CompactionResult:
        """Collapse tool_result bodies belonging to any turn older than the last
        `keep_recent_turns` assistant turns. A "turn" = one assistant message
        (possibly with tool_use blocks) + its corresponding tool_result user message.
        """
        assistant_indices = [i for i, m in enumerate(messages) if m.get("role") == "assistant"]
        if len(assistant_indices) <= self.keep_recent_turns:
            return CompactionResult(messages=messages, num_collapsed=0)

        boundary_idx = assistant_indices[-self.keep_recent_turns]
        tool_use_lookup = _build_tool_use_lookup(messages[:boundary_idx])

        new_messages = []
        num_collapsed = 0
        for i, m in enumerate(messages):
            if i >= boundary_idx or m.get("role") != "user" or not isinstance(m.get("content"), list):
                new_messages.append(m)
                continue

            new_content = []
            changed = False
            for block in m["content"]:
                if isinstance(block, dict) and block.get("type") == "tool_result":
                    collapsed_block, was_collapsed = _collapse_tool_result(block, tool_use_lookup)
                    new_content.append(collapsed_block)
                    changed = changed or was_collapsed
                    num_collapsed += 1 if was_collapsed else 0
                else:
                    new_content.append(block)
            new_messages.append({**m, "content": new_content} if changed else m)

        return CompactionResult(messages=new_messages, num_collapsed=num_collapsed)


def _build_tool_use_lookup(messages: list) -> dict[str, tuple[str, dict]]:
    lookup = {}
    for m in messages:
        if m.get("role") != "assistant" or not isinstance(m.get("content"), list):
            continue
        for block in m["content"]:
            if isinstance(block, dict) and block.get("type") == "tool_use":
                lookup[block["id"]] = (block.get("name", "?"), block.get("input", {}))
    return lookup


def _collapse_tool_result(block: dict, tool_use_lookup: dict) -> tuple[dict, bool]:
    body = block.get("content")
    text = body if isinstance(body, str) else _flatten_content_blocks(body)

    if text.startswith(COLLAPSE_MARKER):
        return block, False  # already collapsed, don't double-count or re-shrink

    name, args = tool_use_lookup.get(block.get("tool_use_id"), ("?", {}))
    arg_hint = args.get("path") or args.get("pattern") or args.get("command") or args.get("test_command") or ""
    arg_hint = (arg_hint[:60] + "...") if len(arg_hint) > 60 else arg_hint
    placeholder = (
        f"{COLLAPSE_MARKER} {name}({arg_hint!r}) result, {len(text)} chars omitted — "
        "re-run the tool if you need this again]"
    )
    return {**block, "content": placeholder}, True


def _flatten_content_blocks(body) -> str:
    if not body:
        return ""
    parts = []
    for b in body:
        if isinstance(b, dict) and b.get("type") == "text":
            parts.append(b.get("text", ""))
    return "\n".join(parts)
