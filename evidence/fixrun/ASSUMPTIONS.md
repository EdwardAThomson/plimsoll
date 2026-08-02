---
harness:
  generated_by: plimsoll/0.1
  run_id: r_b2c588921361
  generated_at: 2026-08-01T16:52:58Z
  regenerable: true
---

# Assumptions

### The run-start probe names /home/edward/Projects/build-harness/.venv/bin/python as the interpreter, but the operator names the clone's own /home/edward/Projects/scratch/fixrun/.venv/bin/python and forbids touching build-harness.

- choice: Every command and test in this run uses /home/edward/Projects/scratch/fixrun/.venv/bin/python. The operator's explicit instruction overrides the probe, and using the other venv would import the wrong tree.
- rejected: Using the probed build-harness interpreter, which would both disobey the isolation rule and risk resolving plimsoll to the wrong source tree.
- reversal_cost: cheap

### D1: where the operator supplies the ceiling unit and value, given that no default is permitted.

- choice: Two explicit CLI options on run creation (--ceiling-unit and --ceiling-value), both required together; supplying one without the other is an error, and supplying neither leaves the run without a ceiling rather than inventing one.
- rejected: Reading them from a config file or a preset, which would make the ceiling implicit and reintroduce a default by the back door.
- reversal_cost: moderate

### D1: what 'alert at each multiple' means when a run crosses a multiple more than once, or crosses two multiples in one step.

- choice: One ceiling.alert per multiple crossed, recorded so a multiple already alerted is never alerted again, and a step that jumps two multiples emits an alert for the highest reached. The run is never stopped, and the alert is never treated as a trip.
- rejected: Alerting on every check above the ceiling, which would flood the event log and drown the signal it exists to give.
- reversal_cost: cheap

### D1: what to do when the operator's unit disagrees with what bounds.is_metered says the backend charges in (usd on a subscription backend, or hours/iterations on a metered one).

- choice: Refuse at run creation with an explicit error naming both the supplied unit and the backend's actual unit. A ceiling in the wrong unit measures nothing, which is the same reasoning that produced the D2/D3 amendment.
- rejected: Silently coercing the unit to the backend's, which would give the operator a ceiling they did not ask for and did not see.
- reversal_cost: moderate

### D6: whether BLOCKED.md on the exit-2 and attempt-exhaustion paths should append an entry or re-render the whole file.

- choice: Re-render the whole file from the table via the existing write_blocked, exactly as the queue-exhaustion path does. One renderer, one shape, and the file always reflects current state rather than an accreted history.
- rejected: Appending a per-event entry, which would give the same document two writers with two formats and let it disagree with the table.
- reversal_cost: cheap

### D8: when assumption rows are inserted, and what happens to ASSUMPTIONS.md rendering on a resumed run.

- choice: Rows are inserted at INTERPRET when the spec is accepted, before the preamble commit, and ASSUMPTIONS.md is rendered from the table thereafter — so a resumed run re-renders from the database rather than from a tuple it no longer holds.
- rejected: Inserting rows lazily at first render, which keeps the in-memory tuple load-bearing and leaves a resumed run with nothing to render from.
- reversal_cost: moderate

### D11: how read_file decides a path is a secret, and what it returns when it refuses.

- choice: It consults the same masking rule in safety.py that sandboxed_argv uses, so there is one list and not two, and it returns an explicit refusal the step can see and reason about.
- rejected: A separate deny list local to the tool, and returning empty contents on refusal — the first drifts out of step with the shell masking, the second is indistinguishable from an empty file.
- reversal_cost: moderate

### The exact form of an amendment note, which the operator specifies by content (date, what we do instead, why, citing DIVERGENCES.md) but not by markup.

- choice: A short block immediately after the superseded clause, opening with the literal string 'Amendment 2026-08-01', naming the divergence id, and citing DIVERGENCES.md. The fixed opening string is greppable, so a later wholesale rewrite is detectable.
- rejected: A free-form footnote or an entry collected at the end of the document, which separates the note from the clause it corrects and cannot be checked mechanically.
- reversal_cost: cheap

### D2 and D3: whether the amendment should name concrete wall-clock and iteration numbers, and whether code must enforce them now.

- choice: The amendment expresses the bound in wall-clock and iterations using the constants bounds.py already defines, and this run makes no enforcement change. The operator asked for a spec amendment, and inventing new numbers would be a decision they have not made.
- rejected: Inventing fresh thresholds and wiring enforcement in the same item, which would smuggle an unrequested behavioural change in behind a documentation fix.
- reversal_cost: moderate

### Whether the four spec amendments get automated verification at all, since the operator's rule that every verify must fail if the work were not done applies to documentation items too.

- choice: Both a grep-level check and a test in the suite asserting each superseded clause is still present and each carries a dated, citing note. Its negative control is the assertion that a clause stripped of its note fails the check.
- rejected: Treating the amendments as manually confirmed only, which would leave four of ten items with no runnable evidence in a repository whose whole argument is that unfailed verification is not evidence.
- reversal_cost: cheap

### Whether resolving a divergence includes recording its verdict in the DIVERGENCES.md ledger's empty Decision column.

- choice: Yes, for the ten resolved rows only. The file's own preamble says the decision is recorded once taken, and a ledger of ten resolved divergences with a blank Decision column is the same silent-history failure the document argues against.
- rejected: Leaving the ledger untouched, which would make the repository's own record of the work depend entirely on the commit log.
- reversal_cost: cheap

### Where new tests live and how they are named, given that verify commands select them with pytest -k.

- choice: New tests go in the existing test module for the subject under test (progress, audit, safety/loop, blocked, interpret, bounds), named so the divergence's subject words appear in the test name, and each negative control sits beside the test it controls.
- rejected: A single new tests/test_divergences.py collecting all ten, which would divorce each test from the module's existing fixtures and conventions.
- reversal_cost: cheap

### How to handle an existing test that encodes the behaviour a fix changes, given the ban on weakening tests.

- choice: Change the test to encode the new behaviour and say so explicitly in that item's commit body, naming the test and the clause that justifies the change.
- rejected: Deleting, skipping or xfailing it, which is the failure mode the operator's rule exists to prevent.
- reversal_cost: expensive

### Item ordering, since the operator lists the code fixes cheapest-first (D10, D7, D11, D6, D8, D1) but does not say the order binds.

- choice: Follow the operator's order for the code fixes, then the four amendments, then the ledger update. The ordering front-loads the independent changes and leaves D1, the one whose decision is entangled with the D2/D3 amendment, until that reasoning has been transcribed.
- rejected: Doing D1 first as the most consequential item, which would settle the ceiling's unit before writing down the amendment that explains why the unit matters.
- reversal_cost: cheap
