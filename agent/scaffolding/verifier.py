"""Self-verification: gate the clean stop on re-running a test command before
accepting the submission. This is the second ablation lever
(scaffolding.use_verifier in configs/model.yaml).

Implemented as a SubmitTool subclass (not a separate post-loop step) so a failed
verification feeds back into the *same* loop as an ordinary tool error — the model
gets more iterations to fix it, bounded by the existing max_iterations/cost caps,
rather than the loop being force-stopped and restarted.

Rigor note (see agent/tools/run_tests.py): this only re-runs whatever test command
the model itself claims verifies the fix, against the working tree the agent
actually has. It cannot see the hidden gold FAIL_TO_PASS tests.
"""
from __future__ import annotations

from agent.tools.base import ToolResult
from agent.tools.submit import SubmitTool


class VerifyingSubmitTool(SubmitTool):
    input_schema = {
        **SubmitTool.input_schema,
        "properties": {
            **SubmitTool.input_schema["properties"],
            "test_command": {
                "type": "string",
                "description": (
                    "The test command that verifies this fix, e.g. "
                    "'pytest tests/test_foo.py -k test_bar'. Re-run before accepting submission."
                ),
            },
        },
        "required": ["summary", "test_command"],
    }

    def run(self, summary: str = "", test_command: str = "") -> ToolResult:
        if not test_command.strip():
            return ToolResult(
                content=(
                    "error: submit requires test_command — run the relevant test(s) with "
                    "run_tests first, then pass that same command here so it can be re-verified "
                    "before submitting."
                ),
                is_error=True,
            )

        test_result = self.sandbox.exec(test_command)
        if test_result.exit_code != 0:
            output = (test_result.stdout + "\n" + test_result.stderr).strip()
            return ToolResult(
                content=(
                    f"error: self-verification failed — `{test_command}` exited "
                    f"{test_result.exit_code}, not submitting.\n{output[-4000:]}"
                ),
                is_error=True,
            )

        return super().run(summary=summary)
