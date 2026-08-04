"""Receipt-gated ticks (core-plan #12): the tick is earned, never reported.

The item's own verify contract: a stale ``tree_sha`` does not tick; exit 2
routes to blocked without failing; a dropped ``assertion_count`` halts the
item; an item whose negative control passes is refused.
"""

from __future__ import annotations

import hashlib
import sqlite3
import subprocess

import pytest

from plimsoll import loop, receipts
from plimsoll.db import open_db
from plimsoll.events import events_path, read_events
from plimsoll.faux_backend import FauxBackend, text_response, tool_call_response

RUN_ID = "r_1234567890ab"
ITEM = "i_aaaaaaaaaaaa"
VID = f"v_{ITEM}_0"
NOW = 1_753_747_200


def _git(root, *args):
    return subprocess.run(
        ["git", "-C", str(root), *args], capture_output=True, text=True, check=True
    ).stdout


@pytest.fixture
def repo(tmp_path):
    """A tmp git repo with its own identity — never the global config's."""
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-q")
    _git(root, "config", "user.name", "receipts-test")
    _git(root, "config", "user.email", "receipts-test@example.invalid")
    _git(root, "config", "commit.gpgsign", "false")
    (root / "README.md").write_text("hello repo\n", encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "initial")
    return root


@pytest.fixture
def db(tmp_path):
    """State store in a sibling dir, so git add -A never sweeps the db."""
    state = tmp_path / "state"
    conn = open_db(state)
    with conn:
        conn.execute(
            "INSERT INTO run (id, prompt, mode, goal, disposition, backend, model,"
            " started_at) VALUES (?, 'p', 'closed', 'build the thing', 'create',"
            " 'faux', 'faux-1', ?)",
            (RUN_ID, NOW),
        )
    yield conn, events_path(state)
    conn.close()


def _mk_item(
    conn: sqlite3.Connection,
    *,
    verify: str = "test -f out.txt",
    negative_control: str | None = None,
    assertion_regex: str | None = None,
):
    with conn:
        conn.execute(
            "INSERT INTO item (id, run_id, ordinal, statement, kind, owner, state,"
            " consecutive_failures, frozen, created_at)"
            " VALUES (?, ?, 0, ?, 'build', 'agent', 'ready', 0, 0, ?)",
            (ITEM, RUN_ID, f"do {ITEM}", NOW),
        )
        conn.execute(
            "INSERT INTO verify_cmd (id, item_id, command, timeout_s,"
            " negative_control, assertion_regex) VALUES (?, ?, ?, 60, ?, ?)",
            (VID, ITEM, verify, negative_control, assertion_regex),
        )
        conn.execute("UPDATE item SET frozen = 1")


def _writes_out_txt():
    """PREPARE note, EXECUTE writes out.txt, COMMIT summary."""
    return FauxBackend(
        script=[
            text_response("note: write out.txt"),
            tool_call_response(
                [("write_file", {"path": "out.txt", "content": "built\n"})]
            ),
            text_response("wrote out.txt"),
            text_response("summary: out.txt added"),
        ]
    )


def _item_row(conn):
    return conn.execute(
        "SELECT state, block_kind, block_reason, consecutive_failures FROM item"
        " WHERE id = ?",
        (ITEM,),
    ).fetchone()


def _receipts(conn):
    return conn.execute(
        "SELECT command, exit_code, output_sha256, tree_sha, assertion_count,"
        " negative_control_exit, ran_at FROM receipt WHERE verify_cmd_id = ?"
        " ORDER BY rowid",
        (VID,),
    ).fetchall()


# --- unit: worktree_sha and parse_assertion_count ---------------------------


def test_worktree_sha_is_stable_and_tracks_content(repo):
    first = receipts.worktree_sha(repo)
    assert first == receipts.worktree_sha(repo)  # deterministic
    (repo / "new.txt").write_text("x\n", encoding="utf-8")
    changed = receipts.worktree_sha(repo)
    assert changed != first  # untracked content counts
    # The real index was never touched: nothing staged.
    assert _git(repo, "diff", "--cached", "--name-only") == ""


def test_worktree_sha_ignores_gitignored_files(repo):
    (repo / ".gitignore").write_text("scratch/\n", encoding="utf-8")
    before = receipts.worktree_sha(repo)
    (repo / "scratch").mkdir()
    (repo / "scratch" / "cache.bin").write_text("junk", encoding="utf-8")
    assert receipts.worktree_sha(repo) == before


def test_parse_assertion_count_defaults_and_custom_regex():
    assert receipts.parse_assertion_count("129 passed in 4.2s\n") == 129
    assert receipts.parse_assertion_count("3 passed, 2 failed\n") == 5
    assert receipts.parse_assertion_count("2 failed\n") == 2
    assert receipts.parse_assertion_count("ok\n") is None
    assert receipts.parse_assertion_count("ran 7 checks", r"ran (\d+) checks") == 7
    assert receipts.parse_assertion_count("no counts here", r"ran (\d+) checks") is None


def test_check_gate_missing_receipt(repo, db):
    conn, _ = db
    _mk_item(conn)
    verdict = receipts.check_gate(conn, ITEM, tree_sha=receipts.worktree_sha(repo))
    assert verdict.status == "missing"


# --- happy path -------------------------------------------------------------


def test_pass_writes_receipt_and_ticks(repo, db):
    conn, path = db
    _mk_item(conn, verify="test -f out.txt && echo '3 passed'")

    state = loop.run_item(conn, path, ITEM, _writes_out_txt(), repo, now=NOW)

    assert state == "done"
    rows = _receipts(conn)
    assert len(rows) == 1
    command, exit_code, output_sha, tree_sha, count, control_exit, ran_at = rows[0]
    assert command == "test -f out.txt && echo '3 passed'"
    assert exit_code == 0
    assert count == 3
    assert control_exit is None  # no control defined
    assert ran_at == NOW
    assert output_sha == hashlib.sha256(b"3 passed\n").hexdigest()
    # The receipt pins the tree the verify ran against. The commit itself
    # changes nothing the verify saw, but the DEVLOG entry (1b-13) is
    # appended after the verify, so the post-commit tree differs by exactly
    # that append — remove it and the shas must agree again.
    assert tree_sha != receipts.worktree_sha(repo)
    (repo / "DEVLOG.md").unlink()
    assert tree_sha == receipts.worktree_sha(repo)

    events = read_events(path)
    written = [e for e in events if e["type"] == "receipt.written"]
    assert len(written) == 1
    assert written[0]["data"]["verify_cmd_id"] == VID
    assert written[0]["data"]["receipt_id"] == receipts.receipt_id(
        VID, conn.execute("SELECT id FROM attempt WHERE item_id = ?", (ITEM,)).fetchone()[0]
    )
    ran = next(e["data"] for e in events if e["type"] == "verify.ran")
    assert ran["assertion_count"] == 3  # item 11's Nones are now filled
    assert ran["tree_sha"] == tree_sha


# --- stale tree_sha ---------------------------------------------------------


def test_stale_tree_sha_does_not_tick(repo, db, monkeypatch):
    """The tree moved after the verify ran, so the verify proves nothing.

    The mutation is injected where the subject of this test actually lives:
    after `loop.run_verify` has returned, which is after the last command, its
    control and the discard — the moment the verify window closes (SCHEMA.md
    §1, 2026-08-04). It used to be injected one measurement earlier, inside the
    sequence, where the harness's own bytecode is indistinguishable from it and
    where the gate deliberately no longer looks.
    """
    conn, path = db
    _mk_item(conn)

    real = loop.run_verify

    def mutate_after_the_verify(*args, **kwargs):
        result = real(*args, **kwargs)
        (repo / "surprise.txt").write_text("mutated\n", encoding="utf-8")
        return result

    monkeypatch.setattr(loop, "run_verify", mutate_after_the_verify)

    state = loop.run_item(conn, path, ITEM, _writes_out_txt(), repo, now=NOW)

    assert state == "ready"  # a failure, not a halt: retry can re-earn the tick
    item_state, _, _, failures = _item_row(conn)
    assert item_state == "ready" and failures == 1
    outcome, error = conn.execute(
        "SELECT outcome, error FROM attempt WHERE item_id = ?", (ITEM,)
    ).fetchone()
    assert outcome == "failed"
    assert "tick refused (stale)" in error
    assert not [e for e in read_events(path) if e["type"] == "commit.made"]


def test_stale_control_a_receipt_from_another_attempt_cannot_tick(repo, db):
    """The half of the old clause that got stronger, not weaker.

    The rule the verify window replaces compared each receipt to the current
    tree, and that comparison had one hole: an attempt that changes nothing
    leaves the tree exactly where the last one did, so a receipt earned by an
    earlier attempt matched and could carry a tick it never earned in this one.
    Named by identity now — a receipt is evidence for the verify that wrote it
    and for no other — so the tree agreeing is not enough.

    Driven straight at `check_gate` because the loop cannot reach this state on
    purpose: `run_verify` re-runs every live command on every attempt.
    """
    conn, _ = db
    _mk_item(conn)
    tree = receipts.worktree_sha(repo)
    with conn:
        conn.execute(
            "INSERT INTO attempt (id, item_id, seq, started_at, ended_at, outcome)"
            " VALUES ('a_earlier00000', ?, 0, ?, ?, 'failed')",
            (ITEM, NOW - 100, NOW - 90),
        )
        conn.execute(
            "INSERT INTO receipt (id, item_id, verify_cmd_id, attempt_id, command,"
            " exit_code, duration_ms, output_sha256, tree_sha, assertion_count,"
            " negative_control_exit, ran_at)"
            " VALUES ('r_earlier00000', ?, ?, 'a_earlier00000', 'test -f out.txt',"
            " 0, 1, 'x', ?, NULL, NULL, ?)",
            (ITEM, VID, tree, NOW - 90),
        )

    this_verify = receipts.VerifyWindow(attempt_id="a_thisone00000", closed_on=tree)
    verdict = receipts.check_gate(conn, ITEM, tree_sha=tree, window=this_verify)
    assert verdict.status == "stale"
    assert "a_earlier00000" in verdict.detail

    # The same row, judged with no window named: the old clause, which sees a
    # receipt whose tree matches and admits it. Kept as the contrast, and
    # because a caller that cannot say when its verify ran gets that reading.
    assert receipts.check_gate(conn, ITEM, tree_sha=tree).status == "ok"


# --- exit 2 -----------------------------------------------------------------


def test_exit_2_routes_to_blocked_without_failing(repo, db):
    conn, path = db
    _mk_item(conn, verify="exit 2")
    backend = FauxBackend(script=[text_response("note"), text_response("nothing")])

    state = loop.run_item(conn, path, ITEM, backend, repo, now=NOW)

    assert state == "blocked"
    item_state, kind, reason, failures = _item_row(conn)
    assert item_state == "blocked" and kind == "sticky"
    assert failures == 0  # "does not fail": the counter never moved
    assert "preconditions unmet (exit 2)" in reason

    outcome, ended_at = conn.execute(
        "SELECT outcome, ended_at FROM attempt WHERE item_id = ?", (ITEM,)
    ).fetchone()
    assert outcome == "abandoned" and ended_at == NOW  # ended, not left open

    # The receipt records the 2; no tick was earned.
    ((_, exit_code, *_),) = _receipts(conn)
    assert exit_code == 2
    events = read_events(path)
    assert not [e for e in events if e["type"] == "receipt.written"]
    raised = next(e for e in events if e["type"] == "blocked.raised")
    assert raised["data"] == {
        "block_kind": "sticky",
        "reason": "preconditions unmet (exit 2): exit 2",
        "owed": "exit 2",  # the exact command that discharges the block
    }


# --- assertion-count drop ---------------------------------------------------


def test_assertion_count_drop_halts_the_item(repo, db):
    conn, path = db
    _mk_item(conn, verify="test -f out.txt && echo '1 passed'")
    with conn:
        # A prior attempt whose receipt covered more ground (5 assertions).
        conn.execute(
            "INSERT INTO attempt (id, item_id, seq, started_at, ended_at, outcome)"
            " VALUES ('a_seed00000000', ?, 0, ?, ?, 'failed')",
            (ITEM, NOW - 100, NOW - 90),
        )
        conn.execute(
            "INSERT INTO receipt (id, item_id, verify_cmd_id, attempt_id, command,"
            " exit_code, duration_ms, output_sha256, tree_sha, assertion_count,"
            " negative_control_exit, ran_at)"
            " VALUES ('r_seed00000000', ?, ?, 'a_seed00000000', 'c', 1, 1, 'x',"
            " 'oldtree', 5, NULL, ?)",
            (ITEM, VID, NOW - 90),
        )

    state = loop.run_item(conn, path, ITEM, _writes_out_txt(), repo, now=NOW)

    assert state == "blocked"
    item_state, kind, reason, _ = _item_row(conn)
    assert item_state == "blocked" and kind == "sticky"  # retry re-runs the same lie
    assert "assertion count fell 5 → 1" in reason
    outcome = conn.execute(
        "SELECT outcome FROM attempt WHERE id <> 'a_seed00000000' AND item_id = ?",
        (ITEM,),
    ).fetchone()[0]
    assert outcome == "failed"
    assert not [e for e in read_events(path) if e["type"] == "commit.made"]


def test_null_assertion_counts_do_not_trip_the_drop_rule(repo, db):
    conn, path = db
    # Prior receipt counted 5; this verify reports no count at all → skip rule.
    _mk_item(conn)
    with conn:
        conn.execute(
            "INSERT INTO attempt (id, item_id, seq, started_at, ended_at, outcome)"
            " VALUES ('a_seed00000000', ?, 0, ?, ?, 'failed')",
            (ITEM, NOW - 100, NOW - 90),
        )
        conn.execute(
            "INSERT INTO receipt (id, item_id, verify_cmd_id, attempt_id, command,"
            " exit_code, duration_ms, output_sha256, tree_sha, assertion_count,"
            " negative_control_exit, ran_at)"
            " VALUES ('r_seed00000000', ?, ?, 'a_seed00000000', 'c', 1, 1, 'x',"
            " 'oldtree', 5, NULL, ?)",
            (ITEM, VID, NOW - 90),
        )

    assert loop.run_item(conn, path, ITEM, _writes_out_txt(), repo, now=NOW) == "done"


# --- negative control -------------------------------------------------------


def test_passing_negative_control_is_refused(repo, db):
    conn, path = db
    # 'true' exits 0: the control cannot fail, so the verify proves nothing.
    _mk_item(conn, negative_control="true")

    state = loop.run_item(conn, path, ITEM, _writes_out_txt(), repo, now=NOW)

    assert state == "blocked"
    item_state, kind, reason, _ = _item_row(conn)
    assert item_state == "blocked" and kind == "sticky"
    assert "negative control" in reason
    ((_, exit_code, _, _, _, control_exit, _),) = _receipts(conn)
    assert exit_code == 0 and control_exit == 0  # the receipt records the pass
    assert not [e for e in read_events(path) if e["type"] == "receipt.written"]


def test_failing_negative_control_ticks(repo, db):
    conn, path = db
    _mk_item(conn, negative_control="false")

    assert loop.run_item(conn, path, ITEM, _writes_out_txt(), repo, now=NOW) == "done"
    ((_, exit_code, _, _, _, control_exit, _),) = _receipts(conn)
    assert exit_code == 0 and control_exit == 1  # proved it can fail


def test_custom_assertion_regex_feeds_the_receipt(repo, db):
    conn, path = db
    _mk_item(
        conn,
        verify="test -f out.txt && echo 'ran 7 checks'",
        assertion_regex=r"ran (\d+) checks",
    )

    assert loop.run_item(conn, path, ITEM, _writes_out_txt(), repo, now=NOW) == "done"
    ((_, _, _, _, count, _, _),) = _receipts(conn)
    assert count == 7
