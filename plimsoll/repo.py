"""The git the harness does itself: reset, stage, commit — never the agent's.

Split out of ``loop.py`` (SPEC.md §11, DIVERGENCES.md D15). SPEC.md §9 and
core-plan #13 make the item commit mechanical: the subject cites the item id,
the identity is the harness's, and no model chooses any of it. Everything that
shells out to git on the item's behalf is here, so the three whole-tree
operations a parallel run has to be careful about (the retry reset, the staging
stat, the commit) are visible together rather than one screen apart.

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
    """
    root = Path(root)
    message = f"{item_id}: {statement}"
    if body:
        message += f"\n\n{body}"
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
