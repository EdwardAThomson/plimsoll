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
import subprocess

import pytest

from plimsoll import blocked, lifecycle, loop
from plimsoll.db import open_db
from plimsoll.events import events_path
from plimsoll.executor import LoopExecutor
from plimsoll.faux_backend import FauxBackend, text_response, tool_call_response
from plimsoll.progress import render_progress
from plimsoll.survey import parse_stamp
from plimsoll.turn import AuthFailure, TransientBackendError

RUN_ID = "r_1234567890ab"
NOW = 1_753_747_200
LOOP_ITEM = "i_aaaaaaaaaaaa"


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


# --- D6: the two per-item paths SPEC.md §7 names ----------------------------
#
# Everything above drives the *run's* ending: the queue empties, `run_loop`
# takes its "nothing ready, not everything done" exit, and `_record_exhausted`
# writes the file. SPEC.md §7's artifact table asks for BLOCKED.md "on exit 2
# or attempt exhaustion" too — both of which happen to a single item while the
# run carries on, and neither of which wrote anything. On an open run, whose
# queue may never empty, that is the difference between a legible park and a
# silent one.
#
# These drive `loop.run_item` in a real git repo rather than assembling the
# blocked state by hand, because the whole claim is about *who calls the
# writer*: a fixture that sets `state='blocked'` itself would pass against the
# unfixed loop.


@pytest.fixture
def repo(tmp_path):
    """A tmp git repo with its own identity — never the global config's."""
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-q")
    _git(root, "config", "user.name", "blocked-test")
    _git(root, "config", "user.email", "blocked-test@example.invalid")
    _git(root, "config", "commit.gpgsign", "false")
    (root / "README.md").write_text("hello repo\n", encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "initial")
    return root


@pytest.fixture
def loop_db(tmp_path):
    """State store in a sibling dir, so `git add -A` never sweeps the db."""
    state = tmp_path / "state"
    conn = open_db(state)
    with conn:
        conn.execute(
            "INSERT INTO run (id, prompt, mode, goal, disposition, backend, model,"
            " started_at) VALUES (?, 'p', 'open', 'build the thing', 'create',"
            " 'faux', 'faux-1', ?)",
            (RUN_ID, NOW),
        )
    yield conn, events_path(state)
    conn.close()


def _git(root, *args):
    return subprocess.run(
        ["git", "-C", str(root), *args], capture_output=True, text=True, check=True
    ).stdout


def _loop_item(
    conn, *, verify, statement="write out.txt", max_retries=None, negative_control=None
):
    with conn:
        conn.execute(
            "INSERT INTO item (id, run_id, ordinal, statement, kind, owner, state,"
            " max_retries, consecutive_failures, frozen, created_at)"
            " VALUES (?, ?, 0, ?, 'build', 'agent', 'ready', ?, 0, 0, ?)",
            (LOOP_ITEM, RUN_ID, statement, max_retries, NOW),
        )
        # The control goes in at insert time: once the checklist is frozen the
        # verify is immutable, which is the point of freezing it.
        conn.execute(
            "INSERT INTO verify_cmd (id, item_id, command, negative_control, timeout_s)"
            " VALUES (?, ?, ?, ?, 60)",
            (f"v_{LOOP_ITEM}_0", LOOP_ITEM, verify, negative_control),
        )
        conn.execute("UPDATE item SET frozen = 1 WHERE run_id = ?", (RUN_ID,))


def _two_steps(n=1):
    """PREPARE note + EXECUTE note, n times: enough to reach the verify."""
    return FauxBackend(
        script=[text_response("note"), text_response("did nothing")] * n
    )


def _writes_out_txt():
    """The clean item: PREPARE, EXECUTE writes out.txt, its reply, COMMIT."""
    return FauxBackend(
        script=[
            text_response("note: write out.txt"),
            tool_call_response(
                [("write_file", {"path": "out.txt", "content": "built\n"})]
            ),
            text_response("wrote out.txt"),
            text_response("summary: out.txt added"),
        ]
    )


class TestThePerItemPaths:
    def test_exit_2_writes_blocked_md_naming_what_is_owed(self, repo, loop_db):
        """SPEC.md §7: "on exit 2". The item parks sticky waiting on a command
        nobody has run; the file is the only artifact that says which one."""
        conn, path = loop_db
        _loop_item(conn, verify="exit 2", statement="needs an API key")

        state = loop.run_item(conn, path, LOOP_ITEM, _two_steps(), repo, now=NOW)

        assert state == "blocked"
        text = (repo / "BLOCKED.md").read_text(encoding="utf-8")
        assert "needs an API key" in text
        assert "preconditions unmet (exit 2): exit 2" in text
        assert "- block_kind: sticky" in text
        # Ours, not a human's: the §2 stamp is what the harness's own reader
        # uses to decide it may regenerate this file later.
        assert parse_stamp(text) is not None

    def test_exhausting_the_attempts_writes_blocked_md_with_the_ladder(
        self, repo, loop_db
    ):
        """SPEC.md §3's bounds table: "2 attempts, then BLOCKED.md". The first
        failure is not the ending — it goes back to `ready` for the retry, and
        writing the file there would report a park that has not happened."""
        conn, path = loop_db
        _loop_item(conn, verify="false")
        backend = _two_steps(2)

        first = loop.run_item(conn, path, LOOP_ITEM, backend, repo, now=NOW)
        assert first == "ready"
        assert not (repo / "BLOCKED.md").exists()

        second = loop.run_item(conn, path, LOOP_ITEM, backend, repo, now=NOW + 10)

        assert second == "blocked"
        text = (repo / "BLOCKED.md").read_text(encoding="utf-8")
        assert "retry limit reached (2/2): verify failed (1): false" in text
        assert "- block_kind: dependency" in text
        assert parse_stamp(text) is not None

    def test_a_clean_item_that_neither_exits_2_nor_exhausts_writes_no_blocked_md(
        self, repo, loop_db
    ):
        """The negative control, and the guard against widening the trigger.
        An item that ticks owes nothing, and a BLOCKED.md that appears on a
        healthy run is the same wallpaper as an alarm that always fires."""
        conn, path = loop_db
        _loop_item(conn, verify="test -f out.txt")

        state = loop.run_item(
            conn, path, LOOP_ITEM, _writes_out_txt(), repo, now=NOW
        )

        assert state == "done"
        assert not (repo / "BLOCKED.md").exists()

    def test_a_human_authored_blocked_md_survives_the_exit_2_park(
        self, repo, loop_db
    ):
        """And the park still lands. This is a live path, not a defensive one:
        `audit._append_blocked` writes doc-audit findings to this same file
        unstamped, so any audited run reaches the park with a file the writer
        is obliged to refuse. Refusing must cost the park nothing — the item
        row and `blocked.raised` are the durable record."""
        conn, path = loop_db
        _loop_item(conn, verify="exit 2")
        (repo / "BLOCKED.md").write_text("# my own notes\n", encoding="utf-8")

        state = loop.run_item(conn, path, LOOP_ITEM, _two_steps(), repo, now=NOW)

        assert state == "blocked"
        assert (repo / "BLOCKED.md").read_text(encoding="utf-8") == "# my own notes\n"
        item_state, kind = conn.execute(
            "SELECT state, block_kind FROM item WHERE id = ?", (LOOP_ITEM,)
        ).fetchone()
        assert (item_state, kind) == ("blocked", "sticky")
        raised = _events_of(conn, "blocked.raised")
        assert raised[0]["owed"] == "exit 2"


# --- the other three sticky parks -------------------------------------------
#
# D6 stopped at SPEC.md §7's two names on purpose, reasoning that widening a
# trigger silently is how a rule stops meaning what it says. What that reasoning
# could not weigh is the change D6 itself made. Before it, no BLOCKED.md existed
# mid-run and a park that wrote nothing left an absence. After it, the file
# exists and is a whole-file rendering of current state, so a park that skips
# the re-render leaves a "Parked" ledger that presents itself as complete with
# the item that just parked missing from it. That is §7's own opening failure,
# "the check reported nothing and that looked like all-clear".
#
# `blocked.foreign_report` does not catch this. It refuses a file belonging to
# another run, and a stale file of ours carries this run's id in its stamp.
#
# The three: the §5 ceiling trip, §4 rung 3 with rotations exhausted, and the
# gate anomaly. All three end `blocked(sticky)`, which is a §7 watcher alert
# condition and, by each recorder's own reasoning, a state only an operator can
# clear.


class AlwaysRaises:
    """A backend that raises the same exception on every ``complete``."""

    def __init__(self, exc: Exception):
        self.exc = exc

    def complete(self, messages, tools=None):
        raise self.exc


def _second_item(conn, item_id, *, verify, statement, ordinal=1):
    with conn:
        conn.execute(
            "INSERT INTO item (id, run_id, ordinal, statement, kind, owner, state,"
            " max_retries, consecutive_failures, frozen, created_at)"
            " VALUES (?, ?, ?, ?, 'build', 'agent', 'ready', NULL, 0, 0, ?)",
            (item_id, RUN_ID, ordinal, statement, NOW),
        )
        conn.execute(
            "INSERT INTO verify_cmd (id, item_id, command, timeout_s)"
            " VALUES (?, ?, ?, 60)",
            (f"v_{item_id}_0", item_id, verify),
        )
        conn.execute("UPDATE item SET frozen = 1 WHERE id = ?", (item_id,))


class TestTheOtherThreeParks:
    def test_a_cost_cap_trip_renders_blocked_md(self, repo, loop_db):
        """SPEC.md §5's ceiling parks sticky and only an operator raising the
        cap or unblocking clears it. That is precisely what §7 says BLOCKED.md
        is for, and the operator whose item died on the cap was reading a file
        that did not mention it. `faux` is metered, so the $5 absolute cap
        applies and one $6 PREPARE trips it before EXECUTE is ever asked for."""
        conn, path = loop_db
        _loop_item(conn, verify="true", statement="the expensive one")
        backend = FauxBackend(script=[text_response("pricey note", cost_usd=6.0)])

        state = loop.run_item(conn, path, LOOP_ITEM, backend, repo, now=NOW)

        assert state == "blocked"
        assert len(backend.calls) == 1, "aborted at the trip, never wound down"
        text = (repo / "BLOCKED.md").read_text(encoding="utf-8")
        assert "the expensive one" in text
        assert "item cost cap tripped" in text
        assert "- block_kind: sticky" in text
        assert parse_stamp(text) is not None

    def test_an_exhausted_credential_renders_blocked_md(self, repo, loop_db):
        """§4 rung 3 with no rotation left. The credential is the operator's to
        replace and nothing else in the run will ask for it."""
        conn, path = loop_db
        _loop_item(conn, verify="true", statement="needs a working key")
        executor = LoopExecutor(
            backend=AlwaysRaises(AuthFailure("key revoked")), model="faux-1"
        )

        state = loop.run_item(
            conn,
            path,
            LOOP_ITEM,
            FauxBackend(script=[]),
            repo,
            now=NOW,
            executor=executor,
        )

        assert state == "blocked"
        text = (repo / "BLOCKED.md").read_text(encoding="utf-8")
        assert "needs a working key" in text
        assert "auth failure: key revoked" in text
        assert "- block_kind: sticky" in text

    def test_a_lying_verify_renders_blocked_md(self, repo, loop_db):
        """The gate anomaly: the verify passed and so did its negative control,
        so the verify cannot fail and is not evidence. A retry re-runs the same
        lie, so the item parks for a human, who needs to be told which verify.
        """
        conn, path = loop_db
        _loop_item(
            conn,
            verify="true",
            statement="asserts nothing at all",
            negative_control="true",
        )

        state = loop.run_item(conn, path, LOOP_ITEM, _two_steps(), repo, now=NOW)

        assert state == "blocked"
        text = (repo / "BLOCKED.md").read_text(encoding="utf-8")
        assert "asserts nothing at all" in text
        assert "negative control for `true` did not fail" in text
        assert "- block_kind: sticky" in text

    def test_a_cap_trip_after_an_exit_2_park_is_not_left_out_of_the_ledger(
        self, repo, loop_db
    ):
        """The shape the defect actually took. One item parks on exit 2 and
        BLOCKED.md is written naming it. A second trips the cap. Unfixed, the
        file on disk still says one item is parked, carries this run's stamp,
        and passes `foreign_report`: a complete-looking ledger that is wrong.
        """
        conn, path = loop_db
        _loop_item(conn, verify="exit 2", statement="needs an API key")
        second = "i_bbbbbbbbbbbb"
        _second_item(conn, second, verify="true", statement="the expensive one")

        assert loop.run_item(conn, path, LOOP_ITEM, _two_steps(), repo, now=NOW) == (
            "blocked"
        )
        after_first = (repo / "BLOCKED.md").read_text(encoding="utf-8")
        assert "the expensive one" not in after_first

        backend = FauxBackend(script=[text_response("pricey", cost_usd=6.0)])
        assert loop.run_item(conn, path, second, backend, repo, now=NOW + 10) == (
            "blocked"
        )

        text = (repo / "BLOCKED.md").read_text(encoding="utf-8")
        assert "needs an API key" in text, "the first park must survive the render"
        assert "the expensive one" in text
        # And the staleness guard cannot save a reader here: the file is ours.
        assert blocked.foreign_report(repo, RUN_ID) is None

    def test_park_control_a_released_attempt_renders_no_blocked_md(
        self, repo, loop_db
    ):
        """The control on the widening. `park_recorded` renders only when the
        recorder returned ``blocked``, and the two endings either side of the
        three above are releases, not parks: a pause and a transport-exhausted
        abandon each end the attempt with nothing owed and the item back on the
        queue. Neither may leave a report saying a human is needed."""
        conn, path = loop_db
        _loop_item(conn, verify="true", statement="interrupted, not parked")

        paused = loop.run_item(
            conn,
            path,
            LOOP_ITEM,
            _two_steps(),
            repo,
            now=NOW,
            control=lambda: "pause",
        )
        assert paused == "paused"
        assert not (repo / "BLOCKED.md").exists()

        executor = LoopExecutor(
            backend=AlwaysRaises(TransientBackendError("502 upstream")),
            model="faux-1",
            sleep=lambda _s: None,
        )
        exhausted = loop.run_item(
            conn,
            path,
            LOOP_ITEM,
            FauxBackend(script=[]),
            repo,
            now=NOW + 10,
            executor=executor,
        )
        assert exhausted == "transport_exhausted"
        assert not (repo / "BLOCKED.md").exists()
