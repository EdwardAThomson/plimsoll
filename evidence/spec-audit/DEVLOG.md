## 2026-07-30 — i_7a0f28c287f4 — Confirm subject integrity, then create the run-root record scaffold: COVERAGE.md listing every top-level (# / ##) heading of the subject's SPEC.md and SCHEMA.md verbatim as '- SPEC.md § <heading> — status: TODO', plus FINDINGS.md and RULED_OUT.md documenting the frozen record format (D-block: '## D<n>: title', '- Section:', '- Implementation: build_harness/<file>.py:<line>', '- Spec clause:' followed by '> ' verbatim quote lines, a fenced command block, '- Observed output:', '- Exit status: <n>', '- Divergence:'; R-block: '## R<n>: title', '- Section:', '- Checked: build_harness/<file>.py:<line>', '- Spec clause:' + '> ' quote, '- Verdict: compliant', '- Reason:'), and git-commit them in the run root.

Item complete. Nothing was left to commit from EXECUTE; this step re-verified and committed the regenerated ledger.

```
COMMIT NOTE — item i_7a0f28c287f4 — DONE

STATE
- Run root clean at b69f0f8. Two commits this item:
    9a2a8cf  scaffold (COVERAGE.md, RULED_OUT.md, FINDINGS.md)
    b69f0f8  regenerated ledger carrying the scaffold-commit finding
- Tracked at HEAD: ASSUMPTIONS.md COVERAGE.md FINDINGS.md RULED_OUT.md SPEC.md
  checklist.yaml
- Subject re-checked last thing: fef54573c058024e2b135ece61d0f7e49a035279,
  0 lines of porcelain. Untouched.

VERIFY (re-run verbatim at commit time, all exit 0)
  SUBJECT_INTACT / NO_SUBJECT_COPY / SECTIONS 23 MISSING 0 / SCAFFOLD_LABELS 9 MISSING 0

FINDING RECORDED THIS STEP
  f_380abeae3b80  scaffold is committed at 9a2a8cf and verifies pass against
                  committed content (not just working-tree state)

CARRIED-OVER HAZARD, still live for every future step
FINDINGS.md is harness-owned. Do not write it by hand: findings.py:203 rewrites
it whole on every insert, and findings.py:193-198 refuses to overwrite an
unstamped file, which would break all later recording. The D-block template
lives in the finding store (f_87c509989957) precisely so it survives. Any step
that records a finding dirties FINDINGS.md, so commit it afterwards.

KNOWN WART
f_e4e466ae443e states the section count as 22/18 and is wrong; f_28f7fe5cca9e
corrects it to 23 (19 SPEC.md + 4 SCHEMA.md). Both render in FINDINGS.md and in
`harness progress` output, the wrong one first, because the finding CLI has no
delete. Anyone reading the ledger should take the later figure. COVERAGE.md
itself has the correct 23 lines.

NEXT
Scaffold is ready; no section has been examined yet. All 23 COVERAGE.md lines
are still TODO. Per-section workflow: pick a line, locate the governing clause,
then either record a D-block finding (--established, in the frozen shape) or an
R-block in RULED_OUT.md (--ruled-out, needs --obstruction), and flip that
COVERAGE.md line in the same step. Reproductions run with
PYTHONDONTWRITEBYTECODE=1 and PYTHONPATH pointed at the subject by absolute
path, cwd in the run root, subject re-verified afterwards. Never grep
/home/edward/Projects/build-harness: it is a descendant of the subject with
identical filenames and yields false line references.
```


---

## 2026-07-30 — item i_bba27e706cfa

WHAT THE ITEM ASKED FOR
Read the subject's SPEC.md and SCHEMA.md end to end by absolute path; write
run-root CANDIDATES.md enumerating, under each verbatim section title, every
testable claim and the build_harness/<file>.py path(s) that would implement it;
commit it.

WHAT WAS DONE
- Read /home/edward/Projects/scratch/spec-audit-subject/SPEC.md (1375 lines) and
  SCHEMA.md (372 lines) end to end, in place, by absolute path.
- Wrote CANDIDATES.md: all 23 fence-blind top-level sections quoted verbatim,
  203 numbered candidates C1-C203, each mapped to existing build_harness modules.
  Three sections carry 'no testable claim' (SPEC.md preamble, SCHEMA.md preamble,
  and the eval-rig remainder of SPEC.md section 14).
- Committed CANDIDATES.md alone at 5190b68, before any auditing began.
- Then audited the highest-specificity candidates and recorded four results.

COMMITS
    5190b68  CANDIDATES.md (203 candidates over 23 sections)
    this one COVERAGE.md status flips, RULED_OUT.md R1, regenerated FINDINGS.md,
             this DEVLOG entry

VERIFY (re-run verbatim at commit time)
    SECTIONS 23 UNCOVERED 0 PATHS 32 BADPATHS 0    exit 0

FINDINGS RECORDED THIS ITEM
  f_dd6f43226eb5  the spec decomposes into 203 testable candidates over 23
                  sections, every cited implementation path existing
  f_2b307e9bd115  D1 the run ceiling is never set and ceiling.alert never emitted
  f_86d10e2b7f0a  D2 max_step_cost is specified but wholly absent
  f_4a8c0d021ed3  D3 no startup check that a cap sits above the observed median
  f_fcae0ecd2414  R1 (ruled out) attempts-per-item bound, failure counter and
                  promotion gate are compliant; closes C38 C39 C42 C56 C157 C158
  f_142792924710  the reproduction method provably targets the pinned subject,
                  not the running harness, and all ten cited file:line refs check

COVERAGE MOVED
  SPEC.md section 3   TODO -> IN PROGRESS (D2 divergent; R1 compliant)
  SPEC.md section 5   TODO -> IN PROGRESS (D1, D3 divergent)
  SCHEMA.md section 1 TODO -> IN PROGRESS (R1 compliant)
  The other 20 lines are still TODO.

HAZARD CLEARED
DEVLOG previously warned that /home/edward/Projects/build-harness is a
descendant of the subject with identical filenames and yields false line
references. That hazard is now bounded rather than merely avoided: printing
module.__file__ under PYTHONPATH=<subject> shows every import resolving inside
spec-audit-subject, and every file:line cited so far was re-read from the
pinned tree by absolute path. Recorded as f_142792924710. The rule still
stands for grep: point it at the subject by absolute path, never at
/home/edward/Projects/build-harness.

HAZARDS STILL LIVE
- FINDINGS.md is harness-owned and rewritten whole on every insert; D-blocks and
  R-blocks must travel inside the --evidence field, never be typed into the file.
- The harness binary is not on PATH; use
  /home/edward/Projects/build-harness/.venv/bin/harness.
- Evidence text carries backticks, quotes and $; invoke harness finding through a
  Python subprocess.run argument list, never a shell-quoted command line.
- A bash call beginning `cd <subject>` leaves the shell there for the next call.
  Use git -C <run root> for every write.

NEXT
Highest-confidence remaining targets, in order: C191/C192 (the 24 declared event
types and their data fields, db.py EVENT_TYPES against the actual emitters),
C150/C154 (run and item CHECK constraints and defaults), C169/C170 (the done
gate and the assertion-count drop halt in receipts.py).
## 2026-07-30 — i_bba27e706cfa — Read the subject's SPEC.md and SCHEMA.md end to end by absolute path and write run-root CANDIDATES.md enumerating, under each section title quoted verbatim from the documents, every testable claim that section makes and the build_harness/<file>.py path(s) that would implement it (write 'no testable claim' for purely descriptive sections); commit it.

COMMIT done. Note for the next step:

**Item i_bba27e706cfa is committed and complete.** Verify re-run verbatim at commit time: `SECTIONS 23 UNCOVERED 0 PATHS 32 BADPATHS 0`, exit 0. Run root clean at `d45a0d8`. Subject re-checked last thing: `fef54573c058024e2b135ece61d0f7e49a035279`, zero lines of porcelain, never written to.

Three commits for this item: `5190b68` (CANDIDATES.md alone, before any auditing), `93feab0` (first audit results), `d45a0d8` (ledger sweep). `grep -c i_bba27e706cfa DEVLOG.md` returns 1, so the per-item DEVLOG obligation is discharged.

**Six findings recorded**, three of them divergences with full D-blocks in the finding store: `f_2b307e9bd115` (D1, run ceiling never set and `ceiling.alert` never emitted), `f_86d10e2b7f0a` (D2, `max_step_cost` wholly absent), `f_4a8c0d021ed3` (D3, no startup cap-below-median check), `f_fcae0ecd2414` (R1, retry-limit family compliant, closes C38/C39/C42/C56/C157/C158), plus `f_dd6f43226eb5` (the 203-candidate enumeration) and `f_a177c8807bd1` (this commit).

One thing worth flagging, since it could have invalidated everything: `/home/edward/Projects/build-harness` is a descendant of the subject with identical module names, and the probes ran under that venv's interpreter. I checked rather than assumed. `module.__file__` for every imported module resolves inside `spec-audit-subject`, and all ten cited `file:line` references were re-read from the pinned tree and hold. Recorded as `f_142792924710`. The grep rule still stands: point it at the subject by absolute path.

**COVERAGE.md now reads:** SPEC.md §3 `IN PROGRESS (D2 divergent; R1 compliant)`, SPEC.md §5 `IN PROGRESS (D1, D3 divergent)`, SCHEMA.md §1 `IN PROGRESS (R1 compliant)`. The other 20 lines are still TODO, so 20 of 23 sections are untouched and the three in progress are only partly disposed.

Next targets in descending confidence: C191/C192 (the 24 declared event types and their `data` fields, `db.py:EVENT_TYPES` against the actual emitters), C150/C154 (run and item CHECK constraints and defaults), C169/C170 (the `done` gate and the assertion-count drop halt in `receipts.py`).

Live hazards for whoever picks this up: `FINDINGS.md` is harness-owned and rewritten whole on every insert, so D-blocks and R-blocks must travel inside `--evidence` and never be typed into the file; the `harness` binary is at `/home/edward/Projects/build-harness/.venv/bin/harness`, not on PATH; evidence text carries backticks, quotes and `$`, so invoke `harness finding` through a Python `subprocess.run` argument list rather than a shell command line; and a bash call beginning `cd <subject>` leaves the shell there for the next call, so use `git -C <run root>` for every write.


## 2026-07-30 — i_403fb8d895b5 — establish and record divergences in the frozen D-block format

The item's own acceptance check reads `FINDINGS.md` by splitting on a column-0
`## D<n>`. D1-D3 had been recorded with their blocks indented two spaces, so
the check saw zero blocks. PREPARE settled why the fix is safe: the findings
renderer prefixes only the *first* line of a multi-line `--evidence` value, so
every later line lands at column 0 verbatim (`f_8e5697f347cf`).

Three new divergences, each recorded and committed as it was established:

- **D4** (`f_615214052866`, commit `71c6bf6`) — SPEC.md:445-446 requires a
  stalled window on two channels, `progress` and the event stream.
  `stall.check_stall` fires correctly and emits `stall.detected`; the string
  `stall` does not occur anywhere in `progress.py`. The probe drives three real
  failing attempts through the queue and prints the whole rendered report: no
  stall line. SPEC.md:728 makes this worst on a subscription backend, where
  stall detection is named the primary signal.
- **D5** (`f_2d7736d1695e`, commit `30cc3da`) — `LATER.md` has no writer. The
  name occurs twice in `build_harness/`: a filename in the audit's read set
  (`audit.py:49`) and a docstring aside. A complete closed run driven through
  the project's own `e2e_closed._run` produces every other operator file and
  not this one.
- **D6** (`f_82779446aa86`, commit `0b9b6c2`) — `BLOCKED.md` is written at
  exactly one site, `audit.py:240`, reachable only from the DOC AUDIT. Driving
  both moments SPEC.md:895 names (exit 2, attempt exhaustion) through the real
  queue leaves a blocked row and a `blocked.raised` event carrying the owed
  command, and no file at all.

Then D1-D3 were re-issued unindented (`f_3fc363a6d25d`, commit `2419130`) after
re-running all three probes against the pinned tree: each reproduced its
recorded output byte for byte, exit 0. Both item verifies now pass:
`DIVERGENCES 6 BAD 0` and `EXECUTED_REPROS 16`.

COVERAGE.md moved SPEC.md §1 to `IN PROGRESS (D5)`, §3 to `(D2, D4, D6; R1)`,
§5 to `(D1, D3, D4)`, §7 to `(D4, D5, D6)`. Sixteen of 23 sections remain TODO.

The three divergences share a shape worth naming for whoever picks this up: the
spec assigns an obligation to a named operator-facing channel, the
implementation builds the state correctly and never renders it. Cheapest
remaining candidates of the same shape are C104/C107's blocked-by-machine
versus blocked-by-design distinction and C197's `audit.ran` payload.

## 2026-07-30 — i_403fb8d895b5 — COMMIT: six rule-outs recorded, item closed

EXECUTE left six candidates examined and found compliant but never recorded,
which makes them invisible to the run and leaves the ground open to be covered
twice. Closed that gap here rather than carrying it forward. Each was
re-confirmed by execution, not by memory of having read the code: one
consolidated probe plus a short second one for the progress renderer.

`R2` (`f_72e18a5d1628`) SCHEMA.md §1's DDL — 21 asserted properties of a real
`db.open_db` database, all passing. `R3` (`f_a02e761322dc`) the event-type
registry — the §3 table parsed out of the pinned document and diffed against the
imported `EVENT_TYPES`, empty difference both ways. `R4` (`f_5483ab3351b1`)
`ceil(1.5 × items)` over 200 inputs. `R5` (`f_ec10fa2cae43`) the four presets.
`R6` (`f_59b4eb0a306c`) distance to goal reported unknown, nothing estimated.
`R7` (`f_57a57974ca60`) the per-step `loop.heartbeat`.

R7 is the one worth remembering: `loop.py` contains no occurrence of the string
`loop.heartbeat`, which reads like D1's shape exactly. It is not. The beat is
injected — `lifecycle.poll_control` beats, and lifecycle.py:376 hands that
callable to `run_item` as `control`. A real closed run emits 10 heartbeats
against 2 item boundaries. A grep-only pass would have filed a false divergence
here, so the rule for the rest of this audit is that an absent string is a lead,
never a finding, until a run confirms the behaviour is absent too.

Both item verifies still pass after the six inserts: `DIVERGENCES 6 BAD 0` and
`EXECUTED_REPROS 22`. COVERAGE.md now has 6 of 23 sections in progress and 17
TODO; every one of the six carries at least one disposed clause.
## 2026-07-30 — i_403fb8d895b5 — Establish and record divergences in FINDINGS.md in the frozen D-block format, each naming build_harness/<file>.py:<line>, quoting verbatim on '> ' lines the SPEC.md or SCHEMA.md clause it contradicts, and carrying a read-only, non-interactive demonstration command (using the absolute /home/edward/Projects/build-harness/.venv/bin/python, never bare python, never an fnm path) that imports or invokes the implementation, with its observed output and exit status pasted in; record each with the harness finding command and git-commit it as it is established, not batched.

COMMIT done. Note for the next step:

**Item i_403fb8d895b5 is committed and durable at `8ab3ad9`.** Run root clean, no stray probe dirs. Subject intact at `fef5457`, zero porcelain, no `__pycache__`. Both item verifies pass against committed content: `DIVERGENCES 6 BAD 0` and `EXECUTED_REPROS 22`.

**COMMIT input said 0 files staged** because EXECUTE had already committed each divergence as it was established. The real work of this step was closing a gap EXECUTE left: it examined six candidates, found them compliant, and never recorded them. Unrecorded results are invisible to the progress report and the stall detector, so I re-confirmed each by execution (not by recall) and recorded it.

**Six rule-outs recorded, R2-R7 in RULED_OUT.md and in the finding store:** SCHEMA.md §1's DDL (`f_72e18a5d1628`, 21 asserted properties of a real `db.open_db` database, all passing); the event-type registry (`f_a02e761322dc`, §3's table parsed out of the pinned document and diffed against the imported `EVENT_TYPES`, empty difference both ways); `ceil(1.5 × items)` over 200 inputs (`f_5483ab3351b1`); the four presets (`f_ec10fa2cae43`); distance-to-goal (`f_59b4eb0a306c`); the per-step `loop.heartbeat` (`f_57a57974ca60`).

**One methodological result worth carrying forward.** R7 nearly became a false D-block. `loop.py` contains no occurrence of the string `loop.heartbeat`, which is exactly D1's shape (a registered event with no emitter). It is not a divergence: the beat is injected, `lifecycle.poll_control` calls `_beat` and lifecycle.py:376 hands that callable to `run_item` as `control`. A real closed run emits 10 heartbeats against 2 item boundaries. So an absent string is a lead, never a finding, until a run confirms the behaviour is absent too. D1, D4, D5 and D6 all survive that test; each was confirmed by driving the real code path, not by grep alone.

**COVERAGE.md:** 6 of 23 sections now in progress, 17 TODO. §1 `(D5; R5)`, §3 `(D2, D4, D6; R1, R4)`, §5 `(D1, D3, D4)`, §7 `(D4, D5, D6; R6)`, SCHEMA §1 `(R1, R2)`, SCHEMA §3 `(R3, R7)`.

**Next targets.** The productive shape so far is "the spec assigns an obligation to a named operator-facing channel, the implementation builds the state and never renders it" — D4, D5 and D6 all fit. Remaining candidates of that shape: C107 (blocked-by-machine versus blocked-by-design, which D6 notes is unrendered and is a distinct clause), C197 (`audit.ran` carrying the `{question, finding}` entries themselves, not just a count), C89 (the open-run report's required fields against `_render_open`), C93/C94 (watcher alert kinds and watching the watcher). Untouched sections with the most testable claims are SPEC.md §4 (context strategy, C68-C73) and SCHEMA.md §2 (the INTERPRET/PLAN output contract, C175-C186).

**One weak lead deliberately not written up**, so it is not rediscovered as new: `loop.py:1354-1355` calls `audit.append_devlog` immediately before `audit.devlog_mentions`, so the COMMIT gate SPEC.md:460-462 calls a structural obligation can only fail on a write error (confirmed experimentally: the gate returns True even for an empty summary). It is a real dead check, but observable behaviour does not contradict the quoted clause, so it belongs in prose or a caveated R-block rather than as a D-block.


## 2026-07-30 — i_d7d132b8a93f — seven rule-outs, two divergences, SCHEMA.md §2 closed out

The item's verify already passed on entry (`RULEOUTS 7 BAD 0`), so the work was
not the check but the ground: 173 of 203 candidates were undisposed and fifteen
sections had never been touched. Took SCHEMA.md §2, the largest wholly-untouched
section, and drove all twelve of its candidates to a verdict.

**Rule-outs R8-R13**, each committed as it was established: the six pre-freeze
validations, all fatal, with no file written and no rows loaded on an invalid
checklist (`f_f0bc785e79ae`); `checklist.yaml`'s shape, its `regenerable: false`
stamp and post-freeze immutability, all six write attacks on frozen rows blocked
by trigger (`f_ce2d3c2f9407`); the stamp parser's fail-safe, fourteen inputs and
one accepted (`f_ae5c0b2effca`); `scope` optional and advisory (`f_5abe0836e944`);
the generated `SPEC.md` section contract, including `run.goal` byte-identical to
the `## Goal` paragraph (`f_90ad85efb25d`); `FINDINGS.md` as a whole-file
rendering of its table (`f_ef36d7721072`).

**Two divergences, both found while checking candidates that looked compliant.**
D7 (`f_4d71aa277b82`): `audit.append_devlog` writes `DEVLOG.md` with a bare
`open("a")` and no provenance stamp, against SCHEMA.md:226. The consequence is
executable — the harness's own `_write_stamped` raises `RefusingHumanOverwrite`
on the log it wrote itself, while accepting `SPEC.md`, `ASSUMPTIONS.md` and
`checklist.yaml`. D8 (`f_194ba48a96a7`): the `assumption` table has no writer at
all, so `ASSUMPTIONS.md` is rendered from an in-memory tuple and the specified
flow is inverted — the file is the only record.

**R14 (`f_96484457bbbc`) bounds D8** rather than leaving it open-ended. Nine of
the ten tables the schema creates have a writer and are populated by a real run;
`assumption` alone has neither. Worth keeping as a method: after establishing an
absence, sweep the same shape across its siblings, so the finding lands as "one
hole" rather than as an unquantified worry.

**Method that produced both divergences:** checking a document's *format* passes
easily; asking "where is the row behind it?" is where D8 came from. SCHEMA.md §1
declares tables and §2 calls the documents renderings of them, so the two halves
have to be checked separately. R10 and R13 are deliberately scoped to one half
each, with the failing half cross-referenced, rather than being written as
whole-clause pass marks that would have buried D7 and D8.

**One deliberate non-finding**, recorded as a caveat inside R12 so it is not
rediscovered: `e2e_open._run` leaves `run.goal` disagreeing with its own
generated `## Goal` paragraph, because that fixture hard-codes a goal at
e2e_open.py:192 and never performs the cli.py:218 update. Fixture artefact, not
the shipped path.
## 2026-07-30 — i_d7d132b8a93f — Record in RULED_OUT.md, in the frozen R-block format, every candidate claim that was examined and found compliant: the section, the verbatim '> ' quoted clause, the build_harness/<file>.py:<line> checked, the verdict, and the reason it is compliant, so the same ground is not re-covered; commit each as it is established.

**COMMIT done. Note for the next step:**

**Item i_d7d132b8a93f is committed and durable at `6088e7d`.** Both verifies pass against committed content: `RULEOUTS 14 BAD 0` (exit 0) and `DIVERGENCES 8 BAD 0`. Run root clean, no stray probe directories, no copy of the subject anywhere in it. Subject re-checked last thing: `fef54573c058024e2b135ece61d0f7e49a035279`, zero porcelain, no `__pycache__`.

**COMMIT input said 0 files staged** because EXECUTE committed each result as it was established, which is what the item asks for. Ten commits carry this item; 19 commits in the run now touch `FINDINGS.md` or `RULED_OUT.md`, so item #8's three-commit floor is met several times over.

**Two things were owed and are now done.** The DEVLOG entry for this item was missing (`grep -c i_d7d132b8a93f DEVLOG.md` returned 0, now 1). And EXECUTE's handoff named a cheap sweep as the next target; it was cheap enough to finish here rather than defer, so it is recorded rather than carried.

**R14 (`f_96484457bbbc`) bounds D8.** Nine of the ten tables the schema creates have an `INSERT INTO` writer and are populated by a real run: closed/open row counts `run` 1/1, `item` 2/5, `verify_cmd` 2/5, `attempt` 2/8, `receipt` 2/8, `finding` 0/2, `event` 33/123. `assumption` alone has neither a writer nor a row. `item_scope` is empty in both scenarios for a stated reason, not a missing writer: neither declares scope, and R9's probe loaded 2 rows the moment one did. D8 is one hole, not a pattern.

**The method worth carrying:** after establishing an absence, sweep the same shape across its siblings in one command. It converts "something is missing" into either a bounded finding or a second finding, and it took one probe. The same sweep shape is unused for the event stream: `db.EVENT_TYPES` has 25 members and R3 confirmed the set matches the document, but *emission* has only been checked for a handful, and that check is exactly where D1, D4 and D8's event halves came from. A one-command sweep of each registered type against the streams of a real closed and open run would either close the remaining ~20 or surface more of the same shape.

**State of the surface.** SCHEMA.md §2 is fully disposed, all twelve candidates C175-C186, and is the first section in the run closed out completely. COVERAGE.md: SCHEMA §1 `(D8; R1, R2, R14)`, SCHEMA §2 `(D7, D8; R8-R13) — all 12 candidates disposed`, SCHEMA §3 `(D8; R3, R7)`, SPEC §1 `(D5; R5)`, §3 `(D2, D4, D6; R1, R4)`, §5 `(D1, D3, D4)`, §7 `(D4, D5, D6, D7; R6)`. Seven sections in progress, 16 still TODO.

**Next targets, in order:** the event-emission sweep described above; then SPEC.md §16's executor ownership split (`executor.py`, `turn.py`, `delegate_backend.py`, 8 candidates, wholly untouched); then C102's four lifecycle verbs and C103's five-operator-file disjointness, which D5, D6 and D7 have now half-read between them.


## 2026-07-30 — i_4f09cdc523ec — Drive every top-level section of the subject's SPEC.md to a resolved state in COVERAGE.md: replace each 'status: TODO' with the id(s) of the D-blocks and/or R-blocks that account for that section, so no SPEC.md section is left unaccounted for.

**Result: all 19 SPEC.md sections resolved.** Fifteen were TODO at the start of
the item; each now cites at least one D- or R-block that exists as a column-0
heading. Seven divergences (D9-D15) and six compliance rulings (R15-R20) were
established, taking the audit to D1-D15 and R1-R20. Verify against committed
content: `SPEC.md SECTIONS 19 UNRESOLVED 0`, exit 0.

**The seven divergences, one line each.** D9 — §12's seam fence names two
`llm_backends` imports as the untouched transport and both occur zero times in
the tree; `live_backend.py:175` reaches past the public surface into the private
`_get_anthropic_client` and calls `client.messages.create` itself, with a
harness-local price table. D10 — §4 asks for transport retries counted *and*
surfaced in `progress`; the count is written faithfully and the strings
`transport`, `retry` and `transport_retries` occur nowhere in `progress.py`. D11
— §8's "the agent cannot" holds for shell commands and fails for the harness's
own `read_file` tool, which returned a planted `.env` secret verbatim on the
same kernel where `cat .env` returned empty. D12 — §6's memory store does not
exist: ten tables and none is `memory`, the word in zero files. D13 — §10's
negative controls are optional at every layer, so an item whose only verify is
`true` earns `GateVerdict(status='ok')`. D14 — `DelegateExecutor` passes
`--resume` between steps, which SPEC.md:1325 says it does not. D15 — no line
budget exists anywhere in the tree and `loop.py` is 1412 lines.

**The method that produced five of the seven: ask which half of a two-half
clause is missing.** §4 says count *and* surface; §6 says two classes *stored*;
§8 says structurally unreachable *for the agent*, not for one execution path;
§10 says *every* verification. In each case the implementation ships the half
that is mechanical and drops the half that needs a second consumer — a renderer,
a store, a second dispatch path, a validation. D4 and D10 are the same shape
against the same module, which is why `progress.py` is now the single richest
source of divergence in this audit: two of §7's own signals never reach it.

**One shape that recurs and is worth naming.** Three of the seven divergences
are places where the code carries the vocabulary of the mechanism without the
mechanism: `db.py:186` registers `ceiling.alert` with no emitter (D1),
`db.py:108` stores `transport_retries` with no reader (D10),
`audit.py:49` lists `LATER.md` with no writer (D5). Grepping for a spec noun and
finding exactly one hit is the tell: one hit means a declaration and no user.

**A caveat recorded inside D13 rather than as a separate finding:** SCHEMA.md §1
and SPEC.md §10 disagree with each other about negative controls — the schema
says "where a negative control is defined", the spec says "every verification" —
and the code follows the weaker document. The divergence is against SPEC.md; the
document conflict is noted in the block so it is not rediscovered as a finding.

**Two sections were resolved by an existing block rather than new work.** §15's
sole forward-looking claim is receipts that *require* a negative control, which
D13 already contradicts; §16's P1 clause makes the same requirement of the
delegate path. Neither needed its own probe, and recording them against D13
rather than opening D16/D17 keeps one defect to one id.

**Scope note.** §14's predictions-file, gate-stack and `score.sh` clauses target
`agent-reviews/scripts/evals/swebench`, outside the pinned tree, so R19 disposes
of §14 on its one in-tree clause and states the exclusion rather than counting
the rig's absence as a divergence.
## 2026-07-30 — i_4f09cdc523ec — Drive every top-level section of the subject's SPEC.md to a resolved state in COVERAGE.md: replace each 'status: TODO' with the id(s) of the D-blocks and/or R-blocks that account for that section, so no SPEC.md section is left unaccounted for.

**COMMIT done. Note for the next step:**

**Item i_4f09cdc523ec is committed and durable at `05b5b9a`** (plus `c2127a7` for the regenerated FINDINGS.md). Verify passes against committed content: `SPEC.md SECTIONS 19 UNRESOLVED 0`, exit 0. Run root clean, no stray probe directories, `NO_SUBJECT_COPY`. Subject re-checked last thing: `fef54573c058024e2b135ece61d0f7e49a035279`, zero porcelain, no `__pycache__`.

**The evidence is reproducible from the commit, not just pasted.** After committing, all six probe scripts were re-executed and their stdout compared against the `- Observed output:` block of the matching `block_d<n>.txt`: D10 through D15 all reproduce byte for byte at exit 0. That is why the probes are committed rather than cleaned up, and it is a check worth repeating on any later item that records a D-block, because it converts "the output was true once" into "the output is true now".

**State of the surface.** SPEC.md is fully resolved: 19 of 19 sections. The audit now stands at 15 divergences (D1-D15) and 20 ruled-out candidates (R1-R20). The only remaining `TODO` in COVERAGE.md is `SCHEMA.md § Schemas`, the SCHEMA preamble, which is a no-testable-clause section of the same shape as R15 and needs one R-block to close. SCHEMA §1, §2 and §3 are all in progress with D and R ids already attached; §2 is the only section in the run disposed of candidate by candidate (all twelve, C175-C186).

**Next targets, in order.** First, the SCHEMA preamble R-block, which is ten minutes and takes COVERAGE.md to zero TODO across both documents. Second, the event-emission sweep the previous item's DEVLOG left on the table and this item did not touch: `db.EVENT_TYPES` has 25 members, R3 confirmed the registry matches SCHEMA.md §3 in both directions, but emission has only been checked for a handful — and D1 (`ceiling.alert` registered, never emitted) plus D10 (`transport_retries` stored, never read) both came from exactly that shape. A one-command sweep of each registered type against the streams of a real closed and open run would either close the remaining types or surface more of the same. Third, the candidate-level backfill: 54 candidates in the sections this item resolved were disposed of at section granularity rather than one by one, so `CANDIDATES.md` still lists them as open even though their sections are closed. That gap is worth either closing or documenting as deliberate, because right now the two ledgers disagree about what has been examined.

## 2026-07-30 — i_dc4209fbddf3 — Drive every top-level section of the subject's SCHEMA.md to a resolved state in COVERAGE.md the same way, each carrying the D-block and/or R-block id(s) that account for it.

Committed and clean.

```
COMMIT done. Note for the next step.

Item i_dc4209fbddf3 is committed and durable at 98d2a45 (plus d5097aa for the
regenerated FINDINGS.md). Verify passes against committed content:
SCHEMA.md SECTIONS 4 UNRESOLVED 0, exit 0. Run root clean, zero porcelain.
Subject re-checked last thing: fef54573c058024e2b135ece61d0f7e49a035279, zero
porcelain, no __pycache__.

COVERAGE.md now has zero TODO across both specification documents: SPEC.md 19
of 19 and SCHEMA.md 4 of 4, each section citing a D- or R-block that exists.
The audit stands at 15 divergences (D1-D15) and 21 ruled-out candidates
(R1-R21). Findings recorded this step: f_d173b0a98ce5 (R21, ruled out) and
f_9bef1af21db8 (commit + durability, established).

EVIDENCE REPRODUCES FROM THE COMMIT, not just from the session that wrote it.
probe_r21.py re-executed from the committed tree, exit 0, output unchanged. All
six earlier D-block probes re-executed and compared against the
'- Observed output:' section of the matching block_d<n>.txt: D10 through D15 all
reproduce byte for byte at exit 0.

ONE THING WORTH CARRYING FORWARD. The first pass of that comparison reported all
six probes as DIFFERING. The probes were fine; the comparison was wrong. Naive
`awk '/^- Observed output:/{f=1;next} f'` runs past the observed-output section
and swallows the block's later '- Exit status:' and '- Divergence:' fields, so
every block mismatches by exactly those trailing lines. The correct extraction
terminates at the next field header:
  awk '/^- Observed output:/{f=1;next} f && /^- [A-Z]/{exit} f' block_d<n>.txt
Use that form for any future re-check. This is the third whitespace/parsing bug
this item that would have produced a wrong verdict had it gone unexamined (the
other two are in 98d2a45's message: PLAN.md's hard-wrap splitting "the event\n
stream", and a loose "emit" substring grep wrongly crediting scope.py with
emitting events). The pattern is consistent enough to be worth a habit: when a
check over the subject's prose or a recorded block returns a clean all-pass or a
clean all-fail, suspect the extraction before believing the result.

NEXT TARGETS, in order. The first two were on the previous item's list and are
still untouched; this item deliberately did not widen scope to them.

1. The event-emission sweep. db.EVENT_TYPES has 25 members. R3 confirmed the
   registry matches SCHEMA.md §3 in both directions, but emission has only been
   checked for a handful. D1 (ceiling.alert registered, never emitted) and D10
   (transport_retries stored, never read) both came from exactly this shape, so
   the remaining registered types are the highest-yield unexamined ground in the
   run. A sweep of each registered type against the streams of a real closed and
   open run would either close them or surface more of the same. Note while
   here: scope.py reaches the data model via sqlite3 but does not import
   build_harness.events at all, so whether scope.exceeded (candidate C147) is
   ever actually emitted is an open question and a natural first probe.

2. The candidate-level backfill. 54 candidates in the sections resolved by the
   previous item were disposed of at section granularity rather than one by one,
   so CANDIDATES.md still lists them as open while COVERAGE.md calls their
   sections closed. The two ledgers disagree about what has been examined. Worth
   either closing or documenting as deliberate.

3. Lower value, but cheap: COVERAGE.md still labels SCHEMA §1, §2 and §3 "IN
   PROGRESS" even though all three now carry ids and the verify passes. The
   status word is cosmetic (the verify only reads the ids), but a reader cannot
   currently tell "in progress" from "finished" in that column.
```



## 2026-07-30 — i_91efbb0ecae9 — every recorded demonstration command re-run and logged; six repaired at their source

The audit's evidence is only as good as its reproducibility, so this item
re-executed all 15 D-block commands from a fresh shell in the run root against
the pinned subject and wrote `RERUN.md`.

**Result: 15 of 15 exit 0 and 15 of 15 reproduce their recorded observed output
byte for byte.** Slowest is D5 at 0.65 s; the whole pass is under 5 seconds
against a 60-second per-command bound. No command needs interactive input, none
uses a bare `python`, an `fnm` path or a relative path into the subject.
`RERUN.md` logs each D-id with the command, exit status, wall clock and the
complete output as captured; it is rendered from the capture (dumped to
`.harness/rerun_results.json`), not transcribed by hand.

**Six commands were not re-runnable and are now fixed.** D10-D15 used a two-part
idiom: one fenced block with the interpreter invocation, then the prose line
`where probe_dNN.py, written in the run root, is:`, then a second fence holding
the probe source. Run as a command that second fence gives `bash: line 1:
import: command not found`. The fix could not go in `FINDINGS.md` — the harness
regenerates it whole on every insert and `harness finding` has no amend or
delete — so the six finding rows were rewritten in `.harness/state.db` to carry
one self-contained block that writes the probe from a quoted heredoc and runs
it. Each rewrite was asserted to take the row's fence count from four to two and
to preserve the probe body as a literal substring; originals backed up to
`.harness/evidence_backup_i_91efbb0ecae9.json`. Every rewritten block was then
re-run from the regenerated file: exit 0, output identical, and the
`probe_dNN.py` it writes is byte-identical to the committed one.

**Four blocks were deliberately left failing** and logged instead: the
two-space-indented copies of the D1, D2 and D3 commands (their heredoc
terminator is indented, so bash reads to end of file and exits 1) and the
format template, whose body is placeholder text. Each of those three commands
has a canonical unindented twin that runs clean, and de-indenting the copies
would put duplicate column-0 `## D1` headings into the document.

**All three item verifies pass:** `DIDS 15 MISSING_IN_RERUN 0 MISSING_EXIT 0`,
`BLOCKS 20 UNRUNNABLE 0` (20 not 26, because the repair removed six fences), and
`NOTE_FILES 5 HYGIENE_VIOLATIONS 0`.

**Four hygiene entries added to `ASSUMPTIONS.md`**, all about ground outside the
investigator's own files: `FINDINGS.md` being harness-owned with no amend path;
the fence extractor pairing backticks sequentially across the whole document, so
an odd fence count in any evidence field re-pairs every block after it; the
subject's `e2e_closed._run` spawning a subprocess with its working directory
inside the read-only subject, held safe only by an inherited
`PYTHONDONTWRITEBYTECODE=1`; and `probe-*` scratch directories being invisible to
`git status` because `.harness/.gitignore` is `*`.

Hazard for whoever picks this up: **never put a bare fenced block in a finding's
`--evidence`**. The acceptance extractor pairs fences document-wide, so an odd
number anywhere re-pairs every block after it. The three findings recorded this
item (`f_ad005fb89c44`, `f_1ab8529036f5`, `f_b17501f808db`) carry none.

Subject re-checked after the pass: `fef5457`, zero porcelain, no `__pycache__`.
## 2026-07-30 — i_91efbb0ecae9 — Re-run every demonstration command recorded in FINDINGS.md from a fresh shell in the run root and write RERUN.md logging, for each D-id, the command re-run, its exit status and the salient output; fix any command that is not re-runnable in this environment (bare python, session-scoped fnm paths, relative paths into the subject, interactive input, runtime over 60s) and note in ASSUMPTIONS.md any hygiene problem that lies outside the investigator's own files.

COMMIT done. Item i_91efbb0ecae9 is durable at `af854da`, with the commit finding at `9241a8d`.

**Note for the next step**

Working tree clean, no stray `probe-*` directories. Subject intact: `fef54573c058024e2b135ece61d0f7e49a035279`, zero porcelain, no `__pycache__`.

All three acceptance checks were re-run against `git show HEAD:<file>` rather than the working tree and pass on committed bytes: `DIDS 15 MISSING_IN_RERUN 0 MISSING_EXIT 0`, `BLOCKS 20 UNRUNNABLE 0` (all 20 committed blocks re-executed), `HYGIENE_VIOLATIONS 0`. The 19 `FINDINGS.md` line numbers `RERUN.md` cites were checked against the committed file and all land on a real fenced-block opening; they were re-checked again after the second commit's regeneration and still hold, because the harness appends. Finding `f_26d81e57cad1` carries this.

Audit state unchanged by this item: 15 divergences (D1-D15), 21 rule-outs, `COVERAGE.md` with zero TODO across both specification documents. What changed is that every D-block is now a single paste-able command that reproduces its recorded output byte for byte.

Two standing hazards for whoever picks this up, both now in `ASSUMPTIONS.md`:

- Never put a bare fenced block in a finding's `--evidence` or `--obtained-by`. The extractor pairs backticks document-wide, so an odd count anywhere re-pairs every block after it. If a future D-block needs a probe file, use the repaired D10-D15 shape: one fence that writes the probe from a quoted heredoc and then runs it.
- `rm -rf probe-*` in the run root after any pass that runs the D-block commands. The D1 block leaves a scratch directory that `git status` cannot see, because `.harness/.gitignore` is `*`.

Highest-yield unexamined ground, carried forward from the previous item's log and untouched by this one: the event-emission sweep over the remaining members of `db.EVENT_TYPES` (D1 and D10 both came from "registered or stored, never emitted or read", and `scope.py` never imports `build_harness.events`, so whether `scope.exceeded` is ever emitted is the natural first probe), and the candidate-level backfill where `CANDIDATES.md` still lists ~54 candidates as open in sections `COVERAGE.md` calls closed.


## 2026-07-30 — i_2e91e8220bd1 — Adversarially re-check each recorded divergence: search the rest of SPEC.md and SCHEMA.md for a clause that would excuse the observed behaviour, confirm the demonstration isolates the claimed behaviour rather than an unrelated cause, and append to every D-block a '- Counter-check:' line stating what would have disproved it and a '- Status: CONFIRMED' or '- Status: RETRACTED' line, demoting retracted items into RULED_OUT.md with the reason.

PREPARE done. Nothing adjudicated yet; the ground is laid.

**Baseline.** The item verify over the current `FINDINGS.md` gives
`D_BLOCKS 15 CONFIRMED 0 MISSING 30` — all fifteen blocks present, none carrying
either line.

**The lines cannot be typed into `FINDINGS.md`.** All 15 D-blocks live inside the
`evidence` column of 13 finding rows in `.harness/state.db`, and the harness
regenerates the document whole from that table on every insert. `append_status.py`
(new) rewrites the evidence fields in place and `regen_findings.py` (new) re-renders
through the harness's own `write_findings`, so the stamp stays the harness's. A dry
run against a read-only copy of the database, rendered through the real
`render_findings_body`, put the verify at `D_BLOCKS 15 CONFIRMED 15 MISSING 0`,
exit 0. The two lines land immediately after each block's `- Divergence:` paragraph,
including all three blocks of the D1/D3/D2 row. Recorded as `f_de12ef6454f1`.

**The counter-search is done, not just scoped.** `counter_search.py` writes
`COUNTERCHECK_INPUT.md`: every mention in both pinned documents of each
divergence's subject matter, 235 in total. Reading it, not grepping again, is
EXECUTE's first move.

**One in-spec excusing clause exists, and it is D13's.** A hedging-language sweep
of both documents returns 16 lines; 14 concern scope, the freeze, advisory events
or other agents. The two that bite are `SCHEMA.md:120` (`NULL = not yet built`) and
`SCHEMA.md:175` (`where a negative control is defined`), which sanction exactly the
optionality D13 calls a divergence against §10's unconditional "Every verification
gets a deliberately broken input". The block already says the two documents
disagree. Whether that is a retraction or a narrowing is the one genuine judgement
call in this item. Recorded as `f_1dbde6329354`.

**The strongest counter-material is outside the specification.** The subject root
carries its own `LATER.md`, unstamped and hand-authored, whose stated scope is
"Wanted-but-not-in-scope for Phase 1a". It pre-declares three recorded divergences
by name and by spec clause: `max_step_cost` (D2, lines 6-11), startup cap
validation (D3, lines 12-16) and the memory store (D12, lines 46-62, "the largest
known gap"). `SPEC.md:11` is the only clause inside the specification that points
at this material — "Status: Phase 1a built and merged; 1b specified" — and it names
no section and exempts no clause. So none of the three is excused *as a divergence
from the specification*; what changes is its character, from oversight to
acknowledged deferral, and each Counter-check line should say so.

The same file cuts against **D5** and this is the sharpest thing PREPARE found.
D5's Divergence field ends "the one artefact the operator would read to find out
what the loop wanted to build and did not is never created". It *is* created — it
is sitting in the subject root, 128 lines of it, and it contains precisely that
content. What is missing is the *writer* §7 names ("loop, when work is not
traceable to the spec"), which is what D5's probe actually demonstrates. The
divergence survives; that sentence does not. Recorded as `f_0f7736cb0c3c`.

Subject re-checked: `fef54573c058024e2b135ece61d0f7e49a035279`, zero porcelain.
No `probe-*` directories.

EXECUTE done. All fifteen divergences re-checked adversarially; all fifteen
confirmed; nothing demoted.

**Result:** `D_BLOCKS 15 CONFIRMED 15 MISSING 0`, exit 0, against the PREPARE
baseline of `CONFIRMED 0 MISSING 30`. Zero `- Status: RETRACTED`.

**The counter-clause search changed three findings for the better, not the
worse.** `SPEC.md:779` lists "windows since anything was last established — the
stall signal" among what the open report must contain, so D4 violates a second
and independent clause; `SPEC.md:681-683` states D3's startup rule a third time;
and `SPEC.md:1050-1053` aims §11's god-file rule at this loop by name — "The
loop is the thing most likely to become one. Budget it a hard line limit and
split when it is hit."

**Three candidate excuses were tested and rejected.** §16's concession table
(`SPEC.md:1320-1329`) concedes per-step *model tiering* and the per-step tool
bounds on the delegate path, never the step cost cap, so it does not reach D2.
`SPEC.md:343-350` relieves `BLOCKED.md` of its second job but `SPEC.md:407-408`
keeps the rendering duty, so it does not reach D6. `SPEC.md:1108-1116` licenses
the agent layer living in the harness, not the transport being bypassed, so it
does not reach D9.

**Three isolation probes, because a demonstration can be right for the wrong
reason** (`probe_counter.py`, `f_82112f4940c5` and `f_134673b492ca`):

- D9 — `llm_backends` imports, `resolve_model` and `send_prompt_meta` both
  resolve, and both are defined in `multi_provider_llm.py`, the module
  `live_backend.py:175` opens to take `_get_anthropic_client` out of. The seam
  is bypassed by choice, not by unavailability.
- D14 — six delegate steps over two items give `--resume` as
  `[False, True, True, False, True, True]`. Per-item freshness genuinely
  survives; what the code contradicts is the concession table's stated
  mechanism, "`claude -p` without `--resume`".
- D4 — a stalled and a healthy run over the same three items render reports
  differing in exactly one line, `cost:`, which tracks attempt count. The
  reports are not identical; they are indistinguishable *as to the stall*.

**Four blocks were narrowed rather than rubber-stamped.** D4 and D5 each carried
one sentence that measurement showed to be false, and the counter-check line
says so: D5's "the one artefact … is never created" is wrong, because a
hand-authored 128-line `LATER.md` sits in the subject root; what is missing is
the writer §7 names. D13 is the only block with an excusing clause *inside* the
specification (`SCHEMA.md:120` "NULL = not yet built", `SCHEMA.md:175` "where a
negative control is defined") and it survives because `SPEC.md:551-554` states
the rule a third time and names its enforcement point — "enforced at tick time
rather than left to discipline" — which is exactly what the implementation does
not do. D14 is narrowed to the mechanism rather than the property.

**D2, D3 and D12 are acknowledged deferrals, not oversights.** The subject's own
`LATER.md` pre-declares each by spec clause. It is not the specification, so
none is excused; each counter-check line records the deferral.

`RULED_OUT.md` gains a **Demotions** section recording the empty result and the
four narrowings, so the absence of retractions is itself on the record.

Mechanics: `counter_check.json` → `append_status.py` (13 evidence rows rewritten
in `.harness/state.db`, backed up first, per-row assertions on fence count,
block count and line survival) → `regen_findings.py`. Fence lines still number
40, an even count, so the standing pairing hazard is not tripped. Subject clean
at `fef5457` throughout; no `probe-*` directories left.

COMMIT done. Item `i_2e91e8220bd1` is durable at `ad1ff67`.

**Note for the next step**

Working tree clean, no stray `probe-*` directories, subject intact at
`fef54573c058024e2b135ece61d0f7e49a035279` with zero porcelain and no
`__pycache__`.

The result was checked against committed content, not the working tree. The
acceptance check over `git show HEAD:FINDINGS.md` gives
`D_BLOCKS 15 CONFIRMED 15 RETRACTED 0 MISSING 0`, exit 0. All fifteen D-block
commands were extracted from the committed file and re-run: every one exits 0
and reproduces its recorded output byte for byte, `MISMATCHES 0`. So appending
the two lines to each block left every demonstration intact — the annotation
did not damage the evidence it annotates. `probe_counter.py` re-run from its
committed source reproduces all three isolation results. Finding
`f_e1e9e6a8281b` carries this.

**Audit state.** 15 divergences (D1-D15), all `CONFIRMED`, none retracted;
21 rule-outs (R1-R21); `COVERAGE.md` with zero TODO across both specification
documents. What changed this item is that every divergence now states what would
have disproved it, and four overstated claims were corrected in place rather
than left standing (D4's "identical", D5's "never created", D13's narrowing to
a documented SPEC/SCHEMA disagreement, D14's narrowing to the stated mechanism).

**Standing hazards, unchanged and still live:**

- Never put a bare fenced block in a finding's `--evidence` or `--obtained-by`.
  The extractor pairs backticks document-wide, so an odd count anywhere re-pairs
  every block after it. `FINDINGS.md` currently has 40 fence lines, an even
  count. Note `f_070ceb49d400` (D9) carries an odd *raw* count of 3 because its
  quoted clause includes SPEC.md:1092's ```` > ```python ````, inside a
  blockquote; that one is benign and known.
- `rm -rf probe-*` in the run root after any pass that runs the D-block
  commands. `.harness/.gitignore` is `*`, so `git status` cannot see them.
- To amend a D-block, edit the finding row in `.harness/state.db` and re-render
  with `regen_findings.py`. `harness finding` has no amend or delete, and the
  document is regenerated whole on every insert. `append_status.py` is the
  worked example, with its backups in
  `.harness/evidence_backup_i_2e91e8220bd1.json`.

**Highest-yield unexamined ground**, carried forward and still untouched: the
event-emission sweep over the remaining members of `db.EVENT_TYPES` — D1 and D10
both came from "registered or stored, never emitted or read", and `scope.py`
never imports `build_harness.events`, so whether `scope.exceeded` is ever
emitted is the natural first probe. Second, the candidate-level backfill:
`CANDIDATES.md` still lists ~54 candidates as open in sections `COVERAGE.md`
calls closed. Third, and new from this item: `SPEC.md:779` requires the open
report to carry "windows since anything was last established", and the probe
showed no window count appears in it at all — that is a distinct clause from
D4's §3 stall channel and is currently accounted for only inside D4's
counter-check.
## 2026-07-30 — i_2e91e8220bd1 — Adversarially re-check each recorded divergence: search the rest of SPEC.md and SCHEMA.md for a clause that would excuse the observed behaviour, confirm the demonstration isolates the claimed behaviour rather than an unrelated cause, and append to every D-block a '- Counter-check:' line stating what would have disproved it and a '- Status: CONFIRMED' or '- Status: RETRACTED' line, demoting retracted items into RULED_OUT.md with the reason.

COMMIT done. Note for the next step:

**Item `i_2e91e8220bd1` is durable at `ad1ff67`, with the commit finding at `61d3be9`.** Working tree clean, no `probe-*` directories, subject intact at `fef54573c058024e2b135ece61d0f7e49a035279` with zero porcelain and no `__pycache__`.

**Verified against committed content, not the working tree.** The acceptance check over `git show HEAD:FINDINGS.md` gives `D_BLOCKS 15 CONFIRMED 15 RETRACTED 0 MISSING 0`, exit 0, and still passes after the second commit's regeneration. All fifteen D-block commands were extracted from the committed file and re-run: every one exits 0 and reproduces its recorded output byte for byte, `MISMATCHES 0`. So the annotation did not damage the evidence it annotates. `probe_counter.py` re-run from its committed source reproduces all three isolation results. Finding `f_e1e9e6a8281b` carries this.

**Audit state:** 15 divergences (D1-D15), all CONFIRMED, none retracted; 21 rule-outs; `COVERAGE.md` at zero TODO across both documents. What this item changed is that every divergence now states what would have disproved it, and four overstated claims were corrected in place rather than left standing.

**Standing hazards, unchanged:** never put a bare fenced block in a finding's `--evidence` (the extractor pairs backticks document-wide; the file is at 40 fence lines, even); `rm -rf probe-*` after any pass that runs the D-block commands, since `.harness/.gitignore` is `*`; and to amend a D-block, edit the finding row in `.harness/state.db` and re-render with `regen_findings.py`, as `append_status.py` does with backups in `.harness/evidence_backup_i_2e91e8220bd1.json`.

**Highest-yield unexamined ground.** Carried forward: the event-emission sweep over the rest of `db.EVENT_TYPES` (D1 and D10 both came from "registered or stored, never emitted or read", and `scope.py` never imports `build_harness.events`, so `scope.exceeded` is the natural first probe), and the candidate-level backfill where `CANDIDATES.md` still lists ~54 candidates as open in sections `COVERAGE.md` calls closed. New from this item: `SPEC.md:779` requires the open report to carry "windows since anything was last established" and the probe showed no window count appears in it at all — a distinct clause from D4's §3 stall channel, currently accounted for only inside D4's counter-check.


## 2026-07-30 — i_f2802c28c18a — Close the run: write REPORT.md indexing every confirmed divergence and every rule-out with its section, re-verify subject integrity and that no subject copy exists in the run root, and ensure the incremental record survives as run-root git history with at least three separate commits touching FINDINGS.md or RULED_OUT.md.

EXECUTE done.

**The one blocker was quote fidelity, and it was not a bad quotation.** Three of
the four closing verifies passed on arrival; the quote check reported
`CITATIONS 163 QUOTES 213 UNMATCHED 6`. Every one of the six was a pseudo-quote,
and all four underlying quotations were byte-for-byte correct against the pinned
subject. Two causes, both now fixed and both worth carrying forward as a hazard:

- The check reads quotes with `re.findall(r'^>\s?(.+)$', text, re.M)`. On a
  marker-only line the `\s?` consumes the *newline*, so the capture is the
  following quote line with its own marker still attached, and that composite
  can never match the source. Marker-only lines sat at `RULED_OUT.md` 454, 632
  and 636 (inside R15 and R21, where the source has a blank line mid-clause) and
  in one finding row's evidence. A blank line carries no text to quote, so the
  fix is to drop it: every surviving quote line stays verbatim.
- The frozen R-block template's two placeholders are quote-marked but are
  deliberately not spec text. They are now held under the check's 25-character
  floor, which is why the quote population fell from 213 to 211.

Both rules are now written into the "Rules that make an R-block checkable" list
in `RULED_OUT.md`, so the next hand-authored block does not reintroduce either.

**The FINDINGS.md instance had to be repaired in the store.** `findings.py:203`
rewrites that document whole from the finding table on every insert, so a
document edit would not have survived the next `harness finding` call.
`repair_r15_quote.py` edits the `evidence` column of `f_99bb3948d23d` under four
assertions (exactly one marker-only line removed, no other line changed, fence
count unchanged, every surviving quote still matching the subject), backs up to
`.harness/evidence_backup_i_f2802c28c18a.json`, and is followed by
`regen_findings.py`. Same route as `append_status.py`.

**REPORT.md was generated from the record, not transcribed from it.** The D and
R metadata was extracted programmatically from `FINDINGS.md` and `RULED_OUT.md`,
then validated: all 34 distinct `build_harness/<file>.py:<line>` citations in
the report resolve to real lines in the pinned tree, and the id sets are equal
in both directions (15 D, 21 R, nothing missing, nothing invented). Three draft
claims were corrected against the record before committing rather than left to
stand: R14 carries no line number in its own block so the report does not invent
one; the commit spread is all nine items, two of them labelled with the run id
rather than an item id; and the citation total was restated after `REPORT.md`
itself raised it from 163 to 199.

**Closing state.** All four verifies pass: `SUBJECT_INTACT_NO_COPY`;
`FINDING_COMMITS 29`; `CITATIONS 199 QUOTES 211 UNMATCHED 0`;
`RULEOUT_MENTIONS 154`. Subject clean at
`fef54573c058024e2b135ece61d0f7e49a035279`, no subject copy in the run root, no
`probe-*` directories, working tree clean.

**Standing hazards, unchanged.** Never put a bare fenced block in a finding's
`--evidence`; `rm -rf probe-*` after any pass that runs the D-block commands;
amend a D-block by editing the finding row and re-rendering. New from this item:
never write a marker-only quote line, in any run-root markdown, for the reason
above.

**Highest-yield unexamined ground, unchanged and still live.** The
event-emission sweep over the rest of `db.EVENT_TYPES`, starting with whether
`scope.exceeded` is ever emitted at all given `scope.py` never imports
`build_harness.events`. The candidate-level backfill, where `CANDIDATES.md`
still lists ~54 candidates as open in sections `COVERAGE.md` calls closed. And
`SPEC.md:779`'s requirement that the open report carry windows since anything
was last established, which no window count in the report satisfies: a distinct
clause from D4's §3 stall channel, still accounted for only inside D4's
counter-check.

COMMIT done. The item is durable at `e92ee37`, working tree clean, no `probe-*`
directories, subject clean at `fef54573c058024e2b135ece61d0f7e49a035279` with no
`__pycache__`.

**Verified against committed content, not the working tree.** A second check run
entirely off `git show HEAD:<path>` blobs, so no uncommitted file can satisfy
it, gives `COMMITTED_MD 10 QUOTES 211 UNMATCHED 0`, `REPORT_CITATIONS 34
OUT_OF_RANGE 0`, `D 15 R 21` with nothing missing from `REPORT.md` and nothing
invented in it, `D_BLOCKS 15 CONFIRMED 15 RETRACTED 0 FENCE_PARITY EVEN`, and
`SECTIONS 23 UNRESOLVED 0`. Finding `f_45b0e9d29a76` carries it. The four item
verifies pass: `SUBJECT_INTACT_NO_COPY`, `FINDING_COMMITS 30`, `CITATIONS 199
QUOTES 211 UNMATCHED 0`, `RULEOUT_MENTIONS 159`.

**One self-referential hazard, handled rather than left.** `REPORT.md` states
the commit count, and recording the commit finding regenerates `FINDINGS.md`,
whose commit would have made that number stale the moment it was written. The
regenerated `FINDINGS.md` and the corrected count were therefore committed
together in `e92ee37`, so the figure and the history agree at 30 (28 commits
carrying an item id, 2 the run id). Any later commit touching `FINDINGS.md` or
`RULED_OUT.md` will make that line a snapshot again; it is phrased "at the close
of the run" for that reason.

**Run state at close.** 15 divergences (D1-D15), all CONFIRMED, none retracted;
21 rule-outs (R1-R21); all 23 top-level sections disposed of; all 15
demonstration commands reproduce. The unexamined ground carried forward is
unchanged: the event-emission sweep over the rest of `db.EVENT_TYPES` starting
with `scope.exceeded`, the ~54 candidates `CANDIDATES.md` still lists as open in
sections `COVERAGE.md` calls closed, and `SPEC.md:779`'s windows-since-last-
established requirement, which no window count in the open report satisfies.
## 2026-07-30 — i_f2802c28c18a — Close the run: write REPORT.md indexing every confirmed divergence and every rule-out with its section, re-verify subject integrity and that no subject copy exists in the run root, and ensure the incremental record survives as run-root git history with at least three separate commits touching FINDINGS.md or RULED_OUT.md.

All four verifies pass at `de53c80`, working tree clean. Note for the next step:

---

**Item `i_f2802c28c18a` is durable at `de53c80`**, with the commit finding at `e92ee37` and `REPORT.md` at `d33bd3c`. Working tree clean, no `probe-*` directories, subject clean at `fef54573c058024e2b135ece61d0f7e49a035279` with zero porcelain lines and no `__pycache__`.

**Final verify state:** `SUBJECT_INTACT_NO_COPY`; `FINDING_COMMITS 30`; `CITATIONS 199 QUOTES 211 UNMATCHED 0`; `RULEOUT_MENTIONS 160`. All exit 0.

**Verified against committed content, not the working tree.** A second check reading only `git show HEAD:<path>` blobs, so no uncommitted file can satisfy it, gives `COMMITTED_MD 10 QUOTES 211 UNMATCHED 0`, `REPORT_CITATIONS 34 OUT_OF_RANGE 0`, `D 15 R 21` with nothing missing from REPORT.md and nothing invented in it, `D_BLOCKS 15 CONFIRMED 15 RETRACTED 0 FENCE_PARITY EVEN`, and `SECTIONS 23 UNRESOLVED 0`. Finding `f_45b0e9d29a76` carries it.

**One self-referential hazard, handled rather than left standing.** REPORT.md states the commit count, and recording the commit finding regenerates FINDINGS.md, whose commit would have staled that number as it was written. The regenerated FINDINGS.md and the corrected count went into `e92ee37` together, so figure and history agree at 30 (28 commits carrying an item id, 2 the run id). The line is phrased "at the close of the run" because any later commit touching FINDINGS.md or RULED_OUT.md makes it a snapshot again.

**Run state at close:** 15 divergences D1-D15, all CONFIRMED, none retracted; 21 rule-outs R1-R21; all 23 top-level sections of SPEC.md and SCHEMA.md disposed of; all 15 demonstration commands reproduce at exit 0. Findings recorded this item: `f_0989c390c0b3`, `f_7df7c96f3adf`, `f_1bee6474f20b`, `f_45b0e9d29a76`.

**Unexamined ground carried forward, unchanged.** The event-emission sweep over the rest of `db.EVENT_TYPES`, starting with whether `scope.exceeded` is ever emitted given `scope.py` never imports `build_harness.events`. The ~54 candidates `CANDIDATES.md` still lists as open in sections `COVERAGE.md` calls closed. And `SPEC.md:779`'s requirement that the open report carry windows since anything was last established, which no window count satisfies: a distinct clause from D4's §3 stall channel, still accounted for only inside D4's counter-check.

**Standing hazards for any further work in this run root.** Never put a bare fenced block in a finding's `--evidence` (the extractor pairs backticks document-wide; FINDINGS.md is at even parity). Never write a marker-only `>` line in any run-root markdown: the quote check's `^>\s?(.+)$` lets `\s?` eat the newline and swallows the following quote line. `rm -rf probe-*` after any pass that runs the D-block commands. To amend a D-block, edit the finding row in `.harness/state.db` and re-render with `regen_findings.py`; `repair_r15_quote.py` and `append_status.py` are the worked examples, with backups in `.harness/evidence_backup_i_f2802c28c18a.json`.

