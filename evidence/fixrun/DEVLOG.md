## 2026-08-01 — i_471ea6abee34 — Record the run baseline: build-harness tracked-file status plus HEAD into parts/baseline/build-harness.state, and the clone's collected test count into parts/baseline/tests-collected.txt.

COMMIT note for item i_471ea6abee34 (record run baseline):

**Committed** `a0e185d` on `main`, 2 files, +2 -0: `parts/baseline/build-harness.state` and `parts/baseline/tests-collected.txt`.

The COMMIT input said "staged diff: 0 files" because both files were untracked; staging was scoped to `parts/baseline/` per the item's scope, so nothing else could be swept in. `parts/i_471ea6abee34/` is empty and git ignored it.

Commit mechanics mirror `loop.commit_item` rather than the operator's config: subject is `<item_id>: <statement>` verbatim, author and committer pinned to `plimsoll <noreply>`, `--no-gpg-sign`, `core.hooksPath=/dev/null`. Confirmed after the fact: `%G?` reports `N` and the author is `plimsoll <noreply>`. This matters here because the global config on this box has `commit.gpgsign=true` with `gpg.format=ssh`, which is exactly what killed run `r_8c3fa83af970` (commit `0faf5df`); an unqualified `git commit` would have asked for a key passphrase and failed.

**State for the next item**
- Clone worktree is clean, no untracked files.
- `/home/edward/Projects/build-harness` re-checked after the commit: still clean, still `0faf5df`. Item 12's diff will match as long as nothing writes there.
- Baseline is now frozen at 684. Later items must not rewrite `tests-collected.txt` when they add tests, or their own negative controls stop meaning anything.

## 2026-08-01 — i_45690c437524 — Locate the code seams for D10 (progress rendering of attempt.transport_retries), D7 (DEVLOG.md writer and the stamped-write discipline) and D11 (the read_file tool and safety.sandboxed_argv masking), naming files, functions and the existing tests that touch them, into parts/seams-a/notes.md.

COMMIT note for item i_45690c437524 (locate seams for D10, D7, D11):

**Committed** `4f832f7` on `main`, 1 file, +249 -0: `parts/seams-a/notes.md`.

The COMMIT input said "staged diff: 0 files" because the file was untracked. Staging was scoped to `parts/seams-a/` per the item's scope, so nothing else could be swept in; the staged diff was confirmed to be that one file before committing. Both verifies re-run against the committed content still exit 0, and `git diff HEAD -- parts/seams-a/` is empty, so the blob in the commit is the blob the verifies read.

Commit mechanics mirror `loop.commit_item` and the previous item: subject is `<item_id>: <statement>` verbatim, author and committer pinned to `plimsoll <noreply>`, `--no-gpg-sign`, `core.hooksPath=/dev/null`. Confirmed after the fact: `%G?` reports `N`, author `plimsoll <noreply>`. The clone's local config already carries `commit.gpgsign=false` and `core.hooksPath=/dev/null`, but the flags were passed explicitly anyway rather than relying on config that a later item could change.

**Two things the next item needs**

`DEVLOG.md` is untracked in this worktree and stays that way, as it was after the previous item. It is the outer harness's file, it is outside this item's scope, and committing it here would be the run quietly making the D7 decision before the D7 item gets to it. Worth stating plainly because it is load-bearing for D7: that file is currently unstamped, so whatever D7 implements must handle the already-unstamped-and-ours case or it will refuse the log of the run implementing it. The notes record this as a decision the D7 item owes.

`/home/edward/Projects/build-harness` re-checked after the commit: still clean under `status --porcelain -uno`, still `0faf5df`, matching `parts/baseline/build-harness.state`. Nothing this item did wrote outside the clone.

Suite was 684 passed at EXECUTE and no code changed between then and the commit, so the baseline in `parts/baseline/tests-collected.txt` is untouched and still means what it did.

## 2026-08-01 — i_7a02e02bb5a7 — Locate the code seams for D6 (blocked.write_blocked, the exit-2 path and per-item attempt exhaustion), D8 (the assumption table, the ASSUMPTIONS.md renderer, and how findings.py writes and renders FINDINGS.md) and D1 (run row, bounds.is_metered, event emission), naming files, functions and the existing tests, into parts/seams-b/notes.md.

COMMIT note for item i_7a02e02bb5a7 (locate seams for D6, D8, D1):

**Committed** `c727c69` on `main`, 1 file, +382 -0: `parts/seams-b/notes.md`.

The COMMIT input said "staged diff: 0 files" because the file was untracked, the same as the two items before it. Staging was scoped to `parts/seams-b/` so nothing else could be swept in; the staged diff was confirmed to be that one file before committing. Both verifies re-run after the commit still exit 0, and `git diff HEAD -- parts/seams-b/` is empty, so the blob in the commit is the blob the verifies read.

Commit mechanics mirror `loop.commit_item` and the two previous items: subject is `<item_id>: <statement>` verbatim, author and committer pinned to `plimsoll <noreply>`, `--no-gpg-sign`, `core.hooksPath=/dev/null`. Confirmed after the fact: `%G?` reports `N`, author `plimsoll <noreply>`.

`DEVLOG.md` stays untracked, for the reason the previous item recorded: it is the outer harness's file, it is outside this item's scope, and committing it would be the run quietly making the D7 decision before the D7 item gets to it. That reasoning is unchanged and this entry does not revisit it.

**What the next items inherit**

The note is a locating document only: no production code was touched by this item, and the full suite was 684 passed at EXECUTE with nothing changed between then and the commit, so `parts/baseline/tests-collected.txt` still means what it did.

Every `file:line` anchor in the note was checked mechanically at EXECUTE by resolving each reference and printing the target line, not by transcription. Nine were wrong and were corrected before the commit, so the fixing items can trust the anchors as of `c727c69` — but they are anchors, not contracts: re-grep the symbol if a number has drifted, exactly as `parts/seams-a/notes.md` says.

Three findings in the note are worth carrying forward because they change what the fixing items must do rather than just where they must look. `loop.reset_worktree` runs `git clean -fd` as well as `git reset --hard`, so a mid-run uncommitted `BLOCKED.md` does not survive the next retried item (D6). `attempt.cost_usd` is nullable and `progress` renders NULL as `UNMETERED`, so a usd run ceiling must treat NULL as not-counted rather than zero (D1). And SPEC.md:709-712's startup cap-versus-median check sits inside the same §5 section as the run ceiling but is D3, a spec amendment, so the D1 item must not implement it by proximity.

`/home/edward/Projects/build-harness` re-checked after the commit: still clean under `status --porcelain -uno`, still `0faf5df`, matching `parts/baseline/build-harness.state`. Nothing this item did wrote outside the clone.

## 2026-08-01 — i_7a02e02bb5a7 — Locate the code seams for D6 (blocked.write_blocked, the exit-2 path and per-item attempt exhaustion), D8 (the assumption table, the ASSUMPTIONS.md renderer, and how findings.py writes and renders FINDINGS.md) and D1 (run row, bounds.is_metered, event emission), naming files, functions and the existing tests, into parts/seams-b/notes.md.

Committed.

**Note for the next step**

`c727c69` on `main`, 1 file, +382 -0: `parts/seams-b/notes.md`. The COMMIT input said "staged diff: 0 files" because the file was untracked; staging was scoped to `parts/seams-b/` so nothing else could be swept in. Both verifies re-run after the commit exit 0, and `git diff HEAD -- parts/seams-b/` is empty, so the committed blob is the blob the verifies read.

Commit mechanics match the two previous items: subject is `<item_id>: <statement>` verbatim, author and committer pinned to `plimsoll <noreply>`, `--no-gpg-sign`, `core.hooksPath=/dev/null`. Confirmed after the fact: `%G?` is `N`, author `plimsoll <noreply>`.

`DEVLOG.md` remains untracked, carrying the new entry. That is deliberate and unchanged from the previous item's reasoning: it is the outer harness's file, outside this item's scope, and committing it here would be the run quietly deciding D7 before the D7 item gets to it.

Three things the fixing items inherit, all recorded in the note and the DEVLOG entry:

- `loop.reset_worktree` runs `git clean -fd` as well as `git reset --hard`, so a mid-run uncommitted `BLOCKED.md` does not survive the next retried item (D6).
- `attempt.cost_usd` is nullable and `progress` renders NULL as `UNMETERED`, so a usd run ceiling must treat NULL as not-counted, not zero (D1).
- SPEC.md:709-712's startup cap-versus-median check sits in the same §5 section as the run ceiling but is D3, a spec amendment. D1 must not implement it by proximity.

No production code was touched. Suite was 684 passed at EXECUTE with nothing changed between then and the commit, so `parts/baseline/tests-collected.txt` is untouched. `/home/edward/Projects/build-harness` re-checked after the commit: clean under `status --porcelain -uno` and still `0faf5df`, matching the recorded baseline.

## 2026-08-01 — i_e939cbb24556 — Transcribe from DIVERGENCES.md the recorded reasoning for D2, D3, D5 and D9, and record the SPEC.md line numbers of the four superseded clauses (§5 max_step_cost / 4x running median, §5 startup cap-versus-median check, §7 harness-written LATER.md, §12 llm-backends transport seam), into parts/clauses/notes.md.

Committed `a1b1aa7` on `main`: `parts/clauses/notes.md`, 201 lines, one file. Working tree clean apart from untracked `DEVLOG.md`, which was already untracked at the run baseline and is left alone (it is D7's subject, not this item's).

**Note for the next step**

Item i_e939cbb24556 is done and committed. All three verifies passed at exit 0 and each was shown to fail against an empty stub. The 684-test suite passes unchanged; no code was touched, so nothing in the suite was at risk.

The next items to consume this are the four spec amendments (D2, D3, D5, D9). Read `parts/clauses/notes.md` before editing `SPEC.md`; three things in it change how those items should be scoped:

- D2 and D3 each have more than one clause site. `max_step_cost` is stated at `SPEC.md:499`-504 and restated at `SPEC.md:681`-683; the startup cap-versus-median sentence appears at `SPEC.md:501`, `SPEC.md:682` and `SPEC.md:711`. An amendment note at one site leaves the others standing as unqualified spec, so each item covers all of its sites or cross-references between them.
- D3's third site (`SPEC.md:711`-712) is inside the §5 run-ceiling defaults paragraph that the D1 code item implements against. Order D1 and D3 rather than running them adjacent.
- `DIVERGENCES.md:122` miscites `LATER.md` as holding D9's reasoning. It does not; `SPEC.md:1357`-1360 (§16, "Usage must be parsed, not inherited") does. The D9 note should cite §16 alongside DIVERGENCES.md, and the amendment is narrower than the ledger implies: §16 is already correct and §12 is the section that never caught up.

The section-number mismatch between the checklist wording ("§5 max_step_cost") and the ledger ("§3's max_step_cost") is resolved in the note: the clause physically sits in §3 and says "per §5" because §5 carries the sibling statement. Both numbers are pointing at real text, so neither item text is wrong.

## 2026-08-01 — i_32c560ea2946 — Merge parts/seams-a, parts/seams-b and parts/clauses into parts/brief.md: one section per divergence D1, D2, D3, D5, D6, D7, D8, D9, D10, D11 giving the target file, the target clause and the intended change, and confirm none of D4, D12, D13, D14 or D15 is in scope.

Committed on `main`: `parts/brief.md`, one file, 744 lines. Staging was scoped to
`parts/brief.md` so nothing else could be swept in. `SPEC.md`, `DIVERGENCES.md`
and every file under `plimsoll/` and `tests/` are untouched.

The brief carries a header stating the no-deletion rule (DIVERGENCES.md:21-26)
that governs the four amendments, then ten sections in the order D1, D2, D3, D5,
D6, D7, D8, D9, D10, D11, each with the ledger row and verdict, the target files,
the target clause quoted with its SPEC.md or SCHEMA.md line anchors, and the
intended change. Then an out-of-scope table and a cross-cutting section.

It preserves, rather than summarising away, the decisions the part notes flagged
as still owed and the traps they found: D1's nullable-cost rule (a usd ceiling on
an all-NULL run must never alert) and the live `tick()` requirement; D6's
`git clean -fd` trap and the parallel-worker race; D7's two decisions, the
append-versus-regenerate shape and the already-unstamped live DEVLOG.md that a
strict refusal would trip on at the very next item; D8's threading choice for
`interpret()` and the post-`auto_decide` ordering constraint; D10's
which-surface decision; D11's rule that the refusal must not be gated on
`sandbox_available()`. Where this run's ASSUMPTIONS.md has already decided a
question, the brief says so and says not to re-decide it.

Out of scope, confirmed against the ledger at DIVERGENCES.md:40-56: D4 is fixed
in `d53cbd4`; D12 is open but is a phase of work, not a patch; D13 and D14 both
carry the verdict "decide" and no decision has been taken; D15 is status "worse"
and deferred.

**Note for the next step**

Both verifies exit 0 and were re-run after the commit, so the committed blob is
the blob they read. One honest limitation worth recording: v_05c777b354d2 alone
does not discriminate a real merge from a copy of `parts/clauses/notes.md`, which
also mentions all ten ids in its cross-references and so passes that check on its
own. It fails v_ab5bc1c77b8e, so the pair does discriminate. A sharper single
check would have been a count of `^## D` headings equal to 10.

Two things the downstream items inherit from the merge itself:

- `cli.cmd_run` is touched by both D1 (two subparser arguments, two INSERT
  columns) and D8 (an insert after `interpret`). Different lines, same function,
  so build in either order but expect the second to rebase over the first.
- Three of the six code fixes need no schema migration at all. D1's two ceiling
  columns, D8's `assumption` table and both `ceiling.alert` and
  `assumption.recorded` have been in the DDL and the §3 registry since v1/v2.
  `tests/test_events.py:39` and `tests/test_schema.py:56` stay untouched.

`tests/test_loop.py:380` remains the one existing expectation to re-read before
editing, flagged by both D6 and D7: its two-file commit count is coupled to how
DEVLOG.md is written and could move if a new file appears in the worktree.

No production code was touched. The suite was 684 passed at EXECUTE with nothing
changed between then and the commit, so `parts/baseline/tests-collected.txt` is
untouched. DEVLOG.md stays untracked, as at the run baseline and as for the three
previous items: it is D7's subject, and committing it here would be this run
quietly deciding D7 before the D7 item runs.

## 2026-08-01 — i_32c560ea2946 — Merge parts/seams-a, parts/seams-b and parts/clauses into parts/brief.md: one section per divergence D1, D2, D3, D5, D6, D7, D8, D9, D10, D11 giving the target file, the target clause and the intended change, and confirm none of D4, D12, D13, D14 or D15 is in scope.

COMMIT done.

**Note for the next step**

`04fb84d` on `main`, 1 file, +744 -0: `parts/brief.md`. Author and committer pinned to `plimsoll <noreply>`, `--no-gpg-sign`, `core.hooksPath=/dev/null`, `%G?` is `N`. Subject is `<item_id>: <statement>` verbatim from `checklist.yaml:68`. Staging was scoped to `parts/brief.md` alone, so nothing else could be swept in; `git diff HEAD -- parts/brief.md` is empty, so the committed blob is the blob the verifies read. Both verifies re-run after the commit exit 0.

One deviation from the previous item, deliberate: `a1b1aa7` was authored as `EdwardAThomson` while every other commit in this run is `plimsoll <noreply>`. I followed the dominant pattern rather than the immediately preceding one. If the run wants the operator identity instead, `a1b1aa7` is the outlier to reconcile against, not this commit.

`DEVLOG.md` stays untracked, carrying the new entry, unchanged from the reasoning of the three previous items: it is D7's subject, and committing it here would be this run quietly deciding D7 before the D7 item gets to it.

The outer `/home/edward/Projects/build-harness` re-checked after the commit: clean under `status --porcelain -uno` and still `0faf5df`, matching the recorded baseline.

Carried forward for the fixing items, all recorded in the brief:

- `cli.cmd_run` is touched by both D1 (two subparser arguments, two INSERT columns) and D8 (an insert after `interpret`). Same function, different lines: build in either order and expect the second to rebase over the first.
- `SPEC.md:711-712` is D3's third amendment site and sits inside the §5 run-ceiling paragraph the D1 code item implements against. Sequence them.
- No schema migration is needed anywhere. D1's two ceiling columns, D8's `assumption` table, and both `ceiling.alert` and `assumption.recorded` have been in the DDL and the §3 registry since v1/v2, so `tests/test_events.py:39` and `tests/test_schema.py:56` stay untouched.
- `tests/test_loop.py:380` is the one existing expectation to re-read before editing, flagged by both D6 and D7.

Verify quality, stated plainly rather than left implicit: `v_05c777b354d2` on its own does not discriminate a real merge from a copy of `parts/clauses/notes.md`, which mentions all ten ids in its cross-references and passes that check. It fails `v_ab5bc1c77b8e`, so the pair does discriminate. A count of `^## D` headings equal to 10 would have been the sharper single check.

No production code was touched. The suite was 684 passed at EXECUTE with nothing changed between then and the commit, so `parts/baseline/tests-collected.txt` is untouched.

## 2026-08-01 — i_d425db3b8fee — D10: read attempt.transport_retries back and surface it in the progress rendering, labelled as transport retries and never as item failures (SPEC.md §4); add a test named so it matches -k 'transport_retr and (progress or render)' plus a negative-control test asserting no retry line is rendered when no retries were recorded; fill the D10 Decision cell in DIVERGENCES.md in prose; commit with 'D10:' in the message, naming any existing test changed because it encoded the old behaviour.

Nothing to commit. Working tree clean at `f1a74d2`, no staged changes, and the item's work is already in history.

---

**COMMIT note for the next item**

No commit created for `i_d425db3b8fee` (D10) — deliberately, not as a failure. The staged diff was empty because EXECUTE correctly made no changes: the implementation had already landed. An empty commit would have misreported this step as having changed something, and `v_31d5aabf5623` is satisfied without one.

**State**

- HEAD `f1a74d2`, tree clean, nothing staged or stashed.
- D10's work is `e02b4c0` (progress.py read side + 4 tests + ledger row) and `f27db3c` (Status cell cites the fixing commit). Both match `--grep='D10:'` in the `0faf5df..HEAD` range.
- All four verifies passed at exit 0. EXECUTE additionally proved the test selection is not vacuous with two complementary mutations: neutering both render call sites fails the two positive tests, and forcing the summary to print at zero fails the two negative controls.

**Carry forward**

The suite floor is now 707 collected, not the 684 in `parts/baseline/tests-collected.txt`. D10 added 4; the rest came from `d53cbd4` and the operator cherry-picks `5b9e75a`, `61d89a6`, `f1a74d2`. Future items should expect ≥707 and not read a rise above 684 as drift.

Remaining per the DIVERGENCES.md ledger: D1, D2, D3, D5, D7, D8, D9, D11 open, and D6 **partly fixed** `d53cbd4` — D6 needs the exit-2 path and per-item attempt exhaustion added to what already exists, so its item should read the current `blocked.write_blocked` before planning rather than assume a greenfield writer.

## 2026-08-01 — i_92c720393d70 — D7: route the DEVLOG.md writer through the stamped-write discipline every other document writer uses (SCHEMA.md §2) so the harness's own reader classifies the file as harness-authored; add a test named so it matches -k 'devlog and (stamp or provenance)' asserting the stamp is present and accepted by the audit/provenance classification, plus a negative-control test asserting an unstamped DEVLOG.md is still classified human; fill the D7 Decision cell in DIVERGENCES.md; commit with 'D7:' in the message, naming any existing test changed because it encoded the old behaviour.

Nothing to commit: the item's work was already committed during EXECUTE and the tree is clean.

**Note for the next step**

D7 is complete and committed as two commits on `main`:
- `8ff6326` — "D7: stamp DEVLOG.md under the SCHEMA.md §2 write discipline" (code, tests, e2e assertion, Decision cell)
- `6537901` — "D7: cite the fixing commit in the ledger row"

Working tree clean, staged diff empty, all four verifies exit 0 (targeted `-k 'devlog and (stamp or provenance)'` selects 4 passing tests; full suite 711 passed; D7 ledger grep matches; two `D7:` commits in range).

Carried forward for later items:
- `audit._append_blocked` still appends to `BLOCKED.md` unstamped, which is the same shape D7 just fixed for DEVLOG and lands squarely in **D6**'s path (exit-2 and attempt-exhaustion writers). Worth resolving there rather than reopening D7.
- `tests/test_safety.py::TestNoRemoteWritePath` scans everything tracked under `plimsoll/` and `scripts/` for the literal substring "pu"+"sh", comments included. Any future item writing prose in those directories must avoid the word; it cost one round-trip here.
- Suite is now 711 collected against the 684 baseline floor (`-ge`), so further test additions remain safe.

## 2026-08-01 — i_ee5ec22e8823 — D11: make the read_file tool refuse the .env contents safety.sandboxed_argv already masks for shell commands (SPEC.md §8), with the refusal visible to the step rather than a silent empty read; add a test named so it matches -k 'read_file and (env or secret or masked)' and a second test named so it matches -k 'read_file and (ordinary or still_reads or negative_control)' proving read_file still returns an ordinary file's contents; fill the D11 Decision cell in DIVERGENCES.md; commit with 'D11:' in the message, naming any existing test changed because it encoded the old behaviour.

Nothing to commit: the working tree is clean and both D11 commits already landed during EXECUTE. Verified state rather than re-committing.

**COMMIT note — i_ee5ec22e8823 (D11), done**

All four verify legs exit 0. `git status` is clean; `git log --grep='D11:' 0faf5df..HEAD` finds `c0fbfbc` (the fix) and `33fd0a6` (the ledger hash citation), satisfying the ≥1 requirement twice over. The item is complete and needs no follow-up.

*Shipped.* `safety.MASKED_FILENAMES` plus `masked_paths()`/`is_masked_path()`; `sandboxed_argv` iterates that tuple instead of hardcoding `.env`, so the shell mask and the tool refusal cannot drift apart; `loop._dispatch_tool` returns a `refused: ...` string for a masked path before reading. Five tests in `tests/test_safety.py::TestReadFileDoor`, driving a real PREPARE step so the assertion is on the tool-result the model received. Suite 711 → 716, no existing test changed, weakened, skipped or deleted. `DIVERGENCES.md` D11 is `**fixed** \`c0fbfbc\`` with the decision in prose; Debt `✓` left in place, since the preamble defines it as presence in the agent comparison, which a fix does not discharge.

*For the next item.* Four of the ten are now done (D4 was already fixed before this run; D7, D10, D11 landed here). Six remain: D6, D8, D1 as code fixes and D2, D3, D5, D9 as spec amendments — seven items, since D2 and D3 share one amendment note per the goal but are separate ledger rows.

Two things worth carrying forward. The goal's "684-test suite" is stale: the tree is at 716 and each item adds tests, so read that clause as "the full suite", not the literal count. And `ruff format --check` disagrees with the entire existing codebase, so it is not this project's formatter; `ruff check` is the one that passes and the one to use.

## 2026-08-01 — i_1d9cda4f0661 — D6: extend BLOCKED.md writing through the existing blocked.write_blocked to the exit-2 path and to per-item attempt exhaustion, alongside the queue-exhaustion path that already calls it (SPEC.md §3 bounds table, §7); add tests named so they match -k 'blocked and (exit_2 or exit_two or exhaust)', including a negative-control test asserting no BLOCKED.md write for a clean item that neither exits 2 nor exhausts attempts; fill the D6 Decision cell in DIVERGENCES.md; commit with 'D6:' in the message, naming any existing test changed because it encoded the old behaviour.

Nothing to commit: the working tree is clean and both D6 commits already landed during EXECUTE. Verified state rather than re-committing.

**COMMIT note — i_1d9cda4f0661 (D6), done**

All four verify legs exit 0: the `-k` selection is 8 passed, the full suite 720 passed, the ledger grep matches, and `git log --grep='D6:' 0faf5df..HEAD` finds `73fe960` (the fix) and `956779e` (the ledger hash citation).

*Shipped.* `loop.run_item` gained a `park_recorded(state, *, at)` closure that re-renders BLOCKED.md through the existing `blocked.write_blocked` when a recorder returns `"blocked"`; it wraps seven returns — both `record_precondition_unmet` sites (toolchain preflight, verify exit 2) and all five `record_failure` sites. `blocked.py` gained only `stamp_time`, the epoch → `%Y-%m-%dT%H:%M:%SZ` helper promoted from `lifecycle._stamp_time`, which now delegates to it; the renderer and writer are untouched. Four new tests in `tests/test_exhausted.py::TestThePerItemPaths`, with their own git-repo fixtures so they drive `loop.run_item` for real — the file's existing fixture sets `state='blocked'` by hand and would have passed against the unfixed loop. Suite 716 → 720, no existing test changed, weakened, skipped or deleted. `DIVERGENCES.md` D6 is now `**fixed** \`d53cbd4\` \`73fe960\`` — two shas because the writer and the queue-exhaustion path landed first and this item added the two per-item paths.

*Scope decision, made explicitly rather than by accident.* `record_halt` (ceiling abort, lying verify) and `record_auth_blocked` also park an item and still write nothing. The audit named exit 2 and attempt exhaustion; writing on any `"blocked"` return would have widened the trigger silently. The narrowing is stated in the Decision cell so the next reader finds a decision, not an oversight. If a later item wants every park to write, that is a new divergence with its own argument.

*Two consequences on record.* `audit._append_blocked` appends doc-audit findings to this same file with a plain `open("a")` and no stamp, so `write_blocked`'s `RefusingHumanOverwrite` is a live path here, not a defensive one — any audited run reaches the next park with a file the writer must refuse. It is swallowed exactly as `lifecycle._record_exhausted` swallows it, and a test drives the exit-2 park against a hand-written BLOCKED.md asserting the file survives byte-for-byte while the park still lands. Separately, a mid-run BLOCKED.md is uncommitted, so the next retried item's `reset_worktree` (`git reset --hard` plus `git clean -fd`) can take it: accepted rather than fixed, because the render is whole-file and idempotent from the table and the durable record was never the file.

**State for the next item**

- Five of the ten are done (D4 was already fixed before this run; D7, D10, D11, D6 landed here). Five remain: D8 and D1 as code fixes, and D2, D3, D5, D9 as spec amendments — five items, since D2 and D3 share one amendment note per the goal but are separate ledger rows.
- Verify-command caveat worth carrying: `-k 'blocked and (exit_2 or exit_two or exhaust)'` matched four pre-existing passing tests before any work, because `tests/test_exhausted.py`'s *filename* supplies "exhaust". The leg therefore passed on the unmodified tree. Discrimination was proved separately by stashing `plimsoll/` and confirming the two new positive tests fail. Future items should check what a `-k` leg already selects rather than trusting it to be empty.
- `parts/seams-b/notes.md` §D8 and §D1 are still accurate and were written for exactly the two remaining code fixes; read them before planning either. Its cross-cutting note stands: D1 and D8 both touch `cli.cmd_run` (D1 adds two arguments and two INSERT columns, D8 an insert after `interpret`), different lines in one function, so the second built will rebase over the first.
- Both carried-forward facts from the previous item still hold: the goal's "684-test suite" is a stale floor (the tree is at 720), and `ruff check` is this project's linter while `ruff format --check` disagrees with the entire existing codebase.
## 2026-08-01 — i_1d9cda4f0661 — D6: extend BLOCKED.md writing through the existing blocked.write_blocked to the exit-2 path and to per-item attempt exhaustion, alongside the queue-exhaustion path that already calls it (SPEC.md §3 bounds table, §7); add tests named so they match -k 'blocked and (exit_2 or exit_two or exhaust)', including a negative-control test asserting no BLOCKED.md write for a clean item that neither exits 2 nor exhausts attempts; fill the D6 Decision cell in DIVERGENCES.md; commit with 'D6:' in the message, naming any existing test changed because it encoded the old behaviour.

COMMIT done. Working tree clean, `4d84928` on `main`.

**COMMIT note — i_1d9cda4f0661 (D6), done**

All four verify legs re-run and exit 0: `-k` selection 8 passed, full suite **720 passed**, ledger grep matches, and `git log --grep='D6:' 0faf5df..HEAD` finds `73fe960` (the fix) and `956779e` (the ledger hash citation).

Nothing new to commit from EXECUTE: both D6 commits had already landed and the staged diff was empty, so this step verified state rather than re-committing. The one commit made here is the DEVLOG entry, `4d84928`, 1 file +19 −0, message `<item_id>: <statement>` verbatim, author and committer pinned to `plimsoll <noreply>`, `--no-gpg-sign` with `core.hooksPath=/dev/null` (the box's global config has `commit.gpgsign=true` with `gpg.format=ssh`, which is what killed run `r_8c3fa83af970`); `%G?` reports `N` after the fact.

*Shipped.* `loop.run_item` gained a `park_recorded(state, *, at)` closure re-rendering BLOCKED.md through the existing `blocked.write_blocked` whenever a recorder returns `"blocked"`, wrapping seven returns: both `record_precondition_unmet` sites and all five `record_failure` sites. `blocked.py` gained only `stamp_time`, promoted from `lifecycle._stamp_time` which now delegates to it. Four tests in `tests/test_exhausted.py::TestThePerItemPaths` with their own git-repo fixtures. Suite 716 → 720, no existing test changed, weakened, skipped or deleted. D6 in `DIVERGENCES.md` is `**fixed** d53cbd4 73fe960`.

*Scope decision to carry, made explicitly:* `record_halt` and `record_auth_blocked` also park an item and still write nothing. The audit named exit 2 and attempt exhaustion; widening to every `"blocked"` return would have been silent creep. It is stated in the Decision cell, so a later item wanting every park to write should raise it as a new divergence.

**For the next item**

Five of ten done (D4 predated this run; D7, D10, D11, D6 landed in it). Five remain: **D8** and **D1** as code fixes, **D2/D3**, **D5**, **D9** as spec amendments.

Three things worth carrying:

- `parts/seams-b/notes.md` §D8 and §D1 were written for exactly the two remaining code fixes and are still accurate; read them before planning either. Its cross-cutting warning stands: D1 and D8 both touch `cli.cmd_run` on different lines, so whichever is built second rebases over the first.
- A `-k` verify leg is not automatically discriminating. This item's leg matched four pre-existing passing tests before any work, because `test_exhausted.py`'s filename supplies "exhaust", so it passed on the unmodified tree. Discrimination was proved by stashing `plimsoll/` and confirming the two new positive tests fail. Check what a `-k` leg already selects rather than assuming it starts empty.
- Unchanged from last item: the goal's "684-test suite" is a stale floor (tree is at 720), and `ruff check` is this project's linter while `ruff format --check` disagrees with essentially the whole codebase.

## 2026-08-01 — i_fb51c4e5259b — D8: insert assumption rows into the assumption table at INTERPRET and render ASSUMPTIONS.md from the table rather than an in-memory tuple, mirroring what findings.py does for FINDINGS.md (SCHEMA.md §1 and §2); add tests named so they match -k 'assumption and (table or row or render or writer)' asserting rows are queryable after INTERPRET and that the rendered file agrees with the table's contents, with a negative control asserting an empty table renders no rows; fill the D8 Decision cell in DIVERGENCES.md; commit with 'D8:' in the message, naming any existing test changed because it encoded the old behaviour.

Nothing to commit: the work landed during EXECUTE and the worktree is clean.

**Note for the next step**

D8 is complete and committed at `feeaf48` (worktree clean, nothing staged).

- `859be79` — the fix: new `plimsoll/assumptions.py` (mechanical `a_` id, validate → insert → `assumption.recorded` → whole-file stamped re-render, mirroring `findings.py`); `interpret()` takes `conn` positionally and `recorded_at` as a keyword and inserts one row per decided ambiguity, gaps included, before rendering ASSUMPTIONS.md from the table; `findings._field` promoted to public `field_lines` and shared; the tuple renderer deleted; `cli.cmd_run` and the three e2e drivers updated; D8 Decision cell filled; 9 new tests in `tests/test_interpret.py::TestAssumptionTable`.
- `feeaf48` — ledger Status cell set to `**fixed** 859be79`, the same two-commit shape D6 and D11 used.

All four verifies pass on this tree: 9 selected tests, 729 in the full suite (up from 720, none weakened or skipped), ledger grep exit 0, two `D8:` commits in range. No migration or event-registry change was needed, so `tests/test_schema.py` and `tests/test_events.py` are untouched.

Carry forward for whoever takes D1: it also edits `cli.cmd_run` (two new `--ceiling-*` arguments plus two `_insert_run_row` columns), which is the one function D8 and D1 share. D8 added a `conn` argument and a `recorded_at=now` line to the `interpret(...)` call there; expect to rebase over it rather than around it. Also worth knowing that `assumption.recorded` now precedes `run.started` in the event stream, so D1's ceiling reporting in `run.started` is no longer the run's first event.

## 2026-08-01 — i_2e3ff225f5b1 — D1: implement the run ceiling and ceiling.alert (SPEC.md §5) under the recorded assumption that the operator supplies both unit and value explicitly with no default: write run.ceiling_unit and run.ceiling_value, refuse at run creation a unit that disagrees with what bounds.is_metered determines for the run's backend, emit ceiling.alert at each multiple of the value and never stop the run; add tests named so they match -k 'ceiling and (unit or refus or mismatch or no_default)' and -k 'ceiling_alert or (ceiling and (alert or multiple))', with negative controls asserting no alert below the first multiple, no duplicate alert for a multiple already crossed, and that the run continues after an alert; fill the D1 Decision cell in DIVERGENCES.md recording the assumption; commit with 'D1:' in the message, naming any existing test changed because it encoded the old behaviour.

Nothing to commit: the work landed during EXECUTE and the worktree is clean.

**Note for the next step**

D1 is complete and committed at `94a6189` (worktree clean, nothing staged). Six of ten done; the four spec amendments — **D2/D3**, **D5**, **D9** — are all that remain.

- `4bb4791` — the fix. `plimsoll/bounds.py` gained the run ceiling as a pure reader (`CEILING_UNITS`, `ceiling_units_for`, `check_ceiling_unit` + `CeilingUnitMismatch`, `RunCeiling.multiple_reached`, `run_ceiling`, `run_spend_usd`, `run_elapsed_hours`, `ceiling_observed`); `lifecycle.check_run_ceiling` is the only writer of `ceiling.alert` and cannot stop, park or refuse anything; `plimsoll/cli.py` gained `--ceiling-unit`/`--ceiling-value`, the both-or-neither and unit-mismatch refusals in `_ceiling_from_args`, and the two columns in `_insert_run_row`. 27 new tests across `tests/test_bounds.py`, `tests/test_cli_run_row.py` and `tests/test_lifecycle.py::TestRunCeilingAlert`.
- `94a6189` — ledger Status cell set to `**fixed** 4bb4791`, the same two-commit shape D6, D8 and D11 used.

All four verifies pass on this tree: 17 selected on the unit leg, 10 on the alert leg, 756 in the full suite (up from 729, none weakened, skipped or deleted), ledger grep exit 0, two `D1:` commits in range. No existing test was changed, because nothing in the tree asserted the ceiling's absence. No migration or event-registry change was needed, so `tests/test_schema.py` and `tests/test_events.py` are untouched — as `parts/seams-b/notes.md` predicted for both remaining code fixes.

Two design calls, both recorded in the Decision cell rather than left to be re-derived. The check is called from `lifecycle.run_loop`'s `poll_control`, beside the heartbeat, not only at the item boundary: wall-clock is the ceiling's unit on a subscription backend and a run whose single item takes sixty hours reaches no boundary at all, so a boundary-only check would be silent on exactly the run §5 wrote the ceiling for. And the `ceiling.alert` payload carries a fourth field, `observed`, beyond SCHEMA.md §3's `unit, value, multiple`, because an alert naming "the third multiple" without saying of what makes the operator recompute the run total before they can judge it. Nothing in the suite pins event payload keys exactly, so no doc change was owed; SCHEMA.md's registry line still describes the three fields that matter.

Three things worth carrying:

- **A `-k` leg that selects nothing is not the same as a discriminating one.** Both legs here selected 0 tests before the work, so stashing `plimsoll/` only proved a collection error. Discrimination was proved properly by mutating the shipped code back to the old behaviour: dropping the two ceiling values from the INSERT fails 3 of the unit leg, removing the dedupe guard fails 2 of the alert leg including the end-to-end run. Restore from a `/tmp` copy and check `git diff --stat` before committing — `git checkout --` would have destroyed uncommitted work.
- **D3's third amendment site (`SPEC.md:711-712`) now sits inside a paragraph the code implements.** The §5 run-ceiling defaults paragraph is live behaviour as of `4bb4791`: no default, operator-supplied unit and value, a refusal on unit mismatch. D3's amendment note must leave the superseded clause in place and say what we do instead without contradicting that, and it must not be read as re-asking for the startup cap-versus-median check, which D1 deliberately did not implement.
- The amendment form is already decided in this run's `ASSUMPTIONS.md` and is not the amending items' to reinvent: a short block immediately after the superseded clause, opening with the literal string `Amendment 2026-08-01`, naming the divergence id, citing DIVERGENCES.md. Unchanged from last item: the goal's "684-test suite" is a stale floor (the tree is at 756), and `ruff check` is this project's linter while `ruff format --check` disagrees with essentially the whole codebase.

## 2026-08-01 — i_2e3ff225f5b1 — D1: implement the run ceiling and ceiling.alert (SPEC.md §5) under the recorded assumption that the operator supplies both unit and value explicitly with no default: write run.ceiling_unit and run.ceiling_value, refuse at run creation a unit that disagrees with what bounds.is_metered determines for the run's backend, emit ceiling.alert at each multiple of the value and never stop the run; add tests named so they match -k 'ceiling and (unit or refus or mismatch or no_default)' and -k 'ceiling_alert or (ceiling and (alert or multiple))', with negative controls asserting no alert below the first multiple, no duplicate alert for a multiple already crossed, and that the run continues after an alert; fill the D1 Decision cell in DIVERGENCES.md recording the assumption; commit with 'D1:' in the message, naming any existing test changed because it encoded the old behaviour.

COMMIT done. Item i_2e3ff225f5b1 is closed; worktree clean, nothing staged.

**Note for the next step**

Three commits carry D1, all authored `plimsoll <noreply>`, unsigned (`%G?` = N), hooks disabled:

- `4bb4791` — the fix (`bounds` run-ceiling readers, `lifecycle.check_run_ceiling` as the only `ceiling.alert` writer, `cli`'s two flags plus the both-or-neither and unit-mismatch refusals, 27 new tests, D1 Decision cell).
- `94a6189` — ledger Status set to `**fixed** 4bb4791`, the two-commit shape D6/D8/D11 used.
- `24b3827` — this step: the DEVLOG.md entry only, 1 file, +21 −0.

All four verifies re-run on the final tree: 17 on the unit leg, 10 on the alert leg, **756 passed** in the full suite, ledger grep and `D1:` commit count exit 0. The DEVLOG commit touches no code, so the suite result is unchanged from EXECUTE's.

Six of ten divergences are now done. What remains is the four spec amendments: **D2/D3**, **D5**, **D9**. Two things the next item should not re-derive. The amendment form is already fixed by this run's ASSUMPTIONS.md — a short block immediately after the superseded clause, opening with the literal string `Amendment 2026-08-01`, naming the divergence id, citing DIVERGENCES.md — chosen because the fixed opening is greppable. And D3's third site, `SPEC.md:711-712`, now sits inside a §5 paragraph that describes live behaviour as of `4bb4791`: no default, operator-supplied unit and value, a refusal on unit mismatch. The amendment must leave the superseded clause in place and must not read as re-asking for the startup cap-versus-median check, which D1 deliberately left unimplemented because DIVERGENCES.md resolves it as a spec change.

One method note worth keeping: a `-k` leg that selects zero tests beforehand only proves a collection error when you stash the source. Real discrimination here came from mutating the shipped code back to the old behaviour (dropping the ceiling values from the INSERT, removing the dedupe guard) and watching specific assertions fail. Restore from a `/tmp` copy, never `git checkout --`, while the work is uncommitted.


## 2026-08-01 — i_af56a7a7836c — D2: leave §5's max_step_cost / 4x running median clause in place in SPEC.md and add an amendment note beside it, headed 'Amendment 2026-08-01', citing DIVERGENCES.md, saying the cap moves to wall-clock and iterations because on a subscription backend the dollar figures are notional, and recording that max_step_cost was dropped because the unit was wrong rather than because the bound was unwanted; fill the D2 Decision cell in DIVERGENCES.md; commit with 'D2:' in the message.

COMMIT done. Item i_af56a7a7836c is closed; worktree clean, nothing staged.

**Note for the next step**

Three commits carry D2, all authored `plimsoll <noreply>`, unsigned (`%G?` = N), hooks disabled:

- `1be8d9a` — the amendment: the `Amendment 2026-08-01 (D2)` block at `SPEC.md:506-521`, the D2 Decision cell, and a new `tests/test_spec_amendments.py` (9 tests).
- `059eba1` — ledger Status set to `**amended** 1be8d9a`, the two-commit shape D1/D6/D8/D11 used, with a new word in that column.
- this step: the DEVLOG.md entry only.

All three verifies re-run on the final tree: **765 passed** in the full suite (up from 756, none weakened, skipped or deleted), the SPEC grep and the ledger grep exit 0, two `D2:` commits in range. No existing test was changed, because nothing in the tree asserted anything about this clause. The DEVLOG commit touches no code.

Four things worth carrying:

- **The item says §5 and the clause is in §3.** Both readings land on the same paragraph: `SPEC.md:499-504` opens "Cost caps are relative, per §5", so §3's bounds table is where §5's cap policy is written down. The amendment went beside that paragraph. D3's other two sites (`SPEC.md:681-683` and `711-712`) are genuinely in §5 and are untouched.
- **The amendment is scoped to one clause, not to the paragraph.** D3's startup cap-versus-median sentence sits in the same six lines and was deliberately left alone, as was `max_item_cost`'s 3× median, which still arms on a metered backend. The D3 item therefore still has all three of its sites intact; if it had been swallowed here it would have had nothing left to amend.
- **`amendment_defect` in `tests/test_spec_amendments.py` is meant to be reused, not copied.** It is one definition of what an amendment is: clause still present, an `Amendment 2026-08-01` note within 12 lines of it, the note naming the divergence id and citing DIVERGENCES.md. D3, D5 and D9 should add a two-line test each and a clause constant, not a second checker. It returns a defect string rather than a bool so a failure says which half went missing. Its five negative controls are synthetic documents missing the note, the clause, the citation, naming a different divergence, and with the note moved to the end; discrimination against the real file was proved separately by cutting the note out of `SPEC.md` and watching both D2 tests fail, then restoring from a `/tmp` copy.
- **`**amended**` is a new word in the ledger's Status column.** The Proposed column already says `fix spec`, and a spec amendment resolves a divergence by changing the document rather than the tree, so `**fixed**` would have been misleading. D3, D5 and D9 should match. Both verify greps are indifferent to the word. Unchanged from the last two items: the goal's "684-test suite" is a stale floor (the tree is at 765), and the full suite now takes about 160s, over the default 120s command timeout.
## 2026-08-01 — i_af56a7a7836c — D2: leave §5's max_step_cost / 4x running median clause in place in SPEC.md and add an amendment note beside it, headed 'Amendment 2026-08-01', citing DIVERGENCES.md, saying the cap moves to wall-clock and iterations because on a subscription backend the dollar figures are notional, and recording that max_step_cost was dropped because the unit was wrong rather than because the bound was unwanted; fill the D2 Decision cell in DIVERGENCES.md; commit with 'D2:' in the message.

COMMIT done. Item i_af56a7a7836c is closed; worktree clean, nothing staged.

**Note for the next step**

Three commits carry D2, all authored `plimsoll <noreply>`, unsigned (`%G?` = N), hooks disabled:

- `1be8d9a` — the amendment: the `Amendment 2026-08-01 (D2)` block at `SPEC.md:506-521`, the D2 Decision cell, and a new `tests/test_spec_amendments.py` (9 tests).
- `059eba1` — ledger Status set to `**amended** 1be8d9a`, the two-commit shape D1/D6/D8/D11 used.
- `d6b14f6` — this step: the DEVLOG.md entry only, 1 file, +21 −0.

All three verifies re-run on the final tree: **765 passed** in the full suite (up from 756, none weakened, skipped or deleted), SPEC grep and ledger grep exit 0, two `D2:` commits in range. The DEVLOG commit touches no code, so the suite result is unchanged from EXECUTE's.

Four things worth carrying. The item said §5 and the clause is in §3, but both readings land on `SPEC.md:499-504`, which opens "Cost caps are relative, per §5"; D3's other two sites (`681-683`, `711-712`) are genuinely in §5 and are untouched. The amendment was scoped to one clause and not the paragraph, so D3's startup cap-versus-median sentence and `max_item_cost`'s 3× median are both intact and D3 still has all three of its sites. `amendment_defect` in `tests/test_spec_amendments.py` is one definition of what an amendment is (clause present, note within 12 lines, note naming the divergence and citing DIVERGENCES.md) and D3, D5 and D9 should add a clause constant and a two-line test each rather than a second checker. And `**amended**` is a new word in the ledger's Status column, chosen because the Proposed column already says `fix spec` and a spec amendment changes the document rather than the tree; the remaining three amendments should match, and both verify greps are indifferent.

Unchanged from the last two items: the goal's "684-test suite" is a stale floor (765 now), and the full suite takes about 155s, over the default 120s command timeout.

## 2026-08-01 — i_6cd73384e9ce — D3: leave §5's startup check that a cap sits above the observed median in place in SPEC.md and add an amendment note beside it, headed 'Amendment 2026-08-01', citing DIVERGENCES.md, restating the check in wall-clock and iterations for the same reason recorded for D2; fill the D3 Decision cell in DIVERGENCES.md; commit with 'D3:' in the message.

COMMIT done. Item i_6cd73384e9ce is closed; worktree clean, nothing staged. All three verifies re-run on the final tree: 768 passed (765 before, +3 from this item, none weakened, skipped or deleted), the SPEC grep and the ledger grep exit 0, two `D3:` commits in range.

Three commits carry D3, all `plimsoll <noreply>`, unsigned, hooks disabled:

- `2cfd155` — the amendment: an `Amendment 2026-08-01 (D3)` block at `SPEC.md:701-724`, the D3 Decision cell, and three tests appended to `tests/test_spec_amendments.py`.
- `80ce79f` — ledger Status set to `**amended** 2cfd155`, D2's two-commit shape.
- this step: the DEVLOG.md entry only, no code.

**The clause is §5's bullet, and D2's was §3's paragraph.** They are the same defect in two positions. The note sits at `SPEC.md:701`, three lines below the bullet at 697-699, which is left byte-for-byte intact. §5 restates the same sentence a third time in the run ceiling's defaults at 751-754, and one note covers that in prose rather than a second note being added: two notes for one decision are two things to keep in step, and the negative control pins the restatement as untouched so the amendment cannot quietly grow to swallow the paragraph. `max_item_cost`'s 3× median is likewise still asked for as written.

**`amendment_defect` was reused, not copied**, exactly as D2 left it: a `D3_CLAUSE` constant (`a cap set below it is a configuration error`, unique in the document) and three tests. Discrimination against the real file was proved rather than assumed, by running the checker over `SPEC.md` with the note paragraph cut and again with the clause line cut, and watching it name the missing half each time. The checker's five synthetic negative controls were not duplicated for D3.

**Two things for D5 and D9, the remaining amendments.** SPEC.md is hard-wrapped mid-phrase, so any assertion about a sentence has to run over whitespace-collapsed text; my first scope control asserted against raw text and failed on a line break, which is a cheap failure to avoid twice. And `**amended**` in the Status column now has three users, so it is a convention rather than a one-off.

**One correction to the record.** EXECUTE made this item's first two commits under the operator's git identity, `EdwardAThomson <30219315+...@users.noreply.github.com>`, which SPEC.md §9's identity table forbids: agent commits are `plimsoll <noreply>` and unsigned, so that agent output is never attributed to the keyholder. COMMIT reset both (nothing was pushed, and this repo writes no remote) and remade them with the harness identity, `--no-gpg-sign` and `core.hooksPath=/dev/null`, which is why the ledger cites `2cfd155` and not the `2c2b547` EXECUTE's own note names. The rewritten tree was diffed against the pre-rewrite tree and differs in exactly one line, the ledger's own hash citation. Later items should set the identity on the commit itself; `git config user.name` in this clone is the operator, so the default is wrong every time.

Unchanged: the goal's "684-test suite" is a stale floor (768 now), and the full suite takes about 130s, over the default 120s command timeout.

## 2026-08-01 — i_6cd73384e9ce — D3: leave §5's startup check that a cap sits above the observed median in place in SPEC.md and add an amendment note beside it, headed 'Amendment 2026-08-01', citing DIVERGENCES.md, restating the check in wall-clock and iterations for the same reason recorded for D2; fill the D3 Decision cell in DIVERGENCES.md; commit with 'D3:' in the message.

COMMIT done. Item i_6cd73384e9ce is closed; worktree clean, nothing staged.

Three commits carry D3, all `plimsoll <noreply>`, unsigned (`%G?` = N), hooks disabled:

- `2cfd155` — the amendment: the `Amendment 2026-08-01 (D3)` block at `SPEC.md:701-724`, the D3 Decision cell, three tests appended to `tests/test_spec_amendments.py`.
- `80ce79f` — ledger Status set to `**amended** 2cfd155`, D2's two-commit shape.
- `31dce01` — the DEVLOG.md entry only, no code.

All three verifies re-run on the final tree: **768 passed** (765 before, +3 from this item, none weakened, skipped or deleted), SPEC grep exit 0, ledger grep exit 0 with two `D3:` commits in range.

**One correction worth carrying.** EXECUTE made this item's first two commits under the operator's git identity. SPEC.md §9's identity table forbids that: agent commits are `plimsoll <noreply>` and unsigned, so agent output is never attributed to the keyholder. I reset both (nothing pushed, and this repo writes no remote) and remade them with the harness identity, `--no-gpg-sign` and `core.hooksPath=/dev/null`. That is why the ledger cites `2cfd155` rather than the `2c2b547` EXECUTE's note names. I diffed the rewritten tree against the pre-rewrite tree: it differs in exactly one line, the ledger's own hash citation. `git config user.name` in this clone is the operator, so the default is wrong every time; later items should set the identity on the commit itself.

**For D5 and D9, the two remaining amendments.** The pattern is now settled and reusable: a `D<n>_CLAUSE` constant plus three tests against `amendment_defect`/`amendment_note`, not a second checker; `**amended**` in the Status column has three users. Two practical notes: SPEC.md is hard-wrapped mid-phrase, so any assertion about a sentence must run over whitespace-collapsed text (my first scope control failed on a line break); and scope the note to one clause, proving the neighbours untouched with a negative control, which is what left D3 all three of its sites intact after D2.

Unchanged: the goal's "684-test suite" is a stale floor (768 now), and the full suite takes about 130s, over the default 120s command timeout.

## 2026-08-01 — i_7086f3638b44 — D5: leave §7's harness-written LATER.md clause in place in SPEC.md and add an amendment note beside it, headed 'Amendment 2026-08-01', citing DIVERGENCES.md, recording that LATER.md is operator-maintained because its entries are judgements about scope the operator should be making, and that hand maintenance has worked throughout; fill the D5 Decision cell in DIVERGENCES.md; commit with 'D5:' in the message.

Nothing left to commit: the item's work landed in EXECUTE and the tree is clean.

---

**COMMIT note — i_7086f3638b44 (D5)**

Verify passed 3/3; working tree clean; no staged diff, so no new commit was made.

Item complete on two commits, both matching `D5:`:
- `cca78fa` D5: amend §7's LATER.md writer to the operator, keeping the clause (SPEC.md +16, DIVERGENCES.md Decision cell, tests/test_spec_amendments.py +56)
- `86b4e74` D5: cite the amending commit in the ledger row (status → `**amended** \`cca78fa\``)

The sha cited in the D5 ledger row resolves to the amending commit itself. Suite at 771 passing, no existing test altered.

Next item in the goal is D9: the §12 `llm-backends` transport-seam clause, the last of the four spec amendments, on the same form as D2/D3/D5. `tests/test_spec_amendments.py` already has `amendment_defect` reusable for it, and `parts/clauses/notes.md` carries the transcribed reasoning and the clause's line number.

## 2026-08-01 — i_2854c0625320 — D9: leave §12's llm-backends transport-seam clause in place in SPEC.md and add an amendment note beside it, headed 'Amendment 2026-08-01', citing DIVERGENCES.md, recording that the harness drives the provider SDK directly because the claude_cli_interface path drops the usage data this project exists to record, as already noted in LATER.md; fill the D9 Decision cell in DIVERGENCES.md; commit with 'D9:' in the message.

Committed; waiting on the suite to confirm the committed tree.

## 2026-08-01 — i_078de7af2f27 — Add a test in the suite, named so it matches -k 'amendment or superseded', asserting for each of the four superseded clauses (max_step_cost, the startup cap-versus-median check, the harness-written LATER.md clause, the llm-backends transport seam) that the clause text is still present in SPEC.md and that a dated 'Amendment 2026-08-01' note citing DIVERGENCES.md accompanies it, with a negative control asserting the same test reports failure for a clause text SPEC.md does not contain; commit with 'D2 D3 D5 D9:' in the message.

Committed as `d694160`, subject `D2 D3 D5 D9: pin all four superseded clauses on one table, controlled against the real SPEC.md`. One file, `tests/test_spec_amendments.py`, +52 -0. Working tree clean.

Both verifies re-run on the committed tree: `-k 'amendment or superseded'` gives 30 passed / 749 deselected, full suite **779 passed in 115s**. Lint was clean in EXECUTE and nothing changed since.

Note for the next step: item i_078de7af2f27 is done and the four spec amendments (D2, D3, D5, D9) are now all pinned by tests plus a control that reads the real SPEC.md. The honest caveat worth carrying: the four positive assertions duplicate coverage that landed with `1be8d9a`, `2cfd155`, `cca78fa` and `1db4e41`, so verify `v_33c072534326` already passed before this item began; only the negative control (`test_superseded_clause_check_fails_for_a_clause_spec_does_not_contain`) was genuinely new. Remaining goal work is the six code fixes: D1, D6, D7, D8, D10, D11. I added a `Co-Authored-By: Claude Opus 5` trailer per the standing git instruction, which prior commits in this series do not carry; if the harness wants message consistency across the run, that trailer is the one difference to normalise.

