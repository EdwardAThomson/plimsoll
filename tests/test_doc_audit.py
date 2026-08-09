"""DOC AUDIT (core-plan-1b 1b-13, SPEC.md §3).

The item text's three clauses, each covered here:

- **Per item: COMMIT blocks unless the item's entry is there.** The loop
  records the dated entry itself and the gate checks it; with the recorder
  disabled the item records an ordinary failure and no commit is made. Since
  schema v18 the entry is a `devlog` row and DEVLOG.md is its rendering, so
  the gate is a one-row query rather than a grep of a file a worktree reset
  can revert; `tests/test_devlog_index.py` is where that change is held to
  account, and what is checked here is the DOC AUDIT contract on top of it.
- **Every 5 items and at run end: one cheap call** over the artifacts and
  the commits since the last audit — the window is event-derived, so it
  never re-reads audited history.
- **Reports "ran, found nothing" rather than staying silent.** ``audit.ran``
  with ``findings_count: 0`` is a required line (SCHEMA.md §3 rule 2);
  findings, when they exist, append to BLOCKED.md.
"""

from __future__ import annotations

import sqlite3
import subprocess

import pytest

from plimsoll import audit, lifecycle, loop
from plimsoll.db import open_db
from plimsoll.events import append_event, events_path, read_events
from plimsoll.faux_backend import FauxBackend, text_response, tool_call_response
from plimsoll.interpret import GENERATED_BY, RefusingHumanOverwrite
from plimsoll.survey import SurveyEntry, _classify, parse_stamp

RUN_ID = "r_1234567890ab"
NOW = 1_753_747_200  # 2025-07-29T00:00:00Z
DATE = "2025-07-29"
LATER = NOW + 86_400  # a day into the run: the live clock, not loop start
LATER_DATE = "2025-07-30"


def _git(root, *args):
    return subprocess.run(
        ["git", "-C", str(root), *args], capture_output=True, text=True, check=True
    ).stdout


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-q")
    _git(root, "config", "user.name", "doc-audit-test")
    _git(root, "config", "user.email", "doc-audit-test@example.invalid")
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


def _mk_items(conn: sqlite3.Connection, ids: list[str]) -> None:
    """Insert all items, then freeze once — a frozen closed run takes no new
    items (db trigger), so the freeze must come last."""
    with conn:
        for ordinal, iid in enumerate(ids):
            conn.execute(
                "INSERT INTO item (id, run_id, ordinal, statement, kind, owner,"
                " state, consecutive_failures, frozen, created_at)"
                " VALUES (?, ?, ?, ?, 'build', 'agent', 'ready', 0, 0, ?)",
                (iid, RUN_ID, ordinal, f"do {iid}", NOW),
            )
            conn.execute(
                "INSERT INTO verify_cmd (id, item_id, command, timeout_s)"
                " VALUES (?, ?, 'true', 60)",
                (f"v_{iid}", iid),
            )
        conn.execute("UPDATE item SET frozen = 1")


def _passing_item(name: str) -> list:
    """PREPARE, EXECUTE, COMMIT — verify is ``true``, no tool calls needed."""
    return [
        text_response(f"plan: {name}"),
        text_response(f"did: {name}"),
        text_response(f"summary: {name}"),
    ]


def _audit_reply(findings: list) -> list:
    return [tool_call_response([("emit_audit", {"findings": findings})])]


def _audit_events(path) -> list[dict]:
    return [e["data"] for e in read_events(path) if e["type"] == "audit.ran"]


# --- unit: record + gate -----------------------------------------------------


class TestDevlogRecordAndGate:
    def test_record_writes_a_dated_entry(self, tmp_path, db):
        """The entry is the §2 stamp followed by the dated body (D7). This
        test previously asserted the whole file *was* the body: it encoded
        the unstamped write the divergence names."""
        conn, _ = db
        _mk_items(conn, ["i_aaaaaaaaaaaa"])
        audit.record_devlog(
            conn, tmp_path, "i_aaaaaaaaaaaa", "do the thing", "it is done",
            run_id=RUN_ID, now=NOW,
        )
        text = (tmp_path / "DEVLOG.md").read_text(encoding="utf-8")
        assert text.endswith(f"## {DATE} — i_aaaaaaaaaaaa — do the thing\n\nit is done\n\n")
        assert text.startswith("---\nharness:\n")

    def test_entries_accumulate_and_blank_summary_is_named(self, tmp_path, db):
        conn, _ = db
        _mk_items(conn, ["i_aaaaaaaaaaaa", "i_bbbbbbbbbbbb"])
        audit.record_devlog(
            conn, tmp_path, "i_aaaaaaaaaaaa", "one", "first", run_id=RUN_ID, now=NOW
        )
        audit.record_devlog(
            conn, tmp_path, "i_bbbbbbbbbbbb", "two", "  ", run_id=RUN_ID, now=NOW
        )
        text = (tmp_path / "DEVLOG.md").read_text(encoding="utf-8")
        assert text.index("i_aaaaaaaaaaaa") < text.index("i_bbbbbbbbbbbb")
        assert "(no summary)" in text

    def test_the_gate_is_a_row_and_an_unrecorded_item_is_false(self, tmp_path, db):
        conn, _ = db
        _mk_items(conn, ["i_aaaaaaaaaaaa", "i_bbbbbbbbbbbb"])
        assert audit.devlog_mentions(conn, "i_aaaaaaaaaaaa") is False
        audit.record_devlog(
            conn, tmp_path, "i_aaaaaaaaaaaa", "one", "done", run_id=RUN_ID, now=NOW
        )
        assert audit.devlog_mentions(conn, "i_aaaaaaaaaaaa") is True
        assert audit.devlog_mentions(conn, "i_bbbbbbbbbbbb") is False


# --- per item: the provenance stamp on the log the harness writes ------------


class TestDevlogStampProvenance:
    """DIVERGENCES.md D7: DEVLOG.md is the harness's own document, so SURVEY
    must read it back as generated. The mechanism is SCHEMA.md §2's stamp and
    nothing else — no stamp means human means read-only — so the assertions
    here are the classifier's, not a string match of our own invention."""

    def test_devlog_entry_carries_a_stamp_the_classifier_accepts(self, tmp_path, db):
        conn, _ = db
        _mk_items(conn, ["i_aaaaaaaaaaaa"])
        audit.record_devlog(
            conn, tmp_path, "i_aaaaaaaaaaaa", "do the thing", "it is done",
            run_id=RUN_ID, now=NOW,
        )
        path = tmp_path / "DEVLOG.md"
        stamp = parse_stamp(path.read_text(encoding="utf-8"))
        assert stamp is not None, "DEVLOG.md must carry a parse_stamp-valid stamp"
        assert stamp["generated_by"] == GENERATED_BY
        assert stamp["run_id"] == RUN_ID
        assert stamp["generated_at"] == "2025-07-29T00:00:00Z"  # from now, not clocked
        # Regenerable since schema v18, and truthfully so: the `devlog` table is
        # the record and this file is rebuilt from it on every entry.
        assert stamp["regenerable"] is True
        # The classification itself, not just the parse: this is what SURVEY
        # calls to decide whether the file is ours to write.
        provenance, classified = _classify(path)
        assert provenance == "generated"
        assert classified == stamp
        assert SurveyEntry(path="DEVLOG.md", provenance=provenance, stamp=stamp).read_only is False

    def test_one_stamp_per_render_and_no_entry_is_dropped(self, tmp_path, db):
        conn, _ = db
        ids = ["i_aaaaaaaaaaaa", "i_bbbbbbbbbbbb", "i_cccccccccccc"]
        _mk_items(conn, ids)
        for item_id in ids:
            audit.record_devlog(
                conn, tmp_path, item_id, "one", "done", run_id=RUN_ID, now=NOW
            )
        text = (tmp_path / "DEVLOG.md").read_text(encoding="utf-8")
        assert text.count("generated_by:") == 1  # one stamp, on line 1, per render
        assert parse_stamp(text) is not None
        assert all(i in text for i in ids)

    def test_unstamped_devlog_is_classified_human_and_not_written_over(
        self, tmp_path, db
    ):
        """Negative control: the stamp is doing the work, not the filename. A
        hand-written DEVLOG.md classifies human, and the writer refuses it the
        way every other document writer does. What is refused is the
        rendering; the entry itself is recorded, which
        `tests/test_devlog_index.py` covers."""
        conn, _ = db
        _mk_items(conn, ["i_aaaaaaaaaaaa"])
        path = tmp_path / "DEVLOG.md"
        original = "# My log\n\nI wrote this by hand.\n"
        path.write_text(original, encoding="utf-8")
        assert parse_stamp(original) is None
        assert _classify(path) == ("human", None)
        with pytest.raises(RefusingHumanOverwrite):
            audit.record_devlog(
                conn, tmp_path, "i_aaaaaaaaaaaa", "one", "done", run_id=RUN_ID, now=NOW
            )
        assert path.read_text(encoding="utf-8") == original

    def test_the_commit_gate_records_the_refusal_rather_than_dying(self, repo, db):
        """The refusal is a fact about the project, not a crash: the item
        fails the §3 ladder with the refusal named, and nothing is committed."""
        conn, path = db
        _mk_items(conn, ["i_aaaaaaaaaaaa"])
        (repo / "DEVLOG.md").write_text("# My log\n\nBy hand.\n", encoding="utf-8")
        state = loop.run_item(
            conn, path, "i_aaaaaaaaaaaa",
            FauxBackend(script=_passing_item("one")), repo, now=NOW,
        )
        assert state == "ready"  # first failure: back to ready for the retry
        (outcome, error) = conn.execute(
            "SELECT outcome, error FROM attempt WHERE item_id = 'i_aaaaaaaaaaaa'"
        ).fetchone()
        assert outcome == "failed"
        assert "human-authored" in error
        assert not [e for e in read_events(path) if e["type"] == "commit.made"]


# --- per item: the COMMIT gate ----------------------------------------------


class TestCommitGate:
    def test_done_item_commits_its_devlog_entry(self, repo, db):
        conn, path = db
        _mk_items(conn, ["i_aaaaaaaaaaaa"])
        state = loop.run_item(
            conn, path, "i_aaaaaaaaaaaa",
            FauxBackend(script=_passing_item("one")), repo, now=NOW,
        )
        assert state == "done"
        # The entry rode the item's own commit — in the tree and in HEAD.
        devlog = (repo / "DEVLOG.md").read_text(encoding="utf-8")
        assert f"## {DATE} — i_aaaaaaaaaaaa — do i_aaaaaaaaaaaa" in devlog
        assert "summary: one" in devlog
        committed = _git(repo, "show", "HEAD:DEVLOG.md")
        assert "i_aaaaaaaaaaaa" in committed

    def test_gate_blocks_when_the_entry_is_missing(self, repo, db, monkeypatch):
        """Recorder disabled ⇒ the gate misses ⇒ an ordinary recorded failure
        riding the §3 breaker, with no commit made and no tick granted."""
        conn, path = db
        _mk_items(conn, ["i_aaaaaaaaaaaa"])
        monkeypatch.setattr(audit, "record_devlog", lambda *a, **k: None)
        state = loop.run_item(
            conn, path, "i_aaaaaaaaaaaa",
            FauxBackend(script=_passing_item("one")), repo, now=NOW,
        )
        assert state == "ready"  # first failure: back to ready for the retry
        (outcome, error) = conn.execute(
            "SELECT outcome, error FROM attempt WHERE item_id = 'i_aaaaaaaaaaaa'"
        ).fetchone()
        assert outcome == "failed"
        assert "doc audit: item id missing from DEVLOG.md" in error
        # no commit: HEAD is still the fixture's initial commit.
        assert int(_git(repo, "rev-list", "--count", "HEAD").strip()) == 1
        assert not [e for e in read_events(path) if e["type"] == "commit.made"]


# --- every N items and at run end --------------------------------------------


class TestAuditCadence:
    def test_five_item_run_audits_mid_run_and_at_end(self, repo, db, state):
        conn, path = db
        ids = [f"i_{n}aaaaaaaaaaa" for n in range(5)]
        _mk_items(conn, ids)
        script = []
        for iid in ids:
            script += _passing_item(iid)
        # One model audit after the 5th commit; the run-end audit then has an
        # empty window and is mechanical — no second scripted reply needed.
        script += _audit_reply([])
        status = lifecycle.run_loop(
            conn, path, RUN_ID, FauxBackend(script=script), repo,
            now=NOW, control_root=state,
        )
        assert status == "goal_verified"
        audits = _audit_events(path)
        assert len(audits) == 2
        assert audits[0] == {
            "findings_count": 0, "findings": [], "window": ids, "mode": "model"
        }
        assert audits[1] == {
            "findings_count": 0, "findings": [], "window": [], "mode": "mechanical"
        }

    def test_run_end_audit_reports_found_nothing(self, repo, db, state):
        """A clean one-item run still emits audit.ran — found nothing is a
        required line, never an omission (SCHEMA.md §3 rule 2)."""
        conn, path = db
        _mk_items(conn, ["i_aaaaaaaaaaaa"])
        status = lifecycle.run_loop(
            conn, path, RUN_ID,
            FauxBackend(script=_passing_item("one") + _audit_reply([])),
            repo, now=NOW, control_root=state,
        )
        assert status == "goal_verified"
        audits = _audit_events(path)
        assert audits == [
            {
                "findings_count": 0,
                "findings": [],
                "window": ["i_aaaaaaaaaaaa"],
                "mode": "model",
            }
        ]
        assert not (repo / "BLOCKED.md").exists()  # nothing owed, nothing written

    def test_findings_append_to_blocked_md(self, repo, db, state):
        conn, path = db
        _mk_items(conn, ["i_aaaaaaaaaaaa"])
        finding = {
            "question": audit.AUDIT_QUESTIONS[1],
            "finding": "item i_aaaaaaaaaaaa decided a format nothing records",
        }
        status = lifecycle.run_loop(
            conn, path, RUN_ID,
            FauxBackend(script=_passing_item("one") + _audit_reply([finding])),
            repo, now=NOW, control_root=state,
        )
        assert status == "goal_verified"
        assert _audit_events(path)[0]["findings_count"] == 1
        # The event carries the finding itself: the BLOCKED.md append is
        # uncommitted, and a retry's worktree reset would revert it — the
        # stream is the durable record, the file a rendering.
        assert _audit_events(path)[0]["findings"] == [finding]
        blocked = (repo / "BLOCKED.md").read_text(encoding="utf-8")
        assert f"## Doc audit — {DATE}" in blocked
        assert finding["finding"] in blocked
        assert finding["question"] in blocked

    def test_run_end_audit_reads_the_live_clock(self, repo, db, state):
        """The run-end audit dates its BLOCKED.md heading from the clock, not
        from the ``now`` frozen at loop start. The wc2 incident (wall_ms 0 on
        a 26-minute run) was exactly this pattern: the frozen ``now`` reaching
        code that stamps real time. The stop path already read the clock; this
        holds the goal-verdict path to the same rule, with a clock a day into
        the run so a frozen date and a live one cannot be confused."""
        conn, path = db
        _mk_items(conn, ["i_aaaaaaaaaaaa"])
        finding = {
            "question": audit.AUDIT_QUESTIONS[1],
            "finding": "item i_aaaaaaaaaaaa decided a format nothing records",
        }
        status = lifecycle.run_loop(
            conn, path, RUN_ID,
            FauxBackend(script=_passing_item("one") + _audit_reply([finding])),
            repo, now=NOW, control_root=state, clock=lambda: LATER,
        )
        assert status == "goal_verified"
        blocked = (repo / "BLOCKED.md").read_text(encoding="utf-8")
        assert f"## Doc audit — {LATER_DATE}" in blocked
        assert DATE not in blocked, "audit heading dated from the frozen now"

    def test_mid_run_audit_reads_the_live_clock(self, repo, db, state):
        """Same rule for the every-N-items audit: five items trip the mid-run
        audit, and its heading carries the clock's date. The run-end audit
        that follows has an empty window and no findings, so the one heading
        in BLOCKED.md is the mid-run audit's own."""
        conn, path = db
        ids = [f"i_{n}aaaaaaaaaaa" for n in range(5)]
        _mk_items(conn, ids)
        finding = {
            "question": audit.AUDIT_QUESTIONS[1],
            "finding": "item i_0aaaaaaaaaaa decided a format nothing records",
        }
        script = []
        for iid in ids:
            script += _passing_item(iid)
        script += _audit_reply([finding])
        status = lifecycle.run_loop(
            conn, path, RUN_ID, FauxBackend(script=script), repo,
            now=NOW, control_root=state, clock=lambda: LATER,
        )
        assert status == "goal_verified"
        assert [a["mode"] for a in _audit_events(path)] == ["model", "mechanical"]
        blocked = (repo / "BLOCKED.md").read_text(encoding="utf-8")
        assert f"## Doc audit — {LATER_DATE}" in blocked
        assert DATE not in blocked, "audit heading dated from the frozen now"

    def test_operator_stop_audits_before_the_run_ends(self, repo, db, state):
        conn, path = db
        _mk_items(conn, ["i_aaaaaaaaaaaa"])
        # Complete the item via run_item directly, leaving the run open with
        # one unaudited commit; the operator's stop must audit it.
        assert (
            loop.run_item(
                conn, path, "i_aaaaaaaaaaaa",
                FauxBackend(script=_passing_item("one")), repo, now=NOW,
            )
            == "done"
        )
        lifecycle.request_stop(state)
        status = lifecycle.run_loop(
            conn, path, RUN_ID, FauxBackend(script=_audit_reply([])), repo,
            now=NOW, control_root=state,
        )
        assert status == "stopped"
        audits = _audit_events(path)
        assert audits == [
            {
                "findings_count": 0,
                "findings": [],
                "window": ["i_aaaaaaaaaaaa"],
                "mode": "model",
            }
        ]

    def test_window_is_commits_since_last_audit(self, db):
        conn, path = db
        append_event(conn, path, RUN_ID, "commit.made", item_id="i_one", data={})
        append_event(conn, path, RUN_ID, "audit.ran", data={})
        append_event(conn, path, RUN_ID, "commit.made", item_id="i_two", data={})
        append_event(conn, path, RUN_ID, "commit.made", item_id="i_three", data={})
        assert audit.commits_since_audit(conn, RUN_ID) == ["i_two", "i_three"]


# --- mechanical mode and the model-call contract -----------------------------


class TestModes:
    def test_mechanical_mode_with_no_backend(self, repo, db):
        """The delegate path (§16) has no backend to call: the audit degrades
        to the per-window DEVLOG check and says so in the event."""
        conn, path = db
        _mk_items(conn, ["i_logged000001", "i_missing00001"])
        append_event(conn, path, RUN_ID, "commit.made", item_id="i_logged000001", data={})
        append_event(conn, path, RUN_ID, "commit.made", item_id="i_missing00001", data={})
        audit.record_devlog(
            conn, repo, "i_logged000001", "logged", "done", run_id=RUN_ID, now=NOW
        )
        count = audit.run_audit(
            conn, path, RUN_ID, repo, backend=None, model="faux-1", now=NOW
        )
        assert count == 1
        blocked = (repo / "BLOCKED.md").read_text(encoding="utf-8")
        assert "item i_missing00001 committed but absent from DEVLOG.md" in blocked
        assert "i_logged000001" not in blocked
        assert _audit_events(path) == [
            {
                "findings_count": 1,
                "findings": [
                    {
                        "question": audit.AUDIT_QUESTIONS[0],
                        "finding": (
                            "item i_missing00001 committed but absent from DEVLOG.md"
                        ),
                    }
                ],
                "window": ["i_logged000001", "i_missing00001"],
                "mode": "mechanical",
            }
        ]

    def test_reply_without_the_tool_call_is_typed(self, repo, db):
        conn, path = db
        append_event(conn, path, RUN_ID, "commit.made", item_id="i_one000000001", data={})
        with pytest.raises(audit.MissingAuditCall):
            audit.run_audit(
                conn, path, RUN_ID, repo,
                backend=FauxBackend(script=[text_response("all fine, trust me")]),
                model="faux-1", now=NOW,
            )

    def test_malformed_findings_are_typed(self, repo, db):
        conn, path = db
        append_event(conn, path, RUN_ID, "commit.made", item_id="i_one000000001", data={})
        with pytest.raises(audit.MalformedAuditCall):
            audit.run_audit(
                conn, path, RUN_ID, repo,
                backend=FauxBackend(
                    script=[tool_call_response([("emit_audit", {"findings": [{"question": "q"}]})])]
                ),
                model="faux-1", now=NOW,
            )
