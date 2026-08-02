# plimsoll

An autonomous build loop: takes **one prompt**, writes its own spec and
checklist, and builds it unattended — committing per item, stopping cleanly when
it genuinely cannot continue.

Phases 1a and 1b are built and merged — 798 tests, verified independently
rather than taken from the checklist. It has completed its first real run:
one prompt in, a working CLI out, unattended, `goal_verified` on 7 of 7 items
(`notes/first-real-run.md`).

## What's here

| path | what it is |
| --- | --- |
| `SPEC.md` | the design — 16 sections, draft 0.1 |
| `PLAN.md` | the build order, what proves each phase, what would make us stop |
| `SCHEMA.md` | the three contracts everything reads or writes: data model, INTERPRET output, event stream |
| `core-plan.md` | the ordered Phase 1a checklist — built, 20 of 21 |
| `core-plan-1b.md` | Phase 1b: the delegate executor, benchmark findings, deferred hardening |
| `notes/fractal-assessment.md` | the primary input: 28 iterations, $272.75, one real project |
| `notes/first-real-run.md` | the first two real runs, what killed one and what fixed it |

## Running one unattended

```
plimsoll run ./target --prompt "build the thing" --detach \
    --notify-cmd 'ntfy publish my-topic'
```

`--detach` returns immediately and the run survives the terminal. It also
starts a watcher (`plimsoll/watcher.py`) beside the loop, because a run
nobody can see failing is the one unacceptable outcome (`SPEC.md` §7):

- alerts land in `target/.plimsoll/alerts.jsonl`, one JSON line each, with no
  configuration. `--notify-cmd` is optional and gets the same line on stdin,
  so ntfy, mail or a script is a shell snippet away.
- it alerts on `FAIL`, `STALL`, `BLOCKED` (sticky), `EXHAUSTED` (the queue
  has nothing runnable and will not have, unaided), `ENDED`, `SILENT` (no
  event at all within the TTL) and `UNREADABLE` (it cannot see, which is
  never reported as quiet).
- it beats into `target/.plimsoll/watcher.jsonl`, so something can watch the
  watcher; and it exits when the loop it watches does.

`plimsoll resume ./target` restarts a halted run's loop, and watches it the
same way. To watch a run you started some other way:

```
python -m plimsoll.watcher ./target --run-id r_... --notify-cmd '...'
```

`plimsoll progress ./target` is the pull-side view of the same state.

## Why it exists

An agent that reports success is not evidence of success. The loop is a weekend
of work; the discipline is not, and the discipline is the whole point:

- **A tick is earned or it does not exist.** An item is done when a verify
  command exits 0 against the tree that item produced, recorded with the tree's
  hash. Nothing a model says moves an item's state.
- **A verification that has never failed is not evidence.** Every check on a
  build item ships a negative control, proving it can fail, and the control is
  run.
- **A claim without a record is not a claim.** Findings carry the command, its
  real output and its exit status. Corrections are appended, never overwritten,
  so what the project believed and when stays readable.
- **A run nobody can see failing is the one unacceptable outcome.** An
  unattended run supervises itself and says so out of band.

Prior art was surveyed rather than guessed at: `~/Projects/agent-reviews` holds
code-level reviews of 23 open-source agents, cited inline in `SPEC.md` as
`[agent]`, and `DESIGN-DEBT.md` records twenty axes where a reviewed agent does
something better, five of them outright gaps. Running one of those agents on a
real project supplied a set of concrete data points, in
`notes/fractal-assessment.md`, on what unattended work actually costs and where
it goes wrong. Data points, not the reason: the argument above is what this is
built to test.

## Related, outside this directory

- `~/Projects/agent-reviews` — code-level review of 23 open-source agents. The
  prior art for every design question here, cited inline in `SPEC.md` as
  `[agent]`. Also holds the SWE-bench rig that can benchmark this once it runs.
- `~/Projects/llm-backends` — the transport layer. Six API backends, three CLI
  backends, one registry. `SPEC.md` §12 takes this as given and specifies only
  the agent layer above it.
- `~/Projects/LLM-Remote-Runner` — a working two-implementation adapter seam in
  TypeScript. Reference for the interface shape, not a dependency.

## Next

`SPEC.md` §14. Read `mini-SWE-agent` first, then build the smallest loop that can
be *measured* — PREPARE → EXECUTE → COMMIT, no PLAN, no REVIEW — and run it under
`agent-reviews`' existing runner contract. If a three-step loop cannot beat
mini-SWE-agent on identical instances, model and scorer, nothing else in the spec
matters.
