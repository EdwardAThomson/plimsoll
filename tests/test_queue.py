"""Item queue and state machine (core-plan #10): SPEC.md §3 driven at the API.

The two Hermes-adopted cases verbatim: a sticky block does NOT auto-clear
when deps land (#28712), and an item at its failure limit is NOT promoted out
of blocked even with deps satisfied (#35072). Plus claims/heartbeats/reclaim,
append-only attempts enforced by the db v4 triggers, event emission for every
transition, and the v3→v4 migration.

Every setup inserts its items and then freezes them (the ``load_checklist``
order — the v3 trigger forbids inserting into a closed run that already
holds a frozen item), so the queue operates on a frozen checklist here as in
real runs and every test doubles as proof that state-machine writes coexist
with the v3 freeze triggers.
"""

from __future__ import annotations

import sqlite3

import pytest

from build_harness import queue
from build_harness.db import _MIGRATIONS, SCHEMA_VERSION, db_path, open_db
from build_harness.events import events_path, read_events
from build_harness.queue import (
    AttemptAlreadyEnded,
    AttemptStillOpen,
    ClaimMismatch,
    ClosedRunAbandon,
    InvalidTransition,
    NotBlocked,
    UnknownItem,
    attempt_id,
    effective_max_retries,
)

RUN_ID = "r_1234567890ab"
NOW = 1_753_747_200


def _mk_run(conn: sqlite3.Connection, run_id: str = RUN_ID, mode: str = "closed"):
    conn.execute(
        "INSERT INTO run (id, prompt, mode, goal, disposition, backend, model,"
        " started_at) VALUES (?, 'p', ?, 'g', 'create', 'faux', 'faux-1', ?)",
        (run_id, mode, NOW),
    )


def _mk_item(
    conn: sqlite3.Connection,
    iid: str,
    ordinal: int,
    *,
    run_id: str = RUN_ID,
    state: str = "pending",
    deps: tuple[str, ...] = (),
    **cols,
):
    base = {
        "id": iid,
        "run_id": run_id,
        "ordinal": ordinal,
        "statement": f"do {iid}",
        "kind": "build",
        "owner": "agent",
        "state": state,
        "consecutive_failures": 0,
        "frozen": 0,
        "created_at": NOW,
    }
    base.update(cols)
    names = ", ".join(base)
    conn.execute(
        f"INSERT INTO item ({names}) VALUES ({', '.join('?' * len(base))})",
        tuple(base.values()),
    )
    for dep in deps:
        conn.execute(
            "INSERT INTO item_dep (item_id, depends_on) VALUES (?, ?)", (iid, dep)
        )


def _freeze(conn: sqlite3.Connection):
    """Freeze after all inserts, as ``load_checklist`` does — the v3 trigger
    forbids inserting into a closed run that already holds a frozen item."""
    conn.execute("UPDATE item SET frozen = 1")


@pytest.fixture
def db(tmp_path):
    conn = open_db(tmp_path)
    with conn:
        _mk_run(conn)
    yield conn, events_path(tmp_path), tmp_path
    conn.close()


def _state(conn, iid):
    return conn.execute("SELECT state FROM item WHERE id = ?", (iid,)).fetchone()[0]


def _row(conn, iid, *cols):
    return conn.execute(
        f"SELECT {', '.join(cols)} FROM item WHERE id = ?", (iid,)
    ).fetchone()


def _run_to_verifying(conn, path, iid, *, now=NOW):
    """ready → running → verifying with one open attempt; return attempt id."""
    queue.claim(conn, path, iid, claim_id=f"c_{iid}_{now}", now=now)
    aid = queue.start_attempt(conn, path, iid, started_at=now)
    queue.start_verifying(conn, path, iid, reason="work done")
    return aid


class TestPromotion:
    def test_pending_promotes_only_when_all_deps_done(self, db):
        conn, path, _ = db
        with conn:
            _mk_item(conn, "i_a", 0, state="done")
            _mk_item(conn, "i_b", 1, state="pending")
            _mk_item(conn, "i_c", 2, deps=("i_a", "i_b"))
            _mk_item(conn, "i_d", 3, deps=("i_a",))
            _freeze(conn)
        promoted = queue.promote_ready(conn, path, RUN_ID)
        # i_c waits on i_b (pending); i_b and i_d have their deps satisfied.
        assert promoted == ["i_b", "i_d"]
        assert _state(conn, "i_c") == "pending"

    def test_sticky_block_does_not_auto_clear_28712(self, db):
        conn, path, _ = db
        with conn:
            _mk_item(conn, "i_a", 0, state="done")
            _mk_item(conn, "i_b", 1, state="ready", deps=("i_a",))
            _freeze(conn)
        queue.claim(conn, path, "i_b", claim_id="c_1", now=NOW)
        queue.block(
            conn, path, "i_b", kind="sticky", reason="needs a credential",
            owed="ANTHROPIC_API_KEY",
        )
        # All deps are done, yet promotion must not touch a sticky block.
        assert queue.promote_ready(conn, path, RUN_ID) == []
        assert _row(conn, "i_b", "state", "block_kind") == ("blocked", "sticky")
        # Only an explicit unblock recovers it.
        queue.unblock(conn, path, "i_b", reason="credential provided")
        assert _row(conn, "i_b", "state", "block_kind", "block_reason") == (
            "ready", None, None,
        )

    def test_at_failure_limit_not_promoted_35072(self, db):
        conn, path, _ = db
        with conn:
            _mk_item(conn, "i_a", 0, state="done")
            _mk_item(
                conn, "i_b", 1, state="blocked", deps=("i_a",),
                block_kind="dependency", block_reason="retries exhausted",
                consecutive_failures=2,
            )
            _freeze(conn)
        # Deps satisfied, but the item sits at the default limit (2): parked.
        assert queue.promote_ready(conn, path, RUN_ID) == []
        assert _state(conn, "i_b") == "blocked"
        # The limit resolves through the one resolver: raise it and promotion
        # agrees; the counter itself was never touched by promotion.
        assert queue.promote_ready(conn, path, RUN_ID, default_max_retries=5) == [
            "i_b"
        ]
        assert _row(conn, "i_b", "state", "consecutive_failures") == ("ready", 2)

    def test_item_max_retries_overrides_default(self, db):
        conn, path, _ = db
        with conn:
            _mk_item(
                conn, "i_a", 0, state="blocked", block_kind="dependency",
                block_reason="x", consecutive_failures=2, max_retries=5,
            )
            _freeze(conn)
        assert effective_max_retries(5) == 5
        assert effective_max_retries(None) == queue.DEFAULT_MAX_RETRIES
        assert queue.promote_ready(conn, path, RUN_ID) == ["i_a"]

    def test_dependency_block_auto_clears_when_deps_land(self, db):
        conn, path, _ = db
        with conn:
            _mk_item(conn, "i_a", 0, state="pending")
            _mk_item(
                conn, "i_b", 1, state="blocked", deps=("i_a",),
                block_kind="dependency", block_reason="waiting on i_a",
                consecutive_failures=1,
            )
            _freeze(conn)
        assert queue.promote_ready(conn, path, RUN_ID) == ["i_a"]
        assert _state(conn, "i_b") == "blocked"
        with conn:
            conn.execute("UPDATE item SET state = 'done' WHERE id = 'i_a'")
        assert queue.promote_ready(conn, path, RUN_ID) == ["i_b"]
        # Promotion cleared the block, not the counter (#35072).
        assert _row(conn, "i_b", "state", "block_kind", "consecutive_failures") == (
            "ready", None, 1,
        )
        cleared = [e for e in read_events(path) if e["type"] == "blocked.cleared"]
        assert cleared[-1]["data"] == {
            "block_kind": "dependency", "reason": "waiting on i_a", "owed": None,
        }


class TestClaims:
    def test_claim_takes_ready_item(self, db):
        conn, path, _ = db
        with conn:
            _mk_item(conn, "i_a", 0, state="ready")
            _freeze(conn)
        queue.claim(conn, path, "i_a", claim_id="c_1", now=NOW)
        assert _row(conn, "i_a", "state", "claim_id", "heartbeat_at") == (
            "running", "c_1", NOW,
        )
        claimed = [e for e in read_events(path) if e["type"] == "item.claimed"]
        assert claimed[0]["data"] == {"claim_id": "c_1", "prior_heartbeat_at": None}

    def test_claim_non_ready_is_invalid(self, db):
        conn, path, _ = db
        with conn:
            _mk_item(conn, "i_a", 0, state="pending")
            _mk_item(conn, "i_b", 1, state="done")
            _freeze(conn)
        with pytest.raises(InvalidTransition):
            queue.claim(conn, path, "i_a", claim_id="c_1", now=NOW)
        with pytest.raises(InvalidTransition):
            queue.claim(conn, path, "i_b", claim_id="c_1", now=NOW)

    def test_heartbeat_refreshes_and_checks_claim(self, db):
        conn, path, _ = db
        with conn:
            _mk_item(conn, "i_a", 0, state="ready")
            _freeze(conn)
        queue.claim(conn, path, "i_a", claim_id="c_1", now=NOW)
        queue.heartbeat(conn, "i_a", claim_id="c_1", now=NOW + 60)
        assert _row(conn, "i_a", "heartbeat_at") == (NOW + 60,)
        with pytest.raises(ClaimMismatch):
            queue.heartbeat(conn, "i_a", claim_id="c_2", now=NOW + 90)

    def test_reclaim_stale_records_dead_attempt(self, db):
        conn, path, _ = db
        with conn:
            _mk_item(conn, "i_stale", 0, state="ready")
            _mk_item(conn, "i_fresh", 1, state="ready")
            _freeze(conn)
        queue.claim(conn, path, "i_stale", claim_id="c_dead", now=NOW)
        aid = queue.start_attempt(conn, path, "i_stale", started_at=NOW)
        queue.claim(conn, path, "i_fresh", claim_id="c_live", now=NOW + 500)

        assert queue.reclaim_stale(
            conn, path, RUN_ID, now=NOW + 600, ttl_s=300
        ) == ["i_stale"]
        assert _row(conn, "i_stale", "state", "claim_id", "heartbeat_at") == (
            "ready", None, None,
        )
        assert _state(conn, "i_fresh") == "running"
        outcome, ended = conn.execute(
            "SELECT outcome, ended_at FROM attempt WHERE id = ?", (aid,)
        ).fetchone()
        assert (outcome, ended) == ("reclaimed", NOW + 600)
        reclaimed = [e for e in read_events(path) if e["type"] == "item.reclaimed"]
        assert reclaimed[0]["item_id"] == "i_stale"
        assert reclaimed[0]["data"] == {
            "claim_id": "c_dead", "prior_heartbeat_at": NOW,
        }


class TestAttempts:
    def test_seq_monotonic_and_unique(self, db):
        conn, path, _ = db
        with conn:
            _mk_item(conn, "i_a", 0, state="ready")
            _freeze(conn)
        queue.claim(conn, path, "i_a", claim_id="c_1", now=NOW)
        a0 = queue.start_attempt(conn, path, "i_a", started_at=NOW)
        with pytest.raises(AttemptStillOpen):
            queue.start_attempt(conn, path, "i_a", started_at=NOW + 1)
        queue.end_attempt(conn, path, a0, ended_at=NOW + 5, outcome="failed")
        a1 = queue.start_attempt(conn, path, "i_a", started_at=NOW + 10)
        seqs = [
            s for (s,) in conn.execute(
                "SELECT seq FROM attempt WHERE item_id = 'i_a' ORDER BY seq"
            )
        ]
        assert seqs == [0, 1]
        assert (a0, a1) == (attempt_id("i_a", 0), attempt_id("i_a", 1))
        with pytest.raises(sqlite3.IntegrityError):
            with conn:
                conn.execute(
                    "INSERT INTO attempt (id, item_id, seq, started_at)"
                    " VALUES ('a_dup', 'i_a', 1, ?)",
                    (NOW,),
                )

    def test_completed_attempt_is_immutable(self, db):
        conn, path, _ = db
        with conn:
            _mk_item(conn, "i_a", 0, state="ready")
            _freeze(conn)
        queue.claim(conn, path, "i_a", claim_id="c_1", now=NOW)
        aid = queue.start_attempt(conn, path, "i_a", started_at=NOW)
        queue.end_attempt(
            conn, path, aid, ended_at=NOW + 5, outcome="failed", error="boom"
        )
        # The typed error, and beneath it the v4 trigger for raw SQL.
        with pytest.raises(AttemptAlreadyEnded):
            queue.end_attempt(conn, path, aid, ended_at=NOW + 9, outcome="ok")
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            with conn:
                conn.execute(
                    "UPDATE attempt SET outcome = 'ok' WHERE id = ?", (aid,)
                )
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            with conn:
                conn.execute("DELETE FROM attempt WHERE id = ?", (aid,))

    def test_end_attempt_computes_wall_ms(self, db):
        conn, path, _ = db
        with conn:
            _mk_item(conn, "i_a", 0, state="ready")
            _freeze(conn)
        queue.claim(conn, path, "i_a", claim_id="c_1", now=NOW)
        aid = queue.start_attempt(conn, path, "i_a", started_at=NOW)
        queue.end_attempt(
            conn, path, aid, ended_at=NOW + 7, outcome="ok", cost_usd=0.25
        )
        assert conn.execute(
            "SELECT wall_ms FROM attempt WHERE id = ?", (aid,)
        ).fetchone() == (7000,)
        ended = [e for e in read_events(path) if e["type"] == "attempt.ended"]
        assert ended[0]["data"] == {
            "seq": 0, "outcome": "ok", "wall_ms": 7000, "cost_usd": 0.25,
        }


class TestFailureBreaker:
    def test_counter_persists_until_success_clears_it(self, db):
        conn, path, _ = db
        with conn:
            _mk_item(conn, "i_a", 0, state="ready")
            _freeze(conn)

        # Failure 1 of 2: back to ready, counter persists across the cycle.
        aid = _run_to_verifying(conn, path, "i_a", now=NOW)
        assert queue.record_failure(
            conn, path, "i_a", aid, now=NOW + 5, error="test exploded"
        ) == "ready"
        assert _row(conn, "i_a", "state", "consecutive_failures") == ("ready", 1)

        # Failure 2 of 2: the breaker trips into blocked(dependency).
        aid = _run_to_verifying(conn, path, "i_a", now=NOW + 10)
        assert queue.record_failure(
            conn, path, "i_a", aid, now=NOW + 15, error="still exploding"
        ) == "blocked"
        state, kind, failures = _row(
            conn, "i_a", "state", "block_kind", "consecutive_failures"
        )
        assert (state, kind, failures) == ("blocked", "dependency", 2)
        raised = [e for e in read_events(path) if e["type"] == "blocked.raised"]
        assert raised[-1]["data"]["block_kind"] == "dependency"

        # #35072 organically: deps vacuously done, counter at limit — parked.
        assert queue.promote_ready(conn, path, RUN_ID) == []
        # Explicit unblock is an operator override; the counter still persists.
        queue.unblock(conn, path, "i_a", reason="operator retry")
        assert _row(conn, "i_a", "consecutive_failures") == (2,)

        # Success is the ONLY clear.
        aid = _run_to_verifying(conn, path, "i_a", now=NOW + 20)
        queue.record_success(conn, path, "i_a", aid, now=NOW + 25)
        assert _row(conn, "i_a", "state", "consecutive_failures") == ("done", 0)
        outcome = conn.execute(
            "SELECT outcome FROM attempt WHERE id = ?", (aid,)
        ).fetchone()
        assert outcome == ("ok",)

    def test_outcome_from_wrong_state_leaves_attempt_open(self, db):
        conn, path, _ = db
        with conn:
            _mk_item(conn, "i_a", 0, state="ready")
            _freeze(conn)
        queue.claim(conn, path, "i_a", claim_id="c_1", now=NOW)
        aid = queue.start_attempt(conn, path, "i_a", started_at=NOW)
        # Still running, never reached verifying: recording an outcome must
        # fail BEFORE the attempt is consumed — a completed attempt is
        # immutable (db v4), so ending it for a transition that then raises
        # would fabricate history no one can correct.
        with pytest.raises(InvalidTransition):
            queue.record_success(conn, path, "i_a", aid, now=NOW + 5)
        with pytest.raises(InvalidTransition):
            queue.record_failure(conn, path, "i_a", aid, now=NOW + 5, error="x")
        outcome, ended = conn.execute(
            "SELECT outcome, ended_at FROM attempt WHERE id = ?", (aid,)
        ).fetchone()
        assert (outcome, ended) == (None, None)
        assert _state(conn, "i_a") == "running"

    def test_failed_state_is_passed_through(self, db):
        conn, path, _ = db
        with conn:
            _mk_item(conn, "i_a", 0, state="ready")
            _freeze(conn)
        aid = _run_to_verifying(conn, path, "i_a")
        queue.record_failure(conn, path, "i_a", aid, now=NOW + 5, error="no")
        changes = [
            (e["data"]["from"], e["data"]["to"])
            for e in read_events(path)
            if e["type"] == "item.state_changed"
        ]
        # verifying → failed → ready: the failed state is recorded, not skipped.
        assert changes[-2:] == [("verifying", "failed"), ("failed", "ready")]


class TestEvents:
    def test_every_transition_emits_state_changed(self, db):
        conn, path, _ = db
        with conn:
            _mk_item(conn, "i_a", 0, state="pending")
            _freeze(conn)
        queue.promote_ready(conn, path, RUN_ID)
        aid = _run_to_verifying(conn, path, "i_a")
        queue.record_success(conn, path, "i_a", aid, now=NOW + 5)
        changes = [
            e for e in read_events(path) if e["type"] == "item.state_changed"
        ]
        assert [(e["data"]["from"], e["data"]["to"]) for e in changes] == [
            ("pending", "ready"),
            ("ready", "running"),
            ("running", "verifying"),
            ("verifying", "done"),
        ]
        assert all(
            e["item_id"] == "i_a" and e["data"]["reason"] for e in changes
        )

    def test_blocked_events_carry_payload_keys(self, db):
        conn, path, _ = db
        with conn:
            _mk_item(conn, "i_a", 0, state="ready")
            _freeze(conn)
        queue.claim(conn, path, "i_a", claim_id="c_1", now=NOW)
        queue.block(
            conn, path, "i_a", kind="sticky", reason="needs a human",
            owed="review the design",
        )
        raised = [e for e in read_events(path) if e["type"] == "blocked.raised"]
        assert raised[0]["data"] == {
            "block_kind": "sticky",
            "reason": "needs a human",
            "owed": "review the design",
        }


class TestEdgesAndAbandon:
    def test_invalid_edges_raise(self, db):
        conn, path, _ = db
        with conn:
            _mk_item(conn, "i_a", 0, state="pending")
            _mk_item(conn, "i_b", 1, state="done")
            _mk_item(conn, "i_c", 2, state="ready")
            _freeze(conn)
        with pytest.raises(InvalidTransition):  # pending → running
            queue.claim(conn, path, "i_a", claim_id="c", now=NOW)
        with pytest.raises(InvalidTransition):  # done → verifying
            queue.start_verifying(conn, path, "i_b", reason="x")
        with pytest.raises(NotBlocked):  # ready is not blocked
            queue.unblock(conn, path, "i_c", reason="x")
        with pytest.raises(InvalidTransition):  # ready → blocked not an edge
            queue.block(conn, path, "i_c", kind="sticky", reason="x")
        with pytest.raises(UnknownItem):
            queue.claim(conn, path, "i_missing", claim_id="c", now=NOW)

    def test_abandon_closed_run_refused(self, db):
        conn, path, _ = db
        with conn:
            _mk_item(
                conn, "i_a", 0, state="blocked", block_kind="sticky",
                block_reason="dead end",
            )
            _freeze(conn)
        with pytest.raises(ClosedRunAbandon):
            queue.abandon(conn, path, "i_a", reason="ruled out")
        assert _state(conn, "i_a") == "blocked"

    def test_abandon_open_run(self, db):
        conn, path, _ = db
        with conn:
            _mk_run(conn, "r_open00000000", mode="open")
            _mk_item(
                conn, "i_o", 0, run_id="r_open00000000", state="blocked",
                block_kind="sticky", block_reason="approach ruled out",
            )
            _freeze(conn)
        queue.abandon(conn, path, "i_o", reason="obstruction: no API surface")
        assert _state(conn, "i_o") == "abandoned"
        changes = [
            e for e in read_events(path) if e["type"] == "item.state_changed"
        ]
        assert changes[-1]["data"] == {
            "from": "blocked",
            "to": "abandoned",
            "reason": "obstruction: no API surface",
        }


class TestMigration:
    def test_v3_db_upgrades_in_place(self, tmp_path):
        path = db_path(tmp_path)
        path.parent.mkdir(parents=True)
        conn = sqlite3.connect(path)
        for version in (1, 2, 3):
            conn.executescript(_MIGRATIONS[version])
        conn.execute("PRAGMA user_version = 3")
        conn.commit()
        conn.close()

        conn = open_db(tmp_path)
        assert conn.execute("PRAGMA user_version").fetchone() == (SCHEMA_VERSION,)
        triggers = {
            name
            for (name,) in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'trigger'"
                " AND name LIKE 'trg_attempt%'"
            )
        }
        assert triggers == {"trg_attempt_no_delete", "trg_attempt_no_update_ended"}
        # the v5/v6 rebuilds widened the event-type CHECK (core-plan #16b,
        # core-plan-1b 1b-4).
        with conn:
            conn.execute(
                "INSERT INTO run (id, prompt, mode, goal, disposition, backend,"
                " model, started_at) VALUES ('r_mig000000000', 'p', 'closed',"
                " 'g', 'create', 'faux', 'faux-1', 0)"
            )
            conn.execute(
                "INSERT INTO event (run_id, seq, ts, type) VALUES"
                " ('r_mig000000000', 0, '2026-07-29T00:00:00.000Z', 'loop.heartbeat')"
            )
            conn.execute(
                "INSERT INTO event (run_id, seq, ts, type) VALUES"
                " ('r_mig000000000', 1, '2026-07-29T00:00:00.000Z', 'scope.exceeded')"
            )
        conn.close()

    def test_newer_version_refused(self, tmp_path):
        conn = open_db(tmp_path)
        conn.execute("PRAGMA user_version = 99")
        conn.commit()
        conn.close()
        with pytest.raises(RuntimeError, match="newer than supported"):
            open_db(tmp_path)
