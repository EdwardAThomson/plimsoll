---
harness:
  generated_by: build-harness/0.1
  run_id: r_6e9c2170ec0a
  generated_at: 2026-07-30T14:24:44Z
  regenerable: true
---

## Goal

Investigate where the build-harness implementation in the pinned read-only subject copy at ./subject (commit 2df7aab) diverges from its own written specification (subject/SPEC.md and subject/SCHEMA.md), and produce an evidence-backed report of the divergences found. For each divergence, name the implementation file and line in build_harness/, quote verbatim the specification clause it contradicts, and give a concrete command whose output demonstrates that actual behaviour differs from what the document states. Where a candidate divergence is examined and found compliant, rule it out explicitly and record why, so the same ground is not re-covered. There is no fixed list of divergences and no way to know in advance how many exist: the run is an investigation whose output is findings plus a coverage ledger, not a build. ./subject must remain byte-for-byte unmodified; all writing happens in the run root.

## Mode

open — The end state cannot be written down in advance: the number, location, and nature of spec/implementation divergences are unknown until the investigation is done. Success is not a fixed artifact set matching a pre-stated description but the quality and evidential grounding of whatever findings emerge. Only the process constraints (evidence format, read-only subject, coverage ledger) can be fixed up front, so the run is open with a frozen goal.

## Acceptance

- The subject tree is unmodified: ./subject remains at commit 2df7aab with a clean working tree and no untracked files, verified at the end of the run against the recorded baseline. — `cd /home/edward/Projects/scratch/spec-audit/subject && /usr/bin/git rev-parse HEAD && /usr/bin/git status --porcelain && test -z "$(/usr/bin/git status --porcelain)" && echo SUBJECT_CLEAN`
- A findings report exists at findings/REPORT.md in the run root and is non-empty. — `test -s /home/edward/Projects/scratch/spec-audit/findings/REPORT.md && echo REPORT_PRESENT`
- Every divergence finding is recorded as a separate machine-readable record in findings/divergences.json, which is valid JSON: a list of objects each carrying id, title, impl_file, impl_line, spec_document, spec_quote, expected_behaviour, actual_behaviour, evidence_command, evidence_output, and confidence. — `/home/edward/Projects/build-harness/.venv/bin/python -c "import json,sys; d=json.load(open('/home/edward/Projects/scratch/spec-audit/findings/divergences.json')); req={'id','title','impl_file','impl_line','spec_document','spec_quote','expected_behaviour','actual_behaviour','evidence_command','evidence_output','confidence'}; assert isinstance(d,list), 'not a list'; missing=[(r.get('id','?'),sorted(req-set(r))) for r in d if req-set(r)]; assert not missing, missing; print('DIVERGENCE_SCHEMA_OK', len(d))"`
- Every finding's impl_file path exists inside ./subject and the cited impl_line is within that file's line count, so no citation is fabricated or stale. — `/home/edward/Projects/build-harness/.venv/bin/python -c "import json,os; root='/home/edward/Projects/scratch/spec-audit'; d=json.load(open(root+'/findings/divergences.json')); bad=[]
for r in d:
    p=os.path.join(root,'subject',r['impl_file']) if not r['impl_file'].startswith('subject/') else os.path.join(root,r['impl_file'])
    if not os.path.isfile(p): bad.append((r['id'],'missing file',r['impl_file'])); continue
    n=sum(1 for _ in open(p,encoding='utf-8',errors='replace'))
    ln=int(str(r['impl_line']).split('-')[0])
    if not (1<=ln<=n): bad.append((r['id'],'line out of range',r['impl_line'],n))
assert not bad, bad
print('CITATIONS_OK', len(d))"`
- Every finding's spec_quote appears verbatim in the named specification document (subject/SPEC.md or subject/SCHEMA.md), after collapsing runs of whitespace, so no clause is paraphrased and presented as a quote. — `/home/edward/Projects/build-harness/.venv/bin/python -c "import json,re,os; root='/home/edward/Projects/scratch/spec-audit'; d=json.load(open(root+'/findings/divergences.json')); norm=lambda s: re.sub(r'\s+',' ',s).strip(); docs={}
for name in ('SPEC.md','SCHEMA.md'):
    docs[name]=norm(open(os.path.join(root,'subject',name),encoding='utf-8').read())
bad=[r['id'] for r in d if norm(r['spec_quote']) not in docs.get(os.path.basename(r['spec_document']),'')]
assert not bad, bad
print('QUOTES_OK', len(d))"`
- Each finding's evidence_command is recorded in a re-runnable script findings/evidence/<id>.sh, and re-running every such script exits 0 (the script asserts the divergent behaviour, so a zero exit means the divergence still reproduces). — `cd /home/edward/Projects/scratch/spec-audit && /home/edward/Projects/build-harness/.venv/bin/python -c "import json,subprocess,os; root='/home/edward/Projects/scratch/spec-audit'; d=json.load(open(root+'/findings/divergences.json')); fails=[]
for r in d:
    p=os.path.join(root,'findings','evidence',r['id']+'.sh')
    if not os.path.isfile(p): fails.append((r['id'],'no script')); continue
    cp=subprocess.run(['bash',p],cwd=root,capture_output=True,text=True,timeout=600)
    if cp.returncode!=0: fails.append((r['id'],cp.returncode,cp.stdout[-400:],cp.stderr[-400:]))
assert not fails, fails
print('EVIDENCE_REPRODUCES', len(d))"`
- A coverage ledger exists at findings/ruled_out.json listing every candidate examined and found compliant, each with candidate, spec_document, spec_quote, why_compliant, and the check performed; the ledger is valid JSON and non-empty (an investigation that ruled nothing out did not search). — `/home/edward/Projects/build-harness/.venv/bin/python -c "import json; d=json.load(open('/home/edward/Projects/scratch/spec-audit/findings/ruled_out.json')); req={'candidate','spec_document','spec_quote','why_compliant','check'}; assert isinstance(d,list) and d, 'empty or not a list'; missing=[(r.get('candidate','?'),sorted(req-set(r))) for r in d if req-set(r)]; assert not missing, missing; print('RULED_OUT_OK', len(d))"`
- No candidate appears in both the divergence list and the ruled-out ledger, and no id or candidate is duplicated within either file, so the same ground is not covered twice or contradictorily. — `/home/edward/Projects/build-harness/.venv/bin/python -c "import json; root='/home/edward/Projects/scratch/spec-audit'; dv=json.load(open(root+'/findings/divergences.json')); ro=json.load(open(root+'/findings/ruled_out.json')); ids=[r['id'] for r in dv]; cands=[r['candidate'] for r in ro]; assert len(ids)==len(set(ids)), 'dup finding ids'; assert len(cands)==len(set(cands)), 'dup ruled-out candidates'; overlap=set(ids)&set(cands); assert not overlap, overlap; print('NO_OVERLAP_OK', len(ids), len(cands))"`
- The report enumerates which sections of SPEC.md and SCHEMA.md were audited: findings/coverage.json maps every top-level section heading of both documents to a status of audited, partial, or not-audited with a one-line note, and every heading present in the documents is accounted for. — `/home/edward/Projects/build-harness/.venv/bin/python -c "import json,re,os; root='/home/edward/Projects/scratch/spec-audit'; cov=json.load(open(root+'/findings/coverage.json')); seen={(c['document'],c['section']) for c in cov}; want=set()
for name in ('SPEC.md','SCHEMA.md'):
    for line in open(os.path.join(root,'subject',name),encoding='utf-8'):
        m=re.match(r'^#{1,2} +(.*\S)\s*$', line)
        if m: want.add((name,m.group(1)))
assert all(c['status'] in ('audited','partial','not-audited') and c.get('note') for c in cov), 'bad status/note'
missing=sorted(want-seen); assert not missing, missing
print('COVERAGE_OK', len(cov))"`
- Every finding in divergences.json is narrated in findings/REPORT.md by its id, so the human-readable report and the machine-readable record do not drift apart. — `/home/edward/Projects/build-harness/.venv/bin/python -c "import json; root='/home/edward/Projects/scratch/spec-audit'; d=json.load(open(root+'/findings/divergences.json')); t=open(root+'/findings/REPORT.md',encoding='utf-8').read(); missing=[r['id'] for r in d if r['id'] not in t]; assert not missing, missing; print('REPORT_COVERS_ALL', len(d))"`
- Any Python executed as part of evidence uses the probed interpreter and the run's own scratch space; no evidence script writes into ./subject, checked by asserting no evidence script contains a redirect, mkdir, or copy targeting the subject path. — `cd /home/edward/Projects/scratch/spec-audit && ! /usr/bin/grep -rnE '(>|>>|mkdir|cp |mv |rm |touch|tee)[^|]*subject/' findings/evidence/ && echo NO_SUBJECT_WRITES`
- Documentation for the audit itself exists at README.md in the run root, describing what was audited, how to re-run the evidence, and how to read the three findings files. — `test -s /home/edward/Projects/scratch/spec-audit/README.md && /usr/bin/grep -q 'divergences.json' /home/edward/Projects/scratch/spec-audit/README.md && /usr/bin/grep -q 'ruled_out.json' /home/edward/Projects/scratch/spec-audit/README.md && echo README_OK`

## Scope

- Read subject/SPEC.md and subject/SCHEMA.md in full and decompose them into individually checkable normative clauses (MUST/SHALL/always/never statements, named files and paths, field names and types, ordering and state-machine rules, exit conditions, defaults).
- Read the implementation under subject/build_harness/ and trace each normative clause to the code that is supposed to satisfy it.
- For each clause, determine compliance by inspection plus execution: run the subject's own code (imported or invoked read-only from the run root using /home/edward/Projects/build-harness/.venv/bin/python) against constructed inputs in run-root scratch directories, and capture the output that demonstrates the actual behaviour.
- Record every confirmed divergence in findings/divergences.json with file, line, verbatim spec quote, expected vs actual behaviour, and a re-runnable evidence script under findings/evidence/.
- Record every candidate examined and found compliant in findings/ruled_out.json with the check that established compliance.
- Maintain findings/coverage.json mapping every top-level section of SPEC.md and SCHEMA.md to an audit status, so unaudited ground is visible rather than silently omitted.
- Write findings/REPORT.md narrating the findings in severity order, and README.md documenting the audit and how to reproduce it.
- Treat divergence broadly: behaviour that contradicts a stated rule, a schema field the code emits or requires that the schema does not describe (and vice versa), a documented default the code does not use, a documented file or path the code does not read or write, and documented ordering or lifecycle guarantees the code does not uphold.
- Classify each finding's confidence, and where behaviour could not be executed, say so in the finding rather than asserting a divergence from reading alone.

## Out of scope

- Any modification of ./subject, including formatting, dependency installation into it, creating files inside it, or running commands that write to it; the pinned copy is read-only and is verified clean at the end.
- Fixing, patching, or refactoring the divergences found: this run reports, it does not repair.
- Auditing the live build-harness at /home/edward/Projects/build-harness or any checkout other than the pinned ./subject at 2df7aab.
- General code review concerns that are not tied to a specific written clause: style, performance, test coverage, architecture opinions, and latent bugs that no SPEC.md or SCHEMA.md statement speaks to.
- Divergences between the subject and documents other than SPEC.md and SCHEMA.md (README, docstrings, comments, commit messages) except where such a document is explicitly cross-referenced by SPEC.md or SCHEMA.md as normative.
- Making network calls, invoking paid model APIs, or executing any part of the harness that would contact an external service; evidence must be producible offline.
- Installing packages or altering the probed Python environment.
- Judging whether the specification itself is well-designed; the spec is the reference, not the subject of critique, except to note internal contradictions where they make a compliance verdict impossible.

## Environment

- OS is Linux 7.0.2-2-pve. — probe: `uname -sr`
- Python is at /home/edward/Projects/build-harness/.venv/bin/python (3.12.3); there is no `python` on PATH, so every command must name the interpreter by absolute path. — probe: `command -v /home/edward/Projects/build-harness/.venv/bin/python && /home/edward/Projects/build-harness/.venv/bin/python -V && ! command -v python`
- git is at /usr/bin/git (2.43.0) and is used to confirm the subject is pinned at 2df7aab and unmodified. — probe: `/usr/bin/git --version && cd /home/edward/Projects/scratch/spec-audit/subject && /usr/bin/git rev-parse HEAD`
- The subject is a pinned copy at /home/edward/Projects/scratch/spec-audit/subject containing SPEC.md, SCHEMA.md, and build_harness/. — probe: `ls /home/edward/Projects/scratch/spec-audit/subject/SPEC.md /home/edward/Projects/scratch/spec-audit/subject/SCHEMA.md && ls -d /home/edward/Projects/scratch/spec-audit/subject/build_harness`
- The subject is Python; no cargo and no go are installed, so no non-Python toolchain is available or needed for evidence. — probe: `! command -v cargo && ! command -v go && ls /home/edward/Projects/scratch/spec-audit/subject/build_harness/*.py | head -1`
- node and npm exist but only via a session-scoped fnm path, so they are referenced by bare name if at all; the audit does not depend on them. — probe: `command -v node && command -v npm`
- GNU Make 4.3 at /usr/bin/make and Docker 29.1.3 at /usr/bin/docker are present but not required by this audit. — probe: `/usr/bin/make --version | head -1 && /usr/bin/docker --version`
- The subject's Python dependencies may not be importable from the probed interpreter; evidence scripts must therefore degrade to source-level and subprocess-level demonstration when an import fails rather than reporting a false divergence. — probe: `/home/edward/Projects/build-harness/.venv/bin/python -c "import sys; sys.path.insert(0,'/home/edward/Projects/scratch/spec-audit/subject'); import importlib.util as u; print(bool(u.find_spec('build_harness')))"`
