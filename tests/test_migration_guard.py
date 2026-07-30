"""A pending migration is refused while another process runs the loop.

Every process that opens the state database migrates it, and more of them do
so than is obvious: the working agent shells out to `harness finding` several
times per item, and each call opens the database. So editing db.py during a
live run migrates that run's schema underneath it, with code the running loop
has not imported. That happened, with v10, and only got away with it because
an ADD COLUMN is survivable.

v5 and v8 are not. They create, copy, drop and rename the event table, which
under a live writer can lose the events written between the copy and the
rename. This is the guard for that, and the tests below are as much about
what it must NOT refuse as what it must.
"""

from __future__ import annotations

import os
import subprocess

import pytest

from build_harness import db
from build_harness.db import SCHEMA_VERSION, MigrationWhileRunning, open_db


def _at_version(root, version: int) -> None:
    """A genuine older database: migrations 1..version and no further.

    Not a current one with its `user_version` rewound. That would re-run the
    remaining DDL against a schema that already has it, so the test would
    fail on a duplicate column rather than on anything it means to check.
    """
    import sqlite3

    path = db.db_path(root)
    db.ensure_state_dir(path.parent)
    conn = sqlite3.connect(path)
    try:
        for step in range(1, version + 1):
            conn.executescript(db._MIGRATIONS[step])
        conn.execute(f"PRAGMA user_version = {version}")
        conn.commit()
    finally:
        conn.close()


def _record_pid(root, pid: int) -> None:
    harness = root / ".harness"
    harness.mkdir(parents=True, exist_ok=True)
    (harness / "run.pid").write_text(f"{pid}\n", encoding="utf-8")


@pytest.fixture
def live_pid():
    proc = subprocess.Popen(["sleep", "60"])
    yield proc.pid
    proc.kill()
    proc.wait()


def test_a_pending_migration_is_refused_while_a_loop_runs(tmp_path, live_pid):
    _at_version(tmp_path, SCHEMA_VERSION - 1)
    _record_pid(tmp_path, live_pid)
    with pytest.raises(MigrationWhileRunning) as caught:
        open_db(tmp_path)
    message = str(caught.value)
    # Actionable without reading the source: which version, which process,
    # and the command that resolves it.
    assert str(live_pid) in message
    assert f"v{SCHEMA_VERSION}" in message
    assert "harness stop" in message


def test_the_database_is_left_unmigrated_after_a_refusal(tmp_path, live_pid):
    """Refusing must not half-apply. The next opener sees the old version."""
    _at_version(tmp_path, SCHEMA_VERSION - 1)
    _record_pid(tmp_path, live_pid)
    with pytest.raises(MigrationWhileRunning):
        open_db(tmp_path)
    import sqlite3

    conn = sqlite3.connect(db.db_path(tmp_path))
    try:
        (version,) = conn.execute("PRAGMA user_version").fetchone()
    finally:
        conn.close()
    assert version == SCHEMA_VERSION - 1


def test_the_running_loop_may_migrate_its_own_database(tmp_path):
    """The load-bearing exemption: the child IS the recorded pid.

    `detached.start` writes the child's pid, and the child then opens the
    database at startup. If the guard did not exempt itself, every detached
    run would refuse to start the moment the schema moved.
    """
    _at_version(tmp_path, SCHEMA_VERSION - 1)
    _record_pid(tmp_path, os.getpid())
    conn = open_db(tmp_path)
    try:
        (version,) = conn.execute("PRAGMA user_version").fetchone()
    finally:
        conn.close()
    assert version == SCHEMA_VERSION


def test_a_dead_pid_does_not_block_a_migration(tmp_path):
    """A crashed run must not leave its database permanently unmigratable."""
    proc = subprocess.Popen(["true"])
    proc.wait()
    _at_version(tmp_path, SCHEMA_VERSION - 1)
    _record_pid(tmp_path, proc.pid)
    conn = open_db(tmp_path)
    try:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
    finally:
        conn.close()


def test_no_pid_file_does_not_block_a_migration(tmp_path):
    """In-process runs and fresh databases record no pid at all."""
    _at_version(tmp_path, SCHEMA_VERSION - 1)
    conn = open_db(tmp_path)
    try:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
    finally:
        conn.close()


def test_an_up_to_date_database_opens_fine_beside_a_live_loop(tmp_path, live_pid):
    """The negative control, and the common case by a wide margin.

    Nothing is pending almost always, so a live run must keep serving
    `harness progress` and the agent's own `harness finding` calls. A guard
    that fired whenever a loop was running would break every open run.
    """
    open_db(tmp_path).close()  # brings it to SCHEMA_VERSION
    _record_pid(tmp_path, live_pid)
    conn = open_db(tmp_path)
    try:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
    finally:
        conn.close()
