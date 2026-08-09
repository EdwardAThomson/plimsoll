"""Watcher tests — core-plan #17.

The verify contract: SILENT fires on an event gap; a ``seq`` gap fires;
status matching is by field, never by whole string; and the negative
control — a watcher that cannot read the stream alerts rather than going
quiet. Plus the rest of the alert set (FAIL / STALL / BLOCKED(sticky) /
ENDED), ``--notify-cmd`` delivery, and the watcher's own heartbeat.

Well-formed fixtures go through ``append_event`` against a real database
(the production writer); damaged streams are hand-written, because the
writer refuses to produce them.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from plimsoll import watcher
from plimsoll.db import open_db
from plimsoll.events import CorruptStream, append_event, events_path, read_events

REPO_ROOT = Path(__file__).resolve().parents[1]
RUN_ID = "r_1234567890ab"
NOW = 1_753_747_200


def _insert_run(conn, run_id=RUN_ID):
    with conn:
        conn.execute(
            "INSERT INTO run (id, prompt, mode, goal, disposition, backend, model,"
            " preset, started_at) VALUES (?, 'p', 'closed', 'build the thing',"
            " 'create', 'faux', 'faux-1', 'full', ?)",
            (run_id, NOW),
        )


def _seed(tmp_path, *events, run_id=RUN_ID):
    """A real stream: run row + run.started + the given (type, item_id, data)."""
    conn = open_db(tmp_path)
    _insert_run(conn, run_id)
    path = events_path(tmp_path)
    append_event(conn, path, run_id, "run.started", data={"mode": "closed"})
    for etype, item_id, data in events:
        append_event(conn, path, run_id, etype, item_id=item_id, data=data)
    conn.close()


def _kinds(alerts):
    return [a["kind"] for a in alerts]


# --- SILENT: the event-gap alert --------------------------------------------


class TestSilent:
    def test_fires_on_event_gap(self, tmp_path):
        _seed(tmp_path, ("loop.heartbeat", None, {"pid": 1234}))
        alerts = watcher.scan(
            tmp_path, now=time.time() + 3600, silent_ttl_s=600
        )
        assert _kinds(alerts) == ["SILENT"]
        assert alerts[0]["run_id"] == RUN_ID
        assert alerts[0]["data"]["silent_for_s"] >= 3600

    def test_quiet_while_beats_are_fresh(self, tmp_path):
        _seed(tmp_path, ("loop.heartbeat", None, {"pid": 1234}))
        assert watcher.scan(tmp_path, now=time.time(), silent_ttl_s=600) == []

    def test_not_after_run_ended(self, tmp_path):
        # An ended run is allowed to be quiet forever: ENDED, never SILENT.
        _seed(
            tmp_path,
            (
                "run.ended",
                None,
                {"end_reason": "goal_verified", "items_done": 2, "items_total": 2},
            ),
        )
        alerts = watcher.scan(
            tmp_path, now=time.time() + 7 * 86400, silent_ttl_s=600
        )
        assert _kinds(alerts) == ["ENDED"]

    def test_run_id_filter_scopes_the_scan(self, tmp_path):
        _seed(tmp_path, ("loop.heartbeat", None, {"pid": 1234}))
        alerts = watcher.scan(
            tmp_path, run_id="r_other", now=time.time() + 3600, silent_ttl_s=600
        )
        assert alerts == []


# --- seq gap and the negative control ---------------------------------------


def _envelope(seq, etype="loop.heartbeat", run_id=RUN_ID):
    return json.dumps(
        {
            "ts": "2026-07-29T00:00:00.000Z",
            "run_id": run_id,
            "seq": seq,
            "type": etype,
            "item_id": None,
            "data": {},
        }
    )


class TestUnreadable:
    def test_seq_gap_fires(self, tmp_path):
        path = events_path(tmp_path)
        path.parent.mkdir(parents=True)
        path.write_text(
            "\n".join(_envelope(s) for s in (0, 1, 3)) + "\n", encoding="utf-8"
        )
        alerts = watcher.scan(tmp_path, now=time.time(), silent_ttl_s=600)
        assert _kinds(alerts) == ["UNREADABLE"]
        assert any("seq" in p for p in alerts[0]["data"]["problems"])

    def test_seq_duplicate_fires(self, tmp_path):
        """A reallocated seq (the orphan-line window, SCHEMA.md §3 amendment
        2026-08-09) must land here, not pass as a healthy stream."""
        path = events_path(tmp_path)
        path.parent.mkdir(parents=True)
        path.write_text(
            "\n".join(_envelope(s) for s in (0, 1, 1)) + "\n", encoding="utf-8"
        )
        alerts = watcher.scan(tmp_path, now=time.time(), silent_ttl_s=600)
        assert _kinds(alerts) == ["UNREADABLE"]
        assert any("expected seq 2, saw 1" in p for p in alerts[0]["data"]["problems"])

    def test_malformed_line_fires(self, tmp_path):
        path = events_path(tmp_path)
        path.parent.mkdir(parents=True)
        path.write_text(
            _envelope(0) + "\n{not json}\n" + _envelope(1) + "\n",
            encoding="utf-8",
        )
        alerts = watcher.scan(tmp_path, now=time.time(), silent_ttl_s=600)
        assert _kinds(alerts) == ["UNREADABLE"]

    def test_truncated_final_line_fires(self, tmp_path):
        path = events_path(tmp_path)
        path.parent.mkdir(parents=True)
        path.write_text(
            _envelope(0) + "\n" + _envelope(1)[:20], encoding="utf-8"
        )
        alerts = watcher.scan(tmp_path, now=time.time(), silent_ttl_s=600)
        assert _kinds(alerts) == ["UNREADABLE"]

    @pytest.mark.skipif(os.geteuid() == 0, reason="root ignores file modes")
    def test_unreadable_file_alerts_not_quiet(self, tmp_path):
        _seed(tmp_path, ("loop.heartbeat", None, {"pid": 1234}))
        path = events_path(tmp_path)
        path.chmod(0)
        try:
            alerts = watcher.scan(tmp_path, now=time.time(), silent_ttl_s=600)
        finally:
            path.chmod(0o644)
        assert _kinds(alerts) == ["UNREADABLE"]

    def test_damage_never_yields_stale_run_alerts(self, tmp_path):
        # Partial contents of a damaged stream must not feed SILENT/ENDED
        # judgments: one UNREADABLE alert, nothing derived from what parsed.
        path = events_path(tmp_path)
        path.parent.mkdir(parents=True)
        path.write_text(
            _envelope(0) + "\n" + _envelope(2) + "\n", encoding="utf-8"
        )
        alerts = watcher.scan(
            tmp_path, now=time.time() + 3600, silent_ttl_s=600
        )
        assert _kinds(alerts) == ["UNREADABLE"]


# --- field matching, never whole-string -------------------------------------


class TestFieldMatching:
    def test_ended_keys_off_end_reason_field(self, tmp_path):
        # A decorated free-text alongside the field must not change the
        # verdict: `exited (cost budget reserve reached (...))` never equals
        # `exited`, so nothing may compare rendered strings.
        _seed(
            tmp_path,
            (
                "run.ended",
                None,
                {
                    "end_reason": "operator_stopped",
                    "items_done": 1,
                    "items_total": 2,
                    "note": "exited (cost budget reserve reached (cap 3.00))",
                },
            ),
        )
        alerts = watcher.scan(tmp_path, now=time.time(), silent_ttl_s=600)
        assert _kinds(alerts) == ["ENDED"]
        assert alerts[0]["data"]["end_reason"] == "operator_stopped"
        assert "operator_stopped" in alerts[0]["detail"]

    def test_fail_matches_to_field_with_decorated_reason(self, tmp_path):
        _seed(
            tmp_path,
            (
                "item.state_changed",
                "i_1",
                {
                    "from": "running",
                    "to": "failed",
                    "reason": "verify exited 3 (unexpected (nested parens))",
                },
            ),
        )
        alerts = watcher.scan(tmp_path, now=time.time(), silent_ttl_s=600)
        assert _kinds(alerts) == ["FAIL"]
        assert alerts[0]["item_id"] == "i_1"

    def test_failed_looking_reason_on_done_item_is_quiet(self, tmp_path):
        # The reason string screams "failed"; the ``to`` field says done.
        # A whole-string matcher would fire here — the field matcher must not.
        _seed(
            tmp_path,
            (
                "item.state_changed",
                "i_1",
                {"from": "running", "to": "done", "reason": "was failed, now fixed"},
            ),
        )
        assert watcher.scan(tmp_path, now=time.time(), silent_ttl_s=600) == []


# --- FAIL / STALL / BLOCKED(sticky) -----------------------------------------


class TestAlertSet:
    def test_stall_passes_through(self, tmp_path):
        _seed(
            tmp_path,
            (
                "stall.detected",
                None,
                {"window": 5, "items_since_result": 0, "tried": ["i_1"]},
            ),
        )
        alerts = watcher.scan(tmp_path, now=time.time(), silent_ttl_s=600)
        assert _kinds(alerts) == ["STALL"]
        assert alerts[0]["data"]["window"] == 5

    def test_sticky_blocked_fires_cleared_and_dependency_do_not(self, tmp_path):
        _seed(
            tmp_path,
            (
                "blocked.raised",
                "i_sticky",
                {"block_kind": "sticky", "reason": "needs a key", "owed": "KEY"},
            ),
            (
                "blocked.raised",
                "i_cleared",
                {"block_kind": "sticky", "reason": "was parked", "owed": None},
            ),
            (
                "blocked.cleared",
                "i_cleared",
                {"block_kind": "sticky", "reason": "operator unblocked"},
            ),
            (
                "blocked.raised",
                "i_dep",
                {"block_kind": "dependency", "reason": "waiting on i_0", "owed": None},
            ),
        )
        alerts = watcher.scan(tmp_path, now=time.time(), silent_ttl_s=600)
        assert _kinds(alerts) == ["BLOCKED"]
        assert alerts[0]["item_id"] == "i_sticky"

    def test_dedup_within_a_scan(self, tmp_path):
        _seed(
            tmp_path,
            ("stall.detected", None, {"window": 5}),
            ("stall.detected", None, {"window": 5}),
        )
        alerts = watcher.scan(tmp_path, now=time.time(), silent_ttl_s=600)
        assert _kinds(alerts) == ["STALL"]


# --- EXHAUSTED: the alert r_8d33e3b4185c needed ------------------------------


EXHAUSTED_DATA = {
    "items_done": 2,
    "items_total": 8,
    "blocked": ["#3 i_aaaaaaaaaaaa"],
    "waiting_on_blocked": 5,
}


class TestExhausted:
    """The queue halted and nothing alerted (run r_8d33e3b4185c).

    That run exhausted its queue twenty-one minutes after launch with one
    item parked and five behind it; `lifecycle._record_exhausted` wrote the
    event, the item state and BLOCKED.md exactly as it promises, and the
    operator found out nine and a half hours later because no alert kind
    matched `run.exhausted`. These are the assertions that would have caught
    it, plus the two directions that must stay quiet.
    """

    def test_exhaustion_alerts_with_what_is_parked_and_what_waits(self, tmp_path):
        _seed(tmp_path, ("run.exhausted", None, EXHAUSTED_DATA))
        alerts = watcher.scan(tmp_path, now=time.time(), silent_ttl_s=999999)
        assert _kinds(alerts) == ["EXHAUSTED"]
        alert = alerts[0]
        assert alert["run_id"] == RUN_ID
        # Detail has to be actionable on a phone at 01:40: which items hold
        # the queue, how many wait behind them, and how far the run got.
        assert "#3 i_aaaaaaaaaaaa" in alert["detail"]
        assert "5 item(s) waiting" in alert["detail"]
        assert "2 of 8 done" in alert["detail"]
        # And the parsed event travels whole, for whatever reads the JSON.
        assert alert["data"] == EXHAUSTED_DATA

    def test_dependency_park_that_halts_the_queue_is_alerted(self, tmp_path):
        """Last night's shape exactly: the parked item was
        `blocked(dependency)` (the breaker's park at the retry limit), which
        BLOCKED deliberately does not cover. EXHAUSTED covers it, at the
        moment it stopped being recoverable."""
        _seed(
            tmp_path,
            (
                "item.state_changed",
                "i_aaaaaaaaaaaa",
                {"from": "running", "to": "failed", "reason": "verify exited 1"},
            ),
            (
                "blocked.raised",
                "i_aaaaaaaaaaaa",
                {
                    "block_kind": "dependency",
                    "reason": "retry limit reached (3/3): verify exited 1",
                    "owed": None,
                },
            ),
            ("run.exhausted", None, EXHAUSTED_DATA),
        )
        alerts = watcher.scan(tmp_path, now=time.time(), silent_ttl_s=999999)
        # FAIL at the cause, EXHAUSTED at the consequence, and no standing
        # BLOCKED: SPEC.md §7's alert set is BLOCKED(sticky) and stays so.
        assert _kinds(alerts) == ["FAIL", "EXHAUSTED"]

    def test_healthy_run_raises_no_exhaustion_alert(self, tmp_path):
        """The must-not-fire direction. A run whose items are moving emits no
        `run.exhausted`, so an alarm here would show on every healthy run,
        which is how an alerting channel becomes wallpaper."""
        _seed(
            tmp_path,
            ("loop.heartbeat", None, {"pid": 1234}),
            (
                "item.state_changed",
                "i_aaaaaaaaaaaa",
                {"from": "verifying", "to": "done", "reason": "receipt written"},
            ),
            ("loop.heartbeat", None, {"pid": 1234}),
        )
        assert watcher.scan(tmp_path, now=time.time(), silent_ttl_s=999999) == []

    def test_ended_run_reports_its_ending_not_its_exhaustion(self, tmp_path):
        """A halt the operator resolved with `stop` is history, not an
        emergency (`progress._alarms` draws the same line)."""
        _seed(
            tmp_path,
            ("run.exhausted", None, EXHAUSTED_DATA),
            (
                "run.ended",
                None,
                {"end_reason": "operator_stopped", "items_done": 2, "items_total": 8},
            ),
        )
        alerts = watcher.scan(tmp_path, now=time.time(), silent_ttl_s=999999)
        assert _kinds(alerts) == ["ENDED"]

    def test_second_exhaustion_reports_the_current_parked_set(self, tmp_path):
        """Unblock, resume, exhaust again: the alert must carry the parked set
        as it is now, not as it was before the operator intervened."""
        _seed(
            tmp_path,
            ("run.exhausted", None, EXHAUSTED_DATA),
            (
                "blocked.cleared",
                "i_aaaaaaaaaaaa",
                {"block_kind": "dependency", "reason": "operator: fixed", "owed": None},
            ),
            (
                "run.exhausted",
                None,
                {
                    "items_done": 5,
                    "items_total": 8,
                    "blocked": ["#7 i_bbbbbbbbbbbb"],
                    "waiting_on_blocked": 1,
                },
            ),
        )
        alerts = watcher.scan(tmp_path, now=time.time(), silent_ttl_s=999999)
        assert _kinds(alerts) == ["EXHAUSTED"]
        assert "#7 i_bbbbbbbbbbbb" in alerts[0]["detail"]
        assert "#3 i_aaaaaaaaaaaa" not in alerts[0]["detail"]

    def test_exhausted_is_a_declared_alert_kind(self, tmp_path):
        assert "EXHAUSTED" in watcher.ALERT_KINDS


# --- delivery ---------------------------------------------------------------


def _cli(root, *extra):
    return subprocess.run(
        [sys.executable, "-m", "plimsoll.watcher", str(root), "--once", *extra],
        capture_output=True,
        text=True,
        cwd=REPO_ROOT,
    )


class TestDelivery:
    def test_notify_cmd_gets_one_json_line_per_alert(self, tmp_path):
        _seed(
            tmp_path,
            (
                "item.state_changed",
                "i_1",
                {"from": "running", "to": "failed", "reason": "boom"},
            ),
            (
                "blocked.raised",
                "i_2",
                {"block_kind": "sticky", "reason": "parked", "owed": None},
            ),
        )
        sink = tmp_path / "sink"
        result = _cli(
            tmp_path, "--notify-cmd", f"cat >> {sink}", "--ttl-s", "999999"
        )
        assert result.returncode == 0
        lines = [json.loads(x) for x in sink.read_text().splitlines()]
        assert sorted(a["kind"] for a in lines) == ["BLOCKED", "FAIL"]

    def test_failing_notify_cmd_does_not_crash_the_watcher(self, tmp_path):
        _seed(
            tmp_path,
            (
                "item.state_changed",
                "i_1",
                {"from": "running", "to": "failed", "reason": "boom"},
            ),
        )
        result = _cli(tmp_path, "--notify-cmd", "exit 7", "--ttl-s", "999999")
        assert result.returncode == 0
        assert "notify-cmd exited 7" in result.stderr

    def test_deliver_without_cmd_reports_no_problems(self, tmp_path, capsys):
        problems = watcher.deliver(
            [{"kind": "FAIL", "run_id": RUN_ID, "item_id": "i", "detail": "d",
              "data": {}}]
        )
        assert problems == []
        assert json.loads(capsys.readouterr().out)["kind"] == "FAIL"

    def test_alerting_scan_is_a_working_watcher_exit_0(self, tmp_path):
        # An UNREADABLE stream still exits 0 — the alert IS the output.
        path = events_path(tmp_path)
        path.parent.mkdir(parents=True)
        path.write_text("{not json}\n", encoding="utf-8")
        result = _cli(tmp_path, "--ttl-s", "999999")
        assert result.returncode == 0
        assert json.loads(result.stdout)["kind"] == "UNREADABLE"


# --- the watcher's own heartbeat --------------------------------------------


class TestWatcherHeartbeat:
    def test_beat_writes_valid_contiguous_stream(self, tmp_path):
        assert watcher.beat(tmp_path, now=NOW, pid=42) == 0
        assert watcher.beat(tmp_path, now=NOW + 60, pid=42) == 1
        beats = read_events(watcher.watcher_path(tmp_path))
        assert [b["seq"] for b in beats] == [0, 1]
        assert all(b["type"] == "watcher.heartbeat" for b in beats)
        assert all(b["run_id"] == watcher.WATCHER_STREAM_ID for b in beats)
        assert beats[0]["data"] == {"pid": 42}

    def test_status_missing_fresh_stale(self, tmp_path):
        assert (
            watcher.watcher_heartbeat_status(tmp_path, now=NOW, ttl_s=120)
            == "missing"
        )
        watcher.beat(tmp_path, now=NOW)
        assert (
            watcher.watcher_heartbeat_status(tmp_path, now=NOW + 60, ttl_s=120)
            == "fresh"
        )
        assert (
            watcher.watcher_heartbeat_status(tmp_path, now=NOW + 3600, ttl_s=120)
            == "stale"
        )

    def test_corrupt_watcher_stream_raises_not_quiet(self, tmp_path):
        path = watcher.watcher_path(tmp_path)
        path.parent.mkdir(parents=True)
        path.write_text("{not json}\n", encoding="utf-8")
        with pytest.raises(CorruptStream):
            watcher.watcher_heartbeat_status(tmp_path, now=NOW, ttl_s=120)

    def test_once_beats_even_with_nothing_to_watch(self, tmp_path):
        result = _cli(tmp_path, "--ttl-s", "999999")
        assert result.returncode == 0
        beats = read_events(watcher.watcher_path(tmp_path))
        assert len(beats) == 1 and beats[0]["type"] == "watcher.heartbeat"
