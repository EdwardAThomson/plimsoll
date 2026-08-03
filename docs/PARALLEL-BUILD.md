# PARALLEL-BUILD.md: what has to be true before build items run concurrently

**Status: a design brief, not a decision taken and not code.** Written
2026-08-02 against this tree. Every claim about current behaviour carries a
`path:line` or a quoted line; every measurement names the command that produced
it. Where a thing could not be established it is marked as such rather than
filled in.

This supersedes the recommendation in the 2026-08-01 design note
(`DESIGN-parallel-builds.md`, deleted 2026-08-02 as superseded; recoverable
from history), which was **"A for now, and decide between B and C on evidence
from a real run."** It does not supersede the reasoning there, most of which
still holds and is quoted where this document relies on it.
It supersedes the recommendation on one ground: the evidence that note asked
for was never collected, and could not have been, because the parallelism it
proposed to measure had never once executed. `a9edc42` (2026-08-02) says so in
its own subject line, "Pass --max-parallel to the child that was supposed to
receive it", and in its body: *"the parallelism that shipped on 2026-08-01 has
never executed."* Waiting for evidence from a mechanism that cannot run is not
a decision to wait. It is a decision not to decide.

---

## 1. Why it is refused today, and whether that reason still holds

### The refusal, in four places

The declaration exists. `plimsoll/db.py:550`:

    ALTER TABLE item ADD COLUMN parallel INTEGER NOT NULL DEFAULT 0;

It is honoured only for inquiry items. `plimsoll/isolation.py:160`:

    return bool(parallel) and kind == "inquiry"

The batcher applies the same test independently, so a build item cannot enter a
batch even if `is_parallel` were changed. `plimsoll/isolation.py:219`:

    if not (parallel and kind == "inquiry"):

And the checklist parser refuses the combination outright rather than
downgrading it. `plimsoll/plan.py:958` (and again at `:1630` for
`grow_frontier`):

    not (parallel and kind == "build"),

with the message at `plimsoll/plan.py:959-961`:

    parallel is for inquiry items only — a build item changes the shared
    tree, and one confined to parts/<id>/ has not built anything. Drop
    parallel, or make it an inquiry item.

The planner is told the same thing in the tool description it plans against,
`plimsoll/plan.py:141`: *"parallel is for inquiry only. A build item changes the
shared tree, so it is never parallel."*

### The recorded reasoning

`plimsoll/isolation.py:41-45`, the module docstring's closing paragraph:

> **Parallel is opt-in and per item** (`item.parallel`, schema v14, default 0).
> Build items are refused outright: their whole purpose is to change the shared
> tree, and a build item confined to a scratch directory has not built anything.
> Every run authored before this existed is serial by default, which is the
> direction a mistake should fail in.

`SCHEMA.md:156-160` states it as a schema fact:

> `parallel` (schema v14) declares an item safe to run at the same time as its
> siblings. It is honoured only for `kind='inquiry'`: a build item's purpose is
> to change the shared tree, and one confined to a scratch directory has not
> built anything.

And `5d4abd5`'s commit message gives the design premise the restriction hangs
off:

> The unit of isolation is a directory, `parts/<item_id>/`, not a git worktree.
> No checkouts, no repo copies, and no merge conflicts as a brand new failure
> mode the harness has no concept of.

`2657651` records why the refusal is at parse time rather than a silent
downgrade:

> `parallel` on a build item is refused at parse time rather than silently
> downgraded. `isolation.is_parallel` would run it serially anyway, and a
> checklist that reads parallel while running serially is worse than one that
> never claimed to be: the operator has no way to spot the difference.

### Does it still hold?

The narrow claim holds and is not the interesting one. A build item confined to
`parts/<item_id>/` has not built anything: that is true, and it is true of the
*directory* isolation, not of concurrency. It is an argument against one
mechanism, and it has been read since as an argument against the goal.

Four of the premises around it have moved.

1. **"No merge conflicts as a brand new failure mode."** This was the real
   objection, and it was stated without measurement. It is now measured, on
   this project's own largest build checklist, in §3 below: of 45 pairs of
   items, **2 collide outside one shared ledger document**. The conflict rate
   is not the objection it was assumed to be, and the conflicts that do exist
   are concentrated in a file class the project already knows how to handle.

2. **Declared scopes were advisory and are now load-bearing.** Freeze refuses a
   dependency edge whose two items declare no file in common
   (`plimsoll/plan.py:584`, `validate_dependency_justification`, schema v16),
   so the checklist can no longer chain independent work into a line to be
   safe. `scope.exceeded` already reports a footprint that left its scope
   (`plimsoll/loop.py:564-579`). Both of those were built for other reasons and
   both are inputs a batcher could use. Against that: §3 measures what the
   declarations are actually worth, and for the fixrun checklist the answer is
   nothing.

3. **The escape door is shut and reported.** On 2026-08-02 a write outside a
   parallel item's part directory became refusable at the tool seam
   (`plimsoll/step_tools.py:148`) and reportable at commit
   (`plimsoll/repo.py:152`, `plimsoll/isolation.py:112`). The 2026-08-01 design
   could lose work silently; this one cannot. That changes what a wrong
   isolation decision costs.

4. **The feature has still never run.** `a9edc42` fixed `detached.start`
   dropping `max_parallel` on the floor, and `--detach` is how every real run
   starts. The four inquiry items of `r_b2c588921361` that PLAN marked
   `parallel: true` (`evidence/fixrun/checklist.yaml`) committed at 17:05:56,
   17:13:38, 17:24:41 and 17:30:21 on 2026-08-01: strict sequence, no overlap,
   and the merge item that depends on all four followed at 17:38:20. So the
   premise "we have parallelism for inquiry and
   want it for build" is itself not established by any run. Inquiry parallelism
   is untested in production too.

**Two-sentence answer.** It is refused because the only isolation the harness
has is a scratch directory, and a build item confined to one has not built
anything; that specific claim is still true. The argument built on top of it,
that a real isolation unit is not worth having because merge conflicts would be
an unbounded new failure mode, is now contradicted by measurement on this
project's own build checklists, and the note that recorded it asked for
evidence from a run that the harness was incapable of performing.

---

## 2. What actually breaks if the restriction is simply lifted

There are two ways to lift it and they break differently. Both were traced
through the code; neither was run, because both are obviously wrong and
running them would put the harness's own repository in the state under
discussion.

### 2a. Lift it and let a build item take a part directory

Change `plimsoll/isolation.py:160` to `return bool(parallel)` and the same at
`:219`, and drop `plimsoll/plan.py:958`. Then for a build item
`isolation.scope_of` (`plimsoll/isolation.py:184`) returns
`parts/<item_id>`, and `loop.run_item` scopes four operations to it.

- The commit takes the part directory and nothing else.
  `plimsoll/loop.py:514-520` passes `scope=isolation.part_pathspec(item_id)`
  into `repo.commit_item`, which stages `parts/<id>` at `plimsoll/repo.py:198`.
  A build item's edits to `plimsoll/queue.py` are not in that pathspec. **The
  item's entire output is committed by nobody.**
- Those edits are then reported and destroyed. `plimsoll/loop.py:454` calls
  `out_of_part_changes`, which returns every path outside `parts/` that is not
  one of the four `HARNESS_DOCUMENTS`, and `:546` emits `scope.exceeded` with
  the detail *"written outside the item's part directory: not committed, and
  discarded by the next worktree reset"*. That is the honest outcome the
  escape-door work of 2026-08-02 was built to produce, and for a build item it
  fires on every item, every time, which is the exact condition
  `plimsoll/isolation.py:96-99` warns about: an event that fires always
  *"would teach an operator to ignore the one event that means something."*
- On the `LoopExecutor` path the writes never even happen:
  `plimsoll/step_tools.py:148` refuses a write outside `write_scope`. The item
  cannot do its work at all.
- On the `DelegateExecutor` path they do happen, because `claude -p` owns its
  tool loop, runs with `--permission-mode bypassPermissions`
  (`plimsoll/executor.py:189`) and `cwd=worktree` (`:199`), and the harness
  never sees a write until it is on disk.
- The retry reset inverts. `plimsoll/loop.py:334` calls
  `isolation.reset_part`, which is `shutil.rmtree` of the part directory
  (`plimsoll/isolation.py:180`). A failed build item's real edits to
  `plimsoll/` survive into its own retry, and into every later item.
  `repo.reset_worktree`'s stated reason for existing, `plimsoll/repo.py:58`,
  is that *"a failed attempt's debris could even make the retry's verify pass
  spuriously"*, and that protection is gone.

So the one-line change produces a run that appears to work, commits nothing,
reports every item as having escaped its scope, and leaves the tree dirty. It
is not a partial implementation; it is a silent no-op with events.

### 2b. Lift it and give a build item the whole tree

The alternative is to let `scope_of` return `None` for a parallel build item,
so it commits `git add -A` as today, and simply run two of them at once. This
is the version worth tracing, because it is what "just allow it" means to
someone reading the dispatcher.

**Whole-tree staging steals a sibling's work.** `plimsoll/repo.py:198`:

    _git(root, "add", "-A" if scope is None else scope)

under `COMMIT_LOCK`. The lock makes the add and the commit atomic against
another *thread*, which is exactly the bug `stage_all`'s docstring records
being caught by `test_each_item_committed_only_its_own_work`
(`plimsoll/repo.py:143`). It does not make the tree stop containing the
sibling's half-written files at the moment the `-A` runs. One item's commit
carries the other's work in progress. That is not a race that fails; it is a
race that succeeds and produces a wrong commit.

**A retry deletes a sibling outright.** `plimsoll/loop.py:332` calls
`repo.reset_worktree`, which is `git reset --hard` then `git clean -fd`
(`plimsoll/repo.py:65-66`). It is **not** taken under `COMMIT_LOCK`. A sibling
mid-EXECUTE loses everything it has written, with no event: this is the failure
`plimsoll/isolation.py:13-15` names as the reason the scoped reset exists.

**Every receipt expires.** The gate compares the receipt's `tree_sha` against
the tree at gate time (`plimsoll/receipts.py:253-258`, verdict `stale`), and
`worktree_sha(root, None)` hashes the whole tree
(`plimsoll/receipts.py:65`). A sibling saving any file between an item's verify
and its gate expires an honestly earned receipt. `plimsoll/loop.py:442` then
takes `record_failure`, which retries, which resets the whole tree, which
destroys the sibling, whose own receipt then also expires. The failure
cascades rather than isolating.

**git's index is one file and two writers collide.** Measured with a throwaway
script, since deleted: a scratch repository under `/tmp` with 600 dirty files,
four threads barriered together, each running `git add -A` five times. 15 of
the 20 calls failed, all of them with:

    fatal: Unable to create '.../.git/index.lock': File exists.

    Another git process seems to be running in this repository, e.g.
    an editor opened by 'git commit'.

A `git add` racing a `git commit` in the same tree, eight rounds each, failed 11
times in 16 in the same harness. `plimsoll/repo.py:46`
passes `check=True`, so such a failure is a `CalledProcessError`. Nothing in
`run_item` catches it: the caught set is `TransientBackendError`, `AuthFailure`,
`EmptyExtraction` and `RefusingHumanOverwrite`. It propagates to
`lifecycle._drive_batch`, which records an `item.state_changed` event and
re-raises (`plimsoll/lifecycle.py:275-292`), and the run dies. A commit under
`COMMIT_LOCK` is safe against another thread's commit; it is not safe against
the unlocked `reset_worktree` above, nor against git run by anything outside
this process.

**The throwaway-index technique is relevant and already load-bearing.** Two of
the whole-tree reads are already safe. `repo._diff_vs_head`
(`plimsoll/repo.py:104`) and `receipts.worktree_sha`
(`plimsoll/receipts.py:67`) both set `GIT_INDEX_FILE` to a temporary file, so
they touch nothing shared. Measured in the same scratch repository: a
throwaway-index `git add -A` racing a real-index `git commit`, eight rounds
each, produced **0 failures**. `plimsoll/repo.py:96-100` claims exactly
this and the claim checks out. It is the technique any per-item design should
reuse, and it is why `out_of_part_changes` can run a whole-tree `add` beside a
sibling's scoped one.

**Verifies run in the shared tree, and a concurrent editor breaks them.**
`plimsoll/verify.py:62` runs each verify with `cwd=root`. For this project's
own build items that verify is the whole suite: `evidence/fixrun/checklist.yaml`
carries twelve bare `.venv/bin/python -m pytest -q` verify commands, one for
each of its twelve build items, alongside each item's targeted `-k` one.

Measured with a throwaway script, since deleted, in a copy of this worktree's
tracked files under `/tmp` so the real tree was never touched:

| run | wall | result |
|---|---|---|
| one suite alone | 179s | 3 failed, 1010 passed |
| two suites concurrently, tree unchanging | 260s each | 3 failed, 1010 passed, both |
| one suite while a sibling rewrote `plimsoll/queue.py` | 326s | **11 failed**, 1002 passed |

Three tests fail in the copy for reasons unrelated to any of this (the copy is
not a git repository); they fail identically in all three runs, which is what
makes the comparison usable. Two conclusions, and the first corrects an
assumption in the brief that produced this document: two suites against an
*unchanging* tree do not see each other's half-written state. They coexist,
produce identical results, and finish faster together (260s) than one after the
other (358s). What breaks a verify is a sibling **editing**, and it breaks it by
eight extra failures in modules unrelated to the file being edited
(`test_watcher_spawn`, among others). Nothing about those failures says
"a sibling edited the tree"; they read as ordinary defects. The same mechanism
can as easily produce a spurious pass, and there is no receipt field that would
show the difference.

**The harness's own writes land at the run root.** `audit.append_devlog` writes
`DEVLOG.md` there (`plimsoll/loop.py:505`), `plimsoll finding` regenerates
`FINDINGS.md` there (`plimsoll/findings.py:349`), `blocked.write_blocked` and
`assumptions` likewise. `plimsoll/isolation.py:102-109` excludes all four from
the escape report by name, and says why that is not a fix:

> That a parallel item's scoped commit never takes these either is a real and
> separate gap: the next serial item's `git add -A` sweeps them up, and a
> serial retry's `git reset --hard` reverts them.

`LATER.md:477-505` is the section, recorded today, and its closing sentence is
the honest part: *"this gap is now silent again by deliberate choice rather
than by oversight."* Creation of `DEVLOG.md` is now exclusive under an
`fcntl.flock` on the file itself (`plimsoll/audit.py:217`), which is
cross-process and therefore stronger than `COMMIT_LOCK`; the reasoning at
`plimsoll/audit.py:187-198` is worth reading before designing anything here,
because it is the one place in this codebase that gets process-crossing locks
right. `FINDINGS.md` and `BLOCKED.md` have no such lock; both are whole-file
regenerations from SQLite, so a lost race costs a stale rendering until the
next write rather than lost data.

### What `COMMIT_LOCK` does and does not protect

`plimsoll/isolation.py:73`:

    COMMIT_LOCK = threading.RLock()

- **Protects**: two harness threads staging and committing in the same process.
  Held across add, commit and the `rev-parse HEAD` that reads back the sha
  (`plimsoll/repo.py:197-206`), so no item is attributed another's commit.
- **Does not protect**: `repo.reset_worktree` (not taken under it),
  `receipts.worktree_sha` and `repo._diff_vs_head` (they do not need it),
  anything a verify command runs, and anything any other **process** runs. It
  is a `threading` lock. `plimsoll/audit.py:188-198` states the distinction
  explicitly, contrasting its own flock with *"a `threading` lock like
  `isolation.COMMIT_LOCK`"*, which *"holds across the process boundary, and
  this harness crosses that boundary routinely."*

The working agent's session is one of those processes, and it demonstrably runs
git. Commit `03287e0` of run `r_b2c588921361` was made by the agent inside its
EXECUTE step, not by the harness: the COMMIT step's own note, recorded as the
body of the harness's following commit `476d32d`, opens *"**Committed**
`03287e0` on `main`, 2 files, +2 -0"* and goes on to describe pinning
`plimsoll <noreply>`, `--no-gpg-sign` and `core.hooksPath=/dev/null` by hand.
Nine of the sixteen item ids in this repository's history carry two commits
rather than one. I confirmed the cause for that one; for the rest it is an
inference from the same shape, a work commit and a harness commit seconds
apart under one item id.

That behaviour was induced by verifies of the form
`git log --grep='D10:' 0e233ba..HEAD`, which `evidence/fixrun/checklist.yaml`
contains and which `plan.validate_verify_targets` (`plimsoll/plan.py:700`) now
refuses at freeze. So the specific cause is closed. The general fact is not:
nothing prevents a delegate from running `git commit`, and any design that
assumes the harness is the only writer of the index is assuming something the
harness does not enforce.

---

## 3. The candidate designs, and what they cost

### The measurement that separates them

Two questions decide between these, and both are now answered on real data
rather than intuition.

**How much of a build item is model time?** From the item commit timestamps of
`r_b2c588921361`'s build items (2026-08-01 21:40:36 through
2026-08-02 00:22:14, eleven commits): ten intervals, mean **16.2 minutes**,
range 10.0 to 22.6.
The verify inside that is one full suite run, measured above at **179 seconds**
plus a targeted `-k` run and a negative control. So roughly 85 to 90 per cent of
a build item's wall clock is the model session, which is network-bound, not the
verify, which is CPU-bound. Concurrency on the model phase is nearly free;
concurrency on the verify phase is not (two suites on this four-core box cost
1.45x each).

**How often would concurrent build items actually conflict?** Measured with a
throwaway script, since deleted, on the ten D-numbered build items of the
fixrun (work commits `ac3592c`, `dc1cf06`, `c78f7a7`, `a005550`, `efc7c85`,
`4174655`, `7496e3e`, `bce9e88`, `8b915fe`, `adca32e`). Each item's diff
against its own parent is reduced to the set of pre-image line ranges it edits,
widened by git's three lines of context; two items collide when any pair of
ranges in the same file overlaps, which is the condition under which landing one
makes the other fail to apply.

| | colliding pairs, of 45 |
|---|---|
| all files | **37** |
| excluding `DIVERGENCES.md` | **2** |
| excluding `DIVERGENCES.md`, `SPEC.md`, `tests/test_spec_amendments.py` | **2** |

The two are `D7`/`D6` in `plimsoll/loop.py` and `D8`/`D1` in `plimsoll/cli.py`.
Thirty-five of the thirty-seven collisions are one file: `DIVERGENCES.md`, the
shared ledger every one of the ten items was instructed to write a row into.

> **Correction, 2026-08-02.** Stage 0 rebuilt the throwaway as
> `scripts/commutability.py` and the numbers above are wrong in both
> directions. The correct figures for the same run, over all eleven build items
> and 55 pairs, are **39** colliding pairs across all files and **6** in code
> alone.
>
> The throwaway was wrong twice. It gave a created file no pre-image line
> range, so a creation could never overlap anything, and it therefore missed
> four real collisions in `tests/test_spec_amendments.py`, which `D2` creates
> and `D3`, `D5` and `D9` each edit. And its ranges were inclusive at both
> ends, so two hunks that merely abut counted as colliding: `D8` and `D1` abut
> at `plimsoll/cli.py:217` and both apply, so one of the original two is not
> real. The surviving genuine code collisions are `D7`/`D6` in
> `plimsoll/loop.py`, `D10`/`D1` in `plimsoll/cli.py` (contaminated: three
> operator cherry-picks landed inside `D10`'s window), and the four on that one
> shared test file. The conclusion is unchanged and slightly strengthened: the
> dominant conflict source is still one shared document, 36 of the 39.
>
> The same measurement over five further runs gives **10 of 173** pairs
> colliding in code and **62 of 173** with shared ledgers counted. Four of the
> six runs have a code rate of exactly zero. That is stage 0's falsifiable
> condition answered: it does not fire, and the plan proceeds to stage 1.

This is base-independent and textual. It predicts whether a patch applies. It
does not predict semantic conflict, where two changes apply cleanly and the
suite fails anyway. Nothing here measures that, and only a re-verify catches it.

### A. Leave it

Build items stay serial. Costs the wall clock above: the fixrun's twelve build
items at a mean of 16.2 minutes is about 3.2 hours, of which roughly 2.8 hours
is model time that four workers could overlap.

Nothing else. This is the option that has won every time so far, and the reason
it keeps winning is that it is the only one with no build cost, not that it is
the only one with no risk. It has its own failure mode, recorded in
`LATER.md:106`: mechanism that exists and is reached by nothing. `parallel`,
`--max-parallel`, `isolation`, `capacity.affordable_workers` and 428 lines of
`tests/test_parallel_items.py` are all built, all correct, and reachable today
only by inquiry items, which have themselves never run concurrently. A. is not
"leave it as it was". It is "keep paying for machinery nothing uses."

### B. Real worktrees per item, merged at a barrier

Each item gets `git worktree add` on its own branch; a join merges them.

Measured facts about the mechanics, in the same scratch repository:

- Two worktrees cannot hold the same branch. `git worktree add ../wt main`
  exits 128 with *"fatal: 'main' is already used by worktree at ..."*. So
  worktree-per-item forces branch-per-item forces a merge. This is git's
  constraint, not a design choice, exactly as the 2026-08-01 note recorded.
- A worktree can be created from a linked worktree; the admin directories all
  land under the *main* repository's `.git/worktrees/`.
- `git reset --hard` and `git clean -fd` in one worktree do not touch another.
  This is the property that makes the retry reset safe again.
- Two worktrees on two branches, ten commits each, concurrently: **0 failures**.
  Each linked worktree has its own index, so `index.lock` contention
  disappears.
- Cost per worktree on this repository: 282 tracked files, **3.9 MB**
  materialised. `.git` is not duplicated; a linked worktree's `.git` is an
  83-byte file reading `gitdir: /home/edward/Projects/build-harness/.git/worktrees/<name>`.
  Disk is not the objection, confirming the 2026-08-01 measurement.

Costs to build: a worktree lifecycle (create, prune, prune after a crash), a
merge step, and conflict as a state the checklist, the retry ladder and
`BLOCKED.md` have no concept of. Costs at run time: one merge per item plus the
receipt question. Residual failure class: **what a receipt means after a merge**.
A receipt binds to the tree its verify ran against (`SCHEMA.md:293`); after a
merge that tree does not exist. Carrying the tick across the merge is precisely
the quiet lie the gate exists to prevent, and it is invisible, because a merged
commit with a green tick looks identical either way.

One further interaction, not previously recorded. `safety.assert_not_main_checkout`
(`plimsoll/safety.py:169`) refuses a root whose `.git` is a directory with a
non-empty `worktrees/`, and `detached.start` calls it before every launch
(`plimsoll/detached.py:212`). A run rooted in a linked worktree is unaffected,
because its `.git` is a file. A run rooted in a *main* checkout with no linked
worktrees is allowed today, and creating per-item worktrees under it would make
every subsequent `detached.start` on that root refuse. That is a resume path
turning into a hard refusal because of state a previous run left behind. I did
not test this; it follows from reading the two functions, and it is cheap to
check before building anything.

### C. Serialise the landing, parallelise the work

Each item does PREPARE and EXECUTE in its own worktree, concurrently. Nothing
verifies, commits, resets or writes a harness document there. At a barrier, in
ordinal order, one item at a time, the harness applies that item's diff to the
real tree and then runs `run_item`'s existing tail against it: verify, gate,
DEVLOG, mechanical commit, scope diff.

What this buys that B does not:

- **The receipt question does not arise.** The verify runs in the real tree,
  after the apply, exactly as today, and `worktree_sha(root, None)` hashes the
  whole real tree. `SCHEMA.md`'s gate is untouched. `DESIGN-DEBT.md:786-789`
  flags scoped hashing as *"under-defended in the tree"*; this design does not
  add to that debt, where B and D both do.
- **One item, one commit, harness-made, in ordinal order.** SPEC.md §9 is
  untouched. Bisect still works, because each commit is a tree that passed that
  item's verify.
- **Conflict already has a place to go.** An apply that conflicts, or a verify
  that fails after a clean apply, is an ordinary recorded failure:
  `att.record_failure` (`plimsoll/attempt.py:395`), reset to the last commit,
  retry from the new tip with the conflict in the retry's prior-attempt context
  (`plimsoll/attempt.py:126`). No new state, no human resolver, no authority
  question. The retry costs one item's model time, which is the same thing a
  failed verify costs today.
- **The barrier is where the whole-tree operations already live.** `git add -A`,
  `git reset --hard` and `worktree_sha` all run there, serially, with nothing
  else touching the real index. `COMMIT_LOCK` becomes unnecessary rather than
  load-bearing.
- **The venv problem shrinks.** Each worktree needs to be importable for the
  agent to run tests while working, and `pyproject.toml` declares
  `dependencies = []`, so the only thing `.venv` supplies is pytest. Measured:
  running `/home/edward/Projects/build-harness/.venv/bin/python -c "import
  plimsoll; print(plimsoll.__file__)"` with the cwd set to a copy of this tree
  printed the copy's path, not the main checkout's, despite `plimsoll` being
  installed editable into that venv. The shared interpreter resolves to the
  worktree it is run in. That needs re-checking on the real thing rather than a
  copy, but it means no venv per worktree.

Costs to build. This is the honest part, and it is the largest of the four:
`loop.run_item` is a single narrative (`plimsoll/loop.py:177-580`) and this
splits it in two at the verify. The split is along a seam the module already
has, since everything from `queue.start_verifying` at `:409` onward is the
landing, and everything before it is the work. But it is a split, and D15
(`a547a54`, `2f05c3e`) has just finished making that function readable.

Costs at run time: rework. An item whose sibling landed first may have to redo
its work. From §3's measurement, on real data, that is 2 pairs of 45 textually,
plus an unmeasured semantic rate. And the barrier's verifies stay serial, so a
batch of four costs four suite runs back to back, about 12 minutes on top of
roughly 16 minutes of overlapped model work, against 65 minutes serial.

Residual failure class: **semantic conflict**. Two diffs apply cleanly, the
suite passes for item A, and item B's own change is silently made wrong by A's.
The barrier's re-verify catches it if the suite covers it and does not if the
suite does not. That is the same exposure the serial loop has today, item to
item, so it is not a new class; it is a more frequent instance of an old one.

### D. Dependency-directed batching in one tree

Run only the items the checklist declares independent, in the shared tree,
trusting `item_scope` to keep them apart, with the check promoted from advisory
to enforced.

Measured yield on the two real build checklists in `evidence/`:

- `evidence/fixrun/checklist.yaml`: twelve build items. Six declare
  `["plimsoll/", "tests/", "DIVERGENCES.md"]`, identically. Four declare
  `["SPEC.md", "DIVERGENCES.md"]`. One declares `["tests/"]`, one
  `["DIVERGENCES.md", "parts/baseline/"]`. **Every one of the twelve declares
  `DIVERGENCES.md`.** Batches formable: zero.
- `evidence/debtrun/checklist.yaml`: four build items, declaring
  `["DESIGN-DEBT.md", "parts/"]`, `["LATER.md"]`, `["README.md"]`, and one with
  no scope at all. Three could batch; the fourth is unscoped and therefore
  cannot be shown to be safe.

The declarations are coarser than the footprints. The six fixrun items that all
declared `plimsoll/` identically actually touched, in order, `progress.py`;
`audit.py`+`e2e_closed.py`+`loop.py`; `loop.py`+`safety.py`;
`blocked.py`+`lifecycle.py`+`loop.py`; `assumptions.py`+`cli.py`+`findings.py`+
`interpret.py`+three e2e drivers; and `bounds.py`+`cli.py`+`lifecycle.py`.
Three of the six met in `loop.py` and two in `cli.py`, and the hunk measurement
above says exactly two of those meetings were close enough to conflict.
Enforcing the declaration refuses work that was safe; asking PLAN for a
declaration fine enough to be useful asks it to predict a footprint before the
work is done.

Costs to build: least of the four, since `scope.in_scope` and `item_scope`
exist. Costs at run time: none. Residual failure class: **an item that writes
outside its declared scope corrupts a sibling, and the check fires after the
commit** (`plimsoll/loop.py:561-563`: *"advisory by construction, emitted after
`commit.made`"*). Making it blocking means refusing a commit for work already
done and paid for, which is a doctrine change, not a flag.

D is not worthless. It is the cheapest way to get *some* build concurrency, and
on debtrun-shaped work it would have run three items together. It cannot serve
fixrun-shaped work at all, and fixrun-shaped work is what the operator is
asking about.

### E. Two things considered and rejected

**Patch-application into `parts/<item_id>/`**, floated as an open question in
the 2026-08-01 note, quoted here in full because that note has since been
deleted: *"Is there a shape where build items write to `parts/<item_id>/` as
inquiry items do, and a join applies them as patches? That would reuse the
existing isolation wholesale and turn conflicts into a patch-application
failure, which at least has an exit code. Unexplored."* It reuses the existing isolation
wholesale and turns conflicts into an exit code. It fails on the verify: an item
that produces a patch has not run its own tests against its own change, so its
receipt attests to nothing, and the tick would have to move to the join. That is
one item, one commit, abandoned.

**Run-level parallelism instead of item-level**: N runs, N clones, one operator
merge. Costs nothing to build, since `detached.start` already refuses a second
loop on one root (`AlreadyRunning`) and a clone per run is what the fixrun
already did. It does not answer the question, because the unit the operator
wants concurrent is the item within one checklist, and splitting one checklist
across runs loses the queue, the dependency graph and the single event stream
that make it one run.

### Recommendation

**C, staged as in §5.** It is the only one of the four that leaves SPEC.md §9
and SCHEMA.md's gate exactly as they are, and the receipt semantics are the part
of this system that is worth the most and is easiest to quietly break. Its
conflicts land on the existing retry ladder instead of needing a new state. Its
cost is concentrated in one refactor of one function, which is a cost that can
be paid once and inspected, rather than spread across the gate, the checklist
and `BLOCKED.md`.

---

## 4. What "built and tested" means here

The reason this keeps being deferred is that nobody wrote down what would prove
it works. Below is what would. Two project rules govern the shape.

*"A verification that has never failed is not evidence"* (`SPEC.md:567`). Every
acceptance test below names the control that makes it falsifiable.

*"The failure mode of this codebase is unreachable machinery"* (`LATER.md:106`,
eleven instances). So every test starts where a real caller starts, and one test
exists for each surface that has to be authored: the planner, the CLI, the
detached child. `a9edc42` is the precedent that matters most here:
`child_argv` rendered `--max-parallel` correctly and `test_executor_select.py`
proved it, and `start()` dropped the argument, so the feature shipped and never
ran. *"What nothing tested was whether anyone calls it that way."*

### 4.1 What proves two build items ran genuinely concurrently

Being allowed to is not evidence. `isolation.parallel_batch` returning two ids
proves a query, nothing more.

**T1. A barrier inside the work phase.** Two build items, driven through
`lifecycle.run_loop` with `max_parallel=2`, with a scripted executor whose
EXECUTE step waits on a `threading.Barrier(2)` with a timeout. A serial
dispatcher cannot pass this test: the first item blocks forever and the barrier
raises `BrokenBarrierError`. This is a proof rather than an observation, and the
pattern is already in the tree at `tests/test_parallel_items.py:238`, which
barriers four threads to maximise commit overlap.

*Control*: the same test with `max_parallel=1` must fail on the barrier timeout.
`tests/test_parallel_items.py:307` is the existing example of this shape, and
its docstring names it: *"The negative control on the dispatcher."*

**T2. Recorded attempt intervals overlap.** After a real (faux-backend) run of
a two-item parallel batch, assert that the two items' `attempt.started_at` and
`ended_at` intervals intersect. This is the check that reads the data the
harness already writes, and it is the check that would have caught the
`--max-parallel` bug: `a9edc42` diagnosed that bug by noticing *"each attempt
starting in the same second the previous one ended."*

*Control*: the same assertion against a `max_parallel=1` run must report
non-overlap.

**T3. Reachability, three tests, one per authoring surface.**

- PLAN can author it: `emit_checklist` with `kind: build, parallel: true` is
  accepted and the item row carries `parallel = 1`. Today
  `plimsoll/plan.py:958` refuses it, and lifting `isolation.is_parallel`
  without lifting this reproduces `2657651` exactly: a column no planner can
  set.
- The operator can reach it: `cli.main(["run", ..., "--max-parallel", "3"])`
  reaches `run_loop` with 3.
- The detached child receives it: drive `detached.start` and read the argv it
  hands to `Popen`. This one already exists, as of today:
  `tests/test_detached_max_parallel.py:51`, added by `a9edc42`, with the two
  controls that make it mean something (`test_a_different_ceiling_is_not_hardcoded`,
  `test_serial_stays_silent`). Nothing new is needed here; it is listed because
  the equivalent is missing for the other two surfaces.

### 4.2 What proves neither corrupted the other's work

**T4. Each commit contains exactly its own item's footprint.** For each item in
the batch, `git show --name-only <that item's commit>` equals the set of files
that item wrote, and contains no file another item wrote. This is
`test_each_item_committed_only_its_own_work` (`tests/test_parallel_items.py:281`)
generalised from part directories to real source files, and the existing test's
docstring already calls it *"the property the whole feature is for."*

*Control*: an item that deliberately writes into a file inside a sibling's
footprint must be reported, not silently committed under the wrong item's name.

**T5. Every item's commit is a tree that passes that item's verify.** For each
item commit, check it out into a scratch worktree and re-run that item's verify
commands there. This is what bisect assumes and what the receipt claims. It is
the test that distinguishes "the batch landed" from "the batch landed in an
order where each step was actually green", and it fails for any design that
carries a receipt across a merge.

*Control*: a deliberately reordered landing, where item B's commit is made
before item A's work is applied but its receipt was earned after, must fail this
test.

**T6. Nothing was lost.** The union of the batch's committed diffs equals the
union of what the items wrote. Concretely: no `scope.exceeded` event with the
part-directory detail, no file present in a worker's worktree at the barrier and
absent from history, and `git status --porcelain` clean at the batch boundary.

*Control*: a worker that writes a file the landing phase is not told about must
make this test fail. That is the same failure the escape-door work of
2026-08-02 exists to make loud, and it must stay loud.

**T7. A retry does not destroy a sibling.** One item of a batch fails its verify
and takes the retry path while a sibling is mid-work. The sibling's files still
exist afterwards. `tests/test_parallel_items.py:147` is the part-directory
version of this test; the build version is the whole point, because
`repo.reset_worktree` is the operation that would delete the sibling and it is
not taken under `COMMIT_LOCK`.

*Control*: the same test against a build dispatcher with per-item isolation
removed must fail, and must fail by finding the sibling's file gone rather than
by an exception.

### 4.3 The one measurement that is not a test

**M1. The conflict rate, per run.** `scope.exceeded` already reports a footprint
that left its scope. The barrier should emit an event for every apply that
conflicts and every post-apply verify failure, and `progress` should show the
count. A parallel build run whose conflict rate is high is a run whose checklist
was wrong, and that is information for the operator and for PLAN, not a defect
in the dispatcher. Without it, the first bad checklist will read as the feature
being broken.

### 4.4 What none of this proves

None of the above proves the *semantic* conflict case: two changes apply
cleanly, both verifies pass, and the combination is wrong in a way no test in
the suite covers. That is not provable by any test the harness can run; it is
bounded by suite coverage, and the honest statement is that parallel build items
raise the value of suite coverage and do not change what happens when it is
absent.

---

## 5. A staged plan

Ordered so the riskiest assumption is tested first and cheapest, and so the
operator has the thing asked for at the end of stage 2 rather than stage 5.

### Stage 0. Measure commutability. Done once, in this document.

**Riskiest assumption**: that a build item's work, written against a base,
still applies after siblings have landed. **Cost**: an afternoon, no code in
`plimsoll/`. **Result, already in hand**: 2 colliding pairs of 45 on the fixrun,
37 of 45 if the shared ledger is counted. **Value**: it has already changed the
design, by identifying that the dominant conflict source is one document rather
than the code.

What is left in this stage: rebuild the throwaway as a small tool that takes a
run id and reports the collision matrix for its build items, and run it against
every multi-item build run in `evidence/`. If a second checklist shows a
code collision rate near the ledger's, stage 2 is not worth building and this
plan should stop here. That is the falsifiable condition, and it costs nothing
to check.

### Stage 1. Split `run_item` at the verify, and land in the real tree. Still serial.

`run_item` becomes two phases with an explicit hand-off: **work** (claim,
reset, PREPARE, EXECUTE) in a per-item worktree, and **land** (apply, verify,
gate, DEVLOG, commit, scope diff) in the real tree. Ship with `max_parallel=1`,
so exactly one item is ever in flight and the base never moves under anyone.
No conflict is possible at this stage by construction.

**Independently valuable**: the work phase stops happening in the tree that the
harness's own documents, database and verify live in. That is the hazard class
`fix/safe-path` (`51fb8d7`) fixed for spawned children and could not fix for the
agent itself. `DEVLOG.md:283-284` is the same family: *"Running the harness from
a working directory that contains a `plimsoll/` package uses that copy. Nothing
warns."*

**Acceptance**: the existing 1013-test suite passes unchanged, plus T4, T5 and
T6 for a single item. The whole apply-and-verify path is exercised serially
before anything runs at once. **Riskiest thing it tests**: that an item's diff
can be moved from a worktree into the real tree without losing anything, which
is the mechanic every later stage depends on.

**Honest cost**: this is the big refactor, and it lands with no visible gain to
an operator. It is stage 1 because doing it under concurrency is how the
concurrency gets blamed for its bugs.

### Stage 2. Let the work phase run concurrently. The barrier stays serial.

> **Amendment, 2026-08-03: the barrier is a hand-off, not a wait.** This stage's
> sentence stays exactly true and is now enforced differently.
> `LandingOrder.wait_for_turn` is gone. One lander walks the frozen checklist
> order (`LandingOrder.drain`), so ordinal order and one-landing-at-a-time are
> structural rather than a rule every worker independently obeyed. What changed
> is who pays for the wait: an item hands its landing over (`defer`) and its
> worker starts the next item, where before it sat idle holding a slot. Run
> `r_b03a05f4933d` measured the cost of the old shape at 16, 15 and 12 minutes
> of idle worker time on one batch, while two `ready` items went unclaimed for
> the whole run. `--max-parallel` now bounds concurrent model sessions rather
> than the size of a dispatch.

`parallel_batch` learns build items; PLAN learns it may set them; the landing
phase runs in ordinal order at a barrier, one item at a time, unchanged from
stage 1.

**This is the stage the operator gets the thing asked for.** On the arithmetic
in §3, the fixrun's twelve build items at four workers go from about 3.2 hours
to roughly 1.25: three waves of overlapped model work at about 13 minutes each,
plus twelve suite runs back to back at the barrier at about 3 minutes each. The
saving is entirely in the model phase, which is the phase that is 85 to 90 per
cent of the cost.

**Acceptance**: T1, T2, T3, T7 and M1, with their controls.

### Stage 3. Conflict as a recorded outcome.

A conflicting apply, and a post-apply verify failure, become explicit: their own
error text on the attempt row, an event, and the conflict detail in the retry's
prior-attempt context so the retry knows the tree moved. The retry ladder and
`BLOCKED.md` need nothing new, because a conflict rides `record_failure`.

Stage 2 works without this, and treats a conflict as an opaque verify failure.
Stage 3 is what makes the failure legible, which is the difference between a run
an operator can debug and one they cannot.

### Stage 4. Reduce the shared-document conflict class.

35 of the fixrun's 37 colliding pairs collided only in `DIVERGENCES.md`, because
every item was told to append a row to one ledger. The project already has the
answer for this shape. `SCHEMA.md:177-179`: *"Findings need nothing at all: they
already go through SQLite, and `FINDINGS.md` is regenerated whole from the table
on every insert."* The same treatment for per-item ledger rows removes the
dominant conflict source. It also closes `LATER.md:477`, the gap where a
parallel item's own `DEVLOG.md` and `FINDINGS.md` writes leave its part
directory.

Last because it is the only stage whose value is entirely conditional on the
earlier ones, and because it touches documents a human also edits.

> **Amendment, 2026-08-02.** The stage is not renumbered and the plan above is
> left as it was made. What is amended is one sentence of its reasoning: *"the
> only stage whose value is entirely conditional on the earlier ones"* is no
> longer true, and the case for doing this change first rather than last is now
> the stronger one. Three things, none of which was known when the stage was
> written.
>
> **It closes a defect on parallelism that already ships.** `LATER.md:477`, "A
> parallel item's own DEVLOG and FINDINGS writes leave its part directory", is a
> live bug on *inquiry* items, which are parallel today. `audit.append_devlog`
> writes at the run root, outside the scoped commit, so a parallel item's DEVLOG
> entry is never in its own commit. A DEVLOG that is a rendering of a table has
> no run-root file for an item to miss. That value is available at
> `max_parallel > 1` on inquiry items, which is stage 0's starting condition,
> and does not wait on stages 1 to 3 at all.
>
> **It removes a lock that exists today.** `4eaa950`, "make the DEVLOG creation
> exclusive, not just the append", added an `fcntl.flock` on `DEVLOG.md` because
> three threads barriered at the creation lost an entry in 195 of 200 trials.
> The lock is correct and it is the cost of the file being a store: a rendering
> of a table has no file-creation race to serialise. Deleting a lock is worth
> more than not adding one.
>
> **The shape generalises across runs, which one run could not show.** The
> numbers in this stage are the superseded ones: §3's correction above puts the
> fixrun at 36 of 39, not 35 of 37, and a reader who arrives at §5 without
> passing §3 would carry the wrong pair away. Re-derived 2026-08-02 by running
> `scripts/commutability.py` over four run roots under
> `/home/edward/Projects/scratch`: `r_b2c588921361` 39 of 55 colliding, 36
> driven by `DIVERGENCES.md`; `r_5568723a3f33` 18 of 36, driven by `COVERAGE.md`
> (15) and `RULED_OUT.md` (8); `r_f6dca96683df` 1 of 6, `COMPARISON.md`;
> `r_f0d47e59d627` 0 of 55. Four different documents, one shape, and a code-only
> rate of zero everywhere except the fixrun's 6, four of which are one shared
> test file. The conflict class this stage attacks is not a property of that one
> run's checklist.
>
> The third-party skill at `/home/edward/skills/wayfinder_skill.md` states the
> same thing as a design rule, from a document that has never seen this project:
> *"The map is an **index**, not a store. It lists the decisions made and points
> at the tickets that hold their detail."* The comparison is written up as the
> hand-added axis at the end of `DESIGN-DEBT.md`, under that file's addendum
> caveat.
>
> **Status: in flight, not done.** A change implementing the `DEVLOG.md` half is
> being written on another branch as this note is written, and is not in this
> tree at `119419b`. The per-run ledger half, which is the expensive one and the
> one that actually causes the 36, has nothing in flight and no design settled:
> the harness does not know those documents exist, since a checklist invented
> them per run. Neither half is complete and this note records the case for
> moving, not the move.

---

## 6. What I could not establish

- **Whether SPEC.md §11 rules this out.** It lists *"multi-agent orchestration,
  fan-out, agent trees"* as deliberately not built. A batch of checklist items
  on one queue with one item per worker is none of those, and `5d4abd5` already
  took that reading for inquiry items without recording that it had. I am
  reading it the same way and flagging that it is a reading.
- **Whether the venv result holds on a real worktree.** Measured on a `/tmp`
  copy of the tracked files, not on a `git worktree add`. The copy resolved
  `plimsoll` to itself despite the editable install pointing elsewhere. A real
  linked worktree should behave the same, and I did not verify it, because
  creating one writes to the shared `.git/worktrees/` of the repository this
  agent is running inside.
- **The `assert_not_main_checkout` interaction** in §3.B follows from reading
  `plimsoll/safety.py:169` and `plimsoll/detached.py:212`. I did not run it.
- **The semantic conflict rate.** §3 measures textual collision only. Nothing
  here says how often two cleanly applying diffs are wrong together, and I know
  of no way to measure it from this repository's history without re-running the
  suite at every combination.
- **Why two concurrent suites cost 1.45x each rather than 1.0x** on a four-core
  box. Oversubscription by the tests' own subprocesses is the obvious
  explanation and I did not confirm it. It matters only if a future design
  parallelises verifies, which C does not.
- **What the transport-abandon resume does to a per-item worktree.**
  `plimsoll/loop.py:327-334` skips the retry reset after a transport-exhausted
  abandon, because *"a retry resumes, never restarts"* and the model's written
  work is the state being resumed. Under stage 1 that state lives in a worktree,
  so the worktree has to survive between attempts rather than being created per
  attempt, and something has to prune the ones whose items never come back. I
  did not work out where that lifecycle belongs.

  > **Amendment, 2026-08-02, stage 1 as built.** Answered by removing the
  > premise. The worktree is per *attempt*, and a work-phase abandon lands its
  > partial work into the run root before releasing the claim, unverified and
  > uncommitted, which is precisely the tree the pre-split loop left behind for
  > the same reason. The next attempt seeds from that. §4's meaning is
  > unchanged, since the written work is not wiped; the worktree's lifetime
  > stays inside one `run_item` call; and nothing has to prune the worktrees
  > whose items never come back, because none survive. Three existing tests
  > kept their assertions unaltered as a result, because they simulate the
  > surviving work by writing into the run root, which is where it now is.
  > **Answered, 2026-08-02: yes.** All six items of run `r_bf597934b31e`
  > self-committed, unprompted, under `--permission-mode bypassPermissions`.
  > Stage 1 is designed for it rather than against it: the hand-off is a diff
  > between two tree objects read from the *working files*, so committed,
  > staged, dirty and untracked work all cross by one route and the patch
  > cannot tell which was which. That is why a cherry-pick was refused, since
  > it takes commits only and would drop everything the agent left dirty.

- **Whether the agent still commits on its own.** `03287e0` proves it did on
  2026-08-01, and `plan.validate_verify_targets` has since removed the verify
  shape that caused it. Whether a delegate under `bypassPermissions` does it
  unprompted is unknown, and it is the assumption most worth checking before
  stage 2, because a delegate running `git commit` in the real tree while the
  barrier is landing another item is the one failure none of §4's tests would
  catch.
