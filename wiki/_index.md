---
name: build_harness
desc: Shared knowledge for the build-harness project — environment facts and cross-node conventions.
tags: []
sources: []
created: 2026-07-29T00:53:55Z
updated: 2026-07-29T15:12:21Z
---

# build_harness

[[event_registry|event_registry]]: The event-type registry is closed and CHECK-enforced — route new signals through existing types, never invent one.

[[git_environment|git_environment]]: Machine git config gotchas that break test fixtures, and how build-harness commits are immune.

[[headless_claude|headless_claude]]: Driving claude -p headless on this machine — permission mode, auth, model default, shim path.

[[interpreter_resolution|interpreter_resolution]]: python is not on this machine's PATH — scripts/py.sh is the canonical resolver, and runnability checks must pin a bare PATH or they are vacuous.

[[llm_backends_error_surface|llm_backends_error_surface]]: llm-backends has no typed error taxonomy — provider exceptions escape raw, so error classification is the caller's job, and the client already retries internally.

[[no_remote_write_convention|no_remote_write_convention]]: Shipped code must not contain the git remote-write verb, even in comments — tests/test_safety.py scans for the raw substring.

[[wiki_lint_gotchas|wiki_lint_gotchas]]: wiki lint reads a continuation line that is entirely one code span as blank — it silently closes the open list and the next bullet flags as a wrapped marker.

***

Shared record for nodes working on `build-harness` (Phase 1a: the
prompt-to-verified-checklist loop). Durable environment facts and conventions
other nodes can reuse live here; per-node working state stays in node memory.
