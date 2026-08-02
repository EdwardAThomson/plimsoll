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

`plasma-fractal` built a real, governed, two-lane RAG demo essentially unattended
— 22 of 24 checklist items, verified against live infrastructure rather than
asserted. It also spent **44.7% of its budget on inter-node coordination during a
run with no other nodes**, cached a "no Docker" finding for eleven hours after
Docker was installed (~$77 of elaborate workarounds), and shipped no way to see
what it was doing.

The loop is a weekend of work. The discipline is not, and fractal's is good — the
rule *"no box is ticked on a verification that did not happen"* held for 28
iterations under budget pressure. This project keeps that and fixes the rest.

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
