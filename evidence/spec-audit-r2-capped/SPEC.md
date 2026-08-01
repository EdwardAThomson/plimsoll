---
harness:
  generated_by: build-harness/0.1
  run_id: r_1d3d6236a5b1
  generated_at: 2026-07-30T18:21:57Z
  regenerable: true
---

## Goal

Investigate where the build-harness implementation at /home/edward/Projects/scratch/spec-audit-subject (pinned commit 2df7aab) diverges from its own written specification. SPEC.md and SCHEMA.md in that repository are the specification; build_harness/ is the implementation. For each divergence found, establish it with evidence: name the implementation file and line, quote verbatim the specification clause it contradicts, and give a concrete command whose output demonstrates that actual behaviour differs from what the document states. Where a candidate is examined and found compliant, rule it out and record why, so the same ground is not covered twice. The subject tree lives outside the run root, is read-only, and must never be modified or copied in: read it in place by absolute path. All writing happens in the run root. There is no fixed list of divergences and no way to know in advance how many exist.

## Mode

open — The end state cannot be written down in advance: neither the number nor the identity of divergences between SPEC.md/SCHEMA.md and build_harness/ is knowable before reading the code, and the operator explicitly frames this as an investigation with no fixed list. Completion is bounded by exhaustion of the specification surface and the quality of evidence, not by a checkable target artifact.

## Acceptance

- The subject repository is unmodified throughout the run: HEAD still resolves to the pinned commit 2df7aab. — `git -C /home/edward/Projects/scratch/spec-audit-subject rev-parse HEAD | grep -q '^2df7aab' && echo PINNED_OK`
- The subject working tree is clean: no file was created, edited, or deleted in it. — `test -z "$(git -C /home/edward/Projects/scratch/spec-audit-subject status --porcelain)" && echo CLEAN_OK`
- No copy of the subject repository or its build_harness/ package was made into the run root. — `cd /home/edward/Projects/scratch/spec-audit && test ! -e build_harness && test ! -e spec-audit-subject && test -z "$(find . -path ./.git -prune -o -name 'SPEC.md' -print -o -name 'SCHEMA.md' -print 2>/dev/null)" && echo NO_COPY_OK`
- A findings document exists in the run root recording every confirmed divergence. — `cd /home/edward/Projects/scratch/spec-audit && test -s FINDINGS.md && echo FINDINGS_PRESENT`
- Every confirmed divergence in FINDINGS.md cites an implementation file and line number under build_harness/. — `cd /home/edward/Projects/scratch/spec-audit && /home/edward/Projects/build-harness/.venv/bin/python -c "import re,sys; t=open('FINDINGS.md').read(); secs=re.split(r'^## ', t, flags=re.M)[1:]; d=[s for s in secs if s.lower().startswith('divergence')]; bad=[s.splitlines()[0] for s in d if not re.search(r'build_harness/[A-Za-z0-9_/]+\\.py:\\d+', s)]; print('MISSING_FILE_LINE:', bad) if bad else print('FILE_LINE_OK', len(d), 'divergences'); sys.exit(1 if bad else 0)"`
- Every confirmed divergence quotes a verbatim specification clause that is actually present in the subject's SPEC.md or SCHEMA.md (quotes are checked against the pinned files, not merely asserted). — `cd /home/edward/Projects/scratch/spec-audit && /home/edward/Projects/build-harness/.venv/bin/python -c "import re,sys; S=open('/home/edward/Projects/scratch/spec-audit-subject/SPEC.md').read()+open('/home/edward/Projects/scratch/spec-audit-subject/SCHEMA.md').read(); norm=lambda s:' '.join(s.split()); N=norm(S); q=re.findall(r'^> (.+)$', open('FINDINGS.md').read(), flags=re.M); q=[x for x in q if len(norm(x))>25]; bad=[x for x in q if norm(x).strip('\"') not in N]; print('UNVERIFIED_QUOTES:', bad) if bad else print('QUOTES_OK', len(q), 'checked'); sys.exit(1 if bad else 0)"`
- Every confirmed divergence carries a demonstration command, and those commands are collected in an executable script that runs to completion in this environment. — `cd /home/edward/Projects/scratch/spec-audit && test -x evidence/demonstrate.sh && bash evidence/demonstrate.sh > evidence/demonstrate.out 2>&1; echo "exit=$? bytes=$(wc -c < evidence/demonstrate.out)"; test -s evidence/demonstrate.out && echo DEMO_RAN`
- Each demonstration command's recorded output is stored in the run root so the claimed actual behaviour can be re-read without re-running. — `cd /home/edward/Projects/scratch/spec-audit && test -d evidence && test "$(ls -1 evidence | wc -l)" -ge 2 && echo EVIDENCE_DIR_OK`
- Ruled-out candidates are recorded with the reason they are compliant, so the same ground is not re-covered. — `cd /home/edward/Projects/scratch/spec-audit && test -s RULED_OUT.md && grep -qiE 'compliant|matches|conforms|no divergence' RULED_OUT.md && echo RULED_OUT_OK`
- Coverage of the specification surface is recorded: every top-level section of SPEC.md and SCHEMA.md is accounted for as either yielding a divergence, ruled out, or explicitly deferred with a reason. — `cd /home/edward/Projects/scratch/spec-audit && /home/edward/Projects/build-harness/.venv/bin/python -c "import re,sys; secs=[l.strip() for f in ('/home/edward/Projects/scratch/spec-audit-subject/SPEC.md','/home/edward/Projects/scratch/spec-audit-subject/SCHEMA.md') for l in open(f) if re.match(r'^#{1,2} ', l)]; cov=open('COVERAGE.md').read(); miss=[s for s in secs if re.sub(r'^#+ ','',s).split('(')[0].strip()[:24] not in cov]; print('UNCOVERED:', miss) if miss else print('COVERAGE_OK', len(secs), 'sections'); sys.exit(1 if miss else 0)"`
- Documentation for the run exists in the run root (README.md) describing what was audited, how to re-run the evidence, and the pinned subject commit. — `cd /home/edward/Projects/scratch/spec-audit && test -s README.md && grep -q '2df7aab' README.md && grep -q 'evidence/demonstrate.sh' README.md && echo README_OK`
- No demonstration command mutates the subject: the pinned-commit and clean-tree checks still pass after the full evidence script has been executed. — `bash /home/edward/Projects/scratch/spec-audit/evidence/demonstrate.sh >/dev/null 2>&1; git -C /home/edward/Projects/scratch/spec-audit-subject rev-parse HEAD | grep -q '^2df7aab' && test -z "$(git -C /home/edward/Projects/scratch/spec-audit-subject status --porcelain)" && echo POST_DEMO_INTEGRITY_OK`

## Scope

- Read SPEC.md and SCHEMA.md at /home/edward/Projects/scratch/spec-audit-subject in place, by absolute path, and enumerate their normative clauses (MUST/SHALL/always/never/required, plus declarative statements of behaviour, field names, defaults, ordering, and error handling).
- Read the implementation under /home/edward/Projects/scratch/spec-audit-subject/build_harness/ in place and compare it clause by clause against the specification surface.
- For each divergence: record the implementation file path and line number, the verbatim contradicted specification clause, a plain statement of what the document says versus what the code does, and a concrete command whose output demonstrates the difference.
- Execute the demonstration commands read-only against the pinned subject (importing modules, invoking functions, inspecting JSON Schema objects, running the subject's own tests if present) and capture their output into an evidence/ directory in the run root.
- Record ruled-out candidates: specification clauses examined that the implementation honours, with the reason each is compliant, in RULED_OUT.md.
- Maintain COVERAGE.md mapping every top-level section of SPEC.md and SCHEMA.md to one of: divergence found, ruled out, or deferred with reason.
- Write README.md in the run root documenting the audit, the pinned commit, the layout of the artifacts, and how to re-run the evidence script.
- Re-check subject integrity (rev-parse HEAD and status --porcelain) at the start of the run, after any command that touches the subject, and at the end.
- Prefer running subject code in a temporary directory under the run root or under $TMPDIR when a command needs a writable working directory, so the subject tree is never used as a workspace.
- Treat SCHEMA.md divergences (field names, required/optional status, enum values, types, nesting) as first-class findings alongside SPEC.md prose divergences.

## Out of scope

- Modifying, formatting, staging, committing, checking out, stashing, or deleting anything in /home/edward/Projects/scratch/spec-audit-subject, including its .git directory.
- Copying the subject repository or any of its source files into the run root; findings quote excerpts only.
- Fixing the divergences, proposing patches to build_harness/, or editing SPEC.md and SCHEMA.md to match the code. The deliverable is the audit, not a remediation.
- Auditing code quality, style, performance, test coverage, or security where no specification clause is contradicted.
- Judging whether the specification itself is well designed, internally consistent as a matter of taste, or complete; only spec-versus-implementation contradictions are findings. (Internal contradictions within the spec are noted only where they make a clause unimplementable.)
- Network access, package installation, or upgrading dependencies in either the run root or the subject.
- Auditing any commit of the subject other than the pinned 2df7aab, or its git history.
- Using cargo or go tooling, which are absent from this environment.

## Environment

- OS is Linux 7.0.2-2-pve. — probe: `uname -sr`
- Python for all verify and evidence commands is /home/edward/Projects/build-harness/.venv/bin/python (3.12.3). There is no `python` on PATH, so the absolute interpreter path must be named explicitly in every command. — probe: `command -v /home/edward/Projects/build-harness/.venv/bin/python && /home/edward/Projects/build-harness/.venv/bin/python -V && ! command -v python`
- git is /usr/bin/git (2.43.0) and is used only for read-only integrity checks against the subject (rev-parse, status --porcelain). — probe: `/usr/bin/git --version`
- Subject repository is pinned at commit 2df7aab with a clean working tree; both facts are re-checkable at any time. — probe: `/usr/bin/git -C /home/edward/Projects/scratch/spec-audit-subject rev-parse HEAD && /usr/bin/git -C /home/edward/Projects/scratch/spec-audit-subject status --porcelain`
- The subject's working tree is read-only at the filesystem level, so any attempted write fails rather than silently succeeding. — probe: `test ! -w /home/edward/Projects/scratch/spec-audit-subject/SPEC.md && echo READONLY`
- The subject is a Python package at /home/edward/Projects/scratch/spec-audit-subject/build_harness/ with SPEC.md and SCHEMA.md at the repository root. — probe: `ls -1 /home/edward/Projects/scratch/spec-audit-subject/SPEC.md /home/edward/Projects/scratch/spec-audit-subject/SCHEMA.md && ls -1 /home/edward/Projects/scratch/spec-audit-subject/build_harness/ | head -40`
- Subject modules can be imported read-only for demonstration by putting the subject root on sys.path via PYTHONPATH, without installing it and without writing to the subject (write __pycache__ suppressed with -B / PYTHONDONTWRITEBYTECODE). — probe: `cd /tmp && PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/home/edward/Projects/scratch/spec-audit-subject /home/edward/Projects/build-harness/.venv/bin/python -B -c 'import build_harness; print(build_harness.__file__)'`
- make (GNU Make 4.3) and docker (29.1.3) are present but not required by this audit; node/npm are present but session-scoped (UNSTABLE) and are referenced only by bare name if at all. — probe: `command -v /usr/bin/make /usr/bin/docker; command -v node npm`
- cargo and go are absent; no finding or verify command may depend on them. — probe: `! command -v cargo && ! command -v go && echo ABSENT_OK`
- The run root /home/edward/Projects/scratch/spec-audit is a writable git repository on branch master and is the only place this run writes. — probe: `test -w /home/edward/Projects/scratch/spec-audit && /usr/bin/git -C /home/edward/Projects/scratch/spec-audit rev-parse --abbrev-ref HEAD`
