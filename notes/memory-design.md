# Memory invalidation — worked up against SPEC.md §6

Design notes, 2026-07-29. §6 is five bullets and a diagnosis; this is the
shape they imply once you look at what is already built and where the failure
can still get in. Nothing here is implemented. `SPEC.md` is the design
document, so the §6 amendments at the end are proposals, not applied edits.

The target to beat is one number: **~$77** of fractal's $272.75, spent
building substitutes for a command it could by then have run.

> **Re-grounded, 2026-08-04.** Everything above and below this line is the
> 2026-07-29 text (`c1298b7`), left as written. The tree it was written against
> no longer exists in several load-bearing places, so dated notes now sit beside
> the claims that moved. Nothing has been deleted and no design decision has
> been revisited: where the reasoning behind a claim no longer applies, the
> question is restated in §9 rather than answered.
>
> What changed under it, in one paragraph. The package was renamed
> `build_harness` → `plimsoll` (`7085874`, 2026-08-01), so every module path in
> this note is wrong by a directory name. The schema went from v9 to v21
> (`plimsoll/db.py:31`; it was `SCHEMA_VERSION = 9` at `c1298b7`), and from ten
> tables to twelve: `devlog` at v18 and `item_assembly` at v19. `loop.py` was
> split across eight modules (`926f5ce`, D15), so `PinnedContext` and the step
> payload are now `plimsoll/payload.py` and the tools a step may call are
> `plimsoll/step_tools.py`. Items gained a per-item git worktree for a work
> phase and a landing in the run root (`plimsoll/repo.py:431`,
> `plimsoll/loop.py:75-76`). Documents gained assembly from per-item fragments
> (`plimsoll/assembly.py`, `f533914`). And the freeze gained its one door
> (`plimsoll/amend.py`, `58d02af`, 2026-08-01), which closes a question §4.5
> below records as open.
>
> The two numbers this note is aimed at, ~$77 and $272.75, are unchanged:
> `notes/fractal-assessment.md:24`, `:43` and `:157`.
>
> The single most important finding of the re-grounding is in §2's amendment:
> **the shape this design proposes has since been built twice, for two other
> fact classes, and not for the environment.** See "Already built, and it is the
> shape §4 asks for" below.

---

## 1. The failure has three routes, not one

§6 and the assessment both describe the Docker incident as a caching failure.
It is worth separating the routes, because they need different defences and
only one of them is closed today.

**R1 — the record went stale.** A fact is stored, time passes, the world
changes, the record is trusted. Closed by mandatory re-probe.

**R2 — the fact was misfiled at write time.** A volatile fact enters the
durable class and no re-probe rule ever touches it again. This is what
fractal actually did: it did not store `docker: absent` and let it age, it
wrote *"Do not re-derive this each iteration, and do not try to install
Docker."* That is decision-shaped prose — an instruction, not an observation
— and it was correct to keep an instruction durably. The error was that the
instruction had a mutable fact welded into it. **A TTL would not have helped**,
because nothing about the entry marked it as expiring.

**R3 — the fact is embedded in a frozen artifact.** Not fixed by either of
the above, and this is the one the harness has now (§3 below).

R1 is closed. R2 and R3 are open, and R2 is the one that cost the money.

> **Amendment, 2026-08-04.** The three-route split still holds and each verdict
> is still the tree's.
>
> **R1 stays closed**, by the same mechanism and in the same words:
> `plimsoll/environment.py:16-18` says the module "holds no cache at all, which
> is the cheapest possible way to satisfy that rule. The durable/volatile
> *store* is still unbuilt", and `plimsoll/environment.py:143-144` is
> `def probe()` with the docstring *"Observe the environment fresh. No cache, by
> design (§6)."*
>
> **R2 stays open.** There is still no store, so there is still nothing at
> write time to misfile a fact into. `ls plimsoll/` has 47 modules and none of
> them is a memory module.
>
> **R3 stays open and got one degree worse**, in a way §3 could not have
> foreseen. A build item's PREPARE and EXECUTE now run in a per-item git
> worktree seeded to match the real tree (`plimsoll/repo.py:431-432`: *"A
> worktree for this item's work phase, seeded to match the real tree"*), so the
> frozen `## Environment` block is copied into every work phase rather than
> merely being present in one tree. The freeze now propagates.

---

## 2. What is already built, and it is more than §6's status implies

`build_harness/environment.py` is the volatile half done the cheapest
possible way: **it holds no cache at all.** It probes `git, node, npm, cargo,
go, docker, make` plus the OS and interpreter, every `Fact` carries the
command that re-derives it, and absence is a fact rather than an error. R1
cannot recur through this module because there is nothing to go stale.

`interpret.py` already carries the structural precedent the durable store
needs. INTERPRET's `emit_spec` tool declares:

```python
"environment": {"type": "array", "items": {
    "type": "object", "required": ["fact", "probe"], ...}}
```

An environment entry **cannot be emitted without the command that re-derives
it.** That is the §6 rule enforced at the tool boundary rather than asked for
in a prompt, and it is the model the rest of this design copies.

So the gap is not "memory is unbuilt." It is: the durable side has no store,
nothing enforces the split at write time, and the observations that *are*
taken fresh reach the loop by a route that re-freezes them.

> **Correction, 2026-08-04 (paths).** `build_harness/environment.py` is
> `plimsoll/environment.py` (`7085874`, "Name it: plimsoll"). Its content is
> unchanged in every respect this section relies on: the binary list is still
> `git, node, npm, cargo, go, docker, make` (`plimsoll/environment.py:56`), the
> OS and interpreter are still probed (`:153-159`), every `Fact` still carries
> the command that re-derives it (`:87-92`), and absence is still a fact rather
> than an error (`:117`, *"The probe for an absent tool is the one whose failure
> is the fact."*).
>
> The `emit_spec` clause quoted above is intact at
> `plimsoll/interpret.py:131-142`, with `"required": ["fact", "probe"]` on line
> 135. The sentence about enforcement at the tool boundary is still true.

> **Amendment, 2026-08-04: already built, and it is the shape §4 asks for.**
>
> This section's title was written when much less was built, and the claim it
> makes is now an understatement in a specific and useful way. **The design §4
> proposes has since been implemented twice, for two other classes of fact, and
> not for the environment.** Both are in the tree today and neither is a
> memory store; they are precedents that decide most of §4's open construction
> questions by having already answered them.
>
> **First: the machine's capacity.** `plimsoll/lifecycle.py:517` writes
> `"capacity": capacity.probe().pinned()` into `run.started`, once per run
> (`_emit_run_started_once`, `:462`). `Capacity.pinned()`
> (`plimsoll/capacity.py:118-136`) records both the reading and *the probe that
> produced it* (`memory_probe`, `cpu_probe`) plus the constants the reading has
> to be interpreted against. And the decisive half:
> `plimsoll/capacity.py:238-245` says the pin is never read as an input, and
> re-probes at the moment of consequence instead:
>
>     ``capacity=None`` probes here rather than reading what was pinned at run
>     start, and that is the point: this answers "is it safe to dispatch this
>     batch now", so it takes a reading now. The run-start pin answers a
>     different question, asked afterwards by a reader.
>
> That is §4.1's rule ("no fact is served from an observation this run did not
> take"), §4.4's rule ("re-probe at the moment of consequence"), and §4.1's
> ownership inversion (the probe travels with the value and the value is
> explicitly not a belief about now) already built, for one fact, and stated in
> the module's own words. `plimsoll/capacity.py:46-52` and `docs/SCHEMA.md:1017`
> both say it: *"it is a record rather than an input"*.
>
> **Second: the acceptance criteria.** Schema v21 (2026-08-03) put the run's
> acceptance criteria on `interpret.completed` and re-executes them at the end
> of the run. `plimsoll/interpret.py:740` is the sentence that matters:
>
>     The event is the store. There is no column and no table, for the reason
>     ``lifecycle._emit_run_started_once`` gives for the capacity pin: this is
>     an observation of one moment in the run, it needs no index and nothing
>     updates it.
>
> `recorded_acceptance` (`:735`) reads them back from the stream;
> `run_acceptance` (`:767`) *executes* them and emits one `acceptance.ran` per
> criterion (`plimsoll/db.py:249`, `plimsoll/interpret.py:833`). So a stored
> command that is re-run at the moment of consequence rather than trusted from
> its last recorded result is not a proposal in this project; it shipped for the
> goal's own checks the day before this note was re-grounded.
>
> **And it was not extended to the environment.** `interpret.completed`'s
> `data` (`plimsoll/interpret.py:614-626`) carries `mode`, `disposition`,
> `acceptance_count`, `acceptance`, `gaps` and `shell`. It does **not** carry
> `environment`. The environment entries INTERPRET emits go into
> `_SpecArgs.environment` (`:275`), are rendered into `## Environment`
> (`:386-397`), and are stored nowhere else. The reason v21 gives for putting
> acceptance on the event applies verbatim to them, including the `adopt` case:
> *"Reparsing `SPEC.md` instead would have failed on an `adopt` run, which
> writes no `SPEC.md` at all"* (`docs/SCHEMA.md:916-919`). This is the smallest
> version of §3's fix that exists, and the precedent for it is one field wide.
>
> **Third, and it is the durable half, not the volatile one: `finding` and
> `devlog`.** Both are tables whose files are renderings.
> `plimsoll/db.py:159` is `CREATE TABLE finding ( -- open runs. FINDINGS.md is
> a rendering`; `plimsoll/db.py:687` is `CREATE TABLE devlog ( -- DEVLOG.md is a
> rendering` (schema v18). `plimsoll/findings.py:3-6` states the discipline:
> *"the loop inserts rows, the harness renders"*, regenerated whole on every
> insert, under a provenance stamp that refuses to overwrite a human-authored
> file. `finding` also carries `supersedes` since v11 (`plimsoll/db.py:510`), so
> the append-only-with-corrections shape §4.1 wants for `observation` and §4.5
> wants for a contradicted belief already exists, with a renderer that knows
> which row is live.
>
> `memo` in §4.1 is close enough to `finding` to be worth stating as a
> question rather than a design (see §9).
>
> **Fourth: `parts/<item_id>/`, the per-item worktrees, and
> `plimsoll/assembly.py`.** These are *not* a memory store and this amendment
> should not be read as claiming they are. What they are is the answer to a
> different question this note never asked: how a per-item write reaches a
> shared artifact without the items colliding. `plimsoll/isolation.py:20` is the
> part directory; `plimsoll/repo.py:431` is the worktree;
> `plimsoll/assembly.py:20-27` is the rule (*"it then writes only
> `parts/<its own id>/DIVERGENCES.md` … and the harness renders the whole
> document from every contributor's fragment at the landing barrier"*), backed
> by `item_assembly` at schema v19 (`plimsoll/db.py:729`). The bearing on D12 is
> that a memory index rendered per run has a landing barrier to be rendered at
> and an established pattern for being assembled from parts, which it did not
> have on 2026-07-29. Whether the index should use it is a question, not a
> conclusion (§9).
>
> **Fifth: the freeze has a door now.** `plimsoll/amend.py:1` is *"The one door
> in the frozen checklist: a wrong verify, corrected on evidence"* (`58d02af`,
> 2026-08-01). §4.5 below assumes there is no such door. There is, and it is
> priced: an amendment requires an established finding from the same run naming
> the verify, and the replacement's negative control is *executed* before the
> row exists (`plimsoll/amend.py:23-45`).
>
> So the honest 2026-08-04 statement of the gap is narrower than this section's
> and sharper: the durable side still has no store; nothing still enforces the
> split at write time; and **the one class of observation that has neither the
> capacity pin's treatment nor the acceptance criteria's is the environment,
> which is the class the $77 was spent on.**

---

## 3. The finding: the frozen document is itself the cache

Trace how a probed fact reaches a step today.

`cli.py:130` calls `env_probe.render()` once, at `harness run` start. The
rendered block goes into the INTERPRET prompt and the PLAN prompt. INTERPRET
writes it into `SPEC.md`'s `## Environment` section. `_commit_preamble`
commits that. Then:

- `SPEC.md` is generated, and §1 **freezes** it.
- Nothing re-runs `env_probe`, or any command in `## Environment`, for the
  rest of the run.
- `lifecycle.resume()` re-probes nothing — it is a named delegation to
  `run_loop`, deliberately, because per-item resume needs no checkpoint
  beyond the queue.

One thing does re-probe, and it matters. `toolchain.py`'s preflight calls
`shutil.which` **fresh, per item, with no cache**, for the binaries an item's
`verify` commands name, and parks the item at exit 2 on a definite miss. So
the *verify* boundary already re-derives the facts it depends on and fails
safe. What has no such check is the **execute** boundary — where the model
reads `## Environment`, sees `docker: ABSENT`, and decides to build a
substitute. That is where fractal's $77 went, and it is reading a frozen
document.

So on any run that outlives the minute it started — and a run is designed to
last days, survive its own death, and resume — every step after the first is
planning against **facts observed once and then frozen into a document that
§1 forbids correcting.**

That is fractal's failure with the serial numbers filed off. Fractal had a
memory file saying "no Docker." The harness has `SPEC.md ## Environment`
saying `docker: ABSENT`, written at minute 0, read by every subsequent step,
carrying a probe command that nothing ever runs. The freeze makes it *worse*
than fractal's version, not better: fractal's memory file could at least be
overwritten.

**The probe commands in `## Environment` are, right now, decoration.** They
are recorded honestly and never executed. That is the single most concrete
thing to fix, and it is smaller than building a memory store.

> **Correction, 2026-08-04.** The finding stands. Four of the five steps in the
> trace are unchanged and one of them was wrong when it was written.
>
> **Unchanged, with new citations.** `env_probe.render()` is called once at
> `harness run` start, now at `plimsoll/cli.py:363` rather than `cli.py:130`
> (`git show c1298b7:build_harness/cli.py` puts it at 130, so the citation was
> right on the day). It still goes to both preamble calls, `plimsoll/cli.py:412`
> (INTERPRET) and `:443` (PLAN). INTERPRET still writes it into `## Environment`
> (`plimsoll/interpret.py:397`). `_commit_preamble` still commits it
> (`plimsoll/cli.py:88`, called at `:467`). And `lifecycle.resume()` still
> re-probes nothing: `plimsoll/lifecycle.py:970-975` is word for word the
> docstring this section quotes, *"Deliberately nothing but a named delegation
> to `run_loop`"*.
>
> **The decoration claim is now provable rather than asserted.** The only
> `## Environment` reader that has ever existed reads two other headings:
> `plimsoll/plan.py:2428-2429` calls `read_spec_bullets(root, "Acceptance")` and
> `read_spec_bullets(root, "Out of scope")` and nothing calls it for
> `"Environment"`, although `Environment` is a declared section
> (`plimsoll/interpret.py:84`). Grep for `Environment` across `plimsoll/` returns
> three hits: the prompt block that writes it, the section list, and the
> renderer. **Nothing in the package reads it back and nothing executes what it
> holds.** A year of harness changes has not made a single caller.
>
> **Correction: "where the model reads `## Environment`" was never literally
> true, and is not true now.** The step payload has never contained the
> environment block. `plimsoll/payload.py:198-213` is the whole rendered prompt
> and its pinned block is goal, current item, verify, assembles, prior attempt,
> blocked items, findings and the step's carry; `PinnedContext`
> (`plimsoll/payload.py:100-173`) has no environment field. It did not have one
> on the day either: `git show c1298b7:build_harness/loop.py` lines 164-175 is
> the same render with the same headings and no `## Environment`.
>
> The route is real but it is one step longer than §3 says, and the extra step
> is where the fix has to go. The model reaches `## Environment` only by opening
> the file. On the harness-owned loop path that means the `read_file` tool,
> which PREPARE and EXECUTE hold and COMMIT does not
> (`plimsoll/step_tools.py:51-56`). On the delegate path (SPEC.md §16) the agent
> owns its own tool loop under `--permission-mode bypassPermissions`
> (`plimsoll/payload.py:221-223`) and reads whatever it likes. So the frozen
> document is a cache the agent may consult rather than one it is handed, and
> the honest version of §3's conclusion is: *every step after the first can plan
> against facts observed once and frozen into a document §1 forbids correcting,
> if it opens the file, and nothing discourages it from doing so.* That is a
> weaker sentence and it does not change the design; it changes which surface a
> fix has to cover, because a fix at the payload boundary alone would not reach
> the delegate.
>
> **One case where the route does not exist at all.** An `adopt` run writes no
> `SPEC.md` (`plimsoll/interpret.py:44`, `:569`), so it has no `## Environment`
> section: the probed facts reach INTERPRET's and PLAN's prompts and are then
> discarded entirely. That is not better. It is R3 replaced by having no record
> at all.
>
> **The `toolchain.py` half is unchanged and has moved.** The per-item, no-cache
> `shutil.which` preflight is `plimsoll/toolchain.py:383` (`missing_binaries`,
> resolving at `:410`), now called from `plimsoll/loop.py:586` after the claim
> and before PREPARE, parking with `att.park_precondition_unmet` at `:599`. It
> has been corrected three times since this note was written, each time for
> parsing rather than for caching (`plimsoll/toolchain.py:10-40`), and the
> fail-open rule this note relies on survived all three.

---

## 4. Design

### 4.1 No fact is served from an observation this run did not take

That is the rule, and it is deliberately shaped like the one fractal held for
28 iterations under budget pressure — *no box is ticked on a verification that
did not happen.* Same structure: the record may exist, and it still does not
entitle you to act on it.

Note what it does **not** say. Observations are stored, permanently and
append-only — §4.4's contradiction check needs the previous value, and the
history of what this box looked like across runs is evidence worth keeping.
The rule constrains what may be **served as current fact**, not what may be
written down. A stored observation is evidence of what was true once; it is
never promoted to a belief about now.

The inversion that makes this hold: today a fact carries a probe, so the fact
is the object and the probe is an attribute of it. Flip the ownership. The
probe is the durable object — it is the thing that stays true, because a
command that re-derives a fact keeps working when the fact changes. An
observation is a dated reading of one, valid for the run that took it.

```sql
CREATE TABLE probe (                    -- volatile: the re-derivation
  id       TEXT PRIMARY KEY,
  scope    TEXT NOT NULL CHECK (scope IN ('global','project','run')),
  name     TEXT NOT NULL,
  command  TEXT NOT NULL,               -- re-derives the fact
  UNIQUE (scope, name)
);

CREATE TABLE observation (              -- append-only, one per probe per run
  id          TEXT PRIMARY KEY,
  probe_id    TEXT NOT NULL REFERENCES probe(id),
  run_id      TEXT NOT NULL REFERENCES run(id),
  value       TEXT,                     -- NULL = absent, which is a fact
  exit_code   INTEGER NOT NULL,
  observed_at INTEGER NOT NULL
);

CREATE TABLE memo (                     -- durable: decisions, conventions
  id          TEXT PRIMARY KEY,
  scope       TEXT NOT NULL CHECK (scope IN ('global','project','run')),
  kind        TEXT NOT NULL CHECK (kind IN ('decision','convention','architecture')),
  key         TEXT NOT NULL,
  body        TEXT NOT NULL,
  rejected    TEXT,                     -- NOT NULL in practice on kind='decision'
  run_id      TEXT NOT NULL REFERENCES run(id),
  item_id     TEXT REFERENCES item(id),
  recorded_at INTEGER NOT NULL,
  UNIQUE (scope, key)
);
```

`observation` is append-only for the same reason `attempt` is: the history of
what the box looked like across runs is evidence, and the contradiction check
in 4.4 needs the previous value.

> **Amendment, 2026-08-04.** The DDL is still valid SQLite against this schema
> and the two foreign keys it names still resolve (`run(id)` at
> `plimsoll/db.py:71`, `item(id)` at `:87`). Four things about it have moved.
>
> **It would be schema v22, not v10.** `SCHEMA_VERSION = 21`
> (`plimsoll/db.py:31`); it was 9 when this was written.
>
> **Three `CREATE TABLE`s with no new event type need no event-table rebuild,
> and the tree now says so in words.** `plimsoll/db.py:677-679`, on v18: *"A
> pure `CREATE TABLE`, with no event-table rebuild: this adds no event type."*
> The `memory.contradicted` event in §4.5 is what makes this migration
> expensive, and it is separable from the tables. See §4.5's note.
>
> **The freeze triggers now have to be reasoned about, and the reasoning is
> written down twice.** v18 and v19 both had to argue that a new table is safe
> beside the freeze, and both arguments are structural rather than empirical:
> `plimsoll/db.py:680-685` (*"every one of them fires on a checklist table …
> none on `devlog`"*) and `plimsoll/db.py:729-758`, where `item_assembly` takes
> three freeze triggers of its own because it is part of the frozen checklist.
> `probe`, `observation` and `memo` are none of them a checklist table, so they
> follow `devlog`'s argument rather than `item_assembly`'s. Whether `memo`
> should nevertheless be frozen at some boundary is a question, not a
> conclusion (§9).
>
> **The ownership inversion is no longer novel in this tree.** §2's amendment
> above records where it was built: `Capacity` carries `memory_probe` and
> `cpu_probe` beside their readings and `affordable_workers` re-probes rather
> than reading the pin (`plimsoll/capacity.py:118-136`, `:238-245`). The
> argument for the inversion does not need to be made from first principles any
> more; it needs to be made against a shipped instance of it, which is a
> stronger position than this section could take.

### 4.2 The columns are disjoint, and that is the whole defence against R2

> **A durable memo may not contain a probe command; a volatile probe may not
> contain a conclusion.** `probe` has `command` and no `body`. `memo` has
> `body` and no `command`.

A statement needing both — *"docker is absent, so do not try to install it"* —
**cannot be stored as one row.** It has to be split into a probe
(`command -v docker`) and a memo (*"containerisation is out of scope for this
project"*), and the volatile half then falls under the re-probe rule
automatically. The unsplittable statement is exactly the one that cost $77.

This is the same move the schema already makes three times: `item_scope` as a
side table rather than a column on frozen `item`; `finding.evidence NOT NULL`
so a claim cannot be stored without its route; `required: ["fact", "probe"]`
in `emit_spec`. Make the wrong thing unrepresentable rather than detected.

The `kind`/`rejected` split is the second guard, weaker but cheap: a
`decision` records what it chose *against*. An environment observation has no
rejected alternative, so capability claims sit badly in the durable table even
before the column rule bites.

> **Amendment, 2026-08-04.** All three cited precedents hold, at new lines, and
> the schema has since made the same move twice more.
>
> `item_scope` is still a side table rather than a column on frozen `item`
> (`plimsoll/db.py:409`). `finding.evidence` is still `NOT NULL` with the
> comment intact: `plimsoll/db.py:165` reads `evidence TEXT NOT NULL, -- no
> claim without one`. `required: ["fact", "probe"]` is still at the `emit_spec`
> tool boundary (`plimsoll/interpret.py:135`).
>
> Two more instances since. **`item_assembly` is keyed by item and by nothing
> else** so that a contributor list and a declaration set cannot drift apart:
> `plimsoll/assembly.py:35-36`, *"declaring is contributing, and there is no way
> for a list of contributors and a set of declarations to drift apart."* And
> **the amendment door's structural gate is in the database rather than in
> Python**: schema v13's insert trigger admits a `verify_cmd` row only when it
> carries both `supersedes` and `justified_by` (`plimsoll/db.py:544-552`), which
> is exactly "make the wrong thing unrepresentable" applied to the one write
> that could otherwise unfreeze a checklist.
>
> So the pattern this section generalises from three instances now has five, and
> the newest two are the ones nearest in shape to what `probe`/`memo` needs: a
> table whose columns make a category error impossible, plus a trigger that
> refuses the write the application layer could be argued into.

### 4.3 Read-time: an unobserved probe renders as unobserved

The index handed to a step contains durable memos in scope (most specific
wins, per `[Gemini CLI]`) and **observations from the current run only.**

A probe with no observation this run renders as
`UNOBSERVED — run: command -v docker`, **never as its last known value.** A
prior run's observation is never rendered as a fact. This is what makes the
frozen-document route (R3) close: the document stops being where the fact
lives and becomes a rendering of a probe result, in the same way
`FINDINGS.md` is a rendering of the `finding` table.

> **Amendment, 2026-08-04.** The `FINDINGS.md` analogy is still exact
> (`plimsoll/db.py:159`; `plimsoll/findings.py:1-6`) and there are now three
> renderings of this shape rather than one, which makes it a convention rather
> than an analogy:
>
> - `FINDINGS.md` from `finding`, regenerated whole on every insert
>   (`plimsoll/findings.py:3-6`).
> - `DEVLOG.md` from `devlog`, schema v18 (`plimsoll/db.py:687`, renderer at
>   `plimsoll/audit.py:225` and `:269`).
> - Any document a checklist declares, from `parts/<item_id>/<document>`
>   fragments at the landing barrier (`plimsoll/assembly.py`, schema v19).
>
> All three write under §2's provenance stamp and refuse to overwrite a
> human-authored file (`plimsoll/findings.py:20-24`), which the memory index
> would inherit rather than invent.
>
> **Where the index is handed to a step is now a decided location rather than an
> open one, and it is not this document.** The pinned set is assembled in
> exactly one place: `plimsoll/payload.py:1-5`, *"§4's pinned set is assembled
> here and nowhere else, which is what makes 'a step cannot receive what this
> omits' a property of one readable module."* That module exists because of the
> `loop.py` split (D15, `926f5ce`), which `DESIGN-DEBT.md`'s 2026-08-02
> amendment named as the precondition D12 was waiting behind. That precondition
> is met.
>
> **The unresolved half of read-time is a §4 argument, not a §6 one.** A pinned
> index is re-billed on every step (`plimsoll/payload.py:42`), and the delegate
> path receives the payload's rendered text and nothing else. Neither of those
> is settled by anything above. See §9.

### 4.4 Re-probe at the moment of consequence, not on a timer

§6 says re-probe at the first step of every run. Keep that — it is nearly
free, being shell commands and no API calls — but it is not sufficient, since
a run lasts days and the fatal read can come on day three.

The assessment offers *"a TTL or a mandatory re-probe."* **TTL is the weaker
half of that sentence and should be declined.** A TTL is a bet on how fast
the world changes; fractal's world changed in eleven hours while its implicit
bet was "never," and any TTL short enough to have caught it would be short
enough to be noise.

Better, and this is the design's best single idea: **re-probe at the moment
the negative is about to cost something.** A cached negative is expensive
precisely because it redirects work into workarounds, so re-check exactly when
a workaround is being chosen. Concretely, the probe re-runs before any of:

- an item is about to be parked `blocked` on a missing capability;
- an `assumption` row is about to record *"X is unavailable, so Y";*
- a `finding` is about to be `ruled_out` with an environmental obstruction.

Each of those is a point where the loop is about to spend real money on the
strength of an absence. All three are already distinct, instrumented code
paths, which is what makes this cheap to wire.

`toolchain.py` is the precedent and half the pattern already: fresh
`shutil.which` per item, no cache, park at exit 2 on a definite miss, and
fail-open on anything it cannot classify because a false "missing" that parks
a runnable verify is the worse error. The generalisation is to run the
*recorded probe command* rather than only `which`, at the three consequence
points above rather than only before a verify, and to report the result back
into the index rather than only into a park decision.

> **Correction, 2026-08-04. "All three are already distinct, instrumented code
> paths, which is what makes this cheap to wire" is wrong now, and was probably
> wrong then.** Only the first of the three is a path a running loop reaches.
> This is the claim in the note whose staleness would cost the most, because it
> is the sentence that prices §4.4's best idea.
>
> **1. Parking on a missing capability: real, and reachable.**
> `plimsoll/loop.py:586` runs `toolchain.missing_binaries` per item, after the
> claim and before PREPARE, and parks at `:600` via
> `att.park_precondition_unmet`. `plimsoll/toolchain.py:383` and `:410` are the
> fresh, uncached `shutil.which`. This is the one consequence point where a
> re-probe could be wired today and where the existing behaviour is already the
> right shape.
>
> **2. Recording an assumption "X is unavailable, so Y": not reachable
> mid-run.** `assumptions.record_assumption` has exactly one caller in the
> package, `plimsoll/interpret.py:584`, and INTERPRET runs in the preamble
> before any item exists. There is no `plimsoll assumption` subcommand
> (`plimsoll/cli.py:971-1187` is the full subcommand list: `run`, the control
> verbs, `resume`, `finding`, `amend-verify`, `unblock`, `progress`). So an
> assumption is recorded at minute 0 from a probe taken at minute 0, and a
> re-probe before it would be a re-probe of a reading seconds old. The
> consequence point this bullet names does not exist as a mid-run event.
>
> **3. Ruling out a finding on an environmental obstruction: reachable, but by
> one path only.** `findings.record_finding` is called from
> `plimsoll/cli.py:767` (the `plimsoll finding` subcommand) and from the e2e
> driver, and by nothing in `loop.py`. The subcommand exists precisely so an
> agent can reach it: `plimsoll/cli.py:691-694` says it is *"a subcommand so
> that the delegate executor (which owns its own tool loop and gets no tool
> definitions from us) can reach it by shelling out"*. But the harness-owned
> loop's steps hold only `read_file` and `write_file`
> (`plimsoll/step_tools.py:51-56`) and no shell, so on the loop path an agent
> **cannot** record a finding at all. The obstruction is checked
> (`plimsoll/findings.py:148-149`: `ruled_out` requires one) and the row is
> reachable, on one of the two executor paths.
>
> The corrected price: one consequence point is wired and instrumented, one is
> a preamble-only write that the design's reasoning does not fit, and one is a
> CLI boundary reachable from the delegate and not from the loop. That is not
> "cheap to wire". §9 records what it makes open.
>
> **Two things the tree now supplies that make the idea cheaper than that
> correction suggests.** `capacity.affordable_workers`
> (`plimsoll/capacity.py:238-245`) is a working instance of exactly this rule,
> for memory rather than for binaries, at the exact point of consequence
> (batch dispatch), with a run-start pin that is deliberately not consulted. And
> `interpret.run_acceptance` (`plimsoll/interpret.py:767`) re-executes stored
> commands at the run's own moment of consequence and records each execution as
> its own event. Between them, the two questions §4.4 has to answer, *"where do
> you re-probe"* and *"what do you do with the result"*, each already have one
> answered instance in this codebase.
>
> **The TTL judgement is untouched.** Nothing has landed anywhere in `plimsoll/`
> or `docs/` that proposes a TTL, and §6 still does not mention one
> (`docs/SPEC.md:846-856`).

### 4.5 Contradiction is an event

When this run's observation differs from the newest prior-run observation,
emit `memory.contradicted` with `{probe, was, now}`. Per §3 rule 1, an
alerting condition that cannot be seen in the stream cannot be alerted on —
and this is *the* condition, the 12:38Z moment where fractal's belief went
false. It should be a line an operator can grep, and under `progress` it
should be visible without asking.

**The unresolved part, stated rather than hidden:** a contradiction should
also invalidate work that was justified by the old value. Finding those
dependents means knowing which assumptions and memos cited a probe, which
means a citation edge (`assumption.probe_id`, or a join table) written at the
time the assumption is recorded. That edge is easy; deciding what to *do* with
an item already built on a false absence is not — it is checklist amendment,
which §1's freeze forbids and which `LATER.md` already has open as a question
for the wrong-verify case. **Recommendation: emit the event and flag the
dependents; do not attempt automatic repair in the first version.** Flagging
turns a silent $77 into a visible one, which is the whole of the win.

> **Correction, 2026-08-04.** The recommendation stands. Two of the facts it
> rests on do not.
>
> **The §3 rule 1 citation is correct and is `SCHEMA.md`, not `SPEC.md`.**
> `docs/SCHEMA.md:1027-1029`: *"**Every alerting condition has an event.** The
> watcher reads this file and the queue, nothing else. If a condition cannot be
> seen here it cannot be alerted on."* Unchanged.
>
> **`memory.contradicted` is a schema migration, not a code change.** This is
> the claim §5 gets wrong and it is corrected there too. The event table's
> `type` CHECK is generated from `db.EVENT_TYPES` (`plimsoll/db.py:200`,
> interpolated at `:252` and used at `:281`), and SQLite cannot alter a CHECK,
> so every addition rebuilds the table: v8, v9, v12, v17 and v21 each did
> (`plimsoll/db.py:792-796`). `docs/SCHEMA.md:936-938` (repeated at `:871`) states it directly, that
> a new type *"rides on this type rather than one of its own because the `type`
> CHECK is generated from `db.EVENT_TYPES` and adding to it is a migration"*,
> and that amendment chose to overload `plan.frozen` rather than pay it. The
> mechanism predates this note (`git show c1298b7:build_harness/db.py:196,206`
> already generated the CHECK the same way), so this is a claim the note got
> wrong on the day rather than one the tree changed under it.
>
> **"§1's freeze forbids [checklist amendment]" is no longer true, and the
> question `LATER.md` had open is closed.** `plimsoll amend-verify` shipped on
> 2026-08-01 (`58d02af`), recorded at `docs/LATER.md:360-365`: *"The narrow,
> audited amendment this section asked about now exists."* The door's price is
> the shape a contradiction handler would want: an established finding from the
> same run naming the verify, stored on the new row so the justification travels
> with the amendment (`plimsoll/amend.py:23-27`); nothing destroyed, the
> superseded row and its receipts intact (`:29-33`); and the replacement's
> negative control *executed* before the row exists, required to fail (`:35-45`,
> `plimsoll/db.py:544-552`).
>
> That changes what §4.5's unresolved part is unresolved about. It is no longer
> "the freeze forbids repair." It is: **a door exists, its toll is an established
> finding, and a contradicted probe is not a finding.** Whether a
> `memory.contradicted` event should be able to mint one, or should be required
> to go through a human or an agent writing a finding first, is the live
> question and it is not one this note answered (§9). The correction machinery
> for the record itself already exists on the other side too: `finding` carries
> `supersedes` since schema v11 (`plimsoll/db.py:510`) and
> `plimsoll/findings.py:41-47` explains why a correction is linked to what it
> corrects rather than merely appended.

---

## 5. Proposed §6 amendments

§6's five bullets survive intact. Three additions, one deletion:

- **Add:** *no fact is served from an observation this run did not take.*
  Observations are kept append-only as evidence; validity is scoped to the run
  that took them, and a probe with no observation in the current run renders
  as unobserved, never as its last value.
- **Add:** *`memo` and `probe` have disjoint columns — no command in a memo,
  no conclusion in a probe — so a capability claim welded to an instruction
  cannot be stored at all.*
- **Add:** *probes re-run at the first step of every run **and** before the
  loop parks an item, records an assumption, or rules out a finding on the
  strength of an absence.*
- **Delete, or mark declined:** nothing in §6 currently offers a TTL, but the
  assessment's "TTL or mandatory re-probe" is cited as the prescription. §6
  should say explicitly that the TTL half is declined and why.

`SCHEMA.md` would need §1 rows for the three tables and a §3 row for
`memory.contradicted` — by the same convention as the amendments applied on
2026-07-29, the code adds the event type under §3 rule 1 and the document
follows.

> **Amendment, 2026-08-04.**
>
> **§6 is untouched.** `git blame -L 840,858 -- docs/SPEC.md` returns
> `1aae4f0`, 2026-07-28, for every line of it: the five bullets and the
> diagnosis are exactly what this note was written against. **No amendment has
> landed in §6, and that is a deliberate recorded decision, not an oversight.**
> `docs/DIVERGENCES.md:53` (D12, 2026-08-02) says so in words: *"the spec is
> right and the code is behind, so nothing in `SPEC.md` §6 is amended and no
> note was added there."* Twelve amendment or correction notes landed elsewhere
> in `SPEC.md` between 2026-08-01 and 2026-08-02 (`:464`, `:522`, `:588`,
> `:657`, `:760`, `:1001`, `:1017`, `:1173`, `:1206`, `:1497`, `:1530`,
> `:1561`), covering D2, D3, D5, D6, D9, D13 and D14, two of those in two places
> each, plus three carrying no divergence id. So the absence of one at §6 is
> visible against a document that has otherwise been amended freely.
>
> The consequence for these four proposals is that they are still proposals
> against an unchanged §6, which is the best case: nothing here has been
> overtaken or contradicted, and the four can be filed as written.
>
> **The `SCHEMA.md` sentence is wrong and should not be repeated in a filing.**
> "The code adds the event type under §3 rule 1 and the document follows" is not
> how an event type is added and was not on the day either. The `type` CHECK is
> generated from `db.EVENT_TYPES` (`plimsoll/db.py:252`, `:281`) and SQLite
> cannot alter a CHECK, so a new type is a table rebuild and therefore a schema
> migration: v8, v9, v12, v17 and v21 each paid it (`plimsoll/db.py:792-796`).
> `docs/SCHEMA.md:936-938` records an amendment that avoided the cost by
> overloading `plan.frozen` with a `growth` key rather than minting a type. The
> correct statement is: **`memory.contradicted` costs a schema version, and
> whether it is worth one rather than a key on an existing event is a real
> question** (§9).
>
> **One further §6 amendment the tree now suggests, offered rather than
> asserted.** §6's third bullet, *"an index loaded every iteration"*, is the
> only one of the five that reaches into `SPEC.md` §4's payload, and §4's
> pinned set is now assembled in one module with its own tests
> (`plimsoll/payload.py:1-5`). Whether §6's index belongs in the pinned set, the
> condensable set, or neither is a §4 question §6 currently pre-empts by saying
> "every iteration". Stated in §9 rather than proposed here.

---

## 6. What would prove it

In the repo's idiom — every clause a command, and the negative control is the
point:

1. **The Docker replay.** Probe reports absent at t0; the binary appears;
   the next run's rendered index says present. Negative control: the string
   `ABSENT` must not appear for that probe in run 2's index. This is the
   direct regression test for the $77 and should be written first.
2. **A memo carrying a command is rejected**, and a probe carrying a body is
   rejected. Negative control: both writes must raise, not warn.
3. **A prior-run observation never renders as a fact** — index built with
   run 1's observation and no run 2 observation shows `UNOBSERVED`.
4. **`memory.contradicted` fires** on a changed value and carries both `was`
   and `now`. Negative control: an unchanged value emits nothing, so the
   event is not merely always-on.
5. **Re-probe fires at the moment of consequence** — a capability appearing
   between run start and the block decision means the item is not parked.

> **Amendment, 2026-08-04.** "The repo's idiom" has since been written down, and
> this list meets about half of it.
>
> The standard is `docs/PARALLEL-BUILD.md:595-609`, "What 'built and tested'
> means here", and it names two rules rather than one:
>
>     *"A verification that has never failed is not evidence"* (`SPEC.md:567`).
>     Every acceptance test below names the control that makes it falsifiable.
>
>     *"The failure mode of this codebase is unreachable machinery"*
>     (`LATER.md:106`, eleven instances). So every test starts where a real
>     caller starts, and one test exists for each surface that has to be
>     authored: the planner, the CLI, the detached child.
>
> (The `SPEC.md:567` citation in that passage has since drifted; the sentence is
> now at `docs/SPEC.md:583`.)
>
> **Rule one: met, with one exception.** Tests 1 to 4 each name a control. **Test
> 5 does not.** Its control is the one that would matter most, because it is the
> test of the design's best single idea: an item whose capability is *still*
> absent at the block decision must still park. Without that, test 5 passes on a
> re-probe that always answers "present" and on a re-probe wired to nothing.
>
> **Rule two: not met.** Not one of the five names the surface a real caller
> starts from. `a9edc42` is the precedent `PARALLEL-BUILD.md` says matters most
> here: `--max-parallel` was rendered correctly, proved by a test, and dropped
> by `start()`, so *"the feature shipped and never ran"*
> (`docs/PARALLEL-BUILD.md:606-609`, closing on *"What nothing tested was
> whether anyone calls it that way."*). The memory store has at least three such
> surfaces and this list exercises none of them by name: `plimsoll run`'s
> preamble, where the first-step re-probe would fire; the re-probe at the block
> decision inside `lifecycle.run_loop`; and the index reaching a step, which on
> the delegate path is a different code path from the loop executor's
> (`plimsoll/executor.py:1-5`). By this project's own standard a test that
> proves the index renders correctly proves nothing about whether anything hands
> it to a step.
>
> **A control that has been *run* is the standard, not a control that has been
> written.** The 2026-08-02 amendment to `amend-verify` is the tree's clearest
> statement of this: the negative control is *executed before the row exists*
> and must fail, because *"nothing anywhere distinguishes an evidenced amendment
> from the paragraph it replaced"* otherwise (`docs/SCHEMA.md:953-958`,
> `plimsoll/amend.py:35-45`). Test 1's negative control ("the string `ABSENT`
> must not appear for that probe in run 2's index") is the right shape and is
> the one to write first, as this section already says.
>
> **What the numbers say about how much this matters.** `notes/first-real-run.md:65`:
> *"Only 1 of 25 receipts carries a negative control."* The project's proof
> standard is well ahead of its practice, and a design note is where the gap is
> cheapest to close.

---

## 7. Deliberately not doing

- **TTLs** (4.4).
- **`[CrewAI]`-style LLM-inferred memory scoring** — already ruled out by §6;
  composite recency/semantic/importance weighting is a research project and a
  build loop needs correctness, not recall tuning.
- **Automatic repair of work built on a contradicted fact** (4.5) — flag,
  do not repair, in the first version.
- **Semantic dedup of memos.** `UNIQUE (scope, key)` and most-specific-wins
  is the whole conflict-resolution story. Fractal's memory compounded well
  with nothing cleverer than an index; that part was not broken.

> **Amendment, 2026-08-04.** All four still stand, and the second is now backed
> by more than §6. `docs/DESIGN-DEBT.md:1187-1230`, the memory axis, reviews
> what hermes-agent and crewai built and rules the same way: *"Recency half-life,
> composite scoring and auto-consolidation are answers to 'which memories should
> surface', which plimsoll does not have the store to ask"*, and *"decay is a
> proxy for staleness, not a check of it."* The third, "flag, do not repair", is
> the one this note's own §4.5 amendment reopens slightly, because the freeze
> now has a door that did not exist when "do not repair" was chosen.

---

## 8. Why this lands before the rebuild

`LATER.md` argues memory invalidation should be built before the
`llm-brain-demo` rebuild, and the argument holds for a sharper reason than
"repeated runs." The rebuild's whole purpose is a cost comparison against
fractal's $272.75. **~28% of that baseline is the memory failure.** Run the
comparison without this built and the result is unreadable: a cheaper number
might mean the design is better, or might mean the second run happened to get
lucky about what was installed that afternoon.

> **Amendment, 2026-08-04.** The argument is intact and its premise has been
> restated three times since, twice with a scheduling decision attached that
> this section did not know about.
>
> `docs/LATER.md:46-65` is unchanged and still calls this *"the largest known
> gap"*, still names the `llm-brain-demo` rebuild, and still says *"Build it
> before that comparison, not after."* The arithmetic is unchanged: $77 of
> $272.75 is 28.2% (`notes/fractal-assessment.md:24`, `:43`, `:157`).
>
> **The ordering decision went the other way, twice, and both times on
> recorded reasoning.** `docs/DIVERGENCES.md:53` (D12, 2026-08-02): *"open, and
> deliberately not scheduled"*. `docs/ROADMAP.md:148-161` puts D12 seventh of
> seven: *"Last deliberately, and it moves to the top the moment plimsoll is run
> repeatedly against the same project, which is what a phase 2 of
> `llm-brain-alt` would be."* Which is this section's argument, accepted, with
> the trigger named instead of the date. Nothing here is contradicted; the note
> should be read as having won the argument and lost the schedule, and the
> trigger it named is the one that unblocks it.
>
> **The one blocking condition either document gave has been met.**
> `docs/DESIGN-DEBT.md:1266-1272` made D12 wait behind D15's split because
> *"retrieval at payload assembly would land today in the one file the ledger
> already records as moving the wrong way"*. The split landed: `926f5ce`,
> *"D15, 2,123 lines to 583 across eight modules"*, and payload assembly is now
> `plimsoll/payload.py` with its own tests. `docs/DIVERGENCES.md:56` still
> describes the split as *"in flight"* and still quotes 2,123 lines; that row is
> stale and `plimsoll/loop.py` is 1,413 lines today.
>
> **The staging that document recommends is worth reading before building from
> this note**, because it disagrees with §4's implicit ordering on one point:
> `docs/DESIGN-DEBT.md:1274-1290` puts the probe pass *before* retrieval at
> payload assembly, on the ground that *"until the probe exists retrieval hands
> a step exactly the cached belief that cost fractal eleven hours"*, and puts
> §6's hierarchy and every-iteration index last. This note's §4.3 assumes an
> index exists to render into. The two are compatible but not identically
> ordered, and which comes first is a build decision (§9).

---

## 9. Open questions for the build

Added 2026-08-04, during the re-grounding. These are questions the note does not
answer, or answers with reasoning the tree has since changed. None is resolved
here on purpose: the decision is the operator's and is being taken elsewhere.
Each says which claim above it comes from.

**Scope.**

1. Is the scope axis `global / project / run` (§4.1, §6's second bullet) or is
   it **per repository**? `docs/DESIGN-DEBT.md:1276-1277` recommends *"one table
   scoped per repository rather than per user, because what is worth remembering
   is what this tree taught the last run"*, which is not the same axis as §6's
   and is not a subset of it. Both cannot be the schema.
2. If the store is per repository, where does it live? Every path helper in the
   package routes through `db.state_dir` and every run root has its own
   `.plimsoll/state.db` (`plimsoll/db.py:52-66`). A per-repository store that
   outlives one run root is the first piece of state this project has that is
   not scoped to a run, and nothing in the tree currently answers where it goes.

**Write access.**

3. Who may write a `memo`? §4.1 gives it a schema and never says.
   `docs/DESIGN-DEBT.md:1245-1249` is emphatic that *"an agent that can append to
   a memory it will later be handed can talk itself into a false belief and then
   cite it, so writes need the same evidence discipline as findings, which means
   the cheap version, letting a step write free text, is the version that must
   not ship."* §4.1's `memo` has no evidence column. Should it have `finding`'s
   `evidence NOT NULL` and `obtained_by`, and if so, what is left that
   distinguishes `memo` from `finding`?
4. Should a `memo` write be reachable from the harness-owned loop at all? Today a
   loop-executor step holds `read_file` and `write_file` and nothing else
   (`plimsoll/step_tools.py:51-56`), while a delegate step can shell out to
   `plimsoll finding` (`plimsoll/cli.py:691-694`). Any memory-write surface
   inherits that asymmetry unless it is deliberately closed.

**Re-probe at the moment of consequence (§4.4, whose costing was wrong).**

5. Given that only one of §4.4's three consequence points is reachable from a
   running loop, is the re-probe **the toolchain preflight generalised** (one
   site, `plimsoll/loop.py:586`, running recorded probe commands rather than only
   `shutil.which`), or is it a new call site? The first is small and covers the
   park decision only.
6. The assumption bullet has no mid-run instance to attach to: `record_assumption`
   is called only from INTERPRET (`plimsoll/interpret.py:584`). Does the design
   want a mid-run assumption writer, which the harness does not have and which
   `SPEC.md` does not ask for, or should that bullet be dropped?
7. `plimsoll finding` is reachable from the delegate and not from the loop. Does a
   re-probe before a `ruled_out` finding go in the CLI subcommand, where it
   catches the delegate path only, or somewhere both paths pass through?
8. What does the re-probe cost per park decision, and what is the timeout policy?
   `docs/DESIGN-DEBT.md:1251-1256` warns that the probe pass *"stops being a
   lookup and becomes a verify pass whose duration scales with what the harness
   has remembered"*, and that this *"forces a retention policy the store alone
   would not need"*. §4 has no retention policy.
9. A probe command is a shell command the harness will execute. Which shell?
   The run now resolves and records exactly one (`run.verify_shell`, schema v20,
   `plimsoll/cli.py:364-370`) after run `r_d8fd827fa511` proved that a checklist
   written for one shell and executed by another is a defect class. Do probes
   share it, and is a probe subject to `plimsoll/safety.py`'s masked-secret rules
   the way a step's file access is?

**The record and the event (§4.5).**

10. Is `memory.contradicted` worth a schema version? Adding an event type rebuilds
    the event table (`plimsoll/db.py:792-796`); `docs/SCHEMA.md:936-938` records
    a case that declined the cost and rode an existing type with a distinguishing
    key instead. The alternative here would be a key on an existing type, and
    nothing obvious is the right host.
11. The freeze now has a door whose toll is an established finding
    (`plimsoll/amend.py:23-27`). May a contradicted probe mint one? §4.5 chose
    "flag, do not repair" when no door existed. That choice may still be right,
    but the reason it was made no longer applies.
12. Where should a contradiction surface for an operator? §4.5 says "under
    `progress` it should be visible without asking" and does not say which
    rendering. `progress` has two (`plimsoll/progress.py:1-8`), and a cached
    negative bears on an open run's *ruled out* column and a closed run's blocked
    items differently.

**Read-time (§4.3).**

13. Does the index go in the pinned set or the condensable set? The pinned set is
    re-billed on every step (`plimsoll/payload.py:42`), and §6 says "loaded every
    iteration" without pricing it. `plimsoll/payload.py` is now the one module
    that decides this, which makes the question answerable and does not answer it.
14. How does the index reach a delegate step? `DelegateExecutor` receives the
    payload's rendered text; it does not receive `PinnedContext`. An index added
    to the payload dataclass and not to the render reaches the loop path only.
15. Does the index render into a file, and if so does it collide with §1's
    freeze? §4.3 says the document becomes a rendering of a probe result, which is
    right, but `SPEC.md`'s `## Environment` is inside a frozen document and a
    memory index rendered beside it would be a stamped file
    (`plimsoll/findings.py:20-24`) that changes mid-run. Which of the two is it?

**Ordering.**

16. Probe pass before retrieval, or index before probe? `docs/DESIGN-DEBT.md:1274-1290`
    stages the probe pass ahead of retrieval and puts §6's hierarchy and
    every-iteration index last; §4.3 of this note assumes an index to render
    into. They are compatible and not identically ordered.
17. Is the one-field version worth doing first, independently of all of the
    above? Putting `environment` on `interpret.completed` beside `acceptance`
    (`plimsoll/interpret.py:614-626`) would give the probed facts a durable home
    that survives an `adopt` run, costs no schema version, and is the smallest
    thing that makes §3's finding actionable. It is not a memory store and does
    not close D12. It may be the right first commit anyway.

---

## 10. Built, 2026-08-04

D12 was built the same day as the re-grounding above, against the operator's
resolution of §9's open questions. This section records what actually landed,
where it deviates from §4's DDL and from the operator's brief, and which of
§9's questions are still genuinely open — following this note's own
convention of a dated, appended record rather than an edit to what came
before. Nothing above this line was changed to make it agree with what
follows.

**What shipped.** Schema v22: `probe`, `observation`, `memo`
(`plimsoll/db.py`), `memory.contradicted` added to `EVENT_TYPES` with its own
event-table rebuild. `plimsoll/environment.py`'s facts become `probe` rows and
this run's `observation` of them, at the mandatory first-step-of-every-run
point (`cli.cmd_run`, alongside `_commit_preamble`). Two re-probe call sites:
the toolchain preflight's park decision (`plimsoll/loop.py`'s `run_item`) and
`plimsoll finding`'s `--ruled-out` gate (`plimsoll/cli.py`'s `cmd_finding`,
which *refuses the write outright* rather than merely flagging it afterwards
when a named capability re-probes present — narrower and stronger than "flag,
do not repair," and deliberately so, since this is a write that has not
happened yet rather than a stored claim being corrected). `plimsoll memo`, a
new CLI subcommand mirroring `plimsoll finding`'s reachability exactly, the
only write surface for `memo` in this version. The index
(`plimsoll/memory.py`'s `render_index_body`) in `plimsoll/payload.py`'s pinned
set, reaching both `LoopExecutor` and `DelegateExecutor` through the one
`StepPayload.render()` route, and rendered into a new stamped `MEMORY.md`
under the same provenance discipline `FINDINGS.md`/`DEVLOG.md` use.
`memory.contradicted` fires with `{probe, was, now}` when this run's
observation differs from the newest prior observation of the same probe
recorded in the database, and stays silent on an unchanged value.

**Deviations from §4's DDL, and why.**

1. **`memo` gained `evidence TEXT NOT NULL` and `obtained_by TEXT NOT NULL`.**
   This was already flagged as likely in §2's amendment and resolved by the
   operator per §9.3 before the build started, so it is a deviation from the
   note's original DDL and not from the operator's brief.
2. **The disjoint-columns rule (§4.2) is enforced twice, not once.** The
   schema still makes `probe`/`memo` unable to hold each other's field, exactly
   as designed. What is new is that `plimsoll/memory.py`'s two writer
   functions, `register_probe` and `record_memo`, do not accept the other
   table's field as a parameter at all — passing one raises `TypeError` from
   the call itself, before either function's body runs, rather than from a
   validation branch inside it. This was a judgement call, not a request: the
   operator's brief asked for the DB-level trigger/CHECK "ideally," conceded
   "use your judgement on cost/benefit," and the schema's own column
   disjointness already *is* the DB-level gate — SQLite refuses an INSERT
   naming a column that does not exist. Mirroring it in the function
   signatures was judged cheap and in-keeping (`docs/PARALLEL-BUILD.md`'s
   testing standard wants a control that is *executed*, and a `TypeError` from
   a real call is exactly that) against inventing a second, generic writer API
   this codebase does not otherwise have (`finding`/`assumption`/`devlog` all
   have their own typed `record_*` functions, never a shared one taking
   arbitrary kwargs). No new SQL trigger was written; the schema comment in
   `plimsoll/db.py`'s v22 migration says so and says why.
3. **No `state.db`-external store.** §9.1/9.2 asked whether the scope axis
   should be per-repository instead of global/project/run, and whether — if
   per-repository — such a store needs a new location outside any one run
   root. The operator's brief resolved the first question (global/project/run,
   not per-repository) but the build surfaced something neither §9 nor the
   brief stated explicitly: `state.db` already lives under the target
   repository's `.plimsoll/`, and nothing stops a second `plimsoll run`
   invocation against the same directory from sharing it — `cmd_run` inserts a
   fresh `run` row into whatever database `open_db(root)` finds, and does not
   require the directory to be new. So `scope='global'`/`scope='project'`
   memos and probes already persist across repeated invocations of `plimsoll
   run` against one directory, for free, with no second store built — a
   'run'-scoped row is filtered to the current `run_id` at read time
   (`render_index_body`), the other two are not filtered by run at all. This
   is real cross-run persistence, and it is also narrower than "per
   repository" sounds: it depends on the operator re-using the same run root
   rather than on any registry keyed by the repository's identity (a path, a
   remote URL, anything), and nothing in the tree documents this as a
   guarantee rather than an accident of where `state.db` happens to sit. Worth
   a naming pass and a documented guarantee in a future pass, not a rebuild.

**§9 questions, resolved during the build beyond what the operator's brief
already settled.**

- **§9.5/9.6/9.7 (which re-probe sites).** The operator's brief already
  narrowed this to "the toolchain preflight generalised" plus a
  `plimsoll finding` gate, and dropped the assumption-writer bullet outright.
  Built exactly that; nothing further to resolve.
- **§9.9 (which shell).** Resolved as specified: every probe command executes
  under `run.verify_shell`, read back through `verify.shell_for_run` exactly
  as an item's own verify commands are, never re-resolved. `safety.py`'s
  masked-secret rules are **not** applied to probe output — this was flagged
  in the brief as a real fork ("if it would require real new plumbing, leave
  it as a noted gap"), and it does: `safety.is_masked_path`/`sandboxed_argv`
  are keyed to a worktree path and a tool call's `path` argument, and a probe
  command is neither — it is an arbitrary shell string (`command -v docker`,
  `uname -sr`) with no file path to mask relative to. Applying the mechanism
  would mean either masking the whole probe output blind (defeating the
  point of an observation, which is to be read) or writing new plumbing to
  detect when a probe command touches `.env`, which the brief explicitly
  said to leave as a gap rather than invent. **Left as a gap, recorded rather
  than silently skipped**, and it is a real one: a probe command an agent
  writes into `probe.command` (there is no such write path today, since
  `probe` rows come only from `environment.py` and the harness itself, but
  nothing in the schema prevents one from being added later) could in
  principle read a masked secret's contents into an `observation.value`,
  which is then rendered into every subsequent step's pinned context. Not
  reachable today; worth closing before any future change adds a
  probe-writing surface.

**§9 questions still genuinely open**, unresolved by the operator's brief and
not resolved by anything the build needed to decide:

- **§9.11.** May a contradicted probe mint a `finding` through `amend.py`'s
  door? Still open — the build shipped "flag, do not repair" per the
  operator's instruction, and the door's existence still does not answer
  whether it *should* be walked automatically.
- **§9.12.** Where should a contradiction surface for an operator? Still
  open and now sharper: `memory.contradicted` is in the event stream and
  nowhere else. Neither of `progress`'s two renderings reads it.
- **§9.8.** What does a re-probe cost per park decision, and is there a
  retention policy? Still open. The build's two re-probe sites each run at
  most one shell command per named capability (bounded by how many binaries
  a verify names, or how many registered probe names appear in a finding's
  text), so the cost is small at today's scale — but nothing bounds how many
  `probe` rows can accumulate in one `state.db` over many runs, and
  `render_index_body` reads every one of them on every payload assembly.
- **A question the build itself surfaces, not in §9.** Multiple `plimsoll
  run` invocations sharing one `state.db` (see deviation 3 above) means a
  `probe` row registered by one run's environment scan can be *updated* by a
  later run's scan of a different machine, if the same directory is ever
  driven from two different hosts — `register_probe`'s upsert has no host
  identity in it. Nothing in this build's test suite exercises that case, and
  nothing in the schema records which host or process wrote a `probe` row's
  current `command`. Whether that matters depends entirely on whether
  `plimsoll run` is ever pointed at the same directory from two machines,
  which nothing today prevents and nothing today expects.
