# plimsoll compared to other agent harnesses

What plimsoll does that the reviewed field does not, what it shares with the
field, and where it was behind. Written for someone deciding whether this
project is interesting to them.

## Where these claims come from

`evidence/comparison/` holds a documentary comparison between plimsoll and **23
open-source agent projects** (aider, cline, goose, crewai, openclaw, nullclaw,
plandex, hermes-agent, memu, gbrain and others). Both trees were read in place,
read-only, each pinned at a commit its own review records. The deliverable is
`evidence/comparison/COMPARISON.md`, 790 lines over 20 axes, backed by
`FINDINGS.md` at 2,369 lines. Every claim in it carries a file-and-line citation
into the subject it is about.

Two things to know about its status. It was itself produced by a plimsoll run,
which makes it a worked example as well as a document. And it is **pinned at
commit `c4616ea`**, so the gaps it recorded are the gaps as of that reading;
this page tracks what has changed since and says so per row.

An honest note on method, because it bears on how much to trust the rest. On one
axis the comparison checked plimsoll's own `LATER.md` claim against the source
and found the project had **overstated its own defect**, then corrected it
downward. It is not a document written to flatter its subject.

---

## What plimsoll does differently

Six axes where the comparison found a difference it could establish with
citations on both sides.

| # | Difference | What it means in practice |
|---|---|---|
| 1 | **Provenance-stamped generated documents** | Every file the harness renders carries a stamp. An unstamped file is treated as human-authored and becomes read-only: the harness refuses to overwrite work it did not write, rather than assuming it owns the tree. |
| 2 | **Agent commits carry a distinct unsigned identity** | Work done by an agent is committed under an identity that is not yours, with a mechanically derived subject. `git log` tells you who did what without you having to remember. |
| 3 | **The harness runs the verify, outside the agent** | The check that decides whether work is done is executed by the harness, not by the thing being checked. An agent cannot report its own success. |
| 4 | **A fresh session per step, with a closed payload** | Each step gets a newly assembled, fully specified prompt rather than one long conversation compacted in place. A step is reproducible because its inputs are pinned. |
| 5 | **A plan frozen after validation** | The checklist is validated, then frozen. Growth past it is gated on a ledger of what has already been ruled out, so a loop cannot quietly re-plan its way around a problem. |
| 6 | **Ruled-out results are first-class** | "We tried this and it does not work" is a ledger entry that gates re-planning, not a sentence in a log that the next iteration never reads. |

The through-line is that **a claim of progress has to be earned by something the
agent does not control**. Everything above is a different application of that
one idea.

---

## What plimsoll shares with the field

Nine axes that looked like differences before the reviews were read against
them, and did not survive. They are listed because a comparison that only
reports wins is not a comparison.

| # | Capability | Verdict |
|---|---|---|
| 7 | Explicit item state machine, claim expiry, append-only retry history | Also in the field |
| 8 | Secrets made unreachable by shadow-mounting `.env` to `/dev/null` | Also in the field |
| 9 | Autonomy as configurable flags bundled into named presets | Also in the field |
| 10 | Declarative success checks gating completion | Also in the field |
| 11 | Checkpointing, resume and rewind of workspace state | Also in the field |
| 12 | Typed and structured validation at the seams | Also in the field |
| 13 | Enforced iteration and cost budgets on a long-running loop | Also in the field |
| 14 | Detached operation with a heartbeat and a scheduled service | Also in the field |
| 15 | Stall detection on open-ended work | Also in the field |

---

## Where plimsoll was behind

Five gaps, four since closed. The dates are when the closing work merged.

| # | Gap | Status |
|---|---|---|
| 16 | **A persistent memory store, and invalidation of what it holds** | **Closed 2026-08-04.** `plimsoll/memory.py`, schema v22: durable/volatile split, a probe carried by every volatile entry, re-probe at the first step of every run. The comparison quoted `LATER.md` saying "There is no `plimsoll/memory.py`". There is now. |
| 17 | **Provider and model breadth** | **Closed 2026-08-05.** Four routes (`claude-cli`, `codex-cli`, `api`, `openrouter`) over a `Backend` seam that declares what each one is, plus per-step model tiering. The calls that author proof are refused a cheaper model by name. |
| 18 | **A tool-extension ecosystem over an open protocol** | **Open, deliberately.** See below. |
| 19 | **Structural code context: a repo map** | **Closed 2026-08-05.** `plimsoll/repomap.py` ranks the tree by the item's declared scope first, then import edges. Python only, and the map says so in its own header rather than implying generality. |
| 20 | **The stall signal never reaches `progress`** | **Closed.** Of the two operator surfaces, one always carried it; the other now does too. |

### Why 18 is still open

MCP-style tool extensions would let a step reach a database, a browser or an
issue tracker, and there are real cases for it. It also cuts against the
mechanism in row 4. A tick means *a verify exited 0 against this exact tree*,
which is checkable because a step's inputs are closed. A tool whose result
depends on external state makes a step's behaviour depend on something that is
neither in the tree nor in the receipt, so the same verify could pass on Tuesday
and fail on Wednesday with nothing in the record explaining it.

The comparison declined to settle whether a closed tool set is a gap or the
point, and recorded only that the capability is absent. From inside the receipts
discipline it is the point. That is a judgement, and it is reversible if the
need becomes concrete.

---

## Limits of this comparison

- **It compares against reviews, not against running the other projects.** An
  absence in a review is weaker evidence than a presence, and the document says
  so where it matters.
- **The reviews are snapshots.** Each is pinned, one as stale as 2025-10-03.
  Anything moving fast will have moved.
- **Twenty axes is not the whole design space.** They were chosen before the
  reviews were read against them, which protects against fitting the axes to a
  flattering result, and means axes nobody thought of are missing rather than
  ruled out.
- **Four of the five gaps closed within two days of the comparison being run**,
  which says something about how recent this project is and should temper any
  reading of the rows above as settled.
