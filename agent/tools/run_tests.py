"""Run a test command in the task's container.

Rigor note (see plan): this only ever runs against the working tree the agent
actually has. The gold `FAIL_TO_PASS` tests are frequently added *by* the golden PR
and don't exist in the pre-PR checkout at all — there's nothing to leak by letting
the agent run tests freely, because it can only discover/run tests that are already
present (PASS_TO_PASS-eligible) or ones it wrote itself. Grading against the real
FAIL_TO_PASS set always happens later, in a fresh container, via the official harness.
"""
from __future__ import annotations

from agent.tools.base import Tool, ToolResult

MAX_OUTPUT_CHARS = 12000


class RunTestsTool(Tool):
    name = "run_tests"
    description = (
        "Run a test command (e.g. 'pytest tests/test_foo.py -x') in the repo container "
        "and report pass/fail. Only tests already present in the checkout (or ones you "
        "wrote) can be run — this cannot see the hidden gold test suite."
    )
    input_schema = {
        "type": "object",
        "properties": {
            "test_command": {"type": "string", "description": "Full test invocation to run, e.g. 'pytest path/to/test_file.py -k test_name'"},
            "timeout": {"type": "integer", "description": "Timeout in seconds (default set by sandbox config)"},
        },
        "required": ["test_command"],
    }

    def run(self, test_command: str, timeout: int | None = None) -> ToolResult:
        result = self.sandbox.exec(test_command, timeout=timeout)
        output = result.stdout
        if result.stderr:
            output += ("\n" if output else "") + result.stderr
        truncated = False
        if len(output) > MAX_OUTPUT_CHARS:
            # keep head+tail: test failures/tracebacks are usually at the end, the
            # summary line pytest prints is also at the end, but the invocation/collection
            # errors are often at the top.
            head = output[: MAX_OUTPUT_CHARS // 2]
            tail = output[-MAX_OUTPUT_CHARS // 2 :]
            output = head + "\n...<truncated>...\n" + tail
            truncated = True
        status = "PASSED" if result.exit_code == 0 else "FAILED"
        footer = f"\n[{status}, exit code {result.exit_code}]"
        if truncated:
            footer += f"\n[output truncated to {MAX_OUTPUT_CHARS} chars, showing head+tail]"
        return ToolResult(content=output + footer, is_error=(result.exit_code != 0))
