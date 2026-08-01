# PLIMSOLL-MAP.md

What plimsoll actually implements, at the pinned commit `c4616ea6c7fad38e7082ef41bbf47cdf1b7f78c5`.

This is the plimsoll half of the evidence base. Every mechanism below carries at
least one `<absolute-path>:<line>` citation into the read-only subject tree at
`/home/edward/Projects/scratch/comparison-subject-plimsoll`, read in place. Nothing
here is a claim about any reviewed agent; those pairings are made in `AXES.md` and
`COMPARISON.md`. The last section records what plimsoll's own `LATER.md` says is
missing, so the gap axes are drawn from plimsoll's own prose rather than inferred.

**Shape of the tree.** 191 non-`.git` files: 30 modules under `plimsoll/`, 43 test
modules under `tests/`, top-level design docs (`SPEC.md` at 1375 lines in 16
sections, `SCHEMA.md` in 3 sections, `PLAN.md`, `core-plan.md`, `core-plan-1b.md`),
the two operator-facing ledgers `LATER.md` and `BLOCKED.md`, plus `notes/`, `wiki/`
and `scripts/`. The `.fractal/` directory is the harness that *built* plimsoll, not
plimsoll's own implementation, and is excluded throughout.

---

## 1. The per-item loop: PREPARE, EXECUTE, COMMIT, a fresh session per step

The unit of work is one checklist item driven through exactly three steps, each in
a new session.

> """Per-item loop — PREPARE → EXECUTE → COMMIT, fresh session per step (core-plan #11).

`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/loop.py:1`

`run_step` at `/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/loop.py:478`
is "One fresh session: payload in, final text out, bounds enforced"; `run_item` at
`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/loop.py:913`
drives one ready item through the three steps and returns its final state.

Tool grants are per step, and COMMIT is deliberately given none:

> COMMIT gets no tools at all: the harness makes the git commit mechanically,
> and a session that can still mutate the worktree after verify passed would
> invalidate the verify it is reporting on.

`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/loop.py:271`

PREPARE gets `read_file`, EXECUTE gets `read_file` and `write_file`, COMMIT gets the
empty tuple.

## 2. The step payload is data, and it is the only channel into a step

`StepPayload` at
`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/loop.py:158`
is "Everything a step's session will ever see, as data", with one step-specific
`carry` field and, explicitly, "no transcript field on purpose".
`assemble_payload` at
`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/loop.py:239`
is "The one payload constructor — a step cannot receive what this omits", so the
set of things a step can know is closed by construction rather than by convention.

## 3. Pinned context, exempt from condensing

`PinnedContext` at
`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/loop.py:136`
is described as "SPEC.md §4's exempt-from-condensing set — present in every
payload": the goal, the current item and its state, its verify commands, and the
open blocked entries. `BlockedEntry` at
`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/loop.py:127`
is "One open blocked item, pinned so the loop cannot re-attempt a park".
The condenser at
`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/loop.py:342`
is keep-recent and preserves that pinned set, returning `(new, dropped)`.

## 4. A response ladder over provider failure

`_send_on_ladder` at
`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/loop.py:364`
is `turn.send()` "surviving SPEC.md §4's response ladder, cheapest rung first",
with `LadderRecord` at
`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/loop.py:306`
recording each action above rung 1 into the event stream. The seam's failure
taxonomy is typed rather than string-matched: `ContextOverflow` at
`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/turn.py:35`
is rung 2, `AuthFailure` at
`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/turn.py:45`
is rung 3, and `TransientBackendError` at
`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/turn.py:20`
is the retryable class.

## 5. Receipt-gated completion: the tick has a gate, and the gate can refuse

Nothing is marked done on a claim. `check_gate` at
`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/receipts.py:174`
walks every `verify_cmd` the item owns and returns one of six verdicts. Four of them
are refusals that a passing exit code cannot override:

> f"receipt for `{command}` is bound to tree {receipt_tree[:12]},"

`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/receipts.py:212`

The receipt is bound to a tree hash covering tracked, staged and untracked files
(`worktree_sha` at
`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/receipts.py:47`),
so a verify that passed over a different tree does not count. Two further checks are
anomaly detectors rather than pass/fail:

- assertion-count drop, parsed from the runner's own output by
  `parse_assertion_count` at
  `/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/receipts.py:77`,
  refused with "green over less ground is not green";
- a negative control that did not fail, refused with "a verify that cannot fail is
  not evidence".

`GateVerdict` at
`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/receipts.py:160`
records that `drop` and `control_passed` are anomalies where "retry cannot fix a
lying verify, so the loop parks sticky". `_tick` at
`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/loop.py:843`
is "The single path from verify-passed to done".

## 6. An explicit item state machine with a closed edge set

`_ALLOWED` at
`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/queue.py:53`
is the SPEC §3 transition diagram written out as a frozenset of edges, and
`_set_state` at
`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/queue.py:150`
is "The one state writer: validate the edge, update, emit item.state\_changed", so
an unlisted transition raises `InvalidTransition` rather than happening quietly.

Three outcomes are distinguished where most designs have two:

- `record_success` at
  `/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/queue.py:603`,
  "the ONLY clear of `consecutive_failures`";
- `record_failure` at
  `/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/queue.py:685`,
  which retries or trips the breaker at
  `effective_max_retries`
  (`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/queue.py:110`,
  default 2 at
  `/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/queue.py:43`);
- `record_precondition_unmet` at
  `/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/queue.py:812`,
  where "Exit 2: `verifying` → `blocked(sticky)`" is neither a pass nor a fail.

`abandon` at
`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/queue.py:903`
is open-runs-only and means a ruled-out approach, not a failure. `reclaim_stale` at
`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/queue.py:370`
returns expired claims to `ready` and records each dead attempt.

## 7. Findings as the currency of an open run, with typed refusals

`record_finding` at
`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/findings.py:109`
inserts the row, emits `finding.recorded`, and regenerates the file. The validations
are the interesting part, because they encode what counts as a ledger entry:

- `MissingObstruction` at
  `/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/findings.py:77`:
  "A ruled-out finding without its obstruction is not a ledger entry";
- `UnexpectedObstruction` at
  `/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/findings.py:81`;
- `MultilineClaim` at
  `/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/findings.py:85`;
- `AlreadySuperseded` at
  `/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/findings.py:93`:
  "Two heirs to one finding is an ambiguity, not a correction".

`write_findings` at
`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/findings.py:320`
regenerates `FINDINGS.md` whole under a provenance stamp, so the file is a rendering
of the database and never the authority.

The step prompt itself tells an open run's agent that findings exist, which is
generated from the payload rather than documented anywhere the agent might not read:

> "This run is judged on findings, not on ticked boxes. A result "

`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/loop.py:206`

The comment above `PinnedContext.mode` at
`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/loop.py:150`
records why: a live open run reported "established: nothing yet" while its agent had
written a 240-line `FINDINGS.md` by hand.

## 8. A frozen checklist, five fatal validations, and a dead-end ledger gating growth

`validate_checklist` at
`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/plan.py:247`
runs five validations in order (unique ids, resolving deps, no cycles, every agent
item carrying a verify command, `bears_on` non-empty on open runs, ordinal
topological). `freeze_checklist` at
`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/plan.py:541`
sets `frozen=1`, and `0 → 1` is the only permitted direction.

An open run may still extend its frontier, but only through a gate that reads the
dead-end ledger first. `ruled_out_ledger` at
`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/plan.py:724`
returns every ruled-out claim in recorded order, and `grow_frontier` at
`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/plan.py:736`
refuses in a fixed order: the preset withholding `auto_grow`, a closed run, a
statement that verbatim-matches a ruled-out claim (`RuledOutStatement` at
`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/plan.py:189`),
then the same five validations run over existing plus new together, "so growth gets
the same scrutiny as the freeze".

## 9. The interpretation step refuses a spec that cannot fail

`NoFalsifiableAcceptance` at
`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/interpret.py:137`
is raised when "No acceptance criterion carries a command — the spec cannot fail".
`RefusingHumanOverwrite` at
`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/interpret.py:141`
makes an existing unstamped file read-only: absence of a valid provenance stamp is
taken to mean a human wrote it. The stamp round-trips through `parse_stamp` at
`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/survey.py:58`,
and `survey` at
`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/survey.py:114`
inventories candidate documents classified by provenance before anything is written.

## 10. An append-only event stream that can detect its own corruption

`append_event` at
`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/events.py:80`
writes the row and the JSONL line under one `BEGIN IMMEDIATE` transaction, allocating
`seq` inside it, and appends with a single `O_APPEND` write so concurrent processes
cannot interleave partial lines. Event types are checked against a closed registry
before anything is written. `CorruptStream` at
`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/events.py:53`
is raised by `read_events` at
`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/events.py:144`
on "malformed line, truncation, or seq gap", so the record's integrity is checkable
and not assumed.

## 11. An executor seam: the harness owns the tool loop, or the delegate does

`select_executor` at
`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/executor.py:53`
picks `'loop'` when an API route is configured and `'delegate'` otherwise, as a pure
function of a passed mapping. `LoopExecutor` at
`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/executor.py:87`
forwards to `loop.run_step` verbatim. `DelegateExecutor` at
`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/executor.py:136`
shells out to `claude -p` and parses `--output-format json` itself specifically to
keep usage and cost that the upstream CLI wrapper drops. Its session scoping is
per item, not per step:

> Session scoping — why the seam carries ``item_id``: the steps of one

`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/executor.py:145`

Per-step freshness is explicitly conceded on the delegate path; per-item freshness
survives, and a retry never resumes a stale session. Failure on this path is an
answer rather than a crash: a non-zero exit, timeout, missing binary or unparseable
JSON returns a `StepResult` recording the failure, and the harness-side verify runs
outside the delegate regardless.

## 12. A safety envelope with one enforcement point per wall

- `agent_env` at
  `/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/safety.py:41`
  strips `ENV_BLOCKLIST` (`SSH_AUTH_SOCK`, at
  `/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/safety.py:38`)
  and never mutates its base, "so the blocklist has exactly one enforcement point".
- `delegate_env` at
  `/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/safety.py:74`
  additionally removes metered API keys and pins `commit.gpgsign=false` and
  `core.hooksPath=/dev/null` through `GIT_CONFIG_*`
  (`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/safety.py:65`),
  because the delegate invokes git itself.
- `sandboxed_argv` at
  `/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/safety.py:104`
  runs a command in a fresh user and mount namespace with `<root>/.env` bind-mounted
  from `/dev/null`, and the `&&` chain is fail-closed: if the mask cannot be applied,
  the command does not run. `sandbox_available` at
  `/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/safety.py:86`
  probes the kernel once per process rather than believing anything about the machine.
- `assert_not_main_checkout` at
  `/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/safety.py:128`
  refuses to run in the main checkout of a repo that has linked worktrees.
- `_resolve` / `PathEscapesRoot` at
  `/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/loop.py:103`
  refuse a tool path that resolves outside the worktree.

## 13. Bounds expressed in the unit the backend actually charges in

`ItemCeiling` at
`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/bounds.py:186`
carries a dollar cap only when the backend is metered, and a wall-clock bound
always:

> - ``cost_usd`` is the §5 dollar cap (3× the running median once

`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/bounds.py:192`

`item_ceiling` at
`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/bounds.py:238`
omits the dollar cap on a subscription backend rather than raising it to a large
number, "so there is no threshold left to trip on a fictional figure". The wall-clock
bound is 4 hours (`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/bounds.py:83`),
and the relative cap does not arm until 5 samples exist
(`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/bounds.py:51`).
Separately, `iteration_budget` at
`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/bounds.py:94`
grants `ceil(1.5 × items)` attempts per run and raises
`IterationBudgetExhausted` beyond it.

## 14. Operator observability, built as a first-class surface

- `render_progress` at
  `/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/progress.py:458`
  dispatches on run mode. The open rendering at
  `/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/progress.py:340`
  deliberately shows no percentage or estimate, "the denominator is invented by the
  thing being measured", and lists established and ruled-out findings with their
  evidence, excluding superseded ones while still reporting the count.
- `heartbeat_ttl` at
  `/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/progress.py:158`
  picks the TTL from the executor, because a delegate step is one blocking
  subprocess: 900s on the loop path
  (`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/progress.py:82`)
  against step-timeout plus that on the delegate path
  (`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/progress.py:83`).
- `_stale_suffix` at
  `/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/progress.py:257`
  marks "a live-sounding state that no live process stands behind", and
  `_last_commit_lines` at
  `/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/progress.py:220`
  omits rather than fakes the line when there is no repo or commit.
- A separate watcher process reads the same stream: `scan` at
  `/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/watcher.py:104`,
  `deliver` at
  `/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/watcher.py:229`,
  and `watcher_heartbeat_status` at
  `/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/watcher.py:294`,
  "the watch-the-watcher probe".

## 15. Detached operation, a run lock, and lifecycle verbs

`start` at
`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/detached.py:115`
spawns the loop and returns without waiting; `lock_path` at
`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/detached.py:66`
holds "the one mutual-exclusion mechanism", an flock, with the recorded pid treated
as informational only. `heartbeat_status` at
`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/detached.py:201`
returns `fresh` / `stale` / `missing`, and "stale is never quiet". `attach` at
`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/detached.py:272`
is a read-only log tail that does not disturb the loop.

Control is a file the loop polls between steps: `request_stop` at
`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/lifecycle.py:98`
finishes and commits the current item, `request_pause` at
`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/lifecycle.py:103`
abandons in-flight work and releases the claim, and `read_control` at
`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/lifecycle.py:108`
raises on unknown content rather than ignoring it. `end_run` at
`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/lifecycle.py:152`
is "the only path to an end", and `resume` at
`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/lifecycle.py:402`
takes no item or step argument because "the queue knows". The operator surface is
wired through the CLI at
`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/cli.py:292`
(`pause` / `stop`),
`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/cli.py:328`
(`resume`),
`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/cli.py:382`
(`finding`) and
`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/cli.py:468`
(`progress`).

## 16. Preflight and post-hoc checks around each item

- `required_binaries` at
  `/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/toolchain.py:188`
  statically parses a shell verify command for its head binaries (stripping
  arithmetic spans at
  `/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/toolchain.py:119`
  and heredoc bodies at
  `/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/toolchain.py:157`),
  `missing_binaries` at
  `/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/toolchain.py:263`
  reports the missing set, and `discharge_command` at
  `/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/toolchain.py:296`
  emits "The probe whose exit 0 is exactly what unblocks the parked item".
- `out_of_scope` at
  `/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/scope.py:42`
  reports which touched paths fall outside the item's declared scope patterns, read
  in authored order by `item_patterns` at
  `/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/scope.py:48`.
- `run_audit` at
  `/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/audit.py:248`
  audits the record itself over the commits since the last audit, with the COMMIT
  gate being a grep and not a model call (`devlog_mentions` at
  `/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/audit.py:122`),
  and appends rather than rewrites (`_append_blocked` at
  `/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/audit.py:240`).
- `check_stall` at
  `/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/stall.py:55`
  emits `stall.detected` when the last 3 completed attempts
  (`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/stall.py:39`)
  produced neither a finding nor a frontier narrowing. It is detection, never a stop.
  A ruled-out finding counts as a result, by design.

## 17. The environment is probed fresh every run, never cached

`probe` at
`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/environment.py:143`
is documented as "Observe the environment fresh. No cache, by design (§6)". A `Fact`
at `/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/environment.py:73`
carries the command that re-derives it, with a contract tying the probe's exit status
to the observation: absence must make its probe exit non-zero. Paths under volatile
roots (`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/environment.py:61`)
are marked unstable so a frozen verify does not name a path with an expiry date on it.

## 18. Autonomy as five independent flags, not a binary

`Preset` at
`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/presets.py:51`
is five booleans and nothing else; the four shipped bundles are at
`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/presets.py:65`.
The module credits the structure to a reviewed agent, which matters for the
comparison because it is plimsoll conceding prior art in its own source:

> ``[Plandex]``'s structure, adopted because it is cheap and right: the

`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/presets.py:3`

`auto_remote_write` is off in every shipped preset, and `AutonomyRefused` at
`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/presets.py:41`
is the typed refusal when a withheld action is asked for anyway.

## 19. State, migrations and the self-ignoring state directory

`state_dir` at
`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/db.py:43`
and `ensure_state_dir` at
`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/db.py:491`
create `.plimsoll` with a `.gitignore` whose contents are `*`, so harness state is
never swept into an item commit by `git add -A`. `MigrationWhileRunning` at
`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/db.py:507`
refuses a pending migration when a live foreign loop is detected rather than applying
it underneath a running process.

## 20. Determinism where a model could otherwise choose

Ids are derived, not generated: `item_id` at
`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/plan.py:236`,
`attempt_id` at
`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/queue.py:122`,
`receipt_id` at
`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/receipts.py:96`
and `finding_id` at
`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/findings.py:97`
all carry the same phrasing, "derived, deterministic, never model-chosen". The commit
itself is mechanical: `commit_item` at
`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/loop.py:669`
builds a subject citing the item id, "never model-chosen". A deterministic
`FauxBackend` at
`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/faux_backend.py:109`
returns scripted responses strictly in order for the end-to-end drivers.

---

## 21. What plimsoll's own `LATER.md` and `BLOCKED.md` record as missing

These are plimsoll's self-recorded gaps, at the pinned commit. They are the raw
material for the plimsoll-gap axes and are cited here so those axes rest on
plimsoll's own prose rather than on inference.

**Memory invalidation is not built at all, and plimsoll calls it the largest gap.**

> ## Memory invalidation is not built (SPEC.md §6) — the largest known gap

`/home/edward/Projects/scratch/comparison-subject-plimsoll/LATER.md:46`

There is no `plimsoll/memory.py`; the durable/volatile split, the probe command on
every volatile entry, and the re-probe at the first step of every run are specified
in §6 and absent. Confirmed against the tree: no such module exists in the 30 under
`plimsoll/`. Note the tension with section 17 above: the *environment* is probed
fresh, but there is no memory store to invalidate in the first place.

**Two safety nets exist and neither is connected to anything.** A spec audit against
the implementation recorded 15 divergences, of which plimsoll flags two as decisive:

> - **D1: the run ceiling is never set and `ceiling.alert` is never emitted.**

`/home/edward/Projects/scratch/comparison-subject-plimsoll/LATER.md:176`

> emitted, and `progress.py` contains no reference to stalls, so the

`/home/edward/Projects/scratch/comparison-subject-plimsoll/LATER.md:181`

D4 is the direct counterweight to section 16: `stall.detected` is emitted, and the
operator's progress window never shows it, so a stalled run looks identical to a
healthy one. D5 to D15 are enumerated at
`/home/edward/Projects/scratch/comparison-subject-plimsoll/LATER.md:192`
and include `LATER.md` and `BLOCKED.md` having no writers, the `assumption` table
having no writer, the declared transport seam being unused, negative controls being
optional, and `loop.py` being the god-file §11 forbids (it is 1452 lines, the largest
file in the tree).

**A frozen verify that is wrong has no correction path.**

> ## A frozen verify that is wrong has no correction path

`/home/edward/Projects/scratch/comparison-subject-plimsoll/LATER.md:202`

This is the cost side of section 8's freeze: a verify baked with a wrong constant
permanently blocks correct work, and the two shipped mitigations (PLAN told not to
bake in computed constants, plus a `verify.suspect` signal) do not fix it.

**The run preamble cannot be resumed.**

> ## The run preamble is expensive and cannot be resumed

`/home/edward/Projects/scratch/comparison-subject-plimsoll/LATER.md:80`

SURVEY, INTERPRET and PLAN are the one stretch with no checkpoint; a crash there
loses the interpretation an operator may already have read and accepted.

**Plimsoll names its own characteristic failure mode as unreachable machinery.**

> ## The failure mode of this codebase is unreachable machinery, not broken machinery

`/home/edward/Projects/scratch/comparison-subject-plimsoll/LATER.md:106`

Four instances in two days, each a mechanism correctly implemented, unit-tested, and
reachable by nothing. This is the reason section 7's prompt-level findings
instruction exists.

**A claim TTL resting on a premise the delegate path breaks.**

> ## `lifecycle.CLAIM_TTL_S` rests on the same wrong premise the heartbeat TTL did

`/home/edward/Projects/scratch/comparison-subject-plimsoll/LATER.md:133`

`CLAIM_TTL_S = 300`
(`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/lifecycle.py:59`)
against a delegate step timeout of 3600s
(`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/executor.py:132`);
plimsoll records that it does not bite today only because of a call-site accident.

**Smaller deferred items**, each naming where it should land:
`max_step_cost` at
`/home/edward/Projects/scratch/comparison-subject-plimsoll/LATER.md:6`,
startup validation of a cost cap below the observed median at
`/home/edward/Projects/scratch/comparison-subject-plimsoll/LATER.md:12`,
config for ladder rungs 3 and 4 at
`/home/edward/Projects/scratch/comparison-subject-plimsoll/LATER.md:17`,
git execution vectors still open through agent-writable `.git/config` at
`/home/edward/Projects/scratch/comparison-subject-plimsoll/LATER.md:23`, and lost
doc-audit sections not re-rendered at
`/home/edward/Projects/scratch/comparison-subject-plimsoll/LATER.md:39`.

**One `LATER.md` entry is stale at this commit and must not be used as a gap.**
The entry at
`/home/edward/Projects/scratch/comparison-subject-plimsoll/LATER.md:34`
says the delegate pins no `--model` and runs on whatever the CLI default is. At
`c4616ea` the code does pin one:

> model: str = "opus"

`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/executor.py:165`

with a comment recording exactly the failure the `LATER.md` entry describes. The gap
was closed and the note was not retracted, so `LATER.md` is a lagging record and
every gap taken from it is checked against the tree before use.

**`BLOCKED.md` records one item built but never ticked.**

> - **Status:** built; `scripts/smoke_live.sh` executed 2026-07-29 and exited

`/home/edward/Projects/scratch/comparison-subject-plimsoll/BLOCKED.md:10`

Exit 2 means preconditions unmet, so nothing was asserted and the item is not ticked.
This is section 6's `record_precondition_unmet` path visible in the operator record.

---

## Method note

Every line number above was produced by reading the cited file at
`c4616ea6c7fad38e7082ef41bbf47cdf1b7f78c5` and printing the cited line, not by
recalling it. The subject tree was read in place by absolute path and never written,
copied or checked out; `MANIFEST.sha256` in this run root verifies that.
