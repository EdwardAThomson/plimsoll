"""Structural code context: a bounded, ranked map of the tree a step works in.

`evidence/comparison/COMPARISON.md` axis 19 records the gap this closes:
*"Nothing in plimsoll indexes the repository. A step's orientation to the
codebase is prose in a single free-text field, and the payload holds no index
of any kind."* That free-text field is ``repo._orientation``, which is a ``git
ls-files`` and nothing more, so a step working on one file is handed the names
of every other file and no reason to prefer any of them.

**The one property everything here is built around: the map is a pure function
of the tree.** No clock, no randomness, no network, no model call, no
environment read. Same bytes on disk in, same bytes of map out, in this
process or a fresh one. That is not a nicety. Axis 19's own closing sentence
is that the gap "is the reverse face of axis 4", the closed payload: a step
receives a fixed payload and nothing else, which is what makes an attempt
reproducible. A map whose content depended on when it was built would put a
moving value inside the one structure this project keeps still, so the map is
built to be pinnable exactly like every other pinned field, or it is not built.

Two consequences of that rule, both visible in the code below:

- **Nothing is iterated in the order a set or a dict happened to hold it.**
  Every collection that reaches the output is sorted first, by a key that is a
  string or an integer. A repository whose map changed with ``PYTHONHASHSEED``
  would satisfy every other test here and still be wrong, which is why the
  determinism control runs a build in a fresh interpreter and compares bytes.
- **No PageRank.** Aider's map ranks by graph centrality over a float-valued
  eigenvector iteration, and that is the better ranking. It is also a float
  sort key, and two files whose scores differ in the last bits would order by
  whichever way the arithmetic fell. The ranking here is integer throughout
  (see ``_rank``), and ties break on the path, so the order is decided by
  values that cannot drift.

**What this reads is Python, and the limit is the point of saying so.**
``pyproject.toml`` declares ``dependencies = []``. The stdlib parses Python and
nothing else, so symbols come from ``ast`` and exist for ``.py`` files only.
Everything else in the tree reaches the map as a path, a size and a directory
count, with no symbol, no summary and no claim to have been understood. This
follows `docs/LATER.md`'s newest entry, "The bytecode exclusion covers Python
and nothing else", which fixed a real failure for Python and filed the
generality it did not have rather than implying one. Concretely, on a Node or
a Rust target:

- the symbol tiers are empty, and the header says so in a sentence rather than
  leaving an empty section to be read as "this repository has no structure";
- the import graph has no edges, so the centrality ranking degrades to nothing
  and the map falls back to directory shape and size;
- the declared-scope tier still works, because scope patterns are paths and
  paths are language-neutral.

**The ranking signal this harness has and aider does not** is the item's own
declared scope (``item_scope`` rows, `plimsoll/scope.py`). A map for an item
that declared ``filters/`` does not have to guess what the step is about. The
tiers below are, in order: the files in declared scope, what those files
import, what imports those files, then everything else by how many repository
modules import it. An item that declared no scope has no first tier and falls
straight to centrality, which is honest and worse, and the header says which
of the two happened.

**The budget is a hard character bound on the whole rendered section**
(``BUDGET_CHARS``). Every character here is pinned context and is therefore
re-billed on every step of every attempt of every item (SPEC.md §4, §5), so a
map that grew with the repository would make the largest targets the most
expensive to orient in. What exceeds the bound is dropped from the lowest tier
up and *counted*: each section heading carries "N of M", and a footer names
the total left out. "It truncates somehow", discovered in the field, is the
failure this project keeps filing; a map that quietly showed nine of ninety
files would read exactly like a repository with nine files.
"""

from __future__ import annotations

import ast
import sqlite3
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from plimsoll import isolation, scope

# The hard bound on the rendered section, in characters.
#
# Roughly 1,500 tokens at the usual four-characters-a-token rule of thumb.
# It is paid on PREPARE and EXECUTE, two of an attempt's three steps (COMMIT
# is not shown the map; see `payload.StepPayload._repo_map_block`), so a
# ten-item closed run with no retries pays about 30k input tokens for it. At
# `live_backend.PRICES_PER_MTOK`'s $5/Mtok for the default model that is about
# $0.15 a run, and a fifty-item run with retries lands near $1.
#
# Chosen against what it competes with rather than in the abstract. The rest
# of the pinned set for a real item renders at two to four thousand characters,
# and `RETRY_OUTPUT_CHARS` (2,000) is what a *failing verify's own output* is
# worth in the same budget. A map that outweighed the failing output of the
# check the step has to satisfy would be mis-ranked against the rest of the
# prompt, and one much smaller than it could not carry more than a handful of
# files. This sits at three times the retry slice and below the combined
# weight of everything else pinned.
BUDGET_CHARS = 6000

# A file bigger than this is listed, never parsed. Generated Python (a large
# table, a compiled grammar, a vendored blob) is exactly the file whose symbols
# are least worth a step's attention and most expensive to extract, and an
# `ast.parse` of a multi-megabyte module inside payload assembly is a stall
# nobody would attribute to the map.
MAX_PARSE_BYTES = 1 << 20

# Top-level declarations listed for one file, and methods listed for one class.
# A module with two hundred functions would otherwise spend the whole budget
# proving it is large, which the size already says.
MAX_SYMBOLS_PER_FILE = 10
MAX_METHODS_PER_CLASS = 6

# Where a one-line summary is cut. Module docstrings in this codebase open with
# a full sentence and often run past a hundred characters.
MAX_SUMMARY_CHARS = 110

# How many directories the language-neutral shape section may name.
MAX_SHAPE_ROWS = 12

# Names listed for one file in the two neighbour tiers, where a file gets one
# line. Smaller than `MAX_SYMBOLS_PER_FILE` on purpose: the point of a
# neighbour is that it exists and roughly what it holds, not its interface.
MAX_BRIEF_NAMES = 5

# How many entries each tier may contribute, before the character budget is
# consulted at all.
#
# Two limits, not one, and they do different jobs. The budget below is a hard
# bound on the whole section; these are what stop one tier eating it. Without
# them a file imported by forty test modules fills the map with test modules
# and the "elsewhere in this tree" tier, which is the only orientation an
# unscoped item gets, renders as three files out of a hundred and thirty. Both
# limits are disclosed the same way: a heading that says "N of M shown", so a
# tier cut by the entry cap is as visible as one cut by the budget.
MAX_FOCUS_ENTRIES = 12
MAX_NEIGHBOUR_ENTRIES = 8
MAX_REST_ENTRIES = 20

_PY_SUFFIX = ".py"


@dataclass(frozen=True)
class FileFacts:
    """What static reading established about one tracked file.

    ``unread`` is empty when the file was parsed. When it is not, it is the
    reason, and it is rendered: a Python file that failed to parse must not
    render as a Python file with no declarations in it, because those are
    different facts and only one of them is about the code.
    """

    path: str
    size: int
    summary: str = ""
    symbols: tuple[str, ...] = ()
    symbols_total: int = 0
    imports: tuple[str, ...] = ()  # repo-relative paths, sorted
    unread: str = ""

    @property
    def is_python(self) -> bool:
        return self.path.endswith(_PY_SUFFIX)


def focus_patterns(conn: sqlite3.Connection, item_id: str) -> tuple[str, ...]:
    """This item's declared scope, as patterns the map's first tier matches on.

    The one database read in this module, kept apart from the builder for the
    reason `plimsoll/scope.py` keeps its own apart: everything else here is a
    pure function of the tree, and a test of the ranking should not need a
    schema.

    A parallel item's part directory is added as a directory grant. It is the
    one place that item may write (`plimsoll/isolation.py`), so it is its
    declared scope in every sense the ranking cares about, whether or not the
    checklist also wrote patterns for it.
    """
    patterns = list(scope.item_patterns(conn, item_id))
    if isolation.is_parallel(conn, item_id):
        grant = isolation.part_pathspec(item_id) + "/"
        if grant not in patterns:
            patterns.append(grant)
    return tuple(patterns)


def build_map(
    root: Path,
    paths: Iterable[str],
    *,
    scope_patterns: Iterable[str] = (),
    budget: int = BUDGET_CHARS,
) -> str:
    """The rendered ``## Repository map`` section, or ``""`` for an empty tree.

    ``paths`` are repo-relative POSIX paths, normally the tracked file list
    (`repo.tracked_files`). They are sorted and de-duplicated here rather than
    trusted, because the ranking's tie-break is the path and a caller that
    handed over a set would otherwise decide the output.

    Reads files under ``root`` and nothing else, and never reads a file it
    will not parse: a non-Python file contributes its size and no bytes.

    The result is at most ``budget`` characters for any budget that can hold
    the header and the footer, which is every budget a caller would set. Below
    that there is nothing left to drop, and the honest minimum is returned over
    the bound rather than a string cut mid-sentence; `_render` says so where it
    happens.
    """
    ordered = tuple(sorted({str(p) for p in paths if str(p)}))
    if not ordered:
        return ""
    facts = tuple(_read(Path(root), path) for path in ordered)
    by_path = {f.path: f for f in facts}
    edges = _resolve_imports(facts)
    for path, imported in edges.items():
        by_path[path] = _with_imports(by_path[path], imported)
    facts = tuple(by_path[p] for p in ordered)
    return _render(facts, tuple(scope_patterns), budget)


# ---------------------------------------------------------------------------
# Reading one file
# ---------------------------------------------------------------------------


def _read(root: Path, path: str) -> FileFacts:
    """Static facts about one file. Never raises; a failure becomes ``unread``.

    A tracked path can be absent from disk (deleted and not yet committed) and
    a Python file can be unparseable. Both are ordinary states of a tree an
    agent is mid-way through editing, and neither is a reason for payload
    assembly to fail.
    """
    target = root / path
    # Size first, and for anything this map will not parse that is the whole
    # of the read. A run root can hold a hundred megabytes of recorded evidence
    # or a vendored binary, and payload assembly must not pull one into memory
    # to learn a number ``stat`` already has.
    try:
        size = target.stat().st_size
    except OSError:
        return FileFacts(path=path, size=0, unread="not on disk")
    if not path.endswith(_PY_SUFFIX):
        return FileFacts(path=path, size=size)
    if size > MAX_PARSE_BYTES:
        return FileFacts(
            path=path,
            size=size,
            unread=f"over the {MAX_PARSE_BYTES // 1024} kB parse cap",
        )
    try:
        data = target.read_bytes()
    except OSError:
        return FileFacts(path=path, size=size, unread="not on disk")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return FileFacts(path=path, size=size, unread="not valid UTF-8")
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError, RecursionError) as exc:
        line = getattr(exc, "lineno", None)
        where = f" at line {line}" if isinstance(line, int) else ""
        return FileFacts(path=path, size=size, unread=f"does not parse{where}")
    declared = _declarations(tree)
    return FileFacts(
        path=path,
        size=size,
        summary=_summary(tree),
        symbols=declared[:MAX_SYMBOLS_PER_FILE],
        symbols_total=len(declared),
        imports=_imported_names(tree, path),
    )


def _summary(tree: ast.Module) -> str:
    """The module docstring's first line, cut to one budgeted length."""
    doc = ast.get_docstring(tree, clean=True) or ""
    first = doc.strip().split("\n", 1)[0].strip()
    if len(first) > MAX_SUMMARY_CHARS:
        return first[: MAX_SUMMARY_CHARS - 3].rstrip() + "..."
    return first


def _declarations(tree: ast.Module) -> tuple[str, ...]:
    """Top-level declarations, rendered, in source order.

    Source order rather than alphabetical: it is already deterministic, and it
    is the order the file itself puts them in, which usually means something.
    """
    out: list[str] = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            out.append(f"def {node.name}({_params(node.args)})")
        elif isinstance(node, ast.ClassDef):
            out.append(_class(node))
    return tuple(out)


def _class(node: ast.ClassDef) -> str:
    methods = [
        child.name
        for child in node.body
        if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef))
    ]
    head = f"class {node.name}"
    if not methods:
        return head
    shown = ", ".join(methods[:MAX_METHODS_PER_CLASS])
    extra = len(methods) - MAX_METHODS_PER_CLASS
    if extra > 0:
        shown += f", +{extra} more"
    return f"{head}: {shown}"


def _params(args: ast.arguments) -> str:
    """Parameter names, with a bare ``=...`` where a default sits.

    Names only. Annotations and default *expressions* are where a signature
    gets long, and a step that needs either can read the file; what the map is
    for is knowing the file is worth reading.
    """
    positional = list(getattr(args, "posonlyargs", [])) + list(args.args)
    defaults = list(args.defaults)
    first_defaulted = len(positional) - len(defaults)
    out = [
        f"{a.arg}=..." if i >= first_defaulted else a.arg
        for i, a in enumerate(positional)
    ]
    if args.vararg is not None:
        out.append(f"*{args.vararg.arg}")
    elif args.kwonlyargs:
        out.append("*")
    for i, a in enumerate(args.kwonlyargs):
        out.append(f"{a.arg}=..." if args.kw_defaults[i] is not None else a.arg)
    if args.kwarg is not None:
        out.append(f"**{args.kwarg.arg}")
    return ", ".join(out)


# ---------------------------------------------------------------------------
# The import graph
# ---------------------------------------------------------------------------


def _imported_names(tree: ast.Module, path: str) -> tuple[str, ...]:
    """Dotted names this module imports, absolute, sorted and de-duplicated.

    Relative imports are made absolute against the importing file's own
    package, so ``from . import isolation`` inside ``plimsoll/repo.py``
    resolves the same way ``from plimsoll import isolation`` does.

    Only ``import``/``from`` statements anywhere in the tree, including inside
    functions and ``if TYPE_CHECKING`` blocks. A deferred import is still an
    edge: it says this module depends on that one, which is the whole of what
    the ranking wants to know.
    """
    names: set[str] = set()
    package = _package_of(path)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                names.add(alias.name)
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            if node.level:
                parts = package.split(".") if package else []
                keep = len(parts) - (node.level - 1)
                if keep < 0:
                    continue
                prefix = ".".join(parts[:keep])
                base = f"{prefix}.{base}" if base and prefix else (prefix or base)
            if not base:
                continue
            aliased = [a.name for a in node.names if a.name != "*"]
            if not aliased:
                names.add(base)
            for alias in aliased:
                # The specific name only. ``_longest_match`` walks prefixes, so
                # ``from plimsoll import isolation`` still finds the package
                # when there is no ``plimsoll/isolation.py`` to find. Adding
                # ``plimsoll`` here as well would give every such import an
                # edge into ``plimsoll/__init__.py`` on top of the real one,
                # and an empty package ``__init__`` would come out as the most
                # central file in the tree because a hundred modules name it on
                # their way somewhere else.
                names.add(f"{base}.{alias}")
    return tuple(sorted(names))


def _package_of(path: str) -> str:
    """The dotted package a file lives in. ``''`` at the repository root."""
    parent = path.rsplit("/", 1)[0] if "/" in path else ""
    return parent.replace("/", ".")


def _module_name(path: str) -> str:
    """``a/b/c.py`` -> ``a.b.c``; ``a/b/__init__.py`` -> ``a.b``."""
    stem = path[: -len(_PY_SUFFIX)]
    if stem.endswith("/__init__"):
        stem = stem[: -len("/__init__")]
    elif stem == "__init__":
        return ""
    return stem.replace("/", ".")


def _resolve_imports(facts: tuple[FileFacts, ...]) -> dict[str, tuple[str, ...]]:
    """Map each Python file to the repository files it imports.

    Names that resolve to nothing in this tree are dropped without comment:
    they are the standard library and, on a target that has them, third-party
    packages. The map is about this repository, and an edge to ``sqlite3``
    would rank every module that touches the database as central to itself.
    """
    modules: dict[str, str] = {}
    for f in facts:
        if f.is_python:
            name = _module_name(f.path)
            if name:
                modules[name] = f.path
    out: dict[str, tuple[str, ...]] = {}
    for f in facts:
        if not f.is_python:
            continue
        hits: set[str] = set()
        for name in f.imports:
            target = _longest_match(name, modules)
            if target is not None and target != f.path:
                hits.add(target)
        out[f.path] = tuple(sorted(hits))
    return out


def _longest_match(name: str, modules: dict[str, str]) -> str | None:
    """The most specific tracked module ``name`` refers to, if any.

    ``plimsoll.payload.PinnedContext`` matches ``plimsoll/payload.py`` and not
    ``plimsoll/__init__.py``, because a symbol import reaches the module that
    defines it and attributing it to the package would make every package
    ``__init__`` the most central file in its own tree.
    """
    parts = name.split(".")
    while parts:
        hit = modules.get(".".join(parts))
        if hit is not None:
            return hit
        parts.pop()
    return None


def _with_imports(f: FileFacts, imported: tuple[str, ...]) -> FileFacts:
    return FileFacts(
        path=f.path,
        size=f.size,
        summary=f.summary,
        symbols=f.symbols,
        symbols_total=f.symbols_total,
        imports=imported,
        unread=f.unread,
    )


# ---------------------------------------------------------------------------
# Ranking
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class _Tiers:
    focus: tuple[str, ...]
    imported_by_focus: tuple[str, ...]
    importing_focus: tuple[str, ...]
    rest: tuple[str, ...]
    indegree: dict[str, int]


def _rank(facts: tuple[FileFacts, ...], patterns: tuple[str, ...]) -> _Tiers:
    """The four tiers, every one of them a sorted tuple of paths.

    Integer keys throughout, path as the tie-break. The centrality signal is
    in-degree over the resolved import graph: how many other modules in this
    tree import this one. It is a cruder measure than an eigenvector, it is
    computed with no arithmetic that can round, and it separates the module
    everything depends on from the leaf that depends on everything, which is
    the distinction a step orienting itself actually needs.
    """
    python = [f for f in facts if f.is_python]
    indegree = {f.path: 0 for f in facts}
    importers: dict[str, list[str]] = {f.path: [] for f in facts}
    for f in python:
        for target in f.imports:
            indegree[target] = indegree.get(target, 0) + 1
            importers.setdefault(target, []).append(f.path)

    focus = tuple(f.path for f in facts if scope.in_scope(f.path, patterns))
    focus_set = set(focus)

    imported_by_focus = sorted(
        {
            target
            for f in python
            if f.path in focus_set
            for target in f.imports
            if target not in focus_set
        }
    )
    near = focus_set | set(imported_by_focus)
    importing_focus = sorted(
        {
            importer
            for target in focus
            for importer in importers.get(target, ())
            if importer not in near
        }
    )
    placed = near | set(importing_focus)
    rest = sorted(
        (f.path for f in facts if f.path not in placed),
        key=lambda p: (-indegree.get(p, 0), p),
    )
    return _Tiers(
        focus=focus,
        imported_by_focus=tuple(imported_by_focus),
        importing_focus=tuple(importing_focus),
        rest=tuple(rest),
        indegree=indegree,
    )


# ---------------------------------------------------------------------------
# Rendering, and the bound
# ---------------------------------------------------------------------------


def _size(n: int) -> str:
    """Integer-only size formatting. No float, so no rounding to disagree on."""
    return f"{n} B" if n < 1024 else f"{n // 1024} kB"


def _tail(f: FileFacts) -> str:
    if f.unread:
        return f" [{f.unread}]"
    return f": {f.summary}" if f.summary else ""


def _focus_lines(f: FileFacts) -> list[str]:
    out = [f"- `{f.path}` ({_size(f.size)}){_tail(f)}"]
    for symbol in f.symbols:
        out.append(f"    {symbol}")
    extra = f.symbols_total - len(f.symbols)
    if extra > 0:
        out.append(f"    (+{extra} more top-level declarations)")
    return out


def _brief_line(f: FileFacts) -> str:
    if f.unread:
        return f"- `{f.path}` [{f.unread}]"
    names = [
        s.split("(", 1)[0].split(":", 1)[0].strip()
        for s in f.symbols[:MAX_BRIEF_NAMES]
    ]
    shown = ", ".join(names)
    extra = f.symbols_total - len(names)
    if extra > 0:
        shown += f", +{extra} more"
    if shown and f.summary:
        return f"- `{f.path}`: {f.summary} | {shown}"
    if shown:
        return f"- `{f.path}`: {shown}"
    return f"- `{f.path}`{_tail(f)}"


def _rest_line(f: FileFacts, indegree: int) -> str:
    mark = f" (imported by {indegree})" if indegree else ""
    return f"- `{f.path}`{mark}{_tail(f)}"


def _shape_rows(others: list[FileFacts]) -> tuple[tuple[str, int], ...]:
    """Directory, file count and total size for the files with no symbols.

    The language-neutral layer, and on a target with no Python it is the whole
    map. Grouped by directory rather than listed per file because on a tree
    this map cannot read, the shape of the tree is the only structural claim
    it can make honestly.

    Each row carries the number of files it stands for, so that dropping a row
    to fit the budget subtracts the right number from what the footer says was
    listed. A row is not one file and counting it as one would make the footer
    understate the omission, which is the same lie as not having a footer. The
    directories past ``MAX_SHAPE_ROWS`` need no separate tally for the same
    reason: `_compose` derives what is hidden by subtraction from the total.
    """
    buckets: dict[str, list[int]] = {}
    for f in others:
        directory = f.path.rsplit("/", 1)[0] + "/" if "/" in f.path else "(root)"
        entry = buckets.setdefault(directory, [0, 0])
        entry[0] += 1
        entry[1] += f.size
    # Busiest directory first, then largest, then by name. All three keys are
    # integers or a string, so the order cannot depend on anything but content.
    ordered = sorted(buckets.items(), key=lambda kv: (-kv[1][0], -kv[1][1], kv[0]))
    rows = tuple(
        (f"- `{d}` {count} file{'s' if count != 1 else ''}, {_size(total)}", count)
        for d, (count, total) in ordered[:MAX_SHAPE_ROWS]
    )
    return rows


@dataclass(frozen=True)
class _Section:
    """One tier, already cut to its entry cap but still knowing its true size.

    ``total`` is how many files the tier holds in the repository; ``lines`` is
    at most the cap. The heading renders both, so a tier trimmed by the entry
    cap reads no differently from one trimmed by the character budget, and
    neither reads like a tier that was simply that small.
    """

    title: str
    lines: tuple[tuple[str, ...], ...]  # one tuple of output lines per entry
    total: int


def _header(facts: tuple[FileFacts, ...], scoped: bool, budget: int) -> str:
    total = len(facts)
    python = sum(1 for f in facts if f.is_python)
    lines = [
        "## Repository map",
        f"Static reading of the {total} tracked file"
        f"{'s' if total != 1 else ''} in this tree: declarations only, nothing"
        " was run. Signatures are what the code declares, not what it does;"
        " read a file before relying on one.",
    ]
    if python == 0:
        lines.append(
            "**No Python file is tracked here, so this map names no symbols at"
            " all.** Only Python is parsed (the harness has no dependencies and"
            " the standard library reads Python and nothing else), so for this"
            " tree the map is paths, sizes and directory shape. Do not read the"
            " absence of symbols below as an absence of structure in the code."
        )
    else:
        lines.append(
            f"{python} of those files are Python and are the only ones read for"
            " symbols; every other language is listed by path and size, with no"
            " symbols and no summary, because only Python is parsed here."
        )
    lines.append(
        "Ranked by this item's declared scope, then by what those files import"
        " and what imports them, then by how many modules in this tree import"
        " each file."
        if scoped
        else "This item declared no scope, so the ranking is by how many"
        " modules in this tree import each file and nothing more. It does not"
        " know what you are working on."
    )
    lines.append(f"Capped at {budget} characters; what did not fit is counted below.")
    return "\n".join(lines)


def _render(
    facts: tuple[FileFacts, ...], patterns: tuple[str, ...], budget: int
) -> str:
    by_path = {f.path: f for f in facts}
    tiers = _rank(facts, patterns)
    unreadable = [p for p in tiers.rest if not by_path[p].is_python]
    rest_python = [p for p in tiers.rest if by_path[p].is_python]

    sections = [
        _Section(
            "In this item's declared scope",
            tuple(
                tuple(_focus_lines(by_path[p]))
                for p in tiers.focus[:MAX_FOCUS_ENTRIES]
            ),
            len(tiers.focus),
        ),
        _Section(
            "Imported by those files",
            tuple(
                (_brief_line(by_path[p]),)
                for p in tiers.imported_by_focus[:MAX_NEIGHBOUR_ENTRIES]
            ),
            len(tiers.imported_by_focus),
        ),
        _Section(
            "Importing those files (a change here can reach them)",
            tuple(
                (_brief_line(by_path[p]),)
                for p in tiers.importing_focus[:MAX_NEIGHBOUR_ENTRIES]
            ),
            len(tiers.importing_focus),
        ),
        _Section(
            "Elsewhere in this tree, most-imported first",
            tuple(
                (_rest_line(by_path[p], tiers.indegree.get(p, 0)),)
                for p in rest_python[:MAX_REST_ENTRIES]
            ),
            len(rest_python),
        ),
    ]
    shape_rows = _shape_rows([by_path[p] for p in unreadable])
    header = _header(facts, bool(patterns), budget)

    # The order the character budget takes entries away in: the least useful
    # tier first. ``None`` is the directory-shape section, which is small,
    # language-neutral and the *only* structure a non-Python tree gets, so it
    # gives way after the ranked tail and before anything about the item's own
    # files. The declared-scope tier is last of all: an item shown nothing
    # about its own files has been handed a map of somewhere else.
    order: tuple[int | None, ...] = (3, None, 2, 1, 0)
    taken = [len(s.lines) for s in sections]
    shape_taken = len(shape_rows)
    while True:
        out = _compose(
            header, sections, taken, shape_rows, shape_taken,
            len(unreadable), len(facts),
        )
        if len(out) <= budget:
            return out
        for which in order:
            if which is None:
                if shape_taken > 0:
                    shape_taken -= 1
                    break
            elif taken[which] > 0:
                taken[which] -= 1
                break
        else:
            # Header plus footer alone exceed the budget. Nothing left can
            # shrink, and returning a string cut mid-sentence is the failure
            # this whole module refuses, so the caller gets the honest minimum
            # over the bound rather than a map that lies about its own shape.
            return out


def _compose(
    header: str,
    sections: list[_Section],
    taken: list[int],
    shape_rows: tuple[tuple[str, int], ...],
    shape_taken: int,
    unreadable_total: int,
    total_files: int,
) -> str:
    blocks = [header]
    listed = 0
    for section, n in zip(sections, taken, strict=True):
        if not section.total:
            continue
        listed += n
        body = [line for entry in section.lines[:n] for line in entry]
        heading = f"### {section.title} ({n} of {section.total} shown)"
        blocks.append("\n".join([heading, *body]) if body else heading)
    if unreadable_total:
        shown = shape_rows[:shape_taken]
        covered = sum(count for _, count in shown)
        hidden = unreadable_total - covered
        heading = (
            f"### Not read for symbols ({covered} of {unreadable_total} file"
            f"{'s' if unreadable_total != 1 else ''} shown, by directory)"
        )
        rows = [row for row, _ in shown]
        if hidden:
            rows.append(f"- (+{hidden} more in directories not shown)")
        blocks.append("\n".join([heading, *rows]))
        listed += covered
    missing = total_files - listed
    if missing > 0:
        blocks.append(
            f"### Not in this map\n{missing} of {total_files} tracked files are"
            " not listed above. This tree is larger than the map is allowed to"
            " be, so each section above says how many of its files it showed."
            " Run `git ls-files` for the whole list before concluding a file"
            " does not exist."
        )
    return "\n\n".join(blocks)
