"""Post-item scope diff — the 1b-4 matcher and its ``item_scope`` reader.

With the delegate owning the tool loop (SPEC.md §16), per-step tool bounds are
gone and a step can touch anything in the worktree. The harness therefore
diffs each item's footprint — the staged name-list at commit time — against
the item's declared scope and emits one ``scope.exceeded`` event for whatever
falls outside. **Advisory, not blocking**: the weak signal is recorded, never
enforced, so the commit is already made when the event lands.

Scope is declared per item as optional glob patterns (``item_scope`` rows,
schema v6). A repo-relative POSIX path is in scope iff it matches any pattern
under ``fnmatch`` rules, or the pattern ends with ``/`` and is a literal
prefix (a directory grant — ``src/`` covers everything under ``src/``). An
item with no declared scope is unscoped: nothing to exceed, no event.

This module is pure matching plus one read-only query; it must not import
``loop`` (loop imports it).
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable
from fnmatch import fnmatchcase


def in_scope(path: str, patterns: Iterable[str]) -> bool:
    """True iff ``path`` (repo-relative POSIX) matches any declared pattern.

    ``fnmatchcase`` rather than ``fnmatch``: matching must not vary with the
    host OS's case-folding rules.
    """
    for pattern in patterns:
        if pattern.endswith("/"):
            if path.startswith(pattern):
                return True
        elif fnmatchcase(path, pattern):
            return True
    return False


def out_of_scope(paths: Iterable[str], patterns: Iterable[str]) -> tuple[str, ...]:
    """The paths not covered by ``patterns``, in input order."""
    patterns = tuple(patterns)
    return tuple(p for p in paths if not in_scope(p, patterns))


def item_patterns(conn: sqlite3.Connection, item_id: str) -> tuple[str, ...]:
    """The item's declared scope patterns, in authored (insertion) order."""
    return tuple(
        pattern
        for (pattern,) in conn.execute(
            "SELECT pattern FROM item_scope WHERE item_id = ? ORDER BY rowid",
            (item_id,),
        )
    )
