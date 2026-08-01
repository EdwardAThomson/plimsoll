---
harness:
  generated_by: plimsoll/0.1
  run_id: r_f6dca96683df
  generated_at: 2026-08-01T01:02:55Z
  regenerable: true
---

## Goal

Establish, with evidence, the axes on which plimsoll (at /home/edward/Projects/scratch/comparison-subject-plimsoll, pinned at commit c4616ea) differs from the 23 agents reviewed at /home/edward/Projects/scratch/comparison-subject-reviews, and rule out the axes on which it does not. Every candidate axis is established only by a quoted passage from the relevant review file (path and line) paired with the corresponding plimsoll file and line; where a reviewed agent already does what plimsoll does, the axis is ruled out and the agent that does it is named, so the same ground is not covered twice and nothing is claimed novel that is not. Axes where plimsoll is absent, weaker or unimplemented are recorded as established findings too, including the known gaps documented in plimsoll's own LATER.md, because a comparison that finds only advantages is not a comparison. Every claim about another project is phrased as a claim about what that review recorded at its pinned commit, never as an assertion about current upstream code. Both subject trees are read-only, live outside the run root, and are read in place by absolute path: never modified, never copied into the run root, with all writing done in the run root. Each result is recorded to the run-root ledger as it is established, not batched at the end, and the final deliverable is COMPARISON.md in the run root, organised by axis, with every claim carrying its citation.

## Mode

open — The end state cannot be written down in advance: which axes survive contact with the evidence, which are ruled out by an agent that already does the same thing, and which turn out to be plimsoll gaps are all discovered by reading 23 reviews against the plimsoll tree. Only the shape of the artefact and the evidentiary standard for a claim can be fixed up front, so the goal is frozen and the findings are open.

## Acceptance

- COMPARISON.md exists in the run root and is non-empty. — `test -s /home/edward/Projects/scratch/comparison/COMPARISON.md`
- COMPARISON.md is organised by axis: at least 8 `## ` axis sections, each carrying exactly one `**Verdict:**` line whose value is one of established-difference, ruled-out, plimsoll-gap; with at least 5 established-difference, at least 5 ruled-out, and at least 3 plimsoll-gap. — `/home/edward/Projects/build-harness/.venv/bin/python - <<'PY'
import re,pathlib
t=pathlib.Path('/home/edward/Projects/scratch/comparison/COMPARISON.md').read_text().splitlines()
secs=[];cur=None
for i,l in enumerate(t):
    if l.startswith('## '):
        cur={'title':l[3:].strip(),'lines':[]};secs.append(cur)
    elif cur is not None:
        cur['lines'].append(l)
assert len(secs)>=8,('axis sections',len(secs))
ok={'established-difference','ruled-out','plimsoll-gap'}
verd={}
for s in secs:
    v=[x.split('**Verdict:**',1)[1].strip() for x in s['lines'] if x.startswith('**Verdict:**')]
    assert len(v)==1 and v[0] in ok,(s['title'],v)
    verd.setdefault(v[0],[]).append(s['title'])
assert len(verd.get('established-difference',[]))>=5,verd
assert len(verd.get('ruled-out',[]))>=5,verd
assert len(verd.get('plimsoll-gap',[]))>=3,verd
print({k:len(v) for k,v in verd.items()})
PY`
- Every citation in COMPARISON.md has the form `<absolute-path>:<line>`, points at a real file under one of the two subject trees, and names a line that exists in that file. — `/home/edward/Projects/build-harness/.venv/bin/python - <<'PY'
import re,pathlib
ROOTS=('/home/edward/Projects/scratch/comparison-subject-reviews','/home/edward/Projects/scratch/comparison-subject-plimsoll')
t=pathlib.Path('/home/edward/Projects/scratch/comparison/COMPARISON.md').read_text()
cits=[(m.group(1),int(m.group(2))) for m in re.finditer(r'`(/[^`:\s]+):(\d+)`',t)]
assert len(cits)>=20,('citations',len(cits))
bad=[]
for p,n in cits:
    if not p.startswith(ROOTS): bad.append(('outside subject trees',p)); continue
    f=pathlib.Path(p)
    if not f.is_file(): bad.append(('missing',p)); continue
    if not (1<=n<=len(f.read_text(errors='replace').splitlines())): bad.append(('bad line',p,n))
assert not bad,bad[:10]
print('citations ok',len(cits))
PY`
- Every quoted passage (markdown blockquote line) in COMPARISON.md actually appears in the file it cites, within +/-3 lines of the cited line, after whitespace normalisation. — `/home/edward/Projects/build-harness/.venv/bin/python - <<'PY'
import re,pathlib
md=pathlib.Path('/home/edward/Projects/scratch/comparison/COMPARISON.md').read_text().splitlines()
norm=lambda s:' '.join(s.split())
cit=re.compile(r'`(/[^`:\s]+):(\d+)`')
cache={}
def body(p):
    if p not in cache: cache[p]=pathlib.Path(p).read_text(errors='replace').splitlines()
    return cache[p]
quotes=[i for i,l in enumerate(md) if l.lstrip().startswith('> ') and norm(l.lstrip()[2:])]
assert quotes,'no quoted passages'
bad=[]
for i in quotes:
    q=norm(md[i].lstrip()[2:])
    near=[m for j in range(max(0,i-4),min(len(md),i+5)) for m in cit.finditer(md[j])]
    if not near: bad.append(('no nearby citation',i+1,q[:60])); continue
    hit=False
    for m in near:
        p,n=m.group(1),int(m.group(2))
        try: b=body(p)
        except OSError: continue
        w=norm(' '.join(b[max(0,n-4):n+3]))
        if q and q in w: hit=True; break
    if not hit: bad.append(('quote not found at cited line',i+1,q[:60]))
assert not bad,bad[:10]
print('quotes ok',len(quotes))
PY`
- Every top-level entry of the reviews tree (one per reviewed agent) is accounted for in COMPARISON.md by name, so no reviewed agent is silently skipped. — `/home/edward/Projects/build-harness/.venv/bin/python - <<'PY'
import pathlib
rev=pathlib.Path('/home/edward/Projects/scratch/comparison-subject-reviews')
ents=sorted(p for p in rev.iterdir() if not p.name.startswith('.'))
txt=pathlib.Path('/home/edward/Projects/scratch/comparison/COMPARISON.md').read_text().lower()
missing=[p.name for p in ents if p.stem.lower() not in txt and p.name.lower() not in txt]
print('review entries',len(ents),'missing',missing)
assert not missing,missing
PY`
- Evidence is broad, not drawn from a handful of files: at least 12 distinct review files and at least 8 distinct plimsoll files are cited. — `/home/edward/Projects/build-harness/.venv/bin/python - <<'PY'
import re,pathlib
t=pathlib.Path('/home/edward/Projects/scratch/comparison/COMPARISON.md').read_text()
ps={m.group(1) for m in re.finditer(r'`(/[^`:\s]+):\d+`',t)}
r={p for p in ps if p.startswith('/home/edward/Projects/scratch/comparison-subject-reviews')}
pl={p for p in ps if p.startswith('/home/edward/Projects/scratch/comparison-subject-plimsoll')}
print('review files',len(r),'plimsoll files',len(pl))
assert len(r)>=12,len(r)
assert len(pl)>=8,len(pl)
PY`
- Every axis section that cites a review file pairs it with at least one plimsoll citation, and every ruled-out axis cites the review of the agent that already does the thing. — `/home/edward/Projects/build-harness/.venv/bin/python - <<'PY'
import re,pathlib
REV='/home/edward/Projects/scratch/comparison-subject-reviews'
PL='/home/edward/Projects/scratch/comparison-subject-plimsoll'
t=pathlib.Path('/home/edward/Projects/scratch/comparison/COMPARISON.md').read_text().splitlines()
secs=[];cur=None
for l in t:
    if l.startswith('## '): cur={'title':l[3:].strip(),'lines':[]};secs.append(cur)
    elif cur is not None: cur['lines'].append(l)
bad=[]
for s in secs:
    b='\n'.join(s['lines'])
    v=[x.split('**Verdict:**',1)[1].strip() for x in s['lines'] if x.startswith('**Verdict:**')][0]
    hasr=bool(re.search(r'`'+re.escape(REV)+r'[^`:\s]*:\d+`',b))
    hasp=bool(re.search(r'`'+re.escape(PL)+r'[^`:\s]*:\d+`',b))
    if hasr and not hasp: bad.append(('review cited without plimsoll pair',s['title']))
    if v=='ruled-out' and not hasr: bad.append(('ruled-out without naming the agent review',s['title']))
    if v in ('established-difference','plimsoll-gap') and not hasp: bad.append(('no plimsoll citation',s['title']))
assert not bad,bad
print('pairing ok',len(secs))
PY`
- Every axis section that cites a review file phrases the claim as what that review recorded at its pinned commit, using one of the fixed hedging forms. — `/home/edward/Projects/build-harness/.venv/bin/python - <<'PY'
import re,pathlib
REV='/home/edward/Projects/scratch/comparison-subject-reviews'
HEDGE=('the review records','the review at','as recorded','records at its pinned commit','at the pinned commit','the review reports')
t=pathlib.Path('/home/edward/Projects/scratch/comparison/COMPARISON.md').read_text().splitlines()
secs=[];cur=None
for l in t:
    if l.startswith('## '): cur={'title':l[3:].strip(),'lines':[]};secs.append(cur)
    elif cur is not None: cur['lines'].append(l)
bad=[s['title'] for s in secs if re.search(r'`'+re.escape(REV)+r'[^`:\s]*:\d+`','\n'.join(s['lines'])) and not any(h in '\n'.join(s['lines']).lower() for h in HEDGE)]
assert not bad,bad
print('hedging ok')
PY`
- At least one plimsoll-gap axis cites plimsoll's own LATER.md, and the gaps section is not merely rhetorical. — `grep -qF '/home/edward/Projects/scratch/comparison-subject-plimsoll/LATER.md:' /home/edward/Projects/scratch/comparison/COMPARISON.md`
- FINDINGS.md in the run root is an incremental ledger: one dated entry per axis, timestamps non-decreasing, every axis title in COMPARISON.md present in the ledger, and the ledger's last modification is not later than COMPARISON.md's (results recorded as established, not reconstructed afterwards). — `/home/edward/Projects/build-harness/.venv/bin/python - <<'PY'
import re,pathlib
root=pathlib.Path('/home/edward/Projects/scratch/comparison')
led=(root/'FINDINGS.md').read_text().splitlines()
rows=[l for l in led if re.match(r'^- \d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z \| ',l)]
ts=[l[2:22] for l in rows]
assert ts==sorted(ts),'timestamps not monotonic'
titles=[l[3:].strip() for l in (root/'COMPARISON.md').read_text().splitlines() if l.startswith('## ')]
assert len(rows)>=len(titles),(len(rows),len(titles))
missing=[t for t in titles if t.lower() not in '\n'.join(rows).lower()]
assert not missing,missing
print('ledger ok',len(rows),'entries')
PY`
- The plimsoll tree is untouched and still at the pinned commit c4616ea. — `/usr/bin/git -C /home/edward/Projects/scratch/comparison-subject-plimsoll rev-parse HEAD | grep -q '^c4616ea' && test -z "$(/usr/bin/git -C /home/edward/Projects/scratch/comparison-subject-plimsoll status --porcelain)"`
- MANIFEST.sha256, taken in the run root over every file in both subject trees before any reading, still verifies: no subject file was modified during the run, and the manifest covers every file present. — `sha256sum -c --quiet /home/edward/Projects/scratch/comparison/MANIFEST.sha256 && test "$(wc -l < /home/edward/Projects/scratch/comparison/MANIFEST.sha256)" -eq "$(find /home/edward/Projects/scratch/comparison-subject-reviews /home/edward/Projects/scratch/comparison-subject-plimsoll -type f -not -path '*/.git/*' | wc -l)"`
- No file from either subject tree was copied into the run root: no run-root file's sha256 matches any manifest entry. — `/home/edward/Projects/build-harness/.venv/bin/python - <<'PY'
import hashlib,pathlib
root=pathlib.Path('/home/edward/Projects/scratch/comparison')
hashes={l.split()[0] for l in (root/'MANIFEST.sha256').read_text().splitlines() if l.strip()}
bad=[]
for f in root.rglob('*'):
    if f.is_file() and '.git' not in f.parts and f.name!='MANIFEST.sha256':
        if hashlib.sha256(f.read_bytes()).hexdigest() in hashes: bad.append(str(f))
assert not bad,bad
print('no copies')
PY`
- Run-root writes stay in the run root and the run root holds no directory shadowing a subject tree. — `test -z "$(find /home/edward/Projects/scratch/comparison -maxdepth 2 -name '*comparison-subject*' -print)"`
- Documentation exists: README.md in the run root states the method, the evidentiary standard for an axis, the pinned plimsoll commit, and how to re-run the acceptance checks. — `test -s /home/edward/Projects/scratch/comparison/README.md && grep -qF 'c4616ea' /home/edward/Projects/scratch/comparison/README.md && grep -qiE 'method|evidentiary|standard' /home/edward/Projects/scratch/comparison/README.md`

## Scope

- Read both subject trees in place by absolute path only: /home/edward/Projects/scratch/comparison-subject-reviews (23 agent reviews) and /home/edward/Projects/scratch/comparison-subject-plimsoll (pinned at c4616ea).
- Before any reading, write /home/edward/Projects/scratch/comparison/MANIFEST.sha256 covering every non-.git file in both trees, so immutability is provable at the end.
- Enumerate candidate axes of comparison from the reviews themselves plus plimsoll's own structure (README, LATER.md, source layout), rather than from a fixed a-priori list.
- For each candidate axis, establish it with a quoted passage from the relevant review file (path and line) paired with the corresponding plimsoll file and line, in the citation form `<absolute-path>:<line>` with the quoted text as an adjacent markdown blockquote.
- Rule out any axis where a reviewed agent already does what plimsoll does, naming that agent and citing its review, so the same ground is not covered twice and nothing is claimed as novel that is not.
- Record axes where plimsoll is absent, weaker or unimplemented as established findings with the same evidentiary standard, drawing on plimsoll's own LATER.md for known gaps.
- Phrase every claim about a reviewed agent as a claim about what that review recorded at its pinned commit, never as an assertion about current upstream code.
- Append each result to /home/edward/Projects/scratch/comparison/FINDINGS.md as it is established, one timestamped line per axis, before moving to the next axis.
- Produce /home/edward/Projects/scratch/comparison/COMPARISON.md organised by axis, each section a `## ` heading with exactly one `**Verdict:** established-difference|ruled-out|plimsoll-gap` line and every claim carrying its citation.
- Include a coverage table in COMPARISON.md accounting for every reviewed agent, including those that yielded no axis.
- Write README.md in the run root recording the method, the evidentiary standard, the pinned commit, and how to re-run the acceptance checks.

## Out of scope

- Any write, chmod, checkout, fetch, or git operation that mutates either subject tree.
- Copying, symlinking, or vendoring subject-tree files into the run root; all evidence is quoted with a citation rather than duplicated wholesale.
- Network access: no fetching upstream repositories, issue trackers, or documentation for the 23 agents. The reviews as they stand are the sole record of those projects.
- Claims about the current state of any reviewed agent's upstream code, or about which project is better overall.
- Running, building, installing, or benchmarking plimsoll or any reviewed agent; this is a documentary comparison from source and reviews.
- Changing plimsoll's code, its LATER.md, or proposing patches; gaps are recorded, not fixed.
- Speculative axes stated without a paired review-and-plimsoll citation, however plausible.

## Environment

- OS is Linux 7.0.2-2-pve. — probe: `uname -sr`
- Python for all verify commands is /home/edward/Projects/build-harness/.venv/bin/python (3.12.3); there is no `python` on PATH, so it is always named by absolute path. — probe: `/home/edward/Projects/build-harness/.venv/bin/python -V; command -v python || echo ABSENT`
- git is /usr/bin/git (2.43.0) and the plimsoll subject tree is a git repo pinned at c4616ea. — probe: `/usr/bin/git -C /home/edward/Projects/scratch/comparison-subject-plimsoll rev-parse HEAD`
- Both subject trees exist outside the run root and are read-only inputs. — probe: `test -d /home/edward/Projects/scratch/comparison-subject-reviews && test -d /home/edward/Projects/scratch/comparison-subject-plimsoll && echo ok`
- The run root is /home/edward/Projects/scratch/comparison, a clean git repo on branch master, and is the only writable location. — probe: `/usr/bin/git -C /home/edward/Projects/scratch/comparison status --porcelain -b | head -1`
- coreutils sha256sum, find, grep and wc are present and used by the acceptance checks. — probe: `command -v sha256sum find grep wc`
- cargo and go are ABSENT; node and npm exist but only under session-scoped paths, so no acceptance command depends on any of them. — probe: `command -v cargo || echo ABSENT; command -v go || echo ABSENT`
