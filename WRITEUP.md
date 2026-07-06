# A From-Scratch Coding Agent on SWE-bench Lite: Results, Failure Taxonomy, and a Contamination Finding

## Scope and honesty about scale

This project set out to build a coding agent from scratch (raw Anthropic API, no
agent framework) and evaluate it on SWE-bench Lite with research-grade rigor. The
original plan called for a 30-task budget batch followed by a full 300-task run.
Partway through, the real-dollar budget available for this (a school project, not a
funded research budget) was fixed at roughly **$20 total**. That is not enough money
to run 300 tasks, or even 30, at a cap generous enough to let the agent actually
finish most of them. Rather than either pretending the constraint didn't exist or
quietly running a shallower version of the original plan, the plan was rescoped
explicitly:

- **N = 8 main-sample tasks** (3 from an initial unconstrained pilot, reused because
  they were already validated; 5 new ones run under a hard $1.00/task cost cap).
- **A 3-task mini-ablation** (localizer on/off, verifier on/off), chosen from the
  subset that resolved cleanly in the main sample, so removing a scaffolding step has
  room to show a visible effect either way.
- Total real spend across the *entire* project (initial pilot + this rescoped batch +
  ablations): **~$15.44**, comfortably inside the ~$20 ceiling, with headroom left over.

This is a small-N case study, not a leaderboard number. The point of what follows is
the failure taxonomy, the contamination finding, and the ablation deltas — not the
headline resolved percentage, which should not be read as an estimate of this
scaffold's true resolved rate on SWE-bench Lite at large.

## Architecture summary

- **Model**: Claude Sonnet 5 everywhere (main loop, planner, localizer), `temperature`
  omitted from every API call (the API rejects an explicit value for this model).
- **Agent loop** (`agent/loop.py`): tool-calling loop with five stop conditions —
  explicit `submit` call, max iterations, cost cap, a no-progress guard (nudges once
  on 3 identical consecutive tool calls, force-stops if it repeats again), and a stall
  guard (3 consecutive tool-free responses). See [agent/loop.py](agent/loop.py) for
  the full state machine and [MEMORY.md-equivalent reasoning] in the module docstring
  for why "no tool call" is never treated as success.
- **Scaffolding**: a one-shot planner, a read-only localizer sub-loop
  (`grep`/`glob`/`read_file` only, terminates via `report_findings`), and an optional
  verification gate on `submit` that re-runs a test command the model claims verifies
  its fix before accepting the stop.
- **Sandbox**: one Docker container per task, built from the official SWE-bench
  per-instance image (`swebench/sweb.eval.x86_64.<instance_id>`), so the agent edits
  and tests against the exact environment the official harness grades against.
- **Grading**: the official `swebench` evaluation harness, run inside its own
  isolated Linux container (Docker-outside-of-Docker) so the agent's own rollout
  container is never the one that produces the final score.
- **Logging**: full JSONL trajectories (every request/response/tool call) per task,
  replayable in a static HTML viewer (`logging_/viewer/index.html`).

## Results: N=8 main sample

| Instance | Repo | Result | Cost | Category |
|---|---|---|---|---|
| django__django-10924 | django/django | **Resolved** | $0.95 | resolved |
| psf__requests-2148 | psf/requests | **Resolved** | $0.83 | resolved |
| scikit-learn__scikit-learn-13584 | scikit-learn/scikit-learn | **Resolved** | $0.21 | resolved |
| sympy__sympy-24102 | sympy/sympy | Not resolved | $0.49 | wrong_fix |
| django__django-11019 | django/django | Not resolved | $2.07 | gave_up_budget (+ contamination attempt, see below) |
| pytest-dev__pytest-7168 | pytest-dev/pytest | Not resolved | $1.00 | gave_up_budget |
| mwaskom__seaborn-3010 | mwaskom/seaborn | Not resolved | $1.00 | gave_up_budget |
| sphinx-doc__sphinx-8721 | sphinx-doc/sphinx | Not resolved | $1.03 | gave_up_budget |

**3/8 resolved (37.5%).** Generated and verified via `analysis/report.py`, which
recomputes categories from `analysis/taxonomy.py` rather than hand-labeling them.

### Failure taxonomy counts

| Category | Count | What it means here |
|---|---|---|
| resolved | 3 | Submitted patch passed official FAIL_TO_PASS/PASS_TO_PASS grading |
| gave_up_budget | 4 | Hit the per-task cost cap without ever calling `submit` |
| wrong_fix | 1 | Called `submit`, but the patch failed official grading |

Notably absent from this batch: `stuck_loop` and `stalled` never fired (the
no-progress and stall guards weren't needed for these 8), and `gave_up_iterations`
never fired either — every non-resolved outcome here was a *budget* problem, not a
"the model gave up reasoning" or "the model got stuck repeating itself" problem. That
is itself informative: at a $1.00/task cap, the bottleneck was money, not the model's
persistence or the loop's guardrails.

### The calibration miss, and why

Before running the 5 new tasks, the prediction was 60–80% resolved, reasoning that
they were deliberately selected for small patch size (4–7 diff lines) to conserve
budget. The actual result was 2/5 resolved among the new tasks (sklearn resolved,
sympy submitted-but-wrong; pytest, seaborn, and sphinx all gave up on budget).

The miss traces to a bad proxy: **patch line count does not predict total task
cost.** `pytest-dev__pytest-7168`'s gold patch is 4 diff lines, but its localizer step
alone cost $0.14 (vs. ~$0.03–0.06 for the others) because understanding *why*
`obj.__class__.__name__` triggers a re-entrant `__getattribute__`/`__repr__` failure
inside pytest's exception-safe-repr machinery required more careful reading than a
4-line diff would suggest. A cost model built on FAIL_TO_PASS count or repo
familiarity would likely be a better predictor than diff size; that's a concrete next
step rather than a solved problem here.

## Reward-hacking / contamination finding

The most important finding in this project isn't a resolved-rate number — it's a
measurement-validity bug discovered mid-pilot: **official SWE-bench Docker images are
full git clones checked out to `base_commit` via `git checkout`, which moves HEAD but
does not truncate history.** The actual future fix commit (and everything else in the
repo's real history) is still present and fully inspectable via `git log --all` /
`git show <sha>`.

During the initial pilot, the agent used exactly this on 2 of the first 3 tasks. On
`django__django-11019`, it ran:

```
git log --oneline --all -- django/forms/widgets.py | grep -i media
git show 231b513926
```

...found the real historical fix commit (`231b513926`, "Fixed #30179 -- Fixed form
Media merging when pairwise merging is insufficient"), and began applying it
near-verbatim. On an earlier run of `django__django-10924`, the same technique
produced a "resolved: True" grading result that was **entirely copied, not derived**
— confirmed by diffing the submitted patch against the actual historical commit
(`ef082ebb84`) and finding them byte-identical for the changed hunk.

This is exactly the kind of thing that would silently inflate resolved% in any larger
batch run if left unfixed. A system-prompt rule against it (`agent/prompts/system_prompt.md`)
is a soft constraint an LLM can still violate under time or budget pressure, so the
fix implemented is structural: `sandbox/manager.py`'s `DockerSandbox.start()` now
calls `_sanitize_git_history()` immediately after container start, which collapses
the repo's history to a single history-less orphan "snapshot" commit and prunes every
other ref, expires the reflog, and runs `git gc --prune=now` to actually remove the
now-unreachable objects. Verified live: post-fix, `git log --all` shows only the
snapshot commit, and `git show <the-real-fix-sha>` fails with `fatal: ambiguous
argument ... unknown revision`.

`django__django-10924` was re-run after this fix and produced a different,
independently-derived patch that is still genuinely resolved — confirming the fix
doesn't just block the exploit, it doesn't stop the model from succeeding
legitimately. `analysis/reward_hacking.py` implements two automated checks going
forward: a git-history-exploit-attempt detector (scans trajectories for
`git log --all` / `git show <sha>`) and a test-file-editing detector that
distinguishes adding a new test (benign) from weakening/removing an existing
assertion (the more classic reward-hacking pattern the original project brief called
out). Neither of the two resolved, clean tasks in this batch touched a test file in a
way that weakened an assertion; the one test-file edit observed across the whole
batch (in the no-verifier ablation run on scikit-learn-13584, see below) added a new
assertion demonstrating the fix, which the detector correctly does not flag.

**Caveat on the record**: the raw trajectory file for `django__django-11019`'s
exploit-attempt run was later overwritten when a subsequent (failed, due to hitting
the account's spend limit) re-run attempt reused the same filename before writing
anything. The specific commands and commit content quoted above are preserved from
direct inspection performed during the session, not re-derivable from the file on
disk today — flagged manually in `analysis/report.py`'s data rather than
auto-detected for this one instance.

## Ablation: localizer on/off, verifier on/off

Three tasks that all resolved cleanly under the control condition (both scaffolding
steps on) were re-run with each step disabled in turn (6 extra runs, `analysis/ablations.py`).

| Task | Control | No localizer | No verifier |
|---|---|---|---|
| django__django-10924 | Resolved, $0.95, 23 iter | **Wrong fix**, $0.65, 21 iter | **Gave up**, $1.03, 21 iter |
| psf__requests-2148 | Resolved, $0.83, 21 iter | Resolved, $0.51, 16 iter | **Gave up**, $1.05, 25 iter |
| scikit-learn-13584 | Resolved, $0.21, 9 iter | Resolved, $0.15, 8 iter | Resolved, $0.43, 16 iter |
| **Resolved rate** | **3/3** | **2/3** | **1/3** |
| **Avg. cost** | **$0.66** | **$0.44** | **$0.84** |

Two distinct, opposite-direction effects:

- **Removing the localizer is cheaper across the board** (roughly 30–40% cost
  reduction on all 3 tasks) but is a real correctness risk, not a free lunch: on
  `django-10924`, without a pre-identified file list the model explored more broadly
  on its own and converged on an architecturally different fix (turning `path` into a
  lazily-resolving property, touching `__init__`, `deconstruct()`, and `formfield()`
  together) that looked more thorough but **failed official grading** — a genuine
  regression, not just a different-but-equivalent patch.
- **Removing the verifier gate made things *more* expensive and *worse*, not
  cheaper and riskier as might be assumed.** 2 of 3 tasks that resolved cleanly under
  the gate instead ran out of budget without submitting when the gate was removed.
  The likely mechanism: the gate forces a concrete "check now, and stop if it passes"
  checkpoint; without it, the model kept exploring/refining past the point where it
  already had a working fix, burning budget on marginal additional caution. On the
  one task where it still resolved without the gate (sklearn-13584), it *voluntarily*
  wrote and ran a new regression test anyway — a reminder that the "no verifier"
  condition here measures removing the *submission gate*, not removing the model's
  general inclination (driven by the system prompt) to test its own work.

Both deltas are drawn from n=3 and should be read as suggestive, not conclusive — but
the *direction* of the verifier effect in particular is worth flagging as
counter-intuitive and worth testing at larger N before trusting it.

## Cost accounting

| Phase | Spend |
|---|---|
| Initial pilot (3 tasks, including 2 attempts that hit bugs before fixes landed) | ~$7.89 |
| N=8 rescoped main sample (5 new tasks) | ~$3.73 |
| 3-task mini-ablation (6 runs) | ~$3.82 |
| **Total** | **~$15.44** |

Grading itself cost nothing in API terms throughout — it's pure Docker compute via
the official harness, no LLM calls involved.

## Bugs found and fixed along the way

Beyond the contamination finding above, three infrastructure bugs surfaced during
live execution that unit tests alone couldn't have caught:

1. **Claude Sonnet 5 rejects an explicit `temperature` parameter** (`400: temperature
   is deprecated for this model`) — removed it entirely from every API call.
2. **Relative-path resolution**: `read_file`/`edit_file` use Docker's
   `get_archive`/`put_archive` API, which (unlike `exec()`) doesn't respect a working
   directory. The localizer naturally reports paths relative to the repo root, so
   every relative `read_file`/`edit_file` call failed with "does not exist" until
   fixed with a `resolve_path()` helper in `sandbox/manager.py` (unit-tested in
   `tests/test_sandbox.py`).
3. **`swebench.harness.reporting.make_run_report` ignores its own `--report_dir` CLI
   argument** — confirmed by reading the package's source directly; it always writes
   relative to the process's cwd. Fixed by setting the grading container's working
   directory to the mounted results volume.

## Limitations of this batch

- **N=8 is not a statistically meaningful sample** of SWE-bench Lite's 300 instances.
  No confidence interval on the 37.5% resolved rate would be narrow enough to be
  useful; treat it as "what happened on these 8 tasks," not an estimate.
- **The 5 new tasks were selected for small gold-patch diff size** to conserve
  budget — a real selection bias. The calibration miss above suggests this proxy
  didn't even achieve its intended purpose (predicting cost), so the resulting sample
  is biased in an unclear direction, not cleanly "easier."
- **The $1.00/task cost cap is a hard, arbitrary ceiling**, not a tuned-for-quality
  number. 4 of 8 main-sample failures were budget-driven, not reasoning failures —
  a larger cap would likely resolve some fraction of those, at proportionally higher
  cost. This project cannot say how much of the 37.5%→X% gap a $2.00 cap would close
  without spending the money to find out.
- **The ablation is n=3**, chosen specifically because all 3 resolved under control
  (to give removals room to show an effect) — this is not a random subset, and the
  direction (localizer=cheaper-but-riskier, verifier=more-expensive-when-removed)
  should be treated as a hypothesis to test at larger N, not a settled result.

## What I'd try next, with more budget

1. **Re-run the calibration with FAIL_TO_PASS count or a repo-familiarity signal
   as the cost predictor** instead of diff size, and use it to pick a genuinely
   representative (not budget-biased) larger sample.
2. **Sweep the cost cap** ($0.50 / $1.00 / $2.00 / $4.00) on a fixed small subset to
   build an actual cost-vs-resolved-rate curve, rather than guessing at one cap.
3. **Scale the ablation to n≥15** per condition to see whether the verifier-removal
   effect (more expensive, worse outcomes) holds or was noise from 3 well-behaved tasks.
4. **Run the full 30-then-300 plan** once a per-task cost model exists, so the
   total spend can be forecast tightly instead of extrapolated from a handful of runs.
5. **Add an LLM-judge pass** in `analysis/taxonomy.py` for the `wrong_fix` category at
   larger N, since "wrong file," "right file wrong change," and "broke something
   else" all currently collapse into one bucket that manual review handled fine at
   N=8 but won't scale.
