---
name: event_registry
desc: The event-type registry is closed and CHECK-enforced — route new signals through existing types, never invent one.
tags: []
sources: []
created: 2026-07-29T03:45:00Z
updated: 2026-07-29T04:45:00Z
---

# event_registry

SCHEMA.md §3 defines the complete registry of event types for `build-harness`,
and the contract is to build to it exactly. The registry is mirrored in
`build_harness/db.py` as `EVENT_TYPES` and enforced by a SQL `CHECK`
constraint on the `event` table: appending an event with an unlisted type is
a hard database error, not a soft warning.

Practical consequences when designing a feature that "should emit an event":

- **Check `db.py EVENT_TYPES` before the plan names an event type.** A plan
  that assumes a new type (e.g. a `bound.hit` for tripped run bounds) will
  hit the CHECK wall at implementation time and needs rerouting.
- **Route through existing types.** A tripped cost cap is visible as an
  ordinary `attempt.ended` / `item.state_changed` with the trip in the
  reason/error text. Transport backoffs use the existing `transport.retry`
  type (data fields: `condition`, `action`, `model_before`, `model_after`).
- **A refusal that starts nothing logs nothing.** An exhausted iteration
  budget raises before anything is claimed; the run driver that catches the
  exception owns the `run.ended` story. Exception-only refusals are the
  pattern, not an omission.
- If a genuinely new alerting condition arises, the fix is a SCHEMA.md
  change (with the operator), never a local addition to `EVENT_TYPES` — the
  schema file is the contract, hand-written on purpose.
- **`watcher.heartbeat` never appears in `events.jsonl`.** The watcher holds
  no database handle, so it cannot use `append_event` (which allocates `seq`
  inside a DB transaction), and a second writer on a run's seq counter is
  exactly the interleaving the run lock exists to prevent. It appends its
  heartbeats to a separate stream, `.harness/watcher.jsonl`, under stream id
  `watcher` with its own contiguous `seq` from 0 — same envelope, validated
  by the same `read_events`. Consumers of the run stream must not wait for
  `watcher.heartbeat` there; watch-the-watcher goes through
  `watcher.watcher_heartbeat_status` (fresh|stale|missing).
- **Order by `seq`, never by timestamps.** Deterministic drivers and test
  fixtures pin one fixed clock for the whole run, so every `recorded_at` /
  `at` value is identical — a consumer that sorts or windows by timestamp
  cannot tell "before" from "after" there. The event table's `seq` is the
  only ordering that survives; derived signals (e.g. stall detection's
  "did a result land after this attempt?") must be computed over `seq`
  spans of the event stream, not over row timestamps.
- **When the operator's plan itself mandates a new type** (core-plan #16b
  added `loop.heartbeat` after SCHEMA.md was written), the addition is
  legitimate: extend `EVENT_TYPES`, and — because the CHECK is baked into
  the `event` table's DDL — bump `SCHEMA_VERSION` with a migration that
  rebuilds the table (create `event_new` from the same generated
  `_EVENT_TYPE_SQL`, copy, drop, rename; the `event` table carries no
  indexes or triggers, so nothing else needs recreating). Record the
  SCHEMA.md §3 doc delta in `LATER.md` for the operator rather than editing
  the contract — unless the mandating item's own verify demands the SCHEMA
  row, in which case the additive edit is part of the item. Registry count:
  22 strings as of #16b; 24 after `scope.exceeded` (1b-4) and
  `pricing.unknown_model` (1b-15).
- **Testing the rebuild needs a hand-narrowed CHECK.** `_MIGRATIONS[2]`'s
  event DDL is an f-string over the *current* `_EVENT_TYPE_SQL`, so a test
  that replays migrations 1..N builds an "old" database that already admits
  every current type — the rebuild under test becomes a no-op and the test
  proves nothing. To exercise the migration for real, recreate the event
  table with the old (narrowed) type list by hand, assert the narrowed CHECK
  rejects the new type, then reopen and assert admission plus survival of
  pre-existing rows.
- **The event's `data` is the durable record; operator files are renderings.**
  Lifecycle-level appends to project files (e.g. doc-audit findings into
  `BLOCKED.md`) stay uncommitted until the next item's commit sweeps them —
  and a retry's worktree reset (`git reset --hard` + `clean -fd`) reverts
  the file first. Anything whose loss would falsify an already-emitted event
  must be carried in the event `data` itself (extra fields beyond SCHEMA §3's
  list are additive and safe — consumers match on fields, rule 3). Same
  split as `ASSUMPTIONS.md` vs the `assumption` table. Record the field-list
  delta in `LATER.md` for the operator.
