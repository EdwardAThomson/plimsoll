# Specification surface and implementation inventory

Subject: `/home/edward/Projects/scratch/spec-audit-subject` at pinned commit
`2df7aab` (see [BASELINE.md](BASELINE.md)). Read in place, by absolute path.

The specification is exactly two files: `SPEC.md` (1375 lines) and `SCHEMA.md`
(372 lines). Headings below are quoted verbatim, with the line number in the
source file, so a divergence can name the clause it contradicts by location.

## SPEC.md headings

| Line | Level | Heading (verbatim) |
|---|---|---|
| 1 | H1 | `Harness spec — draft 0.1` |
| 17 | H2 | `1. What it is` |
| 52 | H3 | `First: survey what documentation already exists` |
| 90 | H3 | `Missing documentation is work, not a blocker` |
| 104 | H3 | `Autonomy is a dial, not a switch` |
| 135 | H3 | `Closed runs and open runs` |
| 162 | H3 | `Verification without an end state` |
| 185 | H3 | `Not every project is a build` |
| 208 | H3 | `Prompt → spec → checklist, each frozen in turn` |
| 304 | H2 | `2. Design principles, each traceable to a failure` |
| 322 | H2 | `3. The loop` |
| 341 | H3 | ``Item states — adopted from `[Hermes]` `` |
| 414 | H3 | `Surviving its own death — claim expiry` |
| 436 | H3 | `Stall detection, not stall stopping` |
| 454 | H3 | `DOC AUDIT — is the record keeping up?` |
| 520 | H3 | `Ticking an item: the verification receipt` |
| 590 | H2 | `4. Context strategy — the biggest single change` |
| 635 | H3 | `Surviving the provider, not just the process` |
| 673 | H2 | `5. Cost control` |
| 699 | H3 | `The run ceiling alerts; it does not stop` |
| 739 | H2 | `6. Memory` |
| 759 | H2 | `7. Observability — build it first, not last` |
| 795 | H3 | `The watcher, and watching the watcher` |
| 828 | H3 | `It runs detached, or none of this matters` |
| 862 | H3 | `Lifecycle: stop, pause, resume` |
| 885 | H3 | `The operator files, disjoint by purpose` |
| 928 | H2 | `8. Write access and blast radius` |
| 967 | H2 | `9. Commits, identity and signing` |
| 985 | H3 | `Agent commits are not signed, and that is deliberate` |
| 1000 | H3 | `The stronger rule: the agent never holds a credential that authenticates as you` |
| 1024 | H2 | `10. Testing the harness itself` |
| 1037 | H2 | `11. Deliberately not building` |
| 1057 | H2 | ``12. Transport: `llm-backends`, and the agent layer above it`` |
| 1079 | H3 | `What it does not do, and the harness must` |
| 1090 | H3 | `The seam` |
| 1106 | H3 | `Where the new code lives` |
| 1118 | H3 | `Two cautions` |
| 1127 | H3 | ``  `LLM-Remote-Runner` — reference, not dependency`` |
| 1137 | H2 | `13. Open questions` |
| 1164 | H2 | `14. First milestone` |
| 1200 | H2 | `15. Checked against source, not reviews` |
| 1206 | H3 | `Receipt-gated completion is not novel — two prior implementations` |
| 1236 | H3 | `Stall detection: still not found, and the near miss` |
| 1251 | H3 | `Two things adopted after reading, which the reviews did not surface` |
| 1275 | H3 | `What this changes about the project's claim` |
| 1288 | H2 | `16. Two executors: who owns the tool loop` |
| 1295 | H3 | `Why the CLI cannot be a `Backend`` |
| 1318 | H3 | `What delegation costs` |
| 1331 | H3 | `What delegation does not cost, and why that is the whole point` |
| 1345 | H3 | `Two mechanisms delegation requires` |
| 1368 | H3 | `What this improves` |

### Not headings: two false positives at SPEC.md:1093 and :1097

A naive `^#{1,2} ` scan of SPEC.md also matches two lines inside the fenced
Python block under `### The seam` (SPEC.md:1090). They are code comments, not
sections, and carry no normative clause:

```
1093:# transport (existing, untouched)
1097:# agent layer (new, in the harness)
```

Recorded here so a later heading count reconciles, and so neither is mistaken
for a specification section to audit.

## SCHEMA.md headings

| Line | Level | Heading (verbatim) |
|---|---|---|
| 1 | H1 | `Schemas` |
| 13 | H2 | `1. Data model` |
| 19 | H3 | `The one rule the schema exists to enforce` |
| 222 | H2 | `2. INTERPRET and PLAN output contract` |
| 224 | H3 | `Provenance stamp — how SURVEY tells generated from human` |
| 242 | H3 | ``  `SPEC.md` (generated)`` |
| 260 | H3 | ``  `checklist.yaml` — emitted once by PLAN, then frozen`` |
| 299 | H3 | ``  `ASSUMPTIONS.md` and `FINDINGS.md` `` |
| 307 | H2 | `3. Event stream` |

Totals: 21 H1/H2 sections across the two files (17 in SPEC.md, 4 in SCHEMA.md),
plus 39 H3 subsections, plus the 2 false positives noted above.

## Implementation inventory: build_harness/

34 files, 10,602 lines total. Line counts are the audit's map of where the
weight sits; a clause about a subsystem should be checked against the file
named here.

| Lines | File |
|---|---|
| 1321 | `build_harness/loop.py` |
| 906 | `build_harness/queue.py` |
| 897 | `build_harness/plan.py` |
| 476 | `build_harness/db.py` |
| 451 | `build_harness/interpret.py` |
| 450 | `build_harness/cli.py` |
| 438 | `build_harness/lifecycle.py` |
| 433 | `build_harness/e2e_open.py` |
| 426 | `build_harness/detached.py` |
| 423 | `build_harness/progress.py` |
| 367 | `build_harness/watcher.py` |
| 338 | `build_harness/e2e_closed_delegate.py` |
| 291 | `build_harness/audit.py` |
| 275 | `build_harness/executor.py` |
| 265 | `build_harness/e2e_closed.py` |
| 263 | `build_harness/toolchain.py` |
| 245 | `build_harness/delegate_backend.py` |
| 215 | `build_harness/receipts.py` |
| 201 | `build_harness/findings.py` |
| 199 | `build_harness/live_backend.py` |
| 191 | `build_harness/events.py` |
| 183 | `build_harness/environment.py` |
| 157 | `build_harness/turn.py` |
| 152 | `build_harness/inhibit.py` |
| 147 | `build_harness/safety.py` |
| 140 | `build_harness/smoke_delegate.py` |
| 131 | `build_harness/bounds.py` |
| 131 | `build_harness/faux_backend.py` |
| 131 | `build_harness/survey.py` |
| 111 | `build_harness/stall.py` |
| 108 | `build_harness/presets.py` |
| 81 | `build_harness/smoke_live.py` |
| 56 | `build_harness/scope.py` |
| 3 | `build_harness/__init__.py` |

### Adjacent, not the specification

These exist in the subject and are useful as evidence or as counter-evidence,
but they are not the specification and a contradiction with them is not a
finding under this goal:

- `PLAN.md` (17642 bytes), `README.md`, `LATER.md`, `BLOCKED.md`,
  `core-plan.md`, `core-plan-1b.md`, `notes/` (3 files), `wiki/`
- `tests/` (42 `test_*.py` files) and `scripts/` (7 shell scripts, including
  `verify_commands_runnable.sh`)

A passing test that encodes the implementation's behaviour is not evidence of
specification compliance; where a test and a spec clause disagree, the clause
governs and the test is itself part of the divergence.

## Provisional mapping, spec section to likely implementation

Not yet verified. This is the search order for later items, not a claim.

| Spec section | Candidate files |
|---|---|
| SPEC 1 (survey, autonomy dial, closed/open, freeze) | `survey.py`, `presets.py`, `interpret.py`, `plan.py` |
| SPEC 3 (item states, claim expiry, stall, DOC AUDIT, receipts) | `queue.py`, `loop.py`, `stall.py`, `audit.py`, `receipts.py` |
| SPEC 4 (context strategy, provider survival) | `loop.py`, `turn.py`, `live_backend.py` |
| SPEC 5 (cost control, run ceiling alerts) | `bounds.py`, `db.py`, `events.py` |
| SPEC 6 (memory) | `findings.py`, `db.py` |
| SPEC 7 (observability, watcher, detached, lifecycle, operator files) | `progress.py`, `watcher.py`, `detached.py`, `lifecycle.py` |
| SPEC 8 (write access, blast radius) | `safety.py`, `scope.py`, `inhibit.py`, `environment.py` |
| SPEC 9 (commits, identity, signing) | `safety.py`, `toolchain.py` |
| SPEC 12 / 16 (transport seam, two executors) | `turn.py`, `executor.py`, `delegate_backend.py`, `faux_backend.py` |
| SCHEMA 1 to 3 (data model, output contract, event stream) | `db.py`, `events.py`, `interpret.py`, `plan.py` |
