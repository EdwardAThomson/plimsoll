# plimsoll compared against 23 reviewed agents

This run root holds a documentary comparison between **plimsoll**, read at
`/home/edward/Projects/scratch/comparison-subject-plimsoll` and pinned at commit
**c4616ea** (`c4616ea6c7fad38e7082ef41bbf47cdf1b7f78c5`), and the 23 open-source
agent projects reviewed at `/home/edward/Projects/scratch/comparison-subject-reviews`.

The deliverable is [COMPARISON.md](COMPARISON.md), organised one `## ` section per
axis, each section carrying exactly one `**Verdict:**` line and every claim carrying
its citation.

## Subjects

| Subject | Path | Pinned at |
|---------|------|-----------|
| plimsoll | `/home/edward/Projects/scratch/comparison-subject-plimsoll` | git commit `c4616ea` |
| the reviews | `/home/edward/Projects/scratch/comparison-subject-reviews` | each review's own `## Identity` table records the commit of the agent it reviews |

Both trees live outside the run root, are read in place by absolute path, and are
read-only. Nothing in either tree was written, checked out, fetched or copied. All
writing happened in the run root.

A note on the shape of the reviews tree, because it is easy to get wrong: the tree
has 7 non-dot top-level entries, all structural (`README.md`, `METHODOLOGY.md`,
`RECOMMENDATIONS.md`, `comparisons/`, `data/`, `reviews/`, `scripts/`). The 23
reviewed agents are one file each under `reviews/coding/` (10),
`reviews/frameworks/` (8) and `reviews/general-purpose/` (5). Both layers are
enumerated in [INVENTORY.md](INVENTORY.md).

## Method

1. **Manifest first.** Before any subject file was read, `MANIFEST.sha256` was taken
   in the run root over every non-`.git` file in both trees (301 files, one line
   each). Re-verifying it at the end proves no subject file changed during the run,
   and comparing run-root file hashes against it proves nothing was copied in.
2. **Inventory.** Every top-level entry of the reviews tree and every one of the 23
   agent reviews was enumerated with its pinned commit ([INVENTORY.md](INVENTORY.md)),
   and plimsoll's own structure was mapped from its README, `LATER.md` and source
   layout ([PLIMSOLL-MAP.md](PLIMSOLL-MAP.md)).
3. **Candidate axes.** Axes were enumerated from the reviews and from plimsoll's own
   structure ([AXES.md](AXES.md)), not from a prior list of things plimsoll is good
   at. A quote bank of the passages backing them is in [QUOTES.md](QUOTES.md).
4. **Adjudication.** Each candidate axis was tested against the evidentiary standard
   below and resolved to one of three verdicts.
5. **Incremental ledger.** Each axis was appended to [FINDINGS.md](FINDINGS.md) as it
   was established, with a timestamp, before the deliverable was written. Timestamps
   are non-decreasing and the ledger's last modification is not later than
   COMPARISON.md's, so the results were recorded as they were found rather than
   reconstructed afterwards.
6. **Deliverable last.** COMPARISON.md was written from the ledger, one `## ` section
   per axis, with a preamble rostering every reviewed agent by name and where it
   lands, so no agent is silently skipped.

## Evidentiary standard

An axis is admissible only if it carries all of the following. Anything short of it,
however plausible, was left out.

- **A quoted review passage with a citation.** The passage appears as a `> `
  blockquote and the citation has the form `<absolute-path>:<line>` pointing at a
  real file under one of the two subject trees, at a line that exists. The blockquote
  sits within 4 lines of the citation it is quoted from, and its text must actually
  be found within +/-3 lines of the cited line after whitespace normalisation.
- **Paired with a plimsoll file and line.** Any axis section that cites a review file
  must also cite a plimsoll file and line. A claim about a difference that only cites
  one side is not a comparison.
- **Hedged to what the review recorded.** Every claim about another project is a
  claim about what that review recorded at its pinned commit, phrased with one of the
  fixed forms: "the review records", "the review at", "as recorded", "records at its
  pinned commit", "at the pinned commit", "the review reports". No claim is made about
  the current state of any reviewed agent's upstream code.
- **Breadth.** The evidence is drawn from at least 12 distinct review files and at
  least 8 distinct plimsoll files, so no conclusion rests on a handful of sources.

### The three verdicts

| Verdict | Meaning | Extra requirement |
|---------|---------|-------------------|
| `established-difference` | plimsoll does something the reviews do not record any agent doing, or does it differently | review citation and plimsoll citation |
| `ruled-out` | a reviewed agent already does what plimsoll does, so the ground is not claimed as novel | must name that agent and cite its review |
| `plimsoll-gap` | plimsoll is absent, weaker or unimplemented relative to a reviewed agent, or against its own stated intentions | plimsoll citation; at least one gap cites plimsoll's own `LATER.md` |

Current state of the deliverable: 20 axis sections, 6 `established-difference`,
9 `ruled-out`, 5 `plimsoll-gap`. Ruling axes out is a result in its own right; a
comparison that found only advantages would not be a comparison.

## Run-root artefacts

| File | What it holds |
|------|---------------|
| `COMPARISON.md` | the deliverable, organised by axis |
| `FINDINGS.md` | the incremental ledger, one timestamped row per axis, written as each was established |
| `MANIFEST.sha256` | sha256 of all 301 subject files, taken before any reading |
| `INVENTORY.md` | the reviews tree and all 23 agents with their pinned commits |
| `PLIMSOLL-MAP.md` | plimsoll's structure at `c4616ea`, with citations |
| `AXES.md` | candidate axes before adjudication |
| `QUOTES.md` | the quote bank backing the axes |
| `SPEC.md`, `ASSUMPTIONS.md`, `DEVLOG.md`, `LEDGER-ROWS.md` | goal and acceptance, environment assumptions, working log, ledger row drafts |
| `scripts/` | helpers used to build the quote bank and append ledger rows |

## What this does not claim

- Nothing here asserts what any reviewed agent's upstream code does today. Every such
  claim is scoped to what that review recorded at its pinned commit.
- Nothing was built, installed, run or benchmarked. This is a comparison from source
  and review text only.
- No overall ranking is offered. The axes are individually adjudicated, and "better
  overall" is not one of them.
- plimsoll's gaps are recorded, not fixed. No change was proposed to its code or its
  `LATER.md`.

## Re-running the acceptance checks

Every command below is run as-is from any directory; all paths are absolute. Python
is `/home/edward/Projects/build-harness/.venv/bin/python`, because there is no
`python` on PATH. git is `/usr/bin/git`.

### 1. Integrity: MANIFEST.sha256 still verifies

No subject file was modified during the run, and the manifest covers every file
present in both trees.

```bash
sha256sum -c --quiet /home/edward/Projects/scratch/comparison/MANIFEST.sha256 && test "$(wc -l < /home/edward/Projects/scratch/comparison/MANIFEST.sha256)" -eq "$(find /home/edward/Projects/scratch/comparison-subject-reviews /home/edward/Projects/scratch/comparison-subject-plimsoll -type f -not -path '*/.git/*' | wc -l)"
```

### 2. Integrity: plimsoll is untouched and still at c4616ea

```bash
/usr/bin/git -C /home/edward/Projects/scratch/comparison-subject-plimsoll rev-parse HEAD | grep -q '^c4616ea' && test -z "$(/usr/bin/git -C /home/edward/Projects/scratch/comparison-subject-plimsoll status --porcelain)"
```

### 3. Integrity: no subject file was copied into the run root

No run-root file's sha256 matches any manifest entry.

```bash
/home/edward/Projects/build-harness/.venv/bin/python - <<'PY'
import hashlib,pathlib
root=pathlib.Path('/home/edward/Projects/scratch/comparison')
hashes={l.split()[0] for l in (root/'MANIFEST.sha256').read_text().splitlines() if l.strip()}
bad=[]
for f in root.rglob('*'):
    if f.is_file() and '.git' not in f.parts and f.name!='MANIFEST.sha256':
        if hashlib.sha256(f.read_bytes()).hexdigest() in hashes: bad.append(str(f))
assert not bad,bad
print('no copies')
PY
```

### 4. Integrity: no run-root directory shadows a subject tree

```bash
test -z "$(find /home/edward/Projects/scratch/comparison -maxdepth 2 -name '*comparison-subject*' -print)"
```

### 5. The deliverable exists

```bash
test -s /home/edward/Projects/scratch/comparison/COMPARISON.md
```

### 6. COMPARISON.md is organised by axis

At least 8 `## ` axis sections, each carrying exactly one `**Verdict:**` line whose
value is one of established-difference, ruled-out, plimsoll-gap; with at least 5
established-difference, at least 5 ruled-out, and at least 3 plimsoll-gap.

```bash
/home/edward/Projects/build-harness/.venv/bin/python - <<'PY'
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
PY
```

### 7. Every citation resolves

Each citation has the form `<absolute-path>:<line>`, points at a real file under one
of the two subject trees, and names a line that exists in that file.

```bash
/home/edward/Projects/build-harness/.venv/bin/python - <<'PY'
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
PY
```

### 8. Every quoted passage is really at the line it cites

Each blockquote line appears in the file it cites, within +/-3 lines of the cited
line, after whitespace normalisation.

```bash
/home/edward/Projects/build-harness/.venv/bin/python - <<'PY'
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
PY
```

### 9. Every reviews-tree entry is accounted for by name

```bash
/home/edward/Projects/build-harness/.venv/bin/python - <<'PY'
import pathlib
rev=pathlib.Path('/home/edward/Projects/scratch/comparison-subject-reviews')
ents=sorted(p for p in rev.iterdir() if not p.name.startswith('.'))
txt=pathlib.Path('/home/edward/Projects/scratch/comparison/COMPARISON.md').read_text().lower()
missing=[p.name for p in ents if p.stem.lower() not in txt and p.name.lower() not in txt]
print('review entries',len(ents),'missing',missing)
assert not missing,missing
PY
```

### 10. Evidence is broad

At least 12 distinct review files and at least 8 distinct plimsoll files are cited.

```bash
/home/edward/Projects/build-harness/.venv/bin/python - <<'PY'
import re,pathlib
t=pathlib.Path('/home/edward/Projects/scratch/comparison/COMPARISON.md').read_text()
ps={m.group(1) for m in re.finditer(r'`(/[^`:\s]+):\d+`',t)}
r={p for p in ps if p.startswith('/home/edward/Projects/scratch/comparison-subject-reviews')}
pl={p for p in ps if p.startswith('/home/edward/Projects/scratch/comparison-subject-plimsoll')}
print('review files',len(r),'plimsoll files',len(pl))
assert len(r)>=12,len(r)
assert len(pl)>=8,len(pl)
PY
```

### 11. Every review citation is paired with a plimsoll citation

And every ruled-out axis cites the review of the agent that already does the thing.

```bash
/home/edward/Projects/build-harness/.venv/bin/python - <<'PY'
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
PY
```

### 12. Every review claim is hedged to its pinned commit

```bash
/home/edward/Projects/build-harness/.venv/bin/python - <<'PY'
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
PY
```

### 13. At least one gap axis cites plimsoll's own LATER.md

```bash
grep -qF '/home/edward/Projects/scratch/comparison-subject-plimsoll/LATER.md:' /home/edward/Projects/scratch/comparison/COMPARISON.md
```

### 14. FINDINGS.md is an incremental ledger

One dated entry per axis, timestamps non-decreasing, every axis title in
COMPARISON.md present in the ledger, and the ledger's last modification not later
than COMPARISON.md's.

```bash
/home/edward/Projects/build-harness/.venv/bin/python - <<'PY'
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
PY
```

Note that check 14 also compares mtimes in the harness's stricter form
(`FINDINGS.md` not modified after `COMPARISON.md`). Editing the ledger after the
deliverable will fail it, which is the point: it is what distinguishes a ledger kept
as the work proceeded from one written up afterwards.

### 15. This documentation exists

```bash
test -s /home/edward/Projects/scratch/comparison/README.md && grep -qF 'c4616ea' /home/edward/Projects/scratch/comparison/README.md && grep -qiE 'method|evidentiary|standard' /home/edward/Projects/scratch/comparison/README.md
```
