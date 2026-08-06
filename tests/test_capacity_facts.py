"""Capacity facts pinned at run start, and the vocabulary that keeps them
distinct from SPEC.md §5's ceiling (LATER.md, "The harness does not know what
machine it is on").

Three things were left open when `a084867` landed the capacity probe. Two of
them are tested here.

**Nothing recorded what the probe saw.** `environment.py` probes the toolchain
at run start and pins it into the prompt; memory and CPU are the same class of
run-start fact and reached neither the run row nor the stream, so a run that
was throttled could not be told apart afterwards from one that was not. They
are now pinned in `run.started`'s `data`, which needs no column. The test that
matters is the one that starts where a real caller starts: a module-level
function that builds the right dict, reached by nothing, is this project's
signature failure and would pass a test written against the function.

**Capacity was conflated with the §5 ceiling.** They answer different
questions: the ceiling is spend the operator set and it makes an unbounded
open run safe to walk away from; capacity is the machine nobody set and it
makes concurrency safe. A run inside its budget and out of memory is not over
its ceiling. That fix is docstrings, comments and where each value is read, so
the test asserts each module disclaims the other rather than asserting
behaviour that was never wrong.

The third, that `WORKER_MEMORY_MB` is a guess, is deliberately not fixed:
measuring it means observing a real worker's peak RSS, which cannot be done
from a worktree, and a differently-sourced guess would read as measured. It is
instead pinned beside the reading with `worker_memory_measured` false, and
that flag is asserted here so the honesty is machine-readable rather than a
comment.

**Amendment, 2026-08-06 (schema v28).** The third one is now fixed, and not by
tuning the constant: `plimsoll/footprint.py` samples the peak summed RSS of
each delegate step's own process subtree from inside the harness that forked
it, records it in `state.db`, and `capacity.worker_memory` reserves a measured
number once there are thirty of them from three runs. Everything asserted below
still holds and still passes, because it is asserted of `Capacity.pinned()`
called with no estimate, which remains the guess with `worker_memory_measured`
false and is what every caller with no database in hand gets. What a run does
with observations, and what it does with none, is `tests/test_worker_memory.py`.
"""

from __future__ import annotations

import pytest

from plimsoll import bounds, capacity, detached
from plimsoll.db import open_db
from plimsoll.events import events_path, read_events
from plimsoll.lifecycle import run_loop

RUN_ID = "r_000000000001"
NOW = 1_753_747_200

# The keys a reader needs to answer "was this run throttled". The reading
# alone does not answer it: whether 2000 MiB was tight depends on what a
# worker was assumed to want and what was held back.
REQUIRED_FACTS = (
    "memory_available_mb",
    "memory_probe",
    "cpus",
    "cpu_probe",
    "worker_memory_mb",
    "worker_memory_measured",
    "headroom_mb",
)


def _missing_capacity_facts(started_data: dict) -> list[str]:
    """What a `run.started` payload fails to pin. Empty means fully pinned.

    Shared by the assertion and by its negative control, so the control tests
    the same checker that the real test trusts.
    """
    facts = started_data.get("capacity")
    if not isinstance(facts, dict):
        return ["capacity"]
    return [key for key in REQUIRED_FACTS if key not in facts]


def _insert_run(conn, run_id=RUN_ID, **overrides):
    row = {
        "id": run_id,
        "prompt": "p",
        "mode": "closed",
        "goal": "g",
        "disposition": "create",
        "backend": "faux",
        "model": "faux-1",
        "preset": "full",
        "started_at": NOW,
    }
    row.update(overrides)
    cols = ", ".join(row)
    marks = ", ".join("?" for _ in row)
    with conn:
        conn.execute(f"INSERT INTO run ({cols}) VALUES ({marks})", tuple(row.values()))


def _started_events(path) -> list[dict]:
    return [e for e in read_events(path) if e["type"] == "run.started"]


# --- the pin, from where a real caller starts --------------------------------


class TestRunStartPinsTheMachine:
    def test_the_run_driver_pins_capacity_in_run_started(self, tmp_path):
        """Zero items: the driver emits `run.started` and verifies the goal.

        Entered through `run_loop`, not through the function that builds the
        payload, because the gap this closes was never that no code could
        record the machine. It was that nothing did.
        """
        conn = open_db(tmp_path)
        _insert_run(conn)
        path = events_path(tmp_path)

        assert run_loop(conn, path, RUN_ID, None, tmp_path, now=NOW) == "goal_verified"

        (started,) = _started_events(path)
        assert _missing_capacity_facts(started["data"]) == []

    def test_the_detached_process_entry_pins_it_too(self, tmp_path):
        """The real process entry, which is how a run actually starts."""
        root = tmp_path / "repo"
        root.mkdir(parents=True)
        conn = open_db(root)
        _insert_run(conn)
        conn.close()

        argv = [str(root), "--run-id", RUN_ID, "--executor", "delegate"]
        assert detached.main(argv) == 0

        (started,) = _started_events(events_path(root))
        assert _missing_capacity_facts(started["data"]) == []

    def test_the_pinned_reading_is_this_machine(self, tmp_path):
        """A pin of nulls on a machine that can be read is not a record."""
        conn = open_db(tmp_path)
        _insert_run(conn)
        path = events_path(tmp_path)
        run_loop(conn, path, RUN_ID, None, tmp_path, now=NOW)

        facts = _started_events(path)[0]["data"]["capacity"]
        live = capacity.probe()
        # Read seconds apart on a live box, so equality is not on offer; that
        # both readings exist and agree about readability is.
        assert (facts["memory_available_mb"] is None) == (live.available_mb is None)
        assert facts["memory_available_mb"] is None or facts["memory_available_mb"] > 0
        assert facts["memory_probe"] == live.source
        assert facts["cpus"] is None or facts["cpus"] > 0

    def test_a_resume_does_not_re_pin(self, tmp_path):
        """`run.started` stays exactly one event, so the pin stays the reading
        the run actually started under."""
        conn = open_db(tmp_path)
        _insert_run(conn)
        path = events_path(tmp_path)
        run_loop(conn, path, RUN_ID, None, tmp_path, now=NOW)
        with conn:
            conn.execute("UPDATE run SET ended_at = NULL WHERE id = ?", (RUN_ID,))
        run_loop(conn, path, RUN_ID, None, tmp_path, now=NOW)

        assert len(_started_events(path)) == 1

    def test_capacity_facts_control_an_unpinned_payload_is_reported_missing(self):
        """Negative control for `-k "capacity and control"`.

        The pre-fix payload, verbatim: every run-start fact the stream carried
        before this change, and no capacity. The checker the tests above trust
        must report it, or those tests are asserting nothing. A partial pin is
        included because a payload with a `capacity` key holding half the
        arithmetic reads as recorded while still not answering the question.
        """
        pre_fix = {
            "mode": "closed",
            "preset": "full",
            "model": "faux-1",
            "backend": "faux",
            "executor": "loop",
            "ceiling": None,
        }
        assert _missing_capacity_facts(pre_fix) == ["capacity"]
        assert _missing_capacity_facts({"capacity": {"memory_available_mb": 2000}}) == [
            "memory_probe",
            "cpus",
            "cpu_probe",
            "worker_memory_mb",
            "worker_memory_measured",
            "headroom_mb",
        ]


# --- what the probe reads, and what it admits it guessed ---------------------


class TestTheProbeReadsBothFacts:
    def test_cpus_are_read_from_this_machine(self):
        """LATER.md asked for CPU beside memory: same class of fact, and a run
        that took four times as long as its twin is a question asked later."""
        c = capacity.probe()
        assert c.cpus is None or c.cpus > 0
        assert c.cpu_source

    def test_an_unreadable_cpu_count_does_not_raise(self, monkeypatch):
        """Fails open like every other reading here. This runs on the
        run-start path, and a probe that can stop a run from starting is worse
        than no probe."""
        monkeypatch.setattr(capacity, "_cgroup_cpus", lambda: None)
        monkeypatch.setattr(capacity, "_schedulable_cpus", lambda: None)
        c = capacity.probe()
        assert c.cpus is None
        assert c.cpu_source
        assert "cpus" in c.pinned()

    def test_the_worker_estimate_is_pinned_as_unmeasured(self):
        """The one item deliberately left unfixed. Nobody has measured a
        worker's peak RSS, so the record says so rather than presenting a
        constant as an observation."""
        facts = capacity.probe().pinned()
        assert facts["worker_memory_mb"] == capacity.WORKER_MEMORY_MB
        assert facts["worker_memory_measured"] is False

    def test_render_shows_both_readings(self):
        shown = capacity.Capacity(2048, "test", 4.0, "test-cpu").render()
        assert "2048 MiB" in shown
        assert "cpus: 4" in shown


# --- capacity is not a ceiling ----------------------------------------------


class TestTheTwoBoundsStayApart:
    """A comprehension bug before it is a behaviour bug, so the assertions are
    about what the two modules say they are. This codebase's comments carry
    more of the design than its structure does; a silent re-merge of the two
    vocabularies would pass every behavioural test in the suite."""

    def test_capacity_disclaims_the_spend_ceiling(self):
        assert "not SPEC.md §5's ceiling" in capacity.__doc__

    def test_bounds_disclaims_the_machine(self):
        assert "none of them is about the machine" in bounds.__doc__

    def test_no_bound_reads_the_machine(self):
        """The structural half. `bounds` computes from the db and the run's
        own history; the moment it reads memory, a spend ceiling has started
        answering a question it cannot answer."""
        source = bounds.__doc__ or ""
        assert not hasattr(bounds, "probe")
        assert not [n for n in dir(bounds) if "memory" in n.lower()]
        assert "capacity.py" in source

    def test_capacity_holds_no_power_to_end_a_run(self):
        """It narrows a batch and returns; it raises nothing and ends nothing.
        `bounds` raises typed refusals, and that asymmetry is the design."""
        assert not [
            n
            for n in dir(capacity)
            if isinstance(getattr(capacity, n), type)
            and issubclass(getattr(capacity, n), BaseException)
        ]
        starved = capacity.Capacity(available_mb=1, source="test")
        allowed, reason = capacity.affordable_workers(4, starved)
        assert allowed == 1 and reason is not None

    @pytest.mark.parametrize("available_mb", [64_000, 2560, None])
    def test_the_narrowing_re_probes_rather_than_reading_the_pin(
        self, monkeypatch, available_mb
    ):
        """Where each value is read is half the distinction. The pin is a
        record of run start; a dispatch decision taken minutes or hours later
        takes its own reading, because the machine changes under a run while a
        budget does not."""
        calls = []

        def fake_probe():
            calls.append(1)
            return capacity.Capacity(available_mb, "test")

        monkeypatch.setattr(capacity, "probe", fake_probe)
        capacity.affordable_workers(4)
        assert calls == [1]
