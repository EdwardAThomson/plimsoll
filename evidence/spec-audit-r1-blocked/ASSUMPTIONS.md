---
harness:
  generated_by: build-harness/0.1
  run_id: r_6e9c2170ec0a
  generated_at: 2026-07-30T14:24:44Z
  regenerable: true
---

# Assumptions

### The operator prompt describes an investigation with no fixed deliverable format. What artifacts constitute the run's output?

- choice: Fix a three-file structure in the run root: findings/divergences.json (machine-readable findings), findings/ruled_out.json (coverage ledger of compliant candidates), findings/coverage.json (per-section audit status), plus findings/REPORT.md and README.md for humans, and findings/evidence/<id>.sh for re-runnable proof.
- rejected: A single free-form Markdown report, which would make the acceptance criteria unverifiable by command and would let citations and quotes drift without detection.
- reversal_cost: cheap

### 'Give a command whose output demonstrates the divergence' could mean a shell one-liner quoted in prose or an actual executable artifact.

- choice: Each finding gets an executable script findings/evidence/<id>.sh that exits 0 only when the divergent behaviour reproduces, so the whole evidence set is machine-re-runnable.
- rejected: Quoting commands in prose only, which cannot be verified and rots silently.
- reversal_cost: cheap

### How many divergences must be found for the run to have succeeded? The prompt says there is no fixed list.

- choice: Do not set a minimum finding count. Success is judged on evidential quality and on demonstrated coverage: every top-level spec section accounted for in coverage.json and a non-empty ruled-out ledger. Zero findings with full coverage is a legitimate outcome; zero findings with no ruled-out entries is not.
- rejected: Requiring a fixed quota (e.g. at least five divergences), which would incentivise inventing or inflating weak findings.
- reversal_cost: moderate

### The subject's own harness code may be executable, but running it could invoke model APIs, write files, or require credentials.

- choice: Evidence must be producible offline: exercise the subject by importing modules and calling pure functions, or by invoking it with inputs that stop before any network boundary, always with cwd in the run root. Any clause that can only be checked by a live model call is recorded as an acknowledged gap in coverage.json with status partial, not asserted as a divergence.
- rejected: Running the harness end-to-end against a real API, which is slow, costs money, may need absent credentials, and is not authorised by the prompt.
- reversal_cost: moderate

### 'Divergence' is undefined in scope: does a missing feature, an undocumented extra, or a silent stricter check count?

- choice: Count any of: behaviour contradicting a normative clause, a documented rule the code does not implement, and an implemented behaviour in a documented area that the document contradicts or omits where the omission changes observable output (e.g. an extra required schema field). Record the sub-kind on each finding.
- rejected: Restricting to direct MUST-violations only, which would miss schema drift, the most likely real class of divergence between a SCHEMA.md and its emitters.
- reversal_cost: moderate

### The subject may import third-party packages unavailable to the probed interpreter, making dynamic evidence impossible for some clauses.

- choice: Attempt import-based evidence first; on ImportError, fall back to AST/source-level evidence (grep, ast module) and mark the finding's confidence accordingly, explicitly stating the behaviour was not executed.
- rejected: Installing the subject's dependencies, which would alter the probed environment and risks writing into ./subject.
- reversal_cost: cheap

### SPEC.md and SCHEMA.md may themselves contain internal contradictions, making 'the spec says X' ambiguous.

- choice: Where two clauses conflict, record the conflict in coverage.json as a note against both sections and do not raise a divergence against the implementation for choosing either reading; a divergence requires an unambiguous clause.
- rejected: Picking the stricter reading and reporting the implementation as divergent, which would produce findings that are really spec defects attributed to code.
- reversal_cost: cheap

### Where should scratch files created while exercising the subject live?

- choice: All scratch under the run root (e.g. ./scratch/), never inside ./subject, never in /tmp, so evidence is reproducible and the read-only constraint is mechanically checkable.
- rejected: Using system temp directories, which makes evidence non-reproducible and hides accidental writes from the cleanliness check.
- reversal_cost: cheap

### The cleanliness check for ./subject could be a git status check or a content hash.

- choice: Use git rev-parse plus git status --porcelain inside ./subject, requiring HEAD at 2df7aab and empty porcelain output, which catches both modifications and stray untracked files.
- rejected: A recorded checksum manifest, which is equivalent but adds a baseline file that could itself drift.
- reversal_cost: cheap

### Coverage.json keys on 'top-level section headings' but Markdown heading depth is a judgement call.

- choice: Treat level-1 and level-2 ATX headings (# and ##) in SPEC.md and SCHEMA.md as the coverage units, matched verbatim; deeper subsections are covered implicitly by their parent's note.
- rejected: Enumerating every heading at all depths, which inflates the ledger with trivial rows without improving real coverage.
- reversal_cost: cheap

### Documentation decision says 'create', but the subject already has documentation of its own that must not be touched.

- choice: Create README.md in the run root documenting the audit itself (what was audited, how to re-run the evidence, how to read the findings files), not documentation of the subject.
- rejected: Writing or amending documentation inside ./subject, which violates the read-only constraint.
- reversal_cost: cheap
