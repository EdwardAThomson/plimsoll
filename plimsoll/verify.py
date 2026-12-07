"""Running an item's verify commands, and the receipt every execution leaves.

Split out of ``loop.py`` (SPEC.md §11, DIVERGENCES.md D15). Ticks are
receipt-gated (core-plan #12): what this module guarantees is that *every*
completed execution — pass, fail or exit 2 — has written a receipt and emitted
``verify.ran`` before it returns, so the gate in ``run_item`` never has to
trust a claim it cannot check. The gate itself lives in ``plimsoll.receipts``;
what happens to a verdict lives in ``run_item``. This module only runs the
commands and records what they did.

``_run_shell`` is the project's verify envelope (core-plan #18): the userns
sandbox with ``.env`` masked where the kernel allows it, ``safety.agent_env()``
either way, and a hang converted to exit 124 rather than an exception.
``amend.py`` borrows it deliberately, so that an amendment's negative control
is judged in the same envelope as the verify it is replacing.

**Which shell that envelope is** used to be nobody's decision and therefore
everybody's assumption. Both arms of ``_run_shell`` reached ``/bin/sh`` (the
sandbox arm ends ``exec sh -c <command>``, the degraded arm was
``subprocess.run(shell=True)``), and on this machine ``/bin/sh`` is dash. PLAN
was never told that, wrote the differential check the task asked for as
``diff <($PY -m filters.wc < f) <(/usr/bin/wc < f)``, and 7 of run
``r_d8fd827fa511``'s 20 frozen verify commands used bash process substitution
across seven items. Dash cannot parse it; every receipt carried
``sh: 1: Syntax error: "(" unexpected``. The three parked items' modules were
correct and their test suites passed under bash, so the harness discarded three
good model sessions over a shell dialect.

So the shell is now **resolved once** (``resolve_shell``), **recorded** on the
run row (``run.verify_shell``, schema v20), **stated to PLAN** in its prompt,
**checked at freeze** with ``<shell> -n`` (``plan.validate_verify_syntax``), and
**read back** here rather than probed again (``shell_for_run``). The reading
back is the load-bearing half: a freeze that parses under one binary while the
verify executes under another is the same bug with extra steps.
"""

from __future__ import annotations

import hashlib
import json
import os
import shlex
import shutil
import signal
import sqlite3
import subprocess
import time
from collections.abc import Callable
from pathlib import Path

from plimsoll import receipts, safety
from plimsoll.db import LIVE_VERIFY_SQL
from plimsoll.events import append_event

# What ``sh`` has always meant here, and what every run frozen before schema
# v20 executed under: both arms of ``_run_shell`` reached it and neither said
# so. It is also the floor, since POSIX sh exists on every box this could run on,
# so it is the default for every entry point that has not been handed the
# run's recorded answer.
POSIX_SHELL = "/bin/sh"

# ``-n`` reads the command and does not execute it, so this only has to cover
# the parse. Ten seconds is the same order as ``safety.sandbox_available``'s
# probe and costs nothing on the path that answers in milliseconds.
SYNTAX_CHECK_TIMEOUT_S = 10

# A shell that could not be started at all. 127 is the shell's own convention
# for "command not found", which is exactly what a recorded shell missing from
# this machine is; ``amend.NOTHING_RAN`` already reads it that way.
SHELL_NOT_FOUND = 127


def resolve_shell() -> str:
    """Choose the shell this run's verifies are written for and run under.

    Called **once**, at run start, by ``cli.cmd_run``, which records the answer
    on the run row. Nothing else calls it: every other reader takes the
    recorded value through ``shell_for_run``, because two independent probes
    are two answers that can differ, and the whole defect here was a command
    validated against one shell and executed by another.

    bash when there is one, ``/bin/sh`` otherwise. Preferring bash is a choice
    about what PLAN can express rather than about correctness: process
    substitution, ``[[`` and arrays are what a model reaches for unprompted,
    and a box with bash installed has no reason to refuse them. An **absolute
    path**, so that a PATH difference between the process that froze the
    checklist and the process that runs the loop cannot swap the binary
    underneath a frozen command.
    """
    return shutil.which("bash") or POSIX_SHELL


def shell_for_run(conn: sqlite3.Connection, run_id: str) -> str:
    """The shell recorded for this run (schema v20), never a fresh probe.

    NULL, or a run row that predates the column, reads back as ``POSIX_SHELL``.
    That is the truthful answer for those rows rather than a guess: every run
    frozen before v20 executed its verifies under ``/bin/sh``, because that is
    what ``shell=True`` and the sandbox's ``exec sh -c`` both were. Re-probing
    instead would hand a frozen checklist a binary it was never checked
    against, which is this defect pointed the other way.
    """
    row = conn.execute(
        "SELECT verify_shell FROM run WHERE id = ?", (run_id,)
    ).fetchone()
    if row is None or not row[0]:
        return POSIX_SHELL
    return str(row[0])


def syntax_error(command: str, *, shell: str = POSIX_SHELL) -> str | None:
    """``shell``'s own complaint about ``command``, or None if it parses.

    ``-n`` is the shell reading its input and refusing to run it, so this is an
    **exact** parse by the very binary that will later execute the command, not
    a regex hunting for the constructs we happen to have been bitten by. It
    therefore catches unbalanced quotes, an unterminated heredoc and every
    other syntax error for free. It also executes nothing: no command
    substitution runs, no file is written, so it is safe to point at a frozen
    checklist's commands before any of them has been sanctioned.

    ``toolchain.required_binaries`` is the standing argument for this: three
    separate defects have come out of parsing shell by hand in this package,
    and the fourth was avoidable by asking the shell.

    Fail-open on a shell that cannot be started, matching ``toolchain``'s rule:
    a check we could not perform is not evidence against the command. The
    missing shell is a real problem, and it is reported where it can be acted
    on (``cli.cmd_resume``) rather than as a verdict on a command that may be
    perfectly good.
    """
    try:
        proc = subprocess.run(
            [shell, "-n", "-c", command],
            capture_output=True,
            text=True,
            timeout=SYNTAX_CHECK_TIMEOUT_S,
            env=safety.agent_env(),
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode == 0:
        return None
    complaint = (proc.stderr or proc.stdout or "").strip()
    return complaint or f"{shell} -n exited {proc.returncode}"


def _text(chunk: str | bytes | None) -> str:
    """TimeoutExpired may carry None or bytes even under ``text=True``."""
    if chunk is None:
        return ""
    if isinstance(chunk, bytes):
        return chunk.decode("utf-8", errors="replace")
    return chunk


def _run_shell(
    command: str, root: Path, timeout_s: int, *, shell: str = POSIX_SHELL
) -> tuple[int, str]:
    """One shell command → (exit_code, combined output); a hang is exit 124.

    The ``timeout(1)`` convention, never an exception: a hung verify on an
    unattended run must fail the attempt, not crash the loop with the item
    stranded in ``verifying``.

    Safety envelope (core-plan #18): when the kernel allows it the command
    runs inside the userns sandbox with ``.env`` masked; otherwise it
    degrades to a plain shell — a hardened kernel must not brick the loop.
    Either way the environment is ``agent_env()``, so ``SSH_AUTH_SOCK``
    never reaches an agent-side command.

    ``shell`` is named on **both** arms and is the same binary the freeze check
    parsed the command with. The degraded arm was ``shell=True``, which is
    ``/bin/sh`` and nothing else; naming the interpreter explicitly is what
    stops the two arms from being able to disagree, and what lets the run use
    bash where the box has one. Callers inside a run take it from
    ``shell_for_run``; the default is the floor every pre-v20 run used.

    A shell that will not start (a checklist frozen where bash existed, resumed
    where it does not) is exit 127 with the OS's message, never an exception:
    the docstring rule above is about hangs and it is about this too. It should
    not be reachable, since ``cli.cmd_resume`` refuses that resume outright, but
    a loop that crashes with an item stranded in ``verifying`` is a worse way to
    find out.
    """
    sandboxed = safety.sandbox_available()
    argv = (
        safety.sandboxed_argv(command, root, shell=shell)
        if sandboxed
        else [shell, "-c", command]
    )
    if sandboxed and safety.sandbox_needs_group_kill():
        return _run_in_group(argv, root, timeout_s, shell)
    try:
        proc = subprocess.run(
            argv,
            cwd=root,
            capture_output=True,
            text=True,
            timeout=timeout_s,
            env=safety.agent_env(),
        )
        return proc.returncode, _text(proc.stdout) + _text(proc.stderr)
    except subprocess.TimeoutExpired as exc:
        return 124, _text(exc.stdout) + _text(exc.stderr)
    except OSError as exc:
        return SHELL_NOT_FOUND, f"cannot run {shell}: {exc}"


# How long a timed-out command's pipes are drained after its group is killed.
# Anything still holding them after this has left the group (``timeout(1)``
# and ``setsid`` both do that), and waiting on it without a bound would turn
# a hung verify into a hung loop.
_DRAIN_S = 5.0


def _run_in_group(
    argv: list[str], root: Path, timeout_s: float, shell: str
) -> tuple[int, str]:
    """`_run_shell`'s envelope for a wrapper that outlives its own kill.

    Same contract: exit status and combined output, 124 on timeout, never an
    exception. The difference is what a timeout kills. ``subprocess.run``
    kills the one process it started, which on the ``unshare`` arm *is* the
    command (the wrapper execs it). bubblewrap stays alive as the command's
    parent, so killing it alone reports exit 124 and leaves the command
    running, orphaned, against a tree the loop has already moved on from
    (measured: a ``sleep`` was still alive after its 1 s timeout returned).
    So the wrapper gets its own process group and the timeout signals the
    group.
    """
    try:
        proc = subprocess.Popen(
            argv,
            cwd=root,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env=safety.agent_env(),
            process_group=0,
        )
    except OSError as exc:
        return SHELL_NOT_FOUND, f"cannot run {shell}: {exc}"
    with proc:
        try:
            out, err = proc.communicate(timeout=timeout_s)
            return proc.returncode, _text(out) + _text(err)
        except subprocess.TimeoutExpired:
            try:
                # The group id is the wrapper's pid (``process_group=0``), and
                # the wrapper is not yet reaped, so the id cannot have been
                # reused.
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            try:
                out, err = proc.communicate(timeout=_DRAIN_S)
            except subprocess.TimeoutExpired as exc:
                out, err = exc.stdout, exc.stderr
                for stream in (proc.stdout, proc.stderr):
                    if stream is not None:
                        stream.close()
            return 124, _text(out) + _text(err)


def run_verify(
    conn: sqlite3.Connection,
    path: str | Path,
    run_id: str,
    item_id: str,
    attempt_id: str,
    root: Path,
    *,
    now: int,
    item_scope: Path | None = None,
    tidy: Callable[[], object] | None = None,
    sequence: int = 0,
) -> tuple[str, int, receipts.VerifyWindow]:
    """Run the item's verify commands in order; stop at the first non-zero.

    Every completed execution — pass, fail, or exit 2 — writes a receipt
    (SCHEMA.md §1: command as executed, exit, duration, output hash, the
    worktree SHA it ran against, assertion count, control exit) and emits
    ``verify.ran`` (SCHEMA.md §3). The negative control runs only after an
    exit 0, the one case where its result gates a tick; its own hang is
    exit 124, which counts as "proved it can fail".

    Returns (command, exit_code) for the last command run, and the
    `receipts.VerifyWindow` this call *is*: the sequence's own span, closed
    with one last discard and one last measurement below. The gate wants the
    tree the whole sequence ended on, and this function is the only place that
    can say when that was — after it returns, the tree belongs to whatever
    touches it next, which is the thing the gate is watching for.

    The shell is read off the run row once, here, and handed to every
    execution below: the command was parsed by that binary at freeze
    (``plan.validate_verify_syntax``), so it has to be executed by that binary
    or the check proved nothing.

    ``tidy`` is called immediately before every ``worktree_sha`` taken here,
    and again after a negative control has run. It is the caller's discard of
    the harness's own droppings (`loop._verify_artifacts`), and it is a
    parameter rather than a call because the rule for what counts as a dropping
    is the item's declared scope, which this module deliberately knows nothing
    about.

    **Why the discard is here and not only at the gate.** Run
    ``r_b03a05f4933d`` failed six of six items with every verify exiting 0 and
    the tick refused ``stale``. The commands were ``python -m filters.wc ...``
    then ``python -m unittest tests.test_wc``: the first wrote
    ``filters/__pycache__/*.pyc`` and bound its receipt to a tree containing
    them, the second wrote ``tests/__pycache__/*.pyc`` and moved the tree
    again, and by gate time the first receipt named a tree that no longer
    existed. Nothing was wrong with either verify. A verify that imports the
    module it is checking writes bytecode, and there is no ``.gitignore`` on a
    project's first day, so this refuses most Python work.

    The second clause of that sentence stopped being true on 2026-08-05:
    `repo.ensure_artifact_excludes` gives the run root a repository-local
    exclude for bytecode, so a Python verify's ``.pyc`` no longer moves any tree
    this module measures. ``tidy`` stays, and stays here, because the rule it
    carries is about droppings in general and not about bytecode (see
    `loop._verify_artifacts`); what changed is that on a Python target it will
    usually find nothing left to do.

    The receipts and the gate have to reason about the *same* tree, and the
    only tree they can both name is the one with the harness's own droppings
    already out of it. Discarding once, after the gate, cannot do that: by then
    two receipts have recorded two different trees and one of them has already
    lost. Discarding once, before the gate, is worse — it moves the tree out
    from under a receipt that was honestly earned, which is why
    `loop._verify_artifacts` says "after the gate, never before". So the
    discard runs before each measurement instead.

    **The measurements are still not all equal, and no longer have to be**
    (2026-08-04). What a verify writes *inside* the item's declared scope is
    not a dropping and is not discarded, so a sequence of commands over a
    directory grant records a rising sequence of trees, each one the last plus
    whatever the command just run left inside the grant. The last of them is
    the tree that gets committed, and that is the one the gate now measures
    against; the earlier ones are recorded as what they are and compared to
    nothing. `receipts.check_gate` carries the whole of that rule. Every
    receipt still records the tree it actually ran against, which is why
    ``tidy`` runs here rather than the SHA being taken once at the end: a
    receipt that named a tree containing the harness's litter would be naming
    a tree the commit will never contain.

    ``sequence`` is which verify sequence of the attempt this is: 0 for the
    one every attempt runs, 1 and up for the one that follows a repair step
    (`plimsoll/repair.py`). It is always the whole sequence, every live
    command from the first, never only the command that failed; the number
    exists so the second run's receipts get ids of their own
    (`receipts.receipt_id`) and the first run's stay on record beside them.
    The window says where it opened for the same reason
    (`receipts.VerifyWindow.opened_after`).
    """
    shell = shell_for_run(conn, run_id)
    opened_after = receipts.last_receipt_rowid(conn, item_id)
    rows = conn.execute(
        "SELECT id, command, timeout_s, negative_control, assertion_regex"
        " FROM verify_cmd WHERE item_id = ?"
        f" AND {LIVE_VERIFY_SQL} ORDER BY rowid",
        (item_id, item_id),
    ).fetchall()
    command, exit_code = "", 0
    for vid, command, timeout_s, control, assertion_regex in rows:
        record_shadowed_modules(
            conn, path, run_id, item_id, root, verify_cmd_id=vid, command=command
        )
        started = time.monotonic()
        exit_code, output = _run_shell(command, root, timeout_s, shell=shell)
        duration_ms = int((time.monotonic() - started) * 1000)
        # Before the measurement, never after it: what this removes was never
        # in a tree any receipt names, so it cannot expire one.
        if tidy is not None:
            tidy()
        tree_sha = receipts.worktree_sha(root, item_scope)
        assertion_count = receipts.parse_assertion_count(output, assertion_regex)
        control_exit = None
        if exit_code == 0 and control is not None:
            control_exit, _ = _run_shell(control, root, timeout_s, shell=shell)
            # The control is the harness running a command too, and it litters
            # the same way. Swept here so the tree the *next* command's receipt
            # measures is the one this receipt already recorded.
            #
            # This comment used to end by saying that what a control leaves
            # inside the item's declared scope is still a tree that moved under
            # a passing verify, refused by the gate, and that a control which
            # alters the deliverable is not a control. The refusal came free
            # from a rule that has since gone (SCHEMA.md §1, 2026-08-04), and it
            # was never as principled as it sounded: what a control most often
            # leaves inside the scope is bytecode for a module the command did
            # not import. The control now closes inside the window with
            # everything else the harness runs.
            if tidy is not None:
                tidy()
        receipts.write_receipt(
            conn,
            path,
            run_id,
            item_id=item_id,
            verify_cmd_id=vid,
            attempt_id=attempt_id,
            command=command,
            exit_code=exit_code,
            duration_ms=duration_ms,
            output_sha256=hashlib.sha256(output.encode("utf-8")).hexdigest(),
            tree_sha=tree_sha,
            assertion_count=assertion_count,
            negative_control_exit=control_exit,
            ran_at=now,
            # The output itself, not only its fingerprint. `output_sha256`
            # still covers the whole stream; this is the part a human reads.
            output=output,
            sequence=sequence,
        )
        append_event(
            conn,
            path,
            run_id,
            "verify.ran",
            item_id=item_id,
            data={
                "command": command,
                "exit_code": exit_code,
                "assertion_count": assertion_count,
                "tree_sha": tree_sha,
            },
        )
        if exit_code != 0:
            break
    # The window closes here: one more discard, then one more measurement. The
    # discard is idempotent and on the ordinary path finds nothing, because the
    # loop above swept after every command; it is called anyway so that "the
    # tree once the harness's own artefacts are out of it" is what closing
    # means, rather than something the last iteration happened to leave true.
    # The measurement is not the last receipt's: a negative control runs after
    # its command's SHA is taken, and a control that imports a module the
    # command did not is the same bytecode all over again.
    if tidy is not None:
        tidy()
    window = receipts.VerifyWindow(
        attempt_id=attempt_id,
        closed_on=receipts.worktree_sha(root, item_scope),
        opened_after=opened_after,
    )
    return command, exit_code, window


# --- an oracle the run wrote itself -----------------------------------------

# Shell tokens that end one command and begin another. A `-m` after any of
# these belongs to whatever the new command is, not to the interpreter before
# it, which is what keeps `python -m pytest && grep -m 1 x y` from reporting
# two modules.
_COMMAND_SEPARATORS = frozenset(("&&", "||", "|", ";", "&", "(", ")", "{", "}"))


def shadowing_modules(command: str, root: Path) -> list[tuple[str, str]]:
    """``(module, path)`` for each ``-m NAME`` this command resolves inside ``root``.

    **The failure.** Every verify in run ``r_82a8ccd47e77`` was
    ``./.venv/bin/python -m pytest``. ``-m`` puts the working directory first
    on ``sys.path``, so all 24 of them executed ``pytest.py`` *in the
    repository root, written by the run itself* as a stand-in for pytest (the
    pinned interpreter carried only pip and pygame and the prompt forbade
    installing more). It happened to be fine: the shim delegates to real pytest
    when it is importable, and a mutation of ``_move_entity`` failed 72 of 114
    tests. But every tick in that run rested on an oracle one of its own items
    authored, the harness could not tell, and nothing recorded it.

    **Detection only, and deliberately.** Nothing here refuses anything. A
    project's own test runner at the repository root is a normal thing to have,
    an item's tests are agent-authored in any case, and a refusal built on this
    would stop the legitimate case and the suspect one with the same words. See
    `record_shadowed_modules` for what is done with the answer.

    **Only ``-m``.** A script path (``python tests/run.py``) names the file it
    executes, so there is nothing hidden to report; a bare ``pytest`` resolved
    off ``PATH`` is a different mechanism and has not been observed on a run.
    What makes ``-m`` worth a line is that the resolution is implicit and the
    working directory silently outranks the interpreter's own site-packages.

    The parse is `shlex` plus one rule: a ``-m`` counts when some token since
    the last command separator is an interpreter (a basename beginning
    ``python``). That reads the whole of `r_82a8ccd47e77`'s corpus correctly
    (24 ``pytest``, 2 ``compileall``, nothing else) and rejects ``grep -m 1``,
    ``sort -m`` and ``uname -m``, which are the flag's other users. It does not
    see inside a nested ``sh -c '...'``, and that is accepted: this is an
    instrument, and an instrument that is silent on an unusual case is worth
    more than one that guesses at it.

    A command `shlex` cannot tokenise answers empty. It is about to be executed
    by the shell that *can* parse it, and a detector that raised where the
    verify itself would have run is the instrument breaking the run it watches.
    """
    try:
        tokens = shlex.split(command, comments=False)
    except ValueError:
        return []
    found: list[tuple[str, str]] = []
    interpreter = False
    for index, token in enumerate(tokens):
        if token in _COMMAND_SEPARATORS:
            interpreter = False
            continue
        if not token.startswith("-") and token.rsplit("/", 1)[-1].startswith("python"):
            interpreter = True
            continue
        if token == "-m" and interpreter and index + 1 < len(tokens):
            name = tokens[index + 1]
            if name.startswith("-"):
                continue
            head = name.split(".", 1)[0]
            for candidate in (Path(root) / f"{head}.py", Path(root) / head / "__init__.py"):
                if candidate.exists():
                    found.append((name, str(candidate.relative_to(Path(root)))))
                    break
    return found


def _added_by_this_run(
    conn: sqlite3.Connection, run_id: str, root: Path, relative: str
) -> str | None:
    """The run's own commit that introduced ``relative``, or None.

    Two cheap questions, in the order that makes the second rare. The file is
    the run's if git has never heard of it, because the preamble commit takes
    ``git add -A`` of the whole tree before item 1 exists (`cli._commit_preamble`)
    and the run root is nobody else's working directory: an untracked file
    there arrived after the run started. Otherwise, the commit that added it is
    asked of git and matched against the shas this run recorded on
    ``commit.made``. Anything else means the file predates the run's work, which
    is the ordinary case for a project that ships its own runner.

    ``"uncommitted"`` rather than a sha for the first case, because there is no
    sha to give and "" would read as "no answer".
    """
    added = subprocess.run(
        ["git", "-C", str(root), "log", "--diff-filter=A", "--format=%H", "-1",
         "--", relative],
        capture_output=True,
        text=True,
        env=safety.agent_env(dict(os.environ)),
    )
    sha = added.stdout.strip() if added.returncode == 0 else ""
    if not sha:
        return "uncommitted"
    ours = {
        json.loads(data).get("sha")
        for (data,) in conn.execute(
            "SELECT data FROM event WHERE run_id = ? AND type = 'commit.made'",
            (run_id,),
        )
    }
    return sha if sha in ours else None


def record_shadowed_modules(
    conn: sqlite3.Connection,
    path: str | Path,
    run_id: str,
    item_id: str,
    root: Path,
    *,
    verify_cmd_id: str,
    command: str,
) -> None:
    """Emit ``verify.shadowed`` for each module this verify resolves in the tree.

    Called immediately before the command executes, so the event is in the
    stream ahead of the ``verify.ran`` it qualifies and an operator reading
    either meets the other. One event per module per execution, not per verify:
    a retry that resolves the same shim again is a second execution resting on
    it, and collapsing the two would make "how many ticks stood on this" a
    question the stream could not answer.

    ``authored_by`` is the whole diagnosis and is what the parse alone could
    not give: a repository that ships ``conftest.py`` or its own ``tasks.py``
    resolves modules out of its root all day and is not the finding. It is the
    sha of this run's commit that introduced the file, ``"uncommitted"`` for
    one no commit has taken yet, and ``None`` when the file predates the run,
    which is the ordinary case and is still recorded: what the harness knows
    is the resolution, and who wrote it is the qualifier.

    Costs nothing on the ordinary verify. The parse is a `shlex.split`, the
    resolution is at most two `Path.exists` calls per ``-m``, and git is asked
    only when a shadowing file was actually found, which on a target with no
    module of that name at its root is never.
    """
    for module, relative in shadowing_modules(command, Path(root)):
        append_event(
            conn,
            path,
            run_id,
            "verify.shadowed",
            item_id=item_id,
            data={
                "item_id": item_id,
                "verify_cmd_id": verify_cmd_id,
                "command": command,
                "module": module,
                "path": relative,
                "authored_by": _added_by_this_run(conn, run_id, Path(root), relative),
            },
        )
