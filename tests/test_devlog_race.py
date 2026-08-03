"""The DEVLOG render race: three parallel items, one file, one table.

Until schema v18 ``DEVLOG.md`` was a store. Every item read the file, appended
its entry and wrote it back, and three items doing that at once lost two of the
three entries outright: each read no file, each wrote the file whole, and the
last one won. The two losers then failed ``audit.devlog_mentions`` and took a
``doc audit: item id missing from DEVLOG.md`` failure for work they did and
recorded correctly. An ``fcntl.flock`` on the file fixed that on 2026-08-02.

v18 makes the ``devlog`` table the record and the file a rendering of it, which
retires the *lost entry* failure entirely: the insert is a database write, the
file is regenerated whole afterwards, and losing that race costs a rendering
rather than an entry. **The lock stays, and this file is why.** Idempotence is
not atomicity, and two renders of *different* row sets are not two renders of
the same thing:

- A shorter write over a longer one leaves the tail of the longer file behind,
  because each writer holds its own offset from zero. The result is a file
  neither of them rendered.
- A worker that reads the table, is descheduled, and writes after a worker that
  read later publishes the *older* content last. The file then permanently
  lacks the entry of whichever item finished last, which is the pre-v18
  symptom one layer up.

So ``audit.write_devlog`` reads the table inside the locked section, and this
file holds it to that. Two negative controls run the unlocked whole-file
regeneration (``findings.write_findings``'s exact shape, the "remove the lock
entirely" design, not a caricature of it) and catch each failure mode.

**The controls are staged, not raced, and that is a change from the pre-v18
version of this file.** Barriered threads provoked the old creation race 195
times in 200; they provoke neither of these, because SQLite serialises the
inserts and the thread that inserts last is very likely to read last and write
last. Thirty barriered trials of the unlocked writer lost nothing. That is a
fact about how narrow the window is, and not one about whether it is there:
nothing in the ordering is guaranteed, and a control that waits for a
coincidence proves nothing on the runs where the coincidence does not arrive.
So the interleavings are written out by hand, with the unlocked design running
unmodified and only the order chosen. The barriered three-way race stays as a
smoke alarm over the real writer.

The cross-process test needs no luck at all, and it is now the stronger of the
two: a child process takes the lock and inserts its row *while holding it*, so
a parent that read the table before waiting for the lock cannot see that row
and a parent that reads under the lock must. That is exactly the ordering the
convergence argument rests on, proved rather than asserted.

Every thread and every child process here has a hard timeout and a guaranteed
join or kill. A suite that hangs is worse than the bug.
"""

from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

import plimsoll
from plimsoll import audit
from plimsoll.db import open_db, reconnect
from plimsoll.interpret import RefusingHumanOverwrite, render_stamp
from plimsoll.survey import parse_stamp

RUN_ID = "r_1234567890ab"
NOW = 1_753_747_200  # 2025-07-29T00:00:00Z
STAMP_TIME = "2025-07-29T00:00:00Z"
IDS = ("i_aaaaaaaaaaaa", "i_bbbbbbbbbbbb", "i_cccccccccccc")

# 10 rounds of a barriered three-way race. The statistical claim the pre-v18
# version of this file rested on now lives in two deterministic controls, so
# repetition here is a smoke alarm rather than the argument.
TRIALS = 10

# Nothing here should take these; they exist so a broken lock fails the suite
# instead of wedging it.
BARRIER_TIMEOUT = 10.0
JOIN_TIMEOUT = 15.0


def _state(root: Path):
    """A migrated state db beside the run root, carrying the run and the items.

    Beside rather than inside, so the assertions about what the run root
    contains are about the documents and not about ``.plimsoll/``.
    """
    conn = open_db(root.parent / f"{root.name}-state")
    with conn:
        conn.execute(
            "INSERT INTO run (id, prompt, mode, goal, disposition, backend,"
            " model, preset, started_at) VALUES (?, 'p', 'closed', 'g',"
            " 'create', 'faux', 'faux-1', 'full', ?)",
            (RUN_ID, NOW),
        )
        for ordinal, item_id in enumerate((*IDS, "i_seedseedseed")):
            conn.execute(
                "INSERT INTO item (id, run_id, ordinal, statement, kind, owner,"
                " state, created_at) VALUES (?, ?, ?, ?, 'build', 'agent',"
                " 'ready', ?)",
                (item_id, RUN_ID, ordinal, f"do {item_id}", NOW),
            )
    return conn


def _record(conn, root: Path, item_id: str) -> None:
    audit.record_devlog(
        conn, root, item_id, f"do {item_id}", f"did {item_id}",
        run_id=RUN_ID, now=NOW,
    )


def _unlocked_record(conn, root: Path, item_id: str) -> None:
    """Insert, then regenerate the file with no lock and the read outside it.

    This is ``findings.write_findings`` applied to the ``devlog`` table: the
    design this file argues against, run unmodified so the control tests the
    real alternative rather than a straw one.
    """
    with conn:
        conn.execute(
            "INSERT INTO devlog (id, run_id, item_id, statement, summary,"
            " recorded_at) VALUES (?, ?, ?, ?, ?, ?)"
            " ON CONFLICT (run_id, item_id) DO UPDATE SET summary = excluded.summary",
            (
                audit.devlog_id(RUN_ID, item_id),
                RUN_ID,
                item_id,
                f"do {item_id}",
                f"did {item_id}",
                NOW,
            ),
        )
    # Read the rows, then write the file, with nothing holding the two
    # together: the gap between these two lines is the whole defect.
    text = (
        render_stamp(RUN_ID, STAMP_TIME, regenerable=True)
        + "\n"
        + audit.render_devlog_body(conn)
    )
    (root / audit.DEVLOG).write_text(text, encoding="utf-8")


def _run_barriered(conn, root: Path, writer) -> list[BaseException]:
    """Fire ``writer(conn, root, item_id)`` from one thread per id, all released
    at the same instant. Returns whatever the threads raised; always joins.

    Each thread gets its own connection (``db.reconnect``), because transaction
    state is per connection and a parallel batch already works that way. Those
    connections are opened **here**, before any thread starts, and that is not
    tidying. `db.reconnect` finds the database file by reading
    ``PRAGMA database_list`` off the connection it is handed, and N threads
    running that against one ``sqlite3.Connection`` at once read back each
    other's statement. It surfaces as ``'NoneType' object is not subscriptable``
    inside `reconnect`, or as ``cannot reconnect to an in-memory database``
    raised against a database plainly on disk, thrown from a thread that has
    not reached the subject of this file yet.

    `lifecycle._drive_batch` hoisted its own reconnects out of its workers for
    exactly this reason and says so in a comment; this helper kept doing the
    old thing and took a full-suite failure for it on 2026-08-03. Four threads
    reconnecting simultaneously off one connection fail on the first attempt,
    every time. Here they only overlapped when thread start-up happened to line
    them up, which is what made it a once-in-hundreds flake instead of a broken
    test. `tests/test_parallel_build.py` holds the control on the harness side.
    """
    barrier = threading.Barrier(len(IDS), timeout=BARRIER_TIMEOUT)
    errors: list[BaseException] = []
    lock = threading.Lock()
    # Serialised by construction: nothing else is running when this line does.
    own_connections = {item_id: reconnect(conn) for item_id in IDS}

    def work(item_id: str) -> None:
        try:
            barrier.wait()
            writer(own_connections[item_id], root, item_id)
        except BaseException as exc:  # noqa: BLE001 - reported, not swallowed
            with lock:
                errors.append(exc)

    threads = [threading.Thread(target=work, args=(i,), daemon=True) for i in IDS]
    for thread in threads:
        thread.start()
    try:
        for thread in threads:
            thread.join(timeout=JOIN_TIMEOUT)
            assert not thread.is_alive(), "a DEVLOG writer thread never returned"
    finally:
        barrier.abort()  # nothing can stay parked on it after we stop waiting
        for own in own_connections.values():
            own.close()
    return errors


def _missing(root: Path) -> list[str]:
    text = (root / audit.DEVLOG).read_text(encoding="utf-8")
    return [i for i in IDS if i not in text]


def _disagrees(conn, root: Path) -> bool:
    """Does the file differ from the whole table rendered? The property the
    lock exists for: convergence, not merely presence."""
    expected = (
        render_stamp(RUN_ID, STAMP_TIME, regenerable=True)
        + "\n"
        + audit.render_devlog_body(conn)
    )
    return (root / audit.DEVLOG).read_text(encoding="utf-8") != expected


class TestDevlogRenderRace:
    def test_racing_recorders_all_keep_their_entry(self, tmp_path):
        """Three items recording at once: every entry in the table, and the
        file the operator reads is the whole table rendered."""
        for trial in range(TRIALS):
            root = tmp_path / f"t{trial}"
            root.mkdir()
            conn = _state(root)
            try:
                assert _run_barriered(conn, root, _record) == []
                assert _missing(root) == [], f"trial {trial}: entries lost in the race"
                assert not _disagrees(conn, root), (
                    f"trial {trial}: the file is not the table rendered"
                )
                text = (root / audit.DEVLOG).read_text(encoding="utf-8")
                # The D7 discipline survives the race: one stamp, on line 1,
                # that the classifier accepts.
                assert text.count("generated_by:") == 1
                assert parse_stamp(text) is not None
                for item_id in IDS:
                    assert audit.devlog_mentions(conn, item_id) is True
            finally:
                conn.close()

    def test_control_a_stale_unlocked_render_publishes_a_missing_entry(self, tmp_path):
        """Negative control (-k "devlog and race and control"): the first of
        the two failure modes, staged rather than raced.

        Barriered threads do not provoke this one: SQLite serialises the
        inserts, so the thread that inserts last usually reads last and
        publishes last, and 30 barriered trials of ``_unlocked_record`` lost
        nothing. That is a fact about how narrow the window is, not about
        whether it is there, and a control that waits for a coincidence proves
        nothing when it fails to see one. So the interleaving is written out
        explicitly: A reads the table, B records and publishes in full, A then
        publishes what it read. Every line here is the unlocked design running
        unmodified; only the order is chosen.

        What this establishes is that ``_missing`` and ``_disagrees`` above are
        assertions that can fail. A test that cannot catch a stale render says
        nothing when it passes.
        """
        root = tmp_path / "root"
        root.mkdir()
        conn = _state(root)
        try:
            # A: insert, then read the table it will render from.
            with conn:
                conn.execute(
                    "INSERT INTO devlog (id, run_id, item_id, statement, summary,"
                    " recorded_at) VALUES (?, ?, ?, 'do a', 'did a', ?)",
                    (audit.devlog_id(RUN_ID, IDS[0]), RUN_ID, IDS[0], NOW),
                )
            stale = (
                render_stamp(RUN_ID, STAMP_TIME, regenerable=True)
                + "\n"
                + audit.render_devlog_body(conn)
            )
            # B: a whole unlocked record-and-render, start to finish.
            _unlocked_record(conn, root, IDS[1])
            assert IDS[1] in (root / audit.DEVLOG).read_text(encoding="utf-8")
            # A: publish what it read before B existed.
            (root / audit.DEVLOG).write_text(stale, encoding="utf-8")

            # B's entry is recorded and B's item is committable, which is
            # v18's point. What it has lost is the operator's copy.
            assert audit.devlog_mentions(conn, IDS[1]) is True
            assert IDS[1] in _missing(root)
            assert _disagrees(conn, root)
        finally:
            conn.close()

    def test_control_two_unlocked_writers_leave_a_file_neither_rendered(self, tmp_path):
        """Negative control, second failure mode: idempotence is not atomicity.

        Each writer truncates and writes from its own offset zero, so a shorter
        render landing after a longer one leaves the longer one's tail behind.
        The result is not a stale rendering of the table, it is not a rendering
        of anything: the file ends mid-entry with a fragment of a block that
        was never published. Staged for the same reason as the control above,
        and it is why the real writer holds the lock across truncate and write
        rather than only across the query.
        """
        root = tmp_path / "root"
        root.mkdir()
        conn = _state(root)
        try:
            _record(conn, root, IDS[0])
            _record(conn, root, IDS[1])
            longer = (root / audit.DEVLOG).read_text(encoding="utf-8")
            # A render of one *different* entry: shorter, and not a prefix of
            # the other, which is what makes the overlap visible.
            shorter = (
                render_stamp(RUN_ID, STAMP_TIME, regenerable=True)
                + "\n"
                + f"## 2025-07-29 — {IDS[2]} — do {IDS[2]}\n\ndid {IDS[2]}\n\n"
            )
            assert len(shorter) < len(longer)

            path = root / audit.DEVLOG
            fd_a = os.open(path, os.O_RDWR)
            fd_b = os.open(path, os.O_RDWR)
            try:
                os.ftruncate(fd_a, 0)
                os.ftruncate(fd_b, 0)
                audit._write_all(fd_a, longer)
                os.lseek(fd_b, 0, os.SEEK_SET)
                audit._write_all(fd_b, shorter)
            finally:
                os.close(fd_a)
                os.close(fd_b)

            text = path.read_text(encoding="utf-8")
            assert text not in (longer, shorter), "no overlap happened"
            assert len(text) == len(longer)
            assert text.startswith(shorter)  # B's render...
            assert text.endswith(longer[len(shorter) :])  # ...and A's tail
            assert _disagrees(conn, root)
        finally:
            conn.close()


class TestDevlogRaceLeavesTheRestAlone:
    """What must not break. The ordinary second entry, the refusal, the single
    item run that is the overwhelming majority of this function's traffic."""

    def test_a_second_entry_joins_the_first_in_order(self, tmp_path):
        root = tmp_path / "root"
        root.mkdir()
        conn = _state(root)
        try:
            _record(conn, root, "i_seedseedseed")
            before = (root / audit.DEVLOG).read_text(encoding="utf-8")
            _record(conn, root, IDS[0])
            text = (root / audit.DEVLOG).read_text(encoding="utf-8")
            # Regenerated, not appended to, and the regeneration reproduces
            # the earlier bytes exactly, which is what makes the change
            # invisible to an operator and to `git diff`.
            assert text.startswith(before)
            assert text.count("generated_by:") == 1
            assert parse_stamp(text)["run_id"] == RUN_ID
        finally:
            conn.close()

    def test_racing_recorders_against_an_existing_file_keep_every_entry(self, tmp_path):
        """The path the pre-v18 evidence said was already safe, held to the
        same standard so it stays that way."""
        root = tmp_path / "root"
        root.mkdir()
        conn = _state(root)
        try:
            _record(conn, root, "i_seedseedseed")
            assert _run_barriered(conn, root, _record) == []
            text = (root / audit.DEVLOG).read_text(encoding="utf-8")
            assert _missing(root) == []
            assert "i_seedseedseed" in text
            assert text.count("generated_by:") == 1
            assert not _disagrees(conn, root)
        finally:
            conn.close()

    def test_a_human_written_log_is_still_refused_and_untouched(self, tmp_path):
        root = tmp_path / "root"
        root.mkdir()
        conn = _state(root)
        try:
            path = root / audit.DEVLOG
            original = "# My log\n\nI wrote this by hand.\n"
            path.write_text(original, encoding="utf-8")
            with pytest.raises(RefusingHumanOverwrite):
                _record(conn, root, IDS[0])
            assert path.read_text(encoding="utf-8") == original
            # The entry is recorded even so: what is refused is the rendering,
            # not the record. Pre-v18 the entry existed nowhere at all.
            assert audit.devlog_mentions(conn, IDS[0]) is True
        finally:
            conn.close()

    def test_every_racing_writer_refuses_a_human_written_log(self, tmp_path):
        """The refusal is not a first-caller privilege: whoever holds the lock,
        all three must refuse, and the operator's bytes must survive intact."""
        root = tmp_path / "root"
        root.mkdir()
        conn = _state(root)
        try:
            path = root / audit.DEVLOG
            original = "# My log\n\nI wrote this by hand.\n"
            path.write_text(original, encoding="utf-8")
            errors = _run_barriered(conn, root, _record)
            assert len(errors) == len(IDS)
            assert all(isinstance(e, RefusingHumanOverwrite) for e in errors)
            assert path.read_text(encoding="utf-8") == original
        finally:
            conn.close()

    def test_a_read_only_human_log_raises_the_refusal_not_a_permission_error(
        self, tmp_path
    ):
        """Opening for write on the way to refusing would turn D7's typed
        refusal into an OSError the loop does not catch."""
        root = tmp_path / "root"
        root.mkdir()
        conn = _state(root)
        path = root / audit.DEVLOG
        path.write_text("# My log\n\nBy hand.\n", encoding="utf-8")
        path.chmod(0o444)
        try:
            with pytest.raises(RefusingHumanOverwrite):
                _record(conn, root, IDS[0])
        finally:
            path.chmod(0o644)
            conn.close()

    def test_a_whitespace_only_file_still_gets_the_stamp_on_line_one(self, tmp_path):
        """A file of stray whitespace must not displace the stamp from line 1,
        where the parser requires it."""
        root = tmp_path / "root"
        root.mkdir()
        conn = _state(root)
        try:
            (root / audit.DEVLOG).write_text("\n  \n\n", encoding="utf-8")
            _record(conn, root, IDS[0])
            text = (root / audit.DEVLOG).read_text(encoding="utf-8")
            assert text.startswith("---\nharness:\n")
            assert parse_stamp(text) is not None
            assert IDS[0] in text
        finally:
            conn.close()

    def test_a_single_item_run_writes_one_file_and_nothing_else(self, tmp_path):
        """The overwhelming majority of runs are serial and must not pay for
        the parallel case: one call, one file, no lock file or sidecar left in
        the operator's repo root for `git add -A` to sweep up."""
        root = tmp_path / "root"
        root.mkdir()
        conn = _state(root)
        try:
            _record(conn, root, IDS[0])
            assert [p.name for p in root.iterdir()] == [audit.DEVLOG]
            text = (root / audit.DEVLOG).read_text(encoding="utf-8")
            assert text.endswith(
                f"## 2025-07-29 — {IDS[0]} — do {IDS[0]}\n\ndid {IDS[0]}\n\n"
            )
            assert parse_stamp(text) is not None
            assert audit.devlog_mentions(conn, IDS[0]) is True
        finally:
            conn.close()

    def test_the_lock_is_released_after_every_call(self, tmp_path):
        """A lock held past the return would deadlock the next item rather
        than lose its entry, which is not an improvement. Proved from another
        process, since a leaked flock is invisible from inside this one."""
        root = tmp_path / "root"
        root.mkdir()
        conn = _state(root)
        try:
            _record(conn, root, IDS[0])
            _record(conn, root, IDS[1])
        finally:
            conn.close()
        proc = subprocess.run(
            [
                sys.executable,
                "-c",
                "import fcntl, os, sys\n"
                "fd = os.open(sys.argv[1], os.O_RDWR)\n"
                "fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)\n",
                str(root / audit.DEVLOG),
            ],
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert proc.returncode == 0, f"lock still held after the call: {proc.stderr}"


# --- the process boundary ----------------------------------------------------

HOLD_SECONDS = 1.0

# A child that takes the lock the way a second harness process would, holds it
# long enough to be unmistakable, and records its own entry *while holding it*.
# Nothing in it imports the function under test: the point is whether an
# outside holder of the lock is respected, and whether the render that waits
# for it then reads the table it was waiting for rather than a stale copy.
_HOLDER = """
import fcntl, os, sqlite3, sys, time
devlog, db, marker, hold = sys.argv[1], sys.argv[2], sys.argv[3], float(sys.argv[4])
fd = os.open(devlog, os.O_RDWR | os.O_CREAT, 0o644)
fcntl.flock(fd, fcntl.LOCK_EX)
open(marker, "w").close()
time.sleep(hold)
conn = sqlite3.connect(db)
conn.execute("PRAGMA busy_timeout = 10000")
with conn:
    conn.execute(
        "INSERT INTO devlog (id, run_id, item_id, statement, summary, recorded_at)"
        " VALUES ('d_holderholde', 'r_1234567890ab', 'i_seedseedseed',"
        " 'do i_seedseedseed', 'held', 1753747200)"
    )
conn.close()
os.close(fd)
"""


class TestDevlogRaceAcrossProcesses:
    def test_a_lock_held_by_another_process_is_waited_for(self, tmp_path):
        """Does the exclusion survive the process boundary, and is the read
        inside it? Parallel items are threads today, but ``detached.start``
        spawns the loop and the watcher and the delegate path spawns a session
        per item, and a ``threading`` lock in one interpreter is invisible to
        another.

        A child holds the lock and inserts its row a second later, still
        holding it. This process's render must wait for the lock, and must then
        find the child's row: a render that read the table before queueing for
        the lock would write a file missing an entry that was already recorded,
        which is the stale-publish failure this test exists to exclude.
        """
        root = tmp_path / "root"
        root.mkdir()
        conn = _state(root)
        devlog = root / audit.DEVLOG
        marker = root.parent / "held"
        db_file = root.parent / f"{root.name}-state" / ".plimsoll" / "state.db"
        env = dict(os.environ)
        env["PYTHONPATH"] = str(Path(plimsoll.__file__).resolve().parent.parent)
        proc = subprocess.Popen(
            [
                sys.executable, "-c", _HOLDER,
                str(devlog), str(db_file), str(marker), str(HOLD_SECONDS),
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env=env,
        )
        try:
            deadline = time.monotonic() + 30
            while not marker.exists():
                assert proc.poll() is None, f"holder died: {proc.communicate()[1]}"
                assert time.monotonic() < deadline, "holder never took the lock"
                time.sleep(0.01)

            started = time.monotonic()
            _record(conn, root, IDS[0])
            waited = time.monotonic() - started

            stdout, stderr = proc.communicate(timeout=30)
            assert proc.returncode == 0, stderr
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.communicate(timeout=30)

        assert waited >= HOLD_SECONDS / 2, (
            f"the call returned in {waited:.3f}s while another process held the "
            "lock: the exclusion does not cross the process boundary"
        )
        text = devlog.read_text(encoding="utf-8")
        assert "i_seedseedseed" in text, (
            "the row the holder inserted under the lock is not in the file: the"
            " render read the table before waiting for the lock"
        )
        assert IDS[0] in text, "our entry was lost"
        assert text.count("generated_by:") == 1
        assert parse_stamp(text) is not None
        conn.close()
