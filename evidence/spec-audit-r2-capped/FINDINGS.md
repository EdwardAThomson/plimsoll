# Findings — divergences between the specification and the implementation

Subject: `/home/edward/Projects/scratch/spec-audit-subject` at pinned commit
`2df7aab` (see [BASELINE.md](BASELINE.md)), read in place by absolute path.
The specification is that repository's `SPEC.md` and `SCHEMA.md`; the
implementation is `build_harness/`.

Each divergence names the implementation file and line, quotes the clause it
contradicts verbatim, and points at a demonstration under `evidence/cmds/`
whose output shows the behaviour differing from the document. Run them all
with `bash evidence/demonstrate.sh`; the transcript below each finding is from
that run. Candidates examined and found compliant are in
[RULED_OUT.md](RULED_OUT.md).

Findings 1 to 5 come out of one structural fact, established mechanically:
of the 25 event types SCHEMA.md §3 registers and `build_harness/db.py:168`
holds, five are emitted by no code path at all. All 24 `append_event` call
sites in `build_harness/` pass a string-literal type, so nothing is hidden
behind dynamic dispatch, and the set difference is exact.

---

## Divergence 1 — `interpret.completed` is never emitted

**Clause** (`SCHEMA.md:328`, the §3 event table):

> | `interpret.completed` | mode, disposition, acceptance_count | SPEC.md written |

and the rule the table serves (`SCHEMA.md:359`):

> 1. **Every alerting condition has an event.** The watcher reads this file and

**Implementation**: `build_harness/interpret.py:372`. The `interpret()`
signature takes `prompt`, `inventory`, `backend`, `run_id`, `root`,
`generated_at`, `model`, `preset` and `environment`, and no
`sqlite3.Connection`. It therefore cannot reach `append_event`, which requires
one. At `build_harness/interpret.py:436-438` it writes SPEC.md and
ASSUMPTIONS.md and returns an `InterpretResult`; no event is written on any
path through the function. The type string appears exactly once in the whole
package, in the registry at `build_harness/db.py:171`.

**Observed**: a real INTERPRET run against the deterministic faux backend
writes SPEC.md and leaves the event stream empty.

```
OBSERVED: SPEC.md written by the subject: True
OBSERVED: event stream after INTERPRET: []
```

**Demonstration**: `evidence/cmds/02_interpret_assumption_table.sh`, and
`evidence/cmds/01_unemitted_event_types.sh` for the registry-wide sweep.

---

## Divergence 2 — `plan.frozen` is never emitted

**Clause** (`SCHEMA.md:329`):

> | `plan.frozen` | item_count, commit_sha | checklist loaded and frozen |

**Implementation**: `build_harness/plan.py:541`. `freeze_checklist` issues
`UPDATE item SET frozen = 1 WHERE run_id = ?` and returns. It is called as the
final statement of `load_checklist` at `build_harness/plan.py:538`, inside the
same transaction that inserts the `item`, `verify_cmd`, `item_dep` and
`item_scope` rows, which is precisely the moment the clause names. Neither
function takes an events path, and neither emits. The type string appears only
in the registry at `build_harness/db.py:172`.

**Observed**: the checklist loads and freezes with no event.

```
OBSERVED: item_scope rows after load_checklist: ['   ', 'build_harness/x.py'] | frozen = 1
```

That line is from the demonstration for divergence 6, which drives
`load_checklist` to completion; `frozen = 1` is the state transition the clause
requires an event for, and the sweep in
`evidence/cmds/01_unemitted_event_types.sh` shows `plan.frozen` among the types
no call site emits.

**Demonstration**: `evidence/cmds/01_unemitted_event_types.sh` and
`evidence/cmds/03_validate_checklist_scope_rule.sh`.

---

## Divergence 3 — `ceiling.alert` is never emitted, and no ceiling alerting exists

**Clause** (`SCHEMA.md:340`):

> | `ceiling.alert` | unit, value, multiple | at each multiple, not once |

and the column comment it implements (`SCHEMA.md:38`):

>   ceiling_value REAL,                    -- alerts at each multiple; never stops

**Implementation**: `build_harness/lifecycle.py:194-215`. This is the only
place in the package that reads `ceiling_unit` or `ceiling_value`, and it reads
them solely to assemble the `ceiling` field of the `run.started` payload:

```python
ceiling = (
    {"unit": ceiling_unit, "value": ceiling_value}
    if ceiling_unit is not None
```

Nothing compares accumulated cost, wall time or iteration count against the
stored ceiling, so there is no multiple to alert at. `build_harness/bounds.py`,
the module that does own run bounds, states at lines 18 to 22 that it
deliberately carries no bounds event type; that is context for why the gap
exists, not an implementation of the clause. The type string appears only in the
registry at `build_harness/db.py:186`.

**Observed**:

```
OBSERVED: never emitted by any code path:
    ceiling.alert
```

**Demonstration**: `evidence/cmds/01_unemitted_event_types.sh`.

---

## Divergence 4 — `watcher.heartbeat` bypasses the event stream entirely

**Clause** (`SCHEMA.md:346`, in the §3 table whose heading at `SCHEMA.md:309`
fixes where these records live):

> | `watcher.heartbeat` | pid | watcher liveness; its absence is an alert |

> `.harness/events.jsonl`, one JSON object per line, append-only, never rewritten.
> The `event` table carries the same records; the file is the tail-able projection

**Implementation**: `build_harness/watcher.py:281`. The watcher hand-builds an
envelope with `"type": "watcher.heartbeat"` and appends it to
`.harness/watcher.jsonl`, a second stream of its own, rather than calling
`append_event`. The record therefore reaches neither `.harness/events.jsonl`
nor the `event` table, so the two do not carry the same records and a consumer
reading the file the §3 heading names cannot see watcher liveness at all. The
type is nonetheless registered at `build_harness/db.py:189`, so the `event`
table would accept it.

**Observed**:

```
OBSERVED: never emitted by any code path:
    watcher.heartbeat
```

The sweep counts calls to `append_event`, which is the only writer of the
events file and the `event` table; `watcher.py` writing its own file is exactly
what makes it absent from that count.

**Demonstration**: `evidence/cmds/01_unemitted_event_types.sh`.

---

## Divergence 5 — the `assumption` table is never written, so ASSUMPTIONS.md is not a rendering

**Clause** (`SCHEMA.md:301`, §2):

> Renderings of their tables, regenerated whole. Never hand-edited by the loop —
> it inserts rows, the harness renders. One `###` block per row, fields in table
> order.

and the event that would record the insert (`SCHEMA.md:338`):

> | `assumption.recorded` | ambiguity, choice, reversal_cost | a decision was made for you |

**Implementation**: `build_harness/interpret.py:438`.

```python
_write_stamped(assumptions_path, stamp, _render_assumptions_body(assumptions))
```

`_render_assumptions_body` (`build_harness/interpret.py:323`) formats the
`Assumption` dataclasses built directly from the `emit_spec` tool-call
arguments at `build_harness/interpret.py:411-420`. The file is authored from
model output, not rendered from a table. The `assumption` table declared at
`build_harness/db.py:139` is inert: no `INSERT INTO assumption` and no
`SELECT ... FROM assumption` exists anywhere in `build_harness/` or in the
subject's `tests/`, only the DDL and its index at `build_harness/db.py:157`.
This is structural, not conditional: `interpret()` at
`build_harness/interpret.py:372` takes no database connection, so no path
through it can insert a row or emit `assumption.recorded`.

Contrast `build_harness/findings.py:118`, the sibling case, which does insert a
`finding` row, emit `finding.recorded`, and only then render FINDINGS.md whole.
`assumption` gets none of that.

**Observed**: one assumption is decided and reaches the file; the table stays
empty.

```
OBSERVED: assumptions returned by interpret(): 1
OBSERVED: ASSUMPTIONS.md carries the ambiguity: True
OBSERVED: rows in the assumption table: 0
```

**Demonstration**: `evidence/cmds/02_interpret_assumption_table.sh`.

---

## Divergence 6 — pre-freeze validation implements five of six fatal rules

**Clause** (`SCHEMA.md:290` and its list):

> Validation before freeze, all fatal:

> 6. `scope`, where present, is a list of non-empty strings with no repeats

**Implementation**: `build_harness/plan.py:247`. `validate_checklist` runs
rules 1 through 5 in order, each with its own typed error, and the body ends at
rule 5's ordinal check (`build_harness/plan.py:306-313`). Rule 6 is not there,
and the function's own docstring at `build_harness/plan.py:248` says so:

```python
"""Run the five SCHEMA.md §2 fatal validations, in order, source-agnostic.
```

The rule is not unimplemented everywhere: `_parse_scope`
(`build_harness/plan.py:363`) enforces both halves of it. But `_parse_scope`
sits on the model-tool-call path only, reached from `_build_checklist`
(`build_harness/plan.py:380`). A `Checklist` assembled any other way reaches
`load_checklist` and `freeze_checklist` unchecked, which is the precise case
`validate_checklist`'s "source-agnostic" claim exists to cover, and the clause
requires the validation before freeze rather than at any one call site.

**Observed**: a checklist violating rule 6 on both counts passes validation,
while rule 1 still fires on the same code path, so the check is not vacuous.
A blank pattern then loads into `item_scope` and is frozen immutable.

```
OBSERVED: validate_checklist accepted scope ('build_harness/x.py', 'build_harness/x.py', '   ') — a repeat and a blank, no exception raised
OBSERVED: rule 1 still fires: DanglingDependency item 'i_000000000001' depends on unknown id 'i_ffffffffffff'
OBSERVED: item_scope rows after load_checklist: ['   ', 'build_harness/x.py'] | frozen = 1
OBSERVED: the blank pattern is now immutable: checklist frozen: scope is immutable
```

**Demonstration**: `evidence/cmds/03_validate_checklist_scope_rule.sh`.

---

Findings 7 to 11 come out of the SPEC.md audit of run lifecycle, phases and
control flow (§1's freeze, item fields and open-run oracle, §3's loop, states,
bounds, DOC AUDIT and receipts, §5's cost control, §7's lifecycle verbs).
Compliant candidates from the same sweep are in [RULED_OUT.md](RULED_OUT.md).

---

## Divergence 7 — `HUMAN` items are claimed and attempted like any other

**Clause** (`SPEC.md:290-291`):

> and the harness refuses to start an item whose deps are not ticked. `HUMAN`
> items are skipped and reported, not attempted; fractal had 2 of 24 and correctly
> left them alone.

**Implementation**: `build_harness/queue.py:213-217` and
`build_harness/lifecycle.py:346-347`. `promote_ready`'s candidate query selects
on state alone:

```sql
SELECT id, state, block_kind, block_reason, consecutive_failures, max_retries
FROM item WHERE run_id = ? AND (state = 'pending' OR
  (state = 'blocked' AND block_kind = 'dependency')) ORDER BY ordinal
```

and the run loop's next-item picker is `SELECT id FROM item WHERE run_id = ?
AND state = 'ready' ORDER BY ordinal LIMIT 1`. Neither mentions `owner`.
The column is stored (`build_harness/db.py:62`) and validated at plan time
(`build_harness/plan.py:61`, `:215`), then never read again: `grep -n owner`
over `queue.py`, `loop.py`, `lifecycle.py` and `progress.py` returns nothing,
so no path skips a `HUMAN` item and none reports one. `queue.claim`
(`build_harness/queue.py:318`) and `queue.start_attempt` (`:469`) gate on state
and on an open attempt, not on ownership.

**Observed**: a valid frozen checklist whose lowest-ordinal item is
`owner='HUMAN'` — the credential case SPEC.md:292 names — is promoted, picked,
claimed and attempted. The dependency half of the same sentence is honoured on
the same run, so promotion is not a check that refuses nothing.

```
OBSERVED: owners as stored: ['HUMAN', 'agent', 'agent']
OBSERVED: promote_ready promoted: ['HUMAN item', 'agent item']
OBSERVED: positive control — item whose dep is the HUMAN item: pending (promotion does refuse on a ground it enforces)
OBSERVED: the run loop's ready-picker selects: the HUMAN item (owner=HUMAN)
OBSERVED: the HUMAN item is now state='running' claim='c_demo', attempt a_74af506b0390 open — attempted, not skipped
OBSERVED: any event reporting a skipped HUMAN item: none
```

**Demonstration**: `evidence/cmds/05_human_items_attempted.sh`.

---

## Divergence 8 — `max_step_cost` does not exist, and no per-step cost is recorded to build it from

**Clause** (`SPEC.md:499-501`):

> Cost caps are relative, per §5: `max_step_cost` trips at 4× the running median
> step, `max_item_cost` at 3× the running median item. Neither arms until 5
> samples exist; before that a conservative absolute applies.

**Implementation**: `build_harness/bounds.py:44`. The module implements the
item half exactly — `ITEM_COST_CAP_MULTIPLE = 3.0`, `COST_CAP_MIN_SAMPLES = 5`,
`DEFAULT_ABS_ITEM_COST_USD = 5.0`, resolved by `item_cost_cap`
(`build_harness/bounds.py:108`) and consulted by `run_item` at
`build_harness/loop.py:902`, `:1141`, `:1156` and `:1252`. There is no step
counterpart: no `4.0` multiple, no `step_cost` name anywhere in the package,
and `loop.run_step` (`build_harness/loop.py:417`) takes bounds for tool calls,
requeries and transport retries but none for cost.

It is not merely unwired. `cost_usd` exists on exactly one table
(`build_harness/db.py:106`, `attempt.cost_usd`), so the run's finest recorded
cost granularity is the attempt. A step's cost lives only in the transient
`StepResult.usages`, which means there is no "running median step" to compare a
step against even if a caller wanted one.

**Observed**: the item cap arms at 5 samples and resolves to 3× the median,
exactly as the sentence describes; the scans that follow are over the whole
package and the whole schema.

```
OBSERVED: item cap with 4 metered samples: $5.0000 (the conservative absolute, $5.00 — not yet armed)
OBSERVED: item cap with 5 metered samples: $0.3000 = 3.0x the $0.1000 running median — armed
OBSERVED: of those, any naming a step: ['bounds.py:25: and the item cost cap (checked after every step, SPEC.md §5: an item cap']
OBSERVED: every cost column in the schema: ['assumption.reversal_cost', 'attempt.cost_usd']
OBSERVED: loop.run_step parameters: ['payload', 'backend', 'root', 'model', 'max_tool_calls', 'max_requeries', 'max_transport_retries', 'sleep', 'rotate', 'fallback']
OBSERVED: of those, any cost bound: none
```

The one step-mentioning line is `bounds.py:25`'s prose, saying the *item* cap is
checked after every step — the item cap applied at step granularity, which is
not a cap on the step's own cost relative to the median step.

**Demonstration**: `evidence/cmds/06_no_step_cost_cap.sh`.

---

## Divergence 9 — circling is never detected

**Clause** (`SPEC.md:442-443`, the two conditions the window check reports):

> - nothing established, no approach ruled out, frontier not narrowed → **stalled**
> - the same obstruction hit from a third angle → **circling**

and what the signal owes (`SPEC.md:445`):

> A stalled window is written to `progress` and the event stream in the loudest
> form available, with what has been tried.

**Implementation**: `build_harness/stall.py`. `check_stall`
(`build_harness/stall.py:55`) implements the first bullet only, and the string
`circling` appears in no file of the package. Worse than absent: `_is_result`
(`build_harness/stall.py:44-52`) counts *any* `finding.recorded` as a result,
its docstring reasoning that "ruling an approach out IS progress; it narrows the
search" (`build_harness/stall.py:9-10`). Three ruled-out approaches against one
obstruction are therefore three results, so the very stream that satisfies the
second bullet is what guarantees the first cannot fire on it. `db.EVENT_TYPES`
(`build_harness/db.py:168`) registers no circling type, and
`build_harness/lifecycle.py:399` is the sole caller.

**Observed**: an open run whose three attempts each rule out a different
approach against the identical obstruction — the clause's literal condition —
produces no signal of any kind. The positive control is the same fixture
recording nothing, which does fire.

```
OBSERVED: 3 approaches ruled out; distinct obstructions among them: 1
OBSERVED: stall.check_stall after each of the three attempts: [None, None, None]
OBSERVED: any event reporting circling: none
OBSERVED: a circling type in the registry db.EVENT_TYPES: none
OBSERVED: the string 'circling' anywhere in build_harness/: 0 files
OBSERVED: positive control — same three attempts recording nothing: stall.detected fired {'window': 3, 'items_since_result': 3, 'tried': [...]}
```

**Demonstration**: `evidence/cmds/07_circling_never_detected.sh`.

---

## Divergence 10 — `BLOCKED.md` is never rendered from the blocked set

**Clause** (`SPEC.md:407-408`):

> `BLOCKED.md` becomes a **rendering** of everything in `blocked`, not the source
> of truth. It stays the operator's channel; the queue is the loop's.

with the two routes that fill it (`SPEC.md:496` and `SPEC.md:544-545`):

> | attempts per item | 2, then `BLOCKED.md` | fractal had no bound here |

> failed criterion. A 2 does not tick and does not fail; it routes to
> `BLOCKED.md` with what is owed.

**Implementation**: `build_harness/audit.py:244`. That append is the only write
to `BLOCKED.md` in the package, and it writes doc-audit findings
(`_append_blocked`, `build_harness/audit.py:240`), never the blocked set.
`build_harness/queue.py` performs no file I/O at all: `block` (`:257`),
`record_failure` (`:672`, which parks at the limit) and
`record_precondition_unmet` (`:798`, the exit-2 route) each write
`item.block_kind` and `item.block_reason` and emit `blocked.raised`, then stop.
Nothing renders those rows, so on both routes the document names, the file
either does not exist or carries only whatever the doc audit last appended.

**Observed**: both routes driven on one run — an item run to the 2-attempt bound
and an item returning exit 2. Two rows land in `blocked` with their reasons; no
`BLOCKED.md` is written. The positive control is `FINDINGS.md`, rendered from
its table in the same root by the same harness, so table-to-file rendering is
demonstrably something it does.

```
OBSERVED: attempt 2 -> blocked
OBSERVED: exit 2 -> blocked
OBSERVED: the queue holds 2 blocked items:
    blocked(dependency) — retry limit reached (2/2): importer test failed (attempt 2)
    blocked(sticky) — preconditions unmet (exit 2): scripts/publish_check.sh
OBSERVED: files the harness wrote into the run root: ['FINDINGS.md']
OBSERVED: positive control — FINDINGS.md rendered from its table: True
OBSERVED: BLOCKED.md exists: False
```

**Demonstration**: `evidence/cmds/08_blocked_md_never_rendered.sh`.

---

## Divergence 11 — no loop path rules an approach out, so `abandoned` is unreachable and the dead-end ledger is always empty

**Clause** (`SPEC.md:180-181`, §1's open-run oracle):

> **Ruled-out approaches are results.** They go in `FINDINGS.md` with their obstruction, and they are re-read before the frontier grows. Without this an unbounded run rediscovers the same dead end indefinitely

and the state that carries it (`SPEC.md:376`, the §3 item-states table):

> | `abandoned` | open runs: ruled out, with its obstruction, into `FINDINGS.md` |

**Implementation**: `build_harness/queue.py:895`. Both halves exist and neither
is wired to the loop. `queue.abandon` (`build_harness/queue.py:890`) performs
the `blocked → abandoned` transition and says in its own docstring that it
stops there:

```python
    Rendering the obstruction into FINDINGS.md is a later item's scope; the
    queue records the transition. Block columns are kept as the diagnostic.
```

`findings.record_finding` (`build_harness/findings.py:74`) is the only writer of
the `finding` table, and `plan.ruled_out_ledger` (`build_harness/plan.py:724`)
reads `status='ruled_out'` rows from it for `grow_frontier`'s refusal at
`build_harness/plan.py:801-804`. An AST sweep of every call site in the package
finds exactly three, all in `build_harness/e2e_open.py` — at `:233`, `:235` and
`:244` — and that module is a demonstration driver whose own docstring
(`build_harness/e2e_open.py:16-17`) says "the driver then plays the operator".
The two
modules that constitute a run, `build_harness/loop.py` and
`build_harness/lifecycle.py`, do not contain the substring `finding` at all. So
on a real run no item is ever abandoned, no obstruction is ever recorded, and
the guard that reads the ledger is compliant (see
[RULED_OUT.md](RULED_OUT.md), SCHEMA.md §1's dead-end ledger) over a table
nothing fills.

The consequence the clause names is reproducible, not theoretical: the frontier
re-accepts the statement that just dead-ended.

**Observed**: an open run's approach driven to its 2-attempt bound. It parks
blocked with the obstruction in `block_reason` and goes no further; growth then
accepts the identical statement. The positive control makes the operator's two
calls by hand on the same fixture, after which the item does reach `abandoned`,
FINDINGS.md is rendered, and growth refuses that statement — so the machinery
works and only the loop's route to it is missing.

```
OBSERVED: the dead approach rests at: blocked(dependency) — retry limit reached (2/2): no such command on PATH (attempt 2)
OBSERVED: items in state 'abandoned' on this run: 0
OBSERVED: rows in the finding table: 0
OBSERVED: the dead-end ledger the frontier consults: []
OBSERVED: FINDINGS.md exists: False
OBSERVED: growth accepted the identical dead statement: ['probe the absent target bh-e2e-absent-cmd']
OBSERVED: every call site of abandon()/record_finding() in build_harness/:
    e2e_open.py:233: abandon()
    e2e_open.py:235: record_finding()
    e2e_open.py:244: record_finding()
OBSERVED: occurrences of 'finding' in loop.py: 0
OBSERVED: occurrences of 'finding' in lifecycle.py: 0
OBSERVED: positive control — after the operator's own calls, item state: abandoned
OBSERVED: positive control — ledger: ['probe the absent target bh-e2e-absent-cmd']
OBSERVED: positive control — growth now refuses it: items[0]: 'probe the absent target bh-e2e-absent-cmd' is on the dead-end ledger (ruled out)
```

The model's tool inventory does not close the gap. EXECUTE is offered
`read_file` and `write_file` only (`build_harness/loop.py:210-213`), so the
most a step could do is hand-author FINDINGS.md — which SCHEMA.md:301 forbids
as a rendering, and which would leave the `finding` table, and therefore the
ledger, still empty.

**Demonstration**: `evidence/cmds/09_loop_never_rules_out.sh`.
