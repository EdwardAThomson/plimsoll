# Build plan — draft 0.2

`SPEC.md` says what to build. This says in what order.

**The goal is a loop you start and walk away from.** You give it one prompt. It
works out what you meant, writes the spec, writes the checklist, builds each
item, ticks what it actually verified, commits per item, and stops cleanly when
it genuinely cannot continue. Everything here is ordered by what gets that
working soonest.

Benchmarking is not in the critical path. It is Phase 4, it is optional, and it
exists to put this on a leaderboard — not to decide whether to build it.

**Where the machinery comes from.** Four pieces below are adopted from reviewed
agents rather than designed here, and the reason to name them is that adopting a
shipped design is cheaper and less likely to be wrong than inventing one:

| piece | from | replaces |
| --- | --- | --- |
| item state machine, retry history, claim expiry | `[Hermes]` Kanban fleet | a flat `BLOCKED.md` doing two jobs |
| autonomy presets as independent flags | `[Plandex]` | an autonomy boolean |
| compaction that preserves the active task | `[OpenClaw]` | unspecified |
| provider failover ladder | `[OpenClaw]` | unspecified |

Two more were adopted after reading the sources directly (`SPEC.md` §15), and
neither surfaced in the reviews: **sticky vs dependency blocks** and **a failure
counter that survives auto-recovery**. The second closes a real hole — without
it an item cycles block → recover → exhaust → block indefinitely, which on an
uncapped unattended run bills forever while looking busy.

Receipt-gated ticks turned out **not** to be novel: `[Goose]` ships
`SuccessCheck::Shell` and `[Hermes]` blocks completion on unverifiable claims.
What remains this project's own is narrow — receipts bound to a tree SHA with a
required negative control, and stall detection on open-ended work, which is
still absent from all three sources.

---

## Phase 1a — The loop that runs

**Decided 2026-07-28: ship this before hardening.** Done means: given **one
prompt** and either an empty directory or an existing project, it runs
unattended and produces committed, verified work. Nine pieces, not eleven — the
hardening moves to 1b, because the thing most likely to be wrong is whether
INTERPRET reads your prompts correctly, and waiting on a failover ladder to find
that out is the wrong order. Twelve after the watcher and lifecycle were added
2026-07-29 — both belong here, not in 1b, because they are what make logging out
of a run safe.

**The three contracts are written: `SCHEMA.md`** (hand-authored 2026-07-29, not
derived by a run). The data model, INTERPRET's output contract, and the event
stream. Build against it rather than re-deriving it — a wrong event schema
propagates silently through every later item, and event schemas are the hardest
thing to change once anything reads them.

**1. Tool calling** — `Turn` / `Response` / `Usage` over `llm-backends`
(`SPEC.md` §12). This is the structural gap: `send_prompt(str) -> str` cannot
express plan → call → observe → repeat. Nothing else works until it exists.
Read `mini-SWE-agent` first — it is ~100 lines and it is this loop, so it is
hours well spent, not a gate.

**2. SURVEY** (§1). Mechanical inventory of existing documentation, classified by
provenance stamp: human-authored is read-only, harness-generated is regenerable.
No model call. Small, and it is what stops a run in an established repo from
overwriting the design documents it was supposed to build against.

**3. INTERPRET — prompt to spec** (§1). One call: decide adopt / extend / create
against the survey, classify the run **closed or open**, write `SPEC.md` and
`ASSUMPTIONS.md`. It never stops for missing information — it decides, records,
and where it cannot decide it researches first. Items are classified `build` or
`inquiry`, each with a `verify` that is a runnable command.

This is the piece with no prior art in fractal, which was always handed a spec.
Budget the most design attention here: everything downstream is measured against
its output, and a misread prompt is the one failure the rest of the machinery
cannot catch.

**3a. Open-run machinery.** The frontier (a growing queue, not a frozen list),
the immutable goal statement re-injected each iteration, the traceability line
per frontier item, the dead-end ledger in `FINDINGS.md` read before the frontier
grows, and stall detection. Without the ledger a long run rediscovers the same
obstruction indefinitely, which is the most likely way for an unbounded run to
spend heavily and establish nothing.

**3b. The item queue** (§3), adopted from `[Hermes]`' Kanban fleet rather than
invented: states `pending / ready / running / verifying / done / failed /
blocked / abandoned`, append-only retry history, claims with heartbeats, and
stale-claim reclaim on restart. Durable — SQLite, as both fractal and Hermes
use — because a run left alone for days will be killed by something, and an
item claimed forever by a dead process is worse than one lost outright.

**4. PLAN and freeze** (§1). Emit the ordered checklist with `id` / statement /
`verify` / `deps` / `owner`. Harness freezes spec and checklist together and
commits both as the run's **first commit**, so a misread is visible in the first
minute rather than at the end. After the freeze the loop ticks and nothing else;
new ideas go to `LATER.md`.

**5. The per-item loop** — PREPARE → EXECUTE → COMMIT. No REVIEW yet; add it if
the work shows it earns its 17.6%. Fresh session per step with an explicit
context payload (§4). Worth doing now rather than retrofitting: it is the
difference between a big mid-item read costing once and costing on every
subsequent call, and fractal measured that at 10×.

**6. Receipt-gated ticks** (§3). The harness runs `verify`, records exit code
and output hash against the worktree SHA, and ticks only on a clean pass. Exit 2
means preconditions unmet — no tick, no failure, straight to `BLOCKED.md`. This
is what makes an unattended run's checklist worth reading at the end.

**7. Commit per item**, citing the item id. A run that dies at item 14 resumes
from item 13.

**8. Stop conditions**, so it never spins: 25 tool calls per step, 3 requeries,
2 attempts per item then blocked, `ceil(1.5 × items)` iterations on a closed
run. Item cost caps **abort the item immediately** rather than winding down.
The **run ceiling alerts and keeps going** (§5) — default $50 open, 3× median
item cost closed, re-alerting at each multiple rather than once.

**9. `progress` and the JSONL stream** (§7). Items done/total, current, next,
cost per shipped item, last commit, last verification. You are not watching the
run, so this is how you find out what happened.

**10. Lifecycle — `stop` / `pause` / `resume` / `kill`** (§7). Nearly free once
the queue exists: durable item state *is* the resume mechanism, so this is four
verbs over it, not a checkpoint system. `pause` must release its claim rather
than just exiting, or a paused run looks identical to a crashed one.

**10b. Detached operation** (§7). `start` returns immediately and the run
survives the terminal, SSH session or laptop closing — the requirement every
other item silently assumed. Run lock and PID file so a second `start` against a
live worktree refuses rather than putting two loops on one queue; heartbeat so a
dead run is distinguishable from a quiet one. Added 2026-07-29.

**11. The watcher** (§7). Separate process over the event stream and queue,
alerting on FAIL / STALL / BLOCKED(sticky) / ENDED / **SILENT**, with a
pluggable `--notify-cmd`. It emits its own heartbeat and absence of that
heartbeat is itself an alert — the source notes record three monitoring bugs
with one shape, *a check that reports nothing looks exactly like all-clear*.
This is what makes logging out safe, so it belongs in 1a rather than 1b.

**12. Safety envelope** (§8, §9) — worktree not main checkout, distinct commit
identity, `commit.gpgsign false`, **no `SSH_AUTH_SOCK`**, container, and **no
remote-write path at all** (decided 2026-07-28: the loop never pushes). The
`pre-push` allowlist at `~/.githooks/pre-push` stays as defence in depth and
should never fire. Half a day, and it stays in 1a because unattended plus a real
repo is exactly the case where the one unrecoverable incident in the notes
happened.

**Effort:** the loop is a weekend; the surrounding tooling was ~1,000 lines last
time and will be again.

---

## Phase 1b — Hardening

Deferred from 1a on purpose. Each of these matters on a run that lasts days;
none is needed to find out whether the loop works at all, and their shape will
be clearer after a real run than it is now.

**Long-run survival** (§4), adopted from `[OpenClaw]`: a response ladder for
rate limits, context overflow and auth failure, with **transport retries counted
separately from item attempts**. Get this wrong and a rate limit silently
consumes an item's two attempts before the model has tried it. Plus the
compaction exemption set — goal, current item, open `blocked` items, dead-end
index — which is what stops a summariser from erasing what the loop is doing.

**Claim expiry and stale-claim reclaim** (§3). Heartbeats on `running` items,
reclaim on restart, worktree reset to the last item commit before retry. Needed
the first time a run is killed mid-item, which will happen — but a crash on a
one-afternoon run costs an afternoon, not a week.

**From the controlled benchmark** (`agent-reviews/data/evals/harness-findings.md`,
2026-07-29, N=4 so behaviour not ranking): sandbox ships the target toolchain and
preflights it per `verify` (§8); retries resume rather than restart (§4); a
parser extracting nothing from a non-empty response errors instead of returning
an empty result (§3); `systemd-inhibit` around long runs (§7); exploration
pushes past the first plausible fix (§3). The first two are the ones with
measured cost behind them — two harnesses declared correctness they could not
test, and one converted a solved bug into an empty patch by restarting on retry.

**Autonomy presets** (§1). The flags exist in 1a as internal switches; this is
naming the bundles and exposing them. `full` is the default and is what 1a runs.

**DOC AUDIT** (§3). Per item: COMMIT blocks unless the item id appears in
`DEVLOG.md` — a `grep`, free. Every 5 items and at run end: one cheap call over
the artifacts plus the commits since the last audit, checking the log matches
the diffs, that interpretive choices reached `ASSUMPTIONS.md`, that `BLOCKED.md`
is current, and that `FINDINGS.md` carries evidence rather than claims. It
reports and appends; it never rewrites frozen documents, and it reports *ran,
found nothing* rather than staying silent (P6).

---

## Phase 2 — Run it for real

**First target: something small and closed.** One prompt, a project you do not
mind losing, one afternoon. Read `SPEC.md` and `ASSUMPTIONS.md` from the run's
first commit before anything else — if the loop misreads a one-line prompt, that
is the failure to fix first, and no amount of build machinery downstream
compensates for it.

**Then an open run, deliberately short.** A research question with a known
answer you have not told it — something checkable in an afternoon. The thing
being tested is not whether it can solve hard problems; it is whether
`FINDINGS.md` distinguishes what it established from what it assumed, and
whether stall detection fires when you feed it something it cannot get. Do this
before pointing it at a conjecture, because an open run's failure mode is
looking productive indefinitely.

**Then: rebuild `llm-brain-demo` from a prompt.** Not from fractal's spec — from
a short description of what the demo should be, letting the loop derive the rest.
You have fractal's per-step costs in sqlite, so this is a real comparison:

| | fractal | this |
| --- | --- | --- |
| input | hand-written spec + 24-item checklist | one prompt |
| items shipped | 22 of 24 | comparable scope, self-derived |
| cost per shipped item | $12.40 | lower |
| operator-visible progress | none | `progress` |

Two caveats on reading that table. Hold the model to what fractal used or the
comparison measures the model. And item counts are no longer comparable —
the loop sets its own denominator now, so a run that ships 30 of 30 self-chosen
items has not necessarily beaten 22 of 24 hand-chosen ones. Judge the artifact
against fractal's, not the fraction against fractal's fraction.

Everything that breaks here feeds straight back into Phase 1's code. Expect two
or three rounds.

---

## Phase 3 — Make it cheap and make it not lie to itself

Once it works, the two things that made fractal expensive and the one that made
it wrong.

- **No SYNC.** Already absent by design (§3) — this is 45% of fractal's spend
  gone for free, and the largest single saving available.
- **Tiered models** (§5). PREPARE and COMMIT are bookkeeping; run them cheap.
  Worth 8.3% on fractal's numbers.
- **Memory invalidation** (§6). Durable vs volatile, split on disk. Volatile
  entries carry a probe command and are re-run at the first step of every run,
  never trusted from cache. This is fractal's ~$77 failure — it cached "no
  Docker" for eleven hours after Docker was installed and built elaborate
  workarounds instead. Under full autonomy this failure mode is worse, because
  nobody notices the workarounds look like diligence.
- **Assertion-count anomaly halt** (§3). A `verify` that silently covers less
  than it did last time halts the item instead of ticking green.
- **Faux provider + golden traces** (§10), so the loop can be changed without a
  paid nondeterministic oracle deciding whether it still works.

---

## Phase 4 — Leaderboard (optional)

Only if you want the public number. Satisfy
`agent-reviews/scripts/evals/swebench/CONTRACT.md`, clear the gate stack, score
with `score.sh`, compare against mini-SWE-agent's 10/20 on `swebench-lite-20`
under `deepseek-v4-pro`.

Worth knowing: SWE-bench is one issue with an existing test suite as oracle. It
exercises the tool loop and nothing else — no checklist, no per-item commit, no
multi-item horizon. A good score is a nice column; Phase 2 is the real test.

---

## When the loop stops itself

**Two** things end a run. Decided 2026-07-28 — money is not one of them:

| condition | |
| --- | --- |
| **the goal verifies** | closed: every item ticked. open: the proof checks, the question is answered |
| **you stop it** | `stop` writes state and exits at the next item boundary, resumable |

The run ceiling **alerts and keeps working** (`SPEC.md` §5), re-alerting at each
multiple rather than once, because a single alert early in a long run is
indistinguishable from no alert. Whether a spend is still worth it depends on
what the answer is worth, which the harness cannot know.

Everything else is an *item* ending, not a run ending. An item that exhausts its
attempts, hits exit 2, needs a credential, or trips a per-item cost cap gets
parked in `BLOCKED.md` and the loop moves to the next thing. A run ends for want
of input only when nothing at all is actionable, which on an open run is close
to impossible because the frontier can always grow.

**Stall is reported, never enforced.** Windows with nothing established are
surfaced loudly in `progress` and the event stream, with what has been tried.
The harness does not decide that an unsolved problem is unsolvable — it makes
sure you can see that it is not moving, and the call is yours.

A run that ends any other way is a bug in the harness.

---

## Decided

Recorded 2026-07-28 so later drafts do not relitigate them:

| decision | |
| --- | --- |
| **Ship Phase 1a before hardening** | nine pieces, not eleven; find out whether INTERPRET reads prompts correctly before building a failover ladder |
| **Freeze the plan** | conservative default, no rework to relax later. Held as a default to test, not a belief — nothing in the review set freezes (`SPEC.md` §13 Q6) |
| **Spend ceiling alerts, never stops** | defaults $50 open / 3× median item closed, re-alerting at each multiple. On a CLI/subscription backend the unit is wall-clock and iterations, not dollars (`SPEC.md` §5) |
| **Watcher, lifecycle and detached operation ship in 1a** | added 2026-07-29 — none were in the plan; a run you log out of needs push alerts, a resume path, and to not die with the terminal |
| **Agent commits are unsigned** | `commit.gpgsign false` at repo scope, per `SPEC.md` §9. Global signing untouched; sign the merge |
| **The loop never pushes** | no remote-write path at all, so there is nothing to misconfigure. `pre-push` allowlist stays as defence in depth and should never fire |

---

## Open, and needs your call

1. **Is a misread prompt worth a stop?** The loop commits `SPEC.md` and
   `ASSUMPTIONS.md` first, so you *can* kill a wrong run in its first minute —
   but only if you look. The alternative is one approval gate after INTERPRET.
   Default as written: no pause. Needed before the first real run.
2. **The first disposable target** — a real prompt against a project you do not
   mind losing. Needed at Phase 2.
3. **Phase 2's model.** Matching fractal exactly means Opus 5 and ~$270 for the
   reference run. Cheaper weakens the comparison but not the harness.
4. **PLAN and REVIEW.** 1a ships three steps. They were 8.8% and 17.6% of
   fractal's spend and REVIEW caught real defects. Add them when a run shows a
   defect they would have caught.
5. **Library, CLI, or both?** Affects packaging, not architecture.
