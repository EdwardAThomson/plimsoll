---
name: event_registry
desc: The event-type registry is closed and CHECK-enforced — route new signals through existing types, never invent one.
tags: []
sources: []
created: 2026-07-29T03:45:00Z
updated: 2026-07-29T03:45:00Z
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
