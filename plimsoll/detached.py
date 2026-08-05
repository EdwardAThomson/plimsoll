"""Detached operation — ``start`` / ``attach`` and the run lock (core-plan #16b).

The loop's whole purpose is to be left alone: ``start`` returns immediately
and the run survives the invoking terminal, SSH session, or parent process
dying. Detachment is ``start_new_session=True`` (a new session with no
controlling terminal, so the parent's SIGHUP never reaches the child) with
stdio redirected to ``.plimsoll/run.log``.

Mutual exclusion is an ``fcntl.flock`` on ``.plimsoll/run.lock``, acquired by
``start`` and inherited by the child via ``pass_fds``. A flock lives on the
open file description: the parent closes its copy after the spawn, the
child's inherited fd keeps the lock held for exactly the child's lifetime,
and any death — including SIGKILL — releases it. So ``start``'s own
acquisition is the refusal check: no pid-file staleness heuristics, no
probe-then-spawn race, and a second ``start`` against a live run raises
``AlreadyRunning``. ``.plimsoll/run.pid`` is informational only — for
``attach``, the watcher, and humans — never the mutual-exclusion mechanism.
It records whichever process is behind the run at the time, which is not
always this module's child: `cli.cmd_run`'s foreground preamble records
itself through ``record_pid`` and clears it through ``clear_pid``, because a
run has a process minutes before it has a loop.

The loop writes ``loop.heartbeat`` to the event stream (emitted in
``lifecycle.run_loop``); ``heartbeat_status`` is what ``progress`` and the
watcher (#17) read to tell "working" from "dead" — a killed loop reads as
*stale*, never as quiet.

The child entry is ``python -P -m plimsoll.detached``. ``sys.executable``
is absolute, per the core-plan #16b supervisor lesson (a unit that resolves
binaries against a login PATH reports active while finding nothing), and
``-P`` is what keeps the child importing the operator's plimsoll while it
runs with ``cwd=root``, which it must, since root is the tree the item's own
work happens in. See ``SAFE_PATH`` below for why the flag and not the
environment variable. The process boundary is the one place wall-clock time
is legitimately read; ``lifecycle.run_loop`` itself stays parameterized on
``now``.

``start_watcher`` spawns the #17 watcher beside that child, by the same
conventions (absolute interpreter, new session, stdio appended to a log
under ``.plimsoll/``), so an unattended run is supervised by default rather
than on the operator remembering. Two rules govern it, both from the
incident that made it necessary and its opposite. It never prevents the run:
a spawn failure is reported and returns ``None``, because a supervisor that
takes the workload down with it is worse than no supervisor. And it never
outlives the run: the loop's pid goes to ``--until-pid`` (see
``watcher.main``), since a run can end without ever writing ``run.ended``.
It is also never given the lock fd (``Popen`` closes what it is not handed),
because the flock must live exactly as long as the loop, and a watcher
holding a copy would refuse the next ``start`` after the loop had died.
"""

from __future__ import annotations

import argparse
import errno
import fcntl
import json
import os
import sqlite3
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

from plimsoll import inhibit, lifecycle, routes, safety, tiering
from plimsoll.db import ensure_state_dir, open_db, state_dir
from plimsoll.events import events_path, read_events
from plimsoll.executor import DelegateExecutor, LoopExecutor, select_executor
from plimsoll.faux_backend import FauxResponse, text_response, tool_call_response
from plimsoll.turn import Backend

PID_FILENAME = "run.pid"
LOCK_FILENAME = "run.lock"
LOG_FILENAME = "run.log"
WATCHER_LOG_FILENAME = "watcher.log"

# Every child spawned from here runs with ``cwd=root``, and it has to: root
# is the tree being built. ``-m`` prepends the working directory to
# ``sys.path``. Every tree this harness drives is a clone of this project, so
# each of those trees contains a ``plimsoll/``: without this flag the child
# imported the copy it was editing, and a run that broke the harness broke its
# own driver mid-flight. Recorded five times (DEVLOG.md, 2026-08-01/02),
# including a resume of r_6323a6e98c87 that re-blocked on the very parser it
# had just been handed a fix for, and a subprocess that read a v16 state.db as
# "newer than supported v15" because it resolved plimsoll from another tree.
#
# The flag and not ``PYTHONSAFEPATH=1``, for three reasons, the last decisive:
#
# - ``start`` takes an ``env`` from its caller and hands it on through
#   ``safety.agent_env``. An environment variable set here is one caller-built
#   dict away from being silently absent, and its absence looks like nothing.
#   The argv is built in this module and no caller can drop it.
# - Argv is visible: it is in ``ps``, and it is in whatever the operator was
#   shown. A detached process's environment is readable only out of
#   ``/proc/<pid>/environ`` by the same user, and only while it lives.
# - The environment is inherited; argv is not. The child's env reaches every
#   verify command, every delegate session and every tool the agent runs in
#   the tree under construction (``safety.agent_env`` defaults to
#   ``os.environ``). ``PYTHONSAFEPATH`` there would change the import
#   semantics of the built project's own test suite: a ``python -m pytest``
#   verify that relies on its rootdir being on ``sys.path`` would start
#   failing for a reason nothing in the harness explains. ``-P`` binds to
#   exactly the one process this module controls.
#
# Named once and used by both ``child_argv`` and ``watcher_argv``: the watcher
# is spawned the same way into the same directory and had the same defect.
SAFE_PATH = "-P"


class AlreadyRunning(lifecycle.LifecycleError):
    """A live run holds the worktree's lock — a second loop would corrupt
    the queue and the tree, so ``start`` refuses instead of launching it."""


def pid_path(root: str | Path) -> Path:
    """Where the last-started loop's pid is recorded (informational)."""
    return state_dir(root) / PID_FILENAME


def lock_path(root: str | Path) -> Path:
    """The run lock file; its flock is the one mutual-exclusion mechanism."""
    return state_dir(root) / LOCK_FILENAME


def log_path(root: str | Path) -> Path:
    """The detached loop's stdout/stderr, appended across restarts."""
    return state_dir(root) / LOG_FILENAME


def watcher_log_path(root: str | Path) -> Path:
    """The watcher child's stdout/stderr: its own file, not the loop's.

    Separate because the two answer different questions and are read at
    different times: ``run.log`` is what the run did, ``watcher.log`` is
    whether anything was watching it and what its delivery did. Alerts
    themselves go to ``.plimsoll/alerts.jsonl`` (``watcher.alerts_path``),
    which stays parseable precisely by not being this file.
    """
    return state_dir(root) / WATCHER_LOG_FILENAME


# --- start ------------------------------------------------------------------


def child_argv(
    root: str | Path,
    run_id: str,
    *,
    state_root: str | Path | None = None,
    backend: str = "faux",
    script: str | Path | None = None,
    model: str = "faux-1",
    executor: str | None = None,
    route: str | None = None,
    max_parallel: int = 1,
) -> list[str]:
    """The real child entry — absolute paths only (#16b supervisor lesson).

    ``SAFE_PATH`` goes immediately after the interpreter: it is an interpreter
    option, and anything after ``-m`` belongs to the module.

    ``executor=None`` sends no flag: the child selects for itself from its
    own environment, which is the one the choice must be truthful about.
    """
    argv = [
        sys.executable,
        SAFE_PATH,
        "-m",
        "plimsoll.detached",
        str(Path(root).resolve()),
        "--run-id",
        run_id,
        "--backend",
        backend,
        "--model",
        model,
    ]
    if max_parallel != 1:
        argv += ["--max-parallel", str(max_parallel)]
    if state_root is not None:
        argv += ["--state-root", str(Path(state_root).resolve())]
    if script is not None:
        argv += ["--script", str(Path(script).resolve())]
    if executor is not None:
        argv += ["--executor", executor]
    if route is not None:
        argv += ["--route", route]
    return argv


def start(
    root: str | Path,
    argv: list[str] | None = None,
    *,
    run_id: str | None = None,
    state_root: str | Path | None = None,
    backend: str = "faux",
    script: str | Path | None = None,
    model: str = "faux-1",
    executor: str | None = None,
    route: str | None = None,
    max_parallel: int = 1,
    env: dict[str, str] | None = None,
) -> int:
    """Spawn the detached loop and return its pid without waiting.

    Acquires the run lock (raising ``AlreadyRunning`` if a live run holds
    it), spawns the child in a new session with stdio appended to
    ``run.log``, hands the lock fd to the child, writes ``run.pid``, and
    returns. ``argv`` defaults to the real ``-m plimsoll.detached``
    entry built from ``run_id`` (required in that case); tests may pass a
    stub argv to exercise the detachment mechanics in isolation.

    Safety envelope (core-plan #18): refuses a main checkout that has
    linked worktrees, and the child's environment always goes through
    ``agent_env`` — ``SSH_AUTH_SOCK`` is stripped whether ``env`` was
    passed explicitly or inherited.
    """
    root = Path(root)
    safety.assert_not_main_checkout(root)
    env = safety.agent_env(env)
    ensure_state_dir(state_dir(root))
    if argv is None:
        if run_id is None:
            raise ValueError("start needs run_id to build the default child argv")
        argv = child_argv(
            root, run_id, state_root=state_root, backend=backend,
            script=script, model=model, executor=executor, route=route,
            # Dropped here for the whole life of the feature. `child_argv`
            # rendered the flag correctly and had a test proving it;
            # `start` took the parameter, ignored it, and defaulted the
            # child to serial. Since `--detach` is how every real run is
            # launched, parallelism shipped on 2026-08-01 and never once ran.
            max_parallel=max_parallel,
        )

    lock_fd = os.open(lock_path(root), os.O_RDWR | os.O_CREAT, 0o644)
    try:
        try:
            fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise AlreadyRunning(
                f"a run already holds {lock_path(root)}; refusing a second loop"
            ) from None
        log_fd = os.open(
            log_path(root), os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o644
        )
        try:
            proc = subprocess.Popen(
                argv,
                cwd=root,
                stdin=subprocess.DEVNULL,
                stdout=log_fd,
                stderr=log_fd,
                start_new_session=True,
                pass_fds=(lock_fd,),
                env=env,
            )
        finally:
            os.close(log_fd)
    finally:
        # The child's inherited copy shares the open file description, so
        # the flock stays held for exactly the child's lifetime; on a spawn
        # failure this same close releases it.
        os.close(lock_fd)
    # Through `record_pid`, which `cli.cmd_run` also uses for its foreground
    # preamble: the file has two writers now and one meaning, "the process
    # behind this run". This one wins, because from here the child is it.
    record_pid(root, proc.pid)
    return proc.pid


# --- the watcher beside the loop (core-plan #17) ----------------------------


def watcher_argv(
    root: str | Path,
    run_id: str,
    *,
    notify_cmd: str | None = None,
    until_pid: int | None = None,
    interval_s: float | None = None,
    ttl_s: float | None = None,
) -> list[str]:
    """The watcher child's argv, built here beside ``child_argv``.

    One place for both, deliberately: they share the ``sys.executable``
    absolute-interpreter rule (#16b), the ``SAFE_PATH`` flag and the
    ``-m plimsoll.<module>`` entry, so a correction to how a child is invoked
    applies to the watcher without anybody having to remember it exists. That
    is not hypothetical: the watcher is spawned with ``cwd=root`` too, and
    until 2026-08-02 it was reading its liveness rules out of the clone it was
    watching. Being the thing that reports a run dead makes it the worst
    possible candidate for running the code under construction.

    ``--alert-log`` is left off: ``watcher.main`` already defaults it to the
    watched root's ``.plimsoll/alerts.jsonl``, and naming it here would be a
    second copy of that default, free to drift from the first.
    """
    argv = [
        sys.executable,
        SAFE_PATH,
        "-m",
        "plimsoll.watcher",
        str(Path(root).resolve()),
        "--run-id",
        run_id,
    ]
    if notify_cmd is not None:
        argv += ["--notify-cmd", notify_cmd]
    if until_pid is not None:
        argv += ["--until-pid", str(until_pid)]
    if interval_s is not None:
        argv += ["--interval-s", str(interval_s)]
    if ttl_s is not None:
        argv += ["--ttl-s", str(ttl_s)]
    return argv


def start_watcher(
    root: str | Path,
    run_id: str,
    *,
    notify_cmd: str | None = None,
    until_pid: int | None = None,
    interval_s: float | None = None,
    ttl_s: float | None = None,
    env: dict[str, str] | None = None,
) -> int | None:
    """Spawn the watcher beside a detached loop; return its pid, or ``None``.

    Never raises, and that is the point rather than defensiveness. The run is
    already started by the time this is called, and a supervisor that can
    take the workload down with it is worse than no supervisor: any failure
    here is reported on stderr and the run carries on unwatched, which is
    strictly what every run before this did.

    Spawned exactly as the loop child is (absolute interpreter, new session
    so no terminal's SIGHUP reaches it, stdio appended to a log under
    ``.plimsoll/``), with one difference: no ``pass_fds``. The run lock must
    live for exactly the loop's lifetime, and a watcher holding an inherited
    copy of that fd would keep refusing ``start`` after the loop had died.
    """
    root = Path(root)
    try:
        ensure_state_dir(state_dir(root))
        log_fd = os.open(
            watcher_log_path(root), os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o644
        )
        try:
            proc = subprocess.Popen(
                watcher_argv(
                    root,
                    run_id,
                    notify_cmd=notify_cmd,
                    until_pid=until_pid,
                    interval_s=interval_s,
                    ttl_s=ttl_s,
                ),
                cwd=root,
                stdin=subprocess.DEVNULL,
                stdout=log_fd,
                stderr=log_fd,
                start_new_session=True,
                env=safety.agent_env(env),
            )
        finally:
            os.close(log_fd)
    except Exception as exc:  # noqa: BLE001 - reported, never propagated
        print(
            f"harness: watcher not started ({exc}); the run continues, but"
            " nothing will alert you if it halts. Start one by hand with:"
            f"\n  {sys.executable} {SAFE_PATH} -m plimsoll.watcher {root}"
            f" --run-id {run_id}",
            file=sys.stderr,
            flush=True,
        )
        return None
    return proc.pid


# --- liveness and staleness -------------------------------------------------


def last_heartbeat(events_file: str | Path, run_id: str) -> tuple[str, int | None] | None:
    """The run's last ``loop.heartbeat`` as ``(ts, pid)``, or ``None``."""
    beats = [
        e
        for e in read_events(events_file)
        if e["run_id"] == run_id and e["type"] == "loop.heartbeat"
    ]
    if not beats:
        return None
    return beats[-1]["ts"], beats[-1]["data"].get("pid")


def heartbeat_status(
    events_file: str | Path, run_id: str, *, now: int, ttl_s: int
) -> str:
    """``'fresh'`` / ``'stale'`` / ``'missing'`` — stale is never quiet.

    A killed loop's last beat ages past ``ttl_s`` and must be reported as
    *dead*, not read as "nothing happening"; a run that never beat at all is
    ``'missing'``, a distinct condition. ``now`` is a parameter (project
    convention); a corrupt stream raises rather than passing as quiet.
    """
    beat = last_heartbeat(events_file, run_id)
    if beat is None:
        return "missing"
    ts = datetime.fromisoformat(beat[0]).timestamp()
    return "fresh" if now - ts <= ttl_s else "stale"


def record_pid(root: str | Path, pid: int | None = None) -> int:
    """Record a pid in ``run.pid`` and return it; defaults to this process.

    ``start`` writes the detached child's pid here, and for a long time that
    was the only writer, which made the file mean "a loop was forked" rather
    than "a process is behind this run". Those come apart for minutes at a
    time: `cli.cmd_run` runs SURVEY, INTERPRET, PLAN, the freeze and the
    preamble commit in the foreground and only then forks. Through that whole
    window nothing had recorded a pid, so `progress` found none, `loop_alive`
    said no, and the operator's only instrument reported a healthy run as
    interrupted. So the foreground records itself here too, and the file means
    what its readers already assumed it meant.

    Informational still, never mutual exclusion: that is the flock on
    ``run.lock`` and nothing about it changes.
    """
    pid = os.getpid() if pid is None else pid
    ensure_state_dir(state_dir(root))
    pid_path(root).write_text(f"{pid}\n", encoding="utf-8")
    return pid


def clear_pid(root: str | Path, pid: int | None = None) -> bool:
    """Remove ``run.pid`` iff it still names ``pid`` (default: this process).

    The other half of `record_pid`, and the reason it is conditional. A pid
    file that outlives its process is this bug inverted: `progress` would read
    a pid nobody is behind, find it gone, and print DEAD at a run that simply
    finished its preamble. So a foreground process clears its own record on
    the way out.

    The condition is what makes that safe on the detach path. `start` has by
    then overwritten the file with the *child's* pid, which the parent must
    not delete: the child is the run. Compare-then-delete, so whoever wrote
    last keeps the record.
    """
    pid = os.getpid() if pid is None else pid
    if recorded_pid(root) != pid:
        return False
    try:
        pid_path(root).unlink()
    except OSError:
        return False
    return True


def recorded_pid(root: str | Path) -> int | None:
    """The pid in ``run.pid``, or ``None`` if unrecorded or unreadable.

    Split out of ``loop_alive`` so a monitor can *name* the pid it found
    dead. "The loop is not running" and "the loop is not running, pid 1375"
    are different messages to an operator holding a terminal.
    """
    try:
        return int(pid_path(root).read_text(encoding="utf-8").strip())
    except (FileNotFoundError, ValueError, OSError):
        return None


def pid_alive(pid: int) -> bool:
    """Signal-0 probe, with zombies counted as dead.

    EPERM means "alive but not ours" — still alive. A zombie is the opposite
    case: ``kill(pid, 0)`` succeeds because the pid is still allocated, but
    the process has exited and is only waiting to be reaped. Its loop is not
    running, and a monitor that says otherwise is the failure §7 is named
    after. This bites whenever the spawning process outlives the child
    without waiting on it; a detached run is reparented to init and reaped
    promptly, but nothing guarantees that ordering.
    """
    try:
        os.kill(pid, 0)
    except OSError as exc:
        return exc.errno == errno.EPERM
    try:
        stat = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8")
    except OSError:
        # No procfs, or the process vanished between the two probes. Fall
        # back to what the signal said rather than inventing a verdict.
        return True
    # Field 3 is the state code, and the fields before it include the comm in
    # parentheses, which may itself contain spaces — so split after the last
    # ')' rather than on whitespace from the start.
    _, _, rest = stat.partition(")")
    return rest.split()[0] != "Z" if rest.split() else True


def loop_alive(root: str | Path) -> bool:
    """Whether the recorded pid is a live process (signal 0 probe).

    This composes with ``heartbeat_status`` in the watcher: a live pid with
    a stale heartbeat is a hung loop, a dead pid is a killed one.
    """
    pid = recorded_pid(root)
    return pid is not None and pid_alive(pid)


# --- attach -----------------------------------------------------------------


def attach(root: str | Path, *, lines: int | None = None) -> str:
    """Observe a running loop without disturbing it: a read-only log tail.

    Opens ``run.log`` read-only and returns its content (the last ``lines``
    if given). Writes nothing anywhere — observation must not perturb the
    run; the event stream is equally observable via ``read_events``.
    """
    try:
        text = log_path(root).read_text(encoding="utf-8", errors="replace")
    except FileNotFoundError:
        return ""
    if lines is None:
        return text
    kept = text.splitlines(keepends=True)[-lines:]
    return "".join(kept)


# --- child entry ------------------------------------------------------------


def load_faux_script(path: str | Path) -> list[FauxResponse]:
    """JSON response specs → scripted ``FauxResponse``s for the child.

    Each spec is ``{"text": ...}`` or
    ``{"tool_calls": [[name, arguments], ...], "text": ...}``, mirroring
    ``text_response`` / ``tool_call_response`` — the child process cannot be
    handed Python objects, so the script crosses as data.
    """
    specs = json.loads(Path(path).read_text(encoding="utf-8"))
    responses: list[FauxResponse] = []
    for spec in specs:
        if spec.get("tool_calls"):
            responses.append(
                tool_call_response(
                    [(name, arguments) for name, arguments in spec["tool_calls"]],
                    text=spec.get("text", ""),
                )
            )
        else:
            responses.append(text_response(spec["text"]))
    return responses


def _build_backend(kind: str, script: str | None, model: str) -> Backend:
    if kind == "faux":
        if script is None:
            raise ValueError("--backend faux needs --script")
        from plimsoll.faux_backend import FauxBackend

        return FauxBackend(script=load_faux_script(script), model=model)
    # Imported lazily: the live adapter needs a key only when actually used.
    from plimsoll.live_backend import LiveBackend

    return LiveBackend(model=model)


def _recorded_config(conn, run_id: str) -> tuple[str | None, str | None]:
    """``(run.backend, run.model_tiers)`` for this run, or ``(None, None)``.

    Tolerant of a missing row and of a database older than v26: every unit
    test that drives the child without inserting a run row must not be made to
    insert one, and a pre-v26 database truthfully has no tiering. Both are read
    here rather than passed on argv, which is the difference between them and
    `--max-parallel` (`cmd_resume`).
    """
    try:
        row = conn.execute(
            "SELECT backend, model_tiers FROM run WHERE id = ?", (run_id,)
        ).fetchone()
    except sqlite3.OperationalError:
        return None, None
    if row is None:
        return None, None
    return row[0], row[1]


def _resolve_route(flag: str | None, recorded: str | None, executor: str | None):
    """The route this child runs on, most specific source first.

    ``--route`` is what `cli.cmd_run` passes for a fresh detach and is the
    operator's explicit answer. Then the run row, which a resume has and the
    flag does not, and which beats both remaining sources for the reason
    `cmd_resume` gives about `executor` and `model`: a run whose transport
    changed between launch and resume has one series of numbers under two
    configurations. `--executor` comes next because it still names two of the
    four routes and a caller that passes it has said something; the environment
    is the last resort, and it is what every pre-route launch used.

    ``--executor`` is deliberately below the row rather than above it. It
    cannot express `openrouter` (it would map `loop` onto `api`), and
    `cmd_resume` passes it alongside a row that already agrees with it, so
    ranking it higher would silently move an OpenRouter run onto Anthropic at
    its first resume.
    """
    if flag is not None:
        return routes.ROUTES[flag]
    known = routes.get(recorded)
    if known is not None:
        return known
    if executor is not None:
        return routes.route_for_executor_kind(executor)
    return routes.select(os.environ)


def _record_executor(conn, run_id: str, executor: str) -> None:
    """Record the executor choice on the run row (core-plan-1b 1b-5).

    Guarded on the stream, not the row: once ``run.started`` has been
    emitted, the event has already told the world which executor this run's
    numbers belong to, and a resume under a different flag (or a changed
    environment) must not make the row contradict it. Before that first
    emission the row is still this process's to set.
    """
    (count,) = conn.execute(
        "SELECT COUNT(*) FROM event WHERE run_id = ? AND type = 'run.started'",
        (run_id,),
    ).fetchone()
    if count:
        return
    with conn:
        conn.execute(
            "UPDATE run SET executor = ? WHERE id = ?", (executor, run_id)
        )


def main(argv: list[str] | None = None) -> int:
    """The detached child: open the state, build the backend, drive the run."""
    parser = argparse.ArgumentParser(prog="python -m plimsoll.detached")
    parser.add_argument("root", help="worktree root the run builds in")
    parser.add_argument("--run-id", required=True)
    parser.add_argument(
        "--state-root",
        default=None,
        help="where .plimsoll/ lives (default: the worktree root)",
    )
    parser.add_argument(
        "--max-parallel",
        type=int,
        default=1,
        help="how many independent inquiry items may run at once. 1 (the"
        " default) is fully serial whatever the checklist declares; each"
        " concurrent item is a whole session being billed at the same time.",
    )
    parser.add_argument("--backend", choices=("faux", "live"), default="faux")
    parser.add_argument("--script", default=None, help="faux backend: JSON response script")
    parser.add_argument(
        "--model",
        default="faux-1",
        help="delegate: a claude CLI alias or full id; loop: an API model id",
    )
    parser.add_argument(
        "--executor",
        choices=("loop", "delegate"),
        default=None,
        help="who owns the tool loop (SPEC.md §16); default: 'loop' iff an"
        " API key or OpenRouter route is configured, else 'delegate'",
    )
    parser.add_argument(
        "--route",
        choices=tuple(routes.ROUTES),
        default=None,
        help="which transport carries the bytes and who is billed. Absent, the"
        " child reads `run.backend` off the row it was pointed at, so a"
        " resumed run cannot change transport by having been launched"
        " differently.",
    )
    args = parser.parse_args(argv)

    # First line in run.log, before anything that can fail. `-P` decides which
    # `plimsoll/` this process imported, and the whole cost of the bug it
    # fixes was that nothing ever said which one won: a wrong copy surfaced
    # hours later as a stale parser, or as "state.db is schema v16, newer than
    # supported v15" with no hint that the reader came from another tree.
    # Naming both paths on one line makes them comparable at a glance, and
    # this is written where `attach` and the operator already look.
    print(
        f"harness: {Path(__file__).resolve().parent} driving {Path(args.root).resolve()}",
        flush=True,
    )

    root = Path(args.root)
    state_root = Path(args.state_root) if args.state_root else root
    scripted_faux = args.backend == "faux" and args.script is not None
    conn = open_db(state_root)
    # Read before anything is built. Both of these are the run's own record of
    # how it is configured (`cmd_resume`'s rule: a setting on argv only is a
    # setting a resumed run silently changes), and the transport has to be
    # built from them rather than from what this process happened to be
    # launched with.
    recorded_backend, recorded_tiers = _recorded_config(conn, args.run_id)
    step_models = tiering.ModelPlan.from_json(args.model, recorded_tiers).as_mapping()
    route = (
        None
        if scripted_faux
        else _resolve_route(args.route, recorded_backend, args.executor)
    )
    if route is None:
        # A scripted faux backend is a configured route in its own right: the
        # loop path runs it without any key, so neither the environment nor the
        # run row has a say.
        executor_kind = args.executor or "loop"
        backend = _build_backend(args.backend, args.script, args.model)
        planner = backend
        executor = (
            LoopExecutor(backend=backend, model=args.model, step_models=step_models)
            if step_models
            else None
        )
    else:
        executor_kind = route.executor_kind
        # Every route needs a planner backend: growth is a harness-side model
        # call of PLAN's shape rather than an item step, so it needs a
        # transport even where a delegate owns the tool loop. Without it an
        # open delegate run reaches its growth boundary with nobody to ask and
        # ends on the checklist it froze.
        planner = routes.build_backend(route, model=args.model, root=root)
        # `run_item` never touches ``backend`` when an executor is given, and
        # the delegate has no transport of ours to touch.
        backend = None if executor_kind == "delegate" else planner
        executor = routes.build_executor(
            route, model=args.model, step_models=step_models, backend=backend
        )
    try:
        _record_executor(conn, args.run_id, executor_kind)
        # Held for exactly the run's duration (1b-10, SPEC §7): a suspended
        # host freezes the run in the worst shape — alive-looking, not
        # progressing. Absence warns to run.log and the run proceeds.
        with inhibit.inhibited(args.run_id):
            status = lifecycle.run_loop(
                conn,
                events_path(state_root),
                args.run_id,
                backend,
                root,
                now=int(time.time()),
                model=args.model,
                max_parallel=args.max_parallel,
                control_root=state_root,
                executor=executor,
                planner=planner,
                # A live clock, not the frozen ``now``: each step boundary
                # re-reads it so the heartbeat actually advances (1b-11).
                clock=lambda: int(time.time()),
            )
    finally:
        conn.close()
    print(f"run_loop returned {status!r}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
