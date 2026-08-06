# Roadmap

Ordered by what protects or proves what already exists, not by size. Items are
grouped where they are really one piece of work. Each says what kind of work it
is, because some of these need a decision before anyone can build them.

`LATER.md` holds the gaps and their evidence; `DIVERGENCES.md` holds where the
spec and the implementation disagreed; `PARALLEL-BUILD.md` holds the staging for
concurrent build items. This file holds only the order.

Written 2026-08-03, when the suite stood at 1,134 tests and stages 0 to 3 of
parallel builds were merged.

---

## 1. Prove concurrency on a live run

**Kind:** a run, plus an agent to supervise it. Not a build.

Everything about parallelism currently rests on the test suite. This project's
own record is that a live run finds, in its first twelve minutes, things 1,000
passing tests did not: `r_bf597934b31e` turned up three defects that way, and
`r_136b30b1ef70` turned up two more in the harness driving it.

Stage 2 has never run live. Neither has stage 3's conflict rendering, nor
whatever stage 4 lands. One run at `--max-parallel 4` exercises all of them.

Cheapest item here, and it gates the rest: if concurrency misbehaves in the
field, everything below reorders.

> **In progress, 2026-08-04, on a second machine.** `r_bb72cd6e0801` is
> proving the same point again: two real defects found and fixed already,
> neither visible from the test suite alone.
>
> **The gate refused an honest multi-command verify.** Item 10 (scope
> `filters/`, `tests/`) exited 0 on every command and was refused
> `tick refused (stale)` twice regardless, because its own two verify
> commands' bytecode droppings moved the tree between them and the old gate
> demanded a verify sequence leave the tree exactly as it found it, which no
> multi-command sequence can do. This is `docs/LATER.md`'s "A verify's own
> bytecode still moves the tree when the item's scope is a directory,"
> reasoned but unobserved when it was filed 2026-08-03 (this run is the
> observation). Closed `732beed`, `docs/SCHEMA.md` §1 carries the amended
> clause.
>
> **D12's own test suite passed for the wrong reason.** The docker probe's
> tests narrowed `PATH` to one fixture directory; `verify._run_shell` wraps a
> probe in `unshare` when sandboxing is available, a narrowed `PATH` cannot
> find `unshare`, and the probe failing to start read as "docker absent," so
> the suite was green on a machine without docker and would have failed on
> one with it, the negative control passing for a reason that was not the one
> it claimed. Closed `d483692`. Found only because this run happened on a
> second, real machine.

## 2. Commit integrity

**Kind:** build, with one design question inside it.

Two defects, one subject: who owns a commit, and what ends up in it. Both can
attribute one item's work to another without saying so.

- **A parked item's rejected diff stays in the run root.** The next item's
  `git add -A` takes it, so one item's refused work is committed under another
  item's name, with that item's receipt attesting to a tree it did not produce.
  Stage 2 fixed this inside a batch, by rolling the run root back to HEAD before
  releasing the barrier. The same rollback belongs on the serial path, where
  today it happens only at the next attempt of the same item, and not at all if
  the item parks.
- **The delegate commits on its own**, on every item of `r_bf597934b31e`,
  unprompted, under `--permission-mode bypassPermissions`. The step prompt now
  asks it not to. A prompt is not a guarantee, and `isolation.COMMIT_LOCK` is a
  `threading.RLock`, which excludes a separate process from nothing. See
  `LATER.md`, "The delegate commits, and nothing can stop it", for what would
  close it and why the obvious check is unsafe under concurrency.

> **Done, 2026-08-04, with one item split out.** The first bullet was already
> closed when this was written: `3f35ee6` moved the rollback to
> `loop._roll_back_landing` and calls it from the serial path's `finally` as
> well as the gated one, on 2026-08-03, the same day this file was written.
> `tests/test_commit_integrity.py` now measures it rather than assuming it.
>
> The second is detected, not excluded. `loop._foreign_commit` compares HEAD
> across the landing, an interval over which the run root belongs to one item
> on both paths, which is why it needs no path scope. A moved HEAD turned out
> to be two findings: an additive commit leaves the tree the verify passed, so
> the receipt is honest and only the record under-reports, and
> `run.on_foreign_commit` (schema v25) chooses between failing the item and
> correcting the record. It defaults to correcting, because the only
> measurement of the rate is six of six on pre-stage-1 code. An ancestry break
> is not a setting: a commit an earned receipt cites can stop being reachable,
> so it halts on every value.
>
> Split out and open, and the reason the second bullet is not closed:
> `step_tools` gives COMMIT no tools and is consulted only by the loop
> executor, while the delegate's argv carries no tool restriction at all, so a
> delegate COMMIT session holds every tool in the run root after the gate has
> been earned. It can commit, which is now seen, and it can write, which no
> receipt covers. Filed in `LATER.md` as "COMMIT has no tools on one path and
> every tool on the other".

## 3. A run ends for a reason that is true

> **Done, 2026-08-03.** All three closed. `interpret.run_acceptance` executes
> the criteria at the boundary and `lifecycle.goal_verdict` turns the result
> into the `end_reason`, with `goal_unverified` added at schema v21. On an open
> run they run strictly after growth declines, because a frontier still growing
> has work coming. `interpret.completed` is emitted rather than deregistered,
> carrying the criteria, so a dead registered type became the store the ending
> reads back.

**Kind:** design, then build.

Three things that are one thing. The project's whole argument is that a tick is
earned or it does not exist. At the item level that holds. At the run level it
does not.

- **`goal_verified` is recorded when an open run ends because growth was
  capped**, while nothing ran the acceptance criteria. The `end_reason` CHECK
  admits two values and the honest reason currently rides in the `run.ended`
  payload instead.
- **`interpret.acceptance` reaches `SPEC.md` and no executor.** Executing those
  criteria at the growth boundary, and letting them decide, is what would make
  the ending honest rather than asserted.
- **`interpret.completed` is registered in `SCHEMA.md` §3 and emitted by
  nothing.** The same shape one level down.

## 4. Instruments that mislead

> **Done, 2026-08-03.** Both closed, and neither needed a schema change. The
> correlation `LATER.md` called hard turned out to be available without an
> attempt id: `attempt.ended` carries the attempt's own seq and `record_failure`
> emits it immediately before the failed edge, so one item's stream joins them
> by adjacency. Narrowing was worse than recorded here: the `--max-parallel` cut
> was entirely silent, not merely stderr-only. Both bounds now ride a field on
> an existing event type.

**Kind:** build; the second may need a schema decision.

- **`verify.suspect` can blame a verify that never ran.** Two apply conflicts on
  the same file produce identical error text, and the heuristic fires on
  identical text, so an operator is pointed at a check that never executed.
  Stage 3 keeps it out of the prompt; the event remains. Closing it needs the
  `landing` field correlated per attempt, and the event table has no attempt id.
- **Batch narrowing is stderr only.** `isolation` logs "narrowing the batch to
  N" and no event records it, so a reader can infer a run *could* have been
  narrowed from the run-start capacity pin, but not that it *was*, or when.

This project has shipped five instruments that lied and fixed each one
afterwards. These are the two known remaining.

> **Three more, 2026-08-05 (`r_96187080b710`), all fixed.** The count above
> stands as it was written; this is what has happened since. The conflict path
> extractor stored a sentence where a filename belongs: git's binary refusal has
> no colon after `error: `, `[^:]` matches a newline, and the capture ran into
> the next line, which was the line that named the file plainly. The shapes are
> now read off git (a scratch repository across text, binary, add, modify,
> delete, mode, symlink, corrupt patch, colon-in-path; cross-checked against the
> format strings in the binary) and an unknown shape now yields nothing rather
> than a confident sentence. The discard count counted `_verify_artifacts`
> calls, not files, and the comment at the site asserted the failing invariant
> as if it held. `passed_at_freeze` was recorded and rendered only in a
> terminal, and only on an *unverified* ending, so the shape it qualifies most,
> a verified ending resting on a vacuous criterion, printed nothing anywhere;
> it now renders under the verdict in `progress`. That makes eight shipped and
> fixed.

## 5. Suite health

**Kind:** build.

`test_parallel_build.py::test_m1_a_conflicted_landing_is_recorded_counted_and_survivable`
fails on a loaded machine: `capacity.affordable_workers` narrows the batch to
one worker under 2560 MiB, the two items run serially, and the conflict the test
is about never happens. Reproduced deterministically by forcing the probe to
report 1200 MiB.

Worth sweeping for other capacity-dependent and timing-dependent tests in the
same pass.

> **Update, 2026-08-03.** Mostly closed, and one residue. Forcing the probe to
> 1200 MiB turned out to fail fourteen tests across five files, not the three
> filed, and to leave two more passing while proving less, which is the worse
> category. `tests/conftest.py`'s `pinned_capacity` states the machine for the
> files that dispatch batches and deliberately not for the ones that read it.
> A fifth flake was found while running: `test_devlog_race` called
> `db.reconnect` from inside its worker threads, which `lifecycle._drive_batch`
> had already stopped doing for that exact reason with nothing asserting it.
>
> **Still open: `test_m1_a_conflicted_landing_is_recorded_counted_and_survivable`
> fails under heavy load for a reason that is no longer capacity.** The pin is
> applied to that file, autouse and file-wide, and the test passes alone and in
> three consecutive runs of its own file. It failed once in three full-suite
> runs, on the run that took 431s against a normal 270s because another agent's
> suite was running concurrently. Cause unknown. Not diagnosed, and it should
> not be called fixed until it is.

A suite that fails for environmental reasons is a suite people learn to ignore,
and it is the only automated evidence this project has.

## 6. Metering

**Kind:** build, plus one measurement that needs a live run.

- **A growth turn's cost is recorded nowhere**, so `bounds.ceiling_observed`
  cannot see it. Not new: INTERPRET's and PLAN's usage go nowhere either.
  Needs a column.

  > **Closed, 2026-08-04 (schema v23).** Turned out to need an event, not a
  > column: `plan.consider_growth`'s billed `Turn.send()` call is recorded by
  > a new `growth.turn` event on every path that reaches it (grown or
  > declined), never on the refusals that precede it (nothing spent, nothing
  > to record). `bounds.run_spend_usd` now sums it alongside
  > `attempt.cost_usd`, so the ceiling sees it. `docs/SCHEMA.md` §3 carries
  > the row and the design reasoning (why not `plan.frozen`: most of what
  > this records is a call that did not grow the frontier, and that event's
  > name asserts a freeze happened). INTERPRET's and PLAN's own usage is
  > still nowhere, unchanged, and still not this bullet's problem to close.
> **Closed 2026-08-06, and not by re-sourcing the constant.** It is a guess
> only until a target has been measured. `plimsoll/footprint.py` samples the
> peak summed RSS of each delegate step's whole process subtree from inside the
> harness that forked it, records one row per step in `worker_footprint`
> (schema v28) in the target's own `state.db`, and `capacity.worker_memory`
> reserves the nearest-rank p95 of those peaks times 1.5 once there are 30 of
> them from 3 distinct runs, excluding the asking run's own. Short of that bar
> the constant is what a run uses and `worker_memory_measured` stays false,
> which is every first run against a target and every run on a platform with no
> readable `/proc`. `WORKER_MEMORY_MB` itself is untouched at 1024. The two
> hand-samples that motivated this (25 observations across 2 runs) would still
> not clear the bar, and a test asserts it.

- **`WORKER_MEMORY_MB` is still a guess.** It now says so in the data
  (`worker_memory_measured: false` rides in every run's pinned capacity), which
  is honest but not closed. Closing it means sampling a delegate step's whole
  process-tree peak RSS across enough real steps to be a distribution, which
  needs a live run under observation, so it pairs with item 1.

## 7. D12, the memory store

**Kind:** a phase of work. Design first, and its own quiet tree.

`SPEC.md` §6 specifies a durable and volatile split, a probe command carried by
every volatile entry, and a re-probe at the first step of every run. Three of the
four mechanisms do not exist. It is the largest known gap and the only item here
that is a feature rather than a repair.

Last deliberately, and it moves to the top the moment plimsoll is run repeatedly
against the same project, which is what a phase 2 of `llm-brain-alt` would be. A
cached negative capability is the expensive kind: it does not stop a run, it
quietly redirects it into workarounds, and every workaround looks like diligence
in the log.

> **Amendment, 2026-08-04.** Built (schema v22; see `docs/DIVERGENCES.md` D12 and
> `notes/memory-design.md`'s dated amendment for the full account), merged to
> `main` at `ac34d86` and pushed. `SPEC.md` §6's four mechanisms all exist: the
> durable/volatile split (`probe`/`observation`/`memo`, `plimsoll/memory.py`),
> the probe carried by every volatile entry, re-probe at the first step of
> every run (`cli.cmd_run`, alongside `_commit_preamble`) plus at two of the
> design note's three consequence points (the toolchain preflight's park
> decision and `plimsoll finding`'s `ruled_out` gate — the third, a mid-run
> `assumption` writer, does not exist to attach to), and the `[Gemini CLI]`
> hierarchy with an index in `plimsoll/payload.py`'s pinned set reaching both
> executors.
>
> What this item does **not** close, so a future reader does not have to
> rediscover it by reading code: `memory.contradicted` fires and is not
> rendered anywhere under `progress`; nothing auto-repairs work built on a
> contradicted probe, by design ("flag, do not repair," and there is not yet a
> citation edge from `assumption`/`memo` to the `probe` that justified them to
> repair *from*); `safety.py`'s masked-secret rules are not applied to probe
> output (a judged trade-off, not an oversight — see the build's own report);
> and the store's reach across separate `plimsoll run` invocations depends on
> them sharing one `state.db`, which is true today because both live under the
> same `.plimsoll/` but is not a documented guarantee anywhere else in the
> tree. Each of those is now a candidate roadmap item in its own right rather
> than folded into this one's "done".
>
> **Correction, 2026-08-04, on review.** Two of the four are narrower than
> stated above. The `safety.py` claim was a category error: its masking
> (`is_masked_path`, `sandboxed_argv`) refuses reads and writes against named
> *paths* (`.env`); it has no content-scanning or secret-redaction mechanism at
> all, so there was nothing to "apply" to a probe's stdout. Not a deferred
> item — there was never a matching mechanism to extend. The `state.db`
> sharing fact is now documented, just not where a reader looks first: it is
> stated as fact in `docs/SCHEMA.md` §3's `memory.contradicted` amendment
> ("`state.db` is rooted in the target repository, and a second `plimsoll run`
> invoked against the same directory shares it rather than starting a fresh
> one"), which is a true sentence in the wrong section — §1's data model is
> where a reader checking "does this persist across invocations" would look,
> and it says nothing there. The other two candidate items — `progress`
> rendering `memory.contradicted`, and the missing `probe_id` citation edge —
> are unchanged and are filed in `docs/LATER.md`, alongside a fifth this
> review surfaced: `register_probe`'s upsert carries no host identity.

---

## Dispatching

Items 2, 3, 4 and 5 are file-disjoint enough to run as concurrent agents. Item 1
is a run and should go first or alongside, because its findings may reorder
everything under it. Item 7 wants a quiet tree and a design pass before any
code.
