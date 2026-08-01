# Seams for D6, D8 and D1

Item `i_7a02e02bb5a7`. A locating note, not a fix: every line number below was
read off the tree at the time of writing and no code was changed. Line numbers
are anchors for the fixing items, so re-grep the symbol if a number has drifted.

Sibling item `i_45690c437524` covers D10, D7 and D11 in `parts/seams-a/notes.md`.

**All three of these already have their open decisions recorded.** This run's
`ASSUMPTIONS.md` carries five blocks that bind the fixing items: two on D1
(where the operator supplies unit and value; what "alert at each multiple"
means when a step jumps two multiples; what happens when the unit disagrees
with the backend), one on D6 (re-render the whole file, never append), one on
D8 (rows inserted at INTERPRET, before the preamble commit). Read those before
inventing an answer — they are the operator's, not ours to re-decide here.
Where a decision is genuinely still open, it is named as such below.

---

## D6: `BLOCKED.md` is not written on exit 2 or per-item attempt exhaustion

**Clause restored.** SPEC.md:895's artifact table: `BLOCKED.md` — "what needs a
human, and why", written by the "harness, on exit 2 or attempt exhaustion".
SPEC.md:542 gives exit 2 its meaning ("preconditions unmet, nothing asserted"),
and the §3 bounds table (quoted at `plimsoll/bounds.py:9`) ends the retry ladder
with "2 attempts, then BLOCKED.md". Neither of the two named paths writes it.

**What already exists (the half that is done, `d53cbd4`).** `plimsoll/blocked.py`
is a complete writer and needs no new code:

- `blocked_items` (blocked.py:47) — every `blocked`/`failed` item in checklist
  order, with `block_kind`, `block_reason`, `consecutive_failures`.
- `waiting_on_blocked` (blocked.py:59) — the dependents that turn one parked
  item into a dead run.
- `render_blocked_body` (blocked.py:79) — fenced block reasons via
  `findings.fence_for`, so a heredoc in a reason cannot forge document
  structure.
- `write_blocked` (blocked.py:132) — regenerate whole, stamped, refusing an
  unstamped (human-authored) file. Signature: `(conn, run_id, *, root,
  generated_at)`.

Its one caller is `plimsoll/lifecycle.py:211`, inside `_record_exhausted`
(lifecycle.py:177), reached from the queue-exhaustion exit at lifecycle.py:534.
That function is the whole pattern to copy, including its two deliberate
choices: the `run.exhausted` event is emitted **before** the file write
(lifecycle.py:198-208), and `RefusingHumanOverwrite` is caught and swallowed
(lifecycle.py:217-218) because "writing BLOCKED.md must never be what stops
this being recorded". `_stamp_time` (lifecycle.py:221) is the private
epoch → `%Y-%m-%dT%H:%M:%SZ` helper the write needs; it is module-private to
`lifecycle`, so a second caller either imports it, duplicates it, or it moves.

**Path 1: exit 2.** `plimsoll/loop.py:1431` — `if exit_code == 2:` returns
`queue.record_precondition_unmet(...)` (loop.py:1434-1442). That recorder is
`plimsoll/queue.py:847`, which delegates to `_park_sticky_from_verifying`
(queue.py:798): ends the attempt `abandoned`, sets `blocked(sticky)` with
`block_reason = f"preconditions unmet (exit 2): {command}"` (queue.py:864), and
emits `blocked.raised` (queue.py:836-843). Everything the file would render is
in the table by then. Nothing writes the file.

**Path 2: per-item attempt exhaustion.** `plimsoll/queue.py:720`
`record_failure`. Under the limit the item returns to `ready` (queue.py:794);
at `failures >= limit` (queue.py:758) it sets `blocked(dependency)` with
`block_reason = f"retry limit reached ({failures}/{limit}): {error}"`
(queue.py:759), fires the `verify.suspect` heuristic (queue.py:767-776) and
emits `blocked.raised` (queue.py:785-792), then **returns the string
`"blocked"`** (queue.py:793). That return value is the cheapest possible
trigger: the loop's four `record_failure` call sites are loop.py:1363 (inside
the `record_empty` closure), 1444 (verify failed), 1472 (tick refused) and 1531
(the DEVLOG doc-audit gate), and only the recorder knows which of them hit the
limit.

**Where the write can go, and why the obvious place cannot have it.**
`plimsoll/queue.py` is a pure state machine: it takes `(conn, path, item_id)`
and knows nothing about `root`, which `write_blocked` requires. So the seam is
`plimsoll/loop.py`'s `run_item` (loop.py:1034), which has `root`, `conn`,
`path`, `run_id` and `now` in scope, and whose every terminal branch is a
`return queue.record_*(...)`. The shape that fits is a small wrapper around
those returns — "if the recorder said `blocked`, re-render the file" — which
also covers `record_halt` and `abort_over_cap` for free. D6 names only exit 2
and attempt exhaustion; widening it to every park is arguably right and is a
scope call the fixing item should make explicitly rather than by accident.

**Two traps, both sharp.**

1. *`git clean -fd` eats it.* `loop.reset_worktree` (loop.py:678) runs
   `git reset --hard` **and** `git clean -fd` (loop.py:691-692), and `run_item`
   calls it at loop.py:1160 whenever an item has any prior ended attempt. A
   `BLOCKED.md` written mid-run and left uncommitted is therefore reverted (it
   is a tracked file in this repo) or deleted (if untracked) by the next
   *retried* item's reset. `lifecycle._record_exhausted` never had this problem
   because it fires at the end of the run with nothing after it. Whatever D6
   does has to survive that, or say why it does not need to.
2. *Concurrency.* Parallel batches (`lifecycle._drive_batch`, lifecycle.py:227)
   give each worker its own connection via `db.reconnect` and run them in
   threads. Two workers parking two items would both re-render the same file.
   The render is whole-file and idempotent from the table, so the outcome is
   benign, but the write itself is not atomic and there is no lock on this
   path.

**Existing tests.** `tests/test_exhausted.py` is the file that pins the
already-working half and is the template: `test_blocked_md_is_written_with_the_reason_and_the_dependents`
(:138, asserts `"retry limit reached (2/2)"` at :143),
`test_a_human_authored_blocked_file_is_not_destroyed` (:156, the refusal
control), `test_the_run_stays_open` (:147),
`test_a_block_reason_cannot_escape_into_document_structure` (:254). Its fixture
builds the blocked state directly at :107 rather than driving the loop, so the
new paths need loop-level or queue-level coverage it does not provide.
Behaviour the fix must not disturb: `tests/test_receipts.py:225-255` (the exit-2
park, including the exact `blocked.raised` payload with `"owed": "exit 2"`),
`tests/test_toolchain.py:377` ("exit 2 is neither pass nor fail — counter
untouched"), `tests/test_queue.py:130` (`test_sticky_block_does_not_auto_clear_28712`),
`tests/test_queue.py:150` (`test_at_failure_limit_not_promoted_35072`),
`tests/test_queue.py:438` (`test_blocked_events_carry_payload_keys`),
`tests/test_lifecycle.py:408` (`test_all_blocked_returns_blocked_run_open`) and
`tests/test_loop.py:300` (first failure returns `ready`). None of these asserts
the *absence* of a `BLOCKED.md`, so extending is addition, not substitution —
but several run the loop in a tmp repo, so a new file appearing in the worktree
could move a commit's file count. `tests/test_loop.py:380`'s two-file
expectation is the one to re-read (it is also flagged for D7).

**Negative control.** The obvious one: a run where the item passes has no
`BLOCKED.md` written. `tests/test_doc_audit.py:221`
(`assert not (repo / "BLOCKED.md").exists()  # nothing owed, nothing written`)
is the existing precedent for that assertion, and it is also the test most
likely to *break* if a new write site is placed too broadly — it drives a whole
clean item to completion and asserts the file's absence, so it doubles as the
control and as the guard against over-widening the trigger.

---

## D8: the `assumption` table has no writer; `ASSUMPTIONS.md` renders from memory

**Clause restored.** SCHEMA.md:384, "`ASSUMPTIONS.md` and `FINDINGS.md`":
"Renderings of their tables, regenerated whole. Never hand-edited by the loop —
it inserts rows, the harness renders. One `###` block per row, fields in table
order." Today only half of that sentence is true, and only for FINDINGS.md.
SPEC.md:894 makes the file's writer "loop, at INTERPRET, once"; SPEC.md:905
says it "matters most when the operator supplied one prompt and left".

**The table (exists, empty forever).** `plimsoll/db.py:171`, `CREATE TABLE
assumption` — `id, run_id, item_id, ambiguity, choice, rejected,
reversal_cost CHECK IN ('cheap','moderate','expensive'), recorded_at`, with
`idx_assumption_run_id` at db.py:189 and the table named in `db.TABLES`
(db.py:572). Mirrored in SCHEMA.md:270. **No `INSERT INTO assumption` exists
anywhere in the tree.** The event type `assumption.recorded` is already in the
§3 registry (db.py:216, SCHEMA.md:423, payload `ambiguity, choice,
reversal_cost`) and is likewise never emitted. So D8 needs **no migration and
no registry change**: the schema is already ahead of the code.

**The current renderer (from a tuple, not the table).**
`plimsoll/interpret.py:323` `_render_assumptions_body(assumptions: tuple[Assumption, ...])`
builds `### {ambiguity}` + `- choice/rejected/reversal_cost`. Its input is the
in-memory `tuple[Assumption, ...]` assembled in `interpret()`
(interpret.py:372): the model's own `assumptions` plus `gap_assumptions`
synthesised from uncommandable acceptance criteria (interpret.py:411-420). The
write is `_write_stamped(assumptions_path, stamp, ...)` at interpret.py:438,
guarded by `_refuse_if_human` at interpret.py:433-435, with `assumptions_path`
set at interpret.py:430. `Assumption` is the frozen dataclass at
interpret.py:146, described in its own docstring as "column-for-column the §1
`assumption` row" — the mapping D8 needs is already written down.

**The model to copy, exactly as the goal says.** `plimsoll/findings.py`:

| findings.py | what the assumption side needs |
| --- | --- |
| `finding_id` (:97) — `f_<12 hex>` from `sha256(f"{run_id}:finding:{seq}")` | the same mechanical, deterministic id derivation; never model-chosen |
| `record_finding` (:109) — validate, `SELECT COUNT(*)` for `seq` (:185), `INSERT` under `with conn:` (:189), `append_event` (:212), then re-render (:220) | one function that inserts, emits `assumption.recorded`, and rewrites the file |
| `render_findings_body` (:257) — `SELECT ... ORDER BY recorded_at, id`, one `###` block per row | `render_assumptions_body(conn, run_id)`, replacing the tuple version |
| `_field` (:238) + `fence_for` (:224) — multi-line values as indented fenced blocks | ambiguity/choice/rejected are free text from a model; the same containment applies, and the current tuple renderer has none |
| `write_findings` (:320) — `parse_stamp` refusal, `render_stamp(..., regenerable=True)`, whole-file write | `write_assumptions`, byte-for-byte the same shape |

Note the containment row: `findings.py`'s module docstring (findings.py:29-39)
records that the audit that found D8 was itself damaged by exactly this bug —
free text escaping its field and forging `##` headings. The tuple renderer at
interpret.py:323 interpolates raw. Copying `_field` is not gold-plating; it is
copying the fix.

**The insert site, and the one thing that makes it awkward.**
`ASSUMPTIONS.md` (this run's, quoted above) fixes it: rows are inserted at
INTERPRET when the spec is accepted, before the preamble commit. But
`interpret()` (interpret.py:372) **takes no connection** — its callers do:

- `plimsoll/cli.py:216` `cmd_run`, which already has `conn` open and already
  does a post-interpret `UPDATE run SET mode/goal/disposition` at cli.py:227-231
  (and commits the preamble at cli.py:250, `_commit_preamble` at cli.py:82).
- the three e2e drivers: `plimsoll/e2e_closed.py:161`,
  `plimsoll/e2e_open.py:202`, `plimsoll/e2e_closed_delegate.py:171`.

So the fixing item chooses between (a) threading `conn` into `interpret()` —
which `plan()` already receives — and inserting there, or (b) inserting in
`cmd_run` beside the existing `UPDATE run`. (a) keeps one writer and matches
`plan`; it changes a signature used by 4 production call sites and 2 test
helpers (`tests/test_interpret.py:59` `run_interpret`, 12 call sites in that
file; `tests/test_presets.py:466` `_interpret`, 3 call sites). (b) leaves the
three e2e drivers to be updated one by one and risks a fourth caller later that
forgets. Neither is a weakening of a test; both are mechanical.

Second, smaller decision: on the `adopt` path `SPEC.md` is not written but
`ASSUMPTIONS.md` is (interpret.py:386, in the `interpret` docstring), so the
insert must not be conditioned on `spec_path`.

**Existing tests.** `tests/test_interpret.py` pins the current file:
`test_create_writes_all_six_sections_in_order` (:77), the gap-diversion
assertions at :125-130 (`"feels intuitive to use"` and `"acknowledged gap"`
must both survive in the rendered ASSUMPTIONS.md),
`test_stamp_round_trips_through_survey_parse_stamp` (:87),
`test_never_overwrites_an_unstamped_file` (:216),
`test_refused_assumptions_write_leaves_no_partial_spec` (:224),
`test_regenerates_a_stamped_prior_run_spec` (:233). `tests/test_presets.py:483`
pins the `auto_decide` refusal, which fires **before** anything is written
(interpret.py:421-426) — the insert must sit after that check or a refused
interpretation leaves rows behind. `tests/test_cli_findings.py` (the whole
file, 20 tests) is the shape a CLI-level assumption test would take if D8 grows
one, and `tests/test_finding_containment.py` is the containment suite to mirror.
`tests/test_schema.py:56` (`test_all_eight_tables_exist`) and
`tests/test_events.py:39` (`test_registry_holds_27_types`) already pass and stay
untouched.

**Negative control.** A run with no ambiguities renders "No ambiguities
required a decision." (interpret.py:324-325) and inserts no rows — the existing
empty-section precedent, and the control that proves the new query is reading
the table rather than always printing blocks.

---

## D1: the run ceiling is never set and `ceiling.alert` is never emitted

**Clause restored.** SPEC.md:699, "The run ceiling alerts; it does not stop",
decided 2026-07-28. Its table (SPEC.md:704-707) separates the **item cap**
("aborts *that item* immediately") from the **run ceiling** (SPEC.md:707:
"alerts loudly in `progress` and the event stream; **the run continues**").
SPEC.md:714-726 is the unit table (API metered → USD; CLI subscription →
wall-clock hours and iterations, not dollars) with the reason: "a dollar
ceiling that can never trip is a control that silently does not exist".
SPEC.md:730-733: "The alert repeats at each multiple of the ceiling rather than
firing once", because "a single alert at hour two of a sixty-hour run is
indistinguishable from no alert". SPEC.md:734-736 is the stake: "An open run
has no automatic end. This is the mechanism that makes that safe to live with."
`LATER.md:176-179` records the same gap in the project's own words.

One line in that section is **not** in D1's scope and must not be implemented
by accident: SPEC.md:709-712's "a cap set below observed cost is a
configuration error and the harness says so at startup" is D3, which
DIVERGENCES.md resolves as a *spec amendment*, not code. D1's only startup
refusal is the unit mismatch below.

**Everything except the code already exists.**

- Columns: `plimsoll/db.py:80-81` — `ceiling_unit TEXT CHECK (ceiling_unit IN
  ('usd','hours','iterations'))` and `ceiling_value REAL` with the comment
  "alerts at each multiple; never stops". Same at SCHEMA.md:37-38. The CHECK
  fixes the vocabulary: three units, and the operator's `--ceiling-unit` must
  be one of them.
- Event type: `ceiling.alert` at `plimsoll/db.py:218`, payload `unit, value,
  multiple`, "at each multiple, not once" (SCHEMA.md:427). Registered, never
  emitted. **No migration and no registry change is needed** —
  `tests/test_events.py:39` (`test_registry_holds_27_types`) stays as is.
- Read side, partial: `lifecycle._run_row` (lifecycle.py:166) already SELECTs
  both columns, and `_emit_run_started_once` (lifecycle.py:327) already puts
  `{"unit": ..., "value": ...}` (or `None`) into the `run.started` payload at
  lifecycle.py:340-358. So the moment the columns are populated, `run.started`
  reports the ceiling with no further work.

**The write side (missing).** The only `INSERT INTO run` in production code is
`plimsoll/cli.py:149`, inside `_insert_run_row` (cli.py:128), which names ten
columns and neither ceiling column. Its callers/CLI surface:
`cmd_run` (cli.py:164) calls it at cli.py:206; the `run` subparser's arguments
are `plimsoll/cli.py:559-591` (`--prompt`, `--model`, `--executor`, `--preset`,
`--run-id`, `--detach`, `--max-parallel`), which is where `--ceiling-unit` and
`--ceiling-value` go per this run's recorded decision. Note the e2e drivers
write their own run rows (`e2e_closed.py:152`, `e2e_open.py:192`,
`e2e_closed_delegate.py:161`) and would leave the ceiling NULL — which is the
correct no-ceiling behaviour and needs no change, since the decision is "no
default, and supplying neither leaves the run without a ceiling".

**The refusal on unit mismatch.** `plimsoll/bounds.py:167` `is_metered(backend)`
is the authority, reading `SUBSCRIPTION_BACKENDS` (bounds.py:71 —
`claude-cli`, `codex`, `gemini-cli`; unknown ids stay metered by design).
`run_backend` (bounds.py:179) reads the column. The backend id at run creation
comes from `_BACKEND_ID` (cli.py:125): `loop → "api"` (metered),
`delegate → "claude-cli"` (subscription). So the check is available before the
INSERT without a database read at all, and the refusal is `usd` on a
subscription backend, or `hours`/`iterations` on a metered one. `CliError`
(cli.py:55) is the existing "exit non-zero with a message, not a traceback"
type. `tests/test_bounds.py:419-426` already pins `is_metered` both ways and is
the fixture to build on.

**The check-and-emit site (missing, and the real design question).**
`bounds.py`'s module docstring (bounds.py:15-21) states the rule the fix must
respect: **`bounds` is a pure reader** — it computes and raises, every write
stays with `loop`/`queue`. So the arithmetic ("which multiple are we on?")
belongs in `bounds.py` beside `item_ceiling` (bounds.py:238); the
`append_event` belongs in `lifecycle` or `loop`. The three counters are all
already available:

- `usd` — `SELECT SUM(a.cost_usd) FROM attempt a JOIN item i ...`, the shape
  already written at `progress.py:514-519` and `bounds.py:152-157`. Note the
  column is nullable and `progress` renders a NULL as `UNMETERED`
  (progress.py:521-522), so the run total must treat NULL as "not counted",
  not as zero — a usd ceiling on a run whose costs are all NULL should never
  alert rather than alerting at zero.
- `iterations` — `bounds.iterations_used(conn, run_id)` (bounds.py:103),
  exactly the counter `check_iteration_budget` (bounds.py:113) uses.
- `hours` — `tick() - run.started_at`. `lifecycle.run_loop` documents at
  lifecycle.py:464-472 why elapsed time must read `tick()` and never the frozen
  `now`: two wc2 runs recorded `started_at == ended_at` over 26 real minutes,
  and that comment explicitly names §5's wall-clock ceiling as the thing a zero
  there would silently disable. Any wall-clock ceiling that reads `now` is
  born broken.

The natural emit point is `lifecycle.run_loop`'s item boundary (the `while
True:` at lifecycle.py:490, beside `poll_control`/`_beat`), because the
ceiling is per-run and the boundary is where the run-level counters have all
just moved. `loop.run_item`'s `over_ceiling` (loop.py:1272) is the *item* cap
and is deliberately a different thing — it aborts (loop.py:1286
`abort_over_cap`, called at loop.py:1404, 1420, 1517) — so reusing that closure
would be reusing the wrong mechanism. Wall-clock is the one counter that also
moves *inside* a long item, which argues for a second check in the per-step
hook; that is a scope call for the fixing item.

**Dedupe ("never alert the same multiple twice").** The precedent is
`lifecycle._emit_run_started_once` (lifecycle.py:327): query the event table
for prior events of the type and decide from that. Here it is
`SELECT MAX(json_extract(data,'$.multiple')) FROM event WHERE run_id = ? AND
type = 'ceiling.alert'` or equivalent — and per this run's recorded decision, a
step that jumps two multiples emits one alert for the highest reached.
`progress._alarms` (progress.py:210) reads events the same way for
`run.exhausted` and `stall.detected` and is the third surface SPEC.md:707 asks
for ("alerts loudly in `progress`"): a `CEILING` line beside `EXHAUSTED` and
`STALLED`, subject to the same docstring rule that an alarm shown on healthy
runs is wallpaper within a day (progress.py:220-223). Note `_alarms` returns
early for an ended run (progress.py:224-227).

**Existing tests.** `tests/test_cli_run_row.py` exists *because* a run-row
INSERT bug survived 443 tests (its docstring, :1-13) — it is the file for the
new columns, with `_row` (:28) and `_insert` (:34) already parameterised.
`tests/test_bounds.py` holds the bounds unit tests, with the backend/unit block
at :371-451 (`_ceiling` helper at :376,
`test_cli_backends_are_subscription_and_everything_else_is_metered` at :419,
`test_ceiling_is_dollars_on_the_metered_api` at :429,
`test_ceiling_drops_dollars_on_a_subscription_backend` at :442) — the run
ceiling's arithmetic belongs beside these. `tests/test_lifecycle.py` covers
`run_loop` (`test_clean_run_verifies_goal` :362,
`test_budget_exhausted_leaves_run_open_stop_ends_it` :380) and is where "the
run does not stop when the ceiling alerts" is proved. `tests/test_progress.py`
takes the rendering test, and `tests/test_progress.py:621`
(`test_the_alarms_survive_the_compact_view`) decides whether the new line
survives compact mode. Nothing anywhere asserts the ceiling's absence.

**Negative controls, three of them, and they are cheap.** A run under the
ceiling emits no alert; a run with no ceiling set (unit and value both NULL,
which is every existing run and every e2e driver) emits no alert and does not
crash; the same multiple crossed twice emits one alert, not two. The unit
refusal gets its own pair: `--ceiling-unit usd` on a delegate/`claude-cli` run
is refused, and `--ceiling-unit hours` on the same run is accepted.

---

## Cross-cutting

- Fix sites barely overlap. D8 is `plimsoll/interpret.py` (+ a new writer
  module or an extension of `findings`-shaped code) and `plimsoll/cli.py`
  around `cmd_run`. D1 is `plimsoll/cli.py` (`_insert_run_row` + the `run`
  subparser), `plimsoll/bounds.py` and `plimsoll/lifecycle.py`/`progress.py`.
  D6 is `plimsoll/loop.py` and reuses `plimsoll/blocked.py` unchanged. The one
  genuine collision is **`cli.cmd_run`, touched by both D1 and D8** — D1 adds
  two arguments and two INSERT columns, D8 adds an insert after `interpret`.
  Different lines, same function: build them in either order but expect the
  second to rebase over the first.
- None of the three needs a schema migration. Both D1's columns and D8's table
  and event type have been in the DDL since v1/v2. That is the actual finding
  behind all three: the schema was designed, the writers were not built, and
  `SCHEMA.md` has been describing behaviour no code performs.
- None of the three has a test that must be weakened. D8 changes a function
  signature (or does not — see the decision above) and so touches test
  *helpers*; that is mechanical, not substitution. D6 and D1 are pure
  additions.
- Timestamp discipline holds throughout: `generated_at` is a parameter and is
  never clocked inside a writer (`render_stamp`, interpret.py:189, and its
  note about faux-backend byte stability). D6's new write site must obtain one
  the way `lifecycle._stamp_time` (lifecycle.py:221) does, and D1's wall-clock
  reading must come from the live `tick()`, never the frozen `now`.
