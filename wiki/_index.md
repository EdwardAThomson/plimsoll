---
name: build_harness
desc: Shared knowledge for the build-harness project — environment facts and cross-node conventions.
tags: []
sources: []
created: 2026-07-29T00:53:55Z
updated: 2026-07-29T03:13:16Z
---

# build_harness

[[git_environment|git_environment]]: Machine git config gotchas that break test fixtures, and how build-harness commits are immune.

***

Shared record for nodes working on `build-harness` (Phase 1a: the
prompt-to-verified-checklist loop). Durable environment facts and conventions
other nodes can reuse live here; per-node working state stays in node memory.
