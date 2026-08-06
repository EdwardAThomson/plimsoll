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

**The work worktree and the hand-off** (PARALLEL-BUILD.md stage 1).
``open_work_tree``/``close_work_tree`` are the lifecycle of the per-item
checkout the work phase runs in, and ``transfer`` is the single operation that
moves an item's work out of it into the real tree. Everything git does on
either side of that hand-off is in this module, so the mechanic every later
stage depends on reads in one sitting.

**When somebody else commits here** (ROADMAP.md #2, 2026-08-04).
``commits_after`` and ``rewind_head`` are the two operations
`loop._foreign_commit` needs and neither belongs there: one describes what
appeared in the run root's history during an item's landing and the other puts
the branch back on the commit the harness left it on. They are here for the
reason the first line of this docstring gives, which is that git the harness
does itself lives in one place, and the refusal that uses them is a decision
about an item, which does not.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

from plimsoll import isolation, safety

# SPEC.md §9: agent commits are made as ``plimsoll <noreply@octonion.io>`` and
# never signed — a signature would misattribute agent output to the keyholder. The
# env overrides beat any repo/global user.* config; --no-gpg-sign beats any
# commit.gpgsign=true the operator has set. Hooks are disabled outright:
# ``.git/hooks`` is agent-writable, so a hook would be agent code running in
# the harness environment — outside the safety envelope — and a broken one
# would crash the mechanical commit besides.
HARNESS_AUTHOR_NAME = "plimsoll"
# A routable-looking domain the operator owns, not a bare word. `noreply` was
# the original and is not a valid address: git accepts it, and everything
# downstream that expects an address (a forge's contributor view, a mailmap, an
# identity gate at the publication boundary) has to special-case it. The 34 commits already
# carrying `noreply` or the older `plimsoll@example.invalid` keep them, because
# re-authoring them would rewrite the history they are the record of.
HARNESS_AUTHOR_EMAIL = "noreply@octonion.io"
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


def _git_bytes(root: Path, *args: str, stdin: bytes | None = None) -> bytes:
    """``_git`` without the text decode, for patches.

    A patch is not text. ``git diff --binary`` renders a *binary* file as
    base85, which decodes fine, but a file git's own heuristic calls text can
    still hold bytes that are not UTF-8 (any latin-1 source file with no NUL),
    and ``text=True`` would raise ``UnicodeDecodeError`` on the one path whose
    whole job is to lose nothing. So the patch is produced and consumed as
    bytes end to end and is never decoded at all.
    """
    proc = subprocess.run(
        ["git", "-C", str(root), "-c", "core.hooksPath=/dev/null", *args],
        input=stdin,
        capture_output=True,
        check=True,
        env=safety.agent_env(dict(os.environ)),
    )
    return proc.stdout


class TransferConflict(RuntimeError):
    """``git apply`` refused an item's patch: the tree moved under its work.

    The failure PARALLEL-BUILD.md stage 2 makes reachable, and the reason it
    is a type rather than the ``CalledProcessError`` it was. At stage 1 exactly
    one item was ever in flight, so the base never moved and this could not
    happen; at stage 2 a sibling landing first is the normal case and §3's own
    measurement says how often two build items of one checklist collide (6 of
    55 pairs on the fixrun, in code, and 39 of 55 counting one shared ledger).
    An uncaught ``CalledProcessError`` from here propagates through
    `lifecycle._drive_batch` and kills the run, which is the one outcome a
    measured, expected, retryable event must not have.

    ``paths`` are the files ``git apply`` named, parsed out of its stderr, so
    the recorded failure says *which* files the tree moved under rather than
    only that it did. That text reaches the retry through
    `attempt._prior_attempt`, which is most of what stage 3 is for.
    """

    def __init__(self, message: str, *, paths: tuple[str, ...] = ()) -> None:
        super().__init__(message)
        self.paths = paths


# One line of ``git apply``'s stderr. ``.`` does not match a newline, so a
# capture inside a body can never run past the end of its own line, which is
# most of what was wrong with the parser this replaces: it used ``[^:]+`` for
# the path, ``[^:]`` *does* match a newline, and on git's binary refusal (no
# colon after the ``error: `` prefix) the capture swallowed the rest of the
# line, the newline, and the next line's ``error`` as well.
_ERROR_LINE = re.compile(r"^error: (?P<body>.*)$", re.MULTILINE)

# The shapes git writes, read off git rather than recalled. A scratch
# repository, a patch made the way `transfer` makes one (``git diff --binary
# --no-renames`` between two tree objects), applied into a tree diverged in
# each way an item's landing can meet it: text modify, add over a file that is
# already there, delete of a changed file, a path git cannot find, each of
# those again in binary, a mode change, a symlink over a file, a corrupt
# patch, and a path with a colon and a space in its name. What git 2.43.0
# said, one line per refusal it had:
#
#   error: patch failed: a.txt:1
#   error: a.txt: patch does not apply
#   error: new.txt: already exists in working directory
#   error: a.txt: No such file or directory
#   error: the patch applies to 't.pyc' (bedfd814...), which does not match
#     the current contents.
#   error: unable to write file 'thing' mode 100644: Directory not empty
#   error: No valid patches in input (allow with "--allow-empty")
#
# Cross-checked against the format strings in the shipped git binary, which
# names a dozen more the ``--index``/``--3way``/submodule paths can reach and
# this invocation cannot. They fall into the same three families below, and
# the last of them falls into none: it names no file at all, and neither does
# ``corrupt patch at line 3``.
#
# None of this is a stable interface. The strings are translated (git ships
# ``po/``), they have changed between versions, and the errno text in the
# fourth is the C library's. So the parser knows what it knows and says
# nothing about the rest; see `_conflicting_paths`.

# Family 1: git delimits the path with words of its own, so the path may hold
# colons and spaces and still come out whole. The trailing ``:%ld`` on the
# first is a line number, and ``.+`` being greedy is what makes a path that
# itself ends in ``:12`` parse.
_DELIMITED = (
    # ``patch failed: %s:%ld``
    re.compile(r"^patch failed: (?P<path>.+):\d+$"),
    # ``%s: patch does not apply`` and its neighbours; the index ones are
    # unreachable from `transfer` and cost one alternation each to know.
    re.compile(
        r"^(?P<path>.+): (?:patch does not apply"
        r"|already exists in working directory"
        r"|already exists in index"
        r"|does not match index"
        r"|does not exist in index"
        r"|wrong type)$"
    ),
)

# Family 2: a message written as a sentence puts its path in single quotes,
# and every quoted run in git's apply messages is a path. Exactly one run, so
# a path with a quote in its own name produces four quotes, fails to match,
# and is reported as unknown rather than as its first fragment.
_QUOTED = re.compile(r"^[^']*'(?P<path>[^']+)'[^']*$")

# Family 3: ``error_errno("%s", path)``, which prints the path, a colon, and
# whatever the C library called the errno. The message half cannot be
# enumerated, so the path half carries the whole burden of recognition: no
# whitespace and no quote in it. That is the line between a path and a
# sentence when nothing else distinguishes them, and it costs a real path
# that has a space in it, which is reported as unknown rather than guessed.
_ERRNO = re.compile(r"^(?P<path>[^\s'\"]+): \S")


def _path_named_by(body: str) -> str | None:
    """The path in one ``error: `` line of git's, or ``None`` if it names none.

    ``None`` is a real answer and the reason this is a function. An unknown
    shape reported as a path becomes a filename in `TransferConflict.paths`,
    in the ``landing.files`` on the failed edge, and in what
    `progress.conflicting_paths` prints under "conflicting paths"; run
    ``r_96187080b710`` put a whole English sentence with a newline in the
    middle of it through all three. Nothing is a better answer than that:
    the caller's message already says "no file named by git" when this finds
    none, and ``landing.detail`` carries git's own words for the reader who
    needs them.
    """
    for shape in (*_DELIMITED, _QUOTED, _ERRNO):
        match = shape.match(body)
        if match is not None:
            return match.group("path")
    return None


def _conflicting_paths(stderr: str) -> tuple[str, ...]:
    """The files ``git apply`` named, in the order it named them, deduplicated.

    Every ``error: `` line is read, not the first: git's binary refusal is two
    lines about one file and its second line is the one that names the file
    plainly, so a parser that gave up on the first threw away the only usable
    half. The dedup is what keeps that pair one entry.
    """
    seen: list[str] = []
    for match in _ERROR_LINE.finditer(stderr):
        name = _path_named_by(match.group("body").strip())
        if name and name not in seen:
            seen.append(name)
    return tuple(seen)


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


# --- the work worktree, and the hand-off out of it ---------------------------


def head_sha(root: Path) -> str | None:
    """``HEAD``'s commit, or ``None`` in a repository with no commits yet.

    The no-commit case is real and already handled elsewhere in this module
    (`_diff_vs_head`): it is the first item of a run against a freshly
    ``git init``-ed tree.
    """
    proc = subprocess.run(
        ["git", "-C", str(root), "rev-parse", "--verify", "-q", "HEAD"],
        capture_output=True,
        text=True,
        env=safety.agent_env(dict(os.environ)),
    )
    return proc.stdout.strip() or None if proc.returncode == 0 else None


@dataclass(frozen=True)
class Commit:
    """One commit, described well enough for an operator to go and find it."""

    sha: str
    author: str
    subject: str

    def __str__(self) -> str:
        return f"{self.sha[:12]} {self.subject!r} by {self.author}"


# ``%H`` sha, ``%an <%ae>`` author, ``%s`` subject, NUL-separated so a subject
# containing a newline cannot fake a second record.
_LOG_FORMAT = "%H%x00%an <%ae>%x00%s"


def commits_after(root: Path, since: str | None) -> tuple[Commit, ...]:
    """The commits reachable from ``HEAD`` and not from ``since``.

    ``since`` of ``None`` means the repository had no commits at all, so every
    commit HEAD now reaches is one of these; that is the first item of a run
    against a freshly ``git init``-ed tree, where a commit made by anything
    other than the harness is still a commit the harness did not make.

    Empty is a real answer and not only the no-change case: HEAD can move
    *backwards*, to an ancestor of ``since``, and then nothing is reachable
    here that was not reachable before. The caller compares the two shas and
    uses this for the description, never as the detector, so an empty tuple
    from a HEAD that moved is a commit set nobody can name rather than a
    movement nobody noticed.
    """
    root = Path(root)
    span = "HEAD" if since is None else f"{since}..HEAD"
    proc = subprocess.run(
        ["git", "-C", str(root), "log", f"--format={_LOG_FORMAT}", span],
        capture_output=True,
        text=True,
        env=safety.agent_env(dict(os.environ)),
    )
    if proc.returncode != 0:
        return ()
    found: list[Commit] = []
    for line in proc.stdout.splitlines():
        sha, _, rest = line.partition("\0")
        author, _, subject = rest.partition("\0")
        if sha:
            found.append(Commit(sha=sha, author=author, subject=subject))
    return tuple(found)


def head_still_reaches(root: Path, earlier: str | None) -> bool:
    """Is ``earlier`` still reachable from ``HEAD``? Asked, never inferred.

    The question that separates the two things a moved HEAD can mean, and the
    reason `loop._foreign_commit` treats them differently. If the old commit is
    still an ancestor, whatever happened *added* to history and every commit
    the run has already ticked is still where its receipt says it is. If it is
    not, something rewrote history under a live run, and a receipt earned an
    hour ago may now cite a tree no ref reaches.

    ``git merge-base --is-ancestor``, not an inference from
    `commits_after` returning nothing. That tuple is empty in both the
    backwards case and the no-movement case, so reading it as a reachability
    answer would make the more serious of the two conditions the quiet one,
    which is the whole failure mode this pair of functions exists to avoid.

    ``earlier`` of ``None`` is the unborn branch, which nothing can be lost
    from, so any first commit is additive: ``True``. A ``HEAD`` that has become
    unborn while ``earlier`` was a real commit reaches nothing at all, and git
    answers that correctly on its own (the ``rev-parse`` fails and the exit
    code is non-zero), so there is no special case for it here.
    """
    if earlier is None:
        return True
    proc = subprocess.run(
        ["git", "-C", str(root), "merge-base", "--is-ancestor", earlier, "HEAD"],
        capture_output=True,
        text=True,
        env=safety.agent_env(dict(os.environ)),
    )
    return proc.returncode == 0


def span_totals(root: Path, since: str | None) -> tuple[int, int, int]:
    """``(files, insertions, deletions)`` for everything between ``since`` and HEAD.

    The same three numbers `commit_item` reports for one commit, measured over
    a span of them instead. It exists because those numbers can otherwise
    under-report by an arbitrary amount: when something else has already
    committed this item's diff, the harness's own commit holds whatever was
    left over, and ``commit.made`` then describes an item that changed almost
    nothing. The tree is right and the record is wrong, which is the failure
    mode this project calls an instrument that lies.

    A single diff across the span rather than a sum of per-commit stats, so a
    file two commits both touched counts once and a line added then removed
    nets out, which is what "what this item changed" means to anyone reading
    it. ``since`` of ``None`` measures against the empty tree, for the run
    whose first item is also the repository's first commit.
    """
    root = Path(root)
    numstat = (
        _git(root, "diff", "--numstat", "--no-renames", since, "HEAD")
        if since is not None
        else _git(
            root, "diff-tree", "--no-commit-id", "--numstat", "--root", "-r", "HEAD"
        )
    )
    return _numstat_totals(numstat)


def rewind_head(root: Path, to: str | None) -> None:
    """Put the branch back on ``to``, leaving the working files alone.

    The history half of a refused landing. ``git reset`` without ``--hard``:
    the branch and the index go back, every file on disk stays exactly where
    it is, and what happens to those files is the working-tree rollback's
    business (`loop._roll_back_landing`), which knows what this item put there
    and this does not.

    ``to`` of ``None`` is the unborn branch. ``git reset`` cannot express it,
    so the ref HEAD points at is deleted and the index emptied, which is what
    ``git init`` leaves behind and therefore what "back where it was" means
    there.

    Nothing is destroyed that ``git`` cannot still reach: the rewound commits
    remain in the object database and in the reflog until a ``gc``, which is
    why the caller names their shas in what it records. That is the whole
    difference between this and a repair: this leaves a run whose history is
    where the harness left it and whose evidence of the interference is in the
    attempt row, rather than a run that looks as though nothing happened.
    """
    root = Path(root)
    if to is not None:
        _git(root, "reset", "-q", to)
        return
    # Not `_git`: ``symbolic-ref -q`` exits 1 on a detached HEAD, and a
    # `CalledProcessError` raised from the refusal path would replace the
    # item's recorded failure with a crash. An unborn HEAD is always a symref,
    # so the empty answer is the one that cannot happen and is handled anyway.
    found = subprocess.run(
        ["git", "-C", str(root), "symbolic-ref", "-q", "HEAD"],
        capture_output=True,
        text=True,
        env=safety.agent_env(dict(os.environ)),
    )
    ref = found.stdout.strip() if found.returncode == 0 else ""
    if ref:
        subprocess.run(
            ["git", "-C", str(root), "-c", "core.hooksPath=/dev/null",
             "update-ref", "-d", ref],
            capture_output=True,
            text=True,
            env=safety.agent_env(dict(os.environ)),
        )
    _git(root, "read-tree", "--empty")


# What the harness excludes from the repository it is running against, because
# these are regenerated byte-for-byte from source that is itself committed and
# no run has ever been asked to deliver one.
#
# **Deliberately small, and deliberately not a build-output list.** ``dist/``,
# ``build/``, ``target/`` and ``*.o`` are all names a project may legitimately
# have asked an item to produce, and excluding those would make the harness
# silently unable to commit the very artefact the item was for. What is here is
# narrower than that: an interpreter's cache of a file the tree already carries.
#
# ``*.pyc`` and not ``*.py[cod]``: ``.pyd`` is a compiled Windows extension
# module, which is a deliverable, and the pattern that is one keystroke wider
# would take it.
#
# ``.venv/`` (added 2026-08-05, run ``r_82a8ccd47e77``). Not a cache of a
# committed file, which is what the rest of this list is, and it is here on a
# stronger fact than the ones above: it is not the run's to deliver at all. That
# run's target carried an operator-provided interpreter, pinned in the prompt as
# the one thing every verify was to use, and the preamble's ``git add -A`` would
# have taken 52 MB of it into the first commit before any item ran. It was
# excluded by hand to get the run started, which is the manual step this closes.
# The run's own frozen criteria said the same thing twice over: one required
# ``.gitignore`` to cover ``.venv/`` and none to be tracked, another scanned for
# binary assets "anywhere in the repository outside ``.venv/``". A directory the
# goal itself defines as outside the tree is not a deliverable under any item's
# scope. Exact name only: ``venv/``, ``env/`` and ``.tox/`` are the same kind of
# thing and none of them has been observed, so none of them is here.
#
# **What this covers is Python.** ``r_96187080b710`` committed eight ``.pyc``
# files and ``r_b03a05f4933d``/``r_bb72cd6e0801`` each lost a run to the same
# bytecode moving the tree; ``.pytest_cache/`` was on disk in the first of those
# targets and reaches the commit by the same route on any run whose verify
# happens to end after it appears. A Node target's ``node_modules/`` and a Rust
# target's ``target/`` are the same hole and are **still not** closed here.
# ``.venv/`` earned its place by costing something on a real run; that argument
# transfers to ``node_modules/`` the day a Node run pays the same price and not
# before, and it has never been observed on one. ``target/`` is not safely
# excludable by name in any case. A list padded with entries nobody has tested
# would make this read as finished when it is not. Extend here when a run
# produces the evidence, and nowhere else. This tuple is the one enforcement
# point.
DERIVED_ARTEFACT_PATTERNS = (
    "__pycache__/",
    "*.pyc",
    ".pytest_cache/",
    ".venv/",
)

# First line of the block `ensure_artifact_excludes` writes, and how it knows on
# the next call that it has already written one. Matched as a whole line against
# the file's existing lines, so an operator's own comment that merely mentions
# plimsoll cannot be mistaken for the block.
#
# A deleted block is written again on the next run, exactly as
# `db.ensure_state_dir` re-creates a deleted `.plimsoll/.gitignore`. This is a
# precondition for the harness committing an honest tree, not a preference, and
# a run that silently proceeded without it would ship the bytecode again.
_EXCLUDE_MARKER = "# plimsoll: derived artefacts, excluded repository-locally."

def _exclude_block(patterns: tuple[str, ...], *, marker: bool = True) -> str:
    """The block written into ``info/exclude``, carrying ``patterns``.

    A function rather than a constant because of what happens when
    ``DERIVED_ARTEFACT_PATTERNS`` grows. The file is in the *target's* ``.git``
    and outlives the run that wrote it, so a repository the harness has already
    touched carries whatever the tuple said that day and, under the old
    marker-only check, would never have been offered a later entry. ``.venv/``
    is the first entry added since the block shipped and would have been the
    first to be silently withheld from every repeat target.

    The heading is written once. A later call that finds the marker already
    there appends only the patterns missing from the file, unheaded, so the
    file gains a line rather than a second copy of the explanation.
    """
    heading = (
        "",
        _EXCLUDE_MARKER,
        "# In git's own info/exclude, so this is never committed and your",
        "# .gitignore is untouched. Without it the harness's own verify commands",
        "# regenerate bytecode and `git add -A` ships it in the item's commit",
        "# (runs r_b03a05f4933d, r_bb72cd6e0801, r_96187080b710), and a target's",
        "# operator-provided .venv/ reaches the preamble commit (r_82a8ccd47e77).",
    )
    body = (*heading, *patterns, "") if marker else ("", *patterns, "")
    return "\n".join(body)


_EXCLUDE_BLOCK = _exclude_block(DERIVED_ARTEFACT_PATTERNS)


def artifact_exclude_file(root: Path) -> Path | None:
    """Where this repository's local excludes live, or None if it is not a repo.

    ``info/exclude`` in the **common** dir, which is what a linked worktree
    shares with the checkout it was made from. That is the property the work
    phase needs: ``.plimsoll/worktrees/<item>`` is a linked worktree
    (`open_work_tree`), so one write at the run root covers every tree an item
    is ever handed, and there is no second file to keep in step.

    **Read off disk, not out of ``git rev-parse --git-common-dir``**, which is
    what this was first written as. `run_item` calls it once per item, before
    anything else, and a subprocess there turned out to couple to two things it
    has no business touching: a test that hands the loop a ``PATH`` with no
    ``git`` on it got a ``FileNotFoundError`` where the old code merely
    committed bytecode, and a test that counts `safety.agent_env` calls to
    toggle a probe's answer had its count shifted by one. Both are the same
    complaint. The layout being read here is git's own and is stable: a main
    checkout carries a ``.git`` *directory* which is the common dir, and a
    linked worktree carries a ``.git`` *file* naming its administrative
    directory, which holds a ``commondir`` file pointing back at the shared one.
    `safety._is_harness_worktree` already reads the same ``gitdir`` by hand.

    A root that is not a repository *top* answers None, including a
    subdirectory of one. That is narrower than ``rev-parse`` was and is the
    right width: every other precondition in the harness keys on ``root/.git``
    existing (`cli._ensure_repo`, `safety.assert_not_main_checkout`), so a run
    pointed inside somebody's repository is already outside what this project
    supports, and silently writing into the enclosing repository's ``.git``
    would be the wrong way to find that out.
    """
    root = Path(root)
    git = root / ".git"
    if git.is_dir():
        common: Path = git
    elif git.is_file():
        try:
            pointer = git.read_text(encoding="utf-8").strip()
        except (OSError, UnicodeDecodeError):
            return None
        if not pointer.startswith("gitdir:"):
            return None
        admin = Path(pointer.split(":", 1)[1].strip())
        if not admin.is_absolute():
            admin = root / admin
        try:
            # Present only in a linked worktree's admin dir, and usually the
            # relative ``../..``. Absent for a plain ``gitdir:`` redirect (a
            # submodule, a separate git dir), where the admin dir *is* the
            # common dir and the fallback below is right.
            relative = (admin / "commondir").read_text(encoding="utf-8").strip()
        except (OSError, UnicodeDecodeError):
            common = admin
        else:
            pointed = Path(relative)
            common = pointed if pointed.is_absolute() else admin / pointed
    else:
        return None
    return Path(os.path.normpath(common)) / "info" / "exclude"


def ensure_artifact_excludes(root: Path) -> tuple[str, ...]:
    """Exclude derived artefacts from the run root, repository-locally.

    Returns the patterns this call added, empty when they were already there.

    **The failure.** Run ``r_96187080b710`` shipped eight ``.pyc`` files in the
    tree it delivered, because items commit with ``git add -A`` and a Python
    target has no ``.gitignore`` on its first day. That is one of three
    consequences of the same fact and the other two cost real money: a
    sibling's regenerated ``.pyc`` made item 4's landing patch fail to apply
    (4.9 minutes and $1.66 discarded), and every one of that run's four
    ``scope.exceeded`` events named a ``.pyc`` path. Two earlier runs died of
    the receipt-expiry version of it.

    **Why an exclude and not source suppression.** ``PYTHONDONTWRITEBYTECODE=1``
    in the safety envelope stops the file being written, which sounds stronger
    and is weaker in the case that matters here: on an ``adopt`` or ``extend``
    run the ``__pycache__`` is *already on disk* when the run starts, put there
    by the operator's own test runs, and the preamble commit takes it before any
    verify has run at all. Suppression cannot reach a file that already exists.
    It is also Python-only in a way this is not: the mechanism here is git's,
    the list is the language-specific part, and only the list has to change for
    the next language.

    The objection on record against suppression is a different one and it is
    **wrong on the facts**, which is worth writing down so nobody re-derives it.
    It says ``PYTHONDONTWRITEBYTECODE=1`` would neuter ``python -m compileall
    -q todo``, a real frozen verify from ``r_bf597934b31e``, leaving it to exit
    0 having done nothing. ``compileall`` does not consult that variable: probed
    on CPython 3.12 it writes the ``.pyc`` regardless and still exits non-zero
    on a source file that will not parse. So that verify would have kept working
    either way, and the reason to prefer this is the pre-existing-file one
    above, not that one.

    **Why ``info/exclude`` and not a ``.gitignore``.** A ``.gitignore`` is a
    tracked, shipped, human-authored file that on an ``adopt`` run belongs to
    the operator and predates us. Appending to it edits somebody else's
    deliverable, and creating one adds a file to a repository that chose not to
    have it. ``info/exclude`` is git's own answer to exactly this question:
    excludes that are local to a checkout and are not part of the project. It is
    inside ``.git``, so no commit can carry it, no landing patch can conflict on
    it, and no ``git clean`` reverts it. The operator's ``.gitignore`` is read by
    git as it always was and is never opened here.

    **Append-only, inside one marked block, written once.** The file may already
    hold the operator's own excludes and those are never rewritten, reordered or
    read for meaning; the block goes on the end, and a second call over an
    unchanged `DERIVED_ARTEFACT_PATTERNS` does nothing at all.

    The idle check is *per pattern*, not on `_EXCLUDE_MARKER` alone, and the
    difference only shows the day the tuple grows. This file lives in the
    target's ``.git`` and outlives the run that wrote it, so a repository the
    harness has run against before carries the block as it stood then; keying
    on the marker would have declared that file finished and withheld every
    later entry from exactly the repeat targets that had already proved they
    generate the artefact. A pattern already present as a whole line, whether
    this wrote it or the operator did, is left alone.

    **What this does not do.** It does not untrack a ``.pyc`` a target already
    committed. An ignore rule has no effect on a tracked path, and untracking
    somebody's file is not ours to do. And an item whose declared deliverable
    *is* a ``.pyc`` cannot commit it. That residual is accepted rather than
    fixed with a per-item override, and the reason is `r_bb72cd6e0801`: a
    directory grant such as ``filters/`` covers ``filters/__pycache__/*.pyc``,
    so honouring the declared scope over this exclusion would re-open the exact
    defect that run died of.
    """
    target = artifact_exclude_file(Path(root))
    if target is None:
        return ()
    try:
        existing = target.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        existing = ""
    lines = existing.splitlines()
    missing = tuple(p for p in DERIVED_ARTEFACT_PATTERNS if p not in lines)
    if not missing:
        return ()
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("a", encoding="utf-8") as handle:
            if existing and not existing.endswith("\n"):
                handle.write("\n")
            handle.write(_exclude_block(missing, marker=_EXCLUDE_MARKER not in lines))
    except OSError:
        # A repository whose `.git` we cannot write is one the operator has
        # locked down on purpose. The run still works; it commits bytecode, as
        # it did before this existed.
        return ()
    return missing


def content_tree(root: Path) -> str:
    """The tree object for everything in ``root`` that a verify could see.

    The same computation `receipts.worktree_sha` performs, and deliberately
    not a call to it: that function is the *receipt's* view of the tree, tests
    monkeypatch it to count exactly the calls a receipt makes
    (``test_stale_tree_sha_does_not_tick``), and a hand-off borrowing the name
    would have changed what those counts mean. The two agree on the number by
    construction, which is the property that matters: the tree an item's
    verify ran against and the tree its diff is measured from have to be the
    same object, or the receipt attests to something other than what landed.

    Tracked, staged and untracked alike, ignored files excluded, through a
    throwaway ``GIT_INDEX_FILE`` — the technique `_diff_vs_head` documents.
    So it sees an agent's own commits (they are already in the working files),
    its uncommitted edits, and the files it never added; and it does not see
    ``.plimsoll/``, which is where the work worktrees themselves live.
    """
    root = Path(root)
    with tempfile.TemporaryDirectory(prefix="pl-tree-") as tmp:
        env = {"GIT_INDEX_FILE": str(Path(tmp) / "index")}
        _git(root, "add", "-A", env=env)
        return _git(root, "write-tree", env=env).strip()


_NULL_SHA = "0" * 40


def _changed_paths(main: Path, from_tree: str, to_tree: str) -> set[str]:
    """Repo-relative paths where two tree objects differ. ``-z``, so any name."""
    if from_tree == to_tree:
        return set()
    names = _git(
        main, "diff-tree", "-r", "--no-renames", "--name-only", "-z",
        from_tree, to_tree,
    )
    return {name for name in names.split("\0") if name}


def _entries(main: Path, tree: str, paths: set[str]) -> dict[str, tuple[str, str]]:
    """``{path: (mode, blob)}`` for the ``paths`` this tree actually carries."""
    if not paths:
        return {}
    listing = _git(
        main, "ls-tree", "-r", "-z", "--full-tree", tree, "--", *sorted(paths)
    )
    found: dict[str, tuple[str, str]] = {}
    for record in listing.split("\0"):
        if not record:
            continue
        meta, _, name = record.partition("\t")
        mode, _kind, blob = meta.split(" ", 2)
        found[name] = (mode, blob)
    return found


def reconciled_base(
    main: Path, seed: str, worktree_tree: str, root_tree: str
) -> tuple[str, tuple[str, ...]] | None:
    """A base for the landing patch that concedes the paths it may safely concede.

    The land phase's patch is ``seed -> worktree``, and ``seed`` is the run
    root as it stood when the worktree opened. `WorkTree` says why that base
    and not the run root read late, and it is right: a file that appeared in
    the run root while the work phase ran belongs to somebody else, and a late
    read would silently revert it. But a base that is *only* the seed makes an
    item unable to land whenever the run root moved on a path the item also
    worked on, and two things move it routinely and legitimately, both observed
    on run ``r_136b30b1ef70``:

    - ``plimsoll finding`` rewrites ``FINDINGS.md`` at the run root, and an
      open run is findings (SPEC.md §7). An item told to record as it works
      that also has ``FINDINGS.md`` in its own footprint could not land.
    - Every verify command hard-codes ``cd <run root>``, so an agent that
      rehearses its own verify writes the verify's output *there* while its
      work is *here*. The landing patch then adds a file the run root already
      has.

    Neither is a conflict in any sense that matters, and this returns a base
    that says so, or ``None`` when there is nothing safe to concede. A path is
    conceded, its base entry taken from the run root as it stands rather than
    from the seed, on exactly two grounds, and each is a case where conceding
    loses no information at all:

    1. **The run root already holds what the item produced.** ``worktree`` and
       ``root`` agree on the path and the seed does not. Conceding removes the
       hunk; the bytes on disk afterwards are identical either way. This is the
       rehearsed verify, and it is safe against any explanation of how the run
       root got there, including a sibling that produced the same bytes.
    2. **The item rewrote one of the harness's own documents.** The four of
       `isolation.HARNESS_DOCUMENTS` are renderings of tables (SCHEMA.md §2):
       ``FINDINGS.md`` of ``finding``, ``DEVLOG.md`` of ``devlog`` since v18,
       and so on. The record is the row and the file is regenerable from it at
       either end, so basing the patch on the run root's copy, letting the
       item's version replace whatever render is sitting there, cannot lose a
       finding, an assumption or a devlog entry. Only for a path the item
       actually changed: an item that merely recorded a finding and never
       touched the file has no hunk there today and must not gain one, because
       *that* would revert the render.

    Everything else keeps the seed, which is the whole point. A path the item
    did not touch is not conceded and not reverted; a path both this item and
    something else changed to *different* content is not conceded either, and
    the apply refuses it exactly as it does now. That is what keeps
    ``tests/test_retry_resume.py::test_committed_edit_survives_failed_retry_and_debris_does_not``
    passing (the executor's committed ``kept.txt`` is a path the worktree never
    mentions, so it is never conceded and never reverted) and what keeps a
    genuine stage-2 sibling collision a recorded failure with the file named.

    Returns ``(base_tree, conceded_paths)`` or ``None``.
    """
    moved_in_root = _changed_paths(main, seed, root_tree)
    if not moved_in_root:
        return None
    changed_by_item = _changed_paths(main, seed, worktree_tree)
    still_differ = _changed_paths(main, root_tree, worktree_tree)
    conceded = {
        path
        for path in moved_in_root
        if path not in still_differ
        or (path in changed_by_item and path in isolation.HARNESS_DOCUMENTS)
    }
    if not conceded:
        return None
    have = _entries(main, root_tree, conceded)
    # ``mode SP sha TAB path``, NUL-terminated, is `git update-index
    # --index-info`'s replace-this-entry form; the all-zero sha is its
    # remove-this-entry form, which is what a path the run root deleted needs.
    records = "".join(
        f"{have[path][0]} {have[path][1]}\t{path}\0"
        if path in have
        else f"0 {_NULL_SHA}\t{path}\0"
        for path in sorted(conceded)
    )
    with tempfile.TemporaryDirectory(prefix="pl-base-") as tmp:
        env = {"GIT_INDEX_FILE": str(Path(tmp) / "index")}
        _git(main, "read-tree", seed, env=env)
        subprocess.run(
            [
                "git", "-C", str(main), "-c", "core.hooksPath=/dev/null",
                "update-index", "-z", "--index-info",
            ],
            input=records,
            capture_output=True,
            text=True,
            check=True,
            env=safety.agent_env({**os.environ, **env}),
        )
        base = _git(main, "write-tree", env=env).strip()
    return base, tuple(sorted(conceded))


def transfer(main: Path, into: Path, from_tree: str, to_tree: str) -> None:
    """Make ``into``'s working tree hold ``to_tree`` wherever ``from_tree`` differs.

    The hand-off, and the one mechanic every later stage of PARALLEL-BUILD.md
    rests on. A patch, produced with ``git diff --binary`` between two tree
    objects and applied with ``git apply``, and deliberately none of the three
    alternatives:

    - **A merge or a fast-forward** needs a branch per worktree (git refuses
      two worktrees on one branch), and lands the agent's own commits in
      history. One item is one commit, made by the harness, citing the item id
      (SPEC.md §9); a merge makes it one item, several commits, most of them
      authored by a model. It also invents "conflicted" as a repository state
      the harness has no concept of.
    - **A cherry-pick** takes commits and only commits. The delegate commits
      unprompted — all six items of ``r_bf597934b31e`` did, under
      ``--permission-mode bypassPermissions`` (LATER.md, "The delegate commits,
      and nothing can stop it") — but not reliably, and never the files it
      left dirty or never added. A cherry-pick would take some items' work
      whole and others' not at all, decided by whether a model happened to run
      ``git commit``.
    - **Copying the files** cannot express a deletion, a mode change or a
      symlink, and would have to reimplement ``.gitignore``.

    Between two *trees*, not between two commits, which is what makes the
    agent's commits a non-question: ``content_tree`` reads the working files,
    and an agent commit is already in them. Committed, staged, dirty and
    untracked work arrive by the same route and the patch cannot tell which
    was which.

    What it does with the awkward cases, each checked against a scratch
    repository before this was written:

    - **binary**: ``--binary`` emits git's own base85 literal, and the applied
      bytes compare equal. Without the flag ``git apply`` refuses the patch,
      which is the honest failure but not the useful one.
    - **deletion**: a ``deleted file mode`` header; the file goes.
    - **rename**: ``--no-renames``, so a rename is a delete plus an add.
      Lossless, and it removes rename *detection* — a heuristic — from a path
      whose correctness must not depend on a similarity threshold.
    - **mode change**: ``old mode``/``new mode`` headers, applied.
    - **symlink**: mode ``120000`` with the target as the blob; recreated as a
      symlink.

    ``git apply`` is all-or-nothing: it checks every hunk before writing any.
    A half-applied item — some files landed, some not, the verify then run
    against neither state — is the loss this whole phase exists to prevent, so
    atomicity is the property being bought, not a convenience. That is also why
    ``--3way`` is refused: it would rescue some of the applies that fail here,
    and it rescues them by writing conflict markers into the working tree, so
    the all-or-nothing property would be traded for a tree that is half one
    item and half another with ``<<<<<<<`` in it. A refused patch is a
    recorded failure and a retry; a merged one is a commit nobody can trust.

    A refusal raises `TransferConflict` and leaves ``into`` untouched, which is
    what lets `loop._land_phase` treat it as an ordinary recorded failure.

    ``main`` is where the diff is computed (any worktree of the repository
    will do; they share one object database) and ``into`` is where the patch
    is applied, which is the only reason the two are separate arguments.
    """
    if from_tree == to_tree:
        return
    patch = _git_bytes(main, "diff", "--binary", "--no-renames", from_tree, to_tree)
    if not patch:
        # Two distinct tree objects with no diff between them is not possible;
        # a guard rather than a case, because `git apply` exits 128 on empty
        # input and that would be a crash for a no-op.
        return
    try:
        _git_bytes(Path(into), "apply", "--whitespace=nowarn", "-", stdin=patch)
    except subprocess.CalledProcessError as exc:
        stderr = (exc.stderr or b"").decode("utf-8", errors="replace").strip()
        raise TransferConflict(
            stderr or "git apply refused the patch and said nothing",
            paths=_conflicting_paths(stderr),
        ) from exc


@dataclass(frozen=True)
class WorkTree:
    """Where an item's work phase runs, and the tree it started from.

    ``seed`` is the whole of the hand-off's state, and there is deliberately
    no more of it. It is the run root's content at the moment the worktree was
    opened, so the land phase's patch (``seed`` -> the worktree's content now)
    is exactly the item's own delta and *nothing else*: a file that appeared
    in the run root while the work phase ran belongs to somebody else and is
    left alone rather than reverted. Diffing against the run root as it stands
    at landing time would be simpler and would quietly delete that file, which
    is the failure this whole phase exists to prevent, one direction over.

    That is still the base, and `reconciled_base` is the narrow exception to
    it: when the seed alone will not apply, the paths where conceding the run
    root's own copy provably loses nothing are conceded and the rest are not.

    ``path == root`` is the degenerate case where git could not give us a
    worktree; see `open_work_tree`.
    """

    path: Path
    seed: str
    root: Path

    @property
    def isolated(self) -> bool:
        """Whether the work actually happened somewhere other than the run root."""
        return self.path != self.root


def open_work_tree(root: Path, item_id: str) -> WorkTree:
    """A worktree for this item's work phase, seeded to match the real tree.

    PARALLEL-BUILD.md stage 1: PREPARE and EXECUTE stop running in the tree
    that holds the harness's database, its documents and its verify commands.
    That is the hazard class ``fix/safe-path`` (`396ef35`) closed for spawned
    children and could not close for the agent itself, and DEVLOG.md:283-284
    is the same family — *"running the harness from a working directory that
    contains a ``plimsoll/`` package uses that copy. Nothing warns."*

    **Seeded, not merely checked out.** ``git worktree add`` gives a tree at
    ``HEAD``; the run root at that moment may hold uncommitted work — the
    checklist, a previous item's re-rendered document, anything an operator
    left there. The agent has always seen those, so the worktree is brought up
    to the run root's *content* rather than to its last commit, by the same
    `transfer` that will later carry the work back the other way.

    **Per attempt, not per item.** The alternative was considered and refused:
    a transport-exhausted abandon resumes rather than restarts (SPEC.md §4),
    and keeping the worktree alive between attempts would make it the thing
    being resumed. What resumes is the *content*, and content lives in the run
    root between attempts — `loop.run_item` lands a work-phase abandon's
    partial work before it releases the claim, so the next attempt's seed
    already contains it. That keeps §4's meaning exactly (the model's written
    work is not wiped), keeps the worktree's lifetime inside one ``run_item``
    call, and answers PARALLEL-BUILD.md §6's open question — *"the worktree
    has to survive between attempts, and something has to prune the ones whose
    items never come back"* — by removing the premise rather than building the
    pruner.

    **Returns the run root when it cannot have a worktree**, and says so. Two
    cases: a repository with no commits at all (``git worktree add`` has no
    reference to check out; ``--orphan`` covers it from git 2.42, and older
    git falls through), and any other refusal from git. That is not a second
    isolation mechanism to keep in step with the first: the seed is then the
    run root's own content, so the land phase's patch is empty and the
    hand-off is a no-op, and what is left is precisely the pre-split behaviour
    reached by the same lines of code.
    """
    root = Path(root)
    target = isolation.work_tree_dir(root, item_id)
    # Debris from a crash between the mkdir and the add, or a directory whose
    # administrative state was pruned from under it. Both halves are cleared
    # before trying again: `git worktree add` refuses a path that exists.
    shutil.rmtree(target, ignore_errors=True)
    prune_work_trees(root)
    isolation.ensure_work_tree_dir(root)
    head = head_sha(root)
    added = subprocess.run(
        [
            "git", "-C", str(root), "-c", "core.hooksPath=/dev/null",
            "worktree", "add", "-q",
            *(("--detach", str(target), head) if head else ("--orphan", str(target))),
        ],
        capture_output=True,
        text=True,
        env=safety.agent_env(dict(os.environ)),
    )
    if added.returncode != 0:
        isolation.log(
            f"{item_id}: no work worktree ({added.stderr.strip() or 'git refused'});"
            " this item's work phase runs in the run root, as it did before"
            " PARALLEL-BUILD stage 1"
        )
        shutil.rmtree(target, ignore_errors=True)
        seed = content_tree(root)
        return WorkTree(path=root, seed=seed, root=root)
    # Before the seed is measured, and before anything runs in there: the
    # run root's `.plimsoll/.gitignore` is untracked, so no checkout carries
    # it, and a worktree without one would let an agent's write to
    # `.plimsoll/` be applied over the run's own database.
    isolation.ensure_ignored_state_dir(target)
    seed = content_tree(root)
    transfer(root, target, content_tree(target), seed)
    return WorkTree(path=target, seed=seed, root=root)


def close_work_tree(root: Path, item_id: str) -> None:
    """Give the item's worktree back. Best-effort, and never raises.

    This runs on the way out of every ending `run_item` has, including the
    ones already reporting a failure and including an exception on its way to
    ``lifecycle._drive_batch``. A tidying step that turned a recorded park
    into a crash would lose the park, so nothing here is allowed to fail the
    item. What a failure costs is a directory and an entry under
    ``.git/worktrees/``, and both are cleared by the next `open_work_tree`;
    in the meantime `safety.assert_not_main_checkout` knows to ignore them
    (`isolation.is_work_tree_dir`), which is what stops a killed process
    turning the next launch on this root into a hard refusal.
    """
    target = isolation.work_tree_dir(root, item_id)
    if target.exists():
        subprocess.run(
            ["git", "-C", str(root), "worktree", "remove", "--force", str(target)],
            capture_output=True,
            env=safety.agent_env(dict(os.environ)),
        )
        shutil.rmtree(target, ignore_errors=True)
    prune_work_trees(root)


def prune_work_trees(root: Path) -> None:
    """Drop administrative state for worktrees whose directories are gone.

    ``git worktree`` keeps a directory per linked worktree under
    ``.git/worktrees/`` that outlives the checkout, and outlives a crash. It
    is not only clutter: `safety.assert_not_main_checkout` refuses a main
    checkout whose ``worktrees/`` is non-empty, so a leaked entry would turn
    the next ``detached.start`` on that root into a hard refusal telling the
    operator to point the run at a worktree that no longer exists.
    """
    subprocess.run(
        ["git", "-C", str(root), "worktree", "prune"],
        capture_output=True,
        env=safety.agent_env(dict(os.environ)),
    )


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


# How much of the staged patch COMMIT is shown. Measured rather than picked:
# across `r_82a8ccd47e77` and `r_c393aac18630`, 35 real commits, the median
# patch is about 2,800 tokens and the largest 22,694. 32,000 characters is
# roughly 8,000 tokens, which holds every commit either run made except the
# few largest, against the 136,590 tokens a resumed COMMIT session used to
# carry. The point of the cap is not the median, which needs no cap: it is
# that one item that rewrites a whole module must not silently reintroduce
# the cost this replaced.
COMMIT_DIFF_CHARS = 32_000


def staged_patch(root: Path, scope: str | None = None, limit: int = COMMIT_DIFF_CHARS) -> str:
    """The patch COMMIT is about to have committed for it, bounded and honest.

    A commit body has to say what changed and why. Until now COMMIT was told
    only the shape of the change ("3 file(s), +81 -4"), which is why a step
    with no tools went looking for the rest: `r_c393aac18630` put 21 lines of
    attempted ``<invoke ...>`` tool calls into its commit bodies, and its
    COMMIT step's total wall clock nearly doubled against the run that still
    had the transcript. This is the missing half, at 2% of the transcript's
    size.

    Read from a throwaway index for the reason `_diff_vs_head` gives at
    length: staging into the real one is the parallel-commit bug, and between
    the read and `commit_item` a sibling could otherwise commit our files.

    Truncation is stated in the text rather than silent. A body written from a
    patch that stopped halfway, with nothing saying so, is the failure this
    project files as an instrument that lies; the same rule the repo map
    already follows.
    """
    root = Path(root)
    with tempfile.TemporaryDirectory(prefix="pl-patch-") as tmp:
        env = dict(os.environ, GIT_INDEX_FILE=str(Path(tmp) / "index"))
        if subprocess.run(
            ["git", "-C", str(root), "rev-parse", "--verify", "-q", "HEAD"],
            capture_output=True,
            env=safety.agent_env(dict(os.environ)),
        ).returncode == 0:
            _git(root, "read-tree", "HEAD", env=env)
        _git(root, "add", "-A" if scope is None else scope, env=env)
        patch = _git(
            root, "diff", "--cached", "--no-color", "--no-ext-diff", env=env
        )
    if len(patch) <= limit:
        return patch
    kept = patch[:limit]
    # Cut at a line boundary so the last hunk shown is not half a line.
    cut = kept.rfind("\n")
    if cut > 0:
        kept = kept[:cut]
    dropped = len(patch) - len(kept)
    return (
        f"{kept}\n"
        f"[diff truncated: {dropped:,} of {len(patch):,} characters not shown."
        " Write the message from what is above and do not describe what you"
        " cannot see.]\n"
    )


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


def tracked_files(root: Path) -> tuple[str, ...]:
    """Every tracked path, repo-relative POSIX, sorted, unquoted.

    What `plimsoll/repomap.py` builds its map from, and the reason it is not
    ``_orientation``'s call: ``git ls-files`` without ``-z`` applies
    ``core.quotePath`` and hands back ``"caf\\303\\251.py"`` for a path with a
    non-ASCII byte in it, which is fine to show a human and wrong to open. The
    ``-z`` form is the raw bytes, so a path here is a path that can be read.

    Sorted here as well as by git, because the map's tie-break is the path and
    a caller's ordering must not be able to decide the map's.
    """
    out = _git(root, "ls-files", "-z")
    return tuple(sorted(part for part in out.split("\0") if part))
