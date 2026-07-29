"""Retries resume, never restart (1b-8, SPEC.md §4).

`[NullClaw]` completed a correct edit, its transport died, and its retry
restarted the task — an empty patch from a solved bug. Two guarantees pinned
here: anything **committed** survives every retry (``reset_worktree`` goes to
HEAD, which the mid-attempt commit is part of), and anything **written**
survives a transport-exhausted retry (the one retry class that skips the
reset — the tree is the model's own interrupted work, not debris). Every
other retry class still resets per §3: a failed or paused attempt's leftovers
could make the retry's verify pass spuriously.
"""

from __future__ import annotations

import sqlite3
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from build_harness import bounds, lifecycle, loop, queue
from build_harness.db import open_db
from build_harness.events import events_path
from build_harness.faux_backend import FauxBackend, text_response, tool_call_response
from build_harness.loop import StepPayload, StepResult
from build_harness.turn import TransientBackendError

RUN_ID = "r_1234567890ab"
ITEM = "i_aaaaaaaaaaaa"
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
    _git(root, "config", "user.name", "resume-test")
    _git(root, "config", "user.email", "resume-test@example.invalid")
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
            " started_at) VALUES (?, 'p', 'closed', 'build the thing', 'create',"
            " 'faux', 'faux-1', ?)",
            (RUN_ID, NOW),
        )
    yield conn, events_path(state)
    conn.close()


def _mk_item(conn: sqlite3.Connection, *, verify: tuple[str, ...]):
    with conn:
        conn.execute(
            "INSERT INTO item (id, run_id, ordinal, statement, kind, owner, state,"
            " consecutive_failures, frozen, created_at)"
            " VALUES (?, ?, 0, 'do the item', 'build', 'agent', 'ready', 0, 0, ?)",
            (ITEM, RUN_ID, NOW),
        )
        for index, command in enumerate(verify):
            conn.execute(
                "INSERT INTO verify_cmd (id, item_id, command, timeout_s)"
                " VALUES (?, ?, ?, 60)",
                (f"v_{ITEM}_{index}", ITEM, command),
            )
        # Freeze last: a frozen closed run's verify set is immutable (db v3).
        conn.execute("UPDATE item SET frozen = 1")


def _note(text: str) -> StepResult:
    return StepResult(
        text=text, tool_calls=0, requeries=0, transport_retries=0, usages=()
    )


def _attempts(conn):
    return conn.execute(
        "SELECT seq, outcome, error FROM attempt WHERE item_id = ? ORDER BY seq",
        (ITEM,),
    ).fetchall()


def _item_state(conn):
    return conn.execute(
        "SELECT state, consecutive_failures FROM item WHERE id = ?", (ITEM,)
    ).fetchone()


# --- the named scenario: a committed edit survives a failed-verify retry ------


@dataclass
class CommittingExecutor:
    """Attempt 1's EXECUTE commits a correct edit (delegate-style — a delegate
    may commit mid-step) and leaves uncommitted debris; the verify still fails
    because ``second.txt`` is missing. Attempt 2 writes it and passes."""

    root: Path
    attempt: int = 0

    def run_step(self, item_id: str, worktree: Path, payload: StepPayload) -> StepResult:
        if payload.step == "PREPARE":
            self.attempt += 1
            return _note("plan")
        if payload.step == "EXECUTE":
            if self.attempt == 1:
                (self.root / "kept.txt").write_text("solved\n", encoding="utf-8")
                _git(self.root, "add", "kept.txt")
                _git(self.root, "commit", "-q", "-m", "the correct edit")
                (self.root / "debris.txt").write_text("half-work\n", encoding="utf-8")
                return _note("committed kept.txt, ran out of road")
            (self.root / "second.txt").write_text("rest\n", encoding="utf-8")
            return _note("wrote second.txt")
        return _note("summary")


def test_committed_edit_survives_failed_retry_and_debris_does_not(repo, db):
    conn, path = db
    _mk_item(conn, verify=("test -f kept.txt && test -f second.txt",))
    executor = CommittingExecutor(root=repo)
    backend = FauxBackend(script=[])  # never consulted: the executor is fake

    first = loop.run_item(
        conn, path, ITEM, backend, repo, now=NOW, executor=executor
    )
    assert first == "ready"  # verify failed, retry 1/2
    assert (repo / "kept.txt").exists() and (repo / "debris.txt").exists()

    second = loop.run_item(
        conn, path, ITEM, backend, repo, now=NOW, executor=executor
    )
    assert second == "done"
    # NullClaw's bug, inverted: the committed edit is still at HEAD and in the
    # tree; the failed attempt's uncommitted debris was reset away (§3).
    assert (repo / "kept.txt").read_text(encoding="utf-8") == "solved\n"
    assert not (repo / "debris.txt").exists()
    shown = _git(repo, "show", "HEAD:kept.txt")
    assert shown == "solved\n"
    assert [(seq, outcome) for seq, outcome, _ in _attempts(conn)] == [
        (0, "failed"),
        (1, "ok"),
    ]


# --- transport exhaustion is a clean abandon, not a crash ---------------------


class DyingBackend:
    """Serve the script for ``survive`` complete() calls, then raise
    ``TransientBackendError`` forever — the transport dying mid-item."""

    def __init__(self, inner: FauxBackend, survive: int):
        self.inner = inner
        self.survive = survive
        self.calls = 0

    def complete(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
    ):
        self.calls += 1
        if self.calls > self.survive:
            raise TransientBackendError("SSE stream died")
        return self.inner.complete(messages, tools)


def test_transport_exhaustion_releases_cleanly(repo, db):
    conn, path = db
    _mk_item(conn, verify=("test -f out.txt",))
    backend = DyingBackend(FauxBackend(script=[]), survive=0)
    naps: list[float] = []

    state = loop.run_item(
        conn, path, ITEM, backend, repo, now=NOW, sleep=naps.append
    )

    assert state == "transport_exhausted"
    # The bounded backoff ran its full ladder before giving up (§4 rung 1).
    assert naps == [
        min(2.0**n, 30.0) for n in range(bounds.MAX_TRANSPORT_RETRIES)
    ]
    # A clean abandon: claim released, counter untouched — weather is never a
    # failure — and the one attempt row carries the distinguishing reason.
    assert _item_state(conn) == ("ready", 0)
    attempts = _attempts(conn)
    assert len(attempts) == 1
    _, outcome, error = attempts[0]
    assert outcome == "abandoned"
    assert error.startswith(loop.TRANSPORT_EXHAUSTED)


# --- NullClaw fixed end-to-end: written work survives, resume completes -------


def test_written_work_survives_transport_death_and_resume_completes(repo, db, state):
    conn, path = db
    _mk_item(conn, verify=("test -f out.txt",))
    # PREPARE answers, EXECUTE's first send writes out.txt via tool call, then
    # the transport dies before EXECUTE can conclude: survive exactly 2 calls.
    dying = DyingBackend(
        FauxBackend(
            script=[
                text_response("plan: write out.txt"),
                tool_call_response(
                    [("write_file", {"path": "out.txt", "content": "solved\n"})]
                ),
            ]
        ),
        survive=2,
    )
    first = loop.run_item(
        conn, path, ITEM, dying, repo, now=NOW, sleep=lambda _: None
    )
    assert first == "transport_exhausted"
    assert (repo / "out.txt").read_text(encoding="utf-8") == "solved\n"

    # The weather clears; resume takes no arguments — the queue knows (§7).
    healed = FauxBackend(
        script=[
            text_response("plan: out.txt is already written"),
            text_response("nothing to do; the work survived"),
            text_response("summary: resumed and finished"),
            # Run-end DOC AUDIT (1b-13): found nothing.
            tool_call_response([("emit_audit", {"findings": []})]),
        ]
    )
    status = lifecycle.resume(
        conn, path, RUN_ID, healed, repo, now=NOW + 60, control_root=state
    )

    # The retry resumed the written tree — no reset — and the surviving
    # out.txt is what made the verify pass: the healed script writes nothing.
    assert status == "goal_verified"
    assert (repo / "out.txt").read_text(encoding="utf-8") == "solved\n"
    assert _item_state(conn) == ("done", 0)
    outcomes = [(seq, outcome) for seq, outcome, _ in _attempts(conn)]
    assert outcomes == [(0, "abandoned"), (1, "ok")]


def test_commit_step_exhaustion_releases_from_verifying(repo, db):
    conn, path = db
    _mk_item(conn, verify=("test -f out.txt",))
    # Survive PREPARE (1), EXECUTE's tool call + conclusion (2) — die on the
    # COMMIT step's send, which runs with the item already in 'verifying'.
    dying = DyingBackend(
        FauxBackend(
            script=[
                text_response("plan: write out.txt"),
                tool_call_response(
                    [("write_file", {"path": "out.txt", "content": "solved\n"})]
                ),
                text_response("wrote out.txt"),
            ]
        ),
        survive=3,
    )
    state = loop.run_item(
        conn, path, ITEM, dying, repo, now=NOW, sleep=lambda _: None
    )
    assert state == "transport_exhausted"
    assert _item_state(conn) == ("ready", 0)
    (_, outcome, error), = _attempts(conn)
    assert outcome == "abandoned"
    assert error.startswith(loop.TRANSPORT_EXHAUSTED)


# --- §3 still holds: every non-transport retry resets -------------------------


@dataclass
class PausingControl:
    """Answer 'pause' on the first poll, then nothing."""

    polled: int = 0

    def __call__(self) -> str | None:
        self.polled += 1
        return "pause" if self.polled == 1 else None


def test_pause_abandoned_retry_still_resets(repo, db):
    conn, path = db
    _mk_item(conn, verify=("true",))
    happy = FauxBackend(
        script=[
            text_response("plan"),
            text_response("nothing to write"),
            text_response("summary"),
        ]
    )

    paused = loop.run_item(
        conn, path, ITEM, happy, repo, now=NOW, control=PausingControl()
    )
    assert paused == "paused"
    (_, outcome, error), = _attempts(conn)
    assert (outcome, error) == ("abandoned", "pause requested")

    # An interrupted tree is not a transport-abandoned tree: debris left
    # behind a pause is reset away on the retry ('pause requested' does not
    # carry the transport prefix).
    (repo / "debris.txt").write_text("half-work\n", encoding="utf-8")
    resumed = loop.run_item(conn, path, ITEM, happy, repo, now=NOW + 60)
    assert resumed == "done"
    assert not (repo / "debris.txt").exists()


def test_transport_abandon_release_reason_is_distinguishable():
    # The two abandon classes share SCHEMA.md's outcome vocabulary — the
    # reason prefix is the entire discriminator, so pin it.
    assert loop.TRANSPORT_EXHAUSTED == "transport exhausted"
    assert not "pause requested".startswith(loop.TRANSPORT_EXHAUSTED)


def test_release_still_refuses_non_running_states(db):
    conn, path = db
    _mk_item(conn, verify=("true",))
    with pytest.raises(queue.InvalidTransition):
        queue.release(conn, path, ITEM, now=NOW, reason="not held")
