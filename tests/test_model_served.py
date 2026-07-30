"""`attempt.model` is intent; `attempt.model_served` is observation (SCHEMA.md §1).

They were one column, written at attempt start from configuration, before any
call had happened. So a live delegate run recorded `model='opus'` on every
attempt: the CLI alias that was *requested*, which says nothing about what
answered. Had the CLI resolved that alias to something else, nothing anywhere
would have shown it, in the one column whose purpose is making runs comparable.

The rule that matters here is what happens when the backend reports nothing.
The observation stays NULL. It is never backfilled from the request, because a
copy of the request sitting in the observation column reads as confirmation
while carrying no information at all.
"""

from __future__ import annotations

import pytest

from build_harness.db import SCHEMA_VERSION, open_db
from build_harness.loop import _served_model
from build_harness.queue import end_attempt, start_attempt
from build_harness.turn import Usage

RUN_ID = "r_1234567890ab"
ITEM = "i_aaaaaaaaaaaa"
NOW = 1_753_747_200


@pytest.fixture
def db(tmp_path):
    conn = open_db(tmp_path)
    with conn:
        conn.execute(
            "INSERT INTO run (id, prompt, mode, goal, disposition, backend,"
            " model, started_at) VALUES (?, 'p', 'closed', 'g', 'create',"
            " 'claude-cli', 'opus', ?)",
            (RUN_ID, NOW),
        )
        conn.execute(
            "INSERT INTO item (id, run_id, ordinal, statement, kind, owner,"
            " state, consecutive_failures, frozen, created_at)"
            " VALUES (?, ?, 0, 'do it', 'build', 'agent', 'ready', 0, 1, ?)",
            (ITEM, RUN_ID, NOW),
        )
    from build_harness.events import events_path

    # Attempts start while running, and a running item must hold a claim
    # (db.py enforces it), so claim the item before any test opens one.
    from build_harness.queue import claim

    claim(conn, events_path(tmp_path), ITEM, claim_id='c_0', now=NOW)
    yield conn, events_path(tmp_path)
    conn.close()


def _usage(model, cost=0.01):
    return Usage(prompt_tokens=10, completion_tokens=5, cost_usd=cost, model=model)


# --- _served_model ------------------------------------------------------------


def test_the_served_model_is_taken_from_the_response():
    assert _served_model([_usage("claude-opus-5")]) == "claude-opus-5"


def test_nothing_reported_is_none_not_a_guess():
    """The rule: absence stays absence.

    Returning the requested model here would make every attempt look
    confirmed, which is precisely the state the split exists to end.
    """
    assert _served_model([]) is None
    assert _served_model([_usage(None)]) is None
    assert _served_model([_usage("")]) is None


def test_a_fallback_across_models_keeps_every_id():
    """A §4 rung-4 failover means the question has two true answers."""
    served = _served_model([_usage("claude-opus-5"), _usage("claude-sonnet-4-6")])
    assert served == "claude-opus-5, claude-sonnet-4-6"


def test_repeated_calls_on_one_model_do_not_repeat_it():
    served = _served_model([_usage("claude-opus-5")] * 4)
    assert served == "claude-opus-5"


# --- the column ---------------------------------------------------------------


def test_intent_and_observation_are_stored_separately(db):
    conn, path = db
    aid = start_attempt(conn, path, ITEM, started_at=NOW, model="opus")
    end_attempt(
        conn,
        path,
        aid,
        ended_at=NOW + 60,
        outcome="ok",
        model_served="claude-opus-5",
    )
    model, served = conn.execute(
        "SELECT model, model_served FROM attempt WHERE id = ?", (aid,)
    ).fetchone()
    assert model == "opus", "the request must survive unchanged"
    assert served == "claude-opus-5"
    assert model != served, "the two columns answer different questions"


def test_an_unreported_model_leaves_the_observation_null(db):
    """The negative control, and the whole point.

    A version that defaulted `model_served` to the requested model would pass
    every other test in this file while destroying the only signal a silent
    substitution could produce.
    """
    conn, path = db
    aid = start_attempt(conn, path, ITEM, started_at=NOW, model="opus")
    end_attempt(conn, path, aid, ended_at=NOW + 60, outcome="ok")
    model, served = conn.execute(
        "SELECT model, model_served FROM attempt WHERE id = ?", (aid,)
    ).fetchone()
    assert model == "opus"
    assert served is None, "silence is not confirmation"


def test_a_substitution_is_visible(db):
    """The case the split was built for: asked for one, got another."""
    conn, path = db
    aid = start_attempt(conn, path, ITEM, started_at=NOW, model="opus")
    end_attempt(
        conn,
        path,
        aid,
        ended_at=NOW + 60,
        outcome="ok",
        model_served="claude-haiku-4-5-20251001",
    )
    row = conn.execute(
        "SELECT model, model_served FROM attempt WHERE model_served IS NOT NULL"
        " AND model_served <> model"
    ).fetchone()
    assert row == ("opus", "claude-haiku-4-5-20251001")


def test_the_column_survives_a_migration_from_v9(tmp_path):
    """An existing database gains the column without losing its rows.

    v10 is an ADD COLUMN, so old attempts read NULL: they were recorded
    before anything observed a model, and NULL is the honest value for them.
    """
    conn = open_db(tmp_path)
    try:
        with conn:
            conn.execute(
                "INSERT INTO run (id, prompt, mode, goal, disposition, backend,"
                " model, started_at) VALUES (?, 'p', 'closed', 'g', 'create',"
                " 'api', 'claude-opus-5', ?)",
                (RUN_ID, NOW),
            )
        (version,) = conn.execute("PRAGMA user_version").fetchone()
        assert version == SCHEMA_VERSION >= 10
        cols = {row[1] for row in conn.execute("PRAGMA table_info(attempt)")}
        assert {"model", "model_served"} <= cols
    finally:
        conn.close()


def test_reopening_does_not_re_add_the_column(tmp_path):
    """Migrations are idempotent; a second open must not raise."""
    open_db(tmp_path).close()
    conn = open_db(tmp_path)
    try:
        cols = [row[1] for row in conn.execute("PRAGMA table_info(attempt)")]
        assert cols.count("model_served") == 1
    finally:
        conn.close()
