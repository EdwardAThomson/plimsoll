"""What a worker actually costs, sampled from the run that is paying it.

`capacity.WORKER_MEMORY_MB` decides how many `claude -p` sessions a machine is
allowed to run at once, and until this module it had never been measured. The
comment above that constant said exactly what measuring it would take:

    sampling the peak RSS of a delegate step's whole process tree (the
    `claude -p` session, the node processes it forks, and the verify suite
    beside them) across enough real steps to have a distribution rather than
    an anecdote

and said it could not be done from a worktree with no live run in it. That is
still true of a worktree. It is not true of the harness, which forks those
trees itself and is the only observer that never has to go looking for them.
So the instrument lives here, on the inside, and the constant stays a constant
until the instrument has said otherwise enough times to be believed.

**What is sampled.** One observation is one delegate step's process subtree:
the `claude -p` child this harness forked, every descendant it forks, and
whatever those run. Summed RSS across the subtree, sampled on a timer, and the
largest sum any single instant showed is that step's peak. Only delegate step
subtrees are recorded (:data:`SOURCE_DELEGATE`); the ``source`` column exists
so that a route added later cannot join its numbers to this distribution by
accident, because a LOOP-executor worker is the harness's own process and a
Codex worker is a different program, and neither is the thing the constant is
sizing.

**Why summed RSS and not PSS.** RSS counts a page in every process that maps
it, so a session and the five processes it forked are charged for their shared
text more than once. The hand-sample of run ``r_4ee74497d0f8`` measured the
same step at 402 MB summed RSS and 302 MB PSS across five processes, so the
over-count is real and it is about a third. It is kept anyway, for two
reasons. The cheap one: ``smaps_rollup`` costs a kernel page-table walk per
read where ``statm`` is a preformatted line, which is the difference between
sampling being free and sampling being a cost. The one that decides it: an
over-count reserves more memory per worker and dispatches a narrower batch,
and a narrower batch is the error this whole arithmetic is supposed to make
instead of the other one.

**The verify suite.** The harness-side verify runs outside the delegate
(SPEC.md §16 P1) and is not sampled here, which sounds like a gap and is not
one. A worker is never inside a delegate step and a harness-side verify at the
same instant: the steps of an attempt are sequential, and in a parallel batch
the verify happens in the land phase, at `isolation.LandingOrder`'s barrier.
So a worker's peak is the larger of its two phases, the delegate session is
the larger of the two on every step either hand-sample measured, and reserving
the delegate session's tail covers the phase that is not sampled. Whatever the
delegate itself runs inside its session -- a test suite it decided to run, a
build -- is inside the subtree and is sampled, because it is forked by the
child we are rooted on.

**Where the sampler is rooted, and why that is the whole point.** On
``Popen.pid``, taken from the fork itself, by the process that performed the
fork. Both hand-samples were taken from outside by a watcher that had to find
the run's processes in ``/proc``, and both lost their first items when
``--detach`` re-exec'd the run into ``plimsoll.detached`` under a new pid while
the sampler stayed rooted on the old one. Nothing here can lose an item that
way: the re-exec happens before any item runs, every delegate step is forked by
whichever process survived it, and the pid is handed to the sampler by the call
that created it rather than discovered by a scan. There is no window in which
the sampler is rooted on a pid the harness is not itself holding open.

Pid recycling is bounded for the same reason. The root pid cannot be reused
while it is an unreaped child of ours, and the sampler is stopped in the
``finally`` of the call that reaps it; the one instant that could straddle the
reap would over-count one process, which raises a peak and therefore reserves
more. Descendant pids read from ``children`` can in principle be recycled
between the read and the ``statm`` that follows it, with the same bounded and
same-direction consequence.

**Nothing here may fail a run.** Every read is wrapped, the sampler thread
catches everything it can catch, and a sampler that read nothing yields a zero
footprint that is never recorded. On a kernel without ``/proc`` -- a Mac, a
BSD, a Windows box -- every read fails, every footprint is zero, no
observation is ever recorded, and :func:`worker_estimate` therefore never
leaves the guess. The harness runs identically and says, correctly, that it
measured nothing.
"""

from __future__ import annotations

import hashlib
import math
import os
import sqlite3
import subprocess
import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

__all__ = [
    "SAMPLE_INTERVAL_S",
    "SOURCE_DELEGATE",
    "MIN_OBSERVATIONS",
    "MIN_RUNS",
    "Footprint",
    "TreeSampler",
    "WorkerEstimate",
    "descendants",
    "start_time",
    "run_watched",
    "record",
    "worker_estimate",
]

# How often the tree is measured, in seconds.
#
# Defended in both directions, because both are real errors.
#
# Too coarse and the peak is missed. A `claude -p` session on this project's
# own build items has a mean of 16.2 minutes (PARALLEL-BUILD.md §3), so the
# session's own heap growth is in no danger from any interval considered here;
# what a coarse interval misses is a short-lived fork inside the session, which
# is exactly the term that took r_4ee74497d0f8's heaviest step from one process
# to five. A subtree member that lives for less than one interval can be missed
# entirely, so the interval is the shortest process lifetime this instrument
# claims to see, and it is written down here rather than left implicit. Both
# hand-samples used 2 s and 5 s and neither author claimed to have justified
# it; at 5 s a four-second test run inside a step is a coin flip.
#
# Too fine and the harness spends real CPU watching itself, on a box where CPU
# starvation was already a live hypothesis for a verify that failed four times
# (`capacity.py`'s opening). So it was measured rather than assumed: one sample
# of a six-process tree on this machine costs 405 microseconds, which at 1 Hz
# is 0.04% of one core per worker and 0.3% across the widest batch this harness
# will dispatch. At 50 ms it would be 0.8% per worker and 6.5% across eight,
# which is a run measurably slower for the sake of catching forks that live for
# a twentieth of a second and cannot move a peak measured in hundreds of MB.
#
# Recorded on every observation, so a later change to this number is visible in
# the data instead of silently redefining what the older rows mean.
SAMPLE_INTERVAL_S = 1.0

# A ceiling on one sample's work. A tree this wide is not a delegate session
# and reading all of it would make the sample expensive at exactly the moment
# the machine is busiest. Truncating under-counts, which is the wrong
# direction, so it is counted and recorded: `procs` on the observation says how
# many processes the peak instant actually summed.
MAX_TREE_PROCS = 512

# What forked the tree. Only this one is recorded today, and only this one is
# read by `worker_estimate`; see the module docstring.
SOURCE_DELEGATE = "delegate"

_PAGE_SIZE = os.sysconf("SC_PAGE_SIZE") if hasattr(os, "sysconf") else 4096


@dataclass(frozen=True)
class Footprint:
    """One subtree's peak, and enough about the sampling to judge it.

    ``samples`` is how many instants were measured, and a low count is the
    reason `record` refuses some footprints: a step that ended before the
    sampler had looked at it three times has not had its peak observed, it has
    had one arbitrary instant of it observed.
    """

    peak_rss_kb: int = 0
    peak_procs: int = 0
    samples: int = 0
    interval_s: float = SAMPLE_INTERVAL_S

    @property
    def observed(self) -> bool:
        """Whether this is a measurement rather than the absence of one."""
        return self.samples >= MIN_SAMPLES_PER_STEP and self.peak_rss_kb > 0


# Under this many sampling instants, a footprint is an anecdote about one
# moment rather than a peak, and is not recorded. Three is the smallest count
# that can show a rise and a fall; at `SAMPLE_INTERVAL_S` it means a step must
# have run for a couple of seconds to be counted, which every real delegate
# step does and every early failure does not.
MIN_SAMPLES_PER_STEP = 3


def _rss_kb(pid: int) -> int:
    """One process's resident size in KiB, or 0 if it cannot be read.

    ``statm``'s second field is resident pages. Preformatted by the kernel and
    read in one go, which is what makes a sample cost microseconds. A process
    that exited between the ``children`` read and this one gives ENOENT and
    contributes nothing, which is correct: it is not resident any more.
    """
    try:
        resident = int(Path(f"/proc/{pid}/statm").read_text().split()[1])
    except (OSError, ValueError, IndexError):
        return 0
    return resident * _PAGE_SIZE // 1024


def _children(pid: int) -> list[int]:
    """This process's direct children, from ``/proc/<pid>/task/<pid>/children``.

    A subtree descent rather than a full ``/proc`` scan with a ppid map: the
    scan costs a read per process on the box, most of which belong to somebody
    else, where this costs a read per process in the tree we forked. On a
    kernel built without ``CONFIG_PROC_CHILDREN`` the file is absent, every
    descent returns nothing, and the sampler measures the root alone -- an
    under-count, and the one place this module errs downward. It is left
    unrepaired rather than papered over with a ppid scan, because the scan's
    cost is paid on every sample by every kernel to protect the one that does
    not ship the file, and the failure is visible: a delegate step recorded
    with ``procs == 1`` is a step whose forks were not seen.
    """
    try:
        raw = Path(f"/proc/{pid}/task/{pid}/children").read_text()
    except OSError:
        return []
    try:
        return [int(part) for part in raw.split()]
    except ValueError:
        return []


def subtree_rss_kb(root_pid: int) -> tuple[int, int]:
    """(summed RSS in KiB, processes counted) for ``root_pid``'s whole subtree.

    Depth-first from the root, bounded by `MAX_TREE_PROCS`. Never raises: a
    tree being read while it exits is the normal case, not the exception.
    """
    total = 0
    counted = 0
    seen: set[int] = set()
    stack = [root_pid]
    while stack and counted < MAX_TREE_PROCS:
        pid = stack.pop()
        if pid in seen:
            continue  # a recycled pid cannot make us loop
        seen.add(pid)
        rss = _rss_kb(pid)
        if rss:
            total += rss
            counted += 1
        stack.extend(_children(pid))
    return total, counted


def _proc_stat(pid: int) -> tuple[str, int] | None:
    """(state letter, start time in clock ticks) for one pid, or None if gone.

    Start time is field 22 of ``/proc/<pid>/stat`` and, with the pid, names one
    process for the life of the boot: a recycled pid has a later start time.
    Parsed from after the last ``)`` because the command name before it may
    contain spaces and parentheses of its own.
    """
    try:
        raw = Path(f"/proc/{pid}/stat").read_text()
    except OSError:
        return None
    try:
        fields = raw[raw.rindex(")") + 2 :].split()
        return fields[0], int(fields[19])
    except (ValueError, IndexError):
        return None


def start_time(pid: int) -> int | None:
    """One live process's start time, or None for a dead or zombie one."""
    stat = _proc_stat(pid)
    if stat is None or stat[0] == "Z":
        return None
    return stat[1]


def descendants(root_pid: int) -> dict[int, int]:
    """Every live process under ``root_pid``, as pid -> start time.

    The same descent `subtree_rss_kb` makes, bounded the same way, and
    excluding the root, whose identity the caller holds by other means (it is
    the caller's own unreaped child). The pair is an identity, where a bare
    pid is only an address: `supervise.reap_tree` kills by it.
    """
    found: dict[int, int] = {}
    seen = {root_pid}
    stack = _children(root_pid)
    while stack and len(found) < MAX_TREE_PROCS:
        pid = stack.pop()
        if pid in seen:
            continue
        seen.add(pid)
        started = start_time(pid)
        if started is not None:
            found[pid] = started
        stack.extend(_children(pid))
    return found


class TreeSampler:
    """A thread that watches one process subtree and remembers its largest sum.

    It also remembers *who* was in the subtree (`members`, since 2026-12-06):
    every process seen under the root at any sample, by pid and start time.
    The peak needs only the sum, but the step's cleanup needs the names, and
    needs them from before the root exited, because a process whose parent has
    gone is reparented and can no longer be found by descending from anything
    (`supervise.reap_tree`). This is the one observer already walking the tree
    on a timer, so the membership is kept here instead of by a second walker.

    Created before the fork and started with the pid the fork returned, so the
    root is never guessed. `result` is readable at any time and is a zero
    `Footprint` until the first successful sample, which is what a caller on a
    platform with no ``/proc`` sees for the whole of a run.

    ``read`` is injectable for one reason: the control that proves a failing
    read cannot fail an item has to be able to make the read fail.
    """

    def __init__(
        self,
        *,
        interval_s: float | None = None,
        read: Callable[[int], tuple[int, int]] | None = None,
    ) -> None:
        # Resolved here rather than as default arguments, which would bind
        # `SAMPLE_INTERVAL_S` at import and make the interval the one thing in
        # this module a test could not vary.
        self._interval = SAMPLE_INTERVAL_S if interval_s is None else interval_s
        self._read = subtree_rss_kb if read is None else read
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._peak_kb = 0
        self._peak_procs = 0
        self._samples = 0
        self._members: dict[int, int] = {}

    @property
    def members(self) -> dict[int, int]:
        """pid -> start time for every process seen under the root so far.

        Dead ones included: the reader checks each against ``/proc`` again
        before acting on it, and a pid whose start time no longer matches is
        somebody else's process and is left alone.
        """
        return dict(self._members)

    @property
    def result(self) -> Footprint:
        return Footprint(
            peak_rss_kb=self._peak_kb,
            peak_procs=self._peak_procs,
            samples=self._samples,
            interval_s=self._interval,
        )

    def start(self, pid: int) -> None:
        if self._thread is not None:
            return
        self._thread = threading.Thread(
            target=self._loop, args=(pid,), name=f"footprint-{pid}", daemon=True
        )
        self._thread.start()

    def stop(self) -> Footprint:
        """Stop sampling and return what was seen. Safe to call twice."""
        self._stop.set()
        thread, self._thread = self._thread, None
        if thread is not None:
            thread.join(timeout=self._interval * 2 + 1.0)
        return self.result

    def _loop(self, pid: int) -> None:
        """Sample until stopped. Swallows everything: this is a watcher.

        A sampler that raised would take the thread down with the exception
        unreported, and worse, a sampler that could raise would be one more
        thing between an item and its completion. There is nothing it could
        learn that is worth that, so a read that fails simply produces no
        sample, and the footprint says so by staying small.
        """
        while True:
            try:
                total, procs = self._read(pid)
            except Exception:  # noqa: BLE001 - a watcher never decides anything
                total, procs = 0, 0
            if total > 0:
                self._samples += 1
                if total > self._peak_kb:
                    self._peak_kb = total
                    self._peak_procs = procs
            try:
                # A second descent, separate from the injectable ``read`` so a
                # test that fakes the measurement does not also have to fake
                # the membership. One sample of a six-process tree was
                # measured at 405 microseconds (see `SAMPLE_INTERVAL_S`), so
                # doubling it is still under a tenth of a percent of a core.
                self._members.update(descendants(pid))
            except Exception:  # noqa: BLE001 - a watcher never decides anything
                pass
            if self._stop.wait(self._interval):
                return


def run_watched(
    argv: list[str],
    *,
    sampler: TreeSampler,
    input: str | None = None,  # noqa: A002 - mirrors subprocess.run's name
    cwd: object = None,
    env: object = None,
    timeout: float | None = None,
) -> subprocess.CompletedProcess:
    """``subprocess.run`` with the child's subtree sampled while it runs.

    No longer how a delegate step is forked (2026-12-06): that is
    `supervise.run_supervised`, which reads the step's output as a stream and
    takes this function's sampler in the same way. Kept as the plain form of
    the same idea, for a caller that wants a child watched and has no stream
    to read.

    Same contract as the call it replaces, including that a `TimeoutExpired`
    still leaves here as a `TimeoutExpired`. ``sampler`` is the caller's, so
    what was measured before a timeout is still readable from it afterwards:
    a step that ran for an hour and was killed is the most memory-hungry step
    a run has, and dropping its footprint because it failed would bias the
    distribution toward the steps that were cheap enough to finish.

    The sampler is stopped in a ``finally``, so no thread outlives the call
    even if the call raises.
    """
    proc = subprocess.Popen(
        argv,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        cwd=cwd,
        env=env,
    )
    try:
        sampler.start(proc.pid)
        try:
            out, err = proc.communicate(input, timeout=timeout)
        except subprocess.TimeoutExpired:
            proc.kill()
            # Drain rather than abandon: a killed child with full pipes is how
            # `subprocess.run` deadlocks, which is why it does the same thing.
            out, err = proc.communicate()
            raise subprocess.TimeoutExpired(argv, timeout or 0.0, out, err) from None
        except BaseException:
            proc.kill()
            proc.wait()
            raise
    finally:
        sampler.stop()
        # The pipes are ours to close whichever way this went.
        for stream in (proc.stdin, proc.stdout, proc.stderr):
            if stream is not None:
                try:
                    stream.close()
                except OSError:
                    pass
    return subprocess.CompletedProcess(argv, proc.returncode, out, err)


# --- the record ------------------------------------------------------------


def _footprint_id(run_id: str, attempt_id: str, step: str) -> str:
    digest = hashlib.sha256(f"{run_id}\x00{attempt_id}\x00{step}".encode()).hexdigest()
    return f"wf_{digest[:12]}"


def record(
    conn: sqlite3.Connection,
    run_id: str,
    item_id: str,
    attempt_id: str,
    footprint: Footprint,
    *,
    step: str,
    now: int,
    source: str = SOURCE_DELEGATE,
) -> str | None:
    """Store one subtree's peak, returning its id, or None if nothing was seen.

    Refuses a footprint that is not a measurement (`Footprint.observed`), so
    an unsampled route, a platform with no ``/proc`` and a step that died in
    its first second all leave the table alone rather than filling the
    distribution with zeros and single instants.

    ``INSERT OR REPLACE`` on an id derived from the attempt and step: a step
    that somehow runs twice within one attempt updates its row instead of
    raising, on `devlog`'s reasoning. This is a recorder for a watcher, and a
    watcher that can end an item by writing to the database is no better than
    one that can end it by reading ``/proc``, so every database error from here
    is swallowed and the item continues unaffected.
    """
    if not footprint.observed:
        return None
    footprint_id = _footprint_id(run_id, attempt_id, step)
    try:
        with conn:
            conn.execute(
                "INSERT OR REPLACE INTO worker_footprint"
                " (id, run_id, item_id, attempt_id, step, source, peak_rss_kb,"
                "  peak_procs, samples, interval_ms, observed_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    footprint_id,
                    run_id,
                    item_id,
                    attempt_id,
                    step,
                    source,
                    footprint.peak_rss_kb,
                    footprint.peak_procs,
                    footprint.samples,
                    int(footprint.interval_s * 1000),
                    now,
                ),
            )
    except sqlite3.Error:
        return None
    return footprint_id


# --- from observations to a number -----------------------------------------

# How many delegate step subtrees, and from how many runs, before the harness
# stops guessing.
#
# This is the judgement the whole change turns on, and the bar is deliberately
# above what the two existing hand-samples clear. r_4ee74497d0f8 measured 18
# steps in one run and r_96187080b710 measured 7 in another; both watchers said
# in their own words that two runs is not a distribution and that this file's
# standard should not be lowered to accept them. Taken together those two are
# 25 observations from 2 runs, and they still would not qualify here.
#
# 30 is not a magic number, it is the smallest count at which the statistic
# below stops being the maximum. Nearest-rank p95 of n samples takes the
# ceil(0.95n)-th, which for n < 20 is the largest value in the set: a threshold
# under 20 would mean "measured" was a synonym for "one unlucky step". At 30 it
# is the second largest, so exactly one anomaly is tolerated and no more.
#
# 3 runs is the other half, and it is the half that answers the hand-samplers.
# Thirty steps from one run is one machine state, one checklist and one time of
# day; the variation that makes a distribution out of a set of numbers is
# between runs, not within one. Requiring three means the first two runs
# against a target contribute their observations and change nothing, which is
# the correct behaviour and not a shortcoming.
MIN_OBSERVATIONS = 30
MIN_RUNS = 3

# The tail, not the middle. Being wrong about the mean costs a slightly narrow
# batch; being wrong about the tail means the OOM killer decides which worker
# dies, and it does not consult the checklist. Nearest-rank, so the value
# returned is always one that was actually observed rather than an interpolation
# between two that were.
QUANTILE = 0.95

# What the quantile does not cover, spent in the only direction that is cheap
# to be wrong in. Three things it stands for: the sampler cannot see a spike
# shorter than `SAMPLE_INTERVAL_S`; the observations are of the steps this
# target has run so far and not of the heaviest step it will ever run; and
# `MAX_TREE_PROCS` and a missing ``children`` file both truncate downward. It
# is a judgement rather than a measurement and is labelled as one -- but it is
# a judgement about how much to over-reserve, which is the error that costs a
# narrower batch, and the number it modifies is measured.
SAFETY_FACTOR = 1.5

# Reservations are rounded up to this, so an estimate never lands a megabyte
# under a boundary and so two nearby estimates give the same batch width.
ROUND_TO_MB = 64

# Below this, the observations are not of what this is supposed to measure.
# The lowest per-step peak either hand-sample recorded was 276 MB, for a whole
# `claude -p` session; a p95 under 256 MB means the sampler watched something
# that was not one, and the guess is the better answer. Never a floor applied
# to the number -- the estimate is refused outright and the run says it is
# unmeasured, because a floor would report a measurement that was not taken.
MIN_CREDIBLE_MB = 256


@dataclass(frozen=True)
class WorkerEstimate:
    """What one worker should be assumed to want, and where that came from.

    ``measured`` is the flag that rides into `run.started` as
    ``worker_memory_measured``. It is true when, and only when, this run's
    arithmetic used a number computed from this target's own recorded
    observations: enough of them, from enough runs, landing somewhere credible.
    Everything else -- no table, too few rows, rows from too few runs, a
    database that would not answer, a number too small to be a session -- is
    false, and ``reason`` says which.
    """

    mb: int
    measured: bool
    reason: str
    observations: int = 0
    runs: int = 0
    p50_mb: int | None = None
    p95_mb: int | None = None

    def pinned(self) -> dict:
        return {
            "worker_memory_mb": self.mb,
            "worker_memory_measured": self.measured,
            "worker_memory_source": self.reason,
            "worker_memory_observations": self.observations,
            "worker_memory_runs": self.runs,
            "worker_memory_p50_mb": self.p50_mb,
            "worker_memory_p95_mb": self.p95_mb,
        }


def _nearest_rank(values: list[int], quantile: float) -> int:
    """The ceil(q*n)-th smallest. ``values`` must be sorted and non-empty."""
    rank = max(1, math.ceil(quantile * len(values)))
    return values[min(rank, len(values)) - 1]


def _round_up_mb(kb: float) -> int:
    mb = math.ceil(kb / 1024)
    return int(math.ceil(mb / ROUND_TO_MB) * ROUND_TO_MB)


def read_observations(
    conn: sqlite3.Connection,
    *,
    exclude_run_id: str | None = None,
    source: str = SOURCE_DELEGATE,
) -> tuple[list[int], int]:
    """Every recorded peak in KiB (sorted), and how many distinct runs made them.

    ``exclude_run_id`` is how a run is kept from being informed by itself, and
    it is not a nicety. Without it the number a batch is sized with would move
    under the run as its own steps finished, so the value pinned at run start
    would stop describing the arithmetic being done, two dispatches in one run
    could disagree for reasons no reader could reconstruct, and a run that
    happened to start with one heavy step would narrow itself for the rest of
    its life. A run is informed only by runs that ended before it began.

    Returns empty on any database error, including the table not existing at
    all, which is what a state.db older than this schema looks like.
    """
    sql = "SELECT peak_rss_kb, run_id FROM worker_footprint WHERE source = ?"
    params: list[object] = [source]
    if exclude_run_id is not None:
        sql += " AND run_id <> ?"
        params.append(exclude_run_id)
    try:
        rows = conn.execute(sql, params).fetchall()
    except sqlite3.Error:
        return [], 0
    peaks = sorted(int(row[0]) for row in rows)
    return peaks, len({row[1] for row in rows})


def worker_estimate(
    conn: sqlite3.Connection | None,
    *,
    guess_mb: int,
    exclude_run_id: str | None = None,
) -> WorkerEstimate:
    """What this run should reserve per worker, and whether it measured it.

    ``guess_mb`` is `capacity.WORKER_MEMORY_MB` and is what comes back in every
    case except the one where the bar is cleared. A first run against a target
    has no table rows and therefore gets the guess with ``measured`` false,
    which is exactly what every run did before this module existed.

    ``conn`` may be None for the callers that have no database in hand
    (`capacity.affordable_workers` called bare, every unit test of the
    arithmetic); that is the guess too, and it says so.
    """
    if conn is None:
        return WorkerEstimate(guess_mb, False, "no state database in hand: the estimate")
    peaks, runs = read_observations(conn, exclude_run_id=exclude_run_id)
    n = len(peaks)
    if n < MIN_OBSERVATIONS or runs < MIN_RUNS:
        return WorkerEstimate(
            guess_mb,
            False,
            f"the estimate: {n} observation(s) from {runs} run(s),"
            f" {MIN_OBSERVATIONS} from {MIN_RUNS} needed",
            observations=n,
            runs=runs,
        )
    p50_kb = _nearest_rank(peaks, 0.5)
    p95_kb = _nearest_rank(peaks, QUANTILE)
    reserved = _round_up_mb(p95_kb * SAFETY_FACTOR)
    p50_mb, p95_mb = math.ceil(p50_kb / 1024), math.ceil(p95_kb / 1024)
    if reserved < MIN_CREDIBLE_MB:
        return WorkerEstimate(
            guess_mb,
            False,
            f"the estimate: {n} observation(s) reserve only {reserved} MiB,"
            f" under the {MIN_CREDIBLE_MB} MiB a delegate session has ever cost",
            observations=n,
            runs=runs,
            p50_mb=p50_mb,
            p95_mb=p95_mb,
        )
    return WorkerEstimate(
        reserved,
        True,
        f"measured: p{int(QUANTILE * 100)} of {n} delegate step subtree(s)"
        f" from {runs} run(s) at {p95_mb} MiB, times {SAFETY_FACTOR:g}",
        observations=n,
        runs=runs,
        p50_mb=p50_mb,
        p95_mb=p95_mb,
    )
