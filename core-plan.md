# Core plan — Phase 1a

The ordered checklist for the first buildable slice. Source of truth for scope
is `PLAN.md` Phase 1a; the contracts are `SCHEMA.md`; the reasoning is `SPEC.md`.

**Governing rule, and it outranks progress: no box is ticked on a verification
that did not actually run.** If a check was written but not executed, say so and
leave the box empty. "Written but never run" is a good outcome to report; a
ticked box with no run behind it is the one unrecoverable failure.

**Exit-code contract for every `verify` below:** `0` pass · `2` preconditions
unmet, nothing asserted (not a failure — record it and move on) · anything else
fail.

Ordering is load-bearing. Do not start an item whose dependencies are unticked.

---

## Phase 0 — Foundations

- [x] **1. Project skeleton**
  `pyproject.toml`, package `build_harness/`, pytest and ruff configured, one
  trivial passing test. Python, per `SPEC.md` §13 Q1.
  *verify:* `scripts/py.sh -m pytest -q && scripts/py.sh -m ruff check .`
  *deps:* none

- [x] **2. Faux backend**
  A deterministic fake model (`[Pi]`'s pattern, `SPEC.md` §10): scripted
  responses including tool calls, no network, no key. Everything downstream is
  tested against this rather than against a paid nondeterministic oracle.
  *verify:* `scripts/py.sh -m pytest tests/test_faux_backend.py -q`
  *deps:* 1

- [x] **3. Data model**
  `SCHEMA.md` §1 as SQLite DDL at `.harness/state.db`: all eight tables,
  constraints, indices, open/create/migrate.
  *verify:* `scripts/py.sh -m pytest tests/test_schema.py -q` — asserts every table
  exists, that `run.end_reason` rejects a third value, and that
  `state='running'` without a claim is rejected.
  *deps:* 1

- [x] **4. Event stream**
  Writer for `.harness/events.jsonl` and the `event` table, common envelope,
  monotonic gap-free `seq`, append-only. All 18 types from `SCHEMA.md` §3.
  *verify:* `scripts/py.sh -m pytest tests/test_events.py -q` — asserts file lines
  equal table rows, `seq` gap-free under concurrent writes, and that a
  truncated stream is **reported** rather than read as empty.
  *deps:* 3

## Phase 1 — Transport

- [x] **5. Turn / Response / Usage seam**
  `SPEC.md` §12 over `llm-backends`: multi-turn messages, tool schemas,
  `tool_calls`, `finish_reason`, usage. Lives here, not upstream.
  *verify:* `scripts/py.sh -m pytest tests/test_turn.py -q` against the faux backend —
  asserts a tool call round-trips and `Usage` is populated.
  *deps:* 2

- [ ] **6. Live backend smoke**
  One real call through `llm-backends` returning a tool call and usage.
  *verify:* `scripts/smoke_live.sh` — **exits 2 when no API key is present**,
  which is the exit-2 contract's first real exercise, not a failure.
  *deps:* 5

## Phase 2 — Run preamble

- [x] **7. SURVEY**
  Mechanical inventory and provenance classification (`SPEC.md` §1). No model
  call.
  *verify:* `scripts/py.sh -m pytest tests/test_survey.py -q` — fixture tree of
  stamped and unstamped files; asserts unstamped is read-only and that an
  **unparseable stamp is classified human**, never generated.
  *deps:* 3

- [x] **8. INTERPRET**
  Prompt → `SPEC.md` + `ASSUMPTIONS.md` per `SCHEMA.md` §2. Classifies
  closed/open and adopt/extend/create. Decides ambiguity rather than stopping.
  *verify:* `scripts/py.sh -m pytest tests/test_interpret.py -q` on the faux backend —
  asserts all six required sections, a valid provenance stamp, and that every
  `## Acceptance` entry carries a command.
  *deps:* 5, 7

- [x] **9. PLAN and freeze**
  Emit `checklist.yaml`, run all five fatal validations, load into
  `item`/`verify_cmd`/`item_dep`, set `frozen=1`.
  *verify:* `scripts/py.sh -m pytest tests/test_plan_freeze.py -q` — one case per
  validation (duplicate id, dangling dep, cycle, agent item with no verify,
  ordinal violating topological order), plus that a write after freeze is
  rejected.
  *deps:* 8

## Phase 3 — The loop

- [x] **10. Item queue and state machine**
  States and transitions from `SPEC.md` §3, claims, sticky vs dependency
  blocks, append-only attempts.
  *verify:* `scripts/py.sh -m pytest tests/test_queue.py -q` — must include the two
  adopted from `[Hermes]`: a sticky block does **not** auto-clear when deps
  land (#28712), and an item at its failure limit is **not** promoted out of
  blocked even with deps satisfied (#35072).
  *deps:* 4, 9

- [x] **11. Per-item loop**
  PREPARE → EXECUTE → COMMIT, **fresh session per step** with an explicit
  context payload (`SPEC.md` §4).
  *verify:* `scripts/py.sh -m pytest tests/test_loop.py -q` on the faux backend —
  asserts one item produces one commit, and that a large read in PREPARE does
  not appear in COMMIT's payload.
  *deps:* 10

- [x] **12. Receipt-gated ticks**
  `SCHEMA.md` §1 receipts. Harness runs `verify`; ticks only on exit 0 with a
  current `tree_sha` and, where defined, a failing negative control.
  *verify:* `scripts/py.sh -m pytest tests/test_receipts.py -q` — a stale `tree_sha`
  does not tick; exit 2 routes to blocked without failing; a dropped
  `assertion_count` halts the item; an item whose negative control passes is
  refused.
  *deps:* 11

- [x] **13. Commit per item**
  One commit per item citing its id, distinct identity, unsigned.
  *verify:* `scripts/py.sh -m pytest tests/test_commit.py -q` — asserts the item id
  appears in the message, the author is the harness identity and not the
  operator's, and the commit is unsigned.
  *deps:* 11

- [x] **14. Bounds**
  25 tool calls/step, 3 requeries, 2 attempts/item, `ceil(1.5 × items)`
  iterations, item cost caps that abort the item immediately. Transport retries
  counted separately from attempts.
  *verify:* `scripts/py.sh -m pytest tests/test_bounds.py -q` — one case per bound,
  plus that a simulated rate limit does **not** consume an item attempt.
  *deps:* 10

## Phase 4 — Operating it

- [x] **15. `progress`**
  Both renderings from `SPEC.md` §7 — closed (done/total, cost per shipped
  item) and open (established, ruled out, frontier, windows since a result,
  distance **unknown**).
  *verify:* `scripts/py.sh -m pytest tests/test_progress.py -q` against fixture
  databases in both modes; asserts an open run never prints a completion
  percentage.
  *deps:* 4, 10

- [x] **16. Lifecycle**
  `stop`, `pause`, `resume`, `kill` (`SPEC.md` §7).
  *verify:* `scripts/py.sh -m pytest tests/test_lifecycle.py -q` — `pause` releases
  its claim; `resume` takes no arguments and continues from queue state; a
  killed run's claim is reclaimed on next start with the dead attempt recorded.
  *deps:* 10

- [x] **16b. Detached operation**
  *Added 2026-07-29, after the run started — numbering is non-contiguous so
  that existing commit references stay valid.*
  `harness start` must **return immediately and keep running after the invoking
  terminal, SSH session or laptop goes away**. This is a requirement, not a
  convenience: the loop's whole purpose is to be left alone, and every other
  item assumes something keeps the process alive.
  - detach with `setsid` + redirected stdio, or host in tmux as fractal does;
    either way `start` exits 0 without waiting
  - write `.harness/run.pid` and a **run lock**. `start` against a worktree that
    already has a live run must refuse, not launch a second loop — two loops on
    one worktree would corrupt the queue and the tree
  - the loop writes its own heartbeat to the event stream; a stale heartbeat is
    what `progress` and the watcher read to tell "working" from "dead"
  - `attach` to observe a running loop without disturbing it
  - if a supervisor is used, **absolute paths only**: a systemd user unit
    reported `active` while finding no binary, because user units do not get
    `~/.local/bin` on PATH
  *verify:* `scripts/py.sh -m pytest tests/test_detached.py -q` — asserts `start`
  returns before the run ends, that the run survives its parent process exiting
  (`SIGHUP` to the parent leaves the child alive), that a second `start` against
  a locked worktree is refused, and that a killed loop leaves a stale heartbeat
  the watcher reports rather than reads as quiet.
  *deps:* 15, 16

- [x] **17. Watcher**
  Separate process over events and queue. FAIL / STALL / BLOCKED(sticky) /
  ENDED / SILENT, pluggable `--notify-cmd`, own heartbeat.
  *verify:* `scripts/py.sh -m pytest tests/test_watcher.py -q` — SILENT fires on an
  event gap; a `seq` gap fires; status matching is by field not whole string;
  and the **negative control**: a watcher that cannot read the stream alerts
  rather than going quiet.
  *deps:* 4, 15

- [x] **18. Safety envelope**
  Worktree not main checkout, harness commit identity, `commit.gpgsign false`,
  no `SSH_AUTH_SOCK` in the agent environment, no remote-write path, container.
  *verify:* `scripts/py.sh -m pytest tests/test_safety.py -q` — asserts
  `SSH_AUTH_SOCK` is absent from the constructed environment, that the codebase
  contains no `git push` path, and that a `.env` in the worktree is unreadable
  from inside the sandbox.
  *deps:* 13

## Phase 5 — It works

- [x] **19. End-to-end closed run**
  One prompt, faux backend, empty directory → spec, assumptions, frozen
  checklist, two items built, two commits, `progress` reporting 2/2.
  *verify:* `scripts/e2e_closed.sh`
  *deps:* 12, 14, 15, 16, 18

- [x] **20. End-to-end open run**
  One research prompt with a knowable answer → frontier grows, `FINDINGS.md`
  separates established from ruled out, stall detection fires when fed
  something unreachable.
  *verify:* `scripts/e2e_open.sh`
  *deps:* 19

---

## Out of scope for Phase 1a

Deferred to 1b, and not to be built here even if convenient: claim expiry and
heartbeat reclaim beyond what item 16 needs, the provider failover ladder,
autonomy presets beyond `full`, DOC AUDIT, condensers. Anything else not
traceable to an item above goes to `LATER.md` rather than into the diff.
