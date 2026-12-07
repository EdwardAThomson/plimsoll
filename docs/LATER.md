# Later

Wanted-but-not-in-scope for Phase 1a. Each entry names the core-plan item it
was noticed under and where it should land instead of the 1a diff.

- **`max_step_cost` (4× running median step cost).** SPEC.md §5 names it
  alongside the item cap, but core-plan #14's text bounds *items*, not steps.
  The seam is ready — `loop.run_item` already checks spend after every
  `run_step` — a step cap only needs `bounds.step_cost_cap()` and a check
  against the single step's usage instead of the running total. Belongs with
  whatever phase picks up §5 in full (or #18 if the safety envelope claims it).
- **Startup validation: a cost cap set below the observed median is a
  configuration error** (SPEC.md §3/§5, "the harness says so at startup").
  There is no startup surface in 1a until the run driver exists; wire it where
  `plimsoll start` (#16b/#19) assembles the run, using
  `bounds.item_cost_cap()` against the configured value.
- **Run-driver config for ladder rungs 3–4.** 1b-14 ships the mechanism —
  `LoopExecutor(rotate=..., fallback=...)`, both optional, exercised in
  `tests/test_response_ladder.py` — but no 1b item gives the operator a
  config surface (credential list, fallback model) that populates them at
  `plimsoll start`. SPEC.md §4 notes fallback "is a config list rather than
  an integration"; wire it where the run driver assembles the executor.
- **Config-driven git execution vectors on agent-writable repos.** Item 18
  closed the hook vector on the mechanical commit (`core.hooksPath=/dev/null`
  in `loop._git`) and strips `SSH_AUTH_SOCK` from every harness-side git
  subprocess, but repo config under `.git/config` is agent-writable and git
  can be told to execute commands from it (`core.fsmonitor` fires on
  `git add`, which `receipts.worktree_sha` runs; `core.sshCommand`,
  `credential.helper`, filters). Full closure means pinning
  `GIT_CONFIG_*`/`-c` overrides for those keys, or running the receipts-side
  `git add` inside the sandbox too. Not owed by any Phase 1a verify clause.

- **`DelegateExecutor` pins no `--model`.** The delegate runs on whatever the
  operator's CLI default is — the 1b-3 smoke landed on
  `claude-haiku-4-5-20251001`. No 1b item owns model selection for the
  delegate; if step quality on the delegate path matters, add a `model` field
  that maps to `claude -p --model`.

- **Lost `## Doc audit` sections are not re-rendered into BLOCKED.md.** The
  audit's append is uncommitted until the next item's commit sweeps it, so a
  retry's worktree reset reverts it. The event stream keeps the findings
  (`audit.ran` carries them, SCHEMA.md §3), so a follow-on could re-render the
  lost sections into BLOCKED.md from the stream after a reset. Noticed under
  1b-13; the durable record is intact either way, only its rendering is lost.

## Memory invalidation is not built (SPEC.md §6) — the largest known gap

There is no `plimsoll/memory.py`. The durable/volatile split, the probe
command carried by every volatile entry, and the re-probe at the first step of
every run are all specified in §6 and absent from 1a and 1b.

This is the one fractal failure the harness does not yet defend against, and
the assessment calls it fractal's single systemic design flaw: the node probed
for Docker, found none, wrote *"Do not re-derive this each iteration, and do
not try to install Docker"* into its own memory, and believed itself for eleven
hours after Docker was installed — ~$77 of elaborate workarounds for a command
it could by then have run.

It does not bite a single short run, which is why 1a and 1b got away without
it. It bites the moment the same project is run repeatedly — which is exactly
the `llm-brain-demo` rebuild that Phase 2 exists to do. Build it before that
comparison, not after.

A cached *negative* capability is the expensive kind: it does not stop the
build, it silently redirects it into workarounds, and every workaround looks
like diligence in the log. Nothing reads as wrong.

> **Built, 2026-08-04.** Schema v22 adds `plimsoll/memory.py`: the
> durable/volatile split (`probe`/`observation`/`memo`), a probe command
> carried by every volatile entry, and re-probe at the first step of every run
> plus at the two consequence points a running loop can actually reach (the
> toolchain preflight's park decision, `plimsoll finding`'s `ruled_out` gate).
> Full account in `notes/memory-design.md`'s dated amendment and
> `docs/ROADMAP.md` §7; merged to `main` at `ac34d86`. Left open by this build,
> each now filed below in its own right rather than under this heading:
> `memory.contradicted` renders nowhere under `progress`; neither `memo` nor
> `assumption` carries a citation edge back to the `probe` that justified it;
> and `register_probe`'s upsert has no host identity, so two hosts sharing one
> `state.db` (see "The harness does not know what machine it is on" — a
> different gap, RAM/CPU rather than identity) could silently overwrite each
> other's probe command.

## `memory.contradicted` fires and is rendered nowhere

Noticed 2026-08-04, on review of the just-built memory store (schema v22).
`plimsoll.memory.observe` emits `memory.contradicted` with `{probe, was, now}`
when this run's reading differs from the newest prior observation of the same
probe — the event the whole design exists to make legible, per SCHEMA.md §3's
own rule that an alerting condition not visible in a rendering cannot be acted
on. Nothing reads it back. `progress._alarms` (`plimsoll/progress.py:356`) is
where the two existing alarms of this shape already live — `run.exhausted` and
`stall.detected`, each a `SELECT ... type = '...' ORDER BY seq DESC LIMIT 1`
plus a rendered line — and is the obvious site for a third. Small: no schema
change, no new call site, one query and a few lines of rendering.

## Neither `memo` nor `assumption` can say which `probe` justified them

Noticed 2026-08-04, on review of the memory store (schema v22).
`notes/memory-design.md` §4.5 named this the unresolved half of contradiction
handling: when a probe's value changes, nothing can find the memos or
assumptions that were written on the strength of the old value, because
finding those dependents means knowing which rows cited which probe, and
neither table has the column. Confirmed against the actual DDL
(`plimsoll/db.py`): `memo` has `evidence`/`obtained_by` (free text) and no
`probe_id`; `assumption` predates this build entirely and has no citation
column of any kind, to a probe or to anything else.

Without it, `memory.contradicted` can only ever flag that *a* probe changed,
never which decisions downstream of it are now suspect — the "flag, do not
repair" recommendation the build shipped with is the honest ceiling given
this gap, not a separate conservatism. Closing it needs a schema decision
(v23): a nullable `probe_id` column on `memo` at minimum, written at record
time by whatever call site knows it consulted the index; `assumption` is the
harder case, since it is written only by INTERPRET in the preamble, before
most probes have consequences yet to cite.

## `register_probe`'s upsert has no host identity

Noticed 2026-08-04, while building the memory store (schema v22). `state.db`
is rooted in the target repository and shared by every `plimsoll run`
invoked against it (SCHEMA.md §1's 2026-08-04 amendment), which is what lets
a `global`/`project`-scoped `probe` or `memo` outlive one run. `probe_id` is
deterministic on `(scope, name)` alone, so `register_probe`'s
`ON CONFLICT ... DO UPDATE SET command = excluded.command` has no way to tell
"the same host re-registering the same probe" from "a different host with a
different command for the same-named capability" — the second silently wins.

Judged low priority, not fixed: the scenario requires two machines pointed at
one `state.db`, which nothing today does or documents as a supported
deployment, and `environment.py` already normalizes volatile paths to bare
command names specifically to make the recorded command portable across
hosts, so the two writers would usually agree even if it happened. Distinct
from "The harness does not know what machine it is on" below, which is about
RAM/CPU capacity facts, not row identity. If `plimsoll run` is ever pointed
at a shared filesystem from more than one host, `probe_id` is where to add a
host component — which changes its determinism/idempotency contract and is a
schema decision, not a patch.

## INTERPRET and PLAN need a `Backend`, which §16 got wrong

Recorded 2026-07-29 while building the entry point. §16 claimed INTERPRET and
PLAN "work fine over the CLI because they need `str -> str`". They do not —
both validate a *tool call* (`emit_spec`, `emit_checklist`), so both need a
`Backend`, and the delegate path had none. `delegate_backend.DelegateBackend`
now covers it by asking `claude -p` for the arguments as a lone JSON object and
synthesizing the `ToolCall`. That is structured output over a text channel; it
is safe only because both call sites already validate every field. If a
stronger channel is ever needed, that is where to look.


## The run preamble is expensive and cannot be resumed

Found 2026-07-30, by a power cut. Run `r_abe87faeb35f` had completed SURVEY
and INTERPRET and written `SPEC.md` and `ASSUMPTIONS.md`; the machine died
inside PLAN. What survived was zero items, zero events, no commit, and a `run`
row with nothing under it. The whole preamble had to be paid again.

SURVEY → INTERPRET → PLAN is the one stretch of a run with no checkpoint in
it. Every later interruption is cheap because the frozen checklist and the
per-item commits are on disk: `detached.main --run-id` picks the run back up
and the queue hands out the next unclaimed item. Before the freeze there is
nothing to pick up — PLAN emits the entire checklist in a single tool call, so
it has either happened or it has not.

The obvious repair is to commit `SPEC.md` and `ASSUMPTIONS.md` as soon as
INTERPRET returns rather than waiting for `_commit_preamble` after PLAN, and
to let `plimsoll run --run-id <existing>` resume from whichever preamble stage
last completed. That saves the INTERPRET call and, more importantly, saves the
*interpretation* — the artifact SPEC.md §1 asks the operator to read before
anything else. Re-running INTERPRET does not reproduce it, it produces a new
one, so an operator who has already read and accepted a spec loses that
acceptance to an unrelated crash.

Not urgent while runs are short. It gets worse in proportion to how long the
preamble takes, and PLAN is the most expensive single call in the system.

## The failure mode of this codebase is unreachable machinery, not broken machinery

Recorded 2026-07-31, after it happened four times in two days. Every instance
looks the same from the inside: a mechanism designed carefully, implemented
correctly, covered by passing tests, and reachable by nothing.

- `lifecycle.pause`/`resume` existed with no CLI subcommand, so a detached run
  could not be paused by the operator it was built for.
- `findings.record_finding` had a table, a renderer, a `progress` section and
  a `stall` check reading its event. Its only caller was the e2e driver.
- After `plimsoll finding` shipped, no run used it, because
  `StepPayload.render` never told the agent it existed.
- `toolchain.required_binaries` was fixed three times for three different
  parse bugs, each of which had passing unit tests over the function and no
  test over the path a real verify takes to reach it.

The unit tests pass in every case, which is why this is not caught. They test
the mechanism against a caller the tests supply themselves. What is missing is
a test that starts where a real caller starts — the CLI argv, the rendered
prompt, the run row — and asserts the mechanism is reached.

The cheap partial defence: for any feature with an operator or agent surface,
one test that drives it through `cli.main(argv)` or asserts the instruction
appears in `assemble_payload(...).render()`. `tests/test_cli_findings.py` and
`test_an_open_run_is_told_how_to_record_a_finding` are the pattern. Neither is
a substitute for asking, at review time, *what invokes this?*

**2026-08-01: seven further instances, all fixed that day.** Each is later than
`6da814b`, the commit that wrote this section, so none of them is a restatement
of the four above. Each was confirmed against this tree before being listed
here; the long form, with a path:line and a quoted line per instance, is in
`parts/i_e68b2d64f205/unreachable-evidence.md`.

- `6bad5e5` reached the exhausted-queue exit. `lifecycle.run_loop` had always
  distinguished "nothing ready" from "everything done", and had always returned
  the string "blocked" to its caller and nothing else: no event, no run-row
  change, no file. The operator's window read as quiet rather than dead. The
  `progress` banner and the BLOCKED.md regeneration now read it back.
- `6bad5e5` also reached `stall.detected`, emitted since the stall detector
  shipped and read by nothing. `progress.py` contained no reference to stalls,
  so a stalled run and a healthy one looked identical to the operator. This is
  the spec audit's D4, recorded below as open and closed by that commit.
- `2657651` reached the `parallel` declaration. The column and the batching
  that honours it had landed twenty-five minutes earlier the same day in
  `5d4abd5`, and no planner could set the field, so it existed with nothing
  able to author it. PLAN now emits it and it carries through to the item row.
- `a14075b` reached the verify ids. `amend-verify`'s evidence gate requires the
  justifying finding to name the id of the verify it replaces, and the pinned
  context listed verify *commands* with no ids at all, so the instruction asked
  the agent for something it had never been shown. Run `r_f6dca96683df` paid
  for that: it cited the item id in both findings, the only identifier it had
  been given, and the gate then refused exactly the evidence it exists to
  accept.
- `e465b03` reached the correction path from the runs that need it.
  `plimsoll finding` refused closed-mode runs, so `finding` then `amend-verify`
  was unreachable on precisely the frozen checklists the amendment door was
  built for. The July incident described below was itself a closed-mode run.
- `ac3592c` reached `attempt.transport_retries`, written faithfully since the
  retry ladder landed and never once read back. The two runs SPEC.md §4 exists
  to tell apart, one slow because the transport keeps backing off and one slow
  because it is stuck, looked identical in `progress`. This is the audit's D10.
- `aea33b6` reached `queue.unblock`, whose docstring had called it "an operator
  action" since it was written, with no operator able to reach it. Its single
  caller was `amend-verify`, which unparks as a side effect of replacing a
  verify, so an item parked behind a verify that turned out to be fine could be
  released only by pretending its test needed changing.

Four is now eleven, which argues for the review-time question rather than
against it: every one of these was found by asking what invokes this, and not
one of them was found by a failing test.

**2026-08-02: the twelfth, and the largest so far.** `plan.grow_frontier`
(core-plan #20) had a validated implementation, an autonomy gate, a dead-end
ledger consulted before it would accept a statement, and
`tests/test_grow_frontier.py` over all of it. Its callers were
`plimsoll/e2e_open.py` and the tests. Not `lifecycle.run_loop`, which reached
"nothing ready, everything done" on an open run and ended it `goal_verified` on
the checklist PLAN froze; not any CLI subcommand; not any step tool. So no real
open run has ever extended its frontier, which is the defining feature of the
mode, and `plan.ruled_out_ledger` was a second mechanism dead behind the first,
since nothing that grows means nothing to gate. Found by the wayfinder
comparison in `DESIGN-DEBT.md` asking *what invokes this*, exactly as this
section recommends, and not by any failing test. Fixed on `da34e7e`: `run_loop`
asks at the boundary it already distinguishes, and every test in
`tests/test_open_run_growth.py` starts at the run driver rather than at the
function.

## `lifecycle.CLAIM_TTL_S` rests on the same wrong premise the heartbeat TTL did

Noticed 2026-07-30 while fixing `progress.HEARTBEAT_TTL_S`. That constant was
set from an assumed beat cadence that the delegate executor does not have: a
delegate step is one blocking `subprocess.run`, so no heartbeat is written for
the whole step, and a step can outlast the TTL without anything being wrong.
`DELEGATE_HEARTBEAT_TTL_S` now covers it in `progress`.

`CLAIM_TTL_S` reads the same `heartbeat_at` column, on the same assumption,
and decides something with teeth: whether to return a claimed item to `ready`
and end its attempt `outcome='reclaimed'`. The constants are badly matched —
`lifecycle.CLAIM_TTL_S = 300` against `executor.DELEGATE_STEP_TIMEOUT_S =
3600` — and `queue.heartbeat` is only called at step boundaries
(`loop.py:1072`), so a delegate step can go twelve times the claim TTL without
a beat while working perfectly.

It does not bite today, and not because of the constants. `queue.reclaim_stale`
has exactly one caller, `lifecycle.run_loop:310`, which runs it once as a
startup sweep before claiming anything; and `cli.py:351` refuses to start a
second driver while a loop is alive. So the only thing that ever sweeps is a
process that starts when nothing is running. The safety is entirely in that
call-site accident: add a periodic sweep, sweep from `progress`, or find any
path that starts a driver beside a live one, and a healthy item is reclaimed
mid-step while its worker keeps going. Two workers, one item.

Fix in the same shape as the `progress` fix: derive the claim TTL from the
executor's own step timeout rather than from a guess about beat cadence. Or
fix the root cause and make the delegate beat mid-step, which needs
`executor.py` to stop being a single blocking `subprocess.run` and would
retire both constants.

## What the spec audit found and nobody has fixed

Run `r_5568723a3f33` (2026-07-30, open mode, 9/9 items, 69 findings) audited
`SPEC.md` and `SCHEMA.md` at commit `7ca13af` against the implementation and
recorded 15 divergences, D1-D15, in
`~/Projects/scratch/spec-audit/FINDINGS.md`. Four were spot-checked against
the live tree by hand and confirmed. Two were already known here (`D2` is the
`max_step_cost` entry above; `D3` is the startup cap-vs-median entry).

The two that matter most, because between them they are the whole argument for
walking away from a detached run:

- **D1: the run ceiling is never set and `ceiling.alert` is never emitted.**
  `run.ceiling_unit` and `ceiling_value` are read in `lifecycle.py` and
  written nowhere; no code path emits `ceiling.alert`. SPEC.md §5 calls the
  ceiling "what makes an unbounded open run safe to walk away from".
- **D4: a stalled window never reaches `progress`.** `stall.detected` is
  emitted, and `progress.py` contains no reference to stalls, so the
  operator's window on a stalled run is identical to its window on a healthy
  one. SPEC.md §5 says that on a subscription backend, where the ceiling is
  not in dollars, "stall detection becomes the primary signal, not the
  ceiling".

D1 and D4 are the same gap seen twice: the harness has both safety nets and
neither is connected to anything the operator or the loop reads. The per-item
dollar cap was removed on 2026-07-30 on the explicit grounds that stall
detection covers the runaway case. It does not yet.

The remaining eleven (D5-D15: `LATER.md` and `BLOCKED.md` have no writers,
`DEVLOG.md` is written without the provenance stamp its own reader then
refuses, the `assumption` table has no writer, the declared transport seam is
unused,
transport retries are counted but never surfaced, `read_file` hands back the
secret the sandbox masks, no memory store, negative controls are optional,
`--resume` is passed where §16 says it is not, `loop.py` is the god-file §11
forbids) are in that file with a command, real output and an exit status each.
Read them there rather than trusting this summary.

## The harness does not know what machine it is on

Recorded 2026-08-01, after an operator asked whether anything checks RAM before
a run starts. Nothing did: the package had no reference to memory, `meminfo`,
or any resource probe anywhere. `--max-parallel` bounds concurrency in *items*,
which is a count of work rather than a measure of the machine, and those are
the same number only on a box with room to spare.

`capacity.py` now narrows a parallel batch to what available memory allows, and
says so on stderr when it does. That closes the immediate hole and leaves three
open.

**The run records no capacity facts.** `environment.py` probes the toolchain at
run start and pins it into the prompt, because a checklist planned against a
`python` that is not there is unbuildable the moment it freezes. Memory and CPU
are the same class of fact and are not recorded, which is why the question
"what did the machine look like when this failed" could not be answered from
run r_b2c588921361's own data. Recording them costs nothing.

**Capacity is not a ceiling.** SPEC.md §5's ceiling is about spend. This is
about the machine, and the two need separate vocabulary: a run that is within
budget and out of memory is not over its ceiling, it is about to be killed.

**The estimate is a constant, not a measurement.** `WORKER_MEMORY_MB = 1024` is
a guess at what a `claude -p` session plus a test suite wants. The honest
version measures a step's actual peak and adapts. Until then it is deliberately
generous, because over-reserving costs a narrower batch and under-reserving
costs the OOM killer choosing which worker dies.

Related and operator-side rather than harness-side: this container has no
`memory.max` at all, so a runaway run competes with the whole host instead of
being contained. Setting a cgroup limit would convert an invisible host-wide
problem into a visible contained one.

**2026-08-02: two of the three are closed** (`fix/capacity`, merged at
`7a6eb5b`). `run.started` now carries a `capacity` key: memory available and
its probe, CPUs and their probe, and the two constants (`worker_memory_mb`,
`headroom_mb`) the narrowing applies, so a reader can reconstruct why a batch
was cut rather than only that it was (`capacity.Capacity.pinned`,
`plimsoll/capacity.py:117`; the emission is `plimsoll/lifecycle.py:392`). It is
pinned in the stream rather than on the `run` row, because it is an observation
of a moment and needs no column, and it is pinned once
(`lifecycle._emit_run_started_once` returns early when a `run.started` already
exists, `:363`), so a resumed run keeps the reading it started under. Nothing
downstream reads it: `capacity.affordable_workers` re-probes at dispatch
(`plimsoll/capacity.py:245`), because the machine changes under a run while a
budget does not. The ceiling/capacity conflation is closed in vocabulary, which
is where it lived: `capacity.py:33` and `bounds.py:39` each disclaim the other,
and `isolation.DEFAULT_MAX_PARALLEL` is no longer called a ceiling nor
justified in spend terms (`plimsoll/isolation.py:80`).

`WORKER_MEMORY_MB` is still a guess and is left as one on purpose. Measuring it
means sampling a delegate step's whole process-tree peak RSS across enough real
steps to be a distribution rather than an anecdote, which needs a live run
under observation; a number from any other source would read as measured while
being exactly as unfounded. It is now pinned with `worker_memory_measured`
false, so a run's own data admits which half of the arithmetic was assumed.
What would close it: a step-level peak-RSS sampler on the delegate path,
feeding a rolling estimate that replaces the constant once it has samples, with
the constant as the cold-start value.

Still open and narrower: the narrowing itself is still only stderr.
`isolation.py:234` logs "narrowing the batch to {allowed}" and no event records
it, because every event type is a SCHEMA.md §3 registry entry and adding one
was out of scope for the change that pinned the facts. A reader can infer that
a run *could* have been narrowed from the run-start pin plus the batch sizes,
but not that it *was*, or when. Narrower still, and noticed while checking the
above: the `capacity` key is not declared in SCHEMA.md's `run.started` row,
which still reads "mode, preset, model, backend, executor, ceiling", and the
word does not appear in that document at all. The precedent for closing that is
`fbc1d02`, which declared the three keys `verify.amended` grew the same day.
The operator-side cgroup gap from the original note is unchanged: this
container still has no `memory.max`, and `/sys/fs/cgroup/memory.max` reads
`max` today.

## A frozen verify that is wrong has no correction path

Found 2026-07-29 on the first real `plimsoll run`. PLAN authored a verify
asserting a hand-computed character count of `(4, 6, 33)`; the true count is
29. The delegate built the item correctly, the verify failed twice, and the
item blocked at the retry limit. The code was right and the test was wrong.

It failed in the safe direction — receipts refused to tick — but the checklist
is **frozen**, so nothing downstream can correct a verify that is itself wrong.
One bad constant permanently blocks correct work.

Two mitigations shipped: PLAN is now told not to bake in mentally-computed
constants (derive expected values at runtime; prefer round-trip and invariant
assertions), and `verify.suspect` fires when every attempt failed identically,
saying which of the two is worth looking at first. Neither *fixes* a wrong
verify — the operator still has to.

What is still open: whether a frozen checklist should admit a narrow, audited
amendment for this one case. It cuts against §1's freeze, which exists so
"22 of 24 complete" keeps meaning something. A verify correction is not scope
drift, but the loop cannot be trusted to tell the difference about its own
failing test — which is the argument for leaving it with the operator.

**2026-08-01: `plimsoll amend-verify` shipped (`58d02af`).** The narrow, audited
amendment this section asked about now exists. It is a CLI subcommand, so both
executors can reach it; it replaces exactly one verify's command with a row that
supersedes the old one; it destroys nothing, and the superseded row plus every
receipt earned against it survive. It is paid for with an established finding of
the same run naming the verify being replaced, and a successful amendment
returns the parked item to `ready` with its failure count reset. `e465b03` then
made findings recordable on closed-mode runs, without which the gate could never
be satisfied on a frozen checklist, which is the only kind of run this section
is about.

What it does not address is the *judgement*, which is the half this section
said was the hard one. The gate is mechanical by design: it checks that the
finding's status is `established` and that the verify id appears somewhere in
the finding's claim or evidence, a substring test, and the source says as much
in its own comment. The finding it demands is written by the same agent whose
work the verify is failing. Nothing checks that the finding is true, and nothing
checks that the replacement tests what the original meant to test: that
requirement is prose in the step prompt with no code behind it, no negative
control is required, and none is run at amendment time. So an agent able to
compose an established finding naming the verify can amend the test that is
failing it. The worry above was never that no door could be built; it was that
the loop cannot tell a wrong test from correct-code-fails, and that
discrimination is still the operator's. It is now exercised after the fact, by
reading the amendment, rather than before it, by being the only party able to
act at all.

Narrower and concrete, and still open: `amend-verify` refuses a run that has
ended, on the ground that a finished run's checklist is history rather than a
place to write. A verify proved wrong after its run ends, which includes the
July incident this section is about, therefore still has no correction path.
Also outside what it can change: the timeout (copied off the superseded row),
the assertion regex (a parameter of the library function that the subcommand
does not expose), adding or removing a verify, and item text or scope.

**2026-08-02: the door now costs a control, and it opens on ended runs.**
`--negative-control` is required and is executed before the amendment is
written: the control must exit non-zero and both commands must be runnable
(126 and 127 are refused on either side, because a misspelt control "fails"
every time and proves nothing). The replacement is deliberately *not* required
to pass, since demanding exit 0 would select replacements for passing against
the current tree, which is the failure this door exists to prevent
reintroduced by the gate meant to close it. What it was before is worse than
the paragraph above says: `--negative-control` existed, was optional, was
stored, and was never run, and `receipts.check_gate` enforces a control only
where one is defined, so a replacement installed through the door arrived
NULL-controlled and became the one verify in the run exempt from §3 rule 3.
Ended runs are now amendable, with the transition refused rather than the
amendment: the item stays `blocked`, so the tally the run claimed still
describes the moment it stopped, and `verify.amended` carries `after_run_ended`
so a reader can tell a correction *of* a run from one made *by* it.
`plimsoll finding` was opened on ended runs in the same change, because the
gate demands a finding of the same run and the evidence for a verify proved
wrong after the end is gathered after the end.

What is still open is the half this section always said was the hard one. The
gate is still a substring test, the finding is still written by the same agent
whose work the verify is failing, and `false` is still a negative control that
exits non-zero and proves nothing. No mechanical check can see that. The
discrimination between a wrong test and correct-code-fails remains the
operator's, exercised by reading amendments after the fact.

**2026-08-02, decided: the default retry limit stays at 2, and `verify.suspect`
stays out of reach at that limit.** `queue.DEFAULT_MAX_RETRIES` is 2
(`plimsoll/queue.py:44`), resolved for every item through
`queue.effective_max_retries` (`:120`). `queue.verify_looks_suspect` (`:679`)
needs two recorded failures whose text is identical (`:703`), so at a limit of
2 the earliest moment it can be true is inside `record_failure` at the park
(`:772`), which is the end of the final attempt. It is also asked at the top of
every retry (`loop._prior_attempt`, `plimsoll/loop.py:1379`), and there at this
limit only one failure has been recorded, so it returns `None`: the retry
evaluation is real and cannot fire, which is a sharper statement than "only
evaluated at the retry limit" and is the shape this file calls unreachable
machinery. The `verify.suspect` event is emitted and read by nothing;
`progress.py` and `watcher.py` contain no reference to it.

Raising the limit to 3 would make the heuristic reachable and would cost a full
extra attempt on every genuinely failing item. The cost is smaller than it was
argued at: on `r_8d33e3b4185c` the two failed attempts of `i_c140e5bbe4ac` took
397 and 530 seconds (its `attempt` rows in that run's `state.db`), so a third
attempt is about nine minutes per failing item rather than the fifteen to
twenty this decision was first put at. Across the run databases under
`~/Projects/scratch` no failed attempt anywhere runs longer than 834 seconds,
and most are between three and nine minutes, so the extra attempt is minutes
rather than the quarter hour. It stays at 2 anyway, because the
heuristic is no longer the only route to the correction path:
`StepPayload._correction_block` (`plimsoll/loop.py:375`) renders `plimsoll
finding` then `plimsoll amend-verify` whenever the previous attempt failed a
verify at all, gated only on the failing verify's id being known (`:403`), and
its docstring records that gating it on `verify_looks_suspect` was rejected for
exactly the reason above. The suspect sentence, when it does fire, is an
escalation on top of a door the agent has already been shown.

What would change the answer is evidence that a third attempt earns its cost,
and no run has produced any: the retry prompt only began carrying the
correction path at `1eb978b` (2026-08-02 12:04) and no run has been started
since, so nothing has yet reached the limit having been told about it. Until
then the honest reading is that
`verify.suspect` is a signal whose only reachable use is the operator reading
the stream afterwards, and that an item wanting the heuristic in time must set
`item.max_retries` to 3 for itself.

**2026-08-02, decided: the judgement half is accepted as unclosable rather than
left open.** The paragraph above lists what remains, and this records the
position taken on it. It is a decision, not a shrug: no mechanical check can
distinguish a true finding from a plausible one, so there is no version of the
gate that closes this and no work item that would. The three components are
each doing the most they can. The finding gate at `plimsoll/amend.py:198` is
`verify_cmd_id not in f"{claim}\n{evidence}"`, and its own comment calls it
"Mechanical, not a judgement about relevance": it stops any established finding
unlocking any verify, and claims nothing more. The control gate at `:232`
refuses exit 0 and refuses 126 and 127, so `false` passes it, which is correct
for a check of whether the replacement can fail and useless as a check of
whether it tests the right thing. And the finding is written by the agent whose
work the verify is failing, which no rule inside the run can change, because
there is no second party inside a run.

What was bought instead is that the amendment is auditable after the fact, and
that is the honest ceiling rather than a consolation. Nothing is destroyed, the
superseded row and its receipts survive, `justified_by` travels on the new row
forever, and `verify.amended` records `negative_control_exit`,
`replacement_exit` and `after_run_ended` (SCHEMA.md §3, amended 2026-08-02), so
a reader can reconstruct what was replaced, on what evidence, whether the
control was really run and whether the run was still live. The consequence to
keep visible is unchanged: an agent able to compose an established finding
naming the verify can still amend the test that is failing it. That is now a
thing a reader can catch rather than a thing the harness prevents.

What would change this decision is a second party to the amendment, an operator
approval or a separate agent that did not do the work, since that is the only
change that moves who is judging. That is a change to the autonomy model rather
than to this door, which is why it is not filed here as a fix to it.

## What the acceptance door still cannot tell (2026-08-04, schema v24)

`plimsoll amend-acceptance` closes the correction path for a wrong acceptance
criterion, and it inherits the half `amend-verify` left open along with the half
it closed. The finding gate is still a substring test, the finding is still
written by the same agent whose run the criterion is failing, and `false` is
still a negative control that exits non-zero and proves nothing. The one thing
this gate has that the verify gate does not is that the criterion must have
executed at the run's ending and failed, which is a fact about the stream that
no agent can compose out of prose. That is a real narrowing and it is not the
judgement: it stops the door being used on a criterion nobody has evidence
against, and it does not stop a bad correction to a criterion that genuinely did
fail. Discrimination between a wrong check and an unmet goal is still the
operator's, exercised by reading amendments after the fact.

Narrower and still open: the recheck is all-or-nothing. `recheck_acceptance`
executes every criterion, which is right (a verdict assembled from one fresh
answer and fifteen remembered ones describes no moment) and which means a run
whose criteria are a full test suite pays for the whole suite to correct one
line. There is no per-criterion recheck and there should not be one until
something needs it.

Also outside what it can change: the criterion's text, deliberately and
permanently; the timeout (`ACCEPTANCE_TIMEOUT_S` for both sides, not exposed);
adding or removing a criterion; and `run.end_reason`, which is the point rather
than a gap.

The freeze baseline shipped alongside catches a different defect, and only on
`create` runs: a criterion that was already true before the work started. On
`adopt` and `extend` it says nothing, because passing at freeze there is the
ordinary case, and no code distinguishes the two beyond the line `cmd_run`
prints. A criterion that is vacuous on an adopt run is still invisible.

What occasioned it, for a reader who wants the case: `r_43aca2c63ab3` built
what it was asked for, eight of eight items and its own suite green, and was
recorded `goal_unverified` by one criterion of sixteen whose second AST loop
omitted the `ast.Import` branch its first loop had, so it found no imports to
compare and reported the four modules it had failed to find. The mechanism's
first real firing was its own defect.

## A parallel item's own DEVLOG and FINDINGS writes leave its part directory

Found 2026-08-02 by the agent that fixed the surrounding defect, and left
standing because it is a different bug with a different fix.

A parallel item commits scoped to `parts/<item_id>`. Its own required
documents are not written there. `audit.append_devlog` writes the item's
`DEVLOG.md` entry at the *run root*, after the footprint capture and before
the scoped commit, and `plimsoll finding` writes `FINDINGS.md` at the run root
too. So a parallel item's DEVLOG entry is never in its own commit, and neither
is the finding an inquiry item was instructed to record, which is the whole
output of the only item class that runs parallel today.

Those files then sit dirty at the root until one of two things happens to
them, and neither is correct: a later serial item's `git add -A` sweeps them
into *its* commit, attributing one item's record to another, or a serial
retry's `git reset --hard` reverts them and the record is gone. The run's
event stream still holds the finding, which is why this has not shown up as
lost data, but SPEC.md §7's artifact table and the commit history disagree
about what happened.

The fix is not the one applied to escaping *agent* writes, which are now
refused at the tool seam and reported at commit. These are the harness's own
writes and they are correct to make; what is wrong is where they land relative
to the pathspec that commits them. Either the documents move into the part
directory and are assembled at the barrier, or the commit's pathspec learns
about them by name. The four harness documents are currently excluded from the
escape report by name, so the advisory signal stays useful, which means this
gap is now silent again by deliberate choice rather than by oversight.

> **Update, 2026-08-02.** Half of this is closed and the remaining half is
> smaller. `DEVLOG.md` is a rendering of the `devlog` table since schema v18,
> so a parallel item's entry is durable before the file is touched, the next
> render restores the file whole, and the COMMIT gate asks the table rather
> than the file. The entry can still ride into a later item's commit, which is
> the fault that remains, but it can no longer be lost and the item that wrote
> it can no longer be failed for having written it. What is left is which
> commit the file rides in. `FINDINGS.md` was already a rendering of its own
> table and is unaffected either way.

> **2026-08-03: the run root's own documents no longer break an item's landing.**
> `repo.reconciled_base` concedes a path to the run root's copy on two grounds:
> the run root already holds byte for byte what the item produced, or the item
> itself rewrote one of the four harness documents, which are renderings of
> durable tables. The apply tries the seed first and unchanged, so an item that
> lands today takes no extra git call. What remains open is the rest of the
> family: any *other* file a `cd <run root>` verify writes with content the item
> also produces differently is still a refused apply, correctly, because nothing
> in the harness can say which version is the item's answer.

## The delegate commits, and nothing can stop it

`payload.StepPayload._commit_block` (2026-08-02) tells every step that the
harness owns the git commit and names the commands it must not run. That is a
prompt, and prompts are not guarantees. `isolation.COMMIT_LOCK` is a
`threading.RLock`; the delegate is a separate process under
`--permission-mode bypassPermissions`, so no lock the harness holds excludes it
from the index.

Observed unprompted on all six items of `r_bf597934b31e`, and on
`r_b2c588921361` (`03287e0`), where the agent additionally pinned
`plimsoll <noreply>` by hand, so author identity is not a reliable tell. In
`r_bf597934b31e` it did the opposite and used the ambient operator identity.
The behaviour is not even self-consistent.

What would close it: `run_item` reads HEAD before PREPARE and compares before
`commit_item`. A serial item whose HEAD moved has been committed to by
something else, and the honest responses are a soft reset so the mechanical
commit takes the whole diff, or a recorded refusal. Neither is safe for a
parallel run as written, since a sibling's commit moves HEAD legitimately, so
the check needs scoping to commits touching the item's own paths. Half a day.
`PARALLEL-BUILD.md` §4 lists the same fact as the assumption most worth
checking before its stage 2, and this is the measurement: it does not hold.

**2026-08-02, stage 1: not closed, and it does not need to be.** The hand-off
out of a work worktree is a diff between two tree objects computed from the
working files, so an agent commit inside the worktree is already in what
crosses, and the item still produces exactly one harness-made commit in the run
root. What remains open is a delegate committing in the *run root* itself,
which stage 1 makes rarer, since no executor step runs there any more, without
making it impossible.

> **2026-08-04: detected and refused, still not excluded.** `loop._foreign_commit`
> reads HEAD at the first instruction of the land phase and compares it before
> `commit_item`. The span is the landing, not "before PREPARE" as proposed
> above, and there is no path scope: for the whole of that span the run root
> belongs to one item, serially by construction and in a batch because
> `LandingOrder` is holding it while siblings work in detached worktrees whose
> commits move their own HEAD. Asked only when `item_scope is None`, which is
> exactly when the commit is a whole-tree `git add -A`. Two things this section
> has wrong: a soft reset would not have absorbed unreviewed *content*
> (`commit_item` stages `-A` and the receipt reads the working tree, so it
> moves work in history, not into the commit), and stage 1's "rarer without
> being impossible" understates it, since `_land_phase` hands the COMMIT step
> the run root on every item and on the delegate path that step owns a full
> tool loop there.
>
> **Same day, second pass.** A moved HEAD is now two findings, not one.
> Additive (the old HEAD is still an ancestor) is an attribution problem: the
> tree is what the verify passed and the receipt is honest, but `commit_item`
> stages what the intruder left, so the record under-reports.
> `run.on_foreign_commit` (v25) chooses between failing the item and correcting
> the record, and defaults to correcting it, because the only measurement of
> how often this happens is six of six on pre-stage-1 code with a COMMIT step
> nobody meant to give tools. An ancestry break is not a setting: a commit an
> already-earned receipt cites can stop being reachable, so it halts on every
> value, and `repo.head_still_reaches` asks git rather than inferring it from
> `commits_after` being empty, which it is both for a HEAD that moved backwards
> and one that did not move.
>
> Still open, and the reason this section is not closed: this detects, it does
> not exclude, and it sees nothing a step *wrote* in the run root without
> committing it. See "COMMIT has no tools on one path and every tool on the
> other" below.

## COMMIT has no tools on one path and every tool on the other

Found 2026-08-04, while building the detection above. Not fixed.

`step_tools.STEP_TOOLS["COMMIT"]` is the empty tuple, and it is consulted only
by `step.py`, the harness-owned loop. `executor.DelegateExecutor.run_step`
builds one argv for all three steps, with `--permission-mode` set to bypass and
no tool restriction of any kind, so `step_tools` is not consulted on that path
at all. A delegate's COMMIT session has the whole filesystem in the run root,
after the gate has already been earned.

`loop.py`'s comment at that call site says "It has no tools today, so nothing
was being lost", which is true of the path that was not observed failing and
false of the one that was: every observation in the section above came from a
delegate run. The comment is the load-bearing assumption in the paragraph that
argues COMMIT is safe to hand the run root, so correcting it in place is worth
more than a wording fix.

Two consequences, and only the first is detected. It can commit, which
`loop._foreign_commit` now sees. It can also **write**, and no receipt covers
those writes, because `receipts.check_gate` ran before the session started: the
tick attests to the tree as it stood at the gate, and `commit_item` stages
whatever the tree holds afterwards. The quiet half of the same hole.

> **Closed 2026-08-04, both halves, and one of them only partly.** The
> delegate's invocation now carries the declared set
> (`step_tools.delegate_tool_argv`: `--tools ""`, read out of `claude --help`
> on 2.1.221 rather than assumed, and a tool *set* rather than a permission
> rule, so the conceded permission gate beside it does not reach past it). That
> is exclusion and it is as good as one flag on one CLI. The property that does
> not depend on the flag is `loop._unaccounted_writes`: the tree the gate
> passed on and the tree `commit_item` stages must be the same tree, or the
> difference must be a path the harness renders *carrying the §2 stamp a render
> leaves*. The stamp is the part that was not obvious. Conceding by filename
> would have let a session strip `FINDINGS.md`'s stamp, and the cost of that is
> not the lost text but that every later render refuses the file as
> human-authored while the `finding` table carries on being right. Refused as
> `stale`, because it is that condition and not a new one, and therefore
> retryable rather than halting; not offered to `on_foreign_commit`, because an
> additive commit leaves the verified tree intact and this does not.
>
> What is still open: a forged stamp on a harness document is conceded, which
> is the residual every stamp in the project rests on; PREPARE and EXECUTE keep
> §16's per-step concession, since their non-empty rows do not translate into
> the delegate's tool vocabulary without taking Bash from a step that needs it;
> whether `--tools ""` also excludes MCP tools from an operator's own settings
> is undocumented and was not probed, which is one reason both fixes shipped
> rather than either alone; and a step that writes a file and deletes it again
> leaves nothing for a content comparison to see.

## A parallel item's verify droppings are still reported as escapes

`loop._verify_artifacts` (2026-08-02) discards a verify's out-of-scope
droppings for serial items only, because a parallel item's footprint read off
the whole tree cannot distinguish a dropping from a sibling's concurrent write,
and deleting a sibling's in-flight work is worse than the fault being fixed.
The un-guarded version failed `test_parallel_items.py` on a randomised
full-suite run, which is how this limit was found rather than reasoned.

The commit is safe on that path regardless, being scoped to
`parts/<item_id>`, but `out_of_part_changes` can still name a verify's dropping
as an escape, which is the same false accusation wearing the other hat.
Closing it needs a per-item view of the tree the harness does not currently
take.

## A serial item's rejected diff is left in the tree for the next item to commit

Found 2026-08-02 while building stage 2 of parallel builds, and it predates
that work. On the serial path an item that fails its verify and parks `blocked`
leaves its applied-but-unverified diff in the run root. The next item's
`git add -A` takes it, so one item's rejected work is committed under another
item's name, with that item's receipt attesting to a tree it did not produce.

Stage 2 fixes this inside a batch and only there: a gated landing that does not
end in a commit rolls the run root back to `HEAD` before releasing the barrier,
because without it the corruption is immediate and certain rather than merely
possible. The same rollback belongs on the serial path, where today it happens
only at the *next attempt* of the same item, via `reset_worktree`, and not at
all if the item parks instead of retrying.

Cheap to fix and worth doing before the next long serial run: the operation
already exists and the only question is where it is called.

> **Closed 2026-08-03 at `3f35ee6`, before this section was next read.** The
> rollback moved to `loop._roll_back_landing` and is called from `run_item`'s
> `finally` on the serial path and from `_deferred_landing`'s on the gated one,
> so it is one function on both. `tests/test_commit_integrity.py` reconstructs
> the corruption and its control removes the rollback to watch it arrive,
> because a regression test whose subject cannot be made to fail has stopped
> watching. Noted 2026-08-04: the paragraph above was already stale when
> `ROADMAP.md` item 2 was written the same day it was fixed.

## `verify.suspect` can fire on two landing conflicts and blame a verify that never ran

Found 2026-08-03 while building stage 3 of parallel builds, and not fixed.

`queue.verify_looks_suspect` returns "every attempt failed identically; the
verify may be asserting something the item was never asked to satisfy" whenever
two recorded failures carry identical error text. Two apply conflicts on the
same file produce identical text, and no verify ran in either. Under the default
retry limit of 2 that sentence is emitted as a `verify.suspect` event at the
park, so an operator is pointed at a check that never executed.

Stage 3 keeps it out of the *prompt* by construction: a conflicted retry renders
`_conflict_block`, which does not carry the suspect sentence. What is left is the
event and the operator reading it.

Closing it needs the same `landing` field `attempt._last_landing` reads,
correlated per attempt, and the event table has no attempt id, so it is not a
one-liner.

## A verify's own bytecode still moves the tree when the item's scope is a directory

Closed 2026-08-03 for the case run `r_b03a05f4933d` died of: the harness's own
verify droppings are discarded before every tree SHA the receipt gate reasons
about, so a `.pyc` outside the item's declared scope can no longer expire a
receipt the verify honestly earned.

What is left is the item that declares a *directory*. `filters/` covers
`filters/__pycache__/x.pyc`, so it is a deliverable by `loop._verify_artifacts`'
own rule and nothing removes it; the first verify command's receipt is then
bound to a tree the second command's bytecode replaces, and the tick is refused
`stale` exactly as before. Item 9 of `r_b03a05f4933d` (`filters/`, `tests/`,
`README.md`) is that shape and never ran, so this is reasoned rather than
observed.

Three candidate fixes, none taken. A filename rule for bytecode is the blacklist
`_verify_artifacts` refuses, on the ground that it would be wrong for some
project on its first day. `PYTHONDONTWRITEBYTECODE=1` in `verify._run_shell`
would be complete for Python and is an environment measure rather than a pattern
match, but it neuters a verify whose purpose is to produce bytecode:
`python -m compileall -q todo` is a real frozen verify from `r_bf597934b31e` and
would exit 0 having done nothing. The third is SCHEMA.md §1's gate itself, which
demands every receipt name the current tree and therefore demands that a
multi-command verify leave the tree fixed after its first command. That is a
spec change and was not that fix's to make.

> **Closed, 2026-08-04, the third way.** Reasoned above and then observed:
> `r_bb72cd6e0801` item 10 hit exactly this shape (scope `filters/`,
> `tests/`, two verify commands, nine bytecode blobs moving the tree between
> them) during the live concurrency run `docs/ROADMAP.md` item 1 records.
> `732beed` took the third candidate. `run_verify` now returns the verify
> window it ran in (the attempt whose receipts it wrote, closing on the tree
> once the last discard is done), and the gate compares every command's
> latest receipt and the current tree against that window's close rather
> than demanding the tree never moved. `docs/SCHEMA.md` §1 carries the
> amended clause with a dated note beside the original. What the old rule
> caught for free and this one cannot: a change made mid-window by something
> that is not a verify command, indistinguishable from bytecode by anything
> the harness can measure. Judged the right trade in the same commit.

> **And closed a second time, one level down, 2026-08-05 at `9847e75`.** The
> window fix above made the *receipt* survivable and left the bytecode in the
> tree, which is how `r_96187080b710` came to deliver eight `.pyc` files, lose
> 4.9 minutes and $1.66 to a landing patch that could not apply against a
> sibling's regenerated `.pyc`, and raise four `scope.exceeded` events every one
> of which named a `.pyc` path. `repo.ensure_artifact_excludes` writes
> `__pycache__/`, `*.pyc` and `.pytest_cache/` into the run root's
> `.git/info/exclude`, which is repository-local and never committed, so they
> are outside every `git add` the harness makes: the staging, the throwaway
> index `receipts.worktree_sha` hashes, and the one `repo.content_tree` builds
> the landing patch from. The directory-grant case is closed by that rather
> than by anything in `_verify_artifacts`, which cannot reach it and was never
> going to.
>
> One of the candidate fixes was `PYTHONDONTWRITEBYTECODE=1`, and the objection
> recorded against it elsewhere is wrong on the facts: `compileall` does not
> consult that variable, writes the `.pyc` regardless, and still exits non-zero
> on a source file that will not parse, so `r_bf597934b31e`'s verify would have
> kept working. Verified directly on 2026-08-05. It was refused for a different
> reason, which is that suppression cannot reach a `__pycache__` that was
> already on disk when an `adopt` run started.

## What the worker footprint does not sample

Filed 2026-08-06 with the measurement that closed the guess. `footprint.py`
samples the delegate step's process subtree and not the harness-side verify.
That is argued rather than overlooked: a verify runs outside the delegate
(SPEC.md §16 P1) and never concurrently with the same worker's delegate step,
because an item's steps are sequential and a parallel batch's verify happens at
`LandingOrder`'s barrier. So a worker's peak is the larger of its two phases,
the delegate session was the larger on every step either hand-sample measured,
and reserving the delegate tail covers the phase that is not sampled. What the
delegate runs *inside* its own session is sampled, being inside the subtree.

Two visible tells rather than silent failures. On a platform with no readable
`/proc` every footprint is zero, `record` refuses it, no observation ever
accumulates, and the guess simply stays, with `worker_memory_measured` false
and saying so. On a kernel without `CONFIG_PROC_CHILDREN` the root is still
measured and the row records `procs == 1`, which is the tell.

The interval is 1.0 s, so a subtree member living less than one second can be
missed entirely. That is the shortest process lifetime this instrument claims
to see, and `interval_ms` rides on every row so changing it later shows up in
the data instead of silently redefining older rows.

## The repo map covers Python and nothing else

Filed 2026-08-05 with the map that made it true. `plimsoll/repomap.py` extracts
symbols with `ast`, which parses Python and nothing else, and the harness has
`dependencies = []`, so there is no tree-sitter to reach for. A Node or Rust
target gets the language-neutral layer only: path, size and directory shape,
plus a header sentence saying no symbols were read at all. Ranking degrades with
it, because the centrality signal is in-degree over an import graph that has no
edges outside Python; on such a target the only ranking left is the item's
declared scope, which is paths and therefore still works.

Nothing was shipped for another language on purpose, for the same reason
`DERIVED_ARTEFACT_PATTERNS` stayed short: a regex-based "import-ish line scan"
for TypeScript or Rust would produce a map that looks the same as the Python one
and is wrong in ways nobody would notice until an agent acted on it, and a
confident-looking wrong map is worse than a map that says it cannot read the
language. The extension point is `_read`, `_declarations` and
`_imported_names`; extend when a run on a non-Python target produces the
evidence.

Two smaller residues from the same build. The map is built from the run root
rather than the work worktree, so an interrupted resume's uncommitted work is
invisible to it exactly as it is to `_orientation`, which lists tracked files
only. And this repository's own `tests/test_*.py` legitimately import the
modules they cover, so they rank as importers; that is true and arguably useful,
and it is a per-repository judgement no rule encodes.

## What the four routes do and do not guarantee

Filed 2026-08-05 with `feat/backends` (schema v26), because two of these were
believed rather than checked.

**`safety.delegate_env` is a subprocess-shaped guarantee, and `.env` masking was
never part of it.** SPEC §16 concedes the tool loop to the delegate, and
`is_masked_path` is reachable only from `step_tools._dispatch_tool`, so on
`claude-cli` and `codex-cli` the masking does nothing at all. It holds on the
two API routes, where every read and write goes through that dispatch in
process. `codex-cli` has the strongest envelope of the four, because it confines
its shell with `-s workspace-write` and the Claude route has no equivalent.
`sandboxed_argv`'s `.env` mount and `assert_not_main_checkout` are
route-independent and hold everywhere.

**On `openrouter`, the rendered step payload leaves the machine to a third party
that is not the model vendor.** No code change mitigates that; it is a property
of the route and the reason it is off by default. Nominally covered but never
tested against a live endpoint: that the key travels only in the `Authorization`
header, that TLS is whatever `urllib` provides, and that nothing is retained at
the other end.

**Unverified for want of a live call.** `codex-cli`'s JSONL event vocabulary
(`thread.started`, `turn.completed`, `item.completed`) and its usage field names
were read out of strings in the shipped binary, not observed on a run; likewise
that `--output-schema` accepts the harness's schemas and that
`-c approval_policy="never"` suffices headless. `scripts/smoke_codex.sh` proves
it against subscription quota. The OpenRouter reply shape and whether the chosen
model returns native `tool_calls` at all need
`OPENROUTER_API_KEY=<key> scripts/smoke_openrouter.sh`, a few cents. A missing
`usage.cost` fails that smoke rather than warning, because the dollar ceiling is
that route's only bound.

> **Discharged 2026-08-05 on a second machine, and it cost three fixes
> (`10240d1`; that machine's pre-rebase history cited it as `d6c7d6f`, a hash
> that no longer resolves in this lineage).** Both smokes now pass. Every one of the three breaks was
> invisible to a fixture: `gpt-5.1-codex` is no longer served over a ChatGPT
> subscription, so the route's default model moved to `gpt-5.5`; OpenAI's
> structured-output validation now rejects an object schema without
> `additionalProperties: false` or an array schema without `items` as a 400
> before the turn starts, so `CodexBackend.complete` rewrites every tool schema
> before sending it; and on a host that blocks unprivileged user namespaces
> (Ubuntu's `kernel.apparmor_restrict_unprivileged_userns`), codex's bundled
> `bwrap` cannot start under `-s workspace-write` at all, so `CodexExecutor`
> detects that and falls back to a pre-mapped namespace with a narrower
> envelope, applied only where the stronger one cannot run and only to
> workspace-write steps. That is the whole argument for keeping the smokes:
> recorded fixtures pin the shapes the harness sends, and nothing about a
> vendor's live validation, model catalogue or sandbox interaction.

## A verify command can read the operator's metered keys, and nothing stops one leaving

Filed 2026-08-09 from the corpus review feedback (item 12).
`safety.agent_env` strips exactly `SSH_AUTH_SOCK`; every other variable,
`ANTHROPIC_API_KEY` and its siblings included, reaches every verify command
and every sandboxed shell, and `sandboxed_argv` builds no network namespace
(`unshare --user --map-root-user --mount`, no `--net`). Verify commands are
model-authored, so a steered run has a clean exfiltration path: read the key
from the environment, post it anywhere. `delegate_env`'s key blocklist shows
the shape of a fix but is delegate-only and exists for billing (assumption
A4), not secrecy.

What would close it: strip `DELEGATE_KEY_BLOCKLIST`'s names from `agent_env`
too, behind an opt-in for the rare verify that legitimately spends a key; or
`unshare --net` where the kernel allows it, which would also need the run's
legitimate network needs stated somewhere. Both are a design pass over what a
verify is allowed to need, not a drive-by, which is why this is filed here
and named in the README rather than half-fixed.

## A step can install into the harness's own environment, and nothing records it

Found 2026-08-05 on `r_4ee74497d0f8`, watching rather than reasoning. The run
was launched from a deliberately pinned harness worktree with its own venv, so
that merges to `main` could not change the code under a live run. Mid-run a
delegate's shell ran `pip install`, and `pytest`, `pluggy`, `iniconfig`,
`packaging` and `pygments` appeared in that venv's `site-packages`. The
acceptance baseline had reported `No module named pytest` and every verify
command named that interpreter, so the agent installed what its verifies needed.

Not a defect in the wall: the run root is what the harness protects, and the
venv is outside it. It is a hole in what the pin was *for*. The pin protects the
code a run executes and does not protect the environment around it, and a run
whose verify commands name an interpreter outside the run root can reach that
interpreter. Nothing refuses the reach and nothing records that it happened, so
an operator reading the run afterwards cannot tell that the harness's own
environment changed underneath it.

What would close it is not obvious and is deliberately not attempted here.
Refusing writes outside the run root would need a sandbox the delegate path
does not have (SPEC §16 concedes the tool loop), and the honest cheap mitigation
is operator-side: give the target its own interpreter and name that one in the
prompt, so no verify has a reason to reach out. Recording it is the smaller and
more tractable half.

## What discounting a vacuous criterion does not catch

Filed 2026-08-06 with the fix that made it true. `lifecycle.discount_vacuous`
removes a criterion from the verdict when it passed at freeze and passed again
at the ending, on `create` runs whose tree was measurably unbuilt. It does not
touch a criterion that *cannot fail at all*: `r_82a8ccd47e77`'s third criterion
ended `; echo "exit=$?"`, so the last command in the pipeline was the echo and
the criterion was exit 0 by construction. That one happened also to pass at
freeze and is discounted for the wrong reason.

A criterion whose command becomes unfailable only after the tree is built is
caught by nothing here. The freeze baseline cannot see it, because it passes at
freeze too and indistinguishably. The cheap check that would, running each
criterion against a deliberately broken tree, is a second full execution of the
acceptance set and has no obvious way to break a tree such that every criterion
should notice. The tractable half is upstream, in `interpret`'s static read for
a trailing status-swallowing stage, which catches this shape at emission.

## Two mechanisms for one defect, and why both are kept

Filed 2026-08-06. A vacuous criterion is now caught twice: at emission, by a
probe that executes the criteria against the unbuilt tree before `SPEC.md`
exists, and at the verdict, by discounting one that passed at the freeze
baseline. That looks like the dead-machinery pattern this project files against
itself, and it was checked as one.

Both are load-bearing, and the case that decides it is narrow. Between emission
and freeze the *harness* writes `SPEC.md`, `ASSUMPTIONS.md` and `checklist.yaml`.
A criterion that quantifies over documentation is false when the model writes it
and true three harness-written files later, so the probe passes it and only the
baseline catches it. The probe also fires on one disposition of four; `adopt`,
`extend` and `create`-against-existing-code all reach freeze with no prior
execution.

What was removed was not a mechanism but their disagreement. The probe gates on
`create` *and* a measurably unbuilt tree; the discount gated on `create` alone,
so a create run against a directory that already held code was deliberately not
probed and then discounted anyway, the measuring mechanism overruled by the one
that had not measured, in the evidence-losing direction.
`interpret.completed.probed` records the answer once and all three readers
consult it, which is also the only way to get it right: by the ending the tree
is full of the run's own work and the measurement cannot be re-derived.

Absence of `probed` means "predates the measurement", never false. Read as false
the discount would silently stop firing on exactly the runs it was written for.

## `verify.shadowed` records the resolution and refuses nothing

Filed 2026-08-06 with the detector. `verify.shadowed` says that a verify's
`python -m NAME` resolved to a file in the run root, and who wrote it: a sha of
this run's own commit, `uncommitted`, or null when the file predates the run.

It stops there on purpose. A project's own test runner at its root is normal, an
item's tests are agent-authored in any case, and a refusal would stop the
legitimate case in the same words. Two things it does not see: a nested
`sh -c '...'` hides the command from the parse, and a bare `pytest` resolved off
`PATH` is a different mechanism entirely, unobserved on any run, and would need
the run's own `PATH` reconstructed to answer.

The residual worth naming is that detection is not prevention. `r_82a8ccd47e77`
earned twenty-four ticks against a `pytest.py` the run itself wrote, and all
that changes is that a reader can now see it. That run's shim delegated to real
pytest when real pytest was present, and mutating the game's movement code
failed 72 of its 114 tests, so the ticks were sound. Nothing in the harness
established either fact.

## The bytecode exclusion covers Python and nothing else

Filed 2026-08-05 with the fix that made it true. `repo.DERIVED_ARTEFACT_PATTERNS`
is `__pycache__/`, `*.pyc` and `.pytest_cache/`, and the mechanism around it
(`.git/info/exclude`, written once per run root, shared by the linked work
worktrees) is language-neutral. The list is not. A Node target's verify runs
`npm install` or `npx jest` and leaves `node_modules/` and `.jest-cache/`; a
Rust target's leaves `target/`, which on a release build is hundreds of
megabytes. Both reach the item's commit by exactly the route the `.pyc` files
took, and `node_modules/` is the worse case by orders of magnitude:
`r_96187080b710` shipped 8 files, an npm install ships tens of thousands, and a
landing patch across those is not a failure anyone wants to watch.

Nothing was shipped for either, on purpose. Neither has been observed on a run,
`target/` is a name a non-Rust project may legitimately use for its own sources,
and a list padded with untested entries would make the fix read as finished. The
extension point is one tuple with a docstring saying what it covers; the cost of
being wrong is a run that ships it once, which is how the Python entries were
earned.

A second residual, smaller: an item whose declared deliverable *is* a `.pyc`
cannot commit it. No per-item override was built, because a directory grant such
as `filters/` covers `filters/__pycache__/*.pyc`, so honouring declared scope
over the exclusion would re-open `r_bb72cd6e0801`.

## `scope.exceeded` fires on almost every item, for a file the harness wrote

Found 2026-08-04 while watching run `r_43aca2c63ab3`, and visible in every
parallel run before it.

`isolation.out_of_part_changes` excludes `HARNESS_DOCUMENTS` by name
(`plimsoll/isolation.py:197`), and the agent that added that exclusion said why:
without it every well-behaved parallel item fires the escape report and the
signal is worthless. The post-commit scope diff never got the same treatment.
`loop.py:1463` calls `scope.out_of_scope(staged_paths, patterns)` over the whole
staged footprint, and the harness's own `DEVLOG.md` entry is in that footprint
and in no item's declared scope, so the event fires.

Measured: run `r_bb72cd6e0801` raised eight `scope.exceeded`, seven of them
`DEVLOG.md` and nothing else. `r_43aca2c63ab3` raised one on its first item for
the same reason.

An advisory signal that fires on nearly every item is one an operator learns to
skip, which is this project's recorded failure mode for instruments, and it
would hide the case the event exists for: an item whose *own* work strayed
outside what it declared. The fix is the exclusion `isolation` already applies,
carried across. What needs deciding first is whether the two call sites should
share one predicate rather than two lists that drifted apart once already.

> **Closed, 2026-08-04. One predicate, and it is a question rather than a
> list.** `isolation.is_harness_document` is now what both escape reports ask:
> `part_escapes` (which had the exclusion from the day it was written) and the
> post-commit scope diff in `loop.run_item` (which never got it). Sharing the
> *list* would have left the same defect available, because a list can be
> consulted by one caller and forgotten by another and the only way to notice is
> to read both call sites; a named predicate carrying the argument is a thing a
> third caller finds. The argument it carries is the one that makes the answer
> the same on both paths: whatever put one of these four files in an item's
> footprint, its committed content is the harness's own render from the harness's
> own table, made after the footprint is captured and before the commit. So the
> file named in the report was never the item's work.
>
> How it reaches the footprint at all, which this entry did not know: the agent
> is handed a worktree containing the log and keeps the log in it, its diff lands
> in the run root, and `audit.record_devlog` then replaces its text. Reproduced
> in `tests/test_scope_diff.py`, which also holds the direction that must not
> move: an item that really strayed is still reported, and reported alone.
> Re-measured on `r_43aca2c63ab3`, which raised five of these and every one of
> them was `DEVLOG.md` by itself, not the one this entry recorded.

## A delegate step killed at its timeout reports no usage, and nothing says it was killed

Found 2026-12-06 in run `r_21c46b3f3730` (delegate route, `opus`), item
`i_0b0fb45de95e`. `events.jsonl` seq 40 is PREPARE's `step.model` at
`09:00:09.534Z`; seq 42 is EXECUTE's at `10:00:09.663Z` with
`model_served: null`, 0 tokens and no cost. 3600.13 s apart, and
`executor.DELEGATE_STEP_TIMEOUT_S` is 3600. The next item's EXECUTE ran 16
minutes and recorded normally (seq 82, 9,013,106 input tokens, 4.16 USD), so
the transport is sound and the timeout arm is the difference:
`footprint.run_watched` kills the CLI, `DelegateExecutor._failure` returns
`usages=()`, and `--output-format json` prints its single report only at
exit. `attempt.ended` then reported 1.6356 USD, which is PREPARE plus COMMIT.
That the arm taken was the timeout is inferred from the timing; the failure
text went into COMMIT's carry and is in no event.

Closed the same day, in part: the record no longer says zero. `step.model`
and the attempt row write NULL tokens where nothing was reported
(`attempt._reported_tokens`, `docs/SCHEMA.md` §3's amendment of this date,
`tests/test_delegate_executor.py -k "killed or reported_nothing"`: 2 failed
before, 2 passed after).

Still open, three things:

- **The usage is lost.** Recovering it needs the CLI to report as it goes:
  `--output-format stream-json --verbose` emits a usage block per assistant
  message and ends with the same `result` object, so a killed session would
  leave a partial stream to sum. Not done here because it changes the
  transport of every delegate step and nothing in this change ran the real
  CLI to check the stream's shape. The sum would be a floor, with no cost.
- **Nothing in the stream says the step was killed.** The item moved to
  `verifying` with reason `EXECUTE finished`, its verifies passed against what
  the killed session had already written, and it was ticked. That is §16's
  "failure is an answer" working as written, but a watcher cannot tell a
  step that finished from one that was cut off at the hour.
- **Whether an hour is the right line.** The constant's comment calls it the
  "something is wedged" line. This step was working, not wedged.

> **Closed 2026-12-06, later the same day, all three.** The delegate step now
> runs with `--output-format stream-json` and is read as it goes
> (`plimsoll/supervise.py`). What the stream carries was measured first, by
> running the real CLI eight times: `notes/claude-stream-json-spike-2026-12-06.md`.
>
> - *The usage.* Kept per message from the stream, so a stopped step records
>   what it had spent, marked `usage_partial` on `step.model` (`SCHEMA.md` §3,
>   schema v31). With `--include-partial-messages` the per-message sum equals
>   the CLI's own total for every message that completed (spike capture s3:
>   89 + 45 = 134). No cost: the CLI prices only in its closing report.
> - *Saying so.* `step.stopped`, a `STOPPED` alert, and a `stopped` key on the
>   item's `verifying`, `done` and `failed` edges; the `verifying` reason
>   reads `EXECUTE stopped by the harness (...)`.
> - *The line.* There is no longer one line. A quiet stream or one long tool
>   call alerts (`step.quiet`, `QUIET`) at 300 s and 600 s and leaves the step
>   running; the step is stopped at 3600 s of no progress at all, or at a
>   14400 s backstop. `supervise.py` gives the reason for each number.
>
> `tests/test_step_supervision.py` (35 tests) and `tests/test_progress_notes.py`
> (16): `.venv/bin/python -m pytest -q tests/test_step_supervision.py
> tests/test_progress_notes.py` gives 51 passed. With `supervise.reap_tree`
> replaced by a no-op, the four tests about a step's leftover processes fail
> (`-k "left_running or was_running or orphaned or outside_the_tree"`: 4
> failed), which is the control that they test the kill and not the fake.
> Two of the behaviours were also run against the tree as it stood before:
> a two-test file using only `loop.run_item` and `DelegateExecutor(claude_bin,
> timeout)`, with `PYTHONPATH` at an extract of `git archive HEAD plimsoll`
> and then at this tree. Before, a step the harness cut off was recorded as
> `EXECUTE finished` and a process a step left running was alive when its
> verify ran (2 failed); after, 2 passed. That file was a scratch file and is
> not in the tree; `test_step_supervision.py` holds the same two claims
> against the new API.
> And one real step went through the new transport end to end (haiku, a
> scratch directory): the result, usage and session were parsed, a `tool_call`
> alert fired at a 3 s test threshold during an 8 s command and the step was
> left to finish, and the agent wrote its note at the path it was given, where
> `git status` did not see it.

## Delegate step supervision: what was left out, and one thing found

Added 2026-12-06 with the change above. Each of these was seen while building
it and none is closed.

### Continuing a stopped step's session on the next attempt

Within an attempt it is done: the session id is on the stream's first line, so
a stopped PREPARE's session is the one EXECUTE resumes
(`DelegateExecutor._stopped`). Across attempts it is not, and the retry of an
item whose EXECUTE was stopped starts a fresh session in a fresh worktree,
with the stopped attempt's progress note and a sentence saying its predecessor
was cut off. The CLI side is feasible, measured: the spike SIGKILLed a session
mid tool call and `--resume <id>` answered with its whole history, including
that the call never returned (capture s7). What it would take on the harness
side, and why it was not done in the same pass:

1. **The tree has to survive with the session.** A resumed transcript refers
   to files the session wrote. `repo.open_work_tree` is per attempt by
   decision (its docstring gives the reason), and a retry after a recorded
   failure resets to the last commit (`loop.run_item`). The route that already
   exists is §4's: a transport-exhausted abandon lands its partial work in the
   run root uncommitted and the next attempt is seeded from it. A stop would
   join that route, as a release and not a failure, which is the honest
   classification anyway (nothing judged the work).
2. **That route does not exist in a parallel batch**, on purpose: unverified
   half-work in the run root is swept into the next sibling's commit. So in a
   batch a stopped item would still restart, as a transport abandon does.
3. **The breaker.** A release consumes no attempt, so an item that is stopped
   every time would be released forever. It needs its own bound (stops per
   item), and at that bound the park is sticky and for an operator.
4. **The verify would stop running on stopped work**, which is a behaviour
   change with a cost: today a stopped step that had in fact finished ticks.
   Verify first, and release only if it fails, keeps that.
5. **PREPARE has to be skipped or told.** The executor drops the session at
   PREPARE by rule (SPEC.md §16, per-item freshness). Continuing means the
   next attempt's first step resumes instead, so `step_tools.CONTINUES_SESSION`
   stops being a fact about a step and becomes a fact about a step and how the
   last attempt ended.
6. **Cost.** A resume re-reads the transcript. `step_tools.CONTINUES_SESSION`
   records what that cost COMMIT (37% of a run's bill), and the session being
   resumed here is by construction a long one. It is the right trade only if
   redoing the work costs more, which is likely for an hour-long step and has
   not been measured.

Until then the progress note is the continuity, and it is the cheap kind.

### A non-zero exit still records no usage

`tests/test_delegate_executor.py::test_nonzero_exit_is_a_failure_result` pins
`usages == ()` for a CLI that prints a report and exits 3, and that pin was
held. The stream now has the usage in hand on that arm exactly as it does on a
stop, so a CLI that crashes an hour in loses its usage for a reason that is
now only the test. One line in `DelegateExecutor.run_step` and one assertion.

### The step's text is the last result, which may not be the agent's note

A session that leaves a background job running prints a result, stays alive
until the job ends, is woken, and prints another (spike capture s4). The json
format printed the last one and the stream transport keeps that, so nothing
changed. But the last one is then a remark about the job ("The background
command finished with exit code 0") and the first is the note the step was
asked for, and that text is what EXECUTE hands to COMMIT. The step prompt now
says to leave nothing running, which makes this rarer and does not remove it.

The same capture is why token counts changed for such a session: each
result's `usage` covers the turns since the previous one, so the json
transport reported 24 of 182 output tokens there. The stream transport sums
them. A step with one result, which is nearly all of them, is unaffected.

### A cgroup per step would close the gap in the cleanup

`supervise.reap_tree` kills what the sampler saw under the step's root, by pid
and start time. A process that double-forks away and exits its parent between
two looks of the sampler (`footprint.SAMPLE_INTERVAL_S`, 1 s) was never seen
and is not killed. A cgroup holds its members whatever they do to their
parentage. `systemd-run --user --scope` would give one per step where a user
systemd is running; it was not tried, and the harness runs on machines where
it is not there.

### The claim TTL is now four hours

`lifecycle.DELEGATE_CLAIM_TTL_S` and `progress.DELEGATE_HEARTBEAT_TTL_S` are
derived from `DELEGATE_STEP_TIMEOUT_S`, which became the 14400 s backstop. A
loop that dies mid-step therefore takes that long to be called dead by the
heartbeat alone (the pid check in `progress.loop_liveness` is much faster and
is unaffected). The supervisor sees the step's stream every second and could
beat the claim and the loop's heartbeat from it, after which both TTLs could
come down to minutes. Not done: it changes what a heartbeat means and deserves
its own change.

### The Codex route is not supervised this way

`codex_backend.CodexExecutor` still runs its step under a wall-clock timeout
and is not asked to keep a note or bound its commands. Everything here hangs
off `DelegateExecutor`; nothing was run against `codex exec` to see what its
stream carries.

## The bubblewrap sandbox arm, and what it does not match

Added 2026-12-06. On Ubuntu 26.04 (Linux 7.0.0-44) the probe
`unshare --user --map-root-user --mount true` exits 1 with `unshare: write
failed /proc/self/uid_map: Operation not permitted`, while `unshare --user
true` exits 0: `kernel.apparmor_restrict_unprivileged_userns` is 1, so the
namespace is created under the `unprivileged_userns` AppArmor profile, which
denies every capability. The setuid `newuidmap` route gets the map written
and then fails at the mount (`cannot change root filesystem propagation:
Permission denied`). `/usr/bin/bwrap` has its own profile and works, so
`safety.sandbox_mechanism` falls back to it and the run is sandboxed on this
machine without any system setting changing.

What the arm does not match, each measured:

- A command inside it cannot start a second bubblewrap (`bwrap: No
  permissions to create a new namespace`, exit 1). A verify that drives
  something sandboxed with bwrap (flatpak, some browser test rigs) would fail
  there and pass unsandboxed. There is no flag to turn the sandbox off.
- `--die-with-parent` does not kill the command when bwrap is killed, so the
  timeout kills the process group (`verify._run_in_group`). A command that
  leaves the group (`timeout(1)`, `setsid`) survives it, as it survives the
  kill on the other two arms.
- Which secrets exist is decided in the harness before the command starts,
  not inside the namespace.

The system setting that makes the `unshare` arm work instead, not applied:
`sudo sysctl kernel.apparmor_restrict_unprivileged_userns=0` (machine wide,
and it removes the restriction for every program). An AppArmor profile
granting `userns` to `/usr/bin/unshare` alone would be narrower; that one is
untested here.

## The repair step: what was left out

Added 2026-12-07 with `plimsoll/repair.py` (SPEC.md §3's amendment of that
date). Each of these was seen while building it and none is closed.

### A gated landing takes no repair

A parallel build item lands through `isolation.LandingOrder`, and a failed
verify there is recorded and reset exactly as before. Two reasons, both in
the module's docstring: a model session inside the barrier stalls every
sibling waiting behind it, and the item's worktree does not contain what its
siblings landed, which may be what its verify failed on. A repair there would
have to release the barrier, re-seed the worktree from the moved run root and
queue for a second landing, which is most of a retry. The retry it gets
instead is usually dispatched alone, lands without a barrier, and is offered
a repair like any serial item.

### Whether resuming the session is cheaper than a fresh one is not measured

REPAIR is in `step_tools.CONTINUES_SESSION`, so on the delegate routes it
continues the session PREPARE and EXECUTE shared. The argument is that the
session already holds everything the repair needs to know about the work.
The counter-argument is the one that took COMMIT out of that set: a resume
re-establishes the whole transcript, and by the time a long verify sequence
has finished the prompt cache has usually expired. No run has priced the two
against each other. The first few `step.model` events with `step: "REPAIR"`
are the measurement, and removing one word from that set is the whole change
if it goes the other way.

### A verify that hung gets no repair

Exit 124 is excluded (`repair.NOT_A_JUDGEMENT`) because the harness's own
timeout produces it and a hang usually says more about the machine than about
the tree. A verify command that wraps its own program in `timeout` and gets
124 from a real defect (a game loop that never exits) is excluded with it,
and that one a repair might well have fixed. Telling the two apart needs the
harness to know which timeout fired, and `verify._run_shell` reports both as
the same number.

### The repair step sees only the tail of the failing command's output

The brief carries the last `payload.RETRY_OUTPUT_CHARS` of what the failing
command printed, from the receipt. A command that redirects its own output to
a file prints nothing, and the brief then says so. A delegate is also told
where the verify ran, so it can read the file there. That worked for the case
this was built for and is a pointer, not a guarantee: a log the verify wrote
under a path the harness discards (`loop._verify_artifacts`) is gone before
the step starts.

The harness-owned loop gets less, and knowingly. Its REPAIR step holds
`read_file` and `write_file` rooted at its worktree: it cannot run the
failing command and cannot read the run root, so it is not pointed at either
and works from the output tail alone. For a verify that redirects its output
that is nothing at all. Copying the verify's log files into the worktree
would close it, and needs a rule for which files are logs.

### Smaller things

- `worker_footprint` rows are keyed on attempt and step, so with
  `--max-repairs` above 1 a second REPAIR step's footprint replaces the
  first's. The peak that survives is the later one, not the larger.
- A repair that the item ceiling stops, or that is followed by a park or a
  pause, leaves its `started` and `finished` edges in the stream and no
  `repair` key on the edge that ends the attempt. `progress.repair_line`
  reports those as a remainder and does not name them.
