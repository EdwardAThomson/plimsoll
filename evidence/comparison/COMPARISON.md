# COMPARISON.md — plimsoll against 23 reviewed agents, by axis

plimsoll is read at pinned commit `c4616ea6c7fad38e7082ef41bbf47cdf1b7f78c5` under
`/home/edward/Projects/scratch/comparison-subject-plimsoll`. The 23 reviewed agents are read
at `/home/edward/Projects/scratch/comparison-subject-reviews`, itself a clean tree at
`7066c2e237d1dd8723ee252eb6e0631bf9885965`. Both trees are read-only and were read in place
by absolute path; nothing was copied into this run root.

**Every claim below about a reviewed agent is a claim about what that review recorded at its
pinned commit, never an assertion about current upstream code.** The pinned commits span
2025-10-03 (plandex, the stalest) to 2026-07-12 (hermes-agent, the freshest), most of them
clustered in April 2026, so a claim here can be up to ten months behind the project it names.
Where an axis turns on a snapshot that old, the section says so.

### What is cited, and what is not

The reviews tree has seven top-level entries. Three are prose about the corpus as a whole:
`METHODOLOGY.md` (how the reviews were conducted), `README.md` (the index) and
`RECOMMENDATIONS.md` (which dates the corpus: code-level review of 23 open-source AI agent
projects, April 2026). Four are directories: `reviews/`, holding the 23 per-agent review
files under `coding/`, `frameworks/` and `general-purpose/`; `data/`, holding one
`agents/<slug>.yml` per agent; `comparisons/`, holding four cross-agent tables; and
`scripts/`, holding the generator.

Only `reviews/<category>/<slug>.md` is cited here as primary evidence. The four files under
`comparisons/` are **generated** from `data/agents/*.yml` by `scripts/build_comparisons.py`
and are never cited, because a generated table is a restatement rather than a source. One
citation is taken from `data/agents/plandex.yml`, in the autonomy-presets axis, and it is
secondary there: the same passage is in `reviews/coding/plandex.md` and is cited first. An
earlier finding in this run claimed the opposite, that the passage existed only in the YAML.
That was wrong and is superseded; the axis section states the correction.

Every plimsoll claim is cited to a file and line in the pinned tree. Every review claim is
cited to a file and line in the pinned reviews tree, and is paired with the plimsoll file and
line it is being compared against.

### The three verdicts

- **established-difference** — plimsoll does something no cited review records an equivalent
  of. This is a claim about the review set, not about the state of the art.
- **ruled-out** — a reviewed agent already does what plimsoll does. The agent is named. The
  ground is closed so it is not covered twice and nothing is claimed novel that is not.
- **plimsoll-gap** — plimsoll is absent, weaker or unimplemented against the review set.
  Several of these come from plimsoll's own `LATER.md`, and each was confirmed against the
  tree rather than taken on that file's word, because `LATER.md` lags the code.

Six axes land as established differences, nine as ruled out, five as plimsoll gaps. A
comparison that found only advantages would not be a comparison, and this one does not.

### Roster: every reviewed agent, and where it lands

The axis numbers in the last column are the ones carried by the `*Axis N.*` line directly
under each section heading below. The headings themselves are unnumbered so that each one
reproduces its ledger row title in [FINDINGS.md](FINDINGS.md) verbatim.

| agent | category | pinned | axis sections |
| --- | --- | --- | --- |
| aider | coding | 2026-04-08 | 2, 3, 8, 19 |
| cline | coding | 2026-04-10 | 9, 11, 17 |
| clio | coding | 2026-04-07 | 17 |
| codex-cli | coding | 2026-04-10 | 14 |
| gemini-cli | coding | 2026-04-10 | 14 |
| goose | coding | 2026-04-11 | 3*, 4, 10, 15, 17, 18 |
| openhands | coding | 2026-04-10 | 4 |
| pi | coding | 2026-04-21 | 3*, 8 |
| plandex | coding | 2025-10-03 | 2, 5, 9, 11, 19 |
| swe-agent | coding | 2026-03-24 | 13 |
| autogen | frameworks | 2026-04-06 | 5, 6, 15 |
| autogpt | frameworks | 2026-04-08 | 13 |
| crewai | frameworks | 2026-04-15 | 16 |
| gbrain | frameworks | 2026-04-10 | 16, 18 |
| langgraph | frameworks | 2026-04-14 | 11 |
| memu | frameworks | 2026-03-23 | 16 |
| microsoft-agent-framework | frameworks | 2026-04-14 | 12, 15, 20 |
| pydantic-ai | frameworks | 2026-04-14 | 12 |
| hermes-agent | general-purpose | 2026-07-12 | 4, 7, 8, 13, 16 |
| nanobot | general-purpose | 2026-04-07 | 1, 4, 14 |
| nanoclaw | general-purpose | 2026-04-07 | 8, 14 |
| nullclaw | general-purpose | 2026-04-05 | 3*, 17 |
| openclaw | general-purpose | 2026-04-10 | 3*, 18 |

`*` marks a section where the agent is named by **plimsoll's own measurement**, not by its
review file. Axis 3 is the only such section, and it flags the distinction inline.

Three agents carry a single axis each: clio (provider breadth), memu (memory) and pydantic-ai
(typed validation). That is thin coverage, and it reflects where the reviews and plimsoll
actually touch, not a judgement about those projects.

## Provenance-stamped generated documents; an unstamped file is human-authored and read-only

*Axis 1.*

**Verdict:** established-difference

plimsoll treats the absence of a provenance stamp as a refusal at the write path: an existing
file with no valid stamp is human-authored, and human-authored means read-only.

`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/interpret.py:141`
> Target file exists without a valid stamp ⇒ human-authored ⇒ read-only.

The rule is not an implementation detail; the spec states it as a table row and then as an
absolute.

`/home/edward/Projects/scratch/comparison-subject-plimsoll/SPEC.md:68`
> | human-authored (unstamped) | **read only** — never edit, never overwrite |

`/home/edward/Projects/scratch/comparison-subject-plimsoll/SPEC.md:71`
> That rule is absolute and it is the reason the survey exists.

The nanobot review records the opposite posture, and records it as the project's strongest
idea rather than as a risk. At the pinned commit the review reports an agent editing its own
long-term memory documents in place, with no authorship test recorded anywhere in the file.

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/general-purpose/nanobot.md:47`
> Phase 2 delegates to `AgentRunner` with read/edit tools to make surgical edits to MEMORY.md, SOUL.md, USER.md.

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/general-purpose/nanobot.md:101`
> most frameworks treat memory as flat context or vector store, not living documents edited by the agent.

That second line is the useful one for this axis: the review records that treating documents
as agent-editable is unusual across the set, which is the same observation from the other
side. The difference is narrow and worth stating narrowly. What no cited review records is a
*refusal* keyed on authorship. Documents being written by agents is common; a write path that
refuses because a file was written by a person is what is not recorded elsewhere here.

## Agent commits carry a distinct unsigned identity and a mechanically derived subject

*Axis 2.*

**Verdict:** established-difference

plimsoll derives the commit subject from the item id rather than asking a model for one.

`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/loop.py:670`
> The mechanical commit: subject cites the item id, never model-chosen.

The identity is separate and deliberately unsigned, with the signature moved to the human
merge, on the argument that signing machine output would assert something false.

`/home/edward/Projects/scratch/comparison-subject-plimsoll/SPEC.md:994`
> | agent, per item, on its own branch | distinct (`plimsoll <noreply>`) | **no** |

`/home/edward/Projects/scratch/comparison-subject-plimsoll/SPEC.md:995`
> | the human merge to `main` | the human | **yes** |

The aider review records the opposite choice made deliberately and shipped, with the message
itself generated by the model at the pinned commit.

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/coding/aider.md:33`
> Auto-commits every LLM change with AI-generated conventional commit messages, tracks hashes for undo.

The plandex review goes further, as recorded: message authorship is its own model role in a
nine-role assignment.

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/coding/plandex.md:27`
> assigning different models to **9 distinct roles**: planner, coder, architect, builder, whole-file-builder, summarizer, namer, commit-msg, exec-status.

Caveat on strength: this axis is established on the absence of a recorded signing or identity
policy across the review set, and an absence in a review is weaker evidence than a presence.
The plandex snapshot is also the oldest in the corpus at 2025-10-03. What is solid is the
contrast in message authorship, which two reviews record positively.

## The harness runs the verify itself, outside the agent

*Axis 3.*

**Verdict:** established-difference

In plimsoll the acceptance check is not run by the thing being checked. The harness runs every
verify itself and binds the result to a hash of the working tree, so a receipt earned against
one tree does not carry to another.

`/home/edward/Projects/scratch/comparison-subject-plimsoll/SPEC.md:1337`
> The harness runs every `verify` itself, outside the delegate, binding the result to a tree SHA with a negative control.

`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/receipts.py:174`
> SCHEMA.md §1's gate over every ``verify_cmd`` the item owns.

`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/receipts.py:47`
> Deterministic SHA of the working tree — tracked, staged, and untracked.

As recorded in the aider review, the alternative that most of the coding set shares is this:
the check runs, and its failure is fed back to the model, which then judges whether it has
finished.

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/coding/aider.md:37`
> After edits: auto-lint (flake8 or user-configured per language) and auto-test. Failures "reflected" back to LLM for up to 3 self-correction rounds.

There is a second piece of evidence here, and it must be labelled honestly. plimsoll's own
spec records a measurement plimsoll conducted on 2026-07-29 across six harnesses on SWE-bench
Lite, in which four of them could not execute the repository's tests at all and two then
declared the work correct from reading.

`/home/edward/Projects/scratch/comparison-subject-plimsoll/SPEC.md:952`
> (`[Goose]`, `[OpenClaw]`, `[Pi]`, `[NullClaw]`) hit `python: command not found`. Two of them then **declared correctness from static reading**

That is plimsoll's claim about goose, openclaw, pi and nullclaw, not something those four
review files record, and it is cited as plimsoll's claim. It is included because it is the
only measurement behind any axis in this document, and excluding it would hide the fact that
the strongest support for this axis comes from the project being compared.

## A fresh session per step with a closed payload, not one conversation compacted in place

*Axis 4.*

**Verdict:** established-difference

A plimsoll step receives a fixed payload and nothing else. There is one constructor for it,
and it carries no conversation.

`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/loop.py:163`
> COMMIT. There is no transcript field on purpose.

`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/loop.py:239`
> The one payload constructor — a step cannot receive what this omits.

Four reviews record the other design, all of them compacting one long conversation rather than
starting from a fixed payload. The goose review records a threshold in the context window.
As recorded for hermes-agent the threshold is lower; the nanobot review records a token-budget
trigger; and the openhands review records a whole subsystem of strategies for the same job.

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/coding/goose.md:33`
> Auto-compaction at 80% context threshold — summarizes via LLM and replaces visible messages.

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/general-purpose/hermes-agent.md:45`
> Context compression still triggers at 50% of the window, now with a small-context floor so tiny models don't over-compact.

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/general-purpose/nanobot.md:45`
> **Consolidator** (lightweight): token-budget-triggered summarization.

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/coding/openhands.md:33`
> Condenser subsystem is sophisticated — 8+ implementations: NoOp, ConversationWindow, RecentEvents, AmortizedForgetting, LLMSummarizing, LLMAttention, BrowserOutput, ObservationMasking, plus `PipelineCondenser`.

The axis would overclaim without plimsoll's own concession attached: on the delegate path,
freshness is per *item*, not per step, because the steps of one attempt reuse a session.

`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/executor.py:145`
> the steps of one attempt share one delegate session

So the difference is the closed payload, which holds on both executor paths. Per-step
freshness holds only on the in-process path.

## A plan frozen after validation, with growth gated on a dead-end ledger

*Axis 5.*

**Verdict:** established-difference

plimsoll freezes the checklist after validation, in one direction only, and gates any later
growth on what has already been ruled out.

`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/plan.py:541`
> Set ``frozen=1`` on all of the run's items (0→1 is the allowed direction).

`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/plan.py:758`
> a statement verbatim-matches a ruled-out claim (``RuledOutStatement`` — SCHEMA.md §1's dead-end ledger, read before the frontier grows);

As recorded in the plandex review, the plan is two stages with no freeze recorded at any
point: it is produced, then implemented, and re-planning is available throughout.

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/coding/plandex.md:39`
> Two stages: **Planning** (context selection + task breakdown) and **Implementation** (code per subtask).

The autogen review records re-planning as the published design rather than as a fallback, so
the review set's position is not merely the absence of a freeze but the presence of its
opposite.

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/frameworks/autogen.md:71`
> introduced progress-ledger-based planning with stall detection and re-planning, benchmark-winning at publication time.

This is a difference, and it is the minority position: freezing a plan is a constraint the
rest of the set deliberately does not take on. Stating it as a difference is not a claim that
it is better.

## Ruled-out results are first-class ledger entries that gate re-planning

*Axis 6.*

**Verdict:** established-difference

A ruled-out result in plimsoll is a record with a required field, and the run refuses to store
one without it.

`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/findings.py:78`
> A ruled-out finding without its obstruction is not a ledger entry.

`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/plan.py:724`
> The dead-end ledger: every ruled-out claim, in recorded order.

A ledger driving planning is itself prior art, and as recorded in the autogen review it is
direct prior art, so this axis survives only in its narrow form.

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/frameworks/autogen.md:71`
> **Magentic-One orchestrator** (arXiv:2411.04468, Fourney et al. 2024) introduced progress-ledger-based planning with stall detection and re-planning

What that review records is a ledger of progress: what has been done and how the plan should
change. What it does not record is a ledger of *closed ground*, read back to refuse a new item
that restates something already ruled out. That narrower mechanism is the difference; the
ledger itself is not, and axis 15 rules out the stall-detection half of the same passage.

## An explicit item state machine with claim expiry and append-only retry history

*Axis 7.*

**Verdict:** ruled-out

**hermes-agent already does it.** plimsoll's queue is a closed edge set with a typed refusal
on anything unlisted, and a third outcome for a check that could not run.

`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/queue.py:53`
> on-verify rule 1 — exit 2 "does not tick and does not fail; it routes to

As recorded, the hermes-agent review carries the same shape at the pinned commit, and more of
it in one passage: an explicit flow between named states, retry history as its own table, and
crash recovery by claim expiry with an automatic block after repeated failure.

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/general-purpose/hermes-agent.md:47`
> Tasks flow `triage → todo → scheduled → ready → running → blocked → review → done`

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/general-purpose/hermes-agent.md:47`
> `task_runs` give retry history with heartbeats and PIDs; crash recovery uses claim-expiry reclaim plus a `failure_limit` auto-block.

plimsoll's own spec does not contest this. It credits the design by name in the section
heading:

`/home/edward/Projects/scratch/comparison-subject-plimsoll/SPEC.md:341`
> ### Item states — adopted from `[Hermes]`

hermes-agent is also the freshest snapshot in the corpus at 2026-07-12, so this rule-out rests
on the least stale evidence available.

## Secrets made structurally unreachable by shadow-mounting .env to /dev/null

*Axis 8.*

**Verdict:** ruled-out

**nanoclaw already does it.** plimsoll runs a sandboxed command in a fresh namespace with the
project's `.env` masked, so the secret is not merely unread but unreachable.

`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/safety.py:104`
> Inside a fresh user+mount namespace, ``<root>/.env`` (when present) is

As recorded, the nanoclaw review carries precisely that mechanism at the pinned commit.

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/general-purpose/nanoclaw.md:103`
> `.env` shadow-mounted to `/dev/null` to prevent credential leakage.

plimsoll credits it by name rather than claiming it:

`/home/edward/Projects/scratch/comparison-subject-plimsoll/SPEC.md:945`
> **Secrets are structurally unreachable.** `[NanoClaw]` shadow-mounts `.env` to `/dev/null` inside the container

The rule-out covers the mechanism only. The separate question of what happens *by default* is
not settled by it, and three reviews record a default that does not sandbox at all.
As recorded for aider, for pi, and for hermes-agent:

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/coding/aider.md:49`
> **No sandboxing.** Shell commands execute with full user privileges after confirmation prompt.

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/coding/pi.md:50`
> **No default bash sandbox.** The built-in bash tool calls `child_process.spawn` with `detached: true` and a passthrough environment

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/general-purpose/hermes-agent.md:103`
> **Default unsandboxed local backend.** The default terminal backend still executes on the host

Those three lines are recorded here rather than promoted into their own axis, because
establishing a default-posture difference would need a census of all 23 reviews and this run
did not conduct one. Three instances is a pattern, not a census.

## Autonomy as independently configurable flags bundled into named presets

*Axis 9.*

**Verdict:** ruled-out

**plandex already does it.** plimsoll's autonomy type is five independent booleans with named
bundles over them and nothing else.

`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/presets.py:52`
> One named autonomy bundle — five independent booleans, nothing else.

The plandex review records the same structure at its pinned commit, down to the count and the
independence of the flags.

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/coding/plandex.md:39`
> Five autonomy presets (full/semi/plus/basic/none/custom) independently configure auto-continue, auto-build, auto-apply, auto-exec, auto-debug.

The same fact is in the structured data for that agent, cited here as the secondary source:

`/home/edward/Projects/scratch/comparison-subject-reviews/data/agents/plandex.yml:34`
> - Five autonomy presets (full/semi/plus/basic/none/custom)

Correction, recorded so this document does not inherit an error from its own ledger: an
earlier finding in this run concluded the passage existed *only* in the YAML and that this
axis had to depart from the convention of citing the review file. That was wrong. The review
file carries it, with the five flag names, and is the stronger citation of the two. The frozen
ledger row for this axis still says otherwise; this section supersedes it.

cline is a second instance, as recorded:

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/coding/cline.md:49`
> Granular `AutoApprovalSettings` distinguishing workspace-internal vs external, safe vs all commands.

plimsoll's own source concedes the borrowing in a module docstring:

`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/presets.py:3`
> ``[Plandex]``'s structure, adopted because it is cheap and right: the behaviours are independent booleans, and a preset is nothing but a named bundle of them.

## Declarative success checks gating task completion

*Axis 10.*

**Verdict:** ruled-out

**goose already does it.** plimsoll gates the tick on a check the item declares in advance.

`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/receipts.py:174`
> SCHEMA.md §1's gate over every ``verify_cmd`` the item owns.

As recorded, the goose review carries declarative success checks as part of its recipe format
at the pinned commit.

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/coding/goose.md:37`
> Recipes provide declarative task config with parameters, extensions, success checks.

plimsoll retracted this novelty claim itself, before this comparison was written, in a section
of its spec that reads upstream source rather than reviews:

`/home/edward/Projects/scratch/comparison-subject-plimsoll/SPEC.md:1206`
> ### Receipt-gated completion is not novel — two prior implementations

`/home/edward/Projects/scratch/comparison-subject-plimsoll/SPEC.md:1208`
> **`[Goose]` verifies completion with a shell command.**

Ruled out in the general form only. Axis 3 carries what is left: the check being run by the
harness rather than the agent, bound to a tree SHA, with a negative control.

## Checkpointing, resume and rewind of workspace state

*Axis 11.*

**Verdict:** ruled-out

**cline already does it, and more finely than plimsoll.** plimsoll's resume takes no
checkpoint argument because its granularity is the queue: one commit per checklist item.

`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/lifecycle.py:417`
> Carry on from queue state. No item or step arguments — the queue knows.

The cline review records per-step workspace snapshots, which is finer than per item; the
langgraph review records replay over stored checkpoints; and as recorded for plandex, history
can be walked backwards with reverts.

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/coding/cline.md:33`
> **Checkpoint system** uses shadow Git repos to snapshot workspace at each step — diff, compare, restore.

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/frameworks/langgraph.md:33`
> Thread IDs enable conversational memory, unique runs, and time-travel debugging via checkpoint replay.

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/coding/plandex.md:35`
> "Rewind" lets users step back through history with optional auto-revert.

plimsoll knew of the cline design and declined it, which is a design choice rather than a
capability:

`/home/edward/Projects/scratch/comparison-subject-plimsoll/SPEC.md:981`
> `[Cline]` snapshots into *shadow* git repos so checkpointing never touches real history. Noted, not adopted

plimsoll is the thinner side of this axis, not the thicker one.

## Typed and structured validation at the seams

*Axis 12.*

**Verdict:** ruled-out

**pydantic-ai already does it, and more strongly.** plimsoll's transport failures are distinct
types rather than matched strings, which is what drives its response ladder.

`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/turn.py:35`
> The prompt exceeds the model's window — §4 ladder rung 2.

The pydantic-ai review records typing lifted above runtime validation entirely, into the static
type system, and the review reports this as unique in the set.

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/frameworks/pydantic-ai.md:71`
> Pydantic AI lifts agent dependency types and output types into the type system so IDE autocomplete and mypy/pyright catch mismatches before you run the code.

microsoft-agent-framework is a second instance, as recorded:

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/frameworks/microsoft-agent-framework.md:49`
> Pydantic strict validation at all boundaries.

One narrower mechanism is not covered by this rule-out, and is not claimed as an established
difference either, because no review was read specifically against it: refusing a
*specification* whose acceptance criteria cannot fail.

`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/interpret.py:137`
> No acceptance criterion carries a command — the spec cannot fail.

Validating a payload and refusing an unfalsifiable spec are different operations. This
document records the second as untested rather than as a difference.

## Enforced iteration and cost budgets on a long-running loop

*Axis 13.*

**Verdict:** ruled-out

**swe-agent already does it.** plimsoll expresses its per-item ceiling in whichever unit the
backend actually charges in.

`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/bounds.py:238`
> The run's per-item ceiling, in the unit its backend actually charges in.

The swe-agent review records layered cost limits at its pinned commit; as recorded for
hermes-agent, iterations are bounded by a shared budget object; and the autogpt review records
cost tracking inside its execution engine.

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/coding/swe-agent.md:25`
> Cost tracking thorough: per-instance limits, total limits, call limits, thread-safe global stats.

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/general-purpose/hermes-agent.md:45`
> `run_conversation()` iterates against a default 90-iteration budget gated by a thread-safe `IterationBudget`

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/frameworks/autogpt.md:37`
> `ExecutionProcessor` consumes from RabbitMQ, resolves dependencies, validates inputs, manages credentials, tracks costs.

plimsoll is behind here rather than ahead, and says so itself. The run-level ceiling, which its
spec calls what makes an unbounded open run safe to walk away from, is read but never written:

`/home/edward/Projects/scratch/comparison-subject-plimsoll/LATER.md:176`
> **D1: the run ceiling is never set and `ceiling.alert` is never emitted.**

## Detached operation with a heartbeat and a scheduled service

*Axis 14.*

**Verdict:** ruled-out

**nanobot already does it.** plimsoll's detached run reports a three-valued liveness state in
which the failure value is never silent, and it applies the same probe to the watcher.

`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/detached.py:201`
> ``'fresh'`` / ``'stale'`` / ``'missing'`` — stale is never quiet.

`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/watcher.py:294`
> ``'fresh'`` / ``'stale'`` / ``'missing'`` — the watch-the-watcher probe.

The nanobot review records a heartbeat service and a cron service at the pinned commit; the
nanoclaw review records OS-level service management; and headless operation is recorded for
codex-cli and for gemini-cli.

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/general-purpose/nanobot.md:55`
> `HeartbeatService` (`heartbeat/service.py`) provides periodic wake-ups

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/general-purpose/nanoclaw.md:83`
> Service management: launchd on macOS (plist provided), systemd on Linux.

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/coding/codex-cli.md:65`
> **Exec mode:** Headless non-interactive mode for CI/scripting.

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/coding/gemini-cli.md:57`
> **Headless:** Triggered by piped stdin, CI, or `--prompt` flag.

Detached operation and heartbeats are prior art. Two narrower pieces are not covered by this
rule-out and are not claimed as differences, because no review was read against them
specifically: the stale-is-never-quiet tri-state, and the probe applied to the watcher itself.

## Stall detection on open-ended work

*Axis 15.*

**Verdict:** ruled-out

**autogen already does it.** plimsoll emits a stall event when a window of recent attempts
produced no result.

`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/stall.py:62`
> Emit ``stall.detected`` if the last ``window`` attempts were dry.

As recorded, the autogen review carries stall detection as a published, benchmark-winning
design at the pinned commit, and the microsoft-agent-framework review records the same
orchestrator carried forward as a shipped builder.

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/frameworks/autogen.md:71`
> introduced progress-ledger-based planning with stall detection and re-planning

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/frameworks/microsoft-agent-framework.md:37`
> `MagenticBuilder` (Magentic-One orchestrator with progress ledger and plan review)

The goose review records a near miss at a different granularity, repetition of tool calls
rather than absence of results, which is worth separating from the two above:

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/coding/goose.md:49`
> **PermissionInspector** (three-tier: AlwaysAllow, AskBefore, NeverAllow), **RepetitionInspector**.

This axis was hypothesised as an established difference before the reviews were read against
it, and moved to ruled-out on the autogen passage. Axis 20 records what did survive, which
is a gap rather than an advantage.

## A persistent memory store, and invalidation of what it holds

*Axis 16.*

**Verdict:** plimsoll-gap

plimsoll has no memory subsystem at all. Its own `LATER.md` names this the largest known gap,
and the absence was confirmed against the tree rather than taken on that file's word.

`/home/edward/Projects/scratch/comparison-subject-plimsoll/LATER.md:46`
> ## Memory invalidation is not built (SPEC.md §6) — the largest known gap

`/home/edward/Projects/scratch/comparison-subject-plimsoll/LATER.md:48`
> There is no `plimsoll/memory.py`.

The only thing in the tree implementing the freshness idea that spec section specifies is the
unrelated environment probe:

`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/environment.py:143`
> Observe the environment fresh. No cache, by design (§6).

Against that, four reviews record memory as a subsystem or as the entire product. As recorded
for hermes-agent, memory is a pluggable provider interface with eight implementations; memu's
review reports memory as the whole project; gbrain's review reports an indexed store as the
whole project; and the crewai review records scored retrieval with decay.

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/general-purpose/hermes-agent.md:41`
> `plugins/memory/` has grown to **8 providers**

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/frameworks/memu.md:3`
> A memory framework for 24/7 proactive agents — hierarchical storage with "memory as file system" paradigm, multi-modal ingestion, and tiered retrieval.

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/frameworks/gbrain.md:3`
> A personal "second brain" that indexes markdown files into Postgres + pgvector for hybrid semantic search, exposed via MCP server and CLI.

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/frameworks/crewai.md:33`
> Retrieval uses composite scoring: recency (30% default, with 30-day half-life), semantic similarity (50%), and importance (20%).

Two things are true at once here, and both belong in the record. plimsoll is behind the review
set on having a memory store at all. And none of those four reviews records the specific thing
plimsoll specified and did not build, which is invalidation: a probe carried by every volatile
entry and re-run before the entry is trusted. The gap is real; the unbuilt idea is not
obviously prior art either.

## Provider and model breadth

*Axis 17.*

**Verdict:** plimsoll-gap

plimsoll runs one route with one model alias and no provider registry.

`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/executor.py:165`
> model: str = "opus"

`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/executor.py:163`
> the CLI resolves it against whatever the subscription actually grants.

The constraint behind that is stated rather than hidden:

`/home/edward/Projects/scratch/comparison-subject-plimsoll/SPEC.md:1290`
> The harness runs on a subscription, not a metered key.

Four reviews record provider breadth as a headline capability at the pinned commits: 50 or
more for nullclaw, 46 for cline, a normalising registry for goose, and 10 or more for clio.

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/general-purpose/nullclaw.md:3`
> a static Zig binary (678KB) that boots in <2ms with 50+ providers, 19 channels, and multi-layer sandboxing.

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/coding/cline.md:3`
> The most comprehensive open-source VS Code coding agent — 46 LLM providers

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/coding/goose.md:25`
> Canonical model registry normalizes names/capabilities across providers.

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/coding/clio.md:3`
> A terminal-native AI code assistant written in pure Perl with zero CPAN dependencies — 10+ providers

nullclaw is the sharpest of the four, because the same review records it as the smallest
project in the set, so plimsoll cannot attribute its single route to a lack of room. A stated
reason for a gap explains it; it does not close it.

## A tool-extension ecosystem over an open protocol

*Axis 18.*

**Verdict:** plimsoll-gap

plimsoll's tool grants are a fixed table indexed by step. Adding a third tool means editing
that table; there is no extension path.

`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/loop.py:271`
> "PREPARE": (READ_FILE_TOOL,),

The comment above the table justifies withholding tools at one step, which is a different
question from having no extension mechanism at the other two:

`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/loop.py:268`
> COMMIT gets no tools at all: the harness makes the git commit mechanically,

The goose review records an ecosystem on the client side at the pinned commit, and the gbrain
review records a whole product published on the server side, so both halves of an open
protocol are represented in the set and plimsoll joins neither.

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/coding/goose.md:71`
> **MCP-first extension architecture** — 70+ extensions via open protocol, ahead of market.

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/frameworks/gbrain.md:3`
> exposed via MCP server and CLI

openclaw's review records extension breadth by a different route, a bundled catalogue plus a
plugin SDK, which is the same gap seen from a non-protocol angle:

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/general-purpose/openclaw.md:3`
> 109 bundled extensions, native iOS/Android/macOS apps, and a plugin SDK with enforced architecture boundaries.

Whether a closed tool set is a gap or the point is a design argument this document does not
settle. What it records is that the capability is absent.

## Structural code context: a repo map that selects what the model sees

*Axis 19.*

**Verdict:** plimsoll-gap

Nothing in plimsoll indexes the repository. A step's orientation to the codebase is prose in a
single free-text field, and the payload holds no index of any kind.

`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/loop.py:161`
> ``carry`` is the one step-specific field: repo orientation for PREPARE,

`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/loop.py:163`
> COMMIT. There is no transcript field on purpose.

The aider review records a structural map that ranks symbols and selects which ones reach the
prompt, and the review reports it as the project's most innovative element.

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/coding/aider.md:71`
> **Repo map** using tree-sitter + PageRank is genuinely innovative — selects most contextually relevant symbols for the prompt.

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/coding/aider.md:33`
> **Repo map** (`repomap.py`) uses tree-sitter to parse all files, extract tags (definitions/references), builds PageRank-weighted graph via networkx

plandex is a second instance, as recorded, though on the corpus's stalest snapshot at
2025-10-03:

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/coding/plandex.md:35`
> Tree-sitter project map for structural awareness.

This gap is the reverse face of axis 4. The closed payload that makes a step reproducible
is the same decision that leaves the step without a map, and both faces belong in the record.

## The stall signal never reaches the progress rendering

*Axis 20.*

**Verdict:** plimsoll-gap

plimsoll emits the stall signal established in axis 15, and the operator's primary progress
surface never mentions it. `LATER.md` records the gap:

`/home/edward/Projects/scratch/comparison-subject-plimsoll/LATER.md:180`
> **D4: a stalled window never reaches `progress`.** `stall.detected` is emitted, and `progress.py` contains no reference to stalls, so the operator's window on a stalled run is identical to its window on a healthy one.

That entry overstates its own gap, and checking it against the tree rather than trusting it is
what caught this. The two windows are not identical, because the watcher does alert on the
event:

`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/watcher.py:167`
> elif etype == "stall.detected":

So the accurate statement is narrower than plimsoll's own: of two operator surfaces, one
carries the signal and one is stall-blind. The unwired surface is the one that deliberately
refuses to show a completion percentage on an open run, which makes a stall harder to infer
from what it does show:

`/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/progress.py:348`
> the denominator is invented by the thing being measured (SPEC §7).

The microsoft-agent-framework review records a single developer surface at the pinned commit
carrying the workflow's own signals, which is the contrast: one surface that is wired, against
plimsoll's two of which one is not.

`/home/edward/Projects/scratch/comparison-subject-reviews/reviews/frameworks/microsoft-agent-framework.md:41`
> **DevUI** (`devui` package): interactive developer interface with directory-based agent discovery

This is the weakest gap of the five, and it is recorded at its real size: a signal that exists,
reaches one consumer, and does not reach the other.
