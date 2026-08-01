"""The one door in the frozen checklist: a wrong verify, corrected on evidence.

SPEC.md §1 freezes the checklist at PLAN so that "22 of 24 complete" keeps
meaning something. An agent that can reword its own tests can always finish,
and every number the harness reports would be worth nothing. That rule is
right and this module does not weaken it.

What the freeze also did, unintentionally, was make a *wrong* test permanent.
Two runs died on that. A closed run in July asserted a hand-counted constant
of 33 against a true value of 29: the code was correct, the test was wrong,
and the item blocked at the retry limit with nothing able to fix it. Run
``r_f6dca96683df`` on 2026-08-01 wrote a verify that counted agent names from
the wrong directory level of a subject tree, then *recorded a finding proving
that premise false one item earlier*, then walked into it anyway and took the
whole run down. It knew. It had written the knowledge into this system's own
ledger. It had no way to act on it.

That is the gap: PLAN runs at the moment of least knowledge in the entire run,
before a single file has been read, and its output outranked everything the
run learned afterwards. This module inverts that, narrowly, and charges for it.

**The price of the door is evidence.** An amendment requires an established
finding, recorded by this run, that names the verify being replaced. Not a
judgement that the test is inconvenient; a citation. The finding is stored on
the new row, so the justification travels with the amendment forever and an
operator reading the checklist later can see what was changed and why.

**Nothing is destroyed.** A new ``verify_cmd`` row is inserted naming the one
it supersedes; the old row and every receipt already earned against it survive
untouched. At most one heir per verify, chains allowed, which is the same rule
findings use for corrections. The freeze triggers still refuse every ordinary
insert, update and delete: schema v13 rebuilds only the insert trigger, to
admit a row carrying both links and nothing else.

The structural half of the rule is in the database, where it cannot be argued
with. The evidential half is here, where a refusal can say what is missing.
"""

from __future__ import annotations

import hashlib
import sqlite3
from pathlib import Path

from plimsoll.events import append_event

__all__ = [
    "AmendError",
    "UnknownVerify",
    "AlreadyAmended",
    "UnjustifiedAmendment",
    "UselessAmendment",
    "amend_verify",
    "live_verifies",
    "superseded_ids",
]


class AmendError(Exception):
    """Base for amendment refusals — always typed, never a silent no-op."""


class UnknownVerify(AmendError):
    """No such verify in this run."""


class AlreadyAmended(AmendError):
    """Two heirs to one verify is an ambiguity, not a correction."""


class UnjustifiedAmendment(AmendError):
    """The finding is missing, unestablished, foreign, or names something else."""


class UselessAmendment(AmendError):
    """An amendment that changes nothing spends the door for no reason."""


def verify_id(item_id: str, seq: int) -> str:
    """Mechanical, derived, never model-chosen — as ``plan`` builds the first."""
    digest = hashlib.sha256(f"{item_id}:verify:amend:{seq}".encode()).hexdigest()
    return f"v_{digest[:12]}"


def superseded_ids(conn: sqlite3.Connection, item_id: str) -> set[str]:
    """Verify ids that a later row has replaced."""
    return {
        row[0]
        for row in conn.execute(
            "SELECT supersedes FROM verify_cmd"
            " WHERE item_id = ? AND supersedes IS NOT NULL",
            (item_id,),
        )
    }


def live_verifies(conn: sqlite3.Connection, item_id: str) -> list[sqlite3.Row]:
    """The verifies that currently gate this item, superseded ones excluded.

    Every reader of ``verify_cmd`` must go through here or an amended item is
    still gated by the test that was proved wrong, which is the whole failure
    this module exists to end.
    """
    cur = conn.cursor()
    cur.row_factory = sqlite3.Row
    return cur.execute(
        "SELECT * FROM verify_cmd WHERE item_id = ?"
        " AND id NOT IN (SELECT supersedes FROM verify_cmd"
        "                WHERE item_id = ? AND supersedes IS NOT NULL)"
        " ORDER BY rowid",
        (item_id, item_id),
    ).fetchall()


def _justifying_finding(
    conn: sqlite3.Connection, run_id: str, finding_id: str, verify_cmd_id: str
) -> None:
    """The gate. Refuses unless a finding of this run earns the amendment."""
    row = conn.execute(
        "SELECT status, claim, evidence FROM finding WHERE id = ? AND run_id = ?",
        (finding_id, run_id),
    ).fetchone()
    if row is None:
        raise UnjustifiedAmendment(
            f"no finding {finding_id!r} in run {run_id}; --justified-by must name"
            " a finding this run recorded"
        )
    status, claim, evidence = row
    if status != "established":
        # A ruled-out finding is a dead end, not a proof. Amending on one would
        # let "I could not make this work" stand in for "this cannot work".
        raise UnjustifiedAmendment(
            f"finding {finding_id} is {status}; only an established finding can"
            " justify an amendment"
        )
    if verify_cmd_id not in f"{claim}\n{evidence}":
        # Mechanical, not a judgement about relevance: the finding must name
        # the verify. Without this any established finding would unlock any
        # verify, and the gate would be a formality.
        raise UnjustifiedAmendment(
            f"finding {finding_id} does not name {verify_cmd_id}; the evidence"
            " must be about the verify being replaced, and say so by id"
        )


def amend_verify(
    conn: sqlite3.Connection,
    path: str | Path,
    run_id: str,
    *,
    verify_cmd_id: str,
    command: str,
    justified_by: str,
    now: int,
    negative_control: str | None = None,
    assertion_regex: str | None = None,
) -> str:
    """Replace one verify with a corrected one; return the new verify id.

    Validation happens before any side effect, so a refused amendment leaves
    the checklist exactly as it was.
    """
    old = conn.execute(
        "SELECT v.id, v.item_id, v.command, v.timeout_s, i.state"
        " FROM verify_cmd v JOIN item i ON i.id = v.item_id"
        " WHERE v.id = ? AND i.run_id = ?",
        (verify_cmd_id, run_id),
    ).fetchone()
    if old is None:
        raise UnknownVerify(
            f"no verify {verify_cmd_id!r} in run {run_id}; --verify names a"
            " verify command this run planned"
        )
    _, item_id, old_command, timeout_s, item_state = old

    if not isinstance(command, str) or not command.strip():
        raise UselessAmendment("the replacement command must be a non-empty string")
    command = command.strip()
    if command == old_command.strip():
        raise UselessAmendment(
            f"the replacement for {verify_cmd_id} is byte-identical to what it"
            " replaces; an amendment that changes nothing is not a correction"
        )
    if verify_cmd_id in superseded_ids(conn, item_id):
        heir = conn.execute(
            "SELECT id FROM verify_cmd WHERE supersedes = ?", (verify_cmd_id,)
        ).fetchone()
        raise AlreadyAmended(
            f"verify {verify_cmd_id} is already superseded by {heir[0]}; amend"
            f" {heir[0]} instead if it too is wrong"
        )
    _justifying_finding(conn, run_id, justified_by, verify_cmd_id)

    (seq,) = conn.execute(
        "SELECT COUNT(*) FROM verify_cmd WHERE item_id = ?", (item_id,)
    ).fetchone()
    new_id = verify_id(item_id, seq)
    with conn:
        conn.execute(
            "INSERT INTO verify_cmd (id, item_id, command, timeout_s,"
            " negative_control, assertion_regex, supersedes, justified_by)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                new_id,
                item_id,
                command,
                timeout_s,
                negative_control,
                assertion_regex,
                verify_cmd_id,
                justified_by,
            ),
        )
    append_event(
        conn,
        path,
        run_id,
        "verify.amended",
        item_id=item_id,
        data={
            "verify_cmd_id": new_id,
            "supersedes": verify_cmd_id,
            "justified_by": justified_by,
            "command": command,
        },
    )
    return new_id


def unpark(
    conn: sqlite3.Connection,
    path: str | Path,
    run_id: str,
    item_id: str,
    *,
    now: int,
) -> bool:
    """Return a blocked item to ``ready`` with its failure count reset.

    Separate from ``amend_verify`` because the two answer different questions.
    Amending is about the checklist and is legal at any time; unparking is a
    queue transition and only means anything for an item the old verify
    actually blocked. Returns whether anything moved.

    ``queue.unblock`` owns the transition and the ``blocked.cleared`` event, so
    this adds only the one thing it does not do: clearing the failure count.
    That count is what parked the item, and every one of those failures was
    against a test that no longer gates it. Carried over, the item would park
    again on its first honest failure.
    """
    from plimsoll import queue

    state = conn.execute("SELECT state FROM item WHERE id = ?", (item_id,)).fetchone()
    if state is None or state[0] != "blocked":
        return False
    with conn:
        conn.execute(
            "UPDATE item SET consecutive_failures = 0 WHERE id = ?", (item_id,)
        )
    queue.unblock(
        conn, path, item_id, reason="verify amended on recorded evidence"
    )
    return True
