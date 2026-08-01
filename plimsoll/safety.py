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


def sandboxed_argv(command: str, root: str | Path) -> list[str]:
    """Wrap a shell ``command`` to run in the sandbox rooted at ``root``.

    Inside a fresh user+mount namespace, ``<root>/.env`` (when present) is
    bind-mounted from ``/dev/null`` before the command starts: the mount is
    private to the namespace, dies with the process, and makes the secret
    unreadable rather than merely unread. The ``&&`` chain is fail-closed —
    if the mask cannot be applied, the command does not run at all.
    """
    root = Path(root).resolve()
    env_file = shlex.quote(str(root / ".env"))
    setup = (
        f"if [ -e {env_file} ]; then mount --bind /dev/null {env_file}; fi"
        f" && cd {shlex.quote(str(root))}"
        f" && exec sh -c {shlex.quote(command)}"
    )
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
