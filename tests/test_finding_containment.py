"""Recorded content cannot forge the document that reports it, and a
correction is linked to what it corrects.

Both gaps were found by the spec audit of 2026-07-30 (run `r_5568723a3f33`),
which paid for them in that order. It wanted to record structured evidence —
a `## D<n>` divergence block — and found that `- evidence: {value}` puts every
line after the first at column 0, so its blocks became headings of FINDINGS.md
itself, level-for-level with the ones the renderer emits. It worked around
that by indenting them two spaces, which made them invisible to its own
`grep '^## D'` acceptance check, so three divergences went unaccepted. It then
re-recorded those three correctly, and because the store had no supersedes
relation, the run ended with both versions rendering as current.

The negative controls matter more than usual here. Containment that reformats
ordinary single-line evidence would churn every FINDINGS.md in the repo, and a
supersedes check that fired on unrelated findings would refuse the common
case, so each test below has a partner proving the quiet path stays quiet.
"""

from __future__ import annotations

import pytest

from build_harness.db import open_db
from build_harness.events import events_path, read_events
from build_harness.findings import (
    AlreadySuperseded,
    MultilineClaim,
    UnknownSupersededFinding,
    record_finding,
    render_findings_body,
)

RUN_ID = "r_1234567890ab"
OTHER_RUN = "r_ffffffffffff"
NOW = 1_753_747_200
GENERATED_AT = "2026-07-29T00:00:00Z"


@pytest.fixture
def env(tmp_path):
    conn = open_db(tmp_path)
    with conn:
        for run_id in (RUN_ID, OTHER_RUN):
            conn.execute(
                "INSERT INTO run (id, prompt, mode, goal, disposition, backend,"
                " model, started_at) VALUES (?, 'p', 'open', 'g', 'create',"
                " 'faux', 'faux-1', ?)",
                (run_id, NOW),
            )
    yield conn, events_path(tmp_path), tmp_path
    conn.close()


def _record(conn, path, root, run_id=RUN_ID, **overrides):
    kwargs = dict(
        status="established",
        claim="the sky is blue",
        evidence="looked up",
        obtained_by="a window",
        root=root,
        generated_at=GENERATED_AT,
        recorded_at=NOW,
    )
    kwargs.update(overrides)
    return record_finding(conn, path, run_id, **kwargs)


# The block the audit actually tried to record, abbreviated. Every hazard is
# here: an ATX heading at the same level as the renderer's sections, a
# blockquote, a fenced code block of its own, and a bare list.
D_BLOCK = """## D1: the run ceiling is never set and ceiling.alert is never emitted
- Section: SPEC.md § 5. Bounds
- Implementation: build_harness/lifecycle.py:134
- Spec clause:
> The ceiling is what makes an unbounded open run safe to walk away from.
- Command:
```
grep -rn "ceiling.alert" build_harness/
```
- Observed output: (no output)
- Exit status: 1"""


class TestContainment:
    def test_a_heading_in_evidence_is_not_a_heading_of_the_document(self, env):
        """The bug, stated as its consequence: `grep '^## '` on FINDINGS.md
        must return the renderer's own sections and nothing else."""
        conn, path, root = env
        _record(conn, path, root, evidence=D_BLOCK)
        body = render_findings_body(conn, RUN_ID)
        headings = [ln for ln in body.split("\n") if ln.startswith("## ")]
        assert headings == ["## Established", "## Ruled out", "## Superseded"]

    def test_the_evidence_survives_verbatim(self, env):
        """Containment must not be lossy. Every line is still there, in order,
        reachable by stripping the two-space block indent."""
        conn, path, root = env
        _record(conn, path, root, evidence=D_BLOCK)
        body = render_findings_body(conn, RUN_ID)
        recovered = [
            ln[2:] if ln.startswith("  ") else ln for ln in body.split("\n")
        ]
        original = D_BLOCK.split("\n")
        start = recovered.index(original[0])
        assert recovered[start : start + len(original)] == original

    def test_blank_lines_and_trailing_spaces_are_preserved_exactly(self, env):
        """Evidence is captured output. A renderer that indents blank lines,
        or rstrips real ones, is editing the record to suit its own layout."""
        conn, path, root = env
        value = "first line   \n\n\tindented\ttabs\nlast"
        _record(conn, path, root, evidence=value)
        body = render_findings_body(conn, RUN_ID)
        fence = next(ln.strip() for ln in body.split("\n") if ln.strip().startswith("```"))
        lines = body.split("\n")
        opened = lines.index(f"  {fence}")
        closed = lines.index(f"  {fence}", opened + 1)
        inner = [ln[2:] if ln.startswith("  ") else ln for ln in lines[opened + 1 : closed]]
        assert inner == value.split("\n")

    def test_evidence_containing_a_fence_cannot_break_out(self, env):
        """D_BLOCK carries its own ``` fence. A fixed three-backtick wrapper
        would be closed by it and the rest would escape to document level."""
        conn, path, root = env
        _record(conn, path, root, evidence=D_BLOCK)
        body = render_findings_body(conn, RUN_ID)
        opener = next(ln for ln in body.split("\n") if ln.strip().startswith("```"))
        assert len(opener.strip()) > 3
        # And the balance holds: our fence opens and closes exactly once
        # around the value, so nothing after it is inside a code block.
        assert body.count(opener) == 2

    def test_single_line_evidence_is_still_rendered_inline(self, env):
        """Negative control. The common case by a wide margin — no fence, no
        blank lines, byte-identical to what this renderer emitted before."""
        conn, path, root = env
        _record(conn, path, root, evidence="exit 0", obtained_by="pytest -q")
        body = render_findings_body(conn, RUN_ID)
        assert "- evidence: exit 0" in body
        assert "- obtained_by: pytest -q" in body
        assert "```" not in body

    def test_a_multiline_claim_is_refused(self, env):
        """The claim is the block's `###` heading; a second line would land at
        column 0 as document text, which is the same escape one field over."""
        conn, path, root = env
        with pytest.raises(MultilineClaim):
            _record(conn, path, root, claim="the ceiling\n## Established")

    def test_a_long_single_line_claim_is_accepted(self, env):
        """Negative control: length is not the problem, newlines are."""
        conn, path, root = env
        fid = _record(conn, path, root, claim="x" * 400)
        assert fid.startswith("f_")


class TestSupersedes:
    def test_the_superseded_finding_leaves_its_live_section(self, env):
        conn, path, root = env
        old = _record(conn, path, root, claim="22 sections", evidence="a scan")
        _record(
            conn, path, root, claim="23 sections", evidence="a rescan", supersedes=old
        )
        body = render_findings_body(conn, RUN_ID)
        established, superseded = body.split("## Superseded")
        assert "23 sections" in established and "22 sections" not in established
        assert "22 sections" in superseded and "23 sections" not in superseded

    def test_both_directions_of_the_link_are_rendered(self, env):
        """A reader who lands on either block can reach the other."""
        conn, path, root = env
        old = _record(conn, path, root, claim="22 sections")
        new = _record(conn, path, root, claim="23 sections", supersedes=old)
        body = render_findings_body(conn, RUN_ID)
        assert f"- supersedes: {old}" in body
        assert f"- superseded_by: {new}" in body

    def test_nothing_is_deleted(self, env):
        """Append-only is the point: the wrong claim is a fact about the run."""
        conn, path, root = env
        old = _record(conn, path, root, claim="22 sections")
        _record(conn, path, root, claim="23 sections", supersedes=old)
        assert conn.execute("SELECT COUNT(*) FROM finding").fetchone()[0] == 2
        assert conn.execute(
            "SELECT claim FROM finding WHERE id = ?", (old,)
        ).fetchone()[0] == "22 sections"

    def test_the_event_stream_carries_the_correction(self, env):
        conn, path, root = env
        old = _record(conn, path, root)
        _record(conn, path, root, claim="actually not", supersedes=old)
        event = read_events(path)[-1]
        assert event["data"]["supersedes"] == old

    def test_an_ordinary_finding_carries_no_supersedes_key(self, env):
        """Negative control on the event shape: SCHEMA.md §3 says the data is
        status + claim, and a null-valued key in every event is noise that
        readers would have to learn to ignore."""
        conn, path, root = env
        _record(conn, path, root)
        assert "supersedes" not in read_events(path)[-1]["data"]

    def test_a_chain_of_corrections_is_allowed(self, env):
        """A correction can itself be wrong. Only the last link stays live."""
        conn, path, root = env
        first = _record(conn, path, root, claim="21 sections")
        second = _record(conn, path, root, claim="22 sections", supersedes=first)
        _record(conn, path, root, claim="23 sections", supersedes=second)
        established, superseded = render_findings_body(conn, RUN_ID).split(
            "## Superseded"
        )
        assert "23 sections" in established
        assert "21 sections" not in established and "22 sections" not in established
        assert "21 sections" in superseded and "22 sections" in superseded

    def test_a_second_heir_is_refused(self, env):
        """A fork leaves the reader where the missing relation left them: two
        claims, both current, no way to tell which replaced the original."""
        conn, path, root = env
        old = _record(conn, path, root, claim="22 sections")
        heir = _record(conn, path, root, claim="23 sections", supersedes=old)
        with pytest.raises(AlreadySuperseded) as caught:
            _record(conn, path, root, claim="24 sections", supersedes=old)
        # Actionable: it names the id to supersede instead.
        assert heir in str(caught.value)

    def test_an_unknown_id_is_refused(self, env):
        conn, path, root = env
        with pytest.raises(UnknownSupersededFinding):
            _record(conn, path, root, supersedes="f_000000000000")

    def test_a_finding_from_another_run_is_refused(self, env):
        """It exists, so the foreign key would allow it, but correcting
        another run's ledger from this one is not a correction."""
        conn, path, root = env
        foreign = _record(conn, path, root, run_id=OTHER_RUN)
        with pytest.raises(UnknownSupersededFinding):
            _record(conn, path, root, supersedes=foreign)

    def test_unrelated_findings_are_untouched(self, env):
        """Negative control, and the case that would have broken every
        existing run: recording a correction must not move, hide or annotate
        any finding other than the one it names."""
        conn, path, root = env
        bystander = _record(conn, path, root, claim="the sky is blue")
        old = _record(conn, path, root, claim="22 sections")
        _record(conn, path, root, claim="23 sections", supersedes=old)
        established, superseded = render_findings_body(conn, RUN_ID).split(
            "## Superseded"
        )
        assert "the sky is blue" in established
        assert "the sky is blue" not in superseded
        assert conn.execute(
            "SELECT supersedes FROM finding WHERE id = ?", (bystander,)
        ).fetchone()[0] is None

    def test_a_run_with_no_corrections_says_so(self, env):
        """The section is unconditional so the document's shape is stable for
        anything parsing it, and so an empty one is a statement rather than an
        absence."""
        conn, path, root = env
        _record(conn, path, root)
        assert "## Superseded\n\nNothing superseded." in render_findings_body(
            conn, RUN_ID
        )
