"""Findings — record + render ``FINDINGS.md`` (core-plan #20, SCHEMA.md §§1–2).

The ``finding`` table is the record; ``FINDINGS.md`` is a rendering,
regenerated whole on every insert (SCHEMA.md §2: "the loop inserts rows, the
harness renders"). The rendering is what the item text names: **established
separated from ruled out** — one ``###`` block per row, fields in table
order, established section first. An empty section says so explicitly: a run
that has established nothing reports nothing-established, it does not omit
the section.

Validation precedes the insert so the refusal is a typed harness error, not
a sqlite constraint message: ``status`` must be one of the two SCHEMA.md
statuses, ``claim``/``evidence``/``obtained_by`` must be non-empty (§1: "a
claim with no recorded route to its evidence is precisely the thing the
schema should refuse to store"), and ``obstruction`` is required exactly
when ``status='ruled_out'`` — a ruled-out approach without its obstruction
is not a dead-end ledger entry, and an established claim carrying one is a
category error.

The write reuses the §2 stamped-file discipline (``interpret.render_stamp``
+ the refuse-if-human guard via ``survey.parse_stamp``): an existing
``FINDINGS.md`` without a valid provenance stamp is human-authored and
read-only. Timestamps are parameters, never clocked here (project
convention).

Two properties the first version of this module did not have, both found by
the spec audit of 2026-07-30 (run ``r_5568723a3f33``) at its own expense:

**A field value cannot escape its field.** Evidence is free text, and free
text has newlines in it. Interpolated straight into ``- evidence: {value}``,
every line after the first lands at column 0, where a ``## D1`` written
inside evidence becomes a *document* heading indistinguishable from the
ones this renderer emits. The audit hit exactly that, worked around it by
indenting its blocks two spaces, and thereby made them invisible to its own
``grep '^## D'`` acceptance check. So multi-line values are now rendered as
an indented fenced block, with a fence longer than any backtick run inside
them. The cost is that structured evidence renders verbatim rather than as
markdown; that is the right side to err on, because the alternative lets
recorded content forge the structure of the document that reports it.

**A correction is linked to what it corrects.** The store is append-only,
which is right — a claim that turned out to be wrong is itself a finding
about the run. But with no relation between the two, a corrected finding
sat beside its correction with nothing saying which was live, and the audit
finished with three superseded divergence blocks still reading as current.
``supersedes`` names the earlier finding; the superseded one leaves the live
sections for a ``## Superseded`` section and is never deleted.
"""

from __future__ import annotations

import hashlib
import sqlite3
from pathlib import Path

from plimsoll.events import append_event
from plimsoll.interpret import RefusingHumanOverwrite, render_stamp
from plimsoll.survey import parse_stamp

FINDINGS_FILENAME = "FINDINGS.md"

FINDING_STATUSES = ("established", "ruled_out")


class FindingError(Exception):
    """Base for finding failures — always typed, never a silent fallback."""


class UnknownFindingStatus(FindingError):
    """``status`` is not one of the SCHEMA.md §1 statuses."""


class EmptyFindingField(FindingError):
    """``claim``/``evidence``/``obtained_by`` must be non-empty strings."""


class MissingObstruction(FindingError):
    """A ruled-out finding without its obstruction is not a ledger entry."""


class UnexpectedObstruction(FindingError):
    """An established finding cannot carry an obstruction."""


class MultilineClaim(FindingError):
    """A claim is rendered as a ``###`` heading, and a heading is one line."""


class UnknownSupersededFinding(FindingError):
    """``--supersedes`` names no finding in this run."""


class AlreadySuperseded(FindingError):
    """Two heirs to one finding is an ambiguity, not a correction."""


def finding_id(run_id: str, seq: int) -> str:
    """Mechanical ``f_<12 hex>``: derived, deterministic, never model-chosen."""
    digest = hashlib.sha256(f"{run_id}:finding:{seq}".encode()).hexdigest()
    return f"f_{digest[:12]}"


def _require_text(value: object, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise EmptyFindingField(f"finding {name} must be a non-empty string")
    return value.strip()


def record_finding(
    conn: sqlite3.Connection,
    path: str | Path,
    run_id: str,
    *,
    status: str,
    claim: str,
    evidence: str,
    obtained_by: str,
    root: str | Path,
    generated_at: str,
    recorded_at: int,
    item_id: str | None = None,
    obstruction: str | None = None,
    supersedes: str | None = None,
) -> str:
    """Insert one ``finding`` row, emit ``finding.recorded``, rewrite the file.

    Returns the mechanical finding id. Validation happens before any side
    effect; the event carries the SCHEMA.md §3 data shape ``{status, claim}``,
    plus ``supersedes`` when this finding corrects an earlier one; the
    rendering is regenerated whole afterwards.
    """
    if status not in FINDING_STATUSES:
        raise UnknownFindingStatus(
            f"status must be one of {FINDING_STATUSES}, got {status!r}"
        )
    claim = _require_text(claim, "claim")
    if "\n" in claim:
        # The claim is the `###` heading of its block, and a heading is one
        # line: a second line would land at column 0 as document-level text.
        # The detail belongs in evidence, which now holds multi-line values
        # safely.
        raise MultilineClaim(
            "finding claim must be a single line (it is rendered as a heading);"
            " put the detail in --evidence"
        )
    evidence = _require_text(evidence, "evidence")
    obtained_by = _require_text(obtained_by, "obtained_by")
    if status == "ruled_out":
        if obstruction is None or not obstruction.strip():
            raise MissingObstruction(
                f"ruled_out finding {claim!r} requires an obstruction"
            )
        obstruction = obstruction.strip()
    elif obstruction is not None:
        raise UnexpectedObstruction(
            f"established finding {claim!r} cannot carry an obstruction"
        )
    if supersedes is not None:
        supersedes = _require_text(supersedes, "supersedes")
        # Same run only. A finding correcting one from a different run is not
        # a correction, it is a cross-reference, and the rendering it would
        # change is not this run's.
        target = conn.execute(
            "SELECT id FROM finding WHERE id = ? AND run_id = ?",
            (supersedes, run_id),
        ).fetchone()
        if target is None:
            raise UnknownSupersededFinding(
                f"no finding {supersedes!r} in run {run_id}; --supersedes names"
                " a finding this run already recorded"
            )
        heir = conn.execute(
            "SELECT id FROM finding WHERE run_id = ? AND supersedes = ?",
            (run_id, supersedes),
        ).fetchone()
        if heir is not None:
            # Chains are fine (correct a correction); forks are not. Two
            # findings claiming to replace the same one leaves the reader
            # exactly where the missing relation left them.
            raise AlreadySuperseded(
                f"finding {supersedes} is already superseded by {heir[0]};"
                f" supersede {heir[0]} instead if it too is wrong"
            )

    (seq,) = conn.execute(
        "SELECT COUNT(*) FROM finding WHERE run_id = ?", (run_id,)
    ).fetchone()
    fid = finding_id(run_id, seq)
    with conn:
        conn.execute(
            "INSERT INTO finding (id, run_id, item_id, status, claim, evidence,"
            " obtained_by, obstruction, supersedes, recorded_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                fid,
                run_id,
                item_id,
                status,
                claim,
                evidence,
                obtained_by,
                obstruction,
                supersedes,
                recorded_at,
            ),
        )
    data: dict[str, object] = {"status": status, "claim": claim}
    if supersedes is not None:
        # A correction that is invisible in the stream is the same bug one
        # level down: `stall` and any later reader see an ordinary finding.
        data["supersedes"] = supersedes
    append_event(
        conn,
        path,
        run_id,
        "finding.recorded",
        item_id=item_id,
        data=data,
    )
    write_findings(conn, run_id, root=root, generated_at=generated_at)
    return fid


def fence_for(value: str) -> str:
    """A fence longer than the longest backtick run in ``value`` (CommonMark).

    Without this, evidence that itself contains a fenced block closes ours
    early and the rest of it escapes back to document level — the same bug
    this containment exists to prevent, one layer in.
    """
    longest = current = 0
    for char in value:
        current = current + 1 if char == "`" else 0
        longest = max(longest, current)
    return "`" * max(3, longest + 1)


def field_lines(name: str, value: str) -> list[str]:
    """``- name: value``, or an indented fenced block when value is multi-line.

    The indent keeps the block inside its list item; the fence keeps the
    content from being read as markdown at all. Both are needed: indentation
    alone still lets an ATX heading render as a heading, and a fence alone at
    column 0 would end the list item.

    Public because ``assumptions.py`` renders the other §2 document from the
    other table, out of the same free text, and a second private copy of this
    is how one of the two renderers ends up without the containment.
    """
    if "\n" not in value:
        return [f"- {name}: {value}"]
    fence = fence_for(value)
    # Indent only non-empty lines. Indenting a blank one would write two
    # spaces of literal content inside the fence, and rstripping instead
    # would silently edit trailing whitespace out of the evidence — both are
    # the renderer changing what was recorded.
    body = [f"  {line}" if line else "" for line in value.split("\n")]
    return [f"- {name}:", "", f"  {fence}", *body, f"  {fence}", ""]


def render_findings_body(conn: sqlite3.Connection, run_id: str) -> str:
    """The FINDINGS.md body: established first, then ruled out (SCHEMA.md §2).

    One ``###`` block per row, fields in table order (claim as the heading,
    then evidence, obtained_by, and — ruled out only — obstruction). Empty
    sections report themselves: nothing-found is a finding about the run.

    A superseded finding leaves its live section for ``## Superseded`` at the
    end, and the finding that replaced it carries a ``- supersedes:`` line.
    Nothing is dropped: the ledger is append-only, and a claim that had to be
    corrected is itself a fact about how the run went.

    A finding recorded after the run ended says so, on a ``- recorded:`` line.
    Ended runs accept findings because ``amend-verify`` is paid for with one
    and a verify proved wrong after the end is proved wrong with evidence
    gathered after the end. That is a correction *to* the run rather than
    something the run did, and the difference has to survive into the
    rendering, or a reader of ``FINDINGS.md`` sees a flat list in which the
    run appears to have known things it did not know while it was running.
    Derived from ``recorded_at`` against ``run.ended_at``, both of which are
    already stored: nothing here needs a column.
    """
    rows = conn.execute(
        "SELECT id, status, claim, evidence, obtained_by, obstruction, supersedes,"
        " recorded_at"
        " FROM finding WHERE run_id = ? ORDER BY recorded_at, id",
        (run_id,),
    ).fetchall()
    (ended_at,) = conn.execute(
        "SELECT ended_at FROM run WHERE id = ?", (run_id,)
    ).fetchone() or (None,)
    replaced_by = {
        row[6]: row[0] for row in rows if row[6] is not None
    }  # old id -> the id that replaced it

    def block(row: sqlite3.Row, *, superseded_by: str | None) -> list[str]:
        (
            _,
            status,
            claim,
            evidence,
            obtained_by,
            obstruction,
            supersedes,
            recorded_at,
        ) = row
        lines = [f"### {claim}", ""]
        lines += field_lines("evidence", evidence)
        lines += field_lines("obtained_by", obtained_by)
        if status == "ruled_out":
            lines += field_lines("obstruction", obstruction)
        if ended_at is not None and recorded_at > ended_at:
            lines.append("- recorded: after the run ended")
        if supersedes is not None:
            lines.append(f"- supersedes: {supersedes}")
        if superseded_by is not None:
            lines.append(f"- superseded_by: {superseded_by}")
            lines.append(f"- was: {status}")
        lines.append("")
        return lines

    def live(status: str, empty_line: str) -> list[str]:
        section = [
            row for row in rows if row[1] == status and row[0] not in replaced_by
        ]
        if not section:
            return [empty_line, ""]
        lines: list[str] = []
        for row in section:
            lines += block(row, superseded_by=None)
        return lines

    lines = ["# Findings", "", "## Established", ""]
    lines += live("established", "Nothing established yet.")
    lines += ["## Ruled out", ""]
    lines += live("ruled_out", "Nothing ruled out yet.")
    lines += ["## Superseded", ""]
    superseded = [row for row in rows if row[0] in replaced_by]
    if superseded:
        for row in superseded:
            lines += block(row, superseded_by=replaced_by[row[0]])
    else:
        lines += ["Nothing superseded.", ""]
    while lines and lines[-1] == "":
        lines.pop()
    return "\n".join(lines) + "\n"


def write_findings(
    conn: sqlite3.Connection,
    run_id: str,
    *,
    root: str | Path,
    generated_at: str,
) -> Path:
    """Regenerate ``<root>/FINDINGS.md`` whole, under the §2 stamp discipline."""
    path = Path(root) / FINDINGS_FILENAME
    if path.exists() and parse_stamp(path.read_text(encoding="utf-8")) is None:
        raise RefusingHumanOverwrite(
            f"{path} exists without a valid provenance stamp — human-authored,"
            " read-only"
        )
    stamp = render_stamp(run_id, generated_at, regenerable=True)
    path.write_text(stamp + "\n" + render_findings_body(conn, run_id), encoding="utf-8")
    return path
