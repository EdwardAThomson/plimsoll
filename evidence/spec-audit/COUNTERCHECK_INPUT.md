# Counter-check input

Every mention in the pinned `SPEC.md` and `SCHEMA.md` of the subject
matter of each recorded divergence, produced by `counter_search.py`.
One section per D-id. The clause a D-block already quotes will appear
here too; what matters is the *other* lines, each of which has to be
read before the divergence can be confirmed.

Subject: `/home/edward/Projects/scratch/spec-audit-subject` at pinned commit `fef5457`.

## D1 — run ceiling never set; ceiling.alert never emitted

### SPEC.md — 12 mention(s)

- `SPEC.md:31` not one of them. A spend ceiling **alerts and keeps working** (§5) — decided
- `SPEC.md:699` ### The run ceiling alerts; it does not stop
- `SPEC.md:707` | **run ceiling** | alerts loudly in `progress` and the event stream; **the run continues** |
- `SPEC.md:709` Defaults, changeable per run: **$50 for an open run**; **3× the running median
- `SPEC.md:714` **Where dollars are not the currency, the ceiling is not dollars.** A CLI
- `SPEC.md:716` reports cost that means nothing about what the run is spending. The ceiling is
- `SPEC.md:719` | backend | ceiling unit |
- `SPEC.md:724` The mechanism is unchanged — alert at each multiple, never stop — only the
- `SPEC.md:725` counter differs. This matters because the ceiling is what makes an unbounded
- `SPEC.md:726` open run safe to walk away from (§1), and a dollar ceiling that can never trip
- `SPEC.md:728` run, **stall detection (§3) becomes the primary signal**, not the ceiling.
- `SPEC.md:730` The alert repeats at each multiple of the ceiling rather than firing once. A

### SCHEMA.md — 5 mention(s)

- `SCHEMA.md:37` ceiling_unit  TEXT CHECK (ceiling_unit IN ('usd','hours','iterations')),
- `SCHEMA.md:38` ceiling_value REAL,                    -- alerts at each multiple; never stops
- `SCHEMA.md:153` `cost_usd` is nullable and stays NULL on CLI/subscription backends. The ceiling
- `SCHEMA.md:326` | `run.started` | mode, preset, model, backend, executor, ceiling | first thing written |
- `SCHEMA.md:340` | `ceiling.alert` | unit, value, multiple | at each multiple, not once |

_D1 total mentions across both documents: 17_

## D2 — max_step_cost specified but absent

### SPEC.md — 7 mention(s)

- `SPEC.md:34` not know and the operator does. Per-*item* cost caps still abort the item; that
- `SPEC.md:399` cost cap by default (§1), so an item cycling between blocked and ready is a loop
- `SPEC.md:487` **Iteration budget**, not just cost cap — `[Hermes]` uses a 90-iteration shared
- `SPEC.md:499` Cost caps are relative, per §5: `max_step_cost` trips at 4× the running median
- `SPEC.md:1272` unattended run with no cost cap, that is a loop that bills forever and looks
- `SPEC.md:1328` | per-step model tiering | §5 |
- `SPEC.md:1362` **Scope containment replaces the step bounds.** Losing per-step tool limits

### SCHEMA.md — 2 mention(s)

- `SCHEMA.md:52` per-step model tiering all mean different things on the two paths — so the
- `SCHEMA.md:345` | `loop.heartbeat` | pid | loop liveness, at startup and every control poll — including the per-step hook inside a long item. A stale beat means **dead, not quiet** |

_D2 total mentions across both documents: 9_

## D3 — no startup check that a cap sits above the observed median

### SPEC.md — 6 mention(s)

- `SPEC.md:502` observed median is a configuration error and the harness says so at startup
- `SPEC.md:681` - **Caps default relative to observed cost**, not absolute. The harness knows
- `SPEC.md:682` the running median; a cap set below it is a configuration error and should say
- `SPEC.md:683` so at startup.
- `SPEC.md:712` observed cost is a configuration error and the harness says so at startup.
- `SPEC.md:854` harness warns about at startup. A frozen run is the worst failure shape

### SCHEMA.md — 1 mention(s)

- `SCHEMA.md:345` | `loop.heartbeat` | pid | loop liveness, at startup and every control poll — including the per-step hook inside a long item. A stale beat means **dead, not quiet** |

_D3 total mentions across both documents: 7_

## D4 — a stalled window never reaches progress

### SPEC.md — 18 mention(s)

- `SPEC.md:436` ### Stall detection, not stall stopping
- `SPEC.md:442` - nothing established, no approach ruled out, frontier not narrowed → **stalled**
- `SPEC.md:443` - the same obstruction hit from a third angle → **circling**
- `SPEC.md:445` A stalled window is written to `progress` and the event stream in the loudest
- `SPEC.md:447` "three stalled windows and $400" means keep going or stop is a judgement about
- `SPEC.md:451` stall detection exists at all, and why a silent run is the one unacceptable
- `SPEC.md:728` run, **stall detection (§3) becomes the primary signal**, not the ceiling.
- `SPEC.md:746` architecture — write once, cite often) and *volatile* (what is installed, what
- `SPEC.md:779` - windows since anything was last established — the stall signal
- `SPEC.md:801` `FAIL` · `STALL` · `BLOCKED(sticky)` · `ENDED` · **`SILENT`**
- `SPEC.md:941` - **The `pre-push` hook remains, as defence in depth.** Already installed as
- `SPEC.md:954` *"The environment doesn't have Python installed — that's fine. The changes
- `SPEC.md:1068` installed
- `SPEC.md:1159` 7. ~~**Are receipts and stall detection novel?**~~ **Half answered — receipts
- `SPEC.md:1236` ### Stall detection: still not found, and the near miss
- `SPEC.md:1239` *stall* is I/O — a stream with no bytes (`goose-providers/src/ollama.rs`), a
- `SPEC.md:1249` So of the two, stall detection survives as genuinely absent from the set.
- `SPEC.md:1281` require a negative control**, and **stall detection on open-ended work**.

### SCHEMA.md — 1 mention(s)

- `SCHEMA.md:339` | `stall.detected` | window, items_since_result, tried | §3's stall signal |

_D4 total mentions across both documents: 19_

## D5 — LATER.md has no writer

### SPEC.md — 4 mention(s)

- `SPEC.md:242` spec. New ideas go to `LATER.md` (§7) and the run continues. An agent that can
- `SPEC.md:248` work demands, and `LATER.md` is used for genuine scope creep rather than for
- `SPEC.md:896` | `LATER.md` | what was in scope creep's way | loop, when work is not traceable to the spec |
- `SPEC.md:916` `LATER.md` is the scope tripwire: anything the loop wants to build that is not

### SCHEMA.md — 0 mention(s)


_D5 total mentions across both documents: 4_

## D6 — BLOCKED.md never written on exit 2 or attempt exhaustion

### SPEC.md — 13 mention(s)

- `SPEC.md:343` An earlier draft made `BLOCKED.md` do two jobs: tell the operator what is owed,
- `SPEC.md:404` `verify` that returned exit 2, and collapsing them is how a harness reports a
- `SPEC.md:407` `BLOCKED.md` becomes a **rendering** of everything in `blocked`, not the source
- `SPEC.md:469` 3. Is anything in `BLOCKED.md` already discharged, or blocked and unrecorded?
- `SPEC.md:479` it raises that in `BLOCKED.md` — the same channel as any other thing the run
- `SPEC.md:496` | attempts per item | 2, then `BLOCKED.md` | fractal had no bound here |
- `SPEC.md:542` 1. **Exit 2 means "preconditions unmet, nothing asserted"** — neither pass nor
- `SPEC.md:545` `BLOCKED.md` with what is owed.
- `SPEC.md:887` Fractal's `BLOCKED.md` is on the assessment's steal-verbatim list and is better
- `SPEC.md:895` | `BLOCKED.md` | what needs a human, and why | harness, on exit 2 or attempt exhaustion |
- `SPEC.md:911` `BLOCKED.md` distinguishes **blocked by the machine** (a capability this box
- `SPEC.md:912` lacks) from **blocked by design** (the operator's decision). Each entry records
- `SPEC.md:957` a missing one is **exit 2, blocked, not a pass**. This repo's own Phase 1a run

### SCHEMA.md — 1 mention(s)

- `SCHEMA.md:350` not just a count, because the audit's `BLOCKED.md` append is uncommitted until

_D6 total mentions across both documents: 14_

## D7 — DEVLOG.md written without the provenance stamp

### SPEC.md — 13 mention(s)

- `SPEC.md:61` provenance.
- `SPEC.md:63` **Provenance is stamped, not guessed.** Every file the harness generates carries
- `SPEC.md:64` a marker in frontmatter. Unstamped means human-authored.
- `SPEC.md:66` | provenance | the loop may |
- `SPEC.md:68` | human-authored (unstamped) | **read only** — never edit, never overwrite |
- `SPEC.md:69` | harness-generated (stamped, prior run) | regenerate, but diff against the old version and record what changed |
- `SPEC.md:424` - an item in `running` holds a claim with a heartbeat timestamp
- `SPEC.md:461` appears in `DEVLOG.md`. This is a `grep`, not a model call, and it makes the log
- `SPEC.md:467` 1. Does `DEVLOG.md` reflect what the diffs actually did?
- `SPEC.md:477` and it cannot retro-edit `DEVLOG.md` into looking better than the run was. It
- `SPEC.md:812` is a cron line comparing a timestamp.
- `SPEC.md:897` | `DEVLOG.md` | what happened, dated | loop, per iteration |
- `SPEC.md:921` `DEVLOG.md` carries the dated narrative and **nothing else**. §6's memory index

### SCHEMA.md — 9 mention(s)

- `SCHEMA.md:224` ### Provenance stamp — how SURVEY tells generated from human
- `SCHEMA.md:226` Every file the harness writes begins with YAML frontmatter:
- `SCHEMA.md:234` regenerable: true
- `SCHEMA.md:238` **No stamp means human-authored, which means read-only** (§1). This is the
- `SCHEMA.md:239` whole mechanism, and it fails safe: an unparseable or absent stamp is treated as
- `SCHEMA.md:244` Stamp, then these sections, in order. PLAN parses `## Goal` and
- `SCHEMA.md:264` harness: { generated_by: build-harness/0.1, run_id: r_9f3c1a7b22de, regenerable: false }
- `SCHEMA.md:301` Renderings of their tables, regenerated whole. Never hand-edited by the loop —
- `SCHEMA.md:354` with no backend to call, the audit degrades to the per-window `DEVLOG.md` grep

_D7 total mentions across both documents: 22_

## D8 — assumption table has no writer; ASSUMPTIONS.md rendered from memory

### SPEC.md — 11 mention(s)

- `SPEC.md:86` scope*. Reconcilable conflicts go to `ASSUMPTIONS.md`. Irreconcilable ones —
- `SPEC.md:98` decision made and logged to `ASSUMPTIONS.md`. An item that needs a fact goes and
- `SPEC.md:118` | `auto-decide` | ambiguity halts instead of writing to `ASSUMPTIONS.md` |
- `SPEC.md:214` SURVEY ─┘            ASSUMPTIONS.md
- `SPEC.md:257` `ASSUMPTIONS.md` as an acknowledged gap. This is §3's receipt rule pushed up one
- `SPEC.md:270` `ASSUMPTIONS.md` with the alternative that was rejected. This is the artifact
- `SPEC.md:334` `SPEC.md` and `ASSUMPTIONS.md`; PLAN writes the checklist; the harness freezes
- `SPEC.md:458` `ASSUMPTIONS.md` has lost most of what made it reviewable.
- `SPEC.md:468` 2. Did any item make an interpretive choice that never reached `ASSUMPTIONS.md`?
- `SPEC.md:894` | `ASSUMPTIONS.md` | what it decided the prompt meant | loop, at INTERPRET, once |
- `SPEC.md:905` `ASSUMPTIONS.md` matters most when the operator supplied one prompt and left. It

### SCHEMA.md — 5 mention(s)

- `SCHEMA.md:201` CREATE TABLE assumption (                -- ASSUMPTIONS.md is a rendering
- `SCHEMA.md:208` reversal_cost TEXT NOT NULL CHECK (reversal_cost IN ('cheap','moderate','expensive')),
- `SCHEMA.md:257` goes to `assumption` as an acknowledged gap. A spec whose acceptance criteria
- `SCHEMA.md:299` ### `ASSUMPTIONS.md` and `FINDINGS.md`
- `SCHEMA.md:338` | `assumption.recorded` | ambiguity, choice, reversal_cost | a decision was made for you |

_D8 total mentions across both documents: 16_

## D9 — declared transport seam unused; harness drives the provider

### SPEC.md — 26 mention(s)

- `SPEC.md:635` ### Surviving the provider, not just the process
- `SPEC.md:654` django-10914, its curl-subprocess SSE transport died, and its retry restarted
- `SPEC.md:661` **Transport failures must not consume item attempts.** §3 allows two attempts
- `SPEC.md:663` model ever having tried it. Count transport retries separately, and surface them
- `SPEC.md:667` §12 makes this cheap: `llm-backends`' `openrouter:<upstream-id>` passthrough
- `SPEC.md:1026` - **`[Pi]`'s faux provider** — a deterministic fake model for tool-use tests. Any
- `SPEC.md:1044` - a provider abstraction layer — one provider until a second is needed;
- `SPEC.md:1057` ## 12. Transport: `llm-backends`, and the agent layer above it
- `SPEC.md:1059` **Decision: `~/Projects/llm-backends` is the transport layer. The harness does
- `SPEC.md:1060` not touch provider handling.**
- `SPEC.md:1081` Verified by inspection, not assumed — `llm_backends/` contains no `tools=`,
- `SPEC.md:1093` # transport (existing, untouched)
- `SPEC.md:1094` from llm_backends import resolve_model
- `SPEC.md:1095` from llm_backends.multi_provider_llm import send_prompt_meta
- `SPEC.md:1104` Everything below it stays `llm-backends`' problem.
- `SPEC.md:1108` **In the harness, not in `llm-backends`.** That package serves the wider
- `SPEC.md:1123` - **`multi_provider_llm.py` is 959 lines.** Every god-file in the review set
- `SPEC.md:1140` `llm-backends` is already Python. A distributable binary was the only
- `SPEC.md:1149` 5. ~~**Is one provider a mistake?**~~ **Resolved (§12).** `llm-backends` is the
- `SPEC.md:1150` transport. Its `openrouter:<upstream-id>` passthrough routes any model with
- `SPEC.md:1239` *stall* is I/O — a stream with no bytes (`goose-providers/src/ollama.rs`), a
- `SPEC.md:1297` §12 put tool calling in the harness over `llm-backends`' transport. That works
- `SPEC.md:1308` | executor | tool loop owner | transport |
- `SPEC.md:1329` | the transport response ladder | §4 |
- `SPEC.md:1359` `llm-backends`' wrapper throws it away, so `DelegateExecutor` parses the JSON
- `SPEC.md:1374` a change of transport. The subscription constraint produced a better

### SCHEMA.md — 5 mention(s)

- `SCHEMA.md:33` backend       TEXT NOT NULL,           -- llm-backends id
- `SCHEMA.md:51` are not comparable across executors** — step counts, transport retries and
- `SCHEMA.md:143` transport_retries INTEGER NOT NULL DEFAULT 0,
- `SCHEMA.md:148` `transport_retries` is separate from `seq` deliberately. A rate limit must never
- `SCHEMA.md:341` | `transport.retry` | condition, action, model_before, model_after | rate limit, overflow, failover |

_D9 total mentions across both documents: 31_

## D10 — transport retries counted but never surfaced in progress

### SPEC.md — 2 mention(s)

- `SPEC.md:428` - the worktree is reset to the last item commit before it is retried, since a
- `SPEC.md:663` model ever having tried it. Count transport retries separately, and surface them

### SCHEMA.md — 3 mention(s)

- `SCHEMA.md:51` are not comparable across executors** — step counts, transport retries and
- `SCHEMA.md:143` transport_retries INTEGER NOT NULL DEFAULT 0,
- `SCHEMA.md:148` `transport_retries` is separate from `seq` deliberately. A rate limit must never

_D10 total mentions across both documents: 5_

## D11 — read_file tool returns .env verbatim past the sandbox

### SPEC.md — 13 mention(s)

- `SPEC.md:143` | end state | definable up front | unknown, possibly unreachable |
- `SPEC.md:293` a credential, a purchase, or a physical action — and a run that generates
- `SPEC.md:381` credential — must not silently auto-recover, or the handoff is lost. Hermes
- `SPEC.md:603` LLMSummarizing, LLMAttention, ObservationMasking, PipelineCondenser…), plus
- `SPEC.md:650` | auth failure | rotate credential; if none left, `blocked` with the reason |
- `SPEC.md:932` serves unreachable objects by SHA.
- `SPEC.md:945` - **Secrets are structurally unreachable.** `[NanoClaw]` shadow-mounts `.env` to
- `SPEC.md:949` - **The sandbox must contain the target project's toolchain.** Measured
- `SPEC.md:959` - **Sandbox by default.** Recurring red flag across the reviews — `[Aider]`,
- `SPEC.md:960` `[Pi]`, `[Hermes]` and `[OpenClaw]` all execute unsandboxed by default.
- `SPEC.md:1000` ### The stronger rule: the agent never holds a credential that authenticates as you
- `SPEC.md:1009` merely that the agent *should not use* a credential, but that the credential
- `SPEC.md:1018` A useful test for any credential before a run: *if the loop went haywire, what

### SCHEMA.md — 0 mention(s)


_D11 total mentions across both documents: 13_

## D12 — no memory store at all

### SPEC.md — 13 mention(s)

- `SPEC.md:346` a durable SQLite work queue — `triage → todo → scheduled → ready → running →
- `SPEC.md:684` - **Tiered models per step.** `[Codex CLI]` runs a two-phase memory pipeline —
- `SPEC.md:739` ## 6. Memory
- `SPEC.md:741` Fractal's memory compounded well and invalidated never. It wrote *"Do not
- `SPEC.md:745` - **Two classes, stored separately.** *Durable* (decisions, conventions,
- `SPEC.md:746` architecture — write once, cite often) and *volatile* (what is installed, what
- `SPEC.md:747` is reachable, what is running). Volatile entries carry a probe command and are
- `SPEC.md:749` - **Hierarchy**, from `[Gemini CLI]`: global / project / run scoped, most
- `SPEC.md:753` - Avoid `[CrewAI]`-style LLM-inferred memory scoring for now. Composite recency /
- `SPEC.md:865` Four verbs, and the queue (§3) is what makes them nearly free — the durable item
- `SPEC.md:921` `DEVLOG.md` carries the dated narrative and **nothing else**. §6's memory index
- `SPEC.md:923` loaded never. Fractal separated these correctly and it is why its memory stayed
- `SPEC.md:1047` - vector memory, RAG over the repo, semantic search

### SCHEMA.md — 3 mention(s)

- `SCHEMA.md:17` same; the durable queue is also what makes `resume` nearly free (§7).
- `SCHEMA.md:254` | `## Environment` | volatile facts, each with the probe that re-derives it (§6) |
- `SCHEMA.md:352` **The stream is the durable record; the file is a rendering that can be lost.**

_D12 total mentions across both documents: 16_

## D13 — negative controls optional, so an unfalsifiable verify still ticks

### SPEC.md — 11 mention(s)

- `SPEC.md:264` with no one to notice. §10's negative controls stop being good practice and
- `SPEC.md:265` become the load-bearing check: every `verify` ships a deliberately broken input
- `SPEC.md:551` 3. **A verification that has never failed is not evidence.** Every `verify`
- `SPEC.md:552` command ships with a deliberately broken input proving it can fail, and the
- `SPEC.md:553` receipt records that it did. This is §10's negative control, enforced at tick
- `SPEC.md:573` the toolchain finding (§8), and it is what a negative control catches: a fix
- `SPEC.md:1031` - **Negative controls.** The node itself landed on this: a check that has never
- `SPEC.md:1032` failed is not evidence. Every verification gets a deliberately broken input
- `SPEC.md:1218` hash, an assertion count, and a paired negative control. Goose asks *did the
- `SPEC.md:1281` require a negative control**, and **stall detection on open-ended work**.
- `SPEC.md:1338` outside the delegate, binding the result to a tree SHA with a negative control.

### SCHEMA.md — 5 mention(s)

- `SCHEMA.md:120` negative_control TEXT,                 -- must exit non-zero; NULL = not yet built
- `SCHEMA.md:168` negative_control_exit INTEGER,         -- non-zero = the control proved it can fail
- `SCHEMA.md:175` SHA, and — where a negative control is defined — `negative_control_exit <> 0`.
- `SCHEMA.md:178` the receipt is stale, so the tick is not carried. This and the negative control
- `SCHEMA.md:277` negative_control: "python -m pytest tests/test_turn_broken.py -q"

_D13 total mentions across both documents: 16_

## D14 — delegate passes --resume between steps

### SPEC.md — 28 mention(s)

- `SPEC.md:433` Resume granularity stays per-item (§13 Q4); the claim is what makes per-item
- `SPEC.md:434` resume survive an unclean exit rather than only a clean one.
- `SPEC.md:592` Fractal shares one session across all ten steps (`claude -p --resume`), so
- `SPEC.md:617` resumes confidently on the wrong item. Pin, and exempt from condensing:
- `SPEC.md:653` **A retry resumes; it never restarts.** `[NullClaw]` completed a correct edit on
- `SPEC.md:715` backend on a subscription (`claude -p`, and §12's three CLI backends generally)
- `SPEC.md:858` commits plus claim expiry (§3) make a restarted run resume correctly; what is
- `SPEC.md:862` ### Lifecycle: stop, pause, resume
- `SPEC.md:866` state *is* the resume mechanism, so none of this needs a separate checkpoint
- `SPEC.md:873` | `resume` | reclaim from queue state and carry on. No arguments — the queue knows. |
- `SPEC.md:879` a state no resume path reasoned about — which is why `pause` releases its claim
- `SPEC.md:882` Resume granularity stays per-item (§13 Q4). `[LangGraph]`-style time-travel to
- `SPEC.md:972` - **Checkpointing.** A run that dies at item 14 resumes from item 13's commit.
- `SPEC.md:1146` 4. **Resume granularity.** Per-item is simple. `[LangGraph]`'s checkpoint +
- `SPEC.md:1311` | `DelegateExecutor` | `claude -p` | subscription |
- `SPEC.md:1320` These are conceded while `DelegateExecutor` is in use. They are not deleted
- `SPEC.md:1325` | fresh session per **step** — per-*item* freshness survives (`claude -p` without `--resume`) | §4 |
- `SPEC.md:1328` | per-step model tiering | §5 |
- `SPEC.md:1338` outside the delegate, binding the result to a tree SHA with a negative control.
- `SPEC.md:1339` The delegate's report of success was never evidence and still is not. With
- `SPEC.md:1350` (`emit_spec`, `emit_checklist`), so both need a `Backend` the delegate path does
- `SPEC.md:1351` not otherwise have. `DelegateBackend` asks `claude -p` for the call's arguments
- `SPEC.md:1354` malformed arguments. Without it the delegate path can build items but cannot
- `SPEC.md:1357` **Usage must be parsed, not inherited.** `claude -p --output-format json`
- `SPEC.md:1359` `llm-backends`' wrapper throws it away, so `DelegateExecutor` parses the JSON
- `SPEC.md:1362` **Scope containment replaces the step bounds.** Losing per-step tool limits
- `SPEC.md:1363` means the delegate can touch anything in the worktree. After each item the
- `SPEC.md:1371` delegate to `claude -p` on the same model, differing only in the discipline

### SCHEMA.md — 5 mention(s)

- `SCHEMA.md:17` same; the durable queue is also what makes `resume` nearly free (§7).
- `SCHEMA.md:36` CHECK (executor IN ('loop','delegate')),
- `SCHEMA.md:50` machine, `delegate` hands the interior to `claude -p` (§16). **A run's numbers
- `SCHEMA.md:52` per-step model tiering all mean different things on the two paths — so the
- `SCHEMA.md:345` | `loop.heartbeat` | pid | loop liveness, at startup and every control poll — including the per-step hook inside a long item. A stale beat means **dead, not quiet** |

_D14 total mentions across both documents: 33_

## D15 — loop.py has no line budget and is the god-file §11 forbids

### SPEC.md — 13 mention(s)

- `SPEC.md:49` now in maintenance mode; `[Cline]`'s Task god-file is 3,400 lines. Fan-out earns
- `SPEC.md:154` immutable for the life of the run. Sub-problems can be added, split and
- `SPEC.md:275` to catch invented scope in a spec line than in 400 lines of committed code.
- `SPEC.md:378` **`blocked` splits in two, from `[Hermes]` `_has_sticky_block` (#28712).** A
- `SPEC.md:578` completion prose. The split is worth keeping: a failed `verify` blocks the tick;
- `SPEC.md:1050` **The recurring red flag across nearly every review is the god-file** — 7,961
- `SPEC.md:1051` lines in `[Codex CLI]`, 3,400 in `[Cline]`, 2,470 in `[Goose]`, 21k in
- `SPEC.md:1053` a hard line limit and split when it is hit.
- `SPEC.md:1123` - **`multi_provider_llm.py` is 959 lines.** Every god-file in the review set
- `SPEC.md:1168` 1. Read `mini-SWE-agent` (~100 lines, built for SWE-bench) — the leaderboard plan
- `SPEC.md:1233` the advisory/blocking split is a good idea worth copying: not everything
- `SPEC.md:1258` these. Split it: `blocked(sticky)` never self-clears, `blocked(dependency)`
- `SPEC.md:1313` This is the split §12 already anticipated when it cited `LLM-Remote-Runner`'s

### SCHEMA.md — 0 mention(s)


_D15 total mentions across both documents: 13_

