"""The DEVLOG creation race: three parallel items, one file, two lost entries.

``audit.append_devlog`` read the file, found it absent, and wrote it whole. A
parallel batch (``lifecycle.run_batch``, threads) puts every item of the batch
in the gap between that check and that write, and the last writer wins. The
two losers then fail ``audit.devlog_mentions`` and take a ``doc audit: item id
missing from DEVLOG.md`` failure for work they did and recorded correctly.

**These tests are overwhelming rather than deterministic, by choice.** The
window is about 0.2 ms wide and nothing in the function can be monkeypatched to
force the interleaving without testing the patch instead of the code. So the
threaded tests barrier three writers at the call and repeat: against the
pre-fix writer, 195 of 200 trials lost an entry, so ``TRIALS`` rounds of an
all-three-present assertion fail pre-fix with probability 1 - 0.025**TRIALS.
``test_control_lossy_writer_loses_devlog_entries_in_the_same_race`` is the
negative control for exactly that claim: it runs the pre-fix writer through
this file's own harness and asserts the loss *is* observed, so an
all-three-present assertion that passes is passing on the fix rather than on a
harness too gentle to provoke anything.

The cross-process test is deterministic and needs no luck: a child process
holds the lock, and the parent's call must wait for it. A ``threading`` lock
would not have waited, and the harness crosses the process boundary routinely.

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
from plimsoll.interpret import RefusingHumanOverwrite, render_stamp
from plimsoll.survey import parse_stamp

RUN_ID = "r_1234567890ab"
NOW = 1_753_747_200  # 2025-07-29T00:00:00Z
IDS = ("i_aaaaaaaaaaaa", "i_bbbbbbbbbbbb", "i_cccccccccccc")

# 30 rounds of a race the pre-fix writer lost 97.5% of the time: the chance of
# this suite passing against pre-fix code is 0.025**30, and the whole file runs
# in well under a second of thread work.
TRIALS = 30

# Nothing here should take these; they exist so a broken lock fails the suite
# instead of wedging it.
BARRIER_TIMEOUT = 10.0
JOIN_TIMEOUT = 15.0


def _run_barriered(root: Path, writer) -> list[BaseException]:
    """Fire ``writer(root, item_id)`` from one thread per id, all released at
    the same instant. Returns whatever the threads raised; always joins."""
    barrier = threading.Barrier(len(IDS), timeout=BARRIER_TIMEOUT)
    errors: list[BaseException] = []
    lock = threading.Lock()

    def work(item_id: str) -> None:
        try:
            barrier.wait()
            writer(root, item_id)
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
    return errors


def _append(root: Path, item_id: str) -> None:
    audit.append_devlog(
        root, item_id, f"do {item_id}", f"did {item_id}", run_id=RUN_ID, now=NOW
    )


def _pre_fix_append(root: Path, item_id: str) -> None:
    """``append_devlog`` exactly as it was before the lock: read, decide,
    write. Kept here so the control tests the real shape of the defect rather
    than a caricature of it."""
    entry = f"## 2025-07-29 — {item_id} — do {item_id}\n\ndid {item_id}\n\n"
    path = Path(root) / audit.DEVLOG
    existing = path.read_text(encoding="utf-8") if path.exists() else ""
    if existing.strip():
        if parse_stamp(existing) is None:
            raise RefusingHumanOverwrite(f"{path}: human-authored, read-only")
        with path.open("a", encoding="utf-8") as fh:
            fh.write(entry)
        return
    stamp = render_stamp(RUN_ID, "2025-07-29T00:00:00Z", regenerable=False)
    path.write_text(stamp + "\n" + entry, encoding="utf-8")


def _missing(root: Path) -> list[str]:
    text = (Path(root) / audit.DEVLOG).read_text(encoding="utf-8")
    return [i for i in IDS if i not in text]


class TestDevlogCreationRace:
    def test_racing_creators_all_keep_their_entry(self, tmp_path):
        """The defect itself: three items creating DEVLOG.md at once, every
        one of them still findable by the COMMIT gate that reads it back."""
        for trial in range(TRIALS):
            root = tmp_path / f"t{trial}"
            root.mkdir()
            assert _run_barriered(root, _append) == []
            assert _missing(root) == [], f"trial {trial}: entries lost in the race"
            text = (root / audit.DEVLOG).read_text(encoding="utf-8")
            # The D7 discipline survives the race: one stamp, on line 1, that
            # the classifier accepts. A second stamp mid-file would mean a
            # creator wrote over a file that already existed.
            assert text.count("generated_by:") == 1
            assert parse_stamp(text) is not None
            for item_id in IDS:
                assert audit.devlog_mentions(root, item_id) is True

    def test_control_lossy_writer_loses_devlog_entries_in_the_same_race(self, tmp_path):
        """Negative control (-k "devlog and race and control"): the pre-fix
        read-then-write-whole writer, run through this file's own harness,
        must be *caught* losing entries. If this ever stops failing to keep
        all three, the harness above has gone slack and its passing means
        nothing."""
        losing_trials = 0
        for trial in range(TRIALS):
            root = tmp_path / f"c{trial}"
            root.mkdir()
            assert _run_barriered(root, _pre_fix_append) == []
            if _missing(root):
                losing_trials += 1
        assert losing_trials > 0, (
            "the pre-fix writer kept every entry in "
            f"{TRIALS} barriered trials: this file cannot provoke the race it "
            "claims to test"
        )

    def test_control_the_fixed_writer_beats_that_same_control(self, tmp_path):
        """The two claims side by side in one trial each, so a reader does not
        have to take the numbers in the docstring on trust: same harness, same
        barrier, same assertions, only the writer differs."""
        lossy, fixed = tmp_path / "lossy", tmp_path / "fixed"
        lossy.mkdir()
        fixed.mkdir()
        assert _run_barriered(lossy, _pre_fix_append) == []
        assert _run_barriered(fixed, _append) == []
        assert _missing(fixed) == []
        # The lossy side is left unasserted on purpose: one trial of a 97.5%
        # failure is still a coin that can land the other way, and the
        # statistical claim belongs to the control above.


class TestDevlogRaceLeavesTheRestAlone:
    """What must not break. The append path, the refusal, the single-item run
    that is the overwhelming majority of this function's traffic."""

    def test_append_to_an_existing_stamped_file_is_unchanged(self, tmp_path):
        _append(tmp_path, "i_seedseedseed")
        before = (tmp_path / audit.DEVLOG).read_text(encoding="utf-8")
        _append(tmp_path, IDS[0])
        text = (tmp_path / audit.DEVLOG).read_text(encoding="utf-8")
        assert text.startswith(before)  # appended, never rewritten
        assert text.count("generated_by:") == 1
        assert parse_stamp(text)["run_id"] == RUN_ID

    def test_racing_appenders_to_an_existing_file_keep_every_entry(self, tmp_path):
        """The path the evidence said was already safe, held to the same
        standard so it stays that way."""
        _append(tmp_path, "i_seedseedseed")
        assert _run_barriered(tmp_path, _append) == []
        text = (tmp_path / audit.DEVLOG).read_text(encoding="utf-8")
        assert _missing(tmp_path) == []
        assert "i_seedseedseed" in text
        assert text.count("generated_by:") == 1

    def test_a_human_written_log_is_still_refused_and_untouched(self, tmp_path):
        path = tmp_path / audit.DEVLOG
        original = "# My log\n\nI wrote this by hand.\n"
        path.write_text(original, encoding="utf-8")
        with pytest.raises(RefusingHumanOverwrite):
            _append(tmp_path, IDS[0])
        assert path.read_text(encoding="utf-8") == original

    def test_every_racing_writer_refuses_a_human_written_log(self, tmp_path):
        """The refusal is not a first-caller privilege: whoever wins the lock,
        all three must refuse, and the operator's bytes must survive intact."""
        path = tmp_path / audit.DEVLOG
        original = "# My log\n\nI wrote this by hand.\n"
        path.write_text(original, encoding="utf-8")
        errors = _run_barriered(tmp_path, _append)
        assert len(errors) == len(IDS)
        assert all(isinstance(e, RefusingHumanOverwrite) for e in errors)
        assert path.read_text(encoding="utf-8") == original

    def test_a_read_only_human_log_raises_the_refusal_not_a_permission_error(
        self, tmp_path
    ):
        """Opening for write on the way to refusing would turn D7's typed
        refusal into an OSError the loop does not catch."""
        path = tmp_path / audit.DEVLOG
        path.write_text("# My log\n\nBy hand.\n", encoding="utf-8")
        path.chmod(0o444)
        try:
            with pytest.raises(RefusingHumanOverwrite):
                _append(tmp_path, IDS[0])
        finally:
            path.chmod(0o644)

    def test_a_whitespace_only_file_still_gets_the_stamp_on_line_one(self, tmp_path):
        """The reason the create path writes whole rather than appending: the
        parser requires the stamp at line 1 and stray whitespace would push
        it off."""
        (tmp_path / audit.DEVLOG).write_text("\n  \n\n", encoding="utf-8")
        _append(tmp_path, IDS[0])
        text = (tmp_path / audit.DEVLOG).read_text(encoding="utf-8")
        assert text.startswith("---\nharness:\n")
        assert parse_stamp(text) is not None
        assert IDS[0] in text

    def test_a_single_item_run_writes_one_file_and_nothing_else(self, tmp_path):
        """The overwhelming majority of runs are serial and must not pay for
        the parallel case: one call, one file, no lock file or sidecar left in
        the operator's repo root for `git add -A` to sweep up."""
        _append(tmp_path, IDS[0])
        assert [p.name for p in tmp_path.iterdir()] == [audit.DEVLOG]
        text = (tmp_path / audit.DEVLOG).read_text(encoding="utf-8")
        assert text.endswith(
            f"## 2025-07-29 — {IDS[0]} — do {IDS[0]}\n\ndid {IDS[0]}\n\n"
        )
        assert parse_stamp(text) is not None
        assert audit.devlog_mentions(tmp_path, IDS[0]) is True

    def test_the_lock_is_released_after_every_call(self, tmp_path):
        """A lock held past the return would deadlock the next item rather
        than lose its entry, which is not an improvement. Proved from another
        process, since a leaked flock is invisible from inside this one."""
        _append(tmp_path, IDS[0])
        _append(tmp_path, IDS[1])
        proc = subprocess.run(
            [
                sys.executable,
                "-c",
                "import fcntl, os, sys\n"
                "fd = os.open(sys.argv[1], os.O_RDWR)\n"
                "fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)\n",
                str(tmp_path / audit.DEVLOG),
            ],
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert proc.returncode == 0, f"lock still held after the call: {proc.stderr}"


# --- the process boundary ----------------------------------------------------

HOLD_SECONDS = 1.0

# A child that takes the lock the way a second harness process would, holds it
# long enough to be unmistakable, and only then writes its own entry. Nothing
# in it imports the function under test: the point is whether an *outside*
# holder of the lock is respected.
_HOLDER = """
import fcntl, os, sys, time
devlog, marker, hold = sys.argv[1], sys.argv[2], float(sys.argv[3])
fd = os.open(devlog, os.O_RDWR | os.O_CREAT, 0o644)
fcntl.flock(fd, fcntl.LOCK_EX)
open(marker, "w").close()
time.sleep(hold)
stamp = (
    "---\\nharness:\\n  generated_by: plimsoll\\n  run_id: r_1234567890ab\\n"
    "  generated_at: 2025-07-29T00:00:00Z\\n  regenerable: false\\n---\\n"
)
os.write(fd, (stamp + "\\n## 2025-07-29 - i_holderholder - held\\n\\nheld\\n\\n").encode())
os.close(fd)
"""


class TestDevlogRaceAcrossProcesses:
    def test_a_lock_held_by_another_process_is_waited_for(self, tmp_path):
        """Does the fix survive the process boundary? Parallel items are
        threads today, but ``detached.start`` spawns the loop and the watcher
        and the delegate path spawns a session per item, and a ``threading``
        lock in one interpreter is invisible to another. So: a child holds the
        lock and writes its entry a second later; this process's call must
        wait, then find the child's file and append to it. Pre-fix, the call
        took no lock, returned in microseconds, and one of the two entries was
        lost.
        """
        devlog = tmp_path / audit.DEVLOG
        marker = tmp_path / "held"
        env = dict(os.environ)
        env["PYTHONPATH"] = str(Path(plimsoll.__file__).resolve().parent.parent)
        proc = subprocess.Popen(
            [sys.executable, "-c", _HOLDER, str(devlog), str(marker), str(HOLD_SECONDS)],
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
            _append(tmp_path, IDS[0])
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
        assert "i_holderholder" in text, "the holder's entry was overwritten"
        assert IDS[0] in text, "our entry was lost"
        assert text.count("generated_by:") == 1
        assert parse_stamp(text) is not None
