"""The operator's window on a running job, and the three ways it lied.

All three defects were found by watching real runs, and the first two have the
same shape: `progress` said something that had been true once and printed it as
if it were true now. The third is the report disagreeing with itself.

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

A third run halted the way an exhausted run is meant to and the window called
it a death: DEAD, pid 3025222 gone, the run recorded no ending, whatever it was
doing stopped without saying so. That was printed under an EXHAUSTED banner
built out of the `run.exhausted` event that said so. `lifecycle` takes
the exhaustion exit without calling `end_run`, deliberately, so the run stays
open and resumable; every condition of `loop_liveness`'s DEAD branch is then
true at once. `TestAHaltIsNotADeath` below holds both directions, and
``-k "halted and control"`` selects the one that matters more: a loop that
really was killed, with no exhaustion behind it, must still read DEAD.

The tests named `test_control_*` are the ones that fail against the pre-fix
code (SPEC.md §3, amendment 2026-08-01: a test that passes against the unfixed
code is not evidence of a fix). Everything else here holds the directions that
must not move, which is the whole point of a currency check: the banner must
still fire while the run really is stuck, and a BLOCKED.md this run really did
write must still be handed over without comment. The halt tests invert that
naming, because there the control is the *unfixed* direction: it passes before
and after, and a fix that only softened the wording would break it.
"""

from __future__ import annotations

import subprocess

import pytest

from plimsoll import detached, lifecycle, queue
from plimsoll.db import open_db
from plimsoll.events import append_event, events_path
from plimsoll.faux_backend import FauxBackend
from plimsoll.interpret import render_stamp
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

        The operator supplies what the parked item was owed and unblocks it
        (the real `queue.unblock`, the same call the CLI makes), and the queue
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


# The BLOCKED.md this repository has carried since 2026-07-29, near enough:
# unstamped, and therefore human-authored and read-only under SCHEMA.md §2.
# Every clone plimsoll drives starts with this file already in the tree.
INHERITED = """\
# Blocked

## Item 6 — Live backend smoke

- **Status:** built; `scripts/smoke_live.sh` executed 2026-07-29 and exited
  **2** (preconditions unmet). Not ticked.
- **Owed:** an Anthropic API key on this machine.
"""


class TestWhoseBlockedFile:
    """A report the run did not write is never handed over as the run's own."""

    def test_control_a_stale_inherited_report_is_not_offered_as_ours(self, env):
        """r_6323a6e98c87: the clone's own BLOCKED.md, presented as the run's.

        The file is the one every clone of this repository starts with, and
        the writer correctly leaves it alone (it carries no stamp, so it is an
        operator's document). The reader did not: the banner said "See
        BLOCKED.md" and sent the operator to a 2026-07-29 note about an API
        key that had nothing to do with this run.

        Against the pre-fix code the first assertion fails. The rest are what
        the operator should have been given instead, and none of it needs the
        file: the parked item and its reason come out of the database, which
        is authoritative over BLOCKED.md in any case (SCHEMA.md §2).
        """
        conn, path, root = env
        (root / "BLOCKED.md").write_text(INHERITED, encoding="utf-8")
        _exhaust(conn, path, root)
        # Untouched, as it should be: the writer's refusal is not in question.
        assert (root / "BLOCKED.md").read_text(encoding="utf-8") == INHERITED

        report = render_progress(conn, now=NOW + 3600, git_root=str(root))
        assert "See BLOCKED.md." not in report
        assert "no provenance stamp" in report
        assert "write AXES.md" in report
        assert "retry limit reached (2/2)" in report
        assert "1 item(s) wait on those." in report

    def test_a_report_this_run_wrote_is_handed_over_normally(self, env):
        """The direction that must not move, and the reason the check is on
        the stamp's run id rather than on the file's existence. A run that
        wrote its own report has the one artifact that survives an unreadable
        database, and burying it under a caveat would cost more than the
        stale-file problem does.

        Written to touch nothing the fix added, so it is green on both sides
        of it: what it pins is that the fix changed nothing here.
        """
        conn, path, root = env
        _exhaust(conn, path, root)
        report = render_progress(conn, now=NOW + 3600, git_root=str(root))
        assert "See BLOCKED.md." in report
        assert "no provenance stamp" not in report

    def test_a_report_stamped_by_another_run_is_refused_and_named(self, env):
        """r_8d33e3b4185c's clone carried a BLOCKED.md dated four minutes
        before the run started.

        A stamped file is not thereby ours. BLOCKED.md is a rendering that
        lives in the worktree, and SCHEMA.md §3 says outright what happens to
        it: "a retry's worktree reset reverts the file". A committed BLOCKED.md
        from whatever run produced the clone can therefore come back after we
        have written our own, so the reader checks the stamp it finds rather
        than the stamp it expects to find.
        """
        conn, path, root = env
        _exhaust(conn, path, root)
        (root / "BLOCKED.md").write_text(
            render_stamp("r_8d33e3b4185c", "2026-08-01T21:56:00Z") + "\n# Blocked\n",
            encoding="utf-8",
        )
        report = render_progress(conn, now=NOW + 3600, git_root=str(root))
        assert "See BLOCKED.md." not in report
        assert "written by run r_8d33e3b4185c at 2026-08-01T21:56:00Z" in report
        assert "write AXES.md" in report

    def test_an_absent_report_is_said_to_be_absent(self, env):
        """`write_blocked` can be refused, and a monitor that says "see the
        file" about a file that is not there is the same failure in a quieter
        form."""
        conn, path, root = env
        _exhaust(conn, path, root)
        (root / "BLOCKED.md").unlink()
        report = render_progress(conn, now=NOW + 3600, git_root=str(root))
        assert "See BLOCKED.md." not in report
        assert "this run wrote no BLOCKED.md" in report

    def test_without_a_root_nothing_is_vouched_for(self, env):
        """`_header` omits the last-commit and liveness lines rather than
        guessing at them; the same applies here. There is no file to read, so
        there is no file to recommend."""
        conn, path, root = env
        _exhaust(conn, path, root)
        report = render_progress(conn, now=NOW + 3600)
        assert "See BLOCKED.md." not in report
        assert "was not checked: no run root was given" in report
        assert "write AXES.md" in report

    def test_a_block_reason_cannot_overrun_the_banner(self, env):
        """Block reasons carry the failing verify verbatim, and this one is
        printed into a banner rather than into a fenced document. It is
        clipped and wrapped, so a heredoc cannot push the rest of the report
        off the screen, the concern `render_blocked_body` fences for, in the
        one place fencing is not available."""
        conn, path, root = env
        _exhaust(conn, path, root)
        (root / "BLOCKED.md").unlink()
        with conn:
            conn.execute(
                "UPDATE item SET block_reason = ? WHERE id = ?",
                ("verify failed:\n" + "x" * 400 + "\n## Parked\n", PARKED),
            )
        report = render_progress(conn, now=NOW + 3600, git_root=str(root))
        assert "## Parked" not in report
        assert "x" * 200 not in report
        owed = [line for line in report.split("\n") if line.startswith("    - ")]
        assert owed and max(len(line) for line in owed) <= 88


def _gone_pid() -> int:
    """A pid that has certainly exited: a child we spawned and reaped."""
    proc = subprocess.Popen(["true"])
    proc.wait()
    return proc.pid


def _record_pid(root, pid: int) -> None:
    """The pid file `detached.start` leaves, written without starting anything.

    Through `pid_path` rather than `record_pid` so these run unchanged against
    the code before the fix: what they pin is a reading, not a recorder.
    """
    detached.pid_path(root).write_text(f"{pid}\n", encoding="utf-8")


class TestAHaltIsNotADeath:
    """An exhausted run stops on purpose, and the window must say which stop.

    The distinction is the operator's next action and nothing else: a halted
    run is resumed, a killed one is investigated. Both leave a recorded pid
    that is gone and a run with no ``ended_at``, so the pid probe alone cannot
    tell them apart and the event stream is what does.
    """

    def test_an_exhausted_run_whose_loop_exited_reads_as_halted(self, env):
        """The lie, in the shape it was found in.

        `_exhaust` drives the real exit, so ``run.exhausted`` is on the stream
        and ``ended_at`` is NULL because `lifecycle` deliberately never called
        `end_run`. Against the pre-fix code the loop line reads "DEAD ...
        stopped without saying so" in the same report as the EXHAUSTED banner
        built out of the event that said so.
        """
        conn, path, root = env
        _exhaust(conn, path, root)
        pid = _gone_pid()
        _record_pid(root, pid)

        report = render_progress(conn, now=NOW + 3600, git_root=str(root))

        assert "HALTED, not dead" in report
        assert "DEAD" not in report
        assert "stopped without saying so" not in report
        # The two halves an operator acts on: which pid, and what to do next.
        assert f"pid {pid}" in report
        assert f"plimsoll resume {root}" in report
        # And the banner it must agree with is still there.
        assert "EXHAUSTED" in report

    def test_halted_control_a_killed_loop_with_no_exhaustion_still_reads_dead(
        self, env
    ):
        """The control, and the direction that must not move.

        A loop killed mid-item leaves exactly what a halt leaves minus the one
        thing that matters: a recorded pid, gone, no ending, and no
        ``run.exhausted`` anywhere on the stream. Softening the message rather
        than reading the stream would pass every other test in this class and
        fail this one, which is why it is here. It passes against the pre-fix
        code too: it asserts what already worked.
        """
        conn, path, root = env
        _mk_item(conn, DONE, ordinal=0, state="done", statement="scaffold")
        _mk_item(conn, WAITING, ordinal=1, state="ready", statement="the next one")
        pid = _gone_pid()
        _record_pid(root, pid)

        report = render_progress(conn, now=NOW + 3600, git_root=str(root))

        assert "DEAD" in report
        assert "stopped without saying so" in report
        assert "HALTED" not in report
        assert f"pid {pid}" in report

    def test_a_kill_after_the_queue_recovered_is_a_death_again(self, env):
        """Currency, not history: the halt has to be the *last* thing that
        happened. A run that exhausted, was unblocked, resumed and then died
        has a ``run.exhausted`` on its stream and is not halted, and reading
        "was this run ever exhausted" would have concealed that death behind
        an event from before the work restarted."""
        conn, path, root = env
        _exhaust(conn, path, root)
        queue.unblock(conn, path, PARKED, reason="the missing file was supplied")
        queue.claim(conn, path, PARKED, claim_id="c_resumed", now=NOW + 120)
        pid = _gone_pid()
        _record_pid(root, pid)

        report = render_progress(conn, now=NOW + 3600, git_root=str(root))

        assert "DEAD" in report
        assert "HALTED" not in report
