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

**The evidence is executed, not asserted.** The finding gate above is a
substring test written by the same agent whose work the verify is failing, and
on its own it charges a paragraph for a test replacement. SPEC.md §3 rule 3,
as narrowed by the amendment of 2026-08-01 (divergence D13), requires a
negative control on every ``build`` item's verify because "a verification that
has never failed is not evidence", and a verify installed through this door
escaped that rule entirely, since ``verify_cmd.negative_control`` is nullable
and nothing here ever looked at it. So a replacement now ships a control, and
both commands are *run here*, before the row exists: the control must fail and
neither may come back 126 or 127, the two exits that mean nothing ran.

The replacement is not required to pass. An item reaches this door parked, and
parked usually means its work is unfinished as well as its test wrong; demanding
exit 0 at amendment time would refuse the honest correction made before the
remaining work is done. Worse, it would select replacements *for passing
against the current tree*, which is the failure this whole module is a defence
against. Passing is the ordinary verify path's question, asked against a tree
SHA and written into a receipt. What is asked here is the question that path
cannot ask afterwards: can this test fail, and can the shell run it at all.

The structural half of the rule is in the database, where it cannot be argued
with. The evidential half is here, where a refusal can say what is missing.

**The same door, one level up** (2026-08-04, schema v24). ``amend_acceptance``
is to a run's acceptance criteria what ``amend_verify`` is to an item's
verify, and it is in this file rather than a new one so that the two gates sit
where they can be read against each other. An acceptance criterion had none of
the four protections a verify has (no negative control, no parse check at
freeze, no target restriction, no correction path), and one wrong criterion
permanently recorded a correct run as ``goal_unverified``
(``r_43aca2c63ab3``, whose sixteenth criterion printed the four modules it
found and then declared them missing).

The price is the same and then one more. The same: an established finding of
this run naming the criterion, and a negative control executed here before
anything is written, on the same terms (must fail, neither side 126 or 127).
The one more: **the criterion being replaced must have executed at this run's
ending and not passed**. A verify earns its door by parking an item, which is
a state the queue can be asked about; a criterion parks nothing, so the
equivalent has to be asked of the stream. Without it the gate would be
strictly cheaper than ``amend_verify``'s, and the thing it would be cheaper
about is a criterion nobody has any evidence against, which is the door being
used to make an inconvenient check go away, the one use it must not have.

What the replacement is *not* required to do is pass, for the reason
``_prove``'s caller gives above and more sharply here: at the moment this door
is used the run is usually over and the tree is final, so "the replacement
passes" is a property any replacement can be written to have, up to and
including ``true``. Demanding it would select for exactly the amendment this
gate exists to refuse.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from pathlib import Path

from plimsoll import verify
from plimsoll.events import append_event

__all__ = [
    "AmendError",
    "UnknownVerify",
    "UnknownCriterion",
    "AlreadyAmended",
    "UnjustifiedAmendment",
    "UnprovenCriterion",
    "UselessAmendment",
    "UncontrolledAmendment",
    "ControlDidNotFail",
    "NothingRan",
    "amend_verify",
    "amend_acceptance",
    "live_verifies",
    "superseded_ids",
]

# The two shell exits that mean "nothing ran", not "this failed". POSIX: 126 is
# found-but-not-executable, 127 is not-found. They matter in both directions
# here. A control that only "fails" because it is a typo proves nothing about
# the replacement, which is SPEC.md §3 rule 3 defeated by a spelling mistake; a
# replacement the shell cannot start would re-park the item on its next attempt
# with no diagnosis, having spent the one door the freeze allows.
NOTHING_RAN = (126, 127)


class AmendError(Exception):
    """Base for amendment refusals — always typed, never a silent no-op."""


class UnknownVerify(AmendError):
    """No such verify in this run."""


class UnknownCriterion(AmendError):
    """No such acceptance criterion in this run, or it is already superseded."""


class UnprovenCriterion(AmendError):
    """The criterion has not failed this run, so there is nothing to correct.

    The acceptance analogue of "an item reaches this door parked". A verify
    cannot be amended usefully unless it blocked something; a criterion cannot
    be amended at all unless it executed at the run's ending and did not pass.
    Without this the door would open on a criterion nobody has any evidence
    against, which is the one thing it must never do.
    """


class AlreadyAmended(AmendError):
    """Two heirs to one verify is an ambiguity, not a correction."""


class UnjustifiedAmendment(AmendError):
    """The finding is missing, unestablished, foreign, or names something else."""


class UselessAmendment(AmendError):
    """An amendment that changes nothing spends the door for no reason."""


class UncontrolledAmendment(AmendError):
    """No negative control, or one that is a copy of the replacement.

    SPEC.md §3 rule 3: a verification that has never failed is not evidence.
    A replacement installed without one would be the only verify in the run
    exempt from the rule, and it would be the one the run had most reason to
    doubt.
    """


class ControlDidNotFail(AmendError):
    """The control exited 0, so nothing here shows the replacement can fail."""


class NothingRan(AmendError):
    """The shell could not run the command (126/127); an exit, but not a result."""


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


def run_ended_at(conn: sqlite3.Connection, run_id: str) -> int | None:
    """When this run ended, or ``None`` while it is still going.

    Public because the correction path and the record of it are two different
    questions and both callers need this one. An amendment is legal after the
    end; what the amendment may then *do* is not.
    """
    row = conn.execute(
        "SELECT ended_at FROM run WHERE id = ?", (run_id,)
    ).fetchone()
    return None if row is None else row[0]


def _justifying_finding(
    conn: sqlite3.Connection,
    run_id: str,
    finding_id: str,
    subject_id: str,
    *,
    subject: str = "verify",
) -> None:
    """The gate. Refuses unless a finding of this run earns the amendment.

    ``subject`` is the word the refusal uses, and the only thing that differs
    between the verify door and the acceptance door. The rules themselves are
    shared on purpose: an acceptance criterion is a claim about the whole run
    rather than one item, so its correction must not be cheaper to buy than an
    item's, and one body is how that stays true when either is next edited.
    """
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
    if subject_id not in f"{claim}\n{evidence}":
        # Mechanical, not a judgement about relevance: the finding must name
        # the verify. Without this any established finding would unlock any
        # verify, and the gate would be a formality.
        raise UnjustifiedAmendment(
            f"finding {finding_id} does not name {subject_id}; the evidence"
            f" must be about the {subject} being replaced, and say so by id"
        )


def _prove(
    root: str | Path,
    *,
    command: str,
    negative_control: str,
    timeout_s: int,
    shell: str | None = None,
) -> tuple[int, int]:
    """Run the control, then the replacement; return ``(control, replacement)``.

    The control goes first for two reasons. It is the price, so refusing on it
    costs nothing beyond itself; and if the control passes, the replacement's
    exit code answers no question worth the wall clock (a verify command is
    routinely a whole test suite, and this runs under the operator's terminal
    or a delegate's tool call rather than the loop's own budget).

    Execution borrows ``loop._run_shell`` rather than reimplementing it: that
    is where SPEC.md §3's verify envelope lives: the userns sandbox with
    ``.env`` masked where the kernel allows it, ``safety.agent_env()`` either
    way, and a hang converted to exit 124 instead of an exception. A second
    copy here would give amendment-time execution a weaker sandbox than the
    verify path it is standing in for, which is the wrong direction for the
    one command in this codebase an agent chooses in order to be judged by it.
    Imported inside the function, as ``unpark`` imports ``queue``: ``loop``
    pulls in most of the package and ``amend`` is reached from the CLI.

    ``shell`` is the run's recorded verify shell (``verify.shell_for_run``, and
    ``amend_verify`` is what fills it), for the reason the envelope is borrowed
    at all: the replacement is being judged here in order to be trusted by the
    loop later, and a judgement under a different interpreter from the
    execution is not a judgement about the same command. ``None`` falls through
    to ``_run_shell``'s own default, which is the floor every pre-v20 run used.
    """
    from plimsoll.loop import _run_shell

    root = Path(root)
    envelope = {} if shell is None else {"shell": shell}
    control_exit, _ = _run_shell(negative_control, root, timeout_s, **envelope)
    if control_exit in NOTHING_RAN:
        raise NothingRan(
            f"the negative control exited {control_exit}: the shell could not run"
            f" `{negative_control}` at all. A control that fails because nothing"
            " ran is not a control"
        )
    if control_exit == 0:
        raise ControlDidNotFail(
            f"the negative control `{negative_control}` exited 0. It must fail,"
            " or nothing here shows the replacement can (SPEC.md §3 rule 3)"
        )
    replacement_exit, _ = _run_shell(command, root, timeout_s, **envelope)
    if replacement_exit in NOTHING_RAN:
        raise NothingRan(
            f"the replacement exited {replacement_exit}: the shell could not run"
            f" `{command}` at all. Its failing is fine here and its passing is"
            " the verify path's question, but it has to be runnable"
        )
    return control_exit, replacement_exit


def amend_verify(
    conn: sqlite3.Connection,
    path: str | Path,
    run_id: str,
    *,
    root: str | Path,
    verify_cmd_id: str,
    command: str,
    justified_by: str,
    negative_control: str,
    now: int,
    assertion_regex: str | None = None,
) -> str:
    """Replace one verify with a corrected one; return the new verify id.

    Validation happens before any side effect, so a refused amendment leaves
    the checklist exactly as it was. The order is deliberate: every refusal
    the database can answer comes first, and only a request that has already
    earned the door spends wall clock on ``_prove``.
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
    if not isinstance(negative_control, str) or not negative_control.strip():
        raise UncontrolledAmendment(
            f"the replacement for {verify_cmd_id} carries no negative control;"
            " --negative-control must give a command that fails against a"
            " deliberately broken input, because a verification that has never"
            " failed is not evidence (SPEC.md §3 rule 3, amended 2026-08-01)"
        )
    negative_control = negative_control.strip()
    if negative_control == command:
        # A control identical to the replacement is the same command twice: it
        # cannot distinguish "this test can fail" from "this tree is broken",
        # and running it proves only that the shell is deterministic. Same
        # shape as the byte-identical refusal above, one level down.
        raise UncontrolledAmendment(
            f"the negative control for {verify_cmd_id} is byte-identical to the"
            " replacement; a control has to differ from what it controls"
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
    # Last, because it is the only step that costs more than a query. The
    # timeout is the superseded row's, the same figure the loop would give the
    # replacement when it runs it for real.
    control_exit, replacement_exit = _prove(
        root,
        command=command,
        negative_control=negative_control,
        timeout_s=timeout_s,
        shell=verify.shell_for_run(conn, run_id),
    )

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
            # Beyond SCHEMA.md §3's declared shape for this event, and
            # deliberately: the finding is stored on the row, but without these
            # two nothing anywhere records that the control was executed or
            # what it returned, and an operator reading the amendment later
            # could not tell an evidenced door from the paragraph it replaced.
            "negative_control_exit": control_exit,
            "replacement_exit": replacement_exit,
            # Also beyond the declared shape, and the whole of what keeps an
            # after-the-end amendment honest. The ordering in the stream says
            # it too (this event lands after `run.ended`), but a reader should
            # not have to reconstruct from timestamps that a correction was
            # made to a run rather than by it.
            "after_run_ended": run_ended_at(conn, run_id) is not None,
        },
    )
    return new_id


def _ending_result(
    conn: sqlite3.Connection, run_id: str, criterion_id: str
) -> dict | None:
    """What this criterion did when the run's ending executed it, if it did.

    ``phase`` is absent on every ``acceptance.ran`` written before schema v24,
    and those are all endings, so a missing phase reads as ``"ending"``. A
    recheck is excluded deliberately: a recheck happens *after* a correction,
    so admitting it would let one amendment pay for the next.
    """
    for row in conn.execute(
        "SELECT data FROM event WHERE run_id = ? AND type = 'acceptance.ran'"
        " ORDER BY seq",
        (run_id,),
    ):
        data = json.loads(row[0])
        if data.get("phase", "ending") != "ending":
            continue
        if data.get("criterion_id") == criterion_id:
            return data
    return None


def amend_acceptance(
    conn: sqlite3.Connection,
    path: str | Path,
    run_id: str,
    *,
    root: str | Path,
    criterion_id: str,
    command: str,
    justified_by: str,
    negative_control: str,
    now: int,
) -> str:
    """Replace one acceptance criterion's command; return the new criterion id.

    Same order as ``amend_verify``: every refusal a query can answer comes
    first, and only a request that has already earned the door spends wall
    clock on ``_prove``. A refused amendment leaves the criteria exactly as
    they were, and there is nothing to roll back because nothing was written.

    Legal on a run that has ended, and that is the normal case rather than the
    exception. A criterion is executed once, at the ending, so the earliest
    moment anyone can know it is wrong is after the run is over. Refusing
    there would leave the correction path reachable in principle and never in
    fact, which is the failure ``cmd_finding``'s own comments call this
    codebase's signature bug and which the 2026-08-02 reopening of
    ``amend-verify`` fixed one instance of.

    What is not opened is the verdict. ``run.end_reason`` is untouched here and
    by ``interpret.recheck_acceptance``, which is ``unpark``'s rule for the run
    what ``unpark`` is for an item: the amendment is legal after the end, the
    transition it would cause is not, and the tally the run claimed stays a
    true statement about the moment it stopped.
    """
    from plimsoll import interpret

    entries = interpret.recorded_acceptance(conn, run_id)
    entry = next((e for e in entries if e.criterion_id == criterion_id), None)
    if entry is None:
        heir = interpret.superseded_criteria(conn, run_id).get(criterion_id)
        if heir is not None:
            raise AlreadyAmended(
                f"criterion {criterion_id} is already superseded by {heir}; amend"
                f" {heir} instead if it too is wrong"
            )
        raise UnknownCriterion(
            f"no acceptance criterion {criterion_id!r} in run {run_id}; --criterion"
            " names an a_... id from this run's `run.ended` payload or its"
            " acceptance.ran events"
        )

    if not isinstance(command, str) or not command.strip():
        raise UselessAmendment("the replacement command must be a non-empty string")
    command = command.strip()
    if command == entry.command.strip():
        raise UselessAmendment(
            f"the replacement for {criterion_id} is byte-identical to what it"
            " replaces; an amendment that changes nothing is not a correction"
        )
    if not isinstance(negative_control, str) or not negative_control.strip():
        raise UncontrolledAmendment(
            f"the replacement for {criterion_id} carries no negative control;"
            " --negative-control must give a command that fails, because a"
            " verification that has never failed is not evidence (SPEC.md §3"
            " rule 3, amended 2026-08-01). A criterion decides the run's own"
            " verdict, so it is not exempt from the rule an item's verify obeys"
        )
    negative_control = negative_control.strip()
    if negative_control == command:
        raise UncontrolledAmendment(
            f"the negative control for {criterion_id} is byte-identical to the"
            " replacement; a control has to differ from what it controls"
        )

    # The acceptance-side price `amend_verify` has no need of, because a verify
    # arrives at that door having parked an item and a criterion parks nothing.
    # Asked of the stream instead: this criterion was executed at this run's
    # ending, and it did not pass.
    result = _ending_result(conn, run_id, criterion_id)
    if result is None:
        raise UnprovenCriterion(
            f"criterion {criterion_id} has not been executed at run {run_id}'s"
            " ending, so nothing has shown it wrong. A criterion is corrected"
            " on the strength of what it did, and this one has not done"
            " anything yet"
        )
    if result.get("exit_code") == 0:
        raise UnprovenCriterion(
            f"criterion {criterion_id} passed at run {run_id}'s ending (exit 0);"
            " there is nothing here to correct. This door exists for a check"
            " that was wrong, not for one that is inconvenient"
        )

    _justifying_finding(
        conn, run_id, justified_by, criterion_id, subject="acceptance criterion"
    )
    control_exit, replacement_exit = _prove(
        root,
        command=command,
        negative_control=negative_control,
        timeout_s=interpret.ACCEPTANCE_TIMEOUT_S,
        shell=verify.shell_for_run(conn, run_id),
    )

    new_id = interpret.amended_criterion_id(
        run_id, len(interpret.superseded_criteria(conn, run_id))
    )
    append_event(
        conn,
        path,
        run_id,
        "acceptance.amended",
        data={
            "criterion_id": new_id,
            "supersedes": criterion_id,
            # Carried forward, never taken from the caller. The text is what
            # the run is judged against and only the check for it is being
            # corrected; an amendment that could restate this would be the
            # goal being lowered to meet the work.
            "criterion": entry.criterion,
            "command": command,
            "superseded_command": entry.command,
            "justified_by": justified_by,
            "negative_control": negative_control,
            "negative_control_exit": control_exit,
            "replacement_exit": replacement_exit,
            # As on `verify.amended`, and the whole of what keeps an
            # after-the-end correction honest: a reader must be able to tell a
            # correction *of* a run from one made *by* it without
            # reconstructing it from timestamps.
            "after_run_ended": run_ended_at(conn, run_id) is not None,
            "amended_at": now,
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

    **Refused once the run has ended**, which is the line between correcting a
    run's record and rewriting it. Amending a verify after the end adds a row
    and changes no count: the run still ended with the same items done and this
    one blocked, and that remains a true statement about a moment that
    existed. Moving the item to ``ready`` would not. A finished run reporting
    "9 of 11 complete, 1 ready" describes no moment at all, and the run is not
    resumable anyway (``cmd_resume`` refuses an ended run), so the transition
    would buy a false tally and nothing else. The correction is archival there
    by design: it is the record that was wrong, and the record is what it
    fixes.
    """
    from plimsoll import queue

    if run_ended_at(conn, run_id) is not None:
        return False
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
