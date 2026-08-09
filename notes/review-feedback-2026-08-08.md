# Feedback from the agent-reviews corpus review, 2026-08-08

Plimsoll was reviewed into the agent-reviews corpus (26 agents) at commit
`6357bab8491b185ea6df2a1996f39afc8d0247ef`, using the same Tier 1/2/3 rubric
as the other 25. The full review is `reviews/coding/plimsoll.md` in that repo;
this note gathers the actionable feedback. Ratings landed at: code quality
4/5, maintainability 3/5, maturity alpha, practical utility moderate, vendor
lock-in none. The review carries a disclosure that plimsoll's author maintains
the corpus.

The test suite was run live during the review: 1,617 passed, 2 failed,
3 skipped in 102s. Both failures are environmental, and both are actionable
(items 3 and 4 below).

## Code-level defects

1. **events.jsonl orphan line with reusable seq** (`plimsoll/events.py`,
   around lines 138-141). If an exception fires after the `O_APPEND` write
   but before the DB `COMMIT`, the event row rolls back while the JSONL line
   survives; the next writer reallocates the same seq, so the file can carry a
   duplicate. SCHEMA.md §3 declares seq gaps an alerting condition but says
   nothing about duplicates, so the watcher would read a corrupted-in-a-new-way
   stream as healthy. Suggested: declare duplicates alertable in the contract,
   or move the file write after the commit with a recovery scan for the
   inverse case.

2. **`resume` silently drops parallelism** (`cli.cmd_resume`). Everything
   else about a run's regime is read off the run row by design, but
   `--max-parallel` is not recorded there, so a resumed run defaults back to
   serial unless the flag is re-passed. The code self-documents this wart;
   recording it on the run row would close it.

3. **The "standard library only" claim is broken by the api route.**
   `live_backend.py:187` lazily imports `llm_backends` from the unshipped
   sibling project, and the shipped test
   `tests/test_live_backend.py::test_smoke_script_exits_2_without_key` fails
   with `ModuleNotFoundError` on any machine without it. As cloned, the
   Anthropic API route is unusable. Options: vendor the client, declare an
   optional dependency group, or skip the test when the module is absent, and
   soften the README claim either way.

4. **`test_cli_control.py::test_a_real_loop_pauses_and_resumes` fails when
   plimsoll is not pip-installed**: it spawns a real detached child via
   `python3 -m plimsoll.detached`, whose interpreter cannot import the
   package from a bare checkout. A skipif on importability (or injecting the
   checkout onto the child's `sys.path`) would make the suite green from a
   plain clone.

5. **The frozen-`now` fix is applied inconsistently in `lifecycle.run_loop`.**
   The wall_ms-0 incident led to `tick()`, and the stop path uses
   `now=tick()` (lifecycle.py:896), but the goal-verdict path and the
   periodic audit still pass the frozen `now` (lifecycle.py:981, 1092).

6. **`loop.py` facade leaks privates.** The split into
   loop_errors/payload/step_tools/step/repo/verify/attempt kept loop.py as
   "the address" via `# noqa: F401` re-exports, including private names
   (`_tick`, `_attempt_cost`, `_prior_attempt`) consumed cross-module; and
   `executor.py`/`codex_backend.py` import `loop` upward, inverting the
   layering on paper. Cosmetic, but it blurs an otherwise clean import graph.

7. **Memo writes emit no event** (recorded as an open question in the
   memory.py docstring). Every other durable write has an event; this one is
   invisible to the stream a watcher audits.

## Documentation drift

8. README says 47 modules; the tree has 57. README says 1,121 tests; the
   suite has 1,525 `def test_` functions (1,622 collected). Both drift in the
   honest direction, but the README's own standard is claims that carry their
   command.

9. Design citations point at `~/Projects/agent-reviews`, which resolves only
   on your machine. Even a one-line mapping in the README (repo URL, or a
   note that citations are private) would help an outside reader.

## Packaging and adoption gaps

10. **No CI.** A GitHub Actions job running the pytest suite would give the
    receipts-for-every-claim philosophy its own receipt, and would have
    caught items 3 and 4. No coverage tooling exists either; coverage is
    claimed nowhere, so this is a gap rather than a contradiction, but it is
    the obvious next instrument.

11. **No install path.** Not on PyPI, and the README has no install section
    at all; it jumps straight to `plimsoll run`. Also, pytest and ruff are
    configured in pyproject but not declared as an optional dependency group,
    so a contributor must guess.

## Security notes (within the stated threat model)

The README's "What this does not protect you from" section was verified
claim-for-claim against the code and holds up. Two items worth adding to it
or to LATER.md if they are not already there in spirit:

12. Metered API keys remain visible to model-authored verify commands
    (`agent_env()` strips only `SSH_AUTH_SOCK`), and the sandbox has no
    network isolation, so a steered verify command is a key-exfiltration
    path.

13. `.env` masking covers exactly `<root>/.env`: not `subdir/.env`, not
    `.env.local`, not `.envrc`. `MASKED_FILENAMES` has one entry; widening it
    is cheap.

14. The sandbox degrades silently to a plain shell on kernels without
    unprivileged userns. Documented and tested, but a one-line notice at run
    start ("sandbox unavailable, running unsandboxed") would fit the
    say-so-out-of-band ethos.

15. The codex route has never made a live call (its own docstring says so);
    `scripts/smoke_codex.sh` is the discharge and has not been run.
    *(Checked 2026-08-09: wrong on the facts. Both smokes ran and passed on
    2026-08-05; `10240d1` carries the three fixes it took and LATER.md's
    discharge note records the cost. The review was misled by a stale
    "Not verified against a live call" paragraph in the module docstring,
    which the discharge commit forgot to update. The docstring now carries
    the discharge.)*

## Housekeeping observation

16. The master checkout at `~/Projects/plimsoll` contains a file literally
    named `:memory:`. Something at some point opened SQLite with `":memory:"`
    as a filesystem path. Worth deleting, and worth a quick grep for the code
    path that created it.

17. `.gitattributes` declares a `merge=wiki` custom merge driver that nothing
    in the repo defines. Inert for anyone cloning, but it will silently do
    nothing on your machine too unless your git config defines the driver.

## What the review credited (unchanged, for balance)

The receipt gate (executed negative controls, storage-enforced) is unique in
the 26-agent corpus. Falsifiability-probed acceptance with baseline
discounting closes the self-grading loophole most harnesses leave open. The
probe-based memory (commands that re-derive facts, contradictions flagged and
never auto-repaired) and the watcher's UNREADABLE alert both got innovation
highlights. The test suite practices the project's own discipline: 49 files
drive real git repos, one file uses unittest.mock, 246 tests are named
controls, including one proving the .env leak detector fires. DIVERGENCES.md
and the per-run DEVLOG with real costs were called the most honest
documentation in the corpus.
