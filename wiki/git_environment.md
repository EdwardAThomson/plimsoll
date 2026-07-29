---
name: git_environment
desc: Machine git config gotchas that break test fixtures, and how build-harness commits are immune.
tags: [environment, git, testing]
sources: []
created: 2026-07-29T03:10:00Z
updated: 2026-07-29T12:15:00Z
---

# git_environment

This machine's **global** git config demands signed commits:
`commit.gpgsign=true`, `gpg.format=ssh`, with a passphrase-locked key. Any
bare `git commit` in a test fixture repo therefore fails with exit 128 unless
the fixture passes `--no-gpg-sign` or sets local `commit.gpgsign false`.
Re-probe rather than assume — but as of this writing, every tmp-repo fixture
that makes an initial commit needs the opt-out.

The upside: this config is a live negative control for the harness's own
commit rules. `build_harness.loop.commit_item` is immune by construction —
it pins `GIT_AUTHOR_*`/`GIT_COMMITTER_*` to `build-harness <noreply>` and
passes `--no-gpg-sign` on every commit (SPEC.md §9: an agent commit signed
with an operator key misattributes authorship, so agent commits are never
signed). `tests/test_commit.py` asserts this against a deliberately hostile
fixture (operator identity set, `commit.gpgsign=true`, bogus signingkey).

Since the safety envelope (core-plan #18), `commit_item` is also immune to
repo hooks: every `loop._git` invocation passes `-c core.hooksPath=/dev/null`,
because `.git/hooks` is agent-writable — a hook would be agent code running
in the harness environment, and a broken one would crash the mechanical
commit. All harness-side git subprocesses (`loop._git`,
`receipts.worktree_sha`, `progress`) additionally take their environment
from `build_harness.safety.agent_env`, so `SSH_AUTH_SOCK` never reaches git
or anything git spawns. Deeper config-driven vectors (`core.fsmonitor` on
`git add`, etc.) are recorded in `LATER.md`, not closed.

When the git-running process is a *subprocess the harness cannot argv-wrap*
(e.g. a delegated agent CLI that invokes git itself), the same envelope rides
the environment instead: `GIT_CONFIG_COUNT=2` with
`GIT_CONFIG_KEY_0=commit.gpgsign`/`VALUE_0=false` and
`GIT_CONFIG_KEY_1=core.hooksPath`/`VALUE_1=/dev/null`. `GIT_CONFIG_*` env
vars outrank repo and user config for the child and everything it spawns —
see `build_harness.safety.delegate_env`.

A subtler porcelain gotcha: with git's default `core.quotepath=true`, any
`git diff --name-only` / `status --porcelain` style output octal-escapes and
double-quotes non-ASCII paths (`nótes.txt` → `"n\303\263tes.txt"`). Code that
compares such output against real path strings must pass `-z` (raw
NUL-separated names, never quoted) and split on `\0` — the scope-diff capture
in `build_harness.loop.run_item` does exactly this.

Related: the harness state dir `.harness/` self-ignores via a `.gitignore`
containing `*` (written by `build_harness.db.ensure_state_dir`), so
`git add -A` inside a run's worktree never sweeps harness state into an item
commit.
