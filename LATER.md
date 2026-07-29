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
- **Response-ladder rungs 2–4** (context overflow → condense + retry once;
  auth failure → rotate credential; repeated hard failure → model fallback,
  recorded). SPEC.md §4 ladder. #14 ships rung 1 (rate limit / transient 5xx
  → `turn.TransientBackendError`, bounded backoff in `loop.run_step`); the
  other rungs need the live adapter (item 6, currently blocked on a key) and
  a credential/model config surface that 1a does not have.
- **SCHEMA.md §3 registry lacks `loop.heartbeat`.** Core-plan #16b (added
  2026-07-29, after SCHEMA.md was written) requires the loop to write its own
  heartbeat to the event stream, distinct from `watcher.heartbeat`; the type
  is added to `EVENT_TYPES` in code (`db.py`, schema v5) per §3 rule 1. The
  SCHEMA.md document is the operator's contract ("do not rewrite") — the §3
  table amendment (`loop.heartbeat` | pid | loop liveness; staleness = dead,
  not quiet) is the operator's to make.
- **Mapping live-backend provider errors onto `turn.TransientBackendError`.**
  `live_backend.py` delegates retry hardening to llm-backends; whatever still
  escapes (429s past its internal retries, 5xx) should be wrapped so
  `run_step`'s backoff sees it. Blocked on the same missing API key as item 6
  — do it when the smoke test can actually run.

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
