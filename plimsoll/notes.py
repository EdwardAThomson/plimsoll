"""The agent's progress note: where it lives, and how it outlives a step.

Added 2026-12-06. In run ``r_21c46b3f3730`` an operator watching a step that
had been running for most of an hour had no way to tell whether it was getting
anywhere, and after it was killed had no way to tell what it had finished
except by reading its diff. The step prompt now asks the agent to keep a short
note as it works (`payload.StepPayload._progress_note_block`), and this module
is the harness's half: where that file is, what happens to it when the step
ends, and who gets to read it.

**A note is evidence of nothing.** Nothing here moves an item's state, nothing
that moves state reads this module, and that is the rule the rest of the
project already keeps: nothing a model says moves an item's state. A note that
says "done" beside a failing verify is a failed item with an optimistic note.
The readers are an operator (`progress`), and the next attempt of the same
item, which is told the same thing in its own prompt.

**Where, and why there.** ``<the step's working directory>/.plimsoll/notes/
<item_id>.md``. Three properties decide it:

- *It cannot reach a commit or a check.* Every ``.plimsoll/`` ignores itself
  (`db.ensure_state_dir` writes a ``.gitignore`` of ``*``, and
  `isolation.ensure_ignored_state_dir` gives each item's worktree its own), so
  the file is outside `repo.content_tree`, which is the landing patch;
  outside `receipts.worktree_sha`, which is the receipt and
  `loop._unaccounted_writes`; and outside the staged name list, which is the
  commit and `scope`'s diff. `tests/test_progress_notes.py` holds each of
  those to it.
- *The agent can name it without being told an absolute path.* It is relative
  to the directory the step runs in, whichever of the two that is: an item's
  worktree, or the run root for an item confined to a part directory.
- *Two items cannot collide on it*, including two that share the run root,
  because the item id is in the name.

**Surviving the step.** An item's worktree lasts one attempt
(`repo.open_work_tree`), so a note left there would die with the attempt that
wrote it, and the attempt most worth reading a note from is the one that was
stopped. `harvest` copies it to ``<run root>/.plimsoll/notes/archive/
<item_id>/<attempt_id>.md`` when the work phase ends, however it ends, and
`rescue` does the same for a worktree a killed harness left behind. One file
per attempt, never appended across attempts, so a retry's note cannot be
mistaken for the continuation of the one before it.

Every function here swallows ``OSError``. A note is a convenience for two
readers, and a file that could not be copied must never be why an item failed.
"""

from __future__ import annotations

import shutil
from dataclasses import dataclass
from pathlib import Path

from plimsoll import db, isolation

__all__ = [
    "NOTE_PAYLOAD_CHARS",
    "Note",
    "harvest",
    "latest",
    "live_path",
    "live_relpath",
    "prepare",
    "prior",
    "rescue",
    "tail",
]

NOTES_DIRNAME = "notes"
ARCHIVE_DIRNAME = "archive"

# How much of the previous attempt's note the next attempt's prompt carries.
# The same budget, for the same reason, as `payload.RETRY_OUTPUT_CHARS`: this
# is pinned context, re-billed on every step of the retry, and the end of a
# running note is where "what I was doing when I was stopped" is.
NOTE_PAYLOAD_CHARS = 2000


@dataclass(frozen=True)
class Note:
    """One note file as a reader found it."""

    text: str
    mtime: float
    path: Path
    # True for the file an agent may still be appending to, False for an
    # archived copy of an attempt that has ended.
    live: bool


def live_path(tree: str | Path, item_id: str) -> Path:
    """The note for ``item_id`` inside the tree its step is working in."""
    return db.state_dir(tree) / NOTES_DIRNAME / f"{item_id}.md"


def live_relpath(tree: str | Path, item_id: str) -> str:
    """The note's path as the step prompt gives it: relative to ``tree``, POSIX.

    Derived from `live_path` and never spelled out, so a run root that still
    carries the legacy state directory (`db.state_dir`) is told the path the
    harness will actually read.
    """
    return live_path(tree, item_id).relative_to(Path(tree)).as_posix()


def _archive_dir(root: str | Path, item_id: str) -> Path:
    return db.state_dir(root) / NOTES_DIRNAME / ARCHIVE_DIRNAME / item_id


def prepare(tree: str | Path, item_id: str) -> None:
    """Make the note's directory, so an agent's first ``>>`` has somewhere to go.

    Through `db.ensure_state_dir`, so the self-ignoring ``.gitignore`` is
    there before any note is: a ``.plimsoll/`` made by a bare ``mkdir -p``
    would be ordinary content, and the note would land in the item's diff.
    """
    try:
        db.ensure_state_dir(db.state_dir(tree))
        live_path(tree, item_id).parent.mkdir(parents=True, exist_ok=True)
    except OSError:
        return


def _read(path: Path, *, live: bool) -> Note | None:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
        mtime = path.stat().st_mtime
    except OSError:
        return None
    if not text.strip():
        return None
    return Note(text=text, mtime=mtime, path=path, live=live)


def harvest(
    root: str | Path, tree: str | Path, item_id: str, attempt_id: str
) -> Path | None:
    """Archive the note this attempt wrote; return where, or None if none.

    Called when the work phase ends, by any road, before the worktree is given
    back. The live file is removed afterwards so that an item whose "worktree"
    is the run root itself starts its next attempt with an empty note and not
    with the last attempt's, which it is handed separately and labelled
    (`prior`).
    """
    source = live_path(tree, item_id)
    note = _read(source, live=True)
    if note is None:
        return None
    target = _archive_dir(root, item_id) / f"{attempt_id}.md"
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
        source.unlink()
    except OSError:
        return None
    return target


def reopen(
    root: str | Path, tree: str | Path, item_id: str, attempt_id: str
) -> None:
    """Put this attempt's archived note back where its step can append to it.

    `harvest` runs when the work phase ends and removes the live file. A
    repair step (`plimsoll/repair.py`) is the same attempt working again in
    the same tree, so it continues the same note: without this it would start
    an empty one, and the harvest that follows it would overwrite the account
    of an hour's work with the account of a five-minute fix. A live file that
    is already there is left alone, and so is an attempt that kept no note.
    """
    source = _archive_dir(root, item_id) / f"{attempt_id}.md"
    target = live_path(tree, item_id)
    if target.exists() or not source.exists():
        return
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
    except OSError:
        return


def of_attempt(root: str | Path, item_id: str, attempt_id: str) -> str:
    """One attempt's archived note, cut to what a prompt should carry.

    ``""`` when that attempt left none. `prior` is the newest archived note
    whichever attempt wrote it; this is the named attempt's, for the repair
    step, which is handed the note of the attempt it belongs to.
    """
    note = _read(_archive_dir(root, item_id) / f"{attempt_id}.md", live=False)
    return tail(note.text, NOTE_PAYLOAD_CHARS) if note is not None else ""


def rescue(root: str | Path, item_id: str) -> Path | None:
    """Archive a note stranded in a worktree no attempt is using any more.

    `harvest` runs in a ``finally``, which a SIGKILLed harness does not reach.
    The worktree then survives on disk until `repo.open_work_tree` clears it
    for the item's next attempt, and this is called just before that, so the
    note of the attempt that was interrupted hardest is not the one note that
    is lost. Filed under ``rescued`` because the attempt that wrote it is not
    knowable from here.
    """
    return harvest(root, isolation.work_tree_dir(root, item_id), item_id, "rescued")


def _archived(root: str | Path, item_id: str) -> list[Note]:
    try:
        paths = list(_archive_dir(root, item_id).glob("*.md"))
    except OSError:
        return []
    notes = [note for path in paths if (note := _read(path, live=False))]
    return sorted(notes, key=lambda note: note.mtime)


def latest(root: str | Path, item_id: str) -> Note | None:
    """The newest note for this item, live or archived, for `progress`.

    The live file is looked for in both places a step can be working: the
    item's worktree, and the run root for an item confined to a part
    directory. A reader that is not the loop reads the same files the agent
    writes, with no database and no lock, which is what makes this usable
    while a step is in flight.
    """
    candidates = [
        _read(live_path(isolation.work_tree_dir(root, item_id), item_id), live=True),
        _read(live_path(root, item_id), live=True),
        *_archived(root, item_id),
    ]
    found = [note for note in candidates if note is not None]
    return max(found, key=lambda note: note.mtime) if found else None


def prior(root: str | Path, item_id: str) -> str:
    """The last ended attempt's note, cut to what a prompt should carry.

    ``""`` when no earlier attempt of this item left one. Archived notes only:
    a live file belongs to the attempt that is about to read this.
    """
    archived = _archived(root, item_id)
    return tail(archived[-1].text, NOTE_PAYLOAD_CHARS) if archived else ""


def tail(text: str, limit: int) -> str:
    """The end of a note, on a line boundary, saying so when it was cut."""
    text = text.strip("\n")
    if len(text) <= limit:
        return text
    cut = text[-limit:]
    newline = cut.find("\n")
    if 0 <= newline < len(cut) - 1:
        cut = cut[newline + 1 :]
    return f"[earlier lines of the note are not shown]\n{cut}"
