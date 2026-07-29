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

## Proving a delegated run end to end

Patterns established by build-harness's full closed-run e2e on the delegate
(`scripts/e2e_closed_delegate.sh` — real `claude -p` owns each step's tool
loop, the harness keeps commits, verify, and the walls):

- **Auth preflight before an expensive delegated run**: one trivial
  `claude -p --output-format json` completion in an empty temp dir under the
  key-stripped delegate env, with a generous timeout (~240 s — a first
  invocation can be slow). Exit 0 → proceed. Nonzero with an auth marker in
  stderr/stdout ("/login", "not authenticated", …) → preconditions unmet
  (exit 2, discharging command printed). Nonzero *without* auth markers →
  hard fail, not unmet precondition: a claude that cannot answer at all is
  broken, and treating it as "not logged in" hides real breakage.
- **Assertions when a real model owns the step interior**: byte-pinning
  artifact content (the faux-backend e2e style) is impossible. Assert
  existence and non-emptiness, plus everything the harness itself controls —
  commit count/subjects/signatures, DB item states, event stream fields,
  progress — plus the delegate-specific claim: nonzero parsed token usage
  recorded per item (the thing CLI text backends could never carry).
- **Checklist statements aimed at a real model are load-bearing**: name the
  exact file to create and fence the rest off explicitly ("do not run git
  commands — the harness commits for you"). Scripted faux backends never
  read statement text; a live delegate acts on it, and an unfenced statement
  produces stray commits or files that break harness-side assertions.
- **Hermetic CI double**: inject a fake `claude` via an env-var binary
  override — an executable that reads the step prompt on stdin, actually
  writes the files the prompt names, and prints a canned
  `--output-format json` report with nonzero usage. The full scenario then
  runs in-process without the real CLI, keeping the assertion battery
  exercised where the binary is absent.
