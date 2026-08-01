# Superseded clauses for D2, D3, D5 and D9

Item `i_e939cbb24556`. A locating-and-transcribing note, not an amendment: no
line of `SPEC.md` was changed by this item, and every line number below was read
off the tree at the time of writing. The four amendments are later items; this
file is their input, so re-grep the quoted phrase if a number has drifted.

Sibling notes: `parts/seams-a/notes.md` (D10, D7, D11) and
`parts/seams-b/notes.md` (D6, D8, D1) locate the code fixes.

---

## The rule these four amendments run under

`DIVERGENCES.md:21-26` governs all four, and it is the reason none of them is a
deletion:

> Nothing here is resolved by deleting a clause. A superseded clause stays in
> `SPEC.md` with an amendment note beside it recording what we do instead and
> why, on the same principle the harness applies to itself: `finding.supersedes`
> keeps the corrected claim, `verify_cmd.supersedes` keeps the replaced test
> with the finding that justified it. A spec we silently rewrite is a spec whose
> history we cannot audit, and the reasoning is the part we will want back.

So each amendment adds a note dated 2026-08-01 beside the clause, citing
`DIVERGENCES.md` as the source, and leaves the superseded text in place.

---

## D2: `max_step_cost` (4× running median step) is absent

**Ledger row.** `DIVERGENCES.md:43` — "§3's `max_step_cost` (4× running median)
is absent", status open, proposed verdict *fix spec*.

**Superseded clause.** `SPEC.md:499`-504:

> Cost caps are relative, per §5: `max_step_cost` trips at 4× the running median
> step, `max_item_cost` at 3× the running median item. Neither arms until 5
> samples exist; before that a conservative absolute applies. A cap set below the
> observed median is a configuration error and the harness says so at startup
> rather than discovering it at step 4 of iteration 3, which is what cost fractal
> $16.83 for no output.

**A section-number discrepancy worth knowing before editing.** The checklist
item calls this "§5 `max_step_cost`", the ledger calls it "§3's". Both are
defensible and the ledger is the more literal: the block at `SPEC.md:499` sits
inside §3 (§3 runs `SPEC.md:322` to `SPEC.md:589`; §5 opens at `SPEC.md:673`),
and it says "per §5" because §5 carries the sibling statement of the same rule
at `SPEC.md:681`-683:

> **Caps default relative to observed cost**, not absolute. The harness knows
> the running median; a cap set below it is a configuration error and should say
> so at startup.

The amending item should note beside *both* sites, or note beside `SPEC.md:499`
and cross-reference `SPEC.md:681`. Amending only one leaves the other standing
as unqualified spec.

**Recorded reasoning** (`DIVERGENCES.md:108`-113, "Fix spec"):

> **D2 and D3** are one family, and the decision that overtook them has already
> been made: on a subscription backend the dollar figures are notional, so a cap
> expressed in dollars measures nothing. §5's own unit table argues against §5's
> own cap clauses. The amendment should rewrite the family in wall-clock and
> iterations and record that `max_step_cost` was dropped because the unit was
> wrong, not because the bound was unwanted.

The unit table it refers to is `SPEC.md:719`-722: API metered → USD; CLI on a
subscription → **wall-clock hours and iterations, not dollars**. That is the
clause arguing against its own neighbours, and it is where the replacement units
come from.

**Already known here before the audit.** `LATER.md:6`-11 carries the entry, and
`LATER.md:170`-171 confirms it is D2. The `LATER.md` entry treats it as deferred
work with a ready seam ("`loop.run_item` already checks spend after every
`run_step`"); the amendment supersedes that framing, because the seam being
ready was never the obstacle.

---

## D3: the startup cap-versus-median check is absent

**Ledger row.** `DIVERGENCES.md:44` — "§5's startup check that a cap sits above
the observed median is absent", status open, proposed verdict *fix spec*.

**Superseded clause, in three places.** The ledger attributes D3 to §5, but the
sentence is stated three times and an amendment note is owed at each:

1. `SPEC.md:501`-504 (§3, the tail of the D2 block quoted above): "A cap set
   below the observed median is a configuration error and the harness says so at
   startup rather than discovering it at step 4 of iteration 3, which is what
   cost fractal $16.83 for no output."
2. `SPEC.md:682`-683 (§5): "a cap set below it is a configuration error and
   should say so at startup."
3. `SPEC.md:711`-712 (§5, inside the run-ceiling defaults): "a cap set below
   observed cost is a configuration error and the harness says so at startup."

Site 3 sits inside the §5 ceiling paragraph that D1 is separately implementing,
so the D1 and D3 items touch adjacent text. Sequence them, or expect a conflict.

**Recorded reasoning.** Same passage as D2 — `DIVERGENCES.md:108`-113. They are
explicitly one family and one decision, not two. The startup check is not wrong
in shape; it is a check on a quantity (a dollar cap against a dollar median)
that the subscription runs do not have, so it moves to wall-clock and iterations
with the cap it validates.

**Already known here.** `LATER.md:12`-16, confirmed as D3 by `LATER.md:170`-171.
That entry records the reason it was never built in 1a — "There is no startup
surface in 1a until the run driver exists" — which is a scheduling reason, not
the unit reason. The amendment supersedes it on the unit.

---

## D5: `LATER.md` has no writer

**Ledger row.** `DIVERGENCES.md:46` — "§7's `LATER.md` scope tripwire has no
writer", status open, proposed verdict *fix spec*.

**Superseded clause.** `SPEC.md:896`, the written-by column of §7's operator
files table:

> | `LATER.md` | what was in scope creep's way | loop, when work is not traceable to the spec |

The superseded part is "loop", i.e. the harness. The rest of the row stands. The
supporting paragraph at `SPEC.md:916`-919 states the mechanism and is *not*
superseded — the tripwire is still the tripwire, only the hand on it changes:

> `LATER.md` is the scope tripwire: anything the loop wants to build that is not
> traceable to a checklist item goes here instead of into the diff. Paired with
> §1's rule that the checklist is an input, this is what stops a build from
> quietly becoming a different build.

**Recorded reasoning** (`DIVERGENCES.md:115`-118):

> **D5** asks for a `LATER.md` written by the harness. It has been maintained by
> hand throughout and that has worked; the entries in it are judgements about
> scope, which is the kind of thing the operator should be writing. The clause
> should say so.

Two claims to preserve in the note: the empirical one (hand-maintained
throughout, and it worked) and the principled one (a scope judgement is the
operator's to make). The second is why this is *fix spec* rather than deferred
work.

---

## D9: the `llm-backends` transport seam is unused

**Ledger row.** `DIVERGENCES.md:50` — "§12's `llm-backends` transport seam is
unused; the harness drives the SDK", status open, proposed verdict *fix spec*.

**Superseded clause.** §12 opens at `SPEC.md:1057` and its decision line is
`SPEC.md:1059`-1060:

> **Decision: `~/Projects/llm-backends` is the transport layer. The harness does
> not touch provider handling.**

The seam it declares is `SPEC.md:1090`-1104, ending "Everything below it stays
`llm-backends`' problem." The `Turn` / `Response` / `Usage` shape in that block
was built and is right; the sentence beneath it about what lies below `Turn` is
what the implementation contradicts.

**Recorded reasoning** (`DIVERGENCES.md:120`-123):

> **D9** describes `llm-backends` as the transport seam. The harness imports the
> provider SDK directly and keeps its own price table, and the reason is already
> recorded in `LATER.md`: the `claude_cli_interface` path drops the usage data
> this project exists to record. That is a defensible choice badly described.

**Correction the amending item needs.** That passage's citation is wrong. The
reason is *not* recorded in `LATER.md` — the only mention of the seam there is
`LATER.md:194`, a one-clause item in a list summarising this same audit ("the
declared transport seam is unused"), which carries no reasoning. The reason is
recorded in `SPEC.md:1357`-1360, in §16:

> **Usage must be parsed, not inherited.** `claude -p --output-format json`
> reports usage and `total_cost_usd` — fractal read cost from this exact
> surface. `llm-backends`' wrapper throws it away, so `DelegateExecutor` parses
> the JSON itself rather than routing through `claude_cli_interface`.

So the amendment note beside §12 should cite `SPEC.md:1357` (§16) as where the
project already reasoned this out, alongside `DIVERGENCES.md`. It also makes the
amendment narrower than it first looks: §16 already says the right thing, and
§12 is the section that never caught up. "A defensible choice badly described"
is precisely accurate.

---

## Cross-cutting

- Amendment sites cluster: D2 and D3 overlap at `SPEC.md:499`-504 and again in
  §5 at `SPEC.md:681`-683 and `SPEC.md:711`-712, and D3's third site is inside
  the paragraph D1 is implementing. D5 (`SPEC.md:896`, `SPEC.md:916`) and D9
  (`SPEC.md:1057`-1104) are disjoint from everything.
- D2 and D3 share one reasoning passage and one decision. Two notes may say the
  same thing twice; one note cross-referenced from the other site is likely
  better, and either way they must not disagree.
- Every note is dated **2026-08-01** and cites `DIVERGENCES.md`. Nothing is
  deleted, per `DIVERGENCES.md:21`-26.
- `LATER.md` is a *source* for D2 and D3 (their entries pre-date the audit) and
  a *subject* for D5. Do not let the D5 amendment invalidate the D2/D3 citation.
