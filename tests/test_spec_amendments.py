"""The spec amendments recorded in DIVERGENCES.md and dated 2026-08-01.

DIVERGENCES.md's preamble: "Nothing here is resolved by deleting a clause." A
superseded clause stays in ``SPEC.md`` with a note beside it recording what we
do instead and why. Both halves are load-bearing and both are silently losable
in a later edit: drop the clause and the history the file exists to keep is
gone, drop the note and the spec reads as if it still asks for the superseded
behaviour. So each amended divergence is pinned here, clause and note together.

``amendment_defect`` is deliberately reusable: D3, D5 and D9 amend other
clauses on the same form, and one checker means one definition of what an
amendment is. Its own discrimination is proved by the negative controls below,
which run it over synthetic documents missing one half or the other.
"""

from __future__ import annotations

from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SPEC = REPO_ROOT / "docs" / "SPEC.md"

# The form fixed by this run's ASSUMPTIONS.md: a short block immediately after
# the superseded clause, opening with this literal string, naming the
# divergence id, citing DIVERGENCES.md. The opening is fixed so a later
# wholesale rewrite is greppable rather than invisible.
HEADING = "Amendment 2026-08-01"
# "Beside it", made mechanical. A superseded clause is a paragraph of a few
# lines; a note further away than this has been collected at the end of the
# document, which is the arrangement ASSUMPTIONS.md rejected.
NEAR_LINES = 12


def _paragraph_from(lines: list[str], start: int) -> str:
    """The blank-line-delimited block beginning at *start*."""
    out: list[str] = []
    for line in lines[start:]:
        if not line.strip():
            break
        out.append(line)
    return "\n".join(out)


def amendment_defect(text: str, clause: str, divergence: str) -> str | None:
    """Why *text* carries no amendment for *divergence*, or ``None`` if it does.

    A defect string rather than a bool so a failure says which half is missing:
    a deleted clause and a deleted note are different mistakes with different
    fixes, and a bare ``False`` sends the reader back to the diff to find out
    which happened.
    """
    lines = text.splitlines()
    sites = [i for i, line in enumerate(lines) if clause in line]
    if not sites:
        return f"the superseded clause {clause!r} is gone from the document"
    for site in sites:
        for offset in range(site, min(site + NEAR_LINES, len(lines))):
            if HEADING not in lines[offset]:
                continue
            note = _paragraph_from(lines, offset)
            if divergence in note and "DIVERGENCES.md" in note:
                return None
    return (
        f"no {HEADING!r} note naming {divergence} and citing DIVERGENCES.md"
        f" within {NEAR_LINES} lines of {clause!r}"
    )


def amendment_note(text: str, clause: str) -> str:
    """The amendment paragraph sitting beside *clause*, for content assertions."""
    lines = text.splitlines()
    for site, line in enumerate(lines):
        if clause not in line:
            continue
        for offset in range(site, min(site + NEAR_LINES, len(lines))):
            if HEADING in lines[offset]:
                return _paragraph_from(lines, offset)
    raise AssertionError(f"no {HEADING!r} note found beside {clause!r}")


# D2: §3's per-step cost cap. The clause spans two lines, so match the half
# that carries the dropped bound's name.
D2_CLAUSE = "`max_step_cost` trips at 4×"


def test_d2_cost_cap_clause_survives_its_amendment():
    """The superseded clause is still in SPEC.md and carries a dated note."""
    assert amendment_defect(SPEC.read_text(encoding="utf-8"), D2_CLAUSE, "D2") is None


def test_d2_amendment_says_wall_clock_and_iterations_and_why():
    """The note has to carry its reasoning, not just its heading.

    A heading with no substance would satisfy the greppable-opening rule while
    recording nothing, and the reasoning is the part DIVERGENCES.md says we
    will want back.
    """
    # Unwrapped, because the note is hard-wrapped like the rest of SPEC.md and
    # a phrase this test cares about can straddle a line break.
    note = " ".join(amendment_note(SPEC.read_text(encoding="utf-8"), D2_CLAUSE).split())
    assert "wall-clock" in note
    assert "iteration" in note
    assert "subscription" in note
    # The distinction the amendment exists to record: wrong unit, not an
    # unwanted bound.
    assert "the unit was wrong, not because the bound was unwanted" in note


def test_d2_amendment_leaves_max_item_cost_and_d3_startup_check_alone():
    """Negative control on scope: the amendment supersedes one clause, not the
    paragraph. `max_item_cost` and D3's startup check are still asked for."""
    spec = SPEC.read_text(encoding="utf-8")
    assert "`max_item_cost` at 3× the running median item" in spec
    assert "configuration error and the harness says so at startup" in spec


# D3: §5's startup check that a configured cap sits above the observed median.
# The clause spans three lines of a bullet; this half is the check itself and
# is unique in the document. §5 restates the same sentence in the run
# ceiling's defaults, which D3's note covers in prose rather than by a second
# note, so the anchor has to be the wording only the bullet uses.
D3_CLAUSE = "a cap set below it is a configuration error"


def test_d3_startup_check_clause_survives_its_amendment():
    """The superseded clause is still in SPEC.md and carries a dated note."""
    assert amendment_defect(SPEC.read_text(encoding="utf-8"), D3_CLAUSE, "D3") is None


def test_d3_amendment_restates_the_check_in_wall_clock_and_iterations():
    """D3 turns on the same distinction as D2, so the note has to carry it.

    Without this, a note could keep the heading and the citation while saying
    nothing about which unit the check now compares in, which is the whole of
    what was decided.
    """
    # Unwrapped: the note is hard-wrapped like the rest of SPEC.md and these
    # phrases straddle line breaks.
    note = " ".join(amendment_note(SPEC.read_text(encoding="utf-8"), D3_CLAUSE).split())
    assert "wall-clock" in note
    assert "iteration" in note
    assert "subscription" in note
    assert "the unit was wrong rather than the bound unwanted" in note


def test_d3_amendment_leaves_the_run_ceiling_restatement_alone():
    """Negative control on scope: one clause is superseded, not every sentence
    in §5 that mentions a median. The run ceiling's defaults and
    `max_item_cost`'s 3× median are still asked for as written."""
    # Unwrapped for the same reason as above: both sentences are hard-wrapped
    # mid-phrase in SPEC.md.
    spec = " ".join(SPEC.read_text(encoding="utf-8").split())
    assert "**3× the running median item cost** for a closed one" in spec
    assert "a cap set below observed cost is a configuration error" in spec
    assert "`max_item_cost` at 3× the running median item" in spec


# D5: §7's operator-files table, whose last column says the loop writes
# `LATER.md`. The superseded part is that one cell, so the anchor is the row
# and not the tripwire paragraph below it, which the amendment leaves standing.
D5_CLAUSE = "| `LATER.md` | what was in scope creep's way |"


def test_d5_later_writer_clause_survives_its_amendment():
    """The superseded row is still in SPEC.md and carries a dated note."""
    assert amendment_defect(SPEC.read_text(encoding="utf-8"), D5_CLAUSE, "D5") is None


def test_d5_amendment_says_operator_maintained_and_why():
    """Both recorded reasons have to be in the note, not just the verdict.

    DIVERGENCES.md's row gives an empirical reason (hand maintenance has
    worked) and a principled one (a scope judgement is the operator's to
    make). The second is why this was amended rather than deferred, so a note
    carrying only the first would lose the part that settled it.
    """
    # Unwrapped: the note is hard-wrapped like the rest of SPEC.md and these
    # phrases straddle line breaks.
    note = " ".join(amendment_note(SPEC.read_text(encoding="utf-8"), D5_CLAUSE).split())
    assert "maintained by the operator, not written by the loop" in note
    assert "Hand maintenance has worked throughout" in note
    assert "judgements about scope" in note
    assert "the operator should be making" in note


def test_d5_amendment_leaves_the_other_rows_and_the_tripwire_alone():
    """Negative control on scope: one cell of one row is superseded, not the
    table and not the paragraph explaining what the file is for.

    The note sits within `NEAR_LINES` of every row in the table, so nothing but
    this assertion distinguishes an amendment to `LATER.md`'s writer from one
    that quietly took the other four writers with it. The three cells named
    here are the ones D8, D6 and D7 fixed code to honour, and the tripwire
    sentence is what `LATER.md` is still for.
    """
    spec = SPEC.read_text(encoding="utf-8")
    for row in (
        "| `ASSUMPTIONS.md` | what it decided the prompt meant"
        " | loop, at INTERPRET, once |",
        "| `BLOCKED.md` | what needs a human, and why"
        " | harness, on exit 2 or attempt exhaustion |",
        "| `DEVLOG.md` | what happened, dated | loop, per iteration |",
    ):
        assert row in spec, f"the amendment took {row!r} with it"
    # Unwrapped for the same reason as above: the sentence is hard-wrapped.
    unwrapped = " ".join(spec.split())
    assert (
        "`LATER.md` is the scope tripwire: anything the loop wants to build"
        " that is not traceable to a checklist item goes here instead of into"
        " the diff." in unwrapped
    )


# D9: §12's opening decision, which hands provider handling to `llm-backends`.
# The anchor is that sentence and not the section heading, because the seam
# design further down the section is what the amendment explicitly preserves.
D9_CLAUSE = "**Decision: `~/Projects/llm-backends` is the transport layer."


def test_d9_transport_seam_clause_survives_its_amendment():
    """The superseded decision is still in SPEC.md and carries a dated note."""
    assert amendment_defect(SPEC.read_text(encoding="utf-8"), D9_CLAUSE, "D9") is None


def test_d9_amendment_says_the_harness_drives_the_sdk_and_why():
    """Verdict, reason, and the limit on the verdict.

    DIVERGENCES.md's row calls this "a defensible choice badly described", so
    the note has to carry the reason and not only the verdict: the
    `claude_cli_interface` path drops the usage data this project exists to
    record, which §16 already reasoned out under "Usage must be parsed, not
    inherited". The last assertion is the honesty of the scope. `llm-backends`
    is not unused — it still builds the Anthropic client — so a note saying
    only "not the transport seam" would read as licence to drop a live import.
    """
    # Unwrapped: the note is hard-wrapped like the rest of SPEC.md and these
    # phrases straddle line breaks.
    note = " ".join(amendment_note(SPEC.read_text(encoding="utf-8"), D9_CLAUSE).split())
    assert "`llm-backends` is not this harness's transport seam" in note
    assert "The harness drives the provider SDK directly" in note
    assert (
        "the `claude_cli_interface` path drops the usage data this project"
        " exists to record" in note
    )
    assert "Usage must be parsed, not inherited" in note
    assert "still constructs the Anthropic client" in note


def test_d9_amendment_leaves_the_seam_design_and_section_16_alone():
    """Negative control on scope: two sentences are superseded, not §12.

    The note sits directly above §12's gap table and a few lines above the
    `Turn`/`Response`/`Usage` block, both of which the amendment says stand.
    Those are what §12 got right and what the harness actually built, so an
    amendment that quietly grew into retracting the section would fail here.
    The §16 sentence is the reasoning the note cites; if it went, the note
    would cite nothing. And the sentence the note names as superseded is
    asserted present, since DIVERGENCES.md resolves nothing by deletion.
    """
    spec = SPEC.read_text(encoding="utf-8")
    assert "class Turn:      messages, tools, model -> Response" in spec
    for row in (
        "| **Tool calling** | An agent loop *is* a tool-call loop.",
        "| **Multi-turn messages** | Steps need history within an iteration;",
        "| **Usage / cost per call** | Cost-per-shipped-item is this project's",
    ):
        assert row in spec, f"the amendment took {row!r} with it"
    # Unwrapped for the same reason as above: both sentences are hard-wrapped.
    unwrapped = " ".join(spec.split())
    assert (
        "`Turn` is the only thing that knows about tool schemas and message"
        " history. Everything below it stays `llm-backends`' problem."
        in unwrapped
    )
    assert (
        "`llm-backends`' wrapper throws it away, so `DelegateExecutor` parses"
        " the JSON itself rather than routing through `claude_cli_interface`."
        in unwrapped
    )


# The inventory: every clause this run superseded, with the divergence that
# superseded it. The four blocks above assert what each note *says*, which is
# the part that differs; this is the part that does not. It exists so the
# roll-up is one list rather than a habit of remembering to write a fifth
# `_survives_its_amendment` test, and so the negative control below has a
# positive half to be a control on: same function, same document, one input
# changed.

SUPERSEDED_CLAUSES = [
    ("D2", D2_CLAUSE),
    ("D3", D3_CLAUSE),
    ("D5", D5_CLAUSE),
    ("D9", D9_CLAUSE),
]

# A clause of the same shape as D2's, differing only in a number SPEC.md has
# never carried. Same shape because a control that swapped in obvious nonsense
# would only prove the checker rejects nonsense, and the failure being guarded
# against is a real clause quietly edited away.
ABSENT_CLAUSE = "`max_step_cost` trips at 9×"


@pytest.mark.parametrize(
    "divergence,clause", SUPERSEDED_CLAUSES, ids=[d for d, _ in SUPERSEDED_CLAUSES]
)
def test_superseded_clause_survives_in_spec_with_its_dated_note(divergence, clause):
    """Clause still present, dated note citing DIVERGENCES.md beside it."""
    assert amendment_defect(SPEC.read_text(encoding="utf-8"), clause, divergence) is None


def test_superseded_clause_check_fails_for_a_clause_spec_does_not_contain():
    """Negative control for the test directly above, on the real document.

    The synthetic controls further down prove the checker discriminates over
    documents this file builds. They cannot prove the four rows above are
    reading `SPEC.md` at all: a checker that returned `None` unconditionally,
    or a `SPEC` path resolving to something empty, would pass all four and this
    file would report success while guarding nothing. So the control holds the
    document fixed and changes only the clause.
    """
    spec = SPEC.read_text(encoding="utf-8")
    assert ABSENT_CLAUSE not in spec, (
        f"{ABSENT_CLAUSE!r} was chosen because SPEC.md does not contain it;"
        " pick another absent clause for this control"
    )
    defect = amendment_defect(spec, ABSENT_CLAUSE, "D2")
    assert defect is not None
    assert "gone from the document" in defect


# Negative controls for the checker itself. Each is the real arrangement with
# exactly one half removed; if the checker passed these it would pass a
# document that had quietly lost the thing it is here to protect.

_GOOD = """\
Cost caps are relative: `max_step_cost` trips at 4× the running median step.

**Amendment 2026-08-01 (D2).** Source: `DIVERGENCES.md`. We bound the step in
wall-clock and iterations instead.

Something else entirely.
"""


def test_checker_accepts_a_clause_with_its_note():
    assert amendment_defect(_GOOD, D2_CLAUSE, "D2") is None


def test_checker_rejects_a_clause_whose_note_was_stripped():
    stripped = _GOOD.split("**Amendment")[0]
    defect = amendment_defect(stripped, D2_CLAUSE, "D2")
    assert defect is not None
    assert HEADING in defect


def test_checker_rejects_a_note_whose_clause_was_deleted():
    deleted = "\n".join(
        line for line in _GOOD.splitlines() if D2_CLAUSE not in line
    )
    defect = amendment_defect(deleted, D2_CLAUSE, "D2")
    assert defect is not None
    assert "gone from the document" in defect


def test_checker_rejects_a_note_that_cites_nothing():
    uncited = _GOOD.replace("Source: `DIVERGENCES.md`. ", "")
    defect = amendment_defect(uncited, D2_CLAUSE, "D2")
    assert defect is not None
    assert "DIVERGENCES.md" in defect


def test_checker_rejects_a_note_collected_at_the_end_of_the_document():
    """Distance matters: ASSUMPTIONS.md rejected a note separated from the
    clause it corrects, because nothing then keeps the two in step."""
    far = _GOOD.replace("\n**Amendment", "\n" * NEAR_LINES + "\n**Amendment")
    assert amendment_defect(far, D2_CLAUSE, "D2") is not None


def test_checker_rejects_a_note_for_a_different_divergence():
    assert amendment_defect(_GOOD, D2_CLAUSE, "D9") is not None
