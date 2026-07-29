"""Tests for the SCHEMA.md §1 data model (core-plan item 3)."""

import sqlite3

import pytest

from build_harness.db import SCHEMA_VERSION, TABLES, db_path, open_db


def _insert_run(conn, run_id="r_000000000001", **overrides):
    row = {
        "id": run_id,
        "prompt": "build a thing",
        "mode": "closed",
        "goal": "a thing exists",
        "disposition": "create",
        "backend": "faux",
        "model": "faux-1",
        "started_at": 1000,
    }
    row.update(overrides)
    cols = ", ".join(row)
    marks = ", ".join("?" for _ in row)
    conn.execute(f"INSERT INTO run ({cols}) VALUES ({marks})", tuple(row.values()))


def _item_row(item_id="i_000000000001", run_id="r_000000000001", **overrides):
    row = {
        "id": item_id,
        "run_id": run_id,
        "ordinal": 1,
        "statement": "do the thing",
        "kind": "build",
        "owner": "agent",
        "state": "pending",
        "created_at": 1000,
    }
    row.update(overrides)
    return row


def _insert_item(conn, **overrides):
    row = _item_row(**overrides)
    cols = ", ".join(row)
    marks = ", ".join("?" for _ in row)
    conn.execute(f"INSERT INTO item ({cols}) VALUES ({marks})", tuple(row.values()))


@pytest.fixture
def conn(tmp_path):
    conn = open_db(tmp_path)
    yield conn
    conn.close()


def test_all_eight_tables_exist(conn):
    names = {
        name
        for (name,) in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
        )
    }
    assert set(TABLES) <= names
    assert len(TABLES) == 8


def test_creates_harness_dir_and_db_file(tmp_path):
    conn = open_db(tmp_path)
    conn.close()
    assert db_path(tmp_path).is_file()
    assert db_path(tmp_path) == tmp_path / ".harness" / "state.db"


def test_end_reason_rejects_third_value(conn):
    with pytest.raises(sqlite3.IntegrityError):
        _insert_run(conn, end_reason="budget_exhausted")


@pytest.mark.parametrize("reason", ["goal_verified", "operator_stopped", None])
def test_end_reason_accepts_legal_values(conn, reason):
    _insert_run(conn, end_reason=reason)


def test_running_without_claim_rejected(conn):
    _insert_run(conn)
    with pytest.raises(sqlite3.IntegrityError):
        _insert_item(conn, state="running")
    with pytest.raises(sqlite3.IntegrityError):
        _insert_item(conn, state="running", claim_id="c_1")
    with pytest.raises(sqlite3.IntegrityError):
        _insert_item(conn, state="running", heartbeat_at=1000)


def test_running_with_claim_and_heartbeat_inserts(conn):
    _insert_run(conn)
    _insert_item(conn, state="running", claim_id="c_1", heartbeat_at=1000)


def test_item_state_rejects_unknown_value(conn):
    _insert_run(conn)
    with pytest.raises(sqlite3.IntegrityError):
        _insert_item(conn, state="paused")


def test_foreign_keys_enforced(conn):
    with pytest.raises(sqlite3.IntegrityError):
        _insert_item(conn, run_id="r_nonexistent")


def test_run_ordinal_unique(conn):
    _insert_run(conn)
    _insert_item(conn, item_id="i_000000000001", ordinal=1)
    with pytest.raises(sqlite3.IntegrityError):
        _insert_item(conn, item_id="i_000000000002", ordinal=1)


def test_reopen_is_idempotent(tmp_path):
    conn = open_db(tmp_path)
    _insert_run(conn)
    conn.commit()
    conn.close()

    conn = open_db(tmp_path)
    (version,) = conn.execute("PRAGMA user_version").fetchone()
    assert version == SCHEMA_VERSION
    (count,) = conn.execute("SELECT COUNT(*) FROM run").fetchone()
    assert count == 1
    conn.close()


def test_newer_schema_version_refused(tmp_path):
    conn = open_db(tmp_path)
    conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION + 1}")
    conn.close()
    with pytest.raises(RuntimeError, match="newer"):
        open_db(tmp_path)
