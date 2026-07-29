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
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from collections.abc import Iterator
from contextlib import contextmanager

INHIBIT_BINARY = "systemd-inhibit"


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


@contextmanager
def inhibited(
    run_id: str,
    *,
    which=shutil.which,
    popen=subprocess.Popen,
    warn=_warn_stderr,
) -> Iterator[subprocess.Popen | None]:
    """Hold a suspend inhibitor while the body runs; absence warns, never fails.

    Yields the holder ``Popen`` when inhibition is active, ``None`` when it
    is not — either because ``systemd-inhibit`` is absent or because
    spawning it failed (``OSError``). Both degradations warn once and let
    the body run: a missing inhibitor risks a frozen run, but refusing to
    run at all would be strictly worse. Body exceptions propagate untouched;
    the holder is terminated in ``finally`` either way.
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
            stderr=subprocess.DEVNULL,
        )
    except OSError as exc:
        warn(
            f"systemd-inhibit failed to start ({exc}): host suspend is not"
            " inhibited for this run (SPEC §7)"
        )
        yield None
        return
    try:
        yield holder
    finally:
        holder.terminate()
        holder.wait()
