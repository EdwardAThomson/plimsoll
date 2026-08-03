# plimsoll

An autonomous build loop built for **long unsupervised work**. It takes one
prompt, writes its own spec and checklist, and builds unattended: a fresh
session per item, a commit per item, and a tick only where a verify command
exited 0 against the tree that item produced. Independent items run
concurrently. When it genuinely cannot continue it stops and says so, out of
band, rather than continuing to look busy.

Its last unattended run took one sentence and returned a working web
application in 24 minutes: 6 of 6 items, no retries, its own test suite green
and the result checked by hand. 1,121 tests, and every claim in the documents
below carries the command and the exit status behind it.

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
nobody can see failing is the one unacceptable outcome (`docs/SPEC.md` §7):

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

An agent that can build for a long time without supervision, and that holds up
on **open-ended proposals** rather than only on a list somebody has already
decomposed. That is the whole design principle, and everything else here is
downstream of it.

Two things follow from it directly. **Parallelism** is a necessity rather than
a goal: a run that takes three hours serially is a run nobody leaves alone, so
independent items have to run at once, which is why the checklist declares what
each item touches and the harness refuses a dependency it cannot justify.
**Discipline** is the other, because an agent nobody is watching is an agent
whose claims nobody is checking, so the claims have to check themselves:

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

Secondary, and the reason the design is not guesswork: this was also built to
understand how agents are put together, and to take the best parts of the ones
that already exist from a basis of evidence rather than reputation.
`~/Projects/agent-reviews` holds code-level reviews of 23 open-source agents
and their benchmark results; every design question here is cited to it inline
in `docs/SPEC.md` as `[agent]`, and `docs/DESIGN-DEBT.md` records twenty axes
where a reviewed agent does something better, five of them gaps this project
has not closed.

## Related, outside this directory

- `~/Projects/agent-reviews` — code-level review of 23 open-source agents. The
  prior art for every design question here, cited inline in `docs/SPEC.md` as
  `[agent]`. Also holds the SWE-bench rig that can benchmark this once it runs.
- `~/Projects/llm-backends` — the transport layer. Six API backends, three CLI
  backends, one registry. `docs/SPEC.md` §12 takes this as given and specifies only
  the agent layer above it.
- `~/Projects/LLM-Remote-Runner` — a working two-implementation adapter seam in
  TypeScript. Reference for the interface shape, not a dependency.

## Next

Three things, in the order they matter to the design principle above.

**A conflict should be legible.** Concurrent items land one at a time and a
landing that will not apply is currently an opaque failure. It should carry its
own error text, its own event, and the conflicting paths into the retry that
has to deal with it (`docs/PARALLEL-BUILD.md`, stage 3).

**Shared documents should be indexes, not stores.** One document that every
item appends to accounts for 36 of the 39 colliding pairs measured across past
runs. `DEVLOG.md` is already generated from a table; the per-run ledgers are
not (stage 4).

**Memory, and knowing when it is wrong.** `docs/SPEC.md` §6 specifies a
durable/volatile split with a re-probe on every run, and three of its four
mechanisms do not exist. A cached negative capability is the expensive kind: it
does not stop a run, it quietly redirects it into workarounds, and every
workaround looks like diligence in the log. This is the largest known gap
(`docs/LATER.md`).

Further out, the measurement this is all for: run it under `agent-reviews`'
existing runner contract against `mini-SWE-agent` on identical instances, model
and scorer. Everything above is a claim about long autonomous work, and that is
the harness that can refuse the claim.
