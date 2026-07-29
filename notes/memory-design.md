# Memory invalidation — worked up against SPEC.md §6

Design notes, 2026-07-29. §6 is five bullets and a diagnosis; this is the
shape they imply once you look at what is already built and where the failure
can still get in. Nothing here is implemented. `SPEC.md` is the design
document, so the §6 amendments at the end are proposals, not applied edits.

The target to beat is one number: **~$77** of fractal's $272.75, spent
building substitutes for a command it could by then have run.

---

## 1. The failure has three routes, not one

§6 and the assessment both describe the Docker incident as a caching failure.
It is worth separating the routes, because they need different defences and
only one of them is closed today.

**R1 — the record went stale.** A fact is stored, time passes, the world
changes, the record is trusted. Closed by mandatory re-probe.

**R2 — the fact was misfiled at write time.** A volatile fact enters the
durable class and no re-probe rule ever touches it again. This is what
fractal actually did: it did not store `docker: absent` and let it age, it
wrote *"Do not re-derive this each iteration, and do not try to install
Docker."* That is decision-shaped prose — an instruction, not an observation
— and it was correct to keep an instruction durably. The error was that the
instruction had a mutable fact welded into it. **A TTL would not have helped**,
because nothing about the entry marked it as expiring.

**R3 — the fact is embedded in a frozen artifact.** Not fixed by either of
the above, and this is the one the harness has now (§3 below).

R1 is closed. R2 and R3 are open, and R2 is the one that cost the money.

---

## 2. What is already built, and it is more than §6's status implies

`build_harness/environment.py` is the volatile half done the cheapest
possible way: **it holds no cache at all.** It probes `git, node, npm, cargo,
go, docker, make` plus the OS and interpreter, every `Fact` carries the
command that re-derives it, and absence is a fact rather than an error. R1
cannot recur through this module because there is nothing to go stale.

`interpret.py` already carries the structural precedent the durable store
needs. INTERPRET's `emit_spec` tool declares:

```python
"environment": {"type": "array", "items": {
    "type": "object", "required": ["fact", "probe"], ...}}
```

An environment entry **cannot be emitted without the command that re-derives
it.** That is the §6 rule enforced at the tool boundary rather than asked for
in a prompt, and it is the model the rest of this design copies.

So the gap is not "memory is unbuilt." It is: the durable side has no store,
nothing enforces the split at write time, and the observations that *are*
taken fresh reach the loop by a route that re-freezes them.

---

## 3. The finding: the frozen document is itself the cache

Trace how a probed fact reaches a step today.

`cli.py:130` calls `env_probe.render()` once, at `harness run` start. The
rendered block goes into the INTERPRET prompt and the PLAN prompt. INTERPRET
writes it into `SPEC.md`'s `## Environment` section. `_commit_preamble`
commits that. Then:

- `SPEC.md` is generated, and §1 **freezes** it.
- Nothing re-runs `env_probe`, or any command in `## Environment`, for the
  rest of the run.
- `lifecycle.resume()` re-probes nothing — it is a named delegation to
  `run_loop`, deliberately, because per-item resume needs no checkpoint
  beyond the queue.

One thing does re-probe, and it matters. `toolchain.py`'s preflight calls
`shutil.which` **fresh, per item, with no cache**, for the binaries an item's
`verify` commands name, and parks the item at exit 2 on a definite miss. So
the *verify* boundary already re-derives the facts it depends on and fails
safe. What has no such check is the **execute** boundary — where the model
reads `## Environment`, sees `docker: ABSENT`, and decides to build a
substitute. That is where fractal's $77 went, and it is reading a frozen
document.

So on any run that outlives the minute it started — and a run is designed to
last days, survive its own death, and resume — every step after the first is
planning against **facts observed once and then frozen into a document that
§1 forbids correcting.**

That is fractal's failure with the serial numbers filed off. Fractal had a
memory file saying "no Docker." The harness has `SPEC.md ## Environment`
saying `docker: ABSENT`, written at minute 0, read by every subsequent step,
carrying a probe command that nothing ever runs. The freeze makes it *worse*
than fractal's version, not better: fractal's memory file could at least be
overwritten.

**The probe commands in `## Environment` are, right now, decoration.** They
are recorded honestly and never executed. That is the single most concrete
thing to fix, and it is smaller than building a memory store.

---

## 4. Design

### 4.1 No fact is served from an observation this run did not take

That is the rule, and it is deliberately shaped like the one fractal held for
28 iterations under budget pressure — *no box is ticked on a verification that
did not happen.* Same structure: the record may exist, and it still does not
entitle you to act on it.

Note what it does **not** say. Observations are stored, permanently and
append-only — §4.4's contradiction check needs the previous value, and the
history of what this box looked like across runs is evidence worth keeping.
The rule constrains what may be **served as current fact**, not what may be
written down. A stored observation is evidence of what was true once; it is
never promoted to a belief about now.

The inversion that makes this hold: today a fact carries a probe, so the fact
is the object and the probe is an attribute of it. Flip the ownership. The
probe is the durable object — it is the thing that stays true, because a
command that re-derives a fact keeps working when the fact changes. An
observation is a dated reading of one, valid for the run that took it.

```sql
CREATE TABLE probe (                    -- volatile: the re-derivation
  id       TEXT PRIMARY KEY,
  scope    TEXT NOT NULL CHECK (scope IN ('global','project','run')),
  name     TEXT NOT NULL,
  command  TEXT NOT NULL,               -- re-derives the fact
  UNIQUE (scope, name)
);

CREATE TABLE observation (              -- append-only, one per probe per run
  id          TEXT PRIMARY KEY,
  probe_id    TEXT NOT NULL REFERENCES probe(id),
  run_id      TEXT NOT NULL REFERENCES run(id),
  value       TEXT,                     -- NULL = absent, which is a fact
  exit_code   INTEGER NOT NULL,
  observed_at INTEGER NOT NULL
);

CREATE TABLE memo (                     -- durable: decisions, conventions
  id          TEXT PRIMARY KEY,
  scope       TEXT NOT NULL CHECK (scope IN ('global','project','run')),
  kind        TEXT NOT NULL CHECK (kind IN ('decision','convention','architecture')),
  key         TEXT NOT NULL,
  body        TEXT NOT NULL,
  rejected    TEXT,                     -- NOT NULL in practice on kind='decision'
  run_id      TEXT NOT NULL REFERENCES run(id),
  item_id     TEXT REFERENCES item(id),
  recorded_at INTEGER NOT NULL,
  UNIQUE (scope, key)
);
```

`observation` is append-only for the same reason `attempt` is: the history of
what the box looked like across runs is evidence, and the contradiction check
in 4.4 needs the previous value.

### 4.2 The columns are disjoint, and that is the whole defence against R2

> **A durable memo may not contain a probe command; a volatile probe may not
> contain a conclusion.** `probe` has `command` and no `body`. `memo` has
> `body` and no `command`.

A statement needing both — *"docker is absent, so do not try to install it"* —
**cannot be stored as one row.** It has to be split into a probe
(`command -v docker`) and a memo (*"containerisation is out of scope for this
project"*), and the volatile half then falls under the re-probe rule
automatically. The unsplittable statement is exactly the one that cost $77.

This is the same move the schema already makes three times: `item_scope` as a
side table rather than a column on frozen `item`; `finding.evidence NOT NULL`
so a claim cannot be stored without its route; `required: ["fact", "probe"]`
in `emit_spec`. Make the wrong thing unrepresentable rather than detected.

The `kind`/`rejected` split is the second guard, weaker but cheap: a
`decision` records what it chose *against*. An environment observation has no
rejected alternative, so capability claims sit badly in the durable table even
before the column rule bites.

### 4.3 Read-time: an unobserved probe renders as unobserved

The index handed to a step contains durable memos in scope (most specific
wins, per `[Gemini CLI]`) and **observations from the current run only.**

A probe with no observation this run renders as
`UNOBSERVED — run: command -v docker`, **never as its last known value.** A
prior run's observation is never rendered as a fact. This is what makes the
frozen-document route (R3) close: the document stops being where the fact
lives and becomes a rendering of a probe result, in the same way
`FINDINGS.md` is a rendering of the `finding` table.

### 4.4 Re-probe at the moment of consequence, not on a timer

§6 says re-probe at the first step of every run. Keep that — it is nearly
free, being shell commands and no API calls — but it is not sufficient, since
a run lasts days and the fatal read can come on day three.

The assessment offers *"a TTL or a mandatory re-probe."* **TTL is the weaker
half of that sentence and should be declined.** A TTL is a bet on how fast
the world changes; fractal's world changed in eleven hours while its implicit
bet was "never," and any TTL short enough to have caught it would be short
enough to be noise.

Better, and this is the design's best single idea: **re-probe at the moment
the negative is about to cost something.** A cached negative is expensive
precisely because it redirects work into workarounds, so re-check exactly when
a workaround is being chosen. Concretely, the probe re-runs before any of:

- an item is about to be parked `blocked` on a missing capability;
- an `assumption` row is about to record *"X is unavailable, so Y";*
- a `finding` is about to be `ruled_out` with an environmental obstruction.

Each of those is a point where the loop is about to spend real money on the
strength of an absence. All three are already distinct, instrumented code
paths, which is what makes this cheap to wire.

`toolchain.py` is the precedent and half the pattern already: fresh
`shutil.which` per item, no cache, park at exit 2 on a definite miss, and
fail-open on anything it cannot classify because a false "missing" that parks
a runnable verify is the worse error. The generalisation is to run the
*recorded probe command* rather than only `which`, at the three consequence
points above rather than only before a verify, and to report the result back
into the index rather than only into a park decision.

### 4.5 Contradiction is an event

When this run's observation differs from the newest prior-run observation,
emit `memory.contradicted` with `{probe, was, now}`. Per §3 rule 1, an
alerting condition that cannot be seen in the stream cannot be alerted on —
and this is *the* condition, the 12:38Z moment where fractal's belief went
false. It should be a line an operator can grep, and under `progress` it
should be visible without asking.

**The unresolved part, stated rather than hidden:** a contradiction should
also invalidate work that was justified by the old value. Finding those
dependents means knowing which assumptions and memos cited a probe, which
means a citation edge (`assumption.probe_id`, or a join table) written at the
time the assumption is recorded. That edge is easy; deciding what to *do* with
an item already built on a false absence is not — it is checklist amendment,
which §1's freeze forbids and which `LATER.md` already has open as a question
for the wrong-verify case. **Recommendation: emit the event and flag the
dependents; do not attempt automatic repair in the first version.** Flagging
turns a silent $77 into a visible one, which is the whole of the win.

---

## 5. Proposed §6 amendments

§6's five bullets survive intact. Three additions, one deletion:

- **Add:** *no fact is served from an observation this run did not take.*
  Observations are kept append-only as evidence; validity is scoped to the run
  that took them, and a probe with no observation in the current run renders
  as unobserved, never as its last value.
- **Add:** *`memo` and `probe` have disjoint columns — no command in a memo,
  no conclusion in a probe — so a capability claim welded to an instruction
  cannot be stored at all.*
- **Add:** *probes re-run at the first step of every run **and** before the
  loop parks an item, records an assumption, or rules out a finding on the
  strength of an absence.*
- **Delete, or mark declined:** nothing in §6 currently offers a TTL, but the
  assessment's "TTL or mandatory re-probe" is cited as the prescription. §6
  should say explicitly that the TTL half is declined and why.

`SCHEMA.md` would need §1 rows for the three tables and a §3 row for
`memory.contradicted` — by the same convention as the amendments applied on
2026-07-29, the code adds the event type under §3 rule 1 and the document
follows.

---

## 6. What would prove it

In the repo's idiom — every clause a command, and the negative control is the
point:

1. **The Docker replay.** Probe reports absent at t0; the binary appears;
   the next run's rendered index says present. Negative control: the string
   `ABSENT` must not appear for that probe in run 2's index. This is the
   direct regression test for the $77 and should be written first.
2. **A memo carrying a command is rejected**, and a probe carrying a body is
   rejected. Negative control: both writes must raise, not warn.
3. **A prior-run observation never renders as a fact** — index built with
   run 1's observation and no run 2 observation shows `UNOBSERVED`.
4. **`memory.contradicted` fires** on a changed value and carries both `was`
   and `now`. Negative control: an unchanged value emits nothing, so the
   event is not merely always-on.
5. **Re-probe fires at the moment of consequence** — a capability appearing
   between run start and the block decision means the item is not parked.

---

## 7. Deliberately not doing

- **TTLs** (4.4).
- **`[CrewAI]`-style LLM-inferred memory scoring** — already ruled out by §6;
  composite recency/semantic/importance weighting is a research project and a
  build loop needs correctness, not recall tuning.
- **Automatic repair of work built on a contradicted fact** (4.5) — flag,
  do not repair, in the first version.
- **Semantic dedup of memos.** `UNIQUE (scope, key)` and most-specific-wins
  is the whole conflict-resolution story. Fractal's memory compounded well
  with nothing cleverer than an index; that part was not broken.

---

## 8. Why this lands before the rebuild

`LATER.md` argues memory invalidation should be built before the
`llm-brain-demo` rebuild, and the argument holds for a sharper reason than
"repeated runs." The rebuild's whole purpose is a cost comparison against
fractal's $272.75. **~28% of that baseline is the memory failure.** Run the
comparison without this built and the result is unreadable: a cheaper number
might mean the design is better, or might mean the second run happened to get
lucky about what was installed that afternoon.
