"""Claim expiry (core-plan-1b 1b-11, SPEC.md §3): heartbeats and reclaim.

The contract under test: a running claim heartbeats at every step boundary it
survives, so a live worker is never mistaken for a dead one; a restarted
driver reclaims only claims whose heartbeat has outlived the TTL; the dead
attempt is ended ``outcome='reclaimed'`` — an unsuccessful attempt on the
record, never silently discarded (SCHEMA.md's CHECK vocabulary keeps
``reclaimed`` distinct from ``failed`` precisely so the record says *why*);
and the retry runs against a worktree reset to the last item commit, not the
dead process's debris.

Granularity note, accepted by design: beats land after PREPARE and EXECUTE
only. COMMIT runs in ``verifying``, a state the reclaim scan never touches
(and ``queue.heartbeat`` rejects), and a delegate step owns its interior
(SPEC.md §16), so the step boundary is the finest truthful beat.
"""

from __future__ import annotations

import itertools
import subprocess

import pytest

from build_harness import lifecycle, loop, queue
from build_harness.db import open_db
from build_harness.events import events_path, read_events
from build_harness.faux_backend import FauxBackend, text_response, tool_call_response

RUN_ID = "r_claimexpiry1"
NOW = 1_753_747_200


def _git(root, *args):
    return subprocess.run(
        ["git", "-C", str(root), *args], capture_output=True, text=True, check=True
    ).stdout


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-q")
    _git(root, "config", "user.name", "claim-expiry-test")
    _git(root, "config", "user.email", "claim-expiry-test@example.invalid")
    _git(root, "config", "commit.gpgsign", "false")
    (root / "README.md").write_text("hello repo\n", encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "initial")
    return root


@pytest.fixture
def state(tmp_path):
    return tmp_path / "state"


@pytest.fixture
def db(state):
    conn = open_db(state)
    with conn:
        conn.execute(
            "INSERT INTO run (id, prompt, mode, goal, disposition, backend, model,"
            " preset, started_at) VALUES (?, 'p', 'closed', 'build the thing',"
            " 'create', 'faux', 'faux-1', 'full', ?)",
            (RUN_ID, NOW),
        )
    yield conn, events_path(state)
    conn.close()


def _mk_item(conn, iid, *, ordinal=0, verify=("test -f out1.txt",)):
    """Insert one ready item; verify rows land before the freeze (db trigger
    makes verify immutable on frozen items)."""
    with conn:
        conn.execute(
            "INSERT INTO item (id, run_id, ordinal, statement, kind, owner, state,"
            " consecutive_failures, frozen, created_at)"
            " VALUES (?, ?, ?, ?, 'build', 'agent', 'ready', 0, 0, ?)",
            (iid, RUN_ID, ordinal, f"do {iid}", NOW),
        )
        for index, command in enumerate(verify):
            conn.execute(
                "INSERT INTO verify_cmd (id, item_id, command, timeout_s)"
                " VALUES (?, ?, ?, 60)",
                (f"v_{iid}_{index}", iid, command),
            )
        conn.execute("UPDATE item SET frozen = 1")


ITEM = "i_cccccccccccc"


def _item_script():
    """PREPARE (note), EXECUTE (write + note), COMMIT (summary)."""
    return [
        text_response("plan: write out1.txt"),
        tool_call_response(
            [("write_file", {"path": "out1.txt", "content": "built 1\n"})]
        ),
        text_response("wrote out1.txt"),
        text_response("summary: out1.txt added"),
    ]


def _audit_ok() -> list:
    """Run-end DOC AUDIT (1b-13): one emit_audit reply, found nothing."""
    return [tool_call_response([("emit_audit", {"findings": []})])]


def _item_row(conn):
    return conn.execute(
        "SELECT state, claim_id, heartbeat_at FROM item WHERE id = ?", (ITEM,)
    ).fetchone()


def _attempts(conn):
    return conn.execute(
        "SELECT seq, outcome, ended_at FROM attempt WHERE item_id = ? ORDER BY seq",
        (ITEM,),
    ).fetchall()


@pytest.fixture
def beat_spy(monkeypatch):
    """Record every queue.heartbeat call while still performing it."""
    calls: list[tuple[str, str, int]] = []
    real = queue.heartbeat

    def spy(conn, item_id, *, claim_id, now):
        calls.append((item_id, claim_id, now))
        return real(conn, item_id, claim_id=claim_id, now=now)

    monkeypatch.setattr(queue, "heartbeat", spy)
    return calls


class TestHeartbeatsOnRunning:
    def test_advancing_clock_beats_each_running_step(self, db, repo, beat_spy):
        """One beat per step that ran in ``running``: PREPARE and EXECUTE.
        Each beat carries the item's claim and a fresh clock reading."""
        conn, path = db
        _mk_item(conn, ITEM)
        ticker = itertools.count(NOW + 10, 10)
        state = loop.run_item(
            conn,
            path,
            ITEM,
            FauxBackend(script=_item_script()),
            repo,
            now=NOW,
            clock=lambda: next(ticker),
        )
        assert state == "done"
        # Two beats, each reading the clock afresh and each later than the
        # last. Asserting the exact stamps would pin how many times the loop
        # reads the clock, which is incidental — and pinning an incidental
        # constant is what cost an item on the first real run
        # (notes/first-real-run.md).
        assert [item for (item, _, _) in beat_spy] == [ITEM, ITEM]
        assert [cid for (_, cid, _) in beat_spy] == [f"loop-{ITEM}"] * 2
        stamps = [n for (_, _, n) in beat_spy]
        assert stamps[0] > NOW, "first beat did not read the live clock"
        assert stamps[1] > stamps[0], "beats did not advance"

    def test_beat_refreshes_the_row(self, db):
        """The wired call is the real one: a beat moves ``heartbeat_at`` past
        the claim-time value on a running row."""
        conn, path = db
        _mk_item(conn, ITEM)
        queue.claim(conn, path, ITEM, claim_id="c_live", now=NOW)
        assert _item_row(conn) == ("running", "c_live", NOW)
        queue.heartbeat(conn, ITEM, claim_id="c_live", now=NOW + 120)
        assert _item_row(conn) == ("running", "c_live", NOW + 120)

    def test_default_clock_beats_with_frozen_now(self, db, repo, beat_spy):
        """``clock=None`` still beats — with the frozen ``now``, the closed
        replay's whole notion of time. Nothing raises, nothing drifts."""
        conn, path = db
        _mk_item(conn, ITEM)
        state = loop.run_item(
            conn, path, ITEM, FauxBackend(script=_item_script()), repo, now=NOW
        )
        assert state == "done"
        assert [n for (_, _, n) in beat_spy] == [NOW, NOW]

    def test_run_loop_forwards_the_clock(self, db, repo, state, beat_spy):
        """The driver threads ``clock`` down to every ``run_item``."""
        conn, path = db
        _mk_item(conn, ITEM)
        ticker = itertools.count(NOW + 1)
        status = lifecycle.run_loop(
            conn,
            path,
            RUN_ID,
            FauxBackend(script=_item_script() + _audit_ok()),
            repo,
            now=NOW,
            control_root=state,
            clock=lambda: next(ticker),
        )
        assert status == "goal_verified"
        stamps = [n for (_, _, n) in beat_spy]
        assert len(stamps) == 2, stamps
        assert stamps[0] > NOW, "run_loop did not forward the live clock"
        assert stamps[1] > stamps[0], "beats did not advance"


class TestReclaimOnRestart:
    def _seed_dead_worker(self, conn, path, *, dead_since):
        """An item left ``running`` with an open attempt — process death, no
        cooperative shutdown of any kind."""
        _mk_item(conn, ITEM)
        queue.claim(conn, path, ITEM, claim_id="c_dead", now=dead_since)
        queue.start_attempt(conn, path, ITEM, started_at=dead_since)

    def test_stale_claim_reclaimed_and_rerun_to_done(self, db, repo, state):
        conn, path = db
        dead_since = NOW - 3600
        self._seed_dead_worker(conn, path, dead_since=dead_since)

        status = lifecycle.run_loop(
            conn,
            path,
            RUN_ID,
            FauxBackend(script=_item_script() + _audit_ok()),
            repo,
            now=NOW,
            control_root=state,
        )
        assert status == "goal_verified"
        # The dead attempt is on the record — ended, outcome 'reclaimed',
        # never silently discarded — and the fresh attempt earned the tick.
        assert _attempts(conn) == [(0, "reclaimed", NOW), (1, "ok", NOW)]
        events = [e for e in read_events(path) if e["type"] == "item.reclaimed"]
        assert len(events) == 1
        assert events[0]["data"]["claim_id"] == "c_dead"
        assert events[0]["data"]["prior_heartbeat_at"] == dead_since
        assert _item_row(conn)[0] == "done"

    def test_fresh_claim_is_honoured(self, db, repo, state):
        """A heartbeat inside the TTL is a live worker — the restarted driver
        must not steal it. It sees nothing ready and reports blocked; a
        restart inside the TTL looks stalled, by design (SPEC.md §3)."""
        conn, path = db
        beat_at = NOW - lifecycle.CLAIM_TTL_S + 1
        self._seed_dead_worker(conn, path, dead_since=beat_at)

        status = lifecycle.run_loop(
            conn,
            path,
            RUN_ID,
            FauxBackend(script=[]),
            repo,
            now=NOW,
            control_root=state,
        )
        assert status == "blocked"
        assert _item_row(conn) == ("running", "c_dead", beat_at)
        assert [outcome for (_, outcome, _) in _attempts(conn)] == [None]

    def test_worktree_reset_to_last_commit_before_retry(self, db, repo, state):
        """The dead process's half-written tree — untracked debris AND a
        mangled tracked file — is discarded before the retry runs."""
        conn, path = db
        self._seed_dead_worker(conn, path, dead_since=NOW - 3600)
        (repo / "debris.txt").write_text("half-done\n", encoding="utf-8")
        (repo / "README.md").write_text("mangled by dead worker\n", encoding="utf-8")

        status = lifecycle.run_loop(
            conn,
            path,
            RUN_ID,
            FauxBackend(script=_item_script() + _audit_ok()),
            repo,
            now=NOW,
            control_root=state,
        )
        assert status == "goal_verified"
        assert not (repo / "debris.txt").exists()
        assert (repo / "README.md").read_text(encoding="utf-8") == "hello repo\n"
        # and the retry's own work stands, committed on top of the reset tree.
        assert (repo / "out1.txt").exists()
