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
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

# What one concurrent worker should be assumed to want. A delegate step is a
# whole `claude -p` session — a node process plus whatever it spawns — and an
# item's verify is frequently a full test suite beside it. This is an estimate
# and is named as one; it is deliberately generous, because the cost of
# over-reserving is a narrower batch and the cost of under-reserving is the
# OOM killer choosing which worker dies.
WORKER_MEMORY_MB = 1024

# Kept back for everything that is not this run: the operator's shell, the
# editor, the host's own services. A run that consumes the last megabyte has
# taken the machine, not used it.
HEADROOM_MB = 512


@dataclass(frozen=True)
class Capacity:
    """What we could read, and how. ``available_mb`` is None when unreadable."""

    available_mb: int | None
    source: str

    def render(self) -> str:
        if self.available_mb is None:
            return f"- memory: UNREADABLE   (probe: {self.source})"
        return f"- memory available: {self.available_mb} MiB   (probe: {self.source})"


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


def probe() -> Capacity:
    """Read available memory, preferring the limit that would actually kill."""
    cgroup = _cgroup_available_mb()
    if cgroup is not None:
        return Capacity(cgroup, "/sys/fs/cgroup/memory.max minus memory.current")
    meminfo = _meminfo_available_mb()
    if meminfo is not None:
        return Capacity(meminfo, "/proc/meminfo MemAvailable")
    return Capacity(None, "no cgroup limit and /proc/meminfo unreadable")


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
