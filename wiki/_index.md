---
name: build_harness
desc: Shared knowledge for the build-harness project — environment facts and cross-node conventions.
tags: []
sources: []
created: 2026-07-29T00:53:55Z
updated: 2026-07-29T03:13:16Z
---

# build_harness

[[event_registry|event_registry]]: The event-type registry is closed and CHECK-enforced — route new signals through existing types, never invent one.

[[git_environment|git_environment]]: Machine git config gotchas that break test fixtures, and how build-harness commits are immune.

[[headless_claude|headless_claude]]: Driving claude -p headless on this machine — permission mode, auth, model default, shim path.

***

Shared record for nodes working on `build-harness` (Phase 1a: the
prompt-to-verified-checklist loop). Durable environment facts and conventions
other nodes can reuse live here; per-node working state stays in node memory.
