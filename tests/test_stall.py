"""Stall detection (core-plan #20): fires on a dry window, stays quiet when a
finding landed or the frontier narrowed inside it, and is detection only —
the event is emitted, nothing is stopped. Events are built synthetically via
``append_event`` (the same writer the loop uses), so each test states its
stream verbatim."""

from __future__ import annotations

import pytest

from build_harness.db import open_db
from build_harness.events import append_event, events_path, read_events
from build_harness.stall import check_stall

RUN_ID = "r_1234567890ab"
NOW = 1_753_747_200


@pytest.fixture
def env(tmp_path):
    conn = open_db(tmp_path)
    with conn:
        conn.execute(
            "INSERT INTO run (id, prompt, mode, goal, disposition, backend, model,"
            " started_at) VALUES (?, 'p', 'open', 'g', 'create', 'faux', 'faux-1', ?)",
            (RUN_ID, NOW),
        )
    yield conn, events_path(tmp_path)
    conn.close()


def _mk_item(conn, iid, ordinal, statement):
    with conn:
        conn.execute(
            "INSERT INTO item (id, run_id, ordinal, statement, kind, owner, state,"
            " consecutive_failures, frozen, created_at)"
            " VALUES (?, ?, ?, ?, 'inquiry', 'agent', 'ready', 0, 1, ?)",
            (iid, RUN_ID, ordinal, statement, NOW),
        )


def _attempt_ended(conn, path, iid, seq=0, outcome="failed"):
    append_event(
        conn, path, RUN_ID, "attempt.ended", item_id=iid,
        data={"seq": seq, "outcome": outcome, "wall_ms": 0, "cost_usd": None},
    )


def _finding(conn, path):
    append_event(
        conn, path, RUN_ID, "finding.recorded",
        data={"status": "established", "claim": "c"},
    )


def _state_changed(conn, path, iid, to):
    append_event(
        conn, path, RUN_ID, "item.state_changed", item_id=iid,
        data={"from": "verifying", "to": to, "reason": "r"},
    )


class TestCheckStall:
    def test_under_window_never_fires(self, env):
        conn, path = env
        _mk_item(conn, "i_aaaaaaaaaaaa", 0, "probe a")
        _attempt_ended(conn, path, "i_aaaaaaaaaaaa")
        _attempt_ended(conn, path, "i_aaaaaaaaaaaa", seq=1)
        assert check_stall(conn, path, RUN_ID, window=3) is None
        assert all(e["type"] != "stall.detected" for e in read_events(path))

    def test_dry_window_fires_with_tried(self, env):
        conn, path = env
        _mk_item(conn, "i_aaaaaaaaaaaa", 0, "probe a")
        _mk_item(conn, "i_bbbbbbbbbbbb", 1, "probe b")
        _attempt_ended(conn, path, "i_aaaaaaaaaaaa")
        _attempt_ended(conn, path, "i_aaaaaaaaaaaa", seq=1)
        _attempt_ended(conn, path, "i_bbbbbbbbbbbb")
        data = check_stall(conn, path, RUN_ID, window=3)
        assert data == {
            "window": 3,
            "items_since_result": 3,
            "tried": ["probe a", "probe b"],
        }
        event = read_events(path)[-1]
        assert event["type"] == "stall.detected" and event["data"] == data

    def test_finding_inside_window_suppresses(self, env):
        conn, path = env
        _mk_item(conn, "i_aaaaaaaaaaaa", 0, "probe a")
        _attempt_ended(conn, path, "i_aaaaaaaaaaaa")
        _attempt_ended(conn, path, "i_aaaaaaaaaaaa", seq=1)
        _finding(conn, path)
        _attempt_ended(conn, path, "i_aaaaaaaaaaaa", seq=2)
        assert check_stall(conn, path, RUN_ID, window=3) is None

    def test_narrowing_inside_window_suppresses(self, env):
        conn, path = env
        _mk_item(conn, "i_aaaaaaaaaaaa", 0, "probe a")
        for to in ("done", "abandoned"):
            _attempt_ended(conn, path, "i_aaaaaaaaaaaa")
            _attempt_ended(conn, path, "i_aaaaaaaaaaaa", seq=1)
            _state_changed(conn, path, "i_aaaaaaaaaaaa", to)
            _attempt_ended(conn, path, "i_aaaaaaaaaaaa", seq=2)
            assert check_stall(conn, path, RUN_ID, window=3) is None

    def test_result_before_window_does_not_suppress(self, env):
        conn, path = env
        _mk_item(conn, "i_aaaaaaaaaaaa", 0, "probe a")
        _finding(conn, path)  # old news: it precedes the whole window
        _attempt_ended(conn, path, "i_aaaaaaaaaaaa")
        _attempt_ended(conn, path, "i_aaaaaaaaaaaa", seq=1)
        _attempt_ended(conn, path, "i_aaaaaaaaaaaa", seq=2)
        data = check_stall(conn, path, RUN_ID, window=3)
        assert data is not None and data["items_since_result"] == 3

    def test_free_text_done_in_reason_does_not_narrow(self, env):
        conn, path = env
        _mk_item(conn, "i_aaaaaaaaaaaa", 0, "probe a")
        _attempt_ended(conn, path, "i_aaaaaaaaaaaa")
        _attempt_ended(conn, path, "i_aaaaaaaaaaaa", seq=1)
        append_event(
            conn, path, RUN_ID, "item.state_changed", item_id="i_aaaaaaaaaaaa",
            data={"from": "verifying", "to": "failed", "reason": "not done yet"},
        )
        _attempt_ended(conn, path, "i_aaaaaaaaaaaa", seq=2)
        assert check_stall(conn, path, RUN_ID, window=3) is not None

    def test_items_since_result_counts_past_the_window(self, env):
        conn, path = env
        _mk_item(conn, "i_aaaaaaaaaaaa", 0, "probe a")
        _finding(conn, path)
        for seq in range(5):
            _attempt_ended(conn, path, "i_aaaaaaaaaaaa", seq=seq)
        data = check_stall(conn, path, RUN_ID, window=3)
        assert data is not None and data["items_since_result"] == 5

    def test_detection_never_ends_the_run(self, env):
        conn, path = env
        _mk_item(conn, "i_aaaaaaaaaaaa", 0, "probe a")
        for seq in range(3):
            _attempt_ended(conn, path, "i_aaaaaaaaaaaa", seq=seq)
        assert check_stall(conn, path, RUN_ID, window=3) is not None
        ended_at, end_reason = conn.execute(
            "SELECT ended_at, end_reason FROM run WHERE id = ?", (RUN_ID,)
        ).fetchone()
        assert (ended_at, end_reason) == (None, None)
