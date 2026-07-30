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

Two things that claim made true only by assertion until they were checked:

**The probe has to re-derive the value it is attached to.** The interpreter
fact recorded ``.venv/bin/python`` under the probe ``command -v python3``,
which answers ``/usr/bin/python3`` — a different interpreter, without pytest
in its site-packages. A fact whose probe disagrees with it is worse than an
unprobed fact: it invites a re-derivation that silently substitutes something
else. Probes are now written *from* the value, and `tests/test_environment.py`
executes every one of them and compares.

**A path can be true now and gone by the time it is used.** ``node`` resolved
to ``/run/user/1000/fnm_multishells/<shell-pid>_<ts>/bin/node`` — a per-shell
symlink farm on tmpfs that disappears with the session that made it. PLAN
freezes verify commands; a frozen command naming that path stops working when
the operator's terminal closes, and the item is then unverifiable forever.

Such a tool is now offered by **bare name**, marked unstable, with the
session path shown only as context. Resolving the symlink instead was the
first attempt and it was worse: ``npm`` resolves past its wrapper onto
``npm-cli.js``, whose shebang needs the very ``node`` that is session-scoped,
so the substitution bought a durable-looking path with a hidden perishable
dependency. Handing over a name that PATH will answer beats handing over a
path that only looks permanent — and where nothing durable is on offer, the
right move is to say so rather than to synthesize one.
"""

from __future__ import annotations

import platform
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import PurePosixPath

# Probed by name; absence is a fact, not an error.
_BINARIES = ("git", "node", "npm", "cargo", "go", "docker", "make")

# Filesystems whose contents do not survive a reboot, and in the fnm case not
# even the shell that created them. A frozen verify naming a path under one of
# these is a verify with an expiry date on it.
_VOLATILE_ROOTS = ("/run", "/tmp", "/var/tmp", "/dev/shm", "/proc")


def _is_volatile(path: str) -> bool:
    candidate = PurePosixPath(path)
    return any(
        candidate == PurePosixPath(root) or PurePosixPath(root) in candidate.parents
        for root in _VOLATILE_ROOTS
    )


@dataclass(frozen=True)
class Fact:
    """One environment observation and the command that re-derives it.

    The contract the probe has to honour, in two tiers:

    * ``value is None`` — the probe must **exit non-zero**. Absence is a
      fact, and its probe is the one whose failure states it.
    * ``value`` is an absolute path — the probe must answer **exactly** that
      path. This is the tier that was being violated.
    * ``value`` is a bare name — the probe must merely **exit 0**. Where the
      only path on offer is perishable, the name is the durable fact and
      today's path is not, so the probe cannot be held to reproducing it.
    """

    name: str
    value: str | None  # None = absent
    probe: str
    detail: str = ""  # version banner; decoration, never probed against
    stable: bool = True
    note: str = ""

    def render(self) -> str:
        if self.value is None:
            return f"- {self.name}: ABSENT   (probe: {self.probe})"
        shown = f"{self.value} ({self.detail})" if self.detail else self.value
        if not self.stable:
            shown += f"  [UNSTABLE — {self.note}; use the bare name, never the path]"
        return f"- {self.name}: {shown}   (probe: {self.probe})"


def _banner(path: str, *args: str) -> str:
    """The tool's own version line, for the operator. Never probed against."""
    try:
        proc = subprocess.run([path, *args], capture_output=True, text=True, timeout=15)
    except (OSError, subprocess.SubprocessError):
        return ""
    first = (proc.stdout or proc.stderr).strip().splitlines()
    return first[0] if first else ""


def _tool_fact(name: str, found: str | None, *version_args: str) -> Fact:
    """One tool, named by a path when that path will keep, else by name."""
    if found is None:
        # The probe for an absent tool is the one whose failure is the fact.
        return Fact(name, None, f"command -v {name}")
    banner = _banner(found, *version_args)
    if _is_volatile(found):
        return Fact(
            name,
            name,  # the bare name is the part that survives the session
            f"command -v {name}",
            detail=banner,
            stable=False,
            note=f"on PATH today at {found}, which is session-scoped",
        )
    # Probed by the resolved path, not the bare name: `command -v python` on
    # this box answers nothing at all while the interpreter plainly exists.
    return Fact(name, found, f"command -v {found}", detail=banner)


def python_interpreter() -> str:
    """The interpreter a generated `verify` command should name.

    ``sys.executable`` is the one running the harness, which is the one whose
    site-packages hold pytest and ruff. Preferring it over a bare ``python``
    that may not exist is the whole point.
    """
    return sys.executable or "python3"


def probe() -> list[Fact]:
    """Observe the environment fresh. No cache, by design (§6)."""
    # Was `command -v python3` against a value of `.venv/bin/python`: the
    # probe answered /usr/bin/python3 — a different interpreter, and one
    # without this project's site-packages. The probe now names what it
    # re-derives.
    interpreter = _tool_fact(
        "python (use this in verify commands)", python_interpreter(), "--version"
    )
    facts = [
        Fact("os", f"{platform.system()} {platform.release()}", "uname -sr"),
        interpreter,
        Fact(
            "python on PATH as `python`",
            shutil.which("python"),
            "command -v python",
        ),
    ]
    facts.extend(_tool_fact(b, shutil.which(b), "--version") for b in _BINARIES)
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
        "assumption; do not plan around a binary that is not there. A path "
        "marked UNSTABLE lives on a filesystem that is cleared on reboot or "
        "when the operator's shell exits: the checklist is frozen and will "
        "outlive it, so name such a tool by bare name or avoid it — never "
        "freeze the path shown."
    )
