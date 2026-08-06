"""The worker memory reservation, measured instead of guessed.

`capacity.WORKER_MEMORY_MB = 1024` decides how many `claude -p` sessions a
machine is allowed to run at once and had never been measured. Its own comment
said what measuring it would take -- sampling the peak RSS of a delegate step's
whole process tree across enough real steps to be a distribution rather than an
anecdote -- and that a worktree with no live run in it could not do it. That is
still true of a worktree. It is not true of the harness, which forks those
trees itself, and this file is about the instrument that now does.

Nothing here tunes the constant. 1024 is still 1024 and is still what a run
uses until it has measured something better. What is under test is the path
from a forked process to a batch width, and every place that path is allowed to
give up.

`tests/test_capacity_facts.py`'s module docstring said the guess was
"deliberately not fixed"; its own dated note now records what changed. This
file carries the rest.

Four controls, named so `-k "worker_memory and control"` finds them:

* **the first run.** No observations, so the guess, and
  `worker_memory_measured` false. The whole change is worthless if it breaks
  the first run against any target, and every target has a first run.
* **the reach.** A recorded observation is asserted on the *batch width it
  produces*, not on the row being present. Machinery that is correct and
  reached by nothing is this project's signature failure.
* **the sampler cannot fail an item.** The read is made to raise, and the step
  it was watching is shown to come back whole.
* **the direction.** The reservation is shown to exceed the largest peak ever
  observed, on a number rather than in prose.
"""

from __future__ import annotations

import subprocess
import sys
import textwrap

import pytest

from plimsoll import capacity, footprint, isolation
from plimsoll.db import open_db
from plimsoll.events import events_path, read_events
from plimsoll.executor import DelegateExecutor
from plimsoll.lifecycle import run_loop
from plimsoll.payload import PinnedContext, StepPayload

RUN_ID = "r_aaaaaaaaaaaa"
NOW = 1_753_747_200

# The two hand-samples this design had to beat, in KiB. r_4ee74497d0f8 saw 18
# delegate step subtrees peaking between 276 and 402 MB with a median of peaks
# near 347; r_96187080b710 saw p50 300, p90 323, p99 358, peak 379. The numbers
# below are drawn from that range so the arithmetic under test is exercised on
# the shape of the thing it is meant to measure and not on round numbers.
TYPICAL_KB = 340 * 1024
SECOND_LARGEST_KB = 348_000  # the p95 at n=30
ANOMALY_KB = 402 * 1024  # r_4ee74497d0f8's heaviest single step


def _payload() -> StepPayload:
    """An EXECUTE payload for the stand-in CLI, which ignores every word."""
    return StepPayload(
        step="EXECUTE",
        pinned=PinnedContext(
            goal="g",
            item_id="i_001",
            statement="do it",
            state="running",
            verify_commands=("true",),
            blocked=(),
        ),
        carry="c",
    )


def _insert_run(conn, run_id, *, mode="closed"):
    with conn:
        conn.execute(
            "INSERT INTO run (id, prompt, mode, goal, disposition, backend, model,"
            " preset, executor, started_at) VALUES (?, 'p', ?, 'g', 'create',"
            " 'faux', 'faux-1', 'full', 'delegate', ?)",
            (run_id, mode, NOW),
        )


def _insert_item(conn, run_id, iid, *, ordinal, parallel=1, state="ready"):
    with conn:
        conn.execute(
            "INSERT INTO item (id, run_id, ordinal, statement, kind, owner, state,"
            " consecutive_failures, frozen, parallel, created_at)"
            " VALUES (?, ?, ?, ?, 'inquiry', 'agent', ?, 0, 1, ?, ?)",
            (iid, run_id, ordinal, f"do {iid}", state, parallel, NOW),
        )


def _insert_attempt(conn, iid, aid, *, seq=1):
    with conn:
        conn.execute(
            "INSERT INTO attempt (id, item_id, seq, started_at) VALUES (?, ?, ?, ?)",
            (aid, iid, seq, NOW),
        )


def _observations(conn, peaks_kb, *, runs=3, run_prefix="r_obs"):
    """Record ``peaks_kb`` through the real writer, spread over ``runs`` runs.

    Through `footprint.record` and not through raw SQL: the reading side is
    only worth testing against rows the writing side would actually produce,
    and `record`'s own refusals (too few samples, nothing observed) are part of
    what makes a row credible.
    """
    for index in range(runs):
        rid = f"{run_prefix}{index:08d}"
        _insert_run(conn, rid)
        _insert_item(conn, rid, f"i_{rid}", ordinal=1)
    for index, peak in enumerate(peaks_kb):
        rid = f"{run_prefix}{index % runs:08d}"
        aid = f"a_{run_prefix}{index:06d}"
        _insert_attempt(conn, f"i_{rid}", aid, seq=index + 1)
        assert (
            footprint.record(
                conn,
                rid,
                f"i_{rid}",
                aid,
                footprint.Footprint(peak_rss_kb=peak, peak_procs=5, samples=900),
                step="EXECUTE",
                now=NOW,
            )
            is not None
        )


def _thirty_credible_peaks() -> list[int]:
    """Thirty peaks in the hand-samples' range, with one anomaly on top."""
    body = [TYPICAL_KB - 1000 * n for n in range(28)]
    return [*body, SECOND_LARGEST_KB, ANOMALY_KB]


# --- what a run with nothing recorded does ----------------------------------


class TestAFirstRunIsUnchanged:
    """Every target has a first run, and it has measured nothing.

    This is the control that stops the fix from breaking the thing it is
    improving. A harness that reserves a measured number it does not have is
    worse than one that admits to a guess.
    """

    def test_worker_memory_control_a_first_run_pins_the_guess(self, tmp_path):
        """Entered through `run_loop`, because the question is not whether a
        function can build the right dict. It is what a run does."""
        conn = open_db(tmp_path)
        _insert_run(conn, RUN_ID)
        path = events_path(tmp_path)

        assert run_loop(conn, path, RUN_ID, None, tmp_path, now=NOW) == "goal_verified"

        (started,) = [e for e in read_events(path) if e["type"] == "run.started"]
        facts = started["data"]["capacity"]
        assert facts["worker_memory_mb"] == capacity.WORKER_MEMORY_MB == 1024
        assert facts["worker_memory_measured"] is False
        assert facts["worker_memory_observations"] == 0
        assert facts["worker_memory_runs"] == 0
        assert facts["worker_memory_p95_mb"] is None

    def test_a_bare_pin_is_the_guess(self):
        """`Capacity.pinned()` with no estimate is what every caller with no
        database in hand gets, and what every caller got before v28."""
        facts = capacity.probe().pinned()
        assert facts["worker_memory_mb"] == capacity.WORKER_MEMORY_MB
        assert facts["worker_memory_measured"] is False

    def test_no_connection_is_the_guess(self):
        estimate = capacity.worker_memory(None)
        assert estimate.mb == capacity.WORKER_MEMORY_MB
        assert estimate.measured is False
        assert "no state database" in estimate.reason

    def test_a_database_with_no_observations_is_the_guess(self, tmp_path):
        conn = open_db(tmp_path)
        estimate = capacity.worker_memory(conn)
        assert (estimate.mb, estimate.measured) == (capacity.WORKER_MEMORY_MB, False)
        assert "0 observation(s) from 0 run(s)" in estimate.reason


# --- how many observations are enough --------------------------------------


class TestTheBarIsNotLowered:
    """The two hand-samples said two runs is not a distribution and that this
    file's standard should not be lowered to accept them. It is not: 25
    observations from 2 runs would still not qualify."""

    def test_the_two_hand_samples_combined_would_still_not_qualify(self):
        assert footprint.MIN_OBSERVATIONS > 18 + 7
        assert footprint.MIN_RUNS > 2

    def test_one_observation_changes_nothing(self, tmp_path):
        """The brief's own question. One observation is an anecdote, and the
        honest answer is to keep the guess and say why."""
        conn = open_db(tmp_path)
        _observations(conn, [TYPICAL_KB], runs=1)
        estimate = capacity.worker_memory(conn)
        assert estimate.mb == capacity.WORKER_MEMORY_MB
        assert estimate.measured is False
        assert estimate.observations == 1 and estimate.runs == 1
        assert "1 observation(s) from 1 run(s), 30 from 3 needed" in estimate.reason

    def test_one_short_of_the_count_changes_nothing(self, tmp_path):
        conn = open_db(tmp_path)
        _observations(conn, _thirty_credible_peaks()[:29], runs=3)
        estimate = capacity.worker_memory(conn)
        assert estimate.observations == 29 and estimate.measured is False

    def test_enough_observations_from_too_few_runs_changes_nothing(self, tmp_path):
        """Thirty steps from two runs is two machine states, not a
        distribution. The count is only half the bar."""
        conn = open_db(tmp_path)
        _observations(conn, _thirty_credible_peaks(), runs=2)
        estimate = capacity.worker_memory(conn)
        assert estimate.observations == 30 and estimate.runs == 2
        assert estimate.measured is False

    def test_observations_too_small_to_be_a_session_are_refused(self, tmp_path):
        """The lowest per-step peak either hand-sample recorded was 276 MB for
        a whole `claude -p` session. A p95 under 256 MB means the sampler
        watched something that was not one, and the guess is the better
        answer -- refused outright rather than floored, because a floor would
        report a measurement nobody took."""
        conn = open_db(tmp_path)
        _observations(conn, [40 * 1024] * 30, runs=3)
        estimate = capacity.worker_memory(conn)
        assert estimate.measured is False
        assert estimate.mb == capacity.WORKER_MEMORY_MB
        assert "under the 256 MiB" in estimate.reason

    def test_a_run_is_never_informed_by_itself(self, tmp_path):
        """Thirty credible observations, all belonging to the run asking.

        Without this a run's own finished steps would move the number under it,
        so the value pinned at run start would stop describing the arithmetic
        being done and two dispatches in one run could disagree.
        """
        conn = open_db(tmp_path)
        _observations(conn, _thirty_credible_peaks(), runs=1, run_prefix="r_self")
        mine = "r_self00000000"
        assert capacity.worker_memory(conn, exclude_run_id=mine).observations == 0
        assert capacity.worker_memory(conn).observations == 30


# --- what the measurement says, and which way it errs -----------------------


class TestTheStatisticAndItsDirection:
    def test_thirty_observations_from_three_runs_are_measured(self, tmp_path):
        conn = open_db(tmp_path)
        _observations(conn, _thirty_credible_peaks(), runs=3)
        estimate = capacity.worker_memory(conn)
        assert estimate.measured is True
        assert estimate.observations == 30 and estimate.runs == 3
        assert estimate.p95_mb == 340  # 348_000 KiB, the second largest
        assert estimate.mb == 512
        assert "measured: p95 of 30 delegate step subtree(s)" in estimate.reason

    def test_worker_memory_control_the_reservation_exceeds_every_peak_seen(
        self, tmp_path
    ):
        """The safety direction, on a number.

        Under-reserving means the OOM killer picks which worker dies;
        over-reserving means a narrower batch. Those costs are not symmetric,
        so the measured reservation is not the p95 -- it is the p95 times
        `SAFETY_FACTOR`, rounded up to `ROUND_TO_MB`, and the assertion is that
        what comes out is above the largest single peak ever recorded, not
        merely above the middle of them.
        """
        conn = open_db(tmp_path)
        peaks = _thirty_credible_peaks()
        assert capacity.worker_memory(conn).measured is False  # nothing yet
        _observations(conn, peaks, runs=3)
        estimate = capacity.worker_memory(conn)

        largest_mb = max(peaks) // 1024
        assert largest_mb == 402
        assert estimate.p95_mb == 340
        assert estimate.mb == 512 > largest_mb
        assert estimate.mb >= estimate.p95_mb * footprint.SAFETY_FACTOR

    def test_one_anomalous_step_does_not_set_the_number(self, tmp_path):
        """Nearest-rank p95 at n=30 takes the second largest, so exactly one
        anomaly is discarded and no more. That is the whole reason the bar is
        30 rather than 20: below 20 the p95 *is* the maximum, and "measured"
        would be a synonym for "one unlucky step"."""
        conn = open_db(tmp_path)
        peaks = _thirty_credible_peaks()
        _observations(conn, peaks, runs=3)
        without_anomaly = capacity.worker_memory(conn).mb

        conn.execute("DELETE FROM worker_footprint")
        wilder = [*peaks[:-1], 8000 * 1024]
        _observations(conn, wilder, runs=3, run_prefix="r_wild")
        assert capacity.worker_memory(conn).mb == without_anomaly

    def test_a_measured_number_may_go_either_way(self, tmp_path):
        """Not clamped to the guess in either direction. A target whose steps
        really cost 2 GB is under-reserved at 1024, and refusing to raise the
        number would be the OOM killer's problem rather than this module's."""
        conn = open_db(tmp_path)
        _observations(conn, [1800 * 1024] * 30, runs=3)
        assert capacity.worker_memory(conn).mb > capacity.WORKER_MEMORY_MB


# --- the reach: an observation arrives at a batch width ---------------------


class TestTheObservationReachesTheArithmetic:
    """Asserted on the batch that comes out, never on the row going in.

    A recorder writing rows nothing reads, and a statistic nothing calls, would
    both pass a test written against themselves. `isolation.parallel_batch` is
    where the number is spent, so that is where it is measured.

    The machine is pinned rather than probed: with 2560 MiB available and 512
    held back there is room for exactly two workers at the guess and exactly
    four at the measured reservation, so the two arms differ by the one thing
    under test and by nothing in the room the machine is sitting in.
    """

    ROOM_FOR_FOUR_AT_512 = capacity.HEADROOM_MB + 4 * 512

    @pytest.fixture
    def four_ready_items(self, tmp_path):
        conn = open_db(tmp_path)
        _insert_run(conn, RUN_ID, mode="open")
        for ordinal in range(1, 5):
            _insert_item(conn, RUN_ID, f"i_{ordinal:03d}", ordinal=ordinal)
        return conn

    @pytest.fixture
    def tight_machine(self, monkeypatch):
        reading = capacity.Capacity(
            available_mb=self.ROOM_FOR_FOUR_AT_512,
            source="pinned by tests/test_worker_memory.py",
        )
        monkeypatch.setattr(capacity, "probe", lambda: reading)
        return reading

    def test_worker_memory_control_the_guess_narrows_this_batch_to_two(
        self, four_ready_items, tight_machine
    ):
        """The pre-change behaviour, and the control the next test is read
        against. Without it, four workers would prove nothing: it could be the
        machine having room rather than the measurement being spent."""
        batch = isolation.parallel_batch(four_ready_items, RUN_ID, limit=4)
        assert len(batch) == 2

    def test_worker_memory_control_a_recorded_measurement_widens_the_batch(
        self, four_ready_items, tight_machine
    ):
        """The same queue and the same machine, with thirty observations from
        three earlier runs against this target on the same `state.db`."""
        _observations(four_ready_items, _thirty_credible_peaks(), runs=3)

        batch = isolation.parallel_batch(four_ready_items, RUN_ID, limit=4)
        assert len(batch) == 4
        assert capacity.worker_memory(four_ready_items, exclude_run_id=RUN_ID).mb == 512

    def test_this_runs_own_observations_do_not_widen_its_batch(
        self, four_ready_items, tight_machine
    ):
        """Thirty credible observations, all this run's. The dispatch reads the
        same rows the pin read, so it narrows to two exactly as the pin says."""
        conn = four_ready_items
        for ordinal in range(1, 31):
            aid = f"a_own{ordinal:07d}"
            _insert_attempt(conn, "i_001", aid, seq=ordinal)
            footprint.record(
                conn,
                RUN_ID,
                "i_001",
                aid,
                footprint.Footprint(peak_rss_kb=TYPICAL_KB, peak_procs=5, samples=900),
                step="EXECUTE",
                now=NOW,
            )

        assert len(isolation.parallel_batch(conn, RUN_ID, limit=4)) == 2

    def test_a_measured_run_pins_what_it_measured(self, tmp_path):
        """`worker_memory_measured` becomes true in the record, per run, and
        only when the run genuinely had a measurement to use."""
        conn = open_db(tmp_path)
        _observations(conn, _thirty_credible_peaks(), runs=3)
        _insert_run(conn, RUN_ID)
        path = events_path(tmp_path)

        run_loop(conn, path, RUN_ID, None, tmp_path, now=NOW)

        (started,) = [e for e in read_events(path) if e["type"] == "run.started"]
        facts = started["data"]["capacity"]
        assert facts["worker_memory_measured"] is True
        assert facts["worker_memory_mb"] == 512
        assert facts["worker_memory_observations"] == 30
        assert facts["worker_memory_runs"] == 3
        assert facts["worker_memory_p50_mb"] and facts["worker_memory_p95_mb"] == 340


# --- the sampler itself -----------------------------------------------------

# A stand-in for `claude -p`: it prints the CLI's JSON report on stdout after
# staying alive long enough to be sampled a few times. Nothing here makes a
# live call, and nothing here needs to -- what is under test is that the
# executor roots a sampler on the child it forked and carries what it saw back
# out, and any child will show that.
FAKE_CLI = """
import json, sys, time
sys.stdin.read()
time.sleep(0.35)
print(json.dumps({
    "result": "did the thing",
    "session_id": "sess-1",
    "num_turns": 3,
    "usage": {"input_tokens": 10, "output_tokens": 5},
}))
"""


@pytest.fixture
def fake_claude(tmp_path):
    script = tmp_path / "fake_claude.py"
    script.write_text(textwrap.dedent(FAKE_CLI), encoding="utf-8")
    launcher = tmp_path / "fake-claude"
    launcher.write_text(
        f'#!/bin/sh\nexec "{sys.executable}" "{script}" "$@"\n', encoding="utf-8"
    )
    launcher.chmod(0o755)
    return str(launcher)


class TestTheSamplerWatchesWhatTheHarnessForked:
    @pytest.fixture(autouse=True)
    def _quick_interval(self, monkeypatch):
        """20 ms rather than the shipped 1 s, so a third of a second of child
        is enough samples to be a peak. The interval is a constant precisely so
        that this is the only thing a test has to say about it."""
        monkeypatch.setattr(footprint, "SAMPLE_INTERVAL_S", 0.02)

    def test_run_watched_measures_the_child_and_returns_its_output(self, tmp_path):
        sampler = footprint.TreeSampler()
        proc = footprint.run_watched(
            ["/bin/sh", "-c", "sleep 0.3; echo measured"],
            sampler=sampler,
            input="",
            cwd=str(tmp_path),
        )
        assert (proc.returncode, proc.stdout) == (0, "measured\n")
        seen = sampler.result
        assert seen.peak_rss_kb > 0
        assert seen.samples >= footprint.MIN_SAMPLES_PER_STEP
        assert seen.observed is True

    def test_the_delegate_executor_reports_a_footprint(self, fake_claude, tmp_path):
        """The reach, on the sampling side. The root is `Popen.pid`, taken from
        the fork by the process that performed it, which is the whole answer to
        how this survives the `--detach` re-exec that cost both hand-samples
        their first items: there is no pid here that was observed from outside
        and no scan of `/proc` to find one."""
        executor = DelegateExecutor(claude_bin=fake_claude)
        result = executor.run_step(
            "i_001", tmp_path, _payload()
        )
        assert result.text == "did the thing"
        assert result.footprint is not None
        assert result.footprint.peak_rss_kb > 0
        assert result.footprint.observed is True

    def test_a_route_that_samples_nothing_reports_nothing(self):
        """None means "not sampled", never "sampled and found nothing". A LOOP
        worker is the harness's own process and truthfully has no subtree."""
        from plimsoll.step import StepResult

        assert StepResult("t", 0, 0, 0, ()).footprint is None

    def test_the_subtree_read_never_raises_on_a_dead_pid(self):
        """A pid that has gone, which is the normal case at the end of a step,
        not an exceptional one."""
        assert footprint.subtree_rss_kb(2**22 - 1) == (0, 0)


class TestSamplingCannotFailARun:
    """Asserted, not hoped for. A watcher that can end the thing it watches has
    made a worse run, not a better record."""

    def test_worker_memory_control_a_raising_read_leaves_the_step_whole(
        self, fake_claude, tmp_path, monkeypatch
    ):
        """The read is made to raise on every sample. The delegate step comes
        back with its text, its turn count and its usage intact, and reports no
        footprint -- which is the true statement, since none was taken."""

        def boom(pid):
            raise OSError("/proc is not readable here")

        monkeypatch.setattr(footprint, "SAMPLE_INTERVAL_S", 0.02)
        monkeypatch.setattr(footprint, "subtree_rss_kb", boom)

        result = DelegateExecutor(claude_bin=fake_claude).run_step(
            "i_001", tmp_path, _payload()
        )

        assert result.text == "did the thing"
        assert result.tool_calls == 3
        assert result.usages[0].prompt_tokens == 10
        assert result.footprint is not None and result.footprint.samples == 0
        assert result.footprint.observed is False

    def test_an_unrecordable_footprint_is_dropped_not_raised(self, tmp_path):
        """A pid recycled into a process we may not read, a `/proc` mounted
        `hidepid`, a database that will not answer: all of them are a missing
        row, never an ended item."""
        conn = open_db(tmp_path)
        conn.execute("DROP TABLE worker_footprint")
        assert (
            footprint.record(
                conn,
                RUN_ID,
                "i_001",
                "a_001",
                footprint.Footprint(peak_rss_kb=TYPICAL_KB, peak_procs=4, samples=9),
                step="EXECUTE",
                now=NOW,
            )
            is None
        )

    def test_a_missing_table_reads_as_no_observations(self, tmp_path):
        """A `state.db` older than v28 opened by something that did not
        migrate it. The estimate is the guess, not a traceback."""
        conn = open_db(tmp_path)
        conn.execute("DROP TABLE worker_footprint")
        estimate = capacity.worker_memory(conn)
        assert (estimate.mb, estimate.measured) == (capacity.WORKER_MEMORY_MB, False)

    def test_a_footprint_nobody_watched_is_not_recorded(self, tmp_path):
        """A step that ended before the sampler had looked at it three times
        has had one arbitrary instant observed, not a peak. On a platform with
        no `/proc` at all -- a Mac, a BSD, Windows -- every step looks like
        this, no observation is ever recorded, and the guess simply stays."""
        conn = open_db(tmp_path)
        _insert_run(conn, RUN_ID)
        _insert_item(conn, RUN_ID, "i_001", ordinal=1)
        _insert_attempt(conn, "i_001", "a_001")
        thin = footprint.Footprint(peak_rss_kb=TYPICAL_KB, peak_procs=1, samples=1)
        assert thin.observed is False
        assert (
            footprint.record(
                conn, RUN_ID, "i_001", "a_001", thin, step="EXECUTE", now=NOW
            )
            is None
        )
        assert footprint.read_observations(conn) == ([], 0)

    def test_the_sampler_thread_does_not_outlive_a_failing_child(self, tmp_path):
        """Stopped in a `finally`, so the process that raises leaves no thread
        behind. A run that leaked one per step would eventually be a run that
        could not start one."""
        import threading

        before = threading.active_count()
        sampler = footprint.TreeSampler(interval_s=0.01)
        with pytest.raises(subprocess.TimeoutExpired):
            footprint.run_watched(
                ["/bin/sh", "-c", "sleep 5"],
                sampler=sampler,
                input="",
                cwd=str(tmp_path),
                timeout=0.2,
            )
        assert threading.active_count() == before
