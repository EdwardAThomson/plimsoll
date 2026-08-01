---
harness:
  generated_by: plimsoll/0.1
  run_id: r_f6dca96683df
  generated_at: 2026-08-01T01:02:55Z
  regenerable: true
---

# Assumptions

### The prompt requires citations of path and line but fixes no citation syntax, and 'every claim carrying its citation' cannot be checked without one.

- choice: Fix the citation form as an inline backticked `<absolute-path>:<line>`, with the quoted passage as a markdown blockquote within 4 lines of it, so citations and quote fidelity are both mechanically verifiable.
- rejected: Free-form prose citations, or footnote-style references, which read more naturally but make quote-to-line verification impossible and reduce acceptance to eyeballing.
- reversal_cost: moderate

### '23 agents reviewed' does not say how the reviews tree is laid out or that it is one file per agent.

- choice: Treat each top-level entry of the reviews tree as one reviewed agent and require every entry to be accounted for by name in COMPARISON.md, whatever the actual count turns out to be; if the count is not 23, record the discrepancy in COMPARISON.md rather than forcing the number.
- rejected: Hard-coding 23 into the checks, which would fail spuriously or, worse, pass while silently skipping agents if the layout is nested.
- reversal_cost: cheap

### 'Record every result as it is established, not batched at the end' describes a process that leaves no direct trace in the final artefact.

- choice: Require a run-root ledger FINDINGS.md with one timestamped line per axis, non-decreasing timestamps, and full axis coverage, as the observable proxy for incremental recording.
- rejected: One git commit per axis in the run root, which is a stronger trace but couples the deliverable to commit hygiene and is easy to fake up in a single burst at the end anyway.
- reversal_cost: cheap

### 'Never modify them' is a prohibition with no stated means of proof.

- choice: Take MANIFEST.sha256 over both trees before any reading and verify it at the end, plus assert plimsoll's HEAD is c4616ea with a clean working tree; also assert no run-root file's hash matches a manifest entry, which catches copying.
- rejected: Trusting that read-only intent was honoured, or relying on mtimes, neither of which distinguishes a modified-and-restored file from an untouched one.
- reversal_cost: cheap

### The prompt does not say how many axes constitute a comparison, nor the balance between differences, ruled-out axes, and gaps.

- choice: Set floors of 8 axes overall, at least 5 established differences, at least 5 ruled out, and at least 3 plimsoll gaps, so the artefact cannot degenerate into an advantages-only list.
- rejected: No floors at all, letting the run stop at whatever it found first, which the prompt explicitly warns against ('a comparison that finds only advantages is not a comparison').
- reversal_cost: moderate

### 'Phrase every such claim that way' names a requirement but no wording.

- choice: Require one of a fixed set of hedging forms ('the review records', 'the review at', 'as recorded', 'at the pinned commit', 'the review reports') in every axis section that cites a review, so the constraint is greppable.
- rejected: Judging hedging by reading, which is what the requirement is guarding against and cannot be enforced by a command.
- reversal_cost: cheap

### Whether a plimsoll claim may rest on plimsoll's own prose (README, LATER.md) or must rest on source.

- choice: Accept any file in the plimsoll tree as a citable source, including LATER.md and docs, since the prompt itself points at LATER.md for gaps; but require the citation to name the file and line like any other.
- rejected: Restricting plimsoll citations to source files, which would make the explicitly-requested LATER.md gap findings uncitable.
- reversal_cost: cheap

### What to do with a reviewed agent that yields no axis at all.

- choice: Require a coverage table naming every reviewed agent with its disposition, so 'no axis found' is an explicit recorded outcome rather than an omission indistinguishable from an oversight.
- rejected: Reporting only the agents that produced axes, which is shorter but hides how much of the review corpus was actually read.
- reversal_cost: cheap

### Whether the pinned commit c4616ea should be verified or simply asserted, given the tree is read-only and may sit at some other HEAD.

- choice: Verify HEAD matches c4616ea and fail acceptance if it does not, treating the pin as a precondition of the evidence rather than a label.
- rejected: Reading whatever the working tree contains and recording the actual HEAD, which keeps the run unblocked but would silently produce citations to line numbers that do not correspond to the commit the report claims.
- reversal_cost: moderate

### No documentation exists in the target directory and the harness has already decided to create it.

- choice: Write a single README.md covering method, evidentiary standard, the pin, and how to re-run the checks, keeping COMPARISON.md purely the findings.
- rejected: Folding the method into COMPARISON.md's preamble, which saves a file but mixes methodology with the axis-by-axis record the prompt asks for.
- reversal_cost: cheap

### Whether comparison should extend to running or building either codebase to settle a disputed axis.

- choice: Documentary only: axes are settled from review text and plimsoll source, never from execution, since the reviews are the pinned record and executing upstream agents is neither reproducible here nor available offline.
- rejected: Running plimsoll's test suite or an agent to demonstrate behaviour, which would give stronger evidence for a few axes but introduces network and toolchain dependencies (cargo and go are absent, node is session-scoped) and cannot be applied evenly across 23 agents.
- reversal_cost: expensive
