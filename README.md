# swe-bench-agent

A coding agent built from scratch on the raw Anthropic API (no agent framework),
evaluated honestly on SWE-bench Lite. The point of this repo is measurement rigor:
reproducible runs, an explicit failure taxonomy, reward-hacking detection, and real
ablations — not just a leaderboard number.

See [`docs/plan.md`](docs/plan.md)-equivalent context in this README and inline
module docstrings for design rationale; the full build plan is summarized below.

## Setup

```bash
python -m venv .venv
. .venv/Scripts/activate   # Windows Git Bash; use .venv\Scripts\Activate.ps1 in PowerShell
pip install -e ".[dev]"
cp .env.example .env        # fill in ANTHROPIC_API_KEY
```

Docker must be running locally — each SWE-bench task runs in its own container using
the **official SWE-bench prebuilt per-instance images**, so the agent edits/tests
against the exact environment the official harness grades against.

## Repo layout

- `agent/` — the agentic loop, LLM wrapper, context management, tools, scaffolding
  (planner/localizer/verifier). Pure logic, mockable without Docker or a live API.
- `sandbox/` — Docker lifecycle: one container per task.
- `harness/` — wraps the official `swebench` package's evaluation entrypoint; runs
  single tasks or batches; tracks cost.
- `logging_/` — JSONL trajectory writer + a static HTML+JS replay viewer.
- `analysis/` — failure taxonomy, reward-hacking detector, ablation runner, report generator.
- `configs/model.yaml` — pinned model id, temperature, token budgets, loop caps. Any
  run's config should be reproducible from this file plus the recorded dataset revision.
- `tasks/handpicked_3.json` — the 3 pilot instances and why they were chosen.
- `data/` — trajectories, patches, and result JSON per run (gitignored; regenerate via harness).

## Reproducibility notes

- Model: `claude-sonnet-5`. No `temperature` field — the API rejects an explicit
  value for this model ("temperature is deprecated for this model"), confirmed live.
- Prompts are checked into `agent/prompts/` as files, not inline Python strings.
- Dataset revision is pinned in `configs/model.yaml` once fetched.
- The agent's own test runs (self-verification) never touch the gold `FAIL_TO_PASS`
  tests — those often don't exist in the pre-PR checkout at all. Grading always runs
  in a *fresh* container via the official harness, never in the dirty worker container
  the agent used during rollout.
- Every task's git history is sanitized to a single history-less snapshot commit at
  container start (`sandbox/manager.py`'s `_sanitize_git_history`) — official
  SWE-bench images retain full git history past `base_commit`, which otherwise lets
  the agent find and copy the real fix via `git log --all` / `git show <sha>` instead
  of deriving it. See [WRITEUP.md](WRITEUP.md) for how this was discovered.

## Status

Complete for the current budget scope: agent core, Docker sandbox, logging/viewer,
scaffolding (planner/localizer/verifier), and the official grading harness are all
built and validated end-to-end. Evaluated on an N=8 case study (not the originally
planned 30-then-300 run — rescoped to a ~$20 total budget) plus a 3-task mini-ablation
(localizer on/off, verifier on/off). **See [WRITEUP.md](WRITEUP.md) for the full
results table, failure taxonomy, the git-history contamination finding, and ablation
deltas** — that document is the actual deliverable; this README is just orientation.
