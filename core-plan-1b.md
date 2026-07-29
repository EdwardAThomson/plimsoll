# Core plan — Phase 1b

Hardening deferred from 1a, plus the five findings from
`agent-reviews/data/evals/harness-findings.md`, plus the **delegate executor**
— the change that lets this run on a subscription instead of a metered key.

Scope is `PLAN.md` Phase 1b and `SPEC.md` §16. Contracts are `SCHEMA.md`.

**Governing rule, unchanged and outranking progress: no box is ticked on a
verification that did not actually run.** It matters more here, not less: with
Claude owning the tool loop, the harness's independent `verify` is the *only*
thing standing between a confident report and a false tick.

**Exit-code contract:** `0` pass · `2` preconditions unmet, nothing asserted
(record and move on) · anything else fail.

Ordering is load-bearing. Do not start an item whose dependencies are unticked.

---

## Phase 0 — The delegate executor

The reason for this phase. `llm-backends`' three CLI backends cannot carry tool
calls or usage — `ClaudeCliInterface.generate` is `str -> str`, and
`_parse_json_result` discards what `--output-format json` returns. So the CLI
cannot be a `Backend`, and pretending otherwise would fail at the first tool
call.

**The seam moves up one level.** `Backend.complete(messages, tools) -> Response`
means *"give me the next assistant turn, including tool calls I will execute."*
A delegate does not answer that question — it executes the tools itself and
reports what happened. Two implementations of a new protocol at the EXECUTE
boundary, not two `Backend`s:

| executor | who owns the tool loop | cost |
| --- | --- | --- |
| `LoopExecutor` | the harness, via `Turn` over a `Backend` (1a, built) | metered API |
| `DelegateExecutor` | `claude -p` | subscription |

`Turn`, `Backend`, `FauxBackend` and `LiveBackend` are untouched — they are the
`LoopExecutor` path and stay the reference implementation.

- [x] **1b-1. Executor protocol**
  Extract the EXECUTE boundary from `loop.run_step` into an `Executor` protocol:
  given an item, a worktree and a payload, return a `StepResult`. Wrap the
  existing 1a path as `LoopExecutor` with no behaviour change.
  *verify:* `scripts/py.sh -m pytest tests/test_executor_protocol.py -q` — asserts the
  1a end-to-end closed run is byte-identical through `LoopExecutor`.
  *deps:* none

- [x] **1b-2. `DelegateExecutor`**
  Shell to `claude -p` in the worktree. **Parse `--output-format json`
  directly** — do not route through `llm_backends.claude_cli_interface`, whose
  `_parse_json_result` returns a bare string and drops the usage and
  `total_cost_usd` that fractal read from this exact surface.
  - fresh session per **item** (no `--resume`); per-*step* freshness is not
    available and §4 concedes it
  - strip `ANTHROPIC_API_KEY` / `CLAUDE_API_KEY` from the subprocess env so it
    authenticates against the subscription, never a metered key that happens to
    be present (`llm-backends` calls this assumption A4 — same rule, our own
    implementation)
  - no `SSH_AUTH_SOCK`, `commit.gpgsign false`, `core.hooksPath` pinned — the
    §8 envelope applies to the subprocess exactly as to the harness
  - map a non-zero exit and a timeout onto the item state machine, not onto a
    crash
  *verify:* `scripts/py.sh -m pytest tests/test_delegate_executor.py -q` — asserts
  usage is populated from the JSON, that the env carries no API key or auth
  sock, and that a timeout parks the item rather than raising.
  *deps:* 1b-1

- [x] **1b-3. Delegate smoke — replaces 1a item 6**
  One real `claude -p` invocation that edits a file in a scratch worktree.
  Asserts the edit landed, exit 0, and usage parsed. **This discharges what 1a
  item 6 could not**: it needs no API key and costs nothing beyond the
  subscription.
  *verify:* `scripts/smoke_delegate.sh` — exit 2 if the `claude` binary is
  absent or unauthenticated; that is preconditions-unmet, not failure.
  *deps:* 1b-2

- [x] **1b-4. Post-item scope diff**
  With Claude owning the loop, per-step tool bounds are gone and it can touch
  anything in the tree. After each item the harness diffs the worktree against
  the item's declared scope and emits `scope.exceeded` for anything outside it.
  **Advisory, not blocking** — per `[Hermes]`' phantom-reference precedent
  (§3), a weak signal is recorded, not enforced.
  *verify:* `scripts/py.sh -m pytest tests/test_scope_diff.py -q` — an item that
  edits an out-of-scope file produces the event and still commits; an in-scope
  item produces none.
  *deps:* 1b-2

- [x] **1b-5. Executor selection**
  `--executor delegate|loop`, defaulting to `delegate` when no API key or
  OpenRouter route is configured and `loop` when one is. Recorded in `run` and
  in `run.started`, because a run's numbers are not comparable across
  executors.
  *verify:* `scripts/py.sh -m pytest tests/test_executor_select.py -q`
  *deps:* 1b-2

## Phase 1 — Findings from the controlled benchmark

- [x] **1b-6. Toolchain preflight** (§8)
  Probe the interpreter and binaries each `verify` needs before the item runs;
  a missing one is **exit 2, blocked** — never a pass. Four of six benchmarked
  images had no Python and two then declared correctness from static reading.
  This repo demonstrated it: `python` is not on PATH here, only
  `.venv/bin/python`.
  *verify:* `scripts/py.sh -m pytest tests/test_toolchain.py -q` — a `verify` naming
  an absent binary parks the item at exit 2 and never ticks.
  *deps:* none

- [x] **1b-7. Normalise 1a's `verify` commands**
  `core-plan.md` says `python -m pytest`; only `.venv/bin/python` exists. Every
  `verify` in both plans resolves its interpreter explicitly.
  *verify:* `scripts/verify_commands_runnable.sh` — every `verify` string in
  `core-plan.md` and `core-plan-1b.md` executes from a bare shell.
  *deps:* 1b-6

- [x] **1b-8. Retries resume, never restart** (§4)
  A retry re-enters with completed work intact; anything committed, written or
  verified stays. `[NullClaw]` restarted on transport failure and turned a
  correct edit into an empty patch.
  *verify:* `scripts/py.sh -m pytest tests/test_retry_resume.py -q` — an item that
  fails after a committed edit retries without losing it.
  *deps:* 1b-1

- [x] **1b-9. Empty-extraction is an error** (§3)
  Zero extractable actions from a non-empty response is an error, never a
  completed step. `[Aider]` exited clean with empty patches on the same model
  that resolves 10/20 elsewhere.
  *verify:* `scripts/py.sh -m pytest tests/test_empty_extraction.py -q`
  *deps:* 1b-1

- [x] **1b-10. `systemd-inhibit` around long runs** (§7)
  A suspended host froze an overnight eval run — alive, not progressing.
  *verify:* `scripts/py.sh -m pytest tests/test_inhibit.py -q` — asserts the wrapper
  is applied when available and its absence is warned, not fatal.
  *deps:* none

## Phase 2 — Deferred 1a hardening

- [x] **1b-11. Claim expiry and stale-claim reclaim** (§3)
  Heartbeats on `running`, reclaim on restart, worktree reset to the last item
  commit before retry, dead attempt recorded as `failed`.
  *verify:* `scripts/py.sh -m pytest tests/test_claim_expiry.py -q`
  *deps:* none

- [x] **1b-12. Autonomy presets** (§1)
  `full` / `supervised` / `review-gated` / `dry` over the existing flags.
  `auto-push` off in every preset.
  *verify:* `scripts/py.sh -m pytest tests/test_presets.py -q` — asserts no preset
  enables `auto-push` and that `dry` executes nothing.
  *deps:* none

- [x] **1b-13. DOC AUDIT** (§3)
  Per item: COMMIT blocks unless the item id appears in `DEVLOG.md` — a `grep`.
  Every 5 items and at run end: one cheap call over the artifacts and the
  commits since the last audit. Reports *ran, found nothing* rather than
  staying silent.
  *verify:* `scripts/py.sh -m pytest tests/test_doc_audit.py -q`
  *deps:* none

- [x] **1b-14. Response ladder rungs 2–4** (§4)
  Context overflow → condense and retry once; auth failure → rotate, else
  block; repeated hard failure → fall back and **record it**. `LoopExecutor`
  only — the delegate handles its own transport.
  *verify:* `scripts/py.sh -m pytest tests/test_response_ladder.py -q`
  *deps:* 1b-8

- [x] **1b-15. Price table from the transport, not hardcoded**
  `live_backend.PRICES_PER_MTOK` covers three models and omits the current
  generation, so a run on one silently reports zero cost — the anti-pattern
  §12 called out in the eval rig's hardcoded `$3/$15`. Take usage from the
  response, cost from the backend, and record `cost_usd` as NULL when the
  backend does not report one rather than inventing it.
  *verify:* `scripts/py.sh -m pytest tests/test_pricing.py -q` — an unknown model
  yields NULL cost and an event, never a silent zero.
  *deps:* none

## Phase 3 — It still works

- [x] **1b-16. End-to-end closed run on the delegate**
  1a item 19's scenario, `--executor delegate`, against a real `claude -p`.
  *verify:* `scripts/e2e_closed_delegate.sh` — exit 2 if `claude` is absent.
  *deps:* 1b-3, 1b-4, 1b-5, 1b-7

---

## What the delegate costs, recorded once

Ticked or not, these do not come back while `DelegateExecutor` is in use, and
`SPEC.md` §16 marks them:

| lost | why |
| --- | --- |
| fresh session per **step** (§4) | the delegate owns its context; per-item freshness survives |
| compaction exemption set (§4) | Claude's compaction, not ours |
| 25 tool calls / 3 requeries per step (§3) | Claude enforces its own; item-level bounds survive |
| per-step model tiering (§5) | `--model` is per item at best |
| transport failover ladder (§4) | Claude's, not ours — 1b-14 is `LoopExecutor` only |

**What does not move:** receipts, the item queue, sticky blocks, the failure
counter, per-item commits, `progress`, the event stream, the watcher,
lifecycle, detached operation, INTERPRET and PLAN. The harness still runs every
`verify` itself and still refuses to tick on the delegate's say-so.
