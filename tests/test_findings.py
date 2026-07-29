"""Findings record + render (core-plan #20): typed refusals before any side
effect, the SCHEMA.md §3 event shape, and a FINDINGS.md rendering that
separates established from ruled out under the §2 stamp discipline."""

from __future__ import annotations

import pytest

from build_harness.db import open_db
from build_harness.events import events_path, read_events
from build_harness.findings import (
    EmptyFindingField,
    MissingObstruction,
    UnexpectedObstruction,
    UnknownFindingStatus,
    record_finding,
    render_findings_body,
)
from build_harness.interpret import RefusingHumanOverwrite
from build_harness.survey import parse_stamp

RUN_ID = "r_1234567890ab"
NOW = 1_753_747_200
GENERATED_AT = "2026-07-29T00:00:00Z"


@pytest.fixture
def env(tmp_path):
    conn = open_db(tmp_path)
    with conn:
        conn.execute(
            "INSERT INTO run (id, prompt, mode, goal, disposition, backend, model,"
            " started_at) VALUES (?, 'p', 'open', 'g', 'create', 'faux', 'faux-1', ?)",
            (RUN_ID, NOW),
        )
    yield conn, events_path(tmp_path), tmp_path
    conn.close()


def _record(conn, path, root, **overrides):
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
    return record_finding(conn, path, RUN_ID, **kwargs)


class TestRecord:
    def test_row_event_and_rendering_land(self, env):
        conn, path, root = env
        fid = _record(conn, path, root)
        assert fid.startswith("f_") and len(fid) == 14

        row = conn.execute(
            "SELECT status, claim, evidence, obtained_by, obstruction, recorded_at"
            " FROM finding WHERE id = ?",
            (fid,),
        ).fetchone()
        assert row == (
            "established", "the sky is blue", "looked up", "a window", None, NOW,
        )

        event = read_events(path)[-1]
        assert event["type"] == "finding.recorded"
        assert event["data"] == {"status": "established", "claim": "the sky is blue"}

        text = (root / "FINDINGS.md").read_text(encoding="utf-8")
        stamp = parse_stamp(text)
        assert stamp is not None and stamp["run_id"] == RUN_ID
        assert "### the sky is blue" in text

    def test_unknown_status_refused(self, env):
        conn, path, root = env
        with pytest.raises(UnknownFindingStatus):
            _record(conn, path, root, status="maybe")

    def test_ruled_out_requires_obstruction(self, env):
        conn, path, root = env
        with pytest.raises(MissingObstruction):
            _record(conn, path, root, status="ruled_out")
        # validation precedes the insert: nothing landed
        assert conn.execute("SELECT COUNT(*) FROM finding").fetchone() == (0,)
        assert not (root / "FINDINGS.md").exists()

    def test_established_refuses_obstruction(self, env):
        conn, path, root = env
        with pytest.raises(UnexpectedObstruction):
            _record(conn, path, root, obstruction="a wall")

    def test_empty_evidence_refused(self, env):
        conn, path, root = env
        with pytest.raises(EmptyFindingField):
            _record(conn, path, root, evidence="   ")

    def test_human_findings_file_is_read_only(self, env):
        conn, path, root = env
        (root / "FINDINGS.md").write_text("my notes\n", encoding="utf-8")
        with pytest.raises(RefusingHumanOverwrite):
            _record(conn, path, root)
        assert (root / "FINDINGS.md").read_text(encoding="utf-8") == "my notes\n"


class TestRendering:
    def test_sections_separate_and_order_by_recording(self, env):
        conn, path, root = env
        _record(conn, path, root, status="ruled_out",
                claim="route A works", obstruction="404 from the endpoint")
        _record(conn, path, root, claim="route B works")

        body = render_findings_body(conn, RUN_ID)
        est, ruled = body.find("## Established"), body.find("## Ruled out")
        assert est != -1 and ruled != -1 and est < ruled
        # each block carries its table-order fields
        assert "### route B works\n\n- evidence: looked up\n- obtained_by: a window" in body
        assert "### route A works" in body
        assert "- obstruction: 404 from the endpoint" in body
        # the ruled-out block sits in the ruled-out section
        assert body.find("### route A works") > ruled

    def test_empty_sections_say_so(self, env):
        conn, _, _ = env
        body = render_findings_body(conn, RUN_ID)
        assert "Nothing established yet." in body
        assert "Nothing ruled out yet." in body

    def test_regenerated_whole_on_each_insert(self, env):
        conn, path, root = env
        _record(conn, path, root, claim="first")
        first = (root / "FINDINGS.md").read_text(encoding="utf-8")
        _record(conn, path, root, claim="second")
        second = (root / "FINDINGS.md").read_text(encoding="utf-8")
        assert "### first" in first and "### second" not in first
        assert "### first" in second and "### second" in second
