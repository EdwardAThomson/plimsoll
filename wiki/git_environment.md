---
name: git_environment
desc: Machine git config gotchas that break test fixtures, and how build-harness commits are immune.
tags: [environment, git, testing]
sources: []
created: 2026-07-29T03:10:00Z
updated: 2026-07-29T03:10:00Z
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

Related: the harness state dir `.harness/` self-ignores via a `.gitignore`
containing `*` (written by `build_harness.db.ensure_state_dir`), so
`git add -A` inside a run's worktree never sweeps harness state into an item
commit.
