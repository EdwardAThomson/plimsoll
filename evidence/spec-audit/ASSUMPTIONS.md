---
harness:
  generated_by: build-harness/0.1
  run_id: r_5568723a3f33
  generated_at: 2026-07-30T19:59:32Z
  regenerable: true
---

# Assumptions

### The operator names 'the harness finding command' but does not spell out its invocation. The run root has no existing documentation to consult.

- choice: Discover the finding command from the running harness itself at the start of the run (its own CLI help / the tooling that invoked this run) and use it verbatim for every result, divergence and rule-out alike, recording each at the moment it is established.
- rejected: Inventing a plausible command name or deferring all recording to a single end-of-run batch write.
- reversal_cost: cheap

### Whether 'divergence' includes behaviour the spec is silent about, or only direct contradictions of written clauses.

- choice: Only a contradiction of a specific quotable clause in SPEC.md or SCHEMA.md counts. Genuine bugs with no governing clause are noted at most as context, never recorded as divergences.
- rejected: Treating any implementation defect or surprising behaviour as a divergence, which would make the evidence requirement (verbatim clause quotation) unsatisfiable.
- reversal_cost: moderate

### Whether the demonstration command may execute subject code, given the subject is read-only and must not be copied into the run root.

- choice: Yes: import or invoke build_harness in place (e.g. PYTHONPATH=/home/edward/Projects/scratch/spec-audit-subject with the venv python) with cwd in the run root, so every artifact written lands in the run root. Read-only execution is not modification.
- rejected: Restricting evidence to static reading and grep output, which would fail the operator's requirement that a command 'demonstrates that actual behaviour differs'.
- reversal_cost: moderate

### Python bytecode caching or import side effects could attempt writes into the subject tree during reproduction.

- choice: Run every reproduction with bytecode writing disabled (PYTHONDONTWRITEBYTECODE=1 / -B) and with any output paths pointed at the run root, then re-verify subject integrity afterwards.
- rejected: Running reproductions unguarded and relying solely on the filesystem read-only bit to prevent contamination.
- reversal_cost: cheap

### The subject may declare third-party dependencies that are not installed in /home/edward/Projects/build-harness/.venv, and the environment forbids installing anything.

- choice: Prefer reproductions that need only the standard library and the modules already importable in that venv. If a clause can only be demonstrated via an uninstallable dependency, record the divergence with static evidence plus an explicitly acknowledged verification gap rather than skipping it or installing packages.
- rejected: Installing missing packages to enable a reproduction, or silently dropping any clause whose demonstration needs an absent dependency.
- reversal_cost: moderate

### How exhaustive the audit should be, given no divergence count is known and the run must terminate.

- choice: Coverage-driven completion: walk every top-level section of SPEC.md and SCHEMA.md and dispose of each clause as divergent or ruled-out, rather than stopping after the first N interesting findings. Depth per clause is bounded by whether a demonstrating command can be constructed.
- rejected: Stopping at a fixed number of findings, or sampling only the sections that look most likely to be buggy.
- reversal_cost: moderate

### Where findings, evidence, and the coverage ledger physically live in the run root, since no documentation layout exists.

- choice: Create documentation in the run root: a findings document holding one entry per divergence (file:line, verbatim clause quotation, demonstration command and its real output), a companion ruled-out ledger keyed by spec section, and a README orienting a reader to both. Markdown, so quotations and command output are unambiguous.
- rejected: Keeping results only inside the harness finding store with no human-readable run-root document, or scattering them across ad hoc untracked scratch files.
- reversal_cost: cheap

### Whether a discrepancy between SPEC.md and SCHEMA.md themselves (documents contradicting each other) is in scope.

- choice: Treat both as the specification jointly. Where they conflict and the implementation follows one of them, record it as a documented-contradiction observation rather than an implementation divergence, and audit the implementation against the stricter reading.
- rejected: Picking one document as authoritative and silently declaring the other's clauses violated.
- reversal_cost: cheap

### Verbatim quotation is required, but markdown quoting can silently normalise whitespace, making 'verbatim' unverifiable.

- choice: Quote spec clauses as markdown blockquote lines so they can be mechanically extracted and matched (whitespace-normalised) against the pinned SPEC.md/SCHEMA.md text; the acceptance check enforces that every such quote of meaningful length is actually present in the subject documents.
- rejected: Paraphrasing clauses, or quoting without any machine-checkable convention.
- reversal_cost: cheap

### The operator forbids copying the subject into the run root, but reproductions may need fixture inputs resembling subject data.

- choice: Construct fixtures fresh in the run root from scratch or generate them by running the implementation; never copy subject files. Short quoted excerpts of SPEC.md/SCHEMA.md inside findings documents are evidence, not a copy of the repository.
- rejected: Copying subject files into the run root as convenient fixtures, which the operator explicitly prohibits.
- reversal_cost: expensive

### Hygiene problem outside the investigator's own files: `FINDINGS.md` is harness-owned, append-only and has no amend path, so a demonstration command recorded with a defect cannot be corrected where it is read.

- choice: Correct the command in the finding row it is rendered from, in `.harness/state.db`, by a targeted `UPDATE finding SET evidence=?` that changes only the shape of the fenced command and preserves the probe body, the spec quotes, the file:line references and the observed output byte for byte; back the original values up to `.harness/evidence_backup_i_91efbb0ecae9.json` first, and record a finding afterwards so the file regenerates from the corrected rows.
- rejected: Editing `FINDINGS.md` directly, which the next recorded finding silently overwrites; or re-recording the six D-blocks as new findings, which leaves the defective ones in place and duplicates the divergences.
- reversal_cost: cheap

### Hygiene problem outside the investigator's own files: the fenced-block extractor pairs backtick fences sequentially across the whole document, so any evidence field carrying an odd number of fences re-pairs every block after it.

- choice: Never put a fenced block in a finding's `--evidence` or `--obtained-by` text except as part of a complete D-block, and use indented code for anything else. Prose findings recorded during this item carry zero fences by construction.
- rejected: Relying on a reader's eye to spot mis-paired fences, or quoting shell snippets casually inside evidence prose.
- reversal_cost: expensive

### Hygiene problem outside the investigator's own files: the subject's own end-to-end helper, `e2e_closed._run`, spawns a subprocess whose working directory is inside the read-only subject tree.

- choice: Keep `PYTHONDONTWRITEBYTECODE=1` in the environment of every reproduction so the setting is inherited by that subprocess, and re-check the subject after every pass with `git status --porcelain` and a `find ... -name __pycache__`. Both were clean after the full re-run pass.
- rejected: Assuming the subprocess inherits a safe environment without checking, or dropping the D5 reproduction because it spawns one.
- reversal_cost: expensive

### Hygiene problem outside the investigator's own files: a scratch directory left inside the run root by a reproduction is invisible to `git status`, because `.harness/.gitignore` is `*` and a `probe-*` directory that contains only a state database has no unignored file in it.

- choice: Treat probe temp directories as an explicit cleanup obligation rather than trusting `git status` to surface them: `rm -rf probe-*` from the run root after any pass that runs the D-block commands.
- rejected: Reading a clean `git status` as evidence that a pass left nothing behind.
- reversal_cost: cheap
