# Later

Wanted-but-not-in-scope for Phase 1a. Each entry names the core-plan item it
was noticed under and where it should land instead of the 1a diff.

- **`max_step_cost` (4× running median step cost).** SPEC.md §5 names it
  alongside the item cap, but core-plan #14's text bounds *items*, not steps.
  The seam is ready — `loop.run_item` already checks spend after every
  `run_step` — a step cap only needs `bounds.step_cost_cap()` and a check
  against the single step's usage instead of the running total. Belongs with
  whatever phase picks up §5 in full (or #18 if the safety envelope claims it).
- **Startup validation: a cost cap set below the observed median is a
  configuration error** (SPEC.md §3/§5, "the harness says so at startup").
  There is no startup surface in 1a until the run driver exists; wire it where
  `harness start` (#16b/#19) assembles the run, using
  `bounds.item_cost_cap()` against the configured value.
- **Run-driver config for ladder rungs 3–4.** 1b-14 ships the mechanism —
  `LoopExecutor(rotate=..., fallback=...)`, both optional, exercised in
  `tests/test_response_ladder.py` — but no 1b item gives the operator a
  config surface (credential list, fallback model) that populates them at
  `harness start`. SPEC.md §4 notes fallback "is a config list rather than
  an integration"; wire it where the run driver assembles the executor.
- **SCHEMA.md §3 registry lacks `loop.heartbeat`.** Core-plan #16b (added
  2026-07-29, after SCHEMA.md was written) requires the loop to write its own
  heartbeat to the event stream, distinct from `watcher.heartbeat`; the type
  is added to `EVENT_TYPES` in code (`db.py`, schema v5) per §3 rule 1. The
  SCHEMA.md document is the operator's contract ("do not rewrite") — the §3
  table amendment (`loop.heartbeat` | pid | loop liveness; staleness = dead,
  not quiet) is the operator's to make.
- **Config-driven git execution vectors on agent-writable repos.** Item 18
  closed the hook vector on the mechanical commit (`core.hooksPath=/dev/null`
  in `loop._git`) and strips `SSH_AUTH_SOCK` from every harness-side git
  subprocess, but repo config under `.git/config` is agent-writable and git
  can be told to execute commands from it (`core.fsmonitor` fires on
  `git add`, which `receipts.worktree_sha` runs; `core.sshCommand`,
  `credential.helper`, filters). Full closure means pinning
  `GIT_CONFIG_*`/`-c` overrides for those keys, or running the receipts-side
  `git add` inside the sandbox too. Not owed by any Phase 1a verify clause.

- **`DelegateExecutor` pins no `--model`.** The delegate runs on whatever the
  operator's CLI default is — the 1b-3 smoke landed on
  `claude-haiku-4-5-20251001`. No 1b item owns model selection for the
  delegate; if step quality on the delegate path matters, add a `model` field
  that maps to `claude -p --model`.

- **SCHEMA.md §3 registry lacks `scope.exceeded`.** Core-plan-1b 1b-4 emits
  one advisory `scope.exceeded` event per item whose staged footprint falls
  outside its declared `item_scope` glob patterns (schema v6); the type is
  added to `EVENT_TYPES` in code (`db.py`) per §3 rule 1, same precedent as
  `loop.heartbeat` above. The §3 table amendment (`scope.exceeded` | item |
  item_id, patterns, files; advisory, never blocking) and a §1 note for the
  `item_scope` side table are the operator's to make — SCHEMA.md is the
  contract, "do not rewrite".

- **SCHEMA.md §1 `run` table lacks the `executor` column.** Core-plan-1b 1b-5
  adds `run.executor TEXT NOT NULL DEFAULT 'loop' CHECK (executor IN
  ('loop','delegate'))` (schema v7) and an `executor` field to the
  `run.started` event data — a run's numbers are not comparable across
  executors. The §1 column row and §3 `run.started` data amendment are the
  operator's to make — SCHEMA.md is the contract, "do not rewrite".

- **SCHEMA.md §3 `audit.ran` field list is `findings_count, window`; the
  shipped event also carries `mode` (model|mechanical) and `findings` (the
  entries themselves).** The extras exist because the BLOCKED.md append is
  uncommitted until the next item's commit sweeps it, and a retry's worktree
  reset reverts the file — the stream must be the durable record. The §3 row
  amendment is the operator's to make — SCHEMA.md is the contract, "do not
  rewrite". A follow-on could re-render lost `## Doc audit` sections into
  BLOCKED.md from the event stream after a retry reset.

## Memory invalidation is not built (SPEC.md §6) — the largest known gap

There is no `build_harness/memory.py`. The durable/volatile split, the probe
command carried by every volatile entry, and the re-probe at the first step of
every run are all specified in §6 and absent from 1a and 1b.

This is the one fractal failure the harness does not yet defend against, and
the assessment calls it fractal's single systemic design flaw: the node probed
for Docker, found none, wrote *"Do not re-derive this each iteration, and do
not try to install Docker"* into its own memory, and believed itself for eleven
hours after Docker was installed — ~$77 of elaborate workarounds for a command
it could by then have run.

It does not bite a single short run, which is why 1a and 1b got away without
it. It bites the moment the same project is run repeatedly — which is exactly
the `llm-brain-demo` rebuild that Phase 2 exists to do. Build it before that
comparison, not after.

A cached *negative* capability is the expensive kind: it does not stop the
build, it silently redirects it into workarounds, and every workaround looks
like diligence in the log. Nothing reads as wrong.

## INTERPRET and PLAN need a `Backend`, which §16 got wrong

Recorded 2026-07-29 while building the entry point. §16 claimed INTERPRET and
PLAN "work fine over the CLI because they need `str -> str`". They do not —
both validate a *tool call* (`emit_spec`, `emit_checklist`), so both need a
`Backend`, and the delegate path had none. `delegate_backend.DelegateBackend`
now covers it by asking `claude -p` for the arguments as a lone JSON object and
synthesizing the `ToolCall`. That is structured output over a text channel; it
is safe only because both call sites already validate every field. If a
stronger channel is ever needed, that is where to look.


## A frozen verify that is wrong has no correction path

Found 2026-07-29 on the first real `harness run`. PLAN authored a verify
asserting a hand-computed character count of `(4, 6, 33)`; the true count is
29. The delegate built the item correctly, the verify failed twice, and the
item blocked at the retry limit. The code was right and the test was wrong.

It failed in the safe direction — receipts refused to tick — but the checklist
is **frozen**, so nothing downstream can correct a verify that is itself wrong.
One bad constant permanently blocks correct work.

Two mitigations shipped: PLAN is now told not to bake in mentally-computed
constants (derive expected values at runtime; prefer round-trip and invariant
assertions), and `verify.suspect` fires when every attempt failed identically,
saying which of the two is worth looking at first. Neither *fixes* a wrong
verify — the operator still has to.

What is still open: whether a frozen checklist should admit a narrow, audited
amendment for this one case. It cuts against §1's freeze, which exists so
"22 of 24 complete" keeps meaning something. A verify correction is not scope
drift, but the loop cannot be trusted to tell the difference about its own
failing test — which is the argument for leaving it with the operator.
