---
name: interpreter_resolution
desc: python is not on this machine's PATH — scripts/py.sh is the canonical resolver, and runnability checks must pin a bare PATH or they are vacuous.
tags: [environment, python, testing]
sources: []
created: 2026-07-29T13:00:00Z
updated: 2026-07-29T13:00:00Z
---

# interpreter_resolution

`python` is **not** on this machine's PATH; only venv interpreters exist. The
main repo's venv is `/home/edward/Projects/build-harness/.venv/bin/python`,
and git worktrees have **no `.venv` of their own**, so the relative
`.venv/bin/python` does not resolve from a worktree root. Re-probe rather than
assume, but as of this writing both facts hold.

`scripts/py.sh` is the canonical resolver: repo-local `.venv/bin/python` →
absolute main-repo venv → `command -v python3` → exit 2. It `exec`s the
resolved interpreter with its arguments, so any command headed by it runs from
a bare shell at any checkout root. All `verify` strings in `core-plan.md` and
`core-plan-1b.md` are `scripts/py.sh`-headed; `build_harness.toolchain`'s
preflight resolves that head as a root-relative executable.

The vacuity trap: an orchestrated node's shell often has a venv *already on
PATH*, so a runnability check that probes the inherited environment passes
even on a bare `python` head — it asserts nothing. Pin a bare system PATH
(`/usr/local/bin:/usr/bin:/bin`) when asserting bare-shell runnability, and
prove the check can fail (run it against a known-bad input once) before
trusting its pass. `scripts/verify_commands_runnable.sh` does both.
