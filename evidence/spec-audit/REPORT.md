# Audit report: build-harness against its own specification

Subject: `/home/edward/Projects/scratch/spec-audit-subject`, pinned at commit
`fef54573c058024e2b135ece61d0f7e49a035279` (`fef5457`), read in place and never
modified. Specification: the subject's `SPEC.md` (1375 lines) and `SCHEMA.md`
(372 lines) at that commit. Implementation: the subject's `build_harness/`
package. Everything this run wrote lives in the run root
`/home/edward/Projects/scratch/spec-audit`; no part of the subject was copied
into it.

This file is an index. It carries no evidence of its own: every claim below is
discharged by a numbered block elsewhere in the run root, and each row names the
block that holds the file, the line, the verbatim clause and the command.

- `FINDINGS.md` — the D-blocks, one per divergence. Harness-owned: it is
  regenerated whole from the finding store on every insert.
- `RULED_OUT.md` — the R-blocks, one per candidate examined and found compliant.
- `COVERAGE.md` — the section ledger: every top-level heading of the two
  documents, each disposed of by D-block and/or R-block id.
- `CANDIDATES.md` — the 203 testable clauses (C1-C203) the specification
  decomposes into, and the module each binds to.
- `RERUN.md` — the independent re-run of all 15 demonstration commands.
- `ASSUMPTIONS.md` — what this audit took as given, and the hygiene problems
  found outside the investigator's own files.

## Result in one line

Fifteen divergences confirmed, twenty-one candidates ruled out as compliant,
across all 23 top-level sections of the two documents. Every divergence
survived an adversarial re-check, and every demonstration command reproduces.

## Confirmed divergences

Fifteen. Each has been re-checked adversarially against the rest of `SPEC.md`
and `SCHEMA.md` for a clause that would excuse the observed behaviour, and each
carries `- Status: CONFIRMED` in its block. None was retracted.

| id | section | implementation | the divergence |
|----|---------|----------------|----------------|
| D1 | SPEC.md § 5. Cost control | `build_harness/cli.py:138` | the run ceiling is never set and `ceiling.alert` is never emitted |
| D2 | SPEC.md § 3. The loop | `build_harness/bounds.py:50` | `max_step_cost` is specified but absent; only the item cap exists |
| D3 | SPEC.md § 5. Cost control | `build_harness/cli.py:153` | no startup check that a cap sits above the observed median |
| D4 | SPEC.md § 3. The loop; § 5. Cost control | `build_harness/progress.py:340` | a stalled window never reaches `progress` |
| D5 | SPEC.md § 7. Observability; § 1. What it is | `build_harness/audit.py:49` | `LATER.md`, the scope tripwire, has no writer anywhere in the tree |
| D6 | SPEC.md § 7. Observability; § 3. The loop | `build_harness/queue.py:799` | `BLOCKED.md` is never written on exit 2 or attempt exhaustion |
| D7 | SCHEMA.md § 2. INTERPRET and PLAN output contract; SPEC.md § 7. Observability | `build_harness/audit.py:117` | `DEVLOG.md` is written by the harness without the provenance stamp, and the harness's own writer then refuses it as human-authored |
| D8 | SCHEMA.md § 2. INTERPRET and PLAN output contract; § 1. Data model; § 3. Event stream | `build_harness/interpret.py:438` | the `assumption` table has no writer; `ASSUMPTIONS.md` is rendered from memory, not from its table |
| D9 | SPEC.md § 12. Transport; § transport (existing, untouched) | `build_harness/live_backend.py:175` | the declared transport seam is unused; the harness drives the provider itself |
| D10 | SPEC.md § 4. Context strategy | `build_harness/progress.py:264` | transport retries are counted but never surfaced in `progress` |
| D11 | SPEC.md § 8. Write access and blast radius | `build_harness/loop.py:280` | the secret the sandbox masks is handed straight back by the harness's own `read_file` tool |
| D12 | SPEC.md § 6. Memory | `build_harness/db.py:39` | there is no memory store; three of § 6's four mechanisms have no implementation |
| D13 | SPEC.md § 10. Testing the harness itself | `build_harness/plan.py:199` | negative controls are optional, so a verification that has never failed still earns the tick |
| D14 | SPEC.md § 16. Two executors; § 4. Context strategy | `build_harness/executor.py:193` | the delegate passes `--resume` between steps, which § 16 says it does not |
| D15 | SPEC.md § 11. Deliberately not building | `build_harness/loop.py:1` | the loop has no line budget and is the god-file § 11 says to prevent |

Each row's full block in `FINDINGS.md` gives the remaining implementation sites,
the clause quoted verbatim on `> ` lines, a read-only non-interactive command,
its real captured output and exit status, the counter-check that would have
disproved it, and its confirmed status.

Three patterns account for most of the fifteen. Six are *specified but never
built*: D1, D2, D3, D5, D6 and D12 name a control the documents describe in
detail for which no writer, emitter or table exists anywhere in the tree. Three
are *measured but never shown*: D4 and D10 record the value faithfully in the
database and never read it back into the report the documents say carries it,
and D8 renders a document from memory beside an empty table. The rest are
active contradictions of a stated rule: D7, D9, D11, D13, D14 and D15.

## Ruled out as compliant

Twenty-one. Each names the clause it was checked against, the implementation
line that would have violated it, and why it does not, so the same ground is not
covered twice.

| id | section | checked | what was established |
|----|---------|---------|----------------------|
| R1 | SPEC.md § 3. The loop; SCHEMA.md § 1. Data model | `build_harness/queue.py:43` | attempts-per-item bound, failure counter and promotion gate are compliant |
| R2 | SCHEMA.md § 1. Data model | `build_harness/db.py:40` | the SQLite schema matches § 1's DDL, constraints and triggers |
| R3 | SCHEMA.md § 3. Event stream | `build_harness/db.py:168` | the event-type registry is exactly § 3's table, in both directions |
| R4 | SPEC.md § 3. The loop | `build_harness/bounds.py:94` | the per-run iteration bound is `ceil(1.5 × items)` exactly |
| R5 | SPEC.md § 1. What it is | `build_harness/presets.py:65` | the four shipped presets carry exactly § 1's flag sets |
| R6 | SPEC.md § 7. Observability | `build_harness/progress.py:431` | the open-run report states distance to goal as unknown and estimates nothing |
| R7 | SCHEMA.md § 3. Event stream | `build_harness/lifecycle.py:322` | `loop.heartbeat` is emitted per step inside a long item, not only at boundaries |
| R8 | SCHEMA.md § 2. INTERPRET and PLAN output contract | `build_harness/plan.py:247` | all six pre-freeze checklist validations exist and every one is fatal |
| R9 | SCHEMA.md § 2. INTERPRET and PLAN output contract | `build_harness/plan.py:445` | `checklist.yaml` is emitted in the documented shape, stamped `regenerable: false`, then frozen with SQLite authoritative |
| R10 | SCHEMA.md § 2. INTERPRET and PLAN output contract | `build_harness/survey.py:58` | the stamp parser fails safe in the reading direction: anything short of a complete stamp is human |
| R11 | SCHEMA.md § 2. INTERPRET and PLAN output contract | `build_harness/loop.py:1397` | `scope` is genuinely optional and advisory, and an unscoped item can fire no `scope.exceeded` |
| R12 | SCHEMA.md § 2. INTERPRET and PLAN output contract | `build_harness/interpret.py:303` | generated `SPEC.md` carries the stamp then the six sections in the documented order, and every acceptance entry is falsifiable |
| R13 | SCHEMA.md § 2. INTERPRET and PLAN output contract | `build_harness/findings.py:146` | `FINDINGS.md` is a whole-file rendering of the `finding` table, one block per row, fields in table order |
| R14 | SCHEMA.md § 1. Data model | `build_harness/receipts.py` and six further modules, one per table | every table § 1 declares has a writer and is populated by a real run, except `assumption`; D8 is isolated |
| R15 | SPEC.md § Harness spec — draft 0.1 | `build_harness/__init__.py:1` | the preamble carries no clause the implementation can contradict |
| R16 | SPEC.md § 2. Design principles | `build_harness/environment.py:143` | the three design principles § 2 attaches to a mechanism each have that mechanism |
| R17 | SPEC.md § 9. Commits, identity and signing | `build_harness/loop.py:590` | agent commits carry the distinct unsigned identity § 9 specifies, with no credential reachable |
| R18 | SPEC.md § 13. Open questions | `build_harness/cli.py:587` | § 13's two resolved questions that bind the implementation are both honoured |
| R19 | SPEC.md § 14. First milestone | `build_harness/loop.py:81` | the per-item loop ships exactly PREPARE, EXECUTE, COMMIT, with no PLAN and no REVIEW step |
| R20 | SPEC.md § agent layer (new, in the harness) | `build_harness/turn.py:124` | the agent layer defines exactly the three shapes the seam declares, and knows nothing of the transport |
| R21 | SCHEMA.md § Schemas | `build_harness/survey.py:58` | the preamble carries no clause the implementation can contradict |

R14 is the one rule-out that bounds a divergence rather than closing a section:
it establishes that the missing-writer defect found in D8 is confined to the
`assumption` table and does not generalise to the other nine.

## Section ledger

All 23 top-level headings of the two documents are disposed of; `COVERAGE.md`
carries the same ledger with the reasoning. Two entries are Python comments
inside the fenced block opened at `SPEC.md:1092` rather than real headings; they
are listed because the section inventory is taken by a fence-blind regex, and
omitting them would leave a gap indistinguishable from an unexamined section.

| section | disposed by |
|---------|-------------|
| SPEC.md § Harness spec — draft 0.1 | R15 (no testable claim) |
| SPEC.md § 1. What it is | D5; R5 |
| SPEC.md § 2. Design principles, each traceable to a failure | R16 |
| SPEC.md § 3. The loop | D2, D4, D6; R1, R4 |
| SPEC.md § 4. Context strategy — the biggest single change | D10, D14 |
| SPEC.md § 5. Cost control | D1, D3, D4 |
| SPEC.md § 6. Memory | D12 |
| SPEC.md § 7. Observability — build it first, not last | D4, D5, D6, D7; R6 |
| SPEC.md § 8. Write access and blast radius | D11 |
| SPEC.md § 9. Commits, identity and signing | R17 |
| SPEC.md § 10. Testing the harness itself | D13 |
| SPEC.md § 11. Deliberately not building | D15 |
| SPEC.md § 12. Transport: `llm-backends`, and the agent layer above it | D9 |
| SPEC.md § transport (existing, untouched) | D9 |
| SPEC.md § agent layer (new, in the harness) | R20 |
| SPEC.md § 13. Open questions | R18 |
| SPEC.md § 14. First milestone | R19 |
| SPEC.md § 15. Checked against source, not reviews | D13 |
| SPEC.md § 16. Two executors: who owns the tool loop | D13, D14 |
| SCHEMA.md § Schemas | R21 (no testable claim) |
| SCHEMA.md § 1. Data model | D8; R1, R2, R14 |
| SCHEMA.md § 2. INTERPRET and PLAN output contract | D7, D8; R8, R9, R10, R11, R12, R13 |
| SCHEMA.md § 3. Event stream | D8; R3, R7 |

Three sections carry no falsifiable claim about `build_harness/`: the two
preambles (R15, R21) and the remainder of SPEC.md § 14, whose second clause
governs an eval rig outside the audited package. That is recorded rather than
counted as coverage.

## Closing checks

Run from the run root against the state this report describes.

- Subject integrity. `git rev-parse HEAD` in the subject returns
  `fef54573c058024e2b135ece61d0f7e49a035279`, and `git status --porcelain`
  returns nothing: the tree is at the pinned commit with no modification. The
  audit read it by absolute path throughout.
- No subject copy in the run root. Neither
  `/home/edward/Projects/scratch/spec-audit/build_harness` nor
  `/home/edward/Projects/scratch/spec-audit/spec-audit-subject` exists, and no
  `SCHEMA.md` exists anywhere under the run root.
- Incremental record. At the close of the run, 30 separate run-root commits
  touch `FINDINGS.md` or `RULED_OUT.md`, against a required floor of three, and
  they are spread across all nine items, so the record was built as the work
  happened rather than assembled at the end. Twenty-eight carry their item id in
  the subject; the two scaffold commits, `9a2a8cf` and `b69f0f8`, carry the run
  id instead.
- Quote fidelity. Every `> ` line in the run root, 211 of them, matches the
  pinned `SPEC.md` or `SCHEMA.md` byte-for-byte after whitespace normalisation,
  alongside 199 `build_harness/<file>.py:<line>` citations. Nothing is
  paraphrased.
- Reproducibility. All 15 demonstration commands re-run at exit status 0 from a
  fresh shell and reproduce their recorded output exactly, the slowest in 0.65
  seconds; see `RERUN.md`.

## What this report does not claim

The audit is a static and behavioural read of the pinned tree against the two
documents, not a test of whether the harness works. A rule-out means the quoted
clause is honoured at the line checked, not that the surrounding code is free of
defects, and `CANDIDATES.md` records which of the 203 clauses each block
discharges. Divergences are stated against the specification as written; where
the specification is itself ambiguous, `ASSUMPTIONS.md` records the reading
taken.
