"""Safety envelope — the walls around agent-side work (core-plan #18).

SPEC.md §8–§9 in one module, three legs:

- ``agent_env`` is the one constructor for any environment handed to an
  agent-side process. It removes ``SSH_AUTH_SOCK`` because the credential
  must not be *reachable* from where the agent runs, not merely unused
  (SPEC.md §9: anything the loop ran could otherwise authenticate as its
  operator to every host trusting that key). ``delegate_env`` layers the
  delegate subprocess's extra walls on top (SPEC.md §16 / core-plan 1b-2);
  both live here so env construction keeps exactly one enforcement point.
- ``sandboxed_argv`` wraps an agent shell command in an unprivileged user
  namespace where the worktree's ``.env`` is shadow-bound to ``/dev/null``
  before the command starts — "not 'the agent won't read it' but 'the
  agent cannot'" (SPEC.md §8, the NanoClaw pattern). ``sandbox_available``
  probes once per process whether the kernel permits this; callers degrade
  to a plain shell when it does not, because a hardened kernel without
  user namespaces must not brick the loop.
- ``MASKED_FILENAMES`` / ``is_masked_path`` name that same set of secrets
  for the loop's ``read_file`` and ``write_file`` tools, which are the
  other door onto the worktree and run in-process, where no mount can
  reach them. The two doors close differently and must: the shell door
  masks (the command succeeds and sees an empty file, a property nothing
  can bypass), the tool door refuses (SPEC.md §8, DIVERGENCES.md D11).
  Both close in *both directions*. The bind mount above is not a read
  mask: a shell write through it lands in ``/dev/null`` and the real
  secret survives, so the shell door has always been shut to writes too.
  D11 shut only the tool door's read half, which left a secret an agent
  could not read but could destroy. Destroy is literal: a masked file is
  untracked, so no worktree reset restores it.
- ``assert_not_main_checkout`` refuses to run where the operator's own
  checkout is: the agent gets a worktree, never the main checkout
  (SPEC.md §8).

The remote-write leg of the envelope needs no code at all: the harness
ships with no remote-write path — not gated, not allowlisted, absent
(SPEC.md §8, decided 2026-07-28). tests/test_safety.py asserts that by
scanning the shipped codebase.
"""

from __future__ import annotations

import os
import shlex
import subprocess
from functools import lru_cache
from pathlib import Path

# Removed from every agent-side environment. Extend here, nowhere else.
ENV_BLOCKLIST = ("SSH_AUTH_SOCK",)

# The worktree-relative secrets both doors close over: ``sandboxed_argv``
# shadow-mounts each one over ``/dev/null`` for shell commands, and the
# loop's ``read_file`` tool refuses them outright. One tuple read by both —
# a second list local to either door is how the two drift apart, which is
# exactly how the tool door came to be left open (DIVERGENCES.md D11).
MASKED_FILENAMES = (".env",)


def agent_env(base: dict[str, str] | None = None) -> dict[str, str]:
    """A copy of ``base`` (default ``os.environ``) fit to hand to an agent.

    Never mutates ``base``; every agent-side ``subprocess`` call takes its
    ``env`` from here so the blocklist has exactly one enforcement point.
    """
    env = dict(os.environ if base is None else base)
    for key in ENV_BLOCKLIST:
        env.pop(key, None)
    return env


# Removed from the delegate subprocess env, on top of ENV_BLOCKLIST: the
# delegate must authenticate against the subscription, never a metered key
# that happens to be present (core-plan 1b-2; llm-backends calls this
# assumption A4). Delegate-specific on purpose — verify commands and the
# harness's own git keep plain ``agent_env``, where a key is harmless.
DELEGATE_KEY_BLOCKLIST = ("ANTHROPIC_API_KEY", "CLAUDE_API_KEY")

# The §8 git envelope for a subprocess that runs git *itself*: the harness
# pins gpg-signing off and hooks dead per git call via argv, but the
# delegate's git calls are its own, so the pin rides the environment
# (GIT_CONFIG_* wins over repo and user config for the child and everything
# it spawns).
_DELEGATE_GIT_ENV = {
    "GIT_CONFIG_COUNT": "2",
    "GIT_CONFIG_KEY_0": "commit.gpgsign",
    "GIT_CONFIG_VALUE_0": "false",
    "GIT_CONFIG_KEY_1": "core.hooksPath",
    "GIT_CONFIG_VALUE_1": "/dev/null",
}


def delegate_env(base: dict[str, str] | None = None) -> dict[str, str]:
    """``agent_env`` plus the delegate's walls: no metered API key reachable,
    and the §8 git envelope carried in the environment because the delegate
    invokes git itself (SPEC.md §16)."""
    env = agent_env(base)
    for key in DELEGATE_KEY_BLOCKLIST:
        env.pop(key, None)
    env.update(_DELEGATE_GIT_ENV)
    return env


@lru_cache(maxsize=1)
def sandbox_available() -> bool:
    """Probe once per process: can this kernel build the userns sandbox?

    Long-form flags on purpose — short ``unshare`` flags vary across
    util-linux versions. The probe result, not any cached belief about the
    machine, decides whether commands run sandboxed.
    """
    try:
        proc = subprocess.run(
            ["unshare", "--user", "--map-root-user", "--mount", "true"],
            capture_output=True,
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return proc.returncode == 0


def masked_paths(root: str | Path) -> tuple[Path, ...]:
    """The absolute paths ``MASKED_FILENAMES`` names under ``root``."""
    resolved = Path(root).resolve()
    return tuple(resolved / name for name in MASKED_FILENAMES)


def is_masked_path(root: str | Path, path: str | Path) -> bool:
    """Is ``path`` (relative to ``root``, or absolute) a masked secret?

    Checked both as written and after resolution, so a symlink pointing at
    a masked file is refused along with the file itself. Deliberately takes
    no view on whether the path exists: a secret that is absent today is
    still one this door does not open.
    """
    resolved_root = Path(root).resolve()
    masked = set(masked_paths(resolved_root))
    candidate = Path(path)
    if not candidate.is_absolute():
        candidate = resolved_root / candidate
    return candidate in masked or candidate.resolve() in masked


def sandboxed_argv(command: str, root: str | Path) -> list[str]:
    """Wrap a shell ``command`` to run in the sandbox rooted at ``root``.

    Inside a fresh user+mount namespace, each of ``MASKED_FILENAMES`` under
    ``root`` (when present) is bind-mounted from ``/dev/null`` before the
    command starts: the mount is private to the namespace, dies with the
    process, and makes the secret unreadable rather than merely unread. The
    ``&&`` chain is fail-closed — if a mask cannot be applied, the command
    does not run at all.
    """
    root = Path(root).resolve()
    setup = ""
    for secret in masked_paths(root):
        quoted = shlex.quote(str(secret))
        setup += f"if [ -e {quoted} ]; then mount --bind /dev/null {quoted}; fi && "
    setup += f"cd {shlex.quote(str(root))} && exec sh -c {shlex.quote(command)}"
    return ["unshare", "--user", "--map-root-user", "--mount", "sh", "-c", setup]


class MainCheckoutRefused(RuntimeError):
    """The loop was pointed at the main checkout of a repo whose linked
    worktrees exist precisely so the agent would not run here."""


def assert_not_main_checkout(root: str | Path) -> None:
    """Refuse ``root`` when it is a main checkout with linked worktrees.

    A linked worktree carries a ``.git`` *file*; the main working tree a
    ``.git`` directory, whose ``worktrees/`` subdirectory is non-empty
    exactly when linked worktrees exist. A repo with no linked worktrees is
    its own only working tree (the empty-directory bootstrap, every test
    fixture) and passes — there is no safer sibling the run should have
    used. Stale (unpruned) worktree entries still refuse: err toward the
    operator's checkout staying untouched.
    """
    git = Path(root) / ".git"
    if not git.is_dir():
        return  # a linked worktree (.git file) or not a repo at all
    worktrees = git / "worktrees"
    if worktrees.is_dir() and any(worktrees.iterdir()):
        raise MainCheckoutRefused(
            f"{root} is the main checkout of a repo with linked worktrees;"
            " point the run at one of the worktrees instead (SPEC.md §8)"
        )
