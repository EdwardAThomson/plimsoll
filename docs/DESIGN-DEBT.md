# DESIGN-DEBT.md — where plimsoll stands against the reviewed agents, axis by axis

One section per gap axis established by comparison run `r_f6dca96683df`. The
axes and their order are the twenty rows of
`/home/edward/Projects/scratch/comparison/LEDGER-ROWS.md`, taken in ledger file
order; the verdicts are `COMPARISON.md`'s in that same directory, which files
six axes as established differences, nine as ruled out and five as plimsoll
gaps. The underlying evidence about each reviewed agent is the review under
`/home/edward/Projects/agent-reviews`.

"Gap axis" is used here in the ledger's broad sense: every axis on which the
comparison drew a line between plimsoll and the review set, not only the five it
scored as outright plimsoll gaps. An established difference is not a clean bill
of health, and each of those sections says what the mechanism does not yet cover
rather than claiming there is nothing to pay.

Each section carries an HTML axis marker holding the axis title verbatim from
the ledger, then four parts under fixed labels: what plimsoll does today, who
does better, what a fix would need, and what it would cost.

**Every claim about a reviewed agent is a claim about what that review recorded
at its pinned commit, never an assertion about current upstream code.** The
reviews are read from `/home/edward/Projects/agent-reviews`, which is
byte-identical outside `.git/` to the read-only reviews tree the comparison
pinned, so the review line numbers carry over unchanged.

**Every plimsoll line number below was re-read in this tree, not copied from the
ledger.** The comparison pinned plimsoll at `7085874` and several of its
plimsoll citations have since drifted off the passage they were recorded for;
where that happened the section cites the line that carries the passage here and
says so. Every cited line is quoted back verbatim, so each claim rests on
printed evidence rather than on recall.

> **Correction, 2026-08-02.** That paragraph was true when it was written and is
> now false, and the tree moved rather than the document. Re-checked today at
> `119419b` by mechanically parsing every `path:line` in this file that is
> followed by an indented quote of the cited line, and comparing the quote
> against the line: **43 such citations, of which 12 still resolve, 16 have moved
> within the same file, and 15 no longer exist in the file cited.**
>
> Almost all of it is one commit. Thirteen of the fifteen were citations into
> `loop.py`, and `926f5ce`, "Merge fix/loop-split: D15, 2,123 lines to 583
> across eight modules", moved twelve of those into the modules that now hold
> them: the payload constructor to `plimsoll/payload.py:454`, the verify runner
> to `plimsoll/verify.py:84`, the step tool table to
> `plimsoll/step_tools.py:52`, the tool dispatch to `plimsoll/step.py:250`, the
> `--allow-empty` commit to `plimsoll/repo.py:320`. `plan.py` grew and carried
> four citations with it, so the ruled-out axis's `plan.py:779`, `:856`, `:218`
> and `:594` are now `:1533`, `:1613`, `:370` and `:1127`.
>
> Three are genuine supersessions rather than moves, and those are the ones a
> reader should care about. `loop.py:785`'s `message = f"{item_id}: {statement}"`
> was replaced by `repo.commit_subject` (`f2b7c9c`), which is the axis's own
> mechanism changing under it. `safety.py:107` and `:114`'s hardcoded
> `env_file = shlex.quote(str(root / ".env"))` was generalised into
> `MASKED_FILENAMES` and a loop over it (`plimsoll/safety.py:57`, `:158-159`),
> so the shadow-mount axis now describes something narrower than the code does.
>
> **No quoted passage was found to be misquoted, and no verdict here depends on
> a line number.** The quotes are the evidence and they all still exist
> somewhere; what has expired is the coordinate. Nothing above or below is
> rewritten, because a citation that was accurate on the day it was checked is a
> record of that day. Re-derive before relying on a number, and read the quote
> rather than the line.

## Provenance-stamped generated documents

<!-- axis: Provenance-stamped generated documents; an unstamped file is human-authored and read-only -->

*Ledger verdict: established-difference. On this axis plimsoll is ahead of the
review set, so the debt is not a missing capability but the narrowness of what
the mechanism protects.*

**What plimsoll does today**

Every document INTERPRET generates carries a provenance stamp, and the absence
of a stamp on an existing target is a refusal at the write path rather than a
warning. The guard is a named exception, declared at `plimsoll/interpret.py:141`:

    class RefusingHumanOverwrite(InterpretError):

and raised from a single choke point that every create and extend path funnels
through. The test is the stamp parser, not a filename convention or an ignore
list; `plimsoll/interpret.py:339` reads:

    if path.exists() and parse_stamp(path.read_text(encoding="utf-8")) is None:

and the refusal message at `plimsoll/interpret.py:341` states the rule it is
enforcing in the text it raises:

    f"{path} exists without a valid provenance stamp — human-authored, read-only"

The reading is: a file that exists and does not round-trip `survey.parse_stamp`
was written by a human, and the harness may not overwrite a human's file. The
module docstring commits to this as a fail-safe rather than a check, so the
default on any unrecognised file is refusal.

**Who does better**

Nobody in the review set, on this specific mechanism, which is why the ledger
files it as an established difference rather than a gap. The sharpest contrast
is the nanobot review at
`/home/edward/Projects/agent-reviews/reviews/general-purpose/nanobot.md:47`:

> **Dream** (heavyweight, two-phase): Phase 1 asks LLM to analyze unprocessed history against current files. Phase 2 delegates to `AgentRunner` with read/edit tools to make surgical edits to MEMORY.md, SOUL.md, USER.md. Scheduled via cron (default every 2 hours), advances separate `dream_cursor`, auto-commits via `GitStore` (dulwich-based).

That is a scheduled, unattended, model-driven editor pointed at exactly the
class of file a user is most likely to have written by hand, committing its own
output, with no authorship test recorded anywhere in the review. The review
records no stamp, no ownership marker and no refusal path, so a hand-edited
MEMORY.md and a Dream-generated one are indistinguishable to the next cycle.

**What a fix would need**

The debt here is coverage, not design. The stamp guard sits on INTERPRET's
write path only, so it protects the documents INTERPRET derives and nothing
else. Closing it would mean, in rough order of cost:

1. Lifting `_refuse_if_human` out of `interpret` into a single writer seam that
   every harness-side file write goes through, so the rule is a property of
   "the harness wrote a file" rather than of one step.
2. Deciding what the stamp means for a file the harness created and a human has
   since edited. Today a hand-edit that leaves the stamp intact is invisible,
   and one that strips it converts the file to read-only forever. Neither is
   obviously right, and a content hash in the stamp would distinguish them.
3. Extending the same test to the delegate path, where the executor owns the
   tool loop and can write files the harness never routes through `interpret`.
   That is the real hole: the guard is bypassable by the executor plimsoll
   actually ships with.

**What it would cost**

Item 1 is cheap and mostly mechanical: one new module, one call site per
writer, no schema change, and the existing refusal tests move with it. Item 2
is a stamp format change, so it touches SCHEMA.md §2, `render_stamp`,
`survey.parse_stamp` and every fixture that carries a stamp, and it needs a
migration decision for stamps already written. Item 3 is the expensive one and
may not be worth paying: the delegate route deliberately concedes the tool loop
(SPEC.md §16), so the only enforcement points left are the worktree boundary
and the harness-side verify, which means the honest fix is a post-step audit
that flags unstamped modifications rather than a pre-write refusal. Call it
half a day for 1, a day for 2, and a design decision rather than an estimate
for 3.

## Agent commits carry a distinct unsigned identity and a mechanically derived subject

<!-- axis: Agent commits carry a distinct unsigned identity and a mechanically derived subject -->

*Ledger verdict: established-difference. plimsoll is ahead of the review set
here, so the debt is the narrowness of what the mechanism buys, not a missing
capability.*

**What plimsoll does today**

The commit subject is computed, never asked for. `plimsoll/loop.py:777` states
the rule in the docstring of the function that makes every agent commit:

    """The mechanical commit: subject cites the item id, never model-chosen.

and `plimsoll/loop.py:785` is the whole of the derivation:

    message = f"{item_id}: {statement}"

> **Amendment, 2026-08-02.** That line no longer exists, as of `cd2e5f2`. The
> derivation lives in `repo.commit_subject` and the quotable lines are
> `return f"{item_id}: {statement}", False` (the whole statement, when it fits)
> and `return f"{item_id}: {cut}…", True` (a first clause, or a word-boundary
> clip). The axis's argument is untouched: both halves are still fixed data the
> harness holds and no model output reaches the subject. What changed is why
> the formatting had to. Item 1 of run `r_bf597934b31e` committed a subject of
> roughly 500 characters, the whole item statement on line one, which defeats
> `git log --oneline` and every tool that assumes a short subject. So
> "mechanically derived" and "readable" turned out to be independent
> properties, and this axis had only ever claimed the first.

Both halves are fixed data the harness already holds. No model output reaches
the subject line, so a commit log read months later is a checklist index rather
than a transcript of what a model felt like calling its work.

The identity is separate and deliberately unsigned. `plimsoll/loop.py:657`
pins the name:

    HARNESS_AUTHOR_NAME = "plimsoll"

with author and committer both set from it, and `plimsoll/loop.py:796` forces
signing off at the call:

    root, "commit", "--allow-empty", "--no-gpg-sign", "-m", message,

The `--no-gpg-sign` beats a `commit.gpgsign=true` the operator has set, so the
policy does not depend on the operator's config being cooperative. `SPEC.md:994`
records the reasoning as a table row:

    | agent, per item, on its own branch | distinct (`plimsoll <noreply>`) | **no** |

The argument is that a signature on machine output asserts something false, so
the signature moves to the human merge, which is where a person actually made a
decision.

**Who does better**

Nobody in the review set, on this mechanism, which is why the ledger files it
as an established difference. The aider review records the opposite choice made
deliberately and shipped, at
`/home/edward/Projects/agent-reviews/reviews/coding/aider.md:33`:

    Git integration is deep and central (`repo.py`). Auto-commits every LLM change with AI-generated conventional commit messages, tracks hashes for undo. **Repo map** (`repomap.py`) uses tree-sitter to parse all files, extract tags (definitions/references), builds PageRank-weighted graph via networkx, produces compact map of most relevant symbols, cached in SQLite via diskcache. Chat history summarized when large using weak model in background thread. Session history persisted to markdown.

The plandex review goes further: message authorship is its own model role in a
nine-role assignment, at
`/home/edward/Projects/agent-reviews/reviews/coding/plandex.md:27`:

    12+ providers: OpenAI, Anthropic, Google AI Studio, Google Vertex, Azure, Bedrock, DeepSeek, Perplexity, Ollama, OpenRouter, custom. Non-OpenAI/OpenRouter routed through LiteLLM sidecar. Sophisticated "model pack" system — curated presets (daily-driver, reasoning, strong, cheap, oss) assigning different models to **9 distinct roles**: planner, coder, architect, builder, whole-file-builder, summarizer, namer, commit-msg, exec-status. Prompt management via Go string templates in `model/prompts/`.

Neither review records a signing or identity policy at all. That is the honest
weakness of this axis: it is established on an absence across the review set,
and an absence in a review is weaker evidence than a presence. What is solid is
the derivation, which both reviews positively contradict.

**What a fix would need**

The debt is that the mechanism buys less than it looks like it buys.

1. The subject is unforgeable but the *body* is not. `commit_item` takes a free
   `body` parameter, so model-authored prose still lands in the commit object
   with the harness identity on it. Either the body needs the same mechanical
   derivation, or the identity needs to distinguish "harness wrote this" from
   "harness recorded what a model wrote".
2. Nothing verifies the invariant after the fact. The pinning is a property of
   the one code path; a commit made by anything else in the worktree carries
   whatever git config was ambient. An audit that walks the branch and refuses
   a commit whose author is not the harness identity would make the guarantee
   checkable rather than merely implemented.
3. The unsigned choice is currently a policy with no enforcement on the other
   side. Nothing stops a human merge from being unsigned either, which is the
   half of the SPEC.md table that actually carries the trust.

**What it would cost**

Item 1 is small and mostly a decision: an hour of code, but a design argument
about whether the body should exist at all. Item 2 is the good value: one
function over `git log --format`, one verify command, no schema change, call it
half a day including tests. Item 3 is out of the harness's reach entirely and
belongs in repository configuration or branch protection, so it is a
documentation change plus an operator instruction rather than an engineering
estimate.

## The harness runs the verify itself, outside the agent

<!-- axis: The harness runs the verify itself, outside the agent -->

*Ledger verdict: established-difference. plimsoll is ahead of the review set
here, so the debt is the narrowness of what the mechanism buys, not a missing
capability.*

**What plimsoll does today**

The verify is not something the agent reports on. It is something the harness
runs. `plimsoll/receipts.py:3` states the rule in the module docstring:

    The model cannot tick a box; the harness decides what a verify run earned.

The execution sits in the per-item loop, outside every step session.
`plimsoll/loop.py:863` is the docstring of the function that runs it:

    """Run the item's verify commands in order; stop at the first non-zero.

and `plimsoll/loop.py:882` is the execution itself, a shell call the harness
makes with no model in the path:

    exit_code, output = _run_shell(command, root, timeout_s)

What the run earns from that execution is a receipt bound to the worktree it
ran against, so a pass cannot be carried forward over a later edit.
`plimsoll/receipts.py:246` is the staleness test in the gate:

    if receipt_tree != tree_sha:

and `plimsoll/receipts.py:252` is the only verdict that admits a tick:

    return GateVerdict("ok", "every verify_cmd holds a current, controlled receipt")

(For this axis the ledger cites line 174 of `plimsoll/receipts.py`; at that
number the file now lands inside the receipt INSERT's column list. The gate
moved; the rule did not.)

**Who does better**

Nobody in the review set on this axis, which is why the ledger files it as an
established difference. The nearest thing is aider, and the aider review
records the opposite arrangement — the verify result is fed back to the model
as material to react to. `/home/edward/Projects/agent-reviews/reviews/coding/aider.md:37`:

    **Architect mode** (`architect_coder.py`): two-phase pattern where main model produces instructions, editor model applies edits. 14+ edit formats: diff, whole, unified diff, patch, fenced variants. After edits: auto-lint (flake8 or user-configured per language) and auto-test. Failures "reflected" back to LLM for up to 3 self-correction rounds. `FileWatcher` monitors for AI-tagged comments (`# ai fix this`) and triggers edits automatically.

"Failures reflected back to LLM for up to 3 self-correction rounds" is a loop
in which the model both causes and judges the outcome. plimsoll's gate is
adjudicated by the harness, and the model is never asked.

**What a fix would need**

The debt is not the mechanism, it is its blind spot: a harness-run verify is
only as good as the command's own honesty about what it tests. plimsoll has
exactly two defences against a lying verify, both recorded in the same module
docstring — a negative control that must fail, and an assertion-count drop that
halts the item. Neither asks whether the command tests the thing the item
claims. Nothing binds a `verify_cmd` to the semantics of its item statement, so
a verify that passes vacuously against the wrong subject passes the gate
cleanly.

Closing it would need a third check alongside the control and the count: a
statement-to-command binding, established when the item is frozen and re-tested
when the command runs. The honest form is not natural-language matching. It is
requiring each verify to name the artefact it exercises and refusing a tick
where the item's own scope diff touched nothing that artefact reaches — which
means the scope-diff side table would have to become an input to the gate
rather than a post-hoc record.

**What it would cost**

A schema change (the gate reads one more column per `verify_cmd`), a new
refusal path in `check_gate`, and a migration for every existing frozen
checklist, which by design cannot be rewritten after the freeze. That last part
is the real bill: the binding has to be authored at freeze time, so existing
runs can only ever be grandfathered in unbound. There is also a false-refusal
cost — a legitimate verify that exercises an artefact indirectly (an end-to-end
script, a doc audit) would need an explicit exemption, and an exemption list is
the thing a gate exists to avoid.

## A fresh session per step with a closed payload, not one conversation compacted in place

<!-- axis: A fresh session per step with a closed payload, not one conversation compacted in place -->

*Ledger verdict: established-difference. plimsoll is ahead of the review set
here, so the debt is what the closure costs elsewhere, not a missing
capability.*

**What plimsoll does today**

A step does not inherit a conversation. It is handed a payload and a new
session, and the session dies with the step. `plimsoll/loop.py:545` is the
docstring of the function that runs one:

    """One fresh session: payload in, final text out, bounds enforced (#14).

The payload is a closed object with a fixed field list, and the omission is
deliberate rather than incidental. `plimsoll/loop.py:174`:

    COMMIT. There is no transcript field on purpose.

There is exactly one way to build one, so no caller can widen it.
`plimsoll/loop.py:294`:

    """The one payload constructor — a step cannot receive what this omits."""

(For this axis the ledger cites line 163 of `plimsoll/loop.py`. At that number
this tree now carries a comment about what COMMIT is told:

    # told nothing about findings, because for it a receipt is the currency.

The payload's shape did not move; the line did.)

**Who does better**

Nobody in the review set on this axis, which is why the ledger files it as an
established difference. The comparison's nearest instance is goose, and the
goose review records the arrangement plimsoll refuses — one long session kept
alive by summarizing itself when it fills up.
`/home/edward/Projects/agent-reviews/reviews/coding/goose.md:33`:

    SQLite via sqlx (schema v10) with full conversation history, extension state, token counts, recipes, metadata. `SessionManager` supports 7 session types (User, Scheduled, SubAgent, Hidden, Terminal, Gateway, ACP) with LRU-cached agents (default 100). Auto-compaction at 80% context threshold — summarizes via LLM and replaces visible messages. ChatRecall searches past sessions by keyword with date filtering. Separate file-based Memory MCP server for categorized key-value data. Thread management with branching.

"Auto-compaction at 80% context threshold — summarizes via LLM and replaces
visible messages" is a lossy rewrite of the record a step is reasoning from,
performed by the same model that will then reason from it. plimsoll never
reaches that threshold because nothing accumulates across steps.

**What a fix would need**

Two things, and neither is the session boundary.

The first is that plimsoll condenses too, just inside a step rather than across
them. The overflow ladder's answer is a mechanical keep-recent drop, announced
to the model as a marker rather than a summary — `plimsoll/loop.py:392`:

    " the step payload above and the most recent messages are intact]"

That is honest about what was lost, and it is still loss. A step that overflows
mid-work drops its own earlier tool results and continues, and nothing records
which ones went.

The second is the channel between steps. The one step-specific field is a bare
string, `plimsoll/loop.py:179`:

    carry: str

Everything PREPARE learned that EXECUTE needs has to survive as prose in that
string, and anything it forgets to write down is simply gone — there is no
second path. A fix would need the carry to be a typed record with named slots
the next step can rely on, plus a per-step account of what a condense dropped,
so "the step was told" and "the step still knows" stop being the same claim.
The ledger also records that per-step freshness is conceded on the delegate
path, so a fix would have to make the delegate route prove a fresh session
rather than assume one.

**What it would cost**

Typing the carry is a schema change to one dataclass and a rewrite of every
step's hand-off convention, which is cheap in code and expensive in prompts:
each step's instructions currently describe the note in prose, and a slotted
record means re-authoring all five. Recording condense losses costs an event
type and a rendering. The delegate leg is the real bill — proving freshness
means either owning the delegate's session lifecycle or accepting a claim from
a process plimsoll deliberately does not control, and the second is not proof.
There is also a cost this axis cannot pay off at all: the closed payload is the
direct cause of the repo-map gap the ledger records separately, because a step
that cannot accumulate context also cannot accumulate an index of the tree.

## A plan frozen after validation, with growth gated on a dead-end ledger

<!-- axis: A plan frozen after validation, with growth gated on a dead-end ledger -->

*Ledger verdict: established-difference.*

**What plimsoll does today**

The freeze is one-way and is a single statement. `plimsoll/plan.py:592` declares
it:

    def freeze_checklist(conn: sqlite3.Connection, run_id: str) -> None:

and `plimsoll/plan.py:594` is the whole implementation:

    conn.execute("UPDATE item SET frozen = 1 WHERE run_id = ?", (run_id,))

with schema triggers enforcing that 0 to 1 is the only permitted direction, so
the guarantee is in the database rather than in the caller's discipline. Growth
on an open run is then gated on a dead-end ledger: `plimsoll/plan.py:217`
declares the refusal

    class RuledOutStatement(PlanError):

and validation raises it at `plimsoll/plan.py:856`:

    raise RuledOutStatement(

when a proposed item's statement verbatim-matches a claim already recorded as
ruled out. The ledger is read before the frontier grows, not after.

(The ledger row cites line 758 of the same file at the pinned commit. In this
tree that line is a bare closing paren; the passage it meant now sits at line
812, and the executable checks are the four lines quoted above.)

**Who does better**

Nobody, on the combination. The nearest prior art is the plandex review at
`/home/edward/Projects/agent-reviews/reviews/coding/plandex.md:39`:

> The defining "plan" concept. Two stages: **Planning** (context selection + task breakdown) and **Implementation** (code per subtask). Architect model analyzes codebase map, planner breaks into numbered subtasks, coder implements each. Builds queued per-file and executed in parallel. Five autonomy presets (full/semi/plus/basic/none/custom) independently configure auto-continue, auto-build, auto-apply, auto-exec, auto-debug.

A two-stage plan with a task breakdown, and no freeze recorded: nothing in that
review says the subtask list stops being editable once implementation starts,
and nothing records a ledger of ruled-out approaches gating re-planning.

**What a fix would need**

The debt is that the dead-end gate matches statements *verbatim*. A rephrased
restatement of a ruled-out claim sails through, which is the failure mode the
gate exists to stop: a long run rediscovering the same obstruction under a new
sentence. Closing it needs a similarity test rather than string equality, which
means either an embedding comparison (a new dependency and a threshold nobody
can defend from first principles) or a model call in the validation path (which
makes plan validation non-deterministic and un-testable without a backend).

**What it would cost**

Cheap to prototype, expensive to be right. The mechanical part is small: one
predicate swap at `plimsoll/plan.py:856` and a widened ledger read. The hard
part is
that both candidate implementations trade the current property (validation is
pure, offline and deterministic) for recall nobody can quantify, and a false
positive here is worse than a false negative because it refuses legitimate
work. A defensible middle is to keep verbatim refusal as the hard gate and add
a soft warning path that surfaces near-matches to the operator, which is a day
of work and no new dependency.

## Ruled-out results are first-class ledger entries that gate re-planning

<!-- axis: Ruled-out results are first-class ledger entries that gate re-planning -->

*Ledger verdict: established-difference, and explicitly a narrow one. A ledger
driving planning is prior art; a ledger of closed ground read back to refuse a
restatement is not.*

**What plimsoll does today**

A ruled-out result cannot be stored without the reason it is closed.
`plimsoll/findings.py:78` is the refusal, named as a type:

    """A ruled-out finding without its obstruction is not a ledger entry."""

and `plimsoll/findings.py:151` raises it before the insert, so the message is a
harness error rather than a sqlite constraint:

    f"ruled_out finding {claim!r} requires an obstruction"

The ledger is then read back. `plimsoll/plan.py:779` is the read:

    """The dead-end ledger: every ruled-out claim, in recorded order."""

and `plimsoll/plan.py:855` is the gate that consumes it during frontier growth
on an open run:

    if statement in ruled_out:

with `plimsoll/plan.py:218` naming what is being refused:

    """The new item's statement verbatim-matches a ruled-out claim.

The chain is complete: a dead end cannot be recorded without its obstruction,
and once recorded it mechanically blocks a new item that restates it.

**Who does better**

Nobody, in this narrow form. But the general form is direct prior art, recorded
in the autogen review at
`/home/edward/Projects/agent-reviews/reviews/frameworks/autogen.md:71`:

    **Actor model with CloudEvents-style pub/sub** is the most principled messaging design among agent frameworks -- topics with typed subscriptions, type-hint-driven routing, first-class async message passing. Most frameworks conflate orchestration with agent definition; AutoGen separates them cleanly. **Magentic-One orchestrator** (arXiv:2411.04468, Fourney et al. 2024) introduced progress-ledger-based planning with stall detection and re-planning, benchmark-winning at publication time. **Cross-language (.NET + Python) with shared proto contracts** is unique in this space -- you can run a Python orchestrator coordinating .NET worker agents via gRPC. **gRPC distributed runtime** is more serious than most frameworks' "just run subprocesses" approach. **SocietyOfMindAgent** pattern (wrapping internal teams as single agents) is a clean recursive abstraction.

That review records a ledger of *progress*: what has been done and how the plan
should change. It does not record a ledger of closed ground read back to refuse
a restatement. The same passage also rules out the stall-detection half of
plimsoll's claim on a different axis, so this one sentence in one review is
carrying a lot of weight in both directions.

**What a fix would need**

The gate is exact string equality, and that is the whole debt.

1. `if statement in ruled_out` matches verbatim. A restatement with one word
   changed sails through, which is precisely the failure a long run produces:
   the second attempt at a dead end is rarely worded identically to the first.
   The mechanism therefore catches copy-paste and nothing else.
2. Nothing surfaces the ledger at the moment a human or a model is *writing*
   the new statement. The refusal arrives after the fact, as an exception on
   growth, rather than as context during planning.
3. The obstruction field is required but never read by the gate. The harness
   forces you to record why something is closed and then does not use it. A
   near-match refusal that quoted the obstruction back would make the field
   load-bearing instead of ceremonial.

**What it would cost**

Item 1 is the one that matters and the one with a real trade-off. Normalised
matching (case, whitespace, punctuation) is an hour and strictly better.
Semantic matching is a different project: it needs an embedding or a model
call, it makes `grow_frontier` non-deterministic, and a false positive silently
refuses legitimate work, which is worse than the miss it fixes. The honest
middle is a normalised exact match plus a warning on high textual overlap,
leaving the decision to the operator. Item 2 is cheap: pass the ledger into the
PLAN payload, half a day. Item 3 rides on item 1 for free once a near-match
path exists.

## An explicit item state machine with claim expiry and append-only retry history

<!-- axis: An explicit item state machine with claim expiry and append-only retry history -->

*Ledger verdict: ruled-out. hermes-agent already does it, and plimsoll's own
`SPEC.md:341` credits it by name:*

    ### Item states — adopted from `[Hermes]`

**What plimsoll does today**

States are edges in a frozen set, and a transition outside the set is a typed
refusal rather than an update. `plimsoll/queue.py:54` declares it:

    _ALLOWED: frozenset[tuple[str, str]] = frozenset(

and `plimsoll/queue.py:190` is the check every state change passes through:

    if (frm, to) not in _ALLOWED:

Claim expiry is a real reclaim with a recorded outcome, not a silent release.
`plimsoll/queue.py:412`:

    """Return expired claims to ``ready``; record each dead attempt (SPEC §3).

The retry history is append-only as a storage rule, not as a convention —
`plimsoll/db.py:337` and `plimsoll/db.py:344` are triggers that abort the write:

    SELECT RAISE(ABORT, 'attempts are append-only: rows are never deleted');

    SELECT RAISE(ABORT, 'attempts are append-only: a completed attempt is immutable');

**Who does better**

hermes-agent, on breadth. `/home/edward/Projects/agent-reviews/reviews/general-purpose/hermes-agent.md:47`:

    The major new work is a higher-level orchestration layer above `delegate_task`: a **Kanban multi-agent fleet**. It is a durable, SQLite-backed work queue (`hermes_cli/kanban_db.py`, ~2,500 lines: tasks, task_runs, task_links, events, comments, boards) driven by a dispatcher loop that reclaims stale claims, promotes `ready` tasks, and spawns assigned agent profiles as worker processes — running inside the gateway by default (the standalone systemd dispatcher is now deprecated). Tasks flow `triage → todo → scheduled → ready → running → blocked → review → done`; parent/child `task_links` form pipelines/DAGs; `task_runs` give retry history with heartbeats and PIDs; crash recovery uses claim-expiry reclaim plus a `failure_limit` auto-block. A swarm topology (`hermes_cli/kanban_swarm.py`: planner → parallel specialists → verifier → synthesizer, blackboard via JSON comments) and LLM-driven decomposition/specification round it out. Boards are hard isolation boundaries; tenants are soft namespaces so one specialist fleet can serve multiple contexts.

Everything plimsoll has on this axis, that review records too: a durable
SQLite-backed queue, claim-expiry reclaim, `task_runs` retry history with
heartbeats and PIDs, and a `failure_limit` auto-block that plimsoll matches
with two attempts then BLOCKED.md. It then has more: parent/child links forming
pipelines and DAGs, boards as hard isolation boundaries, tenants as soft
namespaces, and per-task agent profiles spawned as worker processes.

The state counts are equal — eight each — but they are spent differently.
`plimsoll/db.py:96` is the CHECK constraint that enumerates plimsoll's:

    'pending','ready','running','verifying',

Against hermes's `triage → todo → scheduled → ready → running → blocked →
review → done`, plimsoll spends three of its eight on outcomes (`done`,
`failed`, `abandoned`) and one on adjudication (`verifying`), and has nothing at
either end: no intake state before an item is workable, and no acceptance state
after its verify passed.

**What a fix would need**

Two things plimsoll genuinely lacks, and they are not the same size. The
smaller is a `review` state: plimsoll goes `verifying → done` on a gate
verdict, with no state in which work is finished but unaccepted, so there is
nowhere for a human judgement to sit that is not a block. Adding it is one edge
pair in the frozen set and one queue verb.

The larger is per-item executor assignment. hermes spawns an assigned agent
profile per task; plimsoll selects an executor per run. Making that per-item
would need the executor selection seam to move from run config into the item
row, and every step-payload assembly to carry which profile it is running as.

**What it would cost**

The `review` state is cheap in code and expensive in doctrine: an item parked
in review is an item whose verify passed and which is still not done, and the
whole point of the receipt gate is that a passing receipt IS completion. Adding
a state that can override a green gate reintroduces the human-in-the-loop pause
that detached operation was built to remove. Per-item executors cost a schema
migration plus the loss of a run-level invariant the scope diff currently
relies on — one run, one executor, so an unexpected diff has one suspect.

## Secrets made structurally unreachable by shadow-mounting .env to /dev/null

<!-- axis: Secrets made structurally unreachable by shadow-mounting .env to /dev/null -->

*Ledger verdict: ruled-out. nanoclaw already does it, and plimsoll's own
`SPEC.md:945` credits it by name:*

    - **Secrets are structurally unreachable.** `[NanoClaw]` shadow-mounts `.env` to

**What plimsoll does today**

plimsoll implements the mechanism. `plimsoll/safety.py:104` is the wrapper:

    def sandboxed_argv(command: str, root: str | Path) -> list[str]:

and its docstring states the intent, `plimsoll/safety.py:107`:

    Inside a fresh user+mount namespace, ``<root>/.env`` (when present) is

The mask itself is a bind mount over the worktree's own dotfile,
`plimsoll/safety.py:114`:

    env_file = shlex.quote(str(root / ".env"))

Two limits on that, both checkable. The wrapper has exactly one caller in the
whole package, `plimsoll/loop.py:833`:

    if safety.sandbox_available():

which sits inside the helper that runs verify commands — so the mask covers
shell commands the harness runs, not the file reads an agent makes through its
own tools. And it is conditional by design, `plimsoll/loop.py:827`:

    runs inside the userns sandbox with ``.env`` masked; otherwise it

**Who does better**

nanoclaw, and the difference is that its version has no `if`.
`/home/edward/Projects/agent-reviews/reviews/general-purpose/nanoclaw.md:103`:

    **Container isolation as security model:** Every agent in Docker with per-group filesystem, IPC namespaces, privilege hierarchy. `.env` shadow-mounted to `/dev/null` to prevent credential leakage.

"Every agent in Docker" is the load-bearing clause. The shadow mount is one
property of an isolation boundary that exists whether or not the kernel happens
to permit unprivileged namespaces, and it applies to everything the agent does,
not to one code path. plimsoll's version is the same trick applied at one seam
and skipped when unavailable.

**What a fix would need**

The mask has to stop being conditional and stop being per-call. That means
either refusing to start a run on a kernel that cannot provide the namespace,
or moving agent-side work inside a container the harness owns, so the boundary
is a property of where the work runs rather than of how each command was
launched. It also has to cover the executor's tool calls, which today read the
worktree directly with no mask in the path at all.

**What it would cost**

Refusing to start is a real behaviour change against a stated principle: the
degradation is deliberate, on the grounds that a hardened kernel must not brick
an unattended loop. Making the refusal the default converts a class of hosts
from "runs with a weaker envelope" to "does not run", and that is an operator
decision, not a code one. The container route costs more: the sandbox then has
to contain the target project's toolchain, which `SPEC.md:949` already records
as a measured problem:

    - **The sandbox must contain the target project's toolchain.** Measured

Covering the executor's tool calls is the awkward part — the delegate executor
is a separate process with its own file access, so the boundary has to be
imposed on it from outside rather than added to it, which is container work
again.

## Autonomy as independently configurable flags bundled into named presets

<!-- axis: Autonomy as independently configurable flags bundled into named presets -->

*Ledger verdict: ruled-out. plandex already does it, and plimsoll's own source
credits it.*

**What plimsoll does today**

Autonomy is five independent booleans, and a preset is nothing more than a
named bundle of them. `plimsoll/presets.py:52` states the shape in one line:

    """One named autonomy bundle — five independent booleans, nothing else."""

and the module docstring at `plimsoll/presets.py:3` names its source:

    ``[Plandex]``'s structure, adopted because it is cheap and right: the

The flags are `auto_continue`, `auto_decide`, `auto_exec`, `auto_grow` and
`auto_remote_write`, and `PRESETS` maps names onto combinations of them.

**Who does better**

plandex, and it got there first. The review at
`/home/edward/Projects/agent-reviews/reviews/coding/plandex.md:39` records:

> The defining "plan" concept. Two stages: **Planning** (context selection + task breakdown) and **Implementation** (code per subtask). Architect model analyzes codebase map, planner breaks into numbered subtasks, coder implements each. Builds queued per-file and executed in parallel. Five autonomy presets (full/semi/plus/basic/none/custom) independently configure auto-continue, auto-build, auto-apply, auto-exec, auto-debug.

Five presets over five independently configurable behaviours, which is the same
design at the same granularity. (The ledger row cites the reviews-tree YAML on
the grounds that no line of the review prose carried the passage. That is
wrong, and COMPARISON.md records the correction: the sentence is on line 39
above, so the prose is cited here first.)

cline is a second instance, at
`/home/edward/Projects/agent-reviews/reviews/coding/cline.md:49`:

> Human-in-the-loop by default: every file change and command requires approval. Granular `AutoApprovalSettings` distinguishing workspace-internal vs external, safe vs all commands. `.clineignore` patterns prevent LLM access to sensitive files. `CommandPermissionController` with allow/deny globs, redirect detection, subshell validation. Checkpoint system enables rollback. Bugcrowd vulnerability disclosure program. Enterprise: SSO, audit trails, remote config.

cline's axis is finer than plimsoll's: its approval settings distinguish
workspace-internal from external and safe commands from all commands, where
plimsoll's `auto_exec` is one boolean over everything.

**What a fix would need**

Nothing, on the axis as such: it is settled ground and plimsoll's version is
adequate. The residual debt is granularity, and specifically that `auto_exec`
does not distinguish a command that touches only the worktree from one that
does not. Splitting it would mean a command classifier, an allow/deny policy
surface and a decision about what happens to an unclassifiable command.

**What it would cost**

Low value for the cost. A classifier is where cline puts real engineering
(globs, redirect detection, subshell validation), and getting it wrong is worse
than not having it, because a classifier that can be talked around is a
security claim that is not true. plimsoll's containment story is the worktree
and the harness-side verify, not command inspection, so this should stay
unbuilt unless the sandbox story changes. Recorded as known and declined.

## Declarative success checks gating task completion

<!-- axis: Declarative success checks gating task completion -->

*Ledger verdict: ruled-out. goose already does it, and plimsoll retracted the
novelty claim itself before this comparison was written.*

**What plimsoll does today**

An item may enter `done` only on receipts. `plimsoll/receipts.py:214` is the
gate:

    """SCHEMA.md §1's gate over every ``verify_cmd`` the item owns."""

and it is stricter than a declared check that passed. `plimsoll/receipts.py:246`
binds the receipt to the tree it ran against:

    if receipt_tree != tree_sha:

so a verify that passed and was then invalidated by a later edit does not count.
`plimsoll/receipts.py:240` refuses the tick when a declared negative control
does not fail:

    if control is not None and (control_exit is None or control_exit == 0):

on the argument that a verify that cannot fail is not evidence. A drop in the
reported assertion count against the previous receipt for the same command
halts the item too, which is the failure where a suite silently ran a fraction
of its tests and stayed green.

**Who does better**

goose, on the general form. The review records declarative success checks as
part of its recipe format, at
`/home/edward/Projects/agent-reviews/reviews/coding/goose.md:37`:

    Agent loop (~2,470 lines) implements turn-based cycle with max 1,000 turns. Calls provider, processes tool requests through inspection pipeline, dispatches approved calls (parallel via FuturesUnordered), handles denied/approval-required, manages retries, performs auto-compaction. Subagents first-class: Summon extension delegates to fresh agent instances with own sessions and cancellation tokens. Orchestrator extension manages agent sessions. Recipes provide declarative task config with parameters, extensions, success checks. Cron-based scheduler for recurring tasks. MOIM system injects custom context per turn.

plimsoll had already conceded this in its own spec, reading upstream source
rather than a review, at `SPEC.md:1206`:

    ### Receipt-gated completion is not novel — two prior implementations

The rule-out is on the general form only. What survives is on a different axis:
the check being run by the harness rather than the agent, bound to a tree SHA,
with a paired negative control.

**What a fix would need**

There is nothing to catch up on here, so the debt is the reverse shape: the
surviving narrow claim is under-defended in the tree.

1. The tree-SHA binding is only as good as the scope it hashes. `worktree_sha`
   takes an optional scope argument, so two items running in parallel can each
   hash a subtree and neither notices the other's edit. Whether that is correct
   or a hole depends on an isolation argument that is not written down beside
   the gate.
2. The negative control is optional. A verify with no control declared passes
   the gate on exit zero alone, which is exactly the goose-equivalent behaviour
   the narrow claim distinguishes itself from. The distinguishing mechanism is
   opt-in, so most items do not have it.
3. The assertion-count anomaly rule depends on a runner-specific regex. Where
   the regex does not match, `assertion_count` is `None` and the rule silently
   does not apply. A verify that quietly stopped being checkable looks
   identical to one that passed.

**What it would cost**

Item 2 is the substantive one and it is a policy change rather than a code
change: making a control mandatory would break every existing item that lacks
one, so it needs a per-run flag, a migration and a grace path. Half a day of
code, a longer argument. Item 3 is cheap and worth it: record *why*
`assertion_count` is `None` and surface "unparsed" distinctly from "not
reported", an hour or two. Item 1 is documentation plus a test that pins the
intended behaviour, half a day, and it may reveal that the answer is wrong.

## Checkpointing, resume and rewind of workspace state

<!-- axis: Checkpointing, resume and rewind of workspace state -->

*Ledger verdict: ruled-out, and plimsoll is explicitly the thinner side. Its
own `SPEC.md:981` records the cline design as noted and not adopted:*

    `[Cline]` snapshots into *shadow* git repos so checkpointing never touches real

**What plimsoll does today**

It declines to have a checkpoint system, and says so in the first paragraph of
the module that would own one. `plimsoll/lifecycle.py:5`:

    checkpoint system.

The claim is that durable queue state is the resume mechanism, so resume needs
nothing else. `plimsoll/lifecycle.py:608`:

    resume needs no checkpoint beyond the queue (SPEC.md §7, §13 Q4), and any

The only workspace snapshot is one git commit per item, forced to exist even
when the diff is empty. `plimsoll/loop.py:779`:

    ``--allow-empty`` keeps the one-item-one-commit invariant even when a

That is the whole of the rewind granularity: an item's work can be reset to the
last item commit, and nothing finer exists.

**Who does better**

cline, by a wide margin. `/home/edward/Projects/agent-reviews/reviews/coding/cline.md:33`:

    Dual-tracked conversation history (API + webview). `StateManager` provides in-memory cache backed by persistent storage with cross-window support. **Checkpoint system** uses shadow Git repos to snapshot workspace at each step — diff, compare, restore. Context management via `ContextManager`, `FileContextTracker`, `ModelContextTracker`, `EnvironmentContextTracker`. Condense tool + auto-compact for context limits. Task history persisted to disk with reconstruction support.

A shadow git repo snapshotting the workspace at each step gives diff, compare
and restore at step granularity. plimsoll's unit is the item, which spans five
steps, so a PLAN step that corrupted a file is undone only by discarding
EXECUTE, REVIEW and COMMIT along with it.

**What a fix would need**

A per-step snapshot store that does not disturb the real repository — cline's
shadow-repo shape is the proven answer and SPEC.md already records it. The
harness half is small: snapshot after each step result, keyed by item and step,
pruned at item commit.

The part that is not small is the interaction with the tick gate. Receipts bind
to a worktree SHA. A restore rewrites the worktree, so every receipt taken
before the restore becomes stale by construction, and a step-granular rewind
therefore has to decide whether it also rewinds the receipt ledger — which is
append-only, on purpose. Either the gate learns to accept a receipt from a
restored tree (weakening the one guarantee it makes) or a rewind forces a
re-verify (making rewind cost exactly what it was meant to save).

**What it would cost**

Disk proportional to worktree size times steps per item, a new module and its
pruning policy, and a resolution of the receipt question above that cannot be
had for free. Against that, the benefit is bounded by plimsoll's own scale: an
item is a checklist row, not a session, and the per-item loop already resets to
the last item commit before a retry. The recurring cost of step snapshots
exceeds the occasional cost of re-running four steps.

## Typed and structured validation at the seams

<!-- axis: Typed and structured validation at the seams -->

*Ledger verdict: ruled-out. pydantic-ai already does it, and more strongly.*

**What plimsoll does today**

The seams are frozen dataclasses plus a hand-written exception ladder, with
every check performed at runtime by code someone wrote for that check.
`plimsoll/turn.py:35` is one rung:

    class ContextOverflow(Exception):

and the narrower survivor the ledger flags as uncovered by this row is a
refusal at the interpret seam, `plimsoll/interpret.py:137`:

    class NoFalsifiableAcceptance(InterpretError):

The reason it is all hand-written is a constraint the project states in its
packaging, `pyproject.toml:6`:

    dependencies = []

**Who does better**

pydantic-ai, by moving the check from runtime to the type system.
`/home/edward/Projects/agent-reviews/reviews/frameworks/pydantic-ai.md:71`:

    **Generic typing of agents** (`Agent[DepsT, OutputT]`) -- most agent frameworks have at best runtime Pydantic validation of outputs; Pydantic AI lifts agent dependency types and output types into the type system so IDE autocomplete and mypy/pyright catch mismatches before you run the code. This is unique. **`RunContext[DepsT]` dependency injection** gives tools typed access to shared state (DB connections, API clients, user sessions) without globals or context vars. **Deferring durable execution to real orchestrators** (Temporal/DBOS/Prefect) rather than reinventing a checkpointer -- this is the right decision that most frameworks get wrong. **Pydantic Evals** treats evaluation as a first-class concern with typed `Case[Input, Output]` and composable `Evaluator[InputT, OutputT]` -- the only framework in our review set that ships a proper evaluation framework alongside the agent runtime. **Real API recordings over mocks** for tests is a quality-forcing function many frameworks skip. **Builtin tools with provider-adaptive implementations** (web search uses DuckDuckGo, Tavily, Exa depending on what's configured).

"Lifts agent dependency types and output types into the type system so IDE
autocomplete and mypy/pyright catch mismatches before you run the code" is a
strictly earlier failure than any of plimsoll's. microsoft-agent-framework is a
second instance at the boundary rather than in the type system,
`/home/edward/Projects/agent-reviews/reviews/frameworks/microsoft-agent-framework.md:49`:

    Pydantic strict validation at all boundaries. Restricted pickle deserialization in checkpoint storage. Tool approval workflow is a first-class message type, not a convention -- models emit `FunctionApprovalRequestContent` and host applications gate execution. Optional Bearer auth on DevUI. Azure integrations leverage `azure-identity` for managed identity and RBAC. Purview integration (`agent-framework-purview` / `Microsoft.Agents.AI.Purview`) provides data governance and compliance hooks for enterprise AI -- track sensitive data flow through agents. No built-in sandbox for code execution beyond what hosted code interpreters provide. Middleware pipeline (`ChatMiddleware`, `AgentMiddleware`, `FunctionMiddleware`) enables custom security policies (PII redaction, prompt injection detection, audit logging) as decorator-based layers.

**What a fix would need**

The seam that matters is the one where model output becomes harness state: a
step's final text is parsed into actions, and the parse is where a malformed
reply either becomes a refusal or becomes bad state. Closing the axis would
need those boundary objects declared once as schemas, with parsing, validation
and the error message all derived from the declaration, instead of three
hand-kept implementations that can drift apart. The genuinely plimsoll-shaped
part is the refusal semantics: a validation failure here must not raise into
the loop, it must park the item with a reason, so any schema layer has to be
wrapped in the existing ladder rather than replacing it.

**What it would cost**

A dependency, against a package that currently declares none — and that empty
list is not an accident, it is what makes the harness installable inside an
arbitrary target project without contending for its dependency graph. Adopting
pydantic in the harness means every worktree the harness runs in inherits a
pinned pydantic, which for a target project that pins a different major version
is a conflict the harness caused. The cheaper half is available without the
dependency: the boundary objects could be declared as one module of frozen
dataclasses with a single generated validator, which buys the
one-declaration property and forfeits the static-checking property that is the
actual reason pydantic-ai wins this axis.

## Enforced iteration and cost budgets on a long-running loop

<!-- axis: Enforced iteration and cost budgets on a long-running loop -->

*Ledger verdict: ruled-out, and plimsoll is behind rather than ahead.*

**What plimsoll does today**

Per-item bounds exist and are enforced. `plimsoll/bounds.py:238` is the one
constructor:

    def item_ceiling(conn: sqlite3.Connection, run_id: str) -> ItemCeiling:

and the loop applies both budgets before it claims, at `plimsoll/loop.py:1119`:

    bounds.check_iteration_budget(conn, run_id)

The iteration budget is computed from the run's frozen item count, and the item
ceiling is backend-aware: dollars on a metered backend, wall-clock on a
subscription, because a notional dollar figure on a subscription is a control
that can never sanely trip.

The gap is at the run level. `plimsoll/db.py:218` registers the event

    "ceiling.alert",

in the event registry, and that registration is the only occurrence of the name
in the package: nothing constructs it, so the run ceiling is declared and never
enforced. plimsoll's own LATER.md records this as D1, and a containment test
under `tests/` greps for the same string to keep the finding honest.

**Who does better**

swe-agent, at
`/home/edward/Projects/agent-reviews/reviews/coding/swe-agent.md:25`:

> All communication via `LiteLLMModel` wrapping litellm — access to OpenAI, Anthropic, Azure, and any litellm provider. Cost tracking thorough: per-instance limits, total limits, call limits, thread-safe global stats. Supports Anthropic-specific features (cache_control, extended thinking, max_output_tokens for Claude 3.7/4). API key rotation per-thread for batch runs. Custom tokenizers and model registries supported.

Per-instance, total *and* call limits, with thread-safe global stats. The total
limit is exactly the layer plimsoll declares and does not implement.

The ledger row records hermes-agent as a second instance, on line 45 of
`reviews/general-purpose/hermes-agent.md` in the same reviews tree: a default
90-iteration budget gated by a thread-safe budget object shared with
subagents. That line is deliberately not quoted here. It contains an embedded
source reference of the form `<file>.<ext>:<line>` pointing into hermes-agent's
own repository, and any citation checker run over this document would try to
resolve that reference against this tree and fail. The claim above rests on
swe-agent, which is quoted in full; the hermes-agent instance is attributed to
the ledger, not re-derived here.

**What a fix would need**

Three things, and only the first is real work: a run-level accumulator that
sums item spend across the run rather than reading it per item; a threshold to
compare it against, which SPEC.md already fixes at the open-run ceiling; and an
emission of `ceiling.alert` when the accumulator crosses it, plus a decision
about whether crossing halts the run or only warns. The reader already exists
in `bounds`, so this is mostly wiring an existing computation to an existing
registered event.

**What it would cost**

Half a day, and it is the highest ratio of value to cost in this file. The
event name, the schema slot and the cost data are all already there; what is
missing is the three lines that add them up and the one that fires. The
decision worth spending time on is halt versus warn, and the honest answer is
warn, because a run that halts on a ceiling with no operator present converts a
cost overrun into an unattended stall.

## Detached operation with a heartbeat and a scheduled service

<!-- axis: Detached operation with a heartbeat and a scheduled service -->

*Ledger verdict: ruled-out. nanobot already does it.*

**What plimsoll does today**

A detached run reports liveness as three values, not two.
`plimsoll/detached.py:208` states the rule in the docstring of the function
that computes it:

    """``'fresh'`` / ``'stale'`` / ``'missing'`` — stale is never quiet.

The point is that a killed loop's last beat ages past the TTL and must read as
*dead*, not as "nothing happening", and a run that never beat at all is a
distinct third condition rather than the same silence. The beat itself is read
off the event stream at `plimsoll/detached.py:194`:

    """The run's last ``loop.heartbeat`` as ``(ts, pid)``, or ``None``."""

and composed with a signal-zero probe of the recorded pid. `plimsoll/detached.py:266`
records what the composition buys:

    This composes with ``heartbeat_status`` in the watcher: a live pid with

a stale heartbeat being a hung loop and a dead pid a killed one. The same
tri-state is applied to the watcher itself at `plimsoll/watcher.py:297`:

    """``'fresh'`` / ``'stale'`` / ``'missing'`` — the watch-the-watcher probe.

**Who does better**

nanobot, on the axis as stated, and by a wide margin on the scheduling half.
The review records both services at
`/home/edward/Projects/agent-reviews/reviews/general-purpose/nanobot.md:55`:

    `HeartbeatService` (`heartbeat/service.py`) provides periodic wake-ups: reads `HEARTBEAT.md`, asks LLM whether tasks exist, optionally executes and delivers results. `CronService` (`cron/service.py`) manages persistent jobs in `jobs.json` supporting one-shot, interval, and cron-expression schedules with timezone awareness.

nanoclaw records the operating-system half at
`/home/edward/Projects/agent-reviews/reviews/general-purpose/nanoclaw.md:83`:

    Service management: launchd on macOS (plist provided), systemd on Linux. Config reads from `.env`.

plimsoll has neither. A grep for cron, launchd or timer machinery across its
modules finds only `systemd-inhibit`, which holds off host suspend for the
duration of a run and is the opposite of a scheduler: it keeps an
already-started run alive rather than starting one. There is no persistent job
store, no schedule expression, no unit file and no way to say "run this
tomorrow".

**What a fix would need**

Two separable things, and only one of them is really debt.

1. The scheduling half is genuinely absent. Closing it means a job store, a
   schedule format, timezone handling and a supervisor that survives reboot.
   That is a feature, not a repair.
2. The heartbeat half is present and arguably better than what was ruled out,
   but the tri-state is only as useful as its consumers. It reaches `progress`
   and the watcher. Whether every operator surface distinguishes stale from
   missing, rather than collapsing both to "not running", is not established by
   the code and is where the value leaks.
3. The TTL is a caller-supplied parameter with no default derived from
   observed beat spacing, so a run whose steps legitimately take longer than
   the TTL reads as stale forever. That is a false alarm generator, and false
   alarms are how a liveness signal stops being read.

**What it would cost**

Item 1 is weeks, and the honest recommendation is not to build it: `systemd`
timers and `cron` already exist, and the useful version of this is a documented
recipe for wrapping `plimsoll start` in one, plus making the command robust to
being launched by a scheduler with a minimal environment. That is a day of
hardening and a page of docs against weeks of reimplementation. Item 2 is an
audit: enumerate the surfaces, check each renders three states, half a day.
Item 3 is small and worth doing first, deriving a TTL from the run's own beat
history rather than a constant, an afternoon.

## Stall detection on open-ended work, noticing that iterations are producing no progress

<!-- axis: Stall detection on open-ended work, noticing that iterations are producing no progress -->

*Ledger verdict: ruled-out. autogen's Magentic-One orchestrator is prior art
and plimsoll's implementation postdates it.*

**What plimsoll does today**

It detects and reports, and refuses to act. `plimsoll/stall.py:55` is the
entire public surface:

    def check_stall(

The choice not to stop is stated as doctrine rather than left implicit —
`plimsoll/stall.py:18`:

    Whether "three stalled windows and $400" means keep going is the operator's

The signal is an event, `stall.detected`, emitted after every completed attempt
in an open run, and the operator decides what it means.

**Who does better**

autogen, on what happens next. `/home/edward/Projects/agent-reviews/reviews/frameworks/autogen.md:71`:

    **Actor model with CloudEvents-style pub/sub** is the most principled messaging design among agent frameworks -- topics with typed subscriptions, type-hint-driven routing, first-class async message passing. Most frameworks conflate orchestration with agent definition; AutoGen separates them cleanly. **Magentic-One orchestrator** (arXiv:2411.04468, Fourney et al. 2024) introduced progress-ledger-based planning with stall detection and re-planning, benchmark-winning at publication time. **Cross-language (.NET + Python) with shared proto contracts** is unique in this space -- you can run a Python orchestrator coordinating .NET worker agents via gRPC. **gRPC distributed runtime** is more serious than most frameworks' "just run subprocesses" approach. **SocietyOfMindAgent** pattern (wrapping internal teams as single agents) is a clean recursive abstraction.

"Progress-ledger-based planning with stall detection and re-planning" closes
the loop: the stall changes the plan. plimsoll's stall changes nothing. It is
detection wired to a human, where autogen's is detection wired to the planner.

**What a fix would need**

Nothing in `stall.py`. The gap is downstream, and it is structural: plimsoll
cannot re-plan on stall because the plan is frozen one-way after validation,
which is the axis recorded three rows earlier in the same ledger as an
established difference in plimsoll's favour. Re-planning on stall would need a
sanctioned re-freeze path — a way for the harness to reopen a frozen plan under
a recorded justification, with the dead-end ledger as the constraint on what
the new plan may contain.

That is buildable, and the ledger machinery for it already exists: the frontier
growth path already refuses an item whose statement verbatim-matches a
ruled-out claim, which is exactly the guard a stall-triggered re-plan needs.

**What it would cost**

The one-way freeze, which is a load-bearing claim. Every guarantee that rests
on "the checklist you validated is the checklist that ran" becomes conditional
on the re-freeze rule being correct, and a re-freeze triggered by an automatic
signal is a plan the operator did not read. The cheap version — emit the stall,
let the operator re-freeze by hand — is what plimsoll already has, minus a
`plimsoll replan` verb to make the manual path a first-class one instead of an
undocumented database edit.

## A persistent memory store, and invalidation of what it holds

<!-- axis: A persistent memory store, and invalidation of what it holds -->

*Ledger verdict: plimsoll-gap. plimsoll has neither half, and its own
`LATER.md` calls this the largest known gap.*

**What plimsoll does today**

Nothing. There is no memory module among the thirty-nine files in `plimsoll/`,
*(Correction, 2026-08-04: 47 files now, and `db.py` creates twelve tables since
`devlog` at v18 and `item_assembly` at v19. Neither holds memory, so the claim
stands and only its counts had decayed.)*
and no memory table in the schema — `plimsoll/db.py:3` enumerates what the
data model holds:

    Schema v1 is the eight §1 tables — run, item, item_dep, verify_cmd, attempt,

Everything there is scoped to a run. What a step knows when it starts is the
pinned set and nothing else, `plimsoll/loop.py:139`:

    """SPEC.md §4's exempt-from-condensing set — present in every payload."""

so knowledge earned in one run reaches the next only if a human copied it into
a file the goal happens to name.

**Who does better**

hermes-agent, comprehensively.
`/home/edward/Projects/agent-reviews/reviews/general-purpose/hermes-agent.md:41`:

    The three-layer model is intact. **Session DB**: `hermes_state.py` (SQLite + FTS5, WAL). **Built-in memory**: `MEMORY.md` + `USER.md` under `~/.hermes/memories/` (now profile-scoped), loaded at session start, fenced in `<memory-context>` tags, and treated as authoritative across compaction. **Pluggable providers**: `agent/memory_manager.py` now enforces a single external provider (registering a second is rejected). `plugins/memory/` has grown to **8 providers** — honcho, mem0, hindsight (original) plus byterover, holographic, openviking, retaindb, and supermemory (new optional dep `supermemory==3.50.0`).

Three layers, a durable session database, an authoritative always-loaded file
layer, and eight pluggable providers behind one interface. crewai is a second
instance and takes the retrieval side further,
`/home/edward/Projects/agent-reviews/reviews/frameworks/crewai.md:33`:

    Unified memory architecture in `memory/unified_memory.py` (1,062 lines) -- a single memory system rather than separate short/long/entity tiers. On save, an LLM analyzes content to infer scope, category, and importance. Retrieval uses composite scoring: recency (30% default, with 30-day half-life), semantic similarity (50%), and importance (20%). `RecallFlow` does adaptive depth exploration. Consolidation auto-merges similar memories above a threshold. Default backend is LanceDB; ChromaDB and Qdrant also supported. Separate **Knowledge** system (`knowledge/`) for RAG over user-provided sources (PDFs, URLs, code) with its own storage. Flows have their own state persistence layer (SQLite-backed) with checkpoints for restart capability. `MemoryScope` provides hierarchical filtered views.

Recency half-life, composite scoring and auto-consolidation are answers to
"which memories should surface", which plimsoll does not have the store to ask.

**What a fix would need**

Two separable pieces, and only the first is prior art. The store is a table, a
writer, a retrieval call at payload assembly, and a decision about scope — the
honest scope for this harness is per-repository, not per-user, because the
thing worth remembering is what this tree taught the last run.

The second piece is the one nobody in the review set has built: invalidation.
Neither hermes-agent's three layers nor crewai's recency decay tests whether a
remembered claim is *still true* — decay is a proxy for staleness, not a check
of it. plimsoll specified the alternative in SPEC.md section 6, a probe per
entry that re-establishes the claim against the current tree before it is
allowed into a payload. A fix that ships the store without the probe closes the
gap plimsoll shares with everyone and leaves the interesting half unbuilt.

**What it would cost**

The store is a schema migration and a payload change, which is ordinary work,
plus one genuinely hard call: what a step is allowed to write. An agent that
can append to a memory it will later be handed can talk itself into a false
belief and then cite it, so writes need the same evidence discipline as
findings — which means the cheap version, letting a step write free text, is
the version that must not ship.

The probe is the expensive half and its cost is per-run and recurring: every
entry considered for a payload needs a command run against the tree, so memory
stops being a lookup and becomes a verify pass whose duration scales with what
the harness has remembered. That is affordable at tens of entries and not at
thousands, so the probe forces a retention policy the store alone would not
need — which is why it belongs in the same piece of work rather than after it.

> **Amendment, 2026-08-02.** The four parts above stand as written and gain the
> thing they lack, which is a statement of intent. This is deliberately not
> being taken now, and it is "not yet" rather than "not ever": it is the
> largest known gap in the system, `DIVERGENCES.md` D12 is open and stays open,
> and `LATER.md` records the failure it defends against, a cached negative
> capability that silently redirects a build into workarounds, every one of
> which looks like diligence in the log.
>
> Two reasons for not now. It is a phase of work rather than a patch, which
> D12's own row already says. And `plimsoll/loop.py` stood at 2,123 lines on
> 2026-08-02, against SPEC.md §11's ban on a god-file and D15's status of
> `worse`, so retrieval at payload assembly would land today in the one file
> the ledger already records as moving the wrong way. A split was commissioned
> the same day and is in flight on branch `fix/loop-split`; this waits behind
> it.
>
> The staging worth recommending, given that. First the split, so payload
> assembly is a module with its own tests rather than a region of `loop.py`.
> Then the store as a schema migration: one table scoped per repository rather
> than per user, because what is worth remembering is what this tree taught the
> last run, each row carrying its class, the probe command for a volatile one,
> and the finding or commit that established it, with no free-text write from a
> step, on the same evidence discipline the `finding` table already has. Then
> the probe pass at the first step of a run, re-deriving every volatile entry
> before it can enter a payload: that is the half nobody in the review set has
> built and the half SPEC.md §6 is actually about, and shipping the store
> without it closes the gap plimsoll shares with everyone while leaving the
> interesting one open. Retrieval at payload assembly comes last, because it is
> the piece that has to be argued against §4's closed payload, and because
> until the probe exists retrieval hands a step exactly the cached belief that
> cost fractal eleven hours. §6's hierarchy and its every-iteration index come
> after that: a per-repository store with a working probe already answers the
> failure §6 was written for, and neither of those two does.
>
> Re-checked against this tree today rather than carried over: `plimsoll/db.py`
> creates ten tables and none of them holds memory, and *(see the correction above for the count)*
> `plimsoll/environment.py:16` says in the module's own words that it "holds no
> cache at all" and that "The durable/volatile *store* is still unbuilt", which
> is the volatile half of §6 satisfied by remembering nothing.

## Provider and model breadth

<!-- axis: Provider and model breadth -->

*Ledger verdict: plimsoll-gap.*

**What plimsoll does today**

One route, one model alias, no registry. `plimsoll/executor.py:165` is the
whole of the model selection surface:

    model: str = "opus"

passed to the delegate CLI as `--model`, with the comment above it recording
why it is set at all: without it the delegate silently inherits whatever the
CLI happens to be configured to, so a run's model was neither chosen nor
recorded. The alias rather than a pinned id is deliberate, so the CLI resolves
it against whatever the subscription grants. `executor.py` carries no provider
abstraction of any kind: the word "provider" does not appear in it, and across
the 38 modules of the package it appears only in the turn seam and the live
backend, never as a registry.

**Who does better**

nullclaw, and it is the sharpest instance precisely because it is the smallest
project in the corpus. Its review opens at
`/home/edward/Projects/agent-reviews/reviews/general-purpose/nullclaw.md:3`:

> The smallest fully autonomous AI assistant infrastructure — a static Zig binary (678KB) that boots in <2ms with 50+ providers, 19 channels, and multi-layer sandboxing.

50+ providers in 678KB means plimsoll cannot attribute its single route to
being small. cline records 46 providers at
`/home/edward/Projects/agent-reviews/reviews/coding/cline.md:3`:

> The most comprehensive open-source VS Code coding agent — 46 LLM providers, checkpoint system via shadow Git repos, MCP tool extensibility, and human-in-the-loop approval at every step.

and goose carries the piece that matters most, a normalising registry, at
`/home/edward/Projects/agent-reviews/reviews/coding/goose.md:25`:

> 25+ providers: Anthropic, OpenAI, Google, Azure, Bedrock, Vertex AI, Ollama, OpenRouter, Databricks, GitHub Copilot, LiteLLM, Snowflake, Venice, xAI, NanoGPT, Tetrate, SageMaker TGI, plus ACP-based (Claude ACP, Copilot ACP, Codex ACP, Pi ACP, Amp ACP). Each implements `Provider` trait with streaming. Prompts via minijinja templates stored as `.md` files. Canonical model registry normalizes names/capabilities across providers. Local inference via llama.cpp and Hugging Face Candle with Metal/CUDA acceleration.

A canonical registry normalising names and capabilities across providers is
what lets the rest of the system stop caring which provider is behind a call.
plimsoll has no such layer, so provider knowledge would leak into every caller
the day a second provider arrives.

**What a fix would need**

A provider interface behind the existing executor seam, a capability record per
model (context window, tool support, whether usage is reported and in what
unit), and a resolution step that turns a configured name into a route. The
capability record is the load-bearing part, not the provider count: plimsoll's
bounds are already backend-aware, and that awareness is currently derived from
a hardcoded list of which backends are subscription and which are metered. A
registry would have to carry that fact per model or the cost ceilings silently
become wrong for every newly added route.

**What it would cost**

Substantial, and it is the one axis in this file where the gap is deliberate
rather than accidental. SPEC.md §16 pins the whole executor design to running
on a subscription rather than a metered key, and the single route follows from
that economic constraint. Adding a registry is a week of work that also
reopens the cost model, the usage parser and the pricing path, and it buys
nothing until someone actually wants a second provider. The right entry in
DESIGN-DEBT.md is therefore "known, costed, and not scheduled", with the
capability record flagged as the part that must land first if it is ever
scheduled at all.

> **Amendment, 2026-08-02.** The paragraph above proposes the entry; this makes
> it. Provider and model breadth is deliberately not being taken now. It is
> "not yet" on a trigger rather than "not ever", and the trigger is external:
> someone wanting a second provider. Nothing about the harness gets better on
> the day a registry lands with one route behind it.
>
> The decision was already taken and this section never cites where. SPEC.md
> §11 lists "a provider abstraction layer" among the things deliberately not
> being built, on the ground of "one provider until a second is needed", and
> §16 pins the whole executor design to running on a subscription rather than a
> metered key. So the position here is a restatement, not a new ruling, and the
> only thing added is the sequencing the paragraph above asks for: the
> capability record (context window, tool support, whether usage is reported
> and in what unit) lands first, because plimsoll's bounds are already
> backend-aware and a registry that cannot carry that fact per model makes
> every cost ceiling quietly wrong for each new route.
>
> Not "not ever", because what settled it is a fact about the account this
> harness runs on rather than about its design. The same calculation comes out
> differently for an operator with a metered key and a reason to route
> elsewhere.

> **Correction, 2026-08-02.** "It is the one axis in this file where the gap is
> deliberate rather than accidental", above, is not right. SPEC.md §11's
> "Deliberately not building" list carries three entries that land on axes in
> this file: the provider abstraction layer, "MCP support (add later if a tool
> needs it", and "vector memory, RAG over the repo, semantic search". The
> tool-extension axis below is therefore deliberate on the same authority, and
> the sentence should be read as "the axis whose deliberateness this file
> states", which was true of this file and never true of the project. The rest
> of the paragraph, including the costing, stands.

## A tool-extension ecosystem over an open protocol

<!-- axis: A tool-extension ecosystem over an open protocol -->

*Ledger verdict: plimsoll-gap. This is one of the five axes where plimsoll is
behind and has no answer.*

**What plimsoll does today**

Tool grants are a hardcoded table indexed by step. `plimsoll/loop.py:325`
declares it:

    STEP_TOOLS: dict[str, tuple[dict[str, Any], ...]] = {

with three entries, of which `plimsoll/loop.py:326` is the first:

    "PREPARE": (READ_FILE_TOOL,),

and `plimsoll/loop.py:566` is the only consumer:

    tools = STEP_TOOLS[payload.step]

Two tools exist in total, read and write. Adding a third means editing the
dict, shipping a new release and restarting. There is no registration path, no
discovery, no configuration surface and no protocol. A grep for MCP across all
38 modules returns nothing at all.

The comment above the table, at `plimsoll/loop.py:322`, is worth quoting
because it is often read as the justification for the whole design:

    # COMMIT gets no tools at all: the harness makes the git commit mechanically,

That argument is sound and it is about withholding tools at one step. It says
nothing about why the other two steps have no extension mechanism, which is the
actual gap. The two questions have been conflated.

**Who does better**

goose, decisively, on the client side, at
`/home/edward/Projects/agent-reviews/reviews/coding/goose.md:71`:

    **MCP-first extension architecture** — 70+ extensions via open protocol, ahead of market. **Multi-layer security pipeline** (pattern + ML + LLM adversary + permissions + repetition) is more sophisticated than any competitor reviewed. **Tool shim** for non-tool-capable models. **Local inference** (llama.cpp + Candle with Metal/CUDA) integrated with cloud APIs. **ACP** for inter-agent communication. **Recipes/skills** for declarative task config. **Telegram gateway**. Breadth of vision goes well beyond "LLM wrapper."

And gbrain on the server side, at
`/home/edward/Projects/agent-reviews/reviews/frameworks/gbrain.md:3`:

    > A personal "second brain" that indexes markdown files into Postgres + pgvector for hybrid semantic search, exposed via MCP server and CLI. Built by Garry Tan (YC president).

Both halves of an open protocol are represented in the review set, an ecosystem
to consume and a product published into it, and plimsoll joins on neither side.
Seventy extensions against two is not a gap of degree.

**What a fix would need**

1. An MCP client in the step loop: server configuration, lifecycle, tool
   discovery at session start, and mapping discovered tools into the same
   dispatch that `_dispatch_tool` performs today. The dispatch seam already
   exists and is narrow, which is the one piece of good news.
2. A permission model, and this is the hard part. Today the safety argument is
   that the tool set is closed and auditable by reading one dict. An extension
   path deletes that argument outright. Whatever replaces it has to survive the
   same question the COMMIT comment answers: what stops a tool from mutating
   the worktree after a verify passed and invalidating the receipt the tick is
   gated on? A dynamically discovered tool cannot be reasoned about the way a
   two-entry table can.
3. A decision about the delegate path, where the executor already owns its own
   tool loop and brings its own extensions. Half of this gap may already be
   closed there in practice, and closing it again harness-side would be
   duplicate machinery with two different permission models.

**What it would cost**

Item 1 is real work but bounded: a week for a client that handles stdio
servers, config and discovery, using an existing SDK rather than implementing
the protocol. Item 2 is the expensive one and it is design before code. The
receipt gate is the load-bearing invariant of the whole harness, and an
unaudited tool that can write to the worktree is the sharpest threat to it, so
the honest sequencing is to settle the permission argument first and only then
build item 1. Item 3 is a day of investigation that might make items 1 and 2
unnecessary, which makes it the cheapest thing to do first.

> **Amendment, 2026-08-02.** Deliberately not being taken now, and the decision
> is older than this section: SPEC.md §11 lists "MCP support (add later if a
> tool needs it" among the things deliberately not built, citing `[Pi]`'s
> argument that skills-as-CLI is simpler and right for this scope. This section
> reads as an unanswered gap only because it never cites §11, so a reader in
> three months would take silence for oversight. It is "not yet", and §11's own
> wording gives the condition: a tool that needs it. None has. The two tools
> are read and write, and every other capability a step has is delivered as a
> shell command, which is the skills-as-CLI position in practice. `plimsoll
> finding` and `plimsoll amend-verify` are the evidence that it holds: both are
> load-bearing capabilities handed to a step as argv, with no tool schema and
> no protocol between them and the step.
>
> One thing this does not decide, and the section is right about it. Item 2,
> the permission model, is not postponed by declining item 1. Today's safety
> argument is that the tool set is closed and auditable by reading one dict,
> and nothing about that argument is written down anywhere as a constraint on
> what may be added later. Declining to build the client leaves the question
> unanswered rather than answering it. Item 3 stays the cheapest thing that
> would change this position, because the delegate already owns its own tool
> loop and brings its own extensions, so the gap may be closed in practice on
> the only executor any run has used.

## Structural code context: a repo map that selects what the model sees

<!-- axis: Structural code context: a repo map that selects what the model sees -->

*Ledger verdict: plimsoll-gap. Nothing in plimsoll indexes the repository.*

**What plimsoll does today**

A step receives a fixed payload, and its repository orientation is prose. The
field that carries it is a plain string — `plimsoll/loop.py:172`:

    ``carry`` is the one step-specific field: repo orientation for PREPARE,

    carry: str

(For this axis the ledger cites line 163 of `plimsoll/loop.py`; at that number
the file now carries the payload's `mode` default. The payload's shape is
unchanged.)

There is no index behind that string. Re-counted in this tree today: zero
matches for tree-sitter, repo-map, PageRank or ctags across the 38 modules of
`plimsoll/` — the ledger recorded 34 at the pinned commit, so four modules have
been added since and the count of indexing references is still zero. What a
step knows about the repository is whatever the previous step chose to write
down in the carry.

**Who does better**

aider, and the review names it as the innovation.
`/home/edward/Projects/agent-reviews/reviews/coding/aider.md:71`:

    **Repo map** using tree-sitter + PageRank is genuinely innovative — selects most contextually relevant symbols for the prompt. **Architect mode** (planning + editing models) anticipated the two-phase agentic pattern. **File watcher** triggering on AI-tagged comments bridges IDE and terminal workflows. **Prompt cache warming** (pinging API every 5 min) is a practical optimization unique to Aider.

A tree-sitter plus PageRank repo map selects the most contextually relevant
symbols for the prompt. That is a mechanical answer to "what should this step
see", derived from the code. plimsoll's answer is a hand-written paragraph from
the last step, which is a summary of what the last step happened to notice.

**What a fix would need**

An indexer producing a symbol graph, a ranking over that graph relative to the
item's scope, and one more payload field carrying the selection. The first two
are well-understood and vendored solutions exist. The third is the problem: the
closed payload is an established difference in plimsoll's favour, recorded in
this same ledger, and its value comes from the payload being fixed, small and
auditable. A ranked repo map is none of those — its content depends on the
state of the tree at assembly time, so two runs of the same step on the same
item can receive different context.

The reconciling form is to make the map an artefact rather than a payload
field: generate it, commit it, and let the payload cite it by path. Then the
step's input stays fixed and auditable, and what it points at is versioned.

**What it would cost**

A tree-sitter dependency and grammars for every language the harness might
build in, which for a Python-only tool is a large addition to satisfy a
general-purpose ambition. Plus the payload-determinism question above, which is
the real cost: whichever way it is answered, one of two properties the project
currently advertises gets weaker. Committing the map as an artefact keeps
determinism but adds a generated file to every item's diff, and the scope diff
would flag it on every item that touched code.

> **Amendment, 2026-08-02.** Deliberately not being taken now, and this is the
> one of the four deferred today that is partly "not ever". Nothing above is
> withdrawn: aider's map is a mechanical answer to a question plimsoll answers
> with a paragraph written by the previous step, and that comparison stands.
>
> Unlike the two axes above, no earlier decision covers this one. SPEC.md §11
> rules out "vector memory, RAG over the repo, semantic search", and a
> tree-sitter plus PageRank map is none of those three: it is a static symbol
> graph, not embeddings and not retrieval over prose. So §11 does not decide
> it, nothing else did, and the silence here was silence rather than a
> judgement. What is decided now is the narrow half: the ranked map is ruled
> out **as a payload field**, permanently and not for now, because the closed
> payload is an established difference in this project's favour and a field
> whose content depends on the state of the tree at assembly time takes the
> fixed, small and auditable property away to buy relevance. The artefact form
> this section proposes, generated, committed and cited by path, is not ruled
> out and stays the only shape that would be accepted.
>
> Not being built in that form either, for now, and the reason is that nothing
> has needed it. An item declares its scope, the harness diffs the tree against
> that scope after the item and emits `scope.exceeded` (SPEC.md §16), and
> freeze now refuses a dependency between items whose declared scopes share
> nothing. Declared scope is the cheap answer to "what should this step see"
> and it is already load-bearing. What would change the position is an item
> whose scope spans more of the tree than one step can read, or the harness
> being asked to build in a language nobody here reads, which is also the point
> at which the grammar-per-language cost above stops being hypothetical.

## The stall signal never reaches the progress rendering

<!-- axis: The stall signal never reaches the progress rendering -->

*Ledger verdict: plimsoll-gap, cited on the plimsoll side to `LATER.md`. **The
premise has been fixed since the comparison.** Read this section as the residue
that survives the fix, and re-check the ledger row rather than copying it.*

**What plimsoll does today**

The signal reaches the rendering. `plimsoll/progress.py:281` is the progress
report reading the stall event out of the stream:

    "SELECT data FROM event WHERE run_id = ? AND type = 'stall.detected'"

and it is gated so the banner cannot become permanent wallpaper,
`plimsoll/progress.py:306`:

    def _stall_is_current(conn: sqlite3.Connection, run_id: str) -> bool:

Commit `6bad5e5`, "Say when a run has run out of work, and put the alarm
first", is the change that wired it. The second operator surface was never
unwired, `plimsoll/watcher.py:167`:

    elif etype == "stall.detected":

So the ledger's claim that the progress module carries no stall reference is
true of the pinned commit and false of this tree.

**Who does better**

microsoft-agent-framework, on the surface rather than the signal.
`/home/edward/Projects/agent-reviews/reviews/frameworks/microsoft-agent-framework.md:41`:

    **Python API / .NET API** for library usage. **DevUI** (`devui` package): interactive developer interface with directory-based agent discovery (`agents/weather_agent/__init__.py` exports `agent = Agent(...)`), OpenAI Responses API-compatible backend, streaming, conversation management, OpenTelemetry trace viewer, optional Bearer auth, Developer vs User modes. Launch with `devui ./agents --port 8080`. **A2A protocol** (`a2a` package + `Microsoft.Agents.AI.Hosting.A2A.AspNetCore`): Agent-to-Agent communication with remote agents across platforms and languages. **AG-UI protocol** (`ag-ui` + `Microsoft.Agents.AI.AGUI`): agent-to-user interaction client. **Hosting** (.NET): ASP.NET Core, Azure Functions with Durable Task orchestration, A2A and AG-UI hosting extensions. **Copilot Studio bridge** (.NET + Python) integrates Copilot Studio-built copilots into the framework.

DevUI is a live, streaming, trace-viewing operator surface with conversation
management and an OpenTelemetry trace viewer behind it. plimsoll's two surfaces
are a text report the operator has to re-run, and a watcher that tails events
to a terminal. Both now carry the stall, and neither shows the operator *why* a
run stalled without them going to read the event stream by hand.

**What a fix would need**

The residue is not wiring, it is what an alarm is allowed to be. Today the
banner names the window and the attempts tried; it does not link to the
attempts, the failing verify output, or the diff of what those attempts
touched, all of which the database already holds. A fix would need the alarm to
carry its own evidence — the last attempt's verify output and the scope diff
inline — so that reacting to a stall does not require a second tool and a
schema lookup. That is a rendering change, not a new subsystem, and it is worth
saying plainly that this axis no longer needs a subsystem.

**What it would cost**

Little in code and something real in judgement. Inlining an attempt's verify
output means choosing a truncation, and a truncated failure is how an operator
is misled about the cause. It also makes the progress report substantially
longer at exactly the moment it is most likely to be read on a small terminal,
so the alarm block would need its own budget and a pointer to the full record
rather than the record itself. The larger option — a live surface of the kind
DevUI provides — is a different project: a server, a session model, and an
authentication story the harness has explicitly avoided needing, which is why
this section proposes the rendering and not the server.

---

# Addendum: axes added by hand, outside run `r_f6dca96683df`

**Read this addendum at a lower confidence than everything above it, and do not
cite it as the run's finding.** Everything before this line came out of
comparison run `r_f6dca96683df`: twenty axes against twenty-three reviewed
agents, with acceptance floors on the ruled-out and gap rows so the result could
not be fitted to a favourable answer once it was known, and 100 citations every
one of which was checked to resolve. Nothing in this addendum has any of that.
Each section here is **one source, read by hand, added by an agent on a stated
date, with no second reader, no floor, and no sampling frame.** One source
cannot establish that nobody else does a thing, so no section here may say
"nobody in the review set" and none does. The verdicts are the addendum author's
own, in the ledger's vocabulary but not from the ledger, and they are worth
exactly what one agent's reading is worth.

An axis in here that read as though it had come out of the run would damage the
argument the twenty above it are making, which rests entirely on having been
produced under constraints that could have embarrassed it.

## Shared documents as a store, where a tracker gives every decision its own object

<!-- axis: hand-added 2026-08-02 by an agent, from one source; NOT a row of r_f6dca96683df's ledger -->

*Source: `/home/edward/skills/wayfinder_skill.md`, a third-party agent skill for
planning work too large for one session as a map issue on a tracker with
decision tickets as child issues. Read in full on 2026-08-02, at this tree's
`119419b`. It is a skill, not a running agent, so unlike the twenty axes above
there is no implementation behind it and every claim about it is a claim about a
document's prose.*

*Verdict, mine and not the ledger's: **plimsoll-gap**, on one rule out of the
seven mechanisms compared. On five of the seven plimsoll is level or ahead. The
gap is narrow and it is not a missing feature: it is a design rule plimsoll
already holds, applies in two places, and does not apply in the two places its
own measurements say are costing it the most.*

**What plimsoll does today**

Most of wayfinder's mechanism is already here under other names, and the mapping
is close enough to be worth stating before the gap, because the gap is only
legible against it.

*Claim by assignment, before any work.* The skill: *"A session **claims** a
ticket by assigning it to the dev driving the map, **first**, before any work,
so concurrent sessions skip it. That assignee _is_ the claim: an open,
unassigned ticket is unclaimed."* plimsoll's is `plimsoll/queue.py:352`:

    def claim(

taking state and claim in one UPDATE, `plimsoll/queue.py:360`:

    """``ready`` → ``running``, taking the claim and its first heartbeat.

plimsoll is ahead here and the difference is expiry. Wayfinder's claim is an
assignee and nothing reaps it, so a session that dies holds its ticket until a
human notices. `plimsoll/queue.py:404` reaps, `plimsoll/queue.py:414`:

    A running item whose heartbeat is older than ``ttl_s`` lost its worker.

*The frontier as the open, unblocked, unclaimed set.* The skill: *"A ticket is
**unblocked** when every ticket blocking it is closed; the **frontier** is the
open, unblocked, unclaimed children."* plimsoll computes the same set in two
halves. Unblocked is `plimsoll/queue.py:226`:

    " WHERE d.item_id = ? AND p.state <> 'done'",

promoted by `plimsoll/queue.py:232`, and open-and-unclaimed is the state itself,
since claimed means `running`. The driver takes the head of exactly that set,
`plimsoll/lifecycle.py:607`:

    "SELECT id FROM item WHERE run_id = ? AND state = 'ready'"

*One ticket per session.* The skill: *"**never resolve more than one ticket per
session** — with the exception of research tickets."* plimsoll's unit is finer
than the brief that prompted this axis assumed: it is one session per item
**attempt**, not per item. `plimsoll/executor.py:175`:

    # Every attempt begins at PREPARE: resume only within an attempt,

and `plimsoll/executor.py:177`:

    self.sessions.pop(item_id, None)

Within one attempt the delegate does resume across steps
(`plimsoll/executor.py:193`), which DIVERGENCES.md D14 records and SPEC.md §16
was amended to admit. So plimsoll is stricter than wayfinder across items and
retries, and looser within an attempt.

*The destination fixed before anything else.* The skill: *"The destination
varies per effort, and naming it is the first act of charting"*, and *"The
destination fixes the scope"*. plimsoll fixes it at INTERPRET, before PLAN
exists, as the first of six mandatory sections, `plimsoll/interpret.py:50`:

    SPEC_SECTIONS = ("Goal", "Mode", "Acceptance", "Scope", "Out of scope", "Environment")

and holds it fixed for the run's whole life, `plimsoll/interpret.py:77`:

    "description": "One paragraph. On an open run, the frozen goal, verbatim.",

The section list is worth reading beside the skill's map body, which is
Destination, Notes, Decisions so far, Not yet specified, Out of scope. Two
documents that have never met agree on Goal/Destination and on Out of scope as
mandatory, named, top-level sections. That is convergence, not influence.

*Out-of-scope work that never graduates.* Here the brief that prompted this axis
was wrong in a way worth recording. plimsoll writes an `## Out of scope` section
(`plimsoll/interpret.py:333`) and **nothing ever reads it**: grepping the package
for `out_of_scope` finds INTERPRET rendering it, the three `e2e_*` scripts
feeding it in as fixture input, and `plimsoll/scope.py:42`'s identically named
function, which is per-item file globbing and a different thing entirely. No
consumer. plimsoll's actual never-graduates mechanism is the dead-end ledger,
`plimsoll/plan.py:1533`:

    """The dead-end ledger: every ruled-out claim, in recorded order."""

refusing a restatement at `plimsoll/plan.py:1612`:

    if statement in ruled_out:

That is a stronger mechanism than wayfinder's, which is a bullet in a markdown
section and a rule telling the agent to respect it. It is also reachable from
less: see the fog-of-war comparison below.

*Refer by name, not by id.* The brief called `repo.commit_subject` the lesson
behind this rule and that is not quite what happened. Wayfinder forbids the bare
id: *"A wall of `#42, #43, #44` is illegible; names read at a glance."*
plimsoll's commit subject has always carried both, id first, and today's fix
(`f2b7c9c`, `cd2e5f2`) did not replace an id with a name. It bounded the name.
`plimsoll/repo.py:252`:

    def commit_subject(item_id: str, statement: str) -> tuple[str, bool]:

against `SUBJECT_COLS = 72`, because a 500-character statement on line 1 defeats
`git log --oneline`. The two rules agree on the destination and arrive from
opposite directions: wayfinder is fixing ids that carry no meaning, plimsoll was
fixing names that carry too much. plimsoll has exactly one path that emits what
wayfinder forbids, `plimsoll/repo.py:294`:

    return f"{item_id}:", bool(statement)

reached only when the id alone fills the 72 columns, and the code says so.

*What resolving a unit of work means.* This is the one place where neither side
has a gap and the difference is the unit. Wayfinder resolves by *"post the
answer as a **resolution comment**, **close** the issue"*: no verification,
because a decision has nothing to verify against. plimsoll ticks only on a
receipt whose exit code is 0 **and** whose tree matches the tree in front of it,
`plimsoll/receipts.py:253`:

    if receipt_tree != tree_sha:

Wayfinder plans and hands off; plimsoll builds. Neither owes the other its gate.

**Who does better**

Wayfinder, on one rule, stated at `/home/edward/skills/wayfinder_skill.md:23`:

> The map is an **index**, not a store. It lists the decisions made and points at
> the tickets that hold their detail; a decision lives in exactly one place — its
> ticket — so the map never restates it, only gists it and links.

That is plimsoll's dominant merge-conflict source, written down as a design rule
by a document that has never seen plimsoll. The measurement is in
PARALLEL-BUILD.md §3 and its 2026-08-02 correction: of `r_b2c588921361`'s 55
build-item pairs, 39 collide across all files and 36 of the 39 collide only in
`DIVERGENCES.md`, the one ledger every item was told to append a row to.

Re-derived today, 2026-08-02, by running `scripts/commutability.py` over four
run roots under `/home/edward/Projects/scratch` (the copies under `evidence/`
hold documents, not state databases, so they cannot be measured), because the
generality of the shape is the whole point and one run does not show it:

| run | pairs | collide, all files | collide, code only | what drove it |
|---|---|---|---|---|
| `r_b2c588921361` fixrun | 55 | 39 | 6 | `DIVERGENCES.md` 36, `tests/test_spec_amendments.py` 4 |
| `r_5568723a3f33` spec-audit | 36 | 18 | 0 | `COVERAGE.md` 15, `RULED_OUT.md` 8 |
| `r_f6dca96683df` comparison | 6 | 1 | 0 | `COMPARISON.md` 1 |
| `r_f0d47e59d627` todo-run | 55 | 0 | 0 | nothing |

The collision measure is the hunk-overlap one, the same measure §3 of
PARALLEL-BUILD.md reports, so these numbers are comparable to the 36-of-39
above. The driver counts are pairs-per-file and a pair colliding in two files is
counted in both, so they need not sum to the pair count: the fixrun's remaining
two driver rows, one pair each in `plimsoll/cli.py` and `plimsoll/loop.py`, are
the only code collisions in the entire table that are not a shared artifact.

Three different runs, four different documents, one shape: **every collision
recorded in this project's history is two items writing one document, except six
in the fixrun, and four of those six are one test file that one item created and
three others edited.** Independent code changes by different items essentially
never collide. Shared artifacts always do.

plimsoll already holds the rule and applies it twice. Findings, `SCHEMA.md:177`
(the file is under concurrent edit as this is written, so read the quote and not
the number):

> set reads their directories and produces the merged artifact. Findings need
> nothing at all — they already go through SQLite, and `FINDINGS.md` is
> regenerated whole from the table on every insert.

and assumptions, DIVERGENCES.md D8, decided 2026-08-01 and fixed in `efc7c85`:
*"The table is now the record and the file a rendering of it, in the shape
`findings.py` already had"*. Two documents, both converted, both for exactly
wayfinder's reason.

It does not hold for `DEVLOG.md`, where the departure is explicit and reasoned,
`plimsoll/audit.py:172`:

    later entries append beneath it. So ``regenerable: false`` — the log is

and the cost of that departure is visible in the code that pays it: a creation
race that lost an entry in 195 of 200 trials, closed by an `fcntl.flock` on the
file itself, `plimsoll/audit.py:217` (`4eaa950`, "make the DEVLOG creation
exclusive, not just the append"):

    fcntl.flock(fd, fcntl.LOCK_EX)

A lock is what you need when a document is a store. A rendering of a table needs
no lock, because there is no shared file to race for. **A change making the
`DEVLOG.md` half of this true is in flight on another branch as this section is
written; it is not in this tree at `119419b`, and nothing here should be read as
saying it has landed.**

And it does not hold at all for the per-run ledgers, which are the expensive
case and the one nothing is in flight for. `DIVERGENCES.md`, `COVERAGE.md`,
`RULED_OUT.md` and `COMPARISON.md` are documents a **checklist** invented, per
run, and instructed every item to append to: the fixrun's item briefs each end
*"fill the D9 Decision cell in DIVERGENCES.md"* and so on down the run. The
harness has no idea these documents exist. It cannot render what it does not
know the schema of, so the two conversions it has done do not generalise to
them.

One more comparison, on the section that is nominally plimsoll's strength.
Wayfinder's fog of war, *"the dim view of decisions and investigations you can
tell are coming but can't yet pin down"*, graduates into tickets as the frontier
advances, by step 5 of the working procedure. plimsoll's counterpart is
`grow_frontier` (`plimsoll/plan.py:1544`) on an open run, and by design it is
the better of the two: it re-runs the five freeze validations over old and new
items together, it is gated on the autonomy preset, and it consults the dead-end
ledger before it will accept a statement. The brief that prompted this axis
asked me to establish rather than assert that plimsoll's is the weaker. It is
weaker, and for a reason worse than design.

**`grow_frontier` is called by nothing.** Not by `run_loop`, which reaches
`stall.check_stall` on the open-mode branch and no growth path; not by any CLI
subcommand; not by any step tool, since `STEP_TOOLS` offers read_file and
write_file only. Its only callers in the package are
`plimsoll/e2e_open.py:270`, a scripted demonstration, and the tests. So the fog
never graduates on a real run, whatever the map says, and the dead-end ledger's
refusal above is exercised only where nothing real calls it. This is not a new
failure class. It is the one this project has already named, `LATER.md:106`:

> ## The failure mode of this codebase is unreachable machinery, not broken machinery

**What a fix would need**

1. **`DEVLOG.md` as a rendering.** A table, a writer, a regeneration, in the
   shape `findings.py` and `assumptions.py` already have. In flight on another
   branch as this is written, so the cost is being paid rather than estimated.
   It removes `plimsoll/audit.py:217`'s flock as a side effect.
2. **The per-run ledger, which is the real one.** Nothing generalises here,
   because the harness does not know these documents exist. The two candidate
   shapes are a generic per-run contribution table (run_id, item_id, key,
   value), rendered by a declared template the checklist names, or a
   freeze-time refusal: no two items may declare the same document as a write
   target. The second is much cheaper and closes the measured case in all four
   runs above, since every collision in the table is two items and one file.
   It also needs something plimsoll does not currently require, which is that
   an item declare where it writes. `item_scope` exists and is *advisory*
   (`SCHEMA.md`, "an item whose staged footprint falls outside its patterns
   emits `scope.exceeded` *after* `commit.made`"), so the declaration exists
   but is not a promise, and a refusal built on it would refuse only the
   honest.
3. **`grow_frontier` reached, or deleted.** Either a step tool the model can
   call on an open run, gated on `auto_grow` exactly as the function already
   is, or an operator subcommand, or the honest alternative of removing a
   validated, tested, preset-gated function that no run has ever executed.
   Which of the three is right is a question about what open mode is for, and
   this section does not answer it.

   > **Amendment, 2026-08-02, `da34e7e`.** Answered, and none of the three was
   > right. A step tool puts frontier growth inside an item's session, where the
   > model holds one item's context and not the run's findings. A subcommand
   > needs an operator, and an unattended open run is exactly the case the
   > mechanism exists for. Deletion was the honest alternative only while the
   > function had no reachable caller. The fourth option, which this list did
   > not contain, is the run driver itself: `lifecycle.run_loop` already
   > distinguishes "nothing ready, everything done" from "nothing ready, work
   > parked", and on an open run the first of those is a question rather than
   > an ending. Growth is asked there, bounded by `auto_grow` on the preset, by
   > having findings to grow from at all, by three rounds counted off the event
   > stream so a resume gets no fresh budget, and by the planner declining,
   > which is the intended terminator. Deliberately not bounded by the stall
   > detector or the §5 ceiling: SPEC.md says of both that they alert and the
   > run continues, so gating growth on either would convert a signal into a
   > stopper.

**What it would cost**

Item 1 is a day and it is already being spent. It has one real decision in it
that the FINDINGS conversion did not face: a devlog entry is model prose about
work already committed, and a regenerated file rewrites history that a human may
have read and a git history has already recorded. Regenerating whole is right
for a table and wrong for a log, so the likely landing is append-only rows plus
a rendering, which gets the no-lock property without claiming the file can be
rebuilt from nothing.

Item 2 is where the estimate stops being honest. The refusal is genuinely
cheap, an hour inside `validate_checklist`, and it is a **planner** constraint
dressed as a harness one: it does not stop two items from colliding, it stops a
planner from being allowed to ask for it, and the planner routinely asks for
exactly that because a per-run ledger is a reasonable thing to want. The generic
contribution table is a week and it is a schema-shaped answer to a
prompt-shaped problem: it buys the harness a rendering pipeline for documents
whose schema a model invents at PLAN time and may change at item four. I would
not build it. The cheap refusal plus a documented convention (a run's ledger is
written by one triage item that reads its siblings' output, which is exactly
`SCHEMA.md:176`'s join node) gets most of the value for none of the schema.

Item 3 costs nothing to decide and is worth more than either. It is also the
only one of the three that this addendum's single source pushed to the surface,
and it was found by grepping for callers rather than by reading the skill, which
is the right level of credit to give a one-source axis.

---

## `repomap._NOT_CODE_SUFFIXES` is a language list in the module that refuses language lists

Filed 2026-08-05, alongside the fix that introduced it.

`repomap.py`'s premise is that the standard library parses Python and nothing
else, and that everything else in the tree reaches the map as a path and a size
with no claim to have been understood. The suffix set breaks that premise once,
for one sentence: whether a tree with no Python is a tree whose code the map
cannot read, or a tree with no code in it at all. Both sentences are true
somewhere and the wrong one is actively misleading, which is why the
distinction is worth making.

It is arranged to fail safe, since membership is what *downgrades* the warning,
so an unknown suffix and a file with no suffix both keep it. It decides no
ranking and no selection. It is still the second place in this codebase carrying
a hand-maintained list of what a language looks like, alongside
`repo.DERIVED_ARTEFACT_PATTERNS`, and it will go stale. If a third appears they
should become one table with one owner rather than three that quietly disagree.

---

## Not an instance of the dead-machinery signature (2026-08-06)

Two mechanisms for one defect, at emission and at the verdict, were checked for
redundancy and both kept: the emission probe cannot see a criterion made true by
`SPEC.md`, `ASSUMPTIONS.md` or `checklist.yaml`, which the harness writes between
the two moments. What was removed instead was their disagreement. They now read
one recorded measurement (`interpret.completed.probed`) rather than two
derivations of it.

Recorded here because the count of instances is only useful if something can be
checked against it and found not to be one.
