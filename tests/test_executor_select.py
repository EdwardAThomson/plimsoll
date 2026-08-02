"""Executor selection (core-plan-1b 1b-5).

The verify contract: ``select_executor`` answers ``'loop'`` iff an API key or
OpenRouter route is configured (an empty value is not configured) and reads
only the mapping it is handed; schema v7 records the choice on ``run`` with
default ``'loop'`` — truthful for every pre-seam row — and a CHECK the
database enforces; ``run.started`` carries the recorded executor; and the
``--executor`` flag reaches the run row through the real
``plimsoll.detached`` entry, with auto-selection from the environment
when the flag is absent. Once ``run.started`` has been emitted, the row is
pinned: a resume under a different flag must not contradict the stream.
"""

from __future__ import annotations

import json
import sqlite3
import subprocess
import sys

import pytest

from plimsoll import detached
from plimsoll.db import _MIGRATIONS, SCHEMA_VERSION, db_path, open_db
from plimsoll.events import append_event, events_path, read_events
from plimsoll.executor import API_KEY_ENV_VARS, select_executor
from plimsoll.lifecycle import run_loop

RUN_ID = "r_000000000001"
NOW = 1_753_747_200


def _insert_run(conn, run_id=RUN_ID, **overrides):
    row = {
        "id": run_id,
        "prompt": "p",
        "mode": "closed",
        "goal": "g",
        "disposition": "create",
        "backend": "faux",
        "model": "faux-1",
        "preset": "full",
        "started_at": NOW,
    }
    row.update(overrides)
    cols = ", ".join(row)
    marks = ", ".join("?" for _ in row)
    with conn:
        conn.execute(
            f"INSERT INTO run ({cols}) VALUES ({marks})", tuple(row.values())
        )


def _run_executor(conn, run_id=RUN_ID) -> str:
    (value,) = conn.execute(
        "SELECT executor FROM run WHERE id = ?", (run_id,)
    ).fetchone()
    return value


def _clear_api_keys(monkeypatch):
    for key in API_KEY_ENV_VARS:
        monkeypatch.delenv(key, raising=False)


# --- selection --------------------------------------------------------------


class TestSelectExecutor:
    def test_no_route_configured_selects_delegate(self):
        assert select_executor({}) == "delegate"

    @pytest.mark.parametrize("key", API_KEY_ENV_VARS)
    def test_any_configured_key_selects_loop(self, key):
        assert select_executor({key: "sk-something"}) == "loop"

    @pytest.mark.parametrize("key", API_KEY_ENV_VARS)
    def test_empty_value_is_not_configured(self, key):
        assert select_executor({key: ""}) == "delegate"

    def test_unrelated_variables_are_not_routes(self):
        env = {"PATH": "/usr/bin", "ANTHROPIC_MODEL": "m", "HOME": "/home/x"}
        assert select_executor(env) == "delegate"

    def test_reads_only_the_given_mapping(self, monkeypatch):
        # Pure over its argument: a key in the process environment must not
        # leak into a decision made over a different mapping.
        monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-process-env")
        assert select_executor({}) == "delegate"


# --- schema v7 --------------------------------------------------------------


class TestSchemaV7:
    def test_fresh_db_defaults_to_loop(self, tmp_path):
        conn = open_db(tmp_path)
        _insert_run(conn)
        assert _run_executor(conn) == "loop"

    def test_explicit_delegate_is_accepted(self, tmp_path):
        conn = open_db(tmp_path)
        _insert_run(conn, executor="delegate")
        assert _run_executor(conn) == "delegate"

    def test_check_rejects_unknown_executor(self, tmp_path):
        conn = open_db(tmp_path)
        with pytest.raises(sqlite3.IntegrityError):
            _insert_run(conn, executor="turbo")

    def test_v6_db_upgrades_in_place(self, tmp_path):
        # A pre-1b-5 database: migrations 1..6 applied, a run row already in
        # it. open_db must add the column, and the existing row — which by
        # definition ran the harness-owned loop — must read 'loop'.
        path = db_path(tmp_path)
        path.parent.mkdir(parents=True)
        conn = sqlite3.connect(path)
        for version in range(1, 7):
            conn.executescript(_MIGRATIONS[version])
        conn.execute("PRAGMA user_version = 6")
        conn.execute(
            "INSERT INTO run (id, prompt, mode, goal, disposition, backend,"
            " model, started_at) VALUES (?, 'p', 'closed', 'g', 'create',"
            " 'faux', 'faux-1', 0)",
            (RUN_ID,),
        )
        conn.commit()
        conn.close()

        conn = open_db(tmp_path)
        assert conn.execute("PRAGMA user_version").fetchone() == (SCHEMA_VERSION,)
        assert _run_executor(conn) == "loop"
        # the migrated column carries the CHECK, not just the default.
        with conn:
            conn.execute(
                "UPDATE run SET executor = 'delegate' WHERE id = ?", (RUN_ID,)
            )
        assert _run_executor(conn) == "delegate"
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "UPDATE run SET executor = 'turbo' WHERE id = ?", (RUN_ID,)
            )


# --- run.started ------------------------------------------------------------


class TestRunStartedCarriesExecutor:
    @pytest.mark.parametrize("executor", ["loop", "delegate"])
    def test_run_started_reports_the_recorded_executor(self, tmp_path, executor):
        conn = open_db(tmp_path)
        _insert_run(conn, executor=executor)
        path = events_path(tmp_path)
        # Zero items: the driver emits run.started and immediately verifies
        # the goal, touching neither backend nor executor object.
        status = run_loop(conn, path, RUN_ID, None, tmp_path, now=NOW)
        assert status == "goal_verified"
        (started,) = [e for e in read_events(path) if e["type"] == "run.started"]
        assert started["data"]["executor"] == executor


# --- the detached entry -----------------------------------------------------


def _seed_db(root, **run_overrides):
    root.mkdir(parents=True, exist_ok=True)
    conn = open_db(root)
    _insert_run(conn, **run_overrides)
    conn.close()


def _finished_run(root):
    """(executor recorded on the row, executor in run.started) after main."""
    conn = open_db(root)
    try:
        recorded = _run_executor(conn)
    finally:
        conn.close()
    (started,) = [
        e for e in read_events(events_path(root)) if e["type"] == "run.started"
    ]
    return recorded, started["data"]["executor"]


class TestDetachedEntry:
    def test_explicit_delegate_is_recorded(self, tmp_path):
        # --executor delegate builds no backend at all: no --script, no key.
        root = tmp_path / "repo"
        _seed_db(root)
        rc = detached.main([str(root), "--run-id", RUN_ID, "--executor", "delegate"])
        assert rc == 0
        assert _finished_run(root) == ("delegate", "delegate")

    def test_default_without_route_is_delegate(self, tmp_path, monkeypatch):
        _clear_api_keys(monkeypatch)
        root = tmp_path / "repo"
        _seed_db(root)
        rc = detached.main([str(root), "--run-id", RUN_ID])
        assert rc == 0
        assert _finished_run(root) == ("delegate", "delegate")

    def test_default_with_route_is_loop(self, tmp_path, monkeypatch):
        # A live backend with a key in the environment: the loop can pay for
        # itself. LiveBackend builds its client lazily, and a zero-item run
        # never completes a turn, so no transport is touched.
        _clear_api_keys(monkeypatch)
        monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-configured")
        root = tmp_path / "repo"
        _seed_db(root)
        rc = detached.main([str(root), "--run-id", RUN_ID, "--backend", "live"])
        assert rc == 0
        assert _finished_run(root) == ("loop", "loop")

    def test_faux_script_is_a_route_without_any_key(self, tmp_path, monkeypatch):
        # The regression the detached end-to-end test caught: a scripted faux
        # backend needs no key, so a keyless environment must not shove an
        # explicitly scripted run onto the delegate.
        _clear_api_keys(monkeypatch)
        root = tmp_path / "repo"
        _seed_db(root)
        script = tmp_path / "script.json"
        script.write_text("[]", encoding="utf-8")
        rc = detached.main(
            [str(root), "--run-id", RUN_ID, "--script", str(script)]
        )
        assert rc == 0
        assert _finished_run(root) == ("loop", "loop")

    def test_explicit_loop_run_still_completes(self, tmp_path, monkeypatch):
        # The full 1a path under an explicit flag: a faux-scripted item is
        # built, verified and committed, and the run records 'loop'.
        _clear_api_keys(monkeypatch)
        root = tmp_path / "repo"
        root.mkdir()
        subprocess.run(["git", "-C", str(root), "init", "-q"], check=True)
        for key, value in (
            ("user.name", "executor-select-test"),
            ("user.email", "executor-select-test@example.invalid"),
        ):
            subprocess.run(
                ["git", "-C", str(root), "config", key, value], check=True
            )
        conn = open_db(root)
        _insert_run(conn)
        with conn:
            conn.execute(
                "INSERT INTO item (id, run_id, ordinal, statement, kind, owner,"
                " state, consecutive_failures, frozen, created_at) VALUES"
                " ('i_aaaaaaaaaaaa', ?, 0, 'write out1.txt', 'build', 'agent',"
                " 'ready', 0, 0, ?)",
                (RUN_ID, NOW),
            )
            conn.execute(
                "INSERT INTO verify_cmd (id, item_id, command, timeout_s)"
                " VALUES ('v_0', 'i_aaaaaaaaaaaa', 'test -f out1.txt', 60)"
            )
            conn.execute("UPDATE item SET frozen = 1")
        conn.close()
        script = tmp_path / "script.json"
        script.write_text(
            json.dumps(
                [
                    {"text": "plan: write out1.txt"},
                    {
                        "tool_calls": [
                            ["write_file", {"path": "out1.txt", "content": "built\n"}]
                        ]
                    },
                    {"text": "wrote out1.txt"},
                    {"text": "summary: out1.txt added"},
                    {"tool_calls": [["emit_audit", {"findings": []}]]},
                ]
            ),
            encoding="utf-8",
        )
        rc = detached.main(
            [
                str(root),
                "--run-id",
                RUN_ID,
                "--script",
                str(script),
                "--executor",
                "loop",
            ]
        )
        assert rc == 0
        assert (root / "out1.txt").exists()
        assert _finished_run(root) == ("loop", "loop")

    def test_resume_cannot_contradict_the_stream(self, tmp_path):
        # Once run.started is out, the row is pinned: a later start under a
        # different flag leaves the recorded executor alone.
        root = tmp_path / "repo"
        _seed_db(root)
        conn = open_db(root)
        try:
            append_event(
                conn, events_path(root), RUN_ID, "run.started",
                data={"executor": "loop"},
            )
            detached._record_executor(conn, RUN_ID, "delegate")
            assert _run_executor(conn) == "loop"
        finally:
            conn.close()

    def test_record_before_first_start_updates_the_row(self, tmp_path):
        root = tmp_path / "repo"
        _seed_db(root)
        conn = open_db(root)
        try:
            detached._record_executor(conn, RUN_ID, "delegate")
            assert _run_executor(conn) == "delegate"
        finally:
            conn.close()


class TestChildArgv:
    def test_flag_is_forwarded_when_given(self, tmp_path):
        argv = detached.child_argv(tmp_path, RUN_ID, executor="delegate")
        # `-P` since 2026-08-02: the child must not import the clone it is
        # editing (tests/test_detached_safepath.py).
        assert argv[:4] == [
            sys.executable,
            detached.SAFE_PATH,
            "-m",
            "plimsoll.detached",
        ]
        index = argv.index("--executor")
        assert argv[index + 1] == "delegate"

    def test_no_flag_leaves_the_child_to_select(self, tmp_path):
        assert "--executor" not in detached.child_argv(tmp_path, RUN_ID)
