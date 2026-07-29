---
name: headless_claude
desc: Driving claude -p headless on this machine — permission mode, auth, model default, shim path.
tags: [environment, claude, delegate]
sources: []
created: 2026-07-29T12:00:00Z
updated: 2026-07-29T12:00:00Z
---

# headless_claude

Facts about running the Claude CLI non-interactively (`claude -p`) on this
machine, established by a live smoke run (`scripts/smoke_delegate.sh` in the
build-harness repo — a real `claude -p` edits a scratch worktree and the
harness inspects the tree itself).

- **Headless `-p` denies all file edits by default.** There is no user to
  grant tool permissions, so every Edit/Write is silently refused — the run
  still exits 0 and reports a plausible "done" result having written nothing.
  Pass `--permission-mode bypassPermissions` (build-harness's
  `DelegateExecutor` does; SPEC.md §16 concedes the permission gate along
  with the tool loop, keeping worktree isolation, a key-stripped env, and
  harness-side verify as the walls). Never trust the self-report; check the
  tree.
- **Auth**: subscription login works headless — no `ANTHROPIC_API_KEY`
  needed. `total_cost_usd` in the JSON report can be nonzero (~$0.10 for a
  trivial step) even on subscription: report it, never assert on it either
  way.
- **Default model** for `-p` when none is passed is haiku
  (`claude-haiku-4-5-20251001` as of this writing). Pass `--model` if step
  quality matters.
- **Output**: `--output-format json` yields one JSON object with `result`,
  `session_id`, `num_turns`, `usage` (input/output/cache token fields) and
  `total_cost_usd`. `--resume <session_id>` continues a session; re-probe
  `claude -p --help` before relying on flags.
- **Binary location is session-scoped**: `claude` resolves through an fnm
  multishell shim (`/run/user/1000/fnm_multishells/<session>/bin/claude`).
  Resolve with `command -v claude` at runtime; never cache or hardcode the
  path.
- **Edge**: a report with `is_error: true` but exit code 0 and a `result`
  string parses as a success at the transport layer — downstream verification
  must be the arbiter.
