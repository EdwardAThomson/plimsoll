# Divergences

Where the implementation and the specification disagree, what we propose to do
about each, and the decision once it is taken.

Source: the open-mode spec audit of 2026-07-30, run `r_5568723a3f33`, which read
`SPEC.md` and `SCHEMA.md` against the tree at `7ca13af` and recorded fifteen
divergences with a command, real output and an exit status each. The full
evidence is in that run's `FINDINGS.md` (kept at
`~/Projects/scratch/spec-audit/`); this file carries only the verdicts.

**A divergence is a disagreement, not a bug report.** It can be resolved from
either end. Three verdicts are available:

- **fix code** — the spec is right and the implementation is behind.
- **fix spec** — the clause was aspirational, or has been overtaken by a
  decision made since. The code's behaviour is correct or better.
- **accept** — both are defensible and the gap is deliberate. Say why, and say
  what would change the answer.

Nothing here is resolved by deleting a clause. A superseded clause stays in
`SPEC.md` with an amendment note beside it recording what we do instead and
why, on the same principle the harness applies to itself: `finding.supersedes`
keeps the corrected claim, `verify_cmd.supersedes` keeps the replaced test with
the finding that justified it. A spec we silently rewrite is a spec whose
history we cannot audit, and the reasoning is the part we will want back.

**Status** is against the current tree, re-checked 2026-08-01, not against the
audit's snapshot. Two have moved since it ran.

**Debt** marks a divergence that also appears in the agent comparison
(`r_f6dca96683df`) as an area where a reviewed project does better. Those carry
into `DESIGN-DEBT.md` with prior art attached, so the fix is a design to read
rather than one to invent.

---

## The ledger

| # | Divergence | Status | Proposed | Decision | Debt |
|---|---|---|---|---|---|
| D1 | §5's run ceiling is never set and `ceiling.alert` is never emitted | **fixed** `4174655` | fix code | Built on this run's recorded assumption: the operator supplies unit and value together on `plimsoll run` or the run has no ceiling at all. No default was reinstated, not even §5's own $50 — a ceiling nobody chose is the "control that silently does not exist" wearing its other face, and D2/D3 have already recorded that §5's dollar figures are the wrong unit on this project's backends. A unit that disagrees with `bounds.is_metered` is refused at run creation, before the directory, the repo or the database exist, with a message naming both the unit asked for and the one the backend charges in; coercing it would hand back a ceiling the operator never saw. `usd` on a subscription and `hours` on the metered API are both refused, so the rule is the backend's unit and not a blocklist of one word. The check runs inside `poll_control`, beside the heartbeat, rather than only at the item boundary: wall-clock is the ceiling's unit on a subscription backend and a run whose single item takes sixty hours reaches no boundary, so a boundary-only check would be silent on exactly the run §5 wrote the ceiling for. The multiple already announced is read back off the stream, not held in memory, so a resumed run inherits it; a step that jumps two multiples emits one alert naming the highest reached. Nothing in `bounds` writes and nothing anywhere stops: the alert is emitted, the run carries on, and a proof of that is the end-to-end test that finishes both items two multiples past its ceiling. Two arithmetic traps are pinned by tests because both would disable the control quietly: a NULL `cost_usd` is not counted rather than counted as zero (else a subscription run alerts at $0 forever), and the multiple carries an epsilon (0.1+0.1+0.1 divided by 0.1 is 2.9999999999999996, which would defer the third alert for good). | ✓ |
| D2 | §3's `max_step_cost` (4× running median) is absent | **amended** `7496e3e` | fix spec | The clause stays and an `Amendment 2026-08-01` note sits beside it at §3's bounds table, citing this file. The unit was the error, not the bound: on a subscription backend the reported cost is notional, so 4× the running median *step cost* compares two numbers that mean nothing and the cap can never trip, which is the "control that silently does not exist" D1's cell already names in its other guise. `max_step_cost` was therefore dropped for its unit and not because a per-step bound was unwanted, and the note says so in those words so a later reader cannot mistake this for a relaxation. What still holds a step is what §3's table already enforces, 25 tool calls and 3 requeries; either side of it the bound is wall-clock and iterations, and the note names only constants `bounds.py` already defines: `MAX_ITEM_WALL_CLOCK_S` (four hours per item) and `iteration_budget` (`ceil(1.5 × items)` per run). No per-step wall-clock number is named, because none has been measured and §3 says these move by measurement rather than taste; inventing one would smuggle an unrequested behavioural decision in behind a documentation fix. Nothing in the code changed, deliberately: the operator asked for a spec amendment. `max_item_cost`'s 3× median is left alone, since on a metered backend dollars are the unit the backend charges in. D3's startup cap-versus-median sentence sits in the same paragraph and is left untouched for D3's own note. `tests/test_spec_amendments.py` pins both halves, since a clause silently deleted and a note silently deleted are the two ways this resolution can rot. | |
| D3 | §5's startup check that a cap sits above the observed median is absent | **amended** `bce9e88` | fix spec | The clause stays and an `Amendment 2026-08-01` note sits beside it in §5's cost-control bullets, citing this file. This is D2's defect in its other position, so the note mirrors D2's reasoning rather than re-arguing it: the check weighs a configured cap against the run's own observed distribution, both sides of that comparison were dollars, and on a subscription backend the reported cost is notional, so the comparison can neither pass nor fail meaningfully. The unit was wrong rather than the bound unwanted, and the note says so in those words for the same reason D2's does. Restated, the check compares against the observed distribution in whichever unit the backend charges in. The metered half already runs and is left alone: `bounds.item_cost_cap` is 3× the running median item cost, arming only once `bounds.COST_CAP_MIN_SAMPLES` samples exist. The subscription half is wall-clock and iterations, and the note names only constants `bounds.py` already defines (`MAX_ITEM_WALL_CLOCK_S`, `iteration_budget`); no wall-clock or iteration median figure is named, because none has been measured and naming one would smuggle a behavioural decision in behind a documentation fix, which is the restraint D2 recorded. What the harness reports at startup today is the half of the check needing no samples: D1's `bounds.check_ceiling_unit` refuses at run creation a ceiling whose unit disagrees with `bounds.is_metered`, so a dollar ceiling on a subscription is caught before the run spends anything. §5 restates the same sentence in the run ceiling's defaults (`$50`, 3× the running median item cost); one note covers both in prose rather than a second note being added, since two notes for one decision are two things to keep in step. Nothing in the code changed, deliberately: the operator asked for a spec amendment. `tests/test_spec_amendments.py` pins clause and note together on the checker D2 left reusable, with a negative control asserting the run-ceiling restatement and `max_item_cost` are untouched, so an amendment that quietly grew to cover the whole paragraph would fail. | |
| D4 | §3/§5's stall signal never reached `progress` | **fixed** `6bad5e5` | — | done | |
| D5 | §7's `LATER.md` scope tripwire has no writer | **amended** `8b915fe` | fix spec | The clause stays and an `Amendment 2026-08-01` note sits beside it in §7's operator-files table, citing this file. What it supersedes is one cell, the `LATER.md` row's writer, and the note says so in words: it necessarily sits within a few lines of four other rows whose writers three divergences on this ledger have just fixed in code (D8's `ASSUMPTIONS.md` at INTERPRET, D6's `BLOCKED.md` on exit 2 and attempt exhaustion, D7's stamped `DEVLOG.md` per iteration), and an amendment that quietly grew to the whole table would read as retracting all three. Both recorded reasons are in the note rather than only the verdict, because the second is what settles it: hand maintenance has worked throughout, so a writer would be replacing something that already does the job, and the entries are judgements about scope, whether a thing the run wants to build is traceable to a checklist item or is creep, which is the operator's judgement to make. A loop ruling on its own scope rules on what its own definition of done leaves out, which is the drift §1's frozen checklist exists to stop, so this is the row where an absent writer is the right outcome rather than the debt. The supporting paragraph below the table is untouched and the note says that too: the tripwire is still the tripwire and only the hand on it changes, so nothing here weakens §1's traceability rule. Nothing in the code changed, deliberately: the operator asked for a spec amendment. `tests/test_spec_amendments.py` pins clause and note together on the checker D2 left reusable, with a negative control asserting the other three writers and the tripwire sentence survive, which is exactly the failure mode the note's placement makes possible. | |
| D6 | §3/§7's `BLOCKED.md` is not written on exit 2 or attempt exhaustion | **fixed** `6bad5e5` `a005550` | fix code | Both paths now re-render the whole file through the same `blocked.write_blocked` the queue-exhaustion path already used, never appending: the document is a rendering of the item table, so two parks in one run leave one file rather than two halves that can disagree with each other and with the database. The trigger is the recorder's return value, hung off `run_item` because `queue` is a pure state machine that never learns the worktree root — and only the recorder knows a park happened, since `record_failure` returns `blocked` at the ladder's limit and `ready` on every attempt before it. Deliberately narrow: `record_halt` and `record_auth_blocked` also park an item and still write nothing, because the audit named exit 2 and attempt exhaustion and widening the trigger silently is how a rule stops meaning what it says. Two consequences worth having on record. The doc audit appends findings to this same file unstamped, so the writer's refusal is a live path rather than a defensive one, and it is swallowed exactly as `lifecycle._record_exhausted` swallows it: the park is already durable in the item row and `blocked.raised`, and writing a file must never be what stops an item being parked. And a mid-run file is uncommitted, so the next retried item's `git clean -fd` can take it — acceptable because the render is whole-file and idempotent, so the next park or the run's own ending restores it. **Superseded 2026-08-02 in its narrowness only, `3133951`.** The text above declined to widen the trigger to `record_halt` and `record_auth_blocked`, on two grounds: that the audit named two paths, and that widening a trigger silently is how a rule stops meaning what it says. The second still holds and this widening is not silent (SPEC.md §7 carries an amendment note, `ItemAttempt.park_recorded` carries the reasoning, `tests/test_exhausted.py::TestTheOtherThreeParks` pins each path). The first did not survive this row's own fix. Before it there was no mid-run `BLOCKED.md`, so an unwritten park left an absence; after it the file exists and is a whole-file render of current state, so an unwritten park leaves a wrong file, a complete-looking Parked ledger missing the item that just parked. `blocked.foreign_report` cannot catch that: the stale file carries this run's id. All five sticky parks now re-render through `park_recorded`: exit 2, the §3 ladder's limit, the §5 ceiling trip, §4 rung 3 with rotations exhausted, and the gate anomaly. | |
| D7 | `DEVLOG.md` is written unstamped, and the harness's own writer then refuses it | **fixed** `dc1cf06` | fix code | The append now goes through the same §2 discipline as `findings.py` and `blocked.py`: the stamp is written when the file is created and the writer refuses a file `survey.parse_stamp` does not accept, since an unstamped log is somebody's hand-written one. Two departures the append-only shape forces. The stamp is written once rather than per entry, so it carries the run that started the log and not the run appending today, which is the honest reading of a file that outlives any one run. And `regenerable: false`, because the log is model prose about work already committed and no table can rebuild it — the field says whether a run may recreate the file, and here it may not. The refusal is caught in the loop and recorded on the same §3 ladder as a missing entry rather than raised out of `run_item`: finding a human-authored `DEVLOG.md` is a fact about the project, not a crash. | |
| D8 | The `assumption` table has no writer; `ASSUMPTIONS.md` renders from memory | **fixed** `efc7c85` | fix code | The table is now the record and the file a rendering of it, in the shape `findings.py` already had: `plimsoll/assumptions.py` derives a mechanical `a_` id, validates before any side effect, inserts, emits the `assumption.recorded` the §3 registry has carried since v2 without a single emitter, and regenerates the whole stamped file. Rows go in at INTERPRET, before the preamble commit, so `interpret()` now takes the connection and a `recorded_at` the way `plan()` takes `created_at`; that changed two test helpers and no assertion. Three choices worth recording. The rendering orders by `rowid`, not by id: one INTERPRET stamps every row with the same `recorded_at`, so ordering on the id would sort a run's decisions by a hash instead of by the order they were decided in. The containment helper is shared with `findings.py` rather than copied, because `ambiguity`, `choice` and `rejected` are free text a model wrote and the tuple renderer interpolated them raw, which is the bug that damaged the audit run that found this one; a multi-line ambiguity would forge a heading, so it is refused during argument validation, where the refusal lands before SPEC.md is written rather than between the two §2 files. And `assumption.recorded` now reaches the stream before `run.started`, so §3's "first thing written" describes the loop's first event and not the run's. Holding the rows back until the loop starts was the alternative, and it would have put the table and its events out of step with the document that renders them. | |
| D9 | §12's `llm-backends` transport seam is unused; the harness drives the SDK | **amended** `adca32e` | fix spec | The clause stays and an `Amendment 2026-08-01` note sits beside it at §12's opening decision, citing this file. Exactly two sentences are superseded and the note names both: the decision that `llm-backends` is the transport layer and that the harness does not touch provider handling, and "Everything below it stays `llm-backends`' problem" beneath the seam block. What replaced them is what the harness built: `live_backend.LiveBackend` calls the provider SDK's `messages.create` itself and carries its own per-model price table, and `DelegateExecutor` parses `claude -p --output-format json` rather than routing through `claude_cli_interface`. The reason needed no inventing, because §16 already reasoned it out under "Usage must be parsed, not inherited": that path drops the usage and `total_cost_usd` this project exists to record, and cost-per-shipped-item is the headline metric §12's own gap table names three paragraphs below its decision. §16 was right and §12 never caught up, which is why "a defensible choice badly described" is exact and why the amendment is narrower than the row's summary suggests. Two corrections are recorded rather than carried forward. The audit paragraph above says the reason is already in `LATER.md`; it is not, since `LATER.md`'s only mention of the seam is one clause of the list summarising this same audit and carries no reasoning, so the note cites §16 instead and `LATER.md` was left alone (D5 has just made it operator-maintained). And "unused" overstates it: `llm-backends` still constructs the Anthropic client for its key canon and its retry and timeout hardening, and still supplies the API key the live smoke reads, so the note says in words that nothing here licenses removing the dependency. It is not the transport seam; it is a provider-plumbing library the harness calls. §12's gap table, the `Turn`/`Response`/`Usage` shape and the ruling that the new code lives in the harness rather than upstream are untouched, and the negative control asserts all three plus the §16 sentence the note cites, since an amendment that grew into retracting the seam design would retract the thing that was built and is right. Nothing in the code changed, deliberately: the operator asked for a spec amendment. `tests/test_spec_amendments.py` pins clause and note together on the checker D2 left reusable. | |
| D10 | `attempt.transport_retries` is written faithfully and never read back | **fixed** `858ad5a` | fix code | Both renderings now carry a line of their own, on the run's total and only when a retry was actually recorded: a zero on every healthy run is wallpaper, and an operator who learns to skip the line will skip it on the run that needed it. It sits apart from the cost series rather than as a column in it, because §4 asks for these to be surfaced separately and a number folded into that series would read as part of what the run spent. The wording says "backoffs survived, never item attempts" and never "failure", since a transport retry is precisely the thing that does not consume one of an item's two attempts. | |
| D11 | `read_file` returns the `.env` the sandbox masks for shell commands | **fixed** `c78f7a7` | fix code | Both doors now read one list, `safety.MASKED_FILENAMES`, because a deny list local to the tool is precisely how this door came to be left open while the other was closed. They still close differently, and must: `sandboxed_argv` masks, so the shell command succeeds and reads an empty file, a property nothing inside the namespace can bypass; `read_file` runs in the harness process, where no mount reaches, so it can only refuse. The refusal is returned as the tool result rather than raised. A `.env` read is an agent doing something plausible that it must not be allowed to do, not the malformed request `PathEscapesRoot` answers, so the step sees why it was turned away, spends no requery and carries on — where empty contents would have been indistinguishable from an empty file. The check is never gated on `sandbox_available()`: the shell path degrades to an unsandboxed shell on a kernel without user namespaces, and inheriting that degradation would reopen the hole on exactly the machines that need it shut. Paths are matched as written and after resolution, so a symlink aimed at the secret is refused with it. **Extended 2026-08-02, `491d4e1`.** D11 closed the tool door's read half; the write half stayed open, so `write_file` overwrote the `.env` that `read_file` refused. `safety.is_masked_path` now gates every path-taking tool, checked above the per-tool branches in `_dispatch_tool` rather than inside one of them, since branch-local placement is what let the two halves diverge. The shell door was never asymmetric: a bind mount over `/dev/null` discards a write as surely as it empties a read, so `sandboxed_argv` has always been shut both ways and only this door was half open. The write half is not a smaller version of the read half. A leaked `.env` is recovered by rotating a key; an overwritten one is not recovered at all, being untracked, unrestored by `reset_worktree`'s `git reset --hard`, unnoticed by its `git clean -fd`, and held nowhere else. The agent that does it is likelier careless than hostile, a hostile one having the shell. Refused as a tool result rather than raised, per D11's own precedent. | ✓ |
| D12 | §6's memory store does not exist; three of four mechanisms absent | open | fix code | **2026-08-02: open, and deliberately not scheduled.** The verdict is unchanged and this row stays open: the spec is right and the code is behind, so nothing in `SPEC.md` §6 is amended and no note was added there. What is recorded is the scheduling decision, because a gap this size with no statement of intent reads as oversight three months later. The reasoning and a staged sketch are in `DESIGN-DEBT.md`, section "A persistent memory store, and invalidation of what it holds", in the dated note at the end of it; `LATER.md`'s "Memory invalidation is not built (SPEC.md §6)" carries why it matters and is untouched. It is "not yet" rather than "not ever". Two reasons, one of them this ledger's own: it is a phase of work rather than a patch, as the "Fix code, but a decision comes first" section below already says, and it waits behind D15's split, because retrieval lands at payload assembly and payload assembly is inside `loop.py`. Re-checked against this tree today: `plimsoll/db.py` creates ten tables and none of them holds memory, and `plimsoll/environment.py:16` still says the durable/volatile store is unbuilt and that the module "holds no cache at all". | ✓ |
| D13 | §10 says an unfailed verification is not evidence; controls are optional | **decided** 2026-08-01 | fix spec, then code | Required on `build` items, optional on `inquiry` items, enforced where the checklist is frozen rather than asked for in a prompt. A build item's evidence is a test it wrote, and a test that cannot fail is worth nothing; an inquiry item's evidence is a finding carrying a command, real output and an exit status, which is a different and sufficient proof. Required everywhere would have blocked both `r_5568723a3f33` and `r_f6dca96683df`. Optional everywhere has had a full trial and failed it, and §10 stakes one of the project's two originality claims on the requirement being real. Recorded as a change of position. **Spec amended (§3, §10); the freeze-time enforcement is not yet written, so the spec now leads the code here.** | ✓ |
| D14 | §16 says the delegate starts each step fresh; it passes `--resume` | **decided** 2026-08-01 | fix spec | Amend §4 and §16 rather than drop `--resume`. This divergence was overstated when it was filed: `executor.py` drops the session at the start of every attempt, so the delegate resumes only between the steps of one item attempt and never across items or retries. §4's tax argument is about a session that grows across a whole run, which this cannot do. §16 already conceded per-item freshness and described the mechanism wrongly ("without `--resume`"); both are now amended, and §4 carries the concession too, because a reader of §4 alone would not meet it. `r_f6dca96683df` published the same concession unprompted. | |
| D15 | §11 forbids a god-file; `loop.py` was 1,412 lines, now 1,594 | worse | fix code | **2026-08-02: worse again, and a split is in flight.** The status word is left alone deliberately, on D13's precedent for a half-resolved row: the state goes in this cell in prose and the word stays the last thing anyone verified. `plimsoll/loop.py` reached **2,123 lines** at `d419cea`, against the 1,594 the Divergence cell records and the 1,710 it stood at when the day began (`2029ef1`); `git diff 2029ef1 HEAD -- plimsoll/loop.py` is 443 insertions against 30 deletions. **Three** of that day's fix branches landed in it, not the four this note was commissioned to record: `1eb978b` (`fix/blind-retry`, the prior-attempt block and the correction path), `cea94d4` (`fix/amend-door`, the flag the step prompt now has to render) and `5798e20` (`fix/part-escape`, the write refusal at the tool seam). `git log --follow -- plimsoll/loop.py` names no other commit from 2026-08-02, so the count here is the tree's rather than the commissioning brief's. A split was commissioned the same day and is in flight on branch `fix/loop-split`, which from this worktree sits at `d419cea` with no commit of its own, so this row is **not** marked fixed: whether it landed is not visible from here, and a ledger that guesses is worse than one that waits. The next reader should check the line count against the tree before trusting either number. One thing the split will not close: §11 says "Budget it a hard line limit and split when it is hit", and no limit exists anywhere, in `plimsoll/`, in `tests/` or in `scripts/`. The row has moved the wrong way twice under a rule with nothing enforcing it, so a split alone leaves the mechanism that let it happen exactly as it was. | |

---

## Why each verdict

### Fix code, uncontroversial

**D10, D7, D11** are small and want no discussion. D10 is a line in the
`progress` rendering for a column that is already populated. D7 routes one
writer through the stamped-write path every other document writer already uses,
ending an inconsistency where the harness produces a file its own reader
classifies as human-authored and refuses to touch. D11 is a security hole: a
step's `read_file` tool reads `.env` in the harness process, consulting nothing
in `safety`, while `safety.sandboxed_argv` masks that same file for shell
commands. The masking exists; one door was left open.

**D6** was half done: `blocked.py` wrote `BLOCKED.md` when the queue ran out of
runnable work, while the two paths the audit actually named, exit 2 and
per-item attempt exhaustion, wrote nothing and an item could park on either
while the run carried on. Both now go through the same writer. On an open run,
whose queue may never empty, that is the difference between a park an operator
can read today and one they read whenever the run happens to end.

**D8** is the same shape as the bug that cost run `r_5568723a3f33` most of its
early effort: a table with a renderer and no writer. `ASSUMPTIONS.md` is what
SPEC.md §1 asks the operator to read before anything else, and it is currently
rendered from an in-memory tuple, so nothing about the run's interpretive
choices is queryable, resumable, or visible to the doc audit.

**D15** is real but not urgent, and it has moved the wrong way under this
month's work. A refactor with no behavioural change is exactly what a large,
frozen test suite is for.

### Fix code, but a decision comes first

**D1** is the most consequential item here. §5 calls the ceiling "what makes an
unbounded open run safe to walk away from", and no run to date has had one.
What blocks a straight fix is that the unit is a choice: §5's own table makes
it dollars on a metered backend and wall-clock or iterations on a subscription,
and every run so far has been on a subscription, where the dollar figures are
notional. So the fix and the D2/D3 spec amendment are one decision, not two.
SWE-agent and Hermes both enforce bounds (comparison run, ruled-out axis on
enforcement), so this is debt with a reference implementation.

**D12** is the largest known gap in the system and already has an entry in
`LATER.md` explaining why: a cached *negative* capability does not stop a build,
it silently redirects it into workarounds, and every workaround looks like
diligence in the log. It is a phase of work, not a patch, and §6 is also the
part of the spec most likely to be wrong in detail once something real exists.
memU in the review corpus is a memory framework; that is the design to read.

### Fix spec

**D2 and D3** are one family, and the decision that overtook them has already
been made: on a subscription backend the dollar figures are notional, so a cap
expressed in dollars measures nothing. §5's own unit table argues against §5's
own cap clauses. The amendment should rewrite the family in wall-clock and
iterations and record that `max_step_cost` was dropped because the unit was
wrong, not because the bound was unwanted.

**D5** asks for a `LATER.md` written by the harness. It has been maintained by
hand throughout and that has worked; the entries in it are judgements about
scope, which is the kind of thing the operator should be writing. The clause
should say so.

**D9** describes `llm-backends` as the transport seam. The harness imports the
provider SDK directly and keeps its own price table, and the reason is already
recorded in `LATER.md`: the `claude_cli_interface` path drops the usage data
this project exists to record. That is a defensible choice badly described.

### Decided 2026-08-01

Both were settled by the operator on 2026-08-01. The arguments below are kept
as they were written, so the decision can be read against the case that was put
rather than against a summary of it. The decisions themselves are in the ledger
above and the amendments are in `SPEC.md`.

One correction to the D14 argument as written: it says the delegate "is undoing
the thing the project is proudest of", and that overstates what the code does.
`executor.py` drops the delegate session at the start of every attempt, so
resumption is confined to the steps of one item attempt. The concession is real
and much narrower than this section claimed.

**D13** is load-bearing. The receipts argument is that a verification which has
never failed is not evidence, and `negative_control` is optional, so most ticks
in this repo were earned without one. Mandatory is the honest reading of §10 and
would block a great deal of work, including possibly a run in flight. Optional
in the spec weakens the claim the project is built on. A third position —
mandatory on `build` items, optional on `inquiry` — is defensible rather than a
fudge, since an inquiry item's evidence is its finding, but it is a change of
position and should be recorded as one.

**D14** looks like a stale document until you price it. §4's largest claim is a
fresh session per step with an explicit payload, measured against a 10×
re-billing tax. The delegate passes `--resume` between steps, so on that path
the claim does not hold. Either §4 and §16 are describing the loop executor and
should say so, or the delegate is undoing the thing the project is proudest of.
This also bounds what `COMPARISON.md` is allowed to claim.
