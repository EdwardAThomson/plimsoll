"""What the machine can actually take, read before work is dispatched.

Nothing in this harness has ever asked. It will start a run, fork a delegate
session, and let that session fork more processes, without once checking
whether there is memory to do it in. `--max-parallel` bounds concurrency in
*items*, which is a count of work rather than a measure of the machine, and
those are only the same number on a box with room to spare.

That gap was found on 2026-08-01 while trying to explain a verify that failed
four times during a live run and passed six times out of six afterwards,
including three passes under deliberate CPU starvation. Memory exhaustion was a
better hypothesis than either of mine and the evidence closed it off too
(`memory.events` reports `oom_kill 0`, and this container has no limit set at
all), so this module is not the fix for that failure. It is the instrument that
would have answered the question from the run's own data instead of from a
container that cannot read its own kernel log.

Two readings, in order of authority:

**The cgroup**, when one imposes a limit. In a container the host's total is a
fiction: `free` reports the host's 8GB while the cgroup may cap the container
far lower, and it is the cap that kills you.

**`/proc/meminfo`'s `MemAvailable`**, otherwise. Deliberately not
`MemFree` — a healthy Linux box holds most of its memory as reclaimable page
cache, so `MemFree` reads as alarming on a machine that is entirely fine, and
a check built on it would refuse to work at all.

Everything here fails open. A machine we cannot measure gets the benefit of the
doubt, because a capacity probe that blocks a run on its own inability to read
a file has invented a failure rather than prevented one.

**Capacity is not SPEC.md §5's ceiling, and the two answer different
questions.** §5's ceiling is about spend: it is what makes an unbounded open
run safe to walk away from, it is fixed by the operator when the run is
created, it alerts and the run continues. Capacity is about the machine: it is
what makes *concurrency* safe, nobody sets it, it is re-read at every dispatch
because the machine changes underneath a run while a budget does not, and it
narrows a batch instead of alerting. A run that is within budget and out of
memory is not over its ceiling, it is about to be killed, and no ceiling in
`bounds.py` would have seen it coming. Nothing here reads a ceiling and nothing
in `bounds.py` reads the machine; the vocabularies are kept apart on purpose,
because the one word covering both is how an operator comes to believe that a
run inside its budget is a run that is safe to dispatch work on.

**What is pinned, and where.** `probe()` is read once at run start and pinned
into `run.started` (`Capacity.pinned`, written by `lifecycle`), for the same
reason `environment.py` pins the toolchain: a run that was throttled cannot
otherwise be told apart afterwards from one that was not, which is precisely
the question run r_b2c588921361's own data could not answer. Those pinned facts
are a record, never an input: `affordable_workers` re-probes, because a value
read at run start is stale by the time a batch is dispatched.
"""

from __future__ import annotations

import os
import sqlite3
from dataclasses import dataclass
from pathlib import Path

from plimsoll import footprint

# What one concurrent worker should be assumed to want. A delegate step is a
# whole `claude -p` session — a node process plus whatever it spawns — and an
# item's verify is frequently a full test suite beside it. This is an estimate
# and is named as one; it is deliberately generous, because the cost of
# over-reserving is a narrower batch and the cost of under-reserving is the
# OOM killer choosing which worker dies.
#
# It is still a guess on 2026-08-02 and is deliberately left as one. Measuring
# it honestly means observing a real worker: sampling the peak RSS of a
# delegate step's whole process tree (the `claude -p` session, the node
# processes it forks, and the verify suite beside them) across enough real
# steps to have a distribution rather than an anecdote. That cannot be done
# from a worktree with no live run in it, and a number sourced from something
# other than a measurement (`free` on an idle box, a container's own limit,
# another project's figure) would read as measured while being exactly as
# unfounded as this one, minus the label. So it keeps the label. Every run now
# pins it beside the reading it was applied to, with `worker_memory_measured`
# false, so a reader of a narrowed run can see which half of the arithmetic
# was observed and which half was assumed.
#
# **Amendment, 2026-08-06.** Every sentence above still holds and the number is
# unchanged: nothing here has been tuned, and a value sourced from `free` or a
# container's own limit would still be a guess wearing a measurement's label.
# What changed is that the measurement the paragraph describes is now taken, by
# the only observer that never has to go looking for the processes: the
# harness itself, which forks them. `plimsoll/footprint.py` samples the peak
# summed RSS of each delegate step's whole process subtree and records it in
# `state.db`; `worker_memory` below reads those observations back and returns
# a measured reservation once there are enough of them, from enough runs, to be
# a distribution rather than the anecdote the two hand-samples of 2026-08-05
# admitted they were. Until then this constant is what every run uses, and
# `worker_memory_measured` stays false and says which.
#
# So this is now the *floor of evidence*, not the answer: it is what a run
# reserves when it has not measured, which is every first run against a target
# and every run on a machine with no readable `/proc`.
WORKER_MEMORY_MB = 1024
WORKER_MEMORY_MEASURED = False

# Kept back for everything that is not this run: the operator's shell, the
# editor, the host's own services. A run that consumes the last megabyte has
# taken the machine, not used it.
HEADROOM_MB = 512


@dataclass(frozen=True)
class Capacity:
    """What we could read, and how. A reading is None when unreadable.

    ``cpus`` is how many CPUs this process may actually use, which on a
    throttled container is not how many the host has. It is recorded and never
    acted on: memory is what the OOM killer counts, and a starved CPU makes a
    run slow rather than dead. LATER.md asked for it because it is the same
    class of fact as memory, and a run that took four times as long as its
    twin is a question somebody will ask later.
    """

    available_mb: int | None
    source: str
    cpus: float | None = None
    cpu_source: str = ""

    def render(self) -> str:
        if self.available_mb is None:
            memory = f"- memory: UNREADABLE   (probe: {self.source})"
        else:
            memory = (
                f"- memory available: {self.available_mb} MiB   (probe: {self.source})"
            )
        if self.cpus is None:
            return memory
        return f"{memory}\n- cpus: {self.cpus:g}   (probe: {self.cpu_source})"

    def pinned(self, worker: footprint.WorkerEstimate | None = None) -> dict:
        """The run-start record, for ``run.started``'s ``data``.

        Both readings and both constants, because the reader's question is
        "was this run throttled", and the reading alone does not answer it:
        whether 2000 MiB was tight depends on what a worker was assumed to
        want and what was held back, and neither of those is in the reading.
        ``worker_memory_measured`` says which of the two the run had rather
        than leaving it to a comment nobody reading a run's data will see.

        ``worker`` is `worker_memory`'s verdict for this run, and omitting it
        pins the guess with ``worker_memory_measured`` false, which is the
        answer for every caller with no database in hand, and was the only
        answer any caller could give before 2026-08-06. Four further keys ride
        with it (``worker_memory_source``, ``_observations``, ``_runs``,
        ``_p50_mb``, ``_p95_mb``) so that a reader of a narrowed run can see not
        only whether the number was measured but out of how much, and can tell
        "no observations yet" apart from "plenty, and they say this".
        """
        worker = worker if worker is not None else unmeasured_worker()
        return {
            "memory_available_mb": self.available_mb,
            "memory_probe": self.source,
            "cpus": self.cpus,
            "cpu_probe": self.cpu_source,
            **worker.pinned(),
            "headroom_mb": HEADROOM_MB,
        }


def _cgroup_available_mb() -> int | None:
    """Available memory inside this cgroup's limit, or None if uncapped."""
    try:
        limit = Path("/sys/fs/cgroup/memory.max").read_text().strip()
        if limit == "max":
            return None  # no cap: the cgroup tells us nothing /proc will not
        current = int(Path("/sys/fs/cgroup/memory.current").read_text().strip())
        return max(0, (int(limit) - current) // (1024 * 1024))
    except (OSError, ValueError):
        return None


def _meminfo_available_mb() -> int | None:
    try:
        for line in Path("/proc/meminfo").read_text().splitlines():
            if line.startswith("MemAvailable:"):
                return int(line.split()[1]) // 1024
    except (OSError, ValueError, IndexError):
        return None
    return None


def _cgroup_cpus() -> tuple[float, str] | None:
    """CPUs this cgroup's quota allows, or None if uncapped or unreadable.

    ``cpu.max`` is "quota period" in microseconds, or "max period" when no
    quota is set. Same order of authority as memory: a container capped at
    half a CPU has half a CPU, whatever ``nproc`` says.
    """
    try:
        quota, period = Path("/sys/fs/cgroup/cpu.max").read_text().split()
        if quota == "max":
            return None
        cpus = int(quota) / int(period)
    except (OSError, ValueError):
        return None
    if cpus <= 0:
        return None
    return cpus, "/sys/fs/cgroup/cpu.max quota over period"


def _schedulable_cpus() -> tuple[float, str] | None:
    """CPUs this process is allowed on, which is not always what the box has."""
    try:
        return float(len(os.sched_getaffinity(0))), "sched_getaffinity"
    except (AttributeError, OSError):
        count = os.cpu_count()
        return (float(count), "os.cpu_count") if count else None


def _cpus() -> tuple[float | None, str]:
    reading = _cgroup_cpus() or _schedulable_cpus()
    if reading is None:
        return None, "no cgroup quota and no schedulable-CPU count"
    return reading


def probe() -> Capacity:
    """Read the machine, preferring the limit that would actually kill.

    Fails open in every direction: an unreadable reading is None and no
    exception leaves here, because this is called on the run-start path and a
    probe that can stop a run from starting is worse than no probe at all.
    """
    cpus, cpu_source = _cpus()
    cgroup = _cgroup_available_mb()
    if cgroup is not None:
        return Capacity(
            cgroup,
            "/sys/fs/cgroup/memory.max minus memory.current",
            cpus,
            cpu_source,
        )
    meminfo = _meminfo_available_mb()
    if meminfo is not None:
        return Capacity(meminfo, "/proc/meminfo MemAvailable", cpus, cpu_source)
    return Capacity(
        None, "no cgroup limit and /proc/meminfo unreadable", cpus, cpu_source
    )


def unmeasured_worker() -> footprint.WorkerEstimate:
    """The guess, labelled as one. What a caller with no database gets."""
    return footprint.WorkerEstimate(
        WORKER_MEMORY_MB,
        WORKER_MEMORY_MEASURED,
        "the estimate: no observations consulted",
    )


def worker_memory(
    conn: sqlite3.Connection | None, *, exclude_run_id: str | None = None
) -> footprint.WorkerEstimate:
    """What one worker should be reserved, and whether anybody measured it.

    The one door between the recorded observations and the arithmetic. Called
    twice per run with the same arguments and therefore with the same answer:
    once by `lifecycle._emit_run_started_once`, which pins it, and once per
    dispatch by `isolation.parallel_batch`, which spends it. Those two agreeing
    is not a coincidence to be maintained, it is `exclude_run_id`: a run is
    informed only by runs that ended before it began, so nothing this run
    observes can move the number underneath its own pin.

    Deliberately *not* re-derived from the machine the way `probe` is. The
    reading re-probes at every dispatch because the machine changes under a run
    while the run watches; what a `claude -p` session costs is a property of
    the work, not of the moment, and a number that changed mid-run would make
    two narrowings in one run disagree for reasons no reader could reconstruct.

    Fails to the guess in every direction: no connection, no table, an
    unreadable database, too few observations, too few runs, or a number too
    small to be a delegate session. See `footprint.worker_estimate`.
    """
    return footprint.worker_estimate(
        conn, guess_mb=WORKER_MEMORY_MB, exclude_run_id=exclude_run_id
    )


def affordable_workers(
    requested: int,
    capacity: Capacity | None = None,
    *,
    worker_mb: int = WORKER_MEMORY_MB,
    headroom_mb: int = HEADROOM_MB,
) -> tuple[int, str | None]:
    """How many of ``requested`` workers there is memory for, and why not more.

    Returns ``(allowed, reason)``; ``reason`` is None when nothing was cut, so
    a caller can log the narrowing without inventing a message for the common
    case where there was none.

    Never returns zero. One worker at a time is what the harness did for its
    whole life before parallelism existed, and refusing to run anything because
    memory looks tight would turn a capacity check into an outage. If there is
    genuinely no memory, the OOM killer is a better judge of that than a
    constant in this file.

    ``capacity=None`` probes here rather than reading what was pinned at run
    start, and that is the point: this answers "is it safe to dispatch this
    batch now", so it takes a reading now. The run-start pin answers a
    different question, asked afterwards by a reader. Nothing in this function
    is a §5 ceiling: it never ends a run, never alerts, and narrows a batch the
    caller then dispatches in full.
    """
    capacity = probe() if capacity is None else capacity
    if capacity.available_mb is None:
        return requested, None  # unmeasurable: fail open, say nothing
    usable = capacity.available_mb - headroom_mb
    allowed = max(1, usable // worker_mb)
    if allowed >= requested:
        return requested, None
    return allowed, (
        f"{capacity.available_mb} MiB available ({capacity.source}) leaves room"
        f" for {allowed} worker(s) at {worker_mb} MiB each with {headroom_mb} MiB"
        f" held back; {requested} were ready"
    )
