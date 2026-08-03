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
| `plimsoll/` | the harness |
| `docs/SPEC.md` | the design, 16 sections, with every amendment dated beside the clause it changes |
| `docs/SCHEMA.md` | the three contracts everything reads or writes: data model, INTERPRET output, event stream |
| `docs/DIVERGENCES.md` | where spec and implementation disagreed, and how each was resolved |
| `docs/DESIGN-DEBT.md` | twenty axes against 23 reviewed agents, five of them gaps |
| `docs/LATER.md` | known gaps and deferred decisions, each with what would close it |
| `docs/DEVLOG.md` | every run this project has driven: what it cost, and which defect it exposed |
| `docs/PARALLEL-BUILD.md` | the design and staging for concurrent build items |
| `docs/history/` | the Phase 1a and 1b build orders, complete |
| `evidence/` | the derived documents of each completed run, so the citations above resolve |
| `notes/` | source material, including the assessment of one agent on one real project |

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

Two reasons, in order. To understand how agents are actually built, by building
one. And to take the best parts of the ones that already exist, from a basis of
evidence rather than reputation: `~/Projects/agent-reviews` holds code-level
reviews of 23 open-source agents and their benchmark results, every design
question here is cited to it inline in `SPEC.md` as `[agent]`, and
`DESIGN-DEBT.md` records the twenty axes where a reviewed agent does something
better, five of them gaps this project has not closed.

What it is aiming at is an agent that can build for a long time without
supervision, and that holds up on open-ended proposals rather than only on a
list somebody has already decomposed. Parallelism follows from that as a
necessity, not as a goal: a run that takes three hours serially is a run nobody
leaves alone.

Long autonomy is what forces the discipline. An agent nobody is watching is an
agent whose claims nobody is checking, so the claims have to check themselves:

- **A tick is earned or it does not exist.** An item is done when a verify
  command exits 0 against the tree that item produced, recorded with that
  tree's hash. Nothing a model says moves an item's state.
- **A verification that has never failed is not evidence.** Every check on a
  build item ships a negative control proving it can fail, and the control is
  run.
- **A claim without a record is not a claim.** Findings carry the command, its
  real output and its exit status. Corrections are appended beside what they
  correct, never over it, so what the project believed and when stays readable.
- **A run nobody can see failing is the one unacceptable outcome.** An
  unattended run supervises itself and says so out of band.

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
