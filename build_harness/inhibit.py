"""Suspend inhibition around long runs (core-plan-1b 1b-10, SPEC §7).

An overnight eval run once froze because the host suspended: a real-time
timer stops with the machine, so the run neither failed nor progressed — the
worst failure shape available, alive-looking and not. The fix is to hold a
``systemd-inhibit`` lock for exactly the run's lifetime, and to *warn* when
that is impossible: inhibition is protection, never a precondition, so a
host without systemd still runs (SPEC §7 — a suspend-capable host is a
configuration the harness warns about, not one it refuses).

The shape is a **holder process**, not an argv-prefix wrap of the loop
child. ``systemd-inhibit CMD`` between ``start``'s spawn and the loop would
make ``run.pid`` record the wrapper and carry the inherited lock fd through
an extra exec — both load-bearing detachment mechanisms (see
``detached.py``). Instead the loop child itself spawns

    systemd-inhibit --what=sleep:idle --who=build-harness \\
        --why=<run id> --mode=block sleep infinity

and terminates it in a ``finally``. The inhibitor lock lives on the holder's
D-Bus connection, so it is released the moment the holder dies — on normal
exit via the explicit terminate, and on any abnormal death of the loop
process the orphaned holder is at worst a bounded leak until reboot, never a
stuck run.

**A holder that starts is not a holder that holds.** In an unprivileged LXC
container ``systemd-inhibit`` resolves on PATH and spawns without error, then
exits 1 with ``Failed to inhibit: Access denied`` — no logind session to take
the lock against. Both warning paths below were therefore skipped and the run
proceeded believing it was protected. That is the module's own subject matter
turned on itself: the docstring above calls a frozen run "alive-looking and
not", and this was an inhibitor with exactly that shape. So the holder is now
watched briefly after spawn, and a holder that exits is reported as the
failure it is, with the reason it gave.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from collections.abc import Iterator
from contextlib import contextmanager

INHIBIT_BINARY = "systemd-inhibit"

# How long to watch the holder before believing it. `systemd-inhibit` fails
# on the D-Bus round trip, so a refusal lands in milliseconds; a holder still
# alive after this has taken the lock. Paid once per run.
HOLDER_GRACE_S = 1.0


def _warn_stderr(message: str) -> None:
    print(message, file=sys.stderr, flush=True)


def inhibit_argv(run_id: str) -> list[str]:
    """The holder-process argv: block sleep and idle for the run's lifetime.

    ``sleep infinity`` is the holder body — it exists only to keep the
    inhibitor lock alive and is only ever exec'd on a host where
    ``systemd-inhibit`` resolved, i.e. a systemd host with GNU coreutils.
    """
    return [
        INHIBIT_BINARY,
        "--what=sleep:idle",
        "--who=build-harness",
        f"--why=run {run_id}",
        "--mode=block",
        "sleep",
        "infinity",
    ]


def _died_immediately(holder, grace_s: float) -> tuple[int, str] | None:
    """``(exit_code, stderr)`` if the holder gave up, ``None`` if it is holding.

    Waiting *for* the process is the check: a holder whose job is to live
    until terminated proves it took the lock by not exiting. Reading the
    refusal out of stderr is what makes the warning actionable — "Access
    denied" and "Failed to connect to bus" are different operator problems.
    """
    try:
        code = holder.wait(timeout=grace_s)
    except subprocess.TimeoutExpired:
        return None  # still alive after the grace window: it is holding
    detail = ""
    if getattr(holder, "stderr", None) is not None:
        detail = (holder.stderr.read() or "").strip()
    return code, detail


@contextmanager
def inhibited(
    run_id: str,
    *,
    which=shutil.which,
    popen=subprocess.Popen,
    warn=_warn_stderr,
    grace_s: float = HOLDER_GRACE_S,
) -> Iterator[subprocess.Popen | None]:
    """Hold a suspend inhibitor while the body runs; absence warns, never fails.

    Yields the holder ``Popen`` when inhibition is active, ``None`` when it
    is not — because ``systemd-inhibit`` is absent, because spawning it
    failed (``OSError``), or because it started and then refused the lock.
    All three degradations warn once and let the body run: a missing
    inhibitor risks a frozen run, but refusing to run at all would be
    strictly worse. Body exceptions propagate untouched; the holder is
    terminated in ``finally`` either way.
    """
    if which(INHIBIT_BINARY) is None:
        warn(
            "systemd-inhibit not found: host suspend is not inhibited and a"
            " sleeping machine will freeze this run mid-flight (SPEC §7)"
        )
        yield None
        return
    try:
        holder = popen(
            inhibit_argv(run_id),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            # Was DEVNULL. The refusal is written here, and discarding it left
            # the one warning that matters with nothing to say.
            stderr=subprocess.PIPE,
            text=True,
        )
    except OSError as exc:
        warn(
            f"systemd-inhibit failed to start ({exc}): host suspend is not"
            " inhibited for this run (SPEC §7)"
        )
        yield None
        return
    refusal = _died_immediately(holder, grace_s)
    if refusal is not None:
        code, detail = refusal
        warn(
            f"systemd-inhibit exited {code} instead of holding"
            f"{f' ({detail})' if detail else ''}: host suspend is NOT inhibited"
            " for this run despite the binary being present — an unprivileged"
            " container has no logind session to lock against. A suspending"
            " host will freeze this run mid-flight (SPEC §7)"
        )
        yield None
        return
    try:
        yield holder
    finally:
        holder.terminate()
        holder.wait()
