"""DOC AUDIT — is the record keeping up? (core-plan-1b 1b-13, SPEC.md §3).

Writing the documentation at the start is easy; keeping it true for forty
items is where it decays. Two mechanisms, both from SPEC.md §3:

**Per item, mechanical and free.** The loop records the item's dated entry in
the ``devlog`` table and renders ``DEVLOG.md`` from it (SPEC.md §7 artifact
table: "written by: loop, per iteration" — the same idiom as ASSUMPTIONS.md at
INTERPRET), and COMMIT will not complete unless the entry is there.
``devlog_mentions`` is a one-row query, not a model call: the log is a
structural obligation, not a good intention. The record happens *after* the
item's staged footprint is captured (1b-4), so the log never shows up in a
scope diff. The file is written under the SCHEMA.md §2 stamp discipline like
every other document the harness produces, so its own SURVEY reads it back as
harness-authored rather than as somebody's hand-written log (DIVERGENCES.md
D7).

**Whose file it is decides what a refusal means.** On a ``create`` run the root
is the harness's own and an unstamped ``DEVLOG.md`` is D7: the writer produced a
file the reader refuses, and the item fails. On ``adopt`` and ``extend`` the
target arrived with its own log, §2 makes it read-only, and refusing it is the
rule working. There the entry is recorded, the item lands, and the audit reports
the log it could not keep (``harness_owns_documents``, ``target_owns_devlog``,
``_unrenderable_devlog_findings``). Run ``r_76c07da2dede`` is why: four items
passed every verify and every one of them was failed for the absence of a stamp
the harness was forbidden to write.

The table is the record and the file is a rendering of it (schema v18), which
is what SCHEMA.md §2 already says of ``FINDINGS.md`` and ``ASSUMPTIONS.md`` and
what SCHEMA.md §1 gives as the reason findings need nothing for a parallel
build: "regenerated whole from the table on every insert". Until v18 this one
document was a *store*, with every item reading the file, appending to it and
rewriting it, and the four consequences are recorded in four places. It is the
dominant merge-conflict source in ``scripts/commutability.py``'s measurement.
A parallel
item's entry lands at the run root, outside its ``parts/<item_id>/`` commit
scope, so a later item commits it or a retry reverts it (LATER.md). Creating
the file raced and lost entries. And the COMMIT gate grepped a file that a
retry's ``git reset --hard`` or a ``git clean -fd`` can revert underneath it.
Asking the table settles the last of those outright: the gate now reads what
the run recorded rather than what survived in the worktree.

**Every N items (default 5) and at run end, one cheap call.** ``run_audit``
reads the operator files against the commits since the last audit — bounded
input, never the whole history — and asks SPEC.md §3's four questions. The
audit reports; it does not rewrite: findings append to ``BLOCKED.md`` ("the
same channel as any other thing the run owes"), and ``audit.ran`` is emitted
**always**, ``findings_count: 0`` included — a check that found nothing must
say *found nothing*, never stay silent (SCHEMA.md §3 rule 2, P6).

The window is derived from the event stream (``commit.made`` since the last
``audit.ran``), so it is restart-safe with no new table or column. When the
run has no backend to call — the delegate executor owns transport (§16), or
the window is empty — the audit degrades to mechanical mode: the per-window
DEVLOG check, honestly labelled ``mode: "mechanical"`` in the event.

Timestamps are parameters, never clocked here (project convention).
"""

from __future__ import annotations

import fcntl
import hashlib
import os
import sqlite3
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from plimsoll.events import append_event
from plimsoll.interpret import RefusingHumanOverwrite, render_stamp
from plimsoll.survey import parse_stamp
from plimsoll.turn import Backend, Turn

DEVLOG = "DEVLOG.md"
BLOCKED_FILE = "BLOCKED.md"

# SPEC.md §3: "call it once per five items and it is noise against EXECUTE".
AUDIT_EVERY_ITEMS = 5

# The operator files the audit reads — SPEC.md §7's table, disjoint by purpose.
OPERATOR_FILES = ("DEVLOG.md", "ASSUMPTIONS.md", "BLOCKED.md", "FINDINGS.md", "LATER.md")

# SPEC.md §3's four questions, verbatim — the audit's whole remit.
AUDIT_QUESTIONS = (
    "Does DEVLOG.md reflect what the diffs actually did?",
    "Did any item make an interpretive choice that never reached ASSUMPTIONS.md?",
    "Is anything in BLOCKED.md already discharged, or blocked and unrecorded?",
    "For inquiry items: is FINDINGS.md carrying the evidence, or just claims?",
)

EMIT_AUDIT_TOOL: dict[str, Any] = {
    "name": "emit_audit",
    "description": (
        "Report the doc-audit verdict. Each finding names the question it "
        "answers and where the record has drifted from the committed work. "
        "An empty findings list means the record is keeping up — report it "
        "as such, never stay silent."
    ),
    "input_schema": {
        "type": "object",
        "required": ["findings"],
        "properties": {
            "findings": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["question", "finding"],
                    "properties": {
                        "question": {"type": "string"},
                        "finding": {"type": "string"},
                    },
                },
            }
        },
    },
}


class AuditError(Exception):
    """Base for DOC AUDIT failures — always typed, never a silent fallback."""


class MissingAuditCall(AuditError):
    """The backend reply carried no ``emit_audit`` tool call."""


class MalformedAuditCall(AuditError):
    """``emit_audit`` arguments do not satisfy the findings contract."""


def _date(now: int) -> str:
    return datetime.fromtimestamp(now, UTC).date().isoformat()


def _stamp_time(now: int) -> str:
    """The §2 stamp's ``generated_at`` — from the run's ``now``, never clocked."""
    return datetime.fromtimestamp(now, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


# --- the per-item half: the devlog record, its rendering, and the gate -------


def _refuse_human_devlog(path: Path) -> RefusingHumanOverwrite:
    return RefusingHumanOverwrite(
        f"{path} exists without a valid provenance stamp — human-authored, read-only"
    )


def _is_human_authored(text: str) -> bool:
    """SCHEMA.md §2, and nothing else: content the stamp parser will not accept
    belongs to a human, which means read-only. Absent or blank is ours to
    create, which is why the emptiness test comes first.

    One rule in one function because two copies of it drifted apart once
    already. ``devlog_mentions`` moved to the table at schema v18 and this
    question stayed on the file, so the writer refused an operator's log (which
    is correct) while a second check, several modules away, failed the item for
    the file not carrying a stamp the writer had just been forbidden to write.
    Every caller that needs the question asks it here.
    """
    return bool(text.strip()) and parse_stamp(text) is None


def target_owns_devlog(root: str | Path) -> bool:
    """Is ``<root>/DEVLOG.md`` somebody else's file rather than the harness's?

    True on the run that produced this predicate: a target adopted with a
    hand-maintained log of its own, which SCHEMA.md §2 makes read-only and
    ``write_devlog`` therefore refuses. False when the file is absent, blank,
    or carries a stamp the §2 parser accepts, all three of which are the
    harness's to regenerate.

    Bytes that will not decode answer True. A log nobody can read as text is
    certainly not one this harness wrote, and an audit must not die on somebody
    else's file encoding.
    """
    path = Path(root) / DEVLOG
    try:
        return _is_human_authored(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError):
        return path.exists()


def harness_owns_documents(conn: sqlite3.Connection, run_id: str) -> bool:
    """Is the run root the harness's own tree, or a target that came with one?

    ``create`` is the harness's tree: SURVEY found no documentation at all
    (``interpret.classify_decision``), so every operator file under that root
    is one this harness authored, and a ``DEVLOG.md`` its own parser rejects
    means the writer produced a file the reader refuses. That is DIVERGENCES.md
    D7 exactly, it is a defect in this harness, and it must stay loud.

    ``adopt`` and ``extend`` are somebody else's tree. The documents there
    predate the run, §2 makes an unstamped one read-only, and a refusal is the
    rule working rather than a fault to fail an item over.

    A missing ``run`` row answers ``True``: the strict reading is the safe
    default, since the cost of it is one loud failure and the cost of guessing
    the other way is a silenced D7.
    """
    row = conn.execute(
        "SELECT disposition FROM run WHERE id = ?", (run_id,)
    ).fetchone()
    return row is None or row[0] == "create"


def _read_all(fd: int) -> str:
    """The whole file from an open descriptor, without reopening it by name.

    Read through the same descriptor the lock is held on, so what is inspected
    is provably the file that was locked rather than whatever the name points
    at by the time of a second ``open``.
    """
    os.lseek(fd, 0, os.SEEK_SET)
    chunks = []
    while chunk := os.read(fd, 65536):
        chunks.append(chunk)
    return b"".join(chunks).decode("utf-8")


def _write_all(fd: int, text: str) -> None:
    """``os.write`` is allowed to write short; a half-written render is a file
    nobody rendered, which is the outcome ``write_devlog``'s lock exists to
    prevent and would be no better for being self-inflicted."""
    data = text.encode("utf-8")
    while data:
        data = data[os.write(fd, data) :]


def devlog_id(run_id: str, item_id: str) -> str:
    """Mechanical ``d_<12 hex>``: derived, deterministic, never model-chosen.

    Derived from the item rather than from a row count, unlike
    ``findings.finding_id``. A finding has no natural key (a run may record
    ten), so its id counts rows, and two workers counting at the same instant
    would mint the same id. An entry has one: it is *this item's* entry, and
    the table's ``UNIQUE (run_id, item_id)`` says so. Deriving from the key
    makes the id stable across a retry that records the entry twice, so the
    second write updates the first row rather than colliding with it.
    """
    digest = hashlib.sha256(f"{run_id}:devlog:{item_id}".encode()).hexdigest()
    return f"d_{digest[:12]}"


def record_devlog(
    conn: sqlite3.Connection,
    root: str | Path,
    item_id: str,
    statement: str,
    summary: str,
    *,
    run_id: str,
    now: int,
) -> str:
    """Record the item's dated entry and re-render the log; return the entry id.

    The body is the COMMIT step's summary: what the model says happened, dated
    and attributed by the harness. The date comes from the run's frozen ``now``
    so closed replays stay byte-identical.

    Insert first, render second, in that order and for the reason
    ``findings.record_finding`` has it: the row is the record, and a rendering
    that cannot be written must not take the record down with it. The one
    caller-visible consequence is worth stating, because it is an improvement
    rather than a compromise. When an operator's own unstamped ``DEVLOG.md`` is
    sitting at the run root, the render raises ``RefusingHumanOverwrite`` and
    the entry is *still recorded*: the loop reports the refusal and the run's
    log of what happened is intact, where before the entry was simply never
    written anywhere.

    Re-entrant per item by construction. An item that reaches COMMIT twice
    updates its row rather than adding a second identical block to the file,
    which is what ``UNIQUE (run_id, item_id)`` and the item-derived id are for.
    """
    body = summary.strip() or "(no summary)"
    did = devlog_id(run_id, item_id)
    with conn:
        conn.execute(
            "INSERT INTO devlog (id, run_id, item_id, statement, summary,"
            " recorded_at) VALUES (?, ?, ?, ?, ?, ?)"
            " ON CONFLICT (run_id, item_id) DO UPDATE SET"
            " statement = excluded.statement, summary = excluded.summary,"
            " recorded_at = excluded.recorded_at",
            (did, run_id, item_id, statement, body, now),
        )
    write_devlog(conn, run_id, root=root, generated_at=_stamp_time(now))
    return did


def render_devlog_body(conn: sqlite3.Connection) -> str:
    """The DEVLOG.md body: one dated ``##`` block per row, oldest first.

    Byte-for-byte the shape the appending writer produced, because SPEC.md §7
    lists this file as an operator artifact and an operator should not be able
    to tell that it is now an index: heading, blank line, the COMMIT summary,
    blank line.

    **Every row in the database, not this run's.** ``FINDINGS.md`` renders one
    run because a finding is something a run established; ``DEVLOG.md`` is the
    run root's dated narrative and has always accumulated across the runs
    driven there, because the appending writer added to whatever file it found.
    A ``WHERE run_id = ?`` here would delete the previous run's entries from the
    file on the first item of the next one, which is exactly the operator-
    visible change this is not allowed to make.

    ``ORDER BY recorded_at, rowid``, and the tie-break is load-bearing for the
    same reason it is in ``assumptions.render_assumptions_body``: ``now`` is
    frozen for a whole run, so every entry in a closed replay shares a
    ``recorded_at`` and ordering by the id alone would sort a run's history by
    a hash. ``rowid`` is insertion order, which is the order the items
    completed in.
    """
    rows = conn.execute(
        "SELECT item_id, statement, summary, recorded_at FROM devlog"
        " ORDER BY recorded_at, rowid"
    ).fetchall()
    if not rows:
        # An empty table says so, as the other two renderings do. The loop
        # never renders an empty log (it records the entry first), so this is
        # what an operator sees only if they render one by hand.
        return "Nothing logged yet.\n"
    return "".join(
        f"## {_date(at)} — {item_id} — {statement}\n\n{summary}\n\n"
        for item_id, statement, summary, at in rows
    )


def write_devlog(
    conn: sqlite3.Connection,
    run_id: str,
    *,
    root: str | Path,
    generated_at: str,
) -> Path:
    """Regenerate ``<root>/DEVLOG.md`` whole, under the §2 stamp discipline.

    The file carries the SCHEMA.md §2 provenance stamp, like every other
    document the harness writes (DIVERGENCES.md D7). Without it the harness
    produced a file its own reader classified as human-authored and would
    therefore refuse to touch: ``survey.parse_stamp`` is the whole mechanism,
    and no stamp means human means read-only. Both halves of the discipline
    apply: the stamp goes on, and an existing file the parser does not accept
    is somebody's hand-written log and is not ours to overwrite. ``run_id`` is
    the run that rendered this copy, and ``regenerable: true``, which it now is
    and was not before: this file *can* be rebuilt from the database, and a
    stamp that said otherwise would be telling a reader the opposite of what is
    true.

    **The lock survives the change, and it now guards the render.** A whole-
    file render from a database is idempotent, so two renders of the same rows
    produce the same bytes. But "the same rows" is the assumption that does
    not hold in a parallel batch, and idempotence is not atomicity. Two
    concurrent renders without a lock fail in two ways. A shorter write over a
    longer one leaves the tail of the longer file behind, because each writer
    holds its own offset from zero, and the result is a file neither of them
    rendered. And a worker that reads the table, is descheduled, and writes
    after a worker that read later, publishes the older content last: the file
    then permanently lacks the entry of the item that finished last, which is
    the same symptom as the creation race this lock was added for, one layer
    up.

    Both are closed by reading the table *inside* the locked section. Every
    writer inserts its row before it asks for a render, so whichever render
    holds the lock last reads every row inserted before it acquired the lock,
    and any row inserted after that point belongs to a writer whose own render
    is still queued behind it. The file therefore converges on the whole table
    once the batch quiesces, rather than on whichever writer happened to
    finish last. That is a stronger property than the pre-v18 lock gave, and
    it is stronger than ``FINDINGS.md`` and ``BLOCKED.md`` have today, where
    (as PARALLEL-BUILD.md records) a lost race costs a stale rendering until
    the next write.

    The lock is an ``fcntl.flock`` on ``DEVLOG.md`` itself rather than a
    ``threading`` lock like ``isolation.COMMIT_LOCK``, for two reasons. It
    holds across the process boundary, and this harness crosses that boundary
    routinely (``detached.start`` spawns the loop and the watcher, the delegate
    path spawns a session per item), where a lock in one interpreter's
    memory means nothing to another interpreter. And it holds *within* a
    process too, because a flock lives on the open file description: two
    threads that each ``open`` the file get two descriptions and contend
    normally. (POSIX record locks, ``fcntl.lockf``, would not: they are held
    per process and two threads would both believe they held it.) The same
    mechanism guards the run itself in ``detached.py``. Both properties want a
    local filesystem, which the SQLite state layer wants anyway.
    """
    path = Path(root) / DEVLOG
    # Refuse a human's log before opening it for writing at all. The check
    # that counts is the one under the lock below; this one exists so an
    # operator's own file is never opened ``O_RDWR`` on the way to being
    # refused, and so a read-only one raises the refusal rather than
    # ``PermissionError``.
    if _is_human_authored(path.read_text(encoding="utf-8") if path.exists() else ""):
        raise _refuse_human_devlog(path)
    # ``O_CREAT`` without ``O_EXCL``: absent and present are both ordinary
    # here, and the file has to exist to be locked.
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o644)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        existing = _read_all(fd)
        if _is_human_authored(existing):
            # Created between our check above and our lock, by a hand rather
            # than by a harness. Whoever holds the lock re-reads through the
            # descriptor it holds, so what is inspected is what is written.
            raise _refuse_human_devlog(path)
        # Read the table under the lock: the ordering argument above is what
        # makes concurrent renders converge, and it depends on this line being
        # inside the locked section rather than before it.
        text = (
            render_stamp(run_id, generated_at, regenerable=True)
            + "\n"
            + render_devlog_body(conn)
        )
        os.ftruncate(fd, 0)
        os.lseek(fd, 0, os.SEEK_SET)
        _write_all(fd, text)
    finally:
        # Closing the descriptor releases the flock; there is no unlock path
        # that can be skipped by an exception.
        os.close(fd)
    return path


def devlog_mentions(conn: sqlite3.Connection, item_id: str) -> bool:
    """The COMMIT gate: one row from the table, not a model call.

    It asks the record rather than the rendering, which is the point of the
    change. The file it used to grep can be reverted under it by a retry's
    ``git reset --hard``, swept away by ``git clean -fd``, or rewritten by a
    concurrent item, and each of those failed an item for work it had done and
    recorded correctly. It is also narrower in the direction that matters: an
    item id appearing inside *another* item's summary no longer satisfies the
    gate.
    """
    row = conn.execute(
        "SELECT 1 FROM devlog WHERE item_id = ? LIMIT 1", (item_id,)
    ).fetchone()
    return row is not None


# --- the every-N half: one cheap call over a bounded window ------------------


def commits_since_audit(conn: sqlite3.Connection, run_id: str) -> list[str]:
    """Item ids of ``commit.made`` events after the last ``audit.ran``.

    Event-stream derived, so the window survives a restart with no extra
    state: a resumed run audits exactly the commits its predecessor had not.
    """
    (last,) = conn.execute(
        "SELECT COALESCE(MAX(seq), -1) FROM event"
        " WHERE run_id = ? AND type = 'audit.ran'",
        (run_id,),
    ).fetchone()
    return [
        item_id
        for (item_id,) in conn.execute(
            "SELECT item_id FROM event WHERE run_id = ? AND type = 'commit.made'"
            " AND seq > ? ORDER BY seq",
            (run_id, last),
        )
    ]


def _operator_file_block(root: Path) -> str:
    blocks = []
    for name in OPERATOR_FILES:
        target = root / name
        if target.exists():
            blocks.append(f"### {name}\n\n{target.read_text(encoding='utf-8')}")
    return "\n".join(blocks) or "(no operator files present)"


def _window_log(root: Path, count: int) -> str:
    """``git log --stat`` over the window's commits — the bounded input.

    One commit per item is the loop's invariant, so the last ``count`` commits
    are exactly the window. Read-only; a worktree without history (nothing
    committed yet) yields an empty log rather than an error.
    """
    proc = subprocess.run(
        ["git", "-C", str(root), "log", "--stat", f"-{count}"],
        capture_output=True,
        text=True,
    )
    return proc.stdout if proc.returncode == 0 else "(no commit history readable)"


def _render_prompt(root: Path, window: list[str]) -> str:
    questions = "\n".join(f"{i}. {q}" for i, q in enumerate(AUDIT_QUESTIONS, 1))
    return (
        "You are the DOC AUDIT of an autonomous build harness. Read the "
        "operator files against the commits since the last audit and answer "
        "four questions:\n"
        f"{questions}\n\n"
        "Call emit_audit exactly once. Report only drift between the record "
        "and the work — an empty findings list is the correct answer for a "
        "record that is keeping up.\n\n"
        f"Items in this audit window: {', '.join(window)}\n\n"
        f"## Operator files\n\n{_operator_file_block(root)}\n\n"
        f"## Commits in the window\n\n{_window_log(root, len(window))}"
    )


def _validate_findings(args: dict[str, Any]) -> list[dict[str, str]]:
    raw = args.get("findings")
    if not isinstance(raw, list):
        raise MalformedAuditCall("'findings' must be a list")
    findings = []
    for item in raw:
        if not isinstance(item, dict):
            raise MalformedAuditCall("'findings' entries must be objects")
        question, finding = item.get("question"), item.get("finding")
        if not (isinstance(question, str) and question.strip()):
            raise MalformedAuditCall("finding entry: missing or empty 'question'")
        if not (isinstance(finding, str) and finding.strip()):
            raise MalformedAuditCall("finding entry: missing or empty 'finding'")
        findings.append({"question": question.strip(), "finding": finding.strip()})
    return findings


def _model_findings(
    backend: Backend, model: str, root: Path, window: list[str]
) -> list[dict[str, str]]:
    """One turn, one tool — the ``interpret`` one-shot idiom."""
    turn = Turn(backend=backend, model=model, tools=[EMIT_AUDIT_TOOL])
    turn.add_user(_render_prompt(root, window))
    response = turn.send()
    call = next((c for c in response.tool_calls if c.name == "emit_audit"), None)
    if call is None:
        raise MissingAuditCall(
            "backend reply carried no emit_audit tool call "
            f"(finish_reason={response.finish_reason!r})"
        )
    return _validate_findings(call.arguments)


def _mechanical_findings(
    conn: sqlite3.Connection, window: list[str]
) -> list[dict[str, str]]:
    """No backend to call: the per-window DEVLOG check is still owed.

    The finding text still names the file, because the file is what an
    operator reading BLOCKED.md will go and look at, and an item absent from
    the table is absent from the file it renders.
    """
    return [
        {
            "question": AUDIT_QUESTIONS[0],
            "finding": f"item {item_id} committed but absent from {DEVLOG}",
        }
        for item_id in window
        if not devlog_mentions(conn, item_id)
    ]


def _unrenderable_devlog_findings(
    root: Path, window: list[str]
) -> list[dict[str, str]]:
    """The target owns its log: say so, in the channel that says what is owed.

    This is the other half of letting an item land when ``write_devlog``
    refuses. The record is intact and the item is not at fault, but an operator
    opening ``DEVLOG.md`` would see their own file and no sign that a run had
    been through it, which is the P6 failure of a check that found something and
    stayed quiet. So the fact is reported where SPEC.md §3 already sends
    everything the run owes: a finding against question 1, into the ``audit.ran``
    event and thence to BLOCKED.md. Reading it, an operator can tell "the
    harness kept its log" from "the harness could not, because you own that
    file", which are the two outcomes that otherwise look identical from the
    outside.

    Scoped to the window, like ``_mechanical_findings`` and for its reason: it
    names the entries this audit is answerable for rather than restating an
    unchanging fact at every audit for the length of the run.
    """
    if not window or not target_owns_devlog(root):
        return []
    plural = "entry" if len(window) == 1 else "entries"
    return [
        {
            "question": AUDIT_QUESTIONS[0],
            "finding": (
                f"{DEVLOG} at the run root carries no harness stamp, so it is"
                " the target's own file and read-only (SCHEMA.md §2). The"
                f" {len(window)} {plural} this window recorded are in the"
                f" devlog table and not in that file: {', '.join(window)}"
            ),
        }
    ]


def _append_blocked(root: Path, findings: list[dict[str, str]], *, now: int) -> None:
    """SPEC.md §3: the audit appends what the run owes; it never rewrites."""
    lines = [f"## Doc audit — {_date(now)}", ""]
    lines += [f"- [{f['question']}] {f['finding']}" for f in findings]
    with (root / BLOCKED_FILE).open("a", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n\n")


def run_audit(
    conn: sqlite3.Connection,
    path: str | Path,
    run_id: str,
    root: str | Path,
    *,
    backend: Backend | None,
    model: str,
    now: int,
) -> int:
    """One audit over the commits since the last; return the findings count.

    A non-empty window with a backend present is the SPEC.md §3 cheap call;
    an empty window, or a run whose transport belongs to the delegate
    (``backend is None``, §16), degrades to mechanical mode. Either way
    ``audit.ran`` is emitted — *ran, found nothing* is a required line, and
    the ``mode`` field says which kind of audit stands behind it.
    """
    root = Path(root)
    window = commits_since_audit(conn, run_id)
    if backend is not None and window:
        findings, mode = _model_findings(backend, model, root, window), "model"
    else:
        findings, mode = _mechanical_findings(conn, window), "mechanical"
    # Mechanical, and added in both modes: the model is shown the file's text
    # and is not shown its provenance, so whether the harness was allowed to
    # write it is not a question the audit turn can answer.
    findings = _unrenderable_devlog_findings(root, window) + findings
    if findings:
        _append_blocked(root, findings, now=now)
    # The event carries the findings themselves, not just their count: the
    # BLOCKED.md append is uncommitted until the next item's commit sweeps it,
    # and a retry's worktree reset (loop.reset_worktree) reverts the file to
    # the last commit. The stream is the durable record; the file is a
    # rendering — the same split ASSUMPTIONS.md has with the assumption table.
    append_event(
        conn,
        path,
        run_id,
        "audit.ran",
        data={
            "findings_count": len(findings),
            "findings": findings,
            "window": window,
            "mode": mode,
        },
    )
    return len(findings)
