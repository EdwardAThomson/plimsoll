# Harness spec — draft 0.1

An autonomous build loop, specified from measured failures rather than from
scratch. Two inputs:

- **A measured run of a prior harness against one real project** — 28 iterations,
  $272.75. What broke and what it cost, cited throughout as "fractal".
- **`~/Projects/agent-reviews`** — code-level review of 23 open-source agents.
  Prior art for every problem below; cited inline as `[agent]`.

Status: Phase 1a built and merged; 1b specified. Benchmarking deferred — the rig in
`agent-reviews/scripts/evals/swebench` can measure this against 6+ harnesses on
a fixed model once it exists.

---

## 1. What it is

A loop that takes **one prompt** and works on it unattended until the goal is
met or the operator stops it — deriving the spec, deriving the plan, committing
as it goes.

The operator may say nothing else. There is no second turn to clarify in, so
everything the loop needs it either infers, decides, or goes and finds out.
Everything it decides, it writes down.

**It does not stop for want of instruction.** Not for a missing spec, not for an
ambiguous prompt, not for a blocked item while anything else is actionable.

**Two things end a run: the goal verifies, or the operator stops it.** Money is
not one of them. A spend ceiling **alerts and keeps working** (§5) — decided
2026-07-28, because on an open problem the judgement "this is no longer worth
what it costs" depends on how much the answer is worth, which the harness does
not know and the operator does. Per-*item* cost caps still abort the item; that
is a different mechanism and it stays (§3).

Two shapes of work follow from that, and the loop tells them apart itself:
*closed*, where the end state can be written down in advance, and *open* —
research, a conjecture, an investigation — where it cannot. Both are supported;
they differ in what gets frozen and what `progress` can honestly report.

Not a chat agent, not a framework. The narrow shape is the point: fractal
proved the shape works and that ~50% of its cost was machinery for a different
shape (recursive agent trees) that this project never used.

**Scope boundary:** single node, no fan-out. If a task needs parallelism, run
two instances against two checklists. Every review that added multi-agent
orchestration paid for it in complexity — `[AutoGen]` never reached 1.0 and is
now in maintenance mode; `[Cline]`'s Task god-file is 3,400 lines. Fan-out earns
its keep on independent work, and a build checklist is not that.

### First: survey what documentation already exists

A run may start in an empty directory or in a project with five years of
history. Generating a spec unconditionally is wrong in the second case — it
either overwrites work or silently competes with it.

So the first thing a run does is inventory, and it is **mechanical, not a model
call**: list candidate documents (`SPEC*`, `PLAN*`, `README*`, `ROADMAP*`,
`ARCHITECTURE*`, `docs/`, `*.todo`, `CHECKLIST*`, ADRs) and classify each by
provenance.

**Provenance is stamped, not guessed.** Every file the harness generates carries
a marker in frontmatter. Unstamped means human-authored.

| provenance | the loop may |
| --- | --- |
| human-authored (unstamped) | **read only** — never edit, never overwrite |
| harness-generated (stamped, prior run) | regenerate, but diff against the old version and record what changed |

That rule is absolute and it is the reason the survey exists. Autonomy plus
write access to a human's design documents is how a run destroys something more
valuable than it creates.

The inventory feeds INTERPRET as context, so it costs nothing extra, and
INTERPRET makes one of three decisions:

| finding | decision |
| --- | --- |
| nothing usable | **create** — derive spec and checklist from the prompt alone |
| sufficient documentation | **adopt** — build against what exists; derive only the checklist |
| partial | **extend** — generate what is missing, leave what is there untouched, record the seam |

Where an existing document and the prompt disagree: the document is
authoritative about the *project*, the prompt is authoritative about *this run's
scope*. Reconcilable conflicts go to `ASSUMPTIONS.md`. Irreconcilable ones —
the prompt asks for something the spec forbids — stop the run before any code is
written, which is the cheapest moment to stop.

### Missing documentation is work, not a blocker

**The loop never stops because a document is absent.** If the spec does not
exist it writes one; if it cannot write one because it does not know enough, it
researches until it can, and records what it decided. A run that halts asking
for input has failed at the only thing it exists to do.

The same applies mid-run. An item that turns out to need a decision gets the
decision made and logged to `ASSUMPTIONS.md`. An item that needs a fact goes and
gets the fact. Neither is an interruption; both are work.

What was a sufficiency *gate* is therefore a sufficiency *classifier*. It does
not decide whether to run — it decides which shape the run has.

### Autonomy is a dial, not a switch

`[Plandex]` ships five autonomy presets — full / semi / plus / basic / none /
custom — each independently configuring auto-continue, auto-build, auto-apply,
auto-exec and auto-debug. That is the right structure and it is cheap: the
behaviours are independent flags, and the presets are named bundles of them.
Designing autonomy as a binary means rebuilding it the first time a single run
wants supervision.

Independent flags:

| flag | when off |
| --- | --- |
| `auto-continue` | stop at each item boundary for a go-ahead |
| `auto-decide` | ambiguity halts instead of writing to `ASSUMPTIONS.md` |
| `auto-exec` | shell commands need approval |
| `auto-grow` | open runs cannot extend the frontier unaided |
| `auto-push` | push without a human (§9 — off in every preset shipped) |

| preset | flags |
| --- | --- |
| **full** | everything except `auto-push` |
| **supervised** | `auto-exec` only — decides nothing, continues nothing |
| **review-gated** | full, minus `auto-continue` — it works, you approve each item |
| **dry** | nothing; it plans and writes documents, executes nothing |

**`full` is the default**, because the loop's purpose is to be left alone.
`dry` is worth having for its own sake — pointing it at a prompt and reading
`SPEC.md` plus the checklist without a line of code being written is the
cheapest way to find out whether it understood you.

### Closed runs and open runs

The two shapes need different machinery, and forcing one into the other is why
the design above did not fit *"find an open conjecture and solve it"*.

| | **closed** | **open** |
| --- | --- | --- |
| example | build a RAG demo | solve a conjecture; investigate a question |
| end state | definable up front | unknown, possibly unreachable |
| checklist | full, frozen at PLAN | a **frontier** that legitimately grows |
| done when | every item ticks | the goal verifies, or you stop it |
| progress | items done / total | established results, ruled-out approaches |

INTERPRET classifies the run and says which in `SPEC.md`. A prompt whose end
state it cannot enumerate is open — that is a finding about the problem, not a
deficiency in the prompt.

**On an open run the goal is frozen and the frontier is not.** The goal
statement — the conjecture, the question — is written once at INTERPRET and is
immutable for the life of the run. Sub-problems can be added, split and
abandoned freely; the thing they must serve cannot be edited. That is what
replaces the checklist freeze: an agent that cannot restate the goal cannot
drift toward an easier one, which is the failure the freeze existed to prevent.

Every frontier item carries one line saying how it bears on the goal. Items that
cannot state it do not enter the frontier.

### Verification without an end state

Open runs still verify — the oracle is just a different one, and for several
open problems it is stronger than a test suite:

| claim | `verify` |
| --- | --- |
| a proof | a proof assistant accepts it — Lean, Coq, Isabelle. Mechanical and total. |
| a counterexample | it is exhibited and checked |
| a literature claim | the citation resolves and says what is claimed |
| a computation | the code runs and the number is recorded |
| an approach is dead | the obstruction is stated and itself checks |

A conjecture is unusually well suited to this: proof checking is exactly the
receipt model (§3) with a machine that cannot be talked round. Where no such
oracle exists, the item is `inquiry` and verifies that the work happened, never
that the conclusion is true.

**Ruled-out approaches are results.** They go in `FINDINGS.md` with their
obstruction, and they are re-read before the frontier grows. Without this an
unbounded run rediscovers the same dead end indefinitely — the single most
likely way for a long autonomous run to spend a lot and establish nothing.

### Not every project is a build

The user may ask for research, an audit, a migration, or a report. These have
documentation and verification shapes that differ, and forcing them into
"software with tests" produces vacuous ticks.

INTERPRET classifies each item as one of two kinds:

| kind | the claim | `verify` proves |
| --- | --- | --- |
| **build** | the artifact works | it works — tests, a running service, an assertion |
| **inquiry** | the question was investigated | *the investigation happened* — the source was read, the query returned, the experiment ran and recorded a number |

This is P1 applied honestly to research. You cannot verify that a conclusion is
true, and pretending otherwise is how an agent ticks "determined that X" having
determined nothing. You *can* verify that the evidence exists and is recorded —
which is exactly fractal's rule, *no box ticked on a verification that did not
happen*, with "verification" meaning the work rather than the outcome.

Inquiry items accumulate into `FINDINGS.md` (§7). A research run's deliverable
is that file plus its evidence, and its checklist tracks coverage of the
question rather than completeness of an artifact.

### Prompt → spec → checklist, each frozen in turn

The operator supplies a prompt. The loop produces everything else:

```
PROMPT ─┬─INTERPRET─▶ SPEC.md ──freeze──▶ PLAN ─▶ checklist ──freeze──▶ build
SURVEY ─┘            ASSUMPTIONS.md
                     (adopt │ extend │ create)
```

Both artifacts are committed **before the first item is built**, so the very
first thing in the log is what the loop thinks it was asked to do. If it
misread the prompt, that is visible in the first minute of a run rather than
discovered at the end.

**The freeze is a minority position and should be held as one.** `[OpenClaw]`
ships an `update-plan` tool: the agent owns its plan and rewrites it as it goes.
`[Gemini CLI]` has `WriteTodos`; `[Goose]` a Todo extension; `[Hermes]` LLM-driven
decomposition straight into the board. Every one of them lets the agent edit the
plan mid-run. Nothing in the review set freezes it.

That is worth taking seriously rather than explaining away. The argument for
freezing is not that mutable plans fail generally — evidently they work — it is
narrower: under **full autonomy with nobody reading the output until the end**, a
mutable plan and a self-authored spec remove the last fixed point against which
"done" means anything. The reviewed agents mostly run with a human in the loop,
where a drifting plan is visible immediately. This one does not.

The honest version is that this is untested design against shipped prior art.
It is §13 Q6, it is decidable by running a closed job both ways, and it should
be decided that way rather than by argument.

**On a closed run the freeze is the control.** Once frozen, the loop can tick
items; it cannot add, remove, reorder or reword them, and it cannot amend the
spec. New ideas go to `LATER.md` (§7) and the run continues. An agent that can
edit its own definition of done has no definition of done — it drifts toward
whatever it finds easy, and "22 of 24 complete" stops meaning anything. Frozen,
the fraction is real, which is what makes `progress` (§7) worth reading.

**On an open run only the goal freezes.** The frontier grows and shrinks as the
work demands, and `LATER.md` is used for genuine scope creep rather than for
legitimate new sub-problems. The distinction is the traceability line: a
sub-problem that serves the frozen goal belongs on the frontier; one that does
not is creep no matter how interesting.

**A derived spec must be falsifiable or it is not a spec.** Every goal statement
carries an acceptance criterion that is a *command* — something that can exit
non-zero. If the loop cannot write a command that would fail when the goal is
unmet, the goal is aspirational and does not become a checklist item; it goes to
`ASSUMPTIONS.md` as an acknowledged gap. This is §3's receipt rule pushed up one
level: the same discipline that stops a false tick stops a vacuous goal.

**Self-authored tests are the exposed surface.** When the operator supplies the
spec, the tests are checked against an external intent. When the loop supplies
both, nothing external contradicts it, and the failure mode is a test that
cannot fail — fractal's `npm test` covering 8 of 21 and staying green, but now
with no one to notice. §10's negative controls stop being good practice and
become the load-bearing check: every `verify` ships a deliberately broken input
proving it fails, and the receipt records that it did.

**Ambiguity is decided, not asked.** There is no one to ask. Each interpretive
choice — stack, scope boundary, what "done" covers — is resolved and written to
`ASSUMPTIONS.md` with the alternative that was rejected. This is the artifact
that tells the operator, afterwards, why they got what they got.

**Nothing in the spec that is not traceable to the prompt.** §11's scope
tripwire applies at interpretation time, not just at build time — it is cheaper
to catch invented scope in a spec line than in 400 lines of committed code.

Each checklist item declares five things:

| field | why |
| --- | --- |
| `id` | stable across edits; what the commit trailer and the receipt cite |
| statement | one line, imperative, what will be true when it is done |
| `verify` | the command(s) that prove it — see §3's receipt rule |
| `deps` | item ids that must be ticked first |
| `owner` | `agent` or `HUMAN` |

`deps` is load-bearing rather than decorative. Fractal's `core-plan.md` had a
genuine critical path — policies before schema because policies shape the
schema, schema before seed, seed before corpus, both lanes before the router —
and the harness refuses to start an item whose deps are not ticked. `HUMAN`
items are skipped and reported, not attempted; fractal had 2 of 24 and correctly
left them alone. The loop marks an item `HUMAN` at generation time when it needs
a credential, a purchase, or a physical action — and a run that generates
nothing but `agent` items is the normal case, not a special one.

**Sizing rule: one item, one verification, one diff.** If an item needs two
verifications that can fail independently, it is two items. This is not
tidiness — §9 makes the tick and the commit a single atomic claim, and that
claim is only meaningful if one thing is being claimed. An item too large to
verify in one command is also too large to bisect, review, or revert.

---

## 2. Design principles, each traceable to a failure

| # | Principle | Came from |
|---|---|---|
| P1 | Never tick a box on a verification that did not run | fractal's one unambiguous success — held 28 iterations |
| P2 | Coordination cost must be proportional to coordination | 44.7% SYNC on a zero-child run |
| P3 | A big read must not tax subsequent steps | one doc at PLAN made the next SYNC 26× its twin |
| P4 | Environment facts expire; capabilities are re-probed | cached "no Docker" → ~$77 of static workarounds |
| P5 | Gate the irreversible step, not the reversible one | personal email pushed to a remote in one command |
| P6 | A check that reports nothing must fail loudly | 3 monitors that silently reported all-clear |
| P7 | Progress is a first-class output, not a log to grep | had to write three tools to see anything |

P1 is the one that must not rest on prompt wording — §3's verification receipt
is its mechanism, and the assessment's attribution section is the argument for
why prose alone is insufficient.

---

## 3. The loop

```
once per run:   SURVEY → INTERPRET → PLAN → freeze
per item:       PREPARE → EXECUTE → REVIEW → COMMIT
every N items:  DOC AUDIT
```

**SURVEY, INTERPRET and PLAN run once, not per item.** Fractal's PLAN was
per-iteration and cost 8.8%; here the run-level plan is a single call that
produces the whole checklist, and per-item planning folds into PREPARE. SURVEY
is a mechanical file inventory (§1) and costs nothing. INTERPRET writes
`SPEC.md` and `ASSUMPTIONS.md`; PLAN writes the checklist; the harness freezes
both and commits them as the first commit of the run.

The two model calls are cheap against a run of dozens, and everything else is
measured against their output, so they get the strong model regardless of what
§5 says about tiering.

### Item states — adopted from `[Hermes]`

An earlier draft made `BLOCKED.md` do two jobs: tell the operator what is owed,
and hold the loop's knowledge of what it cannot currently do. A flat file is the
wrong structure for the second. `[Hermes]`' Kanban fleet already solves it with
a durable SQLite work queue — `triage → todo → scheduled → ready → running →
blocked → review → done`, `task_links` forming parent/child DAGs, `task_runs`
carrying retry history, and a `failure_limit` that **auto-blocks a task rather
than halting the board**. That is precisely the park-don't-stop behaviour this
spec needs, built and running.

Take the state machine, drop the fleet. Scheduling and multi-worker claiming are
solved for a problem this project does not have (§1). The states, reduced to a
single worker:

```
pending ──▶ ready ──▶ running ──▶ verifying ──▶ done
              ▲          │            │
              │          ▼            ▼
              └────── blocked      failed ──▶ (retry, then blocked)
                         │
                         ▼
                    abandoned          (open runs only: a ruled-out approach)
```

| state | meaning |
| --- | --- |
| `pending` | on the frontier, deps unmet |
| `ready` | deps met, nothing claimed it |
| `running` | claimed, with a heartbeat |
| `verifying` | work done, `verify` executing — the tick is not yet earned |
| `done` | receipt written (§3) |
| `failed` | attempt exhausted; retries recorded, not overwritten |
| `blocked(dependency)` | waiting on something that may arrive; **auto-clears** |
| `blocked(sticky)` | deliberate handoff; clears only on explicit unblock |
| `abandoned` | open runs: ruled out, with its obstruction, into `FINDINGS.md` |

**`blocked` splits in two, from `[Hermes]` `_has_sticky_block` (#28712).** A
block the loop raised because a dependency is unmet should auto-clear when the
dependency lands. A block raised deliberately — this needs a human, this needs a
credential — must not silently auto-recover, or the handoff is lost. Hermes
distinguishes them by event type: an operator/worker `kanban_block` emits
`blocked` and is sticky; a circuit-breaker trip emits `gave_up` and is
recoverable. Same distinction, same reason.

**The failure counter survives auto-recovery**, from `[Hermes]` (#35072). Their
comment describes the cycle exactly: *block → auto-recover → respawn → budget
exhausted → block → …*, forever, because the counter reset on each recovery and
the breaker never tripped. So:

- `consecutive_failures` persists across recovery; it is cleared by success, not
  by promotion
- an item at the failure limit is **not** promoted out of `blocked`, even when
  its dependencies are satisfied
- the limit resolves identically wherever it is read, or the promoter and the
  breaker disagree about when an item is permanently blocked

This matters more here than it does in Hermes. An unattended open run has no
cost cap by default (§1), so an item cycling between blocked and ready is a loop
that bills indefinitely and looks busy the whole time.

`verifying` is a distinct state rather than a step inside `running` because the
two fail differently — code that did not compile is not the same event as a
`verify` that returned exit 2, and collapsing them is how a harness reports a
failed build as a failed test.

`BLOCKED.md` becomes a **rendering** of everything in `blocked`, not the source
of truth. It stays the operator's channel; the queue is the loop's.

**Retry history is append-only**, per `[Hermes]`' `task_runs`. Each attempt
records its own failure. An item that failed three different ways is diagnostic;
an item whose failure field was overwritten twice tells you nothing.

> **Amendment, 2026-12-07 (the repair step; schema v32).** The diagram and the
> table above stand and gain one edge: `verifying ──▶ running`, taken at most
> `run.max_repairs` times per attempt (one, for a run started since v32) and
> only for a **repair step**. Everything else on the page is as it was,
> including what a failed attempt costs and what the retry after it starts
> from.
>
> **What was wrong.** A failed `verify` had exactly one consequence whatever
> had failed: the attempt was recorded, the tree was reset to the last commit
> and the item was started again from nothing. Run `r_dfba67967637`, item
> `i_6c033a203b4d`, is the bill: an hour of work, 843 lines across 16 files,
> five verify commands passed, and the sixth failed one line of a self-test.
> The whole tree was discarded and about an hour and eight dollars went on
> rebuilding work that needed a small fix. §4 already has the sentence, written
> about transport: *a retry that discards finished work is worse than no retry,
> because it spends again to reach a state it already had.* `[Goose]`'s
> `SuccessCheck::Shell` (§15) has the cheaper behaviour and always did: on a
> failed check the agent is told and carries on.
>
> **What happens now.** When the work phase finished by itself and a verify
> command then exits non-zero, the item goes back to `running` for one REPAIR
> step. The step is handed the failing command and the tail of what it
> printed, which commands passed and which were never reached, EXECUTE's
> closing note and the attempt's progress note. It edits the tree the work
> phase built. The item then returns to `verifying` and **the whole verify
> sequence runs again from its first command**. A pass is an ordinary pass:
> the receipt gate, COMMIT, the tick, one commit. A failure is the ordinary
> recorded failure, with the reset and the retry it has always had.
>
> **Why the reset is still sound, and why this does not defeat it.** The spec
> gives the reset two reasons and the repair is refused wherever either
> applies. *"A half-finished item's tree is not a state the loop reasoned
> about"* (claim expiry, below) is about work nobody finished: so no repair is
> taken after a step the harness stopped, a step that crashed, a pause, or a
> reclaim, and all of those reset exactly as before. And a failed attempt's
> debris must not make a later verify pass spuriously: so a repair never ticks
> anything by itself. What it earns is a second verify, and the tick is then
> earned the only way one ever is, by receipts written after the repair against
> the tree about to be committed. The first sequence's receipts stay on the
> attempt as history (the paragraph above: recorded, not overwritten) and can
> tick nothing (`SCHEMA.md` §1, amended the same day).
>
> **What it must not become** is a way to make a check pass without making the
> work right, which is the obvious thing for a model to do when told which
> check stands between it and a commit. The step is told not to weaken, skip
> or delete the check. What does not depend on it agreeing: the verify
> commands are frozen rows no step can edit; the one door in the freeze
> (`amend-verify`) is shut for this step, and a repair during which the item's
> verify set changed is refused; the full sequence runs, so a fix that breaks
> an earlier check is caught by it; rule 2 below still compares assertion
> counts against the previous receipt, which is now the pre-repair one, so
> passing by running fewer tests halts the item; a repair that changed nothing
> is not verified again, because the same commands over the same tree can only
> pass by being flaky; and the files a repair touched are named in the event
> stream.
>
> **What a repair leaves behind when it does not work.** The attempt is
> recorded under the failed verify's own sentence, unchanged by the repair, so
> `verify.suspect` still sees two attempts that failed one check as the same
> failure. How the repair ended and what the step reported go on the `failed`
> edge, and the retry's prompt carries them. That matters most for a repair
> that changes nothing because it concludes the check is wrong: its note is
> the diagnosis, and the retry is the session with the correction path.
>
> **Where it is not taken.** Exit 2 (rule 1 below: nothing was asserted). A
> verify that hung, which the harness reports as 124 and which judged nothing.
> Work that was cut off: a step the harness stopped, one that crashed, or one
> the harness-owned loop autosubmitted at its tool-call or requery bound.
> Any gate anomaly, which is a lying verify and not a defect in the work. And a
> landing through a parallel build batch's barrier (`PARALLEL-BUILD.md`): a
> model session inside the barrier would stall every sibling behind it, and
> the item's worktree does not hold what its siblings landed, which may be the
> very thing its verify failed on.
>
> **What it costs and how it is bounded.** One more model step in the attempt.
> Its spend is the attempt's, the §5 item ceiling is checked after it as after
> any step, and it opens no new attempt, so it uses none of the run's
> iteration budget and no rung of the two-attempt ladder. On the delegate it
> continues the work phase's session, under D14's concession in §4, which was
> already per attempt; that choice is reasoned and not yet measured
> (`step_tools.CONTINUES_SESSION`). `--max-repairs 0` turns the step off, and
> a run recorded before v32 resumes without it unless `resume --max-repairs`
> says otherwise.
>
> `review-gated` and the other presets are untouched: a repair happens inside
> an item, before its commit, and the gate is at the item boundary.
>
> Code: `plimsoll/repair.py`, called from `loop._land_phase`.

### Surviving its own death — claim expiry

A run you walk away from for three days will be killed by something: OOM, a
reboot, a dropped SSH session, a container restart. Fractal survived restarts
because state lived in sqlite rather than in the process, and `[Hermes]`' fleet
goes further — workers hold **claims with heartbeats**, and the dispatcher
**reclaims stale claims** on restart.

Adopt it:

- an item in `running` holds a claim with a heartbeat timestamp
- a claim whose heartbeat has expired is reclaimed on the next start
- a reclaimed item returns to `ready`, its dead attempt recorded as a `failed`
  run rather than silently discarded
- the worktree is reset to the last item commit before it is retried, since a
  half-finished item's tree is not a state the loop reasoned about

Without this a crash mid-item leaves an item claimed forever and a tree in an
unreasoned state, which is worse than a crash that loses the item outright.

> **Amendment, 2026-12-07.** The fourth bullet stands for every case it was
> written about, and the repair step (the amendment above) is deliberately
> not one of them: a repair is offered only to a tree whose work phase ran to
> its own end, never to a reclaimed, paused, stopped or crashed one. A harness
> killed *during* a repair leaves the item in `running` with a claim, so it is
> reclaimed and reset by exactly this mechanism.
Resume granularity stays per-item (§13 Q4); the claim is what makes per-item
resume survive an unclean exit rather than only a clean one.

### Stall detection, not stall stopping

An unbounded run needs an honest answer to *is this going anywhere?* — and the
answer is reported, not acted on. Every N items the loop compares established
results against the previous window:

- nothing established, no approach ruled out, frontier not narrowed → **stalled**
- the same obstruction hit from a third angle → **circling**

A stalled window is written to `progress` and the event stream in the loudest
form available, with what has been tried. It does **not** end the run. Whether
"three stalled windows and $400" means keep going or stop is a judgement about
how much the answer is worth, and that is the operator's, not the harness's.

What the harness owes is that the judgement is possible to make — which is why
stall detection exists at all, and why a silent run is the one unacceptable
outcome (P6).

### DOC AUDIT — is the record keeping up?

Writing the documentation at the start is easy; keeping it true for forty items
is where it decays. A run that ends with an accurate checklist and a stale
`ASSUMPTIONS.md` has lost most of what made it reviewable.

**Per item, mechanical and free.** COMMIT will not complete unless the item id
appears in `DEVLOG.md`. This is a `grep`, not a model call, and it makes the log
a structural obligation rather than a good intention.

> **Amendment 2026-08-02 (schema v18).** The clause above stands in its
> substance and changes in its mechanism. COMMIT still will not complete unless
> the item's entry exists, and the check is still mechanical and free rather
> than a model call. It is no longer a `grep` of `DEVLOG.md`: the entry is a row
> in the `devlog` table (SCHEMA.md §1, amended the same day) and the gate is a
> one-row query against it, with `DEVLOG.md` regenerated whole from that table
> as its rendering. The reason is that the file is not a durable record of the
> item's own work: a retry's `git reset --hard`, a `git clean -fd`, or a
> concurrent item rewriting the file can revert an entry an item wrote
> correctly, and the item was then failed for the harness's own bookkeeping.
> The new gate is also narrower in the useful direction, since an item id
> appearing inside another item's prose no longer satisfies it. §7's artifact
> table is unchanged: `DEVLOG.md` is still written by the loop, per iteration,
> still carries the dated narrative and nothing else, and is still committed
> with each item.

**Every N items (default 5) and at run end, one cheap call.** Read the artifacts
against the actual commits and answer four questions:

1. Does `DEVLOG.md` reflect what the diffs actually did?
2. Did any item make an interpretive choice that never reached `ASSUMPTIONS.md`?
3. Is anything in `BLOCKED.md` already discharged, or blocked and unrecorded?
4. For inquiry items: is `FINDINGS.md` carrying the evidence, or just claims?

The audit is a **cheap model on a bounded input** — the artifacts plus the
commit range since the last audit, not the whole history. Call it once per five
items and it is noise against EXECUTE.

**The audit reports; it does not rewrite.** It cannot touch frozen documents,
and it cannot retro-edit `DEVLOG.md` into looking better than the run was. It
appends findings, and where documentation is missing for work already committed
it raises that in `BLOCKED.md` — the same channel as any other thing the run
owes. A silent audit that finds nothing is reported as *ran, found nothing*,
never as absence of output (P6).

**No SYNC.** Fractal's SYNC was inter-node radio; with no tree there is nothing
to sync. Anything genuinely needed between steps is passed as data, not
re-derived by a model call.

**Iteration budget**, not just cost cap — `[Hermes]` uses a 90-iteration shared
budget; `[Goose]` caps at 1000 turns; `[NullClaw]` at 25 tool-calls per turn. A
loop with only a money cap can spin. Starting numbers, to be moved by
measurement rather than taste:

| bound | value | from |
| --- | --- | --- |
| tool calls per step | 25 | `[NullClaw]`'s per-turn loop bound |
| requeries per step | 3, then autosubmit | `[SWE-agent]` |
| attempts per item | 2, then `BLOCKED.md` | fractal had no bound here |
| iterations per run | `ceil(1.5 × items)` | fractal ran 28 for 24 items (1.17×) |

> **Amendment, 2026-12-07.** One bound joins the table: **repair steps per
> attempt, 1** (`bounds.DEFAULT_MAX_REPAIRS`, recorded per run as
> `run.max_repairs`), from run `r_dfba67967637`. The four rows above are
> unchanged by it: a repair is a step inside an attempt, so it is neither an
> attempt nor an iteration.

Cost caps are relative, per §5: `max_step_cost` trips at 4× the running median
step, `max_item_cost` at 3× the running median item. Neither arms until 5
samples exist; before that a conservative absolute applies. A cap set below the
observed median is a configuration error and the harness says so at startup
rather than discovering it at step 4 of iteration 3, which is what cost fractal
$16.83 for no output.

**Amendment 2026-08-01 (D2).** Source: `DIVERGENCES.md`, row D2. The clause
above stands as written; what has changed is the unit of the per-step cap. On a
subscription backend (`bounds.SUBSCRIPTION_BACKENDS`: `claude-cli`, `codex`,
`gemini-cli`) the cost a run reports says nothing about what the run is
spending, so 4× the running median *step cost* compares two notional numbers
and can never trip. `max_step_cost` was dropped because the unit was wrong, not
because the bound was unwanted. The step stays bounded in units the backend
actually moves: 25 tool calls (`bounds.MAX_TOOL_CALLS_PER_STEP`) and 3
requeries (`bounds.MAX_REQUERIES_PER_STEP`), both already in the table above.
Either side of the step the bound is wall-clock and iterations: four hours per
item (`bounds.MAX_ITEM_WALL_CLOCK_S`) and `ceil(1.5 × items)` per run
(`bounds.iteration_budget`). No per-step wall-clock figure is named here,
because none has been measured and a bound moved by taste is what the sentence
above this table rules out. `max_item_cost`'s 3× median is untouched and still
arms on a metered backend, where dollars are what the backend charges in (§5).

**Retry with requery**, from `[SWE-agent]`: format errors, blocked actions and
syntax errors trigger a requery, max 3, then autosubmit. It distinguishes *the
model produced garbage* from *the task failed* — fractal conflated these.

**A parser that extracts nothing fails loudly.** `[Aider]` on its default
`whole` edit-format met a model that answers as a tool-caller, extracted
nothing, applied no edit, and exited cleanly with an **empty patch** in ~10s —
the same model that resolves 10/20 through `[mini-SWE-agent]`. Nothing crashed;
the harness and the model simply disagreed on modality and the result was
silence. So: zero extractable actions from a non-empty response is an **error**,
never a completed step. Log the raw response, requery once naming the expected
form, then block with the mismatch recorded. Prefer the model's native modality
over imposing one.

### Ticking an item: the verification receipt

P1 is the most valuable thing fractal had and the only principle in §2 with no
mechanism behind it. Fractal enforced it in prose, and the prose held for 28
iterations — but the assessment is explicit that most of that quality was the
model being good, not the harness being good. Prose that depends on model
quality is not a control. Make it structural:

**The model cannot tick a box.** The checklist state is harness-owned, not a
file in the worktree the model edits. The loop reports what it did; the harness
decides what that earns. This is the whole fix — everything below is detail.

A tick requires a **receipt**, written by the harness, recording:

- the exact command, its **exit code**, duration, and a hash of its output
- the **worktree SHA it ran against** — a receipt is bound to a tree, and any
  later change to that tree makes it stale. Stale receipts do not tick.
- the **assertion count**, where the runner reports one
- the **negative-control result** (§10)

Three rules fall directly out of documented failures:

1. **Exit 2 means "preconditions unmet, nothing asserted"** — neither pass nor
   fail. Fractal's `acceptance.sh` got this right: an absent API key is not a
   failed criterion. A 2 does not tick and does not fail; it routes to
   `BLOCKED.md` with what is owed.
2. **A drop in assertion count against the previous receipt for the same command
   is an anomaly and halts the item.** Fractal's `npm test` ran an unquoted `**`
   glob, covered 8 of 21 tests, and stayed green. Its own note: *a verification
   that silently covers less than intended reports success, not failure.* Green
   is not enough; green over the same ground is.
3. **A verification that has never failed is not evidence.** Every `verify`
   command ships with a deliberately broken input proving it can fail, and the
   receipt records that it did. This is §10's negative control, enforced at tick
   time rather than left to discipline.

> **Amendment, 2026-08-01, resolving divergence D13.** Rule 3 above stands as
> the principle and is narrowed in scope: a negative control is **required on
> `build` items and optional on `inquiry` items**, and the requirement is
> enforced where the checklist is frozen rather than requested in a prompt.
>
> A build item's evidence is a test it wrote itself, and a test that cannot
> fail is worth nothing. An inquiry item's evidence is a finding carrying a
> command, its real output and its exit status, which is a different and
> sufficient kind of proof. Required everywhere is the honest reading of the
> rule as written, and it would have blocked both `r_5568723a3f33` (the spec
> audit) and `r_f6dca96683df` (the agent comparison), the two runs that have
> produced the most.
>
> Optional everywhere, which is what the code did until this decision, has had
> a full trial and failed it: `verify_cmd.negative_control` has been nullable
> since the schema was written, PLAN has been asked for one since PLAN existed,
> and most ticks in this repository were earned without one. §10 also names
> "receipts that bind to a tree SHA and require a negative control" as one of
> only two things this project claims as its own, and an optional requirement
> does not support that claim.
>
> Recorded as a change of position rather than a clarification, because it is
> one. The affordable implementation is usually mechanical: run the same
> command against the parent commit and require a non-zero exit.

The cost of this is real — an extra command run per item, plus the negative
control — and it is the right thing to spend on. Fractal's failures were never
the model lying; they were verifications that quietly proved less than they
appeared to.

**A green receipt is hygiene, not an oracle.** Measured on SWE-bench, where the
acceptance test is hidden from the agent: running the *existing* suite catches
regressions but cannot confirm the requirement was met. The same holds wherever
the loop authors its own tests (§1) — passing proves nothing broke, not that the
goal was reached. Receipts stop a false claim; they do not manufacture a true
one. Where an external oracle exists, prefer it; where it does not, `progress`
reports *verified*, never *correct*.

**Push exploration past the first plausible fix.** `[OpenClaw]`'s one miss was a
half-fix: it patched the write path, reasoned the read path was fine without
running it, and stopped. An item is not done at the first edit that could work —
trace every site the change touches. This is the same static-reasoning habit as
the toolchain finding (§8), and it is what a negative control catches: a fix
covering half the paths fails a control exercising the other half.

**Not blocking is also a choice**, from `[Hermes]`, which gates completion on
phantom card ids but only *records* suspected phantom references found in
completion prose. The split is worth keeping: a failed `verify` blocks the tick;
a weaker signal — an assertion count that moved slightly, a `verify` that took
ten times as long — is recorded as an advisory event and does not stop the
world. A harness that blocks on everything suspicious gets switched off.

**This mechanism is not new** (§15). `[Goose]` ships `SuccessCheck::Shell`, runs
it when the agent believes it has finished, and retries on a non-zero exit.
What §3 adds is the tree-SHA binding, the assertion count and the negative
control — narrower, and worth stating narrowly.

---

## 4. Context strategy — the biggest single change

Fractal shares one session across all ten steps (`claude -p --resume`), so
anything read mid-iteration is re-sent to every later step. Measured tax: a
COMMIT step at $3.42 against $0.32 in the neighbouring iteration.

**Each step gets a fresh session with an explicit context payload.** The step
declares what it needs; the harness assembles it. Nothing leaks forward by
accident.

> **Amendment, 2026-08-01, resolving divergence D14.** The sentence above holds
> for `LoopExecutor` and is too strong for `DelegateExecutor`, which is the
> path all nine runs to date have actually used. On the delegate, freshness is
> per **item attempt**: the first step of an attempt starts a `claude -p`
> session, later steps of that same attempt pass `--resume`, and the session is
> dropped at the start of every attempt, so nothing survives an item boundary
> or a retry.
>
> The tax this section opens with is a session that grows across a whole run.
> A session that lives for one item's steps and dies with the item cannot grow
> that way, which is why this is a narrowing rather than a contradiction. It is
> still a concession, and it belongs here as well as in §16, because a reader
> of §4 alone would otherwise take away a claim the delegate does not meet.
>
> `r_f6dca96683df` reached the same conclusion without being asked to and
> published it: see `evidence/comparison/COMPARISON.md`, axis 4, which attaches
> the concession to the axis rather than claiming the stronger version.

Prior art on managing the window, all of it more sophisticated than fractal:

- `[OpenHands]` — 8 condenser implementations (RecentEvents, AmortizedForgetting,
  LLMSummarizing, LLMAttention, ObservationMasking, PipelineCondenser…), plus
  explicit cache breakpoints. The richest treatment reviewed.
- `[Goose]` — auto-compaction at 80% of context.
- `[Hermes]` — context compression at 50%.
- `[SWE-agent]` — history processors: LastNObservations, ClosedWindowHistory,
  RemoveRegex, CacheControlHistory.

**Start with two condensers, not eight:** keep-recent-N and summarise-older.
Add more only when a measured failure demands it.

**Whatever condenses must preserve the active task**, per `[OpenClaw]`, whose
compaction is explicitly documented as preserving active tasks, identifiers and
recent context. This is not a nicety on a run measured in days: a summariser
that compresses away *what the loop is currently doing* produces an agent that
resumes confidently on the wrong item. Pin, and exempt from condensing:

- the frozen goal statement (§1) — on an open run it is re-injected every
  iteration regardless
- the current item, its `verify`, and its state
- open `blocked` items, so it cannot re-attempt what it already parked
- the dead-end ledger's index — the entries can be summarised, the *list of
  what was ruled out* cannot

The failure this prevents is specific to long autonomous runs and invisible in
short ones, which is why every harness that hit it added the exemption after
shipping compaction rather than with it.

**Repo context** — `[Aider]`'s tree-sitter + PageRank repo map is the strongest
idea in the set: rank files by graph centrality rather than dumping a tree.
`[Plandex]` also uses tree-sitter. This is what stops PLAN from reading whole
directories to orient itself.

### Surviving the provider, not just the process

`[OpenClaw]`'s inference loop rotates auth profiles, switches models, adjusts
thinking level, or triggers compaction in response to auth errors, rate limits
and context overflow. On a run that lasts days rather than minutes these are not
exceptional conditions — they are the weather, and a loop that treats a 429 as a
failed item will convert a transient limit into a `blocked` item and a lost
afternoon.

The response ladder, cheapest first:

| condition | response |
| --- | --- |
| rate limit / transient 5xx | back off and retry — **not** an item attempt |
| context overflow | condense (preserving §4's pinned set), retry once |
| auth failure | rotate credential; if none left, `blocked` with the reason |
| repeated hard failure on one model | fall back to another, and **record it** — a cheaper model silently finishing the run explains a lot of otherwise confusing output |

**A retry resumes; it never restarts.** `[NullClaw]` completed a correct edit on
django-10914, its curl-subprocess SSE transport died, and its retry restarted
the whole task rather than resuming — converting a solved bug into an empty
patch. Retry re-enters the conversation with completed work intact. Anything
already committed, written or verified stays; only the failed call is repeated.
A retry that discards finished work is worse than no retry, because it spends
again to reach a state it already had.

**Transport failures must not consume item attempts.** §3 allows two attempts
per item; if a rate limit burns one, an item can exhaust its budget without the
model ever having tried it. Count transport retries separately, and surface them
separately in `progress` — a run that looks slow because it is rate-limited and
a run that looks slow because it is stuck are different problems.

§12 makes this cheap: `llm-backends`' `openrouter:<upstream-id>` passthrough
already routes any upstream model with no registry change, so fallback is a
config list rather than an integration.

---

## 5. Cost control

Fractal's caps were actively harmful: `max_iter_cost` set below normal cost
tripped mid-iteration and the remaining steps ran anyway, spending $16.83 to
ship nothing.

- **Caps abort cheaply.** Tripping a budget ends the iteration; it does not wind
  down through six more expensive steps.
- **Caps default relative to observed cost**, not absolute. The harness knows
  the running median; a cap set below it is a configuration error and should say
  so at startup.

**Amendment 2026-08-01 (D3).** Source: `DIVERGENCES.md`, row D3. The bullet
above stands as written; what has changed is the unit the check compares in.
It weighs a configured cap against the run's own observed distribution, and
both sides of that comparison were dollars. On a subscription backend
(`bounds.SUBSCRIPTION_BACKENDS`: `claude-cli`, `codex`, `gemini-cli`) the cost
a run reports says nothing about what the run is spending, so a
dollars-against-median check can there neither pass nor fail meaningfully: the
same defect D2 records at §3's bounds table, and the same conclusion, that the
unit was wrong rather than the bound unwanted. Restated, the check is against
the observed distribution in whichever unit the backend charges in. Metered,
that unit is dollars and this half already runs: `bounds.item_cost_cap` is 3×
the running median item cost, arming only once `bounds.COST_CAP_MIN_SAMPLES`
samples exist and falling back to an absolute before that. On a subscription
the units are wall-clock and iterations, the ones §3 bounds in already
(`bounds.MAX_ITEM_WALL_CLOCK_S` per item, `bounds.iteration_budget` per run).
No wall-clock or iteration median is named here, for the reason D2 gives:
none has been measured, and §3 says these bounds move by measurement rather
than taste. What the harness reports at startup today is the half of the check
that needs no samples: `bounds.check_ceiling_unit` refuses at run creation a
ceiling whose unit disagrees with `bounds.is_metered` for the backend, so a
dollar ceiling on a subscription backend is caught before the run has spent
anything (D1). This note covers the same sentence where it recurs below, in
the run ceiling's defaults. Nothing in the code changed for D3: the operator
asked for a spec amendment.

- **Tiered models per step.** `[Codex CLI]` runs a two-phase memory pipeline —
  `gpt-5.4-mini` at low effort extracts, `gpt-5.3-codex` at medium consolidates.
  Apply the same idea: PREPARE and COMMIT are bookkeeping and do not need the
  expensive model. Sizing, so the win is not overstated: PREPARE + COMMIT were
  8.3% of fractal's spend (2.4% + 5.9%). The 45% is not this — the 45% is SYNC,
  and §3 deletes it outright.

**Two savings, and they overlap.** The SYNC share (§3) and the context-carry tax
(§4) are not independent: the $5.83 SYNC call cited as evidence of context carry
is itself inside the $121.87 SYNC total. Deleting SYNC removes some of the carry
tax by removing the calls that paid it. Treat the two fixes as overlapping, not
additive, and do not project a combined saving until one is measured.
- **Cost per shipped item is the headline metric**, not cost per iteration. An
  iteration that ships nothing should be visibly free of credit.

### The run ceiling alerts; it does not stop

**Decided 2026-07-28.** Two levels, and conflating them is what made fractal's
caps harmful:

| level | on trip |
| --- | --- |
| **item cap** | aborts *that item* immediately, records it, loop continues |
| **run ceiling** | alerts loudly in `progress` and the event stream; **the run continues** |

Defaults, changeable per run: **$50 for an open run**; **3× the running median
item cost** for a closed one. Both are starting points chosen to fire on
something worth looking at rather than on normal operation — a cap set below
observed cost is a configuration error and the harness says so at startup.

**Where dollars are not the currency, the ceiling is not dollars.** A CLI
backend on a subscription (`claude -p`, and §12's three CLI backends generally)
reports cost that means nothing about what the run is spending. The ceiling is
therefore expressed in whichever unit the backend actually charges in:

| backend | ceiling unit |
| --- | --- |
| API, metered | USD |
| CLI, subscription | **wall-clock hours** and **iterations**, not dollars |

The mechanism is unchanged — alert at each multiple, never stop — only the
counter differs. This matters because the ceiling is what makes an unbounded
open run safe to walk away from (§1), and a dollar ceiling that can never trip
is a control that silently does not exist, which is P6 again. On a subscription
run, **stall detection (§3) becomes the primary signal**, not the ceiling.

The alert repeats at each multiple of the ceiling rather than firing once. A
single alert at hour two of a sixty-hour run is indistinguishable from no alert,
and P6 says a signal nobody receives is a failed signal.

An open run has no automatic end (§1). This is the mechanism that makes that
safe to live with: it cannot spend quietly.

---

## 6. Memory

Fractal's memory compounded well and invalidated never. It wrote *"Do not
re-derive this each iteration"* about a mutable fact and believed itself for
eleven hours.

- **Two classes, stored separately.** *Durable* (decisions, conventions,
  architecture — write once, cite often) and *volatile* (what is installed, what
  is reachable, what is running). Volatile entries carry a probe command and are
  **re-run at the first step of every run**, never trusted from cache.
- **Hierarchy**, from `[Gemini CLI]`: global / project / run scoped, most
  specific wins.
- **An index loaded every iteration**, chronology-free, with dated narrative in a
  separate log. Fractal got this right — keep it.
- Avoid `[CrewAI]`-style LLM-inferred memory scoring for now. Composite recency /
  semantic / importance weighting is a research project; a build loop needs
  correctness, not recall tuning.

> **Amendment, 2026-08-04 (schema v22; the memory store is built).** This
> section stood untouched from 2026-07-28 until now, on a deliberate recorded
> decision (`docs/DIVERGENCES.md` D12): the spec was right and the code was
> behind, so nothing here was amended while nothing existed to describe.
> `notes/memory-design.md` worked the design up against this section on
> 2026-07-29 and re-grounded it on 2026-08-04; what follows is that note's
> proposed §5 amendments, filed as written, plus the read-time placement its
> own re-grounding left open and the operator then resolved.
>
> **No fact is served from an observation this run did not take.**
> Observations are kept append-only, as evidence: the history of what a probe
> read across runs is worth keeping, and the contradiction check below needs
> the previous value. But a probe with no observation *this run* renders
> `UNOBSERVED — run: <command>`, never its last known value. This is what
> closes the frozen-document failure mode the assessment traced: the document
> a step reads stops being a place a fact can go stale in, because it is
> re-rendered from an observation taken this run rather than carried over from
> whichever run last wrote it.
>
> **`memo` and `probe` have disjoint columns.** A `probe` row carries a
> `command` and no `body`; a `memo` row carries a `body` and no `command`. A
> capability claim welded to an instruction — *"docker is absent, so do not
> try to install it,"* the exact shape of fractal's $77 mistake — cannot be
> stored as one row. It has to be split into a probe and a memo, and the
> volatile half then falls under the re-probe rule automatically. Enforced at
> the schema (neither table has the other's column) and, in `plimsoll/memory.py`,
> at the writer functions themselves: `register_probe` takes no `body`
> argument and `record_memo` takes no `command` argument, so passing one
> raises before either function's body runs.
>
> **Probes re-run at the first step of every run, and before the loop parks an
> item on a missing capability.** The design note's original third bullet
> named three consequence points (a park, a mid-run assumption, a `ruled_out`
> finding); building against the tree found only two of the three reachable.
> There is no mid-run writer of an `assumption` row to attach a re-probe to —
> `record_assumption` has exactly one caller, INTERPRET, which runs before any
> item exists — so that bullet is dropped rather than built against nothing.
> The two that shipped: `plimsoll/loop.py`'s toolchain preflight re-probes
> every name it is about to park on, through the probe registry and the run's
> own `verify_shell`, before spending the park; and `plimsoll finding`'s
> `--ruled-out` path re-probes every registered capability its
> claim/evidence/obstruction names, refusing the write outright if a named
> capability now probes present, rather than recording the claim and flagging
> it afterwards. Both are exercised end to end, including the negative
> control that matters most — a capability still absent at the park decision
> must still park — in `tests/test_memory_wiring.py`.
>
> **TTL is declined, explicitly rather than by omission.** A TTL is a bet on
> how fast the world changes; fractal's world changed in eleven hours against
> an implicit bet of "never," and any TTL short enough to have caught that
> would be short enough to be noise on everything else. No column, constant or
> policy anywhere in schema v22 expires an observation by age. An observation
> is not trusted because it re-derives at the moment of consequence, not
> because it is young.
>
> **Where the index lives, resolved.** The index — durable memos in scope plus
> this run's probe observations — is in `plimsoll/payload.py`'s **pinned**
> set, not the condensable one: `PinnedContext.memory_index`, re-billed on
> every step exactly as the goal and the verify commands are, because a step
> that cannot see whether a capability is present is a step re-litigating
> fractal's mistake from inside the harness rather than outside it. It renders
> into `MEMORY.md`, a new file under the same provenance-stamp discipline
> `FINDINGS.md` and `DEVLOG.md` already use (`plimsoll/memory.py`,
> `write_memory_index`) — never into this document's own `## Environment`,
> which stays exactly as written, historical and unfrozen-vs-frozen in the
> opposite sense: it is what INTERPRET and PLAN were told at minute zero, and
> the memory index is what every step is told from then on. Both executor
> paths receive it identically, because it reaches a step through
> `StepPayload.render()`, the one rendered text both `LoopExecutor` and
> `DelegateExecutor` send — there is no second route to build or forget.
>
> **What is deliberately not built.** `memory.contradicted` (schema v22, see
> `docs/SCHEMA.md` §3) flags a changed observation; it does not mint a
> `finding` or repair anything built on the old value, per the note's original
> "flag, do not repair" recommendation. Which `assumption`/`memo` rows cited a
> given probe is not tracked, so there is nothing yet to point a repair at
> even were one wanted. Neither gap is silent: both are open items in
> `docs/ROADMAP.md` and in `notes/memory-design.md`'s dated amendment.

---

## 7. Observability — build it first, not last

Fractal has effectively none, and every monitoring bug found this week had the
same shape: **the check reported nothing and that looked like all-clear.**

Emitted by default, not on request:
- items done / total, current item, next item
- per-iteration cost series, and cost per *shipped* item
- last commit, last verification run and its result
- a machine-readable event stream (JSONL) so external tooling needs no scraping

**An open run reports different things**, because "items done / total" is
meaningless when the denominator is invented by the thing being measured — a
run that generates easy sub-problems can show 90% and have established nothing.
Instead:

- the frozen goal, restated verbatim
- **what is established**, each with the verification that carries it
- **what is ruled out**, each with its obstruction
- the current frontier and why each item bears on the goal
- windows since anything was last established — the stall signal
- cost, and cost since the last established result
- **distance to the goal reported as unknown**, never estimated

The last one is not a limitation to apologise for. An estimated percentage on an
open problem is a fabricated number, and a fabricated number in the one place
the operator looks is worse than no number at all.

**Every monitor fails loudly.** If it cannot reach the state it is watching, it
says so in the same channel it would use for an alert. A watcher that cannot run
its own probe is a failed watcher, not a quiet one.

**Ship `progress` as a command from day one.** It was the single most useful
thing built this week and it was built on day three, after two days of not
knowing what was happening.

### The watcher, and watching the watcher

`progress` is pull. A run you have logged out of needs push, and the source
notes are unambiguous that `fractal-watch` paid for itself. It is a separate
process reading the event stream and the queue, alerting on:

`FAIL` · `STALL` · `BLOCKED(sticky)` · `ENDED` · **`SILENT`**

`SILENT` — no events for longer than the expected step time — is the one that
matters most and the one usually forgotten. Every other alert requires the run
to be alive enough to emit something.

> **Amendment, 2026-12-06 (schema v31; inside a step).** The set above gains
> `QUIET` and `STOPPED`, and the reason is the phrase "the expected step time"
> in the paragraph it follows. On the delegate route a step is a whole agent
> session (§16) and there is no expected time for one: the steps run
> `r_21c46b3f3730` finished took between 15 s and 1838 s. The harness
> answered that with a wall clock, `DELEGATE_STEP_TIMEOUT_S` at 3600 s, and
> on 2026-12-06 it killed two steps that were working, recorded them as
> `EXECUTE finished`, and lost their usage; while a third step sat fifteen
> minutes inside one foreground command, at 40% CPU, and nothing fired,
> because a busy wedge and a busy worker look the same to anything that
> watches a clock or a process tree.
>
> So a delegate step is now supervised by its own output
> (`plimsoll/supervise.py`, which holds every threshold and the evidence for
> each). Two signals raise `step.quiet`, which the watcher delivers as
> `QUIET`, and **leave the step running**: no stream event for 300 s with no
> tool call in flight, and one tool call in flight for 600 s. The second is
> read off the stream, so it does not care how busy the tree is. The step is
> stopped only after 3600 s with no progress whatever, or at a 14400 s
> wall-clock backstop, and then the record says so: `step.stopped`,
> `STOPPED`, and a `stopped` key on every transition the attempt goes on to
> make (`SCHEMA.md` §3). `QUIET` is the alert that arrives while there is
> still something to look at, which is what the paragraph above asks of
> `SILENT` and what `SILENT` cannot do from outside a step.
>
> `SILENT` itself is unchanged and is still the run-level signal. Its TTL on
> the delegate route is still derived from the longest step that can be
> legitimately running, which is now the backstop.

**The agent's progress note** (2026-12-06, `plimsoll/notes.py`). A delegate is
asked to keep a short running note per item (what is done, what it is doing,
what it is blocked on), under the state directory where no commit and no check
can see it. `progress` shows the latest one for each item in flight, with its
age; it survives a stopped step; and the next attempt of the same item is
handed it. **It is evidence of nothing.** No note moves an item's state, a
note that says "done" beside a failing verify is a failed item, and both
readers are told so where they meet it. This is P1 applied to one more thing a
model can say.

**Three failure modes, all observed, all designed against:**

1. **The watcher dies and its silence reads as all-clear.** So the watcher
   emits its own heartbeat, and *absence of watcher heartbeat* is itself an
   alerting condition. Something must watch the watcher, even if that something
   is a cron line comparing a timestamp.
2. **The watcher runs but cannot see.** A systemd user unit reported `active`
   while finding no binary on its minimal PATH — user units do not get
   `~/.local/bin`. A watcher that cannot reach the state it is watching alerts
   in the same channel it would use for a real alert. It never resolves to
   quiet.
3. **Status matching that silently never fires.** Terminal statuses carry a
   reason — `exited (cost budget reserve reached (...))` — so exact-match
   against a status set matches nothing, forever, silently. Match on prefix or
   parsed field, never on the whole string, and **test with a deliberately
   broken input** (§10) proving the alert fires.

Alert delivery is a pluggable command, not a built-in integration. `--notify-cmd`
taking the alert on stdin covers a log file, `ntfy`, email or a phone push
without the harness knowing about any of them.

### It runs detached, or none of this matters

`start` **returns immediately and the run continues without it.** Not a
deployment concern to solve later — the loop exists to be left alone, and a run
tied to the terminal that launched it is a run you cannot leave. fractal gets
this right: node and watcher live in their own tmux sessions and the launcher
exits at once, so nothing depends on an SSH connection.

- detach via `setsid` with redirected stdio, or host in tmux. Either satisfies
  the requirement; tmux additionally gives `attach` for free.
- **A run lock, and it is the part worth being careful about.** `.plimsoll/run.pid`
  plus a lock on the worktree. `start` against a worktree that already has a
  live run **refuses**. Two loops sharing one queue and one tree would interleave
  claims and commits, and the damage would look like a model failure rather than
  an operator one.
- the loop emits a heartbeat event; a stale heartbeat is how `progress` and the
  watcher distinguish *working* from *dead*. Detached is not supervised — a
  process nobody can see failing is exactly P6.
- **absolute paths in any supervisor.** A systemd user unit reported `active`
  while finding no binary on its PATH, because user units do not get
  `~/.local/bin`. It looked healthy and did nothing.

**Inhibit host suspend for the duration.** An overnight eval run froze because
the host suspended — a real-time timer stops with the machine, and the run
neither failed nor progressed. Wrap long runs in `systemd-inhibit` (or the
platform equivalent) and treat a suspend-capable host as a configuration the
harness warns about at startup. A frozen run is the worst failure shape
available: it looks alive and is not.

Surviving a reboot is a stronger requirement and is not claimed here. Per-item
commits plus claim expiry (§3) make a restarted run resume correctly; what is
missing is something to restart it, and that is a supervisor's job, not the
loop's.

### Lifecycle: stop, pause, resume

A run measured in days will be interrupted deliberately, not just by crashes.
Four verbs, and the queue (§3) is what makes them nearly free — the durable item
state *is* the resume mechanism, so none of this needs a separate checkpoint
system:

| verb | effect |
| --- | --- |
| `stop` | finish the current item, commit it, exit. The clean one. |
| `pause` | abandon the in-flight step, release the claim, exit now. Loses the current item's work, never a committed one. |
| `resume` | reclaim from queue state and carry on. No arguments — the queue knows. |
| `kill` | immediate. The claim expires and is reclaimed on next start (§3). |

`stop` and `pause` differ only in whether the current item gets to finish. Both
are resumable; `kill` is resumable too, just via claim expiry rather than a
clean handoff. What must never happen is an interruption that leaves the tree in
a state no resume path reasoned about — which is why `pause` releases its claim
rather than simply exiting.

Resume granularity stays per-item (§13 Q4). `[LangGraph]`-style time-travel to
any step is not needed when items are small and every one ends in a commit.

### The operator files, disjoint by purpose

Fractal's `BLOCKED.md` is on the assessment's steal-verbatim list and is better
than most human teams maintain. The failure mode it prevents is a build that
stops for a reason nobody can find. Three files, and the discipline is that
nothing appears in two of them:

| file | answers | written by |
| --- | --- | --- |
| `ASSUMPTIONS.md` | what it decided the prompt meant | loop, at INTERPRET, once |
| `BLOCKED.md` | what needs a human, and why | harness, on exit 2 or attempt exhaustion |
| `LATER.md` | what was in scope creep's way | loop, when work is not traceable to the spec |
| `DEVLOG.md` | what happened, dated | loop, per iteration |
| `FINDINGS.md` | what the inquiry items established, with evidence | loop, per inquiry item |

**Amendment 2026-08-01 (D5).** Source: `DIVERGENCES.md`, row D5. The
`LATER.md` row above stands as written except in its last column: the file is
maintained by the operator, not written by the loop. Only that row changes.
`ASSUMPTIONS.md` is still written at INTERPRET, `BLOCKED.md` still by the
harness on exit 2 or attempt exhaustion, `DEVLOG.md` still per iteration, and
the paragraph below saying what `LATER.md` is for keeps its full force: the
tripwire is still the tripwire, and only the hand on it changes. Two reasons,
and the second is why this is an amendment rather than deferred work. Hand
maintenance has worked throughout, so a writer would be replacing something
that already does the job. And the entries in it are judgements about scope,
whether a thing the run wants to build is traceable to a checklist item or is
creep, which is the kind of judgement the operator should be making; a loop
ruling on its own scope is ruling on what its own definition of done leaves
out, which is the drift §1's frozen checklist exists to stop. Nothing in the
code changed for D5: the operator asked for a spec amendment.

**Amendment 2026-08-02 (D6, widened).** Source: `DIVERGENCES.md`, row D6. The
`BLOCKED.md` row above stands as written except in its last column: the harness
writes it on **every sticky park**, not only on exit 2 or attempt exhaustion.
Only that row changes; `ASSUMPTIONS.md`, `LATER.md`, `DEVLOG.md` and
`FINDINGS.md` keep the writers the D5 note left them. Three paths join the two
named: a §5 item-ceiling trip, a §4 rung-3 credential exhaustion, and a gate
anomaly (an assertion-count drop, or a negative control that passed). All three
end `blocked(sticky)`, which is one of this section's own watcher alert
conditions, and none of them clears without an operator. This is an amendment
rather than a wider reading of the original two because D6 changed what the
file is: it made `BLOCKED.md` a whole-file rendering of current state, written
mid-run. Once it is that, a park that does not re-render leaves the file not
merely incomplete but wrong, presenting a complete-looking "Parked" ledger with
the item that just parked missing from it. That is this section's opening
failure, "the check reported nothing and that looked like all-clear". Nothing
else catches it: `blocked.foreign_report` refuses a file belonging to another
run, and a stale file of this run's own carries this run's id in its stamp and
passes. Pinned by `tests/test_exhausted.py::TestTheOtherThreeParks`, whose
control asserts that a release (a pause, a transport-exhausted abandon) still
writes nothing.

`FINDINGS.md` is empty on a pure build run and is the deliverable on a research
one. Each entry carries the claim, the evidence, and how the evidence was
obtained — the last of which is what its receipt verified. A claim without a
recorded route to its evidence does not get written.

`ASSUMPTIONS.md` matters most when the operator supplied one prompt and left. It
is the difference between "this is not what I wanted" and "this is not what I
wanted, and here is the line where it chose otherwise." Each entry: the
ambiguity, the choice, the rejected alternative, and how expensive it would be
to reverse.

`BLOCKED.md` distinguishes **blocked by the machine** (a capability this box
lacks) from **blocked by design** (the operator's decision). Each entry records
what the owed verification would prove and the exact command that discharges it.
Fractal's did all three.

`LATER.md` is the scope tripwire: anything the loop wants to build that is not
traceable to a checklist item goes here instead of into the diff. Paired with
§1's rule that the checklist is an input, this is what stops a build from
quietly becoming a different build.

`DEVLOG.md` carries the dated narrative and **nothing else**. §6's memory index
is chronology-free and loaded every iteration; the log is chronological and
loaded never. Fractal separated these correctly and it is why its memory stayed
small enough to load.

---

## 8. Write access and blast radius

The most expensive incident this week was not fractal's — an assistant pushed a
commit carrying personal data, and it survived branch deletion because GitHub
serves unreachable objects by SHA.

- **The agent gets a worktree, never the main checkout.** Fractal got this right.
- **The loop never pushes. Decided 2026-07-28.** Not gated, not allowlisted —
  absent. It commits locally to its own branch and the operator reviews and
  merges. `auto-push` stays off in every shipped preset (§1), and the harness
  ships with no remote-write path at all, so there is nothing to misconfigure.
  Local commits are reversible; a push may not be, and the one unrecoverable
  incident in the source notes was a push.
- **The `pre-push` hook remains, as defence in depth.** Already installed as
  `~/.githooks/pre-push` with an identity allowlist. It should never fire for
  this harness — that is the point. A control that only works when the primary
  design is correct is not a control.
- **Secrets are structurally unreachable.** `[NanoClaw]` shadow-mounts `.env` to
  `/dev/null` inside the container and keeps the mount allowlist outside the
  project root, tamper-proof. That is the right instinct: not "the agent won't
  read it" but "the agent cannot".
- **The sandbox must contain the target project's toolchain.** Measured
  2026-07-29 across six harnesses on SWE-bench Lite: the python-based images
  (`[Hermes]`, `[Nanobot]`) ran the repo's tests; the ubuntu/node images
  (`[Goose]`, `[OpenClaw]`, `[Pi]`, `[NullClaw]`) hit `python: command not
  found`. Two of them then **declared correctness from static reading** —
  *"The environment doesn't have Python installed — that's fine. The changes
  are correct."* A `verify` that cannot execute makes receipts unearnable and
  turns §3 into theatre. Preflight probes the toolchain each `verify` needs and
  a missing one is **exit 2, blocked, not a pass**. This repo's own Phase 1a run
  demonstrated the failure: `python` is not on PATH, only `.venv/bin/python`.
- **Sandbox by default.** Recurring red flag across the reviews — `[Aider]`,
  `[Pi]`, `[Hermes]` and `[OpenClaw]` all execute unsandboxed by default.
  `[Codex CLI]` and `[Gemini CLI]` use platform-native primitives (bubblewrap,
  seatbelt); `[NanoClaw]` and `[OpenHands]` use containers. Containers are the
  cheapest credible option and the eval rig already builds 7 of them.

---

## 9. Commits, identity and signing

The loop commits **once per checklist item**, and the commit is load-bearing
rather than bookkeeping:

- **Checkpointing.** A run that dies at item 14 resumes from item 13's commit.
  Without it, failure is all-or-nothing.
- **The commit is the completion record.** Fractal's rule — tick the box and
  commit the work together — makes the box and the diff one atomic claim.
  Decouple them and you get ticked boxes with no artifact.
- **Bisect and revert.** One bad item backs out without losing the fifteen good
  ones.
- **Review.** Per-item diffs are reviewable; a 29,000-line lump is not.

`[Cline]` snapshots into *shadow* git repos so checkpointing never touches real
history. Noted, not adopted: the worktree-on-a-branch model already keeps agent
commits off `main`.

### Agent commits are not signed, and that is deliberate

A signature asserts *"the holder of this key authored this"*. For an agent
commit that assertion is **false** — the loop wrote it, not the person whose key
would sign it. Signing agent output with a personal key is a systematic
misattribution of exactly the claim signatures exist to make trustworthy.

| commit | identity | signed |
| --- | --- | --- |
| agent, per item, on its own branch | distinct (`plimsoll <noreply>`) | **no** |
| the human merge to `main` | the human | **yes** |

The signature lands where a person actually made a decision — reviewing and
merging — which is also where it means something to a third party.

### The stronger rule: the agent never holds a credential that authenticates as you

Making agent commits signable means an `ssh-agent` holding the key, reachable
through `SSH_AUTH_SOCK`, inside the environment of a long-running autonomous
process. On this machine that key is `id_ed25519` — **the SSH auth key**, not a
signing-only key. Anything the loop ran could then authenticate as its operator
to every host trusting it.

That is a far larger grant than "sign commits", and it generalises §8: not
merely that the agent *should not use* a credential, but that the credential
must not be **reachable** from where the agent runs. Concretely:

- no `SSH_AUTH_SOCK` in the agent's environment
- `commit.gpgsign false` in the agent worktree — a documented design decision,
  not a workaround for a passphrase prompt
- the operator's global signing setting is untouched; they keep signing
  everything they personally author

A useful test for any credential before a run: *if the loop went haywire, what
could it reach with this?* Signing keys, SSH keys and push tokens all fail that
test for different reasons.

---

## 10. Testing the harness itself

- **`[Pi]`'s faux provider** — a deterministic fake model for tool-use tests. Any
  harness without one is tested only against a paid nondeterministic oracle.
- **Golden-trace tests**: a recorded run replays and must produce the same tool
  calls. `[Pydantic AI]` uses real API recordings over mocks and calls it a
  quality-forcing function.
- **Negative controls.** The node itself landed on this: a check that has never
  failed is not evidence. Every verification gets a deliberately broken input
  proving it fails.

> **Amendment, 2026-08-01, resolving divergence D13.** "Every verification"
> now means every verification on a `build` item; on an `inquiry` item a
> control is optional. The reasoning is with the amendment in §3, and it does
> not weaken the claim this section makes about the harness's own tests, which
> are build work by definition.

---

## 11. Deliberately not building

Each of these is a real feature in some reviewed agent, and each is out of scope:

- multi-agent orchestration, fan-out, agent trees — §1
- MCP support (add later if a tool needs it; `[Pi]` argues skills-as-CLI is
  simpler and it is right for this scope)
- a provider abstraction layer — one provider until a second is needed;
  `[Cline]` supports 46 and pays with 96 dependencies and a 6-8 file change to
  add one
- vector memory, RAG over the repo, semantic search
- a UI

**The recurring red flag across nearly every review is the god-file** — 7,961
lines in `[Codex CLI]`, 3,400 in `[Cline]`, 2,470 in `[Goose]`, 21k in
`[Hermes]`'s gateway. The loop is the thing most likely to become one. Budget it
a hard line limit and split when it is hit.

---

## 12. Transport: `llm-backends`, and the agent layer above it

**Decision: `~/Projects/llm-backends` is the transport layer. The harness does
not touch provider handling.**

**Amendment 2026-08-01 (D9).** Source: `DIVERGENCES.md`, row D9. `llm-backends`
is not this harness's transport seam. The harness drives the provider SDK
directly: `live_backend.LiveBackend` calls `messages.create` itself and keeps
its own per-model price table, and on the delegate path `DelegateExecutor`
parses `claude -p --output-format json` rather than routing through
`claude_cli_interface`. The reason is the one §16 already records under "Usage
must be parsed, not inherited": the `claude_cli_interface` path drops the usage
data this project exists to record, and cost-per-shipped-item is the headline
metric §12's own gap table names three paragraphs below. So this was a
defensible choice badly described, and the description is what changes here.
Exactly two sentences are superseded: the decision above, and "Everything below
it stays `llm-backends`' problem" beneath the seam block. The gap table, the
`Turn`/`Response`/`Usage` shape and the ruling that the new code lives in the
harness rather than upstream all stand as written; the seam was built and is
right, and only the claim about what lies below `Turn` was wrong. Nor is
`llm-backends` unused, and nothing here licenses removing it: it still
constructs the Anthropic client (`_get_anthropic_client`, for its key canon and
its retry and timeout hardening) and still supplies the API key the live smoke
reads. It is a provider-plumbing library the harness calls, not the layer
everything below the seam is delegated to. Nothing in the code changed for D9:
the operator asked for a spec amendment.

What it already solves, and none of it is worth writing twice:

- 6 API backends + 3 CLI-agent backends behind one registry and one dispatch
- **`openrouter:<any-upstream-id>` passthrough** — routes any upstream model
  with no registry change. This is the leaderboard requirement, already met.
- stdlib-only core with lazy SDK imports; importing works with zero SDKs
  installed
- a hardened OpenRouter client with retries and timeouts tuned for concurrent
  fan-out — which is what a benchmark sweep is
- CLI key-stripping on by default, and the codex bubblewrap/user-namespace
  workaround already carried
- real tests: `cli_hardening`, `registry_and_dispatch`, `package_contract`,
  `llm_finish_reason`

This gives §8's CLI-vs-API backend seam for free, and it is why the harness can
enter its own controlled leaderboard.

### What it does not do, and the harness must

Verified by inspection, not assumed — `llm_backends/` contains no `tools=`,
no `tool_calls`, no `usage`, and no multi-turn message parameter.

| Gap | Why the harness needs it |
| --- | --- |
| **Tool calling** | An agent loop *is* a tool-call loop. `send_prompt(str) -> str` cannot express plan → call → observe → repeat. This is the structural gap. |
| **Multi-turn messages** | Steps need history within an iteration; §4 needs to control exactly what goes into each call. |
| **Usage / cost per call** | Cost-per-shipped-item is this project's headline metric and cost-per-resolved-issue is the leaderboard's. Today the rig hardcodes `$3/$15` in `run_baseline.py`. |

### The seam

```python
# transport (existing, untouched)
from llm_backends import resolve_model
from llm_backends.multi_provider_llm import send_prompt_meta

# agent layer (new, in the harness)
class Turn:      messages, tools, model -> Response
class Response:  text, tool_calls, finish_reason, usage
class Usage:     prompt_tokens, completion_tokens, cost_usd, model
```

`Turn` is the only thing that knows about tool schemas and message history.
Everything below it stays `llm-backends`' problem.

### Where the new code lives

**In the harness, not in `llm-backends`.** That package serves the wider
`send_prompt` family (StoryDaemon, the analyser); changing its contract risks
callers that have nothing to do with this project.

One exception worth making upstream: a `*_meta` variant returning a **usage
dict** is purely additive, breaks nobody, and the eval rig benefits immediately
— it would delete the hardcoded price table in `run_baseline.py` and make
cost-per-resolved-issue a measured number rather than an estimate. Do that one
upstream; keep tool-calling local.

### Two cautions

- **Defaults are fiction-writing.** `role_description` defaults to *"You are a
  helpful fiction writing assistant"* — an artefact of the StoryDaemon
  extraction. Harmless until it silently prefixes a coding prompt.
- **`multi_provider_llm.py` is 959 lines.** Every god-file in the review set
  started there (`[Codex CLI]` 7,961; `[Cline]` 3,400; `[Goose]` 2,470). Not a
  problem today; worth not feeding.

### `LLM-Remote-Runner` — reference, not dependency

The TypeScript gateway already has the seam this spec describes:
`base-api.adapter.ts` / `base-cli.adapter.ts` / `adapter.factory.ts`, plus
session management, auth and a security doc. Read it for the interface shape —
it is a working proof that the two-implementation seam holds up — but the
harness is Python and shares an eval rig with Python, so this stays a reference.

---

## 13. Open questions

1. ~~**Language.**~~ **Resolved: Python.** Matches the eval rig, and
   `llm-backends` is already Python. A distributable binary was the only
   argument the other way and this is a tool you run from a checkout.
2. **Does PLAN earn its place?** It was 8.8% of fractal's spend. Cheap, but
   worth testing a four-step loop against the five-step one.
3. **Does REVIEW earn its place?** 17.6% and it caught real defects — but so did
   EXECUTE's own verification discipline. Measurable once the benchmark runs.
4. **Resume granularity.** Per-item is simple. `[LangGraph]`'s checkpoint +
   thread-id model and `[Cline]`'s shadow-git workspace snapshots both allow
   time-travel to any step. Probably over-engineered here, but worth knowing.
5. ~~**Is one provider a mistake?**~~ **Resolved (§12).** `llm-backends` is the
   transport. Its `openrouter:<upstream-id>` passthrough routes any model with
   no registry change, which is exactly what holding the model fixed across
   harnesses requires.
6. ~~**Freeze or `update-plan`?**~~ **Resolved 2026-07-28: freeze first.** It is
   the conservative default and relaxing it later costs no rework, whereas
   discovering that a mutable plan drifted costs a run. This stays the minority
   position — nothing in the review set freezes (§1) — so it is held as a
   default to be tested, not a settled belief. Revisit by running one closed job
   each way and comparing what "done" turned out to mean.
7. ~~**Are receipts and stall detection novel?**~~ **Half answered — receipts
   are not novel. Checked against source, 2026-07-28** (see §15).

---

## 14. First milestone

Not "build the harness". Build the smallest thing that can be *measured*:

1. Read `mini-SWE-agent` (~100 lines, built for SWE-bench) — the leaderboard plan
   names it the minimal baseline. Do not write code before reading it.
2. Implement PREPARE → EXECUTE → COMMIT only. No PLAN, no REVIEW.
3. Satisfy `agent-reviews/scripts/evals/swebench/CONTRACT.md` like any other
   harness: emit a predictions file (`instance_id`, `model_name_or_path`,
   `model_patch`), take `MODEL` from the environment, and clear the gate stack —
   preflight, 1-instance smoke, then the 3-instance `gate.py` check — before
   earning a full run. This harness gets no exemption from its author's rig.
4. Score **only** with `score.sh`. The loop's own belief that an item is done is
   not evidence; that is P1 applied to this project rather than by it.
5. Compare against **mini-SWE-agent: 10/20 resolved on `swebench-lite-20`,
   `deepseek/deepseek-v4-pro` via OpenRouter** (`data/evals/results.jsonl`,
   2026-07-13). Same instance set, same model, same scorer, or it is not a
   comparison. Note this is the 20-instance lite slice, *not* the 17-instance
   `smoke-instances.txt` — the smoke slice is for clearing the gate, not for
   the headline number.

If a three-step loop cannot beat a competent ~100-line loop on identical
instances, model and scorer, nothing further in this document matters. That is
the cheapest possible falsification and it should come first.

**A prior data point that does not flatter the premise.** On the `jcsv`
build-from-spec task — structurally closer to what this harness does than
SWE-bench is — the no-harness raw baseline cost $0.31 against Hermes at $0.295
and OpenClaw at $0.22. No harness beat a single API call on cost, and the test
counts across those rows are self-authored so they do not rank quality. One
task, three runs, so it proves nothing. It is still the closest existing
evidence to this project's own thesis, and the milestone should confront it
rather than route around it.

---

## 15. Checked against source, not reviews

Read at HEAD on 2026-07-28: `NousResearch/hermes-agent`, `openclaw/openclaw`,
`block/goose`, shallow clones. This section exists because §13 Q7 claimed two
things were novel and one of them was not.

### Receipt-gated completion is not novel — two prior implementations

**`[Goose]` verifies completion with a shell command.**
`crates/goose/src/agents/types.rs` defines `SuccessCheck::Shell { command }`;
`agents/retry.rs::execute_success_checks` runs it and tests
`result.status.success()`. `handle_retry_logic` runs the checks *when the agent
believes it is finished* — on failure it resets the conversation to its initial
messages, optionally runs an `on_failure` command, and retries to
`max_retries`. That is exactly the claim/verification gap this spec calls a
receipt, shipped, at recipe granularity.

What it does not carry, and §3 still adds: binding to a worktree SHA, an output
hash, an assertion count, and a paired negative control. Goose asks *did the
command pass*; §3 asks *did it pass over the same ground, and can it fail at
all*. That is a narrower claim of novelty and the honest one.

**`[Hermes]` blocks completion on unverifiable claims.**
`hermes_cli/kanban_db.py::_verify_created_cards` partitions a worker's claimed
`created_cards` into verified and phantom, where verified requires an actual
`tasks` row plus a trust condition on `created_by` or a `task_links` parent
edge. Completion is gated *before* the write transaction: phantoms raise
`HallucinatedCardsError`, emit a `completion_blocked_hallucination` event, and
mutate nothing. A second advisory pass scans completion prose for task ids like
`t_deadbeefcafe` that do not resolve and records
`suspected_hallucinated_references` without blocking.

Different object — cards claimed rather than work done — same principle, and
the advisory/blocking split is a good idea worth copying: not everything
suspicious should stop the world.

### Stall detection: still not found, and the near miss

No semantic progress detection in any of the three. Every textual match for
*stall* is I/O — a stream with no bytes (`goose-providers/src/ollama.rs`), a
hung `vitest` process, a GitHub fetch past its timeout. Nothing measures whether
a run is establishing anything.

The near miss is `[Goose]`'s `crates/goose/src/tool_monitor.rs`
`RepetitionInspector`: it counts *identical consecutive tool calls* — same name,
same parameters — against `max_repetitions`. That breaks a literal loop. It does
not notice twenty productive-looking items that established nothing, which is
the open-run failure mode §3 is about. Related, different granularity.

So of the two, stall detection survives as genuinely absent from the set.

### Two things adopted after reading, which the reviews did not surface

**Sticky blocks — `[Hermes]` `_has_sticky_block` (#28712).** `blocked` has two
sources that must not be treated alike. A worker or operator calling
`kanban_block` emits a `blocked` event and is a deliberate handoff: it stays
blocked until an explicit unblock. A circuit-breaker trip emits `gave_up`
instead and *is* meant to auto-recover. §3's `blocked` state currently conflates
these. Split it: `blocked(sticky)` never self-clears, `blocked(dependency)`
clears when its deps land.

**The circuit-breaker/auto-recovery cycle — `[Hermes]` (#35072).** Their comment
describes the exact failure: *block → auto-recover → respawn → budget exhausted
→ block → …* forever, because the failure counter reset on every recovery cycle
and the breaker could never trip. The fix is that `consecutive_failures` must
survive auto-recovery, and the effective limit must resolve identically in the
promoter and in `_record_task_failure` or the two disagree about when a task is
permanently blocked.

This spec had the hole. §3 parks blocked items and promotes on deps, with
append-only retry history, but never says the failure count persists across
recovery — so an item that exhausts its budget would cycle indefinitely. On an
unattended run with no cost cap, that is a loop that bills forever and looks
busy. Fixed in §3.

### What this changes about the project's claim

The frontier machinery, the state machine, claim expiry, sticky blocks and the
breaker are all adopted. Completion-gating is a reinvention of shipped prior
art, refined rather than new. What is left as genuinely this project's own is
narrow and should be described that way: **receipts that bind to a tree SHA and
require a negative control**, and **stall detection on open-ended work**.

Narrow is fine. It is the difference between a claim that survives someone
reading Goose and one that does not.

---

## 16. Two executors: who owns the tool loop

**Decided 2026-07-29.** The harness runs on a subscription, not a metered key.
That is an economic constraint, not a preference — a harness whose per-run cost
is prohibitive is worth less than one that is architecturally purer and never
runs.

### Why the CLI cannot be a `Backend`

§12 put tool calling in the harness over `llm-backends`' transport. That works
for the six **API** backends. It cannot work for the three **CLI** backends:
`ClaudeCliInterface.generate` is `str -> str`, with no `tools` parameter and no
`tool_calls` in the return, and `_parse_json_result` discards the usage that
`--output-format json` provides.

`Backend.complete(messages, tools) -> Response` asks *"give me the next
assistant turn, including tool calls I will execute."* A CLI agent does not
answer that — it executes the tools itself and reports what happened. So the
seam moves up one level, to the EXECUTE boundary:

| executor | tool loop owner | transport |
| --- | --- | --- |
| `LoopExecutor` | the harness, via `Turn` over a `Backend` | metered API |
| `DelegateExecutor` | `claude -p` | subscription |

This is the split §12 already anticipated when it cited `LLM-Remote-Runner`'s
`base-api.adapter.ts` / `base-cli.adapter.ts` as the reference shape. `Turn`,
`Backend`, `FauxBackend` and `LiveBackend` are unchanged and remain the
`LoopExecutor` path.

### What delegation costs

These are conceded while `DelegateExecutor` is in use. They are not deleted
from this spec — they describe `LoopExecutor`, and they return with an API key:

| conceded | section |
| --- | --- |
| fresh session per **step** — per-*item* freshness survives (`claude -p` without `--resume`) | §4 |
| the compaction exemption set — Claude's compaction, not ours | §4 |
| 25 tool calls and 3 requeries per step — Claude enforces its own; item-level bounds survive | §3 |
| per-step model tiering | §5 |
| the transport response ladder | §4 |

> **Amendment, 2026-08-01, resolving divergence D14.** The first row is right
> about what is conceded and wrong about how. `DelegateExecutor` does pass
> `--resume`, between the steps of a single item attempt; per-item freshness
> comes from dropping the session at the start of every attempt
> (`executor.py`), not from never resuming. The row is kept because the
> concession it records is accurate; read the parenthetical as superseded by
> this note. §4 now carries the same statement, since a reader of §4 alone
> would otherwise not meet it.

Receipts, the item queue, sticky blocks, the failure counter, per-item commits,
`progress`, the event stream, the watcher, lifecycle, detached operation,
INTERPRET and PLAN are all harness-side and unaffected.

> **Amendment, 2026-12-06 (what the harness keeps over a delegated step).**
> The table above is what is conceded, and until this date one more thing was
> conceded without being listed: any view of a step while it ran. The step
> was one `claude -p --output-format json` process, opaque until it exited,
> bounded by a wall clock. It is now run with `--output-format stream-json`
> and read as it goes (`plimsoll/supervise.py`; what the stream carries was
> measured and is in `notes/claude-stream-json-spike-2026-12-06.md`). Three
> things come back to the harness side of the seam, and none of them is the
> tool loop, which stays Claude's:
>
> - **Liveness.** The time of the last stream event and the tool call in
>   flight, from which a quiet or wedged step is alerted on and, much later,
>   stopped (§7's amendment of this date). The per-step bounds in the table
>   stay conceded; this is not a call budget, it is a pulse.
> - **Usage that survives a stop.** Per-message usage is on the stream, so a
>   step that is cut off records what it had spent, marked partial, where the
>   json report recorded nothing.
> - **The step's processes.** When a step ends, by any road, every process it
>   started is killed before the verify runs (`supervise.reap_tree`). The CLI
>   puts each tool command in a session of its own, so this is done by tree
>   membership sampled while the step ran, and its limits are stated there.
>
> What a stop means for the item is decided by P1, the paragraph below, and
> not by this amendment: the verify runs against whatever the stopped step
> left, and its answer stands. A stopped step that had finished the work
> ticks, with `stopped` on the record; one that had not fails and is retried
> from the last commit, told that its predecessor was cut off and handed its
> progress note. The session is continued within an attempt (a stopped
> PREPARE's session is the one EXECUTE resumes) and never across attempts;
> `LATER.md` holds the design for that and what it would cost.
>
> The delegate's step prompt also gains two instructions it did not have
> (`payload.StepPayload._commands_block`, `_progress_note_block`): every
> command must be able to end by itself, and keep a progress note. Both are
> prompts and prompts are not guarantees; the three bullets above are what
> does not depend on them.

**P1 is untouched and matters more.** The harness runs every `verify` itself,
outside the delegate, binding the result to a tree SHA with a negative control.
The delegate's report of success was never evidence and still is not. With
Claude owning the loop, that independent check is the *only* thing between a
confident report and a false tick — which is precisely the failure the
benchmark found in `[Goose]` and `[OpenClaw]`, agents that could not run tests
and declared correctness from static reading (§8).

### Two mechanisms delegation requires

**INTERPRET and PLAN still need a `Backend`.** An earlier draft of this section
claimed they "work fine over the CLI because they need `str -> str`". That was
wrong, and building the entry point proved it: both validate a *tool call*
(`emit_spec`, `emit_checklist`), so both need a `Backend` the delegate path does
not otherwise have. `DelegateBackend` asks `claude -p` for the call's arguments
as a lone JSON object and synthesizes the `ToolCall` — structured output over a
text channel, safe only because both call sites validate every field and refuse
malformed arguments. Without it the delegate path can build items but cannot
produce the checklist that gives it items to build.

> **Correction, 2026-08-02.** `LATER.md`'s section "INTERPRET and PLAN need a
> `Backend`, which §16 got wrong" points at a clause this section no longer
> states, and a reader arriving from that section will look for it and not
> find it. The clause was not amended beside; it was rewritten in place by
> `59a5b2c` (2026-07-29 18:33, "Entry point, delegate backend, environment
> probe"), the same commit that built `DelegateBackend`. The quotation in the
> paragraph above is the whole surviving trace of the original wording, which
> is luck rather than discipline: the rule that a superseded clause stays with
> a note beside it was written later, and an in-place rewrite of a spec clause
> is the thing that rule exists to prevent. Recorded here so the change has a
> date and a commit attached to it instead of only a paraphrase.
>
> Re-checked against this tree today, and the replacement paragraph is
> accurate: `plimsoll/delegate_backend.py:99` defines `DelegateBackend`,
> `:146` synthesizes the `ToolCall` from the lone JSON object,
> `plimsoll/interpret.py:412` selects the `emit_spec` call out of the response
> and `plimsoll/plan.py:1310` the `emit_checklist` call, each raising
> `MissingToolCall` when there is none. So `LATER.md`'s section is history and
> names no live defect in this section.

**Usage must be parsed, not inherited.** `claude -p --output-format json`
reports usage and `total_cost_usd` — fractal read cost from this exact surface.
`llm-backends`' wrapper throws it away, so `DelegateExecutor` parses the JSON
itself rather than routing through `claude_cli_interface`.

**Scope containment replaces the step bounds.** Losing per-step tool limits
means the delegate can touch anything in the worktree. After each item the
harness diffs the tree against the item's declared scope and emits
`scope.exceeded` for anything outside it — **advisory, not blocking**, per
`[Hermes]`' phantom-reference precedent (§3).

> **Amendment 2026-08-02.** The paragraph above stands and gains one act. A
> file that appears *while the harness is running the item's verify commands*
> and falls outside the item's declared scope is deleted from the worktree
> before staging: it is the harness's own footprint, not the item's. Run
> `r_bf597934b31e` item 1 is why. Its third verify was
> `python -m compileall -q todo`, run by the harness, which created two `.pyc`
> files; the mechanical commit then swept them in, so `git show --stat a9dbf66`
> is one DEVLOG entry and two bytecode blobs, and `scope.exceeded` reported the
> harness's own droppings as the item's overreach. That is a false accusation
> however the rest is resolved.
>
> This is the harness writing to the worktree outside PREPARE and EXECUTE,
> which nothing in this section anticipates, so it is recorded here rather than
> left in the code. It stays advisory in the sense that matters: no verdict
> changes, no tick is withheld, and the discard happens *after* `check_gate`,
> because `receipts.worktree_sha` covers untracked files and tidying first
> would expire the receipt the item had honestly earned. A file EXECUTE wrote
> outside its scope is untouched, still committed and still named by
> `scope.exceeded`: the distinguishing fact is who created it and when, not
> where it sits. Items that declare no scope are untouched, having said nothing
> about what they were for, and so are parallel items, where a footprint read
> off the whole tree cannot tell a dropping from a sibling's concurrent write.

### What this improves

Phase 2's comparison becomes like-for-like. plimsoll and fractal both
delegate to `claude -p` on the same model, differing only in the discipline
layer — so the experiment isolates the actual question (does receipts plus
queue plus observability beat a ten-step loop?) instead of confounding it with
a change of transport. The subscription constraint produced a better
experiment than the design that preceded it.
