# Ruled out — candidates examined and found compliant

Subject: `/home/edward/Projects/scratch/spec-audit-subject` at pinned commit
`2df7aab`, read in place by absolute path. This is the dead-end ledger for the
SCHEMA.md audit (item i_6115e322dc45): ground that has been covered and should
not be covered again. Confirmed divergences are in
[FINDINGS.md](FINDINGS.md).

Each entry says what was checked, how, and why the implementation satisfies the
clause. "Checked mechanically" means a script compared the two artefacts rather
than an eye passing over them; "driven" means the subject was executed and the
behaviour observed, with the transcript under `evidence/cmds/`.

Between them these entries and [FINDINGS.md](FINDINGS.md) account for every
clause of SCHEMA.md: §1's DDL, enums, defaults and prose invariants, §2's four
output contracts, and §3's registry, payloads and envelope.

## SCHEMA.md §1 — the DDL, column for column

Every ` ```sql ` fence in SCHEMA.md was extracted and diffed against
`build_harness/db.py:39` (`_DDL_V1`) with comments stripped and whitespace
normalised. The result is identical column for column, type for type, with
exactly four deltas, all benign:

1. **`run.executor` is absent from `_DDL_V1`.** It arrives by migration v7
   (`build_harness/db.py:380`) as `ALTER TABLE run ADD COLUMN executor TEXT NOT
   NULL DEFAULT 'loop' CHECK (executor IN ('loop', 'delegate'))`. SCHEMA.md:55
   anticipates exactly this: "Added by migration, so on disk it lands last; it
   reads here beside `backend` and `model` because that is where it belongs
   logically." Column order in the document is explicitly not a claim about
   disk order. Compliant.
2. **`item_scope` is absent from `_DDL_V1`.** It arrives by migration v6
   (`build_harness/db.py:333`) with the same shape SCHEMA.md:87 declares:
   `item_id`, `pattern`, `PRIMARY KEY (item_id, pattern)`, plus the three
   freeze triggers SCHEMA.md:107-112 requires. Same reasoning as `executor`:
   the schema is versioned, and the end state matches. Compliant.
3. **`item` carries an extra table-level CHECK** at `build_harness/db.py:76`:
   `CHECK (state <> 'running' OR (claim_id IS NOT NULL AND heartbeat_at IS NOT
   NULL))`. That is SCHEMA.md:103's invariant, "`state='running'` implies
   `claim_id IS NOT NULL AND heartbeat_at IS NOT NULL`", enforced by the
   storage layer rather than only by the code. Stricter than the document, and
   in the direction the document asks for. Compliant.
4. **Eight indexes** (`build_harness/db.py:150-157`) that SCHEMA.md never
   mentions. Indexes change no observable contract: no field name, type,
   nullability, default or enum. Not a divergence.

Nullability was part of the same diff and matches throughout, including the
deliberately nullable ones: `item.bears_on` (SCHEMA.md's own comment concedes
"NOT NULL in practice" without making it so), `attempt.cost_usd`
(SCHEMA.md:153, "nullable and stays NULL on CLI/subscription backends"),
`item.max_retries`, `receipt.assertion_count`, `receipt.negative_control_exit`
and `finding.obstruction`.

## SCHEMA.md §1 — every enum

Every `CHECK (... IN (...))` set in the document appears with identical members
in `build_harness/db.py:39`: `run.mode` (`closed`, `open`),
`run.disposition` (`create`, `adopt`, `extend`), `run.ceiling_unit` (`usd`,
`hours`, `iterations`), `run.end_reason` (`goal_verified`,
`operator_stopped`), `run.executor` (`loop`, `delegate`), `item.kind` (`build`,
`inquiry`), `item.owner` (`agent`, `HUMAN`), `item.state` (all eight:
`pending`, `ready`, `running`, `verifying`, `done`, `failed`, `blocked`,
`abandoned`), `item.block_kind` (`sticky`, `dependency`), `attempt.outcome`
(`ok`, `failed`, `abandoned`, `reclaimed`), `finding.status` (`established`,
`ruled_out`) and `assumption.reversal_cost` (`cheap`, `moderate`,
`expensive`).

The Python-side mirrors agree with their SQL counterparts, so a caller is
refused by a typed error before the constraint fires rather than differing from
it: `plan.ITEM_KINDS` and `plan.ITEM_OWNERS`
(`build_harness/plan.py:60`), `queue.ATTEMPT_OUTCOMES`
(`build_harness/queue.py:45`), `interpret.REVERSAL_COSTS`
(`build_harness/interpret.py:48`) and `findings.FINDING_STATUSES`
(`build_harness/findings.py:39`). No enum member exists on one side only, in
either direction.

## SCHEMA.md §1 — every default

`run.preset` defaults to `'full'`, `run.executor` to `'loop'`,
`verify_cmd.timeout_s` to `600`, `item.consecutive_failures` to `0`,
`item.frozen` to `0`, `attempt.transport_retries` to `0`, and `event.data` to
`'{}'`. All present with the documented values in `build_harness/db.py:39`,
`:380` and `:201`. No default is silently different and none is missing.

## SCHEMA.md §1: the invariants list, driven rather than read

SCHEMA.md:94 heads a list of "Invariants the code must hold, each traceable to a
documented failure". Three of them are behavioural rather than structural, so
they were established by driving a real queue through the states rather than by
reading `queue.py`. All three hold. The transcript is
`evidence/cmds/04_retry_and_block_invariants.sh`.

1. "`consecutive_failures` is cleared **by success only**, never by promotion
   out of `blocked`" (SCHEMA.md:96). `record_success`
   (`build_harness/queue.py:627`) carries the only `consecutive_failures = 0` in
   the package; the only other write is the increment in `record_failure`
   (`build_harness/queue.py:700-707`). `promote_ready`'s `blocked` branch
   (`build_harness/queue.py:229-236`) sets `block_kind` and `block_reason` to
   NULL and touches nothing else. Observed: an item parked at 2 failures, then
   promoted after its limit was raised, is still at 2 on arrival in `ready`, and
   reaches 0 only on the success that follows. Compliant.
2. "an item at its effective retry limit is **not** promoted out of `blocked`
   even when its deps are `done`" (SCHEMA.md:99). `build_harness/queue.py:226`
   skips the item when `failures >= effective_max_retries(...)`, before any
   state change. Observed: with its dependency `done` and zero unmet deps,
   `promote_ready` returns `[]` and the item stays `blocked(dependency)`. The
   companion clause, "The limit resolves identically wherever it is read", holds
   because `effective_max_retries` (`build_harness/queue.py:110`) is the sole
   resolver and both readers, the promoter at `:226` and the breaker at `:709`,
   compare with the same `>=` against it. No caller anywhere in
   `build_harness/` passes a `default_max_retries` other than the module default
   (`lifecycle.py:344` and the five `record_failure` sites in `loop.py` all take
   it), so the two cannot disagree in practice either. Compliant.
3. "`block_kind='sticky'` never auto-clears; `'dependency'` clears when deps
   land" (SCHEMA.md:101). `promote_ready`'s own SQL
   (`build_harness/queue.py:215-216`) selects only `state = 'pending'` or
   `blocked` with `block_kind = 'dependency'`, so a sticky row is never a
   candidate. Observed: a sticky item with no dependency at all is passed over
   by `promote_ready` and moves only on an explicit `unblock`. Compliant.

The fourth invariant on that list, `state='running'` implying a claim and a
heartbeat, is covered above under the DDL; the fifth and sixth, the freeze rules
and `item_scope`, are covered below.

## SCHEMA.md §1 — the receipt gate and the assertion-count rule

SCHEMA.md:173-175 gates `done` on a receipt with `exit_code = 0`, a `tree_sha`
equal to the current worktree SHA, and a non-zero `negative_control_exit`
wherever a control is defined. `receipts.check_gate`
(`build_harness/receipts.py:174`) iterates every `verify_cmd` the item owns and
returns a non-`ok` verdict for each of the three conditions in turn
(`build_harness/receipts.py:201`, `:203`, `:209`). SCHEMA.md:182's
assertion-count drop rule is implemented at `build_harness/receipts.py:193-200`
by fetching the two most recent receipts for the same `verify_cmd_id` and
halting when the count fell. Both the gate and the anomaly rule are present and
match. Compliant.

## SCHEMA.md §1 — the exit-code contract

SCHEMA.md:125-127 says 0 passes, 2 means preconditions unmet, anything else
fails, and that a 2 "routes to `blocked` with what is owed" rather than
counting as either a tick or a failure. `build_harness/loop.py:1166` branches
on `exit_code == 2` before the ordinary failure path, and
`build_harness/queue.py:811` parks the item with the reason
`preconditions unmet (exit 2): <command>`. Compliant.

Note that `check_gate` itself returns `failed` for exit 2
(`build_harness/receipts.py:201`); that is not the divergence it first looks
like, because the loop routes the 2 to `blocked` before the gate is consulted,
and the gate's job is only to decide whether a tick was earned. It was not.

## SCHEMA.md §1 — the freeze triggers

The invariant at SCHEMA.md:104-106 and the `item_scope` clause at
SCHEMA.md:107-112 are implemented as database triggers in migrations v3 and v6
(`build_harness/db.py:221` and `:341`): no update of `statement` or `ordinal`,
no delete, no insert into a closed run that already holds a frozen item, and
insert, update and delete all aborting on `item_scope`, `item_dep` and
`verify_cmd`. Setting `frozen` from 0 to 1 and ordinary state-machine updates
stay permitted, which is what makes the freeze usable. Compliant.

One asymmetry was examined and deliberately not recorded as a divergence. The
delete and statement/ordinal-update triggers (`build_harness/db.py:222`,
`:229`) fire on `OLD.frozen = 1` regardless of run mode, while SCHEMA.md:104
scopes its prohibition to a closed run. The insert trigger
(`build_harness/db.py:236`) *is* mode-gated, so the one permission the document
grants an open run, that "rows may be added", is honoured. The document never
grants deletion or statement rewriting on an open run, so binding those
everywhere is stricter than the text without contradicting it. Recorded here so
the same asymmetry is not re-examined as a candidate.

## SCHEMA.md §2 — the provenance stamp

The stamp shape at SCHEMA.md:228-235 is rendered by
`interpret.render_stamp` (`build_harness/interpret.py:189`) with the four
documented fields in the documented order under a `harness:` block, and
`GENERATED_BY = "build-harness/0.1"` (`build_harness/interpret.py:43`) matches
the document's `generated_by: build-harness/0.1` exactly, version string
included. `survey.STAMP_FIELDS` (`build_harness/survey.py:41`) is the same four
names, and `survey.parse_stamp` (`build_harness/survey.py:58`) returns `None`
on a missing delimiter, an unknown key, an empty value, a `regenerable` that is
not `true`/`false`, or any missing field. That is SCHEMA.md:238-240's fail-safe
rule, "an unparseable or absent stamp is treated as human, never as generated",
implemented in the safe direction. `findings.write_findings`
(`build_harness/findings.py:194`) and `interpret._refuse_if_human`
(`build_harness/interpret.py:337`) both refuse to overwrite an unstamped file.
Compliant.

## SCHEMA.md §2 — the generated SPEC.md section list

SCHEMA.md:249-254 fixes six sections in order. `interpret.SPEC_SECTIONS`
(`build_harness/interpret.py:46`) is `("Goal", "Mode", "Acceptance", "Scope",
"Out of scope", "Environment")` and `_render_spec_body`
(`build_harness/interpret.py:306-319`) emits them as `## ` headings in that
same order. SCHEMA.md:256's rule that an acceptance entry without a command is
diverted to an assumption rather than written is implemented at
`build_harness/interpret.py:411-419`, and a spec with no commanded criterion at
all raises `NoFalsifiableAcceptance`. Compliant.

## SCHEMA.md §2: the `checklist.yaml` field shape and its stamp

The worked example at SCHEMA.md:262-279 was compared field for field against
`render_checklist_yaml` (`build_harness/plan.py:445`). The renderer emits `mode`,
then per item `id`, `statement`, `kind`, `owner`, `bears_on`, `deps`, an optional
`scope` and a `verify` list whose entries carry `command` always and
`negative_control` / `assertion_regex` only when set. That is the example's field
set exactly, and the two conditional fields are conditional in the direction the
document asks for: `scope` is marked `# optional` at SCHEMA.md:274 and
`negative_control` is "`NULL` = not yet built" at SCHEMA.md:120, so omitting them
is how "not declared" is expressed rather than a dropped field. `ordinal` is
absent from both the example and the rendering, and is assigned mechanically
(`build_harness/plan.py:426`, `:836`). Compliant.

The stamp is written with `regenerable=False` at both writers,
`build_harness/plan.py:653` (freeze) and `:895` (growth), matching the
`regenerable: false` the SCHEMA.md:264 example carries and distinguishing it from
the `regenerable=True` of SPEC.md and FINDINGS.md. Noted so it is not raised
later: that example writes the stamp as a one-line flow mapping while
`render_stamp` emits a block mapping. The normative stamp is the block form at
SCHEMA.md:228-235, which `render_stamp` reproduces exactly; the two spellings are
the same YAML. Not a divergence.

## SCHEMA.md §2: SQLite authoritative, the file a rendering

SCHEMA.md:286 says that from the freeze "**SQLite is authoritative and the file is
a rendering**". Nothing in `build_harness/` parses `checklist.yaml` back: there is
no YAML reader in the package at all (`build_harness/plan.py:442` notes the
renderer takes "no PyYAML"), and growth rebuilds the whole checklist from the rows
via `_existing_checklist` (`build_harness/plan.py:673`), which reads `item`,
`item_dep`, `verify_cmd` and `item_scope` and round-trips every field including
`scope`, before re-rendering the file whole at `build_harness/plan.py:896`. The
file cannot drift into authority because it is never read. Compliant.

## SCHEMA.md §1 and §2: `scope` as advisory, and the unscoped case

SCHEMA.md:283 says an omitted or empty `scope` means "the item declares none, and
no `scope.exceeded` can fire for it". `build_harness/loop.py:1305` guards the emit
with `if patterns:` on the result of `scope.item_patterns`, so an item with no
`item_scope` rows emits nothing. SCHEMA.md:110-112's "emits `scope.exceeded`
*after* `commit.made`, so the commit stands regardless" is the literal ordering in
`build_harness/loop.py`: `commit.made` at `:1288`, the scope diff and its event at
`:1305-1319`, with the function returning `"done"` either way. Nothing gates work
on scope. Compliant.

## SCHEMA.md §1: `item.state` written only by the harness, and `run.goal` immutable

SCHEMA.md:21 is the document's headline rule: "**`item.state` is written only by
the harness.** No model output sets it, and no file in the worktree is
authoritative for it." Every `UPDATE item` in the package is one of three:
`_set_state` (`build_harness/queue.py:174`), which refuses any pair outside
`_ALLOWED` (`:53`) before writing; the heartbeat touch (`:366`); and the freeze
(`build_harness/plan.py:543`). Only the first writes `state`, it is reached solely
from `queue`'s own typed transitions, and no tool-call argument reaches it.
Compliant.

`run.goal` is commented "frozen at INTERPRET; immutable" (SCHEMA.md:30). The three
`UPDATE run` statements in the package are `build_harness/cli.py:206-209`, which
sets `mode`, `goal` and `disposition` from the `InterpretResult` in the statement
immediately after `interpret()` returns, `build_harness/lifecycle.py:171`
(`ended_at`, `end_reason`) and `build_harness/detached.py:345` (`executor`). The
only write to `goal` is the one that freezes it, at the moment the comment names,
so no path mutates it afterwards. There is no trigger enforcing this the way the
checklist freeze is enforced, but the document asks for the property and the
property holds. Compliant.

## SCHEMA.md §1: `transport_retries` counted apart from `seq`

SCHEMA.md:148 requires that "A rate limit must never consume one of an item's two
attempts (§4) — count them apart". `queue.start_attempt` has exactly one call site
(`build_harness/loop.py:917`), outside the retry ladder; `_send_on_ladder`
(`build_harness/loop.py:303`) retries inside `turn.send()` and its own docstring at
`:316-318` states that past `max_retries` the error re-raises but is "never an item
attempt". The count is carried separately into `end_attempt` as
`transport_retries`, the column SCHEMA.md:143 declares. Compliant.

## SCHEMA.md §1: the dead-end ledger read before growth

SCHEMA.md:217, "The dead-end ledger is `status='ruled_out'`, read before the
frontier grows." `grow_frontier` calls `ruled_out_ledger`
(`build_harness/plan.py:791`) before it parses a single raw item, and refuses any
new statement already on it with `RuledOutStatement`
(`build_harness/plan.py:801-804`). The ledger is also returned in the
`GrowthResult` so the caller can show what was consulted. Compliant.

## SCHEMA.md §2 — checklist validation rules 1 to 5

Rules 1 to 5 at SCHEMA.md:292-296 are each implemented in order in
`validate_checklist` with a distinct typed error: duplicate id and dangling
dependency (`build_harness/plan.py:254-266`), cycles by three-colour iterative
DFS (`:268-289`), agent items needing a verify command (`:291-296`), non-empty
`bears_on` on open runs (`:298-304`), and ordinal topological consistency
(`:306-313`). All five fire. Rule 6 does not, which is
[divergence 6](FINDINGS.md).

## SCHEMA.md §2 — FINDINGS.md as a rendering

`findings.record_finding` (`build_harness/findings.py:74`) validates, inserts
the `finding` row, emits `finding.recorded`, and then regenerates the file
whole via `write_findings`, which is the loop-inserts/harness-renders split
SCHEMA.md:301 describes. `render_findings_body`
(`build_harness/findings.py:146`) emits one `###` block per row with fields in
table order. The §1 rule that `evidence` and `obtained_by` are `NOT NULL` and
that `obstruction` is "required when `status='ruled_out'`" is enforced ahead of
the insert as typed errors (`build_harness/findings.py:95-111`), including the
converse refusal of an obstruction on an established finding. Compliant, and
the contrast with the `assumption` table is what makes
[divergence 5](FINDINGS.md) a gap rather than a design choice applied evenly.

## SCHEMA.md §3 — the registry, and the payload of every emitted type

The §3 table has 22 rows, three of which name a pair (`item.claimed` /
`item.reclaimed`, `attempt.started` / `attempt.ended`, `blocked.raised` /
`blocked.cleared`), so it names 25 distinct types. `db.EVENT_TYPES`
(`build_harness/db.py:168`) holds exactly those 25 strings, no more and no
fewer, and the `event` table's CHECK is interpolated from that same tuple
(`build_harness/db.py:196`) so the registry and the storage constraint cannot
drift.

The `data` keys of all 20 types that *are* emitted were extracted from the AST
of every `append_event` call site and compared against the table's `data`
column. Every one matches: `run.started` carries mode, preset, model, backend,
executor, ceiling (`build_harness/lifecycle.py:202`); `run.ended` carries
end_reason, items_done, items_total (`:175`); `item.state_changed` carries
from, to, reason (`build_harness/queue.py:177`); `item.claimed` and
`item.reclaimed` carry claim_id, prior_heartbeat_at (`:341`, `:405`);
`attempt.started` and `attempt.ended` carry seq, outcome, wall_ms, cost_usd
(`:499`, `:558`); `verify.ran` carries command, exit_code, assertion_count,
tree_sha (`build_harness/loop.py:724`); `receipt.written` carries receipt_id,
verify_cmd_id (`build_harness/receipts.py:148`); `commit.made` carries sha,
item_id, files, insertions, deletions (`build_harness/loop.py:1288`);
`blocked.raised` and `blocked.cleared` carry block_kind, reason, owed (five
sites in `build_harness/queue.py`); `finding.recorded` carries status, claim
(`build_harness/findings.py:134`); `stall.detected` carries window,
items_since_result, tried (`build_harness/stall.py:105-110`);
`transport.retry` carries condition, action, model_before, model_after
(`build_harness/loop.py:1006`, `:1023`); `pricing.unknown_model` carries model,
prompt_tokens, completion_tokens (`:993`); `audit.ran` carries findings_count,
findings, window, mode (`build_harness/audit.py:279`), with `mode` taking the
documented values `model` and `mechanical` (`build_harness/audit.py:269-271`);
`scope.exceeded` carries item_id, patterns, files
(`build_harness/loop.py:1309`); `loop.heartbeat` carries pid
(`build_harness/lifecycle.py:231`); and `verify.suspect` carries reason, error
(`build_harness/queue.py:721`). No emitted type has a wrong, missing or extra
key. The five that carry no payload because they are never emitted are
[divergences 1 to 5](FINDINGS.md).

## SCHEMA.md §3 — the envelope and the seq rule

The common envelope at SCHEMA.md:316-317 is written with exactly the keys
`ts`, `run_id`, `seq`, `type`, `item_id`, `data`
(`build_harness/events.py:115-122`), and `_REQUIRED_KEYS`
(`build_harness/events.py:44`) is the same six on the read side. `ts` is
ISO8601 UTC to millisecond precision with a `Z` suffix
(`build_harness/events.py:66-71`), matching the example.

SCHEMA.md:320-322 makes a `seq` gap an alerting condition rather than a quiet
stream. `read_events` (`build_harness/events.py:181-190`) checks per-run
contiguity from 0 in file order and raises `CorruptStream` on a gap, a
malformed line, a truncated final line, a blank line or missing envelope
fields, carrying the partial results on the exception rather than returning a
damaged stream as if it were healthy. `seq` allocation and the file append
happen inside one `BEGIN IMMEDIATE` transaction
(`build_harness/events.py:104-134`), so concurrent writers cannot open a gap or
misorder the file. `append_event` also refuses a type outside the registry
(`build_harness/events.py:89`). Compliant.

---

The entries below come from the SPEC.md lifecycle, phases and control-flow
sweep (item i_982259e5698a): §1's freeze and item fields, §3's loop, states,
bounds and receipts, §5's cost control, §7's lifecycle verbs. Confirmed
divergences from the same sweep are [7 to 10](FINDINGS.md).

## SPEC.md §1 — the dependency gate

SPEC.md:290, "the harness refuses to start an item whose deps are not ticked".
`promote_ready` calls `_deps_done` for every candidate
(`build_harness/queue.py:223`) and skips the item outright when a dependency is
not `done`; the run loop only ever claims from `ready`
(`build_harness/lifecycle.py:346`), and `run_item` raises `NotReady` for
anything else (`build_harness/loop.py:898`). Driven, in the same run that
establishes [divergence 7](FINDINGS.md): an item whose only dependency was
unticked stayed `pending` while its siblings were promoted. Compliant, and it
is what makes divergence 7 a gap in a sentence whose other half works rather
than an unimplemented sentence.

## SPEC.md §3 — the iteration budget

SPEC.md:497, "| iterations per run | `ceil(1.5 × items)` |". `bounds.iteration_budget`
(`build_harness/bounds.py:61`) is `math.ceil(1.5 * n_items)` over the run's
frozen item count, and `check_iteration_budget` (`:80`) counts started attempts
and raises `IterationBudgetExhausted` at the limit. Enforcement sits at
`build_harness/loop.py:901`, before `queue.claim` at `:912`, so an exhausted run
refuses to start rather than discovering it mid-attempt — which is the shape
SPEC.md:487-490's "a loop with only a money cap can spin" asks for. Compliant.

## SPEC.md §3 — attempts per item, and the park that follows

SPEC.md:496, "| attempts per item | 2, then `BLOCKED.md` |".
`queue.DEFAULT_MAX_RETRIES = 2` (`build_harness/queue.py:43`), and
`record_failure` (`:672`) returns the item to `ready` under the limit and parks
it `blocked(dependency)` at it. Driven: attempt 1 returned `ready`, attempt 2
returned `blocked` with `retry limit reached (2/2)`. The count is right and the
park happens. What does *not* happen is the second half of that table cell, the
file — [divergence 10](FINDINGS.md). Compliant on the bound itself.

## SPEC.md §3 — the per-step bounds and the requery ladder

SPEC.md:494-495 fixes 25 tool calls and 3 requeries then autosubmit per step;
SPEC.md:506-508 routes format errors, blocked actions and syntax errors to a
requery; SPEC.md:515-518 makes zero extractable actions from a non-empty
response an error, requeried once naming the expected form. `run_step`
(`build_harness/loop.py:417`) takes `max_tool_calls=bounds.MAX_TOOL_CALLS_PER_STEP`
and `max_requeries=bounds.MAX_REQUERIES_PER_STEP` (`build_harness/bounds.py:34-35`,
25 and 3), autosubmits on either ceiling (`build_harness/loop.py:481`, `:511`,
`:521-526`), and handles the empty extraction with a one-shot flag at `:489-495`
that raises `EmptyExtraction` (`:111-117`) on a second empty reply rather than
returning a completed step. Transport retries are counted apart and are
explicitly "never an item attempt" (`:316-318`), which is SCHEMA.md:148's rule
already ruled out above. Read, not driven — exercising it needs a backend that
returns garbage, which is outside `notes/RECIPE.md`'s faux-backend reach.
Compliant.

## SPEC.md §3 — claim expiry and the worktree reset before a retry

SPEC.md:424-429's four bullets. An item in `running` holds `claim_id` and
`heartbeat_at`, enforced by the table CHECK (`build_harness/db.py:76`);
`reclaim_stale` (`build_harness/queue.py:370`) selects `running` rows whose
heartbeat is older than the TTL, ends the open attempt `outcome='reclaimed'`
rather than discarding it, and returns the item to `ready`; the run loop calls
it at startup (`build_harness/lifecycle.py:310`), which is the "reclaimed on the
next start" the bullet asks for. The fourth bullet, the worktree reset, is
`reset_worktree` (`build_harness/loop.py:563`, `git reset --hard` then
`git clean -fd`) called at `build_harness/loop.py:928` whenever a prior ended
attempt exists — reclaimed or plainly failed. The single exception is a
transport-exhausted abandon, which `build_harness/loop.py:922-928` skips
deliberately and which SPEC.md §4 (1b-8) is the authority for, not §3.
Compliant.

## SPEC.md §3 — stall detection, the stalled half

SPEC.md:442's first bullet and SPEC.md:445-448's "it does **not** end the run".
`check_stall` (`build_harness/stall.py:55`) emits `stall.detected` carrying
`window`, `items_since_result` and `tried` — the "with what has been tried" the
clause requires — and returns; nothing in `build_harness/lifecycle.py:399`'s
call site acts on the return value, so the run continues. Driven as the positive
control of [divergence 9](FINDINGS.md)'s demonstration: three dry attempts fired
the event with the three statements attempted. Compliant. The second bullet,
circling, is divergence 9.

## SPEC.md §3 — the per-item DEVLOG gate

SPEC.md:460-462, "COMMIT will not complete unless the item id appears in
`DEVLOG.md`. This is a `grep`, not a model call". `build_harness/loop.py:1263-1274`
does exactly that: `audit.append_devlog` writes the dated entry, then
`audit.devlog_mentions` (`build_harness/audit.py:122`) greps for the item id and
a miss becomes an ordinary `record_failure` with the tick never granted.

Examined and deliberately not recorded as a divergence: because the loop writes
the entry immediately before grepping for it, the gate is near-vacuous — it can
fail only if the write silently did not land. That is in tension with P6
(SPEC.md:313) in spirit, but no clause is contradicted: SPEC.md:462 specifies
the check and its mechanism, SPEC.md:897 assigns authorship of `DEVLOG.md` to
the loop, and the implementation satisfies both readings. Recorded so the same
ground is not re-opened as a candidate.

## SPEC.md §5 — the item cost cap, and caps aborting cheaply

SPEC.md:500-501's item half and SPEC.md:679-680, "Tripping a budget ends the
iteration; it does not wind down through six more expensive steps".
`bounds.item_cost_cap` (`build_harness/bounds.py:108`) returns
`DEFAULT_ABS_ITEM_COST_USD` until `COST_CAP_MIN_SAMPLES` metered samples exist
and `ITEM_COST_CAP_MULTIPLE × median` after, and `run_item` re-checks the
running total after every step (`build_harness/loop.py:1141`, `:1156`, `:1252`),
aborting through `abort_over_cap` rather than continuing the remaining steps.
Driven: with four samples the cap was the $5.00 absolute, with five it was
$0.3000 = 3× the $0.1000 median. The zero-median fallback (`:129-130`) is the
subscription case SPEC.md:714-717 anticipates. Compliant — the divergence in
this sentence is the step half, [divergence 8](FINDINGS.md).

## SPEC.md §5 — the startup configuration-error check, folded into divergence 3

SPEC.md:682-683 and again SPEC.md:711-712: "a cap set below observed cost is a
configuration error and the harness says so at startup". No such check exists —
`grep -rn 'configuration error'` over the package returns nothing, and nothing
compares a configured cap against a median anywhere. It is recorded here rather
than as its own divergence because it would double-count
[divergence 3](FINDINGS.md): the only configurable cap in the schema is
`run.ceiling_value`, no code path ever sets it (`ceiling` appears in
`build_harness/cli.py` not at all, and only in the `run.started` payload
assembly at `build_harness/lifecycle.py:194-215`), and the item cap is computed
rather than configured, so there is no operator-supplied number for a startup
check to reject. The gap is the same gap divergence 3 establishes, seen from
§5's side.

## SPEC.md §7 — pause releases the claim, and `kill` is not a CLI verb

SPEC.md:872, "`pause` | abandon the in-flight step, release the claim, exit
now", and SPEC.md:879-880's insistence that this is why pause differs from a
bare exit. `run_item` polls the control between steps (`build_harness/loop.py:1054-1055`)
and `pause_item` (`:1057-1071`) calls `queue.release` with the attempt's
accumulated usage before returning `'paused'`, so the claim is dropped and the
item returns to `ready` — not merely an exit at the item boundary. Read, not
driven. Compliant.

SPEC.md:874 lists `kill` as the fourth verb while the CLI exposes
`run`/`pause`/`stop`/`resume`/`progress` (`build_harness/cli.py:392-427`).
Examined and not recorded as a divergence: the row's own effect column says
"immediate. The claim expires and is reclaimed on next start (§3)", which is a
description of an external `SIGKILL` and its recovery rather than a subcommand,
and `build_harness/lifecycle.py:252-255` implements exactly that recovery
("``queue.reclaim_stale`` — which IS the kill verb's recovery"). A harness
subcommand that kills the harness would be the odd reading. Compliant.

## SPEC.md §3 — the DOC AUDIT cadence, both halves

SPEC.md:464, "**Every N items (default 5) and at run end, one cheap call.**"
`AUDIT_EVERY_ITEMS = 5` (`build_harness/audit.py:46`) is the default, and the
every-N call fires at `build_harness/lifecycle.py:394-397` on
`len(commits_since_audit(...)) >= AUDIT_EVERY_ITEMS`. The window is derived
from `commit.made` events rather than a counter (`build_harness/audit.py:137`),
so a resumed run inherits its predecessor's unaudited commits instead of
restarting the count — stronger than the clause asks for, not weaker.

The run-end half looked like a gap and is not. `run_audit` is called on exactly
two of `run_loop`'s six exits: the operator stop (`build_harness/lifecycle.py:335`)
and `goal_verified` (`:354`). The other four — `blocked` (`:361`), `paused`
(`:366`, `:388`), `budget_exhausted` (`:383`) and `transport_exhausted` (`:390`)
— return with no audit, but none of them ends the run. Each leaves the `run` row
open for a later `resume`, which the `budget_exhausted` comment states outright
("A refusal, not an ending: nothing was claimed, and the run row stays open").
`end_run` is called at `:338` and `:357` and nowhere else in the loop, so the
two exits that audit are precisely the two that end. Compliant.

SPEC.md:480-481's "A silent audit that finds nothing is reported as *ran, found
nothing*, never as absence of output (P6)" holds on the same reading:
`run_audit` emits `audit.ran` with its `findings_count`, `findings`, `window`
and `mode` unconditionally (`build_harness/audit.py:279-290`), which is already
recorded under SCHEMA.md §3's registry sweep above. Compliant.
