"""A run that cannot continue says so, three ways, and `progress` leads with it.

Run `r_f6dca96683df` (2026-08-01) exhausted its queue thirty-five minutes into
a ten-item open run: one item's frozen verify was unsatisfiable, every
remaining item depended on it, and `lifecycle.run_loop` took its "nothing
ready, not everything done" exit. That exit returned the string `"blocked"` to
its caller and did nothing else. No event, no run-row change, no file. The
process exited and for nine and a half hours the only evidence was a
`progress` report that read as quiet rather than dead.

Three signals rather than one, because they fail independently and no single
one is a superset: the event is what a watcher tails, the run row is what
`progress` reads, and BLOCKED.md is the only one that survives an unreadable
database and the only one that says *what is owed*.

The negative controls carry the weight in this file. An alarm that fires on
healthy runs is wallpaper inside a day, and the banner sits above every other
line of the operator's only window, so "stays silent when it should" is the
property that keeps it worth reading.
"""

from __future__ import annotations

import json

import pytest

from plimsoll import blocked, lifecycle
from plimsoll.db import open_db
from plimsoll.events import events_path
from plimsoll.faux_backend import FauxBackend
from plimsoll.progress import render_progress

RUN_ID = "r_1234567890ab"
NOW = 1_753_747_200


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


def _mk_item(conn, iid, *, ordinal, state, statement="do the thing", reason=None):
    with conn:
        conn.execute(
            "INSERT INTO item (id, run_id, ordinal, statement, kind, owner, state,"
            " block_kind, block_reason, consecutive_failures, claim_id,"
            " heartbeat_at, frozen, created_at)"
            " VALUES (?, ?, ?, ?, 'inquiry', 'agent', ?, ?, ?, ?, ?, ?, 0, ?)",
            (
                iid,
                RUN_ID,
                ordinal,
                statement,
                state,
                "dependency" if reason else None,
                reason,
                2 if reason else 0,
                # The §1 invariant, enforced as a table CHECK: a running item
                # holds a claim and a heartbeat. Supplied rather than worked
                # around, so these rows are the shape the loop really writes.
                "c_test" if state == "running" else None,
                NOW if state == "running" else None,
                NOW,
            ),
        )


def _depends(conn, item_id, on):
    with conn:
        conn.execute(
            "INSERT INTO item_dep (item_id, depends_on) VALUES (?, ?)", (item_id, on)
        )


def _freeze(conn):
    """Items and deps go in, then the checklist freezes — PLAN's real order.

    The v3 triggers refuse dependency inserts on a frozen checklist, so a
    fixture that froze first would be testing a shape the planner cannot
    produce.
    """
    with conn:
        conn.execute("UPDATE item SET frozen = 1 WHERE run_id = ?", (RUN_ID,))


def _exhaust(conn, path, root):
    """Reproduce the r_f6dca96683df shape: one blocked item, dependents stuck."""
    _mk_item(conn, "i_00000000000a", ordinal=0, state="done", statement="scaffold")
    _mk_item(
        conn,
        "i_00000000000b",
        ordinal=1,
        state="blocked",
        statement="write AXES.md",
        reason="retry limit reached (2/2): verify failed (1)",
    )
    _mk_item(conn, "i_00000000000c", ordinal=2, state="pending", statement="compare")
    _depends(conn, "i_00000000000c", "i_00000000000b")
    _freeze(conn)
    return lifecycle.run_loop(
        conn, path, RUN_ID, FauxBackend(script=[]), root, now=NOW, control_root=root
    )


def _events_of(conn, type_):
    return [
        json.loads(d)
        for (d,) in conn.execute(
            "SELECT data FROM event WHERE run_id = ? AND type = ? ORDER BY seq",
            (RUN_ID, type_),
        )
    ]


class TestTheSignals:
    def test_exhaustion_emits_an_event_naming_what_is_stuck(self, env):
        conn, path, root = env
        assert _exhaust(conn, path, root) == "blocked"
        (event,) = _events_of(conn, "run.exhausted")
        assert event["items_done"] == 1 and event["items_total"] == 3
        assert event["blocked"] == ["#1 i_00000000000b"]
        # The dependents are the difference between one stuck item and a dead
        # run, and nothing else in the state reports them.
        assert event["waiting_on_blocked"] == 1

    def test_blocked_md_is_written_with_the_reason_and_the_dependents(self, env):
        conn, path, root = env
        _exhaust(conn, path, root)
        text = (root / "BLOCKED.md").read_text(encoding="utf-8")
        assert "write AXES.md" in text
        assert "retry limit reached (2/2)" in text
        assert "## Waiting on a parked item" in text
        assert "compare" in text

    def test_the_run_stays_open(self, env):
        """Not an ending: a parked item can be unparked and the work resumed.
        Recording it as `run.ended` would make recovery look like a new run."""
        conn, path, root = env
        _exhaust(conn, path, root)
        assert conn.execute(
            "SELECT ended_at, end_reason FROM run WHERE id = ?", (RUN_ID,)
        ).fetchone() == (None, None)

    def test_a_human_authored_blocked_file_is_not_destroyed(self, env):
        """And the event still lands. The durable record must not depend on
        whether a file could be written."""
        conn, path, root = env
        (root / "BLOCKED.md").write_text("# my own notes\n", encoding="utf-8")
        assert _exhaust(conn, path, root) == "blocked"
        assert (root / "BLOCKED.md").read_text(encoding="utf-8") == "# my own notes\n"
        assert len(_events_of(conn, "run.exhausted")) == 1


class TestTheBanner:
    def test_progress_leads_with_the_exhaustion(self, env):
        conn, path, root = env
        _exhaust(conn, path, root)
        report = render_progress(conn, now=NOW + 3600)
        first = report.split("\n")[0]
        assert first.startswith("EXHAUSTED")
        assert "1 of 3 done" in first
        assert "BLOCKED.md" in report

    def test_a_healthy_run_shows_no_banner(self, env):
        """The negative control the whole feature rests on. This banner sits
        above the goal on every report; if it appears on working runs it stops
        being read, and then it is worth nothing on the run that needed it."""
        conn, path, root = env
        _mk_item(conn, "i_00000000000a", ordinal=0, state="running")
        report = render_progress(conn, now=NOW + 60)
        assert report.startswith(f"RUN {RUN_ID}")
        for word in ("EXHAUSTED", "STALLED", "NO LOOP"):
            assert word not in report

    def test_a_finished_run_shows_no_banner(self, env):
        """A run that ended is history, not an emergency, even if it ended
        with items parked."""
        conn, path, root = env
        _exhaust(conn, path, root)
        lifecycle.end_run(
            conn, path, RUN_ID, end_reason="operator_stopped", now=NOW + 10
        )
        report = render_progress(conn, now=NOW + 3600)
        assert "EXHAUSTED" not in report
        assert report.startswith(f"RUN {RUN_ID}")

    def test_a_stall_is_reported_and_says_what_was_tried(self, env):
        conn, path, root = env
        _mk_item(conn, "i_00000000000a", ordinal=0, state="running")
        from plimsoll.events import append_event

        append_event(
            conn,
            path,
            RUN_ID,
            "stall.detected",
            data={"window": 3, "items_since_result": 4, "tried": ["read the tree"]},
        )
        report = render_progress(conn, now=NOW + 3600)
        assert report.startswith("STALLED")
        assert "4 attempt(s) since" in report
        assert "read the tree" in report

    def test_a_stall_that_has_since_produced_a_result_is_not_reported(self, env):
        """A permanent banner is a broken one. A run that stalled and then
        recovered must stop shouting, or the next real stall reads as stale."""
        conn, path, root = env
        _mk_item(conn, "i_00000000000a", ordinal=0, state="running")
        from plimsoll.events import append_event
        from plimsoll.findings import record_finding

        append_event(
            conn,
            path,
            RUN_ID,
            "stall.detected",
            data={"window": 3, "items_since_result": 4, "tried": []},
        )
        record_finding(
            conn,
            path,
            RUN_ID,
            status="established",
            claim="the tree is three levels deep",
            evidence="find -maxdepth 3",
            obtained_by="a listing",
            root=root,
            generated_at="2026-08-01T00:00:00Z",
            recorded_at=NOW + 20,
        )
        assert "STALLED" not in render_progress(conn, now=NOW + 3600)


class TestTheLedger:
    def test_a_run_with_nothing_parked_says_so(self, env):
        conn, path, root = env
        _mk_item(conn, "i_00000000000a", ordinal=0, state="done")
        body = blocked.render_blocked_body(conn, RUN_ID)
        assert "Nothing is parked." in body
        assert "Nothing." in body

    def test_a_block_reason_cannot_escape_into_document_structure(self, env):
        """Block reasons carry the failing verify verbatim. The one that
        killed r_f6dca96683df was a python heredoc; a reason containing
        markdown headings must not become headings of BLOCKED.md."""
        conn, path, root = env
        _mk_item(
            conn,
            "i_00000000000b",
            ordinal=0,
            state="blocked",
            reason="verify failed:\n## Parked\n```\nnot a real fence\n```",
        )
        body = blocked.render_blocked_body(conn, RUN_ID)
        headings = [ln for ln in body.split("\n") if ln.startswith("## ")]
        assert headings == [
            "## Parked",
            "## What the verify said",
            "## Waiting on a parked item",
        ]
