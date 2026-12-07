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

The ``tree_sha`` clause of that sentence is amended by SCHEMA.md §1's note of
2026-08-04: the SHA a receipt is measured against is the one the *verify
sequence closed on*, not the one that receipt itself recorded. See
``check_gate`` for the whole of it. Nothing else in the paragraph moves.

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
    "VerifyWindow",
    "check_gate",
    "parse_assertion_count",
    "receipt_id",
    "tree_diff",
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


def tree_diff(root: str | Path, before: str, after: str) -> tuple[str, ...]:
    """The repo-relative paths that differ between two trees ``worktree_sha`` wrote.

    A tree SHA on its own answers *did anything move*. When something did, the
    next question is *what*, and it has to be answered against the same two
    objects the first question was asked of, not by taking a second reading of
    the working tree at a later instant and hoping nothing moved in between.
    ``write-tree`` leaves real objects in the repository's object database, so
    git can be asked directly.

    ``-z`` for `repo.footprint`'s reason: ``core.quotepath`` would octal-escape
    a non-ASCII path into a name no caller could match against its own lists.
    ``--no-renames`` because a rename is two paths moving and both of them have
    to be accounted for by whoever is doing the accounting.
    """
    proc = subprocess.run(
        [
            "git",
            "-C",
            str(root),
            "diff-tree",
            "-r",
            "-z",
            "--no-renames",
            "--name-only",
            before,
            after,
        ],
        env=safety.agent_env(dict(os.environ)),
        check=True,
        capture_output=True,
        text=True,
    )
    return tuple(name for name in proc.stdout.split("\0") if name)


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


def receipt_id(verify_cmd_id: str, attempt_id: str, sequence: int = 0) -> str:
    """Mechanical ``r_<12 hex>``: one command runs at most once per sequence.

    An attempt runs the item's verify sequence once, and ``sequence`` is then
    0 and the id is what it has always been. A repair step earns the attempt
    one more sequence (`plimsoll/repair.py`), numbered from 1, and its
    receipts need ids of their own: the failed sequence's receipts stay where
    they are, because every execution is recorded and none is overwritten.
    """
    suffix = f":{sequence}" if sequence else ""
    digest = hashlib.sha256(
        f"{verify_cmd_id}:{attempt_id}:receipt{suffix}".encode()
    ).hexdigest()
    return f"r_{digest[:12]}"


def last_receipt_rowid(conn: sqlite3.Connection, item_id: str) -> int:
    """The newest receipt this item holds, as a rowid; 0 when it holds none.

    Read by `verify.run_verify` the instant before a verify sequence starts,
    so a `VerifyWindow` can say which receipts were written inside it without
    relying on there being one sequence per attempt.
    """
    (rowid,) = conn.execute(
        "SELECT COALESCE(MAX(rowid), 0) FROM receipt WHERE item_id = ?", (item_id,)
    ).fetchone()
    return rowid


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
    sequence: int = 0,
) -> str:
    """Insert one receipt row; return its id.

    ``receipt.written`` is "a tick is earned" (SCHEMA.md §3), so it fires only
    for a receipt that can tick on its own terms — exit 0 with no passing
    control. Staleness is a property of the *tree at gate time*, not of the
    row, so it cannot be judged here.
    """
    rid = receipt_id(verify_cmd_id, attempt_id, sequence)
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
class VerifyWindow:
    """The span of one attempt's verify sequence, as the gate reads it.

    It opens when the attempt's first ``verify_cmd`` starts and closes when the
    last command, its negative control and the discard of the harness's own
    droppings are all done. `verify.run_verify` runs exactly once per attempt
    and returns one of these; ``attempt_id`` therefore names precisely the
    receipts written inside it, and ``closed_on`` is the tree it left behind,
    which is the tree the item is about to commit.

    A window is the harness's answer to a question it can actually settle —
    *when* were my own commands running — in place of one it cannot: *what*
    kind of file is this. See `check_gate`.

    ``opened_after`` (2026-12-07) is the newest receipt rowid the item held
    when the window opened. "Exactly once per attempt" stopped being true
    when a failed verify could be followed by a repair step and a second
    sequence in the same attempt (`plimsoll/repair.py`), and the attempt id
    then names two windows. The receipts of the failed one must not be able
    to tick the tree the repair left, so the gate asks for receipts newer
    than this as well as for the attempt. 0, the default, is every window
    built before that and admits every receipt the attempt wrote, which is
    what the attempt id alone used to mean.
    """

    attempt_id: str
    closed_on: str
    opened_after: int = 0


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
    conn: sqlite3.Connection,
    item_id: str,
    *,
    tree_sha: str,
    window: VerifyWindow | None = None,
) -> GateVerdict:
    """SCHEMA.md §1's gate over every ``verify_cmd`` the item owns.

    ``window`` is the verify sequence this gate is closing (`VerifyWindow`).
    Given one, the staleness clause is read as SCHEMA.md §1's note of
    2026-08-04 states it:

    - every command's latest receipt must have been earned **inside that
      window**, and
    - ``tree_sha`` — the tree now — must equal the tree the window
      **closed on**.

    An earlier receipt in the same window is no longer compared to the tree it
    happened to see. **Why that had to change.** The old clause demanded that
    a verify sequence leave the tree exactly as it found it, and no
    multi-command sequence can promise that: the first command moves the tree
    and the second one measures the result. Run ``r_bb72cd6e0801`` item 10 is
    the case in one line — scope ``filters/``, ``tests/``; command 1 ran
    ``python -m filters.<mod>`` for six modules and left
    ``filters/__pycache__/*.pyc``; command 2 ran ``compileall -q filters
    tests`` and added ``tests/__pycache__/*.pyc``. Both exited 0. The two trees
    differ by nine bytecode blobs and nothing else (``398c44226496`` →
    ``def406e7852e``), and the item was refused ``stale`` twice and parked at
    its retry limit with the run's last item unbuilt.

    Those blobs are *inside* the item's declared scope, so `loop._verify_artifacts`
    is right not to discard them: they are a deliverable by the only rule the
    harness has for telling a deliverable from a dropping, and the alternative
    is the filename blacklist that rule exists to refuse.

    What is protected instead is the property that was always the point: **the
    verify ran against the tree that is about to be committed.** The window's
    closing SHA is that tree. Everything that moved *inside* the window was
    written by a command this harness ran itself — the work phase is over, the
    item's diff is already applied, and a serial item lands alone — so it is
    either a deliverable the commit will carry or a dropping already swept.
    Everything that moves *after* the window closed was written by something
    else, and the gate still refuses it, which is the fraud the clause exists
    to prevent.

    The harness is not classifying what a verify wrote, which would be the
    blacklist again. It knows something better and cheaper: *when* its own
    commands were running. The window is a boundary in time, not in filenames.

    The negative control is inside the window, on the same reasoning and
    against an earlier reading of it: `verify.run_verify` used to say that a
    control which alters the tree "is not a control" and should be refused.
    Under the old clause that fell out for free; under this one it would have
    to be legislated for, and it cannot be legislated for honestly, because the
    commonest thing a control alters is bytecode — the real
    ``r_bb72cd6e0801`` item 10 has a control running ``python -m filters cut``
    against modules its command never imported. Refusing that is the same
    defect one step to the right. A control is a command the harness runs, so
    it is inside the window like any other.

    Called with no ``window`` the old clause stands unchanged — each receipt
    against the current tree — which is the strictest reading and the only
    honest answer for a caller that cannot say when its verify ran.
    """
    commands = conn.execute(
        "SELECT id, command, negative_control FROM verify_cmd WHERE item_id = ?"
        f" AND {LIVE_VERIFY_SQL} ORDER BY rowid",
        (item_id, item_id),
    ).fetchall()
    for vid, command, control in commands:
        rows = conn.execute(
            "SELECT exit_code, tree_sha, assertion_count, negative_control_exit,"
            " attempt_id, rowid FROM receipt WHERE verify_cmd_id = ?"
            " ORDER BY ran_at DESC, rowid DESC LIMIT 2",
            (vid,),
        ).fetchall()
        if not rows:
            return GateVerdict("missing", f"no receipt for `{command}`")
        exit_code, receipt_tree, count, control_exit, receipt_attempt, rowid = rows[0]
        # Two baselines, and the count may fall below neither. The receipt
        # just before this one is what the rule has always read. Until an
        # attempt could verify twice that was always an earlier attempt's;
        # after a repair step (`plimsoll/repair.py`) it is this attempt's own
        # pre-repair receipt, which is the right thing to hold a repair to
        # and the wrong thing to stop at: an attempt that covered six
        # assertions before its repair and six after has not dropped against
        # itself and may still have dropped against the ten the last attempt
        # covered. So the newest receipt from before this attempt is read as
        # well. Where there was no repair the two are the same row.
        baselines = [rows[1][2]] if len(rows) == 2 else []
        earlier = conn.execute(
            "SELECT assertion_count FROM receipt WHERE verify_cmd_id = ?"
            " AND attempt_id <> ? ORDER BY ran_at DESC, rowid DESC LIMIT 1",
            (vid, receipt_attempt),
        ).fetchone()
        if earlier is not None:
            baselines.append(earlier[0])
        known = [b for b in baselines if b is not None]
        if count is not None and known and count < max(known):
            return GateVerdict(
                "drop",
                f"assertion count fell {max(known)} → {count} for"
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
        if window is None:
            if receipt_tree != tree_sha:
                return GateVerdict(
                    "stale",
                    f"receipt for `{command}` is bound to tree {receipt_tree[:12]},"
                    f" worktree is now {tree_sha[:12]}",
                )
        elif receipt_attempt != window.attempt_id:
            # A receipt from an older run of the same command. It may name the
            # current tree by coincidence — an attempt that changed nothing
            # leaves the tree where it was — and coincidence is not evidence
            # that this attempt verified anything.
            return GateVerdict(
                "stale",
                f"latest receipt for `{command}` was earned by attempt"
                f" {receipt_attempt}, not by this verify ({window.attempt_id})",
            )
        elif rowid <= window.opened_after:
            # This attempt's, but from a sequence that closed before this one
            # opened: the verify a repair step was run to fix. It attests to
            # the tree as it was before the repair and to nothing since.
            return GateVerdict(
                "stale",
                f"latest receipt for `{command}` was earned by an earlier"
                " verify sequence of this attempt, before the repair step"
                " changed the tree",
            )
    if window is not None and commands and window.closed_on != tree_sha:
        # Said of the item, not of one command, because it is one fact about
        # the whole sequence: the tree moved after the verify finished. Skipped
        # where the item owns no live verify command at all, since then there
        # is no sequence and nothing above has looked at anything.
        return GateVerdict(
            "stale",
            f"the verify sequence closed on tree {window.closed_on[:12]},"
            f" worktree is now {tree_sha[:12]}",
        )
    return GateVerdict("ok", "every verify_cmd holds a current, controlled receipt")
