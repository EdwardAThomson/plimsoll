---
name: llm_backends_error_surface
desc: llm-backends has no typed error taxonomy — provider exceptions escape raw, so error classification is the caller's job, and the client already retries internally.
tags: []
sources: []
created: 2026-07-29T14:55:00Z
updated: 2026-07-29T14:55:00Z
---

# llm_backends_error_surface

Probed facts about `~/Projects/llm-backends` (the shared transport library —
use it, never modify it) that matter to any caller building failure handling
on top of it:

- **No typed error taxonomy.** The library raises bare `RuntimeError` for
  its own failures and lets provider SDK exceptions escape raw. There is no
  `LLMBackendsError` hierarchy to catch. Any classification (rate limit vs
  auth vs overflow vs transient) must be done caller-side.
- **Anthropic SDK exceptions carry `status_code`.** Classify on
  `getattr(exc, "status_code", None)`: 401/403 auth, 429 rate limit, 413
  context overflow, ≥500 transient. A context overflow can also surface as
  a 400 whose message contains "prompt is too long" or "context window" —
  match the message for those.
- **The client retries internally.** llm-backends' API client carries its
  own retry hardening. A caller-side adapter that retries again multiplies
  both retry budgets; the sane adapter shape is *classify-only* — map the
  exception to your own typed error and re-raise (`raise mapped from exc`
  preserves the chain), leaving retry policy to exactly one layer above.
- **CLI backends cannot carry tool calls or usage.** The three CLI-driven
  backends return plain text only — no structured tool-call round-trips, no
  token accounting. Anything needing an agentic tool loop over a CLI must
  own that loop itself or delegate it wholesale (build-harness records this
  boundary in SPEC.md §16).
