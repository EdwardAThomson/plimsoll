"""Toolchain preflight (SPEC.md §8, core-plan 1b-6).

Probe the binaries an item's ``verify`` commands need *before* the item runs:
a missing one parks the item at exit 2 — blocked, never a pass — and spends
zero executor steps. Four of six benchmarked images had no Python and two
then declared correctness from static reading; this repo demonstrates the
hazard itself (``python`` is absent from PATH, only ``.venv/bin/python``
exists).

The parse is deliberately **fail-open**: a command we cannot classify yields
no requirement, because the verify run will discover the truth itself. A
false "missing" that parks a runnable verify is the worse error — the
preflight only parks on a *definite* miss.
"""

from __future__ import annotations

import os
import re
import shlex
import shutil
from collections.abc import Iterable, Mapping
from pathlib import Path

from build_harness import safety

# Tokens after which the next word is a command head again.
_CONNECTORS = frozenset({"&&", "||", "|", ";", "&", "(", ";;", "|&"})

# Keywords transparent to head position: `if command -v x; then` — the word
# after `if` is a command head.
_ARMING_KEYWORDS = frozenset(
    {"if", "then", "elif", "else", "do", "while", "until", "!", "{"}
)

# Keywords after which the following words are NOT commands (`for i in ...`,
# `case $x in ...`) — stop looking for a head until a connector re-arms.
_DISARMING_KEYWORDS = frozenset({"for", "case", "in", "fi", "done", "esac", "}"})

# Shell builtins/keywords that satisfy the head slot without needing a
# binary on PATH. `command`/`exec`/`eval` wrappers are here too — resolving
# what they ultimately run is guesswork, and guesswork fails open.
_BUILTINS = frozenset(
    {
        "test",
        "[",
        "[[",
        "cd",
        "echo",
        "printf",
        "true",
        "false",
        "exit",
        "return",
        "command",
        "builtin",
        "exec",
        "eval",
        ".",
        "source",
        "set",
        "unset",
        "export",
        "local",
        "declare",
        "readonly",
        "read",
        "shift",
        "trap",
        "wait",
        "umask",
        "ulimit",
        "pwd",
        "break",
        "continue",
        ":",
        "type",
        "hash",
        "alias",
        "unalias",
        "jobs",
        "kill",
        "getopts",
    }
)

_ENV_ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")

# A head containing any of these needs expansion to resolve — unclassifiable,
# so it yields no requirement (fail open).
_UNRESOLVABLE = frozenset("$`*?~")


def required_binaries(command: str) -> tuple[str, ...]:
    """Best-effort static parse of a shell command for its head binaries.

    Heads are the first word and any word following a connector
    (``&&`` ``||`` ``|`` ``;`` ``&`` ``(``). Env-assignment prefixes,
    builtins, keywords, flags and redirect targets are skipped. Anything
    unparseable — unbalanced quotes, expansion in head position — yields
    nothing rather than a guess.
    """
    lex = shlex.shlex(command, posix=True, punctuation_chars=True)
    lex.whitespace_split = True
    try:
        tokens = list(lex)
    except ValueError:
        return ()

    heads: list[str] = []
    expect_head = True
    skip_next = False  # the word after `>` / `<` is a filename, never a head
    for token in tokens:
        if token and all(ch in lex.punctuation_chars for ch in token):
            if "<" in token or ">" in token:
                skip_next = True
            elif token in _CONNECTORS:
                expect_head = True
                skip_next = False
            continue
        if skip_next:
            skip_next = False
            continue
        if not expect_head:
            continue
        # Keywords matter only in head position: `echo done` is a plain word,
        # `for i in x` must not surface `i` as a requirement.
        if token in _ARMING_KEYWORDS:
            continue  # transparent — still expecting the head
        if token in _DISARMING_KEYWORDS:
            expect_head = False
            continue
        if _ENV_ASSIGNMENT.match(token):
            continue  # NAME=value prefix — still expecting the head
        expect_head = False
        if token in _BUILTINS or token.startswith("-"):
            continue
        if any(ch in _UNRESOLVABLE for ch in token):
            continue
        heads.append(token)
    return tuple(dict.fromkeys(heads))


def missing_binaries(
    commands: Iterable[str],
    root: Path,
    env: Mapping[str, str] | None = None,
) -> tuple[str, ...]:
    """Deduplicated, ordered missing set across all of an item's commands.

    ``env`` defaults to :func:`safety.agent_env` so the probe answers for the
    SAME environment the verify will execute in — probing the operator's
    PATH would lie. Names without ``/`` resolve via that PATH; names with
    ``/`` resolve relative to ``root`` and must be executable files.
    """
    if env is None:
        env = safety.agent_env()
    path = env.get("PATH", "")
    root = Path(root)
    missing: list[str] = []
    seen: set[str] = set()
    for command in commands:
        for name in required_binaries(command):
            if name in seen:
                continue
            seen.add(name)
            if "/" in name:
                target = Path(name) if os.path.isabs(name) else root / name
                present = target.is_file() and os.access(target, os.X_OK)
            else:
                present = shutil.which(name, path=path) is not None
            if not present:
                missing.append(name)
    return tuple(missing)


def discharge_command(missing: Iterable[str]) -> str:
    """The probe whose exit 0 is exactly what unblocks the parked item."""
    return " && ".join(
        f"test -x {shlex.quote(name)}" if "/" in name else f"command -v {shlex.quote(name)}"
        for name in missing
    )
