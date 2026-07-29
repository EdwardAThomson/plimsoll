"""Bounds (core-plan #14): one case per SPEC.md §3 bound, §5 cost caps,
and the §4 rule that transport retries never consume an item attempt.

Faux backend throughout; the flaky wrapper scripts transient failures the
faux backend deliberately never produces.
"""

from __future__ import annotations

import sqlite3
import subprocess
from typing import Any

import pytest

from build_harness import bounds, loop, queue
from build_harness.db import open_db
from build_harness.events import events_path, read_events
from build_harness.faux_backend import FauxBackend, text_response, tool_call_response
from build_harness.loop import PathEscapesRoot, PinnedContext, assemble_payload
from build_harness.turn import TransientBackendError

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
    _git(root, "config", "user.name", "bounds-test")
    _git(root, "config", "user.email", "bounds-test@example.invalid")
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


def _seed_done_item(conn, iid: str, ordinal: int, cost_usd: float | None):
    """A completed item with one ended attempt — INSERTed whole, because the
    db v4 trigger forbids UPDATE on ended attempts, not their insertion."""
    with conn:
        conn.execute(
            "INSERT INTO item (id, run_id, ordinal, statement, kind, owner, state,"
            " consecutive_failures, frozen, created_at)"
            " VALUES (?, ?, ?, ?, 'build', 'agent', 'done', 0, 0, ?)",
            (iid, RUN_ID, ordinal, f"did {iid}", NOW),
        )
        conn.execute(
            "INSERT INTO attempt (id, item_id, seq, started_at, ended_at, outcome,"
            " cost_usd) VALUES (?, ?, 0, ?, ?, 'ok', ?)",
            (queue.attempt_id(iid, 0), iid, NOW - 100, NOW - 50, cost_usd),
        )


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


def _run_prepare(backend, root, **bounds_over):
    payload = assemble_payload("PREPARE", _pinned(), carry="orientation")
    return loop.run_step(payload, backend, root, model="faux-1", **bounds_over)


class FlakyBackend:
    """Raise TransientBackendError for the first ``failures`` complete() calls
    (or every call when ``failures`` is None), then delegate to the script."""

    def __init__(self, inner: FauxBackend, failures: int | None = 1):
        self.inner = inner
        self.failures = failures
        self.raised = 0

    def complete(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
    ):
        if self.failures is None or self.raised < self.failures:
            self.raised += 1
            raise TransientBackendError("429 too many requests")
        return self.inner.complete(messages, tools)


# --- the §3 table itself ------------------------------------------------------


def test_bound_values_match_spec_table():
    assert bounds.MAX_TOOL_CALLS_PER_STEP == 25
    assert bounds.MAX_REQUERIES_PER_STEP == 3
    assert queue.DEFAULT_MAX_RETRIES == 2
    assert bounds.iteration_budget(24) == 36  # ceil(1.5 × 24)
    assert bounds.iteration_budget(2) == 3
    assert bounds.iteration_budget(1) == 2  # ceil rounds up, never down
    assert bounds.iteration_budget(0) == 0


# --- bound 1: 25 tool calls per step ------------------------------------------


def test_tool_call_cap_autosubmits_and_returns_final_text(repo):
    backend = FauxBackend(
        script=[
            tool_call_response([("read_file", {"path": "README.md"})] * 3),
            text_response("final note after cap"),
        ]
    )
    result = _run_prepare(backend, repo, max_tool_calls=2)

    assert result.text == "final note after cap"
    assert result.tool_calls == 2  # the third call was refused, not dispatched
    # The refused call got an error tool-result and the model was nudged once.
    final_messages = backend.calls[-1]["messages"]
    refusals = [
        m
        for m in final_messages
        if m.get("role") == "tool" and "tool budget is exhausted" in m["content"]
    ]
    assert len(refusals) == 1
    nudge = final_messages[-1]
    assert nudge["role"] == "user"
    assert "tool budget (2 calls) is exhausted" in nudge["content"]


def test_under_cap_step_is_unchanged(repo):
    backend = FauxBackend(
        script=[
            tool_call_response([("read_file", {"path": "README.md"})]),
            text_response("done"),
        ]
    )
    result = _run_prepare(backend, repo)
    assert (result.text, result.tool_calls, result.requeries) == ("done", 1, 0)


# --- bound 2: 3 requeries per step, then autosubmit ---------------------------


def test_garbage_call_feeds_error_back_as_requery(repo):
    backend = FauxBackend(
        script=[
            tool_call_response([("launch_missiles", {"target": "x"})]),
            tool_call_response([("read_file", {"wrong_key": "y"})]),
            tool_call_response([("read_file", {"path": "README.md"})]),
            text_response("recovered"),
        ]
    )
    result = _run_prepare(backend, repo)

    assert result.text == "recovered"
    assert result.requeries == 2  # unknown tool + malformed arguments
    # Each garbage call got an error result the model could react to.
    blob = [
        m["content"]
        for m in backend.calls[-1]["messages"]
        if m.get("role") == "tool"
    ]
    assert any("launch_missiles" in c and c.startswith("error:") for c in blob)
    assert any("wrong_key" not in c and "read_file" in c and "retry" in c for c in blob)


def test_fourth_garbage_call_autosubmits(repo):
    garbage = tool_call_response([("no_such_tool", {})])
    backend = FauxBackend(
        script=[garbage, garbage, garbage, garbage, text_response("gave up cleanly")]
    )
    result = _run_prepare(backend, repo)

    assert result.text == "gave up cleanly"
    assert result.requeries == 3  # three fed back; the fourth tripped autosubmit
    nudge = backend.calls[-1]["messages"][-1]
    assert nudge["role"] == "user"
    assert "requery limit (3) is exhausted" in nudge["content"]


def test_path_escape_is_a_hard_raise_not_a_requery(repo):
    backend = FauxBackend(
        script=[tool_call_response([("read_file", {"path": "../outside.txt"})])]
    )
    with pytest.raises(PathEscapesRoot):
        _run_prepare(backend, repo)


# --- bound 3: 2 attempts per item, then blocked (queue-owned; asserted here) ---


def test_two_failed_attempts_block_the_item(repo, db):
    conn, path = db
    _mk_item(conn, verify=("false",))
    script = lambda: [text_response("note"), text_response("did nothing")]  # noqa: E731

    assert loop.run_item(conn, path, ITEM, FauxBackend(script()), repo, now=NOW) == "ready"
    assert (
        loop.run_item(conn, path, ITEM, FauxBackend(script()), repo, now=NOW + 10)
        == "blocked"
    )
    state, kind = conn.execute(
        "SELECT state, block_kind FROM item WHERE id = ?", (ITEM,)
    ).fetchone()
    assert (state, kind) == ("blocked", "dependency")
    # A third attempt is refused at the door: blocked is not ready.
    with pytest.raises(loop.NotReady):
        loop.run_item(conn, path, ITEM, FauxBackend(script()), repo, now=NOW + 20)


# --- bound 4: ceil(1.5 × items) iterations per run -----------------------------


def test_iteration_budget_refuses_claim_when_exhausted(repo, db):
    conn, path = db
    _mk_item(conn)
    _mk_item(conn, "i_bbbbbbbbbbbb", ordinal=1)
    # Budget for 2 items is 3; burn all three iterations on prior attempts.
    with conn:
        for seq in range(3):
            conn.execute(
                "INSERT INTO attempt (id, item_id, seq, started_at, ended_at,"
                " outcome) VALUES (?, ?, ?, ?, ?, 'failed')",
                (queue.attempt_id(ITEM, seq), ITEM, seq, NOW - 100, NOW - 90),
            )

    with pytest.raises(bounds.IterationBudgetExhausted):
        loop.run_item(conn, path, ITEM, FauxBackend(script=[]), repo, now=NOW)

    # Refused at the door: nothing was claimed, no fourth attempt exists.
    (state,) = conn.execute("SELECT state FROM item WHERE id = ?", (ITEM,)).fetchone()
    assert state == "ready"
    (attempts,) = conn.execute("SELECT COUNT(*) FROM attempt").fetchone()
    assert attempts == 3


# --- bound 5: item cost cap aborts the item immediately ------------------------


def test_cost_cap_uses_absolute_below_five_samples(db):
    conn, _ = db
    for i in range(4):
        _seed_done_item(conn, f"i_done{i:07d}", i, 100.0)
    assert bounds.item_cost_cap(conn, RUN_ID) == bounds.DEFAULT_ABS_ITEM_COST_USD


def test_cost_cap_arms_at_three_times_median_from_five_samples(db):
    conn, _ = db
    for i, cost in enumerate([0.01, 0.02, 0.03, 0.04, 0.50]):
        _seed_done_item(conn, f"i_done{i:07d}", i, cost)
    assert bounds.item_cost_cap(conn, RUN_ID) == pytest.approx(3 * 0.03)


def test_zero_median_falls_back_to_absolute(db):
    conn, _ = db
    # Faux/subscription backends report $0 — a 3× cap of $0 would trip on
    # any metered token; §5 says dollars are then not the currency.
    for i in range(5):
        _seed_done_item(conn, f"i_done{i:07d}", i, 0.0)
    assert bounds.item_cost_cap(conn, RUN_ID) == bounds.DEFAULT_ABS_ITEM_COST_USD


def test_cost_cap_aborts_item_immediately_not_after_remaining_steps(repo, db):
    conn, path = db
    for i, cost in enumerate([0.01] * 5):
        _seed_done_item(conn, f"i_done{i:07d}", i, cost)
    _mk_item(conn, ordinal=5)
    # Cap is 3 × $0.01 = $0.03. PREPARE alone costs $0.05: the item must die
    # right there — the one-response script proves EXECUTE never ran.
    backend = FauxBackend(script=[text_response("pricey note", cost_usd=0.05)])

    state = loop.run_item(conn, path, ITEM, backend, repo, now=NOW)

    assert state == "ready"  # recorded failure #1; the breaker still applies
    assert len(backend.calls) == 1
    outcome, error = conn.execute(
        "SELECT outcome, error FROM attempt WHERE item_id = ?", (ITEM,)
    ).fetchone()
    assert outcome == "failed"
    assert "item cost cap tripped" in error
    assert not [e for e in read_events(path) if e["type"] == "verify.ran"]


def test_cost_accumulates_across_steps_before_tripping(repo, db):
    conn, path = db
    for i in range(5):
        _seed_done_item(conn, f"i_done{i:07d}", i, 0.01)
    _mk_item(conn, ordinal=5)
    # $0.02 + $0.02: neither step alone trips the $0.03 cap; together they do.
    backend = FauxBackend(
        script=[
            text_response("note", cost_usd=0.02),
            text_response("built", cost_usd=0.02),
        ]
    )
    state = loop.run_item(conn, path, ITEM, backend, repo, now=NOW)

    assert state == "ready"
    assert len(backend.calls) == 2  # aborted after EXECUTE, before verify
    assert not [e for e in read_events(path) if e["type"] == "verify.ran"]


# --- bound 6: transport retries are never item attempts ------------------------


def _happy_script():
    return [
        text_response("note"),
        tool_call_response([("write_file", {"path": "out.txt", "content": "built\n"})]),
        text_response("wrote out.txt"),
        text_response("summary"),
    ]


def test_rate_limit_retries_and_consumes_no_attempt(repo, db):
    conn, path = db
    _mk_item(conn)
    backend = FlakyBackend(FauxBackend(script=_happy_script()), failures=1)
    naps: list[float] = []

    state = loop.run_item(conn, path, ITEM, backend, repo, now=NOW, sleep=naps.append)

    assert state == "done"
    assert naps == [1.0]  # one backoff, no real sleeping in tests
    rows = conn.execute(
        "SELECT transport_retries FROM attempt WHERE item_id = ?", (ITEM,)
    ).fetchall()
    # One attempt row — the retry burned backoff time, not an attempt — and
    # the retry is counted separately on it (SCHEMA.md §1, SPEC.md §4).
    assert rows == [(1,)]
    retries = [e for e in read_events(path) if e["type"] == "transport.retry"]
    assert len(retries) == 1
    assert retries[0]["data"]["condition"] == "rate limit / transient 5xx"


def test_persistent_rate_limit_abandons_cleanly_after_bounded_retries(repo, db):
    conn, path = db
    _mk_item(conn)
    backend = FlakyBackend(FauxBackend(script=_happy_script()), failures=None)
    naps: list[float] = []

    state = loop.run_item(conn, path, ITEM, backend, repo, now=NOW, sleep=naps.append)

    # Bounded: MAX_TRANSPORT_RETRIES backoffs, then the attempt is abandoned
    # with the transport reason and the claim released (1b-8) — never a crash
    # with the claim held, and never N phantom attempt rows.
    assert state == "transport_exhausted"
    assert len(naps) == bounds.MAX_TRANSPORT_RETRIES
    assert naps == [min(2.0**n, 30.0) for n in range(bounds.MAX_TRANSPORT_RETRIES)]
    rows = conn.execute(
        "SELECT outcome, error FROM attempt WHERE item_id = ?", (ITEM,)
    ).fetchall()
    assert len(rows) == 1
    assert rows[0][0] == "abandoned"
    assert rows[0][1].startswith(loop.TRANSPORT_EXHAUSTED)
