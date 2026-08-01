# AXES.md — candidate axes of comparison

Candidate axes on which plimsoll (pinned at `c4616ea6c7fad38e7082ef41bbf47cdf1b7f78c5`)
may or may not differ from the 23 agents reviewed at
`/home/edward/Projects/scratch/comparison-subject-reviews`. This is the work list for
`COMPARISON.md`, not the verdict: each axis below names the reviewed agents whose
reviews must be read against it, and records what the evidence gathered so far
suggests the verdict will be. **An `expect:` value is a hypothesis, not a finding.**
No axis is settled until it carries a quoted passage from the review file paired with
a plimsoll file and line.

Agents are named by their **review-file stem** (`hermes-agent`, `codex-cli`,
`microsoft-agent-framework`, ...), because that is the identifier that resolves to a
file under `reviews/`; prose spellings like "Hermes" or "Codex CLI" do not
(`f_a718d806c063`). All 23 reviewed agents appear at least once below, so no agent
enters `COMPARISON.md`'s coverage table having never been assigned an axis.

Every claim about a reviewed agent is a claim about **what that review recorded at
its pinned commit**, never about current upstream code. Pinned commits and their
recording lines are in `INVENTORY.md`; the plimsoll half of each pairing is in
`PLIMSOLL-MAP.md`.

## Where the candidates come from

Three sources, in descending order of how much they concede:

1. **plimsoll's own `SPEC.md`**, which names 18 of the 23 reviewed agents as inline
   `[agent]` citations and contains a self-conducted novelty audit at §15 that already
   retracts one novelty claim (`f_ce9fb18d08cd`). Axes drawn from here start out
   biased *against* plimsoll, which is the useful direction.
2. **plimsoll's own `LATER.md` and `BLOCKED.md`**, the self-recorded gaps. Each is
   checked against the tree before use, because `LATER.md` is a lagging record and at
   least one entry is already stale at this commit (`f_ad7c435ee960`).
3. **The reviews read cold**, which is the only source for the 5 agents `SPEC.md`
   never names: `autogpt`, `clio`, `gbrain`, `memu`, `microsoft-agent-framework`.

---

## Candidate axes

- axis: Receipt-gated completion bound to a worktree SHA, with an assertion count and a paired negative control — check `goose`, `hermes-agent`, `swe-agent`, `openhands`, `cline`, `crewai`
  - plimsoll: `check_gate` walks every `verify_cmd` and returns six verdicts, four of them refusals a passing exit code cannot override (`receipts.py:174`); the receipt binds to `worktree_sha` (`receipts.py:47`); "a verify that cannot fail is not evidence".
  - expect: **ruled-out in its general form, established in its narrow form.** `goose.md:37` records recipes carrying "success checks", and plimsoll's own `SPEC.md:1206` concedes the general idea is not novel. What must be tested is whether any review records *tree-binding* or a *negative control*, which is the only part plimsoll still claims.

- axis: Stall detection on open-ended work — noticing that productive-looking iterations established nothing, as distinct from noticing a repeated tool call — check `goose`, `hermes-agent`, `openclaw`, `autogpt`, `langgraph`, `crewai`
  - plimsoll: `check_stall` fires `stall.detected` when the last 3 completed attempts produced neither a finding nor a frontier narrowing (`stall.py:55`, window at `stall.py:39`); detection only, never a stop.
  - expect: **established-difference, with a caveat that is itself a gap.** `goose.md:49` records a `RepetitionInspector`, which is the near miss at a different granularity. But `LATER.md:181` records that `progress.py` contains no reference to stalls, so the signal is emitted and never surfaced — the axis may split into a difference and a gap.

- axis: An explicit item state machine with a closed edge set, claim expiry, append-only retry history, and blocked split into sticky vs dependency — check `hermes-agent`, `autogpt`, `langgraph`, `microsoft-agent-framework`, `crewai`, `openhands`
  - plimsoll: `_ALLOWED` is the transition diagram as a frozenset of edges with `InvalidTransition` on anything unlisted (`queue.py:53`, `queue.py:150`); `reclaim_stale` (`queue.py:370`); `record_precondition_unmet` as a third outcome (`queue.py:812`).
  - expect: **ruled-out.** `hermes-agent.md:47` records a durable SQLite work queue with the flow `triage → todo → scheduled → ready → running → blocked → review → done`, `task_runs` retry history, claim-expiry reclaim and a `failure_limit` auto-block — four plimsoll mechanisms in one passage, and `SPEC.md:341` credits the states to `[Hermes]` by name.

- axis: Autonomy as independently configurable flags bundled into named presets, rather than a binary — check `plandex`, `cline`, `goose`, `nullclaw`, `autogpt`
  - plimsoll: `Preset` is five booleans and nothing else, four shipped bundles (`presets.py:51`, `presets.py:65`), with `AutonomyRefused` as the typed refusal (`presets.py:41`).
  - expect: **ruled-out, conceded in plimsoll's own source.** `presets.py:3` credits `[Plandex]` in a code comment, and `plandex.md:39` records "Five autonomy presets (full/semi/plus/basic/none/custom) independently configure auto-continue, auto-build, auto-apply, auto-exec, auto-debug". `cline.md:49` records granular `AutoApprovalSettings` as a second instance.

- axis: A plan that is frozen after validation, where growth is gated on a dead-end ledger rather than free re-planning — check `plandex`, `langgraph`, `autogpt`, `microsoft-agent-framework`, `swe-agent`, `crewai`
  - plimsoll: `validate_checklist` runs five fatal validations in order (`plan.py:247`), `freeze_checklist` sets `frozen=1` one-way (`plan.py:541`), and `grow_frontier` refuses a statement that verbatim-matches a ruled-out claim (`plan.py:736`, `plan.py:724`).
  - expect: **established-difference, but it is the minority position and plimsoll says so.** `SPEC.md` §13 Q6 records "nothing in the review set freezes". `plandex.md:39` records planner-then-coder subtask breakdown with no freeze; `langgraph.md:21` records graphs compiled with `.compile()`, which is a different kind of fixity and must not be conflated with it.

- axis: Provider and model breadth — check `cline`, `nullclaw`, `goose`, `hermes-agent`, `nanobot`, `pi`, `plandex`, `clio`, `autogpt`, `openhands`, `swe-agent`, `aider`
  - plimsoll: one `Backend` seam with a `FauxBackend` for tests (`faux_backend.py:109`) and a `DelegateExecutor` that shells out to `claude -p` with `model: str = "opus"` pinned (`executor.py:136`, `executor.py:165`).
  - expect: **plimsoll-gap, and a deliberate one.** `cline.md:3` records 46 providers, `nullclaw.md:3` records 50+, `goose.md:25` records 25+, `hermes-agent.md:29` records 29 bundled profiles plus a credential-failover pool, `pi.md:3` records 17. plimsoll ships one route it actually uses. The axis is only interesting if the gap is stated as a cost of the subscription constraint at `SPEC.md:1288`, not hidden.

- axis: A tool-extension ecosystem over an open protocol (MCP) — check `goose`, `cline`, `gbrain`, `openclaw`, `nanoclaw`, `gemini-cli`, `codex-cli`, `hermes-agent`, `memu`, `autogen`, `microsoft-agent-framework`, `pydantic-ai`, `openhands`
  - plimsoll: tool grants are a fixed per-step tuple — PREPARE gets `read_file`, EXECUTE gets `read_file` and `write_file`, COMMIT gets none (`loop.py:271`) — with `PathEscapesRoot` refusing a path outside the worktree (`loop.py:103`). There is no extension mechanism.
  - expect: **plimsoll-gap.** `goose.md:71` records "MCP-first extension architecture — 70+ extensions via open protocol"; `gbrain.md:3` records a whole product exposed as an MCP server. Whether the closed tool set is a gap or the point is exactly what the axis has to decide.

- axis: A persistent memory store, and invalidation of what it holds — check `memu`, `gbrain`, `hermes-agent`, `nanobot`, `crewai`, `clio`, `nullclaw`, `openhands`, `langgraph`
  - plimsoll: **absent.** `LATER.md:46` calls it "the largest known gap"; there is no `plimsoll/memory.py` among the 30 modules. `SPEC.md` §6 specifies a durable/volatile split with a probe on every volatile entry; only the unrelated environment probe exists (`environment.py:143`).
  - expect: **plimsoll-gap, the strongest one, and confirmed against the tree rather than taken on `LATER.md`'s word.** `hermes-agent.md:41` records 8 pluggable memory providers; `memu.md` and `gbrain.md` are memory systems in their entirety; `crewai.md:33` records a unified memory architecture.

- axis: Sandboxing by default, and secrets made structurally unreachable rather than merely unread — check `nanoclaw`, `codex-cli`, `gemini-cli`, `openhands`, `nanobot`, `nullclaw`, `aider`, `pi`, `hermes-agent`, `plandex`, `autogen`, `pydantic-ai`, `langgraph`
  - plimsoll: `sandboxed_argv` runs in a fresh user and mount namespace with `<root>/.env` bind-mounted from `/dev/null`, fail-closed if the mask cannot be applied (`safety.py:104`); `agent_env` strips `SSH_AUTH_SOCK` at one enforcement point (`safety.py:41`, `safety.py:38`).
  - expect: **ruled-out on the mechanism, plausibly established on the default.** `SPEC.md:945` credits the `.env`-to-`/dev/null` shadow mount to `[NanoClaw]`, and `nanoclaw.md:103` records it. The live question is the *default*: `aider.md:49` records "No sandboxing", `hermes-agent.md:103` records a "Default unsandboxed local backend", `pi.md:50` records "No default bash sandbox", against `codex-cli.md:79` and `gemini-cli.md:79` recording platform-native primitives.

- axis: The harness runs the verify itself, outside the agent, and a missing toolchain is exit 2 rather than a pass — check `goose`, `openclaw`, `pi`, `nullclaw`, `hermes-agent`, `nanobot`, `swe-agent`, `openhands`
  - plimsoll: `required_binaries` statically parses the verify command for its head binaries (`toolchain.py:188`), `missing_binaries` reports the gap (`toolchain.py:263`), and `discharge_command` emits the probe whose exit 0 unblocks the parked item (`toolchain.py:296`); the delegate never runs the verify (`SPEC.md:1331`).
  - expect: **established-difference, and the only axis with a measurement behind it.** `SPEC.md:952` records a 2026-07-29 six-harness SWE-bench Lite run in which the ubuntu/node images hit `python: command not found` and two of them then declared correctness from static reading. That measurement is plimsoll's own and must be cited as such, not as a property of those projects.

- axis: Checkpoint and resume granularity — one git commit per checklist item versus shadow-git snapshots, graph checkpointers and rewind — check `cline`, `langgraph`, `microsoft-agent-framework`, `plandex`, `gemini-cli`, `aider`
  - plimsoll: `commit_item` builds the subject mechanically, citing the item id, "never model-chosen" (`loop.py:669`); `resume` takes no item or step argument because "the queue knows" (`lifecycle.py:402`).
  - expect: **ruled-out.** `cline.md:33` records a checkpoint system using shadow Git repos snapshotting the workspace; `langgraph.md:33` records two persistence layers with time-travel replay; `plandex.md:35` records a git repo per plan with rewind. `SPEC.md:981` already marks `[Cline]`'s shadow repos "Noted, not adopted", which is the honest phrasing to carry over.

- axis: No remote-write path at all — the loop never pushes, and there is nothing to misconfigure — check `aider`, `plandex`, `cline`, `openhands`, `codex-cli`, `gbrain`
  - plimsoll: `auto_remote_write` is off in every shipped preset (`presets.py:65`); `delegate_env` pins `commit.gpgsign=false` and `core.hooksPath=/dev/null` because the delegate invokes git itself (`safety.py:74`, `safety.py:65`); `assert_not_main_checkout` refuses the main checkout of a repo with linked worktrees (`safety.py:128`).
  - expect: **established-difference, probably.** `aider.md:33` records auto-commit of every LLM change with AI-generated messages. The axis needs a review that records an agent *pushing*, or it collapses into the weaker claim that nobody pushes.

- axis: Agent commits carry a distinct unsigned identity and a mechanically derived message, so a signature never misattributes machine output to a person — check `aider`, `plandex`, `cline`, `codex-cli`
  - plimsoll: `SPEC.md:985` argues the signature would assert a false claim; the table at `SPEC.md:994`-`SPEC.md:995` puts the signature on the human merge instead. `commit_item` derives the subject (`loop.py:669`), and ids are "derived, deterministic, never model-chosen" (`plan.py:236`, `queue.py:122`, `receipts.py:96`, `findings.py:97`).
  - expect: **established-difference.** `aider.md:33` records "AI-generated conventional commit messages" and `plandex.md:27` records a dedicated `commit-msg` model role — both the opposite choice, made deliberately. Check whether any review records a signing or identity policy at all.

- axis: Provenance-stamped generated documents, where an unstamped file is treated as human-authored and is read-only — check `aider`, `gbrain`, `memu`, `plandex`, `nanobot`, `clio`
  - plimsoll: `RefusingHumanOverwrite` makes an existing unstamped file read-only (`interpret.py:141`); `parse_stamp` round-trips the marker (`survey.py:58`) and `survey` inventories candidate documents by provenance before anything is written (`survey.py:114`). The rule is a table row at `SPEC.md:68` — "human-authored (unstamped) | **read only** — never edit, never overwrite" — and stated absolute at `SPEC.md:71`.
  - expect: **established-difference, likely.** Several reviews record agents that write documentation; the question is whether any records a *refusal* to overwrite based on authorship. `nanobot.md:47` records Dream making "surgical edits to MEMORY.md, SOUL.md, USER.md", which is the opposite posture and a clean contrast if no guard is recorded.

- axis: An append-only event stream that can detect its own corruption — seq gaps, truncation, malformed lines — check `openhands`, `crewai`, `autogpt`, `langgraph`, `autogen`, `gemini-cli`, `hermes-agent`
  - plimsoll: `append_event` writes row and JSONL line under one `BEGIN IMMEDIATE`, allocating `seq` inside it, with a single `O_APPEND` write so concurrent processes cannot interleave (`events.py:80`); `read_events` raises `CorruptStream` on "malformed line, truncation, or seq gap" (`events.py:144`, `events.py:53`).
  - expect: **contested.** `openhands.md:33` records a `Memory` class subscribing to an `EventStream`, `crewai.md:63` records "20+ typed event classes", `autogpt.md:37` records RabbitMQ-backed execution. Event streams are common; *integrity checking of the stream* may not be. Split the axis if the reviews record the former without the latter.

- axis: Single node, no fan-out — multi-agent orchestration deliberately not built — check `autogen`, `crewai`, `langgraph`, `microsoft-agent-framework`, `autogpt`, `hermes-agent`, `openclaw`, `clio`, `goose`
  - plimsoll: `SPEC.md:46` states the scope boundary ("single node, no fan-out") and `SPEC.md:48` names the evidence: "`[AutoGen]` never reached 1.0 and is now in maintenance mode". `SPEC.md` §11 is a "deliberately not building" list.
  - expect: **established-difference as a stated non-goal, not as a capability.** `crewai.md:95` and `langgraph.md:93` record multi-agent orchestration as the whole product; `hermes-agent.md:47` records a planner → specialist → verifier → synthesizer swarm. This axis is where a comparison most easily turns into advocacy, so the verdict must be a difference in scope, not a claim of superiority.

- axis: Structural code context — a repo map or project map that selects what the model sees — check `aider`, `plandex`, `goose`, `cline`, `openhands`
  - plimsoll: **absent.** Context is the `StepPayload`, "Everything a step's session will ever see, as data" with "no transcript field on purpose" (`loop.py:158`), assembled by the one constructor at `loop.py:239`. Nothing indexes the repository.
  - expect: **plimsoll-gap.** `aider.md:71` records "Repo map using tree-sitter + PageRank is genuinely innovative"; `plandex.md:35` records a tree-sitter project map; `goose.md:29` records an Analyze extension building tree-sitter call graphs. plimsoll hands the delegate a worktree and no map.

- axis: Bounds expressed in the unit the backend actually charges in, and a run ceiling that alerts without stopping — check `swe-agent`, `autogpt`, `openhands`, `clio`, `hermes-agent`, `pydantic-ai`, `plandex`
  - plimsoll: `item_ceiling` omits the dollar cap entirely on a subscription backend rather than raising it to a large number (`bounds.py:238`, `bounds.py:186`); the wall-clock bound is always present (`bounds.py:83`); `iteration_budget` grants `ceil(1.5 × items)` (`bounds.py:94`).
  - expect: **split — a difference on the design, a gap on the delivery.** `swe-agent.md:25` records "per-instance limits, total limits, call limits, thread-safe" cost tracking and `hermes-agent.md:45` records a 90-iteration `IterationBudget`, so budgeting itself is ruled out. But `LATER.md:176` records "D1: the run ceiling is never set and `ceiling.alert` is never emitted", so the alerting half is unbuilt.

- axis: Detached operation with a run lock, a heartbeat with a stale state that is never quiet, and a watcher that is itself watched — check `nanoclaw`, `nanobot`, `openclaw`, `hermes-agent`, `autogpt`, `gemini-cli`, `codex-cli`, `nullclaw`
  - plimsoll: `start` spawns and returns (`detached.py:115`); `lock_path` is "the one mutual-exclusion mechanism", an flock with the pid informational only (`detached.py:66`); `heartbeat_status` returns fresh/stale/missing and "stale is never quiet" (`detached.py:201`); `watcher_heartbeat_status` is "the watch-the-watcher probe" (`watcher.py:294`).
  - expect: **partly ruled-out.** `hermes-agent.md:47` records a dispatcher loop with heartbeats and PIDs and crash recovery; `nanobot.md:55` records a `HeartbeatService`; `nanoclaw.md:83` records launchd/systemd service management; `codex-cli.md:65` and `gemini-cli.md:57` record headless modes. The watch-the-watcher probe is the part that may survive.

- axis: A findings ledger as the unit of progress on an open run, with typed refusals about what counts as an entry — check `langgraph`, `crewai`, `autogen`, `autogpt`, `hermes-agent`, `gbrain`, `memu`
  - plimsoll: `record_finding` validates before inserting — `MissingObstruction` ("A ruled-out finding without its obstruction is not a ledger entry"), `MultilineClaim`, `AlreadySuperseded` ("Two heirs to one finding is an ambiguity, not a correction") (`findings.py:109`, `findings.py:77`, `findings.py:85`, `findings.py:93`); the open progress rendering shows no percentage because "the denominator is invented by the thing being measured" (`progress.py:340`).
  - expect: **established-difference, likely the strongest one.** The reviewed set is built around tasks, graphs and conversations. Check whether any review records a project that distinguishes closed from open work at all, or reports progress without a denominator.

- axis: A closed step payload and a fresh session per step, versus a conversation compacted in place — check `goose`, `hermes-agent`, `nanobot`, `cline`, `gemini-cli`, `openhands`, `aider`
  - plimsoll: `assemble_payload` is "The one payload constructor — a step cannot receive what this omits" (`loop.py:239`); `PinnedContext` is the exempt-from-condensing set (`loop.py:136`); the condenser is keep-recent and returns `(new, dropped)` (`loop.py:342`). Per-*step* freshness is explicitly conceded on the delegate path (`executor.py:145`).
  - expect: **established-difference, with plimsoll's own concession attached.** `goose.md:33` records auto-compaction at an 80% context threshold; `hermes-agent.md:45` records compression at 50% of the window; `nanobot.md:45` records a token-budget-triggered Consolidator. All three compact one long conversation; none starts fresh. The concession at `executor.py:145` must be stated, or the axis overclaims.

- axis: Typed refusals and structured validation at the seams, rather than string-matched failure handling — check `pydantic-ai`, `microsoft-agent-framework`, `crewai`, `langgraph`, `autogen`
  - plimsoll: the transport failure taxonomy is typed rather than string-matched — `ContextOverflow` (`turn.py:35`), `AuthFailure` (`turn.py:45`), `TransientBackendError` (`turn.py:20`) — driving the response ladder at `loop.py:364`; `NoFalsifiableAcceptance` refuses a spec that cannot fail (`interpret.py:137`).
  - expect: **ruled-out.** `pydantic-ai.md:71` records generic typing of agents lifting dependency and output types into the type system; `microsoft-agent-framework.md:49` records "Pydantic strict validation at all boundaries". The narrower survivor, if any, is `NoFalsifiableAcceptance`: refusing a *specification* that has no falsifiable criterion is not the same as validating a payload.

---

## What this list does not yet settle

Three things, recorded here so `COMPARISON.md` does not silently inherit them.

**The `expect:` column is unverified.** Every line above rests on a grep hit or a
passage read in passing, not on a citation pair. Axes will move between verdicts, and
that movement is a result worth recording rather than an embarrassment to tidy away.

**Five agents have been assigned axes on the strength of headline text alone.**
`autogpt`, `clio`, `gbrain`, `memu` and `microsoft-agent-framework` are the agents
plimsoll's `SPEC.md` never cites (`f_ce9fb18d08cd`), so nothing in plimsoll's own
prose concedes or denies anything about them. Their reviews must be read in full
before any axis naming them is settled, in either direction.

**Several axes are drawn from plimsoll's `LATER.md`, which lags the tree.** The entry
at `LATER.md:34` is already stale at this commit (`f_ad7c435ee960`), and two further
entries are self-flagged as duplicates at `LATER.md:171`. Every gap axis above states
whether it was confirmed against the tree; the memory axis was, the ceiling axis
was not yet.
