#!/usr/bin/env python3
"""Would this run's build items have landed in any order?

Stage 0 of PARALLEL-BUILD.md. That document measured one run, `r_b2c588921361`
(fixrun), with a script it then deleted, and recorded the falsifiable condition
that decides the rest of the plan:

    If a second checklist shows a code collision rate near the ledger's,
    stage 2 is not worth building and this plan should stop here.

This is that script, rebuilt to be kept and pointed at any run whose data
survives. It reads a run root: the state database for the item list and the
item-to-commit mapping, and the run root's own git history for the diffs. It
writes nothing anywhere, including into the run root: the database is copied
before it is opened, and base trees are materialised into a temporary directory
with `git archive`.

WHAT AN ITEM'S DIFF IS
----------------------
Not one commit. Nine of the sixteen item ids in this project's own history
carry two commits or more (the agent commits its work inside EXECUTE, the
harness commits the remainder at COMMIT), and some runs interleave a DEVLOG
note commit as well. So an item's footprint is the whole window between the
previous item's harness commit and its own: ``git diff <prev boundary> <this
boundary>``. That is exactly "what the tree gained while this item was the only
item running", which is the unit the parallel question is about. `--windows`
prints every commit inside each window, because a window can contain a commit
that is not the item's work (fixrun has three operator cherry-picks inside one
build item's window) and that is a contaminant the reader should see rather
than have averaged away.

The base for the first item is the run's preamble commit, whose subject is
``<run_id>: spec, assumptions and frozen checklist`` (plimsoll/cli.py:119). If
the run has none, the empty tree is used, so a run that created its own
repository still measures.

TWO COLLISION TESTS, BOTH REPORTED
----------------------------------
`hunk`: two items collide in a file when any pre-image line range one edits
overlaps a range the other edits. git's hunk headers already carry three lines
of context, so the ranges are widened for free. This is what PARALLEL-BUILD.md
§3 used. It is cheap, it needs no common base, and it is pessimistic: two edits
three lines apart are called a collision when `git apply` would take both.

`apply`: land one item's diff on the base and ask `git apply --check` whether
the other still applies. This is the faithful test, and it is the one that
answers the question the design asks, which is whether an item's work still
applies after a sibling has landed.

`apply` cannot answer every pair, and says so rather than guessing. For a pair
(i, j) with i earlier, the only common base available from history is i's base.
The two diffs are restricted to the paths both items touch, since that is the
only place a textual collision can happen, and restricting is what makes the
test pairwise: an unrestricted late diff fails on i's base because of the items
in between, which says nothing about this pair. On the shared paths, if j's
diff will not apply to i's base at all, the pair is `unmeasurable`.

**Read the unmeasurable count, not the collide count.** This history is serial,
so j's diff was authored against a tree that already contained i's work. If j
edited text i had changed, j's pre-image carries i's version and j's diff will
not apply to i's base: the pair lands in `unmeasurable`, not in `collide`. If j
edited text i left alone, j's diff applies before and after i lands: `clean`.
So on serial history the apply probe splits pairs into portable-and-co-appliable
and not-portable, and genuine textual conflict falls in the second. `collide` is
a real third outcome but a rare one, reached when landing one diff displaces the
other by enough that git's offset matching gives up; fixrun has exactly one, and
the hunk test misses it.

The two counts are therefore a bracket rather than a number:

    lower bound on conflict  =  collide
    upper bound on conflict  =  collide + unmeasurable

and the hunk rate should sit between them. Where it does not, one of the two is
wrong and `--matrix` shows which pairs.

The unit-level probe is not subject to this: `pair_apply_verdict` given two
diffs written against one shared base, which is what a parallel batch would
actually produce, reports `collide` for a real conflict. That is the shape the
tests build, and it is the shape stage 2 would create.

A pair is `collide` if either landing order breaks the other, `clean` if at
least one order is measurable and no measurable order breaks, and
`unmeasurable` if neither order is.

LEDGER VERSUS CODE
------------------
The whole finding in PARALLEL-BUILD.md is that the collisions were one shared
markdown ledger and not the code. So every count is reported three ways: over
all files, over code only, and over documents only. Nothing is chosen for the
reader. `--doc-suffix` moves the line if a project draws it elsewhere.

The four harness-written documents (DEVLOG.md, FINDINGS.md, BLOCKED.md,
ASSUMPTIONS.md) are excluded from every diff by default, and `--include-harness-docs`
puts them back. They are excluded because the harness writes them itself at
COMMIT, once per item, so under any design where the landing phase is serial
they cannot collide; counting them would put every pair of every run into
collision and measure the harness rather than the checklist.

USAGE
-----
    scripts/commutability.py RUN_ROOT [RUN_ROOT ...]
    scripts/commutability.py RUN_ROOT --matrix --windows
    scripts/commutability.py RUN_ROOT --json > out.json
    scripts/commutability.py RUN_ROOT --no-apply       # hunk only, fast

Exit status is 0 whenever the measurement ran, whatever it found. A run with
fewer than two measurable build items is reported as such and is not an error.
"""

from __future__ import annotations

import argparse
import fnmatch
import itertools
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"

# plimsoll/isolation.py:102, HARNESS_DOCUMENTS. Held as literals rather than
# imported: this tool must read runs written by older schema versions under a
# `.harness` state directory, where the package that wrote them is not the
# package in this tree.
HARNESS_DOCUMENTS = ("DEVLOG.md", "FINDINGS.md", "BLOCKED.md", "ASSUMPTIONS.md")

STATE_DIRNAMES = (".plimsoll", ".harness")

DEFAULT_DOC_SUFFIXES = (".md", ".rst", ".txt")

WHOLE_FILE = (0, 1 << 62)

_HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


# --------------------------------------------------------------------------
# git
# --------------------------------------------------------------------------


def git(root: str | Path, *args: str, binary: bool = False):
    """Run git in `root`. Read-only by construction: every caller passes a
    query. Raises on failure, because a git that cannot answer is not a
    measurement of zero."""
    proc = subprocess.run(["git", "-C", str(root), *args], capture_output=True)
    if proc.returncode != 0:
        raise RuntimeError(
            f"git {' '.join(args[:3])} in {root} exited {proc.returncode}: "
            + proc.stderr.decode("utf-8", "replace").strip()
        )
    return proc.stdout if binary else proc.stdout.decode("utf-8", "replace")


def git_ok(cwd: str | Path, *args: str) -> tuple[bool, str]:
    """Run git for its exit status. Used for `apply --check`, where failure is
    the answer rather than an error."""
    proc = subprocess.run(
        ["git", *args],
        cwd=str(cwd),
        capture_output=True,
    )
    return proc.returncode == 0, proc.stderr.decode("utf-8", "replace").strip()


# --------------------------------------------------------------------------
# diff parsing
# --------------------------------------------------------------------------


def unquote_path(raw: str) -> str:
    """git C-quotes a path containing unusual bytes. Undo it."""
    if not raw.startswith('"'):
        return raw
    return raw[1:-1].encode("ascii", "backslashreplace").decode("unicode_escape")


def split_diff(text: str) -> dict[str, str]:
    """A `git diff` into one chunk per path, keyed by the post-image path (the
    pre-image path for a deletion). Order is preserved by dict insertion."""
    chunks: dict[str, str] = {}
    current: list[str] | None = None
    path: str | None = None
    lines = text.splitlines(keepends=True)
    i = 0
    while i < len(lines):
        line = lines[i]
        if line.startswith("diff --git "):
            if current is not None and path is not None:
                chunks[path] = "".join(current)
            current = [line]
            path = _path_of_header(lines, i)
        elif current is not None:
            current.append(line)
        i += 1
    if current is not None and path is not None:
        chunks[path] = "".join(current)
    return chunks


def _path_of_header(lines: list[str], i: int) -> str:
    """The path a `diff --git` section is about. Read from the `+++ b/...`
    line where there is one (authoritative and unambiguous), falling back to
    `--- a/...` for a deletion, and to the header itself for a mode-only
    change that carries neither."""
    for line in lines[i + 1 : i + 12]:
        if line.startswith("diff --git "):
            break
        if line.startswith("+++ ") and not line.startswith("+++ /dev/null"):
            return unquote_path(line[4:].rstrip("\n"))[2:]
        if line.startswith("--- ") and not line.startswith("--- /dev/null"):
            return unquote_path(line[4:].rstrip("\n"))[2:]
    header = lines[i][len("diff --git ") :].rstrip("\n")
    half = len(header) // 2
    return unquote_path(header[:half].strip())[2:]


@dataclass(frozen=True)
class FileEdit:
    """What one item did to one file, reduced to pre-image line ranges."""

    path: str
    ranges: tuple[tuple[int, int], ...]
    new_file: bool = False
    deleted: bool = False
    binary: bool = False

    @property
    def whole_file(self) -> bool:
        return WHOLE_FILE in self.ranges


def parse_chunk(path: str, chunk: str) -> FileEdit:
    ranges: list[tuple[int, int]] = []
    new_file = deleted = binary = False
    for line in chunk.splitlines():
        if line.startswith("new file mode"):
            new_file = True
        elif line.startswith("deleted file mode"):
            deleted = True
        elif line.startswith("GIT binary patch") or line.startswith("Binary files "):
            binary = True
        else:
            m = _HUNK.match(line)
            if m:
                start = int(m.group(1))
                length = 1 if m.group(2) is None else int(m.group(2))
                # A pure insertion reports length 0 at the line it follows.
                # Widen it to one line so two insertions at the same point
                # still meet.
                ranges.append((start, start + max(length, 1)))
    if new_file or deleted or binary or not ranges:
        # A creation, a deletion, a binary blob and a mode-only change have no
        # usable pre-image geometry. Treat each as touching the whole file,
        # which is the pessimistic direction and the correct one: two items
        # creating the same path do collide.
        ranges = [WHOLE_FILE]
    return FileEdit(path, tuple(ranges), new_file, deleted, binary)


def parse_diff(text: str) -> dict[str, FileEdit]:
    return {p: parse_chunk(p, c) for p, c in split_diff(text).items()}


def ranges_overlap(a: tuple[int, int], b: tuple[int, int]) -> bool:
    return a[0] < b[1] and b[0] < a[1]


def collision_reason(ea: FileEdit, eb: FileEdit) -> str | None:
    """Why these two edits to one path cannot both land, or None if they can.

    The reason is reported rather than a bare boolean because the classes are
    not the same kind of evidence. `overlap` is two items editing the same
    lines and is the thing the design is about. `create-vs-edit` is an artefact
    of history: these items ran serially, so the second was authored against a
    tree in which the first had already created the file. From a shared base
    the second item would have had to create the file too, which is
    `both-create`, so it is still counted, but a reader deciding whether the
    checklist was badly shaped should be able to see which it was.
    """
    if ea.binary or eb.binary:
        return "binary"
    if ea.deleted or eb.deleted:
        return "delete"
    if ea.new_file and eb.new_file:
        return "both-create"
    if ea.new_file or eb.new_file:
        return "create-vs-edit"
    if ea.whole_file or eb.whole_file:
        return "mode-or-empty"
    if any(ranges_overlap(ra, rb) for ra in ea.ranges for rb in eb.ranges):
        return "overlap"
    return None


def hunk_collisions(
    a: dict[str, FileEdit], b: dict[str, FileEdit]
) -> dict[str, str]:
    """The paths on which these two footprints meet closely enough that landing
    one would make the other fail to apply, each with its reason."""
    out: dict[str, str] = {}
    for path in sorted(set(a) & set(b)):
        reason = collision_reason(a[path], b[path])
        if reason:
            out[path] = reason
    return out


# --------------------------------------------------------------------------
# apply probe
# --------------------------------------------------------------------------


class BaseTree:
    """A base tree, materialised on demand into throwaway directories.

    Held as a tar produced by `git archive`, so the run root is read once and
    never again, and never written to.
    """

    def __init__(self, root: str | Path, tree_ish: str):
        self.tree_ish = tree_ish
        self._tar = git(root, "archive", "--format=tar", tree_ish, binary=True)

    def extract_to(self, dest: str | Path) -> Path:
        dest = Path(dest)
        dest.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            ["tar", "-x", "-C", str(dest)], input=self._tar, check=True,
            capture_output=True,
        )
        return dest


def _apply(tree: Path, diff: str, check: bool) -> tuple[bool, str]:
    if not diff.strip():
        return True, ""
    with tempfile.NamedTemporaryFile(
        "w", suffix=".diff", delete=False, dir=str(tree.parent)
    ) as fh:
        fh.write(diff)
        patch = fh.name
    try:
        args = ["apply", "--binary", "--whitespace=nowarn"]
        if check:
            args.append("--check")
        return git_ok(tree, *args, patch)
    finally:
        os.unlink(patch)


def apply_verdict(base: BaseTree, first: str, second: str, scratch: Path) -> str:
    """'clean', 'collide' or 'unmeasurable' for landing `first` then `second`.

    `unmeasurable` means the question was not asked, not that the answer was
    no: either `second` will not apply to this base on its own (so it depends
    on state that landed between the two items) or `first` will not, which
    should not happen and is reported the same way rather than silently.
    """
    control = base.extract_to(scratch / "control")
    ok, _ = _apply(control, second, check=True)
    shutil.rmtree(control, ignore_errors=True)
    if not ok:
        return "unmeasurable"

    landed = base.extract_to(scratch / "landed")
    try:
        ok, _ = _apply(landed, first, check=False)
        if not ok:
            return "unmeasurable"
        ok, _ = _apply(landed, second, check=True)
        return "clean" if ok else "collide"
    finally:
        shutil.rmtree(landed, ignore_errors=True)


def pair_apply_verdict(
    base_a: BaseTree, diff_a: str, base_b: BaseTree, diff_b: str, scratch: Path
) -> str:
    """Symmetric verdict: these two cannot both land if either order breaks.

    Both bases are offered because the earlier item's base is the only tree
    both diffs could plausibly have been written against, but a caller
    measuring an unordered pair should not have to know which is earlier.
    """
    forward = apply_verdict(base_a, diff_a, diff_b, scratch / "fwd")
    if forward == "collide":
        return "collide"
    reverse = apply_verdict(base_a, diff_b, diff_a, scratch / "rev")
    if reverse == "collide":
        return "collide"
    if "clean" in (forward, reverse):
        return "clean"
    return "unmeasurable"


# --------------------------------------------------------------------------
# run facts
# --------------------------------------------------------------------------


@dataclass
class Item:
    id: str
    ordinal: int
    kind: str
    state: str
    boundary: str | None = None  # last commit.made sha
    base: str | None = None
    window: list[tuple[str, str]] = field(default_factory=list)
    files: dict[str, FileEdit] = field(default_factory=dict)
    chunks: dict[str, str] = field(default_factory=dict)


@dataclass
class RunFacts:
    root: Path
    run_id: str
    started_at: int
    items: list[Item]
    preamble: str | None
    notes: list[str] = field(default_factory=list)


def find_state_db(root: Path) -> Path:
    for name in STATE_DIRNAMES:
        candidate = root / name / "state.db"
        if candidate.exists():
            return candidate
    raise FileNotFoundError(
        f"no {' or '.join(n + '/state.db' for n in STATE_DIRNAMES)} under {root}"
    )


def open_readonly_copy(db_path: Path, scratch: Path) -> sqlite3.Connection:
    """Copy the database, then open the copy.

    A run root may be evidence for a comparison. Opening its database in place
    can create -wal and -shm files beside it even for reads, so it is never
    opened in place.
    """
    scratch.mkdir(parents=True, exist_ok=True)
    dest = scratch / "state.db"
    shutil.copy2(db_path, dest)
    for suffix in ("-wal", "-shm"):
        side = Path(str(db_path) + suffix)
        if side.exists():
            shutil.copy2(side, Path(str(dest) + suffix))
    return sqlite3.connect(str(dest))


def load_run(root: Path, scratch: Path) -> RunFacts:
    db = open_readonly_copy(find_state_db(root), scratch / "db")
    try:
        run_row = db.execute("select id, started_at from run").fetchone()
        if run_row is None:
            raise ValueError(f"{root}: the database holds no run row")
        run_id, started_at = run_row
        items = [
            Item(id=r[0], ordinal=r[1], kind=r[2], state=r[3])
            for r in db.execute(
                "select id, ordinal, kind, state from item order by ordinal"
            )
        ]
        commits: dict[str, list[str]] = {}
        for item_id, data in db.execute(
            "select item_id, data from event where type='commit.made'"
        ):
            sha = json.loads(data).get("sha")
            if item_id and sha:
                commits.setdefault(item_id, []).append(sha)
    finally:
        db.close()

    order = {
        sha: i
        for i, sha in enumerate(
            git(root, "rev-list", "--first-parent", "--reverse", "HEAD").split()
        )
    }
    notes: list[str] = []
    for item in items:
        shas = [s for s in commits.get(item.id, []) if s in order]
        missing = [s for s in commits.get(item.id, []) if s not in order]
        if missing:
            notes.append(
                f"{item.id}: {len(missing)} recorded commit(s) are not on HEAD's "
                "first-parent history and were ignored"
            )
        if shas:
            item.boundary = max(shas, key=lambda s: order[s])

    preamble = None
    for sha in order:
        subject = git(root, "log", "-1", "--format=%s", sha).strip()
        if subject.startswith(f"{run_id}: spec, assumptions and frozen checklist"):
            preamble = sha
            break

    boundaries = sorted(
        (i for i in items if i.boundary), key=lambda i: order[i.boundary]
    )
    for n, item in enumerate(boundaries):
        if n:
            item.base = boundaries[n - 1].boundary
        elif preamble:
            item.base = preamble
        else:
            item.base = EMPTY_TREE
            notes.append(
                "no preamble commit found; the first item's base is the empty tree, "
                "so any pre-existing file it edited counts as its own creation"
            )
    return RunFacts(root, run_id, started_at, items, preamble, notes)


# --------------------------------------------------------------------------
# measurement
# --------------------------------------------------------------------------


def is_doc(path: str, doc_suffixes: tuple[str, ...]) -> bool:
    return path.lower().endswith(doc_suffixes)


def excluded(path: str, globs: tuple[str, ...]) -> bool:
    return any(fnmatch.fnmatch(path, g) for g in globs)


def item_diff(
    root: Path, base: str, head: str, exclude: tuple[str, ...]
) -> str:
    args = [
        "diff",
        "--no-renames",
        "--binary",
        "--no-color",
        "--unified=3",
        base,
        head,
    ]
    if exclude:
        args.append("--")
        args.append(".")
        args.extend(f":(exclude,top){p}" for p in exclude)
    return git(root, *args)


def window_commits(root: Path, base: str, head: str) -> list[tuple[str, str]]:
    if base == EMPTY_TREE:
        spec = head
    else:
        spec = f"{base}..{head}"
    out = git(root, "log", "--first-parent", "--reverse", "--format=%h%x00%s", spec)
    rows = []
    for line in out.splitlines():
        if "\0" in line:
            sha, subject = line.split("\0", 1)
            rows.append((sha, subject))
    return rows


@dataclass
class View:
    name: str
    pairs_total: int = 0
    hunk_collisions: int = 0
    apply_collisions: int = 0
    apply_clean: int = 0
    apply_unmeasurable: int = 0
    drivers: dict[str, int] = field(default_factory=dict)
    reasons: dict[str, int] = field(default_factory=dict)
    grid: dict[tuple[int, int], str] = field(default_factory=dict)
    disagreements: list[tuple[str, str, str, str]] = field(default_factory=list)

    @property
    def apply_coupled(self) -> int:
        """Upper bound on conflict from the apply probe.

        On serial history a genuine conflict shows up as a diff that will not
        travel back to the earlier base, so it is counted here and not in
        `apply_collisions`. See the module docstring.
        """
        return self.apply_collisions + self.apply_unmeasurable


@dataclass
class RunResult:
    run_id: str
    label: str
    root: str
    items: list[Item]
    build_total: int
    views: dict[str, View]
    notes: list[str]
    ran_apply: bool


def measure_run(
    root: Path,
    scratch: Path,
    doc_suffixes: tuple[str, ...] = DEFAULT_DOC_SUFFIXES,
    include_harness_docs: bool = False,
    do_apply: bool = True,
    exclude_globs: tuple[str, ...] = (),
) -> RunResult:
    facts = load_run(root, scratch)
    exclude = () if include_harness_docs else HARNESS_DOCUMENTS
    build_total = sum(1 for i in facts.items if i.kind == "build")
    measured = [i for i in facts.items if i.kind == "build" and i.boundary]

    for item in measured:
        text = item_diff(root, item.base, item.boundary, exclude)
        chunks = split_diff(text)
        item.chunks = {
            p: c for p, c in chunks.items() if not excluded(p, exclude_globs)
        }
        item.files = {p: parse_chunk(p, c) for p, c in item.chunks.items()}
        item.window = window_commits(root, item.base, item.boundary)

    views = {
        "all": View("all files"),
        "code": View("code only"),
        "doc": View("documents only"),
    }

    def keep(path: str, view: str) -> bool:
        if view == "all":
            return True
        doc = is_doc(path, doc_suffixes)
        return not doc if view == "code" else doc

    bases: dict[str, BaseTree] = {}

    def base_tree(item: Item) -> BaseTree:
        if item.base not in bases:
            bases[item.base] = BaseTree(root, item.base)
        return bases[item.base]

    for a, b in itertools.combinations(measured, 2):
        for name, view in views.items():
            fa = {p: e for p, e in a.files.items() if keep(p, name)}
            fb = {p: e for p, e in b.files.items() if keep(p, name)}
            view.pairs_total += 1
            hits = hunk_collisions(fa, fb)
            if hits:
                view.hunk_collisions += 1
                for path, reason in hits.items():
                    view.drivers[path] = view.drivers.get(path, 0) + 1
                    view.reasons[reason] = view.reasons.get(reason, 0) + 1

            verdict = None
            if do_apply:
                # Restricted to the paths the pair shares. Two diffs can only
                # collide on a path both touch, and restricting is what makes
                # the test pairwise: an unrestricted diff from a late item
                # almost never applies to an early item's base, because it
                # depends on files the items between them created, and that
                # failure says nothing about this pair. On the shared paths the
                # question is exactly the pair's own.
                shared = set(fa) & set(fb)
                if not shared:
                    verdict = "clean"
                else:
                    da = "".join(c for p, c in a.chunks.items() if p in shared)
                    dbb = "".join(c for p, c in b.chunks.items() if p in shared)
                    pair_scratch = (
                        scratch / "apply" / f"{a.ordinal}-{b.ordinal}-{name}"
                    )
                    verdict = pair_apply_verdict(
                        base_tree(a), da, base_tree(b), dbb, pair_scratch
                    )
                    shutil.rmtree(pair_scratch, ignore_errors=True)
                if verdict == "collide":
                    view.apply_collisions += 1
                elif verdict == "clean":
                    view.apply_clean += 1
                else:
                    view.apply_unmeasurable += 1
                if verdict != "unmeasurable":
                    hunk_says = "collide" if hits else "clean"
                    if hunk_says != verdict:
                        view.disagreements.append(
                            (a.id, b.id, hunk_says, verdict)
                        )
            marks = {"collide": "X", "clean": ".", "unmeasurable": "?"}
            view.grid[(a.ordinal, b.ordinal)] = ("X" if hits else ".") + (
                "" if verdict is None else marks[verdict]
            )

    return RunResult(
        run_id=facts.run_id,
        label=root.name,
        root=str(root),
        items=measured,
        build_total=build_total,
        views=views,
        notes=facts.notes,
        ran_apply=do_apply,
    )


# --------------------------------------------------------------------------
# reporting
# --------------------------------------------------------------------------


def pct(n: int, d: int) -> str:
    return "   n/a" if not d else f"{100.0 * n / d:5.1f}%"


def format_report(res: RunResult, matrix: bool, windows: bool) -> str:
    out: list[str] = []
    w = out.append
    n = len(res.items)
    pairs = n * (n - 1) // 2
    w(f"=== {res.run_id}  ({res.label})")
    w(f"    root: {res.root}")
    w(
        f"    build items measured: {n} of {res.build_total} in the checklist"
        f"   pairs: {pairs}"
    )
    for note in res.notes:
        w(f"    note: {note}")
    if n < 2:
        w("    fewer than two build items reached a commit; no pair to measure.")
        return "\n".join(out)

    w("")
    w("    hunk overlap (pessimistic; the measure PARALLEL-BUILD.md §3 used)")
    for key in ("all", "code", "doc"):
        v = res.views[key]
        w(
            f"      {v.name:<18} {v.hunk_collisions:>4} / {v.pairs_total:<4}"
            f"  {pct(v.hunk_collisions, v.pairs_total)}"
        )
    if res.ran_apply:
        w("")
        w("    git apply --check on the paths each pair shares, as a bracket:")
        w("      lower = git apply refused; upper = refused + not portable to the")
        w("      earlier base, which is where a serial history puts real conflict")
        for key in ("all", "code", "doc"):
            v = res.views[key]
            w(
                f"      {v.name:<18} {v.apply_collisions:>4} .. {v.apply_coupled:<4}"
                f" of {v.pairs_total:<4}"
                f"  {pct(v.apply_collisions, v.pairs_total)} .."
                f" {pct(v.apply_coupled, v.pairs_total)}"
            )
        dis = sum(len(v.disagreements) for v in res.views.values())
        if dis:
            w("")
            w(f"    the two tests disagree on {dis} pair-view(s):")
            for key in ("all", "code", "doc"):
                for a, b, h, ap in res.views[key].disagreements:
                    w(f"      {key:<5} {a} x {b}: hunk={h} apply={ap}")

    for key in ("all", "code"):
        drivers = res.views[key].drivers
        if not drivers:
            continue
        w("")
        w(f"    collision drivers, {res.views[key].name} (pairs each file puts into collision)")
        for path, count in sorted(drivers.items(), key=lambda kv: (-kv[1], kv[0]))[:12]:
            w(f"      {count:>4}  {path}")
        reasons = res.views[key].reasons
        w("      by reason: " + ", ".join(
            f"{r}={n}" for r, n in sorted(reasons.items(), key=lambda kv: -kv[1])
        ))

    w("")
    w("    per item: ordinal, id, files touched (code/doc), window commits")
    for item in res.items:
        code = sum(1 for p in item.files if not is_doc(p, DEFAULT_DOC_SUFFIXES))
        doc = len(item.files) - code
        w(
            f"      {item.ordinal:>3}  {item.id}  {len(item.files):>3} files"
            f"  ({code} code, {doc} doc)  {len(item.window)} commits"
        )
        if windows:
            for sha, subject in item.window:
                w(f"           {sha}  {subject[:96]}")

    if matrix:
        for key in ("all", "code"):
            w("")
            legend = (
                "hunk"
                if not res.ran_apply
                else "hunk+apply (. clean, X collide, ? not portable)"
            )
            w(f"    matrix, {res.views[key].name}, {legend}")
            ords = [i.ordinal for i in res.items]
            width = max(2, max(len(str(o)) for o in ords)) + 1
            head = "         " + "".join(f"{o:>{width + 2}}" for o in ords)
            w(head)
            for a in ords:
                cells = []
                for b in ords:
                    if a == b:
                        cells.append("-")
                    else:
                        lo, hi = (a, b) if a < b else (b, a)
                        cells.append(res.views[key].grid.get((lo, hi), "?"))
                w(f"      {a:>3}  " + "".join(f"{c:>{width + 2}}" for c in cells))
    return "\n".join(out)


def format_summary(results: list[RunResult]) -> str:
    """One table over every run measured. This is the stage-0 answer.

    Kept separate from the per-run reports and printed under them, because the
    thing PARALLEL-BUILD.md's falsifiable condition asks is whether a *second*
    checklist behaves like the first. An average would hide that; the per-run
    rows are the evidence and the total is only a convenience.
    """
    out: list[str] = []
    w = out.append
    head = (
        f"{'run':<20}{'items':>6}{'pairs':>7}{'hunk all':>10}"
        f"{'hunk code':>11}{'apply code':>14}{'apply all':>14}"
    )
    w("=== summary over every run measured")
    w("    " + head)
    w("    " + "-" * len(head))
    totals = {k: [0, 0, 0] for k in ("all", "code")}
    items = pairs = 0
    for res in sorted(results, key=lambda r: -len(r.items)):
        if len(res.items) < 2:
            continue
        items += len(res.items)
        pairs += res.views["all"].pairs_total
        for key in totals:
            v = res.views[key]
            totals[key][0] += v.hunk_collisions
            totals[key][1] += v.apply_collisions
            totals[key][2] += v.apply_coupled
        code, alls = res.views["code"], res.views["all"]
        cb = f"{code.apply_collisions}..{code.apply_coupled}"
        ab = f"{alls.apply_collisions}..{alls.apply_coupled}"
        w(
            f"    {res.label:<20}{len(res.items):>6}{alls.pairs_total:>7}"
            f"{alls.hunk_collisions:>10}{code.hunk_collisions:>11}"
            f"{cb:>14}{ab:>14}"
        )
    w("    " + "-" * len(head))
    code_bracket = "{}..{}".format(totals["code"][1], totals["code"][2])
    all_bracket = "{}..{}".format(totals["all"][1], totals["all"][2])
    w(
        f"    {'TOTAL':<20}{items:>6}{pairs:>7}"
        f"{totals['all'][0]:>10}{totals['code'][0]:>11}"
        f"{code_bracket:>14}{all_bracket:>14}"
    )
    if pairs:
        w("")
        w(
            f"    code collision rate  : {totals['code'][0]}/{pairs} = "
            f"{pct(totals['code'][0], pairs).strip()} by hunk overlap, "
            f"{pct(totals['code'][1], pairs).strip()} to "
            f"{pct(totals['code'][2], pairs).strip()} by apply"
        )
        w(
            f"    with-ledger rate     : {totals['all'][0]}/{pairs} = "
            f"{pct(totals['all'][0], pairs).strip()} by hunk overlap, "
            f"{pct(totals['all'][1], pairs).strip()} to "
            f"{pct(totals['all'][2], pairs).strip()} by apply"
        )
        w(
            "    PARALLEL-BUILD.md stage 0 stops the plan if these two are near"
            " each other."
        )
    return "\n".join(out)


def to_json(res: RunResult) -> dict:
    return {
        "run_id": res.run_id,
        "label": res.label,
        "root": res.root,
        "build_items_in_checklist": res.build_total,
        "build_items_measured": len(res.items),
        "pairs": len(res.items) * (len(res.items) - 1) // 2,
        "notes": res.notes,
        "items": [
            {
                "ordinal": i.ordinal,
                "id": i.id,
                "base": i.base,
                "boundary": i.boundary,
                "files": sorted(i.files),
                "window": [{"sha": s, "subject": t} for s, t in i.window],
            }
            for i in res.items
        ],
        "views": {
            k: {
                "name": v.name,
                "pairs": v.pairs_total,
                "hunk_collisions": v.hunk_collisions,
                "apply_collisions": v.apply_collisions,
                "apply_clean": v.apply_clean,
                "apply_unmeasurable": v.apply_unmeasurable,
                "apply_coupled_upper_bound": v.apply_coupled,
                "drivers": v.drivers,
                "reasons": v.reasons,
                "disagreements": [
                    {"a": a, "b": b, "hunk": h, "apply": ap}
                    for a, b, h, ap in v.disagreements
                ],
            }
            for k, v in res.views.items()
        },
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="commutability.py",
        description=__doc__.split("\n")[0],
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    ap.add_argument("run_root", nargs="+", help="a run root, or several")
    ap.add_argument("--no-apply", action="store_true", help="hunk overlap only")
    ap.add_argument("--matrix", action="store_true", help="print the pair grid")
    ap.add_argument(
        "--windows", action="store_true", help="print every commit in each item's window"
    )
    ap.add_argument("--json", action="store_true", help="machine-readable output")
    ap.add_argument(
        "--include-harness-docs",
        action="store_true",
        help="count DEVLOG.md, FINDINGS.md, BLOCKED.md and ASSUMPTIONS.md",
    )
    ap.add_argument(
        "--doc-suffix",
        action="append",
        default=None,
        help="a suffix that makes a path a document, repeatable "
        f"(default: {' '.join(DEFAULT_DOC_SUFFIXES)})",
    )
    ap.add_argument(
        "--exclude",
        action="append",
        default=None,
        metavar="GLOB",
        help="drop paths matching GLOB from every diff, repeatable. Nothing is "
        "excluded by default: a run that committed its own __pycache__ should "
        "show that in the drivers table before anyone decides to discount it.",
    )
    args = ap.parse_args(argv)
    doc_suffixes = tuple(args.doc_suffix) if args.doc_suffix else DEFAULT_DOC_SUFFIXES
    exclude_globs = tuple(args.exclude or ())

    results = []
    failures = []
    with tempfile.TemporaryDirectory(prefix="commutability-") as tmp:
        for n, raw in enumerate(args.run_root):
            root = Path(raw).expanduser().resolve()
            try:
                results.append(
                    measure_run(
                        root,
                        Path(tmp) / f"run{n}",
                        doc_suffixes=doc_suffixes,
                        include_harness_docs=args.include_harness_docs,
                        do_apply=not args.no_apply,
                        exclude_globs=exclude_globs,
                    )
                )
            except Exception as exc:  # noqa: BLE001 - a run that cannot be read is a finding
                failures.append((str(root), f"{type(exc).__name__}: {exc}"))

    if args.json:
        print(
            json.dumps(
                {
                    "runs": [to_json(r) for r in results],
                    "unreadable": [{"root": r, "reason": m} for r, m in failures],
                },
                indent=2,
            )
        )
    else:
        for res in results:
            print(format_report(res, args.matrix, args.windows))
            print()
        if sum(1 for r in results if len(r.items) >= 2) > 1:
            print(format_summary(results))
            print()
        if failures:
            print("=== runs that could not be measured")
            for root, reason in failures:
                print(f"    {root}\n        {reason}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
