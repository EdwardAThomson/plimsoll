"""The git the harness does itself: reset, stage, commit — never the agent's.

Split out of ``loop.py`` (SPEC.md §11, DIVERGENCES.md D15). SPEC.md §9 and
core-plan #13 make the item commit mechanical: the subject cites the item id,
the identity is the harness's, and no model chooses any of it. Everything that
shells out to git on the item's behalf is here, so the three whole-tree
operations a parallel run has to be careful about (the retry reset, the staging
stat, the commit) are visible together rather than one screen apart.

The subject is derived rather than pasted (``commit_subject``). It used to be
the item statement entire, which for a planner-written statement is five
hundred characters on line 1: mechanical and traceable, and unreadable in
``git log --oneline``. The derivation is what DESIGN-DEBT.md's axis is about
and it is untouched; the formatting is what was wrong.

``_orientation`` is here for the same reason, small as it is: it is a ``git
ls-files``, and PREPARE's carry is the only thing it is for.
"""

from __future__ import annotations

import os
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

from plimsoll import isolation, safety

# SPEC.md §9: agent commits are made as ``plimsoll <noreply>`` and never
# signed — a signature would misattribute agent output to the keyholder. The
# env overrides beat any repo/global user.* config; --no-gpg-sign beats any
# commit.gpgsign=true the operator has set. Hooks are disabled outright:
# ``.git/hooks`` is agent-writable, so a hook would be agent code running in
# the harness environment — outside the safety envelope — and a broken one
# would crash the mechanical commit besides.
HARNESS_AUTHOR_NAME = "plimsoll"
HARNESS_AUTHOR_EMAIL = "noreply"
_COMMIT_ENV = {
    "GIT_AUTHOR_NAME": HARNESS_AUTHOR_NAME,
    "GIT_AUTHOR_EMAIL": HARNESS_AUTHOR_EMAIL,
    "GIT_COMMITTER_NAME": HARNESS_AUTHOR_NAME,
    "GIT_COMMITTER_EMAIL": HARNESS_AUTHOR_EMAIL,
}


def _git(root: Path, *args: str, env: dict[str, str] | None = None) -> str:
    proc = subprocess.run(
        ["git", "-C", str(root), "-c", "core.hooksPath=/dev/null", *args],
        capture_output=True,
        text=True,
        check=True,
        env=safety.agent_env({**os.environ, **(env or {})}),
    )
    return proc.stdout


def reset_worktree(root: Path) -> None:
    """Discard a prior attempt's half-work before retrying (SPEC.md §3).

    "The worktree is reset to the last item commit before it is retried, since
    a half-finished item's tree is not a state the loop reasoned about" — that
    covers every retry, reclaimed or plainly failed: a failed attempt's debris
    could even make the retry's verify pass spuriously.

    The one exception (§4, 1b-8): a transport-exhausted abandon. There the
    tree IS a state the loop reasoned about — the model's own written work,
    interrupted by weather — and ``run_item`` skips this reset to resume it.
    """
    root = Path(root)
    _git(root, "reset", "--hard")
    _git(root, "clean", "-fd")


@dataclass(frozen=True)
class CommitInfo:
    sha: str
    files: int
    insertions: int
    deletions: int


def _numstat_totals(numstat: str) -> tuple[int, int, int]:
    files = insertions = deletions = 0
    for line in numstat.splitlines():
        parts = line.split("\t")
        if len(parts) != 3:
            continue
        files += 1
        added, deleted = parts[0], parts[1]
        insertions += int(added) if added.isdigit() else 0  # '-' for binary
        deletions += int(deleted) if deleted.isdigit() else 0
    return files, insertions, deletions


def _diff_vs_head(root: Path, scope: str | None) -> tuple[str, tuple[str, ...]]:
    """``(numstat, names)`` for ``scope`` against HEAD, in a throwaway index.

    A throwaway index (GIT_INDEX_FILE), seeded from HEAD, exactly as
    `receipts.worktree_sha` does. Staging into the *real* index was the
    subtler half of the parallel-commit bug: `git commit` commits the whole
    index, so between the stat and `commit_item` a sibling could commit our
    staged files, and the item's own commit then came out empty. Nothing
    shared is touched, so this needs no lock and cannot lose a race, which is
    also what lets `out_of_part_changes` run a whole-tree `add` beside a
    sibling's scoped one.
    """
    root = Path(root)
    with tempfile.TemporaryDirectory(prefix="pl-stat-") as tmp:
        env = dict(os.environ, GIT_INDEX_FILE=str(Path(tmp) / "index"))
        # Seed from HEAD so the diff is against the last commit rather than
        # against nothing. A repo with no commits yet (the first item of a
        # fresh run) has no HEAD to read, and an empty index is then already
        # the right starting point.
        if subprocess.run(
            ["git", "-C", str(root), "rev-parse", "--verify", "-q", "HEAD"],
            capture_output=True,
            env=safety.agent_env(dict(os.environ)),
        ).returncode == 0:
            _git(root, "read-tree", "HEAD", env=env)
        _git(root, "add", "-A" if scope is None else scope, env=env)
        numstat = _git(root, "diff", "--cached", "--numstat", env=env)
        # The name-list comes from the same private index: the scope diff
        # (1b-4) used to read it off the real one, which is now empty here.
        # -z: raw NUL-separated names, so core.quotepath never octal-escapes a
        # non-ASCII path into a spurious out-of-scope match.
        paths = tuple(
            path
            for path in _git(
                root, "diff", "--cached", "--name-only", "-z", env=env
            ).split("\0")
            if path
        )
    return numstat, paths


def stage_all(
    root: Path, scope: str | None = None
) -> tuple[int, int, int, tuple[str, ...]]:
    """Stage, and return the staged (files, insertions, deletions).

    This runs before COMMIT so the step can be told what it is committing, and
    it stages into the *real* index — which makes it the second whole-tree
    operation, easy to miss because it only reads a diff stat.

    Scoped and locked for the same reason `commit_item` is. `git commit`
    commits the whole index, so a sibling's `git add -A` here lands its files
    in the next item's commit. Caught by
    `tests/test_parallel_items.py::test_each_item_committed_only_its_own_work`,
    which found one item's commit carrying another's file while `commit_item`
    alone was scoped.
    """
    numstat, paths = _diff_vs_head(Path(root), scope)
    files, insertions, deletions = _numstat_totals(numstat)
    return files, insertions, deletions, paths


def footprint(root: Path) -> tuple[str, ...]:
    """Every path that differs from HEAD right now, repo-relative POSIX.

    The same name-list `stage_all` reports, read at a moment of the caller's
    choosing rather than at commit time. `run_item` takes one before it runs
    the item's verify commands and one after, and the difference is the set of
    files the *harness* created by running them.
    """
    return _diff_vs_head(Path(root), None)[1]


def discard(root: Path, paths: tuple[str, ...]) -> tuple[str, ...]:
    """Delete untracked ``paths`` from the worktree; return what actually went.

    Narrow on purpose. Only files, only untracked ones, and only the paths the
    caller hands over: a tracked path is never touched, so a verify that
    *modified* something the item owns cannot be undone from here, and a
    deletion the verify performed is left as the item's business.

    Empty directories are left standing. They are invisible to git, so they
    reach no commit and no scope diff, and `reset_worktree`'s ``git clean
    -fd`` takes them on the next retry. Removing them here would be a second
    kind of write for no gain.
    """
    root = Path(root)
    if not paths:
        return ()
    tracked = {
        p
        for p in _git(root, "ls-files", "-z", "--", *paths).split("\0")
        if p
    }
    gone = []
    for path in paths:
        if path in tracked:
            continue
        target = root / path
        try:
            if target.is_file() or target.is_symlink():
                target.unlink()
                gone.append(path)
        except OSError:
            # Reported by omission from the return value. A file the harness
            # cannot remove is a file it will commit, which is the pre-fix
            # behaviour and not worth failing an earned tick over.
            continue
    return tuple(gone)


def out_of_part_changes(root: Path) -> tuple[str, ...]:
    """What a parallel item wrote that its own scoped commit will not take.

    The mirror image of `stage_all`'s scope, and the blind spot it created:
    scoping the stage to ``parts/<item_id>`` means a write anywhere else never
    reaches the staged name-list, so it is not committed, not reported by the
    1b-4 scope diff (which reads that list), and deleted by the next
    `reset_worktree`. Work that was done, paid for and destroyed, with no
    event, file or line of report that it had existed.

    Read from the whole tree rather than from what the item is known to have
    written, because on the delegate path (SPEC.md §16) that is unknowable:
    ``claude -p`` owns its tool loop and the harness never sees a write until
    it is on disk. `isolation.part_escapes` then drops what belongs to some
    item (anything under ``parts/``) and what the harness itself wrote
    (``isolation.HARNESS_DOCUMENTS``), leaving the paths no commit will claim.
    """
    _, paths = _diff_vs_head(Path(root), None)
    return isolation.part_escapes(paths)


# Git hard-wraps a subject for display at 72 columns and asks for roughly
# fifty. Fifty is not reachable here and should not be chased: a 14-character
# item id plus ": " leads every subject, and the id is the whole of what makes
# the subject traceable back to the checklist, so it is the last thing to give
# up. 72 is the line that actually breaks tools, and it leaves 56 characters of
# statement, which is a legible summary rather than a stub.
SUBJECT_COLS = 72

# Below this, a clause boundary is not a summary. "First: write the module"
# would cut to five characters, which says less than a word-boundary clip of
# the same statement while looking deliberate. Sixteen, not more: "Add the
# .gitignore" is eighteen and is a better subject than any clip of the
# sentence that follows it, so the floor has to sit under the shortest
# statement anybody would actually write.
MIN_CLAUSE_CHARS = 16

# Sentence and clause ends, in the order they are searched. A comma is
# deliberately not here: it is the one punctuation mark that appears mid-noun-
# phrase as often as between clauses, and the statement that motivated this
# ("...load(path=None) -> list of task dicts (path defaults to env TODO_DB,...")
# has its first comma 150 characters in, past every budget this could set.
_CLAUSE_ENDS = (". ", "; ", ": ")


def commit_subject(item_id: str, statement: str) -> tuple[str, bool]:
    """``(subject, clipped)`` — a subject that is a subject (SPEC.md §9).

    The derivation is unchanged in what matters and DESIGN-DEBT.md's axis
    stands: both halves are still fixed data the harness already holds, no
    model output reaches this line, and the item id still leads it, so a log
    read months later is a checklist index. What changes is only the
    formatting. Item 1 of run r_bf597934b31e committed a 500-character subject
    — the entire item statement, unwrapped, on line 1 — which defeats
    ``git log --oneline`` and every tool that assumes a subject is short. The
    statement is not lost: `commit_item` puts it in the body verbatim, where it
    is exactly as greppable and breaks nothing.

    Three cuts, in order:

    1. The whole statement, when it fits. Most do, and a subject that carries
       the statement whole is the best of these outcomes.
    2. Its first clause, when there is one inside the budget and it is long
       enough to say something (`MIN_CLAUSE_CHARS`).
    3. Otherwise a word-boundary clip. This is the "no natural first clause"
       case and it is the common one for a planner-written statement, which is
       typically a single 500-character sentence with no full stop until the
       end. A clip is not a summary and nothing here can write one: the
       alternative would be model-authored, which is precisely the property
       this function exists to refuse.

    A clipped subject always ends in ``…``, because the reader of
    ``git log --oneline`` cannot otherwise tell a short statement from a long
    one, and a prefix that reads as whole is the same class of lie as a
    truncated log that reads as complete. The flag is returned so the caller
    knows whether the body still owes the reader the rest.

    The degenerate case is a statement whose first word is itself longer than
    the budget. Then the cut is mid-word, because the only alternative is a
    subject consisting of an item id and an ellipsis, which is strictly less
    than the mid-word cut tells you.
    """
    statement = " ".join(statement.split())
    budget = SUBJECT_COLS - len(item_id) - 2
    if budget < 1:
        # An item id long enough to fill the line on its own. Nothing to
        # summarise into what is left, and the id is the part that matters.
        return f"{item_id}:", bool(statement)
    if len(statement) <= budget:
        return f"{item_id}: {statement}", False

    head = statement[: budget - 1]  # one column reserved for the ellipsis
    cut = ""
    for end in _CLAUSE_ENDS:
        found = head.find(end)
        if found >= MIN_CLAUSE_CHARS and (not cut or found < len(cut)):
            cut = head[:found]
    if not cut:
        word = head.rsplit(" ", 1)[0] if " " in head else head
        cut = word.rstrip(" ,;:.-")
    return f"{item_id}: {cut}…", True


def commit_item(
    root: Path,
    item_id: str,
    statement: str,
    *,
    body: str = "",
    scope: str | None = None,
) -> CommitInfo:
    """The mechanical commit: subject cites the item id, never model-chosen.

    ``--allow-empty`` keeps the one-item-one-commit invariant even when a
    verify passed without a diff — resume-from-last-commit (PLAN.md §5 item 7)
    needs the commit to exist. Author and committer are pinned to the harness
    identity and signing is forced off, regardless of operator git config.

    The message is a subject (`commit_subject`), then the item statement in
    full when the subject could not carry it, then COMMIT's note. The
    statement goes in verbatim, on its own line and unwrapped: wrapping it to
    72 would be prettier and would break ``git log --grep`` on any phrase that
    happened to straddle a fold, and being findable by its exact text is the
    whole reason it is here rather than only in the database.
    """
    root = Path(root)
    subject, clipped = commit_subject(item_id, statement)
    sections = []
    if clipped:
        sections.append(f"Item statement, in full:\n{' '.join(statement.split())}")
    if body:
        sections.append(body)
    message = subject + ("\n\n" + "\n\n".join(sections) if sections else "")
    # `scope` stages one directory instead of the whole tree, so a parallel
    # item cannot sweep a sibling's half-finished work into its own commit.
    # The lock is held across add+commit+rev-parse: git's index is one file
    # with its own lock, and HEAD read after another thread committed would
    # attribute that thread's sha to this item.
    with isolation.COMMIT_LOCK:
        _git(root, "add", "-A" if scope is None else scope)
        _git(
            root, "commit", "--allow-empty", "--no-gpg-sign", "-m", message,
            env=_COMMIT_ENV,
        )
        sha = _git(root, "rev-parse", "HEAD").strip()
        numstat = _git(
            root, "diff-tree", "--no-commit-id", "--numstat", "--root", "-r", "HEAD"
        )
    files, insertions, deletions = _numstat_totals(numstat)
    return CommitInfo(sha=sha, files=files, insertions=insertions, deletions=deletions)


def _orientation(root: Path) -> str:
    return "Tracked files in the worktree:\n" + _git(root, "ls-files")
