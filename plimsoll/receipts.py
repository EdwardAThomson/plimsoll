"""Receipts and the tick gate — SCHEMA.md §1, SPEC.md §3 (core-plan #12).

The model cannot tick a box; the harness decides what a verify run earned.
Every completed ``verify_cmd`` execution — pass, fail, or exit 2 alike —
writes one receipt row recording the command as executed, its exit code,
duration, an output hash, the worktree SHA it ran against, the assertion
count where the runner reports one, and the negative-control exit where a
control is defined. The record is always complete; ``check_gate`` filters.

The gate, verbatim from SCHEMA.md §1: an item may enter ``done`` only when,
for every ``verify_cmd`` it owns, a receipt exists with ``exit_code = 0``,
``tree_sha`` equal to the current worktree SHA, and — where a negative
control is defined — ``negative_control_exit <> 0``. Two anomaly rules ride
on top: a drop in ``assertion_count`` against the previous receipt for the
same command halts the item (fractal's ``npm test`` ran 8 of 21 and stayed
green), and a negative control that *passes* refuses the tick (a verify that
cannot fail is not evidence, SPEC.md §10).

``ran_at`` is a parameter, never clocked here (project convention);
``duration_ms`` is a measured span, not a timestamp, and is clocked.
"""

from __future__ import annotations

import hashlib
import os
import re
import sqlite3
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

from plimsoll import safety
from plimsoll.db import LIVE_VERIFY_SQL
from plimsoll.events import append_event

__all__ = [
    "GateVerdict",
    "check_gate",
    "parse_assertion_count",
    "receipt_id",
    "worktree_sha",
    "write_receipt",
]


def worktree_sha(root: str | Path, scope: str | Path | None = None) -> str:
    """Deterministic SHA of the working tree — tracked, staged, and untracked.

    A throwaway index (``GIT_INDEX_FILE``) takes ``git add`` and
    ``git write-tree``, so the real index is never touched and the SHA covers
    exactly what a verify command could see (ignored files excluded).

    ``scope`` narrows it to one subtree, which is what makes a receipt
    survivable when items run concurrently. Over the whole tree, a sibling
    saving an unrelated file between an item's verify and its gate changes the
    SHA and silently expires a receipt that was honestly earned. A scoped item
    writes only inside its own directory, so hashing that directory answers
    the question the receipt actually asks: is what I verified still what I am
    about to commit. ``None`` is the serial case and hashes everything,
    unchanged.
    """
    root = Path(root)
    pathspec = "-A" if scope is None else str(Path(scope).relative_to(root).as_posix())
    with tempfile.TemporaryDirectory(prefix="bh-tree-") as tmp:
        env = safety.agent_env(dict(os.environ, GIT_INDEX_FILE=str(Path(tmp) / "index")))
        subprocess.run(
            ["git", "-C", str(root), "add", pathspec],
            env=env,
            check=True,
            capture_output=True,
        )
        proc = subprocess.run(
            ["git", "-C", str(root), "write-tree"],
            env=env,
            check=True,
            capture_output=True,
            text=True,
        )
    return proc.stdout.strip()


_PASSED = re.compile(r"(\d+) passed")
_FAILED = re.compile(r"(\d+) failed")


def parse_assertion_count(output: str, regex: str | None = None) -> int | None:
    """Extract the assertion count, or None when the runner reports none.

    With a ``verify_cmd.assertion_regex`` the first capture group is the
    count. The default reads a pytest ``-q`` summary line — passed plus
    failed, since the drop rule is about *coverage*, not outcomes.
    """
    if regex is not None:
        match = re.search(regex, output)
        return int(match.group(1)) if match else None
    passed = _PASSED.search(output)
    failed = _FAILED.search(output)
    if passed is None and failed is None:
        return None
    return (int(passed.group(1)) if passed else 0) + (
        int(failed.group(1)) if failed else 0
    )


def receipt_id(verify_cmd_id: str, attempt_id: str) -> str:
    """Mechanical ``r_<12 hex>``: one command runs at most once per attempt."""
    digest = hashlib.sha256(f"{verify_cmd_id}:{attempt_id}:receipt".encode()).hexdigest()
    return f"r_{digest[:12]}"


OUTPUT_TAIL_CHARS = 8000


def output_tail(output: str, limit: int = OUTPUT_TAIL_CHARS) -> tuple[str, bool]:
    """The last of a verify's output, and whether anything was dropped.

    The end is where a failure says what went wrong: pytest puts the summary
    there, a shell puts the error there, a build puts the first fatal there
    only if it stopped. Keeping the tail rather than the head is the bet that
    the last 8000 characters answer "why did this fail" more often than the
    first 8000 do.

    `truncated` is returned rather than inferred, because a tail that reads
    like a whole output is the same class of lie as a fabricated denominator:
    the reader cannot tell a short output from a clipped one.

    `limit` is a parameter only so a second reader can clip harder against the
    same reasoning. The stored tail is read by a human out of BLOCKED.md and
    pays for itself once; `loop.RETRY_OUTPUT_CHARS` re-bills its slice on
    every step of a retry (SPEC.md §4 pins it), so it takes a shorter one
    from the same end rather than inventing a different rule for which part
    of a failure is worth keeping.
    """
    if len(output) <= limit:
        return output, False
    return output[-limit:], True


def write_receipt(
    conn: sqlite3.Connection,
    path: str | Path,
    run_id: str,
    *,
    item_id: str,
    verify_cmd_id: str,
    attempt_id: str,
    command: str,
    exit_code: int,
    duration_ms: int,
    output_sha256: str,
    tree_sha: str,
    assertion_count: int | None,
    negative_control_exit: int | None,
    ran_at: int,
    output: str = "",
) -> str:
    """Insert one receipt row; return its id.

    ``receipt.written`` is "a tick is earned" (SCHEMA.md §3), so it fires only
    for a receipt that can tick on its own terms — exit 0 with no passing
    control. Staleness is a property of the *tree at gate time*, not of the
    row, so it cannot be judged here.
    """
    rid = receipt_id(verify_cmd_id, attempt_id)
    tail, truncated = output_tail(output)
    with conn:
        conn.execute(
            "INSERT INTO receipt (id, item_id, verify_cmd_id, attempt_id, command,"
            " exit_code, duration_ms, output_sha256, tree_sha, assertion_count,"
            " negative_control_exit, ran_at, output_tail, output_truncated)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                rid,
                item_id,
                verify_cmd_id,
                attempt_id,
                command,
                exit_code,
                duration_ms,
                output_sha256,
                tree_sha,
                assertion_count,
                negative_control_exit,
                ran_at,
                tail,
                int(truncated),
            ),
        )
    if exit_code == 0 and negative_control_exit != 0:
        append_event(
            conn,
            path,
            run_id,
            "receipt.written",
            item_id=item_id,
            data={"receipt_id": rid, "verify_cmd_id": verify_cmd_id},
        )
    return rid


@dataclass(frozen=True)
class GateVerdict:
    """Outcome of the tick gate for one item.

    ``status`` is one of ``ok`` (tick), ``missing`` / ``failed`` (no
    qualifying receipt — the loop treats these as verify failure), ``stale``
    (tree changed after verifying), ``drop`` (assertion count fell), or
    ``control_passed`` (the negative control did not fail). The last two are
    anomalies: retry cannot fix a lying verify, so the loop parks sticky.
    """

    status: str
    detail: str


def check_gate(
    conn: sqlite3.Connection, item_id: str, *, tree_sha: str
) -> GateVerdict:
    """SCHEMA.md §1's gate over every ``verify_cmd`` the item owns."""
    commands = conn.execute(
        "SELECT id, command, negative_control FROM verify_cmd WHERE item_id = ?"
        f" AND {LIVE_VERIFY_SQL} ORDER BY rowid",
        (item_id, item_id),
    ).fetchall()
    for vid, command, control in commands:
        rows = conn.execute(
            "SELECT exit_code, tree_sha, assertion_count, negative_control_exit"
            " FROM receipt WHERE verify_cmd_id = ? ORDER BY ran_at DESC, rowid DESC"
            " LIMIT 2",
            (vid,),
        ).fetchall()
        if not rows:
            return GateVerdict("missing", f"no receipt for `{command}`")
        exit_code, receipt_tree, count, control_exit = rows[0]
        if len(rows) == 2:
            previous_count = rows[1][2]
            if count is not None and previous_count is not None and count < previous_count:
                return GateVerdict(
                    "drop",
                    f"assertion count fell {previous_count} → {count} for"
                    f" `{command}` — green over less ground is not green",
                )
        if exit_code != 0:
            return GateVerdict("failed", f"latest receipt for `{command}` has exit {exit_code}")
        if control is not None and (control_exit is None or control_exit == 0):
            return GateVerdict(
                "control_passed",
                f"negative control for `{command}` did not fail"
                f" (exit {control_exit!r}) — a verify that cannot fail is not evidence",
            )
        if receipt_tree != tree_sha:
            return GateVerdict(
                "stale",
                f"receipt for `{command}` is bound to tree {receipt_tree[:12]},"
                f" worktree is now {tree_sha[:12]}",
            )
    return GateVerdict("ok", "every verify_cmd holds a current, controlled receipt")
