"""Safety envelope — the walls around agent-side work (core-plan #18).

SPEC.md §8–§9 in one module, three legs:

- ``agent_env`` is the one constructor for any environment handed to an
  agent-side process. It removes ``SSH_AUTH_SOCK`` because the credential
  must not be *reachable* from where the agent runs, not merely unused
  (SPEC.md §9: anything the loop ran could otherwise authenticate as its
  operator to every host trusting that key). It also removes ``DISPLAY`` and
  ``WAYLAND_DISPLAY``, so nothing the agent runs can open a window on the
  operator's desktop and wait there (see ``ENV_BLOCKLIST``). ``delegate_env`` layers the
  delegate subprocess's extra walls on top (SPEC.md §16 / core-plan 1b-2);
  both live here so env construction keeps exactly one enforcement point.
- ``sandboxed_argv`` wraps an agent shell command in an unprivileged user
  namespace where the worktree's ``.env`` is shadow-bound to ``/dev/null``
  before the command starts — "not 'the agent won't read it' but 'the
  agent cannot'" (SPEC.md §8, the NanoClaw pattern). ``sandbox_available``
  probes once per process whether the kernel permits this; callers degrade
  to a plain shell when it does not, because a hardened kernel without
  user namespaces must not brick the loop. Where ``unshare`` is refused but
  bubblewrap is permitted (Ubuntu's AppArmor userns restriction), the same
  masks are built with ``bwrap`` instead (``sandbox_mechanism``).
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
#
# ``DISPLAY`` and ``WAYLAND_DISPLAY`` are here for a different reason from the
# first entry: they are not credentials, they are the operator's desktop. A
# run started from a desktop terminal inherits both, so a graphical program
# the agent launches opens a window on the operator's screen and, if it has no
# exit of its own, blocks the step until somebody closes it by hand. Run
# r_21c46b3f3730, item i_f1bd31daf757 (2026-12-06): PREPARE ran a game binary
# with a report flag and no frame limit, once per seed; each wrote its report
# in seconds and then sat in a window, one for ten minutes, until the operator
# closed it. With neither variable the same launch fails at once with "no
# display", which is an error an agent can read and act on, where a window on
# a locked screen is not. A command that needs a display brings its own
# (``xvfb-run`` sets ``DISPLAY`` for its child), and an unattended run is the
# case this harness exists for.
ENV_BLOCKLIST = ("SSH_AUTH_SOCK", "DISPLAY", "WAYLAND_DISPLAY")

# The worktree-relative secrets both doors close over: ``sandboxed_argv``
# shadow-mounts each one over ``/dev/null`` for shell commands, and the
# loop's ``read_file`` tool refuses them outright. One tuple read by both —
# a second list local to either door is how the two drift apart, which is
# exactly how the tool door came to be left open (DIVERGENCES.md D11).
# Root-level names only: `masked_paths` builds `<root>/<name>`, so a
# `subdir/.env` is outside this tuple's reach and the README says so.
MASKED_FILENAMES = (".env", ".env.local", ".envrc")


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
#
# ``OPENAI_API_KEY`` and ``OPENROUTER_API_KEY`` join them with the Codex route.
# The argument is the one already written above and it was never about
# Anthropic: a CLI on a subscription that can see a metered key may bill the
# key, and the run row would then say ``codex-cli``, a subscription id, so
# `bounds.is_metered` gives it a wall-clock ceiling and no dollar cap at all,
# over a run that was quietly charging a card. Two credentials named here and
# two not would have made the ceiling this list protects into a control that
# holds for one CLI and silently not for the other.
DELEGATE_KEY_BLOCKLIST = (
    "ANTHROPIC_API_KEY",
    "CLAUDE_API_KEY",
    "OPENAI_API_KEY",
    "OPENROUTER_API_KEY",
)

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


# The two ways this module knows to get a private mount namespace without
# privilege, in the order they are tried. ``unshare`` is the original and is
# preferred wherever it works, so a machine it worked on is unchanged.
# ``bwrap`` is the fallback for a kernel that allows an unprivileged user
# namespace but strips its capabilities, which is what Ubuntu does from 23.10
# with ``kernel.apparmor_restrict_unprivileged_userns=1``: the namespace is
# created, then the write to ``/proc/self/uid_map`` is refused (measured on
# Ubuntu 26.04, Linux 7.0: ``unshare: write failed /proc/self/uid_map:
# Operation not permitted``, exit 1, while ``unshare --user true`` exits 0).
# The distribution ships an AppArmor profile that exempts ``/usr/bin/bwrap``
# from that restriction, so bubblewrap can still bind-mount there.
_SANDBOX_PROBES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("unshare", ("unshare", "--user", "--map-root-user", "--mount", "true")),
    ("bwrap", ("bwrap", "--dev-bind", "/", "/", "true")),
)


@lru_cache(maxsize=1)
def sandbox_mechanism() -> str | None:
    """Probe once per process: which sandbox can this kernel build, if any?

    ``'unshare'``, ``'bwrap'`` or ``None``. Long-form flags on purpose: short
    ``unshare`` flags vary across util-linux versions. The probe result, not
    any cached belief about the machine, decides whether commands run
    sandboxed, and each probe runs the mechanism itself instead of reading a
    sysctl, because the sysctl is one of several things that can refuse.
    """
    for name, argv in _SANDBOX_PROBES:
        try:
            proc = subprocess.run(list(argv), capture_output=True, timeout=10)
        except (OSError, subprocess.SubprocessError):
            continue
        if proc.returncode == 0:
            return name
    return None


def sandbox_available() -> bool:
    """Can this kernel build the sandbox, by either mechanism?"""
    return sandbox_mechanism() is not None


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


def sandboxed_argv(
    command: str, root: str | Path, *, shell: str = "/bin/sh"
) -> list[str]:
    """Wrap a shell ``command`` to run in the sandbox rooted at ``root``.

    Inside a fresh user+mount namespace, each of ``MASKED_FILENAMES`` under
    ``root`` (when present) is bind-mounted from ``/dev/null`` before the
    command starts: the mount is private to the namespace, dies with the
    process, and makes the secret unreadable rather than merely unread. The
    ``&&`` chain is fail-closed — if a mask cannot be applied, the command
    does not run at all.

    Two shells, deliberately, and only the inner one is the caller's. The outer
    ``sh -c <setup>`` runs the mount chain, which this module wrote and which is
    plain POSIX; the inner ``exec <shell> -c <command>`` runs the caller's
    command and is the binary the caller's command was written and syntax
    checked for (``verify.shell_for_run``). It used to be a hardcoded ``sh``,
    which is how a run's verifies came to be parsed by dash whatever the box
    had installed. ``exec`` still replaces the wrapper, so the exit status and
    the masks are unchanged.
    """
    root = Path(root).resolve()
    if sandbox_mechanism() == "bwrap":
        return _bwrap_argv(command, root, shell=shell)
    setup = ""
    for secret in masked_paths(root):
        quoted = shlex.quote(str(secret))
        setup += f"if [ -e {quoted} ]; then mount --bind /dev/null {quoted}; fi && "
    setup += (
        f"cd {shlex.quote(str(root))} &&"
        f" exec {shlex.quote(shell)} -c {shlex.quote(command)}"
    )
    return ["unshare", "--user", "--map-root-user", "--mount", "sh", "-c", setup]


def _bwrap_argv(command: str, root: Path, *, shell: str) -> list[str]:
    """`sandboxed_argv` on the bubblewrap arm: the same masks, another tool.

    ``--dev-bind / /`` keeps the whole filesystem as it is, writable, which is
    what the ``unshare`` arm gives; the only thing that differs inside is the
    masks. They are ``--dev-bind`` too and that is load-bearing: a plain
    ``--bind`` mounts ``/dev/null`` nodev, so a read of the mask fails with
    EACCES, and the property this door has is that the read *succeeds* and is
    empty (measured: ``--bind`` gives ``cat: .env: Permission denied``,
    ``--dev-bind`` gives exit 0, no output, and a write that leaves the real
    file intact). Fail-closed like the ``&&`` chain: bwrap exits non-zero
    without running the command if a bind cannot be made.

    Three differences from the ``unshare`` arm, none hidden. The command runs
    as the operator's own uid, not as a mapped root. Which secrets exist is
    decided here, in the harness, an instant before the command starts, where
    the other arm tests inside the namespace. And bwrap stays alive as the
    command's parent where ``unshare`` is replaced by it, so killing the
    wrapper does not kill the command: ``--die-with-parent`` is passed, but on
    the kernels this arm exists for it was measured not to work (the AppArmor
    profile change at exec clears the parent-death signal, by inference), so
    `sandbox_needs_group_kill` tells the caller to kill the process group.
    """
    argv = ["bwrap", "--dev-bind", "/", "/"]
    for secret in masked_paths(root):
        if secret.exists():
            argv += ["--dev-bind", "/dev/null", str(secret)]
    # The same two shells as the other arm, for the same reason: the inner one
    # is the caller's, and a shell that does not exist is the outer ``sh``'s
    # exit 127 on both arms, where bwrap's own failed exec would be exit 1.
    inner = f"exec {shlex.quote(shell)} -c {shlex.quote(command)}"
    return [*argv, "--die-with-parent", "--chdir", str(root), "--", "sh", "-c", inner]


def sandbox_needs_group_kill() -> bool:
    """Whether a timed-out sandboxed command outlives a kill of its wrapper.

    True on the bwrap arm only (see `_bwrap_argv`). The caller that enforces a
    timeout must then start the wrapper in its own process group and signal
    the group; `verify._run_shell` is that caller.
    """
    return sandbox_mechanism() == "bwrap"


def _is_harness_worktree(root: str | Path, entry: Path) -> bool:
    """Whether one ``.git/worktrees/<name>/`` entry is one of ours.

    The entry's ``gitdir`` file holds the absolute path of the worktree's own
    ``.git`` file, which is how git finds its way back; its parent is the
    checkout. An entry with no readable ``gitdir`` is malformed and counted as
    foreign, because the refusal is the safe direction.
    """
    from plimsoll import isolation

    try:
        gitdir = (entry / "gitdir").read_text(encoding="utf-8").strip()
    except OSError:
        return False
    return bool(gitdir) and isolation.is_work_tree_dir(root, Path(gitdir).parent)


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

    **The harness's own work worktrees do not count** (PARALLEL-BUILD.md
    stage 1). Since the work phase runs in a per-item worktree under
    ``<root>/.plimsoll/worktrees/``, this root creates linked worktrees of its
    own. None of them is meant to outlive the ``run_item`` call that made it:
    the worktree is per attempt, and even a transport-exhausted abandon lands
    its partial work and gives the worktree back. So the ones this guard has
    to ignore are the leftovers a killed process could not clean up. Counting
    those would make the run's own bookkeeping refuse the run's next launch,
    with a message telling the operator to point at a worktree the harness had
    just deleted.
    The test is where the worktree lives, not what it is called
    (`isolation.is_work_tree_dir`): a name is a convention an operator could
    match by accident, and the state dir is the harness's by construction. An
    operator's own linked worktrees still refuse, which is the whole of what
    this guard was for.
    """
    git = Path(root) / ".git"
    if not git.is_dir():
        return  # a linked worktree (.git file) or not a repo at all
    worktrees = git / "worktrees"
    if not worktrees.is_dir():
        return
    foreign = [
        entry
        for entry in worktrees.iterdir()
        if not _is_harness_worktree(root, entry)
    ]
    if foreign:
        raise MainCheckoutRefused(
            f"{root} is the main checkout of a repo with linked worktrees;"
            " point the run at one of the worktrees instead (SPEC.md §8)"
        )
