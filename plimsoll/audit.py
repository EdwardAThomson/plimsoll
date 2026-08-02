"""DOC AUDIT — is the record keeping up? (core-plan-1b 1b-13, SPEC.md §3).

Writing the documentation at the start is easy; keeping it true for forty
items is where it decays. Two mechanisms, both from SPEC.md §3:

**Per item, mechanical and free.** The loop appends the item's dated entry to
``DEVLOG.md`` itself (SPEC.md §7 artifact table: "written by: loop, per
iteration" — the same idiom as ASSUMPTIONS.md at INTERPRET), and COMMIT will
not complete unless the item id appears there. ``devlog_mentions`` is a
``grep``, not a model call: the log is a structural obligation, not a good
intention. The append happens *after* the item's staged footprint is captured
(1b-4), so the log never shows up in a scope diff. The file is written under
the SCHEMA.md §2 stamp discipline like every other document the harness
produces, so its own SURVEY reads it back as harness-authored rather than as
somebody's hand-written log (DIVERGENCES.md D7).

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
DEVLOG grep, honestly labelled ``mode: "mechanical"`` in the event.

Timestamps are parameters, never clocked here (project convention).
"""

from __future__ import annotations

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


# --- the per-item half: DEVLOG append + grep ---------------------------------


def append_devlog(
    root: str | Path,
    item_id: str,
    statement: str,
    summary: str,
    *,
    run_id: str,
    now: int,
) -> None:
    """Append the item's dated entry — the loop writes the log, per iteration.

    The body is the COMMIT step's summary: what the model says happened, dated
    and attributed by the harness. The date comes from the run's frozen ``now``
    so closed replays stay byte-identical.

    The file carries the SCHEMA.md §2 provenance stamp, like every other
    document the harness writes (DIVERGENCES.md D7). Without it the harness
    produced a file its own reader classified as human-authored and would
    therefore refuse to touch: ``survey.parse_stamp`` is the whole mechanism,
    and no stamp means human means read-only. The two halves of the discipline
    both apply here — the stamp goes on, and an existing file the parser does
    not accept is somebody's hand-written log and is not ours to append to.

    The one departure from ``findings.write_findings`` and
    ``blocked.write_blocked`` is that DEVLOG.md accumulates rather than
    regenerates: the stamp is written once, when the file is created, and
    later entries append beneath it. So ``regenerable: false`` — the log is
    model prose about work already committed, and no table can rebuild it —
    and the ``run_id`` recorded is the run that started the log, not
    necessarily the run appending today.
    """
    body = summary.strip() or "(no summary)"
    entry = f"## {_date(now)} — {item_id} — {statement}\n\n{body}\n\n"
    path = Path(root) / DEVLOG
    existing = path.read_text(encoding="utf-8") if path.exists() else ""
    if existing.strip():
        if parse_stamp(existing) is None:
            raise RefusingHumanOverwrite(
                f"{path} exists without a valid provenance stamp — human-authored,"
                " read-only"
            )
        with path.open("a", encoding="utf-8") as fh:
            fh.write(entry)
        return
    # Absent or empty: create it stamped. Written whole rather than appended
    # so a file of stray whitespace cannot displace the stamp from line 1,
    # where the parser requires it.
    stamp = render_stamp(run_id, _stamp_time(now), regenerable=False)
    path.write_text(stamp + "\n" + entry, encoding="utf-8")


def devlog_mentions(root: str | Path, item_id: str) -> bool:
    """The COMMIT gate: a ``grep``, not a model call. Missing file ⇒ False."""
    try:
        text = (Path(root) / DEVLOG).read_text(encoding="utf-8")
    except FileNotFoundError:
        return False
    return item_id in text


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


def _mechanical_findings(root: Path, window: list[str]) -> list[dict[str, str]]:
    """No backend to call: the per-window DEVLOG grep is still owed."""
    return [
        {
            "question": AUDIT_QUESTIONS[0],
            "finding": f"item {item_id} committed but absent from {DEVLOG}",
        }
        for item_id in window
        if not devlog_mentions(root, item_id)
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
        findings, mode = _mechanical_findings(root, window), "mechanical"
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
