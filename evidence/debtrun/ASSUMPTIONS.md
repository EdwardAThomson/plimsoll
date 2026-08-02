---
harness:
  generated_by: plimsoll/0.1
  run_id: r_6323a6e98c87
  generated_at: 2026-08-01T22:08:10Z
  regenerable: true
---

# Assumptions

### The gap-axis roster is defined by LEDGER-ROWS.md, which this step could not read (sandbox denied reads outside the working directory), so neither the axis names nor the ledger's format are known at spec time.

- choice: Derive the roster at build time by printing LEDGER-ROWS.md back, and make the completeness check runtime-derived: count ledger axis rows (markdown table rows minus the header, falling back to `## ` headings if the ledger is heading-structured) and require an equal number of `<!-- axis: NAME -->` markers in DESIGN-DEBT.md, each NAME occurring verbatim in the ledger.
- rejected: Freezing a guessed axis list, or a fixed section count, into the spec; that would be exactly the hand-computed constant LATER.md's frozen-verify section warns about, and it would block correct work if the guess were wrong.
- reversal_cost: moderate

### The prompt requires each section to carry four specific parts but does not name them, and "the cited line must actually support the claim" is not mechanically checkable in general.

- choice: Fix four literal labels ("What plimsoll does today", "Who does better", "What a fix would need", "What it would cost") and additionally require every cited line's exact text to be quoted verbatim in the document, which makes "printed back rather than recalled" a runnable check; semantic support is left as a stated gap.
- rejected: Free-form prose per section with only a human reading as the check, which would leave the strongest requirement in the prompt (citations that resolve and support their claim) entirely unverified.
- reversal_cost: cheap

### "Keep the original text and add a dated note beside it" does not say how additive-ness is to be proven.

- choice: Prove it mechanically: `git diff 31c3c8b -- LATER.md` must contain zero removed lines, so every original line survives byte-identical. Notes are dated 2026-08-01.
- rejected: Trusting the writing step to be additive and checking only that the new text is present; a reflowed paragraph would pass that and destroy the audit trail the amendment principle exists to protect.
- reversal_cost: cheap

### "Add each further instance you can confirm against the tree" leaves the confirmation bar undefined, and an unconfirmable instance could still be tempting to list.

- choice: Bar is: a commit sha in this repository's history that resolves via `git cat-file -e`, plus the mechanism it fixed being locatable in the tree. Every new bullet must name a sha, and the claimed count must equal the number of new bullets. Zero further confirmable instances is an acceptable outcome and must be recorded as such rather than padded.
- rejected: Adding every 2026-08-01 commit that plausibly looks like an unreachable-machinery fix; the section is about inflated confidence, and an inflated count would reproduce its own failure.
- reversal_cost: moderate

### Adding new test files changes the number the suite reports, so a README count written mid-run can go stale before the run ends.

- choice: Order the README item after all test-adding items, and write its verify to re-derive the count from `pytest --collect-only -q` at check time, so a later drift fails loudly instead of silently passing.
- rejected: Writing the count early and freezing it, or forbidding new test files to keep the number stable; the first reintroduces the stale constant this item exists to remove, the second discards work the prompt explicitly welcomes.
- reversal_cost: cheap

### Whether the README claim should be pinned to line 7 by index or found by content.

- choice: Find it by content (the single `N tests` claim in the file) and additionally assert there is exactly one such claim, so a second count added elsewhere fails rather than hides.
- rejected: Indexing line 7 literally, which breaks silently if any earlier line is added or rewrapped.
- reversal_cost: cheap

### The concurrent run cherry-picks into the same repository, so this clone's HEAD could move under the checks.

- choice: Anchor all untouched-files and additive-amendment checks to the fixed base sha 31c3c8b rather than to HEAD or to a symbolic ref. A sha is stable across reboots and shells, unlike the UNSTABLE tool paths that must not be frozen.
- rejected: Diffing against HEAD~N or against the branch tip, either of which shifts meaning the moment the other run's commits land.
- reversal_cost: cheap

### Whether "do not modify anything under plimsoll/" also forbids reading it, given the run must describe current plimsoll behaviour and what amend-verify shipped.

- choice: Read plimsoll/ freely and cite it by path:line; write nothing there. The constraint is about write conflicts with the concurrent clone.
- rejected: Treating plimsoll/ as opaque and sourcing behaviour claims from docs only, which would make DESIGN-DEBT.md's "what plimsoll does today" citations unverifiable against code.
- reversal_cost: cheap

### Whether "do not modify existing test files" permits a new test file that imports from or parametrises over an existing one.

- choice: Permitted, so long as no existing file's bytes change; new files under tests/ only, checked with `--diff-filter=MDR`.
- rejected: Forbidding new tests entirely to eliminate all interaction risk, which contradicts the prompt's explicit welcome of new test files.
- reversal_cost: cheap

### There is no way after the fact to prove the read-only input trees were not written to.

- choice: Record it as an acknowledged gap with no command, and enforce it by scope: this run writes only inside /home/edward/Projects/scratch/debtrun.
- rejected: Fabricating a check (e.g. comparing mtimes against an arbitrary threshold) that would read as verified while proving nothing, which is the same failure the prompt names about non-resolving citations.
- reversal_cost: cheap

### acceptance criterion lacks a runnable command: The read-only input trees /home/edward/Projects/scratch/comparison and /home/edward/Projects/agent-reviews are unmodified by this run. No command can establish this after the fact without a manifest captured before the run began, so this is recorded as an acknowledged gap rather than an acceptance check; it is enforced by scope (write nothing outside /home/edward/Projects/scratch/debtrun).

- choice: record as an acknowledged gap, not an ## Acceptance entry
- rejected: writing an acceptance entry that cannot fail
- reversal_cost: cheap

### acceptance criterion lacks a runnable command: Each cited line semantically supports the claim made on it. Resolution and verbatim quoting are checked mechanically above; whether the quoted line actually supports the sentence built on it is a judgement no command can make, and is recorded as an acknowledged gap for operator review.

- choice: record as an acknowledged gap, not an ## Acceptance entry
- rejected: writing an acceptance entry that cannot fail
- reversal_cost: cheap
