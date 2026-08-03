"""Per-item loop (core-plan #11): fresh session per step, explicit payloads.

Faux backend, tmp git repo. The item's own verify contract: one item produces
exactly one commit, and a large read in PREPARE does NOT appear in COMMIT's
payload — the SPEC.md §4 leak-proofing asserted against the backend's
recorded calls, not against good intentions.
"""

from __future__ import annotations

import json
import sqlite3
import subprocess

import pytest

from plimsoll import loop, queue
from plimsoll.db import open_db
from plimsoll.events import events_path, read_events
from plimsoll.faux_backend import FauxBackend, text_response, tool_call_response
from plimsoll.loop import (
    BlockedEntry,
    NotReady,
    PathEscapesRoot,
    PinnedContext,
    UnknownStep,
    assemble_payload,
)

RUN_ID = "r_1234567890ab"
ITEM = "i_aaaaaaaaaaaa"
NOW = 1_753_747_200

SENTINEL = "LEAK-SENTINEL-9f3c1d\n" * 200


def _git(root, *args):
    return subprocess.run(
        ["git", "-C", str(root), *args], capture_output=True, text=True, check=True
    ).stdout


def _commit_count(root):
    return int(_git(root, "rev-list", "--count", "HEAD").strip())


@pytest.fixture
def repo(tmp_path):
    """A tmp git repo with its own identity — never the global config's."""
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-q")
    _git(root, "config", "user.name", "loop-test")
    _git(root, "config", "user.email", "loop-test@example.invalid")
    _git(root, "config", "commit.gpgsign", "false")
    (root / "README.md").write_text("hello repo\n", encoding="utf-8")
    (root / "big.txt").write_text(SENTINEL, encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "initial")
    return root


@pytest.fixture
def db(tmp_path):
    """State store in a sibling dir, so git add -A never sweeps the db."""
    state = tmp_path / "state"
    conn = open_db(state)
    with conn:
        conn.execute(
            "INSERT INTO run (id, prompt, mode, goal, disposition, backend, model,"
            " started_at) VALUES (?, 'p', 'closed', 'build the thing', 'create',"
            " 'faux', 'faux-1', ?)",
            (RUN_ID, NOW),
        )
    yield conn, events_path(state)
    conn.close()


def _mk_item(
    conn: sqlite3.Connection,
    iid: str = ITEM,
    *,
    ordinal: int = 0,
    state: str = "ready",
    verify: tuple[str, ...] = ("test -f out.txt",),
    timeout_s: int = 60,
):
    with conn:
        conn.execute(
            "INSERT INTO item (id, run_id, ordinal, statement, kind, owner, state,"
            " consecutive_failures, frozen, created_at)"
            " VALUES (?, ?, ?, ?, 'build', 'agent', ?, 0, 0, ?)",
            (iid, RUN_ID, ordinal, f"do {iid}", state, NOW),
        )
        for index, command in enumerate(verify):
            conn.execute(
                "INSERT INTO verify_cmd (id, item_id, command, timeout_s)"
                " VALUES (?, ?, ?, ?)",
                (f"v_{iid}_{index}", iid, command, timeout_s),
            )
        conn.execute("UPDATE item SET frozen = 1")


def _happy_script():
    """PREPARE (read + note), EXECUTE (write + note), COMMIT (summary)."""
    return [
        tool_call_response([("read_file", {"path": "big.txt"})]),
        text_response("note: write out.txt containing built"),
        tool_call_response([("write_file", {"path": "out.txt", "content": "built\n"})]),
        text_response("wrote out.txt"),
        text_response("summary: out.txt added"),
    ]


def _sessions(backend):
    """Group recorded backend calls by the step named in their first message."""
    grouped: dict[str, list[dict]] = {}
    for call in backend.calls:
        first = call["messages"][0]["content"]
        step = next(s for s in loop.STEPS if f"the {s} step" in first)
        grouped.setdefault(step, []).append(call)
    return grouped


# --- payload assembly -------------------------------------------------------


def _pinned(**over):
    base = dict(
        goal="build the thing",
        item_id=ITEM,
        statement="do it",
        state="running",
        verify_commands=("test -f out.txt",),
        blocked=(),
    )
    base.update(over)
    return PinnedContext(**base)


def test_payload_renders_pinned_set():
    payload = assemble_payload(
        "PREPARE",
        _pinned(
            blocked=(
                BlockedEntry(item_id="i_b", block_kind="sticky", reason="needs a key"),
            )
        ),
        carry="orientation here",
    )
    text = payload.render()
    assert "build the thing" in text
    assert f"{ITEM} [running] — do it" in text
    assert "`test -f out.txt`" in text
    assert "i_b [sticky]: needs a key" in text
    assert "orientation here" in text


def test_payload_rejects_unknown_step():
    with pytest.raises(UnknownStep):
        assemble_payload("REVIEW", _pinned())


def test_tool_path_confined_to_root(tmp_path):
    with pytest.raises(PathEscapesRoot):
        loop._resolve(tmp_path, "../outside.txt")


def test_commit_step_has_no_tools(repo):
    # Since core-plan #14, a disallowed call is model garbage: refused and fed
    # back as a requery (never dispatched), not a crash of the loop.
    backend = FauxBackend(
        script=[
            tool_call_response([("write_file", {"path": "x", "content": "y"})]),
            text_response("summary without tools"),
        ]
    )
    payload = assemble_payload("COMMIT", _pinned(), carry="diff stat")
    result = loop.run_step(payload, backend, repo, model="faux-1")
    assert result.text == "summary without tools"
    assert (result.tool_calls, result.requeries) == (1, 1)
    assert not (repo / "x").exists(), "COMMIT's refused write was dispatched"


# --- the loop ---------------------------------------------------------------


def test_one_item_produces_one_commit(repo, db):
    conn, path = db
    _mk_item(conn)
    backend = FauxBackend(script=_happy_script())
    before = _commit_count(repo)

    state = loop.run_item(conn, path, ITEM, backend, repo, now=NOW)

    assert state == "done"
    assert _commit_count(repo) == before + 1
    subject = _git(repo, "log", "-1", "--format=%s").strip()
    assert subject == f"{ITEM}: do {ITEM}"
    assert (repo / "out.txt").read_text(encoding="utf-8") == "built\n"
    db_state, failures = conn.execute(
        "SELECT state, consecutive_failures FROM item WHERE id = ?", (ITEM,)
    ).fetchone()
    assert (db_state, failures) == ("done", 0)
    outcome, ended = conn.execute(
        "SELECT outcome, ended_at FROM attempt WHERE item_id = ?", (ITEM,)
    ).fetchone()
    assert outcome == "ok" and ended is not None


def test_large_prepare_read_never_reaches_later_steps(repo, db):
    conn, path = db
    _mk_item(conn)
    backend = FauxBackend(script=_happy_script())
    loop.run_item(conn, path, ITEM, backend, repo, now=NOW)

    sessions = _sessions(backend)
    prepare_blob = json.dumps([c["messages"] for c in sessions["PREPARE"]])
    assert "LEAK-SENTINEL-9f3c1d" in prepare_blob  # the read really happened
    for step in ("EXECUTE", "COMMIT"):
        blob = json.dumps([c["messages"] for c in sessions[step]])
        assert "LEAK-SENTINEL-9f3c1d" not in blob, f"PREPARE's read leaked into {step}"


def test_each_step_is_a_fresh_session(repo, db):
    conn, path = db
    _mk_item(conn)
    backend = FauxBackend(script=_happy_script())
    loop.run_item(conn, path, ITEM, backend, repo, now=NOW)

    sessions = _sessions(backend)
    assert set(sessions) == set(loop.STEPS)
    for step, calls in sessions.items():
        first = calls[0]["messages"]
        assert len(first) == 1, f"{step} began with inherited history"
        assert first[0]["role"] == "user"


def test_execute_carries_prepares_note_not_transcript(repo, db):
    conn, path = db
    _mk_item(conn)
    backend = FauxBackend(script=_happy_script())
    loop.run_item(conn, path, ITEM, backend, repo, now=NOW)

    execute_first = _sessions(backend)["EXECUTE"][0]["messages"][0]["content"]
    assert "note: write out.txt containing built" in execute_first


def test_commit_payload_carries_diff_stat_and_verify_outcome(repo, db):
    conn, path = db
    _mk_item(conn)
    backend = FauxBackend(script=_happy_script())
    loop.run_item(conn, path, ITEM, backend, repo, now=NOW)

    commit_first = _sessions(backend)["COMMIT"][0]["messages"][0]["content"]
    assert "verify: exit 0" in commit_first
    assert "staged diff: 1 file(s), +1 -0" in commit_first


def test_reclaimed_retry_resets_worktree_before_prepare(repo, db):
    conn, path = db
    _mk_item(conn)
    # A prior worker claimed the item, half-worked, and died.
    queue.claim(conn, path, ITEM, claim_id="dead-worker", now=NOW - 1000)
    queue.start_attempt(conn, path, ITEM, started_at=NOW - 1000, model="faux-1")
    (repo / "README.md").write_text("debris from the dead attempt\n", encoding="utf-8")
    (repo / "junk.txt").write_text("junk\n", encoding="utf-8")
    assert queue.reclaim_stale(conn, path, RUN_ID, now=NOW, ttl_s=60) == [ITEM]

    # PREPARE reads README.md: the reset must already have happened.
    backend = FauxBackend(
        script=[
            tool_call_response([("read_file", {"path": "README.md"})]),
            text_response("note"),
            tool_call_response(
                [("write_file", {"path": "out.txt", "content": "built\n"})]
            ),
            text_response("done"),
            text_response("summary"),
        ]
    )
    state = loop.run_item(conn, path, ITEM, backend, repo, now=NOW)

    assert state == "done"
    read_result = _sessions(backend)["PREPARE"][1]["messages"][2]["content"]
    assert read_result == "hello repo\n", "PREPARE saw the dead attempt's debris"
    assert not (repo / "junk.txt").exists()


def test_failure_records_and_makes_no_commit(repo, db):
    conn, path = db
    _mk_item(conn, verify=("false",))
    backend = FauxBackend(
        script=[text_response("note"), text_response("did nothing")]
    )
    before = _commit_count(repo)

    state = loop.run_item(conn, path, ITEM, backend, repo, now=NOW)

    assert state == "ready"  # first failure, under the retry limit
    assert _commit_count(repo) == before
    outcome, error = conn.execute(
        "SELECT outcome, error FROM attempt WHERE item_id = ?", (ITEM,)
    ).fetchone()
    assert outcome == "failed"
    assert "verify failed (1): false" in error


def test_verify_timeout_is_a_recorded_failure_not_a_crash(repo, db):
    conn, path = db
    _mk_item(conn, verify=("sleep 30",), timeout_s=1)
    backend = FauxBackend(script=[text_response("note"), text_response("did nothing")])

    state = loop.run_item(conn, path, ITEM, backend, repo, now=NOW)

    assert state == "ready"  # failed attempt recorded, item back for retry
    outcome, error = conn.execute(
        "SELECT outcome, error FROM attempt WHERE item_id = ?", (ITEM,)
    ).fetchone()
    assert outcome == "failed"
    assert "verify failed (124): sleep 30" in error
    ran = [e["data"] for e in read_events(path) if e["type"] == "verify.ran"]
    assert [(d["command"], d["exit_code"]) for d in ran] == [("sleep 30", 124)]


def test_failed_retry_starts_from_the_last_commit(repo, db):
    conn, path = db
    # Verify demands out.txt AND the absence of the first attempt's debris.
    _mk_item(conn, verify=("test -f out.txt && test ! -f junk.txt",))

    # Attempt 1 writes only debris; verify fails; junk.txt is left behind.
    first = FauxBackend(
        script=[
            text_response("note"),
            tool_call_response([("write_file", {"path": "junk.txt", "content": "j\n"})]),
            text_response("wrote junk"),
        ]
    )
    assert loop.run_item(conn, path, ITEM, first, repo, now=NOW) == "ready"
    # Gone already, and this line used to assert the opposite. The debris was
    # left in the run root until the *next attempt* reset it, which was fine
    # for a retry and wrong for a park: an item that never retries left it
    # there for the next item's `git add -A` (LATER.md, closed by
    # `loop._roll_back_landing`). The rollback is now at the ending, so the
    # tree is clean the moment the attempt ends however it ended.
    assert not (repo / "junk.txt").exists()

    # The retry must still start from the last commit, or junk.txt fails it.
    second = FauxBackend(
        script=[
            text_response("note"),
            tool_call_response([("write_file", {"path": "out.txt", "content": "built\n"})]),
            text_response("wrote out"),
            text_response("summary"),
        ]
    )
    assert loop.run_item(conn, path, ITEM, second, repo, now=NOW + 10) == "done"
    assert not (repo / "junk.txt").exists()


def test_verify_stops_at_first_failing_command(repo, db):
    conn, path = db
    _mk_item(conn, verify=("true", "false", "echo never-runs"))
    backend = FauxBackend(
        script=[text_response("note"), text_response("did nothing")]
    )
    loop.run_item(conn, path, ITEM, backend, repo, now=NOW)

    ran = [
        e["data"] for e in read_events(path) if e["type"] == "verify.ran"
    ]
    assert [(d["command"], d["exit_code"]) for d in ran] == [("true", 0), ("false", 1)]


def test_events_emitted_for_verify_and_commit(repo, db):
    conn, path = db
    _mk_item(conn)
    backend = FauxBackend(script=_happy_script())
    loop.run_item(conn, path, ITEM, backend, repo, now=NOW)

    events = read_events(path)
    types = [e["type"] for e in events]
    assert "verify.ran" in types and "commit.made" in types
    commit = next(e for e in events if e["type"] == "commit.made")
    sha = _git(repo, "rev-parse", "HEAD").strip()
    # Two files: the item's own write plus the DEVLOG entry (1b-13) — the
    # dated header, a blank line, the COMMIT summary, and a trailing blank.
    # DEVLOG.md is created here, so its eight-line §2 provenance stamp (D7:
    # seven frontmatter lines and the blank after them) is in the diff too;
    # later items append under the stamp and add four lines each.
    assert commit["data"] == {
        "sha": sha,
        "item_id": ITEM,
        "files": 2,
        "insertions": 13,
        "deletions": 0,
    }


def test_run_item_refuses_non_ready_item(repo, db):
    conn, path = db
    _mk_item(conn, state="pending")
    with pytest.raises(NotReady):
        loop.run_item(conn, path, ITEM, backend=FauxBackend(script=[]), root=repo, now=NOW)


def test_success_attempt_records_summed_usage(repo, db):
    conn, path = db
    _mk_item(conn)
    backend = FauxBackend(script=_happy_script())
    loop.run_item(conn, path, ITEM, backend, repo, now=NOW)

    tokens_in, tokens_out = conn.execute(
        "SELECT input_tokens, output_tokens FROM attempt WHERE item_id = ?", (ITEM,)
    ).fetchone()
    # 5 faux sends at the default 10 prompt / 5 completion tokens each.
    assert (tokens_in, tokens_out) == (50, 25)


# --- the open-run findings instruction ---------------------------------------
#
# `plimsoll finding` made recording reachable; this is what makes it happen.
# The step prompt is the only text the working agent sees on either executor
# (DelegateExecutor.run_step feeds exactly this string to `claude -p`), and it
# said nothing about findings. A live open run therefore reported "established:
# nothing yet" while its agent had written a 240-line FINDINGS.md by hand.


def _pinned_ctx(**over):
    from plimsoll.loop import PinnedContext

    base = dict(
        goal="find out whether X",
        item_id="i_aaaaaaaaaaaa",
        statement="investigate X",
        state="running",
        verify_commands=("test -s NOTES.md",),
        blocked=(),
    )
    base.update(over)
    return PinnedContext(**base)


def test_an_open_run_is_told_how_to_record_a_finding():
    from plimsoll.loop import assemble_payload

    text = assemble_payload(
        "EXECUTE", _pinned_ctx(mode="open", run_root="/runs/audit")
    ).render()
    assert "plimsoll finding /runs/audit --established" in text
    assert "--ruled-out" in text
    # The reason, not just the command: an agent that does not know the
    # recording is load-bearing will treat it as bookkeeping and skip it.
    assert "stall" in text
    assert "invisible to the harness" in text


def test_an_open_run_is_told_how_to_correct_itself():
    """A flag no run knows about is this repo's recurring failure: `pause`,
    `resume` and `record_finding` were each built, tested and unreachable.
    `--supersedes` is only worth having if the prompt names it, since the
    agent's alternative — recording the right claim beside the wrong one —
    looks like it worked and leaves the report contradicting itself.
    """
    from plimsoll.loop import assemble_payload

    text = assemble_payload(
        "EXECUTE", _pinned_ctx(mode="open", run_root="/runs/audit")
    ).render()
    assert "--supersedes" in text
    assert "kept, not deleted" in text
    # And the field rules the renderer now enforces, so the agent does not
    # discover them as a refusal mid-step.
    assert "single line" in text


def test_a_closed_run_is_told_nothing_about_findings():
    """The negative control: the closed prompt must not grow this text.

    A closed run's currency is the receipt. Findings there would be a second,
    weaker record of the same thing, and every token of pinned context is
    re-billed on every step of every item (SPEC.md §4).
    """
    from plimsoll.loop import assemble_payload

    text = assemble_payload("EXECUTE", _pinned_ctx(mode="closed")).render()
    assert "plimsoll finding" not in text
    assert "--established" not in text


def test_the_pinned_context_carries_the_run_mode(tmp_path):
    """`_pinned` must read mode off the run row, or the block never renders."""
    from plimsoll.db import open_db
    from plimsoll.loop import _pinned

    conn = open_db(tmp_path)
    try:
        with conn:
            conn.execute(
                "INSERT INTO run (id, prompt, mode, goal, disposition, backend,"
                " model, started_at) VALUES ('r_1', 'p', 'open', 'g', 'create',"
                " 'claude-cli', 'opus', 1)"
            )
            conn.execute(
                "INSERT INTO item (id, run_id, ordinal, statement, kind, owner,"
                " state, consecutive_failures, frozen, created_at)"
                " VALUES ('i_1', 'r_1', 0, 'do it', 'build', 'agent', 'ready',"
                " 0, 1, 1)"
            )
        pinned = _pinned(conn, "r_1", "i_1", tmp_path)
        assert pinned.mode == "open"
        assert pinned.run_root == str(tmp_path)
        # And it reaches the rendered prompt, which is the only thing the
        # working agent ever sees.
        from plimsoll.loop import assemble_payload

        assert "plimsoll finding" in assemble_payload("EXECUTE", pinned).render()
    finally:
        conn.close()
