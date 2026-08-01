---
harness:
  generated_by: build-harness/0.1
  run_id: r_5568723a3f33
  generated_at: 2026-07-30T19:59:32Z
  regenerable: true
---

## Goal

Investigate where the build-harness implementation at /home/edward/Projects/scratch/spec-audit-subject (pinned commit fef5457) diverges from its own written specification, treating SPEC.md and SCHEMA.md as the specification and build_harness/ as the implementation. For each divergence, establish it with evidence: name the implementation file and line, quote verbatim the specification clause it contradicts, and give a concrete command whose output demonstrates that actual behaviour differs from what the document states. Where a candidate is examined and found compliant, rule it out and record why so the same ground is not covered twice. Record every result with the harness finding command as it is established, not batched at the end. The subject tree is read-only and lives outside the run root: read it in place by absolute path, never modify it, never copy it into the run root, and do all writing in the run root.

## Mode

open — The end state cannot be written down in advance: there is no fixed list of divergences, no known count, and no way to enumerate the specification clauses that are violated until the specification and implementation have been read. Completion is bounded by exhaustion of the specification surface and by evidence quality per finding, not by a checklist of artifacts that can be named now. The operator states this explicitly ('this is an investigation rather than a build'), so the goal above is frozen verbatim in substance and progress is measured by coverage and evidence, not by a closed acceptance set.

## Acceptance

- Subject repository integrity is intact at the end of the run: still at pinned commit fef5457 with a clean working tree, proving nothing in the subject was modified. — `git -C /home/edward/Projects/scratch/spec-audit-subject rev-parse HEAD | grep -q '^fef5457' && git -C /home/edward/Projects/scratch/spec-audit-subject status --porcelain | wc -l | grep -qx '0' && echo SUBJECT_INTACT`
- No copy of the subject repository (or its SPEC.md/SCHEMA.md/build_harness tree) was made into the run root; only the investigator's own writing exists there. — `test ! -e /home/edward/Projects/scratch/spec-audit/build_harness && test ! -e /home/edward/Projects/scratch/spec-audit/spec-audit-subject && ! find /home/edward/Projects/scratch/spec-audit -name SCHEMA.md -not -path '*/.git/*' | grep -q . && echo NO_SUBJECT_COPY`
- At least one divergence finding has been recorded via the harness finding command, and every recorded divergence names a concrete implementation file with a line number. — `/home/edward/Projects/build-harness/.venv/bin/python - <<'PY'
import re,sys,pathlib
root=pathlib.Path('/home/edward/Projects/scratch/spec-audit')
txt="\n".join(p.read_text(errors='replace') for p in root.rglob('*.md') if '.git' not in p.parts)
hits=re.findall(r'build_harness/[\w/\.\-]+\.py[:# ]+\s*(?:line\s*)?L?(\d+)',txt)
print('FILE_LINE_CITATIONS',len(hits))
sys.exit(0 if hits else 1)
PY`
- Every recorded divergence quotes verbatim the specification clause it contradicts, traceable to SPEC.md or SCHEMA.md, and each quoted fragment is actually present in the pinned subject documents. — `/home/edward/Projects/build-harness/.venv/bin/python - <<'PY'
import re,pathlib,sys
sub=pathlib.Path('/home/edward/Projects/scratch/spec-audit-subject')
spec=" ".join((sub/'SPEC.md').read_text(errors='replace').split())+" "+" ".join((sub/'SCHEMA.md').read_text(errors='replace').split())
root=pathlib.Path('/home/edward/Projects/scratch/spec-audit')
quotes=[]
for p in root.rglob('*.md'):
    if '.git' in p.parts: continue
    for m in re.findall(r'^>\s?(.+)$', p.read_text(errors='replace'), re.M):
        q=" ".join(m.split())
        if len(q)>=25: quotes.append((p.name,q))
bad=[(f,q) for f,q in quotes if q not in spec]
print('QUOTES',len(quotes),'UNMATCHED',len(bad))
for f,q in bad[:5]: print('  MISS',f,q[:90])
sys.exit(0 if quotes and not bad else 1)
PY`
- Each recorded divergence carries a demonstration command whose output shows actual behaviour differing from the documented behaviour, and those commands are re-runnable in this environment (no bare `python`, no session-scoped fnm paths). — `/home/edward/Projects/build-harness/.venv/bin/python - <<'PY'
import re,pathlib,sys
root=pathlib.Path('/home/edward/Projects/scratch/spec-audit')
txt="\n".join(p.read_text(errors='replace') for p in root.rglob('*.md') if '.git' not in p.parts)
blocks=re.findall(r'```(?:bash|sh|console)?\n(.*?)```',txt,re.S)
body="\n".join(blocks)
bad_py=[l for l in body.splitlines() if re.search(r'(^|[;&|(\s])python[3]?\s',l) and '/build-harness/.venv/bin/python' not in l]
bad_fnm=[l for l in body.splitlines() if 'fnm_multishells' in l]
print('CMD_BLOCKS',len(blocks),'BARE_PYTHON',len(bad_py),'FNM_PATHS',len(bad_fnm))
for l in (bad_py+bad_fnm)[:5]: print('  BAD',l.strip()[:100])
sys.exit(0 if blocks and not bad_py and not bad_fnm else 1)
PY`
- Ruled-out candidates are recorded separately from divergences, each with the reason it is compliant, so the same ground is not re-covered; the run root contains a record of both categories. — `grep -rniE 'ruled.out|rules out|compliant|no divergence|not a divergence' /home/edward/Projects/scratch/spec-audit --include='*.md' -l | head && grep -rncE 'ruled.out|compliant|no divergence' /home/edward/Projects/scratch/spec-audit --include='*.md' | awk -F: '{s+=$2} END {print "RULEOUT_MENTIONS", s; exit (s>0?0:1)}'`
- Specification coverage is broad rather than opportunistic: every numbered top-level section of SPEC.md and every top-level section of SCHEMA.md is accounted for in the run-root notes as either a source of a divergence or explicitly ruled out. — `/home/edward/Projects/build-harness/.venv/bin/python - <<'PY'
import re,pathlib,sys
sub=pathlib.Path('/home/edward/Projects/scratch/spec-audit-subject')
root=pathlib.Path('/home/edward/Projects/scratch/spec-audit')
notes="\n".join(p.read_text(errors='replace') for p in root.rglob('*.md') if '.git' not in p.parts).lower()
secs=[]
for name in ('SPEC.md','SCHEMA.md'):
    for line in (sub/name).read_text(errors='replace').splitlines():
        m=re.match(r'^#{1,2}\s+(.+?)\s*$',line)
        if m: secs.append((name,m.group(1)))
missing=[]
for name,title in secs:
    key=re.sub(r'[^a-z0-9 ]','',title.lower()).strip()
    words=[w for w in key.split() if len(w)>3]
    hit=key and (key in notes or (words and all(w in notes for w in words)))
    num=re.match(r'^(\d+)\.?',title)
    if num and re.search(r'\b(spec\.md )?\u00a7?\s*'+num.group(1)+r'\b',notes): hit=True
    if not hit: missing.append(f'{name}: {title}')
print('SECTIONS',len(secs),'UNCOVERED',len(missing))
for m in missing[:10]: print('  MISSING',m)
sys.exit(0 if secs and not missing else 1)
PY`
- Every demonstration command recorded in the notes actually executes and its exit status / output is reported alongside it, so no finding rests on a command that was never run. — `grep -rniE 'exit (status|code)|\$\?|actual output|observed:|OUTPUT:' /home/edward/Projects/scratch/spec-audit --include='*.md' -c | awk -F: '{s+=$2} END {print "EXECUTION_EVIDENCE", s; exit (s>0?0:1)}'`
- Findings were recorded incrementally rather than in one batch at the end: the run-root git history (or the harness finding log) shows finding records appearing across multiple distinct points in the run. — `git -C /home/edward/Projects/scratch/spec-audit log --oneline 2>/dev/null | wc -l | awk '{print "RUNROOT_COMMITS", $1}'; ls -la --time-style=+%H:%M /home/edward/Projects/scratch/spec-audit/*.md 2>/dev/null | awk '{print $6, $7}' | sort -u | wc -l | awk '{print "DISTINCT_WRITE_MINUTES", $1; exit ($1>1?0:1)}'`
- No divergence claim rests solely on reading the source: each has a reproduction that exercises the implementation (import, invoke, or run the module) rather than only asserting what the code says. — `grep -rnE '(\.venv/bin/python).*(-c|-m|<<)' /home/edward/Projects/scratch/spec-audit --include='*.md' | wc -l | awk '{print "EXECUTED_REPROS", $1; exit ($1>0?0:1)}'`

## Scope

- Read SPEC.md and SCHEMA.md in /home/edward/Projects/scratch/spec-audit-subject in full, in place by absolute path, and build a section-by-section inventory of normative clauses (MUST/SHALL/always/never/exactly/required, plus stated defaults, formats, orderings, and invariants).
- Read the build_harness/ implementation in the subject in place by absolute path and map each normative clause to the code that is supposed to satisfy it.
- For each clause: classify as divergent or compliant. A divergence requires (a) implementation file plus line number, (b) verbatim quotation of the contradicted specification clause, (c) a concrete command whose output demonstrates the actual behaviour differs.
- Execute the demonstration commands and record their real output and exit status. Reproductions may import or invoke build_harness modules read-only (e.g. via PYTHONPATH pointing at the subject) so long as nothing in the subject tree is written.
- Record ruled-out candidates with the reason they are compliant, in the run root, so covered ground is not revisited.
- Record each result with the harness finding command at the moment it is established, incrementally throughout the run.
- Cover the SCHEMA.md contract specifically: field names, required/optional status, types, enum values, defaults, and any documented emission or validation behaviour, checked against the code that produces and consumes those structures.
- Re-check subject integrity (rev-parse HEAD starts fef5457, status --porcelain empty) at the start, periodically, and at the end of the run.
- Do all writing (notes, evidence files, scratch reproductions, temporary fixtures) inside the run root /home/edward/Projects/scratch/spec-audit.

## Out of scope

- Modifying, writing to, staging, committing, checking out, or otherwise mutating anything under /home/edward/Projects/scratch/spec-audit-subject, including git state.
- Copying, cloning, symlinking, or vendoring the subject repository or any part of it into the run root.
- Fixing the divergences found. This run reports, it does not patch. No proposed patches to the subject, no PRs, no edits to SPEC.md or SCHEMA.md.
- Judging the specification itself: whether a documented rule is a good idea, whether the design is sound, or whether the spec should say something else. Only implementation-versus-document mismatch counts.
- Style, formatting, lint, type-annotation, or test-coverage complaints in build_harness/ that no clause in SPEC.md or SCHEMA.md addresses.
- Bugs in build_harness/ that are genuine defects but that the specification is silent about. Absent a contradicted clause, it is not a divergence.
- Auditing any commit other than the pinned fef5457, including comparing against later history, branches, or upstream remotes.
- Network access, package installation, or modifying the run environment (no pip install, no npm install) to enable a reproduction.
- Auditing the outer build-harness installation at /home/edward/Projects/build-harness; only its .venv python is used as an interpreter.

## Environment

- OS is Linux 7.0.2-2-pve. — probe: `uname -sr`
- Python interpreter for all verify and reproduction commands is /home/edward/Projects/build-harness/.venv/bin/python (Python 3.12.3). — probe: `/home/edward/Projects/build-harness/.venv/bin/python -V`
- There is no `python` on PATH; bare `python` in any command will fail, so the absolute venv interpreter is named explicitly everywhere. — probe: `command -v python || echo ABSENT`
- git is at /usr/bin/git (2.43.0) and is used read-only against the subject for integrity checks. — probe: `/usr/bin/git --version`
- Subject repository is at /home/edward/Projects/scratch/spec-audit-subject, pinned at commit fef5457 with a clean working tree. — probe: `git -C /home/edward/Projects/scratch/spec-audit-subject rev-parse HEAD && git -C /home/edward/Projects/scratch/spec-audit-subject status --porcelain | wc -l`
- The subject working tree is read-only at the filesystem level; write attempts will fail rather than silently succeed. — probe: `test -w /home/edward/Projects/scratch/spec-audit-subject && echo WRITABLE || echo READ_ONLY`
- The specification consists of SPEC.md and SCHEMA.md at the subject root; the implementation is the build_harness/ package there. — probe: `ls /home/edward/Projects/scratch/spec-audit-subject/SPEC.md /home/edward/Projects/scratch/spec-audit-subject/SCHEMA.md && ls -d /home/edward/Projects/scratch/spec-audit-subject/build_harness`
- Run root for all writing is /home/edward/Projects/scratch/spec-audit, a git repository on branch master. — probe: `git -C /home/edward/Projects/scratch/spec-audit rev-parse --show-toplevel && git -C /home/edward/Projects/scratch/spec-audit branch --show-current`
- make (GNU Make 4.3) and docker (29.1.3) are present at /usr/bin/make and /usr/bin/docker if a reproduction needs them. — probe: `/usr/bin/make --version | head -1 && /usr/bin/docker --version`
- cargo and go are ABSENT; no reproduction may depend on them. — probe: `command -v cargo || echo ABSENT; command -v go || echo ABSENT`
- node (v24.15.0) and npm (11.14.1) exist only on a session-scoped fnm path; they are referenced by bare name if at all, and no verify command depends on them. — probe: `command -v node; command -v npm`
