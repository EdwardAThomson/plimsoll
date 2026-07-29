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
"""

from __future__ import annotations

import hashlib
import sqlite3
from pathlib import Path

from build_harness.events import append_event
from build_harness.interpret import RefusingHumanOverwrite, render_stamp
from build_harness.survey import parse_stamp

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
) -> str:
    """Insert one ``finding`` row, emit ``finding.recorded``, rewrite the file.

    Returns the mechanical finding id. Validation happens before any side
    effect; the event carries the SCHEMA.md §3 data shape ``{status, claim}``;
    the rendering is regenerated whole afterwards.
    """
    if status not in FINDING_STATUSES:
        raise UnknownFindingStatus(
            f"status must be one of {FINDING_STATUSES}, got {status!r}"
        )
    claim = _require_text(claim, "claim")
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

    (seq,) = conn.execute(
        "SELECT COUNT(*) FROM finding WHERE run_id = ?", (run_id,)
    ).fetchone()
    fid = finding_id(run_id, seq)
    with conn:
        conn.execute(
            "INSERT INTO finding (id, run_id, item_id, status, claim, evidence,"
            " obtained_by, obstruction, recorded_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                fid,
                run_id,
                item_id,
                status,
                claim,
                evidence,
                obtained_by,
                obstruction,
                recorded_at,
            ),
        )
    append_event(
        conn,
        path,
        run_id,
        "finding.recorded",
        item_id=item_id,
        data={"status": status, "claim": claim},
    )
    write_findings(conn, run_id, root=root, generated_at=generated_at)
    return fid


def render_findings_body(conn: sqlite3.Connection, run_id: str) -> str:
    """The FINDINGS.md body: established first, then ruled out (SCHEMA.md §2).

    One ``###`` block per row, fields in table order (claim as the heading,
    then evidence, obtained_by, and — ruled out only — obstruction). Empty
    sections report themselves: nothing-found is a finding about the run.
    """
    rows = conn.execute(
        "SELECT status, claim, evidence, obtained_by, obstruction FROM finding"
        " WHERE run_id = ? ORDER BY recorded_at, id",
        (run_id,),
    ).fetchall()

    def blocks(status: str, empty_line: str) -> list[str]:
        section = [row for row in rows if row[0] == status]
        if not section:
            return [empty_line, ""]
        lines: list[str] = []
        for _, claim, evidence, obtained_by, obstruction in section:
            lines += [
                f"### {claim}",
                "",
                f"- evidence: {evidence}",
                f"- obtained_by: {obtained_by}",
            ]
            if status == "ruled_out":
                lines.append(f"- obstruction: {obstruction}")
            lines.append("")
        return lines

    lines = ["# Findings", "", "## Established", ""]
    lines += blocks("established", "Nothing established yet.")
    lines += ["## Ruled out", ""]
    lines += blocks("ruled_out", "Nothing ruled out yet.")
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
