# Schemas

The three contracts `PLAN.md` Phase 1a says to write before any other code:
the **data model**, **INTERPRET's output**, and the **event stream**. Everything
in Phase 1a reads or writes one of them.

Written by hand on 2026-07-29 rather than derived by a run, because a wrong
event schema propagates silently through every later item and event schemas are
the hardest thing to change once anything reads them.

---

## 1. Data model

SQLite, at `.plimsoll/state.db` in the run's worktree. Chosen because fractal
survived restarts by keeping state out of the process and `[Hermes]` does the
same; the durable queue is also what makes `resume` nearly free (§7).

> **Amendment, 2026-08-04.** `state.db` is scoped to the target repository,
> not to one run. A second `plimsoll run` invoked against the same directory
> opens the same database rather than starting a fresh one, so any row not
> filtered to `run_id` at read time — `probe` and `global`/`project`-scoped
> `memo` rows (§1 below), among others — is already visible to, and mutable
> by, every subsequent run against that directory. This was previously stated
> only as an aside inside §3's `memory.contradicted` amendment; it is a
> property of `state.db` itself and belongs here, where a reader checking
> "does this persist across invocations" would look first.

### The one rule the schema exists to enforce

**`item.state` is written only by the harness.** No model output sets it, and
no file in the worktree is authoritative for it. This is P1 made structural:
the loop reports what it did, the harness decides what that earns.

```sql
CREATE TABLE run (
  id            TEXT PRIMARY KEY,        -- r_<12 hex>
  prompt        TEXT NOT NULL,           -- verbatim, never edited
  mode          TEXT NOT NULL CHECK (mode IN ('closed','open')),
  goal          TEXT NOT NULL,           -- frozen at INTERPRET; immutable
  disposition   TEXT NOT NULL CHECK (disposition IN ('create','adopt','extend')),
  preset        TEXT NOT NULL DEFAULT 'full',
  backend       TEXT NOT NULL,           -- llm-backends id
  model         TEXT NOT NULL,
  executor      TEXT NOT NULL DEFAULT 'loop'
                CHECK (executor IN ('loop','delegate')),
  ceiling_unit  TEXT CHECK (ceiling_unit IN ('usd','hours','iterations')),
  ceiling_value REAL,                    -- alerts at each multiple; never stops
  started_at    INTEGER NOT NULL,
  ended_at      INTEGER,
  end_reason    TEXT CHECK (end_reason IN ('goal_verified','operator_stopped'))
);
```

`end_reason` has exactly two legal values (§1, decided 2026-07-28). A run that
ends any other way is a harness bug, and the CHECK constraint is there so it
surfaces as one rather than as a plausible-looking row.

> **Amendment, 2026-08-03 (`goal_unverified`, schema v21).** The paragraph
> above stands, with one more value in the list: `end_reason` is now
> `goal_verified`, `goal_unverified` or `operator_stopped`, generated from
> `db.END_REASONS` so the tuple and the CHECK cannot drift. It is still a
> closed list and a run that ends any other way is still a harness bug.
>
> The third value is not a third kind of ending. A run that reaches the end of
> its queue is over either way; this is the verdict on the goal, which is what
> the column has always held. It exists because the run used to assert one it
> had not earned: `goal_verified` was written by arriving at an empty queue,
> so an open run that ended because its frontier stopped growing recorded a
> verified goal while nothing had executed a single acceptance criterion. The
> honest reason rode in the `run.ended` payload, one field further from every
> reader of the row. ROADMAP.md item 3.
>
> What earns it now: `interpret.run_acceptance` executes the run's acceptance
> criteria at the point the run would otherwise end, and `lifecycle.goal_verdict`
> reads the result. Every criterion executed and exited 0 is `goal_verified`.
> Any criterion that failed, or that could not be executed at all, is
> `goal_unverified`: one value, because the row answers one question, and
> which of the two happened is on the payload and in `acceptance.ran`.
>
> A run with no criteria recorded (every run frozen before v21, and any queue
> built without INTERPRET) keeps the old ending on a **closed** run, which §1's
> own table justifies: a closed run is done "when every item ticks". An **open**
> run in that state ends `goal_unverified`, because §1 says an open run is done
> "when the goal verifies, or you stop it", and running out of frontier is
> neither.
>
> The migration rebuilds the `run` table, since SQLite cannot alter a CHECK. It
> is the first rebuild here of a table a freeze trigger *reads*:
> `trg_item_frozen_no_insert_closed` fires on `item` and consults `run.mode`,
> so the rebuild runs under `PRAGMA legacy_alter_table = ON` (the rename must
> not rewrite trigger bodies) and `PRAGMA foreign_keys = OFF` (five tables
> carry a key into `run`, so the DROP is otherwise an implicit delete of every
> parent row). Both are restored at the end of the same script.

`executor` says which side owned the tool loop: `loop` is the harness's own step
machine, `delegate` hands the interior to `claude -p` (§16). **A run's numbers
are not comparable across executors** — step counts, transport retries and
per-step model tiering all mean different things on the two paths — so the
column exists to stop two runs being averaged together. The default is truthful:
every run written before this column existed went through the harness-owned
loop. Added by migration, so on disk it lands last; it reads here beside
`backend` and `model` because that is where it belongs logically.

> **Amendment, 2026-08-03 (`run.verify_shell`).** The `run` block above stands
> as written and gains one nullable column, `verify_shell TEXT` (schema v20).
> Nothing else about the table changes; no trigger anywhere fires on `run`, and
> an `ADD COLUMN` is the migration shape `db.open_db` records as survivable
> under a live loop.
>
> ```sql
> ALTER TABLE run ADD COLUMN verify_shell TEXT;  -- absolute path; NULL = /bin/sh
> ```
>
> Source: run `r_d8fd827fa511`. PLAN wrote its differential checks with bash
> process substitution, `diff <($PY -m filters.wc < f) <(/usr/bin/wc < f)`,
> which is the natural way to express the check the task asked for. 7 of that
> run's 20 frozen `verify_cmd` rows used `<(` or `>(`, 14 of 40 command strings
> once negative controls are counted, across seven items. `/bin/sh` on that box
> is dash. Both arms of `verify._run_shell` reached `/bin/sh` (the sandbox arm
> ended `exec sh -c`, the degraded arm was `subprocess.run(shell=True)`), so
> every receipt carried `sh: 1: Syntax error: "(" unexpected`. Three items
> parked. Their modules were correct, matched the real `wc`, `cut` and `uniq`
> under bash, and their 33 tests passed: three good model sessions were
> discarded over a shell dialect, and PLAN had never been told which shell it
> was writing for.
>
> The column exists because the fix is **one binary named in several places and
> probed in exactly one**. `cli.cmd_run` resolves it once at run start (`bash`
> where the machine has one, `/bin/sh` otherwise, always an absolute path),
> writes it here, and prints it in the preamble. `plan` reads it back to state
> it to PLAN in the prompt and to parse every verify command and every negative
> control with `<shell> -n` at freeze. `verify.run_verify` reads the same row
> back to execute them, and `amend` reads it to judge a replacement verify.
> Check with one shell and execute with another and the defect is rebuilt with
> extra steps, so the answer is recorded and read back rather than re-probed
> independently in two places.
>
> **NULL is a run written before this column existed**, and
> `verify.shell_for_run` reads it back as `/bin/sh`. That is not a default but a
> fact: `shell=True` and `exec sh -c` are `/bin/sh` and nothing else, so
> `/bin/sh` is what every such run did execute under. Re-probing instead would
> hand a frozen checklist a binary it was never checked against.
>
> **On resume the recorded value is used, never re-resolved** (§7). Two cases
> follow. A checklist frozen under `/bin/sh` and resumed where bash exists keeps
> running under `/bin/sh`: its commands were parsed by dash and dash still runs
> them, and silently upgrading would move execution off the binary the freeze
> check validated, which is this defect pointed the other way. A checklist
> frozen where bash existed and resumed where it does not is **refused** by
> `cli._require_recorded_shell`, before any item claims a worker, naming the
> missing binary. Falling back to `/bin/sh` there would run bash-validated
> commands through dash, which is `r_d8fd827fa511` exactly; re-planning is not
> available because the checklist is frozen; so the honest third option is to
> stop and say which package to install.

> **Amendment, 2026-08-04 (`run.on_foreign_commit`).** The `run` block above
> stands as written and gains one column, `on_foreign_commit` (schema v25).
> `ADD COLUMN` with a non-null default, the same shape as `executor` at v7 and
> for the same reason: no trigger fires on `run`, and `db.open_db` records this
> as the migration shape that is survivable under a live loop.
>
> ```sql
> ALTER TABLE run ADD COLUMN on_foreign_commit TEXT NOT NULL DEFAULT 'record'
>   CHECK (on_foreign_commit IN ('record', 'refuse'));
> ```
>
> **What it is for.** `loop._foreign_commit` reads the run root's `HEAD` at the
> first instruction of an item's landing and compares it immediately before the
> mechanical commit. Nothing else in the run may touch that tree for the whole
> of that span, serially by construction and in a batch because
> `isolation.LandingOrder` is holding it, so a `HEAD` that moved inside it moved
> by something that is neither the harness nor a sibling. `ROADMAP.md` #2 and
> `LATER.md`'s "The delegate commits, and nothing can stop it" are the source:
> the delegate committed unprompted on all six items of `r_bf597934b31e`, under
> `--permission-mode bypassPermissions`, where no lock the harness holds reaches
> it. This column is what the run does about it.
>
> **Two values, and they are not a severity dial.** `refuse` fails the item on
> the §3 breaker and rewinds the branch. `record` lets the tick stand and
> corrects the *record* instead, which is the half that makes it defensible: see
> §3's amendment of the same date for what `commit.made` then carries. Named for
> what happens rather than for a temperament, because `strict`/`lenient` invites
> reading the loose end as "ignore it", which neither value does. Both detect,
> both record.
>
> **The default is `record`, deliberately, and it is provisional.** There is
> exactly one measurement of how often this happens: six items out of six, on a
> run that predates the work worktree (`PARALLEL-BUILD.md` stage 1), predates
> the step prompt asking the delegate not to
> (`payload.StepPayload._commit_block`), and ran on a path where the COMMIT step
> held every tool the delegate has. Nothing about that number describes the code
> that runs now. Defaulting to `refuse` on it would set the harness to park
> every item of every run at a rate nobody has measured under the present
> mechanism, and the first operator to meet it would meet it as a run that built
> nothing. `record` still emits the event, so one live run turns the rate into a
> measurement and the default becomes a decision with evidence under it.
> Flipping it is one word in `bounds.DEFAULT_FOREIGN_COMMIT_POLICY` and a note
> here.
>
> **What the column deliberately cannot admit is an ancestry break.** If the
> `HEAD` the landing started from is no longer reachable, something amended,
> reset or moved the branch, and what that can destroy is not this item's work
> but an earlier item's: a commit some already-granted receipt attests to. That
> halts the item on every value of this column, through
> `attempt.ItemAttempt.record_history_halt`, and no setting reaches it. A run
> may decide how to attribute an extra commit; it may not decide to tolerate its
> own history being unmade. `repo.head_still_reaches` asks git
> (`merge-base --is-ancestor`) rather than inferring reachability from
> `repo.commits_after` returning nothing, which it does both for a `HEAD` that
> moved backwards and for one that did not move at all.
>
> **NULL is impossible and a missing column reads as `record`.** The default is
> truthful rather than convenient: every pre-v25 run had no detection, so
> `record` is the value that leaves such a run's commits exactly where they
> were. `bounds.foreign_commit_policy` answers a database without the column,
> and a run id that is not there at all, with the same value rather than a
> crash, because the second is every unit test that drives an item without
> inserting a run row.
>
> **On resume the recorded value is used, and it is not carried to the child**
> (§7). It joins `executor`, `model` and `verify_shell` as a setting a resumed
> run may not re-specify, for the reason `cli.cmd_resume` already gives about
> those three: a run that changes regime halfway produces receipts nobody can
> later attribute to one. It differs from `--max-parallel`, which *is* handed to
> the child, in exactly the way that flag is a cautionary tale: `--max-parallel`
> rides on argv because the run row does not record it, and a resume therefore
> dropped it silently (`tests/test_resume_parallel.py`). This is recorded, the
> detached child opens the same database, and inheritance is achieved by there
> being one copy rather than by a hand-off that can be forgotten. `cmd_resume`
> prints it so an operator is told which regime they are resuming under.

> **Amendment, 2026-08-05 (`run.model_tiers`).** The `run` block above stands
> as written and gains one further column, `model_tiers` (schema v26). Same
> `ADD COLUMN` shape as `verify_shell` at v20, nullable rather than defaulted:
>
> ```sql
> ALTER TABLE run ADD COLUMN model_tiers TEXT;
> ```
>
> **What it is for.** `run.model` is one model for the whole run, and the calls
> a run makes are not all the same kind of call. `plimsoll/tiering.py` lets the
> operator point one step of every item at a cheaper model
> (`--step-model COMMIT=claude-haiku-4-5`, repeatable); this column holds that
> policy as a JSON object of `{step: model}` and is the fifth member of the
> family `executor`, `model`, `verify_shell` and `on_foreign_commit` belong to,
> for the reason `cli.cmd_resume` gives about all four: a setting a run does
> not record is a setting nobody can identify afterwards, so two runs stop
> being comparable and a resumed run silently changes regime.
>
> **NULL means no tiering, and `'{}'` is not the same value.** A run whose
> operator set no tier has no policy; a reader must be able to tell that from
> one who set a policy that happened to be empty. This is §5's "no ceiling is
> not a ceiling of infinity" applied to a different column, and
> `tiering.ModelPlan.to_json` returns `None` rather than `'{}'` for that reason.
> Every run before v26 has NULL, which is truthful: none of them could tier.
>
> **What the column may not contain.** Only `PREPARE` and `COMMIT`.
> `tiering.refuse_untierable` rejects `INTERPRET`, `PLAN`, growth and `EXECUTE`
> by name, with the reason, before the run root exists, with the same "nothing
> created, retype one flag" placement `_ceiling_from_args` has. The first three
> author the spec, the checklist, every verify and every negative control, and
> `EXECUTE` writes what gets committed: a cheaper model deciding what counts as
> proof does not buy a cheaper answer, it buys a cheaper lie, and the receipt
> still reads as a receipt. `ModelPlan.from_json` filters on the same tuple when
> reading the column back, so a row edited by hand cannot tier a call the CLI
> refuses to.
>
> **The policy is intent; `step.model` (§3) is observation.** This column says
> what was asked for. What each step actually ran on is an event, for the same
> reason `attempt.model_served` exists beside `attempt.model`.
>
> **On resume it is read, not re-specified,** exactly as `on_foreign_commit` is,
> and it is not handed to the detached child on argv: `detached.main` reads it
> off this row. One copy, inherited by there being nothing else to inherit.

> **Amendment, 2026-08-09 (`run.max_parallel`).** The `run` block above stands
> as written and gains one further column, `max_parallel` (schema v29). Same
> nullable `ADD COLUMN` shape as `verify_shell` at v20:
>
> ```sql
> ALTER TABLE run ADD COLUMN max_parallel INTEGER;  -- NULL = pre-v29 row; resume reads 1
> ```
>
> **What it is for.** The operator's ceiling on how many independent items may
> be in flight at once, the sixth member of the family `executor`, `model`,
> `verify_shell`, `on_foreign_commit` and `model_tiers` belong to, and until
> now the family's cautionary tale: the v25 amendment above describes
> `--max-parallel` as riding "on argv because the run row does not record it",
> so a resume without the flag silently dropped a parallel run back to serial
> (`tests/test_resume_parallel.py`). As of v29 that sentence is history rather
> than description: `cli.cmd_run` records the flag here at run start, and
> `cli.cmd_resume` reads it back as the default, so a run started with
> `--max-parallel 4`, paused and resumed, comes back with 4.
>
> **Alone in the family it may be overridden on resume.** The other five are
> withheld from `resume` because re-specifying them changes what the run's
> numbers mean. This one is an operator budget over concurrent sessions being
> billed at once, not part of the numbers' meaning: resuming with fewer
> workers on a busier machine is legitimate, so `resume` keeps the flag and an
> explicit value wins over the row. Argv is still how the value reaches the
> detached child, on `run` and `resume` alike; the row is where the original
> survives a pause.
>
> **NULL is a run written before this column existed**, and `cmd_resume` reads
> it back as 1: serial is not a guess at what such a run wanted but a record of
> what every pre-v29 resume already did. New rows always record a value, since
> `run`'s flag defaults to 1.

> **Amendment, 2026-12-07 (`run.max_repairs`, schema v32).** The `run` block
> above stands as written and gains one further column. The same nullable
> `ADD COLUMN` shape as `max_parallel`, with a CHECK that it is not negative:
>
> ```sql
> ALTER TABLE run ADD COLUMN max_repairs INTEGER   -- NULL = pre-v32 row; read as 0
>   CHECK (max_repairs IS NULL OR max_repairs >= 0);
> ```
>
> **What it is for.** How many repair steps one attempt of an item may take
> after its verify fails, before the failure is recorded and the tree reset
> (SPEC.md §3's amendment of the same date; `plimsoll/repair.py`). The seventh
> member of the family, recorded for the family's reason: a run that does not
> say whether its failed verifies were reset or repaired cannot be compared
> with one that does. `plimsoll run --max-repairs N` writes it, and writes it
> at the default too (`bounds.DEFAULT_MAX_REPAIRS`, 1), so a value is always
> on a new row. `bounds.repair_limit` is the one reader the loop uses.
>
> **NULL is a run written before this column existed, and is read as 0**
> (`bounds.LEGACY_MAX_REPAIRS`), on `on_foreign_commit`'s precedent rather
> than `max_parallel`'s: such a run had no repair step, and resuming it must
> not change what a failed verify does to its items halfway through. So the
> default for a new run and the reading of an old one are different numbers,
> deliberately.
>
> **It may be changed on resume, and the change is written here.**
> `plimsoll resume --max-repairs N` updates the row before the child starts.
> It is not passed on argv: the loop reads the row for every item, so the row
> has to be the only copy. This is the second setting `resume` will move, and
> it is offered because the alternative is that the run most likely to want
> the step (the long one already under way when the column arrived) can never
> have it. Every repair is its own record in the event stream (§3, the
> `repair` key), so a run whose bound moved halfway can still be read attempt
> by attempt.
>
> No table, no event type and no rebuild came with it. The one new state edge
> (`verifying` to `running`) is admitted in `queue._ALLOWED`; the `item.state`
> CHECK below lists states, not transitions, and is unchanged.

```sql
CREATE TABLE item (
  id             TEXT PRIMARY KEY,       -- i_<12 hex>
  run_id         TEXT NOT NULL REFERENCES run(id),
  ordinal        INTEGER NOT NULL,
  statement      TEXT NOT NULL,          -- one line, imperative
  kind           TEXT NOT NULL CHECK (kind IN ('build','inquiry')),
  owner          TEXT NOT NULL CHECK (owner IN ('agent','HUMAN')),
  bears_on       TEXT,                   -- open runs: how it serves the goal. NOT NULL in practice
  state          TEXT NOT NULL CHECK (state IN (
                   'pending','ready','running','verifying',
                   'done','failed','blocked','abandoned')),
  block_kind     TEXT CHECK (block_kind IN ('sticky','dependency')),
  block_reason   TEXT,
  consecutive_failures INTEGER NOT NULL DEFAULT 0,
  max_retries    INTEGER,                -- NULL falls through to run config
  claim_id       TEXT,                   -- NULL unless state='running'
  heartbeat_at   INTEGER,
  frozen         INTEGER NOT NULL DEFAULT 0,
  parallel       INTEGER NOT NULL DEFAULT 0,  -- safe to run beside its siblings
  created_at     INTEGER NOT NULL,
  UNIQUE (run_id, ordinal)
);

CREATE TABLE item_dep (
  item_id    TEXT NOT NULL REFERENCES item(id),
  depends_on TEXT NOT NULL REFERENCES item(id),
  PRIMARY KEY (item_id, depends_on)
);

CREATE TABLE item_scope (                -- optional; no rows = unscoped
  item_id TEXT NOT NULL REFERENCES item(id),
  pattern TEXT NOT NULL,                 -- glob, matched against staged paths
  PRIMARY KEY (item_id, pattern)
);
```

> **Amendment, 2026-08-02.** The `item_dep` block above stands as written and
> gains one nullable column, `reason TEXT` (schema v16). Nothing else about the
> table changes: the primary key, the two foreign keys and the v3 freeze
> triggers are untouched, and the triggers already cover the new column because
> they fire on the table and name no columns.
>
> Source: run `r_8d33e3b4185c`. PLAN was given five unrelated defects in five
> modules, produced six items, and chained them into a total order (#1 on #0,
> #2 on #1, #3 on #2, #4 on #3, plus a closing gate on all five). Its own
> declared scopes said the four chain edges were fiction: five disjoint sets of
> files whose only shared pattern was `tests/`, which every item declared. Item
> #0 blocked twenty-one minutes in, five items that could all have run sat
> `pending` behind it, the queue had nothing runnable, the run exhausted, and
> the machine did nothing for nine hours. One item's failure took out five
> independent ones for no reason at all.
>
> So §2's validation list gains one more, in its own call and its own error type
> (`plan.validate_dependency_justification`, `plan.UnjustifiedDependency`)
> because it differs in kind from the five: those are structural facts about
> the graph, this is a judgement about plausibility. For each dependency edge,
> discard the patterns every item in the checklist declares (they cannot
> distinguish one pair from another, so sharing one is not evidence), then
> compare what is left. If both items still declare a scope and the remaining
> patterns do not intersect, the checklist is refused, naming the offending
> edges and both scopes. An item that declares no scope, or is left with none
> after the discard, says nothing: scope is optional and absence is not
> evidence. That is also what keeps the closing-gate shape expressible, since a
> final item that runs the whole suite legitimately depends on everything and
> legitimately declares little or no scope.
>
> `reason` is the escape hatch that rule needs to be honest. Genuine
> dependencies between items with disjoint files exist: A writes a document B
> reads, or A adds a flag B's test invokes without B editing the file that
> defines it. An edge that would otherwise be refused is allowed if PLAN states
> why. Enforcement is deliberately weak (a model will write a plausible
> sentence if asked for one), and that is the trade: the mechanical rule
> catches the pathological chain for free, and the reason field turns the rest
> into something a reading operator can audit.
>
> Refusal is at **freeze** and nowhere else. The checklist is frozen so that
> "4 of 6 complete" keeps meaning something, and the price of the freeze is
> that a bad edge is permanent once work starts; refusing before any work has
> happened costs one more PLAN call. `grow_frontier` runs the five validations
> and not this one: it fires mid-run with committed items behind it, and its
> edges are usually the honest disjoint-file case, so applying the rule there
> would make the escape hatch compulsory on the normal path. Reasons are still
> parsed, stored and rendered on that path.

Invariants the code must hold, each traceable to a documented failure:

- `consecutive_failures` is cleared **by success only**, never by promotion out
  of `blocked`. `[Hermes]` #35072: without this an item cycles block → recover →
  exhaust → block forever, and the breaker never trips.
- an item at its effective retry limit is **not** promoted out of `blocked` even
  when its deps are `done`. The limit resolves identically wherever it is read.
- `block_kind='sticky'` never auto-clears; `'dependency'` clears when deps land
  (`[Hermes]` `_has_sticky_block`, #28712).
- `state='running'` implies `claim_id IS NOT NULL AND heartbeat_at IS NOT NULL`.
- on a **closed** run, `frozen=1` after PLAN and no row may be inserted,
  deleted, or have `statement`/`ordinal`/`verify` changed thereafter. On an
  **open** run the goal is frozen and rows may be added.
`parallel` (schema v14) declares an item safe to run at the same time as its
siblings. It is honoured only for `kind='inquiry'`: a build item's purpose is
to change the shared tree, and one confined to a scratch directory has not
built anything. Default 0, so every checklist authored before this existed is
serial, which is the direction a mistake should fail in.

A parallel item writes only inside `parts/<item_id>/`, and the three whole-tree
operations that would otherwise corrupt a sibling are scoped to it: the retry
reset (`git reset --hard` would delete a sibling's in-flight work outright),
the receipt's `tree_sha` (a sibling saving any file would expire a tick that
was honestly earned), and the commit's staging (`git add -A` would sweep a
sibling's half-finished files into the wrong item's commit). Commits are
serialised by a process-wide lock rather than removed, so SPEC.md §9's
tick-and-commit stays a single atomic claim and one item is still one commit.

A batch is all-or-nothing on the head of the queue: if the lowest-ordinal ready
item is not parallel, nothing runs concurrently. Mixing one serial item into a
batch would put a whole-tree `git add -A` beside workers writing files, which
is the corruption the scoping exists to prevent.

The join is an ordinary DAG node: a triage item that depends on the parallel
set reads their directories and produces the merged artifact. Findings need
nothing at all — they already go through SQLite, and `FINDINGS.md` is
regenerated whole from the table on every insert.

> **Amendment, 2026-08-02 (`DEVLOG.md`).** The paragraph above stands as
> written, and its last sentence is now true of the devlog too. `DEVLOG.md` was
> the counter-example: it did *not* go through SQLite, every item appended to
> it, and it is therefore the shared document a parallel batch collides on.
> Schema v18 gives it the treatment this sentence describes: a `devlog` table
> (§1, amended above), regenerated whole into `DEVLOG.md` on every insert. So
> a parallel item's entry is durable before the file is touched at all, and
> losing the race to write the file costs a rendering the next item restores
> rather than an entry. The join needs nothing new for it either.

- `item_scope` is a **side table, never a column on `item`**, and carries the
  same freeze triggers as the checklist: once `item.frozen=1`, insert, update
  and delete all `RAISE(ABORT)`. Declared scope is immutable with the rest of
  the checklist. It is **advisory** — an item whose staged footprint falls
  outside its patterns emits `scope.exceeded` *after* `commit.made`, so the
  commit stands regardless. Scope describes intent; it does not gate work.

> **Amendment, 2026-08-03 (`item_assembly`).** The `item_scope` paragraph
> above stands as written and is joined by a second side table of exactly its
> character, `item_assembly` (schema v19), keyed by item, carrying the same
> three freeze triggers, and never a column on `item` for the same reason.
>
> ```sql
> CREATE TABLE item_assembly (
>   item_id  TEXT NOT NULL REFERENCES item(id),
>   document TEXT NOT NULL,                -- run-root-relative POSIX path
>   PRIMARY KEY (item_id, document)
> );
> ```
>
> An item declaring a document here contributes **one fragment** to it, at
> `parts/<item_id>/<document>`, and writes nothing else of it. The harness
> renders the whole document from every contributor's fragment, in
> `item.ordinal` order, at each contributor's landing (`plimsoll.assembly`,
> called from `loop._land_phase` at the point that records the DEVLOG entry).
> This is `PARALLEL-BUILD.md` stage 4, and it is the sentence three paragraphs
> above generalised from a fixed table to a declared document: *"Findings need
> nothing at all — they already go through SQLite, and `FINDINGS.md` is
> regenerated whole from the table on every insert."*
>
> Source: `scripts/commutability.py` over six runs. **10 of 173 pairs of build
> items collide in code; 62 of 173 once shared documents are counted.** On run
> `r_b2c588921361`, 36 of the 39 colliding pairs were one file,
> `DIVERGENCES.md`, which the checklist had told every item to append a row to;
> `r_5568723a3f33` shows the same shape on `COVERAGE.md` and `RULED_OUT.md`,
> `r_f6dca96683df` on `COMPARISON.md`. Three independent runs, four documents,
> one instruction. Rebuilt as a fixture in `tests/test_assembled_docs.py`, ten
> items on one ledger collide **36 of 45** pairs and the same ten contributing
> fragments collide **0 of 45**.
>
> Three differences from `item_scope`, each forced by what a declaration is.
> **Declaring is contributing**: the contributing set is this table and there is
> no second list of contributors anywhere to drift from it, which is why the
> declaration is on the item rather than on the document. **It is not
> advisory.** Scope describes intent and does not gate work; this decides who
> writes a file, so a checklist naming an assembled document in any item's
> scope is refused whole at freeze (`plan.validate_freeze_judgements`, the
> fourth judgement) and an item whose staged footprint contains one is a
> recorded failure at the landing (`assembly.direct_writes`). Both refusals
> exist because the alternative is the render silently overwriting what the
> item wrote. **And the rendering is refused rather than forced** where an
> unstamped copy of the document sits at the run root: §2's fail-safe, D7's
> incident. The record survives that refusal without qualification, because
> here the record *is* the fragments, which are the item's own committed files
> rather than a rendering of a table.
>
> Reserved: the four of `isolation.HARNESS_DOCUMENTS` plus `SPEC.md` and
> `checklist.yaml`. All six are already written whole by the harness from a
> record of its own, and two whole-file writers on one path is decided by which
> ran second. The four carry no §2 stamp problem; `SPEC.md` and
> `checklist.yaml` do carry the stamp, so the read-only refusal above would
> *not* have stopped a render replacing them.
>
> No event-table rebuild, and so no new event type. A document is assembled
> inside the contributing item's own commit, and `commit.made` already carries
> that the item committed. The v3 freeze triggers elsewhere are unaffected for
> v17's reason: every one of them fires on a checklist table and none fires on
> this one, whose own three are written with it.

```sql
CREATE TABLE verify_cmd (
  id               TEXT PRIMARY KEY,
  item_id          TEXT NOT NULL REFERENCES item(id),
  command          TEXT NOT NULL,
  timeout_s        INTEGER NOT NULL DEFAULT 600,
  negative_control TEXT,                 -- must exit non-zero; NULL = not yet built
  assertion_regex  TEXT,                 -- extracts a count from stdout, if the runner emits one
  supersedes       TEXT REFERENCES verify_cmd(id),  -- this verify replaces that one
  justified_by     TEXT REFERENCES finding(id)      -- the finding that earned it
);
```

`supersedes` and `justified_by` are the one door in the freeze. The checklist
is frozen at PLAN so a completion count means something, but that also made a
*wrong* verify permanent: a test asserting a hand-computed constant, or a shape
the world does not have, blocks correct work forever and no part of the run can
touch it. Two runs died that way, the second having already recorded a finding
proving its own verify's premise false.

So a verify is never edited or deleted. A replacement is **inserted**, naming
the row it supersedes and the finding that justifies it, and the storage layer
enforces that shape: schema v13 rebuilds the frozen-insert trigger to admit a
row carrying both links and nothing else. At most one heir per verify, chains
allowed. Every reader of `verify_cmd` excludes superseded rows, or the
correction would be cosmetic and the item still gated by the test it replaced.

The evidential half of the rule is not in the database, because SQL cannot say
why a refusal happened: the justifying finding must be `established` (a
ruled-out one records "I could not make this work", not "this cannot work"),
must belong to the same run, and must name the superseded verify's id in its
claim or evidence. Without that last rule any finding would unlock any verify,
and every run has findings.

Exit-code contract, from fractal's `acceptance.sh`: **0 pass, 2 preconditions
unmet, anything else fail.** A 2 is neither a tick nor a failure — it routes to
`blocked` with what is owed.

```sql
CREATE TABLE attempt (                   -- append-only. [Hermes] task_runs
  id          TEXT PRIMARY KEY,
  item_id     TEXT NOT NULL REFERENCES item(id),
  seq         INTEGER NOT NULL,
  started_at  INTEGER NOT NULL,
  ended_at    INTEGER,
  outcome     TEXT CHECK (outcome IN ('ok','failed','abandoned','reclaimed')),
  error       TEXT,
  model       TEXT,                      -- intent: what was asked for
  model_served TEXT,                     -- observation: what answered; NULL if unreported
  input_tokens  INTEGER,
  output_tokens INTEGER,
  cost_usd    REAL,                      -- NULL on subscription backends, and that is correct
  wall_ms     INTEGER,
  transport_retries INTEGER NOT NULL DEFAULT 0,
  UNIQUE (item_id, seq)
);
```

`model` and `model_served` are two facts, not one field written twice. `model`
is written when the attempt opens, from configuration, before any call has
happened: it can only ever record what was *asked for*. `model_served` is read
back off the response. They were one column until a delegate run recorded
`model='opus'` for every attempt, which is the CLI alias that was requested and
says nothing about what answered, so a model silently resolving elsewhere would
have left no trace in the column whose entire purpose is making runs comparable.

`model_served` is **NULL when the backend reports nothing**, and is never
backfilled from `model`. An unreported model is not evidence that the requested
one served, and a copy of the request sitting in the observation column would
read as confirmation while carrying no information — the same rule as `cost_usd`
on a subscription backend, where absence is recorded as absence. Where a §4
rung-4 fallback carried one attempt across models, every distinct id is kept,
comma separated: "which model did this attempt use" genuinely has more than one
answer there, and picking a winner would hide the failover the ladder exists to
survive.

`transport_retries` is separate from `seq` deliberately. A rate limit must never
consume one of an item's two attempts (§4) — count them apart, and surface them
apart, because a run that is slow from throttling and a run that is stuck look
identical otherwise.

`cost_usd` is nullable and stays NULL on CLI/subscription backends. The ceiling
reads `wall_ms` and attempt counts there instead (§5).

```sql
CREATE TABLE receipt (                   -- the tick is earned here, nowhere else
  id                   TEXT PRIMARY KEY,
  item_id              TEXT NOT NULL REFERENCES item(id),
  verify_cmd_id        TEXT NOT NULL REFERENCES verify_cmd(id),
  attempt_id           TEXT NOT NULL REFERENCES attempt(id),
  command              TEXT NOT NULL,    -- as executed, post-expansion
  exit_code            INTEGER NOT NULL,
  duration_ms          INTEGER NOT NULL,
  output_sha256        TEXT NOT NULL,
  tree_sha             TEXT NOT NULL,    -- worktree SHA at execution
  assertion_count      INTEGER,
  negative_control_exit INTEGER,         -- non-zero = the control proved it can fail
  ran_at               INTEGER NOT NULL
);
```

**An item may enter `done` only when**, for every `verify_cmd` it owns, a
receipt exists with `exit_code = 0`, `tree_sha` equal to the current worktree
SHA, and — where a negative control is defined — `negative_control_exit <> 0`.

`tree_sha` is what makes a receipt expire: change the tree after verifying and
the receipt is stale, so the tick is not carried. This and the negative control
are the two things `[Goose]`'s `SuccessCheck::Shell` does not do (§15), and they
are the whole of what is new here.

> **Amendment, 2026-08-04 (the verify window).** The two paragraphs above stand
> except for four words. "`tree_sha` equal to the current worktree SHA" is now
> **`tree_sha` earned in the verify window that the gate is closing, and that
> window's closing SHA equal to the current worktree SHA**. No column changes
> and no migration is needed; `receipt.attempt_id` already names the window,
> because one attempt runs the item's verify sequence exactly once.
>
> The window opens when the first `verify_cmd` of an attempt starts and closes
> when the last one's output has been measured and the harness's own droppings
> discarded. Its closing SHA is the `tree_sha` of the last receipt written in
> it. Two things are then asked at the gate: every command's latest receipt
> carries this attempt's id, and the closing SHA equals the tree now.
>
> **What was wrong with the old clause.** It required a verify *sequence* to
> leave the tree exactly as it found it, and no multi-command sequence can
> promise that — the first command moves the tree and the second one measures
> the result. Run `r_bb72cd6e0801` item 10, scope `filters/` and `tests/`:
> command 1 ran `python -m filters.<mod>` over six modules and left
> `filters/__pycache__/*.pyc`; command 2 ran `compileall -q filters tests` and
> added `tests/__pycache__/*.pyc`. Every command exited 0, every negative
> control failed as it should, the two trees differ by nine bytecode blobs and
> nothing else (`398c44226496` → `def406e7852e`), and the item was refused
> `stale` twice and parked at its retry limit with the run's last item unbuilt.
> `r_b03a05f4933d` lost six of six items the same way, and the discard added
> for it (SPEC.md §16's amendment of 2026-08-02) cannot reach this case: the
> bytecode is *inside* the item's declared scope, where the harness's only rule
> for telling a dropping from a deliverable says to leave it alone.
>
> **What the clause protects, restated.** Not that nothing changed while the
> verify ran — that the verify ran against the tree that is about to be
> committed. Everything that moves inside the window was written by a command
> the harness itself ran, the item's diff being already applied and its agent's
> session over, so it is either a deliverable the commit carries or a dropping
> already swept. Everything that moves after the window closed was written by
> something else, and is refused exactly as before. The harness never asks
> *what* a verify wrote, which would be the filename blacklist §1's discard
> rule refuses; it asks *when* its own commands were running.
>
> **What this gives up.** An earlier command's receipt is no longer compared to
> any tree. A change made during the window by something that is not a verify
> command — an agent's background process outliving its EXECUTE step — is
> therefore no longer caught here. It was only ever caught by accident, it is
> indistinguishable from bytecode by anything the harness can measure, and the
> price of catching it was refusing every honest multi-command verify.
>
> **What it gains.** A receipt from an *earlier* attempt can no longer tick an
> item, which the old clause permitted whenever the tree happened to be back
> where that receipt left it.

> **Amendment, 2026-12-07 (a second window in one attempt).** The amendment
> above says "`receipt.attempt_id` already names the window, because one
> attempt runs the item's verify sequence exactly once". The second half
> stopped being true with the repair step (SPEC.md §3, amended the same day):
> an attempt whose verify failed against finished work may be handed back
> once, and then runs the whole sequence again. The attempt id then names two
> windows, and the receipts of the failed one must not be able to tick the
> tree the repair left.
>
> So a window now also records where it opened: `receipts.VerifyWindow`
> carries `opened_after`, the newest receipt `rowid` the item held when the
> sequence started, and the gate asks three things where it asked two. Every
> command's latest receipt carries this attempt's id, **was written after the
> window opened**, and the window's closing SHA equals the tree now. A receipt
> that fails the middle clause is `stale`, like the other two. No column
> changes: `rowid` is the insertion order the gate's `ORDER BY` already used.
>
> **Every execution still has a receipt of its own.** `receipts.receipt_id` is
> derived from the verify command and the attempt, which assumed one execution
> of each per attempt. The second sequence's ids add its number (1 for the
> sequence after the first repair), and the first sequence's ids are what they
> always were. Nothing is overwritten, which is SPEC.md §3's rule for retry
> history applied one level down: the failed sequence is on record beside the
> one that passed.
>
> **The assertion-count rule below reads two baselines where it read one.**
> "The previous receipt for the same `verify_cmd_id`" is, after a repair, the
> receipt of the sequence that failed, so a repair that makes a suite pass by
> running less of it is a drop and halts the item. That alone would hide the
> older case the rule was written for: an attempt that covers six assertions
> before its repair and six after has not dropped against itself and may
> still have dropped against the ten the previous attempt covered. So the
> gate also reads the newest receipt from before this attempt, and the count
> may fall below neither. Where no repair ran the two are the same row.
>
> **Which receipt "the failing verify" is.** `attempt._prior_attempt` (the
> retry's prompt) and `blocked._last_failing_output` (BLOCKED.md) both used
> to take an attempt's newest receipt with a non-zero exit. With two
> sequences in one attempt that can be a check the repair went on to make
> pass, in an attempt that then failed for another reason. Both now read the
> attempt's answer for a command as its latest run of it.

**Assertion-count drop is an anomaly, not a pass.** If the latest receipt's
`assertion_count` is lower than the previous receipt for the same
`verify_cmd_id`, halt the item. Fractal's `npm test` ran 8 of 21 and stayed
green: *a verification that silently covers less than intended reports success,
not failure.*

```sql
CREATE TABLE finding (                   -- open runs. FINDINGS.md is a rendering
  id          TEXT PRIMARY KEY,
  run_id      TEXT NOT NULL REFERENCES run(id),
  item_id     TEXT REFERENCES item(id),
  status      TEXT NOT NULL CHECK (status IN ('established','ruled_out')),
  claim       TEXT NOT NULL,
  evidence    TEXT NOT NULL,             -- no claim without one
  obtained_by TEXT NOT NULL,             -- the route; what the receipt verified
  obstruction TEXT,                      -- required when status='ruled_out'
  supersedes  TEXT REFERENCES finding(id), -- this finding corrects that one
  recorded_at INTEGER NOT NULL
);

CREATE TABLE assumption (                -- ASSUMPTIONS.md is a rendering
  id            TEXT PRIMARY KEY,
  run_id        TEXT NOT NULL REFERENCES run(id),
  item_id       TEXT REFERENCES item(id),
  ambiguity     TEXT NOT NULL,
  choice        TEXT NOT NULL,
  rejected      TEXT NOT NULL,
  reversal_cost TEXT NOT NULL CHECK (reversal_cost IN ('cheap','moderate','expensive')),
  recorded_at   INTEGER NOT NULL
);
```

> **Amendment, 2026-08-02 (`devlog`).** Both blocks above stand as written and
> are joined by a third table of the same character, `devlog` (schema v18).
> `DEVLOG.md` becomes a rendering of it, exactly as `FINDINGS.md` and
> `ASSUMPTIONS.md` are renderings of the two above.
>
> ```sql
> CREATE TABLE devlog (                    -- DEVLOG.md is a rendering
>   id          TEXT PRIMARY KEY,          -- d_<12 hex>
>   run_id      TEXT NOT NULL REFERENCES run(id),
>   item_id     TEXT NOT NULL REFERENCES item(id),
>   statement   TEXT NOT NULL,             -- the item's, verbatim: the entry's heading
>   summary     TEXT NOT NULL,             -- what COMMIT said happened
>   recorded_at INTEGER NOT NULL,          -- the run's frozen `now`; the entry's date
>   UNIQUE (run_id, item_id)
> );
> ```
>
> Until v18 this was the last operator document that was itself the record:
> every item read the file, appended its entry and wrote it back. Four recorded
> problems came out of that one fact. It is the dominant merge-conflict source
> for any future parallelism (`scripts/commutability.py` measured 36 of 39
> colliding pairs on one shared ledger, and `PARALLEL-BUILD.md` stage 4
> proposes this change for that reason). A parallel item's entry is written at
> the run root, outside `parts/<item_id>/`, so it is committed by a later item
> or reverted by a retry (`LATER.md`, the part-directory escape section).
> Creating the file raced and lost entries until an `fcntl.flock` was added the
> same morning. And the COMMIT gate `audit.devlog_mentions` grepped a file that
> a retry's `git reset --hard` or a `git clean -fd` can revert underneath it,
> failing an item for work it did and recorded correctly. The gate now asks
> this table, which settles the last of those outright.
>
> Three differences from `finding` and `assumption`, each forced by what an
> entry is. `item_id` is `NOT NULL`: an entry is *an item's* entry, and the
> COMMIT gate is a question about an item. `UNIQUE (run_id, item_id)` holds the
> one-entry-per-item shape the file has always had, and makes a second COMMIT
> on a retried item update its row rather than print the item twice; the id is
> derived from `run_id` and `item_id` rather than from a row count for the same
> reason, and because two workers counting rows at the same instant would mint
> the same id. And **the rendering is not scoped to a run** (see §2 below).
>
> No new event type, and so no event-table rebuild: `commit.made` already
> carries that the item committed, and the row is the durable record the file
> was standing in for. The v3 freeze triggers are unaffected: they fire on the
> checklist tables and none fires on `devlog`, and a foreign key into the frozen
> `item` table is a read of it, not a write to it, so an entry is recorded
> against a frozen item exactly as `finding` and `assumption` rows already are.

> **Amendment, 2026-08-04 (`probe` / `observation` / `memo`, schema v22).** The
> two tables above and `devlog` are joined by three more, `SPEC.md` §6's
> memory store, per `notes/memory-design.md`.
>
> ```sql
> CREATE TABLE probe (                    -- volatile: the re-derivation
>   id       TEXT PRIMARY KEY,
>   scope    TEXT NOT NULL CHECK (scope IN ('global','project','run')),
>   name     TEXT NOT NULL,
>   command  TEXT NOT NULL,               -- re-derives the fact
>   UNIQUE (scope, name)
> );
>
> CREATE TABLE observation (              -- append-only, one per probe per run
>   id          TEXT PRIMARY KEY,
>   probe_id    TEXT NOT NULL REFERENCES probe(id),
>   run_id      TEXT NOT NULL REFERENCES run(id),
>   value       TEXT,                     -- NULL = absent, which is a fact
>   exit_code   INTEGER NOT NULL,
>   observed_at INTEGER NOT NULL
> );
>
> CREATE TABLE memo (                     -- durable: decisions, conventions
>   id          TEXT PRIMARY KEY,
>   scope       TEXT NOT NULL CHECK (scope IN ('global','project','run')),
>   kind        TEXT NOT NULL CHECK (kind IN ('decision','convention','architecture')),
>   key         TEXT NOT NULL,
>   body        TEXT NOT NULL,
>   evidence    TEXT NOT NULL,            -- no claim without one (finding's pattern)
>   obtained_by TEXT NOT NULL,            -- the route; what established this
>   rejected    TEXT,                     -- NOT NULL in practice on kind='decision'
>   run_id      TEXT NOT NULL REFERENCES run(id),
>   item_id     TEXT REFERENCES item(id),
>   recorded_at INTEGER NOT NULL,
>   UNIQUE (scope, key)
> );
> ```
>
> `probe` is the durable object and `observation` its append-only readings —
> the same ownership inversion `capacity.Capacity.pinned` and
> `interpret.run_acceptance` already ship, generalised to a third fact class.
> `evidence`/`obtained_by` on `memo` are not in the design note's original
> DDL; they were added deliberately (operator decision,
> `notes/memory-design.md` §9.3), matching `finding`'s pattern exactly, so
> that no step can write free text into a memory it will later be handed
> without the same route to its evidence a finding requires.
>
> The columns are disjoint by construction, which is the whole defence
> against the shape that cost fractal $77: `probe` has `command` and no
> `body`; `memo` has `body` and no `command`. A claim needing both — *"docker
> is absent, so do not try to install it"* — cannot be stored as one row.
>
> Neither table is a checklist table, so this follows `devlog`'s freeze
> argument above rather than `item_assembly`'s: every freeze trigger fires on
> `item`, `item_dep`, `item_scope`, `verify_cmd` or `attempt`, none of them
> names `probe`, `observation` or `memo`, and a foreign key from
> `observation`/`memo` into `run` or `item` is a read of an already-frozen (or,
> for `memo.item_id`, optionally absent) row rather than a write to it. So no
> freeze trigger guards these three tables, by the same construction `devlog`
> and `plan.refused` argue from, not by omission.
>
> The event registry gains `memory.contradicted` in the same migration (§3's
> own amendment), which does need the event-table rebuild these three
> `CREATE TABLE`s alone do not.
>
> `memo` is reachable through `plimsoll memo` only (`plimsoll/cli.py`),
> mirroring `finding`'s delegate-path-only reachability: a loop-executor step
> holds `read_file`/`write_file` and nothing that writes a memo
> (`plimsoll/step_tools.py`). `probe`/`observation` are written by the harness
> itself — `plimsoll/environment.py`'s facts at run start, and the re-probe
> call sites `SPEC.md` §6's amendment names — never by a step directly.

> **Amendment, 2026-08-06 (`worker_footprint`, schema v28).** Everything above
> stands and is joined by one more table of the same character, and by the
> first measurement this harness takes of itself.
>
> ```sql
> CREATE TABLE worker_footprint (          -- append-only: one sampled subtree
>   id          TEXT PRIMARY KEY,          -- wf_<12 hex>, from (run, attempt, step)
>   run_id      TEXT NOT NULL REFERENCES run(id),
>   item_id     TEXT NOT NULL REFERENCES item(id),
>   attempt_id  TEXT NOT NULL REFERENCES attempt(id),
>   step        TEXT NOT NULL,             -- PREPARE / EXECUTE / COMMIT
>   source      TEXT NOT NULL,             -- what forked the tree; 'delegate' today
>   peak_rss_kb INTEGER NOT NULL,          -- largest summed RSS any instant showed
>   peak_procs  INTEGER NOT NULL,          -- processes summed at that instant
>   samples     INTEGER NOT NULL,          -- instants measured; a peak's credibility
>   interval_ms INTEGER NOT NULL,          -- how far apart, so a later change shows
>   observed_at INTEGER NOT NULL
> );
> ```
>
> One row is one delegate step's whole process subtree: the `claude -p` child
> the harness forked, every descendant it forked, and whatever those ran, summed
> by RSS on a timer, with the largest sum any single instant showed. Written by
> `attempt.step_done`, so every executor's every step passes the recorder and a
> route that starts sampling later needs no second wiring; read by
> `capacity.worker_memory`, which returns a measured per-worker reservation once
> there are `footprint.MIN_OBSERVATIONS` rows from `MIN_RUNS` distinct runs and
> the guess otherwise. This is the measurement `capacity.WORKER_MEMORY_MB`'s
> comment said the constant would need, taken from the one vantage point that
> never has to go looking for the processes.
>
> `source` exists so that a route added later cannot join its numbers to a
> distribution that is not about it: a LOOP-executor worker is the harness's own
> process and a Codex worker is a different program, and neither is what the
> constant sizes. `samples` and `interval_ms` travel with each row because a
> peak sampled twice is not the same fact as a peak sampled nine hundred times,
> and because a later change to the sampling interval must be visible in the
> data rather than silently redefining the older rows.
>
> The table lives in `state.db` and therefore in the target repository, which is
> what makes it useful at all: §1's 2026-08-04 amendment above records that a
> second `plimsoll run` against the same directory opens the same database, so a
> run's observations outlive it and a later run reads them. It is also what
> scopes them correctly with no scoping rule: the steps informing a target's
> arithmetic are the steps taken against that target, on that machine, with that
> verify suite beside them. A run never reads its own rows (`exclude_run_id`),
> so what `run.started` pinned stays true for the run's whole life and two
> dispatches in one run cannot disagree.
>
> A pure `CREATE TABLE` and no event-table rebuild, v18's pattern: this admits
> no event type. What a worker cost is not an occurrence in the run's narrative,
> it is an accumulating measurement whose purpose is to be read by a later run,
> and `run.started`'s `capacity` key already carries the conclusion an operator
> would read. Not a checklist table, so `devlog`'s freeze argument applies
> unchanged: every freeze trigger fires on `item`, `item_dep`, `item_scope`,
> `verify_cmd` or `attempt`, none names this table, and its foreign keys into
> `run`, `item` and `attempt` are reads of already-frozen rows.

`finding.evidence` and `obtained_by` are `NOT NULL` on purpose. An inquiry item
verifies that the work happened, so a claim with no recorded route to its
evidence is precisely the thing the schema should refuse to store.

The dead-end ledger is `status='ruled_out'`, read before the frontier grows.
Without it a long run rediscovers the same obstruction indefinitely.

`supersedes` is how a run corrects itself without deleting anything. A long
inquiry establishes things that later turn out to be wrong, and both halves of
that are results: the store stays append-only, and the correction names the id
it replaces. At most one finding may supersede a given finding — two heirs
leave the reader exactly where the missing relation left them — but chains are
allowed, because a correction can itself be wrong. `FINDINGS.md` moves a
superseded finding out of its live section into `## Superseded`, and `harness
progress` omits it from `established:`/`ruled out:` while reporting the count.

Rendered field values are contained, not interpolated: `evidence`, `obtained_by`
and `obstruction` are free text, and a multi-line value written straight into a
`- field: value` line puts its second line at column 0, where a `##` heading
inside recorded content becomes a heading of the document reporting it. Values
spanning lines are emitted as an indented fenced block instead, and `claim` is
refused if it spans lines at all, since it is rendered as the block's heading.

---

## 2. INTERPRET and PLAN output contract

### Provenance stamp — how SURVEY tells generated from human

Every file the harness writes begins with YAML frontmatter:

```yaml
---
harness:
  generated_by: plimsoll/0.1
  run_id: r_9f3c1a7b22de
  generated_at: 2026-07-29T09:14:02Z
  regenerable: true
---
```

**No stamp means human-authored, which means read-only** (§1). This is the
whole mechanism, and it fails safe: an unparseable or absent stamp is treated as
human, never as generated. A run that cannot tell will not overwrite.

### `SPEC.md` (generated)

Stamp, then these sections, in order. PLAN parses `## Goal` and
`## Acceptance` and may ignore the rest:

| section | content |
| --- | --- |
| `## Goal` | one paragraph. On an open run this is the frozen goal, verbatim into `run.goal` |
| `## Mode` | `closed` or `open`, and why |
| `## Acceptance` | a list; every entry has a runnable command |
| `## Scope` | what is in |
| `## Out of scope` | what was considered and excluded |
| `## Environment` | volatile facts, each with the probe that re-derives it (§6) |

An `## Acceptance` entry that cannot carry a command is not written here — it
goes to `assumption` as an acknowledged gap. A spec whose acceptance criteria
cannot fail is not a spec.

### `checklist.yaml` — emitted once by PLAN, then frozen

```yaml
---
harness: { generated_by: plimsoll/0.1, run_id: r_9f3c1a7b22de, regenerable: false }
---
mode: closed
items:
  - id: i_4a2f9c1e77b0
    statement: "Turn/Response/Usage seam returns tool_calls from a live backend"
    kind: build
    owner: agent
    bears_on: "nothing else can be built until tool calling exists"
    deps: []
    scope: ["plimsoll/turn.py", "tests/test_turn.py"]   # optional
    verify:
      - command: "python -m pytest tests/test_turn.py -q"
        negative_control: "python -m pytest tests/test_turn_broken.py -q"
        assertion_regex: '(\d+) passed'
```

`scope` is optional and advisory (§1, `item_scope`): a list of glob patterns
naming the item's declared footprint. Omitted or empty means the item declares
none, and no `scope.exceeded` can fire for it.

Loaded into `item` / `verify_cmd` / `item_dep` / `item_scope`, validated, then
`frozen=1`. From that moment **SQLite is authoritative and the file is a
rendering** — which is what makes "the model cannot tick a box" true rather than
aspirational.

Validation before freeze, all fatal:

1. every `id` unique; every `deps` entry resolves
2. no dependency cycles
3. every `agent` item has at least one `verify.command`
4. `bears_on` non-empty on open runs
5. `ordinal` is a topological order consistent with `deps`
6. `scope`, where present, is a list of non-empty strings with no repeats

> **Amendment, 2026-08-02.** The six above stand as written and are joined by a
> seventh, which is run separately and is not one of them in character: no
> dependency edge may join two items whose declared scopes have nothing in
> common, unless the edge states a `reason`. The rule, the reasoning and the
> evidence (run `r_8d33e3b4185c`) are with the `item_dep` amendment in §1. It
> is a judgement about plausibility rather than a structural fact, so it raises
> `plan.UnjustifiedDependency` from `plan.validate_dependency_justification`
> rather than a `ChecklistValidationError` from `validate_checklist`, and it
> runs at freeze only.
>
> A dep carrying a reason is emitted as `{depends_on: <index>, reason: "..."}`
> in the `deps` list, and renders in `checklist.yaml` as a `dep_reasons:` block
> beside `deps:`, written only for the deps that carry one. The `deps:` line
> keeps the shape shown above.

> **Amendment, 2026-08-03 (`assembles`).** The item shape above stands and
> gains one optional key, `assembles: ["DIVERGENCES.md"]` (schema v19,
> `item_assembly` in §1), rendered in `checklist.yaml` only when declared, as
> `parallel` and `dep_reasons` are. It names the documents this item
> contributes one fragment to; the item then writes only
> `parts/<its own id>/<document>` and the harness renders the whole document
> from every contributor's fragment in ordinal order.
>
> One thing is added to the item's declared `scope` mechanically at parse time
> and appears in the rendered file: the directory grant
> `parts/<item_id>/`, for a contributing item that declared any scope at all.
> The item id is derived from the run id and the ordinal, so PLAN has never
> seen it and cannot declare it; without it every contributor's own fragment
> would read as a footprint outside its declared scope and fire
> `scope.exceeded` on every landing. It is not added to an item that declared
> no scope, because absence of scope is a fact `isolation._eligible` reads to
> decide whether a parallel build item may run at all, and manufacturing one
> would answer that question by accident.
>
> Validation 6 above (`scope`, where present, is a list of non-empty strings
> with no repeats) applies to `assembles` in the same shape, plus what a
> writable document is: not absolute, no `..`, not inside `parts/`, and not one
> of the six the harness already renders whole (§1's amendment). Those are
> `MalformedChecklistCall` at parse, not freeze judgements: they are facts about
> a path, not judgements about a plan.

> **Amendment, 2026-08-02 (second).** Two further freeze-time judgements join
> the one above. Neither is structural either, and all three are run together
> by `plan.validate_freeze_judgements`, which raises a single
> `plan.ChecklistRefused` listing everything wrong with the checklist: PLAN
> gets one call to produce a checklist, so refusing on the first problem found
> would cost a whole call per problem.
>
> **A verify may not assert on its own item's commit**
> (`plan.validate_verify_targets`, `plan.VerifyAssertsOwnCommit`). The loop
> verifies, then stages, then commits, so at verify time the item's commit does
> not exist and a `<baseline>..HEAD` range cannot contain the work being
> checked. Frozen, such an item can never pass however correct the work is: run
> `r_8d33e3b4185c` item `i_c140e5bbe4ac` grepped that range for its own commit
> message, did its work correctly, failed twice and blocked, which is also the
> item whose failure the same run's chained checklist propagated to five
> others. Refused: a git command carrying a `..HEAD` or `...HEAD` range against
> this worktree. Deliberately allowed: `-C`, `--git-dir` and `--work-tree`,
> which name another repository (checking that the *parent* repository has
> gained no harness-authored commits is a real verify this project has used);
> `git diff HEAD` and `git status`, since at verify time the item's work is
> present and uncommitted, so the working tree is exactly where to look; ranges
> ending at `HEAD~1` or `HEAD^`, which name history that already exists; and
> `git log` with no range.
>
> **A `build` item's verify carries a negative control**
> (`plan.validate_negative_controls`, `plan.MissingNegativeControl`). This is
> SPEC.md §3's amendment of 2026-08-01 resolving divergence D13, which requires
> a control on `build` items, leaves it optional on `inquiry` items, and asks
> for the requirement to be "enforced where the checklist is frozen rather than
> requested in a prompt". Nothing enforced it until now: `negative_control` has
> been nullable since the schema was written and PLAN was merely asked for one.
> Every verify on the item needs one, not one verify per item, since the rule
> is about each check being able to report failure. `verify_cmd.negative_control`
> stays nullable in the schema, because inquiry items legitimately omit it and
> because rows written before this enforcement existed are still true records.

> **Amendment, 2026-08-03 (third).** A fourth freeze judgement joins the three,
> run by `plan.validate_freeze_judgements` with them and listed in the same
> single `plan.ChecklistRefused` (the message's denominator moves from three to
> four accordingly).
>
> **No item may declare an assembled document in its scope**
> (`plan._scoped_assembled_documents`). A document declared under `assembles`
> by any item of the checklist is written whole by the harness at every
> contributor's landing, so an item that also names it in `scope` has been told
> two incompatible things and its bytes are overwritten on the way past. This
> is the fixrun's checklist exactly, which `PARALLEL-BUILD.md` §3.D records as
> *"Every one of the twelve declares `DIVERGENCES.md`"* and which produced 36
> of that run's 39 colliding pairs. Matched with `scope.in_scope`, the matcher
> the post-item scope diff uses, so a directory grant covering the document
> counts as the literal name does; and applied to non-contributors as well,
> since whether an item said it would contribute has no bearing on whether
> writing the file works.
>
> At freeze for the reason the first of the three is: refusal costs one PLAN
> call and no work. What it cannot see is an item that writes the document
> without declaring it, which is refused at the landing instead
> (`assembly.direct_writes`, an ordinary recorded failure naming the fragment
> path). That half is at the landing rather than at the tool seam because
> SPEC.md §16 gives the delegate its own tool loop, so a `step_tools` refusal
> would hold on one executor path of two.

> **Amendment, 2026-08-03 (fourth).** A fifth freeze judgement joins the four,
> run by `plan.validate_freeze_judgements` with them and listed in the same
> single `plan.ChecklistRefused` (the denominator moves from four to five).
>
> **Every verify command and every negative control must parse under the run's
> recorded shell** (`plan.validate_verify_syntax`, `plan.VerifyDoesNotParse`).
> The shell is `run.verify_shell` (§1's amendment of the same date, schema v20),
> read back rather than re-probed, so the binary that parses at freeze is the
> binary `verify.run_verify` will hand the command to. A check under one shell
> and an execution under another proves nothing.
>
> Source: run `r_d8fd827fa511`, whose 7 process-substitution verifies could not
> parse under the dash that ran them and whose three parked items had correct
> code and passing tests. The refusal names the item and quotes the shell's own
> complaint, because seven items were affected and a refusal that says only
> "a verify does not parse" sends PLAN back to work out which.
>
> **The check is `<shell> -n`, not a pattern.** `-n` reads the command and
> executes nothing, so it is exact rather than a rule of thumb: it refuses
> unbalanced quotes, unterminated heredocs and every other syntax error for
> free, and it cannot disagree with the shell about what the shell accepts. It
> is also safe to point at unsanctioned model output, since nothing runs. The
> standing argument for asking the shell rather than parsing it here is
> `toolchain.required_binaries`, which this repository has had to correct three
> times for hand-rolled shell parsing; this would have been the fourth.
>
> **Both halves, because both execute.** `run_verify` runs the negative control
> through the same envelope whenever the command exits 0, and on the source run
> 14 of 40 command strings were affected rather than 7. An empty command or
> control is skipped here and left to the checks that own it (validation 3 and
> the negative-control judgement), so one problem is not reported under three
> names.
>
> At freeze for the reason all four before it are: the refusal costs one PLAN
> call, paid before any session burns, against the three sessions the source run
> spent and threw away. The other half of the same fix is upstream of the
> refusal and cheaper still: PLAN is now *told* the shell in its prompt, with
> the run id and the error string, so the common case is that this judgement
> never fires.

### `ASSUMPTIONS.md` and `FINDINGS.md`

Renderings of their tables, regenerated whole. Never hand-edited by the loop —
it inserts rows, the harness renders. One `###` block per row, fields in table
order.

> **Amendment, 2026-08-02 (`DEVLOG.md`).** The two above stand as written and
> are joined by a third: `DEVLOG.md` is a rendering of the `devlog` table
> (schema v18, §1 above), regenerated whole on every entry, never hand-edited
> by the loop. Its block shape is its own and unchanged, because it is an
> operator artifact SPEC.md §7 already describes and an operator should not be
> able to tell it has become an index: one `##` block per row, dated, carrying
> the item id, the item's statement and what COMMIT said happened.
>
> Two ways it differs from the two above. **It is not scoped to a run.** A
> finding or an assumption belongs to the run that made it, and `FINDINGS.md`
> renders `WHERE run_id = ?`; `DEVLOG.md` is the run root's dated narrative and
> has always accumulated across every run driven there, because the writer it
> replaces appended to whatever file it found. Rendering one run would delete
> the previous run's entries at the first item of the next one. **And the
> render holds an `fcntl.flock` on the file, with the table read inside the
> locked section.** Whole-file regeneration is idempotent but not atomic: two
> unlocked renders can leave a file neither of them produced (each truncates
> and writes from its own offset zero), and a worker that reads early and
> writes late publishes stale bytes, which for this file means losing the
> entry of the item that finished last. Reading under the lock makes the
> renders converge on the whole table instead. That is a property `FINDINGS.md`
> and `BLOCKED.md` do not have today, where a lost race costs a stale rendering
> until the next write; it matters more here because every item writes this
> file, where only inquiry items write those.
>
> The cost, recorded rather than discovered later: a *stamped* `DEVLOG.md`
> whose entries are not in this root's `devlog` table (a run root carried
> forward from before v18, or one whose state directory was removed) loses that
> prose at the first render. That is already true of `FINDINGS.md` and
> `ASSUMPTIONS.md`, and the §2 stamp rule is what bounds it: an operator's own
> log is unstamped, so it is refused rather than replaced, and the entry is
> recorded in the table regardless.

---

## 3. Event stream

`.plimsoll/events.jsonl`, one JSON object per line, append-only, never rewritten.
The `event` table carries the same records; the file is the tail-able projection
so `progress` and the watcher need no database handle and no scraping.

Common envelope on every line:

```json
{"ts":"2026-07-29T09:14:02.331Z","run_id":"r_9f3c1a7b22de","seq":41,
 "type":"item.state_changed","item_id":"i_4a2f9c1e77b0","data":{}}
```

`seq` is monotonic per run and gap-free. **A gap means events were lost**, which
is itself an alerting condition — a watcher that cannot tell "nothing happened"
from "I stopped receiving" is the failure P6 names.

> **Amendment, 2026-08-09 (a duplicate is as alertable as a gap).** The
> property this clause protects is contiguity from 0, not merely the absence
> of holes, and the clause above named only the holes. A duplicated `seq` has
> one known cause: `append_event` writes the file line inside the transaction
> that allocates the seq, so an appender that dies after the `O_APPEND` write
> and before `COMMIT` leaves an orphan line whose row rolled back, and the
> next writer reallocates the same seq (review feedback, 2026-08-08, item 1).
> The stream then carries a repeat, and the repeated line's predecessor is an
> event the database never recorded. `read_events` has always refused any
> deviation from contiguity, duplicates included, so the shipped watcher
> already answers this with `UNREADABLE`; what this amendment changes is the
> contract, which previously allowed a foreign watcher to read that stream as
> healthy. Any deviation from per-run contiguity (gap, duplicate, regression)
> is an alerting condition.

| type | `data` | emitted when |
| --- | --- | --- |
| `run.started` | mode, preset, model, backend, executor, ceiling | first thing written |
| `run.ended` | end_reason, items_done, items_total | one of two legal reasons |
| `interpret.completed` | mode, disposition, acceptance_count | SPEC.md written |
| `plan.frozen` | item_count, commit_sha | checklist loaded and frozen |
| `plan.refused` | attempts, problems, refusals | freeze refused every attempt; no checklist froze and the run did not start |
| `item.state_changed` | from, to, reason | every transition, no exceptions |

> **Amendment, 2026-08-02 (parallel build items).** `item.state_changed`
> carries a fourth key, `landing`, on the `verifying` to `failed` edge of an
> item that failed at a parallel batch's landing barrier
> (`PARALLEL-BUILD.md` stage 2). The row above is left as it stood, the same
> form the `verify.amended` and `run.started` notes use. `landing` is
> `{phase, files, detail}`: `phase` is `apply` when the item's diff would not
> apply to a run root a sibling had already moved, and `verify` when it applied
> cleanly and the item's own verify then failed. The two are kept apart and not
> both called conflict, because a post-apply verify failure may equally be an
> ordinary defect and nothing in the tree distinguishes them. `files` are the
> paths `git apply` named, and is empty for the `verify` phase. The key is
> absent on a serial run's *verify*-phase failures, because a verify failing
> after a clean apply is indistinguishable from an ordinary defect unless the
> run was concurrent. It is present on an `apply`-phase failure whether or not
> the run was parallel: an apply cannot be refused unless the run root moved,
> which is a real and recordable event with or without a sibling. Run
> `r_136b30b1ef70` is the case, serial with zero parallel build items and one
> recorded `apply` conflict on `i_6713d33345d5`. *(Corrected 2026-08-03: the
> original sentence said the key is absent on a serial run's failures without
> qualification, which held for one half of the field and not the other.)* It
> rides an existing type for the same reason those did: the `type` CHECK is
> generated from `db.EVENT_TYPES` and adding to it is a migration.
> `progress.landing_failures` is the consumer and reports the count per run.

> **Amendment, 2026-12-07 (the repair step; no new type).** `item.state_changed`
> carries one more optional key, `repair`, and admits one more edge,
> `verifying` to `running`. The row above is left as it stood. No event type
> was added and so no event-table rebuild was needed (the form `landing` and
> `stopped` take, and for their reason): a repair is two transitions this type
> already records, and the step itself reports through `step.model` with
> `step: "REPAIR"` like any other step.
>
> `repair` is present only on the edges of an attempt that took a repair step
> after a failed verify (SPEC.md §3's amendment of the same date;
> `plimsoll/repair.py`), so its presence is what a reader matches on. It is
> always `{round, limit, phase}`: which repair of the attempt this is, the
> run's bound (`run.max_repairs`), and one of the phases below, plus what the
> phase adds.
>
> | edge | `phase` | also carries |
> | --- | --- | --- |
> | `verifying` to `running` | `started` | `verify_cmd_id`, `command`, `exit_code` of the verify that failed; `passed` and `not_run`, lists of verify ids |
> | `running` to `verifying` | `finished` | `files` (the paths the step changed, at most 20) and `files_total` |
> | `running` to `verifying` | `abandoned`, `refused`, `unchanged`, `conflicted` | `detail`, one sentence. The step did not end in a second verify |
> | `verifying` to `done` | `passed` | nothing. The tick was earned on the verify after the repair |
> | `verifying` to `failed` | `failed`, or the phase the step ended in | `detail` when the phase has one, and `note`: what the repair step itself reported, cut to 2000 characters, absent when the step never produced an answer |
>
> The four phases in the third row are the ways a repair comes to nothing
> without being verified again. `abandoned`: the step did not run to an
> answer of its own (transport exhausted, credential refused, an empty reply
> twice, a path outside its worktree, a delegate that could not be run or was
> stopped by the harness) or the §5 item ceiling tripped during it.
> `refused`: the item's live verify commands changed during the step, which
> is the one step that may not amend them. `unchanged`: the step changed
> nothing, and the same commands are not run over the same tree for a
> different answer. `conflicted`: the step's changes could not be put into
> the run root, neither as the repair's own patch nor by landing the worktree
> again whole. In each case the `failed` edge that follows carries the same
> phase.
>
> **The attempt's `error` is the failed verify's own sentence and nothing
> else**, with or without a repair. What became of the repair is this key and
> only this key. The first version appended it to the error text, which broke
> `verify.suspect`: that heuristic reads identical error text across attempts,
> and two attempts that failed one check stopped reading as identical the
> moment their repairs ended differently.
>
> **`note` is why the key is on the `failed` edge at all.** A repair step that
> concludes the check itself is wrong is told to change nothing and say so.
> The retry is the session that is offered the correction path, so
> `attempt._prior_attempt` reads `detail` and `note` back off this edge and
> the retry's prompt carries both, fenced and labelled as that step's own
> account.
>
> An attempt that parks or is paused after a repair (exit 2 on the second
> verify, a gate anomaly, the item ceiling, a pause) ends on an edge that does
> not carry the key; the `started` and `finished` edges before it do.
> `progress.repair_line` is the consumer and reports, per run, the repair
> steps taken, the attempts that then verified and the attempts that fell
> back.
| `item.claimed` / `item.reclaimed` | claim_id, prior_heartbeat_at | claim taken / stale claim recovered |
| `attempt.started` / `attempt.ended` | seq, outcome, wall_ms, cost_usd | per attempt |
| `verify.ran` | command, exit_code, assertion_count, tree_sha | every execution, pass or fail |
| `receipt.written` | receipt_id, verify_cmd_id | a tick is earned |
| `commit.made` | sha, item_id, files, insertions, deletions | per item |

> **Amendment, 2026-08-04 (`commit.made.span`).** The row above stands as
> written for every ordinary landing, byte for byte, and gains one optional key.
> No new event type and so no event-table rebuild: the `type` CHECK is generated
> from `db.EVENT_TYPES` and this needed nothing from it.
>
> `span` is present only when something other than the harness committed in the
> run root during the item's landing and the run's `run.on_foreign_commit` (§1's
> amendment of the same date, schema v25) was `record`. It is
> `{from, commits}`: `from` is the `HEAD` the landing started at, and `commits`
> is one `{sha, author, subject}` per commit that appeared in the span and is
> not the harness's own.
>
> **When it is present, the three existing numbers change meaning, and that is
> the point.** `files`, `insertions` and `deletions` are then measured across
> `from..HEAD` as a single diff rather than off the harness's commit alone.
> Without that, the lenient setting would be indefensible: the intruder stages
> the item's diff, so `repo.commit_item` is left committing whatever was not
> staged, and the event would report an item that rewrote a module as having
> changed a log file. The tree is right and the record would be wrong, which is
> the failure this project calls an instrument that lies, and it has shipped
> five of those and fixed each one afterwards. A single diff across the span,
> not a sum of per-commit stats, so a file two commits both touched counts once.
>
> `sha` stays the harness's own commit either way. It is the tip, it is what a
> reader checks out to see the item's result, and it is the commit `audit.py`'s
> per-item window and SPEC.md §9's "one item, one commit" are about. What
> changed is not which commit is the item's; it is that the item's history is no
> longer only that commit, and the event now says so.
>
> Absent rather than empty on an ordinary landing, deliberately: a key present
> on every item cannot mean "something happened here". Under
> `on_foreign_commit='refuse'` no `commit.made` is emitted at all, because no
> commit was made.

| `blocked.raised` / `blocked.cleared` | block_kind, reason, owed | park and unpark |
| `finding.recorded` | status, claim, supersedes (when correcting) | established or ruled out |
| `assumption.recorded` | ambiguity, choice, reversal_cost | a decision was made for you |
| `stall.detected` | window, items_since_result, tried | §3's stall signal |
| `run.exhausted` | items_done, items_total, blocked, waiting_on_blocked | the queue has nothing runnable and will not, unaided |
| `verify.amended` | verify_cmd_id, supersedes, justified_by, command | a verify the run proved wrong was replaced |
| `ceiling.alert` | unit, value, multiple | at each multiple, not once |
| `transport.retry` | condition, action, model_before, model_after | rate limit, overflow, failover |
| `pricing.unknown_model` | model, prompt_tokens, completion_tokens | metering backend, model absent from its price table; cost stays NULL |
| `audit.ran` | findings_count, findings, window, mode | DOC AUDIT, **including when it found nothing** |
| `scope.exceeded` | item_id, patterns, files | staged footprint fell outside the item's declared scope. Advisory, emitted after `commit.made`, never blocking |
| `loop.heartbeat` | pid | loop liveness, at startup and every control poll — including the per-step hook inside a long item. A stale beat means **dead, not quiet** |
| `watcher.heartbeat` | pid | watcher liveness; its absence is an alert |
| `verify.suspect` | reason, error | every attempt failed identically — the *verify* may be the culprit, not the work |
| `acceptance.ran` | criterion, command, exit_code, ran, shell, ran_at, output_tail, output_truncated | one of the run's acceptance criteria executed at its ending, pass or fail |
| `memory.contradicted` | probe, was, now | this run's observation of a probe differs from the newest prior observation of it |
| `growth.turn` | round, cost_usd, model, grew, reason | one billed call to `plan.consider_growth`'s backend, whether or not it grew the frontier |
| `acceptance.baseline` | criterion, command, exit_code, ran, shell, ran_at, output_tail, output_truncated, criterion_id, phase | one acceptance criterion executed at freeze, before any item has done work |
| `acceptance.amended` | criterion_id, supersedes, criterion, command, superseded_command, justified_by, negative_control, negative_control_exit, replacement_exit, after_run_ended, amended_at | an acceptance criterion the run proved wrong was replaced |
| `acceptance.rechecked` | criteria, passed, verified, shell, failed, unrunnable, would_be, amendments, rechecked_at | the corrected criteria were executed again; `run.end_reason` is **not** moved by this |
| `step.model` | step, model_requested, model_served, input_tokens, output_tokens, cost_usd | which model produced one step of one item |
| `verify.shadowed` | item_id, verify_cmd_id, command, module, path, authored_by | a verify's `python -m NAME` resolved to a file **inside the run root**. Detection only, never a refusal |
| `memo.recorded` | scope, kind, key | one memo row inserted (`plimsoll memo`, the only write surface) |
| `step.quiet` | step, signal, quiet_s, threshold_s, tool, tool_input, tool_running_s, stream_events | a delegate step that is **still running** has stopped showing progress. An alert, never a decision |
| `step.stopped` | step, kind, reason, quiet_s, elapsed_s, tool, usage_partial, input_tokens, output_tokens, reaped | the harness ended a step from outside |

> **Amendment, 2026-12-06 (schema v31).** `step.quiet` and `step.stopped` are
> new and are the two rows directly above. Until them the stream could not see
> inside a step at all: between two step boundaries it carried
> `loop.heartbeat` and nothing else. Run `r_21c46b3f3730` is the bill. Two
> EXECUTE steps (`i_0b0fb45de95e`, `i_f1bd31daf757`) were killed at exactly
> 3600 s while working, and the only trace was a `step.model` with no model in
> it followed by `item.state_changed ... reason: EXECUTE finished`. A PREPARE
> sat fifteen minutes inside one foreground command and the stream said
> nothing, because it had nothing it could say. `plimsoll/supervise.py` reads
> the delegate's own output as a stream now, and these are what it reports.
>
> `step.quiet` is rule 1's event for a condition that is otherwise invisible
> ("every alerting condition has an event"). `signal` is `silence` (no stream
> event for `threshold_s`, with no tool call in flight) or `tool_call` (one
> call in flight for `threshold_s`; `tool` is its name, `tool_input` one
> clipped line of its input, `tool_running_s` its age). The step is running
> when this is emitted and nothing is done to it. At most
> `supervise.QUIET_ALERTS_PER_STEP` per step. The watcher raises `QUIET` on
> it, once per event.
>
> `step.stopped` says the harness ended the step. `kind` is `no_progress`
> (nothing on the stream for `supervise.NO_PROGRESS_STOP_S`), `tool_call` (one
> call in flight that long) or `backstop` (`supervise.STEP_BACKSTOP_S` of wall
> clock); `reason` is the sentence. `tool` is `{name, input}` for the call in
> flight, or null. `input_tokens` and `output_tokens` are what the stream had
> shown, NULL if it had shown none, and `usage_partial` says whether they are
> a floor. `reaped` is how many processes the step had left running, which
> were killed before the event was written. Emitted by
> `attempt.ItemAttempt.step_done`, beside `step.model` and for that event's
> reason: it is the one funnel every executor's result passes through. The
> watcher raises `STOPPED` on it.
>
> Two keys on existing types came with them, both present only when they
> apply, so a reader matches on presence (rule 3, and the form `landing`
> takes):
>
> - `step.model` gains `usage_partial: true` when its token counts are a
>   stream's running total and not the CLI's own closing report. `cost_usd` is
>   NULL beside it, because the CLI prices a session only in that report. This
>   closes the last sentence of the first 2026-12-06 amendment further down:
>   the usage of a stopped step is no longer lost, it is a floor and is
>   labelled as one. NULL tokens still mean what that amendment says, and now
>   occur only for a step that ended before its first reply.
> - `item.state_changed` gains `stopped`, a list of `{step, kind, reason}`,
>   on every edge an attempt takes after one of its steps was stopped:
>   `running` to `verifying`, and then `verifying` to `done` or to `failed`.
>   On the first of those the `reason` no longer reads `EXECUTE finished`
>   either. **A tick that carries `stopped` was earned the way every tick is**,
>   by receipts against the committed tree; what the key records is that the
>   agent was cut off before it could say it was finished, so the verify
>   commands are the only thing that did. Whether such a tick should be
>   allowed at all was considered and kept: refusing it would discard work a
>   receipt attests to, on the strength of what a model did not get to say.
>
> No table and no column. `_DDL_V31` is `_DDL_V8`, the event-table rebuild
> every new type has paid.

> **Amendment, 2026-08-09 (schema v30).** `memo.recorded` is new and is the
> row directly above. It closes the open question `record_memo`'s docstring
> carried from v22 and the review feedback of 2026-08-08 called out (item 7):
> every other durable write emits an event, and a memo was invisible to the
> stream a watcher audits. The v22 decision was scoping, not principle (the
> operator's brief covered the one type the memory design called for,
> `memory.contradicted`), so this is the deferred half arriving rather than a
> reversal.
>
> Carries `{scope, kind, key}`: the identity, not the body. The stream says a
> durable belief was recorded and which one; the `memo` row holds the words,
> exactly as `finding.recorded` carries `{status, claim}` and leaves the
> evidence on the row. Emitted by `memory.record_memo` after the insert's own
> transaction, `finding.recorded`'s pattern.
>
> `stall`'s definition of a result deliberately remains `finding.recorded`
> alone. A memo records a decision or a convention, not progress toward the
> goal, and a loop that could quiet the stall detector by narrating its
> beliefs would be the self-grading loophole one level down.

> **Amendment, 2026-08-05 (schema v26).** `step.model` is new and is the row
> directly above, and it is `attempt.model` / `attempt.model_served`'s
> intent-versus-observation split moved one level down, for the reason that
> split was made in v10: a model silently resolving elsewhere must leave a
> trace in the column whose whole purpose is making runs comparable.
>
> Both existing columns are per *attempt*, and an attempt is PREPARE, EXECUTE
> and COMMIT. Once `plimsoll run --step-model` can point one of those steps at
> a cheaper model (`plimsoll/tiering.py`), "which model did this attempt use"
> has more than one true answer and `attempt.model_served` can only hold the
> comma-separated list of them, which says *that* two models ran and never
> *which one ran which step*. This event is that missing fact, and without it
> a tiered run and an untiered one produce bills that cannot be compared,
> which is the whole reason for offering tiering at all.
>
> Emitted once per step by `attempt.ItemAttempt.step_done`, not by the
> executors. That placement is the point: `step_done` is the one funnel every
> executor's result already passes through, so an executor added later reports
> which model ran without anyone remembering to wire it: the failure mode
> LATER.md calls "unreachable machinery, not broken machinery", arriving at a
> new call site. `StepResult` carries `step` and `model_requested` to make that
> possible; both default to blank, and a result naming no step emits nothing,
> so a caller-supplied `StepResult` in a unit test is not required to.
>
> `model_served` is NULL where the route reported no model, never backfilled
> from intent, on the same rule `attempt.model_served` follows: a guess that
> agrees with the request erases the only signal a substitution could produce.
> `cost_usd` is NULL on a subscription route, where the dollars are notional.
> 0.0 would be a lie, as everywhere else in this schema.
>
> **Amendment, 2026-12-06 (no schema change).** `input_tokens` and
> `output_tokens` follow the rule the paragraph above gives the other two
> fields: NULL where the route reported no usage at all, never 0. They were
> written as a sum, and an empty sum is 0. Run `r_21c46b3f3730`, item
> `i_0b0fb45de95e`: `step.model` for EXECUTE read `model_served: null,
> input_tokens: 0, output_tokens: 0, cost_usd: null`, stamped
> `10:00:09.663Z` against PREPARE's `09:00:09.534Z`, which is
> `executor.DELEGATE_STEP_TIMEOUT_S` (3600 s) to the tenth of a second. The
> session was killed, `claude -p --output-format json` prints its one report
> at exit, and an hour of work was recorded as a measurement of zero tokens.
> `attempt.input_tokens` and `attempt.output_tokens` take the same rule
> (`attempt._reported_tokens`): NULL when no step reported. Where some steps
> reported and one did not, the attempt's tokens and `cost_usd` are a floor,
> and the `step.model` event with NULL tokens is what says so. The usage
> itself is still lost; `docs/LATER.md` holds what would recover it.

> **Amendment, 2026-08-04 (schema v23, ROADMAP item 6).** `growth.turn` is
> new and is the row directly above. `plan.consider_growth` makes a real
> model call (`Turn.send()`) every growth round, and until this migration the
> cost went nowhere: `bounds.run_spend_usd` summed `attempt.cost_usd` only, so
> SPEC.md §5's own dollar ceiling could not see what growth spent, and
> neither could an operator reading `progress`.
>
> Fired once per call, after `turn.send()` returns, whichever of the six ways
> `_decide_growth` resolves it: no `emit_growth` call, `goal_reached`, a
> restated item, `grow_frontier` refusing the proposal (a ruled-out
> statement, or any of the five §2 validations), or a real grow. `grew` is
> `false` on the first four and `true` on the last; `reason` carries the same
> sentence `GrowthDecision.declined` does, or is `null` when it grew.
>
> Never fired for the refusals that precede `turn.send()` in
> `consider_growth`: a preset withholding `auto_grow`, no planner backend
> configured, the round cap already reached, or nothing established/ruled out
> to grow from. None of those cost anything, so none of them have anything to
> record, the same discipline `memory.contradicted` follows for an
> unchanged observation.
>
> Not folded onto `plan.frozen`, on the ground `memory.contradicted` already
> established for declining a host on an existing type: most of what this
> records is a call that did *not* grow the frontier, and `plan.frozen`
> asserts a freeze happened, which four of the five outcomes here did not.
> Riding it would mean an event whose own name is false on most of the paths
> that spend money.
>
> `bounds.run_spend_usd` reads `attempt.cost_usd` by `SUM` in SQL as before,
> and now also reads every `growth.turn` event for the run and sums their
> `cost_usd` in Python (there is no per-run index on event `type` narrow
> enough to make a second SQL aggregate worth the query planner's attention
> at today's event volumes), added together. The `None`-means-nothing-metered
> rule is preserved across both sources: the result is `None` only when
> neither an attempt nor a growth turn recorded a real cost, never when one
> source has data and the other does not.

> **Amendment, 2026-08-04 (a wrong acceptance criterion, corrected, schema
> v24).** Three rows are new and are the last three above; every existing row
> is left as it stood, and **§1 gains no table and no column**, which is this
> amendment's first decision rather than an omission from it.
>
> Run `r_43aca2c63ab3` built all eight of its items, ran 114 of its own tests
> green, and was recorded `goal_unverified` by one criterion of sixteen whose
> command walked the `ast` for `ImportFrom` nodes only. The file it judged
> uses four plain `import rpg_core.quests as quests` statements, so the check
> printed `cross-system imports: none` and then `persistence does not import
> all four systems: ['dialogue', 'economy', 'factions', 'quests']`. The code
> was right and the check was wrong, and nothing could say so: an acceptance
> criterion had none of a verify's four protections (a required negative
> control, a parse check at freeze, a restriction on what it may assert, and
> `plimsoll amend-verify`). This is `docs/LATER.md`'s "A frozen verify that is
> wrong has no correction path" one level up, and its resolution is the shape
> followed here.
>
> **Where the criteria live is unchanged, and that is the point.** They are
> the `acceptance` key on `interpret.completed`, per the 2026-08-03 amendment
> above, and that event still says exactly what INTERPRET said. An
> `acceptance.amended` event says what was later established about one of
> them, and `interpret.recorded_acceptance` folds the amendments over the base
> list in `seq` order, so every reader of the criteria sees the corrected set
> and nothing downstream has to remember to ask a second question. The pattern
> is `finding.supersedes`, which is append-only for the same reason: the
> superseded statement survives in full and the live view skips it. A
> `acceptance_criterion` table with a `supersedes` column would have bought an
> index nothing needs, a freeze trigger nothing fires, and a second home for a
> value that would then have to be kept in step with the event that is still
> the record of what INTERPRET said.
>
> Identity is derived, never stored and never model-chosen:
> `interpret.criterion_id(run_id, ordinal)` gives the *n*-th recorded
> criterion an `a_<12 hex>` id and `amended_criterion_id(run_id, seq)` gives
> the *n*-th correction one. Derived, so every run in every existing database
> already has ids; naming a slot rather than a string, so "this criterion was
> amended" and "this criterion failed" are statements about the same thing. A
> replacement takes a new id rather than inheriting the one it supersedes, so
> a second correction must name the heir, which is `amend.verify_id`'s rule.
>
> `acceptance.amended` is written only by `amend.amend_acceptance`, whose gate
> is `amend_verify`'s plus one. Same: an **established** finding of this run
> naming the criterion by id, and a **negative control executed before the
> event is written**: it must exit non-zero and neither side may return 126
> or 127. One more: the criterion must have executed at this run's **ending**
> (`acceptance.ran` with `phase: "ending"`, which a missing `phase` reads as,
> since every such event before v24 was one) and **not passed**. A verify
> earns its door by parking an item; a criterion parks nothing, so the
> equivalent is asked of the stream. Without it this gate would be strictly
> cheaper than the verify gate, and what it would be cheaper about is a
> criterion nobody has evidence against: the door used to delete an
> inconvenient check. `criterion` on the payload is carried forward from the
> superseded entry and is not a parameter anywhere: only the command is
> replaceable, because an agent able to restate what it is judged on can pass
> any run.
>
> `acceptance.rechecked` is the answer to what a correction after the end
> means. **`run.end_reason` is not moved by it**, here or anywhere: the run
> earned that verdict from those criteria against that tree, and it remains a
> true statement about a moment that existed. This is `amend.unpark`'s rule at
> the run level and the precedent is exact: the amendment is legal after the
> end, the transition it would cause is refused, and the correction lands
> beside the original as a later dated statement. The payload is
> `AcceptanceVerdict.summary()` plus `would_be` (the `end_reason` the
> corrected criteria would have earned) and `amendments` (how many criteria
> this run has had corrected), so "16 of 16" read months later cannot be
> mistaken for what the run originally claimed. `plimsoll progress` renders
> the recheck and the run row's own verdict together, never one without the
> other. Per-criterion detail lands as `acceptance.ran` with
> `phase: "recheck"`.
>
> `acceptance.baseline` is the cheap prevention shipped alongside: the same
> criteria executed once at freeze, before any item has done work, bounded by
> `interpret.FREEZE_TIMEOUT_S` (60s) rather than the ending's 600. On a
> `create` run a criterion that *passes* here has asserted nothing about the
> work, which is SPEC.md §3 rule 3's negative control asked of the run's own
> goal; the ids of those criteria reach the ending as `passed_at_freeze` on
> `run.ended`'s `acceptance` key, are printed at the terminal, and are
> rendered by `plimsoll progress` directly under the verdict they qualify
> (`progress._freeze_pass_lines`, joined to the criterion text on
> `acceptance.baseline`). The terminal alone was not enough: a detached run's
> operator never sees it, and detached is the normal way to run. It is
> **never a refusal**: on an `adopt` or `extend` run against an existing tree
> passing at freeze is the ordinary case. It is a separate type rather than
> `acceptance.ran` because that type's declared meaning is the execution that
> decides the verdict and its readers count it as that. It would **not** have
> caught the defect above, which fails at freeze correctly and at the end
> incorrectly; fail-then-fail does not separate a wrong check from an unmet
> goal.
>
> `acceptance.ran` gains two keys and the row above is left as it stood:
> `criterion_id`, and `phase` (`"ending"` or `"recheck"`). `run.ended`'s
> `acceptance` key gains `criterion_id` on each `failed`/`unrunnable` entry
> (an operator told which criterion failed but not what to name it has been
> sent to grep the stream), and `passed_at_freeze` when, and only when, there
> is something to report.

> **Amendment, 2026-08-05 (`vacuous`: a freeze pass leaves the verdict).** The
> `acceptance.baseline` paragraph above stands as written and is joined by
> this. **No table, no column and no schema version**: one key on one payload,
> derived at the ending from rows that already exist.
>
> `passed_at_freeze` recorded the qualification and left the arithmetic alone,
> and that turned out not to be enough. Run `r_82a8ccd47e77` ended
> `goal_verified` on `passed: 22, failed: [], unrunnable: []` with six of the
> 22 in `passed_at_freeze`; the clearest of the six said in its own text that
> the thing it was for was "not commandable in this environment" and commanded
> a dummy SDL surface that exits 0 against an empty directory. A footnote under
> a number does not change the number.
>
> So `run.ended`'s `acceptance` key gains `vacuous`, and `criteria` and
> `passed` are now the **counted** criteria rather than every recorded one. A
> discounted criterion leaves both sides of the fraction; the recorded total is
> `criteria + len(vacuous)` rather than a fourth number to keep in step.
> `vacuous` carries `criterion`, `command` and `criterion_id` per entry, is
> absent when empty (the `failed`/`unrunnable` rule), and each entry is still
> executed, still one `acceptance.baseline` and one `acceptance.ran`, and still
> amendable by id. `passed_at_freeze` is unchanged and is still written on
> every disposition.
>
> The rule is `lifecycle.discount_vacuous` and it is keyed on **`run
> .disposition`**, which is the only reason it is safe. (Superseded the next
> day: the disposition is now one of two conditions, and the amendment for
> `probed` below is the current rule.) On `create` a criterion
> that passed at freeze and passes again at the ending is discounted; on
> `adopt` and `extend` nothing is, because those runs are pointed at a tree
> that already holds work, passing at freeze is the ordinary case there, and
> discounting would empty the verdict of most of its content and turn a
> genuinely verified run vacuous. A criterion that passed at freeze and
> **failed** at the ending is never discounted on any disposition: that is the
> run breaking something it was handed, and this can only ever remove evidence
> *for* the goal. An amended criterion has a new id and no baseline, so it is
> counted, which is right: it was never run against the unbuilt tree.
>
> `AcceptanceVerdict.verified` is false when a run recorded criteria and every
> one of them was discounted. That is not the no-criteria case, which falls
> back to `mode` and lets a closed run end `goal_verified`; a run that had
> criteria, ran them, and is left with nothing that says anything about what it
> built ends `goal_unverified` and says so at the terminal and under `plimsoll
> progress`.

> **Amendment, 2026-08-05 (`verify.shadowed`, schema v27).** One row is new
> and is the last in the table above; every existing row is left as it stood.
> The migration is v8's event-table rebuild and nothing else, because the
> registry's CHECK is what the change is.
>
> Every verify in run `r_82a8ccd47e77` was `./.venv/bin/python -m pytest`.
> `-m` puts the working directory first on `sys.path`, so all 24 of them
> executed `pytest.py` **in the repository root, written by the run itself** as
> a stand-in (the pinned interpreter carried only pip and pygame and the prompt
> forbade installing more). It was fine: the shim delegates to real pytest when
> importable, and mutating `_move_entity` to return early failed 72 of 114
> tests. But every tick rested on an oracle one of the run's own items authored,
> the harness could not tell, and nothing recorded it.
>
> Emitted by `verify.record_shadowed_modules` immediately before each verify
> executes, one event per module per execution: a retry that resolves the same
> shim is a second tick standing on it. `authored_by` is the diagnosis: this
> run's commit that introduced the file, `"uncommitted"` for one no commit has
> taken yet, or null when the file predates the run, which is the ordinary case
> for a project that ships its own runner. `plimsoll progress` groups them by
> module and counts the executions.
>
> **Detection, never a refusal**, and this is not a placeholder for one. A
> project's own test runner at its root is a normal thing to have and an item's
> tests are agent-authored in any case, so the same mechanism that refused this
> would refuse the legitimate case in the same words. It is not
> `verify.suspect`, which fires only after every attempt has failed identically;
> this fires on the run that passed, which is the one nobody looks at.
>
> Only `-m`. A script path names the file it runs, so nothing is hidden; a bare
> `pytest` off `PATH` is a different mechanism and has not been observed. The
> parse is `shlex` plus "some token since the last command separator is an
> interpreter", which reads that run's whole corpus correctly and rejects
> `grep -m 1`, `sort -m` and `uname -m`. It does not see inside a nested
> `sh -c '...'`; an instrument silent on an unusual case is worth more than one
> that guesses.

> **Amendment, 2026-08-03 (the run's ending is earned).** Three rows change
> together, and the rows above are left as they stood.
>
> `acceptance.ran` is new (schema v21) and is the row directly above. One event
> per criterion, emitted by `interpret.run_acceptance` at the point the run
> would otherwise end, carrying no `item_id`: the goal is nobody's item. `ran`
> is false exactly when the command never executed, and `exit_code` is then
> null and `output_tail` holds the shell's own parse complaint. The two are
> kept apart because "this criterion failed" and "this criterion could not be
> attempted" are different diagnoses, and reporting the second as the first
> sends an operator to look at their own work for a defect in ours. It carries
> no duration, as `verify.ran` carries none: an item's timings live on its
> receipt, and a wall-clock reading in a payload makes two identical runs
> produce two different streams.
>
> `interpret.completed` is **emitted**, for the first time. It was registered
> here from the beginning and written by no code, which is the same shape as
> the criteria themselves: designed, documented, reachable by nothing. Its
> three declared fields are unchanged and it gains two: `acceptance`, the list
> of `{criterion, command}` INTERPRET produced, and `gaps`, how many criteria
> were diverted for having no runnable command. `acceptance` is the
> load-bearing one. It is the store the ending reads back
> (`interpret.recorded_acceptance`), which is why the criteria are on an event
> and not in a column: they are written once, never updated, and needed at
> exactly one later moment. Reparsing `SPEC.md` instead would have failed on an
> `adopt` run, which writes no `SPEC.md` at all, and on a human-authored one,
> which need not use the harness's rendering. `shell` is the run's recorded
> verify shell, the binary the criteria were parsed with and will be executed
> by.
>
> `run.ended` gains `acceptance` on every ending reached through the queue:
> `{criteria, passed, verified, shell, failed, unrunnable}`. `verified` is null
> when no criteria were recorded, which is how a reader tells "checked and
> failed" from "nothing to check". `failed` and `unrunnable` name the criteria
> in full; passing criteria are counted and not listed, since the stream
> already has one `acceptance.ran` for each. The key is absent from an ending
> that is not a verdict on the goal: an operator's `stop` executes no criteria
> and claims nothing about them.

> **Amendment, 2026-08-04 (the memory store, schema v22).** `memory.contradicted`
> is new and is the row above the previous amendment; §1 gains three tables in
> the same migration (`probe`, `observation`, `memo` — see §1's own amendment).
> Fired by `plimsoll.memory.observe` whenever an `observation` it is about to
> write differs from the newest `observation` of the same `probe` already
> recorded in this database, which may belong to an earlier `run` row:
> `state.db` is rooted in the target repository, and a second `plimsoll run`
> invoked against the same directory shares it rather than starting a fresh
> one. An unchanged reading emits nothing — the event is a difference, not a
> heartbeat — which is the negative control notes/memory-design.md's own
> 2026-08-04 re-grounding flagged as the one thing its worked-up proof list
> left unwritten.
>
> Two call sites feed it (SPEC.md §6's re-probe-at-consequence rule, operator
> decision on notes/memory-design.md §9.5/9.7, narrowed from the design note's
> original three to the two the tree can actually reach): the toolchain
> preflight's park decision (`plimsoll/loop.py`, before an item is parked on a
> missing binary) and the `plimsoll finding` CLI path's `ruled_out` gate
> (`plimsoll/cli.py`, before an environmental obstruction is recorded — refused
> outright rather than merely flagged, if the re-probe finds the named
> capability present). Both, and the mandatory first-step-of-every-run probe of
> `plimsoll/environment.py`'s facts (`plimsoll/cli.py`'s `cmd_run`, alongside
> `_commit_preamble`), run under `run.verify_shell` (schema v20) — the same
> resolved-once-per-run shell a step's verify commands execute under, per the
> operator's resolution of notes/memory-design.md §9.9.
>
> Rides no existing type. The alternative — a key on `plan.frozen` the way
> open-run growth rides it, or on `item.state_changed` the way a landing
> failure does — was rejected: unlike those two, a contradiction is not a
> variant reading of an event that already exists for another reason, it is
> its own alerting condition with no natural host, and §3 rule 1 below is what
> a design without one would violate.
>
> **Deliberately not done, both recorded as open questions rather than silent
> gaps** (notes/memory-design.md's 2026-08-04 amendment to its own §9.10/9.11).
> No `finding` is auto-minted when this fires — `amend.py`'s door exists now,
> but a contradicted probe is not by itself an established finding, and which
> `assumption`/`memo` rows cited the contradicted probe is not tracked, so
> there is nothing yet to *point* a repair at even if one were wanted. And
> nothing renders this event under `progress` yet — an operator sees it in
> `.plimsoll/events.jsonl` and nowhere else, which is a gap this build leaves
> open rather than one it closes silently.

> **Amendment, 2026-08-02 (open-run growth).** `plan.frozen` also carries
> `growth` on an open run: `{round, added, statements, ledger_size}`, written by
> `plan.grow_frontier`. The frontier moving really is a freeze, since the added
> rows are frozen in the same transaction, and it rides on this type rather than
> one of its own because the `type` CHECK is generated from `db.EVENT_TYPES` and
> adding to it is a migration. A reader tells the two apart by the presence of
> the `growth` key: PLAN's own freeze has none. The round number is read back
> from these events, so this is also the counter that bounds growth, which is
> why a resume does not get a fresh budget. `run.ended` gains `growth` on an
> open run, `{rounds, declined}`, saying which bound stopped the frontier and
> why. `end_reason` is unchanged and still admits exactly two values.

`audit.ran` carries `findings` — the entries themselves, `{question, finding}` —
not just a count, because the audit's `BLOCKED.md` append is uncommitted until
the next item's commit sweeps it, and a retry's worktree reset reverts the file.
**The stream is the durable record; the file is a rendering that can be lost.**
`window` is the list of item ids audited; `mode` is `model` or `mechanical` —
with no backend to call, the audit degrades to the per-window `DEVLOG.md` grep
and says so, rather than presenting a thin check as a full one.

> **Amendment, 2026-08-02.** `verify.amended` carries three further keys, and
> the row above is left as it stood so the growth is legible. `--negative-control`
> is now required by `amend-verify`, and it is executed before the amendment is
> written: `negative_control_exit` and `replacement_exit` record what the two
> commands returned, without which nothing anywhere distinguishes an evidenced
> amendment from the paragraph it replaced. `after_run_ended` is true when the
> amendment corrects a run rather than being made by one, which is now legal
> and which a reader should not have to reconstruct from timestamps. The
> precedent is `finding.recorded` gaining `supersedes` the same way.

> **Amendment, 2026-08-02.** `plan.refused` is new (schema v17) and is the row
> added above; nothing else in the table changes. Freeze refuses a checklist on
> three judgements and `plan_until_accepted` re-asks PLAN up to
> `MAX_PLAN_ATTEMPTS` times, so an accepted checklist records its attempt
> history on `plan.frozen`. A checklist refused on *every* attempt froze
> nothing, so there was no `plan.frozen` to record it on, and the run died with
> a message on stderr and **no stream at all**: `run.started` belongs to the
> loop the run never reaches, `interpret.completed` is registered here and
> written by no code, so `.plimsoll/events.jsonl` did not exist and why the run
> stopped survived only in whatever terminal it was typed into. `attempts` is how many
> PLAN calls were made, `problems` is the final refusal (the one an operator
> acts on), `refusals` is every attempt's problems in order, because three
> refusals that repeat one problem and three that name nine are different
> diagnoses. The event is written by `plan.plan_until_accepted` immediately
> before the refusal is re-raised, so it cannot be a caller's to remember.
>
> Rule 1 below is why it exists and the awkward part is worth stating: PLAN
> runs in the foreground process, before `--detach` forks and before any
> watcher is started, so **nothing is listening at the moment this is
> written**. The event is still the right call. Rule 1 is about the record
> being *readable*, not about a listener being attached: `.plimsoll/events.jsonl`
> outlives the terminal, and the operator who returns to a directory containing
> a `.plimsoll/` and no `checklist.yaml` has, until now, no way to learn what
> happened without re-running the prompt. The stream is also the durable record
> the note on `audit.ran` above already insists on for the same reason.
>
> The watcher is deliberately **not** taught this type, and that is not an
> omission to fix later. `watcher.scan` alerts on conditions arising in a run
> it is supervising; a watcher is only ever started after the preamble
> succeeds (`cli._watch`, on the `--detach` hand-off), so a run that emits
> `plan.refused` is precisely a run that never gets one. A `PLAN_REFUSED`
> alert kind would be an arm of `scan` that no stream reaching `scan` can
> contain: unreachable machinery, which is this project's characteristic
> defect, and adding it would make the watcher's alert set a worse description
> of what it actually detects. If a future run ever plans from inside a
> supervised process, that is the change that earns the alert.

> **Amendment, 2026-08-02.** `run.started` carries an eighth key, `capacity`,
> and the row above is left as it stood so the growth is legible — the same
> form the `verify.amended` note uses, and the reason this is a note rather
> than a rewritten row. Kept a separate note from `plan.refused`'s above for
> the same reason the two are separate keys: they landed on the same day from
> different work and share nothing, and one note covering both would have a
> heading that describes neither.
>
> `capacity` is `capacity.Capacity.pinned()` — `memory_available_mb`,
> `memory_probe`, `cpus`, `cpu_probe`, `worker_memory_mb`,
> `worker_memory_measured`, `headroom_mb`. Both readings and both constants,
> because the reader's question is "was this run throttled" and a reading alone
> does not answer it: whether 2000 MiB was tight depends on what a worker was
> assumed to want and what was held back. `worker_memory_measured` is false
> today and says so in the record rather than only in a comment.
>
> It is the machine as probed at run start, recorded so a throttled run can be
> told apart afterwards from one that was not, and it is a record rather than
> an input: every narrowing decision re-probes (`capacity.affordable_workers`),
> so nothing downstream reads this key. It sits beside `ceiling` and is
> deliberately not one — a ceiling is spend the operator chose and bounds the
> run, capacity is the machine nobody chose and bounds nothing. Pinned exactly
> once by `lifecycle._emit_run_started_once`, so a resumed run keeps its first
> reading rather than gaining a second.

> **Amendment, 2026-08-06 (the worker estimate is measurable, schema v28).** The
> note above stands with one sentence retired and five keys added. Retired:
> "`worker_memory_measured` is false today". It is false on a run that measured
> nothing, which is every first run against a target and every run on a platform
> with no readable `/proc`, and true on a run whose reservation was computed
> from that target's own recorded delegate step subtrees (§1's
> `worker_footprint`, `capacity.worker_memory`). It is per run and it means
> exactly that.
>
> The `capacity` key therefore now carries `memory_available_mb`,
> `memory_probe`, `cpus`, `cpu_probe`, `worker_memory_mb`,
> `worker_memory_measured`, `worker_memory_source`,
> `worker_memory_observations`, `worker_memory_runs`, `worker_memory_p50_mb`,
> `worker_memory_p95_mb` and `headroom_mb`. The five new ones exist because
> "measured: false" answers a reader's first question and not the second:
> `_source` is the sentence saying which branch was taken and why, `_observations`
> and `_runs` are how much evidence there was, and the two percentiles are what
> that evidence said even on a run that did not reach the bar to use it. The
> three that describe an unmeasured run are truthful rather than absent:
> `0`, `0`, and `null` percentiles on a run with nothing recorded.
>
> `worker_memory_mb` is still not read by anything downstream, on the same rule
> the note above states. What the dispatch spends it re-derives from the same
> rows, excluding this run, so the pin and the arithmetic agree by construction
> rather than by one reading the other.

> **Amendment, 2026-08-05 (criteria that assert nothing).** `interpret.completed`
> gains one key and its `acceptance` entries gain one field. No table changes,
> so no migration and no schema version: both are additive JSON on an event
> nothing indexes.
>
> The measurement first, because it is the whole argument. Three runs froze 53
> acceptance criteria between them and 9 of those passed at freeze, before any
> item had done work: `r_96187080b710` 1 of 13, `r_4ee74497d0f8` 2 of 18,
> `r_82a8ccd47e77` 6 of 22. All three were `create` runs against empty
> directories, so each of those 9 was a criterion holding of nothing. They
> share a shape: **a criterion that quantifies over a set is vacuously true
> when the set is empty.** "no third-party import anywhere", "the sources
> compile cleanly", "no binary assets are committed" each glob a package that
> does not exist yet, match nothing, and exit 0. `acceptance.baseline` already
> saw every one of them and reported; reporting was not enough.
>
> `vacuous` is a list of `{criterion, command, reason, outcome}`, present only
> when there is something in it, the rule `passed_at_freeze` follows on
> `run.ended`, and for the same reason: a key that is `[]` on every healthy run
> is a key readers learn to skip. It is what makes `acceptance_count`
> reconcilable with what the model first wrote, months later and from the
> stream alone. `reason` names what was observed, never a policy: either the
> command's exit status cannot be non-zero (`interpret.unfalsifiable_reason`,
> a static read of the command, so it holds on every disposition) or the
> command exited 0 against the target directory before anything was built
> (`interpret._already_true`, which runs only where `_tree_is_unbuilt` says
> there was nothing to be right about). `outcome` is `withdrawn`, `unchanged`
> or `dropped`: whether the criterion was handed back to INTERPRET
> (`revise_acceptance`, offered once) and what came back.
>
> Each `acceptance` entry may carry `fails_today`, the model's own statement of
> why that command exits non-zero right now. Absent wherever it was not given,
> so a stream from a backend that predates the field is byte for byte the
> stream it was; `interpret.recorded_acceptance` reads `criterion` and
> `command` and is indifferent to the rest. It is recorded and not enforced,
> which is the honest description of it: a question the harness puts to the
> model and cannot check, whose worth is that answering it requires looking at
> today, and that when the probe contradicts the answer the contradiction is
> quotable back to its author.
>
> Nothing here moves `run.end_reason`, and the criteria a run is judged on are
> still exactly the `acceptance` list on this event. What changed is that a
> criterion which could never have been evidence is now kept off that list at
> the moment it is written, before `SPEC.md` exists and before a checklist is
> frozen, instead of being reported after the run it could not judge.

> **Amendment, 2026-08-06 (`probed`: the two mechanisms read one measurement).**
> `interpret.completed` gains a second key. No table, no column, no schema
> version: one boolean on an event nothing indexes.
>
> The emission-time probe and the verdict-time discount landed within a day of
> each other and disagreed on one case. The probe executes a run's criteria
> against the target directory when the model writes them, and declines to do so
> unless the run is `create` **and** the directory holds no work
> (`interpret.probes_the_tree`): `classify_decision` reads documentation, so a
> package with no README classifies `create`, and criteria written for it may
> perfectly well be true of the code already there. Dropping them would be the
> `adopt` defect reached by another road. `lifecycle.discount_vacuous` keyed on
> the disposition alone and dropped them anyway, so on that one case the
> mechanism that had measured the tree was overruled by the one that had not,
> in the direction that loses evidence.
>
> `probed` is that measurement, recorded where it is taken because it cannot be
> taken again: by the ending the tree is full of the run's own output.
> `lifecycle.discounts_vacuous` is now the single rule and reads it back, so the
> ending, the freeze-time terminal line and `plimsoll progress` all say the same
> thing about the same run.
>
> **Written on every disposition and in both states**, unlike `vacuous` above,
> and the difference is load-bearing. Absent means "this interpretation predates
> the measurement", which is a third answer and not a false: a resumed run, a
> database written before 2026-08-06, or any queue built without INTERPRET has
> no such key, and those fall back to the disposition-only rule they ended
> under. Read as false instead, the discount would silently stop firing on
> exactly the runs it was written for, `r_82a8ccd47e77` among them.
>
> **`freeze_baseline` still runs on a probed `create` run**, so those runs
> execute their criteria twice before item 1, each bounded by `FREEZE_TIMEOUT_S`.
> Kept, for three reasons. It is not the same tree: INTERPRET writes `SPEC.md`
> and `ASSUMPTIONS.md` and PLAN writes `checklist.yaml` in between, and a
> criterion true only because the *harness* wrote a file is as empty a pass as
> any and is one the probe cannot see. The probe does not fire at all on `adopt`,
> on `extend`, or on `create` against a tree holding code, so skipping the
> baseline on the fourth case would special-case the minority. And
> `acceptance.baseline` is the record `passed_at_freeze` reads, which the
> discount, `progress` and the terminal all stand on. The cost is bounded by
> that ceiling either way: on a probed run every surviving criterion has already
> been measured to exit non-zero inside a minute against a tree with nothing in
> it, so the worst case is that minute twice and not a full suite twice.

Three rules, each from a bug in the source notes:

1. **Every alerting condition has an event.** The watcher reads this file and
   the queue, nothing else. If a condition cannot be seen here it cannot be
   alerted on.
2. **A check that found nothing emits `found nothing`.** `audit.ran` with
   `findings_count: 0` is a required line, not an omission. Three monitoring
   bugs had one shape: *a check that reports nothing looks exactly like
   all-clear.*
3. **Match on fields, never on whole strings.** Consumers read `data.end_reason`,
   not a rendered message. `exited (cost budget reserve reached (...))` never
   equals `exited`, so exact-match against a status set fires never, silently,
   forever.

Every consumer of this file gets a negative-control test (§10): a deliberately
malformed or truncated stream that it must report on rather than treat as quiet.
