"""A closed run can correct a verify it proved wrong.

`amend-verify` requires an established finding naming the verify. Findings were
refused on closed runs, so the correction path was unreachable on precisely the
kind of run that needs it: the July 33-against-29 incident was a closed run,
blocked at the retry limit, with the code correct and the test wrong. Run
r_b2c588921361 hit the same wall on 2026-08-01 — a full-suite verify that
failed twice under the load of the run executing it, at a tree SHA that passes
when run again.

Built, tested and unreachable from the one place that needs it is this
codebase's signature failure. This instance was inside the machinery built to
fix an instance of it.

The refusal's own reasoning is what retired it: "a closed run's progress
rendering never reads the finding table, so a finding recorded here would be
stored where nothing looks". `write_findings` regenerates FINDINGS.md on every
insert regardless of mode, and `amend_verify` reads the table — so the premise
was false twice over. `_render_closed` now counts findings and amendments,
which is what keeps it false.

What does not change is the doctrine: on a closed run a finding is not
progress. There is still no findings section in the closed rendering, receipts
are still what earns a tick, and the tests below hold that line.
"""

from __future__ import annotations

import pytest

from plimsoll import amend
from plimsoll.cli import main
from plimsoll.db import open_db
from plimsoll.progress import render_progress

RUN_ID = "r_1234567890ab"
ITEM = "i_00000000000a"
VERIFY = "v_000000000001"
NOW = 1_753_747_200


@pytest.fixture
def closed_run(tmp_path):
    conn = open_db(tmp_path)
    with conn:
        conn.execute(
            "INSERT INTO run (id, prompt, mode, goal, disposition, backend, model,"
            " preset, executor, started_at) VALUES (?, 'p', 'closed', 'ship it',"
            " 'adopt', 'claude-cli', 'opus', 'full', 'delegate', ?)",
            (RUN_ID, NOW),
        )
        conn.execute(
            "INSERT INTO item (id, run_id, ordinal, statement, kind, owner, state,"
            " block_kind, block_reason, consecutive_failures, frozen, created_at)"
            " VALUES (?, ?, 0, 'fix the thing', 'build', 'agent', 'blocked',"
            " 'dependency', 'retry limit reached (2/2)', 2, 0, ?)",
            (ITEM, RUN_ID, NOW),
        )
        conn.execute(
            "INSERT INTO verify_cmd (id, item_id, command, timeout_s)"
            " VALUES (?, ?, 'pytest -q', 600)",
            (VERIFY, ITEM),
        )
        conn.execute("UPDATE item SET frozen = 1 WHERE id = ?", (ITEM,))
    yield conn, tmp_path
    conn.close()


def _record(root, claim=None):
    return main(
        [
            "finding",
            str(root),
            "--established",
            "--claim",
            claim or f"verify {VERIFY} fails under load, not on the code",
            "--evidence",
            "same tree_sha passes when re-run; two failures at 109s and 110s"
            " against 106s idle",
            "--obtained-by",
            "re-ran the identical command against the identical tree",
        ]
    )


def test_a_closed_run_accepts_a_finding(closed_run):
    conn, root = closed_run
    conn.commit()
    assert _record(root) == 0
    fresh = open_db(root)
    try:
        assert fresh.execute("SELECT COUNT(*) FROM finding").fetchone()[0] == 1
    finally:
        fresh.close()
    assert VERIFY in (root / "FINDINGS.md").read_text(encoding="utf-8")


def test_the_amendment_path_works_end_to_end_on_a_closed_run(closed_run):
    """The whole point. Before this, the gate could never be satisfied here."""
    conn, root = closed_run
    conn.commit()
    assert _record(root) == 0
    fresh = open_db(root)
    try:
        fid = fresh.execute("SELECT id FROM finding").fetchone()[0]
    finally:
        fresh.close()

    assert (
        main(
            [
                "amend-verify",
                str(root),
                "--verify",
                VERIFY,
                "--command",
                "test -d src",
                "--justified-by",
                fid,
                # Required and executed since the amendment of 2026-08-01: the
                # replacement must be shown able to fail before it is written
                # into a frozen checklist (SPEC.md §3 rule 3).
                "--negative-control",
                "test -d no-such-directory",
            ]
        )
        == 0
    )

    fresh = open_db(root)
    try:
        live = amend.live_verifies(fresh, ITEM)
        assert len(live) == 1 and live[0]["id"] != VERIFY
        assert live[0]["justified_by"] == fid
        assert fresh.execute(
            "SELECT state, consecutive_failures FROM item WHERE id = ?", (ITEM,)
        ).fetchone() == ("ready", 0)
    finally:
        fresh.close()


def test_the_closed_rendering_counts_them(closed_run):
    """The refusal argued a finding here would be "stored where nothing looks".
    Counting it is what makes that untrue."""
    conn, root = closed_run
    conn.commit()
    _record(root)
    fresh = open_db(root)
    try:
        out = render_progress(fresh, now=NOW + 60)
    finally:
        fresh.close()
    assert "findings: 1 recorded" in out


def test_a_closed_run_still_has_no_findings_section(closed_run):
    """The doctrine that survives: on a closed run a finding is not progress.
    A count is not a section, and receipts remain what earns a tick."""
    conn, root = closed_run
    conn.commit()
    _record(root, claim="the sky is blue")
    fresh = open_db(root)
    try:
        out = render_progress(fresh, now=NOW + 60)
    finally:
        fresh.close()
    assert "established:" not in out
    assert "ruled out:" not in out
    assert "the sky is blue" not in out


def test_a_closed_run_with_no_findings_says_nothing(closed_run):
    """Negative control. The common case by a wide margin: a closed run records
    no findings at all, and must render exactly as it did before."""
    conn, root = closed_run
    conn.commit()
    fresh = open_db(root)
    try:
        out = render_progress(fresh, now=NOW + 60)
    finally:
        fresh.close()
    assert "findings:" not in out
    assert "verifies amended:" not in out


def test_an_unjustified_amendment_is_still_refused_on_a_closed_run(closed_run):
    """Negative control on the gate itself. Opening findings to closed runs
    must not open the door — evidence is still the price."""
    conn, root = closed_run
    conn.commit()
    assert (
        main(
            [
                "amend-verify",
                str(root),
                "--verify",
                VERIFY,
                "--command",
                "test -d src",
                "--justified-by",
                "f_000000000000",
                "--negative-control",
                "test -d no-such-directory",
            ]
        )
        == 1
    )
    fresh = open_db(root)
    try:
        assert [v["id"] for v in amend.live_verifies(fresh, ITEM)] == [VERIFY]
    finally:
        fresh.close()


def test_an_open_run_is_unaffected(tmp_path):
    """Negative control: the open path, which was never refused, still works
    and still renders its findings as a section rather than a count."""
    conn = open_db(tmp_path)
    with conn:
        conn.execute(
            "INSERT INTO run (id, prompt, mode, goal, disposition, backend, model,"
            " started_at) VALUES (?, 'p', 'open', 'find out', 'create', 'faux',"
            " 'faux-1', ?)",
            (RUN_ID, NOW),
        )
    conn.commit()
    conn.close()
    assert _record(tmp_path, claim="the tree is three levels deep") == 0
    fresh = open_db(tmp_path)
    try:
        out = render_progress(fresh, now=NOW + 60)
    finally:
        fresh.close()
    assert "established:" in out
    assert "the tree is three levels deep" in out
