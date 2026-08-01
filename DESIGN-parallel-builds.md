# Design note: parallel build items

**Status: open question, not decided.** Recorded 2026-08-01 so the reasoning
survives the conversation that produced it, and so the decision is taken on
measurements rather than on intuition about cost. Nothing here is implemented.

---

## The question

Inquiry items can already run concurrently. Build items cannot, and the
question is whether they should.

The asymmetry is not an oversight. `isolation.is_parallel` requires
`kind == 'inquiry'`, and `plan._build_checklist` refuses `parallel` on a build
item at parse time rather than downgrading it silently. A build item's purpose
is to change the shared worktree; one confined to a scratch directory has not
built anything.

That means a checklist of code fixes runs serially no matter what
`--max-parallel` is set to. The nine-item fix run of 2026-08-01 is the first
real instance: nine independent changes, executed one at a time.

---

## What already exists

For inquiry items (`isolation`, schema v14, commit `b3ab40e`):

- A parallel item writes only inside `parts/<item_id>/`.
- The three whole-tree operations are scoped to it: the retry reset, the
  receipt's `tree_sha`, and staging.
- Commits are serialised under a process-wide lock rather than removed, so
  SPEC.md §9's tick-and-commit stays one atomic claim and one item is still
  one commit.
- A batch is all-or-nothing on the head of the queue, so a serial item never
  runs beside workers writing files.
- Findings needed nothing: they already go through SQLite, and `FINDINGS.md`
  is regenerated whole from the table on each insert.

The join is an ordinary DAG node. A triage item that depends on the parallel
set reads their directories and merges. `item_dep` already expresses it.

None of that generalises to a build item, because a build item's output *is*
the shared tree.

---

## What a git worktree actually costs

The intuition that a worktree per item means copying the whole project for
each item is wrong, and this note exists partly because that intuition was
stated in conversation before it was measured.

Measured on this repository at `7606e1c`:

| | Size |
|---|---|
| Tracked working files | 13M |
| `.git` (history + object database) | 7.7M |
| `.venv` (test environment) | 79M |
| **One `git worktree add`** | **2.3M** |

A worktree does not duplicate `.git` at all. Its `.git` is a 68-byte *file*
containing `gitdir: <main>/.git/worktrees/<name>`; objects, history and refs
are shared with the main checkout. 13M becomes 2.3M because everything
gitignored, the 79M venv included, is not materialised.

Four concurrent items would cost roughly 9MB of disk. **Disk is not the
objection.**

---

## The three real costs

### 1. The test environment, which is 35× the worktree

Each item must be able to import and test its own copy of the package. The
naive reading is a venv per worktree, and the venv is 79M against the
worktree's 2.3M.

This one is solvable and probably cheap: one shared venv holding only the
dependencies, with the package itself *not* installed, and each item running
with its own worktree on `PYTHONPATH`. Imports then resolve to the right tree
with no duplication. It is worth noting that the failure this avoids is
exactly the one that bit `model_served` on 2026-07-30, where a running process
held modules from a tree that had since changed underneath it.

### 2. Merge conflicts, which the harness has no vocabulary for

This is the objection that matters.

Git refuses to check out one branch in two worktrees at once
(`fatal: 'master' is already used by worktree at ...`), so worktree-per-item
forces branch-per-item, which forces a merge step. That is not a detail of the
implementation; it is git's constraint and it propagates all the way up.

Today the model is one item, one commit, one linear branch. A conflict is
neither a verify failure nor a test failure nor an exit 2. It is a state the
checklist, the receipts model and the retry ladder have no concept of, and the
retry ladder's answer to everything it does not understand is to re-run the
item, which will conflict again.

Conflicts are not hypothetical at this scale. Of the nine items in the current
fix run, two touch document writers and several touch `progress.py` or
`queue.py`.

### 3. What a receipt means after a merge

A receipt binds a verify's exit code to the `tree_sha` it ran against
(SCHEMA.md §1: change the tree after verifying and the receipt expires).
Per-worktree that is well defined, and arguably cleaner than today, since a
sibling's unrelated write cannot expire it.

What is undefined is whether a receipt earned in worktree A still means
anything once A is merged with B. Strictly it does not: the tree it attests to
no longer exists. Carrying the tick across the merge anyway would be precisely
the quiet lie the receipts discipline exists to prevent, and it would be
invisible, because a merged commit with a green tick looks identical either
way.

The honest resolutions are to re-verify after the merge, which costs a verify
run per item and makes the merge itself the thing that earns the tick, or to
define a merge as a new item whose verify is the whole suite. Both are
coherent. Neither is free, and the second changes what "one item, one commit"
means.

---

## Options

**A. Leave it.** Build items stay serial. Costs wall-clock on checklists of
independent fixes. Costs nothing else, and nothing has yet been shown to be
bounded by it.

**B. Worktree per item, serial merge.** Each build item gets a worktree and a
branch; a join item merges them and re-verifies. Buys real concurrency on
independent fixes. Introduces conflict as a first-class failure state that the
queue, the retry ladder and `BLOCKED.md` all have to learn, and forces a
decision on receipt semantics across a merge.

**C. Scope-declared serialisation.** `item_scope` already exists as an
advisory per-item glob list. Items whose declared scopes are disjoint could
run concurrently in the *same* tree, with the scope check promoted from
advisory to enforced. Cheaper than B and needs no merge, but it trusts the
declaration: an item that writes outside its scope corrupts a sibling, and the
check currently fires after the commit rather than before it (audit divergence
territory). It also does nothing for two items that genuinely need the same
file.

---

## Recommendation

**A for now, and decide between B and C on evidence from a real run.**

The specific evidence worth collecting is whether serial execution is
noticeably the binding constraint on a build checklist. The 2026-08-01 fix run
is that experiment: nine independent items, all serial, on a suite that takes
about 110 seconds. If the wall-clock is dominated by the model rather than by
serialisation, B and C both solve a problem the system does not have.

What would change the answer: a build checklist where the items are numerous,
genuinely independent, and each cheap enough that serialisation rather than
inference dominates the total. That is a plausible shape for a large mechanical
migration, and an implausible one for a nine-item fix list.

---

## Open questions

- Does a receipt survive a merge, or does the merge earn its own tick? This has
  to be answered before B is implementable, and it is a SPEC.md §9 question,
  not an implementation detail.
- Should `item_scope` become enforced rather than advisory regardless? It would
  be useful on its own, independent of parallelism.
- Is there a shape where build items write to `parts/<item_id>/` as inquiry
  items do, and a join applies them as patches? That would reuse the existing
  isolation wholesale and turn conflicts into a patch-application failure,
  which at least has an exit code. Unexplored.
