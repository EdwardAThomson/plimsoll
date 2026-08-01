"""The state directory is `.plimsoll`, and `.harness` run roots still open.

Renaming the tool renamed the directory every run root keeps its state in.
The runs made before the rename are preserved deliberately: three dead runs
and one completed spec audit, cited by SHA in LATER.md and likely to be
published as the evidence behind the write-ups. A rename that made those
unreadable would break the citations, so `db.state_dir` falls back.

The fallback is read-only in the sense that matters: it never renames or
copies anything inside a run root. An artifact that is being cited is not a
thing to quietly rewrite, which is the same rule the harness applies to its
own subject copies.

Every path helper routes through one function, so these tests cover the
database, the event stream, the pid/lock/log files, the control file and the
watcher stream at once.
"""

from __future__ import annotations

import pytest

from plimsoll import detached, lifecycle, watcher
from plimsoll.db import LEGACY_STATE_DIR, STATE_DIR, db_path, open_db, state_dir
from plimsoll.events import events_path


def test_the_two_names_are_not_the_same_string():
    """A sed over the tree once collapsed these into one, which silently
    turned the fallback into `if not X.exists() and X.exists()` — dead code
    that no other test in this file could distinguish from a working one."""
    assert (STATE_DIR, LEGACY_STATE_DIR) == (".plimsoll", ".harness")


def test_a_fresh_root_gets_the_current_name(tmp_path):
    assert state_dir(tmp_path) == tmp_path / ".plimsoll"
    open_db(tmp_path).close()
    assert (tmp_path / ".plimsoll" / "state.db").exists()
    assert not (tmp_path / ".harness").exists()


def test_a_legacy_root_is_read_in_place(tmp_path):
    """The load-bearing case: a run root made before the rename still opens."""
    legacy = tmp_path / ".harness"
    legacy.mkdir()
    assert state_dir(tmp_path) == legacy
    assert db_path(tmp_path) == legacy / "state.db"
    assert events_path(tmp_path) == legacy / "events.jsonl"
    assert detached.pid_path(tmp_path).parent == legacy
    assert lifecycle.control_path(tmp_path).parent == legacy
    assert watcher.watcher_path(tmp_path).parent == legacy


def test_a_legacy_root_is_never_migrated(tmp_path):
    """Reading a preserved run must not edit it. No new directory appears,
    and the old one is neither renamed nor emptied."""
    legacy = tmp_path / ".harness"
    legacy.mkdir()
    (legacy / "events.jsonl").write_text("", encoding="utf-8")
    conn = open_db(tmp_path)
    conn.close()
    assert (legacy / "state.db").exists()
    assert (legacy / "events.jsonl").exists()
    assert not (tmp_path / ".plimsoll").exists()


def test_the_current_name_wins_when_both_exist(tmp_path):
    """Both present means someone has started migrating by hand. Guessing
    which is live would pick wrong half the time; the current name is the
    only answer that a later hand-finished migration converges on."""
    (tmp_path / ".harness").mkdir()
    (tmp_path / ".plimsoll").mkdir()
    assert state_dir(tmp_path) == tmp_path / ".plimsoll"


def test_a_missing_root_still_resolves_to_the_current_name(tmp_path):
    """Negative control on the `exists()` probe: resolving a path must not
    depend on anything existing, or `open_db` on a fresh directory would have
    nowhere to create the database."""
    nowhere = tmp_path / "does-not-exist"
    assert state_dir(nowhere) == nowhere / ".plimsoll"


@pytest.mark.parametrize("name", [STATE_DIR, LEGACY_STATE_DIR])
def test_append_event_restores_the_self_ignore_under_either_name(tmp_path, name):
    """`ensure_state_dir` writes a `.gitignore` of `*` so the loop's
    `git add -A` cannot sweep state into an item commit. That protection has
    to hold on a legacy root too, since a resumed old run still commits."""
    from plimsoll.events import append_event

    (tmp_path / name).mkdir()
    conn = open_db(tmp_path)
    try:
        with conn:
            conn.execute(
                "INSERT INTO run (id, prompt, mode, goal, disposition, backend,"
                " model, started_at) VALUES ('r_1234567890ab', 'p', 'open', 'g',"
                " 'create', 'faux', 'faux-1', 0)"
            )
        (tmp_path / name / ".gitignore").unlink()
        append_event(conn, events_path(tmp_path), "r_1234567890ab", "run.started")
    finally:
        conn.close()
    assert (tmp_path / name / ".gitignore").read_text(encoding="utf-8") == "*\n"
