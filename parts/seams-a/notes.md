# Seams for D10, D7 and D11

Item `i_45690c437524`. A locating note, not a fix: every line number below was
read off the tree at the time of writing and no code was changed. Line numbers
are anchors for the fixing items, so re-grep the symbol if a number has drifted.

Sibling item `i_7a02e02bb5a7` covers D6, D8 and D1 in `parts/seams-b/notes.md`.

---

## D10: `attempt.transport_retries` is written and never read back

**Clause restored.** SPEC.md:663, on transport failures not consuming item
attempts: "Count transport retries separately, and surface them separately in
`progress`", because a run slow from rate limiting and a run that is stuck look
identical otherwise. SCHEMA.md:216 repeats it against the column: "surface them
apart". So the read side is specified as explicitly as the write side.

**Write side (exists, works).** Column `transport_retries INTEGER NOT NULL
DEFAULT 0` on `attempt`, SCHEMA.md:193.

- `plimsoll/queue.py:545` `end_attempt` is the only function that writes the
  column: the `UPDATE ... transport_retries = ?` at queue.py:586, bound at 595.
- Every state-transition writer accepts `transport_retries: int = 0` and passes
  it through to `end_attempt`: `release` (queue.py:451, param 461, passed 499),
  `record_success` (637/647/665), `record_failure` (720/729/746),
  `record_precondition_unmet` (847/855/874), `record_auth_blocked`
  (878/886/904), `record_halt` (908/916/934), `abandon` (938). Note
  `start_attempt` (queue.py:504) does **not** take it: the count is only known
  when the attempt closes.
- The count is accumulated in `plimsoll/loop.py`: `transport = 0` at loop.py:1194,
  `transport += result.transport_retries` at 1214, replayed into the event
  stream at 1240, then handed to each queue writer at 1312, 1330, 1351, 1370,
  1387, 1441, 1451, 1466, 1479, 1538 and 1551. The per-step counter itself is
  `transport_retries` in `run_step` (loop.py:570, closed over at 574, incremented
  582, returned in the record at 591); the field is declared on the step record
  at loop.py:382 with the comment "backoffs survived — never item attempts (§4)"
  and documented at loop.py:364.

**Read side (missing).** `plimsoll/progress.py` never mentions the column. Both
renderers select cost and nothing else from `attempt`:

- `_render_closed` (progress.py:477). Its attempt query is at 513-518,
  `SELECT a.cost_usd FROM attempt a JOIN item i ON i.id = a.item_id WHERE
  i.run_id = ? ORDER BY a.started_at, a.seq`, rendered as the `iteration costs:`
  series at progress.py:524. A second query for shipped-item cost is at 526-532.
- `_render_open` (progress.py:554). The `COST` block is at progress.py:670-690,
  with the same two-query shape (total at 671-677, since-last-established at
  680-688).
- `_alarms` (progress.py:210) is the third candidate surface, and the closest
  precedent for what D10 is asking for: it exists because a stall and an
  exhausted queue "were previously legible only by inference". Rate-limit drag
  is the same kind of fact. It reads the event stream rather than `attempt`,
  though, so a `transport_retries` line there would need a new query.

**Existing tests.** Nothing in `tests/` mentions `transport_retries` at all
(`grep -rn transport_retries tests/` is empty), so D10 has no test to weaken and
needs a new one plus its negative control. The renderer tests to extend are in
`tests/test_progress.py`: closed-mode assertions at 173-217 (`test_done_total_current_next`,
`test_cost_series_and_cost_per_shipped_item`) and open-mode at 220-266
(`test_goal_verbatim_and_findings`, `test_distance_unknown_and_windows`). The
compact/full pair at 583-625 matters too: whatever line D10 adds has to decide
whether it survives the compact view, and `test_the_alarms_survive_the_compact_view`
(test_progress.py:621) is the precedent that some lines must.

**Decision the fixing item owes.** Which surface, and on what condition. A
per-attempt column in the `iteration costs:` series, a run total in `COST`, or
an `_alarms` line that only appears above some threshold. The spec says
"surface them separately", which argues against folding the number into the cost
line, and `_alarms`' own docstring argues against a line that shows on healthy
runs. Both renderers need it: closed and open modes are separate code paths.

---

## D7: `DEVLOG.md` is written unstamped, and the harness's own reader refuses it

**Clause restored.** SPEC.md:63-69: "Provenance is stamped, not guessed. Every
file the harness generates carries a marker in frontmatter. Unstamped means
human-authored", and the table gives human-authored files "read only, never
edit, never overwrite". SPEC.md:897's artifact table names `DEVLOG.md`'s writer
as "loop, per iteration", so the harness generates it and must stamp it.

**The writer.** `plimsoll/audit.py:106` `append_devlog(root, item_id, statement,
summary, *, now)`. It builds `## <date> — <item_id> — <statement>\n\n<body>\n\n`
and appends with a bare `path.open("a", encoding="utf-8")`. No stamp is written,
no existing-file check happens, nothing in `plimsoll/survey.py` is consulted.
Constant `DEVLOG = "DEVLOG.md"` at audit.py:42.

**The discipline it should route through.** Two writers implement it identically
and are the pattern to copy:

- `plimsoll/findings.py:320` `write_findings`: refuse if the file exists and
  `parse_stamp(...) is None` (raising `RefusingHumanOverwrite`), else write
  `render_stamp(run_id, generated_at, regenerable=True) + "\n" + body`.
- `plimsoll/blocked.py:132` `write_blocked`: byte-for-byte the same shape.
- `plimsoll/interpret.py:428` and `plimsoll/plan.py:704, 960` do the same with
  `regenerable=False` for the frozen artifacts.

The pieces: `render_stamp` at `plimsoll/interpret.py:189` (a `harness:` block of
`generated_by` / `run_id` / `generated_at` / `regenerable`, with `generated_at`
passed in and never clocked, which is what keeps faux-backend replays byte
stable); `parse_stamp` at `plimsoll/survey.py:58`, deliberately strict, where an
incomplete stamp is not a stamp (survey.py:99) and therefore reads as human;
`RefusingHumanOverwrite` at `plimsoll/interpret.py:141`.

**The reader that currently misclassifies it.** `plimsoll/survey.py:114`
`survey()` via `_classify` (survey.py:105), called from `plimsoll/cli.py:195`
and the three e2e drivers (`e2e_closed.py:158`, `e2e_open.py:198`,
`e2e_closed_delegate.py:168`). An unstamped `DEVLOG.md` comes back
`provenance="human"`, which under SPEC.md:68 makes it read-only to the very loop
that writes it every iteration.

**Callers and the gate.** `plimsoll/loop.py:1529` calls `audit.append_devlog`,
immediately followed by the `audit.devlog_mentions` gate at loop.py:1530, whose
failure is an ordinary recorded failure via `queue.record_failure` (loop.py:1531-1539,
error text `doc audit: item id missing from DEVLOG.md`). `devlog_mentions` is at
`plimsoll/audit.py:122` and is a plain substring grep with missing-file-is-False.
The comment at loop.py:1523-1528 records why the append sits where it does: after
the staged footprint is captured, so the log never enters a scope diff.

**Existing tests.** `tests/test_doc_audit.py` is the file that pins current
behaviour: `test_append_writes_a_dated_entry` (114),
`test_append_accumulates_and_blank_summary_is_named` (119),
`test_mentions_is_a_grep_and_missing_file_is_false` (126),
`test_done_item_commits_its_devlog_entry` (137, reads `HEAD:DEVLOG.md` at 149),
`test_gate_blocks_when_the_entry_is_missing` (152, asserts the error string at
167), `test_mechanical_mode_with_no_backend` (287, assertions at 299 and 308).
Also `tests/test_loop.py:380`, which counts two files in a commit (the item's own
write plus the DEVLOG entry), and `tests/test_receipts.py:174-178`, which unlinks
`DEVLOG.md`. Both are footprint-sensitive: a stamp changes the file's first
write, not its file count, but the `test_loop.py:380` expectation should be
re-read before assuming it is unaffected.

**Two decisions the fixing item owes, both named here so they are not
discovered mid-edit.**

1. *Append versus regenerate.* Every existing stamped writer regenerates the
   whole file from the database. `append_devlog` is append-only and has no
   table behind it, so D7 cannot simply copy `write_findings`. The shape needed
   is stamp-on-first-write then append below the stamp: write the stamp when the
   file does not exist, refuse when it exists unstamped, append when it exists
   stamped. Note that a stamp written once and never rewritten will carry the
   `generated_at` of the first entry, which is defensible for an append-only log
   but is a claim worth making deliberately rather than by accident.
2. *The live file.* `DEVLOG.md` in this worktree is currently unstamped: its
   first line is `## 2026-08-01 — i_471ea6abee34 — Record the run baseline...`.
   A strict refusal implemented as `write_findings` has it would refuse this
   repo's own DEVLOG on the very next item, halting the run that is implementing
   the fix. Whatever D7 does, it must handle the already-unstamped-and-ours case:
   either migrate the file as part of the item, or make the refusal fire only
   for files the harness did not just write. Migrating is the honest option;
   silently prepending a stamp to a file the rule says is human-authored is
   exactly the behaviour the rule exists to prevent, so if the file is migrated
   the migration should be a deliberate, recorded edit and not something
   `append_devlog` does on its own.

Related but out of scope here: `DEVLOG.md` also sits in
`audit.OPERATOR_FILES` (audit.py:49), the tuple the every-N doc audit reads.
Nothing in that path writes, so stamping does not disturb it.

---

## D11: `read_file` returns the `.env` the sandbox masks for shell commands

**Clause restored.** SPEC.md:945: "Secrets are structurally unreachable.
`[NanoClaw]` shadow-mounts `.env` to `/dev/null` inside the container ... That
is the right instinct: not 'the agent won't read it' but 'the agent cannot'."
The masking already exists for one door. This is the other door.

**The hole.** `plimsoll/loop.py:340` `_dispatch_tool(root, allowed, call)`:

- membership check against `allowed` (loop.py:341-342),
- `path = _resolve(root, str(call.arguments["path"]))` (loop.py:344),
- `if call.name == "read_file"` (loop.py:345) then `return
  path.read_text(encoding="utf-8")` at loop.py:347, inside a `try` that turns
  `OSError` into an `error: ...` string.

`_resolve` (loop.py:332) is the only guard and it checks exactly one thing, that
the resolved path does not escape the worktree root (`PathEscapesRoot`).
`<root>/.env` is inside the root, so it resolves cleanly and is read in the
harness process. Nothing in `plimsoll/safety.py` is consulted on this path.

The tool is declared as `READ_FILE_TOOL` at `plimsoll/loop.py:302` and is handed
to PREPARE and EXECUTE by `STEP_TOOLS` at loop.py:325-330 (COMMIT gets no tools).

**The masking that already exists.** `plimsoll/safety.py:104`
`sandboxed_argv(command, root)` builds an `unshare --user --map-root-user
--mount` wrapper whose setup line bind-mounts `/dev/null` over
`<root>/.env` when present, with a fail-closed `&&` chain so the command does
not run if the mask cannot be applied. It is called from `plimsoll/loop.py:834`.

**The trap.** `safety.sandbox_available()` (safety.py:86) probes the kernel once
per process, and when it is false the shell path degrades to a plain unsandboxed
shell, see `tests/test_safety.py:121`
`test_degrades_to_plain_shell_without_userns`. So the shell masking is
best-effort by design. The `read_file` refusal must therefore be unconditional
and in-process, never gated on `sandbox_available()`, or the fix inherits the
degradation and the hole reopens on any kernel without user namespaces.

Second point on shape: `test_env_file_unreadable_inside_sandbox`
(tests/test_safety.py:92) asserts the sandboxed `cat .env` **succeeds** with
exit 0 and simply does not contain the sentinel, with a comment saying a
refusal-by-error would be a weaker, bypassable property. The tool path cannot
copy that trick without a mount, so it must refuse. Worth stating in the fix
that the two doors close differently and why.

**Existing tests to model on and to extend.**

- `tests/test_safety.py:92` `test_env_file_unreadable_inside_sandbox` and its
  paired negative control at :100 `test_negative_control_plain_shell_leaks`,
  which proves the leak test can fail by monkeypatching `sandbox_available` to
  False. That pair is the template for D11's own control. The module-level
  `needs_sandbox` skipif is at test_safety.py:85; a `read_file` test needs no
  such marker, which is a point in favour of the in-process refusal.
- Tool-dispatch tests live in `tests/test_bounds.py`: `test_path_escape_is_a_hard_raise_not_a_requery`
  (247) is the closest existing behaviour, plus 172, 196, 210, 233 for the
  cap/requery paths that drive `read_file` calls.
- `tests/test_turn.py` (16, 37, 46, 61, 77, 112) and `tests/test_faux_backend.py`
  (11, 27, 34) use `read_file` as the stock tool in fixtures. A refusal that
  raises rather than returning a string could disturb these; they read ordinary
  files (`pyproject.toml`, `a.txt`, `README.md`), so they double as the
  ready-made negative control the goal asks for: `read_file` still reads
  ordinary files.

**Decision the fixing item owes.** Refuse-and-raise (like `PathEscapesRoot`) or
refuse-and-return-an-error-string (like the `OSError` branch at loop.py:346-348).
The escape guard raises because a path escape is a bug in the request; a `.env`
read is an agent doing something plausible that it must not be allowed to do, so
feeding a refusal back into the session is arguably the better teacher. The
choice is visible to `tests/test_bounds.py:247`'s precedent either way.

---

## Cross-cutting

- Fix sites are three different modules: `plimsoll/progress.py` (D10),
  `plimsoll/audit.py` (D7) and `plimsoll/loop.py` (D11). No two of these fixes
  touch the same file, so they can be built in any order.
- `plimsoll/loop.py` is 1,594 lines and is the subject of D15 ("§11 forbids a
  god-file", status `worse`). D11 adds to it. That is the right call for a
  three-line security fix and the wrong precedent to generalise from; noted so
  the D15 item is not surprised.
- None of the three fixes has an existing test that must be weakened. D10 has no
  test at all today; D7 and D11 have tests that pin the *current* behaviour
  (`test_append_writes_a_dated_entry`, the `read_file` fixtures) but none that
  assert the absence of the fix, so extending them is addition, not
  substitution. The one to re-read carefully before editing is
  `tests/test_loop.py:380`, whose two-file commit expectation is coupled to how
  `DEVLOG.md` is written.
