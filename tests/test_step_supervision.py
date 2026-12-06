"""A delegate step is supervised by what it is doing, not by a wall clock.

Run ``r_21c46b3f3730`` (2026-12-06) is every test here. Two EXECUTE steps
were killed at exactly 3600 s while working, recorded as ``EXECUTE finished``
with no usage; a PREPARE sat fifteen minutes inside one foreground command at
40% CPU with nothing said; and a test sweep outlived the step that started it
and ran on under the verifies. `plimsoll/supervise.py` is the answer and this
file holds it to five claims:

- the stream is parsed as the real CLI emits it (`TestTheStream`, shaped on
  ``notes/claude-stream-json-spike-2026-12-06.md``);
- a quiet stretch and a long tool call each raise an alert and **do not** end
  the step (`TestLivenessAlertsAndLeavesTheStepRunning`);
- a step is stopped only on no progress at all or at the backstop, and a stop
  is a stop in the record with the usage seen so far (`TestAStop...`);
- whatever a step started is dead before a verify runs, and nothing else is
  (`TestCleanup`);
- the record of an item whose step was stopped says so on every edge
  (`TestTheRecord`).

Hermetic: the CLI is `fake_stream_cli`, a script that plays a list of events
and waits. Thresholds are tenths of a second, handed in as `supervise.Limits`,
so nothing here waits on a real one.
"""

from __future__ import annotations

import json
import os
import signal
import sqlite3
import subprocess
import time
from pathlib import Path

import fake_stream_cli as fake
import pytest

from plimsoll import footprint, loop, supervise, watcher
from plimsoll.db import open_db
from plimsoll.events import events_path, read_events
from plimsoll.executor import DelegateExecutor
from plimsoll.loop import PinnedContext, assemble_payload

RUN_ID = "r_1234567890ab"
ITEM = "i_aaaaaaaaaaaa"
NOW = 1_753_747_200

# Small enough that a test takes a second, wide enough apart that a loaded
# machine cannot blur an alert into a stop: the stop is ten alert-widths out.
QUICK = supervise.Limits(
    silence_alert_s=0.3,
    tool_call_alert_s=0.3,
    no_progress_stop_s=30.0,
    backstop_s=60.0,
    stop_grace_s=1.0,
    poll_s=0.05,
)


def _feed(*events: dict) -> supervise.StreamState:
    state = supervise.StreamState(0.0)
    for at, event in enumerate(events):
        state.feed(json.dumps(event) + "\n", float(at))
    return state


def _alive(pid: int) -> bool:
    return footprint.start_time(pid) is not None


def _wait_dead(pid: int, within: float = 3.0) -> bool:
    deadline = time.monotonic() + within
    while time.monotonic() < deadline:
        if not _alive(pid):
            return True
        time.sleep(0.02)
    return False


def _supervise(script: Path, tmp_path: Path, limits: supervise.Limits, **kwargs):
    return supervise.run_supervised(
        [str(script), "-p"],
        sampler=footprint.TreeSampler(interval_s=0.02),
        input="You are the EXECUTE step\n",
        cwd=str(tmp_path),
        limits=limits,
        **kwargs,
    )


# --- the stream --------------------------------------------------------------


class TestTheStream:
    def test_a_result_event_is_the_report_the_json_format_printed(self):
        """The final result is parsed as it always was: text, usage, cost,
        model, session, turns, all from the one ``result`` event."""
        state = _feed(fake.init(), fake.result("wrote out.txt", turns=7))

        assert state.text == "wrote out.txt"
        assert state.session_id == fake.SID
        assert state.turns == 7
        usage = state.reported_usage()
        assert (usage.prompt_tokens, usage.completion_tokens) == (150, 40)
        assert usage.cost_usd == 0.25
        assert usage.model == fake.MODEL
        assert usage.partial is False

    def test_a_bare_report_with_no_type_is_still_a_result(self):
        """What ``--output-format json`` printed, and what a CLI that ignored
        the stream flags would print: one object, no ``type``."""
        state = _feed({"result": "ok", "session_id": "sid-1", "num_turns": 1})
        assert state.text == "ok"
        assert state.session_id == "sid-1"

    def test_usage_so_far_takes_a_messages_final_count_where_it_has_one(self):
        """An ``assistant`` event repeats the usage from when the message
        *began* (spike capture s3: 20 output tokens against a final 89), and
        ``message_delta`` carries the final. The first message here was
        settled by its delta; the second was cut off before one arrived, so
        its opening count is all there is and the sum is a floor."""
        state = _feed(
            fake.init(),
            fake.message_start("m1", prompt=1000, output=20),
            fake.assistant("m1", [{"type": "text", "text": "hi"}], 1000, 20),
            fake.message_delta(prompt=1000, output=89),
            fake.message_stop(),
            fake.message_start("m2", prompt=1200, output=6),
            fake.assistant("m2", [fake.tool_use("t1", command="make")], 1200, 6),
        )

        assert state.reported_usage() is None  # no result: nothing was totalled
        usage = state.usage_so_far()
        assert usage.prompt_tokens == 2200
        assert usage.completion_tokens == 89 + 6
        assert usage.partial is True
        assert usage.cost_usd is None  # the CLI prices only in its result
        assert usage.model == fake.MODEL

    def test_a_late_assistant_event_does_not_undo_a_settled_message(self):
        """One message is one ``assistant`` event per content block, and the
        later blocks arrive after the delta has already given the total."""
        state = _feed(
            fake.message_start("m1", prompt=1000, output=20),
            fake.message_delta(prompt=1000, output=89),
            fake.assistant("m1", [fake.tool_use("t1", command="ls")], 1000, 20),
        )
        assert state.usage_so_far().completion_tokens == 89

    def test_nothing_seen_is_no_usage_not_zero(self):
        assert _feed(fake.init()).usage_so_far() is None

    def test_results_are_summed_because_each_covers_its_own_turns(self):
        """A session that leaves a background job running prints a result,
        stays alive, and prints another (capture s4). Each ``usage`` is for
        the turns since the last one; the cost is cumulative. The json format
        printed only the last, so it under-reported the tokens."""
        state = _feed(
            fake.result("FIRST", prompt=1000, output=158, cost=0.0039, turns=2),
            fake.result("job ended", prompt=400, output=24, cost=0.0044, turns=1),
        )
        usage = state.reported_usage()
        assert (usage.prompt_tokens, usage.completion_tokens) == (1400, 182)
        assert usage.cost_usd == 0.0044
        assert state.turns == 3
        assert state.text == "job ended"  # the last, as the json format gave

    def test_a_tool_call_is_in_flight_from_its_use_to_its_result(self):
        state = supervise.StreamState(0.0)
        use = fake.assistant(
            "m1", [fake.tool_use("t1", command="  ./game --report\n --seed 3 ")], 10
        )
        state.feed(json.dumps(use), 5.0)

        tool, age = state.oldest_tool(65.0)
        assert tool.name == "Bash"
        assert tool.summary == "./game --report --seed 3"  # one clipped line
        assert age == 60.0

        state.feed(json.dumps(fake.tool_result("t1")), 70.0)
        assert state.oldest_tool(80.0) is None
        assert state.tool_calls == 1

    def test_a_subagent_is_tracked_for_life_and_kept_out_of_the_sum(self):
        """Capture s8. The hand-off call itself is exempt from the tool
        clock (it is long by design); the subagent's own calls are not; and
        its tokens stay out of the partial sum, because they are not in a
        ``result``'s ``usage`` either."""
        state = supervise.StreamState(0.0)
        state.feed(
            json.dumps(
                fake.assistant("m1", [fake.tool_use("a1", "Agent", prompt="go")], 100, 5)
            ),
            1.0,
        )
        assert state.oldest_tool(999.0) is None  # the Agent call alone: exempt

        inner = fake.assistant(
            "m2", [fake.tool_use("b1", command="sleep 6")], 22475, 16, parent="a1"
        )
        state.feed(json.dumps(inner), 2.0)
        tool, _ = state.oldest_tool(10.0)
        assert tool.id == "b1"
        assert state.usage_so_far().prompt_tokens == 100

    def test_a_line_that_is_not_json_is_life_and_nothing_else(self):
        state = supervise.StreamState(0.0)
        state.feed("warning: something on stdout\n", 4.0)
        assert state.last_event_at == 4.0
        assert state.events == 0
        assert state.head.startswith("warning:")


# --- liveness: alert, and leave it running ------------------------------------


class TestLivenessAlertsAndLeavesTheStepRunning:
    def test_a_long_quiet_gap_raises_the_alert_and_is_not_killed_early(self, tmp_path):
        """No event for well past the alert line, then the step carries on and
        finishes. One alert, no stop, and the answer it gave afterwards is
        read: the old timeout's failure was killing exactly this step."""
        script, _ = fake.make(
            tmp_path,
            {
                "EXECUTE": [
                    [
                        ["emit", fake.init()],
                        ["sleep", 1.0],
                        ["emit", fake.result("finished after the gap")],
                    ]
                ]
            },
        )
        seen: list[supervise.Liveness] = []

        done = _supervise(script, tmp_path, QUICK, on_liveness=seen.append)

        assert done.stop is None
        assert done.returncode == 0
        assert done.state.text == "finished after the gap"
        assert [alert.kind for alert in seen] == ["silence"]
        assert seen[0].quiet_s >= QUICK.silence_alert_s
        assert seen[0].tool is None

    def test_one_long_tool_call_raises_its_alert_while_the_tree_is_busy(self, tmp_path):
        """The graphical-program case: one foreground command that does not
        return, with the process pinned at full CPU the whole time, so nothing
        that watched the tree for activity would call it stuck. The signal is
        read off the stream, which is blind to how busy the tree is."""
        script, _ = fake.make(
            tmp_path,
            {
                "EXECUTE": [
                    [
                        ["emit", fake.init()],
                        [
                            "emit",
                            fake.assistant(
                                "m1",
                                [fake.tool_use("t1", command="./game --report")],
                                500,
                            ),
                        ],
                        ["busy", 1.0],
                        ["emit", fake.tool_result("t1")],
                        ["emit", fake.result("the command came back")],
                    ]
                ]
            },
        )
        seen: list[supervise.Liveness] = []

        done = _supervise(script, tmp_path, QUICK, on_liveness=seen.append)

        assert done.stop is None
        assert done.state.text == "the command came back"
        assert [alert.kind for alert in seen] == ["tool_call"]
        assert seen[0].tool.name == "Bash"
        assert seen[0].tool.summary == "./game --report"
        assert seen[0].tool_running_s >= QUICK.tool_call_alert_s
        # And it is the event the watcher's payload is built from.
        assert seen[0].data()["signal"] == "tool_call"
        assert seen[0].data()["tool_input"] == "./game --report"

    def test_other_events_do_not_hide_a_tool_call_that_never_returns(self, tmp_path):
        """A stream that keeps ticking (a background job's notifications, say)
        while one foreground call sits there. Silence never fires, because it
        is not silent; the tool clock fires anyway."""
        ticks = []
        for n in range(12):
            ticks += [["emit", {"type": "system", "subtype": "task_progress", "n": n}]]
            ticks += [["sleep", 0.08]]
        script, _ = fake.make(
            tmp_path,
            {
                "EXECUTE": [
                    [
                        [
                            "emit",
                            fake.assistant("m1", [fake.tool_use("t1", command="x")], 5),
                        ],
                        *ticks,
                        ["emit", fake.tool_result("t1")],
                        ["emit", fake.result()],
                    ]
                ]
            },
        )
        seen: list[supervise.Liveness] = []

        done = _supervise(script, tmp_path, QUICK, on_liveness=seen.append)

        assert done.stop is None
        assert [alert.kind for alert in seen] == ["tool_call"]

    def test_negative_control_a_step_that_keeps_talking_raises_nothing(self, tmp_path):
        plan = []
        for n in range(10):
            plan += [["emit", {"type": "system", "subtype": "status", "n": n}]]
            plan += [["sleep", 0.08]]
        script, _ = fake.make(tmp_path, {"EXECUTE": [[*plan, ["emit", fake.result()]]]})
        seen: list[supervise.Liveness] = []

        done = _supervise(script, tmp_path, QUICK, on_liveness=seen.append)

        assert done.stop is None and seen == []

    def test_a_listener_that_raises_cannot_end_the_step(self, tmp_path):
        """A watcher never decides anything, including by failing."""
        script, _ = fake.make(
            tmp_path,
            {"EXECUTE": [[["sleep", 0.8], ["emit", fake.result("still finished")]]]},
        )

        def boom(_alert):
            raise RuntimeError("the alert could not be recorded")

        done = _supervise(script, tmp_path, QUICK, on_liveness=boom)

        assert done.stop is None
        assert done.state.text == "still finished"

    def test_alerts_from_one_step_are_capped(self, tmp_path):
        """Every quiet stretch is real, and a step that alternates quiet and
        one event would otherwise alert for as long as it ran."""
        plan = []
        for n in range(4):
            plan += [["sleep", 0.45], ["emit", {"type": "system", "n": n}]]
        script, _ = fake.make(tmp_path, {"EXECUTE": [[*plan, ["emit", fake.result()]]]})
        limits = supervise.Limits(
            silence_alert_s=0.3, no_progress_stop_s=30.0, poll_s=0.05, max_alerts=2
        )
        seen: list[supervise.Liveness] = []

        _supervise(script, tmp_path, limits, on_liveness=seen.append)

        assert len(seen) == 2


# --- a stop is a stop ---------------------------------------------------------


class TestAStopIsAStopAndKeepsWhatWasSpent:
    def _hangs_after_working(self, tmp_path):
        return fake.make(
            tmp_path,
            {
                "EXECUTE": [
                    [
                        ["emit", fake.init()],
                        ["emit", fake.message_start("m1", prompt=9000, output=20)],
                        ["emit", fake.message_delta(prompt=9000, output=300)],
                        ["emit", fake.message_stop()],
                        ["sleep", 60],
                    ]
                ]
            },
        )

    def test_no_progress_at_all_stops_the_step_with_its_partial_usage(self, tmp_path):
        script, _ = self._hangs_after_working(tmp_path)
        limits = supervise.Limits(
            silence_alert_s=99, no_progress_stop_s=0.5, stop_grace_s=1.0, poll_s=0.05
        )
        started = time.monotonic()

        done = _supervise(script, tmp_path, limits)

        assert time.monotonic() - started < 10
        assert done.stop is not None
        assert done.stop.kind == "no_progress"
        assert "no stream event for" in done.stop.reason
        usage = done.state.usage_so_far()
        assert (usage.prompt_tokens, usage.completion_tokens) == (9000, 300)
        assert usage.partial is True
        assert done.state.session_id == fake.SID

    def test_a_tool_call_that_never_returns_is_named_in_the_stop(self, tmp_path):
        script, _ = fake.make(
            tmp_path,
            {
                "EXECUTE": [
                    [
                        [
                            "emit",
                            fake.assistant(
                                "m1", [fake.tool_use("t1", command="./gui")], 700
                            ),
                        ],
                        ["sleep", 60],
                    ]
                ]
            },
        )
        limits = supervise.Limits(
            silence_alert_s=99,
            tool_call_alert_s=99,
            no_progress_stop_s=0.5,
            stop_grace_s=1.0,
            poll_s=0.05,
        )

        done = _supervise(script, tmp_path, limits)

        assert done.stop.kind == "tool_call"
        assert "Bash: ./gui" in done.stop.reason
        assert done.stop.tool.name == "Bash"

    def test_the_backstop_ends_a_step_that_talks_forever(self, tmp_path):
        """The one thing liveness cannot tell from work: events, without end."""
        plan = []
        for n in range(400):
            plan += [["emit", {"type": "system", "n": n}], ["sleep", 0.05]]
        script, _ = fake.make(tmp_path, {"EXECUTE": [plan]})
        limits = supervise.Limits(
            silence_alert_s=99, no_progress_stop_s=99, backstop_s=0.6, poll_s=0.05
        )

        done = _supervise(script, tmp_path, limits)

        assert done.stop.kind == "backstop"
        assert "wall-clock backstop" in done.stop.reason

    def test_the_executor_returns_a_stopped_result_not_a_finished_one(self, tmp_path):
        script, _ = self._hangs_after_working(tmp_path)
        executor = DelegateExecutor(
            claude_bin=str(script),
            limits=supervise.Limits(
                silence_alert_s=99, no_progress_stop_s=0.5, poll_s=0.05
            ),
        )

        result = executor.run_step(ITEM, tmp_path, _payload("EXECUTE"))

        assert result.stopped is not None
        assert result.stopped.kind == "no_progress"
        assert result.text.startswith("delegate step stopped by the harness:")
        (usage,) = result.usages
        assert (usage.prompt_tokens, usage.completion_tokens) == (9000, 300)
        assert usage.partial is True and usage.cost_usd is None

    def test_a_stopped_prepare_hands_its_session_to_execute(self, tmp_path):
        """The session id is on the stream's first line, so a step that was
        stopped still has one, and the reading PREPARE did is continued and
        not thrown away. (Spike capture s7: a session SIGKILLed mid tool call
        resumed with its history.) A new attempt still starts fresh."""
        script, log = fake.make(
            tmp_path,
            {"PREPARE": [[["emit", fake.init("sid-stopped")], ["sleep", 60]]]},
        )
        executor = DelegateExecutor(
            claude_bin=str(script),
            limits=supervise.Limits(
                silence_alert_s=99, no_progress_stop_s=0.4, poll_s=0.05
            ),
        )

        prepare = executor.run_step(ITEM, tmp_path, _payload("PREPARE"))
        executor.run_step(ITEM, tmp_path, _payload("EXECUTE"))
        executor.run_step(ITEM, tmp_path, _payload("PREPARE"))

        assert prepare.stopped is not None
        argvs = [call["argv"] for call in fake.calls(log)]
        assert argvs[1][-2:] == ["--resume", "sid-stopped"]
        assert "--resume" not in argvs[2]

    def test_a_stream_that_ends_without_a_result_keeps_what_it_showed(self, tmp_path):
        """Exit 0, events, no result: a failure, and one that cost something."""
        script, _ = fake.make(
            tmp_path,
            {
                "EXECUTE": [
                    [
                        ["emit", fake.init()],
                        ["emit", fake.message_start("m1", prompt=800, output=12)],
                    ]
                ]
            },
        )

        result = DelegateExecutor(claude_bin=str(script)).run_step(
            ITEM, tmp_path, _payload("EXECUTE")
        )

        assert result.stopped is None
        assert result.text.startswith(
            "delegate step failed: the stream ended without a result event"
        )
        (usage,) = result.usages
        assert usage.prompt_tokens == 800 and usage.partial is True


# --- cleanup ------------------------------------------------------------------


class TestCleanup:
    def test_what_a_finished_step_left_running_is_dead_when_it_returns(self, tmp_path):
        """The orphan is started in a session of its own, which is how the CLI
        starts a tool command (spike capture s6: own SID, own PGID, alive
        after the CLI was SIGKILLed). No process group reaches it. The tree
        walk the sampler was already doing does."""
        pidfile = tmp_path / "orphan.pid"
        script, _ = fake.make(
            tmp_path,
            {
                "EXECUTE": [
                    [
                        ["orphan", str(pidfile)],
                        ["sleep", 0.4],  # several sampler looks
                        ["emit", fake.result("left a job behind")],
                    ]
                ]
            },
        )

        done = _supervise(script, tmp_path, QUICK)

        orphan = int(pidfile.read_text())
        try:
            assert done.stop is None
            assert done.state.text == "left a job behind"
            assert done.reaped >= 1
            assert _wait_dead(orphan), f"pid {orphan} outlived the step"
        finally:
            if _alive(orphan):
                os.kill(orphan, signal.SIGKILL)

    def test_what_a_stopped_step_was_running_is_dead_too(self, tmp_path):
        pidfile = tmp_path / "orphan.pid"
        script, _ = fake.make(
            tmp_path, {"EXECUTE": [[["orphan", str(pidfile)], ["sleep", 60]]]}
        )
        limits = supervise.Limits(
            silence_alert_s=99, no_progress_stop_s=0.5, stop_grace_s=0.5, poll_s=0.05
        )

        done = _supervise(script, tmp_path, limits)

        orphan = int(pidfile.read_text())
        try:
            assert done.stop is not None
            assert _wait_dead(orphan), f"pid {orphan} outlived the stopped step"
        finally:
            if _alive(orphan):
                os.kill(orphan, signal.SIGKILL)

    def test_negative_control_a_process_outside_the_tree_is_not_touched(self, tmp_path):
        """Reaping must not reach past the step's own tree. A bystander this
        test started itself, alive before, during and after."""
        bystander = subprocess.Popen(["sleep", "600"], start_new_session=True)
        pidfile = tmp_path / "orphan.pid"
        script, _ = fake.make(
            tmp_path,
            {
                "EXECUTE": [
                    [["orphan", str(pidfile)], ["sleep", 0.4], ["emit", fake.result()]]
                ]
            },
        )
        try:
            _supervise(script, tmp_path, QUICK)
            assert _wait_dead(int(pidfile.read_text()))
            assert bystander.poll() is None
        finally:
            bystander.kill()
            bystander.wait()
            if pidfile.exists() and _alive(int(pidfile.read_text())):
                os.kill(int(pidfile.read_text()), signal.SIGKILL)

    def test_a_process_that_escapes_the_reap_cannot_hang_the_harness(
        self, tmp_path, monkeypatch
    ):
        """The reap has a stated gap (a process the sampler never saw). The
        worst such process is one still holding the step's stdout: the step
        has exited, its pipe has not closed, and a supervisor that waited for
        end-of-file, or closed the pipe under its own blocked reader, would
        wait for as long as the stray lived. With the reap switched off to
        make one, the step still returns, with its answer."""
        monkeypatch.setattr(supervise, "reap_tree", lambda *args, **kwargs: 0)
        pidfile = tmp_path / "holder.pid"
        script, _ = fake.make(
            tmp_path,
            {
                "EXECUTE": [
                    [["holder", str(pidfile)], ["emit", fake.result("answered")]]
                ]
            },
        )
        started = time.monotonic()
        try:
            done = _supervise(script, tmp_path, QUICK)
            assert time.monotonic() - started < 8
            assert done.stop is None
            assert done.state.text == "answered"
        finally:
            holder = int(pidfile.read_text())
            if _alive(holder):
                os.kill(holder, signal.SIGKILL)

    def test_a_recycled_pid_is_not_killed(self, tmp_path):
        """Membership is a pid *and* a start time. Hand `reap_tree` a member
        whose pid now belongs to somebody else, which is what a recycled pid
        is, and it leaves that process alone."""
        bystander = subprocess.Popen(["sleep", "600"], start_new_session=True)
        try:
            real = footprint.start_time(bystander.pid)
            assert real is not None
            # The sampler "saw" this pid with a different start time.
            killed = supervise.reap_tree(
                root_pid=2**22 + 12345, members={bystander.pid: real - 1}
            )
            assert killed == 0
            assert bystander.poll() is None
            # The control on the control: with the right identity it is killed,
            # so the refusal above was the start time and nothing else.
            assert supervise.reap_tree(
                root_pid=2**22 + 12345, members={bystander.pid: real}
            ) == 1
            assert bystander.wait(timeout=3) == -signal.SIGKILL
        finally:
            if bystander.poll() is None:
                bystander.kill()
                bystander.wait()

    def test_the_sampler_remembers_who_was_in_the_tree(self, tmp_path):
        sampler = footprint.TreeSampler(interval_s=0.02)
        proc = subprocess.Popen(["/bin/sh", "-c", "sleep 0.5 & wait"])
        try:
            sampler.start(proc.pid)
            time.sleep(0.2)
        finally:
            proc.wait()
            sampler.stop()
        assert len(sampler.members) >= 1
        assert proc.pid not in sampler.members  # the root is the caller's


# --- the record ---------------------------------------------------------------


def _git(root, *args):
    subprocess.run(
        ["git", "-C", str(root), *args], capture_output=True, text=True, check=True
    )


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-q")
    _git(root, "config", "user.name", "supervise-test")
    _git(root, "config", "user.email", "supervise-test@example.invalid")
    _git(root, "config", "commit.gpgsign", "false")
    (root / "README.md").write_text("hello repo\n", encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "initial")
    return root


@pytest.fixture
def db(repo):
    conn = open_db(repo)
    with conn:
        conn.execute(
            "INSERT INTO run (id, prompt, mode, goal, disposition, backend, model,"
            " started_at) VALUES (?, 'p', 'closed', 'build the thing', 'create',"
            " 'delegate', 'claude-opus-5', ?)",
            (RUN_ID, NOW),
        )
    yield conn, events_path(repo)
    conn.close()


def _mk_item(conn: sqlite3.Connection, verify: str = "test -f out.txt"):
    with conn:
        conn.execute(
            "INSERT INTO item (id, run_id, ordinal, statement, kind, owner, state,"
            " consecutive_failures, frozen, created_at)"
            " VALUES (?, ?, 0, 'do it', 'build', 'agent', 'ready', 0, 0, ?)",
            (ITEM, RUN_ID, NOW),
        )
        conn.execute(
            "INSERT INTO verify_cmd (id, item_id, command, timeout_s)"
            " VALUES ('v_0', ?, ?, 60)",
            (ITEM, verify),
        )
        conn.execute("UPDATE item SET frozen = 1")


def _payload(step: str):
    return assemble_payload(
        step,
        PinnedContext(
            goal="build the thing",
            item_id=ITEM,
            statement="do it",
            state="running",
            verify_commands=("test -f out.txt",),
            blocked=(),
        ),
        carry="note",
    )


def _events(conn: sqlite3.Connection, kind: str) -> list[dict]:
    rows = conn.execute(
        "SELECT data FROM event WHERE type = ? ORDER BY seq", (kind,)
    ).fetchall()
    return [json.loads(row[0]) for row in rows]


def _edges(conn: sqlite3.Connection) -> dict[str, dict]:
    return {edge["to"]: edge for edge in _events(conn, "item.state_changed")}


STOP_FAST = supervise.Limits(
    silence_alert_s=99, no_progress_stop_s=0.5, stop_grace_s=0.5, poll_s=0.05
)


def _execute_hangs(tmp_path, *, wrote: bool):
    """PREPARE reports; EXECUTE works, optionally writes the deliverable, and
    then never returns: the hour-long step, in half a second."""
    execute = [
        ["emit", fake.init()],
        ["emit", fake.message_start("m1", prompt=9000, output=20)],
        ["emit", fake.message_delta(prompt=9000, output=300)],
        ["emit", fake.message_stop()],
    ]
    if wrote:
        execute.append(["write", "out.txt", "the work\n"])
    execute.append(["sleep", 60])
    return fake.make(tmp_path, {"EXECUTE": [execute]})


class TestTheRecord:
    def test_a_stopped_step_records_partial_usage_and_a_stopped_reason(
        self, repo, db, tmp_path
    ):
        """The headline. Before: `step.model` for a killed EXECUTE had no
        usage, the item moved on under ``EXECUTE finished``, and nothing in
        the stream said a step had been killed."""
        conn, path = db
        _mk_item(conn)
        script, _ = _execute_hangs(tmp_path, wrote=False)

        state = loop.run_item(
            conn, path, ITEM, backend=None, root=repo, now=NOW,
            executor=DelegateExecutor(claude_bin=str(script), limits=STOP_FAST),
        )

        assert state == "ready"  # the verify failed: an ordinary retry
        (stopped,) = _events(conn, "step.stopped")
        assert stopped["step"] == "EXECUTE"
        assert stopped["kind"] == "no_progress"
        assert stopped["usage_partial"] is True
        assert (stopped["input_tokens"], stopped["output_tokens"]) == (9000, 300)

        steps = {s["step"]: s for s in _events(conn, "step.model")}
        assert steps["EXECUTE"]["usage_partial"] is True
        assert steps["EXECUTE"]["input_tokens"] == 9000
        assert steps["EXECUTE"]["output_tokens"] == 300
        assert steps["EXECUTE"]["cost_usd"] is None
        # The control: a step that totalled its own usage carries no such key.
        assert "usage_partial" not in steps["PREPARE"]

        edges = _edges(conn)
        assert edges["verifying"]["reason"].startswith("EXECUTE stopped by the harness")
        assert "EXECUTE finished" not in edges["verifying"]["reason"]
        assert edges["verifying"]["stopped"][0]["step"] == "EXECUTE"
        assert edges["failed"]["stopped"][0]["kind"] == "no_progress"
        (error,) = conn.execute("SELECT error FROM attempt").fetchone()
        assert "verify failed (1): test -f out.txt" in error
        assert "cut off by the harness: EXECUTE" in error
        # The attempt's totals are a floor made of both steps.
        assert conn.execute(
            "SELECT input_tokens, output_tokens FROM attempt"
        ).fetchone() == (150 + 9000, 40 + 300)

    def test_a_tick_that_rests_on_a_stopped_step_says_so(self, repo, db, tmp_path):
        """The verify is the judge, so work a stopped step finished still
        ticks. What changed is that the tick is no longer indistinguishable
        from one whose steps all ran to their own end."""
        conn, path = db
        _mk_item(conn)
        script, _ = _execute_hangs(tmp_path, wrote=True)

        state = loop.run_item(
            conn, path, ITEM, backend=None, root=repo, now=NOW,
            executor=DelegateExecutor(claude_bin=str(script), limits=STOP_FAST),
        )

        assert state == "done"
        edges = _edges(conn)
        assert edges["done"]["reason"] == "verified"
        assert edges["done"]["stopped"] == [
            {
                "step": "EXECUTE",
                "kind": "no_progress",
                "reason": edges["done"]["stopped"][0]["reason"],
            }
        ]
        assert "no stream event for" in edges["done"]["stopped"][0]["reason"]

    def test_negative_control_a_step_that_finished_carries_no_stopped_key(
        self, repo, db, tmp_path
    ):
        conn, path = db
        _mk_item(conn)
        script, _ = fake.make(
            tmp_path,
            {"EXECUTE": [[["write", "out.txt", "x\n"], ["emit", fake.result()]]]},
        )

        state = loop.run_item(
            conn, path, ITEM, backend=None, root=repo, now=NOW,
            executor=DelegateExecutor(claude_bin=str(script)),
        )

        assert state == "done"
        assert _events(conn, "step.stopped") == []
        edges = _edges(conn)
        assert edges["verifying"]["reason"] == "EXECUTE finished"
        assert "stopped" not in edges["verifying"]
        assert "stopped" not in edges["done"]

    def test_an_orphaned_child_of_a_step_is_gone_before_the_verify(
        self, repo, db, tmp_path
    ):
        """The verify *is* the assertion: it passes only if the process the
        step left behind is already dead when the verify runs. In the run
        this is written against, a test sweep was still going."""
        conn, path = db
        pidfile = tmp_path / "orphan.pid"
        _mk_item(conn, verify=f"! kill -0 $(cat {pidfile})")
        script, _ = fake.make(
            tmp_path,
            {
                "EXECUTE": [
                    [
                        ["orphan", str(pidfile)],
                        ["write", "out.txt", "x\n"],
                        ["sleep", 1.3],  # past one look of the 1 s sampler
                        ["emit", fake.result("left a sweep running")],
                    ]
                ]
            },
        )

        try:
            state = loop.run_item(
                conn, path, ITEM, backend=None, root=repo, now=NOW,
                executor=DelegateExecutor(claude_bin=str(script)),
            )
            assert state == "done", conn.execute("SELECT error FROM attempt").fetchall()
        finally:
            orphan = int(pidfile.read_text())
            if _alive(orphan):
                os.kill(orphan, signal.SIGKILL)

    def test_a_quiet_step_emits_an_event_the_watcher_alerts_on_and_finishes(
        self, repo, db, tmp_path
    ):
        """End to end on the alert path: the stream goes quiet, `step.quiet`
        is written by the attempt that owns the step, the watcher raises
        ``QUIET`` out of band, and the step is left to finish and tick."""
        conn, path = db
        _mk_item(conn)
        script, _ = fake.make(
            tmp_path,
            {
                "EXECUTE": [
                    [
                        ["emit", fake.init()],
                        [
                            "emit",
                            fake.assistant(
                                "m1", [fake.tool_use("t1", command="./game")], 100
                            ),
                        ],
                        ["sleep", 0.9],
                        ["emit", fake.tool_result("t1")],
                        ["write", "out.txt", "x\n"],
                        ["emit", fake.result()],
                    ]
                ]
            },
        )
        limits = supervise.Limits(
            silence_alert_s=99, tool_call_alert_s=0.3, no_progress_stop_s=30,
            poll_s=0.05,
        )

        state = loop.run_item(
            conn, path, ITEM, backend=None, root=repo, now=NOW,
            executor=DelegateExecutor(claude_bin=str(script), limits=limits),
        )

        assert state == "done"
        (quiet,) = _events(conn, "step.quiet")
        assert quiet["step"] == "EXECUTE"
        assert quiet["signal"] == "tool_call"
        assert quiet["tool"] == "Bash" and quiet["tool_input"] == "./game"
        assert _events(conn, "step.stopped") == []

        alerts = watcher.scan(repo, now=time.time(), silent_ttl_s=10**9)
        (alert,) = [a for a in alerts if a["kind"] == "QUIET"]
        assert alert["item_id"] == ITEM
        assert "one Bash call has been running" in alert["detail"]
        assert "still running" in alert["detail"]

    def test_the_watcher_alerts_on_a_stop_and_on_each_quiet_event_once(
        self, repo, db
    ):
        conn, path = db
        _mk_item(conn)
        from plimsoll.events import append_event

        for step in ("PREPARE", "EXECUTE"):
            append_event(
                conn, path, RUN_ID, "step.quiet", item_id=ITEM,
                data={"step": step, "signal": "silence", "quiet_s": 301},
            )
        append_event(
            conn, path, RUN_ID, "step.stopped", item_id=ITEM,
            data={"step": "EXECUTE", "reason": "no stream event for 3600s"},
        )

        alerts = watcher.scan(repo, now=time.time(), silent_ttl_s=10**9)

        kinds = [a["kind"] for a in alerts]
        # Two quiet stretches in one item are two alerts, not one swallowed.
        assert kinds.count("QUIET") == 2
        assert kinds.count("STOPPED") == 1
        (stopped,) = [a for a in alerts if a["kind"] == "STOPPED"]
        assert "no stream event for 3600s" in stopped["detail"]
        # And a second scan of the same stream raises the same keys, so loop
        # mode's delivered-set does not deliver them twice.
        again = watcher.scan(repo, now=time.time(), silent_ttl_s=10**9)
        assert [watcher._key(a) for a in again] == [watcher._key(a) for a in alerts]
        assert {"QUIET", "STOPPED"} <= set(watcher.ALERT_KINDS)

    def test_the_stream_is_readable_after_the_new_event_types(self, repo, db):
        conn, path = db
        _mk_item(conn)
        from plimsoll.events import append_event

        append_event(conn, path, RUN_ID, "step.quiet", item_id=ITEM, data={})
        append_event(conn, path, RUN_ID, "step.stopped", item_id=ITEM, data={})
        assert [e["type"] for e in read_events(path)][-2:] == [
            "step.quiet",
            "step.stopped",
        ]


def test_the_backstop_is_the_main_checkouts_stopgap_and_only_a_backstop():
    """14400 s, the value the main checkout was raised to on 2026-12-06, and
    it sits behind the liveness lines instead of in front of them."""
    from plimsoll.executor import DELEGATE_STEP_TIMEOUT_S

    assert DELEGATE_STEP_TIMEOUT_S == supervise.STEP_BACKSTOP_S == 14400.0
    assert (
        supervise.SILENCE_ALERT_S
        < supervise.TOOL_CALL_ALERT_S
        < supervise.NO_PROGRESS_STOP_S
        < supervise.STEP_BACKSTOP_S
    )
    assert DelegateExecutor()._limits().backstop_s == 14400.0
    # A caller's own ``timeout`` is still honoured, as the backstop.
    assert DelegateExecutor(timeout=7.0)._limits().backstop_s == 7.0
