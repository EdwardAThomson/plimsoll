# plimsoll

An autonomous build loop built for **long unsupervised work**. It takes one
prompt, writes its own spec and checklist, and builds unattended: a fresh
session per item, a commit per item, and a tick only where a verify command
exited 0 against the tree that item produced. Independent items run
concurrently. When it genuinely cannot continue it stops and says so, out of
band, rather than continuing to look busy.

Its last unattended run took one sentence and returned a working web
application in 24 minutes: 6 of 6 items, no retries, its own test suite green
and the result checked by hand. 1,758 tests, and every claim in the documents
below carries the command and the exit status behind it.

## What's here

| path | what it is |
| --- | --- |
| `plimsoll/` | the harness |
| `docs/SPEC.md` | the design, 16 sections, with every amendment dated beside the clause it changes |
| `docs/SCHEMA.md` | the three contracts everything reads or writes: data model, INTERPRET output, event stream |
| `docs/DIVERGENCES.md` | where spec and implementation disagreed, and how each was resolved |
| `docs/COMPARISON.md` | how this differs from 23 other agent harnesses, what it shares with them, and where it was behind |
| `docs/DESIGN-DEBT.md` | twenty axes against 23 reviewed agents, five of them gaps |
| `docs/LATER.md` | known gaps and deferred decisions, each with what would close it |
| `docs/DEVLOG.md` | every run this project has driven: what it cost, and which defect it exposed |
| `docs/PARALLEL-BUILD.md` | the design and staging for concurrent build items |
| `docs/ROADMAP.md` | what is next and in what order, with why each is where it is |
| `docs/history/` | the Phase 1a and 1b build orders, complete |
| `evidence/` | the derived documents of each completed run, so the citations above resolve |
| `notes/` | working design notes, including the memory-invalidation design write-up |

## How it is built

Python 3.12, standard library only, with one declared exception. **No installed
dependencies**: `dependencies = []` in `pyproject.toml`, and the harness is 57
modules of stdlib plus SQLite. The exception is the `api` route, which lazily
imports `llm-backends` (an unshipped sibling project, see "Related" below): as
cloned, that one route is unavailable and its smoke test skips, while the
`delegate` route needs only the `claude` CLI. State
is one SQLite database per run at `<target>/.plimsoll/state.db`, and an
append-only event stream beside it at `events.jsonl`, which a watcher reads
without ever opening the database.

Model access goes through one of two executors. The `loop` executor owns the
tool loop itself and speaks to a metered API; the `delegate` executor hands each
step to `claude -p` and owns nothing but the payload. Both are behind one
protocol, so a run's discipline is identical either way and only the transport
differs.

## Architecture

```mermaid
flowchart TD
    P["one prompt"] --> S[SURVEY]
    S --> I["INTERPRET<br/>goal, mode, acceptance criteria"]
    I --> AP{"can a criterion fail?<br/>static read, then probe<br/>against the unbuilt tree"}
    AP -->|"vacuous"| RV["revise once,<br/>or drop, or refuse the run"]
    RV --> I
    AP -->|"can fail"| PL["PLAN<br/>checklist: items, scopes, deps, verifies"]
    PL --> F{"freeze<br/>6 judgements"}
    F -->|refused| PL
    F -->|accepted| FB["acceptance baseline<br/>anything true here proves nothing"]
    FB --> L["the loop"]

    L --> W["work phase<br/>per-item git worktree<br/>PREPARE, EXECUTE<br/>payload pins a repo map"]
    W --> B{"landing barrier<br/>ordinal order, one at a time"}
    B --> LA["land phase<br/>apply diff into the run root"]
    LA --> V["run the verifies"]
    V -->|"failed, and the work had finished:<br/>once per attempt"| RP["REPAIR step<br/>fix the cause in the worktree,<br/>never the check"]
    RP -->|"every verify again"| V
    V --> G{"receipt gate<br/>exit 0, tree sha matches,<br/>negative control failed"}
    G -->|refused| RT["retry, or park blocked"]
    G -->|ok| CG{"did anything else<br/>touch the tree?<br/>foreign commit,<br/>unaccounted write"}
    CG -->|"yes"| RT
    CG -->|"no"| C["harness commit, one per item"]
    C --> L
    RT --> L

    L -->|queue empty| A["run the acceptance criteria"]
    A --> D["discount any that were<br/>already true at the baseline"]
    D --> E["goal_verified / goal_unverified"]

    L -.-> EV[("events.jsonl")]
    EV -.-> WA["watcher<br/>alerts out of band"]
```

Independent items run their work phases concurrently, each in its own worktree,
and land one at a time in checklist order. The barrier is what keeps a receipt
honest: nothing else touches the run root while an item's verify runs against
it.

When an item's work finished and one of its verifies then fails, the item is
handed back once, with the failing command and what it printed, to fix the
cause on the tree it already built. Every verify is then run again from the
first, and only if that still fails is the attempt recorded as failed and the
tree reset for a retry. `--max-repairs 0` turns this off. It is not taken after
a step that was stopped or crashed, nor inside a parallel batch's landing
(`plimsoll/repair.py`).

The acceptance criteria are checked at three moments, and the three are not
redundant. At emission, a criterion that cannot fail is sent back once and then
dropped or refused. At the freeze baseline, one that has become true because the
*harness* wrote `SPEC.md`, `ASSUMPTIONS.md` or `checklist.yaml` is caught, which
the emission probe structurally cannot see. At the ending, whatever was already
true at the baseline is discounted from the verdict rather than counted with a
footnote.

## Install

Not on PyPI. From a checkout:

```
pip install .            # the harness and the `plimsoll` entry point
pip install -e '.[dev]'  # contributing: editable, plus pytest and ruff
```

There is nothing to resolve: `dependencies = []`, so either line installs
plimsoll itself and (for `[dev]`) the two tools `pyproject.toml` configures.
The suite runs from a bare checkout too (`python3 -m pytest`), no install
needed.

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
- on the delegate route it also alerts from inside a step: `QUIET` when a
  running step's output has gone silent for five minutes or it has been inside
  one tool call for ten, and `STOPPED` when the harness ended a step that
  showed no progress for an hour. `QUIET` does nothing to the step. A step is
  never ended for merely taking long (`plimsoll/supervise.py`), and
  `plimsoll progress` shows the note the agent is keeping as it works.
- it beats into `target/.plimsoll/watcher.jsonl`, so something can watch the
  watcher; and it exits when the loop it watches does.

`plimsoll resume ./target` restarts a halted run's loop, and watches it the
same way. To watch a run you started some other way:

```
python -m plimsoll.watcher ./target --run-id r_... --notify-cmd '...'
```

`plimsoll progress ./target` is the pull-side view of the same state.

## What this does not protect you from

There is machinery in here that looks like a security boundary and is not one.
It is worth being plain about, because the honest way to read the rest of this
repository depends on it.

**The permission gate is conceded, deliberately.** A run drives `claude -p`
with `--permission-mode bypassPermissions`. A headless run has no user to
approve tool calls, so the choice is that or no agent at all
(`plimsoll/executor.py` says so at the call site). Inside the directory you
point it at, the agent can do what it likes.

**`.env` masking is by path name.** `safety.is_masked_path` refuses reads and
writes against files it recognises by name (`.env`, `.env.local`, `.envrc`,
at the target's root only), checked before and after symlink resolution. It
has no content scanning. A secret in a file called something else, or in an
`.env` inside a subdirectory, is not protected, and on the two CLI routes the
masking does not apply to the agent's own tool loop at all, because that loop
belongs to the CLI rather than to the harness (SPEC.md §16).

**The sandbox is hygiene, not containment.** `unshare` (or `bwrap`, where
AppArmor refuses the first) and the `.env` mount raise the cost of an accident. They are not written to stop a determined or
compromised agent, and they are not tested against one.

**Metered API keys are visible to what the run executes.** `agent_env` strips
exactly `SSH_AUTH_SOCK`, `DISPLAY` and `WAYLAND_DISPLAY` (the last two so that
nothing a run starts can open a window on the operator's desktop; a command
that needs a display brings its own, as `xvfb-run` does); every other
variable, `ANTHROPIC_API_KEY` included,
reaches every verify command, and the sandbox has no network isolation.
Verify commands are model-authored, so a steered run can read a key from the
environment and send it anywhere. The delegate route strips metered keys from
its own subprocess, but that wall exists for billing and covers only that one
door. `docs/LATER.md` holds what would close this.

**The untrusted inputs are the repository and the model's output.** Anything
that can influence what the agent reads (a file in the target, a dependency's
README, text quoted into an issue) can attempt to influence what it does. The
receipts discipline is designed to catch an agent that is *wrong*. It is not
designed to catch one that is being *steered*, and the difference matters.

So: run it against a directory you would let a stranger have a shell in, on a
machine where that is acceptable, and treat `docs/LATER.md` as a list of things
that are known rather than a list of things that are handled. The threat model
is one operator, one machine, code they are willing to have rewritten. It is
not multi-tenant, it is not hostile-input-resistant, and nothing here has had a
security review.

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

These paths are working checkouts on the author's machine, not published
repositories. If you are reading this from a clone, the inline citations
(`[agent]` and the like) point into them and will not resolve for you; they
are kept because they say which evidence each decision rests on.

- `~/Projects/agent-reviews` — code-level review of 23 open-source agents. The
  prior art for every design question here, cited inline in `docs/SPEC.md` as
  `[agent]`. Also holds the SWE-bench rig that can benchmark this once it runs.
- `~/Projects/llm-backends` — the transport layer. Six API backends, three CLI
  backends, one registry. `docs/SPEC.md` §12 takes this as given and specifies only
  the agent layer above it.
- `~/Projects/LLM-Remote-Runner` — a working two-implementation adapter seam in
  TypeScript. Reference for the interface shape, not a dependency.

## Next

`docs/ROADMAP.md` holds the ordered list and why each item is where it is. It
changes as runs find things, which is most weeks, so it lives there rather than
here.

Further out, the measurement all of this is for: run plimsoll under
`agent-reviews`' existing runner contract against `mini-SWE-agent` on identical
instances, model and scorer. Everything here is a claim about long autonomous
work, and that is the harness that can refuse the claim.
