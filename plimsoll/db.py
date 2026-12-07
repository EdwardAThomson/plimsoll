"""SQLite data model: SCHEMA.md §1 at ``.plimsoll/state.db``.

Schema v1 is the eight §1 tables — run, item, item_dep, verify_cmd, attempt,
receipt, finding, assumption. Schema v2 adds the ``event`` table for the event
stream (SCHEMA.md §3); its writer and reader live in ``plimsoll.events``.
Schema v3 adds the freeze triggers: the §1 invariant that on a closed run,
once ``frozen=1``, no item row may be inserted or deleted and no
``statement``/``ordinal``/verify may change, enforced by the storage layer.
Schema v4 makes the §1 "append-only" comment on ``attempt`` a storage rule:
no row is ever deleted, and a row is writable only while open — an open
attempt may be completed once, then it is immutable. Schema v5 rebuilds the
event table so its type CHECK admits ``loop.heartbeat`` (core-plan #16b).
Schema v6 adds ``item_scope`` — optional per-item glob patterns for the
post-item scope diff (core-plan-1b 1b-4), a side table mirroring ``item_dep``
and frozen the same way — and rebuilds the event table so its CHECK admits
``scope.exceeded``. Schema v7 records which executor owned the tool loop
(core-plan-1b 1b-5): ``run.executor``, defaulting to ``'loop'`` — truthful for
every pre-seam row, since 1a runs had no other path.

Migration is tracked with ``PRAGMA user_version``: ``open_db`` applies each DDL
step from the stored version up to ``SCHEMA_VERSION``, so a fresh database is
just the 0→1→2→3 migrations and reopening an up-to-date one applies nothing.
"""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path

SCHEMA_VERSION = 32

STATE_DIR = ".plimsoll"
# Run roots created before the tool was named carry `.harness/`. They are read
# in place and never migrated: the preserved runs are evidence, and silently
# renaming a directory inside one edits the thing being cited. A root with
# both is a root someone has already started migrating by hand, so the current
# name wins and the legacy dir is left alone rather than merged.
LEGACY_STATE_DIR = ".harness"
DB_FILENAME = "state.db"

# A verify replaced by an amendment (schema v13) must stop gating its item, or
# the correction is cosmetic and the item is still held by the test that was
# proved wrong. Every reader of `verify_cmd` filters on this; it takes the
# item id a second time as a bound parameter.
LIVE_VERIFY_SQL = (
    "id NOT IN (SELECT supersedes FROM verify_cmd"
    " WHERE item_id = ? AND supersedes IS NOT NULL)"
)


def state_dir(root: str | Path) -> Path:
    """Where this run root keeps its state: ``.plimsoll``, or the legacy dir.

    Every path helper in the package routes through here — the database, the
    event stream, the pid and lock files, the control file, the watcher
    heartbeat — so the fallback is decided once rather than in six places that
    could disagree about which run roots are readable.
    """
    root = Path(root)
    current = root / STATE_DIR
    if not current.exists() and (root / LEGACY_STATE_DIR).exists():
        return root / LEGACY_STATE_DIR
    return current

# SCHEMA.md §1 verbatim, plus one structural addition: the §1 invariant
# "state='running' implies claim_id AND heartbeat_at NOT NULL" is enforced as
# a table-level CHECK on item so the database itself rejects a running row
# with no claim.
_DDL_V1 = """
CREATE TABLE run (
  id            TEXT PRIMARY KEY,        -- r_<12 hex>
  prompt        TEXT NOT NULL,           -- verbatim, never edited
  mode          TEXT NOT NULL CHECK (mode IN ('closed','open')),
  goal          TEXT NOT NULL,           -- frozen at INTERPRET; immutable
  disposition   TEXT NOT NULL CHECK (disposition IN ('create','adopt','extend')),
  preset        TEXT NOT NULL DEFAULT 'full',
  backend       TEXT NOT NULL,           -- llm-backends id
  model         TEXT NOT NULL,
  ceiling_unit  TEXT CHECK (ceiling_unit IN ('usd','hours','iterations')),
  ceiling_value REAL,                    -- alerts at each multiple; never stops
  started_at    INTEGER NOT NULL,
  ended_at      INTEGER,
  end_reason    TEXT CHECK (end_reason IN ('goal_verified','operator_stopped'))
);

CREATE TABLE item (
  id             TEXT PRIMARY KEY,       -- i_<12 hex>
  run_id         TEXT NOT NULL REFERENCES run(id),
  ordinal        INTEGER NOT NULL,
  statement      TEXT NOT NULL,          -- one line, imperative
  kind           TEXT NOT NULL CHECK (kind IN ('build','inquiry')),
  owner          TEXT NOT NULL CHECK (owner IN ('agent','HUMAN')),
  bears_on       TEXT,                   -- open runs: how it serves the goal
  state          TEXT NOT NULL CHECK (state IN (
                   'pending','ready','running','verifying',
                   'done','failed','blocked','abandoned')),
  block_kind     TEXT CHECK (block_kind IN ('sticky','dependency')),
  block_reason   TEXT,
  consecutive_failures INTEGER NOT NULL DEFAULT 0,
  max_retries    INTEGER,                -- NULL falls through to run config
  claim_id       TEXT,                   -- NULL unless state='running'
  heartbeat_at   INTEGER,
  frozen         INTEGER NOT NULL DEFAULT 0,
  created_at     INTEGER NOT NULL,        -- v14 adds parallel
  UNIQUE (run_id, ordinal),
  CHECK (state <> 'running'
         OR (claim_id IS NOT NULL AND heartbeat_at IS NOT NULL))
);

CREATE TABLE item_dep (
  item_id    TEXT NOT NULL REFERENCES item(id),
  depends_on TEXT NOT NULL REFERENCES item(id),
  PRIMARY KEY (item_id, depends_on)
);

CREATE TABLE verify_cmd (
  id               TEXT PRIMARY KEY,
  item_id          TEXT NOT NULL REFERENCES item(id),
  command          TEXT NOT NULL,
  timeout_s        INTEGER NOT NULL DEFAULT 600,
  negative_control TEXT,                 -- must exit non-zero; NULL = not yet built
  assertion_regex  TEXT                  -- extracts a count from stdout
                                         -- v13 adds supersedes, justified_by
);

CREATE TABLE attempt (                   -- append-only
  id          TEXT PRIMARY KEY,
  item_id     TEXT NOT NULL REFERENCES item(id),
  seq         INTEGER NOT NULL,
  started_at  INTEGER NOT NULL,
  ended_at    INTEGER,
  outcome     TEXT CHECK (outcome IN ('ok','failed','abandoned','reclaimed')),
  error       TEXT,
  model       TEXT,                      -- intent; v10 adds observed alongside
  input_tokens  INTEGER,
  output_tokens INTEGER,
  cost_usd    REAL,                      -- NULL on subscription backends
  wall_ms    INTEGER,
  transport_retries INTEGER NOT NULL DEFAULT 0,
  UNIQUE (item_id, seq)
);

CREATE TABLE receipt (                   -- the tick is earned here, nowhere else
  id                   TEXT PRIMARY KEY,
  item_id              TEXT NOT NULL REFERENCES item(id),
  verify_cmd_id        TEXT NOT NULL REFERENCES verify_cmd(id),
  attempt_id           TEXT NOT NULL REFERENCES attempt(id),
  command              TEXT NOT NULL,    -- as executed, post-expansion
  exit_code            INTEGER NOT NULL,
  duration_ms          INTEGER NOT NULL,
  output_sha256        TEXT NOT NULL,
  tree_sha             TEXT NOT NULL,    -- worktree SHA at execution
  assertion_count      INTEGER,
  negative_control_exit INTEGER,         -- non-zero = the control proved it can fail
  ran_at               INTEGER NOT NULL   -- v15 adds output_tail, output_truncated
);

CREATE TABLE finding (                   -- open runs. FINDINGS.md is a rendering
  id          TEXT PRIMARY KEY,
  run_id      TEXT NOT NULL REFERENCES run(id),
  item_id     TEXT REFERENCES item(id),
  status      TEXT NOT NULL CHECK (status IN ('established','ruled_out')),
  claim       TEXT NOT NULL,
  evidence    TEXT NOT NULL,             -- no claim without one
  obtained_by TEXT NOT NULL,             -- the route; what the receipt verified
  obstruction TEXT,                      -- required when status='ruled_out'
  recorded_at INTEGER NOT NULL           -- v11 adds supersedes
);

CREATE TABLE assumption (                -- ASSUMPTIONS.md is a rendering
  id            TEXT PRIMARY KEY,
  run_id        TEXT NOT NULL REFERENCES run(id),
  item_id       TEXT REFERENCES item(id),
  ambiguity     TEXT NOT NULL,
  choice        TEXT NOT NULL,
  rejected      TEXT NOT NULL,
  reversal_cost TEXT NOT NULL CHECK (reversal_cost IN ('cheap','moderate','expensive')),
  recorded_at   INTEGER NOT NULL
);

CREATE INDEX idx_item_run_id ON item(run_id);
CREATE INDEX idx_item_state ON item(state);
CREATE INDEX idx_item_dep_depends_on ON item_dep(depends_on);
CREATE INDEX idx_verify_cmd_item_id ON verify_cmd(item_id);
CREATE INDEX idx_attempt_item_id ON attempt(item_id);
CREATE INDEX idx_receipt_item_id ON receipt(item_id);
CREATE INDEX idx_finding_run_id ON finding(run_id);
CREATE INDEX idx_assumption_run_id ON assumption(run_id);
"""

# SCHEMA.md §3 event-type registry. The §3 table has 22 rows; three rows name
# a pair of types (claimed/reclaimed, started/ended, raised/cleared), so the
# registry holds 25 distinct strings and the two are now in step — the four
# types added to code ahead of the document (``loop.heartbeat``,
# ``scope.exceeded``, ``pricing.unknown_model``, ``verify.suspect``, each
# admitted under §3 rule 1) were written back into §3 on 2026-07-29. The event
# table's CHECK is generated from this tuple so the database and the writer
# cannot drift apart.
EVENT_TYPES: tuple[str, ...] = (
    "run.started",
    "run.ended",
    "interpret.completed",
    "plan.frozen",
    "item.state_changed",
    "item.claimed",
    "item.reclaimed",
    "attempt.started",
    "attempt.ended",
    "verify.ran",
    "receipt.written",
    "commit.made",
    "blocked.raised",
    "blocked.cleared",
    "finding.recorded",
    "assumption.recorded",
    "stall.detected",
    "ceiling.alert",
    "transport.retry",
    "audit.ran",
    "watcher.heartbeat",
    "loop.heartbeat",
    "scope.exceeded",
    "pricing.unknown_model",
    "verify.suspect",
    # v12. A run whose every remaining item waits on a blocked one has nothing
    # runnable and never will, unaided. The loop already detected this and
    # returned "blocked", but said so only to its caller: nothing reached the
    # run row, the event stream or the operator. Run r_f6dca96683df died that
    # way on 2026-08-01 and read as merely quiet for nine and a half hours.
    "run.exhausted",
    # v13. The one door in the freeze: a verify replaced because the run
    # proved its premise false, carrying the finding that proved it.
    "verify.amended",
    # v17. PLAN refused at freeze on every attempt, so no checklist froze and
    # the run never started. `plan.frozen` carries the attempt history of a
    # freeze that happened; this carries the one that did not. Without it the
    # terminal refusal existed only as a line on stderr, and a run that died
    # in its preamble left an event stream with no trace of PLAN at all.
    "plan.refused",
    # v21. One acceptance criterion executed at the point the run would
    # otherwise end. Not `verify.ran`: that type is per item and its readers
    # count it per item, while this is the run's own goal being checked and
    # carries no item at all. Registered rather than folded into `run.ended`'s
    # payload because an execution is an execution. SPEC.md §3's rule for
    # verifies is that every one of them, pass or fail, is recorded where it
    # can be read back, and an aggregate in the ending would lose which
    # criterion failed and what it printed.
    "acceptance.ran",
    # v22. SPEC.md §6's memory store (notes/memory-design.md §4.5). Fired when
    # this run's observation of a probe differs from the newest prior
    # observation of it recorded in this database — which may belong to an
    # earlier `run` row, since `state.db` is rooted in the target repository
    # and a second `plimsoll run` against the same directory shares it. Not
    # folded onto an existing type: the alternative (a key on `verify.ran` or
    # `run.started`, the way `plan.frozen` absorbed open-run growth) has no
    # host that is not already read as meaning something else, and
    # `docs/SCHEMA.md`'s §3 rule 1 — "every alerting condition has an event" —
    # makes this the one condition in the whole design that exists to be seen:
    # it is the 12:38Z moment fractal's belief went false, wearing this
    # project's own serial numbers. Payload is ``{probe, was, now}`` per the
    # design note; an unchanged value emits nothing, so the event is not
    # merely always-on. Flag only — no `finding` is auto-minted from this, per
    # the note's "flag, do not repair" recommendation (see the v22 migration
    # comment below for why that still holds now that `amend.py`'s door
    # exists).
    "memory.contradicted",
    # v23. `plan.consider_growth` makes a real, billed model call
    # (`Turn.send()`) every growth round, and until now the cost went nowhere:
    # `bounds.run_spend_usd` sums `attempt.cost_usd` only, so a growth turn's
    # spend was invisible to SPEC.md §5's own dollar ceiling. Not folded onto
    # `plan.frozen`, on the same ground `memory.contradicted` gave for
    # declining a host on an existing type: most of what this needs to record
    # is a call that did *not* grow the frontier (no `emit_growth` call,
    # `goal_reached`, a restated item, `grow_frontier` refusing the proposal),
    # and `plan.frozen` asserts a freeze happened, which none of those did.
    # Riding it there would mean emitting an event whose name is false on most
    # of the paths that spend money. Fired once per model call `consider_growth`
    # makes (never for the refusals that precede the call, which spend
    # nothing), carrying ``{round, cost_usd, model, grew, reason}``.
    # `bounds.run_spend_usd` sums this alongside `attempt.cost_usd`.
    "growth.turn",
    # v24. An acceptance criterion the run proved wrong, replaced. The
    # acceptance analogue of `verify.amended`, and append-only for the same
    # reason `finding.supersedes` is: the criteria live on `interpret.completed`
    # and that event is a statement about a moment, so a correction is a later
    # statement rather than an edit of an earlier one. Carries
    # `{criterion_id, supersedes, criterion, command, justified_by,
    # negative_control, negative_control_exit, replacement_exit,
    # after_run_ended}`. `interpret.recorded_acceptance` folds these over the
    # base list in seq order, so every reader of the criteria sees the
    # corrected ones and nothing has to remember to ask.
    "acceptance.amended",
    # v24. The run's criteria executed again, after one of them was corrected.
    # A separate type rather than a second `run.ended`, because the run ended
    # once and that is a fact: this says what the same criteria would decide
    # now, and `run.end_reason` is deliberately not moved by it. Carries the
    # `AcceptanceVerdict.summary()` shape plus `would_be` (the `end_reason`
    # this recheck would have earned) and `rechecked_at`.
    "acceptance.rechecked",
    # v24. One criterion executed at freeze, before any item has done work.
    # Not `acceptance.ran`, whose documented meaning is the execution at the
    # run's ending and whose readers count it as the verdict: this is the
    # baseline that execution is read against. On a `create` run almost
    # nothing exists yet, so a criterion that passes here asserts nothing
    # about the work, which is the acceptance-criteria analogue of SPEC.md §3
    # rule 3's negative control. Recorded, never a refusal: on an `adopt` or
    # `extend` run passing at freeze is the ordinary case.
    "acceptance.baseline",
    # v26. Which model produced which step. `attempt.model` is what the run
    # asked for and `attempt.model_served` is what answered, and both are per
    # *attempt*: an attempt is PREPARE, EXECUTE and COMMIT, and once those may
    # run on different tiers (`tiering.py`) "which model did this attempt use"
    # has three answers and the column can only hold the list of them. This is
    # the per-step fact underneath that list, so a reader comparing two runs
    # can see that one of them put COMMIT on haiku and where the difference in
    # the bill came from. Emitted once per step by `attempt.ItemAttempt.step_done`,
    # so every executor reports it, including one added later, which is the
    # part a per-executor emission would get wrong. Carries
    # `{step, model_requested, model_served, input_tokens, output_tokens,
    # cost_usd}`; `model_served` is NULL where the route reported none, never
    # backfilled from intent, on the same rule `attempt.model_served` follows.
    "step.model",
    # v27. A verify whose `python -m NAME` resolves to a file inside the run
    # root. `-m` puts the working directory first on `sys.path`, so the tree
    # the run is building silently outranks the interpreter's own packages:
    # all 24 verifies of `r_82a8ccd47e77` ran `pytest.py` written by the run
    # itself. Detection only, never a refusal: a project's own test runner at
    # its root is a normal thing to have and an item's tests are agent-authored
    # in any case. Not `verify.suspect`, which means "every attempt failed the
    # same way, so look at the verify": this fires on the passing run, which is
    # exactly the one nobody looks at. Carries `authored_by`, the sha of this
    # run's commit that introduced the file, `"uncommitted"` for one no commit
    # has taken, or null when the file predates the run.
    "verify.shadowed",
    # v30. One memo row inserted (`plimsoll memo`, the only write surface).
    # Closes the open question record_memo's docstring carried from v22:
    # every other durable write emits an event, and a memo was invisible to
    # the stream a watcher audits (review feedback, 2026-08-08, item 7).
    # Carries `{scope, kind, key}`: the identity, not the body. The stream
    # says a durable belief was recorded and which one; the row holds the
    # words. `stall`'s definition of a result deliberately stays
    # `finding.recorded` alone, because a memo records a decision, not
    # progress toward the goal.
    "memo.recorded",
    # v31. A delegate step that is still running and has stopped showing
    # progress: no stream event for `supervise.SILENCE_ALERT_S` with no tool
    # call in flight, or one tool call in flight for
    # `supervise.TOOL_CALL_ALERT_S`. An alert and nothing more: the step is
    # left running. SCHEMA.md §3 rule 1 is why it is a type ("every alerting
    # condition has an event"), and the watcher turns it into ``QUIET``. Run
    # r_21c46b3f3730's PREPARE sat fifteen minutes inside one foreground
    # command and the stream said nothing, because between two step
    # boundaries the stream had nothing it could say. Carries `{step, signal,
    # quiet_s, threshold_s, tool, tool_input, tool_running_s, stream_events}`.
    "step.quiet",
    # v31. The harness ended a step from outside (`supervise.Stop`): no
    # progress for `supervise.NO_PROGRESS_STOP_S`, or the wall-clock backstop.
    # Not folded onto `step.model`, which every step emits and which says who
    # answered: this says a step did not get to. The same run ticked two
    # items on steps killed at the hour, and the only trace was a `step.model`
    # with no model in it. Carries `{step, kind, reason, quiet_s, elapsed_s,
    # tool, usage_partial, input_tokens, output_tokens, reaped}`.
    "step.stopped",
)

_EVENT_TYPE_SQL = ", ".join(f"'{t}'" for t in EVENT_TYPES)

# SCHEMA.md §1's closed list, and the CHECK on `run.end_reason` below is
# generated from it so the tuple and the constraint cannot drift.
#
# `goal_unverified` is v21's addition (2026-08-03). Before it the CHECK held
# two values and a run that ended without verifying anything still recorded
# `goal_verified`, with the honest reason riding in the `run.ended` payload:
# an open run whose frontier stopped growing had executed no acceptance
# criterion at all, and said "verified" on the row every reader trusts. The
# third value is what lets `lifecycle.run_loop` say which of the two it got.
# It is not a third *kind* of ending (the run is over either way), it is the
# verdict on the goal, which is exactly what this column has always been.
END_REASONS: tuple[str, ...] = (
    "goal_verified",
    "goal_unverified",
    "operator_stopped",
)

_END_REASON_SQL = ",".join(f"'{r}'" for r in END_REASONS)

# SCHEMA.md §3 defines the envelope, not DDL; the table shape mirrors the
# envelope fields. PRIMARY KEY (run_id, seq) is the §3 invariant that seq is
# unique and monotonic per run.
_DDL_V2 = f"""
CREATE TABLE event (
  run_id  TEXT NOT NULL REFERENCES run(id),
  seq     INTEGER NOT NULL,               -- monotonic per run, gap-free
  ts      TEXT NOT NULL,                  -- ISO8601 UTC, millisecond precision
  type    TEXT NOT NULL CHECK (type IN ({_EVENT_TYPE_SQL})),
  item_id TEXT,
  data    TEXT NOT NULL DEFAULT '{{}}',   -- JSON object
  PRIMARY KEY (run_id, seq)
);
"""

# SCHEMA.md §1 freeze invariant, verbatim: "on a **closed** run, `frozen=1`
# after PLAN and no row may be inserted, deleted, or have
# `statement`/`ordinal`/`verify` changed thereafter. On an **open** run the
# goal is frozen and rows may be added." Enforced here as triggers (precedent:
# the running⇒claim invariant is a table CHECK) so the database itself rejects
# the write — the model cannot un-freeze by being persuasive. Setting frozen
# 0→1 and state-machine updates (state, claim, heartbeat, failures) stay
# allowed: the triggers name only the guarded columns and operations.
_DDL_V3 = """
CREATE TRIGGER trg_item_frozen_no_update
BEFORE UPDATE OF statement, ordinal ON item
WHEN OLD.frozen = 1
BEGIN
  SELECT RAISE(ABORT, 'checklist frozen: statement/ordinal are immutable');
END;

CREATE TRIGGER trg_item_frozen_no_delete
BEFORE DELETE ON item
WHEN OLD.frozen = 1
BEGIN
  SELECT RAISE(ABORT, 'checklist frozen: items cannot be deleted');
END;

CREATE TRIGGER trg_item_frozen_no_insert_closed
BEFORE INSERT ON item
WHEN (SELECT mode FROM run WHERE id = NEW.run_id) = 'closed'
 AND EXISTS (SELECT 1 FROM item WHERE run_id = NEW.run_id AND frozen = 1)
BEGIN
  SELECT RAISE(ABORT, 'checklist frozen: closed runs take no new items');
END;

CREATE TRIGGER trg_verify_cmd_frozen_no_insert
BEFORE INSERT ON verify_cmd
WHEN EXISTS (SELECT 1 FROM item WHERE id = NEW.item_id AND frozen = 1)
BEGIN
  SELECT RAISE(ABORT, 'checklist frozen: verify is immutable');
END;

CREATE TRIGGER trg_verify_cmd_frozen_no_update
BEFORE UPDATE ON verify_cmd
WHEN EXISTS (SELECT 1 FROM item WHERE id = OLD.item_id AND frozen = 1)
BEGIN
  SELECT RAISE(ABORT, 'checklist frozen: verify is immutable');
END;

CREATE TRIGGER trg_verify_cmd_frozen_no_delete
BEFORE DELETE ON verify_cmd
WHEN EXISTS (SELECT 1 FROM item WHERE id = OLD.item_id AND frozen = 1)
BEGIN
  SELECT RAISE(ABORT, 'checklist frozen: verify is immutable');
END;

CREATE TRIGGER trg_item_dep_frozen_no_insert
BEFORE INSERT ON item_dep
WHEN EXISTS (SELECT 1 FROM item WHERE id = NEW.item_id AND frozen = 1)
BEGIN
  SELECT RAISE(ABORT, 'checklist frozen: dependencies are immutable');
END;

CREATE TRIGGER trg_item_dep_frozen_no_update
BEFORE UPDATE ON item_dep
WHEN EXISTS (SELECT 1 FROM item WHERE id = OLD.item_id AND frozen = 1)
BEGIN
  SELECT RAISE(ABORT, 'checklist frozen: dependencies are immutable');
END;

CREATE TRIGGER trg_item_dep_frozen_no_delete
BEFORE DELETE ON item_dep
WHEN EXISTS (SELECT 1 FROM item WHERE id = OLD.item_id AND frozen = 1)
BEGIN
  SELECT RAISE(ABORT, 'checklist frozen: dependencies are immutable');
END;
"""

# SCHEMA.md §1 marks attempt "append-only" and SPEC.md §3 says why: "an item
# whose failure field was overwritten twice tells you nothing." Same pattern
# as the v3 freeze triggers — the database rejects the write, so history
# cannot be rewritten by a persuasive caller. An open row (ended_at NULL) may
# still be updated: that is how an attempt is completed, exactly once.
_DDL_V4 = """
CREATE TRIGGER trg_attempt_no_delete
BEFORE DELETE ON attempt
BEGIN
  SELECT RAISE(ABORT, 'attempts are append-only: rows are never deleted');
END;

CREATE TRIGGER trg_attempt_no_update_ended
BEFORE UPDATE ON attempt
WHEN OLD.ended_at IS NOT NULL
BEGIN
  SELECT RAISE(ABORT, 'attempts are append-only: a completed attempt is immutable');
END;
"""

# Schema v5 admits ``loop.heartbeat`` (core-plan #16b). The type CHECK is
# baked into the event table, so an existing database needs the table rebuilt
# against the current registry; a fresh database already got the full registry
# at its v2 step and this copy is a no-op. Same _EVENT_TYPE_SQL as v2, so the
# two cannot drift.
_DDL_V5 = f"""
CREATE TABLE event_new (
  run_id  TEXT NOT NULL REFERENCES run(id),
  seq     INTEGER NOT NULL,               -- monotonic per run, gap-free
  ts      TEXT NOT NULL,                  -- ISO8601 UTC, millisecond precision
  type    TEXT NOT NULL CHECK (type IN ({_EVENT_TYPE_SQL})),
  item_id TEXT,
  data    TEXT NOT NULL DEFAULT '{{}}',   -- JSON object
  PRIMARY KEY (run_id, seq)
);
INSERT INTO event_new SELECT run_id, seq, ts, type, item_id, data FROM event;
DROP TABLE event;
ALTER TABLE event_new RENAME TO event;
"""

# Schema v6 (core-plan-1b 1b-4): per-item declared scope as optional glob
# patterns, a side table mirroring ``item_dep`` — never a column on the frozen
# ``item`` table — with the same freeze triggers, so scope is immutable with
# the rest of the checklist. The event table is rebuilt against the current
# registry (v5's pattern) so the CHECK admits ``scope.exceeded``; on a fresh
# database the v2 copy already has it and the rebuild is a no-op.
_DDL_V6 = f"""
CREATE TABLE item_scope (
  item_id TEXT NOT NULL REFERENCES item(id),
  pattern TEXT NOT NULL,
  PRIMARY KEY (item_id, pattern)
);
CREATE INDEX idx_item_scope_item_id ON item_scope(item_id);

CREATE TRIGGER trg_item_scope_frozen_no_insert
BEFORE INSERT ON item_scope
WHEN EXISTS (SELECT 1 FROM item WHERE id = NEW.item_id AND frozen = 1)
BEGIN
  SELECT RAISE(ABORT, 'checklist frozen: scope is immutable');
END;

CREATE TRIGGER trg_item_scope_frozen_no_update
BEFORE UPDATE ON item_scope
WHEN EXISTS (SELECT 1 FROM item WHERE id = OLD.item_id AND frozen = 1)
BEGIN
  SELECT RAISE(ABORT, 'checklist frozen: scope is immutable');
END;

CREATE TRIGGER trg_item_scope_frozen_no_delete
BEFORE DELETE ON item_scope
WHEN EXISTS (SELECT 1 FROM item WHERE id = OLD.item_id AND frozen = 1)
BEGIN
  SELECT RAISE(ABORT, 'checklist frozen: scope is immutable');
END;

CREATE TABLE event_new (
  run_id  TEXT NOT NULL REFERENCES run(id),
  seq     INTEGER NOT NULL,               -- monotonic per run, gap-free
  ts      TEXT NOT NULL,                  -- ISO8601 UTC, millisecond precision
  type    TEXT NOT NULL CHECK (type IN ({_EVENT_TYPE_SQL})),
  item_id TEXT,
  data    TEXT NOT NULL DEFAULT '{{}}',   -- JSON object
  PRIMARY KEY (run_id, seq)
);
INSERT INTO event_new SELECT run_id, seq, ts, type, item_id, data FROM event;
DROP TABLE event;
ALTER TABLE event_new RENAME TO event;
"""

# Schema v7 (core-plan-1b 1b-5): a run's numbers are not comparable across
# executors, so the run row says which one owned the tool loop. ADD COLUMN
# with a default keeps existing rows valid, and the default is truthful:
# every pre-v7 run went through the harness-owned loop.
_DDL_V7 = """
ALTER TABLE run ADD COLUMN executor TEXT NOT NULL DEFAULT 'loop'
  CHECK (executor IN ('loop', 'delegate'));
"""

# Schema v8 (core-plan-1b 1b-15): the registry admits ``pricing.unknown_model``,
# and the type CHECK is baked into the event table — so an existing database
# needs the rebuild (v5's pattern) or its first price-gap event dies on the
# CHECK. On a fresh database the v2 copy already has it and this is a no-op.
_DDL_V8 = f"""
CREATE TABLE event_new (
  run_id  TEXT NOT NULL REFERENCES run(id),
  seq     INTEGER NOT NULL,               -- monotonic per run, gap-free
  ts      TEXT NOT NULL,                  -- ISO8601 UTC, millisecond precision
  type    TEXT NOT NULL CHECK (type IN ({_EVENT_TYPE_SQL})),
  item_id TEXT,
  data    TEXT NOT NULL DEFAULT '{{}}',   -- JSON object
  PRIMARY KEY (run_id, seq)
);
INSERT INTO event_new SELECT run_id, seq, ts, type, item_id, data FROM event;
DROP TABLE event;
ALTER TABLE event_new RENAME TO event;
"""

_DDL_V9 = _DDL_V8  # same rebuild: the CHECK is interpolated from EVENT_TYPES

# Schema v10: `attempt.model` recorded what was *asked for*, never what
# answered. The row is written at attempt start from the configured value,
# before any call happens, so on the delegate path it held the CLI alias
# ('opus') and nothing anywhere recorded the id that actually served. A model
# silently resolving to something else would leave no trace, and the column
# exists precisely so runs are comparable.
#
# So the two are now separate facts rather than one field doing both jobs
# badly: `model` stays intent, `model_served` is observation. NULL where the
# backend reports nothing, never backfilled from intent, because a guess that
# agrees with the request is exactly the failure this splits apart.
_DDL_V10 = """
ALTER TABLE attempt ADD COLUMN model_served TEXT;
"""

# v11: findings can correct findings.
#
# The store is append-only and should stay that way — a claim that turned out
# to be wrong is a fact about the run, not an embarrassment to delete. What it
# lacked was any relation between the wrong claim and the right one, so both
# rendered as current and a reader had no way to tell which was live. The spec
# audit of 2026-07-30 finished with three corrected divergence blocks still
# sitting in FINDINGS.md beside their replacements.
#
# NULL is the overwhelming common case (a finding usually corrects nothing),
# so this is an ADD COLUMN, and the uniqueness that matters — at most one heir
# per finding — is enforced in `findings.record_finding`, where the refusal
# can say which id to supersede instead.
_DDL_V11 = """
ALTER TABLE finding ADD COLUMN supersedes TEXT REFERENCES finding(id);
"""

# Schema v12: the registry admits ``run.exhausted``, so the event table needs
# v5's rebuild for the CHECK to accept it. Same shape as v8 and v9.
_DDL_V12 = _DDL_V8

# Schema v13: a wrong verify gets a correction path, and the database enforces
# the shape of it.
#
# The freeze exists so "22 of 24 complete" means something: an agent that can
# reword its own tests can always finish. But the freeze covered the tests as
# well as the tasks, so a verify that was simply *wrong* could not be fixed by
# anything. Two runs died on that. A closed run in July asserted a hand-counted
# constant of 33 against a true value of 29 and blocked with the code correct
# and the test wrong. Run r_f6dca96683df on 2026-08-01 wrote a verify that
# counted agent names from the wrong directory level, recorded a finding
# proving the premise false, and then walked into it anyway, because knowing a
# rule is wrong and being allowed to change it are different things.
#
# So: an amendment is an INSERT of a new row, never an UPDATE, which keeps the
# append-only discipline and means the superseded verify and every receipt
# already earned against it survive untouched. `supersedes` names the row it
# replaces and `justified_by` names the finding that earned the right. The
# insert trigger is rebuilt to admit exactly one exception to the freeze: a row
# carrying BOTH links. Everything else about verify_cmd stays as immutable as
# it was, and the database refuses an unjustified amendment even if the Python
# above it is wrong or bypassed.
#
# The database cannot check that the finding is established, belongs to this
# run, or actually names this verify. That half is `amend.amend_verify`. The
# split is deliberate: the structural rule belongs where it cannot be argued
# with, the evidential rule belongs where it can produce a legible refusal.
_DDL_V13 = f"""
ALTER TABLE verify_cmd ADD COLUMN supersedes TEXT REFERENCES verify_cmd(id);
ALTER TABLE verify_cmd ADD COLUMN justified_by TEXT REFERENCES finding(id);

DROP TRIGGER trg_verify_cmd_frozen_no_insert;
CREATE TRIGGER trg_verify_cmd_frozen_no_insert
BEFORE INSERT ON verify_cmd
WHEN EXISTS (SELECT 1 FROM item WHERE id = NEW.item_id AND frozen = 1)
 AND (NEW.supersedes IS NULL OR NEW.justified_by IS NULL)
BEGIN
  SELECT RAISE(ABORT, 'frozen: a new verify must supersede one and cite a finding');
END;

CREATE TABLE event_new (
  run_id  TEXT NOT NULL REFERENCES run(id),
  seq     INTEGER NOT NULL,
  ts      TEXT NOT NULL,
  type    TEXT NOT NULL CHECK (type IN ({_EVENT_TYPE_SQL})),
  item_id TEXT,
  data    TEXT NOT NULL DEFAULT '{{}}',
  PRIMARY KEY (run_id, seq)
);
INSERT INTO event_new SELECT run_id, seq, ts, type, item_id, data FROM event;
DROP TABLE event;
ALTER TABLE event_new RENAME TO event;
"""

# Schema v14: an item may declare itself safe to run beside its siblings.
#
# Opt-in and defaulted off, so every run authored before this exists stays
# serial. `isolation.is_parallel` additionally requires kind='inquiry': a
# build item's purpose is to change the shared tree, and one confined to a
# scratch directory has not built anything. The column is the declaration;
# the isolation module is what makes it true.
_DDL_V14 = """
ALTER TABLE item ADD COLUMN parallel INTEGER NOT NULL DEFAULT 0;
"""

# Schema v15: a failed verify says why.
#
# `receipt` recorded `output_sha256` and never the output. That is enough to
# prove two runs of a command produced identical text, and useless for the one
# question an operator actually asks, which is what the failure said. Item
# i_d425db3b8fee of run r_b2c588921361 failed its verify four times on
# 2026-08-01 across three versions of the command; two hours of diagnosis
# produced two confident wrong answers and no error message, because there was
# no error message to read. For a project whose argument is that evidence must
# be recorded rather than asserted, recording a fingerprint of the evidence and
# discarding the evidence is the wrong half.
#
# A bounded tail rather than the whole stream: a full pytest run is megabytes,
# and the informative part of a failure is the end. `output_sha256` stays and
# still covers the *complete* output, so the hash remains the integrity claim
# and the tail is only for reading. `output_truncated` says which one you have,
# because a tail that silently looks like a whole output is the same class of
# lie as a fabricated denominator.
_DDL_V15 = """
ALTER TABLE receipt ADD COLUMN output_tail TEXT;
ALTER TABLE receipt ADD COLUMN output_truncated INTEGER NOT NULL DEFAULT 0;
"""

# Schema v16: a dependency may say why it is one.
#
# PLAN of run r_8d33e3b4185c was given five unrelated defects in five modules,
# produced six items, and chained them into a straight line: #1 on #0, #2 on
# #1, #3 on #2, #4 on #3. Its own declared scopes said the four edges were
# fiction (five disjoint sets of files, intersecting only in `tests/`, which
# every item declared). Item #0 blocked twenty-one minutes in, five items that
# could all have run sat `pending` behind it, the queue had nothing runnable,
# the run exhausted, and the machine did nothing for nine hours.
#
# `plan.validate_dependency_justification` refuses that shape at freeze, where
# refusal is cheap because no work has happened yet. This column is its escape
# hatch: genuine dependencies between items with disjoint files exist (A writes
# a document B reads; A adds a flag B's test invokes without B editing the file
# that defines it), and an edge that would otherwise be refused is allowed if
# PLAN states why. Deliberately weak enforcement, since a model will write a
# plausible sentence if asked for one; the mechanical rule catches the
# pathological chain for free and the reason turns the rest into something a
# reading operator can audit.
#
# NULL is the overwhelming common case, so this is an ADD COLUMN. The v3 freeze
# triggers need no change: `trg_item_dep_frozen_no_insert/update/delete` fire on
# the table and name no columns, so the new one is already immutable once the
# item is frozen. Unlike v13's verify amendment there is no door to open here, a
# reason is written with its row while the item is still frozen=0.
_DDL_V16 = """
ALTER TABLE item_dep ADD COLUMN reason TEXT;
"""

# Schema v17: the registry admits ``plan.refused``, so the event table needs
# v5's rebuild for the CHECK to accept it. Same shape as v8, v9 and v12, and
# the same no-op on a fresh database, whose v2 copy already interpolates the
# current registry.
#
# The freeze triggers are unaffected, and deliberately so rather than by luck:
# every one of them (`trg_item_*`, `trg_item_dep_*`, `trg_item_scope_*`,
# `trg_verify_cmd_*`, `trg_attempt_*`) fires on a checklist table, none fires
# on `event`, and no trigger or foreign key anywhere references `event`. So
# dropping and renaming it moves no rows through a trigger and leaves the
# freeze exactly as immutable as it was. v13 had to rebuild a trigger because
# it changed what `verify_cmd` would accept; this changes only what `type`
# strings the event stream will admit, which is not a fact about the freeze.
# The event this admits is emitted before any item row exists in any case.
_DDL_V17 = _DDL_V8

# Schema v18: DEVLOG.md becomes a rendering, like FINDINGS.md and ASSUMPTIONS.md.
#
# It was the last operator document that was a *store*: every item read the
# file, appended its entry and rewrote it, so the file was the record and there
# was nothing behind it. Four recorded problems came out of that one fact. It is
# the dominant merge-conflict source for any future parallelism (36 of 39
# colliding pairs in `scripts/commutability.py`'s measurement were one shared
# ledger). A parallel item's entry is written at the run root, outside
# `parts/<item_id>/`, so it is committed by a later item or reverted by a retry
# (`LATER.md`, the part-directory escape section). Creation of the file raced
# and lost entries until an `fcntl.flock` was added on 2026-08-02. And the
# COMMIT gate `audit.devlog_mentions` grepped a file that a `git reset --hard`
# or a `git clean -fd` can revert underneath it, failing an item for work it did
# and recorded correctly.
#
# `SCHEMA.md:177-179` already states the answer for this shape: "Findings need
# nothing at all: they already go through SQLite, and `FINDINGS.md` is
# regenerated whole from the table on every insert." So the table is the record
# and the file is a rendering of it, and the gate asks the table.
#
# `UNIQUE (run_id, item_id)`: one entry per item per run, which is what the file
# has always held, since the loop writes one entry at the one COMMIT that
# completes an item. It is also what makes the write idempotent under a retry.
# An item that reaches COMMIT twice (its first pass refused a human-authored
# file, say) updates its row rather than rendering the same block twice, and the
# id derives from the item rather than from a row count, so two workers cannot
# mint the same id for different entries or two ids for the same entry.
#
# A pure `CREATE TABLE`, with no event-table rebuild: this adds no event type.
# `commit.made` already carries the fact that the item committed, and the row
# itself is the durable record the file was standing in for. The freeze triggers
# are unaffected and, as in v17, by construction rather than by luck: every one
# of them fires on a checklist table (`item`, `item_dep`, `item_scope`,
# `verify_cmd`, `attempt`), none on `devlog`, and a foreign key into the frozen
# `item` table is a read of it, not a write to it. So an entry is recorded
# against an item that is necessarily frozen by then, exactly as `finding` and
# `assumption` rows already are.
_DDL_V18 = """
CREATE TABLE devlog (                    -- DEVLOG.md is a rendering
  id          TEXT PRIMARY KEY,          -- d_<12 hex>
  run_id      TEXT NOT NULL REFERENCES run(id),
  item_id     TEXT NOT NULL REFERENCES item(id),
  statement   TEXT NOT NULL,             -- the item's, verbatim: the entry's heading
  summary     TEXT NOT NULL,             -- what COMMIT said happened
  recorded_at INTEGER NOT NULL,          -- the run's frozen `now`; the entry's date
  UNIQUE (run_id, item_id)
);

CREATE INDEX idx_devlog_item_id ON devlog(item_id);
"""

# Schema v19: a checklist may declare a per-run document assembled from parts.
#
# PARALLEL-BUILD.md stage 4. v18 did the harness's own documents; this does the
# ones a checklist invents. Measured over six runs by `scripts/commutability.py`:
# 10 of 173 pairs of build items collide in code and 62 of 173 once shared
# documents are counted, and on the fixrun 36 of the 39 colliding pairs were one
# file, `DIVERGENCES.md`, which the checklist had told every item to append a row
# to. Three independent runs show the same shape on three different documents
# (`COVERAGE.md`, `RULED_OUT.md`, `COMPARISON.md`), so it is a property of the
# instruction "every item appends to one file" rather than of one checklist.
#
# The answer is v18's, generalised from a fixed table to a declared document:
# each contributing item writes only its own fragment, at
# `parts/<item_id>/<document>`, and the harness renders the whole document from
# the fragments at the landing barrier. Two items that never edit the same file
# cannot collide, so the class disappears rather than being reconciled.
#
# A side table keyed by item, never a column on `item` and never a run-level
# table, for the reason `item_scope` is one (SCHEMA.md §1): the declaration is
# per item, it is part of the frozen checklist, and it carries the same three
# freeze triggers so it is immutable with the rest of it. Keying by item also
# means the contributing set needs no second statement anywhere (declaring is
# contributing), and the assembly order is `item.ordinal`, which is already the
# order the checklist and the landing barrier run in.
#
# No event-table rebuild: this adds no event type. A document is assembled at
# the same point in `loop._land_phase` that records the DEVLOG entry, inside the
# item's own commit, and `commit.made` already carries that.
_DDL_V19 = """
CREATE TABLE item_assembly (
  item_id  TEXT NOT NULL REFERENCES item(id),
  document TEXT NOT NULL,                -- run-root-relative POSIX path
  PRIMARY KEY (item_id, document)
);
CREATE INDEX idx_item_assembly_item_id ON item_assembly(item_id);

CREATE TRIGGER trg_item_assembly_frozen_no_insert
BEFORE INSERT ON item_assembly
WHEN EXISTS (SELECT 1 FROM item WHERE id = NEW.item_id AND frozen = 1)
BEGIN
  SELECT RAISE(ABORT, 'checklist frozen: assembly is immutable');
END;

CREATE TRIGGER trg_item_assembly_frozen_no_update
BEFORE UPDATE ON item_assembly
WHEN EXISTS (SELECT 1 FROM item WHERE id = OLD.item_id AND frozen = 1)
BEGIN
  SELECT RAISE(ABORT, 'checklist frozen: assembly is immutable');
END;

CREATE TRIGGER trg_item_assembly_frozen_no_delete
BEFORE DELETE ON item_assembly
WHEN EXISTS (SELECT 1 FROM item WHERE id = OLD.item_id AND frozen = 1)
BEGIN
  SELECT RAISE(ABORT, 'checklist frozen: assembly is immutable');
END;
"""

# Schema v20: the run records which shell its verifies parse and execute under.
#
# Run r_d8fd827fa511 froze 20 verify commands, 7 of which used bash process
# substitution (`diff <($PY -m filters.wc < f) <(/usr/bin/wc < f)`, the natural
# way to write the differential check the task asked for), spanning seven items.
# `/bin/sh` on that box is dash, which cannot parse it, and both arms of
# `verify._run_shell` reached `/bin/sh`: the sandbox arm ended `exec sh -c`, the
# degraded arm was `subprocess.run(shell=True)`. Every receipt carried
# `sh: 1: Syntax error: "(" unexpected`. Three items parked; their modules were
# correct and their 33 tests passed under bash, so three good model sessions
# were discarded over a shell dialect PLAN had never been told about.
#
# The column is what makes the fix hold together, because the fix is one binary
# named in three places: `cli.cmd_run` resolves it once (bash if present, else
# `/bin/sh`), states it to PLAN in the prompt, and freeze parses every verify
# and every negative control with `<shell> -n`; `verify.run_verify` then reads
# this column back and executes under exactly that. Check with one shell and
# execute with another and the bug is rebuilt with extra steps, so the answer
# has to be recorded rather than probed twice.
#
# Nullable ADD COLUMN, no default. NULL means a row written before this column
# existed, and `verify.shell_for_run` reads it back as `/bin/sh`, not a guess
# but the truth about those runs, since `/bin/sh` is what they executed under.
# An ADD COLUMN is also the migration shape `open_db`'s note says survives a
# live loop: the loop names its columns explicitly, so old code against the new
# schema is unaffected. No event-table rebuild, because this adds no event type;
# the freeze triggers are untouched, because none of them fires on `run`.
_DDL_V20 = """
ALTER TABLE run ADD COLUMN verify_shell TEXT;
"""

# Schema v21: a run can end saying its goal was not verified, and the criteria
# that decide it leave a record when they execute.
#
# Two halves of one change. The registry admits ``acceptance.ran``, which needs
# v5's event rebuild exactly as v8, v9, v12 and v17 did. And ``run.end_reason``
# admits a third value, which needs the table rebuilt, because SQLite cannot
# alter a CHECK.
#
# The rebuild is the only one of these that touches a table the freeze triggers
# read. Every earlier rebuild could say "no trigger fires on this table"; that
# is still true here (nothing fires on `run`), but `trg_item_frozen_no_insert_closed`
# fires on `item` and *reads* `run` in its WHEN clause, so dropping `run` leaves
# a trigger pointing at a table that momentarily does not exist and the rename
# then tries to reparse it. ``PRAGMA legacy_alter_table = ON`` is what stops the
# rename rewriting trigger and view bodies; the trigger's text is left exactly
# as v1 wrote it, and it resolves against the rebuilt table because the rebuilt
# table has the same name and the same `mode` column. Restored to OFF at the
# end, so nothing after this migration inherits the legacy rename semantics.
#
# ``PRAGMA foreign_keys = OFF`` for the same span, per SQLite's own procedure
# for this kind of change: five tables carry a foreign key into `run`, and with
# enforcement on, ``DROP TABLE run`` is an implicit delete of every parent row
# and fails. The pragma is a no-op inside a transaction, which is why it is at
# the top of the script rather than in Python: ``executescript`` commits any
# open transaction before it runs. If it ever failed to take effect, the DROP
# raises and the migration stops; there is no path where it half-applies.
#
# ``open_db`` already refuses any migration while another process is running the
# loop, which is what makes a rebuild safe to ship at all (its docstring says
# why an ADD COLUMN would not need that and a rebuild does).
_DDL_V21 = (
    _DDL_V8
    + f"""
PRAGMA foreign_keys = OFF;
PRAGMA legacy_alter_table = ON;
CREATE TABLE run_new (
  id            TEXT PRIMARY KEY,        -- r_<12 hex>
  prompt        TEXT NOT NULL,           -- verbatim, never edited
  mode          TEXT NOT NULL CHECK (mode IN ('closed','open')),
  goal          TEXT NOT NULL,           -- frozen at INTERPRET; immutable
  disposition   TEXT NOT NULL CHECK (disposition IN ('create','adopt','extend')),
  preset        TEXT NOT NULL DEFAULT 'full',
  backend       TEXT NOT NULL,           -- llm-backends id
  model         TEXT NOT NULL,
  ceiling_unit  TEXT CHECK (ceiling_unit IN ('usd','hours','iterations')),
  ceiling_value REAL,                    -- alerts at each multiple; never stops
  started_at    INTEGER NOT NULL,
  ended_at      INTEGER,
  end_reason    TEXT CHECK (end_reason IN ({_END_REASON_SQL})),
  executor      TEXT NOT NULL DEFAULT 'loop'
                CHECK (executor IN ('loop','delegate')),
  verify_shell  TEXT
);
INSERT INTO run_new
  SELECT id, prompt, mode, goal, disposition, preset, backend, model,
         ceiling_unit, ceiling_value, started_at, ended_at, end_reason,
         executor, verify_shell
  FROM run;
DROP TABLE run;
ALTER TABLE run_new RENAME TO run;
PRAGMA legacy_alter_table = OFF;
PRAGMA foreign_keys = ON;
"""
)

# Schema v22: SPEC.md §6's memory store, notes/memory-design.md's design,
# staged per DESIGN-DEBT.md's "the probe pass before retrieval" recommendation
# — this migration is the probe pass's tables; payload/retrieval wiring is
# code, not schema, and lands in `plimsoll/payload.py` and `plimsoll/memory.py`.
#
# Three tables, and the durable/volatile split is enforced by construction
# rather than by validation (§4.2, "make the wrong thing unrepresentable
# rather than detected" — the same move `finding.evidence NOT NULL` and
# `emit_spec`'s `required: ["fact", "probe"]` already make, and the reason
# fractal's failure is unrepresentable here): `probe` carries `command` and no
# `body`; `memo` carries `body` and no `command`. A statement needing both —
# "docker is absent, so do not try to install it", the $77 fractal spent —
# cannot be stored as one row; it has to be split into a probe and a memo, and
# the volatile half then falls under the re-probe rule automatically.
#
# `probe` is the durable object (§4.1's ownership inversion): the *command* is
# what stays true, because a command that re-derives a fact keeps working when
# the fact changes. `observation` is a dated reading of one, append-only —
# valid for the run that took it and never promoted to a belief about now.
# This is the third instance of that inversion in the tree, not the first:
# `capacity.Capacity.pinned` (memory/CPU, `run.started`) and
# `interpret.run_acceptance` (the goal's own criteria, `acceptance.ran`) both
# already ship "the probe travels with the value, and the value is not read as
# an input" — see notes/memory-design.md's 2026-08-04 amendment to its own §2.
#
# `memo` carries `evidence TEXT NOT NULL` and `obtained_by TEXT NOT NULL`,
# which the design note's original §4.1 DDL did not have. Operator decision
# (notes/memory-design.md §9.3): a step that can append free text to a memory
# it will later be handed can talk itself into a false belief and then cite
# it, so a memo needs the same route to its evidence `finding` already has.
# `memo` is written through `plimsoll memo` only (`plimsoll/cli.py`), mirroring
# `finding`'s delegate-path-only reachability (`plimsoll/step_tools.py` grows
# no write tool in this version) — the same asymmetry `finding` already has,
# recorded rather than closed.
#
# Neither table is a checklist table, so this follows `devlog`'s freeze
# argument (v18) rather than `item_assembly`'s (v19), and the argument is
# structural rather than empirical, the same way v17 and v18 both had to make
# it: every freeze trigger fires on `item`, `item_dep`, `item_scope`,
# `verify_cmd` or `attempt` and none of them names `probe`, `observation` or
# `memo`. A foreign key from `observation`/`memo` into `run` or `item` is a
# read of a row that is either frozen already or, for `memo.item_id`,
# optionally absent — never a write that could unfreeze anything. So no freeze
# trigger is added for these three tables, by the same construction v18 and
# v17 argue from, not by omission. (`item_assembly` needed its own three
# triggers because it *is* part of the frozen checklist, declared by PLAN;
# none of these three tables are.)
#
# The registry admits ``memory.contradicted``, so the event table needs v5's
# rebuild for the CHECK to accept it (same shape as v8, v9, v12, v17 and v21):
# the three tables above need no such rebuild themselves — a pure
# ``CREATE TABLE``, v18's pattern — but the event type their existence makes
# possible does, because SQLite cannot ALTER a CHECK. Reused as ``_DDL_V8``
# below for the same reason v12/v17 reused it: ``_EVENT_TYPE_SQL`` is
# interpolated from the current ``EVENT_TYPES`` tuple at module load, which by
# then already carries ``memory.contradicted``.
#
# Two things this migration deliberately does not do, both operator decisions
# recorded in notes/memory-design.md's 2026-08-04 amendments rather than
# silently declined: no `finding` is auto-minted when `memory.contradicted`
# fires (§4.5's "flag, do not repair" still holds — `amend.py`'s door exists
# now, but a contradicted probe still is not a finding, and which of a run's
# `assumption`/`memo` rows cited the contradicted probe is not tracked, so
# there is nothing here yet to *point* an automatic repair at even if one were
# wanted); and no TTL column exists anywhere in this schema (§4.4, declined
# explicitly — "a TTL is a bet on how fast the world changes", and fractal's
# world changed in eleven hours against an implicit bet of "never").
_DDL_V22 = (
    """
CREATE TABLE probe (                    -- volatile: the re-derivation
  id       TEXT PRIMARY KEY,
  scope    TEXT NOT NULL CHECK (scope IN ('global','project','run')),
  name     TEXT NOT NULL,
  command  TEXT NOT NULL,               -- re-derives the fact
  UNIQUE (scope, name)
);

CREATE TABLE observation (              -- append-only, one per probe per run
  id          TEXT PRIMARY KEY,
  probe_id    TEXT NOT NULL REFERENCES probe(id),
  run_id      TEXT NOT NULL REFERENCES run(id),
  value       TEXT,                     -- NULL = absent, which is a fact
  exit_code   INTEGER NOT NULL,
  observed_at INTEGER NOT NULL
);
CREATE INDEX idx_observation_probe_id ON observation(probe_id);
CREATE INDEX idx_observation_run_id ON observation(run_id);

CREATE TABLE memo (                     -- durable: decisions, conventions
  id          TEXT PRIMARY KEY,
  scope       TEXT NOT NULL CHECK (scope IN ('global','project','run')),
  kind        TEXT NOT NULL CHECK (kind IN ('decision','convention','architecture')),
  key         TEXT NOT NULL,
  body        TEXT NOT NULL,
  evidence    TEXT NOT NULL,            -- no claim without one (finding's pattern)
  obtained_by TEXT NOT NULL,            -- the route; what established this
  rejected    TEXT,                     -- NOT NULL in practice on kind='decision'
  run_id      TEXT NOT NULL REFERENCES run(id),
  item_id     TEXT REFERENCES item(id),
  recorded_at INTEGER NOT NULL,
  UNIQUE (scope, key)
);
CREATE INDEX idx_memo_run_id ON memo(run_id);
"""
    + _DDL_V8
)

# Schema v23: the registry admits `growth.turn`, so the event table needs the
# same rebuild v8, v9, v12, v17, v21 and v22 each paid for a new type. No new
# table and no column on any existing one, so this is the plain case: the
# CHECK is interpolated from `EVENT_TYPES` at module load, which by now
# carries `growth.turn`, so reusing `_DDL_V8` verbatim is sufficient, exactly
# as v9, v12 and v17 did before anything else needed adding alongside it.
_DDL_V23 = _DDL_V8

# Schema v24: the registry admits `acceptance.amended`, `acceptance.rechecked`
# and `acceptance.baseline`, so the event table needs the rebuild v8, v9, v12,
# v17, v21, v22 and v23 each paid for a new type. Nothing else changes.
#
# No table for the criteria, and that is the decision this migration records
# rather than a thing it postponed. `interpret.recorded_acceptance`'s own
# docstring says why they live on `interpret.completed`: written once, never
# updated, needed at exactly one later moment, and unreconstructable from
# `SPEC.md` on an `adopt` run that writes none. An amendment does not make
# them mutable; it makes the store append-only, which it already was. The
# alternative (an `acceptance_criterion` table with a `supersedes` column,
# mirroring `verify_cmd`) would have bought an index nothing needs, a freeze
# trigger nothing fires, and a second home for a value that would then have to
# be kept in step with the event that is still the record of what INTERPRET
# said. `finding.supersedes` is the established correction pattern and it is
# append-only; this is that pattern with the stream as the table.
_DDL_V24 = _DDL_V8

# Schema v25 (ROADMAP.md #2): what this run does about a commit in its run root
# that the harness did not make. `loop._foreign_commit` detects it; this column
# says which of the two admitted responses the detection produces, and it is on
# the *run* row rather than on argv for the reason `cmd_resume` already gives
# for `executor`, `model` and `verify_shell`: a setting a run does not record is
# a setting nobody can identify afterwards, so two runs stop being comparable
# and a resumed run silently changes regime. `--max-parallel` was the worked
# example of getting that wrong (`tests/test_resume_parallel.py`, which pinned
# the loss until v29 recorded the column); this does not repeat it.
#
# ADD COLUMN, not a rebuild, and the default is truthful rather than convenient:
# every pre-v25 run ran with no detection at all, and `record` is the response
# that leaves such a run's commits exactly where they were. See
# `bounds.foreign_commit_policy` for why `record` is also the default for new
# runs, which is a different and less obvious question.
#
# The column governs the *additive* case only. An ancestry break is not
# admitted here as a value because it is not a setting: see
# `loop._foreign_commit`.
_DDL_V25 = """
ALTER TABLE run ADD COLUMN on_foreign_commit TEXT NOT NULL DEFAULT 'record'
  CHECK (on_foreign_commit IN ('record', 'refuse'));
"""

# Schema v26: which model the operator asked for, per step, and which one
# answered.
#
# Two halves of one change, and they are the intent/observation split v10 made
# for `attempt.model`/`attempt.model_served`, one level down. The column is the
# *policy*: `run.model_tiers` holds `{"COMMIT": "claude-haiku-4-5"}` or NULL,
# and it is on the run row rather than on argv for the reason `cmd_resume`
# gives about `executor`, `model` and `verify_shell`: a setting the run does
# not record is a setting nobody can identify afterwards, so two runs stop
# being comparable and a resumed run silently changes regime. The event is the
# *observation*: `step.model` per step, carrying what was asked for and what
# the route reported.
#
# NULL, not '{}', for a run with no tiering: an operator who set none has no
# policy, and a reader must be able to tell that from one who set an empty one.
# The same rule §5's ceiling columns follow.
#
# ADD COLUMN plus v8's event rebuild, because the registry admits a new type
# and the CHECK is baked into the event table. No trigger fires on `run` and
# none reads the event table's CHECK, so this is the ordinary shape.
_DDL_V26 = (
    _DDL_V8
    + """
ALTER TABLE run ADD COLUMN model_tiers TEXT;
"""
)

# The event registry admits `verify.shadowed`, and the CHECK that lists the
# admitted types is baked into the event table, so this is v8's rebuild and
# nothing else. No column, no table, no trigger: the whole of the change is one
# more string the constraint will accept.
_DDL_V27 = _DDL_V8

# Schema v28: what a worker actually cost, measured by the run that paid it.
#
# `capacity.WORKER_MEMORY_MB` sizes every concurrency decision this harness
# makes and had never been measured; its own comment said measuring it meant
# sampling a delegate step's whole process tree "across enough real steps to
# have a distribution rather than an anecdote", and that a worktree could not
# do it. This table is where those steps accumulate. `plimsoll/footprint.py`
# writes one row per sampled delegate step subtree and reads them back as the
# per-worker reservation once there are enough of them.
#
# It lives in `state.db` and therefore in the target repository, which is what
# makes it work at all: §1's 2026-08-04 amendment records that a second
# `plimsoll run` against the same directory opens the same database, so a run's
# observations outlive it and the run after next reads them. It also scopes
# them correctly without a scoping rule: the steps that inform a target's
# arithmetic are the steps taken against that target, on that machine, with
# that verify suite beside them.
#
# `source` is not decoration. Only delegate step subtrees are recorded today
# and only they are read, because a LOOP-executor worker is the harness's own
# process and a Codex worker is a different program; the column is what stops
# a route added later from joining its numbers to a distribution that is not
# about it. `interval_ms` and `samples` travel with each row for the same
# reason: a peak sampled twice is not the same fact as a peak sampled nine
# hundred times, and a later change to the sampling interval must be visible in
# the data rather than silently redefining the older rows.
#
# A pure `CREATE TABLE`, v18's pattern, with no event-table rebuild: this adds
# no event type. What a worker cost is not an occurrence in the run's narrative,
# it is an accumulating measurement whose whole purpose is to be read by a
# later run, and `run.started`'s `capacity` key already carries the conclusion
# the operator would read. The freeze triggers are unaffected by the same
# construction v18 and v22 argue from: every one of them fires on `item`,
# `item_dep`, `item_scope`, `verify_cmd` or `attempt`, none on this table, and
# a foreign key into `item`/`attempt` is a read of an already-frozen row.
_DDL_V28 = """
CREATE TABLE worker_footprint (          -- append-only: one sampled subtree
  id          TEXT PRIMARY KEY,          -- wf_<12 hex>, from (run, attempt, step)
  run_id      TEXT NOT NULL REFERENCES run(id),
  item_id     TEXT NOT NULL REFERENCES item(id),
  attempt_id  TEXT NOT NULL REFERENCES attempt(id),
  step        TEXT NOT NULL,             -- PREPARE / EXECUTE / COMMIT
  source      TEXT NOT NULL,             -- what forked the tree; 'delegate' today
  peak_rss_kb INTEGER NOT NULL,          -- largest summed RSS any instant showed
  peak_procs  INTEGER NOT NULL,          -- processes summed at that instant
  samples     INTEGER NOT NULL,          -- instants measured; a peak's credibility
  interval_ms INTEGER NOT NULL,          -- how far apart, so a later change shows
  observed_at INTEGER NOT NULL
);

CREATE INDEX idx_worker_footprint_run_id ON worker_footprint(run_id);
CREATE INDEX idx_worker_footprint_source ON worker_footprint(source);
"""

# Schema v29: how many independent items the operator let run at once.
#
# The sixth member of the family v25's comment names (`executor`, `model`,
# `verify_shell`, `on_foreign_commit`, `model_tiers`), and the one that comment
# calls the worked example of getting it wrong: the ceiling lived on argv only,
# so a run started with `--max-parallel 4`, paused and resumed without the flag,
# came back serial and said nothing about it (`tests/test_resume_parallel.py`).
# Recording it here is what lets `cmd_resume` restore the original. Unlike the
# other five it keeps its flag on `resume`, because it is an operator budget
# rather than part of what the run's numbers mean, and an explicit flag wins
# over the row.
#
# Nullable ADD COLUMN, v20's shape: NULL is a run written before this column
# existed, and `cmd_resume` reads it back as 1, which is what every such
# resume already did. No trigger fires on `run`, so this is the migration
# shape `open_db`'s note records as survivable under a live loop.
_DDL_V29 = """
ALTER TABLE run ADD COLUMN max_parallel INTEGER;
"""

# Schema v30: the registry admits `memo.recorded`, so the event table needs
# the rebuild v8, v9, v12, v17, v21, v22, v23 and v24 each paid for a new
# type. No new table and no new column, so this is the plain case again:
# `_EVENT_TYPE_SQL` is interpolated from `EVENT_TYPES` at module load, which
# by now carries `memo.recorded`, and reusing `_DDL_V8` verbatim is
# sufficient, exactly as v23 did.
_DDL_V30 = _DDL_V8

# Schema v31: the registry admits `step.quiet` and `step.stopped`
# (`plimsoll/supervise.py`), so the event table is rebuilt once more, the
# plain case v30 describes: no new table, no new column, `_DDL_V8` verbatim
# against an `_EVENT_TYPE_SQL` that now carries both. What a stopped step's
# usage is marked with (`usage_partial` on `step.model`) and what an item's
# transitions say about it (`stopped` on `item.state_changed`) are keys on
# existing types and need nothing here.
_DDL_V31 = _DDL_V8

# Schema v32: `run.max_repairs`, how many repair steps one attempt may take
# after a failed verify (`plimsoll/repair.py`, `bounds.repair_limit`). The
# seventh member of the family `cli._insert_run` lists, recorded for that
# family's reason: a run that does not say whether its failed verifies were
# reset or repaired cannot be compared with one that does.
#
# Nullable ADD COLUMN, v20's and v29's shape, and deliberately no more than
# that. NULL is a run written before this column existed and reads back as
# `bounds.LEGACY_MAX_REPAIRS`, which is none: that run had no repair step, and
# a resume must not change what a failed verify does to it. No trigger fires
# on `run`, so this is the migration shape `open_db`'s note records as
# survivable under a live loop, though `open_db` still refuses to apply it
# while one is running.
#
# No event type, so no event-table rebuild: a repair is recorded as two
# transitions `item.state_changed` already carries (``verifying`` to
# ``running`` and back) with a `repair` key on them, the form `landing` and
# `stopped` take, and the step itself reports through `step.model` like any
# other. The new ``verifying`` to ``running`` edge is admitted in
# `queue._ALLOWED`; the item table has never had a CHECK on transitions.
_DDL_V32 = """
ALTER TABLE run ADD COLUMN max_repairs INTEGER
  CHECK (max_repairs IS NULL OR max_repairs >= 0);
"""

_MIGRATIONS: dict[int, str] = {
    1: _DDL_V1,
    2: _DDL_V2,
    3: _DDL_V3,
    4: _DDL_V4,
    5: _DDL_V5,
    6: _DDL_V6,
    7: _DDL_V7,
    8: _DDL_V8,
    9: _DDL_V9,
    10: _DDL_V10,
    11: _DDL_V11,
    12: _DDL_V12,
    13: _DDL_V13,
    14: _DDL_V14,
    15: _DDL_V15,
    16: _DDL_V16,
    17: _DDL_V17,
    18: _DDL_V18,
    19: _DDL_V19,
    20: _DDL_V20,
    21: _DDL_V21,
    22: _DDL_V22,
    23: _DDL_V23,
    24: _DDL_V24,
    25: _DDL_V25,
    26: _DDL_V26,
    27: _DDL_V27,
    28: _DDL_V28,
    29: _DDL_V29,
    30: _DDL_V30,
    31: _DDL_V31,
    32: _DDL_V32,
}

TABLES = (
    "run",
    "item",
    "item_dep",
    "verify_cmd",
    "attempt",
    "receipt",
    "finding",
    "assumption",
)


def db_path(root: str | Path) -> Path:
    """The state database path for a run rooted at ``root``."""
    return state_dir(root) / DB_FILENAME


def reconnect(conn: sqlite3.Connection) -> sqlite3.Connection:
    """A second connection to the same database file, configured identically.

    A parallel batch cannot share one connection, whatever `check_same_thread`
    allows: **transaction state is per connection, not per thread.** One
    worker's ``with conn:`` is an open transaction as far as every other
    worker is concerned, and `append_event` refuses to allocate a `seq` inside
    someone else's transaction — correctly, since that is exactly how a
    gap-free sequence would stop being gap-free.

    So each worker gets its own connection and WAL does what it is for. This
    is the shape the event writer was always built for: its seq allocation
    already runs under a single IMMEDIATE transaction so that concurrent
    writers cannot produce gaps, and `tests/test_events.py` has always
    exercised that with four concurrent *processes*.

    No migration can run here: the database is already at `SCHEMA_VERSION`,
    since the caller's connection opened it.
    """
    row = conn.execute("PRAGMA database_list").fetchone()
    # (seq, name, file) — 'main' is always the first row for a file-backed db.
    filename = row[2]
    if not filename:
        raise RuntimeError("cannot reconnect to an in-memory database")
    fresh = sqlite3.connect(filename, check_same_thread=False)
    fresh.execute("PRAGMA foreign_keys = ON")
    fresh.execute("PRAGMA busy_timeout = 10000")
    return fresh


def ensure_state_dir(state_dir: str | Path) -> Path:
    """Create the state dir with a self-ignoring ``.gitignore`` (contents ``*``).

    The state dir lives inside the run's worktree (SCHEMA.md §1), and the
    loop's ``git add -A`` must never sweep harness state into an item commit —
    so the dir ignores itself rather than editing the target repo's own
    .gitignore (core-plan #13).
    """
    state_dir = Path(state_dir)
    state_dir.mkdir(parents=True, exist_ok=True)
    gitignore = state_dir / ".gitignore"
    if not gitignore.exists():
        gitignore.write_text("*\n", encoding="utf-8")
    return state_dir


class MigrationWhileRunning(RuntimeError):
    """A pending migration met a live loop; refused rather than applied."""


def _live_foreign_loop(root: str | Path) -> int | None:
    """The pid of a live loop that is not this process, or ``None``.

    Imported locally because ``detached`` imports this module at load time;
    by the time any caller reaches here that import has completed, so the
    cycle never closes.

    "Not this process" is the load-bearing half. The detached child *is* the
    recorded pid and must be able to migrate its own database at startup;
    everything else that opens the file while it runs must not.
    """
    from plimsoll import detached

    pid = detached.recorded_pid(root)
    if pid is None or pid == os.getpid():
        return None
    return pid if detached.pid_alive(pid) else None


def open_db(root: str | Path) -> sqlite3.Connection:
    """Open (creating and migrating as needed) the state db under ``root``.

    Creates ``<root>/.plimsoll/`` (self-ignoring) if absent, enables foreign
    keys and WAL, and applies migrations up to ``SCHEMA_VERSION`` idempotently.

    **A pending migration is refused while another process is running the
    loop.** Every process that opens this file migrates it, and more of them
    do so than is obvious: the working agent shells out to ``harness
    finding`` several times per item, and each of those calls opens the
    database. So editing this module during a live run migrates that run's
    schema underneath it, using code the running loop has not imported. It
    happened, with v10.

    An ``ADD COLUMN`` survives that: the loop names its columns explicitly.
    A table rebuild does not. v5 and v8 create, copy, drop and rename the
    event table, and under a live writer that can lose the events written
    between the copy and the rename. The loop is also executing the code it
    imported at startup, so after any migration it is old code against a new
    schema, which an ``ADD COLUMN`` tolerates and a ``NOT NULL`` addition
    would not.

    Refusing loudly is the §7 rule applied to ourselves: stop the run, then
    migrate. Silently doing it is how a monitor becomes the thing that
    breaks the run it is watching.
    """
    path = db_path(root)
    ensure_state_dir(path.parent)
    # check_same_thread=False: a parallel batch (schema v14, `isolation`) runs
    # items on threads that share this one connection, so seq allocation, the
    # event stream and the finding store stay single-writer. Safe only because
    # CPython's sqlite3 is compiled SERIALIZED — `sqlite3.threadsafety == 3`,
    # asserted in `isolation.parallel_batch` before any batch is formed, which
    # falls back to serial rather than trusting this comment.
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    # Other processes hold the database briefly and often: `plimsoll finding`
    # is shelled out to several times per item, and `plimsoll progress` may be
    # run at any moment. Without a busy timeout those collide as an immediate
    # "database is locked" rather than a short wait.
    conn.execute("PRAGMA busy_timeout = 10000")
    (version,) = conn.execute("PRAGMA user_version").fetchone()
    if version < SCHEMA_VERSION:
        pid = _live_foreign_loop(root)
        if pid is not None:
            conn.close()
            raise MigrationWhileRunning(
                f"state.db at {path} is schema v{version} and this build wants"
                f" v{SCHEMA_VERSION}, but pid {pid} is running the loop."
                " Migrating under a live run can rewrite tables it is writing"
                " to, and leaves it executing code that predates the new"
                " schema. Stop it first: plimsoll stop "
                f"{Path(root)}"
            )
    _migrate(conn)
    return conn


def _migrate(conn: sqlite3.Connection) -> None:
    (version,) = conn.execute("PRAGMA user_version").fetchone()
    if version > SCHEMA_VERSION:
        raise RuntimeError(
            f"state.db is schema v{version}, newer than supported v{SCHEMA_VERSION}"
        )
    while version < SCHEMA_VERSION:
        version += 1
        with conn:
            conn.executescript(_MIGRATIONS[version])
            conn.execute(f"PRAGMA user_version = {version}")
