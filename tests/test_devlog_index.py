"""DEVLOG.md is an index of the ``devlog`` table, not a store (schema v18).

``FINDINGS.md`` has been a rendering regenerated whole from its table since it
existed, and ``ASSUMPTIONS.md`` became one when D8 was fixed. ``DEVLOG.md`` was
the last operator document that was still the record itself: every item read
the file, appended to it and wrote it back. SCHEMA.md §1 states the general
answer where it explains why findings need nothing for a parallel build,
"regenerated whole from the table on every insert", and this is that treatment
applied to the last document that lacked it.

What the tests here hold to:

- **The file is the table rendered**, byte for byte, in the shape the appending
  writer produced. SPEC.md §7 lists ``DEVLOG.md`` as an operator artifact; an
  operator should not be able to tell that it has become an index, except that
  it is now always complete.
- **The COMMIT gate asks the table.** ``audit.devlog_mentions`` grepped a file
  that a retry's ``git reset --hard``, a ``git clean -fd`` or a concurrent
  writer can revert underneath it, and an item then took a
  ``doc audit: item id missing from DEVLOG.md`` failure for work it had done
  and recorded correctly.
- **A reverted file comes back.** The recorded defect (LATER.md, the
  part-directory escape section) is that a parallel item's entry lands at the
  run root, outside its ``parts/<item_id>/`` commit scope, and is then either
  committed by a later item or reverted by a retry. The entry is in the table
  either way, so the next render restores it.
- **The stamp survives** (DIVERGENCES.md D7), and an operator's own unstamped
  log is still refused, with the entry recorded regardless, which is the one
  behaviour here that is better rather than merely equal.

Each of the four has a control, matched by ``-k "devlog and index and control"``,
running the pre-v18 code so that a passing assertion above is passing on the
change rather than on a test too weak to tell.
"""

from __future__ import annotations

import sqlite3
import subprocess

import pytest

from plimsoll import audit, lifecycle, loop, repo
from plimsoll.db import open_db
from plimsoll.events import events_path, read_events
from plimsoll.faux_backend import FauxBackend, text_response, tool_call_response
from plimsoll.interpret import GENERATED_BY, RefusingHumanOverwrite, render_stamp
from plimsoll.survey import SurveyEntry, _classify, parse_stamp

RUN_ID = "r_1234567890ab"
OTHER_RUN = "r_0987654321fe"
NOW = 1_753_747_200  # 2025-07-29T00:00:00Z
LATER = NOW + 86_400
DATE = "2025-07-29"
NEXT_DATE = "2025-07-30"


def _git(root, *args):
    return subprocess.run(
        ["git", "-C", str(root), *args], capture_output=True, text=True, check=True
    ).stdout


@pytest.fixture
def project(tmp_path):
    """A git repository to be the run root, as every real caller has."""
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-q")
    _git(root, "config", "user.name", "devlog-index-test")
    _git(root, "config", "user.email", "devlog-index-test@example.invalid")
    _git(root, "config", "commit.gpgsign", "false")
    (root / "README.md").write_text("hello repo\n", encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "initial")
    return root


@pytest.fixture
def state(tmp_path):
    """State dir beside the repo, so git add -A never sweeps harness state."""
    return tmp_path / "state"


@pytest.fixture
def db(state):
    conn = open_db(state)
    with conn:
        conn.execute(
            "INSERT INTO run (id, prompt, mode, goal, disposition, backend, model,"
            " preset, started_at) VALUES (?, 'p', 'closed', 'build the thing',"
            " 'create', 'faux', 'faux-1', 'full', ?)",
            (RUN_ID, NOW),
        )
    yield conn, events_path(state)
    conn.close()


def _mk_items(conn: sqlite3.Connection, ids: list[str], run_id: str = RUN_ID) -> None:
    """Insert all items, then freeze once: a frozen closed run takes no new
    items (db trigger), so the freeze must come last."""
    with conn:
        for ordinal, iid in enumerate(ids):
            conn.execute(
                "INSERT INTO item (id, run_id, ordinal, statement, kind, owner,"
                " state, consecutive_failures, frozen, created_at)"
                " VALUES (?, ?, ?, ?, 'build', 'agent', 'ready', 0, 0, ?)",
                (iid, run_id, ordinal, f"do {iid}", NOW),
            )
            conn.execute(
                "INSERT INTO verify_cmd (id, item_id, command, timeout_s)"
                " VALUES (?, ?, 'true', 60)",
                (f"v_{iid}", iid),
            )
        conn.execute("UPDATE item SET frozen = 1 WHERE run_id = ?", (run_id,))


def _passing_item(name: str) -> list:
    """PREPARE, EXECUTE, COMMIT; verify is ``true``, no tool calls needed."""
    return [
        text_response(f"plan: {name}"),
        text_response(f"did: {name}"),
        text_response(f"summary: {name}"),
    ]


def _record(conn, root, item_id, summary="did it", *, run_id=RUN_ID, now=NOW):
    return audit.record_devlog(
        conn, root, item_id, f"do {item_id}", summary, run_id=run_id, now=now
    )


def _rendered(conn, run_id=RUN_ID, generated_at="2025-07-29T00:00:00Z") -> str:
    """What the file must contain: the stamp plus the whole table."""
    return (
        render_stamp(run_id, generated_at, regenerable=True)
        + "\n"
        + audit.render_devlog_body(conn)
    )


# --- the file is the table rendered ------------------------------------------


class TestTheFileIsTheTableRendered:
    def test_the_file_is_the_whole_table_in_recorded_order(self, tmp_path, db):
        conn, _ = db
        _mk_items(conn, ["i_aaaaaaaaaaaa", "i_bbbbbbbbbbbb"])
        _record(conn, tmp_path, "i_aaaaaaaaaaaa", "first")
        _record(conn, tmp_path, "i_bbbbbbbbbbbb", "second")
        text = (tmp_path / audit.DEVLOG).read_text(encoding="utf-8")
        assert text == _rendered(conn)
        # The shape the appending writer produced, unchanged: heading, blank
        # line, summary, blank line, oldest first.
        assert text.endswith(
            f"## {DATE} — i_aaaaaaaaaaaa — do i_aaaaaaaaaaaa\n\nfirst\n\n"
            f"## {DATE} — i_bbbbbbbbbbbb — do i_bbbbbbbbbbbb\n\nsecond\n\n"
        )

    def test_a_blank_summary_is_named_rather_than_left_empty(self, tmp_path, db):
        conn, _ = db
        _mk_items(conn, ["i_aaaaaaaaaaaa"])
        _record(conn, tmp_path, "i_aaaaaaaaaaaa", "  ")
        assert "(no summary)" in (tmp_path / audit.DEVLOG).read_text(encoding="utf-8")
        (summary,) = conn.execute("SELECT summary FROM devlog").fetchone()
        assert summary == "(no summary)"  # the record says it too, not just the file

    def test_a_second_run_in_the_same_root_keeps_the_first_runs_entries(
        self, tmp_path, db
    ):
        """The one place this rendering deliberately differs from
        ``FINDINGS.md``: it is not scoped to a run.

        A finding is something a run established; ``DEVLOG.md`` is the run
        root's dated narrative and has always accumulated across the runs
        driven there, because the appending writer added to whatever file it
        found. Rendering ``WHERE run_id = ?`` would delete the previous run's
        entries from the file on the first item of the next one.
        """
        conn, _ = db
        _mk_items(conn, ["i_aaaaaaaaaaaa"])
        _record(conn, tmp_path, "i_aaaaaaaaaaaa", "run one's work")
        with conn:
            conn.execute(
                "INSERT INTO run (id, prompt, mode, goal, disposition, backend,"
                " model, preset, started_at) VALUES (?, 'p2', 'closed', 'g2',"
                " 'extend', 'faux', 'faux-1', 'full', ?)",
                (OTHER_RUN, LATER),
            )
        _mk_items(conn, ["i_bbbbbbbbbbbb"], run_id=OTHER_RUN)
        _record(conn, tmp_path, "i_bbbbbbbbbbbb", "run two's work", run_id=OTHER_RUN,
                now=LATER)
        text = (tmp_path / audit.DEVLOG).read_text(encoding="utf-8")
        assert f"## {DATE} — i_aaaaaaaaaaaa" in text
        assert f"## {NEXT_DATE} — i_bbbbbbbbbbbb" in text
        # The stamp is the run that rendered this copy, which is the one that
        # can be asked to render it again.
        assert parse_stamp(text)["run_id"] == OTHER_RUN

    def test_the_render_carries_a_stamp_the_classifier_accepts(self, tmp_path, db):
        """DIVERGENCES.md D7: the harness's own document must read back as
        generated, by the classifier's judgement and not by ours."""
        conn, _ = db
        _mk_items(conn, ["i_aaaaaaaaaaaa"])
        _record(conn, tmp_path, "i_aaaaaaaaaaaa")
        path = tmp_path / audit.DEVLOG
        stamp = parse_stamp(path.read_text(encoding="utf-8"))
        assert stamp is not None, "DEVLOG.md must carry a parse_stamp-valid stamp"
        assert stamp["generated_by"] == GENERATED_BY
        assert stamp["run_id"] == RUN_ID
        assert stamp["generated_at"] == "2025-07-29T00:00:00Z"  # from now, not clocked
        # regenerable is now true, and truthfully: the file can be rebuilt from
        # the table. It said false while the file was the record.
        assert stamp["regenerable"] is True
        provenance, classified = _classify(path)
        assert provenance == "generated"
        assert classified == stamp
        assert (
            SurveyEntry(path=audit.DEVLOG, provenance=provenance, stamp=stamp).read_only
            is False
        )
        assert path.read_text(encoding="utf-8").count("generated_by:") == 1

    def test_an_item_recorded_twice_renders_once(self, tmp_path, db):
        """A retry that reaches COMMIT again updates the entry rather than
        printing the item twice: ``UNIQUE (run_id, item_id)`` and an id derived
        from the item, not from a row count."""
        conn, _ = db
        _mk_items(conn, ["i_aaaaaaaaaaaa"])
        first = _record(conn, tmp_path, "i_aaaaaaaaaaaa", "attempt one")
        second = _record(conn, tmp_path, "i_aaaaaaaaaaaa", "attempt two")
        assert first == second
        text = (tmp_path / audit.DEVLOG).read_text(encoding="utf-8")
        assert text.count(f"## {DATE} — i_aaaaaaaaaaaa") == 1
        assert "attempt two" in text and "attempt one" not in text
        assert conn.execute("SELECT COUNT(*) FROM devlog").fetchone() == (1,)


# --- the record survives the file --------------------------------------------


def _grep_mentions(root, item_id: str) -> bool:
    """``devlog_mentions`` exactly as it was before v18: a grep of the file.

    Kept here so the controls test the real shape of the defect rather than a
    caricature of it.
    """
    try:
        text = (root / audit.DEVLOG).read_text(encoding="utf-8")
    except FileNotFoundError:
        return False
    return item_id in text


def _pre_fix_append(root, item_id: str, summary: str = "did it") -> None:
    """``append_devlog``'s write, before the table existed: stamp the file if it
    is absent, otherwise append this entry to whatever is there."""
    entry = f"## {DATE} — {item_id} — do {item_id}\n\n{summary}\n\n"
    path = root / audit.DEVLOG
    existing = path.read_text(encoding="utf-8") if path.exists() else ""
    if existing.strip():
        with path.open("a", encoding="utf-8") as fh:
            fh.write(entry)
        return
    stamp = render_stamp(RUN_ID, "2025-07-29T00:00:00Z", regenerable=False)
    path.write_text(stamp + "\n" + entry, encoding="utf-8")


class TestTheRecordSurvivesTheFile:
    def test_the_gate_asks_the_table_and_the_file_can_go(self, tmp_path, db):
        conn, _ = db
        _mk_items(conn, ["i_aaaaaaaaaaaa"])
        assert audit.devlog_mentions(conn, "i_aaaaaaaaaaaa") is False
        _record(conn, tmp_path, "i_aaaaaaaaaaaa")
        assert audit.devlog_mentions(conn, "i_aaaaaaaaaaaa") is True
        (tmp_path / audit.DEVLOG).unlink()  # git clean -fd, or a reset
        assert audit.devlog_mentions(conn, "i_aaaaaaaaaaaa") is True

    def test_control_the_pre_fix_grep_fails_the_item_the_table_passes(
        self, tmp_path, db
    ):
        """Negative control (-k "devlog and index and control"): the same item,
        the same deleted file, the pre-v18 gate. It reports the item's entry
        missing and the item takes a ``doc audit`` failure for work it did and
        recorded correctly. If this ever agrees with the table, the test above
        is passing on something other than the change."""
        conn, _ = db
        _mk_items(conn, ["i_aaaaaaaaaaaa"])
        _record(conn, tmp_path, "i_aaaaaaaaaaaa")
        assert _grep_mentions(tmp_path, "i_aaaaaaaaaaaa") is True
        (tmp_path / audit.DEVLOG).unlink()
        assert _grep_mentions(tmp_path, "i_aaaaaaaaaaaa") is False
        assert audit.devlog_mentions(conn, "i_aaaaaaaaaaaa") is True

    def test_control_the_grep_is_satisfied_by_another_items_prose(self, tmp_path, db):
        """Second control on the same gate, in the other direction: the grep
        passes an item whose id was merely *mentioned* by another item's
        summary. The table cannot be talked into that."""
        conn, _ = db
        _mk_items(conn, ["i_aaaaaaaaaaaa", "i_bbbbbbbbbbbb"])
        _record(conn, tmp_path, "i_aaaaaaaaaaaa", "unblocked by i_bbbbbbbbbbbb")
        assert _grep_mentions(tmp_path, "i_bbbbbbbbbbbb") is True
        assert audit.devlog_mentions(conn, "i_bbbbbbbbbbbb") is False

    def test_a_reverted_file_is_restored_whole_by_the_next_entry(self, tmp_path, db):
        conn, _ = db
        _mk_items(conn, ["i_aaaaaaaaaaaa", "i_bbbbbbbbbbbb"])
        _record(conn, tmp_path, "i_aaaaaaaaaaaa", "first")
        (tmp_path / audit.DEVLOG).unlink()
        _record(conn, tmp_path, "i_bbbbbbbbbbbb", "second")
        text = (tmp_path / audit.DEVLOG).read_text(encoding="utf-8")
        assert "i_aaaaaaaaaaaa" in text and "first" in text
        assert text == _rendered(conn)

    def test_control_the_pre_fix_appender_cannot_restore_a_reverted_file(
        self, tmp_path
    ):
        """Negative control: the pre-v18 writer, same sequence. The first
        entry is gone from the file and there is nowhere else it exists, which
        is the recorded defect this change removes."""
        _pre_fix_append(tmp_path, "i_aaaaaaaaaaaa", "first")
        (tmp_path / audit.DEVLOG).unlink()
        _pre_fix_append(tmp_path, "i_bbbbbbbbbbbb", "second")
        text = (tmp_path / audit.DEVLOG).read_text(encoding="utf-8")
        assert "i_aaaaaaaaaaaa" not in text
        assert "i_bbbbbbbbbbbb" in text


# --- the operator's own log ---------------------------------------------------


class TestRefusingHumanOverwrite:
    def test_the_entry_is_recorded_and_the_render_is_what_is_refused(
        self, tmp_path, db
    ):
        """The improvement over the pre-v18 behaviour, stated as a test.

        An operator's unstamped ``DEVLOG.md`` is still never overwritten. But
        the refusal now lands on the *rendering* rather than on the record, so
        the run's own account of what it did survives, and an operator who
        moves their file aside can have it rendered.
        """
        conn, _ = db
        _mk_items(conn, ["i_aaaaaaaaaaaa"])
        path = tmp_path / audit.DEVLOG
        original = "# My log\n\nI wrote this by hand.\n"
        path.write_text(original, encoding="utf-8")
        assert _classify(path) == ("human", None)
        with pytest.raises(RefusingHumanOverwrite):
            _record(conn, tmp_path, "i_aaaaaaaaaaaa", "work that happened")
        assert path.read_text(encoding="utf-8") == original
        assert audit.devlog_mentions(conn, "i_aaaaaaaaaaaa") is True
        (summary,) = conn.execute("SELECT summary FROM devlog").fetchone()
        assert summary == "work that happened"
        # And it renders once the operator's file is out of the way.
        path.unlink()
        audit.write_devlog(
            conn, RUN_ID, root=tmp_path, generated_at="2025-07-29T00:00:00Z"
        )
        assert "work that happened" in path.read_text(encoding="utf-8")

    def test_control_the_pre_fix_writer_lost_the_entry_entirely(self, tmp_path):
        """Negative control: pre-v18 the refusal was raised before anything was
        written or recorded, so the entry existed nowhere afterwards. This is
        what the assertion above is an improvement on, run as code rather than
        claimed in a comment."""
        path = tmp_path / audit.DEVLOG
        path.write_text("# My log\n\nI wrote this by hand.\n", encoding="utf-8")

        def pre_fix_record(root, item_id, summary):
            existing = (root / audit.DEVLOG).read_text(encoding="utf-8")
            if parse_stamp(existing) is None:
                raise RefusingHumanOverwrite(f"{root / audit.DEVLOG}: human-authored")
            _pre_fix_append(root, item_id, summary)

        with pytest.raises(RefusingHumanOverwrite):
            pre_fix_record(tmp_path, "i_aaaaaaaaaaaa", "work that happened")
        assert "work that happened" not in path.read_text(encoding="utf-8")

    def test_a_stamped_file_the_table_cannot_account_for_is_replaced(
        self, tmp_path, db
    ):
        """The honest cost of the change, pinned so it is a decision rather
        than a surprise.

        A *stamped* ``DEVLOG.md`` whose entries are not in this root's
        ``devlog`` table (a run root upgraded from before v18, or one whose
        state directory was removed) loses that prose at the first render.
        The same is already true of ``FINDINGS.md`` and ``ASSUMPTIONS.md``: a
        stamped document is the harness's to regenerate, and the table is what
        it regenerates from. An operator's own log is unstamped, and that is
        the case the refusal above protects.
        """
        conn, _ = db
        _mk_items(conn, ["i_aaaaaaaaaaaa"])
        path = tmp_path / audit.DEVLOG
        path.write_text(
            render_stamp("r_ffffffffffff", "2025-07-01T00:00:00Z", regenerable=False)
            + "\n## 2025-07-01 — i_oldoldoldold — an earlier run\n\nlong ago\n\n",
            encoding="utf-8",
        )
        _record(conn, tmp_path, "i_aaaaaaaaaaaa")
        text = path.read_text(encoding="utf-8")
        assert "i_oldoldoldold" not in text
        assert text == _rendered(conn)


# --- from where a real caller starts ------------------------------------------


class TestThroughTheLoop:
    def test_the_committed_file_is_what_the_table_holds(self, project, db):
        """The whole path, from ``loop.run_item``, with a real worktree reset
        in the middle of it.

        Item one commits its entry. Item two records one that never reaches a
        commit, which is what happens to every parallel item today: the write
        lands at the run root, outside ``parts/<item_id>/``, so its own scoped
        commit does not take it (LATER.md). ``repo.reset_worktree`` is then the
        retry reset that reverts it. Pre-v18 that entry was gone for good, and
        the audit reported item two as committed but absent from the log.
        Now item three's render brings it back, and what is committed is the
        table.
        """
        conn, path = db
        ids = ["i_aaaaaaaaaaaa", "i_bbbbbbbbbbbb", "i_cccccccccccc"]
        _mk_items(conn, ids)

        assert (
            loop.run_item(
                conn, path, ids[0], FauxBackend(script=_passing_item("one")),
                project, now=NOW,
            )
            == "done"
        )
        assert "i_aaaaaaaaaaaa" in _git(project, "show", "HEAD:DEVLOG.md")

        # A parallel item's own entry: written at the run root, committed by
        # nobody, and then reverted by the next retry's reset.
        _record(conn, project, ids[1], "the parallel item's own account")
        assert "i_bbbbbbbbbbbb" in (project / audit.DEVLOG).read_text(encoding="utf-8")
        repo.reset_worktree(project)
        assert "i_bbbbbbbbbbbb" not in (
            project / audit.DEVLOG
        ).read_text(encoding="utf-8"), "the reset was supposed to revert the file"
        # The gate does not care, because the gate asks the table.
        assert audit.devlog_mentions(conn, ids[1]) is True

        assert (
            loop.run_item(
                conn, path, ids[2], FauxBackend(script=_passing_item("three")),
                project, now=NOW,
            )
            == "done"
        )
        on_disk = (project / audit.DEVLOG).read_text(encoding="utf-8")
        assert on_disk == _rendered(conn)
        committed = _git(project, "show", "HEAD:DEVLOG.md")
        assert committed == on_disk
        for item_id in ids:
            assert item_id in committed
        assert "the parallel item's own account" in committed

    def test_a_whole_run_ends_with_the_file_equal_to_the_table(
        self, project, db, state
    ):
        """Start where the operator starts: ``lifecycle.run_loop`` over a two
        item checklist, including the run-end doc audit that reads the file."""
        conn, path = db
        ids = ["i_aaaaaaaaaaaa", "i_bbbbbbbbbbbb"]
        _mk_items(conn, ids)
        script = _passing_item("one") + _passing_item("two")
        script += [tool_call_response([("emit_audit", {"findings": []})])]
        status = lifecycle.run_loop(
            conn, path, RUN_ID, FauxBackend(script=script), project,
            now=NOW, control_root=state,
        )
        assert status == "goal_verified"
        assert (project / audit.DEVLOG).read_text(encoding="utf-8") == _rendered(conn)
        assert _git(project, "show", "HEAD:DEVLOG.md") == _rendered(conn)
        assert [
            item_id for (item_id,) in conn.execute(
                "SELECT item_id FROM devlog ORDER BY rowid"
            )
        ] == ids
        # Nothing owed: the mechanical half of the audit found every committed
        # item in the log.
        assert not (project / "BLOCKED.md").exists()

    def test_the_mechanical_audit_reads_the_table_after_a_reset(self, project, db):
        """The other reader of the gate. ``run_audit``'s mechanical mode is
        what the delegate path (§16) uses, and it reported items as absent from
        the log whenever the file had been reverted under it."""
        conn, path = db
        _mk_items(conn, ["i_aaaaaaaaaaaa"])
        assert (
            loop.run_item(
                conn, path, "i_aaaaaaaaaaaa",
                FauxBackend(script=_passing_item("one")), project, now=NOW,
            )
            == "done"
        )
        (project / audit.DEVLOG).unlink()
        assert audit.run_audit(
            conn, path, RUN_ID, project, backend=None, model="faux-1", now=NOW
        ) == 0
        assert not (project / "BLOCKED.md").exists()
        (data,) = [e["data"] for e in read_events(path) if e["type"] == "audit.ran"]
        assert data == {
            "findings_count": 0,
            "findings": [],
            "window": ["i_aaaaaaaaaaaa"],
            "mode": "mechanical",
        }

    def test_control_the_mechanical_audit_blamed_the_item_before_v18(self, project, db):
        """Negative control for the test above: the same run, the same deleted
        file, the pre-v18 grep. It raises a finding against an item that did
        exactly what it was asked to do."""
        conn, path = db
        _mk_items(conn, ["i_aaaaaaaaaaaa"])
        assert (
            loop.run_item(
                conn, path, "i_aaaaaaaaaaaa",
                FauxBackend(script=_passing_item("one")), project, now=NOW,
            )
            == "done"
        )
        (project / audit.DEVLOG).unlink()
        assert _grep_mentions(project, "i_aaaaaaaaaaaa") is False
        assert audit.devlog_mentions(conn, "i_aaaaaaaaaaaa") is True
