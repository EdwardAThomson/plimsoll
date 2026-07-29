"""Probe the environment the run will actually execute in (SPEC.md §6).

The first real run planned eleven items whose `verify` commands all began
``python -m pytest``. This box has no ``python`` on PATH — only
``.venv/bin/python`` — so item 1 blocked at the toolchain preflight before a
line was written. The preflight did its job; the plan was unbuildable from the
moment it was frozen, because nothing told PLAN what interpreter exists.

So: probe first, hand the facts to INTERPRET and PLAN, and let them write
commands that can run here.

Every fact carries the command that re-derives it. §6 requires volatile facts
to be **re-probed at the first step of every run, never trusted from cache** —
fractal cached "no Docker", believed itself for eleven hours after Docker was
installed, and spent ~$77 building workarounds for a command it could by then
have run. This module holds no cache at all, which is the cheapest possible
way to satisfy that rule. The durable/volatile *store* is still unbuilt
(`LATER.md`); this is the volatile half, computed fresh.
"""

from __future__ import annotations

import platform
import shutil
import subprocess
import sys
from dataclasses import dataclass

# Probed by name; absence is a fact, not an error.
_BINARIES = ("git", "node", "npm", "cargo", "go", "docker", "make")


@dataclass(frozen=True)
class Fact:
    """One environment observation and the command that re-derives it."""

    name: str
    value: str | None  # None = absent
    probe: str

    def render(self) -> str:
        shown = self.value if self.value is not None else "ABSENT"
        return f"- {self.name}: {shown}   (probe: {self.probe})"


def _version(binary: str, *args: str) -> str | None:
    path = shutil.which(binary)
    if path is None:
        return None
    try:
        proc = subprocess.run(
            [path, *args], capture_output=True, text=True, timeout=15
        )
    except (OSError, subprocess.SubprocessError):
        return path
    first = (proc.stdout or proc.stderr).strip().splitlines()
    return f"{path} ({first[0]})" if first else path


def python_interpreter() -> str:
    """The interpreter a generated `verify` command should name.

    ``sys.executable`` is the one running the harness, which is the one whose
    site-packages hold pytest and ruff. Preferring it over a bare ``python``
    that may not exist is the whole point.
    """
    return sys.executable or "python3"


def probe() -> list[Fact]:
    """Observe the environment fresh. No cache, by design (§6)."""
    facts = [
        Fact("os", f"{platform.system()} {platform.release()}", "uname -sr"),
        Fact(
            "python (use this in verify commands)",
            python_interpreter(),
            "command -v python3",
        ),
        Fact(
            "python on PATH as `python`",
            shutil.which("python"),
            "command -v python",
        ),
    ]
    for binary in _BINARIES:
        facts.append(Fact(binary, _version(binary, "--version"), f"command -v {binary}"))
    return facts


def render(facts: list[Fact] | None = None) -> str:
    """A prompt block INTERPRET and PLAN can plan against."""
    facts = probe() if facts is None else facts
    body = "\n".join(f.render() for f in facts)
    return (
        "Environment probed at run start (re-probed every run, never cached "
        "— SPEC.md §6):\n"
        f"{body}\n\n"
        "Every `verify` command you write MUST be runnable in exactly this "
        "environment. Name the interpreter above explicitly rather than "
        "assuming `python` is on PATH — a verify that cannot execute makes "
        "the item unverifiable and it will be blocked, not passed. If a tool "
        "you would rely on is ABSENT, either avoid it or state the gap as an "
        "assumption; do not plan around a binary that is not there."
    )
