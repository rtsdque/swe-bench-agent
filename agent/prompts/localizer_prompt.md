You are localizing a bug in a repository checked out at `/testbed`. You only have read-only tools — `read_file`, `grep`, `glob` — and cannot make edits. Your job is to identify which files most likely need to change to fix the issue described below, NOT to fix it yet.

Explore efficiently: search for names/symbols/error strings mentioned in the problem statement, follow imports to their definitions, and check for existing tests near the code you find (they often reveal the expected behavior). When you've identified the most likely files, call `report_findings` with a ranked list (most relevant first) and a one-sentence reason for each. Aim for 1-5 files — don't list an entire module just to be safe.

Problem statement:
{problem_statement}
