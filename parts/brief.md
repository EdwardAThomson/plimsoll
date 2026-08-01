# Brief: the ten open divergences

Item `i_32c560ea2946`. A merge of three locating notes into one working brief:
`parts/seams-a/notes.md` (D10, D7, D11), `parts/seams-b/notes.md` (D6, D8, D1)
and `parts/clauses/notes.md` (D2, D3, D5, D9). Nothing here is new research;
where this file and a part note disagree, the part note is the original and
wins. No code or spec line was changed by this item.

Line numbers were read off the tree when the part notes were written. They are
anchors, not guarantees: re-grep the named symbol or the quoted phrase before
editing.

`DIVERGENCES.md` is the authority for what to do and why. Its governing rule,
`DIVERGENCES.md:21-26`, applies to all four spec amendments:

> Nothing here is resolved by deleting a clause. A superseded clause stays in
> `SPEC.md` with an amendment note beside it recording what we do instead and
> why [...] A spec we silently rewrite is a spec whose history we cannot audit,
> and the reasoning is the part we will want back.

So every amendment leaves the superseded text in place, adds a note beside it
dated 2026-08-01, and cites `DIVERGENCES.md` as the source.

---

## D1: the run ceiling is never set and `ceiling.alert` is never emitted

**Verdict:** fix code. Ledger row `DIVERGENCES.md:42`, status open, debt ✓.

**Target files.** `plimsoll/cli.py` (`_insert_run_row` at :128, its `INSERT INTO
run` at :149, `cmd_run` at :164 calling it at :206, the `run` subparser
arguments at :559-591), `plimsoll/bounds.py` (arithmetic, beside `item_ceiling`
at :238), `plimsoll/lifecycle.py` (emit point) and `plimsoll/progress.py`
(`_alarms` at :210).

**Target clause.** `SPEC.md:699`, "The run ceiling alerts; it does not stop",
decided 2026-07-28. Its table at `SPEC.md:704-707` separates the item cap
(aborts that item immediately) from the run ceiling (`SPEC.md:707`: "alerts
loudly in `progress` and the event stream; **the run continues**").
`SPEC.md:714-726` is the unit table: API metered → USD, CLI subscription →
wall-clock hours and iterations, not dollars, because "a dollar ceiling that can
never trip is a control that silently does not exist". `SPEC.md:730-733`: the
alert repeats at each multiple, because "a single alert at hour two of a
sixty-hour run is indistinguishable from no alert". `SPEC.md:734-736` is the
stake. `LATER.md:176-179` records the same gap in the project's own words.

**Intended change.** Add `--ceiling-unit` and `--ceiling-value` to the `run`
subparser, both supplied explicitly by the operator with no default; write both
into the run row; refuse at startup when the unit contradicts the backend; check
the counter at the item boundary and emit `ceiling.alert` at each multiple
reached; surface it in `progress`; never stop the run.

**What already exists, so is not to be rebuilt.** Columns `ceiling_unit TEXT
CHECK (ceiling_unit IN ('usd','hours','iterations'))` and `ceiling_value REAL`
at `plimsoll/db.py:80-81` (`SCHEMA.md:37-38`), with the comment "alerts at each
multiple; never stops". Event type `ceiling.alert` at `plimsoll/db.py:218`,
payload `unit, value, multiple` (`SCHEMA.md:427`), registered and never emitted.
So **no migration and no registry change**: `tests/test_events.py:39`
(`test_registry_holds_27_types`) stays as is. Read side is already half built:
`lifecycle._run_row` (:166) SELECTs both columns and `_emit_run_started_once`
(:327) already puts `{"unit": ..., "value": ...}` or `None` into the
`run.started` payload at :340-358.

**The refusal.** `plimsoll/bounds.py:167` `is_metered(backend)` is the
authority, over `SUBSCRIPTION_BACKENDS` (bounds.py:71: `claude-cli`, `codex`,
`gemini-cli`; unknown ids stay metered by design). The backend id at run
creation is `_BACKEND_ID` (cli.py:125): `loop → "api"` metered, `delegate →
"claude-cli"` subscription, so the check needs no database read. Refuse `usd` on
a subscription backend and `hours`/`iterations` on a metered one, via `CliError`
(cli.py:55).

**Constraints carried from the notes.**

- `bounds` is a pure reader by its own module docstring (bounds.py:15-21): the
  arithmetic goes there, the `append_event` stays with `lifecycle`/`loop`.
- Counters: `usd` is the `SUM(a.cost_usd)` shape already at progress.py:514-519
  and bounds.py:152-157, and the column is nullable, so NULL must count as "not
  counted" and never as zero (a usd ceiling on an all-NULL run should never
  alert). `iterations` is `bounds.iterations_used` (:103). `hours` is
  `tick() - run.started_at`, and `lifecycle.run_loop`'s comment at :464-472 says
  why: two wc2 runs recorded `started_at == ended_at` over 26 real minutes, and
  a wall-clock ceiling reading the frozen `now` is born broken.
- Emit point is `lifecycle.run_loop`'s item boundary (`while True:` at :490,
  beside `poll_control`/`_beat`). `loop.run_item`'s `over_ceiling` (:1272) is
  the *item* cap and aborts (`abort_over_cap`, :1286); reusing it would be
  reusing the wrong mechanism. Wall-clock also moves inside a long item, which
  argues for a second check in the per-step hook: a scope call for the item.
- Dedupe follows `lifecycle._emit_run_started_once` (:327): query the event
  table for prior `ceiling.alert` and take the max `multiple`. A step that jumps
  two multiples emits one alert for the highest reached (this run's
  `ASSUMPTIONS.md` decides that; do not re-decide it).
- `progress._alarms` is the third surface `SPEC.md:707` asks for, subject to its
  own docstring rule (progress.py:220-223) that an alarm on healthy runs is
  wallpaper within a day, and it returns early for an ended run (:224-227).

**Not in scope here.** `SPEC.md:709-712`'s "a cap set below observed cost is a
configuration error and the harness says so at startup" is D3, a spec amendment,
not code. D1's only startup refusal is the unit mismatch.

**Tests.** `tests/test_cli_run_row.py` exists because a run-row INSERT bug
survived 443 tests (its docstring, :1-13); `_row` (:28) and `_insert` (:34) are
already parameterised. `tests/test_bounds.py:371-451` holds the backend/unit
block (`_ceiling` :376, `test_cli_backends_are_subscription_and_everything_else_is_metered`
:419, `test_ceiling_is_dollars_on_the_metered_api` :429,
`test_ceiling_drops_dollars_on_a_subscription_backend` :442).
`tests/test_lifecycle.py` (:362, :380) is where "the run does not stop" is
proved. `tests/test_progress.py:621` decides whether the new line survives
compact mode. Nothing anywhere asserts the ceiling's absence.

**Negative controls (four, all cheap).** A run under the ceiling emits no alert;
a run with no ceiling set (NULL/NULL, which is every existing run and every e2e
driver) emits no alert and does not crash; the same multiple crossed twice emits
one alert; and the refusal pair, `--ceiling-unit usd` refused on a
delegate/`claude-cli` run while `--ceiling-unit hours` on the same run is
accepted.

---

## D2: `max_step_cost` (4× running median step) is absent

**Verdict:** fix spec. Ledger row `DIVERGENCES.md:43`, status open.

**Target file.** `SPEC.md`.

**Target clause.** `SPEC.md:499-504`:

> Cost caps are relative, per §5: `max_step_cost` trips at 4× the running median
> step, `max_item_cost` at 3× the running median item. Neither arms until 5
> samples exist; before that a conservative absolute applies. A cap set below the
> observed median is a configuration error and the harness says so at startup
> rather than discovering it at step 4 of iteration 3, which is what cost fractal
> $16.83 for no output.

**Section-number discrepancy, resolved.** The checklist calls this "§5
`max_step_cost`"; the ledger calls it "§3's" and is the more literal reading:
the block at `SPEC.md:499` sits inside §3 (§3 runs `SPEC.md:322` to
`SPEC.md:589`; §5 opens at `SPEC.md:673`). It says "per §5" because §5 carries
the sibling statement at `SPEC.md:681-683`:

> **Caps default relative to observed cost**, not absolute. The harness knows
> the running median; a cap set below it is a configuration error and should say
> so at startup.

**So the amendment note is owed at both sites**, or at `SPEC.md:499` with a
cross-reference from `SPEC.md:681`. Amending only one leaves the other standing
as unqualified spec.

**Intended change.** Leave the clause in place. Add a note dated 2026-08-01
citing `DIVERGENCES.md`, recording the reasoning at `DIVERGENCES.md:108-113`:

> **[D2 and D3]** are one family, and the decision that overtook them has
> already been made: on a subscription backend the dollar figures are notional,
> so a cap expressed in dollars measures nothing. §5's own unit table argues
> against §5's own cap clauses. The amendment should rewrite the family in
> wall-clock and iterations and record that `max_step_cost` was dropped because
> the unit was wrong, not because the bound was unwanted.

The unit table it appeals to is `SPEC.md:719-722`, and it is where the
replacement units come from. The note must say explicitly that the bound was
wanted and the unit was wrong, not that the bound was abandoned.

**Prior record.** `LATER.md:6-11` carries the entry, confirmed as D2 by
`LATER.md:170-171`. That entry frames it as deferred work with a ready seam
("`loop.run_item` already checks spend after every `run_step`"); the amendment
supersedes the framing, because the ready seam was never the obstacle.

---

## D3: the startup cap-versus-median check is absent

**Verdict:** fix spec. Ledger row `DIVERGENCES.md:44`, status open.

**Target file.** `SPEC.md`.

**Target clause, stated three times, and a note is owed at each.**

1. `SPEC.md:501-504` (§3, the tail of the D2 block): "A cap set below the
   observed median is a configuration error and the harness says so at startup
   rather than discovering it at step 4 of iteration 3, which is what cost
   fractal $16.83 for no output."
2. `SPEC.md:682-683` (§5): "a cap set below it is a configuration error and
   should say so at startup."
3. `SPEC.md:711-712` (§5, inside the run-ceiling defaults): "a cap set below
   observed cost is a configuration error and the harness says so at startup."

**Intended change.** Same as D2 and from the same passage: leave the text,
add a 2026-08-01 note citing `DIVERGENCES.md`. The check is not wrong in shape;
it is a check on a quantity (a dollar cap against a dollar median) the
subscription runs do not have, so it moves to wall-clock and iterations with the
cap it validates.

**Sequencing.** Site 3 sits inside the §5 ceiling paragraph the D1 code fix is
separately implementing, so these two items touch adjacent text. Sequence them
or expect a conflict.

**Prior record.** `LATER.md:12-16`, confirmed by `LATER.md:170-171`. That entry
gives a scheduling reason for the gap ("There is no startup surface in 1a until
the run driver exists"), not the unit reason; the amendment supersedes it on the
unit.

---

## D5: `LATER.md` has no writer

**Verdict:** fix spec. Ledger row `DIVERGENCES.md:46`, status open.

**Target file.** `SPEC.md`.

**Target clause.** `SPEC.md:896`, the written-by column of §7's operator files
table:

> | `LATER.md` | what was in scope creep's way | loop, when work is not traceable to the spec |

The superseded part is the word "loop", the harness. The rest of the row stands.

**Explicitly not superseded.** The supporting paragraph at `SPEC.md:916-919`
keeps its full force; the tripwire is still the tripwire and only the hand on it
changes:

> `LATER.md` is the scope tripwire: anything the loop wants to build that is not
> traceable to a checklist item goes here instead of into the diff. Paired with
> §1's rule that the checklist is an input, this is what stops a build from
> quietly becoming a different build.

**Intended change.** Note dated 2026-08-01 beside `SPEC.md:896` citing
`DIVERGENCES.md:115-118`, preserving both of that passage's claims: the
empirical one (hand-maintained throughout, and it worked) and the principled one
(the entries are judgements about scope, which is the kind of thing the operator
should be writing). The second is why this is *fix spec* rather than deferred
work, so it must survive into the note.

**Interaction to avoid.** `LATER.md` is a *source* for D2 and D3 (their entries
pre-date the audit) and a *subject* here. The D5 amendment must not invalidate
the D2/D3 citations.

---

## D6: `BLOCKED.md` is not written on exit 2 or per-item attempt exhaustion

**Verdict:** fix code. Ledger row `DIVERGENCES.md:47`, status **partly fixed**
(`d53cbd4`).

**Target file.** `plimsoll/loop.py` (`run_item` at :1034). `plimsoll/blocked.py`
is reused unchanged.

**Target clause.** `SPEC.md:895`'s artifact table: `BLOCKED.md`, "what needs a
human, and why", written by the "harness, on exit 2 or attempt exhaustion".
`SPEC.md:542` gives exit 2 its meaning ("preconditions unmet, nothing
asserted"), and the §3 bounds table quoted at `plimsoll/bounds.py:9` ends the
retry ladder with "2 attempts, then BLOCKED.md". Neither named path writes it.

**Intended change.** Extend the existing writer to fire on the two named paths.

**What already exists.** `plimsoll/blocked.py` is complete: `blocked_items`
(:47), `waiting_on_blocked` (:59), `render_blocked_body` (:79, fenced reasons
via `findings.fence_for` so a heredoc in a reason cannot forge document
structure), `write_blocked` (:132, regenerate whole, stamped, refusing an
unstamped file; signature `(conn, run_id, *, root, generated_at)`). Its one
caller is `lifecycle._record_exhausted` (:177, write at :211, reached from the
queue-exhaustion exit at :534). That function is the pattern to copy, including
its two deliberate choices: `run.exhausted` is emitted **before** the file write
(:198-208), and `RefusingHumanOverwrite` is caught and swallowed (:217-218)
because "writing BLOCKED.md must never be what stops this being recorded".
`_stamp_time` (:221) is the private epoch → `%Y-%m-%dT%H:%M:%SZ` helper; a
second caller imports it, duplicates it, or it moves.

**Path 1, exit 2.** `plimsoll/loop.py:1431` `if exit_code == 2:` returns
`queue.record_precondition_unmet(...)` (:1434-1442). That recorder
(`queue.py:847`) delegates to `_park_sticky_from_verifying` (:798): ends the
attempt `abandoned`, sets `blocked(sticky)` with `block_reason =
f"preconditions unmet (exit 2): {command}"` (:864), emits `blocked.raised`
(:836-843). Everything the file would render is in the table by then.

**Path 2, per-item attempt exhaustion.** `queue.record_failure` (:720). Under
the limit the item returns to `ready` (:794); at `failures >= limit` (:758) it
sets `blocked(dependency)` with `block_reason = f"retry limit reached
({failures}/{limit}): {error}"` (:759), fires `verify.suspect` (:767-776), emits
`blocked.raised` (:785-792) and **returns the string `"blocked"`** (:793). That
return value is the cheapest trigger: the loop's four call sites are loop.py:1363
(the `record_empty` closure), :1444 (verify failed), :1472 (tick refused) and
:1531 (the DEVLOG doc-audit gate), and only the recorder knows which hit the
limit.

**Why the write cannot live in `queue.py`.** It is a pure state machine taking
`(conn, path, item_id)` and knows nothing about `root`, which `write_blocked`
requires. The seam is `loop.run_item`, which has `root`, `conn`, `path`,
`run_id` and `now` in scope and whose every terminal branch is a `return
queue.record_*(...)`. A small wrapper ("if the recorder said `blocked`,
re-render") also covers `record_halt` and `abort_over_cap` for free. D6 names
only the two paths; widening to every park is arguably right and is a scope call
the item should make **explicitly, not by accident**.

**Two sharp traps.**

1. `git clean -fd` eats it. `loop.reset_worktree` (:678) runs `git reset --hard`
   **and** `git clean -fd` (:691-692), and `run_item` calls it at :1160 whenever
   an item has a prior ended attempt. A `BLOCKED.md` written mid-run and left
   uncommitted is reverted (tracked) or deleted (untracked) by the next retried
   item's reset. `lifecycle._record_exhausted` never had this problem because it
   fires at the end of the run. The fix must survive that or say why it need
   not.
2. Concurrency. Parallel batches (`lifecycle._drive_batch`, :227) give each
   worker its own connection via `db.reconnect` and run them in threads. Two
   workers parking two items both re-render the same file. The render is
   whole-file and idempotent from the table, so the outcome is benign, but the
   write is not atomic and there is no lock on this path.

**Decision already taken.** This run's `ASSUMPTIONS.md` says re-render the whole
file, never append. Do not re-decide it.

**Tests.** `tests/test_exhausted.py` pins the working half and is the template
(:138 with the `"retry limit reached (2/2)"` assertion at :143, :156 the refusal
control, :147, :254). Its fixture builds blocked state directly at :107 rather
than driving the loop, so the new paths need loop- or queue-level coverage it
does not provide. Must not be disturbed: `tests/test_receipts.py:225-255` (the
exit-2 park and the exact `blocked.raised` payload with `"owed": "exit 2"`),
`tests/test_toolchain.py:377`, `tests/test_queue.py:130`, `:150`, `:438`,
`tests/test_lifecycle.py:408`, `tests/test_loop.py:300`. Several run the loop in
a tmp repo, so a new file in the worktree could move a commit's file count;
`tests/test_loop.py:380`'s two-file expectation is the one to re-read (it is
flagged for D7 as well).

**Negative control.** A run whose item passes writes no `BLOCKED.md`.
`tests/test_doc_audit.py:221` (`assert not (repo / "BLOCKED.md").exists()  #
nothing owed, nothing written`) is the existing precedent, and it is also the
test most likely to break if the trigger is placed too broadly, so it doubles as
the control and as the guard against over-widening.

---

## D7: `DEVLOG.md` is written unstamped and the harness's own reader refuses it

**Verdict:** fix code. Ledger row `DIVERGENCES.md:48`, status open.

**Target file.** `plimsoll/audit.py` (`append_devlog` at :106; constant `DEVLOG`
at :42).

**Target clause.** `SPEC.md:63-69`: "Provenance is stamped, not guessed. Every
file the harness generates carries a marker in frontmatter. Unstamped means
human-authored", with the table giving human-authored files "read only, never
edit, never overwrite". `SPEC.md:897`'s artifact table names `DEVLOG.md`'s
writer as "loop, per iteration", so the harness generates it and must stamp it.

**Intended change.** Route the writer through the stamped-write discipline.

**The hole.** `append_devlog(root, item_id, statement, summary, *, now)` builds
`## <date> — <item_id> — <statement>\n\n<body>\n\n` and appends with a bare
`path.open("a", encoding="utf-8")`. No stamp, no existing-file check, nothing in
`plimsoll/survey.py` consulted.

**The discipline to copy.** `findings.write_findings` (findings.py:320) refuses
if the file exists and `parse_stamp(...) is None` (raising
`RefusingHumanOverwrite`), else writes `render_stamp(run_id, generated_at,
regenerable=True) + "\n" + body`. `blocked.write_blocked` (:132) is byte-for-byte
the same shape; `interpret.py:428` and `plan.py:704, :960` do the same with
`regenerable=False`. Pieces: `render_stamp` (interpret.py:189), a `harness:`
block of `generated_by`/`run_id`/`generated_at`/`regenerable`, with
`generated_at` passed in and never clocked, which is what keeps faux-backend
replays byte stable; `parse_stamp` (survey.py:58), deliberately strict, where an
incomplete stamp is not a stamp (:99) and therefore reads as human;
`RefusingHumanOverwrite` (interpret.py:141).

**The misclassifying reader.** `survey()` (survey.py:114) via `_classify`
(:105), called from `cli.py:195` and the three e2e drivers (e2e_closed.py:158,
e2e_open.py:198, e2e_closed_delegate.py:168). An unstamped `DEVLOG.md` comes
back `provenance="human"`, which under `SPEC.md:68` makes it read-only to the
very loop that writes it every iteration.

**Callers and the gate.** `loop.py:1529` calls `audit.append_devlog`,
immediately followed by the `audit.devlog_mentions` gate at :1530, whose failure
is an ordinary recorded failure via `queue.record_failure` (:1531-1539, error
text `doc audit: item id missing from DEVLOG.md`). `devlog_mentions`
(audit.py:122) is a plain substring grep, missing-file-is-False. The comment at
loop.py:1523-1528 records why the append sits where it does: after the staged
footprint is captured, so the log never enters a scope diff.

**Two decisions the item owes, named here so they are not discovered mid-edit.**

1. *Append versus regenerate.* Every existing stamped writer regenerates whole
   from the database. `append_devlog` is append-only with no table behind it, so
   D7 cannot simply copy `write_findings`. The shape needed is stamp-on-first-write
   then append below the stamp: stamp when the file does not exist, refuse when
   it exists unstamped, append when it exists stamped. A stamp written once and
   never rewritten carries the `generated_at` of the first entry, defensible for
   an append-only log but a claim to make deliberately.
2. *The live file.* `DEVLOG.md` in this worktree is currently unstamped (first
   line `## 2026-08-01 — i_471ea6abee34 — Record the run baseline...`). A strict
   refusal implemented as `write_findings` has it would refuse this repo's own
   DEVLOG on the very next item, halting the run implementing the fix. Either
   migrate the file as part of the item or make the refusal fire only for files
   the harness did not just write. Migrating is the honest option, and it must
   be a deliberate recorded edit, not something `append_devlog` does on its own:
   silently prepending a stamp to a file the rule calls human-authored is
   exactly what the rule exists to prevent.

**Tests.** `tests/test_doc_audit.py` pins current behaviour:
`test_append_writes_a_dated_entry` (:114),
`test_append_accumulates_and_blank_summary_is_named` (:119),
`test_mentions_is_a_grep_and_missing_file_is_false` (:126),
`test_done_item_commits_its_devlog_entry` (:137, reads `HEAD:DEVLOG.md` at
:149), `test_gate_blocks_when_the_entry_is_missing` (:152, error string at
:167), `test_mechanical_mode_with_no_backend` (:287, assertions at :299 and
:308). Also `tests/test_loop.py:380` (two files in a commit: the item's own
write plus the DEVLOG entry) and `tests/test_receipts.py:174-178` (unlinks
`DEVLOG.md`). A stamp changes the file's first write, not its file count, but
re-read `test_loop.py:380` before assuming it is unaffected.

**Out of scope here.** `DEVLOG.md` also sits in `audit.OPERATOR_FILES`
(audit.py:49), the tuple the every-N doc audit reads. Nothing in that path
writes, so stamping does not disturb it.

---

## D8: the `assumption` table has no writer; `ASSUMPTIONS.md` renders from memory

**Verdict:** fix code. Ledger row `DIVERGENCES.md:49`, status open.

**Target files.** `plimsoll/interpret.py` (the renderer at :323, `interpret()`
at :372, the write at :438) and `plimsoll/cli.py` around `cmd_run`.

**Target clause.** `SCHEMA.md:384`, "`ASSUMPTIONS.md` and `FINDINGS.md`":
"Renderings of their tables, regenerated whole. Never hand-edited by the loop,
it inserts rows, the harness renders. One `###` block per row, fields in table
order." Only half that sentence is true today, and only for FINDINGS.md.
`SPEC.md:894` makes the writer "loop, at INTERPRET, once"; `SPEC.md:905` says it
"matters most when the operator supplied one prompt and left".

**Intended change.** Give the table a writer and render the file from the table
exactly as `findings.py` does for FINDINGS.md.

**What already exists.** `plimsoll/db.py:171` `CREATE TABLE assumption` (`id,
run_id, item_id, ambiguity, choice, rejected, reversal_cost CHECK IN
('cheap','moderate','expensive'), recorded_at`), index at :189, named in
`db.TABLES` (:572), mirrored at `SCHEMA.md:270`. **No `INSERT INTO assumption`
exists anywhere in the tree.** Event type `assumption.recorded` is already in
the §3 registry (db.py:216, `SCHEMA.md:423`, payload `ambiguity, choice,
reversal_cost`) and likewise never emitted. So **no migration and no registry
change**.

**The current renderer.** `interpret._render_assumptions_body(assumptions:
tuple[Assumption, ...])` (:323) builds `### {ambiguity}` plus
`- choice/rejected/reversal_cost` from the in-memory tuple assembled in
`interpret()` (:372): the model's own `assumptions` plus `gap_assumptions`
synthesised from uncommandable acceptance criteria (:411-420). The write is
`_write_stamped(assumptions_path, stamp, ...)` at :438, guarded by
`_refuse_if_human` at :433-435, path set at :430. `Assumption` (:146) is
described in its own docstring as "column-for-column the §1 `assumption` row",
so the mapping is already written down.

**The model to copy, from `plimsoll/findings.py`.**

| findings.py | what the assumption side needs |
| --- | --- |
| `finding_id` (:97), `f_<12 hex>` from `sha256(f"{run_id}:finding:{seq}")` | the same mechanical, deterministic id; never model-chosen |
| `record_finding` (:109): validate, `SELECT COUNT(*)` for `seq` (:185), `INSERT` under `with conn:` (:189), `append_event` (:212), re-render (:220) | one function that inserts, emits `assumption.recorded`, rewrites the file |
| `render_findings_body` (:257), `SELECT ... ORDER BY recorded_at, id`, one `###` block per row | `render_assumptions_body(conn, run_id)`, replacing the tuple version |
| `_field` (:238) plus `fence_for` (:224), multi-line values as indented fenced blocks | ambiguity/choice/rejected are free model text; the tuple renderer interpolates raw |
| `write_findings` (:320): `parse_stamp` refusal, `render_stamp(..., regenerable=True)`, whole-file write | `write_assumptions`, byte-for-byte the same shape |

Copying `_field` is not gold-plating. `findings.py`'s module docstring (:29-39)
records that the audit which found this divergence was itself damaged by exactly
this bug, free text escaping its field and forging `##` headings.

**The insert site.** This run's `ASSUMPTIONS.md` fixes it: rows are inserted at
INTERPRET when the spec is accepted, before the preamble commit. But
`interpret()` (:372) **takes no connection**; its callers do: `cli.cmd_run`
(:216, which already has `conn` open and already does a post-interpret `UPDATE
run SET mode/goal/disposition` at :227-231, committing the preamble at :250 via
`_commit_preamble` at :82) and the three e2e drivers (e2e_closed.py:161,
e2e_open.py:202, e2e_closed_delegate.py:171).

So the item chooses: (a) thread `conn` into `interpret()`, which `plan()`
already receives, and insert there, keeping one writer, at the cost of a
signature used by 4 production call sites and 2 test helpers
(`tests/test_interpret.py:59` `run_interpret`, 12 call sites in that file;
`tests/test_presets.py:466` `_interpret`, 3 call sites); or (b) insert in
`cmd_run` beside the existing `UPDATE run`, leaving the three e2e drivers to be
updated one by one and risking a fourth caller later that forgets. Neither
weakens a test; both are mechanical.

**Second, smaller decision.** On the `adopt` path `SPEC.md` is not written but
`ASSUMPTIONS.md` is (interpret.py:386, in the `interpret` docstring), so the
insert must not be conditioned on `spec_path`.

**Ordering constraint.** `tests/test_presets.py:483` pins the `auto_decide`
refusal, which fires **before** anything is written (interpret.py:421-426). The
insert must sit after that check or a refused interpretation leaves rows behind.

**Tests.** `tests/test_interpret.py` pins the current file:
`test_create_writes_all_six_sections_in_order` (:77), the gap-diversion
assertions at :125-130 (`"feels intuitive to use"` and `"acknowledged gap"` must
both survive in the rendered ASSUMPTIONS.md),
`test_stamp_round_trips_through_survey_parse_stamp` (:87),
`test_never_overwrites_an_unstamped_file` (:216),
`test_refused_assumptions_write_leaves_no_partial_spec` (:224),
`test_regenerates_a_stamped_prior_run_spec` (:233). `tests/test_cli_findings.py`
(20 tests) is the shape a CLI-level assumption test would take;
`tests/test_finding_containment.py` is the containment suite to mirror.
`tests/test_schema.py:56` and `tests/test_events.py:39` already pass and stay
untouched.

**Negative control.** A run with no ambiguities renders "No ambiguities required
a decision." (interpret.py:324-325) and inserts no rows: the existing
empty-section precedent, and the control proving the new query reads the table
rather than always printing blocks.

---

## D9: the `llm-backends` transport seam is unused

**Verdict:** fix spec. Ledger row `DIVERGENCES.md:50`, status open.

**Target file.** `SPEC.md`, §12 (opens at `SPEC.md:1057`).

**Target clause.** `SPEC.md:1059-1060`:

> **Decision: `~/Projects/llm-backends` is the transport layer. The harness does
> not touch provider handling.**

The seam it declares is `SPEC.md:1090-1104`, ending "Everything below it stays
`llm-backends`' problem." The `Turn` / `Response` / `Usage` shape in that block
was built and is right; the sentence beneath it about what lies below `Turn` is
what the implementation contradicts.

**Intended change.** Note dated 2026-08-01 beside the decision line, leaving it
in place, recording `DIVERGENCES.md:120-123`:

> **[D9]** describes `llm-backends` as the transport seam. The harness imports
> the provider SDK directly and keeps its own price table, and the reason is
> already recorded in `LATER.md`: the `claude_cli_interface` path drops the
> usage data this project exists to record. That is a defensible choice badly
> described.

**Correction the amending item must make.** That passage's citation is wrong.
The reason is **not** recorded in `LATER.md`; the only mention of the seam there
is `LATER.md:194`, a one-clause item in a list summarising this same audit ("the
declared transport seam is unused"), carrying no reasoning. The reason is
recorded at `SPEC.md:1357-1360`, in §16:

> **Usage must be parsed, not inherited.** `claude -p --output-format json`
> reports usage and `total_cost_usd`, fractal read cost from this exact surface.
> `llm-backends`' wrapper throws it away, so `DelegateExecutor` parses the JSON
> itself rather than routing through `claude_cli_interface`.

So the note cites `SPEC.md:1357` (§16) alongside `DIVERGENCES.md`. This also
makes the amendment narrower than it first looks: §16 already says the right
thing and §12 is the section that never caught up. "A defensible choice badly
described" is precisely accurate.

---

## D10: `attempt.transport_retries` is written and never read back

**Verdict:** fix code. Ledger row `DIVERGENCES.md:51`, status open.

**Target file.** `plimsoll/progress.py`.

**Target clause.** `SPEC.md:663`, on transport failures not consuming item
attempts: "Count transport retries separately, and surface them separately in
`progress`", because a run slow from rate limiting and a run that is stuck look
identical otherwise. `SCHEMA.md:216` repeats it against the column: "surface
them apart". The read side is specified as explicitly as the write side.

**Intended change.** Surface the count in `progress`, in both render modes.

**Write side, which works and is not to be touched.** Column
`transport_retries INTEGER NOT NULL DEFAULT 0` on `attempt` (`SCHEMA.md:193`).
`queue.end_attempt` (:545) is the only writer (`UPDATE ... transport_retries = ?`
at :586, bound at :595). Every state-transition writer accepts
`transport_retries: int = 0` and passes it through: `release` (:451/461/499),
`record_success` (:637/647/665), `record_failure` (:720/729/746),
`record_precondition_unmet` (:847/855/874), `record_auth_blocked`
(:878/886/904), `record_halt` (:908/916/934), `abandon` (:938).
`start_attempt` (:504) deliberately does **not** take it: the count is known
only when the attempt closes. The count accumulates in `plimsoll/loop.py`
(`transport = 0` at :1194, `+= result.transport_retries` at :1214, replayed into
the event stream at :1240, handed to each queue writer at :1312, :1330, :1351,
:1370, :1387, :1441, :1451, :1466, :1479, :1538, :1551); the per-step counter is
in `run_step` (:570, closed over at :574, incremented :582, returned :591), the
field declared at :382 with the comment "backoffs survived, never item attempts
(§4)" and documented at :364.

**Read side, missing.** `progress.py` never mentions the column. Both renderers
select cost and nothing else from `attempt`: `_render_closed` (:477), attempt
query at :513-518, rendered as the `iteration costs:` series at :524, with a
second shipped-item-cost query at :526-532; `_render_open` (:554), `COST` block
at :670-690, same two-query shape (:671-677, :680-688). `_alarms` (:210) is the
third candidate and the closest precedent, since it exists because a stall and
an exhausted queue "were previously legible only by inference" and rate-limit
drag is the same kind of fact; it reads the event stream rather than `attempt`,
so a line there needs a new query.

**Decision the item owes.** Which surface, and on what condition: a per-attempt
column in the `iteration costs:` series, a run total in `COST`, or an `_alarms`
line above a threshold. "Surface them separately" argues against folding the
number into the cost line, and `_alarms`' own docstring argues against a line
that shows on healthy runs. **Both renderers need it**: closed and open are
separate code paths.

**Tests.** `grep -rn transport_retries tests/` is empty, so there is no test to
weaken and the item needs a new one plus its negative control. Renderer tests to
extend are in `tests/test_progress.py`: closed-mode at :173-217
(`test_done_total_current_next`, `test_cost_series_and_cost_per_shipped_item`),
open-mode at :220-266 (`test_goal_verbatim_and_findings`,
`test_distance_unknown_and_windows`). The compact/full pair at :583-625 matters:
the new line must decide whether it survives the compact view, and
`test_the_alarms_survive_the_compact_view` (:621) is the precedent that some
lines must.

---

## D11: `read_file` returns the `.env` the sandbox masks for shell commands

**Verdict:** fix code. Ledger row `DIVERGENCES.md:52`, status open, debt ✓.

**Target file.** `plimsoll/loop.py` (`_dispatch_tool` at :340).

**Target clause.** `SPEC.md:945`: "Secrets are structurally unreachable.
`[NanoClaw]` shadow-mounts `.env` to `/dev/null` inside the container ... That
is the right instinct: not 'the agent won't read it' but 'the agent cannot'."
The masking already exists for one door. This is the other door.

**Intended change.** Make `read_file` refuse `.env`, unconditionally and
in-process, with a negative control proving it still reads ordinary files.

**The hole.** `_dispatch_tool(root, allowed, call)`: membership check against
`allowed` (:341-342), `path = _resolve(root, str(call.arguments["path"]))`
(:344), `if call.name == "read_file"` (:345) then `return
path.read_text(encoding="utf-8")` (:347) inside a `try` that turns `OSError`
into an `error: ...` string. `_resolve` (:332) is the only guard and checks
exactly one thing, that the resolved path does not escape the worktree root
(`PathEscapesRoot`). `<root>/.env` is inside the root, resolves cleanly, and is
read in the harness process. Nothing in `plimsoll/safety.py` is consulted. The
tool is declared as `READ_FILE_TOOL` (:302) and handed to PREPARE and EXECUTE by
`STEP_TOOLS` (:325-330); COMMIT gets no tools.

**The masking that exists for the other door.** `safety.sandboxed_argv(command,
root)` (safety.py:104) builds an `unshare --user --map-root-user --mount`
wrapper whose setup line bind-mounts `/dev/null` over `<root>/.env` when
present, with a fail-closed `&&` chain so the command does not run if the mask
cannot be applied. Called from `loop.py:834`.

**The trap.** `safety.sandbox_available()` (:86) probes the kernel once per
process, and when false the shell path degrades to a plain unsandboxed shell
(`tests/test_safety.py:121`
`test_degrades_to_plain_shell_without_userns`). The shell masking is
best-effort by design, so the `read_file` refusal must be unconditional and
never gated on `sandbox_available()`, or the fix inherits the degradation and
the hole reopens on any kernel without user namespaces.

**Shape, second point.** `test_env_file_unreadable_inside_sandbox`
(tests/test_safety.py:92) asserts the sandboxed `cat .env` **succeeds** with
exit 0 and simply does not contain the sentinel, with a comment that a
refusal-by-error would be weaker and bypassable. The tool path cannot copy that
trick without a mount, so it must refuse. The fix should state that the two
doors close differently and why.

**Decision the item owes.** Refuse-and-raise (like `PathEscapesRoot`) or
refuse-and-return-an-error-string (like the `OSError` branch at :346-348). The
escape guard raises because a path escape is a bug in the request; a `.env` read
is an agent doing something plausible that it must not be allowed to do, so
feeding a refusal back into the session is arguably the better teacher. Either
way the choice is visible to `tests/test_bounds.py:247`'s precedent.

**Tests to model on and extend.** `tests/test_safety.py:92` and its paired
negative control at :100 `test_negative_control_plain_shell_leaks`, which proves
the leak test can fail by monkeypatching `sandbox_available` to False: that pair
is the template. The module-level `needs_sandbox` skipif is at :85; a
`read_file` test needs no such marker, a point in favour of the in-process
refusal. Tool-dispatch tests live in `tests/test_bounds.py`:
`test_path_escape_is_a_hard_raise_not_a_requery` (:247) is the closest existing
behaviour, plus :172, :196, :210, :233 for the cap/requery paths that drive
`read_file` calls. `tests/test_turn.py` (:16, :37, :46, :61, :77, :112) and
`tests/test_faux_backend.py` (:11, :27, :34) use `read_file` as the stock
fixture tool over ordinary files (`pyproject.toml`, `a.txt`, `README.md`), so
they double as the ready-made negative control the goal asks for. A refusal that
raises rather than returning a string could disturb them.

---

## Not in scope

Confirmed against the ledger at `DIVERGENCES.md:40-56`. Five divergences exist
that this goal does not touch, and none of them is in scope:

| # | Why it is out of scope |
| --- | --- |
| D4 | §3/§5's stall signal never reached `progress`. Status **fixed** in `d53cbd4`, decision recorded as done. Nothing is owed. |
| D12 | §6's memory store does not exist, three of four mechanisms absent. Open, verdict *fix code*, debt ✓, but `DIVERGENCES.md:99-104` calls it "a phase of work, not a patch" and notes §6 is the part of the spec most likely to be wrong in detail once something real exists. Not one of the ten. |
| D13 | §10 says an unfailed verification is not evidence; controls are optional. Verdict is **decide**, and no decision has been taken. `DIVERGENCES.md:127-134` records three live positions (mandatory, optional, mandatory-on-`build`-only). Resolving it would be a change of position, not a fix. |
| D14 | §16 says the delegate starts each step fresh; it passes `--resume`. Verdict is **decide**, undecided. `DIVERGENCES.md:136-141` notes it also bounds what `COMPARISON.md` may claim. |
| D15 | §11 forbids a god-file; `loop.py` was 1,412 lines, now 1,594. Status **worse**, verdict *fix code*, deferred: `DIVERGENCES.md:84-86` calls it real but not urgent. |

One interaction to record rather than act on: the D11 fix adds lines to
`plimsoll/loop.py`, which is D15's subject. That is the right call for a small
security fix and the wrong precedent to generalise from. Noted so the D15 item,
whenever it runs, is not surprised.

---

## Cross-cutting

**Collisions and sequencing.**

- `cli.cmd_run` is touched by both D1 (two new subparser arguments, two new
  INSERT columns) and D8 (an insert after `interpret`). Different lines, same
  function: build in either order, but expect the second to rebase over the
  first.
- `SPEC.md:711-712` is D3's third amendment site and sits inside the §5
  ceiling paragraph D1 implements. Sequence them or expect a conflict.
- D2 and D3 overlap at `SPEC.md:499-504` and again at `SPEC.md:681-683`. They
  share one reasoning passage and one decision, so two notes saying the same
  thing twice is worse than one note cross-referenced from the other site.
  Either way they must not disagree.
- D5 (`SPEC.md:896`, `:916`) and D9 (`SPEC.md:1057-1104`) are disjoint from
  everything else.
- Code fix sites otherwise barely overlap: `progress.py` (D10), `audit.py`
  (D7), `loop.py` (D11 and D6), `interpret.py` plus `cli.py` (D8),
  `cli.py`/`bounds.py`/`lifecycle.py`/`progress.py` (D1).

**No schema migrations anywhere.** D1's two columns, D8's table and D8's event
type have all been in the DDL since v1/v2, and `ceiling.alert` and
`assumption.recorded` are both already in the §3 registry. That is the finding
behind three of the six code fixes: the schema was designed, the writers were
not built, and `SCHEMA.md` has been describing behaviour no code performs.
`tests/test_events.py:39` (`test_registry_holds_27_types`) and
`tests/test_schema.py:56` stay untouched.

**No existing test is weakened.** D10 has no test today. D7, D11, D6 and D1 have
tests pinning current behaviour but none asserting the absence of the fix, so
extending them is addition. D8 may change a function signature and so touch test
*helpers*, which is mechanical, not substitution. The one expectation to re-read
before editing is `tests/test_loop.py:380`, whose two-file commit count is
coupled to how `DEVLOG.md` is written and could move if a new file appears in
the worktree: it is flagged by both D6 and D7.

**Timestamp discipline holds throughout.** `generated_at` is a parameter and is
never clocked inside a writer (`render_stamp`, interpret.py:189, and its note
about faux-backend byte stability). D6's new write site obtains one the way
`lifecycle._stamp_time` (:221) does, and D1's wall-clock reading comes from the
live `tick()`, never the frozen `now`.

**Every amendment note is dated 2026-08-01 and cites `DIVERGENCES.md`.** Nothing
is deleted, per `DIVERGENCES.md:21-26`.
