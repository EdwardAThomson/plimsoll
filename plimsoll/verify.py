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
"""

from __future__ import annotations

import hashlib
import sqlite3
import subprocess
import time
from pathlib import Path

from plimsoll import receipts, safety
from plimsoll.db import LIVE_VERIFY_SQL
from plimsoll.events import append_event


def _text(chunk: str | bytes | None) -> str:
    """TimeoutExpired may carry None or bytes even under ``text=True``."""
    if chunk is None:
        return ""
    if isinstance(chunk, bytes):
        return chunk.decode("utf-8", errors="replace")
    return chunk


def _run_shell(command: str, root: Path, timeout_s: int) -> tuple[int, str]:
    """One shell command → (exit_code, combined output); a hang is exit 124.

    The ``timeout(1)`` convention, never an exception: a hung verify on an
    unattended run must fail the attempt, not crash the loop with the item
    stranded in ``verifying``.

    Safety envelope (core-plan #18): when the kernel allows it the command
    runs inside the userns sandbox with ``.env`` masked; otherwise it
    degrades to a plain shell — a hardened kernel must not brick the loop.
    Either way the environment is ``agent_env()``, so ``SSH_AUTH_SOCK``
    never reaches an agent-side command.
    """
    argv: str | list[str]
    if safety.sandbox_available():
        argv, use_shell = safety.sandboxed_argv(command, root), False
    else:
        argv, use_shell = command, True
    try:
        proc = subprocess.run(
            argv,
            shell=use_shell,
            cwd=root,
            capture_output=True,
            text=True,
            timeout=timeout_s,
            env=safety.agent_env(),
        )
        return proc.returncode, _text(proc.stdout) + _text(proc.stderr)
    except subprocess.TimeoutExpired as exc:
        return 124, _text(exc.stdout) + _text(exc.stderr)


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
) -> tuple[str, int]:
    """Run the item's verify commands in order; stop at the first non-zero.

    Every completed execution — pass, fail, or exit 2 — writes a receipt
    (SCHEMA.md §1: command as executed, exit, duration, output hash, the
    worktree SHA it ran against, assertion count, control exit) and emits
    ``verify.ran`` (SCHEMA.md §3). The negative control runs only after an
    exit 0, the one case where its result gates a tick; its own hang is
    exit 124, which counts as "proved it can fail".
    Returns (command, exit_code) for the last command run.
    """
    rows = conn.execute(
        "SELECT id, command, timeout_s, negative_control, assertion_regex"
        " FROM verify_cmd WHERE item_id = ?"
        f" AND {LIVE_VERIFY_SQL} ORDER BY rowid",
        (item_id, item_id),
    ).fetchall()
    command, exit_code = "", 0
    for vid, command, timeout_s, control, assertion_regex in rows:
        started = time.monotonic()
        exit_code, output = _run_shell(command, root, timeout_s)
        duration_ms = int((time.monotonic() - started) * 1000)
        tree_sha = receipts.worktree_sha(root, item_scope)
        assertion_count = receipts.parse_assertion_count(output, assertion_regex)
        control_exit = None
        if exit_code == 0 and control is not None:
            control_exit, _ = _run_shell(control, root, timeout_s)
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
    return command, exit_code
