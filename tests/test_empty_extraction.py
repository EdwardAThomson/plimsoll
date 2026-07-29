"""Empty-extraction is an error (1b-9, SPEC.md §3).

`[Aider]` met a model answering in the wrong modality, extracted zero
actions, and exited clean with an empty patch — nothing crashed, the result
was silence. Pinned here: a reply with zero extractable actions (a
``tool_calls`` finish carrying no calls, or a blank terminal reply) is
requeried once naming the expected form, and a second empty is an **error**
— ``EmptyExtraction`` from the step, an ordinary recorded failure at the
item, the raw response on record — never a completed step.

FauxBackend's ``tool_call_response`` helper refuses empty call lists by
design, so the degenerate responses are built as raw ``FauxResponse``s.
"""

from __future__ import annotations

import sqlite3
import subprocess

import pytest

from build_harness import loop
from build_harness.db import open_db
from build_harness.events import events_path, read_events
from build_harness.faux_backend import (
    FauxBackend,
    FauxResponse,
    FauxUsage,
    text_response,
    tool_call_response,
)
from build_harness.loop import EmptyExtraction, PinnedContext, assemble_payload

RUN_ID = "r_1234567890ab"
ITEM = "i_aaaaaaaaaaaa"
NOW = 1_753_747_200


def _git(root, *args):
    return subprocess.run(
        ["git", "-C", str(root), *args], capture_output=True, text=True, check=True
    ).stdout


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-q")
    _git(root, "config", "user.name", "empty-test")
    _git(root, "config", "user.email", "empty-test@example.invalid")
    _git(root, "config", "commit.gpgsign", "false")
    (root / "README.md").write_text("hello repo\n", encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "initial")
    return root


@pytest.fixture
def db(tmp_path):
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


def _mk_item(conn: sqlite3.Connection, *, verify: tuple[str, ...] = ("true",)):
    with conn:
        conn.execute(
            "INSERT INTO item (id, run_id, ordinal, statement, kind, owner, state,"
            " consecutive_failures, frozen, created_at)"
            " VALUES (?, ?, 0, 'do the item', 'build', 'agent', 'ready', 0, 0, ?)",
            (ITEM, RUN_ID, NOW),
        )
        for index, command in enumerate(verify):
            conn.execute(
                "INSERT INTO verify_cmd (id, item_id, command, timeout_s)"
                " VALUES (?, ?, ?, 60)",
                (f"v_{ITEM}_{index}", ITEM, command),
            )
        conn.execute("UPDATE item SET frozen = 1")


def _usage():
    return FauxUsage(prompt_tokens=10, completion_tokens=0, cost_usd=0.0, model="faux-1")


def _empty_tool_calls():
    """finish_reason 'tool_calls' with no calls — would silently re-send."""
    return FauxResponse(
        text="", tool_calls=(), finish_reason="tool_calls", usage=_usage()
    )


def _blank_stop():
    """Whitespace-only terminal reply — would present as a completed step."""
    return FauxResponse(
        text="  \n ", tool_calls=(), finish_reason="stop", usage=_usage()
    )


def _pinned():
    return PinnedContext(
        goal="build the thing",
        item_id=ITEM,
        statement="do it",
        state="running",
        verify_commands=("true",),
        blocked=(),
    )


def _requery_messages(backend):
    return [
        m
        for call in backend.calls
        for m in call["messages"]
        if m["role"] == "user" and "no extractable action" in m["content"]
    ]


# --- run_step: requery once, recover ----------------------------------------


def test_empty_tool_calls_requeries_once_and_recovers(repo):
    backend = FauxBackend(script=[_empty_tool_calls(), text_response("recovered")])

    result = loop.run_step(
        assemble_payload("EXECUTE", _pinned()), backend, repo, model="faux-1"
    )

    assert result.text == "recovered"
    assert result.requeries == 1  # honest accounting: the requery is counted
    assert result.tool_calls == 0  # nothing was ever dispatched
    # The requery names the expected form — both modalities offered.
    (requery,) = _requery_messages(backend)
    assert "tool calls" in requery["content"]
    assert "plain-text note" in requery["content"]


def test_blank_stop_requeries_once_and_recovers(repo):
    backend = FauxBackend(script=[_blank_stop(), text_response("recovered")])

    result = loop.run_step(
        assemble_payload("EXECUTE", _pinned()), backend, repo, model="faux-1"
    )

    assert result.text == "recovered"
    assert result.requeries == 1
    assert len(_requery_messages(backend)) == 1


def test_recovery_may_be_tool_calls_and_dispatch_runs(repo):
    """The requery names both modalities; a tool-call recovery is dispatched."""
    backend = FauxBackend(
        script=[
            _empty_tool_calls(),
            tool_call_response(
                [("write_file", {"path": "out.txt", "content": "built\n"})]
            ),
            text_response("wrote out.txt"),
        ]
    )

    result = loop.run_step(
        assemble_payload("EXECUTE", _pinned()), backend, repo, model="faux-1"
    )

    assert result.text == "wrote out.txt"
    assert result.tool_calls == 1
    assert (repo / "out.txt").read_text(encoding="utf-8") == "built\n"


def test_non_blank_responses_never_trigger_the_requery(repo):
    """No behaviour change for ordinary replies: zero empty-requery messages."""
    backend = FauxBackend(script=[text_response("plain note")])

    result = loop.run_step(
        assemble_payload("EXECUTE", _pinned()), backend, repo, model="faux-1"
    )

    assert result.text == "plain note"
    assert result.requeries == 0
    assert _requery_messages(backend) == []


# --- run_step: second empty raises, carrying the raw ------------------------


def test_double_empty_raises_with_raw_response(repo):
    backend = FauxBackend(script=[_empty_tool_calls(), _blank_stop()])

    with pytest.raises(EmptyExtraction) as excinfo:
        loop.run_step(
            assemble_payload("EXECUTE", _pinned()), backend, repo, model="faux-1"
        )

    # The raw response is logged — truncated repr (the Turn-normalised
    # Response, which is what the loop actually saw), never a bare "empty".
    assert "Response(" in excinfo.value.raw
    assert "finish_reason='stop'" in excinfo.value.raw  # the SECOND empty
    assert len(excinfo.value.raw) <= 500
    assert "empty extraction" in str(excinfo.value)


# --- run_item: recorded failure riding the §3 breaker -----------------------


def test_double_empty_execute_records_failure_then_blocks(repo, db):
    conn, path = db
    _mk_item(conn)

    # Attempt 1: PREPARE answers, EXECUTE goes empty twice.
    backend = FauxBackend(
        script=[text_response("prep note"), _empty_tool_calls(), _empty_tool_calls()]
    )
    state = loop.run_item(conn, path, ITEM, backend, repo, now=NOW)

    assert state == "ready"  # retry 1/2 — rides the ordinary failure breaker
    outcome, error = conn.execute(
        "SELECT outcome, error FROM attempt WHERE item_id = ?", (ITEM,)
    ).fetchone()
    assert outcome == "failed"
    assert error.startswith("empty extraction: ")
    assert "Response(" in error  # the raw response is on record
    # The verify never ran: the step failed before the harness got there.
    assert [e for e in read_events(path) if e["type"] == "verify.ran"] == []

    # Attempt 2: the same silence trips the breaker — blocked, not a loop.
    backend2 = FauxBackend(
        script=[text_response("prep note"), _empty_tool_calls(), _empty_tool_calls()]
    )
    state2 = loop.run_item(conn, path, ITEM, backend2, repo, now=NOW + 60)

    assert state2 == "blocked"
    block_kind, block_reason = conn.execute(
        "SELECT block_kind, block_reason FROM item WHERE id = ?", (ITEM,)
    ).fetchone()
    assert block_kind == "dependency"
    assert "empty extraction" in block_reason
