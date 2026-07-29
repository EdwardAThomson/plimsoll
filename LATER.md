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
- **Mapping live-backend provider errors onto `turn.TransientBackendError`.**
  `live_backend.py` delegates retry hardening to llm-backends; whatever still
  escapes (429s past its internal retries, 5xx) should be wrapped so
  `run_step`'s backoff sees it. Blocked on the same missing API key as item 6
  — do it when the smoke test can actually run.
