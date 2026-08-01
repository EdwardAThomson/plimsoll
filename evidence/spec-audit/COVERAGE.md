# Coverage ledger

Every top-level (`#` / `##`) heading of the subject's `SPEC.md` and `SCHEMA.md`
at pinned commit `fef5457`, listed verbatim. Each section is disposed of exactly
once: a divergence goes to `FINDINGS.md` as a D-block, a compliant check goes to
`RULED_OUT.md` as an R-block.

Status values: `TODO` (not yet examined), `IN PROGRESS`, `DIVERGENT (D<n>)`,
`COMPLIANT (R<n>)`, `NO TESTABLE CLAUSE` (prose with nothing the implementation
can contradict).

Two entries below (`transport (existing, untouched)`, `agent layer (new, in the
harness)`) are Python comments inside the fenced code block opened at
`SPEC.md:1092`, not real headings. They are listed because the section inventory
is taken by a fence-blind regex, and because omitting them would leave a gap in
the ledger that could not be told apart from an unexamined section.

## Sections

- SPEC.md § Harness spec — draft 0.1 — status: NO TESTABLE CLAUSE (R15)
- SPEC.md § 1. What it is — status: IN PROGRESS (D5 divergent; R5 compliant)
- SPEC.md § 2. Design principles, each traceable to a failure — status: COMPLIANT (R16) — all 4 candidates C28-C31 disposed
- SPEC.md § 3. The loop — status: IN PROGRESS (D2, D4, D6 divergent; R1, R4 compliant)
- SPEC.md § 4. Context strategy — the biggest single change — status: DIVERGENT (D10, D14)
- SPEC.md § 5. Cost control — status: IN PROGRESS (D1, D3, D4 divergent)
- SPEC.md § 6. Memory — status: DIVERGENT (D12) — all 5 candidates C83-C87 disposed
- SPEC.md § 7. Observability — build it first, not last — status: IN PROGRESS (D4, D5, D6, D7 divergent; R6 compliant)
- SPEC.md § 8. Write access and blast radius — status: DIVERGENT (D11)
- SPEC.md § 9. Commits, identity and signing — status: COMPLIANT (R17) — all 6 candidates C114-C119 disposed
- SPEC.md § 10. Testing the harness itself — status: DIVERGENT (D13)
- SPEC.md § 11. Deliberately not building — status: DIVERGENT (D15) — all 6 candidates C123-C128 disposed
- SPEC.md § 12. Transport: `llm-backends`, and the agent layer above it — status: DIVERGENT (D9)
- SPEC.md § transport (existing, untouched) — status: DIVERGENT (D9) — C133 disposed
- SPEC.md § agent layer (new, in the harness) — status: COMPLIANT (R20) — C134 disposed
- SPEC.md § 13. Open questions — status: COMPLIANT (R18) — all 2 candidates C135-C136 disposed
- SPEC.md § 14. First milestone — status: COMPLIANT (R19) — C137 disposed; C138 governs the external eval rig
- SPEC.md § 15. Checked against source, not reviews — status: DIVERGENT (D13) — C139 disposed
- SPEC.md § 16. Two executors: who owns the tool loop — status: DIVERGENT (D13, D14)
- SCHEMA.md § Schemas — status: NO TESTABLE CLAUSE (R21) — the three contracts it enumerates are disposed of under §1, §2 and §3 below
- SCHEMA.md § 1. Data model — status: IN PROGRESS (D8 divergent; R1, R2, R14 compliant)
- SCHEMA.md § 2. INTERPRET and PLAN output contract — status: IN PROGRESS (D7, D8 divergent; R8, R9, R10, R11, R12, R13 compliant) — all 12 candidates C175-C186 disposed
- SCHEMA.md § 3. Event stream — status: IN PROGRESS (D8 divergent; R3, R7 compliant)
