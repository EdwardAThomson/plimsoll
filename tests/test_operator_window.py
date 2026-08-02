"""The operator's window on a running job, and the two ways it lied.

Both defects were found by watching real runs, and both have the same shape:
`progress` said something that had been true once and printed it as if it were
true now.

`r_b2c588921361` reported "5 of 17 done, blocked on #5" for six hours while it
was working through items 11 to 16. The EXHAUSTED banner had no currency
check, so the first time the queue ran dry was the last thing the window ever
said about that run. `_stall_is_current` had solved the same problem for the
stall banner, with its reasoning written out in its own docstring; exhaustion
never got the equivalent.

`r_6323a6e98c87` exhausted its queue and was told to go and read BLOCKED.md.
The file at that clone's root was the one inherited from the repository it was
cloned from, dated 2026-07-29, about an item that wanted an API key. Every
tree plimsoll drives is a clone of a repository that may already carry one,
and `r_8d33e3b4185c` hit it again with a BLOCKED.md dated four minutes before
the run started.

The tests named `test_control_*` are the ones that fail against the pre-fix
code (SPEC.md §3, amendment 2026-08-01: a test that passes against the unfixed
code is not evidence of a fix). Everything else here holds the directions that
must not move, which is the whole point of a currency check: the banner must
still fire while the run really is stuck, and a BLOCKED.md this run really did
write must still be handed over without comment.
"""

from __future__ import annotations

import pytest

from plimsoll import lifecycle, queue
from plimsoll.db import open_db
from plimsoll.events import append_event, events_path
from plimsoll.faux_backend import FauxBackend
from plimsoll.progress import render_progress

RUN_ID = "r_1234567890ab"
NOW = 1_753_747_200

DONE = "i_00000000000a"
PARKED = "i_00000000000b"
WAITING = "i_00000000000c"


@pytest.fixture
def env(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    conn = open_db(root)
    with conn:
        conn.execute(
            "INSERT INTO run (id, prompt, mode, goal, disposition, backend, model,"
            " preset, executor, started_at) VALUES (?, 'p', 'open', 'find out',"
            " 'create', 'faux', 'faux-1', 'full', 'delegate', ?)",
            (RUN_ID, NOW),
        )
    yield conn, events_path(root), root
    conn.close()


def _mk_item(conn, iid, *, ordinal, state, statement, reason=None):
    with conn:
        conn.execute(
            "INSERT INTO item (id, run_id, ordinal, statement, kind, owner, state,"
            " block_kind, block_reason, consecutive_failures, frozen, created_at)"
            " VALUES (?, ?, ?, ?, 'inquiry', 'agent', ?, ?, ?, ?, 0, ?)",
            (
                iid,
                RUN_ID,
                ordinal,
                statement,
                state,
                "dependency" if reason else None,
                reason,
                2 if reason else 0,
                NOW,
            ),
        )


def _exhaust(conn, path, root):
    """Drive the real exhaustion exit, never a hand-written event.

    One parked item, one dependent that can therefore never run: the shape of
    `r_f6dca96683df` and of every run that has hit this since. `lifecycle`
    emits `run.exhausted` and attempts BLOCKED.md itself, so what these tests
    read afterwards is what a run really leaves behind.
    """
    _mk_item(conn, DONE, ordinal=0, state="done", statement="scaffold")
    _mk_item(
        conn,
        PARKED,
        ordinal=1,
        state="blocked",
        statement="write AXES.md",
        reason="retry limit reached (2/2): verify failed (1)",
    )
    _mk_item(conn, WAITING, ordinal=2, state="pending", statement="compare the axes")
    with conn:
        conn.execute(
            "INSERT INTO item_dep (item_id, depends_on) VALUES (?, ?)",
            (WAITING, PARKED),
        )
        conn.execute("UPDATE item SET frozen = 1 WHERE run_id = ?", (RUN_ID,))
    assert (
        lifecycle.run_loop(
            conn, path, RUN_ID, FauxBackend(script=[]), root, now=NOW, control_root=root
        )
        == "blocked"
    )


class TestExhaustionCurrency:
    """The banner must go out when the queue has work again, and only then."""

    def test_control_a_resumed_run_stops_reporting_exhaustion(self, env):
        """r_b2c588921361, in miniature, and the assertion the run needed.

        The operator supplies what the parked item was owed and unblocks it —
        the real `queue.unblock`, the same call the CLI makes — and the queue
        has something to do again. Against the pre-fix code this fails: the
        banner was raised once and had no way of ever being lowered, so the
        window went on reporting a dead run through six hours of work.
        """
        conn, path, root = env
        _exhaust(conn, path, root)
        assert "EXHAUSTED" in render_progress(conn, now=NOW + 60)

        queue.unblock(conn, path, PARKED, reason="the missing key was supplied")
        queue.claim(conn, path, PARKED, claim_id="c_resumed", now=NOW + 120)

        report = render_progress(conn, now=NOW + 3600)
        assert "EXHAUSTED" not in report
        assert report.startswith(f"RUN {RUN_ID}")

    def test_a_run_still_out_of_runnable_work_still_says_so(self, env):
        """The direction that must not move. Exhaustion is terminal without
        intervention, and a banner that clears itself while the run is still
        stuck is a worse failure than the one being fixed here: the six hours
        r_b2c588921361 lost were noisy, but a run that goes quiet while dead
        is P6, the one unacceptable outcome."""
        conn, path, root = env
        _exhaust(conn, path, root)
        for at in (NOW + 60, NOW + 3600, NOW + 86_400):
            assert render_progress(conn, now=at).startswith("EXHAUSTED")

    def test_a_heartbeat_after_the_exhaustion_does_not_clear_it(self, env):
        """Something happening is not the queue having work. A detached loop
        beats on its way out, and beats are the most common thing on the
        stream, so "any later event" would have cleared this on nearly every
        run that raised it."""
        conn, path, root = env
        _exhaust(conn, path, root)
        append_event(conn, path, RUN_ID, "loop.heartbeat", data={"pid": 4242})
        assert render_progress(conn, now=NOW + 3600).startswith("EXHAUSTED")

    def test_free_text_ready_in_a_reason_does_not_clear_it(self, env):
        """SCHEMA.md §3 rule 3, on this consumer: match the `to` field, not a
        rendered line. A park whose reason happens to say "ready" is a park."""
        conn, path, root = env
        _exhaust(conn, path, root)
        append_event(
            conn,
            path,
            RUN_ID,
            "item.state_changed",
            item_id=WAITING,
            data={"from": "running", "to": "blocked", "reason": "no verify is ready"},
        )
        assert render_progress(conn, now=NOW + 3600).startswith("EXHAUSTED")

    def test_a_second_exhaustion_after_a_recovery_is_reported_again(self, env):
        """The reason this compares sequence numbers rather than latching a
        flag. A run can be unblocked, work, and run dry again, and the second
        time is as much news as the first."""
        conn, path, root = env
        _exhaust(conn, path, root)
        queue.unblock(conn, path, PARKED, reason="unblocked once")
        assert "EXHAUSTED" not in render_progress(conn, now=NOW + 120)

        with conn:
            conn.execute(
                "UPDATE item SET state = 'blocked', block_kind = 'sticky',"
                " block_reason = 'still unsatisfiable' WHERE id = ?",
                (PARKED,),
            )
        assert (
            lifecycle.run_loop(
                conn,
                path,
                RUN_ID,
                FauxBackend(script=[]),
                root,
                now=NOW + 240,
                control_root=root,
            )
            == "blocked"
        )
        assert render_progress(conn, now=NOW + 3600).startswith("EXHAUSTED")

    def test_an_ended_run_is_still_history_not_an_emergency(self, env):
        """Unchanged by the currency check, and worth pinning: `_alarms`
        returns early on a finished run, so neither reading of the stream can
        resurrect a banner on one."""
        conn, path, root = env
        _exhaust(conn, path, root)
        lifecycle.end_run(
            conn, path, RUN_ID, end_reason="operator_stopped", now=NOW + 10
        )
        assert "EXHAUSTED" not in render_progress(conn, now=NOW + 3600)
