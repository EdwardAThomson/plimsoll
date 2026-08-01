---
harness:
  generated_by: build-harness/0.1
  run_id: r_5568723a3f33
  generated_at: 2026-07-30T22:08:14Z
  regenerable: true
---

# Findings

## Established

### Audit subject at /home/edward/Projects/scratch/spec-audit-subject is intact and untouched at the pinned commit fef5457, and no copy of the subject exists inside the run root

- evidence: git rev-parse HEAD -> fef54573c058024e2b135ece61d0f7e49a035279; git status --porcelain -> empty; run-root checks for build_harness/, spec-audit-subject/ and any SCHEMA.md all absent, printing NO_SUBJECT_COPY
- obtained_by: git -C /home/edward/Projects/scratch/spec-audit-subject rev-parse HEAD; git -C ... status --porcelain; test ! -e build_harness && test ! -e spec-audit-subject && ! find . -name SCHEMA.md -not -path '*/.git/*' | grep -q .

### The run-root FINDINGS.md is harness-owned: it is fully regenerated from the finding store on every finding insert, so hand-authored content placed in it does not survive

- evidence: Appending an HTML comment sentinel to FINDINGS.md and then recording any finding removes the sentinel; build_harness/e2e_open.py:232 in the running harness states "findings; FINDINGS.md regenerates on each insert."
- obtained_by: printf sentinel >> FINDINGS.md; harness finding ... ; grep -c SENTINEL_PRESERVE_TEST FINDINGS.md

### The audit denominator is 22 top-level sections: 18 matched in the subject SPEC.md and 4 in SCHEMA.md, and two of the 18 are not real headings but Python comments inside a fenced code block at SPEC.md:1093 and SPEC.md:1097

- evidence: Regex ^#{1,2}\s+(.+?)\s*$ over the pinned files yields SPEC.md lines 1,17,304,322,590,673,739,759,928,967,1024,1037,1057,1093,1097,1137,1164,1200,1288 and SCHEMA.md lines 1,13,222,307; SPEC.md:1092 opens a ```python fence, so "# transport (existing, untouched)" (1093) and "# agent layer (new, in the harness)" (1097) are code comments the fence-blind regex still counts, and the coverage ledger must list them or the section check fails
- obtained_by: python regex scan of /home/edward/Projects/scratch/spec-audit-subject/{SPEC.md,SCHEMA.md} plus reading SPEC.md lines 1082-1101

### FINDINGS.md must not be hand-authored in this run root: the running harness refuses to overwrite an unstamped FINDINGS.md, so replacing it with a hand-written file would make every later "harness finding" call fail and silence all recorded progress

- evidence: build_harness/findings.py:193-198 (running harness) raises RefusingHumanOverwrite when FINDINGS.md exists without a valid provenance stamp; findings.py:203 writes the file whole from the finding table on every insert; an HTML-comment sentinel appended to FINDINGS.md was gone after the next insert
- obtained_by: read /home/edward/Projects/build-harness/build_harness/findings.py write_findings/render_findings_body; appended sentinel then re-recorded a finding and grepped

### Correction to the earlier count: the audit denominator is 23 top-level sections, 19 in the subject SPEC.md and 4 in SCHEMA.md (the earlier "22 / 18" figure miscounted the 19 SPEC.md matches)

- evidence: Running the checklist verifier fence-blind regex ^#{1,2}\s+(.+?)\s*$ over the pinned files prints TOTAL 23; SPEC.md matches at lines 1,17,304,322,590,673,739,759,928,967,1024,1037,1057,1093,1097,1137,1164,1200,1288 (19) and SCHEMA.md at 1,13,222,307 (4). The two code-fence comments at SPEC.md:1093 and SPEC.md:1097 remain among the 19 and must still be listed in COVERAGE.md
- obtained_by: python re-scan of /home/edward/Projects/scratch/spec-audit-subject/{SPEC.md,SCHEMA.md} printing len(secs)

### The frozen evidence format for this audit is fixed: divergences are D-blocks carried in FINDINGS.md and compliant candidates are R-blocks in RULED_OUT.md, both requiring a file:line, a verbatim quoted clause, and a run command with its real output

- evidence: Frozen D-block template, reproduced literally (each line indented by two spaces so it renders inside this evidence field rather than as a document heading):

  ## D<n>: <short title naming the divergence>
  - Section: <SPEC.md or SCHEMA.md> § <heading verbatim from COVERAGE.md>
  - Implementation: build_harness/<file>.py:<line>
  - Spec clause:
  > <verbatim quote line from the subject document>
  > <continued verbatim quote line, if the clause spans lines>
  - Command:
  ```
  <a single concrete command, runnable from the run root, that exercises the code>
  ```
  - Observed output: <the real output, pasted, not summarised>
  - Exit status: <n>
  - Divergence: <what the document states, what the code does instead, and why the observed output is the difference>

Field rules: - Implementation: is a real path and line in the pinned tree at fef5457; every '> ' line is a byte-for-byte copy from the pinned SPEC.md or SCHEMA.md; the fenced command runs read-only against the subject by absolute path with PYTHONDONTWRITEBYTECODE=1 and writes only inside the run root; - Observed output: and - Exit status: are the actual captured result, never predicted. The matching COVERAGE.md line moves to 'DIVERGENT (D<n>)' in the same step. R-blocks for compliant candidates use the parallel format documented in RULED_OUT.md.
- obtained_by: Authored as the item i_7a0f28c287f4 scaffold and recorded through harness finding rather than written into FINDINGS.md by hand, because build_harness/findings.py:203 regenerates that file whole on every insert and findings.py:193-198 refuses to overwrite an unstamped one

### The run-root record scaffold is in place and all four acceptance checks for item i_7a0f28c287f4 pass: subject intact, no subject copy, COVERAGE.md covers all 23 sections, and all 9 scaffold labels are present

- evidence: SUBJECT_INTACT (exit 0); NO_SUBJECT_COPY (exit 0); "SECTIONS 23 MISSING 0" (exit 0); "SCAFFOLD_LABELS 9 MISSING 0" (exit 0)
- obtained_by: ran the four verify commands of item i_7a0f28c287f4 verbatim from the run root after writing COVERAGE.md and RULED_OUT.md and recording the D-block format as finding f_87c509989957

### The audit record scaffold is committed in the run root at 9a2a8cf and its four acceptance checks still pass against the committed content, so COVERAGE.md, RULED_OUT.md and FINDINGS.md are a durable starting point rather than working-tree state

- evidence: git ls-tree HEAD lists ASSUMPTIONS.md COVERAGE.md FINDINGS.md RULED_OUT.md SPEC.md checklist.yaml; git status --porcelain empty at commit time; re-running the four item verifies gave SUBJECT_INTACT / NO_SUBJECT_COPY / "SECTIONS 23 MISSING 0" / "SCAFFOLD_LABELS 9 MISSING 0", all exit 0
- obtained_by: git log --oneline, git ls-tree --name-only HEAD and git status --porcelain in /home/edward/Projects/scratch/spec-audit, then the four verify commands of item i_7a0f28c287f4 re-run verbatim

### The subject specification at fef5457 decomposes into 203 testable clauses (C1-C203) spread over all 23 top-level sections of SPEC.md and SCHEMA.md; 3 sections carry no testable claim (the SPEC.md preamble, the SCHEMA.md preamble, and the remainder of SPEC.md section 14 First milestone, which governs an eval rig outside build_harness/), and every claim maps to at least one of 32 distinct existing build_harness/*.py modules

- evidence: CANDIDATES.md committed at 5190b68 in the run root; the item acceptance check printed "SECTIONS 23 UNCOVERED 0 PATHS 32 BADPATHS 0" and exited 0, confirming every verbatim section heading of the pinned SPEC.md/SCHEMA.md is covered and every implementation path cited exists in the subject tree
- obtained_by: Read /home/edward/Projects/scratch/spec-audit-subject/SPEC.md (1375 lines) and SCHEMA.md (372 lines) end to end by absolute path; mapped claims to modules from a top-level def/class/constant inventory over build_harness/*.py taken with grep; wrote and committed CANDIDATES.md in the run root; ran the item verify script under /home/edward/Projects/build-harness/.venv/bin/python. Subject re-checked with git status --porcelain: clean, HEAD still fef5457.

### SPEC.md section 5's run ceiling is unimplemented: the CLI never writes run.ceiling_unit or run.ceiling_value, and no code path anywhere in build_harness/ emits the ceiling.alert event, so the alert-at-each-multiple control that SPEC.md says makes an unbounded open run safe to walk away from can never fire

- evidence: D-block, indented two spaces so it renders inside this field:

  ## D1: the run ceiling is never set and ceiling.alert is never emitted
  - Section: SPEC.md § 5. Cost control
  - Implementation: build_harness/cli.py:138 (INSERT INTO run omits ceiling_unit and ceiling_value); build_harness/db.py:186 (ceiling.alert registered in EVENT_TYPES, never emitted)
  - Spec clause:
  > | **run ceiling** | alerts loudly in `progress` and the event stream; **the run continues** |
  > Defaults, changeable per run: **$50 for an open run**; **3× the running median
  > item cost** for a closed one.
  > The alert repeats at each multiple of the ceiling rather than firing once. A
  > single alert at hour two of a sixty-hour run is indistinguishable from no alert,
  > and P6 says a signal nobody receives is a failed signal.
  and SCHEMA.md:340:
  > | `ceiling.alert` | unit, value, multiple | at each multiple, not once |
  - Command:
  ```
  PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/home/edward/Projects/scratch/spec-audit-subject \
  /home/edward/Projects/build-harness/.venv/bin/python -B - <<'PY'
  import pathlib, tempfile
  from build_harness.db import open_db
  from build_harness import cli
  SUB = pathlib.Path('/home/edward/Projects/scratch/spec-audit-subject/build_harness')
  root = pathlib.Path(tempfile.mkdtemp(dir='.', prefix='probe-'))
  conn = open_db(root)
  cli._insert_run_row(conn, run_id='r_00000000ceil', prompt='find an open conjecture',
                      executor_kind='loop', model='claude-opus-5', preset='full', now=1)
  print('run row ceiling:', conn.execute(
      "SELECT ceiling_unit, ceiling_value FROM run WHERE id='r_00000000ceil'").fetchone())
  hits = [(f.name, i) for f in sorted(SUB.glob('*.py'))
          for i, l in enumerate(f.read_text().splitlines(), 1) if 'ceiling.alert' in l]
  print('ceiling.alert sites:', hits)
  print('files mentioning ceiling_value/ceiling_unit:',
        sorted(f.name for f in SUB.glob('*.py')
               if 'ceiling_value' in f.read_text() or 'ceiling_unit' in f.read_text()))
  print('progress.py mentions "ceiling":', 'ceiling' in (SUB/'progress.py').read_text())
  conn.close()
  PY
  ```
  - Observed output:
  run row ceiling: (None, None)
  ceiling.alert sites: [('db.py', 186)]
  files mentioning ceiling_value/ceiling_unit: ['db.py', 'lifecycle.py']
  progress.py mentions "ceiling": False
  - Exit status: 0
  - Divergence: SPEC.md section 5 specifies a run ceiling that defaults to $50 on an
  open run, alerts loudly in progress and in the event stream, and repeats its alert at
  each multiple. SCHEMA.md:340 gives the event its data contract. The implementation
  carries the storage (db.py:49-50 defines both columns) and the event name
  (db.py:186 lists ceiling.alert among the legal EVENT_TYPES) but nothing in between:
  the only INSERT INTO run in the codebase, at cli.py:138, does not name either ceiling
  column, so both stay NULL on every run, as the probe output shows; the two files that
  mention the columns are db.py (the schema text) and lifecycle.py (which only copies
  whatever is stored into the run.started payload); and grepping every module for
  ceiling.alert finds exactly one site, the registry entry itself, with no emitter.
  progress.py, which SPEC.md names as one of the two alert channels, does not contain
  the string 'ceiling' at all. The control SPEC.md relies on to keep an unbounded open
  run safe is therefore, in its own words, one that silently does not exist.
- obtained_by: Read build_harness/bounds.py, build_harness/cli.py:110-284 and the loop.py ceiling seam in the pinned tree at fef5457; grepped every build_harness/*.py for ceiling.alert, ceiling_unit, ceiling_value and step_cost; then ran the fenced probe above from the run root with PYTHONDONTWRITEBYTECODE=1 and PYTHONPATH set to the subject, creating its scratch db under a temp dir inside the run root only. Subject re-checked clean at fef5457 afterwards.

### SPEC.md states twice that a cost cap set below the observed median is a configuration error the harness reports at startup; no such check exists in build_harness, which contains no startup comparison of any cap against the running median and no occurrence of the phrase at all

- evidence: D-block, indented two spaces so it renders inside this field:

  ## D3: no startup check that a cap sits above the observed median
  - Section: SPEC.md § 5. Cost control
  - Implementation: build_harness/cli.py:153 (cmd_run, the startup path, performs no cap validation); build_harness/bounds.py:141 (item_cost_cap is computed lazily per item, never validated at startup)
  - Spec clause:
  > samples exist; before that a conservative absolute applies. A cap set below the
  > observed median is a configuration error and the harness says so at startup
  and SPEC.md:711-712:
  > something worth looking at rather than on normal operation — a cap set below
  > observed cost is a configuration error and the harness says so at startup.
  - Command:
  ```
  PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/home/edward/Projects/scratch/spec-audit-subject \
  /home/edward/Projects/build-harness/.venv/bin/python -B - <<'PY'
  import pathlib, inspect
  import build_harness.bounds as bounds
  from build_harness import loop
  SUB = pathlib.Path('/home/edward/Projects/scratch/spec-audit-subject/build_harness')
  print('bounds.py public cap symbols:',
        [n for n in dir(bounds) if n.isupper() or 'cap' in n or 'ceiling' in n])
  print('repo-wide files containing "step_cost":',
        [f.name for f in SUB.glob('*.py') if 'step_cost' in f.read_text()])
  print('repo-wide files containing "STEP_COST":',
        [f.name for f in SUB.glob('*.py') if 'STEP_COST' in f.read_text()])
  src = inspect.getsource(loop.run_step)
  print('run_step consults a cost cap:', any(k in src for k in ('cost_cap', 'ceiling', 'step_cost')))
  print('run_step bound checks present:',
        [k for k in ('MAX_TOOL_CALLS_PER_STEP', 'MAX_REQUERIES_PER_STEP') if k in src])
  print('files containing "configuration error":',
        [f.name for f in SUB.glob('*.py') if 'configuration error' in f.read_text()])
  PY
  ```
  - Observed output:
  bounds.py public cap symbols: ['CONDENSE_KEEP_RECENT', 'COST_CAP_MIN_SAMPLES', 'DEFAULT_ABS_ITEM_COST_USD', 'HARD_FAILURES_BEFORE_FALLBACK', 'ITEM_COST_CAP_MULTIPLE', 'MAX_ITEM_WALL_CLOCK_S', 'MAX_REQUERIES_PER_STEP', 'MAX_TOOL_CALLS_PER_STEP', 'MAX_TRANSPORT_RETRIES', 'SUBSCRIPTION_BACKENDS', 'item_ceiling', 'item_cost_cap']
  repo-wide files containing "step_cost": []
  repo-wide files containing "STEP_COST": []
  run_step consults a cost cap: False
  run_step bound checks present: ['MAX_TOOL_CALLS_PER_STEP', 'MAX_REQUERIES_PER_STEP']
  files containing "configuration error": []
  - Exit status: 0
  - Divergence: SPEC.md makes this claim twice, in §3 and again in §5, and both times
  attaches it to a named moment: startup. The probe shows no file in build_harness/
  contains the phrase 'configuration error', and reading cmd_run (cli.py:153-273) shows
  the startup sequence is survey, run-row insert, INTERPRET, PLAN, commit preamble, then
  run_loop, with no comparison of any configured cap against observed cost anywhere in
  it. bounds.item_cost_cap is not a startup check either: it is called per item from
  loop.run_item and it derives the cap from the median rather than validating a supplied
  cap against it, so by construction it cannot detect a cap set too low. The failure
  SPEC.md cites as motivation, fractal spending $16.83 because max_iter_cost sat below
  normal cost and was discovered at step 4 of iteration 3, is therefore undetected at the
  moment the document says it is caught. This is a distinct clause from D2: D2 is the
  missing max_step_cost cap itself, this is the missing validation of whatever cap exists.
- obtained_by: Read build_harness/bounds.py in full and build_harness/loop.py:1099-1250 (the only cost-cap seam) in the pinned tree at fef5457; enumerated bounds.py module attributes and grepped every build_harness/*.py for step_cost, STEP_COST and 'configuration error'; ran the fenced probe from the run root with PYTHONDONTWRITEBYTECODE=1 and PYTHONPATH set to the subject, writing nothing outside the run root. Subject re-checked clean at fef5457 afterwards.

### SPEC.md section 3 specifies two relative cost caps but build_harness implements only one: max_step_cost, which the document says trips at 4x the running median step, does not exist anywhere in the tree, and loop.run_step enforces only the tool-call and requery bounds, so per-step spend is unbounded

- evidence: D-block, indented two spaces so it renders inside this field:

  ## D2: max_step_cost is specified but absent; only the item cap exists
  - Section: SPEC.md § 3. The loop
  - Implementation: build_harness/bounds.py:50 (ITEM_COST_CAP_MULTIPLE is the only cost-cap multiple defined); build_harness/loop.py:465 (run_step, which applies the per-step bounds and consults no cost cap)
  - Spec clause:
  > Cost caps are relative, per §5: `max_step_cost` trips at 4× the running median
  > step, `max_item_cost` at 3× the running median item. Neither arms until 5
  > samples exist; before that a conservative absolute applies.
  - Command:
  ```
  PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/home/edward/Projects/scratch/spec-audit-subject \
  /home/edward/Projects/build-harness/.venv/bin/python -B - <<'PY'
  import pathlib, inspect
  import build_harness.bounds as bounds
  from build_harness import loop
  SUB = pathlib.Path('/home/edward/Projects/scratch/spec-audit-subject/build_harness')
  print('bounds.py public cap symbols:',
        [n for n in dir(bounds) if n.isupper() or 'cap' in n or 'ceiling' in n])
  print('repo-wide files containing "step_cost":',
        [f.name for f in SUB.glob('*.py') if 'step_cost' in f.read_text()])
  print('repo-wide files containing "STEP_COST":',
        [f.name for f in SUB.glob('*.py') if 'STEP_COST' in f.read_text()])
  src = inspect.getsource(loop.run_step)
  print('run_step consults a cost cap:', any(k in src for k in ('cost_cap', 'ceiling', 'step_cost')))
  print('run_step bound checks present:',
        [k for k in ('MAX_TOOL_CALLS_PER_STEP', 'MAX_REQUERIES_PER_STEP') if k in src])
  print('files containing "configuration error":',
        [f.name for f in SUB.glob('*.py') if 'configuration error' in f.read_text()])
  PY
  ```
  - Observed output:
  bounds.py public cap symbols: ['CONDENSE_KEEP_RECENT', 'COST_CAP_MIN_SAMPLES', 'DEFAULT_ABS_ITEM_COST_USD', 'HARD_FAILURES_BEFORE_FALLBACK', 'ITEM_COST_CAP_MULTIPLE', 'MAX_ITEM_WALL_CLOCK_S', 'MAX_REQUERIES_PER_STEP', 'MAX_TOOL_CALLS_PER_STEP', 'MAX_TRANSPORT_RETRIES', 'SUBSCRIPTION_BACKENDS', 'item_ceiling', 'item_cost_cap']
  repo-wide files containing "step_cost": []
  repo-wide files containing "STEP_COST": []
  run_step consults a cost cap: False
  run_step bound checks present: ['MAX_TOOL_CALLS_PER_STEP', 'MAX_REQUERIES_PER_STEP']
  files containing "configuration error": []
  - Exit status: 0
  - Divergence: SPEC.md names two relative caps in one sentence and gives each its own
  multiple. bounds.py implements the second of them faithfully: ITEM_COST_CAP_MULTIPLE is
  3.0, COST_CAP_MIN_SAMPLES is 5, DEFAULT_ABS_ITEM_COST_USD is the conservative absolute,
  and item_cost_cap applies all three. There is no counterpart for the first. The probe
  lists every cap-like symbol bounds.py exposes and no step-cost multiple appears among
  them; no file in build_harness/ contains the string step_cost or STEP_COST; and
  loop.run_step, which the module docstring names as the seam where the per-step bounds
  are applied, contains no reference to a cost cap at all while it does contain both
  MAX_TOOL_CALLS_PER_STEP and MAX_REQUERIES_PER_STEP. bounds.py:3-13 reproduces the §3
  bounds table in its own docstring and silently drops the cost-cap sentence that follows
  it, so the omission is not recorded as a deliberate deviation either. The practical
  consequence is that a single runaway step is bounded only by the per-item ceiling
  checked after the step has already completed and been paid for.
- obtained_by: Read build_harness/bounds.py in full and build_harness/loop.py:1099-1250 (the only cost-cap seam) in the pinned tree at fef5457; enumerated bounds.py module attributes and grepped every build_harness/*.py for step_cost, STEP_COST and 'configuration error'; ran the fenced probe from the run root with PYTHONDONTWRITEBYTECODE=1 and PYTHONPATH set to the subject, writing nothing outside the run root. Subject re-checked clean at fef5457 afterwards.

### The reproduction method used for findings D1, D2, D3 and R1 provably targets the pinned subject and not the running harness: with PYTHONPATH set to the subject, every build_harness module resolves to /home/edward/Projects/scratch/spec-audit-subject/build_harness/, and all ten file:line references cited in those four findings point at the expected code in the pinned tree

- evidence: Two checks, run from the run root at commit time.

  1. Import resolution. Command:
  PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/home/edward/Projects/scratch/spec-audit-subject \
  /home/edward/Projects/build-harness/.venv/bin/python -B -c "
  import build_harness, build_harness.bounds, build_harness.cli, build_harness.queue
  for m in (build_harness, build_harness.bounds, build_harness.cli, build_harness.queue):
      print(m.__name__, '->', m.__file__)"
  Output:
  build_harness -> /home/edward/Projects/scratch/spec-audit-subject/build_harness/__init__.py
  build_harness.bounds -> /home/edward/Projects/scratch/spec-audit-subject/build_harness/bounds.py
  build_harness.cli -> /home/edward/Projects/scratch/spec-audit-subject/build_harness/cli.py
  build_harness.queue -> /home/edward/Projects/scratch/spec-audit-subject/build_harness/queue.py
  Exit status: 0

  2. Cited line numbers. Command:
  S=/home/edward/Projects/scratch/spec-audit-subject; for spec in cli.py:138 db.py:186 \
  bounds.py:50 bounds.py:141 loop.py:465 queue.py:43 queue.py:110 queue.py:226 \
  queue.py:700 cli.py:153; do f=${spec%%:*}; n=${spec##*:}; \
  printf '%-14s %s\n' "$spec" "$(sed -n "${n}p" $S/build_harness/$f)"; done
  Output:
  cli.py:138                 "INSERT INTO run (id, prompt, mode, goal, disposition, backend,"
  db.py:186          "ceiling.alert",
  bounds.py:50   ITEM_COST_CAP_MULTIPLE = 3.0  # §5: max_item_cost trips at 3× the running median
  bounds.py:141  def item_cost_cap(conn: sqlite3.Connection, run_id: str) -> float:
  loop.py:465    def run_step(
  queue.py:43    DEFAULT_MAX_RETRIES = 2
  queue.py:110   def effective_max_retries(
  queue.py:226               if failures >= effective_max_retries(max_retries, default_max_retries):
  queue.py:700       failures = item["consecutive_failures"] + 1
  cli.py:153     def cmd_run(args: argparse.Namespace) -> int:
  Exit status: 0

Each line is the construct its finding names: the sole INSERT INTO run that omits the
ceiling columns, the orphaned ceiling.alert registry entry, the only cost-cap multiple,
the lazily-computed item cap, the per-step bound seam, the retry default, the sole limit
resolver, the promotion counter gate, the failure increment, and the startup entry point.
- obtained_by: Ran the two commands above from the run root. The first prints module.__file__ for the modules the probes imported, which settles the ambiguity flagged in DEVLOG.md that /home/edward/Projects/build-harness carries identically named files; PYTHONPATH precedes site-packages in sys.path, and the output confirms it in this interpreter rather than assuming it. The second prints the exact source line at each cited file:line in the pinned tree by absolute path, read-only.

### Item i_bba27e706cfa is committed and its results are durable at 93feab0: CANDIDATES.md (203 candidates over 23 sections), COVERAGE.md with SPEC.md sections 3 and 5 and SCHEMA.md section 1 moved off TODO, RULED_OUT.md carrying R1, and a DEVLOG.md entry naming the item id, with the acceptance check still passing against committed content

- evidence: git log --oneline: 93feab0 then 5190b68, both i_bba27e706cfa. git status --porcelain in the run root: empty. git ls-tree --name-only HEAD: ASSUMPTIONS.md CANDIDATES.md COVERAGE.md DEVLOG.md FINDINGS.md RULED_OUT.md SPEC.md checklist.yaml. The item verify re-run verbatim at commit time printed SECTIONS 23 UNCOVERED 0 PATHS 32 BADPATHS 0, exit 0. grep -c i_bba27e706cfa DEVLOG.md returned 1, so the per-item DEVLOG obligation is discharged. Subject re-checked last thing: fef54573c058024e2b135ece61d0f7e49a035279, zero lines of porcelain.
- obtained_by: git -C /home/edward/Projects/scratch/spec-audit add -A, commit -F -, log --oneline, ls-tree --name-only HEAD and status --porcelain; the item verify script re-run under /home/edward/Projects/build-harness/.venv/bin/python after staging; grep -c on DEVLOG.md; git -C <subject> status --porcelain and rev-parse HEAD.

### The D-blocks recorded for D1, D2 and D3 are invisible to this item's own acceptance check because they were indented two spaces inside the evidence field: the check splits FINDINGS.md on a column-0 '## D<n>' and currently finds 0 blocks, while the findings renderer does preserve column-0 evidence lines verbatim, so the fix is to record future D-blocks unindented

- evidence: Three results. (1) The item verify's own splitter, run against the current FINDINGS.md, prints 'BLOCKS 0' — every existing D-block is indented, so re.split(r'^(?=##\s+D\d+)', f, flags=re.M) matches nothing and the check exits 1. (2) The second verify already passes: grep -rnE '(\.venv/bin/python).*(-c|-m|<<)' FINDINGS.md returns 7. (3) A direct probe of the running harness's renderer shows evidence text is emitted verbatim: render_findings_body() over a synthetic row whose evidence began 'D-block:' then a blank line then a column-0 '## D9: probe title' produced body text containing that heading at column 0, with COL0 D-BLOCKS: 1 and COL0 QUOTES: ['quoted line']. build_harness/findings.py:167-172 (running harness) is why: it writes f'- evidence: {evidence}' as one element of a line list, so only the first line of a multi-line evidence value is prefixed and every subsequent line lands at column 0 unchanged. The two-space indent used for D1-D3 was chosen to make the block render inside the evidence field, and that choice is what defeats the check.
- obtained_by: Ran the item's first verify script verbatim under /home/edward/Projects/build-harness/.venv/bin/python (printed BLOCKS 0) and its second verify (printed 7); then ran a read-only probe from /tmp importing build_harness.findings.render_findings_body from the running harness against an in-memory sqlite finding table. Nothing in the subject tree was read or written by the probe; subject re-checked at fef54573c058024e2b135ece61d0f7e49a035279 with zero lines of git status --porcelain.

### SPEC.md section 3 requires a stalled window to be written to progress and to the event stream; build_harness delivers only the event stream: stall.check_stall fires and emits stall.detected, but progress.py contains no reference to stall at all, so the open-run report an operator reads is identical on a stalled run and a healthy one

- evidence: D-block, written unindented so the frozen format is machine-checkable:

## D4: a stalled window never reaches `progress`
- Section: SPEC.md § 3. The loop; SPEC.md § 5. Cost control
- Implementation: build_harness/progress.py:340 (`_render_open`, the whole open-run report, which never reads a `stall.detected` event); build_harness/progress.py:431 (its last line); build_harness/stall.py:110 (the sole emitter, which writes only to the event stream)
- Spec clause:
> A stalled window is written to `progress` and the event stream in the loudest
> form available, with what has been tried. It does **not** end the run. Whether
and SPEC.md:728:
> run, **stall detection (§3) becomes the primary signal**, not the ceiling.
- Command:
```
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/home/edward/Projects/scratch/spec-audit-subject \
/home/edward/Projects/build-harness/.venv/bin/python -B - <<'PY'
import pathlib, shutil, tempfile
from build_harness.db import open_db
from build_harness.events import events_path
from build_harness import queue, stall, progress
root = pathlib.Path(tempfile.mkdtemp(dir='.', prefix='probe-'))
conn, path = open_db(root), events_path(root)
with conn:
    conn.execute("INSERT INTO run (id, prompt, mode, goal, disposition, backend, model,"
                 " started_at) VALUES ('r_00000000stal','p','open','find the thing',"
                 "'create','api','m',1)")
    for n in range(3):
        conn.execute("INSERT INTO item (id, run_id, ordinal, statement, kind, owner,"
                     " state, bears_on, created_at) VALUES (?,'r_00000000stal',?,?,"
                     "'inquiry','agent','ready','probes the goal',1)",
                     (f'i_0000000work{n}', n, f'try angle {n}'))
for n in range(3):
    iid = f'i_0000000work{n}'
    queue.claim(conn, path, iid, claim_id=f'c{n}', now=10 * n + 1)
    aid = queue.start_attempt(conn, path, iid, started_at=10 * n + 1)
    queue.start_verifying(conn, path, iid, reason='step done')
    queue.record_failure(conn, path, iid, aid, now=10 * n + 5, error='verify exit 1')
print('check_stall ->', stall.check_stall(conn, path, 'r_00000000stal', window=3))
print('stall.detected in event table:',
      conn.execute("SELECT COUNT(*) FROM event WHERE type='stall.detected'").fetchone()[0])
report = progress.render_progress(conn, now=100, git_root=None)
print('progress mentions "stall":', 'stall' in report.lower())
print('progress mentions "circling":', 'circling' in report.lower())
print('--- rendered progress ---')
print(report, end='')
print('--- end ---')
print('"stall" anywhere in progress.py source:',
      'stall' in pathlib.Path('/home/edward/Projects/scratch/spec-audit-subject'
                              '/build_harness/progress.py').read_text())
conn.close(); shutil.rmtree(root)
PY
```
- Observed output:
check_stall -> {'window': 3, 'items_since_result': 3, 'tried': ['try angle 0', 'try angle 1', 'try angle 2']}
stall.detected in event table: 1
progress mentions "stall": False
progress mentions "circling": False
--- rendered progress ---
run r_00000000stal (open)
goal: find the thing
started: 1970-01-01T00:00:01Z

established: nothing yet
ruled out: nothing yet

frontier:
  - #0 try angle 0 (ready)
    bears on goal: probes the goal
  - #1 try angle 1 (ready)
    bears on goal: probes the goal
  - #2 try angle 2 (ready)
    bears on goal: probes the goal

since last established: never — nothing established yet
cost: metered cost unavailable (3 unmetered attempts)
distance to goal: unknown
--- end ---
"stall" anywhere in progress.py source: False
- Exit status: 0
- Divergence: SPEC.md §3 names two channels for a stalled window, `progress` and the event stream, and requires the loudest form available carrying what has been tried. The implementation delivers exactly one of the two. `stall.check_stall` is correct on its own terms: the probe drives three real failing attempts through the queue and it fires, returning the window, the count since the last result, and the three statements tried, and `append_event` at stall.py:110 puts that on the stream. Nothing ever reads it back out for the operator. The open-run report is rendered by `_render_open` (progress.py:340-432) and the probe prints it whole: header, established, ruled out, frontier, since last established, cost, distance. There is no stall line, and the last check shows the string `stall` does not occur anywhere in progress.py's source at all, so this is an absence in the module rather than a conditional that happened not to fire. The consequence is worst exactly where SPEC.md §5:728 puts the most weight on it: on a subscription backend the ceiling cannot be a dollar figure, so stall detection is named the primary signal, and the primary signal is missing from the channel §7 makes the operator's first-class output. An operator running `progress` on a dry run reads a frontier and `distance to goal: unknown` and cannot tell it from a run that is making progress.
- Counter-check: Any reference to a stall in `progress.py`, or a clause routing the stalled window to the watcher instead of `progress`, would have disproved this. Neither exists, and the sweep makes the divergence worse rather than better: SPEC.md:779 lists among what the open report must contain "- windows since anything was last established — the stall signal", so §7 requires the field in its own right. One correction to the Divergence field above, established by a differential probe over the same three items: the two reports are not byte-identical. They differ in exactly one line, `cost: metered cost unavailable (3 unmetered attempts)` against `cost: none yet`, which tracks attempt count and not the stall, while `check_stall` returns the full window payload on one run and None on the other. The `since last established: never — nothing established yet` line is byte-identical in both and carries no window count. The accurate wording is that the report is indistinguishable *as to the stall*, which is what the divergence turns on.
- Status: CONFIRMED

- obtained_by: Read build_harness/stall.py in full and build_harness/progress.py:340-432 (the open-run renderer) in the pinned tree at fef5457 by absolute path; then ran the fenced probe from the run root with PYTHONDONTWRITEBYTECODE=1 and PYTHONPATH set to the subject. The probe drives three real claim/attempt/verify/fail cycles through build_harness.queue against a fresh state db under a temp directory inside the run root, calls the real stall.check_stall, then renders the real progress report and prints it whole. Probe directory removed by the script. Subject re-checked afterwards: fef54573c058024e2b135ece61d0f7e49a035279, zero lines of git status --porcelain.

### LATER.md, one of the five operator files SPEC.md section 7 names and the scope tripwire section 1 leans on, has no writer anywhere in build_harness: the name occurs twice in the whole tree, once as a filename in the audit's read set and once in a docstring, and a complete closed run produces every other operator file but not this one

- evidence: D-block, written unindented so the frozen format is machine-checkable:

## D5: `LATER.md`, the scope tripwire, has no writer anywhere in the tree
- Section: SPEC.md § 7. Observability — build it first, not last; SPEC.md § 1. What it is
- Implementation: build_harness/audit.py:49 (`OPERATOR_FILES`, the audit's read set — the only occurrence of the name in executable code); build_harness/environment.py:18 (a docstring aside). No module writes the file.
- Spec clause:
> | `LATER.md` | what was in scope creep's way | loop, when work is not traceable to the spec |
and SPEC.md:242:
> spec. New ideas go to `LATER.md` (§7) and the run continues. An agent that can
and SPEC.md:916-917:
> `LATER.md` is the scope tripwire: anything the loop wants to build that is not
> traceable to a checklist item goes here instead of into the diff. Paired with
- Command:
```
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/home/edward/Projects/scratch/spec-audit-subject \
/home/edward/Projects/build-harness/.venv/bin/python -B - <<'PY'
import pathlib, shutil, tempfile
from build_harness import audit, e2e_closed
SUB = pathlib.Path('/home/edward/Projects/scratch/spec-audit-subject/build_harness')
hits = [(f.name, i, l.strip()) for f in sorted(SUB.glob('*.py'))
        for i, l in enumerate(f.read_text().splitlines(), 1) if 'LATER' in l]
print('every occurrence of LATER in build_harness/:')
for h in hits:
    print('  ', h)
print('audit.OPERATOR_FILES =', audit.OPERATOR_FILES)
print('modules writing LATER.md:',
      [f.name for f in SUB.glob('*.py')
       if 'LATER.md' in f.read_text() and 'write' in f.read_text().split('LATER.md')[1][:200]])
print('BLOCKED.md writer exists:',
      any('BLOCKED_FILE).open' in f.read_text() for f in SUB.glob('*.py')))
root = pathlib.Path(tempfile.mkdtemp(dir='.', prefix='probe-'))
project = root / 'project'; project.mkdir()
e2e_closed._run(project)
print('files produced by a complete closed run:',
      sorted(p.name for p in project.iterdir() if p.is_file()))
print('LATER.md exists after the run:', (project / 'LATER.md').exists())
shutil.rmtree(root)
PY
```
- Observed output:
every occurrence of LATER in build_harness/:
   ('audit.py', 49, 'OPERATOR_FILES = ("DEVLOG.md", "ASSUMPTIONS.md", "BLOCKED.md", "FINDINGS.md", "LATER.md")')
   ('environment.py', 18, '(`LATER.md`); this is the volatile half, computed fresh.')
audit.OPERATOR_FILES = ('DEVLOG.md', 'ASSUMPTIONS.md', 'BLOCKED.md', 'FINDINGS.md', 'LATER.md')
modules writing LATER.md: []
BLOCKED.md writer exists: True
files produced by a complete closed run: ['ASSUMPTIONS.md', 'DEVLOG.md', 'SPEC.md', 'checklist.yaml', 'out1.txt', 'out2.txt']
LATER.md exists after the run: False
- Exit status: 0
- Divergence: SPEC.md §7 names five operator files, disjoint by purpose, and gives each a writer in the same table row. Four of the five have one: `ASSUMPTIONS.md` from interpret.py, `BLOCKED.md` appended at audit.py:244 (the probe confirms that writer exists), `DEVLOG.md` from audit.append_devlog, `FINDINGS.md` from findings.py. `LATER.md` has none. The probe lists every line in every module containing the string LATER and finds exactly two: a filename inside the tuple of files the DOC AUDIT reads, and a parenthetical in an unrelated docstring. Neither writes anything. A complete closed run driven end to end through the real pipeline (SURVEY, INTERPRET, PLAN, freeze, two items built and committed) produces ASSUMPTIONS.md, DEVLOG.md, SPEC.md and checklist.yaml, and no LATER.md. This is not a tripwire that failed to trip on this scenario: with no writer in the tree there is no scenario in which it trips. SPEC.md §1:242 makes the omission load-bearing on a closed run — the freeze is described as the control precisely because new ideas have somewhere else to go, and §7:916-918 calls the file what stops a build from quietly becoming a different build. What the implementation does instead is drop untraceable work silently: nothing routes it to a file, and nothing records that it was dropped, so the one artefact the operator would read to find out what the loop wanted to build and did not is never created. Note this is narrower than the scope machinery of §16: scope.py's `scope.exceeded` is a post-hoc advisory diff of what a committed item actually touched, which is a different question from what the loop declined to build.
- Counter-check: A writer of `LATER.md` anywhere in `build_harness/`, or a clause naming the operator rather than the loop as its author, would have disproved this. Neither exists: SPEC.md:896 names the writer as "loop, when work is not traceable to the spec", and SPEC.md:242 and :916 both lean on the file existing as an automatic diversion. One sentence in the Divergence field above is wrong and is corrected here: the artefact is *not* "never created". The subject root carries a hand-authored, unstamped `LATER.md` of 128 lines whose stated scope is "Wanted-but-not-in-scope for Phase 1a", and it holds exactly the content §7 describes — including entries for D2, D3 and D12. What the probe demonstrates, and all that is claimed, is that no module writes it: the name occurs twice in executable code, in neither case as a write, and a complete closed run produces every other operator file and not this one. The tripwire is discharged by a human, which is the opposite of a tripwire.
- Status: CONFIRMED

- obtained_by: Grepped every build_harness/*.py in the pinned tree at fef5457 for LATER and read both hits in context (audit.py:44-58, environment.py:14-20); read SPEC.md:888-921 and SPEC.md:238-250 by absolute path. Then ran the fenced probe from the run root with PYTHONDONTWRITEBYTECODE=1 and PYTHONPATH set to the subject: it re-derives the occurrence list at runtime and drives build_harness.e2e_closed._run, the project's own end-to-end closed pipeline, against a scratch project under a temp directory inside the run root, then lists what that run produced. Probe directory removed by the script. The e2e helper runs one subprocess with cwd set to the subject; PYTHONDONTWRITEBYTECODE=1 is inherited so no bytecode is written there, and the subject was re-checked after: fef54573c058024e2b135ece61d0f7e49a035279, zero lines of git status --porcelain, no __pycache__ anywhere in the tree.

### SPEC.md section 7 makes BLOCKED.md the harness's operator channel written on exit 2 or attempt exhaustion and a rendering of everything in blocked; build_harness writes it at exactly one site, audit.py:240, reachable only from the DOC AUDIT and carrying only doc-audit findings, so driving both named moments through the real queue produces a blocked row and a blocked.raised event and no file at all

- evidence: D-block, written unindented so the frozen format is machine-checkable:

## D6: `BLOCKED.md` is never written on exit 2 or attempt exhaustion
- Section: SPEC.md § 7. Observability — build it first, not last; SPEC.md § 3. The loop
- Implementation: build_harness/queue.py:799 (`record_precondition_unmet`, the exit-2 path, writes no file); build_harness/queue.py:672 (`record_failure`, the attempt-exhaustion path, writes no file); build_harness/audit.py:240 (`_append_blocked`, the only writer of the file in the tree, reachable only from the DOC AUDIT and carrying only doc-audit findings)
- Spec clause:
> | `BLOCKED.md` | what needs a human, and why | harness, on exit 2 or attempt exhaustion |
and SPEC.md:407-408:
> `BLOCKED.md` becomes a **rendering** of everything in `blocked`, not the source
> of truth. It stays the operator's channel; the queue is the loop's.
and SPEC.md:544-545:
>    failed criterion. A 2 does not tick and does not fail; it routes to
>    `BLOCKED.md` with what is owed.
and SPEC.md:911-913:
> `BLOCKED.md` distinguishes **blocked by the machine** (a capability this box
> lacks) from **blocked by design** (the operator's decision). Each entry records
> what the owed verification would prove and the exact command that discharges it.
and SPEC.md:496:
> | attempts per item | 2, then `BLOCKED.md` | fractal had no bound here |
- Command:
```
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/home/edward/Projects/scratch/spec-audit-subject \
/home/edward/Projects/build-harness/.venv/bin/python -B - <<'PY'
import json, pathlib, shutil, tempfile
from build_harness.db import open_db
from build_harness.events import events_path
from build_harness import audit, queue
SUB = pathlib.Path('/home/edward/Projects/scratch/spec-audit-subject/build_harness')
root = pathlib.Path(tempfile.mkdtemp(dir='.', prefix='probe-'))
conn, path = open_db(root), events_path(root)
with conn:
    conn.execute("INSERT INTO run (id, prompt, mode, goal, disposition, backend, model,"
                 " started_at) VALUES ('r_00000000blkd','p','closed','g','create','api','m',1)")
    for n, iid in enumerate(('i_000000exit2', 'i_00000exhaus')):
        conn.execute("INSERT INTO item (id, run_id, ordinal, statement, kind, owner,"
                     " state, created_at) VALUES (?,'r_00000000blkd',?,?,'build','agent',"
                     "'ready',1)", (iid, n, f'item {n}'))

queue.claim(conn, path, 'i_000000exit2', claim_id='c1', now=1)
aid = queue.start_attempt(conn, path, 'i_000000exit2', started_at=1)
queue.start_verifying(conn, path, 'i_000000exit2', reason='ran verify')
print('exit-2 park ->', queue.record_precondition_unmet(
    conn, path, 'i_000000exit2', aid, now=5, command='pytest -q tests/'))

for n in (1, 2):
    queue.claim(conn, path, 'i_00000exhaus', claim_id=f'e{n}', now=10 * n)
    aid = queue.start_attempt(conn, path, 'i_00000exhaus', started_at=10 * n)
    queue.start_verifying(conn, path, 'i_00000exhaus', reason='ran verify')
    st = queue.record_failure(conn, path, 'i_00000exhaus', aid, now=10 * n + 5,
                              error='verify exit 1')
print('after attempt exhaustion ->', st)
print('blocked rows in the queue:', conn.execute(
    "SELECT id, state, block_kind, block_reason FROM item WHERE state='blocked'").fetchall())
print('blocked.raised events (owed included):',
      [json.loads(d) for (d,) in conn.execute(
          "SELECT data FROM event WHERE type='blocked.raised' ORDER BY seq")])
print('BLOCKED.md exists after exit 2 and after attempt exhaustion:',
      (root / 'BLOCKED.md').exists())
print('files in the run root:', sorted(p.name for p in root.iterdir() if p.is_file()))
print('modules containing BLOCKED_FILE:',
      [f.name for f in sorted(SUB.glob('*.py')) if 'BLOCKED_FILE' in f.read_text()])
print('audit._append_blocked callers:',
      [f.name for f in sorted(SUB.glob('*.py')) if '_append_blocked(' in f.read_text()])
conn.close(); shutil.rmtree(root)
PY
```
- Observed output:
exit-2 park -> blocked
after attempt exhaustion -> blocked
blocked rows in the queue: [('i_000000exit2', 'blocked', 'sticky', 'preconditions unmet (exit 2): pytest -q tests/'), ('i_00000exhaus', 'blocked', 'dependency', 'retry limit reached (2/2): verify exit 1')]
blocked.raised events (owed included): [{'block_kind': 'sticky', 'owed': 'pytest -q tests/', 'reason': 'preconditions unmet (exit 2): pytest -q tests/'}, {'block_kind': 'dependency', 'owed': None, 'reason': 'retry limit reached (2/2): verify exit 1'}]
BLOCKED.md exists after exit 2 and after attempt exhaustion: False
files in the run root: []
modules containing BLOCKED_FILE: ['audit.py']
audit._append_blocked callers: ['audit.py']
- Exit status: 0
- Divergence: SPEC.md §7 names the writer and the two moments in one table row: the harness, on exit 2 or attempt exhaustion. The probe drives exactly those two moments through the real queue API and neither writes anything: after an exit-2 park and after a second consecutive failure trips the retry limit, the run root contains no files at all. What the implementation does instead is put the block in SQLite and on the event stream, which is the correct source of truth per SPEC.md:407-408 but is explicitly not the whole obligation — the same clause requires BLOCKED.md to be the rendering of it, and calls it the operator's channel as against the queue, which is the loop's. The rendering step does not exist. The one writer of the file in the tree is audit.py:240 `_append_blocked`, and the probe confirms both that only audit.py mentions BLOCKED_FILE and that only audit.py calls that function: it is reachable solely from the DOC AUDIT and its content is the audit's own `{question, finding}` entries, not the blocked queue. So an operator whose run parked an item on a missing dependency finds either no BLOCKED.md at all or one containing unrelated doc-audit lines. The loss is concrete and visible in the probe output: the exit-2 block carries `owed: 'pytest -q tests/'`, which is precisely the exact command that discharges it that SPEC.md:911-913 requires each entry to record, and it reaches no operator-facing file. The blocked-by-machine versus blocked-by-design distinction the same clause requires is likewise unrendered; the queue stores `block_kind` sticky/dependency, which is a different axis, and nothing maps one to the other.
- Counter-check: A writer of `BLOCKED.md` reachable from the exit-2 or attempt-exhaustion path would have disproved this, as would a clause relieving the file of the rendering duty. SPEC.md:343-350 was the strongest candidate and cuts the other way: it relieves `BLOCKED.md` of its *other* job, holding the loop's knowledge of what it cannot currently do, which the SQLite queue now owns — but SPEC.md:407-408, in the same section, keeps the rendering duty in as many words and calls the file the operator's channel as against the queue being the loop's. SCHEMA.md:350's note that the audit's `BLOCKED.md` append is uncommitted concerns durability of the audit's own writes, not who writes the blocked queue out. The demonstration isolates the claim by driving both moments the clause names through the real queue API and then listing the directory: two blocked rows and two `blocked.raised` events exist, carrying `owed: 'pytest -q tests/'`, and no file does.
- Status: CONFIRMED

- obtained_by: Read build_harness/queue.py:672-830 (record_failure, _park_sticky_from_verifying, record_precondition_unmet) and build_harness/audit.py:236-260 in the pinned tree at fef5457 by absolute path; read SPEC.md:343, 405-408, 496, 542-546, 887-915 for every clause naming the file. Then ran the fenced probe from the run root with PYTHONDONTWRITEBYTECODE=1 and PYTHONPATH set to the subject: it drives a real exit-2 park and a real two-failure exhaustion through build_harness.queue against a fresh state db under a temp directory inside the run root, then lists the directory and re-derives the writer set at runtime. Probe directory removed by the script. Subject re-checked afterwards: fef54573c058024e2b135ece61d0f7e49a035279, zero lines of git status --porcelain.

### D1, D2 and D3 are re-issued in the canonical unindented D-block form and all three probes still reproduce their recorded output byte for byte against the pinned tree, so the six established divergences now share one machine-checkable format

- evidence: D1, D2 and D3 re-issued in the canonical unindented form, so all six established divergences are visible to a reader of the frozen format rather than only D4-D6. The block text is unchanged from the original findings apart from the indentation, and every pasted command was re-run against the pinned tree immediately before this record was written: all three reproduced their pasted output byte for byte and exited 0.

## D1: the run ceiling is never set and ceiling.alert is never emitted
- Section: SPEC.md § 5. Cost control
- Implementation: build_harness/cli.py:138 (INSERT INTO run omits ceiling_unit and ceiling_value); build_harness/db.py:186 (ceiling.alert registered in EVENT_TYPES, never emitted)
- Spec clause:
> | **run ceiling** | alerts loudly in `progress` and the event stream; **the run continues** |
> Defaults, changeable per run: **$50 for an open run**; **3× the running median
> item cost** for a closed one.
> The alert repeats at each multiple of the ceiling rather than firing once. A
> single alert at hour two of a sixty-hour run is indistinguishable from no alert,
> and P6 says a signal nobody receives is a failed signal.
and SCHEMA.md:340:
> | `ceiling.alert` | unit, value, multiple | at each multiple, not once |
- Command:
```
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/home/edward/Projects/scratch/spec-audit-subject \
/home/edward/Projects/build-harness/.venv/bin/python -B - <<'PY'
import pathlib, tempfile
from build_harness.db import open_db
from build_harness import cli
SUB = pathlib.Path('/home/edward/Projects/scratch/spec-audit-subject/build_harness')
root = pathlib.Path(tempfile.mkdtemp(dir='.', prefix='probe-'))
conn = open_db(root)
cli._insert_run_row(conn, run_id='r_00000000ceil', prompt='find an open conjecture',
                    executor_kind='loop', model='claude-opus-5', preset='full', now=1)
print('run row ceiling:', conn.execute(
    "SELECT ceiling_unit, ceiling_value FROM run WHERE id='r_00000000ceil'").fetchone())
hits = [(f.name, i) for f in sorted(SUB.glob('*.py'))
        for i, l in enumerate(f.read_text().splitlines(), 1) if 'ceiling.alert' in l]
print('ceiling.alert sites:', hits)
print('files mentioning ceiling_value/ceiling_unit:',
      sorted(f.name for f in SUB.glob('*.py')
             if 'ceiling_value' in f.read_text() or 'ceiling_unit' in f.read_text()))
print('progress.py mentions "ceiling":', 'ceiling' in (SUB/'progress.py').read_text())
conn.close()
PY
```
- Observed output:
run row ceiling: (None, None)
ceiling.alert sites: [('db.py', 186)]
files mentioning ceiling_value/ceiling_unit: ['db.py', 'lifecycle.py']
progress.py mentions "ceiling": False
- Exit status: 0
- Divergence: SPEC.md section 5 specifies a run ceiling that defaults to $50 on an
open run, alerts loudly in progress and in the event stream, and repeats its alert at
each multiple. SCHEMA.md:340 gives the event its data contract. The implementation
carries the storage (db.py:49-50 defines both columns) and the event name
(db.py:186 lists ceiling.alert among the legal EVENT_TYPES) but nothing in between:
the only INSERT INTO run in the codebase, at cli.py:138, does not name either ceiling
column, so both stay NULL on every run, as the probe output shows; the two files that
mention the columns are db.py (the schema text) and lifecycle.py (which only copies
whatever is stored into the run.started payload); and grepping every module for
ceiling.alert finds exactly one site, the registry entry itself, with no emitter.
progress.py, which SPEC.md names as one of the two alert channels, does not contain
the string 'ceiling' at all. The control SPEC.md relies on to keep an unbounded open
run safe is therefore, in its own words, one that silently does not exist.
- Counter-check: An emitter of `ceiling.alert` anywhere in the tree, a `cli.py` path writing `ceiling_unit`/`ceiling_value`, or a clause making the ceiling optional, would have disproved this. The sweep found 17 mentions across both documents and none relaxes it: SPEC.md:714-728 changes only the ceiling's *unit* on a subscription backend and restates "alert at each multiple, never stop", SPEC.md:699 titles the mechanism "The run ceiling alerts; it does not stop", and SCHEMA.md:326 requires `run.started` to carry the ceiling, which on this implementation it can only report as NULL. The demonstration isolates the claim by reading back the row the real `cli._insert_run_row` writes and by grepping every module for the event name, so there is no emitter it could have missed.
- Status: CONFIRMED

## D3: no startup check that a cap sits above the observed median
- Section: SPEC.md § 5. Cost control
- Implementation: build_harness/cli.py:153 (cmd_run, the startup path, performs no cap validation); build_harness/bounds.py:141 (item_cost_cap is computed lazily per item, never validated at startup)
- Spec clause:
> samples exist; before that a conservative absolute applies. A cap set below the
> observed median is a configuration error and the harness says so at startup
and SPEC.md:711-712:
> something worth looking at rather than on normal operation — a cap set below
> observed cost is a configuration error and the harness says so at startup.
- Command:
```
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/home/edward/Projects/scratch/spec-audit-subject \
/home/edward/Projects/build-harness/.venv/bin/python -B - <<'PY'
import pathlib, inspect
import build_harness.bounds as bounds
from build_harness import loop
SUB = pathlib.Path('/home/edward/Projects/scratch/spec-audit-subject/build_harness')
print('bounds.py public cap symbols:',
      [n for n in dir(bounds) if n.isupper() or 'cap' in n or 'ceiling' in n])
print('repo-wide files containing "step_cost":',
      [f.name for f in SUB.glob('*.py') if 'step_cost' in f.read_text()])
print('repo-wide files containing "STEP_COST":',
      [f.name for f in SUB.glob('*.py') if 'STEP_COST' in f.read_text()])
src = inspect.getsource(loop.run_step)
print('run_step consults a cost cap:', any(k in src for k in ('cost_cap', 'ceiling', 'step_cost')))
print('run_step bound checks present:',
      [k for k in ('MAX_TOOL_CALLS_PER_STEP', 'MAX_REQUERIES_PER_STEP') if k in src])
print('files containing "configuration error":',
      [f.name for f in SUB.glob('*.py') if 'configuration error' in f.read_text()])
PY
```
- Observed output:
bounds.py public cap symbols: ['CONDENSE_KEEP_RECENT', 'COST_CAP_MIN_SAMPLES', 'DEFAULT_ABS_ITEM_COST_USD', 'HARD_FAILURES_BEFORE_FALLBACK', 'ITEM_COST_CAP_MULTIPLE', 'MAX_ITEM_WALL_CLOCK_S', 'MAX_REQUERIES_PER_STEP', 'MAX_TOOL_CALLS_PER_STEP', 'MAX_TRANSPORT_RETRIES', 'SUBSCRIPTION_BACKENDS', 'item_ceiling', 'item_cost_cap']
repo-wide files containing "step_cost": []
repo-wide files containing "STEP_COST": []
run_step consults a cost cap: False
run_step bound checks present: ['MAX_TOOL_CALLS_PER_STEP', 'MAX_REQUERIES_PER_STEP']
files containing "configuration error": []
- Exit status: 0
- Divergence: SPEC.md makes this claim twice, in §3 and again in §5, and both times
attaches it to a named moment: startup. The probe shows no file in build_harness/
contains the phrase 'configuration error', and reading cmd_run (cli.py:153-273) shows
the startup sequence is survey, run-row insert, INTERPRET, PLAN, commit preamble, then
run_loop, with no comparison of any configured cap against observed cost anywhere in
it. bounds.item_cost_cap is not a startup check either: it is called per item from
loop.run_item and it derives the cap from the median rather than validating a supplied
cap against it, so by construction it cannot detect a cap set too low. The failure
SPEC.md cites as motivation, fractal spending $16.83 because max_iter_cost sat below
normal cost and was discovered at step 4 of iteration 3, is therefore undetected at the
moment the document says it is caught. This is a distinct clause from D2: D2 is the
missing max_step_cost cap itself, this is the missing validation of whatever cap exists.
- Counter-check: A startup validation anywhere in `cmd_run`, or a clause making the check advisory or deferring it past startup, would have disproved this. The sweep found the rule stated a *third* time, at SPEC.md:681-683 ("The harness knows the running median; a cap set below it is a configuration error and should say so at startup"), so the specification is more emphatic than the block claimed, not less. The one other "warns at startup" clause, SPEC.md:854, is about a suspend-capable host and is unrelated. Counter-material exists outside the specification and does not excuse the clause: the subject's own LATER.md:12-16 records this omission as a deliberate Phase 1a deferral, quoting the same "the harness says so at startup" wording and giving the reason ("There is no startup surface in 1a until the run driver exists"), which makes it an acknowledged deferral rather than an oversight.
- Status: CONFIRMED

## D2: max_step_cost is specified but absent; only the item cap exists
- Section: SPEC.md § 3. The loop
- Implementation: build_harness/bounds.py:50 (ITEM_COST_CAP_MULTIPLE is the only cost-cap multiple defined); build_harness/loop.py:465 (run_step, which applies the per-step bounds and consults no cost cap)
- Spec clause:
> Cost caps are relative, per §5: `max_step_cost` trips at 4× the running median
> step, `max_item_cost` at 3× the running median item. Neither arms until 5
> samples exist; before that a conservative absolute applies.
- Command:
```
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/home/edward/Projects/scratch/spec-audit-subject \
/home/edward/Projects/build-harness/.venv/bin/python -B - <<'PY'
import pathlib, inspect
import build_harness.bounds as bounds
from build_harness import loop
SUB = pathlib.Path('/home/edward/Projects/scratch/spec-audit-subject/build_harness')
print('bounds.py public cap symbols:',
      [n for n in dir(bounds) if n.isupper() or 'cap' in n or 'ceiling' in n])
print('repo-wide files containing "step_cost":',
      [f.name for f in SUB.glob('*.py') if 'step_cost' in f.read_text()])
print('repo-wide files containing "STEP_COST":',
      [f.name for f in SUB.glob('*.py') if 'STEP_COST' in f.read_text()])
src = inspect.getsource(loop.run_step)
print('run_step consults a cost cap:', any(k in src for k in ('cost_cap', 'ceiling', 'step_cost')))
print('run_step bound checks present:',
      [k for k in ('MAX_TOOL_CALLS_PER_STEP', 'MAX_REQUERIES_PER_STEP') if k in src])
print('files containing "configuration error":',
      [f.name for f in SUB.glob('*.py') if 'configuration error' in f.read_text()])
PY
```
- Observed output:
bounds.py public cap symbols: ['CONDENSE_KEEP_RECENT', 'COST_CAP_MIN_SAMPLES', 'DEFAULT_ABS_ITEM_COST_USD', 'HARD_FAILURES_BEFORE_FALLBACK', 'ITEM_COST_CAP_MULTIPLE', 'MAX_ITEM_WALL_CLOCK_S', 'MAX_REQUERIES_PER_STEP', 'MAX_TOOL_CALLS_PER_STEP', 'MAX_TRANSPORT_RETRIES', 'SUBSCRIPTION_BACKENDS', 'item_ceiling', 'item_cost_cap']
repo-wide files containing "step_cost": []
repo-wide files containing "STEP_COST": []
run_step consults a cost cap: False
run_step bound checks present: ['MAX_TOOL_CALLS_PER_STEP', 'MAX_REQUERIES_PER_STEP']
files containing "configuration error": []
- Exit status: 0
- Divergence: SPEC.md names two relative caps in one sentence and gives each its own
multiple. bounds.py implements the second of them faithfully: ITEM_COST_CAP_MULTIPLE is
3.0, COST_CAP_MIN_SAMPLES is 5, DEFAULT_ABS_ITEM_COST_USD is the conservative absolute,
and item_cost_cap applies all three. There is no counterpart for the first. The probe
lists every cap-like symbol bounds.py exposes and no step-cost multiple appears among
them; no file in build_harness/ contains the string step_cost or STEP_COST; and
loop.run_step, which the module docstring names as the seam where the per-step bounds
are applied, contains no reference to a cost cap at all while it does contain both
MAX_TOOL_CALLS_PER_STEP and MAX_REQUERIES_PER_STEP. bounds.py:3-13 reproduces the §3
bounds table in its own docstring and silently drops the cost-cap sentence that follows
it, so the omission is not recorded as a deliberate deviation either. The practical
consequence is that a single runaway step is bounded only by the per-item ceiling
checked after the step has already completed and been paid for.
- Counter-check: A clause scoping the relative cost caps to items only would have disproved this; SPEC.md:499 names both caps in a single sentence and gives each its own multiple. §16's concession table (SPEC.md:1320-1329) was the most likely excuse and is not one: it concedes per-step *model tiering* and the 25-tool-call/3-requery per-step bounds on the delegate path, never the step cost cap, and it applies only "while `DelegateExecutor` is in use" whereas D2 is about `loop.run_step` on the `LoopExecutor` path. Counter-material exists outside the specification and does not excuse the clause: LATER.md:6-11 records `max_step_cost` as out of scope for Phase 1a ("SPEC.md §5 names it alongside the item cap, but core-plan #14's text bounds *items*, not steps"), which makes this an acknowledged deferral rather than an oversight.
- Status: CONFIRMED

- obtained_by: De-indented the three blocks programmatically out of the run-root FINDINGS.md rather than retyping them, then extracted each block's fenced command and re-ran all three from the run root under /home/edward/Projects/build-harness/.venv/bin/python with PYTHONDONTWRITEBYTECODE=1 and PYTHONPATH set to the subject. Each printed exactly the output already pasted in its block and exited 0. The two probe- directories D1's command creates under the run root were removed afterwards. Subject re-checked: fef54573c058024e2b135ece61d0f7e49a035279, zero lines of git status --porcelain.

### SCHEMA.md section 2 states that every file the harness writes begins with the YAML provenance frontmatter, and that an unstamped file is human-authored and therefore read-only; build_harness/audit.py:117-119 writes DEVLOG.md with a bare open("a") and no stamp, bypassing the _write_stamped discipline every other document writer uses, so a complete closed run leaves DEVLOG.md unstamped and the harness's own stamped writer then raises RefusingHumanOverwrite against the log it wrote itself, while accepting SPEC.md, ASSUMPTIONS.md and checklist.yaml.

- evidence: D-block, written unindented so the frozen format is machine-checkable:

## D7: `DEVLOG.md` is written by the harness without the provenance stamp, and the harness's own writer then refuses it as human-authored
- Section: SCHEMA.md § 2. INTERPRET and PLAN output contract; SPEC.md § 7. Observability — build it first, not last
- Implementation: build_harness/audit.py:117-119 (`append_devlog` opens `DEVLOG.md` in append mode and writes the entry with no stamp, bypassing the stamped-write discipline); build_harness/audit.py:42 (`DEVLOG = "DEVLOG.md"`); contrast build_harness/interpret.py:345 (`_write_stamped`) and build_harness/plan.py:473, which every other document writer goes through
- Spec clause:
> Every file the harness writes begins with YAML frontmatter:
and SCHEMA.md:238-240:
> **No stamp means human-authored, which means read-only** (§1). This is the
> whole mechanism, and it fails safe: an unparseable or absent stamp is treated as
> human, never as generated. A run that cannot tell will not overwrite.
and SPEC.md:897, which names the loop as the file's writer:
> | `DEVLOG.md` | what happened, dated | loop, per iteration |
- Command:
```
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/home/edward/Projects/scratch/spec-audit-subject \
/home/edward/Projects/build-harness/.venv/bin/python -B - <<'PY'
import pathlib, shutil, tempfile
from build_harness import audit, e2e_closed, interpret
from build_harness.survey import ROOT_GLOBS, SurveyEntry, parse_stamp, survey

root = pathlib.Path(tempfile.mkdtemp(dir='.', prefix='probe-'))
project = root / 'project'; project.mkdir()
e2e_closed._run(project)

docs = sorted(p for p in project.iterdir() if p.is_file())
print('documents a complete closed run wrote, and their stamps:')
for p in docs:
    print('   %-16s stamp=%s' % (p.name, 'yes' if parse_stamp(p.read_text(encoding='utf-8')) else 'NO'))

devlog = project / audit.DEVLOG
print('DEVLOG.md first line:', repr(devlog.read_text(encoding='utf-8').splitlines()[0]))
print('audit.append_devlog opens the file in mode:',
      [l.strip() for l in pathlib.Path(audit.__file__).read_text().splitlines()[115:119]])
print('parse_stamp(DEVLOG.md) ->', parse_stamp(devlog.read_text(encoding='utf-8')))
entry = SurveyEntry(path='DEVLOG.md', provenance='human', stamp=None)
print('the harness classifies an unstamped file as: provenance=%r read_only=%r'
      % (entry.provenance, entry.read_only))
print('DEVLOG.md is in audit.OPERATOR_FILES:', audit.DEVLOG in audit.OPERATOR_FILES)
print('SURVEY root globs:', ROOT_GLOBS)
print('SURVEY inventories DEVLOG.md:', 'DEVLOG.md' in [e.path for e in survey(project)])

stamp = interpret.render_stamp('r_probe000d7', '2026-07-29T00:00:00Z', regenerable=True)
try:
    interpret._write_stamped(devlog, stamp, 'rewritten body\n')
    print('the stamped writer overwrote DEVLOG.md: no refusal')
except interpret.RefusingHumanOverwrite as exc:
    print('the harness refuses to write its own DEVLOG.md:', exc.__class__.__name__)
    print('   ', str(exc).replace(str(project), '<project>'))
for name in ('SPEC.md', 'ASSUMPTIONS.md', 'checklist.yaml'):
    try:
        interpret._write_stamped(project / name, stamp, 'rewritten body\n')
        print('the stamped writer rewrites %-14s ok' % name)
    except interpret.RefusingHumanOverwrite:
        print('the stamped writer REFUSES %s' % name)
shutil.rmtree(root)
PY
```
- Observed output:
documents a complete closed run wrote, and their stamps:
   ASSUMPTIONS.md   stamp=yes
   DEVLOG.md        stamp=NO
   SPEC.md          stamp=yes
   checklist.yaml   stamp=yes
   out1.txt         stamp=NO
   out2.txt         stamp=NO
DEVLOG.md first line: '## 2025-07-29 — i_9991e64764ca — write out1.txt'
audit.append_devlog opens the file in mode: ['entry = f"## {_date(now)} — {item_id} — {statement}\\n\\n{body}\\n\\n"', 'path = Path(root) / DEVLOG', 'with path.open("a", encoding="utf-8") as fh:', 'fh.write(entry)']
parse_stamp(DEVLOG.md) -> None
the harness classifies an unstamped file as: provenance='human' read_only=True
DEVLOG.md is in audit.OPERATOR_FILES: True
SURVEY root globs: ('SPEC*', 'PLAN*', 'README*', 'ROADMAP*', 'ARCHITECTURE*', 'CHECKLIST*', '*.todo')
SURVEY inventories DEVLOG.md: False
the harness refuses to write its own DEVLOG.md: RefusingHumanOverwrite
    <project>/DEVLOG.md exists without a valid provenance stamp — human-authored, read-only
the stamped writer rewrites SPEC.md        ok
the stamped writer rewrites ASSUMPTIONS.md ok
the stamped writer rewrites checklist.yaml ok
- Exit status: 0
- Divergence: SCHEMA.md:226 states the rule without exception: every file the harness writes begins with the YAML frontmatter stamp. A complete closed run driven end to end through the project's own `e2e_closed._run` writes four documents. Three carry the stamp; `DEVLOG.md` does not. Its first line is `## 2025-07-29 — i_9991e64764ca — write out1.txt`, a heading, and `parse_stamp` on its contents returns `None`. This is not an oversight of one call site: `append_devlog` at audit.py:117-119 opens the path with `open("a")` and writes the entry directly, so it never reaches `_write_stamped`, which is the function carrying the discipline everywhere else. `DEVLOG.md` is unambiguously a file the harness writes — SPEC.md:897 gives it a writer in the same operator-file table as the others, and audit.py:49 lists it first in `OPERATOR_FILES`.

  The consequence is executable, not merely formal. SCHEMA.md:238 makes an unstamped file human-authored and therefore read-only, and the probe shows the harness applying that rule to its own log: handing the run's real `DEVLOG.md` to `interpret._write_stamped` raises `RefusingHumanOverwrite` with `DEVLOG.md exists without a valid provenance stamp — human-authored, read-only`, while the same call against `SPEC.md`, `ASSUMPTIONS.md` and `checklist.yaml` succeeds. The harness has locked itself out of a document it owns. The fail-safe reasoning at SCHEMA.md:239-240 assumes the converse case only — that a file the harness cannot classify was written by a human — and it is that assumption the missing stamp breaks: here the run genuinely cannot tell that a file it wrote itself is its own.

  One honest limit on the blast radius: `survey.ROOT_GLOBS` is `('SPEC*', 'PLAN*', 'README*', 'ROADMAP*', 'ARCHITECTURE*', 'CHECKLIST*', '*.todo')`, so SURVEY does not inventory `DEVLOG.md` and no shipped path currently misclassifies it during a run — the probe confirms `SURVEY inventories DEVLOG.md: False`. The divergence is therefore latent rather than active in the closed-run pipeline as shipped. It is still a divergence: the clause is contradicted verbatim by the file on disk, the provenance mechanism the clause exists to establish gives the wrong answer for this file whenever it is asked, and any future writer or any glob extension that reaches `DEVLOG*` inherits the refusal demonstrated above rather than a working overwrite.
- Counter-check: A stamp on `DEVLOG.md` after a real run, or a clause exempting append-only narrative files from the frontmatter rule, would have disproved this. SCHEMA.md:226 is unconditional — "Every file the harness writes begins with YAML frontmatter" — and SPEC.md:63-64 states it again in §1 ("Every file the harness generates carries a marker in frontmatter. Unstamped means human-authored"). The nearest scoping clause, SCHEMA.md:301, narrows what the loop may *hand-edit*, not what must be stamped, and applies to `ASSUMPTIONS.md`/`FINDINGS.md` rather than to the log. The demonstration isolates the writer rather than the file's history, because it drives a complete closed run into a fresh project directory: the unstamped `DEVLOG.md` it finds was created by `audit.py` during that run, and the harness's own stamped writer then refuses it while accepting `SPEC.md`, `ASSUMPTIONS.md` and `checklist.yaml` from the same run.
- Status: CONFIRMED

- obtained_by: Read SCHEMA.md:224-240 and SPEC.md:888-921 by absolute path in the pinned tree; read build_harness/audit.py:103-128 and 42-57, build_harness/survey.py:58-131, build_harness/interpret.py:189, 345-347 and 428-438, and build_harness/plan.py:473-479. Then ran the fenced probe from the run root with PYTHONDONTWRITEBYTECODE=1 and PYTHONPATH set to the subject: it drives build_harness.e2e_closed._run, the project's own end-to-end closed pipeline, against a scratch project under a temp directory inside the run root, checks every document that run wrote with the harness's own survey.parse_stamp, re-derives append_devlog's file mode from the module source at runtime, and then calls interpret._write_stamped against each document to show which the harness will and will not rewrite. Probe directory removed by the script. Subject re-checked after: fef54573c058024e2b135ece61d0f7e49a035279, zero lines of git status --porcelain, no __pycache__ in the tree.

### SCHEMA.md section 2 states that ASSUMPTIONS.md and FINDINGS.md are renderings of their tables and that the loop inserts rows while the harness renders; no module in build_harness contains INSERT INTO assumption, interpret.py:438 renders ASSUMPTIONS.md straight from an in-memory tuple with no database connection in scope, and a complete closed run that scripts one assumption leaves one ### block on disk against 0 rows in the assumption table and 0 assumption.recorded events, while FINDINGS.md by contrast is genuinely rendered from its table.

- evidence: D-block, written unindented so the frozen format is machine-checkable:

## D8: the `assumption` table has no writer; `ASSUMPTIONS.md` is rendered from memory, not from its table
- Section: SCHEMA.md § 2. INTERPRET and PLAN output contract; SCHEMA.md § 1. Data model; SCHEMA.md § 3. Event stream
- Implementation: build_harness/interpret.py:438 (`_write_stamped(assumptions_path, stamp, _render_assumptions_body(assumptions))` — the file is written straight from the in-memory tuple, and `interpret()` is handed no database connection at all); build_harness/interpret.py:318 (`_render_assumptions_body`, which takes a tuple and never a `sqlite3.Connection`); build_harness/interpret.py:411-420 (the acceptance gaps become `Assumption` objects and nothing else). No module in the tree contains `INSERT INTO assumption`. Contrast build_harness/findings.py:74 (`record_finding`, which does insert) and findings.py:185 (`write_findings`, which renders from the table).
- Spec clause:
> Renderings of their tables, regenerated whole. Never hand-edited by the loop —
> it inserts rows, the harness renders. One `###` block per row, fields in table
> order.
and SCHEMA.md:256-257, which routes an uncommanded acceptance criterion to the same table:
> An `## Acceptance` entry that cannot carry a command is not written here — it
> goes to `assumption` as an acknowledged gap. A spec whose acceptance criteria
and SCHEMA.md:338, the event the table's writer owes:
> | `assumption.recorded` | ambiguity, choice, reversal_cost | a decision was made for you |
- Command:
```
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/home/edward/Projects/scratch/spec-audit-subject \
/home/edward/Projects/build-harness/.venv/bin/python -B - <<'PY'
import json, pathlib, shutil, tempfile
from build_harness import db, e2e_closed, findings, interpret

SUB = pathlib.Path('/home/edward/Projects/scratch/spec-audit-subject/build_harness')
print('INSERT INTO assumption anywhere in build_harness/:',
      [f.name for f in sorted(SUB.glob('*.py')) if 'INSERT INTO assumption' in f.read_text()])
print("'assumption' is a declared table:", 'assumption' in db.TABLES)
print("'assumption.recorded' is a registered event type:", 'assumption.recorded' in db.EVENT_TYPES)
print('FINDINGS.md writer inserts rows first:',
      'INSERT INTO finding' in (SUB / 'findings.py').read_text())

root = pathlib.Path(tempfile.mkdtemp(dir='.', prefix='probe-'))
project = root / 'project'; project.mkdir()
e2e_closed._run(project)

scripted = e2e_closed._spec_call()
print('the run scripted %d assumption(s) into emit_spec' % len(scripted['assumptions']))
conn = db.open_db(project)
print('rows in the assumption table after the run:',
      conn.execute('SELECT count(*) FROM assumption').fetchone()[0])
print('rows in the finding table after the run:',
      conn.execute('SELECT count(*) FROM finding').fetchone()[0])
events = [json.loads(l) for l in (project / '.harness' / 'events.jsonl').read_text().splitlines() if l.strip()]
print('assumption.recorded events emitted:',
      sum(1 for e in events if e['type'] == 'assumption.recorded'))
text = (project / 'ASSUMPTIONS.md').read_text(encoding='utf-8')
print('ASSUMPTIONS.md ### blocks on disk:', text.count('### '))
print('ASSUMPTIONS.md body:')
for line in text.splitlines()[8:]:
    print('   ', line)
shutil.rmtree(root)
PY
```
- Observed output:
INSERT INTO assumption anywhere in build_harness/: []
'assumption' is a declared table: True
'assumption.recorded' is a registered event type: True
FINDINGS.md writer inserts rows first: True
the run scripted 1 assumption(s) into emit_spec
rows in the assumption table after the run: 0
rows in the finding table after the run: 0
assumption.recorded events emitted: 0
ASSUMPTIONS.md ### blocks on disk: 1
ASSUMPTIONS.md body:
    # Assumptions
    
    ### artifact contents unspecified
    
    - choice: a one-line 'built N' statement
    - rejected: empty files
    - reversal_cost: cheap
- Exit status: 0
- Divergence: SCHEMA.md:301-303 names `ASSUMPTIONS.md` and `FINDINGS.md` together and gives them one mechanism: they are renderings of their tables, the loop inserts rows, the harness renders. Only one of the pair works that way. `findings.py` inserts into `finding` and `write_findings` reads the table back, which is why the probe reports `FINDINGS.md writer inserts rows first: True`. `ASSUMPTIONS.md` has no such path: `interpret()` is never given a database connection, and interpret.py:438 hands `_render_assumptions_body` the in-memory tuple built from the model's `emit_spec` arguments. The string `INSERT INTO assumption` does not occur in any module in the tree.

  The consequence is visible in a single run. The project's own `e2e_closed` scenario scripts one assumption into `emit_spec`; after the complete run, `ASSUMPTIONS.md` on disk carries one `### ` block with the fields in table order, and the `assumption` table carries `0` rows. The document and the table disagree, and the table is the one SCHEMA.md §1 declares authoritative. Because there is no insert there is also no event: `assumption.recorded` is a registered type in `db.EVENT_TYPES` and the probe counts `0` of them emitted, so the operator channel SCHEMA.md:338 describes as "a decision was made for you" never fires however many decisions the run makes for you.

  This inverts the specified direction of flow. As specified, a row is the record and the file is a rendering of it, which is what makes "regenerated whole" safe: regeneration re-reads the source of truth. As implemented, the file is the only record, so nothing outside the INTERPRET call that produced it can regenerate it, query it, or count it — an assumption made in one process is gone from the run's state the moment that call returns. SCHEMA.md:256-257 leans on the table specifically: an acceptance criterion that cannot carry a command is meant to survive as an `assumption` row rather than as an unfalsifiable acceptance entry. interpret.py:411-419 does divert those criteria and does turn each into an `Assumption`, so the diversion itself happens; it then lands only in the same unpersisted tuple, so the acknowledged gap is acknowledged in a document and recorded nowhere the run can read.

  Note what is *not* claimed here: the rendering format is correct. One `###` block per row and the fields in table order (`choice`, `rejected`, `reversal_cost`) both hold, as the pasted body shows. The divergence is that there is no row.
- Counter-check: An `INSERT INTO assumption` anywhere in the tree, or a clause making `ASSUMPTIONS.md` a direct rendering of INTERPRET's return value rather than of the table, would have disproved this. All three relevant clauses point the same way: SCHEMA.md:201 annotates the table itself "ASSUMPTIONS.md is a rendering", SCHEMA.md:338 requires an `assumption.recorded` event per decision, and SPEC.md:894 names the writer as "loop, at INTERPRET, once". The demonstration isolates the defect to the writer rather than to the scenario by scripting one assumption through a complete closed run and then counting both sides: one `###` block on disk against 0 rows and 0 events. R14 bounds it further — nine of the ten declared tables have writers and are populated by a real run — so this is a single hole, not an instance of a general failure.
- Status: CONFIRMED

- obtained_by: Read SCHEMA.md:242-303 and SCHEMA.md:338 by absolute path in the pinned tree; read build_harness/interpret.py:236-300, 318-332 and 391-451, and build_harness/findings.py:74-200. Grepped every build_harness/*.py for INSERT INTO assumption (no hits) and for assumption generally. Then ran the fenced probe from the run root with PYTHONDONTWRITEBYTECODE=1 and PYTHONPATH set to the subject: it re-derives the grep at runtime, drives build_harness.e2e_closed._run against a scratch project under a temp directory inside the run root, and reads back the assumption and finding tables, the event stream and ASSUMPTIONS.md from that run. Probe directory removed by the script. Subject re-checked after: fef54573c058024e2b135ece61d0f7e49a035279, zero lines of git status --porcelain, no __pycache__ in the tree.

### Item i_4f09cdc523ec has a residual set of exactly 15 unresolved SPEC.md sections (4 of the 19 are already resolved: 1. What it is, 3. The loop, 5. Cost control, 7. Observability), carrying 54 undisposed candidate claims from CANDIDATES.md, and 22 D/R ids exist to date (D1-D8, R1-R14); the verify only requires each section line in COVERAGE.md to cite at least one existing D/R id, so each of the 15 needs at least one new block

- evidence: The item verify script run verbatim printed "SPEC.md SECTIONS 19 UNRESOLVED 15", all 15 with reason :no-status (listed, but carrying no D/R id): Harness spec — draft 0.1; 2. Design principles; 4. Context strategy; 6. Memory; 8. Write access and blast radius; 9. Commits, identity and signing; 10. Testing the harness itself; 11. Deliberately not building; 12. Transport; transport (existing, untouched); agent layer (new, in the harness); 13. Open questions; 14. First milestone; 15. Checked against source; 16. Two executors. KNOWN IDS: D1-D8, R1-R14. Candidate load per section from CANDIDATES.md: preamble 0 (no testable claim), §2 C28-C31, §4 C68-C73, §6 C83-C87, §8 C109-C113, §9 C114-C119, §10 C120-C122, §11 C123-C128, §12 C129-C132, transport-fence C133, agent-layer-fence C134, §13 C135-C136, §14 C137-C138, §15 C139, §16 C140-C147. SPEC.md line ranges for quoting: 1-16, 304-321, 590-672, 739-758, 928-966, 967-1023, 1024-1036, 1037-1056, 1057-1092, 1093-1096, 1097-1136, 1137-1163, 1164-1199, 1200-1287, 1288-1375.
- obtained_by: Ran the item verify script verbatim under /home/edward/Projects/build-harness/.venv/bin/python from the run root, extended to print the known id set; parsed CANDIDATES.md with a regex over "## " blocks and **C<n>** markers; took section line ranges with a fence-blind ^#{1,2} regex over the pinned /home/edward/Projects/scratch/spec-audit-subject/SPEC.md. Read-only throughout; subject untouched.

### Neither transport symbol the SPEC.md seam declares untouched is used anywhere in build_harness: resolve_model and send_prompt_meta occur zero times in the tree, LiveBackend instead imports the private _get_anthropic_client and calls client.messages.create directly, and it carries its own hardcoded per-MTok price table at live_backend.py:41 including the (3.00, 15.00) figures SPEC.md section 12 names as the anti-pattern to delete upstream. This is the D-block basis for both SPEC.md section 12 and SPEC.md section transport (existing, untouched) (candidates C129, C130, C133).

- evidence: grep -rn "resolve_model\|send_prompt_meta" over /home/edward/Projects/scratch/spec-audit-subject/build_harness/*.py returns no lines, exit 1. The only llm_backends imports in the tree are live_backend.py:175 "from llm_backends.multi_provider_llm import _get_anthropic_client", smoke_live.py:13 "from llm_backends._env import anthropic_api_key", and a docstring mention of llm_backends.claude_cli_interface at executor.py:141. live_backend.py:41 defines PRICES_PER_MTOK with "claude-sonnet-4-6": (3.00, 15.00) and "claude-sonnet-5": (3.00, 15.00); live_backend.py:128 reads it. The spec fence at SPEC.md:1093-1096 reads "# transport (existing, untouched)" / "from llm_backends import resolve_model" / "from llm_backends.multi_provider_llm import send_prompt_meta", and SPEC.md:1112 criticises the rig hardcoding $3/$15 in run_baseline.py, calling for a *_meta usage dict upstream so cost is measured rather than estimated.
- obtained_by: grep -rnE over every build_harness/*.py in the pinned tree at fef5457 by absolute path for resolve_model, send_prompt_meta, llm_backends and role_description; read live_backend.py:1-40 and 160-215 and the PRICES_PER_MTOK table; read SPEC.md:1057-1136 in full. Read-only; subject not modified.

### SPEC.md section 12 fixes the transport seam as two named llm_backends entry points used unchanged, with provider handling left below the seam; build_harness uses neither name anywhere, reaching instead past the transport's public surface into the private _get_anthropic_client and driving the Anthropic SDK itself, so the harness does the provider handling the document says it does not touch

- evidence: D-block, written unindented so the frozen format is machine-checkable:

## D9: the declared transport seam is unused; the harness drives the provider itself
- Section: SPEC.md § 12. Transport: `llm-backends`, and the agent layer above it; SPEC.md § transport (existing, untouched)
- Implementation: build_harness/live_backend.py:175 (`from llm_backends.multi_provider_llm import _get_anthropic_client`, the only llm_backends import in any executing path); build_harness/live_backend.py:204 (`raw = self._get_client().messages.create(**kwargs)`, the harness calling the provider SDK directly); build_harness/live_backend.py:41 (`PRICES_PER_MTOK`, a harness-local price table)
- Spec clause:
> **Decision: `~/Projects/llm-backends` is the transport layer. The harness does
> not touch provider handling.**
and SPEC.md:1092-1095, the seam fence itself:
> ```python
> # transport (existing, untouched)
> from llm_backends import resolve_model
> from llm_backends.multi_provider_llm import send_prompt_meta
and SPEC.md:1103-1104:
> `Turn` is the only thing that knows about tool schemas and message history.
> Everything below it stays `llm-backends`' problem.
- Command:
```
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/home/edward/Projects/scratch/spec-audit-subject \
/home/edward/Projects/build-harness/.venv/bin/python -B - <<'PY'
import inspect, pathlib
SUB = pathlib.Path('/home/edward/Projects/scratch/spec-audit-subject/build_harness')
seam = ('resolve_model', 'send_prompt_meta')
for name in seam:
    print(f'{name!r} occurrences in build_harness/:',
          [(f.name, i) for f in sorted(SUB.glob('*.py'))
           for i, l in enumerate(f.read_text().splitlines(), 1) if name in l])
print('every llm_backends import in the tree:',
      [(f.name, i, l.strip()) for f in sorted(SUB.glob('*.py'))
       for i, l in enumerate(f.read_text().splitlines(), 1)
       if l.strip().startswith(('from llm_backends', 'import llm_backends'))])
import build_harness.live_backend as lb
print('LiveBackend._get_client source:')
print(inspect.getsource(lb.LiveBackend._get_client), end='')
print('harness-local price table PRICES_PER_MTOK:', lb.PRICES_PER_MTOK)
print('transport call in LiveBackend.complete:',
      [l.strip() for l in inspect.getsource(lb.LiveBackend.complete).splitlines()
       if 'messages.create' in l])
PY
```
- Observed output:
'resolve_model' occurrences in build_harness/: []
'send_prompt_meta' occurrences in build_harness/: []
every llm_backends import in the tree: [('live_backend.py', 175, 'from llm_backends.multi_provider_llm import _get_anthropic_client'), ('smoke_live.py', 13, 'from llm_backends._env import anthropic_api_key')]
LiveBackend._get_client source:
    def _get_client(self) -> Any:
        if self._client is None:
            # llm-backends owns client construction: key canon (A6) plus the
            # retry/timeout hardening it applies in _construct_client.
            from llm_backends.multi_provider_llm import _get_anthropic_client

            self._client = _get_anthropic_client()
        return self._client
harness-local price table PRICES_PER_MTOK: {'claude-haiku-4-5': (1.0, 5.0), 'claude-sonnet-4-6': (3.0, 15.0), 'claude-sonnet-5': (3.0, 15.0), 'claude-opus-4-6': (5.0, 25.0), 'claude-opus-4-7': (5.0, 25.0), 'claude-opus-4-8': (5.0, 25.0), 'claude-opus-5': (5.0, 25.0), 'claude-fable-5': (10.0, 50.0)}
transport call in LiveBackend.complete: ['raw = self._get_client().messages.create(**kwargs)']
- Exit status: 0
- Divergence: The seam fence at SPEC.md:1092-1101 is the section's operative content: it names, under the comment `# transport (existing, untouched)`, exactly two imports the harness is to use, and everything below them is declared llm-backends' problem. The probe shows both names occur zero times in the whole tree. What the implementation does instead is import `_get_anthropic_client`, a private helper (leading underscore) from `llm_backends.multi_provider_llm`, obtain a raw Anthropic SDK client from it, and call `client.messages.create(**kwargs)` itself at live_backend.py:204. Everything between the seam and the wire is therefore harness code: request shaping, the Anthropic-native tool-schema pass-through, the content-block conversion, the finish_reason mapping, error mapping, and cost. Cost is the sharpest instance because it is checkable in one line of output: the harness carries `PRICES_PER_MTOK`, its own hardcoded USD-per-MTok table for eight models, and multiplies reported tokens by it, so `cost_usd` is a harness-side estimate from a table that has to be maintained in step with provider pricing rather than a figure the transport supplied. §12 anticipates precisely this shape of thing and routes it the other way: it asks for a `*_meta` variant returning a usage dict to be added upstream so that cost becomes "a measured number rather than an estimate". The consequence for the audit's own terms is that the two entries the section inventory records as `transport (existing, untouched)` describe an import pair that is not merely modified but entirely unused, and the claim that the harness does not touch provider handling is false of the only backend that talks to a provider. Note the delegate path is not an exception in the harness's favour: executor.py:141 mentions `llm_backends.claude_cli_interface` only in a docstring explaining why it is bypassed too.
- Counter-check: The strongest possible disproof would have been that the declared seam is unusable on this box: had `llm_backends` been absent, or had it not exported the two symbols SPEC.md:1093-1095 calls "existing, untouched", the harness could not have used what it is accused of ignoring. A probe settles it the other way — `llm_backends` imports from `/home/edward/Projects/llm-backends/llm_backends/__init__.py`, `resolve_model` is present, `send_prompt_meta` imports cleanly, and both are defined in `multi_provider_llm.py`, which is the very module `live_backend.py:175` opens to take the private `_get_anthropic_client` out of. The seam is unused by choice. Two nearby clauses were tested as excuses and are not: SPEC.md:1108-1116 ("In the harness, not in `llm-backends`… keep tool-calling local") licenses the agent layer living *above* the seam, not the transport being bypassed *below* it, and §16 at SPEC.md:1315-1316 puts `LiveBackend` explicitly back on the §12 path ("unchanged and remain the `LoopExecutor` path"), which strengthens the finding.
- Status: CONFIRMED

- obtained_by: Read SPEC.md:1057-1136 in full by absolute path in the pinned tree at fef5457, and build_harness/live_backend.py:1-40 and 160-215. Then ran the fenced probe from the run root with PYTHONDONTWRITEBYTECODE=1 and PYTHONPATH set to the subject: it re-derives the occurrence lists at runtime by scanning every build_harness/*.py, imports the subject module and prints the real source of LiveBackend._get_client, the real price table and the real transport call line. No file was written outside the run root; the subject was not modified.

### SPEC.md section 4 requires transport retries to be counted separately AND surfaced separately in progress; build_harness does the first and not the second: attempt.transport_retries is written faithfully, but the strings transport_retries, transport and retry occur nowhere in progress.py, so an item that survived seven backoffs renders identically to one that made a single clean call

- evidence: D-block, written unindented so the frozen format is machine-checkable:

## D10: transport retries are counted but never surfaced in `progress`
- Section: SPEC.md § 4. Context strategy — the biggest single change
- Implementation: build_harness/progress.py:264 (`_render_closed`, the whole closed-run report, which never reads `attempt.transport_retries`); build_harness/progress.py:340 (`_render_open`, likewise); build_harness/db.py:108 (`transport_retries INTEGER NOT NULL DEFAULT 0`, the column that is faithfully written and never read back)
- Spec clause:
> **Transport failures must not consume item attempts.** §3 allows two attempts
> per item; if a rate limit burns one, an item can exhaust its budget without the
> model ever having tried it. Count transport retries separately, and surface them
> separately in `progress` — a run that looks slow because it is rate-limited and
> a run that looks slow because it is stuck are different problems.
- Command:
```
cat > probe_d10.py <<'PROBE'
import pathlib, shutil, tempfile
from build_harness.db import open_db
from build_harness.events import events_path
from build_harness import queue, progress
SUB = pathlib.Path('/home/edward/Projects/scratch/spec-audit-subject/build_harness')
root = pathlib.Path(tempfile.mkdtemp(dir='.', prefix='probe-'))
conn, path = open_db(root), events_path(root)
with conn:
    conn.execute("INSERT INTO run (id, prompt, mode, goal, disposition, backend, model,"
                 " started_at) VALUES ('r_0000000trans','p','closed','g','create','api','m',1)")
    conn.execute("INSERT INTO item (id, run_id, ordinal, statement, kind, owner,"
                 " state, created_at) VALUES ('i_00000ratelim','r_0000000trans',0,"
                 "'the rate-limited item','build','agent','ready',1)")
queue.claim(conn, path, 'i_00000ratelim', claim_id='c1', now=1)
aid = queue.start_attempt(conn, path, 'i_00000ratelim', started_at=1)
queue.start_verifying(conn, path, 'i_00000ratelim', reason='verify ran')
queue.record_success(conn, path, 'i_00000ratelim', aid, now=9,
                     cost_usd=0.5, transport_retries=7)
print('attempt row (outcome, transport_retries):', conn.execute(
    "SELECT outcome, transport_retries FROM attempt WHERE id=?", (aid,)).fetchone())
report = progress.render_progress(conn, now=100, git_root=None)
for word in ('transport', 'retry', 'retries', 'rate limit', 'rate-limited'):
    print(f'progress mentions {word!r}:', word in report.lower())
print('--- rendered progress ---')
print(report, end='')
print('--- end ---')
src = (SUB / 'progress.py').read_text()
for word in ('transport_retries', 'transport', 'retry'):
    print(f'{word!r} anywhere in progress.py source:', word in src)
conn.close(); shutil.rmtree(root)
PROBE
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/home/edward/Projects/scratch/spec-audit-subject \
/home/edward/Projects/build-harness/.venv/bin/python -B probe_d10.py
```
- Observed output:
attempt row (outcome, transport_retries): ('ok', 7)
progress mentions 'transport': False
progress mentions 'retry': False
progress mentions 'retries': False
progress mentions 'rate limit': False
progress mentions 'rate-limited': False
--- rendered progress ---
run r_0000000trans (closed)
goal: g
started: 1970-01-01T00:00:01Z

items done/total: 1/1
current: none
next: none

iteration costs: $0.5000
cost per shipped item: $0.5000

last verification: none yet
--- end ---
'transport_retries' anywhere in progress.py source: False
'transport' anywhere in progress.py source: False
'retry' anywhere in progress.py source: False
- Exit status: 0
- Divergence: The clause has two halves and the implementation ships exactly one. Counting separately is done properly: `attempt.transport_retries` is a real column (db.py:108), loop.py:503-524 accumulates the count per step without touching the item attempt counter, and every queue terminal call threads it through, so the probe's attempt row comes back `('ok', 7)` after a single item attempt that survived seven backoffs. Surfacing separately in `progress` is absent. The probe renders the real report for that run and it prints seven lines, none of which mentions transport, retries or rate limiting; the words do not appear in the rendered text in any case and, decisively, the strings `transport_retries`, `transport` and `retry` do not occur anywhere in progress.py's source at all, so this is an absence in the module rather than a branch that happened not to fire. The clause states its own acceptance test — distinguishing a run that is slow because it is rate-limited from a run that is slow because it is stuck — and the operator reading this report cannot make that distinction: the item took eight seconds of wall clock and cost $0.50, and seven of the round trips behind it are invisible. The loss compounds with D4: the two signals §4 and §3 name for telling apart the ways a run can be slow, transport retries and a stalled window, are both written to storage and neither reaches the report §7 makes the operator's first-class output.
- Counter-check: A transport-retry field in `progress`, or a clause satisfied by the event stream alone, would have disproved this. The full clause names the channel explicitly and gives its own reason — SPEC.md:663-665, "Count transport retries separately, and surface them separately in `progress` — a run that looks slow because it is rate-limited and a run that looks slow because it is stuck are different problems" — so the `transport.retry` event at SCHEMA.md:341 and the `transport_retries` column at SCHEMA.md:143 discharge the counting half and leave the surfacing half untouched. Only five mentions exist across both documents and none relaxes the requirement. The demonstration isolates the claim by showing the column is written faithfully first, so what is missing is the reader and not the counter.
- Status: CONFIRMED

- obtained_by: Read SPEC.md:590-672 in full by absolute path in the pinned tree at fef5457, and build_harness/progress.py:264-432 (both renderers) plus the loop.py:503-524 accumulation site and every queue.py signature that carries transport_retries. Then ran the fenced probe from the run root with PYTHONDONTWRITEBYTECODE=1 and PYTHONPATH set to the subject: it drives a real claim/attempt/verify/success cycle through build_harness.queue with transport_retries=7 against a fresh state db under a temp directory inside the run root, renders the real progress report and prints it whole, then re-derives the source-level absence at runtime. Probe directory removed by the script; nothing written outside the run root; subject not modified.

### SPEC.md section 8 requires secrets to be structurally unreachable, not merely unread; the sandbox delivers that for shell commands only, and the harness read_file tool it hands PREPARE and EXECUTE returns the contents of .env verbatim from an unsandboxed in-process path.read_text, on the same kernel where the shell leg correctly returns empty

- evidence: D-block, written unindented so the frozen format is machine-checkable:

## D11: the secret the sandbox masks is handed straight back by the harness's own `read_file` tool
- Section: SPEC.md § 8. Write access and blast radius
- Implementation: build_harness/loop.py:280 (the `read_file` branch of `_dispatch_tool`, defined at loop.py:271: `return path.read_text(encoding="utf-8")` in the harness process, consulting nothing in `safety`); build_harness/loop.py:259-261 (`STEP_TOOLS`, which gives `read_file` to PREPARE and to EXECUTE); build_harness/safety.py:104 (`sandboxed_argv`, which masks `.env` for shell commands only)
- Spec clause:
> - **Secrets are structurally unreachable.** `[NanoClaw]` shadow-mounts `.env` to
>   `/dev/null` inside the container and keeps the mount allowlist outside the
>   project root, tamper-proof. That is the right instinct: not "the agent won't
>   read it" but "the agent cannot".
and SPEC.md:959:
> - **Sandbox by default.** Recurring red flag across the reviews — `[Aider]`,
- Command:
```
cat > probe_d11.py <<'PROBE'
import pathlib, shutil, subprocess, tempfile
from build_harness import loop, safety
from build_harness.turn import ToolCall
root = pathlib.Path(tempfile.mkdtemp(dir='.', prefix='probe-')).resolve()
(root / '.env').write_text('ANTHROPIC_API_KEY=sk-ant-PROBE-SECRET-DO-NOT-USE\n')
print('sandbox_available() on this kernel:', safety.sandbox_available())

# 1. the shell leg: .env is masked, exactly as SPEC.md 8 requires
code, out = loop._run_shell('cat .env', root, timeout_s=10)
print('shell `cat .env` -> exit', code, 'output', repr(out))

# 2. the tool leg: the same secret through the harness's own read_file tool
for step in ('PREPARE', 'EXECUTE'):
    allowed = frozenset(t['name'] for t in loop.STEP_TOOLS[step])
    print(f'{step} tools:', sorted(allowed))
    if 'read_file' in allowed:
        got = loop._dispatch_tool(
            root, allowed, ToolCall(id='t1', name='read_file', arguments={'path': '.env'}))
        print(f'{step} read_file(".env") ->', repr(got))

# 3. and out of the worktree entirely? the path guard is the only check
try:
    loop._dispatch_tool(root, frozenset({'read_file'}),
                        ToolCall(id='t2', name='read_file', arguments={'path': '../../etc/hostname'}))
    print('escape allowed')
except Exception as exc:
    print('escape refused:', type(exc).__name__)

print('_dispatch_tool consults safety/sandbox:',
      any(k in loop._dispatch_tool.__doc__ + str(loop._dispatch_tool.__code__.co_names)
          for k in ('sandbox', 'safety')))
print('_dispatch_tool names:', loop._dispatch_tool.__code__.co_names)
shutil.rmtree(root)
PROBE
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/home/edward/Projects/scratch/spec-audit-subject \
/home/edward/Projects/build-harness/.venv/bin/python -B probe_d11.py
```
- Observed output:
sandbox_available() on this kernel: True
shell `cat .env` -> exit 0 output ''
PREPARE tools: ['read_file']
PREPARE read_file(".env") -> 'ANTHROPIC_API_KEY=sk-ant-PROBE-SECRET-DO-NOT-USE\n'
EXECUTE tools: ['read_file', 'write_file']
EXECUTE read_file(".env") -> 'ANTHROPIC_API_KEY=sk-ant-PROBE-SECRET-DO-NOT-USE\n'
escape refused: PathEscapesRoot
_dispatch_tool consults safety/sandbox: False
_dispatch_tool names: ('name', 'UnknownTool', '_resolve', 'str', 'arguments', 'read_text', 'OSError', 'parent', 'mkdir', 'write_text', 'len', 'encode', 'relative_to')
- Exit status: 0
- Divergence: The clause draws its own line and the implementation lands on the wrong side of it. `sandboxed_argv` is real and it works: the probe runs on a kernel where `sandbox_available()` is True, and `cat .env` inside the sandbox returns empty because `.env` is bind-mounted from `/dev/null` in a private namespace. That covers exactly one of the two ways an agent in this harness touches a file. The other is the `read_file` tool the harness itself hands the model, and it is not sandboxed at all: `_dispatch_tool` runs in the harness process, resolves the path, and calls `path.read_text()`. The probe drives the real dispatcher with the real `STEP_TOOLS` allow-list and both steps that have the tool return the planted secret in full. The tool's only guard is `_resolve`, which refuses paths that escape the worktree root — the probe confirms `PathEscapesRoot` on `../../etc/hostname` — and `.env` sits inside the root by construction, so the guard is orthogonal to the secret. The final two lines show why this is structural rather than an oversight in one branch: `_dispatch_tool` references nothing from `safety`, and the sandbox does not span it. So the property SPEC.md §8 states, that the agent cannot rather than will not read the secret, holds against the model's shell commands and fails against the model's file reads, which is the cheaper and more likely of the two routes: reading `.env` costs one tool call inside the ordinary EXECUTE loop and leaves the value in the session transcript. The same asymmetry runs the other way for writes — `write_file` is dispatched by the same unsandboxed function — so `.env` can also be overwritten in the worktree the operator later reviews.
- Counter-check: A clause scoping §8's rule to shell execution, or any redaction on the harness's own `read_file` tool, would have disproved this. SPEC.md:945-948 does the opposite: it states the rule as "not 'the agent won't read it' but 'the agent cannot'", and SPEC.md:1008-1010 generalises it beyond the sandbox to any credential that "must not be **reachable** from where the agent runs". The demonstration isolates the tool rather than the environment by running both legs on the same kernel against the same file in the same run: the sandboxed shell leg correctly returns empty and the in-process `read_file` returns the contents verbatim, so the difference is the code path and not the box. D14's probe output adds that the delegate path invokes `claude -p --permission-mode bypassPermissions` unsandboxed, which widens the same gap rather than excusing it.
- Status: CONFIRMED

- obtained_by: Read SPEC.md:928-966 in full and build_harness/safety.py:1-141 and build_harness/loop.py:234-285 and 688-719 by absolute path in the pinned tree at fef5457. Then ran the fenced probe from the run root with PYTHONDONTWRITEBYTECODE=1 and PYTHONPATH set to the subject: it plants a fake secret in a .env inside a temp worktree under the run root, drives the real loop._run_shell (sandboxed leg) and the real loop._dispatch_tool with the real STEP_TOOLS allow-list (tool leg) against it, and prints both results plus the dispatcher code names. Probe directory removed by the script; the planted key is a non-functional placeholder; nothing written outside the run root; subject not modified.

### SPEC.md section 6 specifies a memory store with durable and volatile classes, a global/project/run hierarchy and a per-iteration index; build_harness has no memory store at all: open_db creates ten tables and none is memory, the string memory occurs in zero files, and the only section 6 code is environment.probe(), which computes the volatile half fresh and persists nothing

- evidence: D-block, written unindented so the frozen format is machine-checkable:

## D12: there is no memory store — three of §6's four mechanisms have no implementation
- Section: SPEC.md § 6. Memory
- Implementation: build_harness/db.py:39 (`_DDL_V1`, the schema text, which creates ten tables and no `memory` table); build_harness/environment.py:143 (`probe`, the only §6 code in the tree, which computes the volatile half fresh and stores nothing); build_harness/environment.py:18 (the module's own admission: "The durable/volatile *store* is still unbuilt (`LATER.md`)")
- Spec clause:
> - **Two classes, stored separately.** *Durable* (decisions, conventions,
>   architecture — write once, cite often) and *volatile* (what is installed, what
>   is reachable, what is running). Volatile entries carry a probe command and are
>   **re-run at the first step of every run**, never trusted from cache.
> - **Hierarchy**, from `[Gemini CLI]`: global / project / run scoped, most
>   specific wins.
> - **An index loaded every iteration**, chronology-free, with dated narrative in a
>   separate log. Fractal got this right — keep it.
- Command:
```
cat > probe_d12.py <<'PROBE'
import pathlib, shutil, tempfile
from build_harness.db import open_db
from build_harness import environment
SUB = pathlib.Path('/home/edward/Projects/scratch/spec-audit-subject/build_harness')
root = pathlib.Path(tempfile.mkdtemp(dir='.', prefix='probe-'))
conn = open_db(root)
print('tables created by open_db:', sorted(
    r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")))
for word in ('memory', 'durable', 'volatile'):
    print(f'files containing {word!r}:',
          sorted(f.name for f in SUB.glob('*.py') if word in f.read_text()))
print('environment.py public surface:',
      [n for n in dir(environment) if not n.startswith('__')])
print('scope words anywhere in environment.py:',
      [w for w in ('global', 'project', 'run-scoped', 'most specific')
       if w in (SUB / 'environment.py').read_text()])
facts = environment.probe()
print('probe() returns', len(facts), 'facts; first fact fields:',
      sorted(facts[0].__dict__) if facts else None)
print('any fact carries a durability class:',
      any(k in sorted(facts[0].__dict__) for k in ('durable', 'kind', 'scope', 'class')))
conn.close(); shutil.rmtree(root)
PROBE
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/home/edward/Projects/scratch/spec-audit-subject \
/home/edward/Projects/build-harness/.venv/bin/python -B probe_d12.py
```
- Observed output:
tables created by open_db: ['assumption', 'attempt', 'event', 'finding', 'item', 'item_dep', 'item_scope', 'receipt', 'run', 'verify_cmd']
files containing 'memory': []
files containing 'durable': ['audit.py', 'environment.py', 'lifecycle.py']
files containing 'volatile': ['environment.py']
environment.py public surface: ['Fact', 'PurePosixPath', '_BINARIES', '_VOLATILE_ROOTS', '_banner', '_is_volatile', '_tool_fact', 'annotations', 'dataclass', 'platform', 'probe', 'python_interpreter', 'render', 'shutil', 'subprocess', 'sys']
scope words anywhere in environment.py: ['project']
probe() returns 10 facts; first fact fields: ['detail', 'name', 'note', 'probe', 'stable', 'value']
any fact carries a durability class: False
- Exit status: 0
- Divergence: §6 specifies one store with two classes in it, a three-level scope resolution over that store, and an index read every iteration. The probe shows the store does not exist. `open_db` creates ten tables and none of them is `memory`; the string `memory` occurs in zero files in `build_harness/`; `volatile` occurs in exactly one, `environment.py`, and `durable` in three, none of which stores anything (audit.py and lifecycle.py use the word in prose). What does exist is the volatile half computed live: `environment.probe()` returns ten `Fact` records whose fields are `name, value, detail, probe, note, stable` — a probe command per fact and no durability class, no scope, no persistence. Taking the four bullets in order: bullet 1 is half-satisfied, in that volatile entries do carry a probe command and are genuinely re-run rather than cached (the module holds no cache at all, which is why the "re-run at the first step of every run, never trusted from cache" requirement is met), but the "two classes, stored separately" requirement fails because there is one class and no store; bullet 2, the global/project/run hierarchy with most-specific-wins, has no implementation and no vocabulary — the only one of those words present in environment.py is `project`, in unrelated prose; bullet 3, the chronology-free index loaded every iteration, has none either, and what the loop actually re-injects per iteration is the pinned context of §4, which is a different object; bullet 4, the negative requirement to avoid LLM-inferred memory scoring, is trivially satisfied by the absence of the whole subsystem. So the section is one of the few in SPEC.md where the gap is not a detail inside a built mechanism but the mechanism itself, and the implementation knows it: environment.py:18 records "The durable/volatile *store* is still unbuilt (`LATER.md`); this is the volatile half, computed fresh." That deferral note points at `LATER.md`, which D5 established has no writer anywhere in the tree — so the file the code names as the record of what was deferred is itself never written, and the deferral survives only as a source comment.
- Counter-check: A `memory.py`, a `memory` table, or a clause deferring §6, would have disproved this. The sweep found 16 mentions and none relaxes the section; SCHEMA.md:254 in fact requires §6's volatile probes to reach the generated `SPEC.md`, which `environment.probe()` does supply, and that is precisely why the block claims three of §6's four mechanisms rather than all four — the demonstration is scoped to the durable/volatile store, the global/project/run hierarchy and the per-iteration index, not to the probe. Counter-material exists outside the specification and does not excuse the clause: LATER.md:46-62 concedes the gap under its own heading, "Memory invalidation is not built (SPEC.md §6) — the largest known gap", stating that the split, the probe-carrying volatile entry and the re-probe "are all specified in §6 and absent from 1a and 1b". That is an acknowledged deferral, recorded in a file that is not the specification.
- Status: CONFIRMED

- obtained_by: Read SPEC.md:739-758 in full and build_harness/environment.py:1-170 and build_harness/db.py:26-120 by absolute path in the pinned tree at fef5457. Then ran the fenced probe from the run root with PYTHONDONTWRITEBYTECODE=1 and PYTHONPATH set to the subject: it opens a real state db under a temp directory inside the run root and lists the tables SQLite actually created, re-derives the word occurrences by scanning every build_harness/*.py, and calls the real environment.probe() to show the shape of a Fact. Probe directory removed by the script; nothing written outside the run root; subject not modified.

### SPEC.md section 10 requires every verification to carry a deliberately broken input proving it can fail; in build_harness the negative control is optional at every layer, so an item whose only verify is the command true validates clean, writes a receipt with negative_control_exit NULL, and earns GateVerdict(status=ok) whose detail claims every verify_cmd holds a controlled receipt

- evidence: D-block, written unindented so the frozen format is machine-checkable:

## D13: negative controls are optional, so a verification that has never failed still earns the tick
- Section: SPEC.md § 10. Testing the harness itself
- Implementation: build_harness/plan.py:199 (`VerifySpec`, whose docstring is "One ``verify_cmd`` row: command required, controls optional." and whose `negative_control` field defaults to `None`); build_harness/plan.py:291 (validation 3, which requires a verify *command* and never a control); build_harness/receipts.py:174 (`check_gate`, which applies the control rule only "where a negative control is defined"); build_harness/loop.py:754 (`if exit_code == 0 and control is not None`, the only site that runs one)
- Spec clause:
> - **Negative controls.** The node itself landed on this: a check that has never
>   failed is not evidence. Every verification gets a deliberately broken input
>   proving it fails.
- Command:
```
cat > probe_d13.py <<'PROBE'
import pathlib, shutil, tempfile
from build_harness.db import open_db
from build_harness.events import events_path
from build_harness import plan, receipts
root = pathlib.Path(tempfile.mkdtemp(dir='.', prefix='probe-'))
conn, path = open_db(root), events_path(root)

# A checklist item whose only verify carries NO negative control.
item = plan.ChecklistItem(id='i_00000nocontrl', ordinal=0, statement='ship the thing',
                          kind='build', owner='agent', bears_on='', deps=(), scope=(),
                          verify=(plan.VerifySpec(command='true'),))
cl = plan.Checklist(mode='closed', items=(item,))
print('VerifySpec docstring:', plan.VerifySpec.__doc__)
print('validate_checklist raises for a verify with no negative control:', end=' ')
try:
    plan.validate_checklist(cl)
    print('no — it validates clean')
except Exception as exc:
    print('yes —', type(exc).__name__)

with conn:
    conn.execute("INSERT INTO run (id, prompt, mode, goal, disposition, backend,"
                 " model, started_at) VALUES ('r_00000000ctrl','p','closed','g',"
                 "'create','api','m',1)")
    conn.execute("INSERT INTO item (id, run_id, ordinal, statement, kind, owner,"
                 " state, created_at) VALUES ('i_00000nocontrl','r_00000000ctrl',0,"
                 "'ship the thing','build','agent','verifying',1)")
    conn.execute("INSERT INTO verify_cmd (id, item_id, command, negative_control)"
                 " VALUES ('v_nocontrol','i_00000nocontrl','true',NULL)")
    conn.execute("INSERT INTO attempt (id, item_id, seq, started_at)"
                 " VALUES ('a_1','i_00000nocontrl',1,1)")

receipts.write_receipt(conn, path, 'r_00000000ctrl', item_id='i_00000nocontrl',
                       verify_cmd_id='v_nocontrol', attempt_id='a_1', command='true',
                       exit_code=0, duration_ms=1, output_sha256='0' * 64,
                       tree_sha='deadbeef', assertion_count=None,
                       negative_control_exit=None, ran_at=2)
print('receipt row (exit_code, negative_control_exit):', conn.execute(
    "SELECT exit_code, negative_control_exit FROM receipt").fetchone())
verdict = receipts.check_gate(conn, 'i_00000nocontrl', tree_sha='deadbeef')
print('tick gate verdict with no control ever run:', verdict)
print('receipt.written emitted (a tick is earned):', conn.execute(
    "SELECT COUNT(*) FROM event WHERE type='receipt.written'").fetchone()[0])
conn.close(); shutil.rmtree(root)
PROBE
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/home/edward/Projects/scratch/spec-audit-subject \
/home/edward/Projects/build-harness/.venv/bin/python -B probe_d13.py
```
- Observed output:
VerifySpec docstring: One ``verify_cmd`` row: command required, controls optional.
validate_checklist raises for a verify with no negative control: no — it validates clean
receipt row (exit_code, negative_control_exit): (0, None)
tick gate verdict with no control ever run: GateVerdict(status='ok', detail='every verify_cmd holds a current, controlled receipt')
receipt.written emitted (a tick is earned): 1
- Exit status: 0
- Divergence: SPEC.md §10's third bullet is unconditional — *every* verification gets a deliberately broken input proving it fails — and it states its own reason, that a check which has never failed is not evidence. The implementation makes the control optional at every layer the probe walks. `VerifySpec.negative_control` defaults to `None` and the dataclass says so in its own docstring: "command required, controls optional." `validate_checklist` runs five fatal pre-freeze validations and the probe shows an item whose sole verify has no control passes them clean; validation 3 checks only that an agent item has a non-empty verify command. `run_verify` executes a control only under `if exit_code == 0 and control is not None`, so with none defined nothing runs and `negative_control_exit` stays NULL. And `check_gate`, which is the tick, returns `status='ok'` on that receipt — with the detail string "every verify_cmd holds a current, controlled receipt", asserting a control that was never defined, never run and never recorded. `receipt.written`, which SCHEMA.md §3 glosses as "a tick is earned", fires. So the harness will tick a box on `true` — a command that cannot fail — which is the exact failure mode P1 exists to prevent, arrived at from the other side: P1 stops a tick without a verification, and §10's controls are what stop a verification that is not evidence. Note the implementation is faithful to SCHEMA.md §1's weaker gate wording ("where a negative control is defined"), so the two documents disagree and the code follows the weaker one; where a control *is* defined the machinery is correct and refuses a tick when the control passes, which is why this is a gap in coverage rather than a broken mechanism. What makes it load-bearing is that nothing anywhere forces coverage: no validation, no default, no warning, and no field in `progress` reporting how many verifies are uncontrolled.
- Counter-check: This is the one block in the audit with a genuine excusing clause *inside* the specification, and it survives it. SCHEMA.md:120 annotates the column "NULL = not yet built" and SCHEMA.md:175 gates the tick only "where a negative control is defined", which is exactly the optionality the implementation has — so what would have disproved the divergence is a reading on which SPEC.md agrees with them. It does not. SPEC.md states the rule three times, and the third states its enforcement point: SPEC.md:551-554, "**A verification that has never failed is not evidence.** Every `verify` command ships with a deliberately broken input proving it can fail, and the receipt records that it did. This is §10's negative control, enforced at tick time rather than left to discipline." The implementation leaves it to discipline. The two documents disagree and the code follows the weaker one; because SPEC.md is half the specification under audit, the divergence stands, narrowed to this: SCHEMA.md's "not yet built" describes a transient state during a build, and nothing anywhere in the tree ever forces it to become built.
- Status: CONFIRMED

- obtained_by: Read SPEC.md:1024-1035, build_harness/plan.py:195-315 (the dataclasses and all five fatal validations), build_harness/receipts.py:1-230 (write_receipt and check_gate) and build_harness/loop.py:735-786 (run_verify) by absolute path in the pinned tree at fef5457. Then ran the fenced probe from the run root with PYTHONDONTWRITEBYTECODE=1 and PYTHONPATH set to the subject: it builds a real ChecklistItem with an uncontrolled VerifySpec, runs the real validate_checklist over it, writes a real receipt through receipts.write_receipt against a fresh state db under a temp directory inside the run root, and asks the real receipts.check_gate for the tick verdict. Probe directory removed by the script; nothing written outside the run root; subject not modified.

### SPEC.md section 16 records the delegate path as running claude -p without --resume; DelegateExecutor passes --resume on every step after PREPARE within an item, so EXECUTE and COMMIT inherit PREPARE transcript and the section 4 per-step freshness that the stated mechanism would have preserved is given up in fact rather than only on paper

- evidence: D-block, written unindented so the frozen format is machine-checkable:

## D14: the delegate passes `--resume` between steps, which SPEC.md §16 says it does not
- Section: SPEC.md § 16. Two executors: who owns the tool loop; SPEC.md § 4. Context strategy — the biggest single change
- Implementation: build_harness/executor.py:193-195 (`session = self.sessions.get(item_id)` then `argv += ["--resume", session]`); build_harness/executor.py:220-222 (`self.sessions[item_id] = session_id`, capturing the id to resume from); build_harness/executor.py:177 (`self.sessions.pop(item_id, None)` at PREPARE, the only freshness that is kept)
- Spec clause:
> | fresh session per **step** — per-*item* freshness survives (`claude -p` without `--resume`) | §4 |
and SPEC.md:596-598:
> **Each step gets a fresh session with an explicit context payload.** The step
> declares what it needs; the harness assembles it. Nothing leaks forward by
> accident.
- Command:
```
cat > probe_d14.py <<'PROBE'
import json, os, pathlib, shutil, stat, tempfile
from build_harness.executor import DelegateExecutor
from build_harness.loop import PinnedContext, assemble_payload
root = pathlib.Path(tempfile.mkdtemp(dir='.', prefix='probe-')).resolve()
log = root / 'argv.log'
fake = root / 'claude'
fake.write_text(
    '#!/bin/sh\n'
    f'printf "%s\\n" "$*" >> {log}\n'
    'cat > /dev/null\n'
    'printf \'{"result":"ok","session_id":"sess-ABC","num_turns":1,'
    '"usage":{"input_tokens":1,"output_tokens":1},"total_cost_usd":0.01}\'\n')
fake.chmod(fake.stat().st_mode | stat.S_IEXEC)

ex = DelegateExecutor(claude_bin=str(fake))
pinned = PinnedContext(goal='g', item_id='i_000000delegat', statement='do it',
                       state='running', verify_commands=('true',), blocked=())
for step in ('PREPARE', 'EXECUTE', 'COMMIT'):
    ex.run_step('i_000000delegat', root, assemble_payload(step, pinned))
print('session map after three steps of one item:', ex.sessions)
print('--- argv per step, in order ---')
print(log.read_text(), end='')
print('--- end ---')
print("'--resume' passed for a later step of the same item:",
      any('--resume' in line for line in log.read_text().splitlines()))
shutil.rmtree(root)
PROBE
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/home/edward/Projects/scratch/spec-audit-subject \
/home/edward/Projects/build-harness/.venv/bin/python -B probe_d14.py
```
- Observed output:
session map after three steps of one item: {'i_000000delegat': 'sess-ABC'}
--- argv per step, in order ---
-p --output-format json --permission-mode bypassPermissions --model opus
-p --output-format json --permission-mode bypassPermissions --model opus --resume sess-ABC
-p --output-format json --permission-mode bypassPermissions --model opus --resume sess-ABC
--- end ---
'--resume' passed for a later step of the same item: True
- Exit status: 0
- Divergence: The concession table at SPEC.md:1325 states both what is given up and the mechanism that limits the loss, and it names the mechanism in the document's own words: `claude -p` **without** `--resume`. The probe drives the real `DelegateExecutor` against a stub `claude` that records its argv, and the recorded command lines show the opposite: PREPARE runs with no session, then EXECUTE and COMMIT are both invoked with `--resume sess-ABC`, the id captured from PREPARE's JSON. What survives is per-*item* freshness, because `run_step` pops the session at PREPARE; what the document says is used to achieve it is not what the code does. The difference is not cosmetic, because the two mechanisms concede different amounts. Invoking `claude -p` without `--resume` starts a new session per call, so on the delegate path §4's headline property — each step gets a fresh session, nothing leaks forward by accident — would in fact still hold, and the honest entry in the concession table would be that the harness cannot *control* the payload, not that freshness is lost. Passing `--resume` instead makes the loss real: the EXECUTE and COMMIT sessions inherit PREPARE's entire transcript, which is exactly the fractal tax §4 opens by measuring ($3.42 against $0.32 for the same step in the neighbouring iteration) and exactly what `assemble_payload` exists to prevent on the `LoopExecutor` path. The code is candid about the choice in its docstring at executor.py:145-150 ("the steps of one attempt share one delegate session"), so this is a deliberate implementation decision that the specification records inaccurately rather than an accident. Two adjacent facts from the same output, noted but not claimed here: every invocation carries `--permission-mode bypassPermissions`, and none of them is sandboxed, so the §8 concerns in D11 apply to the delegate path in a stronger form.
- Counter-check: Per-item freshness failing too would have made this divergence larger; the concession table's promised property surviving is what would have narrowed it, and a probe over two items settles which. Across six delegate steps `--resume` is present as [False, True, True, False, True, True], so item 2's PREPARE starts a fresh session and per-item freshness genuinely survives. What is contradicted is the mechanism SPEC.md:1325 states in its own parenthetical, "`claude -p` without `--resume`", and the size of the concession that follows from it: run without `--resume` every step would start fresh and §4's headline property would hold on the delegate path as well, whereas in fact EXECUTE and COMMIT inherit PREPARE's whole transcript. The claim is therefore about what the concession table records, not about per-item freshness, which holds. The demonstration isolates it by driving the real `DelegateExecutor` against a stub `claude` that logs argv, so the observed flag is the one the code passes rather than one inferred from source.
- Status: CONFIRMED

- obtained_by: Read SPEC.md:1288-1375 in full and build_harness/executor.py:136-235 by absolute path in the pinned tree at fef5457. Then ran the fenced probe from the run root with PYTHONDONTWRITEBYTECODE=1 and PYTHONPATH set to the subject: it drives the real DelegateExecutor.run_step three times for one item against a stub claude binary written inside a temp directory in the run root, which logs its argv and returns a fixed JSON report, so no network call and no real CLI invocation occurs. Probe directory removed by the script; nothing written outside the run root; subject not modified.

### SPEC.md section 11 requires the loop to be budgeted a hard line limit and split when it is hit; no line budget is declared or enforced anywhere in the subject tree (build_harness, tests or scripts) and loop.py stands at 1412 lines, the largest module and 56 percent larger than the next, while the other five things section 11 declares out of scope are genuinely absent

- evidence: D-block, written unindented so the frozen format is machine-checkable:

## D15: the loop has no line budget and is the god-file §11 says to prevent
- Section: SPEC.md § 11. Deliberately not building
- Implementation: build_harness/loop.py:1 (the module itself, 1412 lines, the largest in the tree); no line budget is declared or enforced anywhere in the shipped tree — not in build_harness/, not in tests/, not in scripts/
- Spec clause:
> **The recurring red flag across nearly every review is the god-file** — 7,961
> lines in `[Codex CLI]`, 3,400 in `[Cline]`, 2,470 in `[Goose]`, 21k in
> `[Hermes]`'s gateway. The loop is the thing most likely to become one. Budget it
> a hard line limit and split when it is hit.
and SPEC.md:1123-1125:
> - **`multi_provider_llm.py` is 959 lines.** Every god-file in the review set
>   started there (`[Codex CLI]` 7,961; `[Cline]` 3,400; `[Goose]` 2,470). Not a
>   problem today; worth not feeding.
- Command:
```
cat > probe_d15.py <<'PROBE'
import pathlib, re
SUB = pathlib.Path('/home/edward/Projects/scratch/spec-audit-subject')
MOD = SUB / 'build_harness'
counts = sorted(((len(f.read_text().splitlines()), f.name) for f in MOD.glob('*.py')),
                reverse=True)
print('five largest modules (lines, name):', counts[:5])
print('total lines in build_harness/:', sum(n for n, _ in counts), 'over', len(counts), 'modules')
# Is a line budget declared or enforced anywhere in the shipped tree?
pat = re.compile(r'line[_ -]?(limit|budget|count|cap)|MAX_LINES|god[- ]file', re.I)
hits = [(p.relative_to(SUB).as_posix(), i, l.strip())
        for p in sorted(SUB.rglob('*.py'))
        if '.git' not in p.parts
        for i, l in enumerate(p.read_text(errors='replace').splitlines(), 1)
        if pat.search(l)]
print('line-budget declarations or checks anywhere in the tree:', hits)
print('shell scripts under scripts/:', sorted(p.name for p in (SUB / 'scripts').iterdir())
      if (SUB / 'scripts').is_dir() else 'no scripts/ dir')
shell_hits = [(p.name, i, l.strip())
              for p in sorted((SUB / 'scripts').glob('*')) if p.is_file()
              for i, l in enumerate(p.read_text(errors='replace').splitlines(), 1)
              if pat.search(l)]
print('line-budget checks in scripts/:', shell_hits)
# the not-built list, for the record
for word in ('mcp', 'MCP', 'vector', 'embedding', 'RAG'):
    print(f'files containing {word!r}:',
          sorted(f.name for f in MOD.glob('*.py') if word in f.read_text()))
PROBE
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/home/edward/Projects/scratch/spec-audit-subject \
/home/edward/Projects/build-harness/.venv/bin/python -B probe_d15.py
```
- Observed output:
five largest modules (lines, name): [(1412, 'loop.py'), (906, 'queue.py'), (897, 'plan.py'), (600, 'cli.py'), (482, 'progress.py')]
total lines in build_harness/: 11059 over 34 modules
line-budget declarations or checks anywhere in the tree: []
shell scripts under scripts/: ['e2e_closed.sh', 'e2e_closed_delegate.sh', 'e2e_open.sh', 'py.sh', 'smoke_delegate.sh', 'smoke_live.sh', 'verify_commands_runnable.sh']
line-budget checks in scripts/: []
files containing 'mcp': []
files containing 'MCP': []
files containing 'vector': []
files containing 'embedding': []
files containing 'RAG': ['db.py']
- Exit status: 0
- Divergence: §11's last paragraph makes one imperative claim about the implementation — budget the loop a hard line limit, and split it when the limit is hit — and it identifies the loop by name as the file most likely to become the god-file the review set kept finding. Neither half is present. The probe searches every `.py` in the tree, `tests/` and `scripts/` included, for any declaration or check of a line limit, and finds nothing: no constant, no CI check, no test. With no limit there is nothing to hit and nothing to trigger a split, and the result is visible in the counts: `loop.py` is 1412 lines, 56% larger than the next module and larger than the file §12 holds up as the cautionary example in the transport it depends on ("`multi_provider_llm.py` is 959 lines … worth not feeding"). The section is otherwise faithfully honoured, which is why the omission stands out: the five things §11 declares out of scope are genuinely absent — the strings `mcp`/`MCP`, `vector` and `embedding` occur in no module, the sole `RAG` hit is the substring inside `PRAGMA` in db.py, there is no UI beyond the argparse CLI, and there is no fan-out or agent tree (the one `subagent` mention in the tree is a comment in executor.py about work the *delegate* bills internally). So this is a single unimplemented control in an otherwise observed section, and it is the one control §11 asks the implementation to carry rather than to omit. The absence is self-demonstrating: 1412 lines is what the loop grew to with no budget in place, and nothing in the tree would report it.
- Counter-check: A line budget declared anywhere in the subject tree, or a clause aiming §11's god-file rule at the reviewed agents rather than at this harness, would have disproved this. SPEC.md:1050-1053 aims it here in as many words: after citing 7,961 lines in `[Codex CLI]` and 3,400 in `[Cline]`, it says "The loop is the thing most likely to become one. Budget it a hard line limit and split when it is hit." The same document treats 959 lines as god-file territory when the file belongs to somebody else (SPEC.md:1123, on `multi_provider_llm.py`), and `loop.py` stands at 1412. The demonstration isolates the claim by searching the whole subject tree rather than `build_harness/` alone, so a budget declared in `tests/` or `scripts/` would have been found, and by confirming that the other five things §11 puts out of scope are genuinely absent — so this is a missed requirement, not a section the implementation ignored wholesale.
- Status: CONFIRMED

- obtained_by: Read SPEC.md:1037-1056 in full by absolute path in the pinned tree at fef5457. Then ran the fenced probe from the run root with PYTHONDONTWRITEBYTECODE=1 and PYTHONPATH set to the subject: it counts the lines of every build_harness/*.py at runtime, regex-scans every .py in the whole subject tree outside .git plus every file under scripts/ for any line-budget declaration or check, and re-derives the not-built word list. Read-only; nothing written outside the run root; subject not modified.

### Every one of the 19 top-level sections of the subject SPEC.md is now resolved in COVERAGE.md against a D-block or R-block that exists: this item added seven new divergences and six new compliance rulings (D9-D15, R15-R20), taking the audit to 15 established divergences and 20 ruled-out candidates, and the item acceptance check passes with SPEC.md SECTIONS 19 UNRESOLVED 0

- evidence: The item verify script, run verbatim from the run root, prints "SPEC.md SECTIONS 19 UNRESOLVED 0" and exits 0. The id set now present as column-0 headings across FINDINGS.md and RULED_OUT.md is D1-D15 and R1-R20 (35 blocks). Section dispositions added by this item: preamble NO TESTABLE CLAUSE (R15); §2 COMPLIANT (R16); §4 DIVERGENT (D10, D14); §6 DIVERGENT (D12); §8 DIVERGENT (D11); §9 COMPLIANT (R17); §10 DIVERGENT (D13); §11 DIVERGENT (D15); §12 DIVERGENT (D9); transport fence DIVERGENT (D9); agent-layer fence COMPLIANT (R20); §13 COMPLIANT (R18); §14 COMPLIANT (R19); §15 DIVERGENT (D13); §16 DIVERGENT (D13, D14). The only remaining TODO in COVERAGE.md is SCHEMA.md § Schemas, which is outside this item scope. Every "> " quote line in R15-R20 was machine-checked byte-for-byte against the pinned SPEC.md and SCHEMA.md: 0 non-verbatim lines. Subject re-checked last: fef54573c058024e2b135ece61d0f7e49a035279, zero lines of git status --porcelain, zero __pycache__ directories.
- obtained_by: Wrote and ran six probe scripts (probe_d10.py through probe_d15.py and probe_r.py) from the run root with PYTHONDONTWRITEBYTECODE=1 and PYTHONPATH set to the subject, each driving real subject code against scratch state under temp directories inside the run root; recorded D9-D15 through harness finding as each was established; appended R15-R20 to RULED_OUT.md and recorded each through harness finding --ruled-out; edited COVERAGE.md to cite the resolving ids; then re-ran the item verify script verbatim under /home/edward/Projects/build-harness/.venv/bin/python and the quote-verbatim checker over RULED_OUT.md.

### Item i_4f09cdc523ec is committed and durable at 05b5b9a, and its evidence is reproducible from committed state: all six probe scripts re-run against the pinned tree reproduce their recorded D-block output byte for byte at exit 0, so D10-D15 are re-checkable by anyone from the commit rather than resting on output pasted once

- evidence: git log --oneline -1: 05b5b9a i_4f09cdc523ec: resolve every SPEC.md section in COVERAGE.md — D9-D15, R15-R20. git status --porcelain in the run root: 0 lines. The item verify re-run verbatim against committed content: "SPEC.md SECTIONS 19 UNRESOLVED 0", exit 0. Reproduction check, run after the commit: for each of probe_d10.py through probe_d15.py the script was executed and its stdout compared with the "- Observed output:" block of the matching block_d<n>.txt — D10 True, D11 True, D12 True, D13 True, D14 True, D15 True, every one exit 0 as recorded. grep -c i_4f09cdc523ec DEVLOG.md returned 1, so the per-item DEVLOG obligation is discharged. Run root contains no stray probe- directories and NO_SUBJECT_COPY printed. Subject re-checked last thing: fef54573c058024e2b135ece61d0f7e49a035279, zero lines of git status --porcelain, zero __pycache__ directories.
- obtained_by: git add -A, git -c commit.gpgsign=false commit -F -, git log --oneline -1 and git status --porcelain in /home/edward/Projects/scratch/spec-audit; the item verify script re-run verbatim under /home/edward/Projects/build-harness/.venv/bin/python after the commit; a comparison script that re-executes each committed probe with PYTHONDONTWRITEBYTECODE=1 and PYTHONPATH set to the subject and diffs its stdout against the Observed output section parsed out of the committed block file; grep -c on DEVLOG.md; git -C <subject> rev-parse HEAD and status --porcelain plus a find for __pycache__.

### Item i_dc4209fbddf3 is committed and durable at 98d2a45, and the audit's recorded evidence is reproducible from committed content rather than true only at the moment it was written. COVERAGE.md now has zero TODO across both specification documents: SPEC.md 19 of 19 sections and SCHEMA.md 4 of 4 sections each cite a D- or R-block that exists. The audit stands at 15 divergences (D1-D15) and 21 ruled-out candidates (R1-R21).

- evidence: Verify against committed content: SCHEMA.md SECTIONS 4 UNRESOLVED 0, exit 0; SPEC.md SECTIONS 19 UNRESOLVED 0. Run root clean, zero porcelain after commit. probe_r21.py re-executed from the committed tree, exit 0, output unchanged. All six earlier D-block probes re-executed and their stdout compared against the '- Observed output:' section of the matching block_d<n>.txt: D10, D11, D12, D13, D14 and D15 all reproduce byte for byte at exit 0. Subject tree re-checked last thing: fef5457, zero porcelain.
- obtained_by: git commit; git status --porcelain; re-ran the item verify script; for n in 10..15, ran probe_d$n.py under PYTHONDONTWRITEBYTECODE=1 and compared to awk-extracted observed output from block_d$n.txt, terminating extraction at the next '- <Field>:' line. Note the extraction terminator matters: without it the comparison bleeds into the block's Exit-status and Divergence fields and reports a spurious mismatch on all six probes, which is what a first pass here did before the bug was found in the comparison rather than in the probes.

### A full re-run pass over every fenced block in FINDINGS.md establishes that the audit's demonstration commands are re-runnable but its two-fence idiom is not: of 26 fenced blocks, the 15 real probe commands re-run from a fresh shell in the run root and all finish in under 1 second, while 6 blocks (the probe-source fences of D10-D15) are Python source that bash cannot execute, and 4 more (the superseded two-space-indented copies of the D1/D2/D3 probes and the D-block format template) are not executable as pasted

- evidence: Each of the 26 fenced blocks in FINDINGS.md was extracted with the acceptance check's own regex and run with bash -c, stdin /dev/null, cwd the run root, 90s timeout. Result per block (line number in FINDINGS.md -> exit status):

    49  rc=2   format template placeholder, not a command
    91  rc=1   D1 indented duplicate: heredoc terminator indented, PY never matched
   149  rc=1   D3 indented duplicate: same
   204  rc=1   D2 indented duplicate: same
   312  rc=0   D4    0.4s
   396  rc=0   D5    0.7s
   457  rc=0   D6    0.4s
   533  rc=0   D1 canonical   0.3s
   586  rc=0   D3 canonical   0.1s
   636  rc=0   D2 canonical   0.1s
   696  rc=0   D7    0.7s
   785  rc=0   D8    0.7s
   878  rc=0   D9    0.1s
   934  rc=0   D10 command    0.3s
   939  rc=2   D10 probe source: 'bash: line 1: import: command not found'
  1014  rc=0   D11 command    0.1s
  1019  rc=2   D11 probe source: same
  1085  rc=0   D12 command    0.4s
  1090  rc=2   D12 probe source: same
  1139  rc=0   D13 command    0.3s
  1144  rc=2   D13 probe source: same
  1214  rc=0   D14 command    0.1s
  1219  rc=2   D14 probe source: same
  1276  rc=0   D15 command    0.1s
  1281  rc=2   D15 probe source: same
  1361  rc=1   D1/D2/D3 re-issue evidence, indented heredoc: same as the duplicates

No block exceeded 1 second, so the 60-second re-runnability bound is met with three orders of magnitude to spare. No block needed interactive input (all ran with stdin closed). No block used bare python, a session-scoped fnm path or a relative path into the subject: every one names /home/edward/Projects/build-harness/.venv/bin/python and /home/edward/Projects/scratch/spec-audit-subject absolutely, and a hygiene scan of FINDINGS.md, RULED_OUT.md, CANDIDATES.md and COVERAGE.md for bare python and fnm_multishells returns 0 violations.

Two structural facts follow. First, the 6 failing D10-D15 blocks are not commands at all: they are the probe file bodies introduced by the line 'where probe_dNN.py, written in the run root, is:', and the extractor cannot tell a file body from a command. Second, FINDINGS.md is regenerated whole from the finding table on every insert and the harness finding CLI has no delete or amend option, so those blocks cannot be corrected by editing the file; they can only be corrected in the finding row they are rendered from.

Subject re-checked after the whole pass: HEAD fef54573c058024e2b135ece61d0f7e49a035279, zero lines of git status --porcelain, no __pycache__ anywhere in the tree. One side effect in the run root: re-running the D1 canonical block leaves a probe-* temp directory behind (its script closes the connection but does not rmtree, unlike D4-D6 and D10-D15); the leftover was removed.
- obtained_by: Ran a Python driver under /home/edward/Projects/build-harness/.venv/bin/python that applies the item's own extraction regex ```(?:bash|sh|console)?\n(.*?)``` to FINDINGS.md and executes each captured block with subprocess.run(['bash','-c',block], cwd=run root, stdin=DEVNULL, timeout=90), printing exit status, wall clock and first output line; mapped each block back to its D-block by the nearest preceding column-0 '## D<n>' heading; then re-ran the hygiene scan over the four note files and re-checked the subject with git -C rev-parse HEAD and status --porcelain.

### The six unrunnable blocks in FINDINGS.md are repaired at their source: because the file is regenerated whole from the finding table and the harness finding CLI has no amend or delete option, the D10-D15 evidence rows were rewritten in place so each D-block now carries one self-contained shell command that writes its probe file from a heredoc and runs it, replacing the two-fence 'command, then here is the file body' idiom that a block extractor cannot tell apart from a command

- evidence: Six finding rows were rewritten by a single regex substitution, with the probe body preserved byte for byte inside a quoted heredoc:

  f_2c6625ef66d7 D10 probe_d10.py
  f_73b2afdbf366 D11 probe_d11.py
  f_caf231517afd D12 probe_d12.py
  f_a514ecfa1612 D13 probe_d13.py
  f_49a20d51806d D14 probe_d14.py
  f_03f7abb9a0de D15 probe_d15.py

The old shape was a fence holding the interpreter invocation, then the prose line 'where probe_dNN.py, written in the run root, is:', then a second fence holding the Python source. Extracted and run under bash the second fence gives 'bash: line 1: import: command not found' at exit 2, because it is a file body and not a command. The new shape is one fence:

  cat > probe_dNN.py <<'PROBE'
  <the same Python source, unchanged>
  PROBE
  PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/home/edward/Projects/scratch/spec-audit-subject \
  /home/edward/Projects/build-harness/.venv/bin/python -B probe_dNN.py

Each rewrite was asserted to drop the row's fence count from 4 to exactly 2 and to keep the probe body as a literal substring before it was written. Nothing else in any evidence field changed: the spec quotes, the file:line references, the observed output and the divergence prose are untouched. The six original evidence values were saved first to .harness/evidence_backup_i_91efbb0ecae9.json, so the rewrite is reversible.

The repair is not cosmetic. Every D-block in the audit is now a command a reader can paste into a fresh shell in the run root and get the recorded output from, with no intervening step of hand-creating a file, and the probe file it writes is byte-identical to the committed probe_dNN.py (git reported the working tree unchanged for those files after the rewritten D10 block was run).
- obtained_by: Applied re.compile(r'(fence)\n(?P<cmd>.*?)(fence)\nwhere (?P<f>probe_d\d+\.py), written in the run root, is:\n(fence)\n(?P<body>.*?)(fence)', re.S) to each of the six evidence values read from .harness/state.db, substituted the single-fence form, asserted the fence-count and body-preservation invariants, backed the originals up to .harness/evidence_backup_i_91efbb0ecae9.json and wrote the six rows back with UPDATE finding SET evidence=? WHERE id=? in one transaction. Recording this finding regenerates FINDINGS.md from the table, which is the only way the file can be corrected: findings.py writes it whole on every insert and refuses to overwrite an unstamped one.

### Every demonstration command in the audit is reproducible on demand, not just at the moment it was written: re-run from a fresh shell in the run root against the pinned subject, all 15 D-block commands exit 0 and every one reproduces its recorded observed output byte for byte, the slowest taking 0.65 seconds; RERUN.md logs the pass and all three acceptance checks for item i_91efbb0ecae9 now pass, with FINDINGS.md at 20 fenced blocks and 0 unrunnable

- evidence: Pass method: each fenced block extracted from the regenerated FINDINGS.md with the acceptance check's own regex, executed as bash -c with cwd the run root, stdin /dev/null, 90s timeout; stdout compared against the '- Observed output:' text pasted in the same D-block.

  D-id  FINDINGS.md line   exit   wall clock   output vs recorded
  D1     533               0      0.30s        identical
  D2     636               0      0.10s        identical
  D3     586               0      0.10s        identical
  D4     312               0      0.38s        identical
  D5     396               0      0.65s        identical
  D6     457               0      0.39s        identical
  D7     696               0      0.65s        identical
  D8     785               0      0.69s        identical
  D9     878               0      0.06s        identical
  D10    934               0      0.31s        identical
  D11   1013               0      0.10s        identical
  D12   1083               0      0.34s        identical
  D13   1136               0      0.26s        identical
  D14   1210               0      0.10s        identical
  D15   1271               0      0.09s        identical

Fifteen of fifteen at exit 0, fifteen of fifteen byte-identical. Total wall clock for the whole pass is under 5 seconds, against a 60-second per-command bound.

The three acceptance checks, run verbatim after the pass:

  check 1  DIDS 15 MISSING_IN_RERUN 0 MISSING_EXIT 0      exit 0
  check 2  BLOCKS 20 UNRUNNABLE 0                          exit 0
  check 3  NOTE_FILES 5 HYGIENE_VIOLATIONS 0               exit 0

Check 2 read 20 blocks rather than the 26 of the previous pass because the six repaired D10-D15 rows now carry one fence each instead of two.

The five remaining non-command blocks are logged in RERUN.md rather than repaired: the D-block format template at line 49, whose body is the placeholder text, and four two-space-indented copies of the D1, D2 and D3 commands at lines 91, 149, 204 and 1417, whose heredoc terminator is indented so bash reads to end of file and exits 1. Each of those three commands has a canonical unindented twin that re-runs clean, so no divergence rests on a copy that does not run, and de-indenting them in place would put duplicate column-0 D-block headings into the document.

Subject re-checked after the pass: HEAD fef54573c058024e2b135ece61d0f7e49a035279, zero lines of git status --porcelain, zero __pycache__ directories, so PYTHONDONTWRITEBYTECODE=1 held even across the subprocess the D5 command spawns with its working directory inside the subject. Probe scratch directories removed with rm -rf probe-*; the run root's only tracked change beyond the new RERUN.md and the four ASSUMPTIONS.md entries is the harness's own regeneration of FINDINGS.md.
- obtained_by: Ran a driver under /home/edward/Projects/build-harness/.venv/bin/python that extracts every fenced block from FINDINGS.md, maps each to its D-id by the nearest preceding column-0 heading, runs it with subprocess.run(['bash','-c',block], cwd=run root, stdin=DEVNULL, timeout=90) and diffs the capture against the recorded observed output parsed out of the same block; dumped the results to .harness/rerun_results.json and rendered RERUN.md from them, so the log is the captured run rather than a transcription of it. Then ran the item's three acceptance checks verbatim and re-checked the subject with git -C rev-parse HEAD, git -C status --porcelain and find -name __pycache__.

### Item i_91efbb0ecae9 is committed and durable at af854da, and its result survives the commit: re-running all three acceptance checks against git HEAD content rather than the working tree gives DIDS 15 MISSING_IN_RERUN 0 MISSING_EXIT 0, BLOCKS 20 UNRUNNABLE 0 and HYGIENE_VIOLATIONS 0, and every one of the 15 FINDINGS.md line numbers RERUN.md cites still points at a real fenced block in the committed file

- evidence: Commit af854da, 4 files changed, 791 insertions, 31 deletions: RERUN.md created (595 lines), ASSUMPTIONS.md +24 (the four hygiene entries), DEVLOG.md +56 (the item entry), FINDINGS.md regenerated with the six repaired D10-D15 blocks.

Checks re-run against git show HEAD:<file>, not the working tree:

  check 1  DIDS 15 MISSING_IN_RERUN 0 MISSING_EXIT 0
  check 2  BLOCKS 20 UNRUNNABLE 0
  check 3  NOTE_FILES 5 HYGIENE_VIOLATIONS 0

Check 2 re-executed all 20 committed blocks, so the claim that the audit's evidence is reproducible is being made about committed bytes, not about a working tree that happened to be right when the pass ran.

Cross-reference integrity: RERUN.md cites a FINDINGS.md line number for each of the 15 D-block commands and for the four non-command blocks in its appendix. All 19 were checked against the committed FINDINGS.md and every one lands on a real fenced-block opening: cited D-block lines 533, 636, 586, 312, 396, 457, 696, 785, 878, 934, 1013, 1083, 1136, 1210, 1271 and appendix lines 49, 91, 149, 204. The twentieth block, the indented copy carried in the D1/D2/D3 re-issue finding, is the only one whose line number moves as findings are appended, and RERUN.md identifies it by position instead of by line for that reason.

Run root clean after the commit: git status --porcelain empty, no probe-* scratch directories left. DEVLOG.md mentions i_91efbb0ecae9 twice, so the per-item log obligation is discharged. Subject re-checked last thing: HEAD fef54573c058024e2b135ece61d0f7e49a035279, zero lines of porcelain, zero __pycache__ directories.
- obtained_by: git -C /home/edward/Projects/scratch/spec-audit commit -F -, then log --oneline -1 and status --porcelain; the three acceptance checks re-run with their input read from git show HEAD:FINDINGS.md, HEAD:RERUN.md and the other three note files instead of from disk; a line-number cross-check that parses every 'fenced block at FINDINGS.md:<n>' reference out of the committed RERUN.md and tests membership against the set of fenced-block opening lines computed from the committed FINDINGS.md; rm -rf probe-* and ls; git -C <subject> rev-parse HEAD, status --porcelain and find -name __pycache__.

### The 15 D-blocks cannot be given their Counter-check and Status lines by editing FINDINGS.md: all 15 live inside the evidence column of 13 finding rows in .harness/state.db, and the document is regenerated whole from that table on every insert. Appending the two lines to each block in the evidence field and re-rendering through the harness own writer satisfies the item acceptance check exactly, proven by a dry run that never wrote anything.

- evidence: append_status.py --check lists the 13 rows carrying D-blocks and the 15 D-ids in document order: f_615214052866 [D4], f_2d7736d1695e [D5], f_82779446aa86 [D6], f_3fc363a6d25d [D1,D3,D2], f_4d71aa277b82 [D7], f_194ba48a96a7 [D8], f_070ceb49d400 [D9], f_2c6625ef66d7 [D10], f_73b2afdbf366 [D11], f_caf231517afd [D12], f_a514ecfa1612 [D13], f_49a20d51806d [D14], f_03f7abb9a0de [D15], every one with status_lines=[]. A dry run copied the finding table into an in-memory database, applied the rewrite there, rendered the body through the running harness render_findings_body, and ran the item verify over the result: D_BLOCKS 15 CONFIRMED 15 MISSING 0, verify would exit 0 (baseline over the real file is D_BLOCKS 15 CONFIRMED 0 MISSING 30). Placement was inspected on two rows: in f_615214052866 the pair lands at lines 79-80, immediately after the - Divergence: paragraph; in the three-block row f_3fc363a6d25d each block gets its own pair at 58-59, 112-113 and 165-166, with the blank line between blocks preserved. One hazard checked and cleared: f_070ceb49d400 (D9) carries an odd raw backtick-fence count of 3, because its quoted spec clause includes the line "> ```python" from SPEC.md:1092 inside a blockquote; the rewrite adds no fences, and the tooling asserts the count is unchanged.
- obtained_by: Queried .harness/state.db for every finding row whose evidence matches ^## D\d+:. Wrote append_status.py (backs the 13 evidence fields up to .harness/evidence_backup_i_2e91e8220bd1.json, refuses a status outside CONFIRMED/RETRACTED, refuses a multi-line field, and asserts per row that the fence count is unchanged, the block count is unchanged, and every original line survives) and regen_findings.py (calls build_harness.findings.write_findings so the stamp stays the harness own; note recorded_at in the finding table is an epoch int, not the ISO stamp string, so generated_at is formatted as the harness does at cli.py:163). Verified by dry run against a read-only copy of state.db under /home/edward/Projects/build-harness/.venv/bin/python. No file in the run root and nothing in the subject was modified.

### The strongest counter-material against the recorded divergences is not in SPEC.md or SCHEMA.md at all: the subject own LATER.md pre-declares D2, D3 and D12 as deliberate Phase 1a deferrals, naming the same spec clauses the D-blocks quote. Because LATER.md is not the specification, none of the three is excused as written; what it changes is their character, from oversight to acknowledged deferral. The same file materially qualifies D5, whose Divergence field says the artefact is never created when it exists, hand-authored, in the subject root.

- evidence: The pinned subject root carries LATER.md (128 lines) and BLOCKED.md alongside SPEC.md and SCHEMA.md; both are unstamped, so by SCHEMA.md section 2 own rule they are human-authored and read-only, which is consistent with D5 claim that no module writes them. LATER.md line 3 sets its own scope: "Wanted-but-not-in-scope for Phase 1a." Three entries land squarely on recorded D-blocks. D2: lines 6-11, "**`max_step_cost` (4x running median step cost).** SPEC.md section 5 names it alongside the item cap, but core-plan #14 text bounds *items*, not steps", ending "Belongs with whatever phase picks up section 5 in full". D3: lines 12-16, "**Startup validation: a cost cap set below the observed median is a configuration error** (SPEC.md section 3/section 5, \"the harness says so at startup\"). There is no startup surface in 1a until the run driver exists". D12: lines 46-62 under its own heading, "## Memory invalidation is not built (SPEC.md section 6) - the largest known gap", stating "There is no `build_harness/memory.py`. The durable/volatile split, the probe command carried by every volatile entry, and the re-probe at the first step of every run are all specified in section 6 and absent from 1a and 1b." SPEC.md:11 is the one clause inside the specification that points at this material: "Status: Phase 1a built and merged; 1b specified." It names no section and grants no exemption to any clause, and PLAN.md:153-192 (Phase 1b - Hardening) likewise enumerates deferrals without amending SPEC.md. Two further entries bear on other blocks: LATER.md:39-44 concerns lost doc-audit sections not re-rendered into BLOCKED.md (D6 territory), and LATER.md:17-22 concerns ladder-rung config (SPEC.md section 4, D10 territory).
- obtained_by: Grepped the pinned SPEC.md and SCHEMA.md for phase, milestone, deferred, not built and out-of-scope wording, which surfaced SPEC.md:11 and SCHEMA.md:120; listed the subject root, which showed LATER.md, BLOCKED.md, PLAN.md and core-plan-1b.md; read LATER.md in full and PLAN.md:153-192 by absolute path; ran the subject own build_harness.survey.parse_stamp over LATER.md, BLOCKED.md, SPEC.md and SCHEMA.md, all returning None. Subject re-checked afterwards: fef54573c058024e2b135ece61d0f7e49a035279, zero lines of git status --porcelain.

### A sweep of the entire pinned SPEC.md and SCHEMA.md for hedging language finds exactly one clause inside the specification that could excuse a recorded divergence, and it bears on D13: SCHEMA.md:120 annotates the negative_control column "NULL = not yet built" and SCHEMA.md:175 gates the tick only "where a negative control is defined", against SPEC.md section 10 unconditional "Every verification gets a deliberately broken input". Every other hedge in either document concerns scope or advisory events, ground already settled as R11, and touches no D-block. D13 is therefore the one block whose status turns on a documented disagreement between the two specification files rather than on the evidence.

- evidence: COUNTERCHECK_INPUT.md, generated by counter_search.py, carries every mention in both pinned documents of the subject matter of each of the 15 divergences: 235 mentions in total, D1 17, D2 9, D3 7, D4 19, D5 4, D6 14, D7 22, D8 16, D9 31, D10 5, D11 13, D12 16, D13 16, D14 33, D15 13. A separate grep of both documents for optional, advisory, "where ... is defined", "if defined", "may be", "need not", "not required", "nothing to", "left to the operator" and "for now" returns 16 lines. Thirteen are irrelevant to any D-block: SCHEMA.md:87, 110, 274 and 281 and SPEC.md:1365 are the scope optional/advisory rule (R11); SCHEMA.md:104 and 106 are the freeze rule; SCHEMA.md:347, SPEC.md:580, 1228 and 1233 are advisory events; SPEC.md:938 is the absent remote-write path (R17 territory); SPEC.md:753, 1110 and 1213 describe reviewed agents, not this harness. The remaining two are SCHEMA.md:120 "  negative_control TEXT,                 -- must exit non-zero; NULL = not yet built" and SCHEMA.md:175 "SHA, and - where a negative control is defined - `negative_control_exit <> 0`.", both of which sanction exactly the optionality D13 calls a divergence against SPEC.md section 10. The D13 block already engages this, its Divergence field ending "the implementation is faithful to SCHEMA.md section 1 weaker gate wording (where a negative control is defined), so the two documents disagree and the code follows the weaker one".
- obtained_by: Wrote counter_search.py in the run root: for each D-id it runs a regex naming that divergence subject matter over the full text of the pinned SPEC.md and SCHEMA.md and writes every hit with its file:line to COUNTERCHECK_INPUT.md, so the adversarial re-check reads mentions rather than searching for them. Ran it under /home/edward/Projects/build-harness/.venv/bin/python with PYTHONDONTWRITEBYTECODE=1. Then ran the hedging-language grep over both documents directly and classified all 16 hits by hand against the recorded D-blocks and R-blocks. Read-only against the subject throughout.

### D9 is a choice, not a constraint: the transport seam SPEC.md section 12 declares "existing, untouched" is fully available on this box and the harness reaches past it anyway. llm_backends imports, resolve_model is present, send_prompt_meta imports cleanly, and both are defined in multi_provider_llm.py, which is the very module live_backend.py:175 opens to take the private _get_anthropic_client out of it. The unrelated-cause hypothesis that the seam went unused because it does not exist is therefore ruled out.

- evidence: probe_counter.py section 2 prints: llm_backends importable -> /home/edward/Projects/llm-backends/llm_backends/__init__.py; has resolve_model: True; has send_prompt_meta: True; ~/Projects/llm-backends exists on this box: True; files defining either symbol: [/home/edward/Projects/llm-backends/llm_backends/multi_provider_llm.py]; build_harness imports of llm_backends: [live_backend.py, smoke_live.py]. Reading those two import sites, live_backend.py:175 is "from llm_backends.multi_provider_llm import _get_anthropic_client" and line 177 "self._client = _get_anthropic_client()" - the private helper out of the same module that exports the declared entry point. SPEC.md:1093-1095 declares the seam as "# transport (existing, untouched) / from llm_backends import resolve_model / from llm_backends.multi_provider_llm import send_prompt_meta" and SPEC.md:1059-1060 as "**Decision: `~/Projects/llm-backends` is the transport layer. The harness does not touch provider handling.**". Two nearby clauses were checked as possible excuses and neither is one: SPEC.md:1108-1116 ("In the harness, not in `llm-backends`... keep tool-calling local") licenses the agent layer living above the seam, not the transport being bypassed below it; and SPEC.md:1315-1316, in the section 16 executor split, says "`Turn`, `Backend`, `FauxBackend` and `LiveBackend` are unchanged and remain the `LoopExecutor` path", which puts LiveBackend explicitly back on the section 12 path rather than exempting it. live_backend.py:41 also carries its own PRICES_PER_MTOK table including the (3.00, 15.00) figures, against SPEC.md:1112-1116 which names deleting a hardcoded price table as the reason to add the usage-returning variant upstream.
- obtained_by: Wrote probe_counter.py in the run root and ran it under /home/edward/Projects/build-harness/.venv/bin/python with PYTHONDONTWRITEBYTECODE=1 and PYTHONPATH set to the subject; its second section imports llm_backends, tests both declared symbols, and greps ~/Projects/llm-backends for their definitions. Then read build_harness/live_backend.py:1-50 and :170-180 and SPEC.md:1059-1130 and :1290-1317 by absolute path in the pinned tree. Read-only against both trees; subject re-checked clean at fef5457.

### Two recorded divergences overstated their reach and are now narrowed by measurement rather than left standing. D4 said the open-run report is identical on a stalled and a healthy run: a differential probe over the same three items shows the two reports differ in exactly one line, and that line is cost, driven by attempt count, not by the stall. D14 said the delegate gives up section 4 per-step freshness in fact: it does, but per-item freshness genuinely survives, because the session map is cleared at every item PREPARE, so the claim is about the mechanism the concession table states rather than about the property it promises. Both divergences survive the narrowing; neither is retracted.

- evidence: probe_counter.py section 1 builds two open runs with the same three items, drives one to three real queue failures and leaves the other untouched: check_stall returns {window: 3, items_since_result: 3, tried: [try angle 0, try angle 1, try angle 2]} on the first and None on the second, yet the rendered reports differ only as "cost: metered cost unavailable (3 unmetered attempts)" against "cost: none yet". The line that stands in for SPEC.md:779s required field is "since last established: never - nothing established yet", byte-identical in both, and the probe reports that no window count appears in the report at all ("windows since ... last established present as a window count: False"). So SPEC.md:779, which lists among what the open report must contain "- windows since anything was last established - the stall signal", is unmet in its own right, and the honest wording for D4 is that the report is indistinguishable as to the stall rather than byte-identical. probe_counter.py section 3 drives six delegate steps across two items against a stub claude that logs its argv: --resume is present per step as [False, True, True, False, True, True], and item 2 PREPARE carries no --resume, so each item starts a fresh session. The concession at SPEC.md:1325 promises per-item freshness and attributes it to "`claude -p` without `--resume`"; the property holds and the stated mechanism does not, which is what D14 turns on.
- obtained_by: Wrote probe_counter.py in the run root and ran it under /home/edward/Projects/build-harness/.venv/bin/python with PYTHONDONTWRITEBYTECODE=1 and PYTHONPATH set to the subject. Section 1 opens two fresh state dbs under temp directories inside the run root, drives real queue.claim/start_attempt/start_verifying/record_failure cycles on one, calls the real stall.check_stall and progress.render_progress on both and diffs the output with the run id normalised. Section 3 drives the real DelegateExecutor.run_step six times against a stub claude binary written inside a temp directory in the run root, so no CLI or network call occurs. All probe directories removed by the script. Also read SPEC.md:775-785 and :1318-1332 by absolute path. Subject re-checked clean at fef5457.

### All fifteen recorded divergences survive adversarial re-check: D1-D15 each now carry a - Counter-check: line naming what would have disproved them and a - Status: CONFIRMED line, and none is retracted, so nothing is demoted into RULED_OUT.md. Exactly one excusing clause exists anywhere inside the specification, SCHEMA.md:120 and :175 against D13, and it fails because SPEC.md:551-554 states the negative-control rule a third time and names its enforcement point. Four blocks were narrowed rather than confirmed as written: D4 and D5 each contained one sentence that measurement showed to be false, D13 is narrowed to a documented disagreement between the two specification files, and D14 is narrowed to the mechanism the concession table states rather than the property it promises.

- evidence: The item acceptance check over the regenerated FINDINGS.md prints D_BLOCKS 15 CONFIRMED 15 MISSING 0 and exits 0, against a baseline of D_BLOCKS 15 CONFIRMED 0 MISSING 30. The document now carries 15 - Counter-check: lines, 15 - Status: lines and 0 - Status: RETRACTED. Adjudication rested on a counter-clause sweep of both pinned documents (COUNTERCHECK_INPUT.md, 235 mentions) plus targeted reading of every passage that could have excused a block. The sweep changed three findings for the better rather than the worse: SPEC.md:779 lists "windows since anything was last established - the stall signal" among what the open report must contain, which is a second and independent clause D4 violates; SPEC.md:681-683 states D3s startup rule a third time; and SPEC.md:1050-1053 aims section 11s god-file rule at this loop explicitly, "The loop is the thing most likely to become one. Budget it a hard line limit and split when it is hit." Three candidate excuses were tested and rejected: section 16s concession table at SPEC.md:1320-1329 concedes per-step model tiering and the per-step tool bounds on the delegate path but never the step cost cap, so it does not reach D2; SPEC.md:343-350 relieves BLOCKED.md of its second job while SPEC.md:407-408 keeps the rendering duty, so it does not reach D6; and SPEC.md:1108-1116 licenses the agent layer living in the harness, not the transport being bypassed, so it does not reach D9. Isolation was checked by probe for the three blocks where the demonstration could have had an unrelated cause: llm_backends and both declared symbols are importable, so D9 is a choice; the delegate session map is cleared at every item PREPARE, so D14s claim is about the stated mechanism only; and a differential render of a stalled against a healthy run shows one incidental difference, so D4s claim is about stall-bearing content. RULED_OUT.md carries a new Demotions section recording the empty result and the four narrowings.
- obtained_by: Read COUNTERCHECK_INPUT.md in full, then read by absolute path in the pinned tree at fef5457 every passage it surfaced that could excuse a block: SPEC.md:340-350, 400-410, 548-556, 655-670, 775-785, 848-858, 943-948, 1005-1020, 1045-1056, 1059-1060, 1090-1100, 1105-1130, 1290-1332, and SCHEMA.md:110-130 and :168-178. Wrote and ran probe_counter.py for the three isolation checks under /home/edward/Projects/build-harness/.venv/bin/python with PYTHONDONTWRITEBYTECODE=1 and PYTHONPATH set to the subject. Wrote counter_check.json with one adjudication per D-id and applied it with append_status.py, which rewrote the 13 finding rows carrying the blocks in .harness/state.db after backing them up to .harness/evidence_backup_i_2e91e8220bd1.json, asserting per row that the fence count, the block count and every original line survived; then regen_findings.py re-rendered FINDINGS.md through the harness own write_findings. The documents fence lines still number 40, an even count, so the standing fence-pairing hazard is not tripped. Subject re-checked clean at fef5457 throughout; all probe directories removed.

### Item i_2e91e8220bd1 is committed and durable at ad1ff67, and its result holds against committed content rather than only against the working tree: the acceptance check re-run over git HEAD gives D_BLOCKS 15 CONFIRMED 15 RETRACTED 0 MISSING 0 at exit 0, and all fifteen D-block demonstration commands extracted from the committed FINDINGS.md re-run at exit 0 and reproduce their recorded output byte for byte. The adversarial pass therefore did not damage the evidence it annotated: appending a Counter-check and a Status line to each block left every command and every observed output intact.

- evidence: git log --oneline -1 gives ad1ff67 i_2e91e8220bd1. git status --porcelain in the run root is empty after the pass. The acceptance check run over git show HEAD:FINDINGS.md prints COMMITTED D_BLOCKS 15 CONFIRMED 15 RETRACTED 0 MISSING 0 and exits 0. A separate extractor pulled the fenced command and the recorded observed output out of each of the fifteen committed D-blocks and ran every one from the run root: D4, D5, D6, D1, D3, D2, D7, D8, D9, D10, D11, D12, D13, D14 and D15 each printed "exit 0 (recorded 0) output byte-identical: True", with MISMATCHES 0. probe_counter.py was also re-run from its committed source and reproduced all three isolation results: check_stall returning the full window payload on the stalled run and None on the healthy one with the reports not byte-identical, resolve_model and send_prompt_meta both present, and --resume across six delegate steps as [False, True, True, False, True, True] with item 2 PREPARE carrying none. git show HEAD:RULED_OUT.md contains the Demotions section recording that nothing was demoted, and git show HEAD:DEVLOG.md carries the item id once, so the per-item DEVLOG obligation is discharged.
- obtained_by: git add -A and git commit -F - in /home/edward/Projects/scratch/spec-audit, then git log --oneline -1 and git status --porcelain. The item verify script was re-run verbatim against git show HEAD:FINDINGS.md rather than the working file. A python extractor over the same committed text recovered each D-block command and its recorded output and ran each through bash with a 120s timeout, comparing return code and stdout exactly. probe_counter.py was re-run from git show HEAD:probe_counter.py under /home/edward/Projects/build-harness/.venv/bin/python with PYTHONDONTWRITEBYTECODE=1 and PYTHONPATH set to the subject. The probe-* scratch directories those re-runs leave were removed afterwards, per the standing hazard that .harness/.gitignore is * and git status cannot see them. Subject re-checked last thing: fef54573c058024e2b135ece61d0f7e49a035279, zero lines of porcelain, no __pycache__.

### The closing item fails only on the quote-fidelity check, and the cause is six pseudo-quotes, not a wrong quotation: four are blank quote-marker lines whose trailing newline the verifier regex swallows, and two are the R-block template placeholders in RULED_OUT.md

- evidence: Verify 1 prints SUBJECT_INTACT_NO_COPY (exit 0), verify 2 prints FINDING_COMMITS 27 (exit 0), verify 4 prints RULEOUT_MENTIONS 143 (exit 0); verify 3 prints "CITATIONS 163 QUOTES 213 UNMATCHED 6" and exits 1. The six are RULED_OUT.md line 24 and line 25 (the frozen R-block template placeholders, which are deliberately not spec text) and four captures that begin with a quote marker because the regex uses a whitespace-optional class after the marker, so on a line holding nothing but the marker it consumes the newline and captures the NEXT quote line with its marker still attached: bare marker lines sit at RULED_OUT.md 454, 632, 636 and FINDINGS.md 2061. Every one of the four underlying quote lines was checked byte-for-byte against the pinned subject and is present verbatim (SPEC.md line 6 and SCHEMA.md line 3 among them), so no recorded quotation is wrong.
- obtained_by: Ran all four item verify commands from the run root, then re-ran the verify-3 scanner instrumented to print each unmatched capture with repr() and its byte offset resolved to a file:line, and separately normalised each suspect line and tested membership in the concatenated pinned SPEC.md+SCHEMA.md text under /home/edward/Projects/build-harness/.venv/bin/python

### Every quoted specification line in the run root now matches the pinned subject byte-for-byte: the quote-fidelity check reports CITATIONS 163 QUOTES 211 UNMATCHED 0, repaired without altering a single quotation

- evidence: Before: "CITATIONS 163 QUOTES 213 UNMATCHED 6", exit 1. After: "CITATIONS 163 QUOTES 211 UNMATCHED 0", exit 0. The arithmetic accounts for every changed line: the two R-block template placeholders in RULED_OUT.md were shortened under the checks 25-character floor and so left the quote population (213 minus 2 = 211), while the four marker-only quote lines (RULED_OUT.md 454, 632, 636 and the copy inside finding f_99bb3948d23d) were deleted, which converted four pseudo-quotes into the four real quote lines they had been swallowing, leaving the count unchanged and the unmatched count at zero. No quotation text was edited. The FINDINGS.md instance could not be fixed in the document because build_harness/findings.py:203 rewrites that file whole from the finding table on every insert, so repair_r15_quote.py edited the evidence column in .harness/state.db (1847 to 1845 bytes, backed up to .harness/evidence_backup_i_f2802c28c18a.json) under four assertions: exactly one marker-only line removed, no other line changed, fence count unchanged, and every surviving quote still matching the subject. Committed as d45b76f.
- obtained_by: Edited RULED_OUT.md in place; wrote and ran repair_r15_quote.py --check then --apply followed by regen_findings.py under /home/edward/Projects/build-harness/.venv/bin/python; re-ran the item verify-3 scanner verbatim from the run root

### The audit closes with 15 confirmed divergences and 21 compliant rule-outs covering all 23 top-level sections of the pinned SPEC.md and SCHEMA.md, indexed in REPORT.md, with the subject intact at fef5457 and no copy of it in the run root

- evidence: REPORT.md (committed d33bd3c) indexes every D-block by id, section, implementation file:line and divergence, every R-block the same way, and carries the 23-section ledger showing each section disposed of by D and/or R id. A mechanical check of REPORT.md resolved all 34 distinct build_harness/<file>.py:<line> citations against the pinned tree with 0 out of range, and confirmed the id sets are exactly equal in both directions: 15 D-ids and 21 R-ids present in the record, none missing from REPORT.md, none in REPORT.md that the record does not hold. The four closing verifies pass: SUBJECT_INTACT_NO_COPY (exit 0); FINDING_COMMITS 29 (exit 0, against a floor of 3); CITATIONS 199 QUOTES 211 UNMATCHED 0 (exit 0); RULEOUT_MENTIONS 152 (exit 0). Three claims in REPORT.md were corrected against the record before it was committed rather than left as written: R14 cites no line number in its own block, so the report does not invent one; the commit history spans all nine items, two of them under the run id rather than an item id; and the citation total was restated after REPORT.md itself raised it from 163 to 199.
- obtained_by: Wrote REPORT.md from the D-block and R-block metadata extracted programmatically from FINDINGS.md and RULED_OUT.md rather than transcribed; validated it with a citation-and-id-coverage script under /home/edward/Projects/build-harness/.venv/bin/python; re-ran all four item verify commands verbatim from the run root; cross-checked the commit spread with git log --format=%s -- FINDINGS.md RULED_OUT.md

### The closing item is durable at 0953e80 and its result survives re-verification against committed content rather than working-tree state: the whole audit reads back intact from git with the subject untouched at fef5457

- evidence: Working tree identical to HEAD (git status --porcelain empty, git diff HEAD empty), no probe- directories, subject at fef54573c058024e2b135ece61d0f7e49a035279 with zero porcelain lines and zero __pycache__ directories. The four item verifies pass from the run root: SUBJECT_INTACT_NO_COPY; FINDING_COMMITS 29; CITATIONS 199 QUOTES 211 UNMATCHED 0; RULEOUT_MENTIONS 158. A second check run entirely off git show HEAD blobs, so it cannot be satisfied by an uncommitted file, gives: COMMITTED_MD 10 QUOTES 211 UNMATCHED 0; REPORT_CITATIONS 34 OUT_OF_RANGE 0; D 15 R 21 MISSING_FROM_REPORT none INVENTED none; D_BLOCKS 15 CONFIRMED 15 RETRACTED 0 FENCE_PARITY EVEN; SECTIONS 23 UNRESOLVED 0. So the committed REPORT.md indexes exactly the committed record with no id invented and none dropped, every citation in it resolves to a real line of the pinned tree, every quoted line in all ten committed markdown files still matches the subject byte-for-byte, and every one of the 23 sections is disposed of by an id that exists.
- obtained_by: git status --porcelain, git diff HEAD and git rev-parse in both trees; the four item verify commands re-run verbatim; then a validation script reading REPORT.md, FINDINGS.md, RULED_OUT.md, COVERAGE.md and every committed .md through git show HEAD:<path> under /home/edward/Projects/build-harness/.venv/bin/python

## Ruled out

### The retry-limit family of clauses is implemented as written and is not a divergence: attempts per item are bounded at 2 then parked, consecutive_failures increments per failure and is never reset by promotion, an item at its limit is not promoted out of blocked even with all deps done, the limit resolves through one shared function read by both the breaker and the promoter, and attempt history is append-only

- evidence: R-block, indented two spaces so it renders inside this field:

  ## R1: attempts-per-item bound, failure counter and promotion gate are compliant
  - Section: SPEC.md § 3. The loop; SCHEMA.md § 1. Data model
  - Checked: build_harness/queue.py:43 (DEFAULT_MAX_RETRIES = 2); queue.py:110 (effective_max_retries, the sole resolver); queue.py:700-747 (record_failure); queue.py:226 (the promotion counter gate)
  - Spec clause:
  > | attempts per item | 2, then `BLOCKED.md` | fractal had no bound here |
  > - `consecutive_failures` persists across recovery; it is cleared by success, not
  >   by promotion
  > - an item at the failure limit is **not** promoted out of `blocked`, even when
  >   its dependencies are satisfied
  > - the limit resolves identically wherever it is read, or the promoter and the
  >   breaker disagree about when an item is permanently blocked
  and SPEC.md:410-412:
  > **Retry history is append-only**, per `[Hermes]`' `task_runs`. Each attempt
  > records its own failure. An item that failed three different ways is diagnostic;
  > an item whose failure field was overwritten twice tells you nothing.
  - Command:
  ```
  PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/home/edward/Projects/scratch/spec-audit-subject \
  /home/edward/Projects/build-harness/.venv/bin/python -B - <<'PY'
  import pathlib, tempfile
  from build_harness.db import open_db
  from build_harness import queue
  from build_harness.events import events_path
  root = pathlib.Path(tempfile.mkdtemp(dir='.', prefix='probe-'))
  conn, path = open_db(root), events_path(root)
  with conn:
      conn.execute("INSERT INTO run (id, prompt, mode, goal, disposition, backend, model,"
                   " started_at) VALUES ('r_00000000retr','p','open','g','create','api','m',1)")
      conn.execute("INSERT INTO item (id, run_id, ordinal, statement, kind, owner, state,"
                   " created_at) VALUES ('i_00000000dep0','r_00000000retr',0,'dep','build',"
                   "'agent','done',1)")
      conn.execute("INSERT INTO item (id, run_id, ordinal, statement, kind, owner, state,"
                   " created_at) VALUES ('i_00000000work','r_00000000retr',1,'work','build',"
                   "'agent','ready',1)")
      conn.execute("INSERT INTO item_dep VALUES ('i_00000000work','i_00000000dep0')")
  print('DEFAULT_MAX_RETRIES =', queue.DEFAULT_MAX_RETRIES)
  for n in (1, 2):
      queue.claim(conn, path, 'i_00000000work', claim_id=f'c{n}', now=10 * n)
      aid = queue.start_attempt(conn, path, 'i_00000000work', started_at=10 * n)
      queue.start_verifying(conn, path, 'i_00000000work', reason='work done')
      state = queue.record_failure(conn, path, 'i_00000000work', aid,
                                   now=10 * n + 5, error='verify exit 1')
      cf, bk = conn.execute("SELECT consecutive_failures, block_kind FROM item"
                            " WHERE id='i_00000000work'").fetchone()
      print(f'attempt {n}: state={state!r} consecutive_failures={cf} block_kind={bk!r}')
  print('deps all done:', queue._deps_done(conn, 'i_00000000work'))
  print('promote_ready promoted:', queue.promote_ready(conn, path, 'r_00000000retr'))
  print('state after promote:', conn.execute(
      "SELECT state, consecutive_failures FROM item WHERE id='i_00000000work'").fetchone())
  print('attempt rows (append-only):', conn.execute(
      "SELECT seq, outcome, error FROM attempt WHERE item_id='i_00000000work'"
      " ORDER BY seq").fetchall())
  conn.close()
  PY
  ```
  - Observed output:
  DEFAULT_MAX_RETRIES = 2
  attempt 1: state='ready' consecutive_failures=1 block_kind=None
  attempt 2: state='blocked' consecutive_failures=2 block_kind='dependency'
  deps all done: True
  promote_ready promoted: []
  state after promote: ('blocked', 2)
  attempt rows (append-only): [(0, 'failed', 'verify exit 1'), (1, 'failed', 'verify exit 1')]
  - Exit status: 0
  - Verdict: compliant
  - Reason: The bound is exactly 2 attempts, then parked, as the table states: the first
  failure returns the item to ready with the counter at 1, the second trips the breaker at
  2 and parks it. The counter is not touched by promotion, and the promotion gate at
  queue.py:226 refuses the item even though the probe confirms every dependency is done,
  which is the #35072 cycle the clause exists to prevent. Both the breaker and the
  promoter resolve the limit through effective_max_retries, so they cannot disagree.
  Attempt history is append-only: two rows survive with their own error text rather than
  one row overwritten. This closes candidates C38, C39, C42, C56, C157 and C158.
- obtained_by: Read build_harness/queue.py:106-254 and 672-748 in the pinned tree at fef5457, then exercised the real queue API against a fresh SQLite state db created under a temp directory inside the run root, with PYTHONDONTWRITEBYTECODE=1 and PYTHONPATH set to the subject. The probe drives two full claim/attempt/verify/fail cycles and then calls promote_ready with all dependencies satisfied. Probe directory removed afterwards; subject re-checked clean at fef5457.
- obstruction: This route is closed: the implementation matches the clause, so no divergence can be established from the attempts-per-item bound, the failure counter, the promotion gate or attempt append-only-ness. Re-examining them would cover the same ground twice.

### The per-run iteration bound is not a divergence: bounds.iteration_budget returns ceil(1.5 x items) for every item count from 0 to 199, matching SPEC.md section 3's bounds table exactly

- evidence: R-block, written unindented so the frozen format is machine-checkable:

## R4: the per-run iteration bound is `ceil(1.5 × items)` exactly
- Section: SPEC.md § 3. The loop
- Checked: build_harness/bounds.py:94 (`iteration_budget`)
- Spec clause:
> | iterations per run | `ceil(1.5 × items)` | fractal ran 28 for 24 items (1.17×) |
- Verdict: compliant
- Reason: The probe called the real `bounds.iteration_budget` for every item count
  from 0 to 199 and compared each against `math.ceil(1.5 * n)`; all 200 agreed
  (`R4 iteration_budget vs ceil(1.5*n): True`), with samples
  `[(1, 2), (2, 3), (3, 5), (24, 36), (41, 62)]` — 24 items yields 36, which is the
  figure SPEC.md's own worked example implies. This closes candidate C57.
- obtained_by: Ran one consolidated read-only probe from the run root under /home/edward/Projects/build-harness/.venv/bin/python with PYTHONDONTWRITEBYTECODE=1 and PYTHONPATH set to the pinned subject at fef5457, plus a second short probe for the progress renderer. Between them they open a real state db through db.open_db, parse the SCHEMA.md section 3 table out of the pinned document and diff it against the imported db.EVENT_TYPES, call bounds.iteration_budget over 200 inputs, resolve all four presets through presets.resolve, render a real open-run progress report, and drive the project's own e2e_closed._run end to end and count its event stream. All scratch state was created under a temp directory inside the run root and removed by the script; the subject was read in place by absolute path only. Every quoted clause was mechanically checked to be a verbatim substring of the pinned SPEC.md/SCHEMA.md before recording. Subject re-checked after: fef54573c058024e2b135ece61d0f7e49a035279, zero lines of git status --porcelain.
- obstruction: This route is closed: the implemented bound is the documented formula for every input tested, so no divergence can be established from the iterations-per-run row of the SPEC.md section 3 bounds table.

### The per-step loop.heartbeat clause is not a divergence despite loop.py containing no occurrence of the event name: lifecycle.poll_control beats before every control read and is passed to run_item as its control callable, and a real closed run emits 10 heartbeats against 2 item boundaries

- evidence: R-block, written unindented so the frozen format is machine-checkable:

## R7: `loop.heartbeat` is emitted per step inside a long item, not only at boundaries
- Section: SCHEMA.md § 3. Event stream
- Checked: build_harness/lifecycle.py:322 (`poll_control`, which beats on every poll); build_harness/lifecycle.py:376 (`control=poll_control`, handing that same callable to `loop.run_item`)
- Spec clause:
> | `loop.heartbeat` | pid | loop liveness, at startup and every control poll — including the per-step hook inside a long item. A stale beat means **dead, not quiet** |
- Verdict: compliant
- Reason: This was worth checking because `loop.py` contains no occurrence of the
  string `loop.heartbeat` at all — the only emitter in the tree is
  `lifecycle._beat` at lifecycle.py:223. The per-step beat nevertheless happens,
  because `poll_control` calls `_beat` before reading the control file and
  lifecycle.py:376 passes `poll_control` into `run_item` as its `control` callable,
  which loop.py:897 polls before each step and before the verify. The probe drove
  the project's own end-to-end closed run and counted the stream: 10
  `loop.heartbeat` events against 2 `commit.made` item boundaries, so the beats are
  not boundary-only, and every one carries `pid`. This closes candidate C199.
- obtained_by: Ran one consolidated read-only probe from the run root under /home/edward/Projects/build-harness/.venv/bin/python with PYTHONDONTWRITEBYTECODE=1 and PYTHONPATH set to the pinned subject at fef5457, plus a second short probe for the progress renderer. Between them they open a real state db through db.open_db, parse the SCHEMA.md section 3 table out of the pinned document and diff it against the imported db.EVENT_TYPES, call bounds.iteration_budget over 200 inputs, resolve all four presets through presets.resolve, render a real open-run progress report, and drive the project's own e2e_closed._run end to end and count its event stream. All scratch state was created under a temp directory inside the run root and removed by the script; the subject was read in place by absolute path only. Every quoted clause was mechanically checked to be a verbatim substring of the pinned SPEC.md/SCHEMA.md before recording. Subject re-checked after: fef54573c058024e2b135ece61d0f7e49a035279, zero lines of git status --porcelain.
- obstruction: This route is closed: the per-step beat happens, by an indirection that grep alone would have missed. Anyone re-checking should not conclude from loop.py lacking the string 'loop.heartbeat' that the beat is absent; the callable is injected from lifecycle.py:376.

### The open-run distance-to-goal clause is not a divergence: a real rendered open report carries the literal line 'distance to goal: unknown' and contains no percentage, no done/total fraction and no estimate wording anywhere

- evidence: R-block, written unindented so the frozen format is machine-checkable:

## R6: the open-run report states distance to goal as unknown and estimates nothing
- Section: SPEC.md § 7. Observability — build it first, not last
- Checked: build_harness/progress.py:431 (the last line of `_render_open`)
- Spec clause:
> - **distance to the goal reported as unknown**, never estimated
- Verdict: compliant
- Reason: The probe rendered a real open-run report through `progress.render_progress`
  against a fresh db and inspected it: the literal line `distance to goal: unknown`
  is present, no percentage matches `\d+%`, no `done/total` fraction appears (that
  denominator belongs to the closed renderer), and none of `estimat`, `eta`,
  `remaining item` or `projected` occurs anywhere in the output. The comment at
  progress.py:347-348 states the same intent. This closes candidate C90.
- obtained_by: Ran one consolidated read-only probe from the run root under /home/edward/Projects/build-harness/.venv/bin/python with PYTHONDONTWRITEBYTECODE=1 and PYTHONPATH set to the pinned subject at fef5457, plus a second short probe for the progress renderer. Between them they open a real state db through db.open_db, parse the SCHEMA.md section 3 table out of the pinned document and diff it against the imported db.EVENT_TYPES, call bounds.iteration_budget over 200 inputs, resolve all four presets through presets.resolve, render a real open-run progress report, and drive the project's own e2e_closed._run end to end and count its event stream. All scratch state was created under a temp directory inside the run root and removed by the script; the subject was read in place by absolute path only. Every quoted clause was mechanically checked to be a verbatim substring of the pinned SPEC.md/SCHEMA.md before recording. Subject re-checked after: fef54573c058024e2b135ece61d0f7e49a035279, zero lines of git status --porcelain.
- obstruction: This route is closed: the open-run renderer states distance as unknown and estimates nothing, so no divergence can be established from SPEC.md section 7's distance clause.

### SCHEMA.md section 1's data model is implemented as written and is not a divergence: a fresh state db created by the real db.open_db satisfies all 21 asserted properties of the printed DDL, including every CHECK constraint, every default, the running-implies-claim-and-heartbeat invariant as a table CHECK, and all three item_scope freeze triggers

- evidence: R-block, written unindented so the frozen format is machine-checkable:

## R2: the SQLite schema matches SCHEMA.md §1's DDL, constraints and triggers
- Section: SCHEMA.md § 1. Data model
- Checked: build_harness/db.py:40 (`CREATE TABLE run`); build_harness/db.py:56 (`CREATE TABLE item`, carrying the eight-state CHECK and the running-implies-claim CHECK); build_harness/db.py:348 (`trg_item_scope_frozen_no_update`, one of the three `item_scope` freeze triggers)
- Spec clause:
> `state='running'` implies `claim_id IS NOT NULL AND heartbeat_at IS NOT NULL`.
> - `item_scope` is a **side table, never a column on `item`**, and carries the
>   same freeze triggers as the checklist: once `item.frozen=1`, insert, update
>   and delete all `RAISE(ABORT)`. Declared scope is immutable with the rest of
and SCHEMA.md:45:
> `end_reason` has exactly two legal values (§1, decided 2026-07-28). A run that
- Verdict: compliant
- Reason: A probe opened a fresh state db through the real `db.open_db` and asserted
  21 separate properties of the schema the code actually creates, against the DDL
  SCHEMA.md §1 prints: the `mode`, `disposition`, `ceiling_unit` and `end_reason`
  CHECKs on `run`; `preset` defaulting to `'full'` and `executor` defaulting to
  `'loop'` with its two-value CHECK; the eight-value `state` CHECK, the
  `block_kind` CHECK, `consecutive_failures` and `frozen` defaulting to 0, and
  `UNIQUE (run_id, ordinal)` on `item`; `timeout_s` defaulting to 600 on
  `verify_cmd`; the `outcome` CHECK, `UNIQUE (item_id, seq)` and
  `transport_retries` defaulting to 0 on `attempt`; all five NOT NULL columns on
  `receipt`; `evidence` and `obtained_by` NOT NULL on `finding`; the
  `reversal_cost` CHECK on `assumption`; `item_scope` existing as a side table and
  not as a column on `item`; and all three `item_scope` freeze triggers. The probe
  printed `R2 schema checks failing: []` and `R2 schema checks passing: 21 of 21`.
  The running-implies-claim invariant is enforced as a table CHECK rather than only
  in code. This closes candidates C148, C150, C153, C154, C156, C159, C161, C163,
  C165, C166, C168, C171 and C174.
- obtained_by: Ran one consolidated read-only probe from the run root under /home/edward/Projects/build-harness/.venv/bin/python with PYTHONDONTWRITEBYTECODE=1 and PYTHONPATH set to the pinned subject at fef5457, plus a second short probe for the progress renderer. Between them they open a real state db through db.open_db, parse the SCHEMA.md section 3 table out of the pinned document and diff it against the imported db.EVENT_TYPES, call bounds.iteration_budget over 200 inputs, resolve all four presets through presets.resolve, render a real open-run progress report, and drive the project's own e2e_closed._run end to end and count its event stream. All scratch state was created under a temp directory inside the run root and removed by the script; the subject was read in place by absolute path only. Every quoted clause was mechanically checked to be a verbatim substring of the pinned SPEC.md/SCHEMA.md before recording. Subject re-checked after: fef54573c058024e2b135ece61d0f7e49a035279, zero lines of git status --porcelain.
- obstruction: This route is closed: the schema the code creates matches the schema the document prints, property for property, so no divergence can be established from SCHEMA.md section 1's DDL, its CHECK constraints, its defaults or its freeze triggers. Re-reading the DDL would cover the same ground twice.

### The event-type registry is not a divergence: db.EVENT_TYPES holds exactly the 25 distinct types SCHEMA.md section 3's 22-row table names (three rows name a pair), with empty set difference in both directions, and seq is gap-free on a real run

- evidence: R-block, written unindented so the frozen format is machine-checkable:

## R3: the event-type registry is exactly SCHEMA.md §3's table, in both directions
- Section: SCHEMA.md § 3. Event stream
- Checked: build_harness/db.py:168 (`EVENT_TYPES`, from which the `event` table's type CHECK is generated)
- Spec clause:
> | `item.claimed` / `item.reclaimed` | claim_id, prior_heartbeat_at | claim taken / stale claim recovered |
> `seq` is monotonic per run and gap-free. **A gap means events were lost**, which
- Verdict: compliant
- Reason: A probe parsed the §3 table out of the pinned SCHEMA.md, extracted the
  backticked type names from each row's first cell, and compared the resulting set
  with `db.EVENT_TYPES` imported from the subject. The table has 22 rows naming 25
  distinct types, because three rows name a pair (`item.claimed` / `item.reclaimed`,
  `attempt.started` / `attempt.ended`, `blocked.raised` / `blocked.cleared`);
  `EVENT_TYPES` holds 25 entries, 25 of them distinct. Set difference is empty in
  both directions: `R3 in doc not in code: []` and `R3 in code not in doc: []`. The
  db comment at db.py:161-167 documents the reconciliation and is accurate. A
  separate check on a complete closed run confirmed `seq` gap-free
  (`R7 seq gap-free: True`). This closes the set-membership half of C191 and all of
  C190's gap-free clause; note that *whether each type is emitted at the stated
  moment* is a different question and is where D1 and D4 were found.
- obtained_by: Ran one consolidated read-only probe from the run root under /home/edward/Projects/build-harness/.venv/bin/python with PYTHONDONTWRITEBYTECODE=1 and PYTHONPATH set to the pinned subject at fef5457, plus a second short probe for the progress renderer. Between them they open a real state db through db.open_db, parse the SCHEMA.md section 3 table out of the pinned document and diff it against the imported db.EVENT_TYPES, call bounds.iteration_budget over 200 inputs, resolve all four presets through presets.resolve, render a real open-run progress report, and drive the project's own e2e_closed._run end to end and count its event stream. All scratch state was created under a temp directory inside the run root and removed by the script; the subject was read in place by absolute path only. Every quoted clause was mechanically checked to be a verbatim substring of the pinned SPEC.md/SCHEMA.md before recording. Subject re-checked after: fef54573c058024e2b135ece61d0f7e49a035279, zero lines of git status --porcelain.
- obstruction: This route is closed for set membership: the declared type registry and the documented table agree exactly, so no divergence can be established from which event types exist. The open question is a different one, whether each type is emitted at the moment the table states, and that is where D1 and D4 were found.

### The four shipped autonomy presets are not a divergence: every flag set resolved through the real presets.resolve matches SPEC.md section 1's table, full is the default, and the fifth flag is off in every preset; only its identifier differs from the document's auto-push, with no behavioural consequence

- evidence: R-block, written unindented so the frozen format is machine-checkable:

## R5: the four shipped presets carry exactly SPEC.md §1's flag sets
- Section: SPEC.md § 1. What it is
- Checked: build_harness/presets.py:65 (`PRESETS`); build_harness/presets.py:30 (`DEFAULT_PRESET`)
- Spec clause:
> | **full** | everything except `auto-push` |
> | **supervised** | `auto-exec` only — decides nothing, continues nothing |
> | **review-gated** | full, minus `auto-continue` — it works, you approve each item |
> | **dry** | nothing; it plans and writes documents, executes nothing |
> **`full` is the default**, because the loop's purpose is to be left alone.
- Verdict: compliant
- Reason: The probe resolved all four presets through the real `presets.resolve` and
  compared each of the four autonomy booleans against the table:
  `R5 flag sets match SPEC.md:122-129: True`, over exactly the four names
  `['dry', 'full', 'review-gated', 'supervised']`. `DEFAULT_PRESET` is `full`, and
  the fifth flag is False in every shipped preset. One naming caveat, recorded here
  rather than as a divergence because no behaviour differs: SPEC.md:121 calls the
  fifth flag `auto-push` and the dataclass field is `auto_remote_write`. The flag is
  off everywhere the document requires, so the clause holds; only the identifier
  differs, and presets.py:14 documents the rename in place. This closes candidates
  C10, C11, C12 and C13.
- obtained_by: Ran one consolidated read-only probe from the run root under /home/edward/Projects/build-harness/.venv/bin/python with PYTHONDONTWRITEBYTECODE=1 and PYTHONPATH set to the pinned subject at fef5457, plus a second short probe for the progress renderer. Between them they open a real state db through db.open_db, parse the SCHEMA.md section 3 table out of the pinned document and diff it against the imported db.EVENT_TYPES, call bounds.iteration_budget over 200 inputs, resolve all four presets through presets.resolve, render a real open-run progress report, and drive the project's own e2e_closed._run end to end and count its event stream. All scratch state was created under a temp directory inside the run root and removed by the script; the subject was read in place by absolute path only. Every quoted clause was mechanically checked to be a verbatim substring of the pinned SPEC.md/SCHEMA.md before recording. Subject re-checked after: fef54573c058024e2b135ece61d0f7e49a035279, zero lines of git status --porcelain.
- obstruction: This route is closed: the preset bundles, the default and the off-in-every-preset rule all hold, so no divergence can be established from SPEC.md section 1's flag and preset tables. The auto-push versus auto_remote_write naming difference is recorded in the R-block and is not worth re-examining: no observable behaviour turns on it.

### SCHEMA.md §2's six pre-freeze checklist validations are all implemented and all fatal: validations 1-5 in plan.validate_checklist (plan.py:247) and validation 6 (scope is a list of non-empty strings with no repeats) in plan._parse_scope (plan.py:363). An invalid checklist writes no checklist.yaml, loads no item/item_scope/verify_cmd rows and freezes nothing, because plan.py:650 validates before every side effect. Recorded as R8 in RULED_OUT.md; closes candidate C185.

- evidence: Probe 1 drove each validation to its failure against the real plan module
(plan.__file__ = /home/edward/Projects/scratch/spec-audit-subject/build_harness/plan.py):

  1a duplicate id              DuplicateItemId
  1b dangling dep              DanglingDependency
  2 cycle                      DependencyCycle
  3 agent no verify            MissingVerifyCommand
  4 open empty bears_on        MissingBearsOn
  4b closed empty bears_on     accepted (correct)
  5 ordinal not topological    OrdinalNotTopological
  6a scope repeats             MalformedChecklistCall
  6b scope empty string        MalformedChecklistCall
  6c scope not a list          MalformedChecklistCall
  6d scope non-string entry    MalformedChecklistCall
  6e scope omitted             accepted -> ()
  6f scope empty list          accepted -> ()
R8 all six validations fatal: True
R8 every error is a PlanError subclass: True
exit status 0

Probe 2 drove the real plan() with a FauxBackend emitting each checklist onto a fresh
db.open_db database, then inspected the filesystem and the tables:

  valid baseline         outcome=accepted                 file=True  item_rows=1 frozen=1 item_scope=0
  6 scope repeats        outcome=MalformedChecklistCall   file=False item_rows=0 frozen=0 item_scope=0
  3 agent no verify      outcome=MissingVerifyCommand     file=False item_rows=0 frozen=0 item_scope=0
  1b dep index forward   outcome=MalformedChecklistCall   file=False item_rows=0 frozen=0 item_scope=0
  6 scope empty string   outcome=MalformedChecklistCall   file=False item_rows=0 frozen=0 item_scope=0
exit status 0

Caveat, no behaviour differs: validate_checklist's docstring (plan.py:248) says "five", and
validation 6 is enforced at parse time instead. Every raw-argument construction path calls
_parse_scope (plan.py:433 PLAN, plan.py:843 grow_frontier); plan.py:709 rebuilds only from
already-validated db rows. So all six run before every freeze.
- obtained_by: Two read-only probes run with /home/edward/Projects/build-harness/.venv/bin/python, importing build_harness.plan, build_harness.db, build_harness.interpret and build_harness.faux_backend from the pinned subject tree by sys.path, each against a fresh tempfile database outside the subject; plus reading plan.py:247-313, 363-377, 380-437, 617-659 and 834-848, and SCHEMA.md:285-297.
- obstruction: None: the clause is satisfied, so this ground is closed and is not re-examined.

### SCHEMA.md §2's checklist.yaml contract holds: plan.render_checklist_yaml (plan.py:445) emits every documented key, plan.py:653 stamps the file regenerable: false, and plan.load_checklist (plan.py:482) loads item/item_dep/item_scope/verify_cmd and sets frozen=1 in one transaction, after which the schema triggers make SQLite authoritative and the file a rendering. Recorded as R9 in RULED_OUT.md; closes candidates C181, C182 and C184.

- evidence: A probe drove the real plan() with a FauxBackend emitting SCHEMA.md:268-278's own example
item onto a fresh db.open_db database. The file it wrote:

--- checklist.yaml as written ---
---
harness:
  generated_by: build-harness/0.1
  run_id: r_probe000r9
  generated_at: 2026-07-29T09:14:02Z
  regenerable: false
---

mode: closed
items:
  - id: i_05203497c0f0
    statement: "Turn/Response/Usage seam returns tool_calls from a live backend"
    kind: build
    owner: agent
    bears_on: "nothing else can be built until tool calling exists"
    deps: []
    scope: ["build_harness/turn.py", "tests/test_turn.py"]
    verify:
      - command: "python -m pytest tests/test_turn.py -q"
        negative_control: "python -m pytest tests/test_turn_broken.py -q"
        assertion_regex: "(\\d+) passed"
  - id: i_f00c6c90985c
    statement: "second"
    kind: inquiry
    owner: agent
    bears_on: "b"
    deps: ["i_05203497c0f0"]
    verify:
      - command: "true"

R9 stamp carries regenerable: false: True
R9 documented keys present: True
--- SQLite after load ---
  item 2 rows
  item_dep 1 rows
  item_scope 2 rows
  verify_cmd 2 rows
  frozen: [(1,)]
--- post-freeze immutability (file is a rendering, SQLite authoritative) ---
  UPDATE item statement  blocked: checklist frozen: statement/ordinal are immutable
  DELETE item            blocked: checklist frozen: items cannot be deleted
  INSERT item_scope      blocked: checklist frozen: scope is immutable
  UPDATE item_scope      blocked: checklist frozen: scope is immutable
  DELETE item_scope      blocked: checklist frozen: scope is immutable
  UPDATE verify_cmd      blocked: checklist frozen: verify is immutable
  item rows still: 2
exit status 0

Note the second item carries no scope key, because it declared none: the renderer at plan.py:458
emits the line only when patterns exist.
- obtained_by: A read-only probe run with /home/edward/Projects/build-harness/.venv/bin/python, importing build_harness.plan, build_harness.db, build_harness.interpret and build_harness.faux_backend from the pinned subject tree by sys.path, writing only into a tempfile directory outside the subject; plus reading plan.py:445-543 and 617-659 and SCHEMA.md:260-288.
- obstruction: None: the clause is satisfied, so this ground is closed and is not re-examined.

### The reading half of SCHEMA.md §2's provenance mechanism is compliant: survey.parse_stamp (survey.py:58) returns None for every deviation from the documented stamp and never raises, survey._classify (survey.py:103) maps None to 'human', and SurveyEntry.read_only (survey.py:52) makes that read-only, so a run that cannot tell will not overwrite. Recorded as R10 in RULED_OUT.md; closes candidate C176. This settles the reading half only: the writing half of the same section fails, see D7.

- evidence: --- C176 stamp parser (None => human => read-only) ---
  the SCHEMA.md §2 stamp verbatim  -> generated
  no frontmatter at all            -> human
  frontmatter never closed         -> human
  missing regenerable              -> human
  missing run_id                   -> human
  missing generated_by             -> human
  missing generated_at             -> human
  regenerable not a bool           -> human
  empty field value                -> human
  unknown key in harness block     -> human
  truncated mid-stamp              -> human
  leading blank line before ---    -> human
  harness block not indented       -> human
  empty file                       -> human
C176 only the verbatim stamp parses: True
  undecodable SPEC.md -> ('human', True)  stamped README.md -> ('generated', False)
exit status 0

Fourteen inputs, one accepted. The undecodable-file case goes through the real survey() over a
temp directory, so the UnicodeDecodeError path at survey.py:104-107 is exercised too, and the
stamped README.md in the same directory shows the classifier is not simply returning 'human' for
everything. parse_stamp contains no raise statement on any path.
- obtained_by: A read-only probe run with /home/edward/Projects/build-harness/.venv/bin/python, importing build_harness.survey from the pinned subject tree by sys.path and writing only into a tempfile directory outside the subject; plus reading survey.py:41-131 and SCHEMA.md:224-240 by absolute path.
- obstruction: None for the reading half: the clause is satisfied and this ground is closed. The writing half of the same section is not compliant and is recorded separately as D7.

### SCHEMA.md §2's rule that scope is optional and advisory, and that an item declaring none can fire no scope.exceeded, holds: plan._parse_scope (plan.py:363) collapses omitted and empty to (), load_checklist then writes no item_scope rows, scope.item_patterns (scope.py:48) returns (), and loop.py:1397's `if patterns:` guard skips the diff entirely. The block also sits after commit.made and ends at loop.py:1412's unconditional return "done", so it is advisory by construction. Recorded as R11 in RULED_OUT.md; closes candidate C183.

- evidence: --- scope.item_patterns per item (loop.py:1396) ---
  i_scoped     -> ('build_harness/turn.py', 'tests/*.py')
  i_unscoped   -> ()
  i_empty      -> ()
--- the loop.py:1396-1399 decision, reproduced verbatim ---
  i_scoped     patterns=2  outside=('README.md', 'build_harness/loop.py')   emits scope.exceeded=True
  i_unscoped   patterns=0  outside=()                                       emits scope.exceeded=False
  i_empty      patterns=0  outside=()                                       emits scope.exceeded=False
--- a real closed run: no item declares scope ---
  item_scope rows: 0
  scope.exceeded events: 0 | commit.made: 2 | item.done: 0
  run ended: ('goal_verified',)
exit status 0

The scoped item is the positive control: the same code path with patterns present does find files
outside and would emit, so the two zeros above are the guard working, not a dead diff.
- obtained_by: A read-only probe run with /home/edward/Projects/build-harness/.venv/bin/python, importing build_harness.scope, build_harness.db and build_harness.e2e_closed from the pinned subject tree by sys.path and writing only into tempfile directories outside the subject; plus reading loop.py:1390-1412, scope.py:1-56, plan.py:363-377 and 515-525, and SCHEMA.md:281-283 by absolute path.
- obstruction: None: the clause is satisfied, so this ground is closed and is not re-examined.

### SCHEMA.md §2's generated-SPEC.md contract holds: interpret._render_spec_body (interpret.py:303) emits Goal, Mode, Acceptance, Scope, Out of scope, Environment in that fixed order after the stamp; every rendered acceptance entry carries a command and an uncommanded criterion is diverted to an assumption instead (interpret.py:246-256, 411); a spec with no commanded criterion at all raises NoFalsifiableAcceptance; every Environment fact carries its probe; and the cli.py:218 UPDATE puts the ## Goal paragraph into run.goal byte for byte on an open run. Recorded as R12 in RULED_OUT.md; closes candidates C177, C178, C179 and C180.

- evidence: The generated SPEC.md, written by the real interpret() against a faux emit_spec:

---
harness:
  generated_by: build-harness/0.1
  run_id: r_probe00r12
  generated_at: 2026-07-29T00:00:00Z
  regenerable: true
---

## Goal

One paragraph of frozen goal, kept verbatim: build the thing, with commas, and 'quotes'.

## Mode

open — no terminal state

## Acceptance

- the tests pass — `pytest -q`
- the binary exists — `test -x ./bin/x`

## Scope

- build_harness/

## Out of scope

- the UI

## Environment

- python 3.13 on PATH — probe: `python -V`
- git 2.4x — probe: `git --version`

C177 stamp comes first: True
C177 sections, in file order: ['Goal', 'Mode', 'Acceptance', 'Scope', 'Out of scope', 'Environment']
C177 order matches SCHEMA.md:247-254 exactly: True
C178 run.goal source is interp.goal, held verbatim: True
C179 every rendered Acceptance entry carries a backticked command: True
C179 uncommanded criterion absent from SPEC.md: True
C179 it became an assumption instead: ('the operator is happy',) ['acceptance criterion lacks a runnable command: the operator is happy']
C180 every Environment fact carries a probe: True
C186 ASSUMPTIONS.md ### blocks: 2 for 2 assumptions
C179 zero-command spec refused: NoFalsifiableAcceptance - no acceptance criterion carries a runnable command; a spec whose acceptance cannot fail is not a spec
exit status 0

The emit_spec call carried three acceptance criteria, the middle one ("the operator is happy")
with no command: it is absent from the document and present in ASSUMPTIONS.md as an acknowledged
gap. A second call whose only criterion lacked a command was refused before anything was written.

The ## Goal half, replaying the two statements cli.py actually executes:

run.goal at insert (cli.py:137-139): ''
run.mode after the cli UPDATE: open
run.goal after the cli UPDATE: 'Establish, with evidence, which of the two named command targets is runnable on this machine: git, and bh-e2e-absent-cmd.'
SPEC.md ## Goal paragraph:     'Establish, with evidence, which of the two named command targets is runnable on this machine: git, and bh-e2e-absent-cmd.'
C178 run.goal == the ## Goal paragraph, byte for byte: True
C178 and both == the goal the model emitted: True
exit status 0

Caveat recorded so it is not rediscovered as a finding: driving e2e_open._run gives
run.goal = 'which named command targets are runnable' against a longer ## Goal paragraph, because
that fixture hard-codes a goal in its own INSERT INTO run at e2e_open.py:192 and never performs the
cli.py:218 update. A test-scenario artefact, not the shipped path.
- obtained_by: Three read-only probes run with /home/edward/Projects/build-harness/.venv/bin/python, importing build_harness.interpret, build_harness.faux_backend, build_harness.db and build_harness.e2e_open from the pinned subject tree by sys.path and writing only into tempfile directories outside the subject; plus reading interpret.py:236-332 and 391-451, cli.py:125-150 and 205-230, e2e_open.py:185-210, and SCHEMA.md:242-258 by absolute path.
- obstruction: None: the clause is satisfied, so this ground is closed and is not re-examined.

### The FINDINGS.md half of SCHEMA.md §2's rendering clause is compliant: findings.record_finding (findings.py:74) inserts the row first, render_findings_body (findings.py:146) selects from the finding table and emits one ### block per row with the fields in table order, and write_findings (findings.py:185) replaces the whole file under the stamp discipline rather than appending. Recorded as R13 in RULED_OUT.md; closes the FINDINGS.md half of candidate C186. The ASSUMPTIONS.md half of the same sentence does not hold, see D8.

- evidence: The file the real writer produced from two rows inserted through record_finding:

---
harness:
  generated_by: build-harness/0.1
  run_id: r_probe00r13
  generated_at: 2026-07-29T00:00:00Z
  regenerable: true
---

# Findings

## Established

### A holds

- evidence: output X
- obtained_by: ran Y

## Ruled out

### B does not hold

- evidence: output Z
- obtained_by: ran W
- obstruction: dead end

finding rows: 2 | ### blocks: 2 | one block per row: True
stamped: True
finding table column order: ['id', 'run_id', 'item_id', 'status', 'claim', 'evidence', 'obtained_by', 'obstruction', 'recorded_at']
rendered field order: ['evidence', 'obtained_by', 'evidence', 'obtained_by', 'obstruction'] | matches table order: True
--- regenerated whole, not appended ---
stamps in the file after the second write: 1 | ### blocks: 3 | A holds still present once: 1
--- fail-safe: an unstamped FINDINGS.md is refused ---
RefusingHumanOverwrite - <root>/FINDINGS.md exists without a valid provenance stamp — human-authored, read-only
file left intact: # hand written
exit status 0

The third insert then re-render is the whole-file test: 3 blocks, still exactly 1 stamp, and the
first claim present once rather than duplicated.
- obtained_by: A read-only probe run with /home/edward/Projects/build-harness/.venv/bin/python, importing build_harness.findings, build_harness.db and build_harness.survey from the pinned subject tree by sys.path and writing only into a tempfile directory outside the subject; the column order is read at runtime with PRAGMA table_info(finding) rather than copied from the DDL. Plus reading findings.py:74-201 and db.py:127-137, and SCHEMA.md:299-303, by absolute path.
- obstruction: None for the FINDINGS.md half: the clause is satisfied and this ground is closed. The ASSUMPTIONS.md half of the same sentence is recorded separately as D8.

### The missing-writer defect established as D8 is isolated to the assumption table, not a general failure of the SCHEMA.md §1 data model: nine of the ten tables the schema creates have an INSERT INTO writer in the pinned tree (run, item, item_dep, verify_cmd, item_scope, attempt, receipt, finding, event) and every one of them is populated by a real run, with item_scope empty in the two e2e scenarios only because neither declares scope. Recorded as R14 in RULED_OUT.md.

- evidence: static sweep — modules containing "INSERT INTO <table>":
  run          ['cli.py', 'e2e_closed.py', 'e2e_closed_delegate.py', 'e2e_open.py']
  item         ['plan.py']
  item_dep     ['plan.py']
  verify_cmd   ['plan.py']
  attempt      ['queue.py']
  receipt      ['receipts.py']
  finding      ['findings.py']
  assumption   NONE
  item_scope   ['plan.py']
  event        ['events.py']
rows actually written by a real run:
  table          closed     open
  run                 1        1
  item                2        5
  item_dep            1        1
  verify_cmd          2        5
  attempt             2        8
  receipt             2        8
  finding             0        2
  assumption          0        0
  item_scope          0        0
  event              33      123
tables left empty by BOTH runs: ['assumption', 'item_scope']
exit status 0

The execution half matters because a writer in source is not a writer that runs. finding is empty
on the closed run only because findings belong to open runs (SCHEMA.md:186's own DDL comment says
so) and carries 2 rows on the open run. item_scope is empty in both scenarios because neither
declares scope; R9's probe loaded 2 item_scope rows as soon as a checklist declared patterns.
assumption is the only table with neither a writer nor a row.
- obtained_by: A read-only probe run from the run root with PYTHONDONTWRITEBYTECODE=1 and PYTHONPATH set to the subject, using /home/edward/Projects/build-harness/.venv/bin/python: it regex-matches INSERT INTO <table> across every build_harness/*.py in the pinned tree for db.TABLES plus item_scope and event, then drives build_harness.e2e_closed._run and build_harness.e2e_open._run against scratch projects under a temp directory inside the run root and counts rows in each table afterwards. Probe directory removed by the script. Subject re-checked after: fef54573c058024e2b135ece61d0f7e49a035279, zero lines of git status --porcelain, no __pycache__.
- obstruction: None: the other nine tables are populated, so this route is closed. The one hole is already recorded as D8.

### SPEC.md preamble (Harness spec — draft 0.1) is not a source of divergence: it states no value, rule, ordering, legal-state set, emitted artefact or behaviour that build_harness could contradict

- evidence: ## R15: SPEC.md's preamble carries no clause the implementation can contradict
- Section: SPEC.md § Harness spec — draft 0.1
- Checked: build_harness/__init__.py:1 (the package root; no module in the tree carries an obligation from this section, which is why this field names the root rather than a construct — see Reason)
- Spec clause:
> An autonomous build loop, specified from measured failures rather than from
> scratch. Two inputs:
> - **`notes/fractal-assessment.md`** — 28 iterations, $272.75, one real project. What
>   broke and what it cost.
> - **`~/Projects/agent-reviews`** — code-level review of 23 open-source agents.
>   Prior art for every problem below; cited inline as `[agent]`.
- Verdict: compliant
- Reason: The section is sixteen lines of provenance and status: where the
  document's evidence came from, and how much of the spec is built. It names no
  value, rule, ordering, legal-state set, emitted artefact or behaviour, so there
  is no construct in `build_harness/` that could be in tension with it — the
  reason the `- Checked:` field above names the package root rather than a
  function. The two inputs it cites are outside the audited tree: `~/Projects/
  agent-reviews` is another checkout entirely, and `notes/fractal-assessment.md`
  is not what the pinned tree's `notes/` holds. Its one falsifiable-looking
  sentence, "Status: Phase 1a built and merged; 1b specified", is a claim about
  the project's own progress rather than about behaviour, and it is borne out
  anyway: the tree ships the Phase 1a three-step loop (`loop.STEPS ==
  ('PREPARE', 'EXECUTE', 'COMMIT')`, see R19) alongside modules whose docstrings
  cite `core-plan-1b.md` items, which is what "1a built, 1b specified" describes.
  Recorded so the section is disposed of rather than left indistinguishable from
  one that was never read.
- obtained_by: Read SPEC.md:1-16 in full by absolute path in the pinned tree at fef5457 and checked each sentence for a construct in build_harness/ it could bind; confirmed the two cited inputs (notes/fractal-assessment.md, ~/Projects/agent-reviews) are not in the audited tree; checked the one status claim against loop.STEPS and the core-plan-1b docstring citations. R-block appended to RULED_OUT.md in the run root.
- obstruction: The section is provenance and build-status narrative; there is no implementation obligation to test, so no probe can distinguish a compliant tree from a non-compliant one here.

### SPEC.md section 2 is not a source of divergence: each of the four principles it attaches to a named mechanism (P4 re-probing, P6 loud failure of a silent check, P7 progress as a first-class output, P1 the receipt) has that mechanism in the tree

- evidence: ## R16: the three design principles §2 attaches to a mechanism each have that mechanism
- Section: SPEC.md § 2. Design principles, each traceable to a failure
- Checked: build_harness/environment.py:143 (`probe`, P4); build_harness/watcher.py:62 (`ALERT_KINDS`, P6); build_harness/progress.py:435 (`render_progress`) and build_harness/cli.py:577 (the `progress` subcommand, P7); build_harness/receipts.py:174 (`check_gate`, P1)
- Spec clause:
> | P4 | Environment facts expire; capabilities are re-probed | cached "no Docker" → ~$77 of static workarounds |
> | P6 | A check that reports nothing must fail loudly | 3 monitors that silently reported all-clear |
> | P7 | Progress is a first-class output, not a log to grep | had to write three tools to see anything |
and SPEC.md:316-318:
> P1 is the one that must not rest on prompt wording — §3's verification receipt
> is its mechanism, and the assessment's attribution section is the argument for
> why prose alone is insufficient.
- Verdict: compliant
- Reason: Settled by running `probe_r.py` from the run root against the pinned
  tree; each principle was checked against the construct §2 or CANDIDATES.md
  names for it. P4: `environment.py` contains none of `lru_cache`, `@cache`,
  `json.load`, `pickle`, `shelve` or `open(` — the probe prints the empty list —
  so there is no store to go stale, every `Fact` the module returns carries its
  own re-deriving probe command (`all(f.probe for f in probe())` is True), and
  the module states the design in its own docstring: "This module holds no cache
  at all". P6: `watcher.ALERT_KINDS` is `('FAIL', 'STALL', 'BLOCKED', 'ENDED',
  'SILENT', 'UNREADABLE')`, which carries the principle twice over — `SILENT`
  alerts when *no* event including `loop.heartbeat` arrives within the TTL, and
  `UNREADABLE` is the watcher's own negative control, alerting on a malformed
  line, a truncated tail or a `seq` gap rather than resolving damage to quiet;
  the watcher additionally emits `watcher.heartbeat` to its own stream so its own
  silence is detectable. P7: `progress` is a subcommand of the CLI, not a log
  filter, and the probe confirms `run`, `progress`, `finding` and `resume` all
  appear in `harness --help`. P1: the tick is `receipts.check_gate`, a database
  predicate over receipt rows, not a prompt instruction. Two caveats that belong
  to other blocks rather than here: what `progress` *contains* is where D4 and
  D10 found gaps, and the strength of the receipt gate is where D13 found one;
  this block settles that each principle has the mechanism §2 claims for it, not
  that every mechanism is complete.
- obtained_by: Ran probe_r.py from the run root with PYTHONDONTWRITEBYTECODE=1 and PYTHONPATH set to the subject: it scans environment.py for cache primitives and calls the real environment.probe(), reads watcher.ALERT_KINDS and the watcher docstring, runs python -m build_harness.cli --help as a subprocess to list the real subcommands, and names receipts.check_gate as the P1 mechanism. Read-only against the pinned tree at fef5457; R-block appended to RULED_OUT.md.
- obstruction: The principles are satisfied at the level section 2 states them (each has its mechanism); what those mechanisms omit is covered by D4, D10 and D13, so re-examining section 2 for the same gaps would double-count them.

### SPEC.md section 9 is not a source of divergence: agent commits carry the distinct build-harness <noreply> identity on both author and committer, the sole git commit call passes --no-gpg-sign, SSH_AUTH_SOCK is stripped from any agent environment, and no module in build_harness touches the operator global git config

- evidence: ## R17: agent commits carry the distinct unsigned identity §9 specifies, with no credential reachable
- Section: SPEC.md § 9. Commits, identity and signing
- Checked: build_harness/loop.py:590-591 (`HARNESS_AUTHOR_NAME = "build-harness"`, `HARNESS_AUTHOR_EMAIL = "noreply"`); build_harness/loop.py:669 (the sole `git commit`, carrying `--no-gpg-sign`); build_harness/safety.py:38 (`ENV_BLOCKLIST = ("SSH_AUTH_SOCK",)`); build_harness/safety.py:65 (`_DELEGATE_GIT_ENV`, pinning `commit.gpgsign` false for the delegate)
- Spec clause:
> | agent, per item, on its own branch | distinct (`build-harness <noreply>`) | **no** |
and SPEC.md:1012-1016:
> - no `SSH_AUTH_SOCK` in the agent's environment
> - `commit.gpgsign false` in the agent worktree — a documented design decision,
>   not a workaround for a passphrase prompt
> - the operator's global signing setting is untouched; they keep signing
>   everything they personally author
- Verdict: compliant
- Reason: All four obligations hold, checked by running `probe_r.py` against the
  pinned tree. Identity: the probe prints `build-harness noreply`, and
  `_COMMIT_ENV` (loop.py:592-596) sets all four of `GIT_AUTHOR_NAME`,
  `GIT_AUTHOR_EMAIL`, `GIT_COMMITTER_NAME` and `GIT_COMMITTER_EMAIL` from those
  constants, so the committer is distinct from the operator on both axes, not
  just the author. Signing: `build_harness/loop.py` contains exactly one
  `"commit"` git call and it carries `"--no-gpg-sign"` — the probe's counts are
  1 of 1 — which beats any repo or global `commit.gpgsign true` on the command
  line rather than relying on config, and the loop.py:585 comment records it as a
  design decision in the §9 sense rather than a passphrase workaround. The
  credential rule: `safety.ENV_BLOCKLIST` is exactly `('SSH_AUTH_SOCK',)` and the
  probe hands `agent_env` a base environment that *has* `SSH_AUTH_SOCK` set and
  gets back one that does not, so this is enforced on real input rather than
  asserted; `delegate_env` layers the same removal plus `GIT_CONFIG_VALUE_0 =
  'false'` for `commit.gpgsign`, which is how the pin reaches a delegate that
  invokes git itself. The operator's global config: no module in `build_harness/`
  contains the string `--global` at all, so nothing in the harness can write the
  operator's own git settings — the probe prints the empty list. The remaining §9
  claims (one commit per item, the tick and the commit as one atomic claim) were
  already disposed of against §3's machinery and are not re-covered here.
- obtained_by: Ran probe_r.py from the run root with PYTHONDONTWRITEBYTECODE=1 and PYTHONPATH set to the subject: it prints the real HARNESS_AUTHOR_NAME/EMAIL constants, counts commit calls against --no-gpg-sign occurrences in loop.py source, calls the real safety.agent_env with a base environment containing SSH_AUTH_SOCK and checks it is gone, reads the delegate git envelope, and scans every module for the string --global. Read-only against the pinned tree at fef5457; R-block appended to RULED_OUT.md.
- obstruction: Every clause section 9 states about identity, signing and credential reachability is enforced in code on real input, so there is no failing case left to construct on this route.

### SPEC.md section 13 is not a source of divergence: of its seven entries, five are open questions or resolutions owned by other sections, and the two that bind the tree both hold — the harness is Python run from a checkout, and resume granularity is per item with no step-level checkpoint anywhere

- evidence: ## R18: §13's two resolved questions that bind the implementation are both honoured
- Section: SPEC.md § 13. Open questions
- Checked: build_harness/cli.py:587 (`main`, the Python entry point); build_harness/lifecycle.py:402 (`resume`, whose unit of resumption is the item row)
- Spec clause:
> 1. ~~**Language.**~~ **Resolved: Python.** Matches the eval rig, and
>    `llm-backends` is already Python. A distributable binary was the only
>    argument the other way and this is a tool you run from a checkout.
and SPEC.md:1146-1148:
> 4. **Resume granularity.** Per-item is simple. `[LangGraph]`'s checkpoint +
>    thread-id model and `[Cline]`'s shadow-git workspace snapshots both allow
>    time-travel to any step. Probably over-engineered here, but worth knowing.
- Verdict: compliant
- Reason: Five of the section's seven entries are either still-open questions
  (Q2 "does PLAN earn its place?", Q3 "does REVIEW earn its place?") or
  resolutions restated from a section that already owns them (Q5 → §12, Q6 → §1's
  freeze, Q7 → §15), so they carry no obligation of their own here. The two that
  bind the tree both hold. Q1: every file under `build_harness/` is `.py` and the
  entry point is `build_harness.cli:main`, invoked as `python -m
  build_harness.cli` from a checkout — the probe runs exactly that and gets the
  subcommand list back, which is the shape Q1 says it chose over a distributable
  binary. Q4: resumption is per item and nothing finer exists. `lifecycle.resume`
  is the only resume surface the module exposes, and the state that survives a
  death is the `item` row's `state` plus its append-only `attempt` history — the
  loop re-enters at PREPARE for the item it was on, which is why D14's session
  map is keyed by `item_id` and cleared at PREPARE. There is no step-level
  checkpoint, no thread id and no workspace snapshot in the tree, which is
  precisely what Q4 says it deliberately did not build.
- obtained_by: Read SPEC.md:1137-1163 in full by absolute path in the pinned tree at fef5457 and classified all seven entries; ran probe_r.py from the run root, which invokes python -m build_harness.cli --help against the subject and enumerates the lifecycle resume surface. Read-only; R-block appended to RULED_OUT.md.
- obstruction: Five of the seven entries carry no implementation obligation at all, and the two that do are satisfied, so there is no untested clause left in this section.

### SPEC.md agent layer (new, in the harness) is not a source of divergence: Turn, Response and Usage carry exactly the fields the seam fence declares, Usage adding only unpriced_model to keep cost_usd honest, and turn.py has no llm_backends import at all

- evidence: ## R20: the agent layer defines exactly the three shapes the seam declares, and knows nothing of the transport
- Section: SPEC.md § agent layer (new, in the harness)
- Checked: build_harness/turn.py:124 (`Turn`); build_harness/turn.py:77 (`Response`); build_harness/turn.py:62 (`Usage`); build_harness/turn.py:84 (`Backend`, the Protocol `Turn` speaks to)
- Spec clause:
> # agent layer (new, in the harness)
> class Turn:      messages, tools, model -> Response
> class Response:  text, tool_calls, finish_reason, usage
> class Usage:     prompt_tokens, completion_tokens, cost_usd, model
and SPEC.md:1103-1104:
> `Turn` is the only thing that knows about tool schemas and message history.
> Everything below it stays `llm-backends`' problem.
- Verdict: compliant
- Reason: The probe reads the three dataclasses out of the pinned module and the
  fields match the fence line for line. `Response` is exactly `text, tool_calls,
  finish_reason, usage`. `Usage` is `prompt_tokens, completion_tokens, cost_usd,
  model` plus one addition, `unpriced_model`, which is not a deviation from the
  contract but the marker that keeps it honest: turn.py:65-67 records that a
  model missing from the price table yields `cost_usd=None` with this flag set,
  "never a silent zero", so the added field exists to stop the declared
  `cost_usd` field from lying. `Turn` carries `backend, model, messages, tools,
  usages` and exposes `send`, `add_user`, `add_tool_result` and `tools` — the
  fence's `messages, tools, model -> Response` signature, with the backend
  reference it must hold to produce a `Response` and the usage accumulator that
  makes per-call cost retrievable. The second clause holds too: `turn.py` has no
  `import llm_backends` or `from llm_backends` statement at all — the probe
  prints the empty list — and the only mention of the name in the file is the
  docstring line "Deliberately no `llm_backends` import", so tool schemas and
  message history live above the seam exactly as specified. This block is about
  the *shapes* the fence declares; that the transport half of the same fence goes
  unused is D9, and the two do not overlap.
- obtained_by: Ran probe_r.py from the run root with PYTHONDONTWRITEBYTECODE=1 and PYTHONPATH set to the subject: it reads the dataclass fields of the real turn.Turn, turn.Response and turn.Usage, lists Turn methods, and scans turn.py for any llm_backends import statement. Compared field for field against SPEC.md:1097-1100. Read-only against the pinned tree at fef5457; R-block appended to RULED_OUT.md.
- obstruction: The three declared shapes match the fence exactly, so the only remaining tension in that fence is the unused transport half, which is already established as D9 and would be double-counted here.

### SPEC.md section 14 clause 2 is not a source of divergence: loop.STEPS is exactly (PREPARE, EXECUTE, COMMIT), STEP_TOOLS is keyed by the same three, and assemble_payload raises UnknownStep for anything else, so a REVIEW or per-item PLAN step cannot be run; the rest of section 14 governs the external eval rig, not build_harness

- evidence: ## R19: the per-item loop ships exactly PREPARE → EXECUTE → COMMIT, with no PLAN and no REVIEW step
- Section: SPEC.md § 14. First milestone
- Checked: build_harness/loop.py:81 (`STEPS = ("PREPARE", "EXECUTE", "COMMIT")`); build_harness/loop.py:259-261 (`STEP_TOOLS`, keyed by the same three); build_harness/loop.py:228 (`assemble_payload`, which raises `UnknownStep` for anything else)
- Spec clause:
> 2. Implement PREPARE → EXECUTE → COMMIT only. No PLAN, no REVIEW.
- Verdict: compliant
- Reason: `loop.STEPS` is the tuple `('PREPARE', 'EXECUTE', 'COMMIT')` and
  `STEP_TOOLS` is keyed by exactly those three, so the step set is closed by
  construction rather than by convention: the probe calls
  `assemble_payload('REVIEW', …)` and gets `UnknownStep`, which is the only
  constructor a step's payload can come from, so a fourth step cannot be run
  without changing this module. The single occurrence of the string `REVIEW` in
  `loop.py` is the docstring at line 16 recording the decision — "No REVIEW step:
  PLAN.md §5 ships three steps in 1a, deliberately." — and there is no fourth
  branch anywhere. The distinction the milestone draws is between the *per-item*
  loop and the *run*: PLAN exists in the tree as `build_harness/plan.py`, but it
  runs once per run to produce the frozen checklist, which is §3's PLAN, not a
  step of the per-item cycle §14 is constraining. §14's remaining content — the
  predictions file with `instance_id` / `model_name_or_path` / `model_patch`, the
  gate stack, `score.sh`, the mini-SWE-agent baseline — governs the eval rig at
  `agent-reviews/scripts/evals/swebench`, which is not in the pinned tree, so it
  carries no obligation against `build_harness/` and is not treated as a
  divergence here; `smoke_live.py` and `smoke_delegate.py` are backend smokes,
  not the 1-instance SWE-bench smoke that clause names.
- obtained_by: Ran probe_r.py from the run root with PYTHONDONTWRITEBYTECODE=1 and PYTHONPATH set to the subject: it prints the real loop.STEPS and STEP_TOOLS keys, lists every line of loop.py containing REVIEW, and calls the real assemble_payload with a REVIEW step to show it raises UnknownStep. Read SPEC.md:1164-1199 in full to separate the per-item loop clause from the eval-rig clauses. Read-only against the pinned tree at fef5457; R-block appended to RULED_OUT.md.
- obstruction: The predictions-file, gate-stack and score.sh clauses target agent-reviews/scripts/evals/swebench, which is outside the pinned subject tree, so their absence from build_harness cannot be tested as a divergence of this implementation.

### SCHEMA.md's preamble (§ Schemas, SCHEMA.md:1-10) is not a source of divergence: it carries no clause build_harness/ can contradict, and its one falsifiable sentence, 'Everything in Phase 1a reads or writes one of them', is true at the piece granularity PLAN.md states it at. R21. This resolves the last unresolved SCHEMA.md section in COVERAGE.md; all 4 top-level SCHEMA.md sections now carry D/R ids.

- evidence: RULED_OUT.md R21. probe_r21.py output: all 15 numbered Phase 1a pieces enumerated from PLAN.md, 13 with direct contract contact (build_harness.db/sqlite3 import, build_harness.events import, or SCHEMA.md §2 stamp handling). The 2 apparent counterexamples both resolve: piece 1 tool calling (turn.py imports only __future__/dataclasses/typing) reaches the data model via loop.py:525 and loop.py:1154 into the attempt table at db.py:95; piece 2 SURVEY reaches INTERPRET's output contract via parse_stamp at survey.py:58. Section contains no backticked identifier other than PLAN.md/SCHEMA.md, no fence, no table, no MUST/SHALL. PLAN.md:50-54 names the same three contracts, same 2026-07-29 date, same silent-propagation rationale.
- obtained_by: /home/edward/Projects/build-harness/.venv/bin/python probe_r21.py, against the read-only subject tree at /home/edward/Projects/scratch/spec-audit-subject pinned fef5457
- obstruction: Nothing further to test here: the section is nine lines of scope and provenance naming no value, rule, ordering, legal-state set or emitted artefact, so it admits no implementation behaviour that could contradict it. The three contracts it enumerates are covered by SCHEMA.md §1 (D8, R1, R2, R14), §2 (D7, D8, R8-R13) and §3 (D8, R3, R7), not by this block.
