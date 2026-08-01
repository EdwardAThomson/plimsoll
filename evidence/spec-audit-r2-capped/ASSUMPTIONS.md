---
harness:
  generated_by: build-harness/0.1
  run_id: r_1d3d6236a5b1
  generated_at: 2026-07-30T18:21:57Z
  regenerable: true
---

# Assumptions

### The operator gives no output format for the audit. Findings could be one monolithic report or split artifacts.

- choice: Split into FINDINGS.md (confirmed divergences, one '## Divergence N: ...' section each with file:line, a verbatim '> ' blockquote of the spec clause, and a demonstration command), RULED_OUT.md (compliant candidates with reasons), COVERAGE.md (spec-section-to-outcome map), README.md (orientation), and evidence/ (demonstrate.sh plus captured output).
- rejected: A single REPORT.md containing everything, which would make per-criterion verification and the no-repeat-ground requirement much harder to check mechanically.
- reversal_cost: cheap

### 'Divergence' is undefined. It could mean only hard contradictions, or also silence, under-specification, and stylistic drift.

- choice: A divergence requires a specific specification clause that the implementation contradicts: behaviour differs, a named field/default/enum differs, or a stated guarantee does not hold. Spec silence where the code does something extra is recorded in RULED_OUT.md as 'unspecified, not a divergence' rather than as a finding.
- rejected: Counting any gap between document and code (including things the spec simply never mentions) as a divergence, which would flood the report with unfalsifiable items and dilute the evidence standard the operator asked for.
- reversal_cost: moderate

### The operator requires 'a concrete command whose output demonstrates that actual behaviour differs'. Some divergences are structural (a schema field name, a missing enum value) and have no natural runtime trigger.

- choice: Static-but-executable demonstrations count: importing the subject module and printing the schema object, the default value, the constant, or the regex, so the command's output is the actual value contradicting the quoted clause. Pure grep of source text is used only as a supplement, never as the sole demonstration where the value can be evaluated.
- rejected: Requiring a full end-to-end harness run for every finding, which would be slow, could need network or model access, and would make structurally-real divergences undemonstrable and therefore droppable.
- reversal_cost: moderate

### Running the subject's code may need a writable working directory, but the subject tree is read-only and must not be used as a workspace.

- choice: Run all demonstrations with cwd set to a scratch directory under the run root (or /tmp), with PYTHONPATH pointing at the subject root and PYTHONDONTWRITEBYTECODE=1 / python -B so no __pycache__ is written into the subject.
- rejected: Installing the subject with pip -e (writes egg-info into the subject and mutates the venv) or copying the package into the run root (explicitly forbidden).
- reversal_cost: cheap

### No stopping condition is given for an investigation with an unknown number of findings.

- choice: Stop when every top-level section of SPEC.md and SCHEMA.md has an entry in COVERAGE.md (divergence, ruled out, or deferred with reason) and a further pass over the highest-density areas yields nothing new. Coverage of the spec surface, not a finding count, is the completion signal.
- rejected: Stopping at a fixed number of findings (for example the first five), which would bias toward whatever is easiest to find and leave the spec surface unevenly examined.
- reversal_cost: moderate

### Whether the subject's own test suite may be executed as evidence.

- choice: Run the subject's tests read-only if present, from a scratch cwd with bytecode writing disabled, and cite failures or passes as supporting evidence only. A finding never rests on a test result alone.
- rejected: Refusing to run subject tests at all (loses cheap, high-signal evidence) and, at the other extreme, treating a failing subject test as itself a spec divergence without tracing it to a quoted clause.
- reversal_cost: cheap

### Severity or priority ordering of findings is not requested.

- choice: Order FINDINGS.md by evidential strength and blast radius (silent wrong behaviour first, then contract/schema mismatches, then documentation-versus-code drift in observable strings), and state the ordering rule in README.md.
- rejected: Reporting in file-scan order, which is easier but makes the report harder to act on and hides which divergences actually matter.
- reversal_cost: cheap

### Whether documents other than SPEC.md and SCHEMA.md in the subject (README, docstrings, comments) count as specification.

- choice: Only SPEC.md and SCHEMA.md are the specification, exactly as the operator stated. Other documents are consulted for context and may be quoted as corroboration, but no finding rests on them.
- rejected: Treating the subject's README or module docstrings as normative too, which would broaden the surface beyond the operator's definition and produce findings the operator did not ask for.
- reversal_cost: cheap

### The audit could be run partly against a checked-out copy for convenience, or entirely in place.

- choice: Entirely in place by absolute path, with integrity re-checked before and after every phase that touches the subject.
- rejected: git worktree / git archive into the run root for a writable copy, which is convenient but explicitly forbidden by the operator.
- reversal_cost: expensive

### Node and npm are on PATH but their paths are session-scoped and unstable; the subject may include JavaScript or JSON tooling.

- choice: Reference node/npm only by bare name if the subject requires them, and prefer the pinned Python interpreter for all JSON/schema inspection so the frozen checklist stays runnable after the operator's shell exits.
- rejected: Freezing the /run/user/1000/fnm_multishells/... paths into verify commands, which would break on reboot or shell exit and turn passing items into unverifiable ones.
- reversal_cost: cheap
