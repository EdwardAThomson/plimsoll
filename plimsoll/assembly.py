"""Documents a checklist declares assembled from one fragment per item.

PARALLEL-BUILD.md stage 4, and the half of it that was left. Stage 4's target
is the dominant conflict source between concurrent build items, and it is not
the code. `scripts/commutability.py` over six runs: **10 of 173 pairs collide
in code, 62 of 173 once shared documents are counted**, and on the fixrun 36 of
the 39 colliding pairs were one file, ``DIVERGENCES.md``, which the checklist
had told every one of its items to append a row to. Two other runs show the
same shape on ``COVERAGE.md`` and ``RULED_OUT.md``, a third on
``COMPARISON.md``. Four different documents, three independent runs, one
instruction: *every item appends to one file*.

The harness's own documents were done by a different route. ``DEVLOG.md``
became a rendering of the `devlog` table at schema v18, and ``FINDINGS.md`` was
already regenerated whole from `finding`. `SCHEMA.md` states the principle for
both: *"they already go through SQLite, and FINDINGS.md is regenerated whole
from the table on every insert."* What was left is the per-run deliverable, the
document a checklist invents and the harness has never heard of.

This module is that sentence generalised from a fixed table to a **declared**
document. A checklist item declares ``assembles: ["DIVERGENCES.md"]``; it then
writes only ``parts/<its own id>/DIVERGENCES.md``, its own fragment and nobody
else's; and the harness renders the whole document from every contributor's
fragment at the landing barrier. Two items that never write the same path
cannot collide, so the class disappears rather than being reconciled. The
measured before-and-after on a reconstruction of the fixrun's shape is in
``tests/test_assembled_docs.py``: 36 colliding pairs of 45 become 0 of 45.

**Who declares it, and where.** The item, in the checklist, beside ``scope``
and ``parallel`` (`plan.ChecklistItem.assembles`, schema v19's `item_assembly`).
Not the document, and not the run. The checklist is where PLAN already says
what an item touches and whether it may run beside its siblings, and freeze is
already where a declaration is refused if it cannot be justified from the
declared scopes. Keying by item also means the contributing set needs no second
statement anywhere: **declaring is contributing**, and there is no way for a
list of contributors and a set of declarations to drift apart.

**What a fragment is.** One file per item per document, at
``parts/<item_id>/<document>``, the same directory a parallel inquiry item's
whole deliverable already lives in. Assembly order is the contributors'
``item.ordinal``, the frozen checklist's order read from the database, and
never the order the fragments appeared in. Ordinal-order landing is what keeps
"4 of 6 done" meaning something (`isolation.LandingOrder`), and a document
whose rows reordered themselves according to which worker finished first would
give that away at the first parallel run. A fragment that is absent, or present
and blank, is not a contribution and produces nothing: an item that contributes
nothing leaves no gap rather than an empty section.

The harness puts **nothing** between fragments. A fragment's bytes are its
own, in order, each guaranteed to end in a newline and otherwise untouched, so
a one-line table row concatenates into a contiguous table and a prose block
that wants a blank line after it writes one. The consequence, said out loud
rather than discovered: a document needing a fixed preamble (a title, a table
header) gets it from the fragment of the lowest-ordinal contributor, and if
that item never lands the preamble is missing. The alternative was a preamble
field on the declaration, which is a template language arriving one field at a
time.

**When assembly runs.** In `loop._land_phase`, at the point that records the
DEVLOG entry: after the gate, after the staged footprint was captured, before
the commit. Everything follows from that one placement.

- It is inside the landing barrier, which is the one place serialised against
  every other landing (`isolation.LandingOrder`), so no sibling is applying,
  committing or resetting the run root while the document is rendered.
- It is after the footprint, so the document never enters the item's scope
  diff. This is exactly why ``DEVLOG.md`` is written where it is, and the same
  reason: the file is the harness's writing, not the item's overreach.
- It is before the commit, so the document rides the contributing item's own
  commit and one item is still one commit (SPEC.md §9).
- **A retry does not duplicate anything.** The fragment is one file at one
  path; a retry overwrites it; the document is rendered whole from the files.
  That is the property the appending writer did not have, and it is the same
  property `audit.record_devlog` gets from ``UNIQUE (run_id, item_id)``.
- **At run end there is no final pass**, and there deliberately is not one. The
  document is whatever the last contributor's landing rendered, which already
  includes every fragment that had landed by then; a later contributor that
  blocks or fails adds nothing and removes nothing. A run whose contributors
  all failed writes no document at all rather than an empty one, so a stamped
  document left by a previous run is not replaced by a blank.

**An item that writes the shared document directly** is refused, twice, and
neither refusal is the old one. At freeze, a checklist that declares a document
assembled and also names it in any item's ``scope`` is refused whole
(`plan.validate_freeze_judgements`), because that is the fixrun's checklist
exactly: twelve items, every one declaring ``DIVERGENCES.md``. At the landing,
an item whose staged footprint contains an assembled document is an ordinary
recorded failure naming the fragment path it should have written instead. Both
are better than what happens without them, which is that the render silently
overwrites the item's bytes on its way past. Not at the tool seam: SPEC.md §16
gives the delegate its own tool loop, so `step_tools`' refusal covers one
executor of two, and a rule that holds on one path is worse than one that holds
on both.

**A human's copy is never overwritten.** The document carries the SCHEMA.md §2
provenance stamp, and an existing file the stamp parser does not accept is
human-authored and read-only: the render raises
`interpret.RefusingHumanOverwrite` and the item takes a recorded failure. D7 is
the incident that rule exists for. The record survives regardless, because for
this document the record *is* the fragments, which are the item's own committed
files and not a rendering of anything.

The render holds an ``fcntl.flock`` on the document and reads the fragments
inside the locked section, which is `audit.write_devlog`'s discipline and is
here for `audit.write_devlog`'s reason. The landing barrier serialises build
items; it does not serialise a batch of parallel **inquiry** items, which land
without one, and two of this project's four measured shared-ledger runs are
inquiry-shaped (``COVERAGE.md``, ``RULED_OUT.md``). Whole-file regeneration is
idempotent and not atomic, so two unlocked renders can leave a file neither of
them produced; reading the fragments under the lock makes concurrent renders
converge on every fragment present rather than on whichever writer finished
last.
"""

from __future__ import annotations

import fcntl
import os
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

from plimsoll import isolation
from plimsoll.audit import _read_all, _write_all
from plimsoll.interpret import RefusingHumanOverwrite, render_stamp
from plimsoll.survey import parse_stamp

# Documents the harness already writes whole, from a record of its own, and
# which a checklist therefore may not claim. The four in
# `isolation.HARNESS_DOCUMENTS` are the run's operator artifacts (SPEC.md §7);
# the two named here are the preamble's, and they matter more rather than less,
# because both carry the §2 stamp and the read-only refusal below would
# therefore not stop a render replacing them. Two whole-file writers on one
# path, each rendering from a different record, is decided by which ran second.
# ``SPEC.md`` and ``checklist.yaml`` are spelled rather than imported: `plan`
# imports this module, so importing `plan.CHECKLIST_FILENAME` back would be a
# cycle, and `interpret` spells ``SPEC.md`` at its two use sites too.
RESERVED_DOCUMENTS = isolation.HARNESS_DOCUMENTS | {"SPEC.md", "checklist.yaml"}


class UnusableDocument(ValueError):
    """A declared document name the harness will not write to.

    Raised by `normalise_document` and caught by `plan` at parse time, so a
    bad name is a refused checklist rather than a path escape at the first
    landing.
    """


def normalise_document(raw: object, *, where: str = "assembles") -> str:
    """Validate one declared document name; return it repo-relative POSIX.

    Refused: anything absolute, anything with a ``..`` segment, a Windows
    separator, a name inside ``parts/`` (that is where the fragments go, and a
    document assembled into its own fragment directory would consume itself),
    and the four documents the harness renders from its own tables.

    Deliberately allowed: a subdirectory (``docs/COVERAGE.md``), because a
    project that keeps its documents in one is not doing anything unusual.
    """
    if not isinstance(raw, str) or not raw.strip():
        raise UnusableDocument(f"{where}: a document must be a non-empty string")
    name = raw.strip().replace("\\", "/")
    if name.startswith("/") or ":" in name:
        raise UnusableDocument(
            f"{where}: {raw!r} is not a path relative to the run root"
        )
    parts = [segment for segment in name.split("/") if segment not in ("", ".")]
    if ".." in parts:
        raise UnusableDocument(f"{where}: {raw!r} leaves the run root")
    if not parts:
        raise UnusableDocument(f"{where}: {raw!r} names no file")
    if parts[0] == isolation.PARTS_DIRNAME:
        raise UnusableDocument(
            f"{where}: {raw!r} is inside {isolation.PARTS_DIRNAME}/, which is"
            " where this document's own fragments live"
        )
    joined = "/".join(parts)
    if joined in RESERVED_DOCUMENTS:
        raise UnusableDocument(
            f"{where}: {joined} is rendered by the harness from its own table"
            " and cannot also be assembled from parts"
        )
    return joined


def fragment_relpath(item_id: str, document: str) -> str:
    """Where the item writes its contribution, repo-relative POSIX."""
    return f"{isolation.PARTS_DIRNAME}/{item_id}/{document}"


def fragment_path(root: str | Path, item_id: str, document: str) -> Path:
    return Path(root) / fragment_relpath(item_id, document)


def fragment_scope_pattern(item_id: str) -> str:
    """The `scope.in_scope` directory grant covering this item's fragments.

    Added to a contributing item's declared scope mechanically, at parse time,
    because the item id is derived from the run and the ordinal and PLAN has
    never seen it. Without it every contributor's own fragment reads as a
    footprint outside its declared scope: `scope.exceeded` on every item of the
    batch, which `isolation` names as the way to teach an operator to ignore
    the one event that means something, and `loop._verify_artifacts` deleting
    the fragment if a verify happened to be what created it.

    Added only to an item that declared a scope. Adding one to an unscoped item
    would give it a scope it never claimed, and `isolation._eligible` reads
    exactly that fact to decide whether a parallel build item may run at all.
    """
    return f"{isolation.PARTS_DIRNAME}/{item_id}/"


def documents_for(conn: sqlite3.Connection, item_id: str) -> tuple[str, ...]:
    """The documents this item declared it contributes to, in authored order."""
    return tuple(
        document
        for (document,) in conn.execute(
            "SELECT document FROM item_assembly WHERE item_id = ? ORDER BY rowid",
            (item_id,),
        )
    )


def run_documents(conn: sqlite3.Connection, run_id: str) -> tuple[str, ...]:
    """Every document any item of this run declared assembled, sorted.

    Run-wide rather than per item, because the question it answers is "may
    anybody write this path by hand", and an item that declared no contribution
    at all is exactly as unable to as one that did.
    """
    return tuple(
        document
        for (document,) in conn.execute(
            "SELECT DISTINCT a.document FROM item_assembly a JOIN item i"
            " ON i.id = a.item_id WHERE i.run_id = ? ORDER BY a.document",
            (run_id,),
        )
    )


def contributors(
    conn: sqlite3.Connection, run_id: str, document: str
) -> tuple[str, ...]:
    """The items declaring ``document``, in checklist ordinal order.

    Ordinal, from the frozen checklist, and not completion order or directory
    order: the assembled document has to read the same however the workers
    were scheduled, or a parallel run and a serial one produce different files
    from the same checklist.
    """
    return tuple(
        item_id
        for (item_id,) in conn.execute(
            "SELECT i.id FROM item_assembly a JOIN item i ON i.id = a.item_id"
            " WHERE i.run_id = ? AND a.document = ? ORDER BY i.ordinal",
            (run_id, document),
        )
    )


def direct_writes(
    conn: sqlite3.Connection, run_id: str, paths: tuple[str, ...]
) -> tuple[str, ...]:
    """Of ``paths``, the ones this run assembles and no item may write itself.

    The landing-time half of the two refusals. Reading the item's staged
    footprint rather than watching the tool call catches the delegate path too,
    which owns its own tool loop and writes files the harness never sees until
    they are on disk (SPEC.md §16).
    """
    assembled = set(run_documents(conn, run_id))
    if not assembled:
        return ()
    return tuple(path for path in paths if path in assembled)


def trespass_message(item_id: str, documents: tuple[str, ...]) -> str:
    """What the refused item is told, in terms its retry can act on."""
    told = "; ".join(
        f"{document} -> {fragment_relpath(item_id, document)}"
        for document in documents
    )
    return (
        f"assembled document written directly: this run's checklist declares"
        f" {', '.join(documents)} assembled from one fragment per item, so the"
        " harness renders the whole file at the landing and an item's own copy"
        " of it would be overwritten without a word. Write only this item's"
        f" fragment instead ({told})."
    )


def render_body(
    root: str | Path, item_ids: tuple[str, ...], document: str
) -> str | None:
    """Concatenate the contributors' fragments, or ``None`` if there are none.

    ``None`` is not the empty string. A document with no fragment yet is a
    document nobody has contributed to, and writing an empty one over whatever
    is at the run root would delete a previous run's copy to say nothing.
    """
    pieces: list[str] = []
    for item_id in item_ids:
        path = fragment_path(root, item_id, document)
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            # Absent is the ordinary case (the item has not landed, or never
            # will). Unreadable is not, and is treated the same way for the
            # same reason: this render must not be the thing that fails an
            # item that did its work.
            continue
        if not text.strip():
            # Present and blank is not a contribution. An item that wrote an
            # empty fragment leaves no gap either.
            continue
        pieces.append(text if text.endswith("\n") else text + "\n")
    if not pieces:
        return None
    return "".join(pieces)


def _stamp_time(now: int) -> str:
    """The §2 stamp's ``generated_at``, from the run's ``now``, never clocked."""
    return datetime.fromtimestamp(now, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _refuse_human(path: Path) -> RefusingHumanOverwrite:
    return RefusingHumanOverwrite(
        f"{path} exists without a valid provenance stamp: human-authored,"
        " read-only. This run's checklist declares it assembled from"
        f" {isolation.PARTS_DIRNAME}/<item>/, and the fragments are recorded"
        " and committed either way; what is refused is the rendering."
    )


def write_document(
    conn: sqlite3.Connection,
    root: str | Path,
    run_id: str,
    document: str,
    *,
    generated_at: str,
) -> Path | None:
    """Render one assembled document whole; ``None`` when nothing to render.

    The lock and the read order are `audit.write_devlog`'s, and the argument
    is the one made there: whole-file regeneration is idempotent but not
    atomic, so the fragments are read *inside* the locked section and every
    render therefore sees every fragment that landed before it acquired the
    lock. Raises `RefusingHumanOverwrite` for an unstamped file, checked once
    before the file is opened for writing at all and again through the
    descriptor the lock is held on.
    """
    root = Path(root)
    order = contributors(conn, run_id, document)
    path = root / document
    if (existing := path.read_text(encoding="utf-8") if path.exists() else "").strip():
        if parse_stamp(existing) is None:
            raise _refuse_human(path)
    elif render_body(root, order, document) is None:
        # Nothing to write and nothing already written: do not create the file
        # at all. Checked before the open below, which would create it.
        return None
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o644)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        existing = _read_all(fd)
        if existing.strip() and parse_stamp(existing) is None:
            # Created between the check above and the lock, by a hand rather
            # than by a harness.
            raise _refuse_human(path)
        body = render_body(root, order, document)
        if body is None:
            return None
        text = render_stamp(run_id, generated_at, regenerable=True) + "\n" + body
        os.ftruncate(fd, 0)
        os.lseek(fd, 0, os.SEEK_SET)
        _write_all(fd, text)
    finally:
        # Closing releases the flock; there is no unlock path an exception can
        # skip.
        os.close(fd)
    return path


def assemble_for_item(
    conn: sqlite3.Connection,
    root: str | Path,
    item_id: str,
    *,
    run_id: str,
    now: int,
) -> tuple[str, ...]:
    """Render every document this item contributes to; return what was written.

    The loop's one call. An item that declares nothing does nothing and costs
    one indexed query, which is what keeps a checklist that never heard of this
    feature byte-identical to the run it produced before it existed.
    """
    written: list[str] = []
    for document in documents_for(conn, item_id):
        if write_document(
            conn, root, run_id, document, generated_at=_stamp_time(now)
        ) is not None:
            written.append(document)
    return tuple(written)
