"""Lifecycle verbs (core-plan #16): stop / pause / resume / kill.

The core-plan verify contract: pause releases its claim; resume takes no
arguments and continues from queue state; a killed run's claim is reclaimed
on next start with the dead attempt recorded. Plus SPEC.md §7's stop ("finish
the current item, commit it, exit") and the SCHEMA.md §1 rule that only
``goal_verified`` / ``operator_stopped`` ever end a run — pause, kill, budget
exhaustion and blocked queues leave the row open.

Mid-item verbs are injected the way an operator would inject them: a backend
subclass writes the control file while a step's session is in flight.
"""

from __future__ import annotations

import sqlite3
import subprocess
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import pytest

from build_harness import bounds, lifecycle, queue
from build_harness.db import open_db
from build_harness.events import events_path, read_events
from build_harness.faux_backend import FauxBackend, text_response, tool_call_response

RUN_ID = "r_1234567890ab"
NOW = 1_753_747_200


def _git(root, *args):
    return subprocess.run(
        ["git", "-C", str(root), *args], capture_output=True, text=True, check=True
    ).stdout


def _commit_count(root):
    return int(_git(root, "rev-list", "--count", "HEAD").strip())


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-q")
    _git(root, "config", "user.name", "lifecycle-test")
    _git(root, "config", "user.email", "lifecycle-test@example.invalid")
    _git(root, "config", "commit.gpgsign", "false")
    (root / "README.md").write_text("hello repo\n", encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "initial")
    return root


@pytest.fixture
def state(tmp_path):
    """State dir beside the repo, so git add -A never sweeps harness state."""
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


def _mk_item(
    conn: sqlite3.Connection,
    iid: str,
    *,
    ordinal: int,
    state: str = "ready",
    verify: tuple[str, ...] = (),
    freeze: bool = True,
):
    """Insert one item; freezes the checklist unless told a sibling follows —
    a frozen closed run takes no new items (db trigger), so multi-item
    fixtures insert first and freeze last."""
    with conn:
        conn.execute(
            "INSERT INTO item (id, run_id, ordinal, statement, kind, owner, state,"
            " consecutive_failures, frozen, created_at)"
            " VALUES (?, ?, ?, ?, 'build', 'agent', ?, 0, 0, ?)",
            (iid, RUN_ID, ordinal, f"do {iid}", state, NOW),
        )
        for index, command in enumerate(verify):
            conn.execute(
                "INSERT INTO verify_cmd (id, item_id, command, timeout_s)"
                " VALUES (?, ?, ?, 60)",
                (f"v_{iid}_{index}", iid, command),
            )
    if freeze:
        with conn:
            conn.execute("UPDATE item SET frozen = 1")


def _item_script(n: int) -> list:
    """PREPARE (note), EXECUTE (write + note), COMMIT (summary): 4 responses."""
    return [
        text_response(f"plan: write out{n}.txt"),
        tool_call_response(
            [("write_file", {"path": f"out{n}.txt", "content": f"built {n}\n"})]
        ),
        text_response(f"wrote out{n}.txt"),
        text_response(f"summary: out{n}.txt added"),
    ]


def _audit_ok() -> list:
    """Run-end DOC AUDIT (1b-13): one emit_audit reply, found nothing."""
    return [tool_call_response([("emit_audit", {"findings": []})])]


def _two_item_run(conn):
    _mk_item(
        conn, "i_aaaaaaaaaaaa", ordinal=0, verify=("test -f out1.txt",), freeze=False
    )
    _mk_item(conn, "i_bbbbbbbbbbbb", ordinal=1, verify=("test -f out2.txt",))


def _item_row(conn, iid):
    return conn.execute(
        "SELECT state, claim_id, heartbeat_at FROM item WHERE id = ?", (iid,)
    ).fetchone()


def _run_row(conn):
    return conn.execute(
        "SELECT ended_at, end_reason FROM run WHERE id = ?", (RUN_ID,)
    ).fetchone()


def _attempts(conn, iid):
    return conn.execute(
        "SELECT seq, outcome FROM attempt WHERE item_id = ? ORDER BY seq", (iid,)
    ).fetchall()


def _events_of(path, type_):
    return [e for e in read_events(path) if e["type"] == type_]


@dataclass
class TriggerBackend(FauxBackend):
    """Fires ``action`` when the call with index ``trigger_at`` arrives.

    How an operator verb lands mid-item in a test: the control file appears
    while a step's session is in flight, exactly as a detached ``harness
    pause`` would make it appear.
    """

    trigger_at: int = -1
    action: Callable[[], None] = field(default=lambda: None)

    def complete(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
    ):
        if len(self.calls) == self.trigger_at:
            self.action()
        return super().complete(messages, tools)


# --- control plane ----------------------------------------------------------


class TestControlFile:
    def test_request_read_clear_roundtrip(self, state):
        assert lifecycle.read_control(state) is None
        lifecycle.request_pause(state)
        assert lifecycle.read_control(state) == "pause"
        lifecycle.request_stop(state)  # later verb overwrites, never appends
        assert lifecycle.read_control(state) == "stop"
        lifecycle.clear_control(state)
        assert lifecycle.read_control(state) is None
        lifecycle.clear_control(state)  # idempotent on a missing file

    def test_garbage_verb_is_loud(self, state):
        path = lifecycle.control_path(state)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("restart\n", encoding="utf-8")
        with pytest.raises(lifecycle.UnknownControlVerb):
            lifecycle.read_control(state)


# --- pause / resume ---------------------------------------------------------


class TestPauseResume:
    def test_pause_mid_item_releases_claim(self, db, repo, state):
        """Control flips during PREPARE; honored before EXECUTE runs."""
        conn, path = db
        _mk_item(conn, "i_aaaaaaaaaaaa", ordinal=0, verify=("test -f out1.txt",))
        backend = TriggerBackend(
            script=[text_response("plan: write out1.txt")],
            trigger_at=0,
            action=lambda: lifecycle.request_pause(state),
        )
        status = lifecycle.run_loop(
            conn, path, RUN_ID, backend, repo, now=NOW, control_root=state
        )
        assert status == "paused"
        # pause releases its claim: back to ready, claim columns NULL.
        assert _item_row(conn, "i_aaaaaaaaaaaa") == ("ready", None, None)
        assert _attempts(conn, "i_aaaaaaaaaaaa") == [(0, "abandoned")]
        # the run row stays open, the verb is consumed, nothing was committed.
        assert _run_row(conn) == (None, None)
        assert lifecycle.read_control(state) is None
        assert _commit_count(repo) == 1

    def test_resume_takes_no_arguments_and_completes(self, db, repo, state):
        conn, path = db
        _mk_item(conn, "i_aaaaaaaaaaaa", ordinal=0, verify=("test -f out1.txt",))
        paused = lifecycle.run_loop(
            conn,
            path,
            RUN_ID,
            TriggerBackend(
                script=[text_response("plan: write out1.txt")],
                trigger_at=0,
                action=lambda: lifecycle.request_pause(state),
            ),
            repo,
            now=NOW,
            control_root=state,
        )
        assert paused == "paused"
        # resume: run id and wiring only — no item, no step, no checkpoint.
        status = lifecycle.resume(
            conn,
            path,
            RUN_ID,
            FauxBackend(script=_item_script(1) + _audit_ok()),
            repo,
            now=NOW + 60,
            control_root=state,
        )
        assert status == "goal_verified"
        assert _item_row(conn, "i_aaaaaaaaaaaa")[0] == "done"
        # the paused item re-ran from a fresh attempt, not the abandoned one.
        assert _attempts(conn, "i_aaaaaaaaaaaa") == [(0, "abandoned"), (1, "ok")]
        assert _run_row(conn) == (NOW + 60, "goal_verified")
        # run.started exactly once across pause + resume; one run.ended.
        assert len(_events_of(path, "run.started")) == 1
        ended = _events_of(path, "run.ended")
        assert len(ended) == 1
        assert ended[0]["data"] == {
            "end_reason": "goal_verified",
            "items_done": 1,
            "items_total": 1,
        }


# --- kill -------------------------------------------------------------------


class TestKill:
    def test_killed_claim_reclaimed_on_next_start(self, db, repo, state):
        """Kill is process death: running item, open attempt, stale heartbeat,
        no cooperative shutdown of any kind — next start recovers it."""
        conn, path = db
        _mk_item(conn, "i_aaaaaaaaaaaa", ordinal=0, verify=("test -f out1.txt",))
        killed_at = NOW - 3600
        queue.claim(conn, path, "i_aaaaaaaaaaaa", claim_id="c_dead", now=killed_at)
        queue.start_attempt(conn, path, "i_aaaaaaaaaaaa", started_at=killed_at)
        # the dead process also left half-written work in the tree.
        (repo / "debris.txt").write_text("half-done\n", encoding="utf-8")

        status = lifecycle.run_loop(
            conn,
            path,
            RUN_ID,
            FauxBackend(script=_item_script(1) + _audit_ok()),
            repo,
            now=NOW,
            control_root=state,
        )
        assert status == "goal_verified"
        # dead attempt recorded, never silently discarded; fresh attempt ticked.
        assert _attempts(conn, "i_aaaaaaaaaaaa") == [(0, "reclaimed"), (1, "ok")]
        reclaimed = _events_of(path, "item.reclaimed")
        assert len(reclaimed) == 1
        assert reclaimed[0]["data"]["claim_id"] == "c_dead"
        assert _item_row(conn, "i_aaaaaaaaaaaa")[0] == "done"
        # the retry started from the last commit, not the dead run's debris.
        assert not (repo / "debris.txt").exists()

    def test_fresh_heartbeat_is_not_reclaimed(self, db, repo, state):
        """A live claim inside the TTL is someone's work — never stolen."""
        conn, path = db
        _mk_item(conn, "i_aaaaaaaaaaaa", ordinal=0, verify=("test -f out1.txt",))
        queue.claim(conn, path, "i_aaaaaaaaaaaa", claim_id="c_live", now=NOW - 1)
        queue.start_attempt(conn, path, "i_aaaaaaaaaaaa", started_at=NOW - 1)
        status = lifecycle.run_loop(
            conn, path, RUN_ID, FauxBackend(script=[]), repo, now=NOW,
            control_root=state,
        )
        # nothing ready, nothing done: the driver reports blocked, runs nothing.
        assert status == "blocked"
        assert _item_row(conn, "i_aaaaaaaaaaaa") == ("running", "c_live", NOW - 1)


# --- stop -------------------------------------------------------------------


class TestStop:
    def test_stop_mid_item_finishes_and_commits_it(self, db, repo, state):
        conn, path = db
        _two_item_run(conn)
        backend = TriggerBackend(
            script=_item_script(1) + _audit_ok(),
            trigger_at=0,  # stop lands while item 1's PREPARE is in flight
            action=lambda: lifecycle.request_stop(state),
        )
        status = lifecycle.run_loop(
            conn, path, RUN_ID, backend, repo, now=NOW, control_root=state
        )
        assert status == "stopped"
        # item 1 finished AND committed; item 2 never started.
        assert _item_row(conn, "i_aaaaaaaaaaaa")[0] == "done"
        assert _commit_count(repo) == 2
        assert _item_row(conn, "i_bbbbbbbbbbbb")[0] == "ready"
        assert _attempts(conn, "i_bbbbbbbbbbbb") == []
        assert _run_row(conn) == (NOW, "operator_stopped")
        ended = _events_of(path, "run.ended")
        assert len(ended) == 1
        assert ended[0]["data"] == {
            "end_reason": "operator_stopped",
            "items_done": 1,
            "items_total": 2,
        }
        assert lifecycle.read_control(state) is None

    def test_stop_with_nothing_in_flight_ends_immediately(self, db, repo, state):
        conn, path = db
        _two_item_run(conn)
        lifecycle.request_stop(state)
        status = lifecycle.run_loop(
            conn, path, RUN_ID, FauxBackend(script=[]), repo, now=NOW,
            control_root=state,
        )
        assert status == "stopped"
        assert _run_row(conn) == (NOW, "operator_stopped")
        assert _attempts(conn, "i_aaaaaaaaaaaa") == []


# --- clean completion and halts that keep the run open ----------------------


class TestRunOutcomes:
    def test_clean_run_verifies_goal(self, db, repo, state):
        conn, path = db
        _two_item_run(conn)
        status = lifecycle.run_loop(
            conn,
            path,
            RUN_ID,
            FauxBackend(script=_item_script(1) + _item_script(2) + _audit_ok()),
            repo,
            now=NOW,
            control_root=state,
        )
        assert status == "goal_verified"
        assert _run_row(conn) == (NOW, "goal_verified")
        assert _commit_count(repo) == 3  # initial + one per item
        assert len(_events_of(path, "run.started")) == 1
        assert _events_of(path, "run.ended")[0]["data"]["items_done"] == 2

    def test_budget_exhausted_leaves_run_open_stop_ends_it(self, db, repo, state):
        conn, path = db
        # one item ⇒ budget ceil(1.5) = 2; two spent attempts exhaust it while
        # the item is still ready, so the next claim is refused.
        _mk_item(conn, "i_aaaaaaaaaaaa", ordinal=0, verify=("true",))
        assert bounds.iteration_budget(1) == 2
        with conn:
            for seq in range(2):
                conn.execute(
                    "INSERT INTO attempt (id, item_id, seq, started_at, ended_at,"
                    " outcome) VALUES (?, 'i_aaaaaaaaaaaa', ?, ?, ?, 'failed')",
                    (queue.attempt_id("i_aaaaaaaaaaaa", seq), seq, NOW, NOW),
                )
        status = lifecycle.run_loop(
            conn, path, RUN_ID, FauxBackend(script=[]), repo, now=NOW,
            control_root=state,
        )
        assert status == "budget_exhausted"
        assert _run_row(conn) == (None, None)  # a refusal, not an ending
        # the operator resolves the halt with stop — the run ends only then.
        lifecycle.request_stop(state)
        status = lifecycle.run_loop(
            conn, path, RUN_ID, FauxBackend(script=[]), repo, now=NOW + 60,
            control_root=state,
        )
        assert status == "stopped"
        assert _run_row(conn) == (NOW + 60, "operator_stopped")

    def test_all_blocked_returns_blocked_run_open(self, db, repo, state):
        conn, path = db
        _mk_item(conn, "i_aaaaaaaaaaaa", ordinal=0, state="blocked")
        with conn:
            conn.execute(
                "UPDATE item SET block_kind = 'sticky',"
                " block_reason = 'needs a credential' WHERE id = 'i_aaaaaaaaaaaa'"
            )
        status = lifecycle.run_loop(
            conn, path, RUN_ID, FauxBackend(script=[]), repo, now=NOW,
            control_root=state,
        )
        assert status == "blocked"
        assert _run_row(conn) == (None, None)

    def test_run_loop_refuses_ended_run(self, db, repo, state):
        conn, path = db
        _mk_item(conn, "i_aaaaaaaaaaaa", ordinal=0, state="done")
        lifecycle.end_run(conn, path, RUN_ID, end_reason="goal_verified", now=NOW)
        with pytest.raises(lifecycle.RunAlreadyEnded):
            lifecycle.run_loop(
                conn, path, RUN_ID, FauxBackend(script=[]), repo, now=NOW + 1,
                control_root=state,
            )
        with pytest.raises(lifecycle.RunAlreadyEnded):
            lifecycle.end_run(
                conn, path, RUN_ID, end_reason="operator_stopped", now=NOW + 1
            )

    def test_unknown_run_is_typed(self, db, repo, state):
        conn, path = db
        with pytest.raises(lifecycle.UnknownRun):
            lifecycle.run_loop(
                conn, path, "r_missing00000", FauxBackend(script=[]), repo,
                now=NOW, control_root=state,
            )
