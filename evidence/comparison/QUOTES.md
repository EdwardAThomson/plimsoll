# QUOTES.md — validated citation and quote bank for COMPARISON.md

Every triple below was checked with the same window rule COMPARISON.md
acceptance applies: the whitespace-collapsed quote appears in the
whitespace-collapsed join of source lines [line-3 .. line+3]. Regenerate with
`scripts/build_quotebank.py`; a triple that stops resolving fails that script.

20 sections | 100 citations | 24 distinct review files | 19 distinct plimsoll files

## 1. Provenance-stamped documents: an unstamped file is human-authored and read-only

- verdict: established-difference
- agents: nanobot

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/general-purpose/nanobot.md:47`
> Phase 2 delegates to `AgentRunner` with read/edit tools to make surgical edits to MEMORY.md, SOUL.md, USER.md.

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/general-purpose/nanobot.md:101`
> most frameworks treat memory as flat context or vector store, not living documents edited by the agent.

`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/interpret.py:141`
> Target file exists without a valid stamp ⇒ human-authored ⇒ read-only.

`/home/edward/Projects/scratch/comparison-subject-plimsoll/SPEC.md:68`
> | human-authored (unstamped) | **read only** — never edit, never overwrite |

`/home/edward/Projects/scratch/comparison-subject-plimsoll/SPEC.md:71`
> That rule is absolute and it is the reason the survey exists.

## 2. Agent commits carry a distinct unsigned identity and a mechanically derived subject

- verdict: established-difference
- agents: aider, plandex

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/coding/aider.md:33`
> Auto-commits every LLM change with AI-generated conventional commit messages, tracks hashes for undo.

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/coding/plandex.md:27`
> assigning different models to **9 distinct roles**: planner, coder, architect, builder, whole-file-builder, summarizer, namer, commit-msg, exec-status.

`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/loop.py:670`
> The mechanical commit: subject cites the item id, never model-chosen.

`/home/edward/Projects/scratch/comparison-subject-plimsoll/SPEC.md:994`
> | agent, per item, on its own branch | distinct (`plimsoll <noreply>`) | **no** |

`/home/edward/Projects/scratch/comparison-subject-plimsoll/SPEC.md:995`
> | the human merge to `main` | the human | **yes** |

## 3. The harness runs the verify itself, outside the agent, and binds the result to a tree SHA

- verdict: established-difference
- agents: aider, goose, openclaw, pi, nullclaw

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/coding/aider.md:37`
> After edits: auto-lint (flake8 or user-configured per language) and auto-test. Failures "reflected" back to LLM for up to 3 self-correction rounds.

`/home/edward/Projects/scratch/comparison-subject-plimsoll/SPEC.md:1337`
> The harness runs every `verify` itself, outside the delegate, binding the result to a tree SHA with a negative control.

`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/receipts.py:174`
> SCHEMA.md §1's gate over every ``verify_cmd`` the item owns.

`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/receipts.py:47`
> Deterministic SHA of the working tree — tracked, staged, and untracked.

`/home/edward/Projects/scratch/comparison-subject-plimsoll/SPEC.md:952`
> (`[Goose]`, `[OpenClaw]`, `[Pi]`, `[NullClaw]`) hit `python: command not found`. Two of them then **declared correctness from static reading**

## 4. A fresh session per step with a closed payload, not one conversation compacted in place

- verdict: established-difference
- agents: goose, hermes-agent, nanobot, openhands

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/coding/goose.md:33`
> Auto-compaction at 80% context threshold — summarizes via LLM and replaces visible messages.

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/general-purpose/hermes-agent.md:45`
> Context compression still triggers at 50% of the window, now with a small-context floor so tiny models don't over-compact.

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/general-purpose/nanobot.md:45`
> **Consolidator** (lightweight): token-budget-triggered summarization.

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/coding/openhands.md:33`
> Condenser subsystem is sophisticated — 8+ implementations: NoOp, ConversationWindow, RecentEvents, AmortizedForgetting, LLMSummarizing, LLMAttention, BrowserOutput, ObservationMasking, plus `PipelineCondenser`.

`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/loop.py:163`
> COMMIT. There is no transcript field on purpose.

`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/loop.py:239`
> The one payload constructor — a step cannot receive what this omits.

`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/executor.py:145`
> the steps of one attempt share one delegate session

## 5. A plan frozen after validation, with growth gated on a dead-end ledger

- verdict: established-difference
- agents: plandex, autogen

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/coding/plandex.md:39`
> Two stages: **Planning** (context selection + task breakdown) and **Implementation** (code per subtask).

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/frameworks/autogen.md:71`
> introduced progress-ledger-based planning with stall detection and re-planning, benchmark-winning at publication time.

`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/plan.py:541`
> Set ``frozen=1`` on all of the run's items (0→1 is the allowed direction).

`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/plan.py:758`
> a statement verbatim-matches a ruled-out claim (``RuledOutStatement`` — SCHEMA.md §1's dead-end ledger, read before the frontier grows);

## 6. Ruled-out results are first-class ledger entries that gate re-planning

- verdict: established-difference
- agents: autogen

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/frameworks/autogen.md:71`
> **Magentic-One orchestrator** (arXiv:2411.04468, Fourney et al. 2024) introduced progress-ledger-based planning with stall detection and re-planning

`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/findings.py:78`
> A ruled-out finding without its obstruction is not a ledger entry.

`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/plan.py:724`
> The dead-end ledger: every ruled-out claim, in recorded order.

## 7. An explicit item state machine with claim expiry and append-only retry history

- verdict: ruled-out
- agents: hermes-agent

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/general-purpose/hermes-agent.md:47`
> Tasks flow `triage → todo → scheduled → ready → running → blocked → review → done`

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/general-purpose/hermes-agent.md:47`
> `task_runs` give retry history with heartbeats and PIDs; crash recovery uses claim-expiry reclaim plus a `failure_limit` auto-block.

`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/queue.py:53`
> on-verify rule 1 — exit 2 "does not tick and does not fail; it routes to

`/home/edward/Projects/scratch/comparison-subject-plimsoll/SPEC.md:341`
> ### Item states — adopted from `[Hermes]`

## 8. Secrets made structurally unreachable by shadow-mounting .env to /dev/null

- verdict: ruled-out
- agents: nanoclaw, aider, pi, hermes-agent

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/general-purpose/nanoclaw.md:103`
> `.env` shadow-mounted to `/dev/null` to prevent credential leakage.

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/coding/aider.md:49`
> **No sandboxing.** Shell commands execute with full user privileges after confirmation prompt.

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/coding/pi.md:50`
> **No default bash sandbox.** The built-in bash tool calls `child_process.spawn` with `detached: true` and a passthrough environment

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/general-purpose/hermes-agent.md:103`
> **Default unsandboxed local backend.** The default terminal backend still executes on the host

`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/safety.py:104`
> Inside a fresh user+mount namespace, ``<root>/.env`` (when present) is

`/home/edward/Projects/scratch/comparison-subject-plimsoll/SPEC.md:945`
> **Secrets are structurally unreachable.** `[NanoClaw]` shadow-mounts `.env` to `/dev/null` inside the container

## 9. Autonomy as independently configurable flags bundled into named presets

- verdict: ruled-out
- agents: plandex, cline

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/coding/plandex.md:39`
> Five autonomy presets (full/semi/plus/basic/none/custom) independently configure auto-continue, auto-build, auto-apply, auto-exec, auto-debug.

`/home/edward/Projects/scratch/comparison-subject-reviews/data/agents/plandex.yml:34`
> - Five autonomy presets (full/semi/plus/basic/none/custom)

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/coding/cline.md:49`
> Granular `AutoApprovalSettings` distinguishing workspace-internal vs external, safe vs all commands.

`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/presets.py:52`
> One named autonomy bundle — five independent booleans, nothing else.

`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/presets.py:3`
> ``[Plandex]``'s structure, adopted because it is cheap and right: the behaviours are independent booleans, and a preset is nothing but a named bundle of them.

## 10. Declarative success checks gating task completion

- verdict: ruled-out
- agents: goose

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/coding/goose.md:37`
> Recipes provide declarative task config with parameters, extensions, success checks.

`/home/edward/Projects/scratch/comparison-subject-plimsoll/SPEC.md:1206`
> ### Receipt-gated completion is not novel — two prior implementations

`/home/edward/Projects/scratch/comparison-subject-plimsoll/SPEC.md:1208`
> **`[Goose]` verifies completion with a shell command.**

`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/receipts.py:174`
> SCHEMA.md §1's gate over every ``verify_cmd`` the item owns.

## 11. Checkpointing, resume and rewind of workspace state

- verdict: ruled-out
- agents: cline, langgraph, plandex

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/coding/cline.md:33`
> **Checkpoint system** uses shadow Git repos to snapshot workspace at each step — diff, compare, restore.

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/frameworks/langgraph.md:33`
> Thread IDs enable conversational memory, unique runs, and time-travel debugging via checkpoint replay.

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/coding/plandex.md:35`
> "Rewind" lets users step back through history with optional auto-revert.

`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/lifecycle.py:417`
> Carry on from queue state. No item or step arguments — the queue knows.

`/home/edward/Projects/scratch/comparison-subject-plimsoll/SPEC.md:981`
> `[Cline]` snapshots into *shadow* git repos so checkpointing never touches real history. Noted, not adopted

## 12. Typed and structured validation at the seams

- verdict: ruled-out
- agents: pydantic-ai, microsoft-agent-framework

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/frameworks/pydantic-ai.md:71`
> Pydantic AI lifts agent dependency types and output types into the type system so IDE autocomplete and mypy/pyright catch mismatches before you run the code.

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/frameworks/microsoft-agent-framework.md:49`
> Pydantic strict validation at all boundaries.

`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/turn.py:35`
> The prompt exceeds the model's window — §4 ladder rung 2.

`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/interpret.py:137`
> No acceptance criterion carries a command — the spec cannot fail.

## 13. Enforced iteration and cost budgets on a long-running loop

- verdict: ruled-out
- agents: swe-agent, hermes-agent, autogpt

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/coding/swe-agent.md:25`
> Cost tracking thorough: per-instance limits, total limits, call limits, thread-safe global stats.

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/general-purpose/hermes-agent.md:45`
> `run_conversation()` iterates against a default 90-iteration budget gated by a thread-safe `IterationBudget`

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/frameworks/autogpt.md:37`
> `ExecutionProcessor` consumes from RabbitMQ, resolves dependencies, validates inputs, manages credentials, tracks costs.

`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/bounds.py:238`
> The run's per-item ceiling, in the unit its backend actually charges in.

`/home/edward/Projects/scratch/comparison-subject-plimsoll/LATER.md:176`
> **D1: the run ceiling is never set and `ceiling.alert` is never emitted.**

## 14. Detached operation with a heartbeat and a scheduled service

- verdict: ruled-out
- agents: nanobot, nanoclaw, codex-cli, gemini-cli

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/general-purpose/nanobot.md:55`
> `HeartbeatService` (`heartbeat/service.py`) provides periodic wake-ups

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/general-purpose/nanoclaw.md:83`
> Service management: launchd on macOS (plist provided), systemd on Linux.

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/coding/codex-cli.md:65`
> **Exec mode:** Headless non-interactive mode for CI/scripting.

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/coding/gemini-cli.md:57`
> **Headless:** Triggered by piped stdin, CI, or `--prompt` flag.

`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/detached.py:201`
> ``'fresh'`` / ``'stale'`` / ``'missing'`` — stale is never quiet.

`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/watcher.py:294`
> ``'fresh'`` / ``'stale'`` / ``'missing'`` — the watch-the-watcher probe.

## 15. Stall detection on open-ended work

- verdict: ruled-out
- agents: autogen, microsoft-agent-framework, goose

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/frameworks/autogen.md:71`
> introduced progress-ledger-based planning with stall detection and re-planning

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/frameworks/microsoft-agent-framework.md:37`
> `MagenticBuilder` (Magentic-One orchestrator with progress ledger and plan review)

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/coding/goose.md:49`
> **PermissionInspector** (three-tier: AlwaysAllow, AskBefore, NeverAllow), **RepetitionInspector**.

`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/stall.py:62`
> Emit ``stall.detected`` if the last ``window`` attempts were dry.

## 16. A persistent memory store, and invalidation of what it holds

- verdict: plimsoll-gap
- agents: hermes-agent, memu, gbrain, crewai

`/home/edward/Projects/scratch/comparison-subject-plimsoll/LATER.md:46`
> ## Memory invalidation is not built (SPEC.md §6) — the largest known gap

`/home/edward/Projects/scratch/comparison-subject-plimsoll/LATER.md:48`
> There is no `plimsoll/memory.py`.

`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/environment.py:143`
> Observe the environment fresh. No cache, by design (§6).

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/general-purpose/hermes-agent.md:41`
> `plugins/memory/` has grown to **8 providers**

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/frameworks/memu.md:3`
> A memory framework for 24/7 proactive agents — hierarchical storage with "memory as file system" paradigm, multi-modal ingestion, and tiered retrieval.

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/frameworks/gbrain.md:3`
> A personal "second brain" that indexes markdown files into Postgres + pgvector for hybrid semantic search, exposed via MCP server and CLI.

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/frameworks/crewai.md:33`
> Retrieval uses composite scoring: recency (30% default, with 30-day half-life), semantic similarity (50%), and importance (20%).

## 17. Provider and model breadth

- verdict: plimsoll-gap
- agents: nullclaw, cline, goose, clio, plandex

`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/executor.py:165`
> model: str = "opus"

`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/executor.py:163`
> the CLI resolves it against whatever the subscription actually grants.

`/home/edward/Projects/scratch/comparison-subject-plimsoll/SPEC.md:1290`
> The harness runs on a subscription, not a metered key.

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/general-purpose/nullclaw.md:3`
> a static Zig binary (678KB) that boots in <2ms with 50+ providers, 19 channels, and multi-layer sandboxing.

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/coding/cline.md:3`
> The most comprehensive open-source VS Code coding agent — 46 LLM providers

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/coding/goose.md:25`
> Canonical model registry normalizes names/capabilities across providers.

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/coding/clio.md:3`
> A terminal-native AI code assistant written in pure Perl with zero CPAN dependencies — 10+ providers

## 18. A tool-extension ecosystem over an open protocol

- verdict: plimsoll-gap
- agents: goose, gbrain, openclaw

`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/loop.py:271`
> "PREPARE": (READ_FILE_TOOL,),

`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/loop.py:268`
> COMMIT gets no tools at all: the harness makes the git commit mechanically,

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/coding/goose.md:71`
> **MCP-first extension architecture** — 70+ extensions via open protocol, ahead of market.

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/frameworks/gbrain.md:3`
> exposed via MCP server and CLI

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/general-purpose/openclaw.md:3`
> 109 bundled extensions, native iOS/Android/macOS apps, and a plugin SDK with enforced architecture boundaries.

## 19. Structural code context: a repo map that selects what the model sees

- verdict: plimsoll-gap
- agents: aider, plandex

`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/loop.py:161`
> ``carry`` is the one step-specific field: repo orientation for PREPARE,

`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/loop.py:163`
> COMMIT. There is no transcript field on purpose.

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/coding/aider.md:71`
> **Repo map** using tree-sitter + PageRank is genuinely innovative — selects most contextually relevant symbols for the prompt.

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/coding/aider.md:33`
> **Repo map** (`repomap.py`) uses tree-sitter to parse all files, extract tags (definitions/references), builds PageRank-weighted graph via networkx

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/coding/plandex.md:35`
> Tree-sitter project map for structural awareness.

## 20. The stall signal never reaches the progress rendering

- verdict: plimsoll-gap
- agents: microsoft-agent-framework

`/home/edward/Projects/scratch/comparison-subject-plimsoll/LATER.md:180`
> **D4: a stalled window never reaches `progress`.** `stall.detected` is emitted, and `progress.py` contains no reference to stalls, so the operator's window on a stalled run is identical to its window on a healthy one.

`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/watcher.py:167`
> elif etype == "stall.detected":

`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/progress.py:348`
> the denominator is invented by the thing being measured (SPEC §7).

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/frameworks/microsoft-agent-framework.md:41`
> **DevUI** (`devui` package): interactive developer interface with directory-based agent discovery

