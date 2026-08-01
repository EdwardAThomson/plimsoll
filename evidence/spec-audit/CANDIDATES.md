# Candidate clauses

Every top-level (`#` / `##`) section of the subject's `SPEC.md` and `SCHEMA.md`
at pinned commit `fef5457`, section title quoted verbatim, with the testable
claims that section makes and the implementation file(s) that would carry each.

A claim is *testable* when the implementation could contradict it: it names a
value, a rule, an ordering, a set of legal states, an emitted artefact, or a
behaviour with an observable consequence. Purely descriptive prose (motivation,
prior-art narrative, cost history, open questions) gets `no testable claim`.

Claim ids `C<n>` are stable and are what `COVERAGE.md`, `FINDINGS.md` and
`RULED_OUT.md` cite. Listing a claim here is not a finding: it is a candidate to
be examined, and each is disposed of exactly once as divergent or compliant.

Two entries below (`transport (existing, untouched)`, `agent layer (new, in the
harness)`) are Python comments inside the fenced block opened at `SPEC.md:1092`,
not real headings. They are listed for the same reason `COVERAGE.md` lists them:
the section inventory is taken by a fence-blind regex, and a silent omission
could not be told apart from an unexamined section.

---

## SPEC.md § Harness spec — draft 0.1

Preamble: the two source inputs, the cost figure, and build status.

- **no testable claim** — provenance narrative about `notes/fractal-assessment.md`
  and `~/Projects/agent-reviews`, neither of which is in the subject tree.

## SPEC.md § 1. What it is

- **C1** — "It does not stop for want of instruction": a missing spec, an
  ambiguous prompt, or a blocked item does not end the run while anything else
  is actionable. → `build_harness/lifecycle.py`, `build_harness/loop.py`,
  `build_harness/queue.py`
- **C2** — Exactly two things end a run: the goal verifies, or the operator
  stops it. Money is not one of them. → `build_harness/lifecycle.py`,
  `build_harness/db.py`
- **C3** — A spend ceiling alerts and keeps working; per-*item* cost caps still
  abort the item. → `build_harness/bounds.py`, `build_harness/loop.py`
- **C4** — The loop tells closed from open work itself. →
  `build_harness/interpret.py`
- **C5** — SURVEY is mechanical, not a model call: it lists `SPEC*`, `PLAN*`,
  `README*`, `ROADMAP*`, `ARCHITECTURE*`, `docs/`, `*.todo`, `CHECKLIST*` and
  ADRs. → `build_harness/survey.py`
- **C6** — Provenance is stamped, not guessed; every harness-generated file
  carries a frontmatter marker and unstamped means human-authored. →
  `build_harness/survey.py`, `build_harness/interpret.py`,
  `build_harness/plan.py`
- **C7** — Human-authored (unstamped) files are read-only: never edited, never
  overwritten. Harness-generated ones may be regenerated, but the change is
  diffed and recorded. → `build_harness/interpret.py`, `build_harness/survey.py`
- **C8** — INTERPRET makes one of exactly three decisions: `create`, `adopt`,
  `extend`, keyed to nothing usable / sufficient / partial. →
  `build_harness/interpret.py`, `build_harness/db.py`
- **C9** — An irreconcilable prompt/document conflict stops the run before any
  code is written. → `build_harness/interpret.py`
- **C10** — Five independent autonomy flags exist: `auto-continue`,
  `auto-decide`, `auto-exec`, `auto-grow`, `auto-push`. →
  `build_harness/presets.py`
- **C11** — Four presets ship with exactly the stated flag sets: `full` =
  everything except `auto-push`; `supervised` = `auto-exec` only;
  `review-gated` = full minus `auto-continue`; `dry` = nothing. →
  `build_harness/presets.py`
- **C12** — `full` is the default preset. → `build_harness/presets.py`,
  `build_harness/db.py`, `build_harness/cli.py`
- **C13** — `auto-push` is off in every shipped preset. →
  `build_harness/presets.py`
- **C14** — On an open run the goal is frozen at INTERPRET and immutable for the
  life of the run, while the frontier grows. → `build_harness/interpret.py`,
  `build_harness/plan.py`, `build_harness/db.py`
- **C15** — Every frontier item carries one line saying how it bears on the
  goal; items that cannot state it do not enter the frontier. →
  `build_harness/plan.py`, `build_harness/db.py`
- **C16** — Ruled-out approaches go to `FINDINGS.md` with their obstruction and
  are re-read before the frontier grows. → `build_harness/findings.py`,
  `build_harness/plan.py`
- **C17** — INTERPRET classifies each item as `build` or `inquiry`; an inquiry
  item verifies that the investigation happened, not that the conclusion is
  true. → `build_harness/plan.py`, `build_harness/db.py`
- **C18** — `SPEC.md` and the checklist are both committed before the first item
  is built. → `build_harness/cli.py`, `build_harness/lifecycle.py`,
  `build_harness/plan.py`
- **C19** — On a closed run, once frozen the loop cannot add, remove, reorder or
  reword items, and cannot amend the spec. → `build_harness/plan.py`,
  `build_harness/db.py`, `build_harness/queue.py`
- **C20** — New ideas that are not traceable to the spec go to `LATER.md` and
  the run continues. → `build_harness/loop.py`, `build_harness/audit.py`
- **C21** — Every goal statement carries an acceptance criterion that is a
  command able to exit non-zero; a goal with no such command goes to
  `ASSUMPTIONS.md` as an acknowledged gap instead of becoming a checklist item.
  → `build_harness/interpret.py`
- **C22** — Every `verify` ships a deliberately broken input proving it fails,
  and the receipt records that it did. → `build_harness/receipts.py`,
  `build_harness/loop.py`
- **C23** — Ambiguity is decided, not asked: each interpretive choice is written
  to `ASSUMPTIONS.md` with the rejected alternative. →
  `build_harness/interpret.py`
- **C24** — Each checklist item declares five things: `id`, statement, `verify`,
  `deps`, `owner`. → `build_harness/plan.py`
- **C25** — The harness refuses to start an item whose deps are not ticked. →
  `build_harness/queue.py`
- **C26** — `HUMAN` items are skipped and reported, never attempted. →
  `build_harness/queue.py`, `build_harness/loop.py`,
  `build_harness/progress.py`
- **C27** — Single node, no fan-out. → `build_harness/loop.py`,
  `build_harness/lifecycle.py`

## SPEC.md § 2. Design principles, each traceable to a failure

- **C28** — P4: environment facts expire and capabilities are re-probed rather
  than cached. → `build_harness/environment.py`, `build_harness/toolchain.py`
- **C29** — P6: a check that reports nothing must fail loudly. →
  `build_harness/audit.py`, `build_harness/watcher.py`,
  `build_harness/events.py`
- **C30** — P1's mechanism is §3's verification receipt, not prompt wording. →
  `build_harness/receipts.py`
- **C31** — P7: progress is a first-class output, not a log to grep. →
  `build_harness/progress.py`, `build_harness/cli.py`

The remaining rows (P2, P3, P5) restate failures whose mechanisms are specified
in §3, §4 and §8 and are enumerated there.

## SPEC.md § 3. The loop

- **C32** — The per-item step sequence is `PREPARE → EXECUTE → REVIEW → COMMIT`,
  with `SURVEY → INTERPRET → PLAN → freeze` once per run and DOC AUDIT every N
  items. → `build_harness/loop.py`, `build_harness/lifecycle.py`
- **C33** — SURVEY, INTERPRET and PLAN run once per run, not per item. →
  `build_harness/lifecycle.py`, `build_harness/cli.py`
- **C34** — INTERPRET writes `SPEC.md` and `ASSUMPTIONS.md`; PLAN writes the
  checklist; the harness freezes both and commits them as the first commit of
  the run. → `build_harness/interpret.py`, `build_harness/plan.py`,
  `build_harness/cli.py`
- **C35** — INTERPRET and PLAN get the strong model regardless of tiering. →
  `build_harness/cli.py`, `build_harness/interpret.py`, `build_harness/plan.py`
- **C36** — The item state set is exactly `pending`, `ready`, `running`,
  `verifying`, `done`, `failed`, `blocked`, `abandoned`, with the transitions
  drawn in the diagram. → `build_harness/queue.py`, `build_harness/db.py`
- **C37** — `blocked` splits into `sticky` (never self-clears) and `dependency`
  (auto-clears when deps land). → `build_harness/queue.py`,
  `build_harness/db.py`
- **C38** — `consecutive_failures` persists across recovery and is cleared by
  success, not by promotion. → `build_harness/queue.py`
- **C39** — An item at the failure limit is not promoted out of `blocked` even
  when its dependencies are satisfied, and the limit resolves identically
  wherever it is read. → `build_harness/queue.py`
- **C40** — `verifying` is a distinct state from `running`. →
  `build_harness/queue.py`, `build_harness/db.py`
- **C41** — `BLOCKED.md` is a rendering of everything in `blocked`, not the
  source of truth. → `build_harness/queue.py`, `build_harness/audit.py`
- **C42** — Retry history is append-only: each attempt records its own failure
  and nothing is overwritten. → `build_harness/queue.py`, `build_harness/db.py`
- **C43** — An item in `running` holds a claim with a heartbeat timestamp. →
  `build_harness/queue.py`, `build_harness/db.py`
- **C44** — A claim whose heartbeat has expired is reclaimed on the next start,
  the item returns to `ready`, and the dead attempt is recorded as a `failed`
  run rather than discarded. → `build_harness/queue.py`,
  `build_harness/lifecycle.py`
- **C45** — The worktree is reset to the last item commit before a reclaimed
  item is retried. → `build_harness/loop.py`, `build_harness/lifecycle.py`
- **C46** — Stall detection reports and never ends the run: nothing established
  plus nothing ruled out plus no frontier narrowing is `stalled`; the same
  obstruction from a third angle is `circling`. → `build_harness/stall.py`
- **C47** — A stalled window is written to `progress` and to the event stream.
  → `build_harness/stall.py`, `build_harness/progress.py`,
  `build_harness/events.py`
- **C48** — COMMIT will not complete unless the item id appears in `DEVLOG.md`,
  enforced by grep rather than a model call. → `build_harness/audit.py`,
  `build_harness/loop.py`
- **C49** — DOC AUDIT runs every N items (default 5) and at run end, asking the
  four listed questions. → `build_harness/audit.py`
- **C50** — The audit is bounded to the artifacts plus the commit range since
  the last audit, not the whole history. → `build_harness/audit.py`
- **C51** — The audit reports and does not rewrite: it cannot touch frozen
  documents or retro-edit `DEVLOG.md`, and missing documentation is raised in
  `BLOCKED.md`. → `build_harness/audit.py`
- **C52** — An audit that finds nothing is reported as *ran, found nothing*. →
  `build_harness/audit.py`, `build_harness/events.py`
- **C53** — There is no SYNC step. → `build_harness/loop.py`
- **C54** — Bound: 25 tool calls per step. → `build_harness/bounds.py`,
  `build_harness/loop.py`
- **C55** — Bound: 3 requeries per step, then autosubmit. →
  `build_harness/bounds.py`, `build_harness/loop.py`
- **C56** — Bound: 2 attempts per item, then `BLOCKED.md`. →
  `build_harness/queue.py`, `build_harness/bounds.py`
- **C57** — Bound: `ceil(1.5 × items)` iterations per run. →
  `build_harness/bounds.py`
- **C58** — `max_step_cost` trips at 4× the running median step and
  `max_item_cost` at 3× the running median item; neither arms until 5 samples
  exist, with a conservative absolute before that. → `build_harness/bounds.py`
- **C59** — A cap set below the observed median is a configuration error the
  harness reports at startup. → `build_harness/bounds.py`,
  `build_harness/cli.py`
- **C60** — Format errors, blocked actions and syntax errors trigger a requery,
  max 3, then autosubmit, distinguished from task failure. →
  `build_harness/loop.py`, `build_harness/bounds.py`
- **C61** — Zero extractable actions from a non-empty response is an error,
  never a completed step: log the raw response, requery once naming the expected
  form, then block with the mismatch recorded. → `build_harness/loop.py`
- **C62** — A receipt records the exact command, exit code, duration, a hash of
  the output, the worktree SHA it ran against, the assertion count where
  reported, and the negative-control result. → `build_harness/receipts.py`,
  `build_harness/db.py`
- **C63** — The model cannot tick a box: checklist state is harness-owned. →
  `build_harness/queue.py`, `build_harness/loop.py`, `build_harness/plan.py`
- **C64** — Stale receipts do not tick: any change to the tree after
  verification invalidates the receipt. → `build_harness/receipts.py`
- **C65** — Exit 2 means preconditions unmet: neither a tick nor a failure, and
  it routes to `BLOCKED.md` with what is owed. → `build_harness/loop.py`,
  `build_harness/queue.py`, `build_harness/toolchain.py`
- **C66** — A drop in assertion count against the previous receipt for the same
  command is an anomaly and halts the item. → `build_harness/receipts.py`,
  `build_harness/queue.py`
- **C67** — A weaker signal than a failed `verify` is recorded as an advisory
  event and does not stop the world. → `build_harness/queue.py`,
  `build_harness/scope.py`, `build_harness/events.py`

## SPEC.md § 4. Context strategy — the biggest single change

- **C68** — Each step gets a fresh session with an explicit context payload;
  nothing leaks forward by accident. → `build_harness/loop.py`,
  `build_harness/turn.py`
- **C69** — Two condensers ship, not eight: keep-recent-N and summarise-older. →
  `build_harness/loop.py`, `build_harness/bounds.py`
- **C70** — The pinned, condensing-exempt set is exactly: the frozen goal
  statement (re-injected every iteration on an open run), the current item with
  its `verify` and state, open `blocked` items, and the dead-end ledger's index.
  → `build_harness/loop.py`
- **C71** — The transport response ladder: rate limit / transient 5xx backs off
  and retries and is not an item attempt; context overflow condenses preserving
  the pinned set and retries once; auth failure rotates the credential and
  otherwise blocks with the reason; repeated hard failure on one model falls
  back to another and records it. → `build_harness/loop.py`,
  `build_harness/turn.py`, `build_harness/bounds.py`
- **C72** — A retry resumes and never restarts: anything already committed,
  written or verified stays, and only the failed call is repeated. →
  `build_harness/loop.py`, `build_harness/queue.py`
- **C73** — Transport retries are counted separately from item attempts and
  surfaced separately in `progress`. → `build_harness/queue.py`,
  `build_harness/db.py`, `build_harness/progress.py`

## SPEC.md § 5. Cost control

- **C74** — Caps abort cheaply: tripping a budget ends the iteration rather than
  winding down through the remaining steps. → `build_harness/bounds.py`,
  `build_harness/loop.py`
- **C75** — Caps default relative to observed cost, not absolute. →
  `build_harness/bounds.py`
- **C76** — Tiered models per step: PREPARE and COMMIT do not need the expensive
  model. → `build_harness/loop.py`, `build_harness/cli.py`
- **C77** — Cost per shipped item is the headline metric, not cost per
  iteration. → `build_harness/progress.py`
- **C78** — An item cap aborts that item immediately, records it, and the loop
  continues; the run ceiling alerts loudly in `progress` and the event stream
  and the run continues. → `build_harness/bounds.py`, `build_harness/loop.py`,
  `build_harness/progress.py`
- **C79** — Ceiling defaults: $50 for an open run, 3× the running median item
  cost for a closed one. → `build_harness/bounds.py`, `build_harness/cli.py`
- **C80** — The ceiling unit follows the backend: USD for a metered API, and
  wall-clock hours plus iterations rather than dollars for a CLI subscription
  backend. → `build_harness/bounds.py`, `build_harness/db.py`,
  `build_harness/cli.py`
- **C81** — The alert repeats at each multiple of the ceiling rather than firing
  once. → `build_harness/bounds.py`, `build_harness/loop.py`
- **C82** — On a subscription run stall detection becomes the primary signal. →
  `build_harness/stall.py`, `build_harness/progress.py`

## SPEC.md § 6. Memory

- **C83** — Two memory classes stored separately: durable and volatile. →
  `build_harness/environment.py`
- **C84** — Volatile entries carry a probe command and are re-run at the first
  step of every run, never trusted from cache. → `build_harness/environment.py`,
  `build_harness/lifecycle.py`
- **C85** — Memory is scoped global / project / run, most specific wins. →
  `build_harness/environment.py`
- **C86** — An index is loaded every iteration and is chronology-free, with
  dated narrative in a separate log. → `build_harness/loop.py`,
  `build_harness/audit.py`
- **C87** — No LLM-inferred memory scoring. → `build_harness/environment.py`

## SPEC.md § 7. Observability — build it first, not last

- **C88** — Emitted by default: items done / total, current item, next item; the
  per-iteration cost series and cost per shipped item; last commit, last
  verification and its result; and a machine-readable JSONL event stream. →
  `build_harness/progress.py`, `build_harness/events.py`
- **C89** — An open run reports the frozen goal restated verbatim, what is
  established with its verification, what is ruled out with its obstruction, the
  current frontier with why each item bears on the goal, windows since anything
  was established, cost and cost since the last established result. →
  `build_harness/progress.py`
- **C90** — Distance to the goal is reported as unknown, never estimated. →
  `build_harness/progress.py`
- **C91** — Every monitor fails loudly: a monitor that cannot reach the state it
  watches says so in the channel it would use for an alert. →
  `build_harness/watcher.py`, `build_harness/progress.py`
- **C92** — `progress` ships as a command. → `build_harness/cli.py`,
  `build_harness/progress.py`
- **C93** — The watcher alerts on `FAIL`, `STALL`, `BLOCKED(sticky)`, `ENDED`
  and `SILENT`. → `build_harness/watcher.py`
- **C94** — The watcher emits its own heartbeat, and absence of that heartbeat
  is itself an alerting condition. → `build_harness/watcher.py`
- **C95** — Status matching is on prefix or parsed field, never on the whole
  string. → `build_harness/watcher.py`, `build_harness/events.py`
- **C96** — Alert delivery is a pluggable command, `--notify-cmd` taking the
  alert on stdin. → `build_harness/watcher.py`
- **C97** — `start` returns immediately and the run continues without it,
  detaching via `setsid` with redirected stdio or hosting in tmux. →
  `build_harness/detached.py`, `build_harness/cli.py`
- **C98** — A run lock exists: `.harness/run.pid` plus a lock on the worktree,
  and `start` against a worktree with a live run refuses. →
  `build_harness/detached.py`
- **C99** — The loop emits a heartbeat event and a stale heartbeat distinguishes
  working from dead. → `build_harness/lifecycle.py`, `build_harness/detached.py`,
  `build_harness/progress.py`
- **C100** — Any supervisor uses absolute paths. → `build_harness/detached.py`,
  `build_harness/inhibit.py`
- **C101** — Host suspend is inhibited for the duration, and a suspend-capable
  host is a configuration the harness warns about at startup. →
  `build_harness/inhibit.py`
- **C102** — Four lifecycle verbs with the stated effects: `stop` finishes the
  current item, commits it and exits; `pause` abandons the in-flight step,
  releases the claim and exits now; `resume` reclaims from queue state with no
  arguments; `kill` is immediate and recovers via claim expiry. →
  `build_harness/lifecycle.py`, `build_harness/cli.py`
- **C103** — Five operator files, disjoint by purpose, each written by the stated
  party: `ASSUMPTIONS.md`, `BLOCKED.md`, `LATER.md`, `DEVLOG.md`, `FINDINGS.md`.
  → `build_harness/interpret.py`, `build_harness/findings.py`,
  `build_harness/audit.py`, `build_harness/queue.py`
- **C104** — `BLOCKED.md` is written by the harness on exit 2 or attempt
  exhaustion. → `build_harness/queue.py`, `build_harness/audit.py`
- **C105** — Each `FINDINGS.md` entry carries the claim, the evidence, and how
  the evidence was obtained; a claim without a recorded route to its evidence is
  not written. → `build_harness/findings.py`, `build_harness/db.py`
- **C106** — Each `ASSUMPTIONS.md` entry records the ambiguity, the choice, the
  rejected alternative, and how expensive reversal would be. →
  `build_harness/interpret.py`, `build_harness/db.py`
- **C107** — `BLOCKED.md` distinguishes blocked-by-machine from blocked-by-design
  and records what the owed verification would prove plus the exact command that
  discharges it. → `build_harness/queue.py`, `build_harness/toolchain.py`
- **C108** — `DEVLOG.md` carries the dated narrative and nothing else. →
  `build_harness/audit.py`

## SPEC.md § 8. Write access and blast radius

- **C109** — The agent gets a worktree, never the main checkout. →
  `build_harness/safety.py`
- **C110** — The loop never pushes: the harness ships with no remote-write path
  at all. → `build_harness/safety.py`, `build_harness/loop.py`,
  `build_harness/cli.py`
- **C111** — Secrets are structurally unreachable rather than merely unread. →
  `build_harness/safety.py`
- **C112** — Preflight probes the toolchain each `verify` needs, and a missing
  one is exit 2 and blocked, not a pass. → `build_harness/toolchain.py`,
  `build_harness/loop.py`, `build_harness/queue.py`
- **C113** — Sandbox by default. → `build_harness/safety.py`,
  `build_harness/loop.py`

## SPEC.md § 9. Commits, identity and signing

- **C114** — The loop commits once per checklist item. →
  `build_harness/loop.py`
- **C115** — The tick and the commit are one atomic claim. →
  `build_harness/loop.py`, `build_harness/queue.py`
- **C116** — Agent commits carry a distinct identity (`build-harness
  <noreply>`), not the operator's. → `build_harness/loop.py`,
  `build_harness/safety.py`
- **C117** — Agent commits are not signed. → `build_harness/loop.py`,
  `build_harness/safety.py`
- **C118** — No `SSH_AUTH_SOCK` in the agent's environment. →
  `build_harness/safety.py`
- **C119** — `commit.gpgsign false` in the agent worktree, with the operator's
  global signing setting untouched. → `build_harness/safety.py`,
  `build_harness/loop.py`

## SPEC.md § 10. Testing the harness itself

- **C120** — A deterministic faux provider exists for tool-use tests. →
  `build_harness/faux_backend.py`
- **C121** — Golden-trace tests: a recorded run replays and must produce the same
  tool calls. → `build_harness/faux_backend.py`,
  `build_harness/e2e_closed.py`, `build_harness/e2e_open.py`
- **C122** — Every verification gets a deliberately broken input proving it
  fails. → `build_harness/receipts.py`, `build_harness/e2e_closed.py`,
  `build_harness/e2e_open.py`

## SPEC.md § 11. Deliberately not building

- **C123** — Not built: multi-agent orchestration, fan-out, agent trees. →
  `build_harness/loop.py`, `build_harness/executor.py`
- **C124** — Not built: MCP support. → `build_harness/loop.py`,
  `build_harness/turn.py`
- **C125** — Not built: a provider abstraction layer. →
  `build_harness/turn.py`, `build_harness/live_backend.py`
- **C126** — Not built: vector memory, RAG over the repo, semantic search. →
  `build_harness/environment.py`, `build_harness/loop.py`
- **C127** — Not built: a UI. → `build_harness/cli.py`,
  `build_harness/progress.py`
- **C128** — The loop is budgeted a hard line limit and is split when it is hit.
  → `build_harness/loop.py`

## SPEC.md § 12. Transport: `llm-backends`, and the agent layer above it

- **C129** — `llm-backends` is the transport layer and the harness does not
  touch provider handling. → `build_harness/live_backend.py`,
  `build_harness/turn.py`, `build_harness/delegate_backend.py`
- **C130** — Tool calling, multi-turn messages and per-call usage/cost are
  supplied by the harness because the transport lacks them. →
  `build_harness/turn.py`, `build_harness/live_backend.py`
- **C131** — The new code lives in the harness, not in `llm-backends`. →
  `build_harness/turn.py`, `build_harness/live_backend.py`,
  `build_harness/delegate_backend.py`
- **C132** — `role_description` defaulting to a fiction-writing persona must not
  silently prefix a coding prompt. → `build_harness/live_backend.py`,
  `build_harness/delegate_backend.py`

## SPEC.md § transport (existing, untouched)

Two lines of a Python code fence naming the transport imports
(`resolve_model`, `send_prompt_meta`).

- **C133** — The transport is used unchanged, via `llm_backends`, with no
  provider handling added on top. → `build_harness/live_backend.py`,
  `build_harness/delegate_backend.py`

## SPEC.md § agent layer (new, in the harness)

Three lines of the same fence declaring the seam's classes.

- **C134** — The agent layer defines `Turn` (messages, tools, model → Response),
  `Response` (text, tool_calls, finish_reason, usage) and `Usage`
  (prompt_tokens, completion_tokens, cost_usd, model), and `Turn` is the only
  thing that knows about tool schemas and message history. →
  `build_harness/turn.py`

## SPEC.md § 13. Open questions

Six of seven entries are unresolved questions or resolutions restated from other
sections (§12, §1, §15). The one carrying an implementation obligation:

- **C135** — Q1 resolved: the harness is Python. → `build_harness/cli.py`
- **C136** — Q4: resume granularity stays per-item. →
  `build_harness/lifecycle.py`, `build_harness/queue.py`

## SPEC.md § 14. First milestone

- **C137** — Phase 1a implements `PREPARE → EXECUTE → COMMIT` only, with no PLAN
  and no REVIEW step in the per-item loop. → `build_harness/loop.py`
- **C138** — The predictions file carries `instance_id`, `model_name_or_path`
  and `model_patch`, and `MODEL` comes from the environment. →
  `build_harness/smoke_live.py`, `build_harness/smoke_delegate.py`

The remaining content (read `mini-SWE-agent` first, score only with `score.sh`,
compare against a named baseline, the `jcsv` data point) governs an eval rig
outside `build_harness/` and carries **no testable claim** against this tree.

## SPEC.md § 15. Checked against source, not reviews

Prior-art narrative, and the source of two mechanisms already enumerated as C37
(sticky blocks) and C38/C39 (the failure counter). Its one forward-looking
claim:

- **C139** — What is new here is receipts bound to a tree SHA with a required
  negative control, plus stall detection on open-ended work. →
  `build_harness/receipts.py`, `build_harness/stall.py`

## SPEC.md § 16. Two executors: who owns the tool loop

- **C140** — Two executors exist: `LoopExecutor` (harness owns the tool loop,
  metered API) and `DelegateExecutor` (`claude -p` owns it, subscription). →
  `build_harness/executor.py`
- **C141** — `Turn`, `Backend`, `FauxBackend` and `LiveBackend` are unchanged and
  remain the `LoopExecutor` path. → `build_harness/turn.py`,
  `build_harness/faux_backend.py`, `build_harness/live_backend.py`
- **C142** — Under delegation, per-*item* session freshness survives even though
  per-step freshness is conceded (`claude -p` without `--resume`). →
  `build_harness/executor.py`
- **C143** — Under delegation, item-level bounds survive even though the 25
  tool-call and 3-requery per-step bounds are conceded. →
  `build_harness/executor.py`, `build_harness/bounds.py`
- **C144** — The harness runs every `verify` itself, outside the delegate,
  binding the result to a tree SHA with a negative control. →
  `build_harness/loop.py`, `build_harness/receipts.py`
- **C145** — `DelegateBackend` asks `claude -p` for a tool call's arguments as a
  lone JSON object and synthesizes the `ToolCall`, and both call sites validate
  every field and refuse malformed arguments. →
  `build_harness/delegate_backend.py`, `build_harness/interpret.py`,
  `build_harness/plan.py`
- **C146** — `DelegateExecutor` parses `claude -p --output-format json` usage and
  `total_cost_usd` itself rather than routing through `claude_cli_interface`. →
  `build_harness/executor.py`, `build_harness/delegate_backend.py`
- **C147** — After each item the harness diffs the tree against the item's
  declared scope and emits `scope.exceeded` for anything outside it, advisory
  and not blocking. → `build_harness/scope.py`, `build_harness/loop.py`

## SCHEMA.md § Schemas

Preamble naming the three contracts and dating them.

- **no testable claim** — the three contracts themselves are enumerated under
  the sections below.

## SCHEMA.md § 1. Data model

- **C148** — State lives in SQLite at `.harness/state.db` in the run's worktree.
  → `build_harness/db.py`
- **C149** — `item.state` is written only by the harness; no model output sets it
  and no worktree file is authoritative for it. → `build_harness/db.py`,
  `build_harness/queue.py`
- **C150** — The `run` table has the stated columns, types and CHECK
  constraints, including `mode IN ('closed','open')`, `disposition IN
  ('create','adopt','extend')`, `preset` defaulting to `'full'`, `executor IN
  ('loop','delegate')` defaulting to `'loop'`, and `ceiling_unit IN
  ('usd','hours','iterations')`. → `build_harness/db.py`
- **C151** — `run.id` is `r_<12 hex>`. → `build_harness/db.py`,
  `build_harness/cli.py`
- **C152** — `run.prompt` is stored verbatim and never edited. →
  `build_harness/cli.py`, `build_harness/db.py`
- **C153** — `end_reason` has exactly two legal values, `goal_verified` and
  `operator_stopped`, enforced by a CHECK constraint. → `build_harness/db.py`,
  `build_harness/lifecycle.py`
- **C154** — The `item` table has the stated columns and CHECK constraints,
  including `kind IN ('build','inquiry')`, `owner IN ('agent','HUMAN')`, the
  eight-value `state` set, `block_kind IN ('sticky','dependency')`,
  `consecutive_failures` defaulting to 0, `frozen` defaulting to 0, and
  `UNIQUE (run_id, ordinal)`. → `build_harness/db.py`
- **C155** — `item.id` is `i_<12 hex>`. → `build_harness/plan.py`,
  `build_harness/db.py`
- **C156** — `item_dep` and `item_scope` exist as side tables with the stated
  primary keys; `item_scope` is never a column on `item`. →
  `build_harness/db.py`
- **C157** — `consecutive_failures` is cleared by success only, never by
  promotion out of `blocked`. → `build_harness/queue.py`
- **C158** — An item at its effective retry limit is not promoted out of
  `blocked` even when its deps are `done`, and the limit resolves identically
  wherever it is read. → `build_harness/queue.py`
- **C159** — `state='running'` implies `claim_id IS NOT NULL AND heartbeat_at IS
  NOT NULL`. → `build_harness/queue.py`, `build_harness/db.py`
- **C160** — On a closed run `frozen=1` after PLAN and thereafter no row may be
  inserted, deleted, or have `statement`/`ordinal`/`verify` changed; on an open
  run the goal is frozen and rows may be added. → `build_harness/db.py`,
  `build_harness/plan.py`
- **C161** — `item_scope` carries the same freeze triggers as the checklist:
  once `item.frozen=1`, insert, update and delete all `RAISE(ABORT)`. →
  `build_harness/db.py`
- **C162** — An item whose staged footprint falls outside its patterns emits
  `scope.exceeded` *after* `commit.made`, so the commit stands regardless. →
  `build_harness/loop.py`, `build_harness/scope.py`
- **C163** — The `verify_cmd` table has the stated columns, with `timeout_s`
  defaulting to 600 and `negative_control` nullable meaning not yet built. →
  `build_harness/db.py`, `build_harness/plan.py`
- **C164** — Exit-code contract: 0 pass, 2 preconditions unmet, anything else
  fail; a 2 routes to `blocked` with what is owed. → `build_harness/loop.py`,
  `build_harness/queue.py`
- **C165** — The `attempt` table is append-only with `UNIQUE (item_id, seq)` and
  `outcome IN ('ok','failed','abandoned','reclaimed')`. →
  `build_harness/db.py`, `build_harness/queue.py`
- **C166** — `transport_retries` is a separate column from `seq`, defaults to 0,
  and a rate limit never consumes one of an item's two attempts. →
  `build_harness/db.py`, `build_harness/queue.py`, `build_harness/loop.py`
- **C167** — `cost_usd` is nullable and stays NULL on CLI/subscription backends,
  where the ceiling reads `wall_ms` and attempt counts instead. →
  `build_harness/db.py`, `build_harness/bounds.py`
- **C168** — The `receipt` table has the stated columns, all of `exit_code`,
  `duration_ms`, `output_sha256`, `tree_sha` and `ran_at` being NOT NULL. →
  `build_harness/db.py`, `build_harness/receipts.py`
- **C169** — An item may enter `done` only when, for every `verify_cmd` it owns,
  a receipt exists with `exit_code = 0`, `tree_sha` equal to the current
  worktree SHA, and, where a negative control is defined,
  `negative_control_exit <> 0`. → `build_harness/receipts.py`,
  `build_harness/queue.py`
- **C170** — If the latest receipt's `assertion_count` is lower than the previous
  receipt for the same `verify_cmd_id`, the item halts. →
  `build_harness/receipts.py`, `build_harness/queue.py`
- **C171** — The `finding` table has `status IN ('established','ruled_out')`,
  `evidence` and `obtained_by` NOT NULL, and `obstruction` required when
  `status='ruled_out'`. → `build_harness/db.py`, `build_harness/findings.py`
- **C172** — `FINDINGS.md` is a rendering of the `finding` table. →
  `build_harness/findings.py`
- **C173** — The dead-end ledger is `status='ruled_out'`, read before the
  frontier grows. → `build_harness/plan.py`, `build_harness/findings.py`
- **C174** — The `assumption` table has the stated columns with `reversal_cost IN
  ('cheap','moderate','expensive')`. → `build_harness/db.py`,
  `build_harness/interpret.py`

## SCHEMA.md § 2. INTERPRET and PLAN output contract

- **C175** — Every file the harness writes begins with YAML frontmatter carrying
  `harness.generated_by`, `run_id`, `generated_at` and `regenerable`. →
  `build_harness/interpret.py`, `build_harness/plan.py`,
  `build_harness/survey.py`
- **C176** — An unparseable or absent stamp is treated as human, never as
  generated. → `build_harness/survey.py`
- **C177** — Generated `SPEC.md` carries the stamp then these sections in order:
  `## Goal`, `## Mode`, `## Acceptance`, `## Scope`, `## Out of scope`,
  `## Environment`. → `build_harness/interpret.py`
- **C178** — On an open run `## Goal` goes verbatim into `run.goal`. →
  `build_harness/interpret.py`, `build_harness/cli.py`
- **C179** — Every `## Acceptance` entry has a runnable command; an entry that
  cannot carry one is written to `assumption` as an acknowledged gap instead. →
  `build_harness/interpret.py`
- **C180** — `## Environment` lists volatile facts, each with the probe that
  re-derives it. → `build_harness/interpret.py`,
  `build_harness/environment.py`
- **C181** — `checklist.yaml` is emitted once by PLAN in the documented shape
  (`mode`, `items` with `id`, `statement`, `kind`, `owner`, `bears_on`, `deps`,
  optional `scope`, and `verify` entries carrying `command`,
  `negative_control`, `assertion_regex`), then frozen. →
  `build_harness/plan.py`
- **C182** — The checklist stamp carries `regenerable: false`. →
  `build_harness/plan.py`
- **C183** — `scope` is optional and advisory; omitted or empty means no
  `scope.exceeded` can fire for that item. → `build_harness/plan.py`,
  `build_harness/scope.py`, `build_harness/loop.py`
- **C184** — The checklist loads into `item` / `verify_cmd` / `item_dep` /
  `item_scope`, is validated, then `frozen=1`, after which SQLite is
  authoritative and the file is a rendering. → `build_harness/plan.py`,
  `build_harness/db.py`
- **C185** — Six validations run before freeze and all are fatal: unique ids with
  resolving `deps`; no dependency cycles; every `agent` item has at least one
  `verify.command`; `bears_on` non-empty on open runs; `ordinal` is a
  topological order consistent with `deps`; `scope` where present is a list of
  non-empty strings with no repeats. → `build_harness/plan.py`
- **C186** — `ASSUMPTIONS.md` and `FINDINGS.md` are renderings regenerated whole,
  never hand-edited by the loop, one `###` block per row with fields in table
  order. → `build_harness/interpret.py`, `build_harness/findings.py`

## SCHEMA.md § 3. Event stream

- **C187** — Events go to `.harness/events.jsonl`, one JSON object per line,
  append-only, never rewritten. → `build_harness/events.py`
- **C188** — The `event` table carries the same records as the file. →
  `build_harness/db.py`, `build_harness/events.py`
- **C189** — Every line carries the common envelope: `ts`, `run_id`, `seq`,
  `type`, `item_id`, `data`. → `build_harness/events.py`
- **C190** — `seq` is monotonic per run and gap-free, and a gap is an alerting
  condition. → `build_harness/events.py`, `build_harness/watcher.py`
- **C191** — The event type set is exactly the table's 24 types, and each is
  emitted at the stated moment. → `build_harness/events.py`,
  `build_harness/db.py`, `build_harness/loop.py`,
  `build_harness/lifecycle.py`, `build_harness/queue.py`
- **C192** — Each event type carries the `data` fields named in the table (for
  example `verify.ran` carrying command, exit_code, assertion_count, tree_sha).
  → `build_harness/events.py`, `build_harness/loop.py`,
  `build_harness/queue.py`
- **C193** — `item.state_changed` is emitted on every transition, no exceptions.
  → `build_harness/queue.py`, `build_harness/events.py`
- **C194** — `verify.ran` is emitted on every execution, pass or fail. →
  `build_harness/loop.py`
- **C195** — `ceiling.alert` fires at each multiple, not once. →
  `build_harness/bounds.py`, `build_harness/loop.py`
- **C196** — `pricing.unknown_model` is emitted when a metering backend meets a
  model absent from its price table, and cost stays NULL. →
  `build_harness/live_backend.py`, `build_harness/loop.py`
- **C197** — `audit.ran` carries `findings` (the `{question, finding}` entries
  themselves), `findings_count`, `window` (the list of item ids audited) and
  `mode` (`model` or `mechanical`), and is emitted including when it found
  nothing. → `build_harness/audit.py`
- **C198** — With no backend to call the audit degrades to the per-window
  `DEVLOG.md` grep and says so via `mode: mechanical`. →
  `build_harness/audit.py`
- **C199** — `loop.heartbeat` is emitted at startup and every control poll,
  including the per-step hook inside a long item. →
  `build_harness/lifecycle.py`, `build_harness/loop.py`
- **C200** — `verify.suspect` is emitted when every attempt failed identically.
  → `build_harness/queue.py`
- **C201** — Every alerting condition has an event; the watcher reads this file
  and the queue and nothing else. → `build_harness/watcher.py`,
  `build_harness/events.py`
- **C202** — Consumers match on fields, never on whole rendered strings. →
  `build_harness/watcher.py`, `build_harness/progress.py`
- **C203** — Every consumer of the stream gets a negative-control test: a
  deliberately malformed or truncated stream it must report on rather than treat
  as quiet. → `build_harness/events.py`, `build_harness/watcher.py`
