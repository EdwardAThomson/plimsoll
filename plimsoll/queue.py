"""Item queue and state machine — SPEC.md §3, SCHEMA.md §1 (core-plan #10).

``item.state`` is written only by the harness; this module *is* that surface.
Every state write goes through one internal ``_set_state`` that validates the
edge against the SPEC.md §3 diagram and emits ``item.state_changed`` — every
transition, no exceptions. Timestamps are always parameters, never clocked
here (project convention).

The two rules adopted from ``[Hermes]``, verbatim:

- **#28712** — ``block_kind='sticky'`` never auto-clears. A deliberate park
  (this needs a human, this needs a credential) survives its dependencies
  landing; only an explicit ``unblock`` recovers it. ``'dependency'`` blocks
  auto-clear when deps land.
- **#35072** — ``consecutive_failures`` is cleared by success only, never by
  promotion out of ``blocked``, and an item at its effective retry limit is
  not promoted even with deps satisfied. The limit resolves through the one
  ``effective_max_retries`` function, shared by the breaker and the promoter,
  so the two cannot disagree about when an item is permanently parked.

Claims make per-item resume survive an unclean exit: ``running`` holds a
claim with a heartbeat, and ``reclaim_stale`` returns an expired claim to
``ready`` with its dead attempt recorded as ``outcome='reclaimed'`` — never
silently discarded. Resetting the worktree before retry is the per-item
loop's job (core-plan #11), not the queue's.

``record_success`` is the only path to ``done`` and the only place the
failure counter clears; core-plan #12 layers the receipt gate around it.
"""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from dataclasses import dataclass
from pathlib import Path

from plimsoll.db import LIVE_VERIFY_SQL
from plimsoll.events import append_event

# SPEC.md §3 bounds table: "attempts per item | 2, then BLOCKED.md". The run
# table has no retry column; this is the "run config" that item.max_retries
# NULL falls through to.
DEFAULT_MAX_RETRIES = 2

ATTEMPT_OUTCOMES = ("ok", "failed", "abandoned", "reclaimed")


@dataclass(frozen=True)
class AttemptSpend:
    """What an attempt burned, for the recorders that end one without a tick.

    ``release`` and ``record_success`` have always been handed the attempt's
    usage; the four recorders that park or fail an item never were, so they
    called ``end_attempt`` with the four accounting columns defaulted to NULL.
    Run ``r_d8fd827fa511`` parked three items on exit 2 and recorded
    ``cost_usd``, ``input_tokens`` and ``output_tokens`` NULL on all three:
    roughly thirty-five minutes of model work that had certainly happened and
    that the run's own accounting could not see. The §5 ceiling reads the same
    columns, so a run that parks often understates the spend it is bounded by.

    One object rather than four more keyword arguments on each of four
    functions: the four columns are only ever written together, from one
    place (``attempt.ItemAttempt.spend``), and threading them as a group is
    what keeps the next recorder from quietly forgetting three of them.

    The default is the honest zero-knowledge value, not zero: an unmetered
    backend leaves NULL, which is what SCHEMA.md asks for and what
    ``bounds.py``'s ``IS NOT NULL`` sums already skip.
    """

    cost_usd: float | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    model_served: str | None = None


NOTHING_RECORDED = AttemptSpend()

# The SPEC.md §3 transition diagram, as edges. Two edges the diagram does not
# draw: ('running', 'ready') is claim expiry ("a reclaimed item returns to
# ready"), taken only by reclaim_stale; ('verifying', 'blocked') is §3's
# on-verify rule 1 — exit 2 "does not tick and does not fail; it routes to
# BLOCKED.md" — plus the tick-gate anomaly halts (SCHEMA.md §1), none of
# which may pass through 'failed' because nothing failed.
_ALLOWED: frozenset[tuple[str, str]] = frozenset(
    {
        ("pending", "ready"),
        ("ready", "running"),
        ("running", "verifying"),
        ("running", "blocked"),
        ("running", "ready"),  # claim expiry (reclaim) and pause release only
        ("verifying", "done"),
        ("verifying", "failed"),
        ("verifying", "blocked"),  # exit 2 and gate anomalies only
        # Release only: the COMMIT step runs in 'verifying', so transport
        # exhaustion there (§4, 1b-8) abandons back to ready like any release.
        ("verifying", "ready"),
        # A repair step only (`start_repair`, `plimsoll/repair.py`): the verify
        # failed against work that had finished, and the item is handed back
        # to the model once, on the tree it built, before the failure is
        # recorded. ``running`` rather than a longer stay in ``verifying``
        # because that is what the states mean (§3: ``running`` is claimed
        # work with a heartbeat, ``verifying`` is the harness executing the
        # verify), and because it is what makes a harness killed mid-repair
        # recoverable: `reclaim_stale` scans ``running`` and nothing scans
        # ``verifying``. A Python-side edge like every other; the item table
        # has no CHECK on transitions, so this needed no migration.
        ("verifying", "running"),
        ("failed", "ready"),
        ("failed", "blocked"),
        ("blocked", "ready"),
        ("blocked", "abandoned"),
    }
)


class QueueError(Exception):
    """Base for queue failures — always typed, never a silent fallback."""


class UnknownItem(QueueError):
    """No item row with the given id."""


class UnknownAttempt(QueueError):
    """No attempt row with the given id."""


class InvalidTransition(QueueError):
    """The requested edge is not in the SPEC.md §3 diagram."""


class StateMovedUnderUs(InvalidTransition):
    """Another writer changed the item between the edge check and the write.

    A subclass, so callers that already handle a refused transition keep
    working: from their side "this edge is not available" is the same answer
    whether the state was wrong when read or became wrong before the write.
    """


class ClaimMismatch(QueueError):
    """Heartbeat presented a claim_id the item does not hold."""


class AttemptStillOpen(QueueError):
    """The item already has an attempt with no ``ended_at``."""


class AttemptAlreadyEnded(QueueError):
    """The attempt is completed and therefore immutable (also a v4 trigger)."""


class NotBlocked(QueueError):
    """``unblock`` on an item that is not blocked."""


class ClosedRunAbandon(QueueError):
    """``abandoned`` is for open runs only (SPEC.md §3: a ruled-out approach)."""


def effective_max_retries(
    item_max_retries: int | None, default: int = DEFAULT_MAX_RETRIES
) -> int:
    """The sole resolver of the retry limit (SPEC.md §3, #35072).

    ``item.max_retries`` when set, else the run-config default. Both the
    breaker (``record_failure``) and the promoter (``promote_ready``) read
    the limit through here, so they cannot disagree.
    """
    return item_max_retries if item_max_retries is not None else default


def attempt_id(item_id: str, seq: int) -> str:
    """Mechanical ``a_<12 hex>``: derived, deterministic, never model-chosen."""
    digest = hashlib.sha256(f"{item_id}:attempt:{seq}".encode()).hexdigest()
    return f"a_{digest[:12]}"


_ITEM_COLS = (
    "id",
    "run_id",
    "state",
    "block_kind",
    "block_reason",
    "consecutive_failures",
    "max_retries",
    "claim_id",
    "heartbeat_at",
)


def _item(conn: sqlite3.Connection, item_id: str) -> dict:
    row = conn.execute(
        f"SELECT {', '.join(_ITEM_COLS)} FROM item WHERE id = ?", (item_id,)
    ).fetchone()
    if row is None:
        raise UnknownItem(f"no item {item_id!r}")
    return dict(zip(_ITEM_COLS, row, strict=True))


def _set_state(
    conn: sqlite3.Connection,
    path: str | Path,
    item: dict,
    to: str,
    *,
    reason: str,
    sets: dict | None = None,
    extra: dict | None = None,
) -> None:
    """The one state writer: validate the edge, update, emit item.state_changed.

    ``extra`` is merged into the emitted event's ``data`` beside the three
    keys SCHEMA.md §3 declares for this type. It carries `landing`, which
    PARALLEL-BUILD.md stage 2's M1 counts and which §3's rule 3 requires be a
    field rather than a phrase inside ``reason``: a reader tells a landing that
    conflicted from an ordinary failure by the key's presence, the same way
    ``plan.frozen``'s ``growth`` key is told from PLAN's own freeze. It rides
    an existing type deliberately: the ``type`` CHECK is generated from
    ``db.EVENT_TYPES``, so a new one is a migration, and §3 has taken this
    route twice already.

    ``claim_id``/``heartbeat_at`` are NULL unless ``state='running'`` (§1), so
    any edge leaving ``running`` clears them unless ``sets`` says otherwise.

    The UPDATE is a compare-and-swap on the state it validated against, not a
    blind write by id. The edge check above reads a row that was fetched
    earlier, so between the read and the write another writer may have moved
    the item: without the guard, the later write silently wins and the edge
    that was actually taken is not the edge that was checked. Two workers
    could both see ``ready``, both pass ``ready → running``, and both claim
    the same item, with the second overwriting the first's claim_id and the
    first still building.

    Nothing today can hit that — ``detached.start`` holds an exclusive flock,
    so one loop per run — which is exactly why it has never bitten and why it
    would bite the moment the driver dispatches more than one item. `rowcount`
    of 0 means the row moved under us, and that is a lost update, not a
    no-op.
    """
    frm = item["state"]
    if (frm, to) not in _ALLOWED:
        raise InvalidTransition(f"item {item['id']!r}: {frm} → {to} is not an edge")
    cols = dict(sets or {})
    if to != "running":
        cols.setdefault("claim_id", None)
        cols.setdefault("heartbeat_at", None)
    # Built as a list so an empty `cols` yields "SET state = ?" rather than a
    # trailing comma. Reachable only when moving *to* running with no `sets`,
    # which every caller today happens to avoid, and a syntax error is a poor
    # way to find that out.
    assignments = ", ".join(["state = ?", *(f"{name} = ?" for name in cols)])
    with conn:
        cur = conn.execute(
            f"UPDATE item SET {assignments} WHERE id = ? AND state = ?",
            (to, *cols.values(), item["id"], frm),
        )
        if cur.rowcount == 0:
            raise StateMovedUnderUs(
                f"item {item['id']!r}: expected {frm!r} at write time but another"
                f" writer had already moved it; {frm} → {to} was not applied"
            )
    append_event(
        conn,
        path,
        item["run_id"],
        "item.state_changed",
        item_id=item["id"],
        data={"from": frm, "to": to, "reason": reason, **(extra or {})},
    )
    item["state"] = to
    item.update((k, v) for k, v in cols.items() if k in item)


def _deps_done(conn: sqlite3.Connection, item_id: str) -> bool:
    (unmet,) = conn.execute(
        "SELECT COUNT(*) FROM item_dep d JOIN item p ON p.id = d.depends_on"
        " WHERE d.item_id = ? AND p.state <> 'done'",
        (item_id,),
    ).fetchone()
    return unmet == 0


def promote_ready(
    conn: sqlite3.Connection,
    path: str | Path,
    run_id: str,
    *,
    default_max_retries: int = DEFAULT_MAX_RETRIES,
) -> list[str]:
    """Promote items whose dependencies are all ``done``; return promoted ids.

    ``pending`` → ``ready`` when deps are done. ``blocked(dependency)`` →
    ``ready`` only when deps are done AND the item is under its effective
    retry limit (#35072) — promotion never touches the failure counter.
    ``blocked(sticky)`` is never promoted (#28712).
    """
    rows = conn.execute(
        "SELECT id, state, block_kind, block_reason, consecutive_failures,"
        " max_retries FROM item"
        " WHERE run_id = ? AND (state = 'pending' OR"
        "   (state = 'blocked' AND block_kind = 'dependency'))"
        " ORDER BY ordinal",
        (run_id,),
    ).fetchall()

    promoted: list[str] = []
    for iid, state, _kind, block_reason, failures, max_retries in rows:
        if not _deps_done(conn, iid):
            continue
        if state == "blocked":
            if failures >= effective_max_retries(max_retries, default_max_retries):
                continue  # at the limit: stays parked even with deps satisfied
            item = _item(conn, iid)
            _set_state(
                conn,
                path,
                item,
                "ready",
                reason="dependencies satisfied",
                sets={"block_kind": None, "block_reason": None},
            )
            append_event(
                conn,
                path,
                item["run_id"],
                "blocked.cleared",
                item_id=iid,
                data={
                    "block_kind": "dependency",
                    "reason": block_reason,
                    "owed": None,
                },
            )
        else:
            _set_state(
                conn, path, _item(conn, iid), "ready", reason="dependencies satisfied"
            )
        promoted.append(iid)
    return promoted


def block(
    conn: sqlite3.Connection,
    path: str | Path,
    item_id: str,
    *,
    kind: str,
    reason: str,
    owed: str | None = None,
) -> None:
    """Deliberately park a running item; ``kind='sticky'`` needs explicit unblock."""
    if kind not in ("sticky", "dependency"):
        raise ValueError(f"block_kind must be 'sticky' or 'dependency', got {kind!r}")
    item = _item(conn, item_id)
    _set_state(
        conn,
        path,
        item,
        "blocked",
        reason=reason,
        sets={"block_kind": kind, "block_reason": reason},
    )
    append_event(
        conn,
        path,
        item["run_id"],
        "blocked.raised",
        item_id=item_id,
        data={"block_kind": kind, "reason": reason, "owed": owed},
    )


def unblock(
    conn: sqlite3.Connection, path: str | Path, item_id: str, *, reason: str
) -> None:
    """Explicitly clear a block — the only way out of ``blocked(sticky)``.

    An operator action, so it is not counter-gated; an at-limit item released
    here that fails again is re-parked by the breaker.
    """
    item = _item(conn, item_id)
    if item["state"] != "blocked":
        raise NotBlocked(f"item {item_id!r} is {item['state']!r}, not blocked")
    kind, block_reason = item["block_kind"], item["block_reason"]
    _set_state(
        conn,
        path,
        item,
        "ready",
        reason=reason,
        sets={"block_kind": None, "block_reason": None},
    )
    append_event(
        conn,
        path,
        item["run_id"],
        "blocked.cleared",
        item_id=item_id,
        data={"block_kind": kind, "reason": block_reason, "owed": None},
    )


def claim(
    conn: sqlite3.Connection,
    path: str | Path,
    item_id: str,
    *,
    claim_id: str,
    now: int,
) -> None:
    """``ready`` → ``running``, taking the claim and its first heartbeat.

    State and claim columns land in one UPDATE so the §1 table CHECK
    (running ⇒ claim + heartbeat) can never observe a half-claimed row.
    """
    item = _item(conn, item_id)
    if item["state"] != "ready":
        # Checked here and not left to the edge table. ``ready`` to
        # ``running`` was the only edge into ``running`` until the repair
        # step added ``verifying`` to ``running`` (`start_repair`), and with
        # that edge admitted a claim on an item another worker is verifying
        # would have passed `_set_state` and taken the item from under it.
        raise InvalidTransition(
            f"item {item_id!r} is {item['state']!r}; only ready items are claimed"
        )
    prior_heartbeat = item["heartbeat_at"]
    _set_state(
        conn,
        path,
        item,
        "running",
        reason=f"claimed by {claim_id}",
        sets={"claim_id": claim_id, "heartbeat_at": now},
    )
    append_event(
        conn,
        path,
        item["run_id"],
        "item.claimed",
        item_id=item_id,
        data={"claim_id": claim_id, "prior_heartbeat_at": prior_heartbeat},
    )


def heartbeat(
    conn: sqlite3.Connection, item_id: str, *, claim_id: str, now: int
) -> None:
    """Refresh a running item's heartbeat; the claim must match."""
    item = _item(conn, item_id)
    if item["state"] != "running":
        raise InvalidTransition(
            f"item {item_id!r} is {item['state']!r}; only running items heartbeat"
        )
    if item["claim_id"] != claim_id:
        raise ClaimMismatch(
            f"item {item_id!r} is claimed by {item['claim_id']!r}, not {claim_id!r}"
        )
    with conn:
        conn.execute(
            "UPDATE item SET heartbeat_at = ? WHERE id = ?", (now, item_id)
        )


def reclaim_stale(
    conn: sqlite3.Connection,
    path: str | Path,
    run_id: str,
    *,
    now: int,
    ttl_s: int,
) -> list[str]:
    """Return expired claims to ``ready``; record each dead attempt (SPEC §3).

    A running item whose heartbeat is older than ``ttl_s`` lost its worker.
    Its open attempt, if any, is ended ``outcome='reclaimed'`` — never
    silently discarded — and the item goes back to ``ready``. The worktree
    reset to the last item commit is the per-item loop's job (core-plan #11).
    """
    rows = conn.execute(
        "SELECT id FROM item WHERE run_id = ? AND state = 'running'"
        " AND heartbeat_at < ? ORDER BY ordinal",
        (run_id, now - ttl_s),
    ).fetchall()

    reclaimed: list[str] = []
    for (iid,) in rows:
        item = _item(conn, iid)
        open_attempt = conn.execute(
            "SELECT id FROM attempt WHERE item_id = ? AND ended_at IS NULL"
            " ORDER BY seq DESC LIMIT 1",
            (iid,),
        ).fetchone()
        if open_attempt is not None:
            end_attempt(
                conn, path, open_attempt[0], ended_at=now, outcome="reclaimed"
            )
        prior_claim, prior_heartbeat = item["claim_id"], item["heartbeat_at"]
        _set_state(conn, path, item, "ready", reason="stale claim reclaimed")
        append_event(
            conn,
            path,
            item["run_id"],
            "item.reclaimed",
            item_id=iid,
            data={"claim_id": prior_claim, "prior_heartbeat_at": prior_heartbeat},
        )
        reclaimed.append(iid)
    return reclaimed


def release(
    conn: sqlite3.Connection,
    path: str | Path,
    item_id: str,
    *,
    now: int,
    reason: str,
    cost_usd: float | None = None,
    input_tokens: int | None = None,
    output_tokens: int | None = None,
    transport_retries: int = 0,
    model_served: str | None = None,
) -> None:
    """``running``/``verifying`` → ``ready`` on request — pause's queue half,
    and transport exhaustion's (§4, 1b-8).

    SPEC.md §7: pause "abandons the in-flight step, releases the claim" — an
    interruption must never leave a state no resume path reasoned about, which
    is why the claim is released rather than the process simply exiting. The
    open attempt, if any, ends ``outcome='abandoned'`` with whatever usage it
    accumulated — never silently discarded — and the failure counter is
    untouched: nothing failed. ``verifying`` releases too because the COMMIT
    step runs there and its backend can exhaust like any other. The worktree
    reset before the retry is the per-item loop's job, exactly as for a
    reclaim — as is skipping it on the transport reason prefix.
    """
    item = _item(conn, item_id)
    if item["state"] not in ("running", "verifying"):
        raise InvalidTransition(
            f"item {item_id!r} is {item['state']!r}; only running or verifying"
            " items release"
        )
    open_attempt = conn.execute(
        "SELECT id FROM attempt WHERE item_id = ? AND ended_at IS NULL"
        " ORDER BY seq DESC LIMIT 1",
        (item_id,),
    ).fetchone()
    if open_attempt is not None:
        end_attempt(
            conn,
            path,
            open_attempt[0],
            ended_at=now,
            outcome="abandoned",
            error=reason,
            cost_usd=cost_usd,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            transport_retries=transport_retries,
        )
    _set_state(conn, path, item, "ready", reason=reason)


def start_attempt(
    conn: sqlite3.Connection,
    path: str | Path,
    item_id: str,
    *,
    started_at: int,
    model: str | None = None,
) -> str:
    """Open the item's next attempt row (append-only); return its id."""
    item = _item(conn, item_id)
    if item["state"] != "running":
        raise InvalidTransition(
            f"item {item_id!r} is {item['state']!r}; attempts start while running"
        )
    open_row = conn.execute(
        "SELECT id FROM attempt WHERE item_id = ? AND ended_at IS NULL", (item_id,)
    ).fetchone()
    if open_row is not None:
        raise AttemptStillOpen(f"item {item_id!r} has open attempt {open_row[0]!r}")
    (seq,) = conn.execute(
        "SELECT COALESCE(MAX(seq), -1) + 1 FROM attempt WHERE item_id = ?",
        (item_id,),
    ).fetchone()
    aid = attempt_id(item_id, seq)
    with conn:
        conn.execute(
            "INSERT INTO attempt (id, item_id, seq, started_at, model)"
            " VALUES (?, ?, ?, ?, ?)",
            (aid, item_id, seq, started_at, model),
        )
    append_event(
        conn,
        path,
        item["run_id"],
        "attempt.started",
        item_id=item_id,
        data={"seq": seq, "outcome": None, "wall_ms": None, "cost_usd": None},
    )
    return aid


def end_attempt(
    conn: sqlite3.Connection,
    path: str | Path,
    attempt_id: str,
    *,
    ended_at: int,
    outcome: str,
    error: str | None = None,
    input_tokens: int | None = None,
    output_tokens: int | None = None,
    cost_usd: float | None = None,
    wall_ms: int | None = None,
    transport_retries: int = 0,
    model_served: str | None = None,
) -> None:
    """Complete an open attempt — once; a completed row is immutable (db v4).

    ``model_served`` is what actually answered, as distinct from ``model``,
    which is what was asked for and was written at attempt start before any
    call happened. It stays NULL when the backend reports nothing: an
    unreported model is not evidence that the requested one served, and
    backfilling intent into the observation column would erase the only
    signal that could ever show a silent substitution.
    """
    if outcome not in ATTEMPT_OUTCOMES:
        raise ValueError(f"outcome must be one of {ATTEMPT_OUTCOMES}, got {outcome!r}")
    row = conn.execute(
        "SELECT item_id, seq, started_at, ended_at FROM attempt WHERE id = ?",
        (attempt_id,),
    ).fetchone()
    if row is None:
        raise UnknownAttempt(f"no attempt {attempt_id!r}")
    item_id, seq, started_at, already_ended = row
    if already_ended is not None:
        raise AttemptAlreadyEnded(f"attempt {attempt_id!r} already ended")
    if wall_ms is None:
        wall_ms = (ended_at - started_at) * 1000
    with conn:
        conn.execute(
            "UPDATE attempt SET ended_at = ?, outcome = ?, error = ?,"
            " input_tokens = ?, output_tokens = ?, cost_usd = ?, wall_ms = ?,"
            " transport_retries = ?, model_served = ? WHERE id = ?",
            (
                ended_at,
                outcome,
                error,
                input_tokens,
                output_tokens,
                cost_usd,
                wall_ms,
                transport_retries,
                model_served,
                attempt_id,
            ),
        )
    (run_id,) = conn.execute(
        "SELECT run_id FROM item WHERE id = ?", (item_id,)
    ).fetchone()
    append_event(
        conn,
        path,
        run_id,
        "attempt.ended",
        item_id=item_id,
        data={"seq": seq, "outcome": outcome, "wall_ms": wall_ms, "cost_usd": cost_usd},
    )


def _require_verifying(conn: sqlite3.Connection, item_id: str) -> dict:
    """Gate for the outcome recorders: check the edge BEFORE ending the attempt.

    ``end_attempt`` is irreversible (db v4), so recording an outcome on an
    item that never reached ``verifying`` must fail before the attempt row is
    consumed — otherwise history shows a completed attempt for a transition
    that never happened, and the trigger forbids correcting it.
    """
    item = _item(conn, item_id)
    if item["state"] != "verifying":
        raise InvalidTransition(
            f"item {item_id!r} is {item['state']!r}; outcomes are recorded"
            " from verifying"
        )
    return item


def _stopped_extra(stopped: list[dict] | None) -> dict | None:
    """The ``stopped`` key for an ``item.state_changed`` event, or nothing.

    SCHEMA.md §3's 2026-12-06 amendment (schema v31). Present only on an
    attempt in which the harness ended a step from outside, so its presence is
    what a reader matches on, the rule ``landing`` follows: a tick, a failure
    or a move to ``verifying`` that carries it rests on work that was cut off.
    A field and not a phrase in ``reason``, per §3 rule 3.
    """
    return {"stopped": stopped} if stopped else None


def _repair_extra(repair: dict | None) -> dict | None:
    """The ``repair`` key for an ``item.state_changed`` event, or nothing.

    SCHEMA.md §3's 2026-12-07 amendment. Present only on the edges of an
    attempt that took a repair step after a failed verify
    (`plimsoll/repair.py`), so its presence is what a reader matches on, the
    rule ``landing`` and ``stopped`` follow. Always ``{round, limit, phase}``
    plus what the phase adds. A field and not a phrase in ``reason`` (§3 rule
    3), and a key on this type rather than a type of its own for the reason
    those two are: the ``type`` CHECK is generated from ``db.EVENT_TYPES``,
    and every repair is already a pair of transitions this type records.
    """
    return {"repair": repair} if repair else None


def _merged(*extras: dict | None) -> dict | None:
    """Several optional ``extra`` dicts as one, or None when all are empty."""
    merged: dict = {}
    for extra in extras:
        merged.update(extra or {})
    return merged or None


def start_verifying(
    conn: sqlite3.Connection,
    path: str | Path,
    item_id: str,
    *,
    reason: str,
    stopped: list[dict] | None = None,
    repair: dict | None = None,
) -> None:
    """``running`` → ``verifying``: work done, the tick not yet earned.

    ``stopped`` names the steps of this attempt the harness ended from outside
    (`_stopped_extra`). "Work done" is then the wrong word and ``reason`` must
    not say it: `attempt.ItemAttempt.verifying_reason` is where that is kept.

    ``repair`` is set when the work that has just ended was a repair step
    (`_repair_extra`): the item was here before, its verify failed, and it is
    back to be verified again from the first command.
    """
    _set_state(
        conn,
        path,
        _item(conn, item_id),
        "verifying",
        reason=reason,
        extra=_merged(_stopped_extra(stopped), _repair_extra(repair)),
    )


def start_repair(
    conn: sqlite3.Connection,
    path: str | Path,
    item_id: str,
    *,
    claim_id: str,
    now: int,
    reason: str,
    repair: dict,
) -> None:
    """``verifying`` → ``running``: a failed verify, handed back to be fixed.

    The one edge out of ``verifying`` that ends nothing. The attempt stays
    open, no failure is counted and nothing is reset: the item is the model's
    again for one step, under the claim it already held, and returns through
    `start_verifying`. The claim and its first heartbeat land in the same
    UPDATE as the state, as `claim` does it, so the §1 table CHECK (running
    implies a claim and a heartbeat) never sees a half-claimed row.

    ``repair`` is required, not optional: this edge exists for nothing else,
    and an unlabelled ``verifying`` to ``running`` in the stream would be a
    transition no reader could account for.
    """
    _set_state(
        conn,
        path,
        _require_verifying(conn, item_id),
        "running",
        reason=reason,
        sets={"claim_id": claim_id, "heartbeat_at": now},
        extra=_repair_extra(repair),
    )


def record_success(
    conn: sqlite3.Connection,
    path: str | Path,
    item_id: str,
    attempt_id: str,
    *,
    now: int,
    cost_usd: float | None = None,
    input_tokens: int | None = None,
    output_tokens: int | None = None,
    transport_retries: int = 0,
    model_served: str | None = None,
    stopped: list[dict] | None = None,
    repair: dict | None = None,
) -> None:
    """``verifying`` → ``done``; the ONLY clear of ``consecutive_failures``.

    Transitions mechanically here; core-plan #12 layers the receipt gate
    around this single entry point to ``done``.

    ``stopped`` rides the ``done`` edge (`_stopped_extra`). The tick itself is
    earned exactly as any other is, by receipts against this tree, and a
    stopped step takes nothing away from that. What the key adds is that the
    record no longer lets such a tick pass for one whose steps all ran to
    their own end: an agent that was cut off did not get to say it was
    finished, and the verify commands are then the only thing that did.

    ``repair`` rides it too (`_repair_extra`), for the same kind of reason: a
    tick earned on the second verify of an attempt, after a repair step, is
    earned exactly as any other is and must still not pass for one that
    verified first time.
    """
    item = _require_verifying(conn, item_id)
    end_attempt(
        conn,
        path,
        attempt_id,
        ended_at=now,
        outcome="ok",
        cost_usd=cost_usd,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        transport_retries=transport_retries,
        model_served=model_served,
    )
    _set_state(
        conn,
        path,
        item,
        "done",
        reason="verified",
        sets={"consecutive_failures": 0},
        extra=_merged(_stopped_extra(stopped), _repair_extra(repair)),
    )



def _refused_applies(conn: sqlite3.Connection, item_id: str) -> set[int]:
    """The ``seq`` of every attempt of this item whose *apply* was refused.

    An attempt whose landing would not apply never reached its verify, so its
    error text is not evidence about any verify and must not be counted by
    ``verify_looks_suspect``. Two apply conflicts on the same file produce
    identical text, and under the default retry limit of 2 that was enough to
    fire the heuristic and point an operator at a check that never ran.

    The correlation the event table looks unable to make. There is no
    ``attempt_id`` column, and none is needed: ``attempt.ended`` carries the
    attempt's own ``seq`` in its data (`end_attempt`), and `record_failure`
    emits that event and then the ``verifying`` to ``failed`` edge carrying
    ``landing`` before anything else can write for this item, because the
    item is held in ``verifying`` by one worker and the state machine's
    compare-and-swap admits no second writer. So walking one item's events in
    ``seq`` order and attributing each ``failed`` edge to the last
    ``attempt.ended`` before it is an exact per-attempt join, not an ordinal
    guess. Ordinal pairing would have been wrong anyway: `record_halt` writes
    an attempt with ``outcome='failed'`` and takes the edge to ``blocked``, so
    the two sequences are not the same length in general.

    Only ``phase == 'apply'``, for the reason `attempt._prior_attempt` gives:
    a verify that failed *after* a clean apply did run, and SCHEMA.md's
    amendment is explicit that nothing in the tree tells that failure apart
    from an ordinary defect. That half stays evidence.

    An attempt with no recorded edge (a database whose event stream was
    truncated by a crash between the two writes) is simply absent from the
    result, so it keeps counting. Unknown correlation leaves the instrument
    loud, which is the direction this project has already been bitten in from
    the other side.
    """
    refused: set[int] = set()
    ended: int | None = None
    for type_, data in conn.execute(
        "SELECT type, data FROM event WHERE item_id = ?"
        " AND type IN ('attempt.ended', 'item.state_changed') ORDER BY seq",
        (item_id,),
    ):
        recorded = json.loads(data)
        if type_ == "attempt.ended":
            ended = recorded.get("seq") if recorded.get("outcome") == "failed" else None
            continue
        # Every state change closes the window, not only the one we want: an
        # attempt that ended failed and moved anywhere else (`record_halt`
        # parks sticky) belongs to no failed edge at all.
        attempt_seq, ended = ended, None
        if recorded.get("to") != "failed" or attempt_seq is None:
            continue
        landing = recorded.get("landing")
        if isinstance(landing, dict) and landing.get("phase") == "apply":
            refused.add(attempt_seq)
    return refused


def verify_looks_suspect(conn: sqlite3.Connection, item_id: str) -> str | None:
    """Is the *verify* the likelier culprit, rather than the work?

    Two signals, both cheap and both advisory. Identical failure text across
    every attempt means the work changed and the outcome did not — a moving
    target would produce moving errors. A verify carrying a hand-written
    expected value is the shape that has already cost a run.

    Public, and named without the underscore, because the answer is worth
    more to the agent about to retry than to the operator reading the event
    afterwards. ``record_failure`` emits it at the park, which is one attempt
    too late to change anything; ``loop._prior_attempt`` now asks the same
    question at the top of a retry, and both must read the same sentence or
    the event and the prompt drift apart.

    **An attempt whose apply was refused is not evidence**, and is dropped
    before the comparison (`_refused_applies`). The sentence names the verify,
    so every failure it is built from must be one a verify actually reached.
    Dropping rather than disqualifying: two conflicts and two identical verify
    failures is still a suspect verify, and an item that conflicted once and
    then failed the same verify twice now fires where the raw text would have
    read as three differing errors.
    """
    refused = _refused_applies(conn, item_id)
    errors = [
        error
        for seq, error in conn.execute(
            "SELECT seq, error FROM attempt WHERE item_id = ? AND outcome = 'failed'"
            " ORDER BY seq",
            (item_id,),
        )
        if error and seq not in refused
    ]
    if len(errors) < 2 or len(set(errors)) != 1:
        return None
    commands = [
        row[0]
        for row in conn.execute(
            f"SELECT command FROM verify_cmd WHERE item_id = ? AND {LIVE_VERIFY_SQL}",
            (item_id, item_id),
        )
    ]
    # A literal comparison against a multi-digit number is the tell: len()
    # and splitlines() derive their expectation, `== 33` asserts a guess.
    if any(re.search(r"==\s*\(?\s*\d{2,}", command) for command in commands):
        return (
            "every attempt failed identically and the verify compares against a"
            " hand-written numeric constant — check the expected value before"
            " the implementation"
        )
    return (
        "every attempt failed identically; the verify may be asserting"
        " something the item was never asked to satisfy"
    )

def record_failure(
    conn: sqlite3.Connection,
    path: str | Path,
    item_id: str,
    attempt_id: str,
    *,
    now: int,
    error: str,
    default_max_retries: int = DEFAULT_MAX_RETRIES,
    transport_retries: int = 0,
    landing: dict | None = None,
    spend: AttemptSpend = NOTHING_RECORDED,
    stopped: list[dict] | None = None,
    repair: dict | None = None,
) -> str:
    """``verifying`` → ``failed``, then retry or trip the breaker; return new state.

    ``repair`` rides the ``failed`` edge (`_repair_extra`) when this attempt
    took a repair step and still failed: the record of how the repair ended,
    beside the failure it did not prevent.

    ``stopped`` rides the ``failed`` edge (`_stopped_extra`): this attempt's
    work was cut off by the harness, which the retry is then told
    (`attempt._prior_attempt` reads the key back).

    Under the effective limit the item returns to ``ready``; at the limit it
    parks as ``blocked(dependency)`` — the recoverable class (Hermes
    ``gave_up``), but promotion is counter-gated so it stays parked (#35072).
    The counter increments here and clears only in ``record_success``.

    ``landing`` marks a failure that happened at a parallel batch's barrier,
    with the phase that failed (``apply`` or ``verify``) and the files git
    named. Present only when siblings' work was genuinely concurrent, so the
    key's presence is the M1 signal and not merely a label on every failure.
    It goes on the ``verifying`` → ``failed`` edge, which is the transition the
    landing actually caused.

    ``spend`` is what the attempt burned on its way here. A failed attempt
    costs exactly what a successful one costs and must be accounted the same;
    see ``AttemptSpend``.
    """
    item = _require_verifying(conn, item_id)
    end_attempt(
        conn,
        path,
        attempt_id,
        ended_at=now,
        outcome="failed",
        error=error,
        transport_retries=transport_retries,
        cost_usd=spend.cost_usd,
        input_tokens=spend.input_tokens,
        output_tokens=spend.output_tokens,
        model_served=spend.model_served,
    )
    failures = item["consecutive_failures"] + 1
    _set_state(
        conn,
        path,
        item,
        "failed",
        reason=error,
        sets={"consecutive_failures": failures},
        extra=_merged(
            None if landing is None else {"landing": landing},
            _stopped_extra(stopped),
            _repair_extra(repair),
        ),
    )
    limit = effective_max_retries(item["max_retries"], default_max_retries)
    if failures >= limit:
        block_reason = f"retry limit reached ({failures}/{limit}): {error}"
        # An item that failed every attempt the *same* way is as likely to
        # have a wrong verify as wrong work: the checklist is frozen, so a
        # verify carrying a bad expected value blocks correct code forever
        # and nothing downstream can correct it. One run was already lost to
        # a hand-computed character count off by four. This does not unblock
        # anything — the operator still decides — it says which of the two is
        # worth looking at first.
        suspect = verify_looks_suspect(conn, item_id)
        if suspect:
            append_event(
                conn,
                path,
                item["run_id"],
                "verify.suspect",
                item_id=item_id,
                data={"reason": suspect, "error": error[:400]},
            )
        _set_state(
            conn,
            path,
            item,
            "blocked",
            reason=block_reason,
            sets={"block_kind": "dependency", "block_reason": block_reason},
        )
        append_event(
            conn,
            path,
            item["run_id"],
            "blocked.raised",
            item_id=item_id,
            data={"block_kind": "dependency", "reason": block_reason, "owed": None},
        )
        return "blocked"
    _set_state(conn, path, item, "ready", reason=f"retry {failures}/{limit}")
    return "ready"


def _park_sticky_from_verifying(
    conn: sqlite3.Connection,
    path: str | Path,
    item_id: str,
    attempt_id: str,
    *,
    now: int,
    outcome: str,
    reason: str,
    owed: str | None,
    transport_retries: int = 0,
    spend: AttemptSpend = NOTHING_RECORDED,
) -> str:
    """Shared tail of the verifying→blocked recorders.

    Sticky on purpose: none of these routings is a failure the counter should
    see, and none is a condition a retry can change: exit 2 waits on
    something owed, an unparseable verify waits on an amendment, and a gate
    anomaly means the verify itself is lying (#28712: a deliberate park never
    auto-clears). The edge is checked BEFORE the attempt is ended, because
    ``end_attempt`` is irreversible under v4.

    ``owed`` is a promise: it says there is an action the operator can take
    that clears this park. ``None`` means there is not one, and the callers
    below are split on exactly that question rather than on how the verify
    exited.
    """
    item = _require_verifying(conn, item_id)
    end_attempt(
        conn,
        path,
        attempt_id,
        ended_at=now,
        outcome=outcome,
        error=reason,
        transport_retries=transport_retries,
        cost_usd=spend.cost_usd,
        input_tokens=spend.input_tokens,
        output_tokens=spend.output_tokens,
        model_served=spend.model_served,
    )
    _set_state(
        conn,
        path,
        item,
        "blocked",
        reason=reason,
        sets={"block_kind": "sticky", "block_reason": reason},
    )
    append_event(
        conn,
        path,
        item["run_id"],
        "blocked.raised",
        item_id=item_id,
        data={"block_kind": "sticky", "reason": reason, "owed": owed},
    )
    return "blocked"


def record_precondition_unmet(
    conn: sqlite3.Connection,
    path: str | Path,
    item_id: str,
    attempt_id: str,
    *,
    now: int,
    command: str,
    transport_retries: int = 0,
    spend: AttemptSpend = NOTHING_RECORDED,
) -> str:
    """Exit 2: ``verifying`` → ``blocked(sticky)`` — neither pass nor fail.

    SPEC.md §3 on-verify rule 1: "preconditions unmet, nothing asserted" —
    an absent API key is not a failed criterion, so the failure counter is
    untouched and the attempt ends ``abandoned``, not ``failed``. What is
    owed is the command itself: run it to 0 and the item can be unblocked.

    That last sentence is a promise, and it is only true of a command the
    shell can actually run. ``record_unrunnable_verify`` is the sibling for
    the case where it cannot; the caller decides which of the two an exit 2
    is, because only the caller has the output the shell produced.
    """
    reason = f"preconditions unmet (exit 2): {command}"
    return _park_sticky_from_verifying(
        conn,
        path,
        item_id,
        attempt_id,
        now=now,
        outcome="abandoned",
        reason=reason,
        owed=command,
        transport_retries=transport_retries,
        spend=spend,
    )


def record_unrunnable_verify(
    conn: sqlite3.Connection,
    path: str | Path,
    item_id: str,
    attempt_id: str,
    *,
    now: int,
    command: str,
    diagnostic: str,
    transport_retries: int = 0,
    spend: AttemptSpend = NOTHING_RECORDED,
) -> str:
    """The verify shell could not run the command: ``verifying`` → ``blocked(sticky)``
    with **nothing owed**.

    Run ``r_d8fd827fa511`` wrote its verifies with bash process substitution
    and ran them under ``/bin/sh``, which is dash. Dash exits 2 on a parse
    error, exit 2 is SPEC.md §3 rule 1, and three items were therefore parked
    as *waiting on the world* with the unparseable command recorded as what
    was owed. It could not be discharged: no operator can run
    ``diff <(a) <(b)`` to 0 in a shell that cannot parse ``<(``. BLOCKED.md
    presented three impossible instructions as three chores.

    So the split here is not "which exit code" but "is there an action that
    clears this". A precondition is a fact about the world and the world can
    change; a command the shell rejects is a fact about the checklist, whose
    verify is frozen, and the only route out is an operator amending it or
    unblocking the item. ``owed`` is ``None`` because there is no such
    command, and saying nothing is owed is the honest form of not knowing an
    action to name.

    Sticky and counter-untouched for the same reason every other park on this
    tail is: the item's work was never judged. The attempt ends ``abandoned``
    rather than ``failed`` (nothing about the item failed, the check did not
    run), which is exactly what exit 2 records and is the one thing the two
    cases still agree on.
    """
    reason = (
        f"verify unrunnable: the shell could not run this command, so no run"
        f" of it can reach 0 and nothing an operator does to the world will"
        f" change that. Amend the verify or unblock the item. The shell said:"
        f" {diagnostic}. The command: {command}"
    )
    return _park_sticky_from_verifying(
        conn,
        path,
        item_id,
        attempt_id,
        now=now,
        outcome="abandoned",
        reason=reason,
        owed=None,
        transport_retries=transport_retries,
        spend=spend,
    )


def record_auth_blocked(
    conn: sqlite3.Connection,
    path: str | Path,
    item_id: str,
    attempt_id: str,
    *,
    now: int,
    reason: str,
    transport_retries: int = 0,
    spend: AttemptSpend = NOTHING_RECORDED,
) -> str:
    """Auth failure, rotations exhausted: ``verifying`` → ``blocked(sticky)``.

    SPEC.md §4 rung 3: "rotate credential; if none left, ``blocked`` with the
    reason". Like exit 2, this asserts nothing about the item — the attempt
    ends ``abandoned``, the failure counter is untouched, and what is owed is
    a working credential, which no retry can conjure.
    """
    return _park_sticky_from_verifying(
        conn,
        path,
        item_id,
        attempt_id,
        now=now,
        outcome="abandoned",
        reason=f"auth failure: {reason}",
        owed="configure a valid credential, then unblock",
        transport_retries=transport_retries,
        spend=spend,
    )


def record_halt(
    conn: sqlite3.Connection,
    path: str | Path,
    item_id: str,
    attempt_id: str,
    *,
    now: int,
    reason: str,
    transport_retries: int = 0,
    spend: AttemptSpend = NOTHING_RECORDED,
) -> str:
    """Gate anomaly: ``verifying`` → ``blocked(sticky)``, attempt ``failed``.

    For SCHEMA.md §1's two halts — an assertion-count drop or a negative
    control that passed. The verify reported green over less ground than it
    appeared to cover; retrying the item re-runs the same lying verify, so
    the park is sticky and waits for an operator.
    """
    return _park_sticky_from_verifying(
        conn,
        path,
        item_id,
        attempt_id,
        now=now,
        outcome="failed",
        reason=reason,
        owed=None,
        transport_retries=transport_retries,
        spend=spend,
    )


def abandon(
    conn: sqlite3.Connection, path: str | Path, item_id: str, *, reason: str
) -> None:
    """``blocked`` → ``abandoned`` — open runs only: a ruled-out approach.

    Rendering the obstruction into FINDINGS.md is a later item's scope; the
    queue records the transition. Block columns are kept as the diagnostic.
    """
    item = _item(conn, item_id)
    (mode,) = conn.execute(
        "SELECT mode FROM run WHERE id = ?", (item["run_id"],)
    ).fetchone()
    if mode != "open":
        raise ClosedRunAbandon(
            f"item {item_id!r} is on a closed run; abandoned is for open runs"
        )
    _set_state(conn, path, item, "abandoned", reason=reason)
