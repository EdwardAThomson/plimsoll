# Devlog

plimsoll writes a `DEVLOG.md` into every run root it drives. It kept none for
its own development until 2026-08-01, which is a strange omission for a project
whose argument is that a claim without a record is not evidence. This is that
record: what each run was asked for, what it produced, what it cost, and which
defect in the harness it exposed.

The runs are the primary instrument. Almost every bug fixed in this repository
since 2026-07-29 was found by watching plimsoll fail at a real task, not by
reading the code. The unit tests pass in every one of those cases, which is
the point: they test a mechanism against a caller the test supplies itself.
See `LATER.md`, "The failure mode of this codebase is unreachable machinery".

**Where the evidence lives.** `evidence/<name>/` holds the derived documents of
each completed run, copied verbatim from its root. They were previously only in
`~/Projects/scratch/`, which is outside version control, while `DIVERGENCES.md`
cited them as its authority. A citation to a directory that nobody backs up is
a citation with a half-life.

---

## The ledger

Every run to date used the `delegate` executor on a subscription, so no figure
here is money billed. They are what `claude -p` reports as notional cost, and
they are recorded only when it reports them: an attempt that failed or was
abandoned usually records nothing. Treat the totals as a floor on effort, not
as an invoice.

| Run | Started | Items | Reported | Outcome |
|---|---|---|---|---|
| `r_2bafbad92ca9` todo-run-r1 | 07-30 01:33 | 1/11 | $1.64 | abandoned: toolchain preflight blocked a good item |
| `r_abe87faeb35f` todo-run-r2 | 07-30 11:39 | 0/0 | $0.00 | abandoned before PLAN; no events at all |
| `r_f0d47e59d627` todo-run | 07-30 12:10 | 11/11 | $28.36 | **goal verified**, 81 minutes |
| `r_6e9c2170ec0a` spec-audit-r1 | 07-30 14:24 | 0/19 | $0.00 | abandoned: a verify pinned a commit sha |
| `r_1d3d6236a5b1` spec-audit-r2 | 07-30 18:21 | 3/9 | $9.31 | abandoned: per-item cost cap, then a stall |
| `r_5568723a3f33` spec-audit | 07-30 19:59 | 9/9 | $68.89 | **goal verified**; 69 findings, 15 divergences |
| `r_f6dca96683df` comparison | 08-01 01:02 | 10/10 | $53.18 | **goal verified**; 20 axes, 100 verified citations |
| `r_b2c588921361` fixrun | 08-01 16:52 | 16/17 | $59.93 | operator stopped at the closing gate; ten divergences resolved |
| `r_6323a6e98c87` debtrun | 08-01 22:08 | 11/11 | $25.16 | **goal verified**; `DESIGN-DEBT.md`, two stale `LATER.md` sections |
| `r_8d33e3b4185c` nightrun | 08-02 01:18 | 0/6 | $0.00 | blocked at 01:40 on an unsatisfiable verify; dead nine hours |

Reported total to date: **$246.47**.

> **Amendment, 2026-08-02.** The fixrun and debtrun rows were written while
> both runs were still in flight and understated them by a wide margin: fixrun
> read 8/17 and $22.64 against a final 16/17 and $59.93, debtrun 0/11 and $2.99
> against 11/11 and $25.16. Final figures read from each run's `state.db`. The
> attempt tally in the note below is not restated, because five of the ten run
> databases are no longer on disk and a total nobody can re-derive is worse
> than one openly left as it was.

> **Correction, 2026-08-01.** The first version of this section said a delegate
> attempt "records no dollar figure" and called the totals metered spend. Both
> are wrong: all nine runs used the delegate, and 44 of their 61 attempts did
> report a cost. Checking which executor each run used is what turned it up,
> while settling divergence D14. The numbers in the table did not change.

---

## What each run taught

### `r_2bafbad92ca9`: the toolchain preflight blocked correct work

The first real closed run. The item built correctly and blocked anyway, on a
sticky toolchain block owing binaries named `0,.`, `d,t.json`, `path`,
`s.list`, `alpha`, `beta` and `items`. Those are not programs. They are
fragments of the verify command, produced by `toolchain.required_binaries`
parsing a shell string it did not understand.

The function had passing unit tests. It was fixed three times for three
different parse bugs, each time with tests over the function and none over the
path a real verify takes to reach it. This is the first recorded instance of
the pattern `LATER.md` now names.

### `r_abe87faeb35f`: nothing survived

Zero events, zero attempts, no items. The run row exists and nothing else does.
Kept in the ledger because a run that produced no evidence is itself a fact
about what the harness recorded at the time, and an empty row is more honest
than a missing one.

### `r_f0d47e59d627`: the first complete run

Eleven of eleven items, goal verified, 81 minutes, $28.36. A to-do web app
built unattended from one sentence. This is the run the project existed to
demonstrate, and it is worth saying plainly that it worked.

### `r_6e9c2170ec0a`: a verify that pinned a commit

PLAN authored `test "$(git -C .../subject rev-parse HEAD | cut -c1-7)" = 2ecc9d0`
with a clean-tree condition beside it. The verify asserted that the subject tree
was at one specific commit forever. It failed twice, the item blocked at the
retry limit, and nineteen items behind it never ran.

The checklist is frozen by design so that "22 of 24 complete" keeps meaning
something. The cost of that freeze is that one bad constant permanently blocks
correct work. Two mitigations shipped afterwards (PLAN is told not to bake in
mentally-computed constants, and `verify.suspect` fires when every attempt
fails identically), and neither of them fixes a wrong verify. That took until
2026-08-01 and `plimsoll amend-verify`.

### `r_1d3d6236a5b1`: the cost cap fired, and then the run went quiet

`item cost cap tripped: $5.1358 spent > $5.0000 cap`, twice, so the item
blocked at the retry limit. Four items later `stall.detected` fired. The cap
worked exactly as specified. What did not work was anyone finding out: the
stall was recorded in the event stream and `progress` never mentioned it, so
the operator's only view of the run showed a healthy-looking report of a run
that had stopped making progress. That gap is divergence D4, fixed 2026-08-01
in `6bad5e5`.

### `r_5568723a3f33`: the spec audit

Nine of nine, $68.89, 69 findings, each with a command, real output and an exit
status. It read `SPEC.md` and `SCHEMA.md` against the tree at `7ca13af` and
found fifteen places where the specification and the implementation disagree.
Those are `DIVERGENCES.md`, and resolving them is what `r_b2c588921361` is
doing now.

Most of its early effort went on a table with a renderer and no writer. That
is the same shape as D8, still open.

### `r_f6dca96683df`: the comparison

Twenty axes against 23 reviewed agents: 6 established differences, 9 ruled out,
5 gaps where a reviewed agent does better, and 100 citations every one of which
was checked to resolve. Fourteen hours, $53.18.

The ruled-out column is the valuable half. An agent comparison that finds only
advantages is marketing, and this one was built with acceptance floors on
ruled-out and gap rows precisely so it could not be fitted to a favourable
answer after the fact. Three rule-outs were declared before any review was
read.

### `r_b2c588921361`: the divergence run, and what watching it fail was worth

In flight. Eight of seventeen items. It has merged one divergence fix so far
(D10, `ac3592c`), which is a poor return on five hours and $22.64 against its
stated goal.

Against its actual value it is the most productive run to date, because seven
harness defects were found by watching it fail:

| Commit | What was wrong |
|---|---|
| `0e233ba` | the preamble commit was signed with the operator's SSH key, and died when it could not be |
| `e465b03` | a closed run refused to record findings, which made `amend-verify` unreachable on exactly the runs that need it |
| `732d630` | `receipt` stored a hash of the verify output and discarded the output |
| `9bea2e6` | nothing in the package had ever asked how much memory the machine had |
| `aea33b6` | `queue.unblock` existed with no CLI, so unparking an item required faking an amendment |
| `6d9f6a9` | a test inherited the SIGHUP disposition it meant to assert about |
| `ff51233` | a disclosure: `732d630` also carried an unrelated test change, unannounced |

Three of those seven are the unreachable-machinery pattern again. `732d630` is
the one that paid for itself within the day: the four unexplained verify
failures that had blocked item #5 since early afternoon survived two confident
wrong diagnoses (load flakiness, then a busy-spin in a concurrency test), both
disproved by their own controls, because there was no error message kept to
read. Once the output was recorded, the next failure was diagnosed in about
ninety seconds.

### `r_6323a6e98c87`: design debt and stale documents

In flight. Writing `DESIGN-DEBT.md` from the comparison run's gap axes, and
amending two `LATER.md` sections that have gone stale, including the one about
unreachable machinery, which still says the pattern occurred four times.

Nine of eleven items in 77 minutes at $2.52 per shipped item, which is the best
throughput any run has managed, and then it parked on the assembly item.
`toolchain.required_binaries` misparsed its five multi-line `python -c`
verifies and demanded binaries called `p`, `not` and `p+:+n`, which are
fragments of the programs' own source. That is the fourth instance of this
function inventing requirements, and it happened twenty minutes after the entry
above called the first one "the first recorded instance". Root cause: the
parser split on every newline before lexing, so a quoted argument spanning
lines was torn out of its quotes. Fixed in `ce225f4`.

Two further things fell out of unparking it:

**Running the harness from inside the target silently runs the target's copy.**
The first resume was launched with the working directory set to the clone, so
Python put the clone's `plimsoll/` first on `sys.path` and the run blocked
again on the same misparse, against the unfixed parser it had just been
rescued from. Nothing said which harness was executing. Every clone this
project drives contains a `plimsoll/`, so this is the normal case rather than
an exotic one.

**`BLOCKED.md` was never written.** The `EXHAUSTED` banner told the operator to
read `BLOCKED.md`, and the file at the clone's root was the one inherited from
the repository, last touched on 2026-07-29 and describing an item that needed
an API key. Nothing marked it stale. That is divergence D6 with a sharper edge
than the ledger records: an unwritten `BLOCKED.md` is a gap, but an inherited
one reads as current and answers a question nobody asked.

---

### `r_8d33e3b4185c`: twenty-one minutes of work, nine and a half hours of nothing

Six items covering five defects. It reached none of them.

Item #0 did its work correctly. Four of its five verifies passed, including a
negative control, and the suite in its clone stood at 802. The fifth verify
greps `git log <baseline>..HEAD` for the item's own commit message, and no such
commit can exist at that moment: `run_verify` is at `loop.py:1506`, `stage_all`
at 1572 and `commit_item` at 1670, so the harness commits mechanically *after*
verify passes. The assertion was unsatisfiable by construction and would have
failed identically had the agent done everything perfectly, which it appears to
have done.

Attempt 1 was told nothing about attempt 0. It redid the same correct work and
failed the same way. `verify.suspect` fired, saying in the event stream that
the verify might be asserting something the item was never asked to satisfy,
and no one was listening: the item parked, the queue exhausted, the loop exited
at 01:40, and the operator found out at 11:00.

The parking should have cost one item. It cost six, because PLAN had chained
five unrelated defects in five different modules into a straight line, so items
that shared nothing but `tests/` were all waiting on #0.

Four separate defects in one twenty-one minute window, each of which had to be
the one it was to produce this outcome. The whole of 2026-08-02 is the reply.

---

## 2026-08-02: what the failed run was worth

Nine branches, 798 tests to 953, none of it produced by a run. Each defect
below was found by watching runs fail rather than by reading the code, which is
the pattern this file exists to record.

| Fix | What was wrong |
|---|---|
| `fix/watcher-reach` | `watcher.py` was complete, correct, tested, and started by nothing. `--detach` now spawns one, and `run.exhausted` is an alert kind |
| `fix/unjustified-deps` | freeze accepted a dependency edge between items whose declared scopes share nothing |
| `fix/blind-retry` | nothing from a failed attempt ever reached the model; the failing verify's output was in the receipt row the whole time |
| `fix/operator-window` | the EXHAUSTED banner had no currency check, and `progress` vouched for a `BLOCKED.md` it had never opened |
| `fix/amend-door` | `--negative-control` was optional, stored, and never run |
| `fix/freeze-judgements` | three refusals at freeze, reported as one: unjustified edges, a verify asserting on its own commit, and D13's missing controls |
| `fix/part-escape` | a parallel item's writes outside `parts/<id>/` were committed by nothing and destroyed by the next reset |
| `fix/safe-path` | every run was driven by the code it was editing, and so was the watcher deciding whether it was alive |
| `fix/replan-on-refusal` | nothing handled `PlanError`, so a refused checklist was a traceback and a dead run rather than the free re-plan the refusal assumes |

Three findings from that work matter more than the fixes.

**`verify.suspect` cannot reach a retry that could act on it.** It needs two
identical failures and is only evaluated at the retry limit, which under the
default limit of 2 is the end of the final attempt. The signal that says "the
verify may be the culprit" is emitted exactly when no attempt remains. The
retry prompt now carries the correction path whenever a verify failed at all,
rather than waiting for a heuristic that cannot fire in time.

**`_amend_block` had never rendered on a closed run.** It hangs off
`_findings_block`, which returns empty unless the run is open. Closed runs have
the frozen checklists that need an amendment door, and `e465b03` opened
findings to them for exactly that reason. The instruction describing the door
was shown only to the runs that did not need it. That, and not agent
inattention, is the best explanation for why `amend-verify` has never once been
used by a run under its own steam.

**A required flag broke the door the same day it was built.** Making
`--negative-control` required left both places the step prompt describes
`amend-verify` rendering the old three-flag form, so every agent-initiated
amendment would have been refused on the first try. The test that now guards it
reads the required set off the argparse parser rather than a copy of it.

All three are the same shape as the eleven instances `LATER.md` already lists,
and `plan.frozen`, declared in `SCHEMA.md` §3 and emitted by nothing until
today, makes it twelve. The review-time question that file recommends, *what
invokes this?*, would have caught every one.

---

## Open

- `DESIGN-DEBT.md` does not exist yet; `r_6323a6e98c87` is writing it.
- The `EXHAUSTED` banner has no currency check. `_stall_is_current` exists so a
  recovered stall stops alarming; exhaustion never got the equivalent, so
  `r_b2c588921361` still reports "5 of 17 done, blocked on #5" while it works
  on item #11. An alarm that stays on after the problem is gone teaches the
  operator to ignore it, which is what that sibling docstring says.
- Running the harness from a working directory that contains a `plimsoll/`
  package uses that copy. Nothing warns. See `r_6323a6e98c87` above.
- The two live runs are not archived under `evidence/`, because their documents are
  still being written. Archive them when they end.

> **Amendment, 2026-08-02.** Four of those five are closed and the list is kept
> as it stood rather than edited, so what was open on 2026-08-01 stays legible.
> `DESIGN-DEBT.md` exists. The EXHAUSTED banner has its currency check
> (`fix/operator-window`). The wrong-copy hazard is fixed for the processes the
> harness spawns and disclosed for the ones it does not (`fix/safe-path`), which
> is the closest thing to a fix available: nothing can stop an operator standing
> in a clone and typing `plimsoll`, so `progress` and the run log now say which
> package is executing. `evidence/` still holds neither fixrun nor debtrun, and
> nightrun produced no documents worth archiving, having shipped no items.

What is open now, in the order I would take it:

- **D12, the memory store** (SPEC.md §6). Three of four mechanisms absent, the
  largest known gap, and a phase of work rather than a patch.
- **D15, `loop.py`**. The ledger recorded 1,594 lines and marked it "worse". It
  is 2,123 today, because three of that day's fixes landed in it. The
  §11 god-file clause has been losing for a fortnight.
- **A parallel item's own DEVLOG and FINDINGS writes leave its part directory**,
  so they are committed by a later item or reverted by a retry. See `LATER.md`.
- **The default retry limit of 2** is what makes `verify.suspect` unreachable.
  Raising it to 3 makes the heuristic usable and costs every genuinely failing
  item another full attempt. Undecided, deliberately.
- **The GitHub repository still does not exist.** Licence and NOTICE are in
  place; nothing is blocking it.

---

## 2026-08-03: the first open run, and what it found in the harness

`r_136b30b1ef70` ran three hours unattended in `~/Projects/llm-brain-alt`,
9 of 9 items, `goal_verified`, 69 established findings. It was the first live
exercise of open mode and of frontier growth, both wired the day before, and
both worked.

It also recorded two findings about plimsoll itself, which is the pattern this
file exists to record: the defects came from watching a real run, not from
reading the code.

The work/land split's base is the seed captured when the worktree opens, and
two of the harness's own facilities move the run root away from it on every
open run. `plimsoll finding` rewrites `FINDINGS.md` at the run root, and an
open run's whole currency is findings. Every verify hard-codes
`cd <run root>`, so an agent rehearsing its own verify writes there too. Both
were measured (F-58, F-73); one item lost an attempt to it.

The apply now tries the seed first and, only after git has already refused,
a base that concedes the paths where conceding provably loses nothing. The
alternatives were built and run rather than argued about: re-seeding at land
time fails four of the new tests including stage 1's own protection, and
excluding the harness documents wholesale reverts the render of an item that
recorded a finding and never touched the file.

The transport-abandon landing got the same apply and its first `except`. It
had none, so a refusal there left `run_item` entirely and took the run with
it. Before the split it could not happen; with an agent writing to the run
root mid-work it can.
