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

from plimsoll import bounds, loop, queue
from plimsoll.db import open_db
from plimsoll.events import append_event, events_path, read_events
from plimsoll.faux_backend import FauxBackend, text_response, tool_call_response
from plimsoll.loop import PathEscapesRoot, PinnedContext, assemble_payload
from plimsoll.turn import TransientBackendError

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


def _set_backend(conn, backend: str, executor: str = "loop"):
    """Point the run row at another transport (SPEC.md §5's currency question).

    ``backend`` and ``executor`` are set together and independently on purpose:
    the tests below use the combinations to prove the split is read off the
    former, not the latter.
    """
    with conn:
        conn.execute(
            "UPDATE run SET backend = ?, executor = ? WHERE id = ?",
            (backend, executor, RUN_ID),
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

    # Parked, not retried: the next attempt would run the same item the same
    # way into the same cap (see the sticky tests below).
    assert state == "blocked"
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

    assert state == "blocked"
    assert len(backend.calls) == 2  # aborted after EXECUTE, before verify
    assert not [e for e in read_events(path) if e["type"] == "verify.ran"]


# --- bound 5b: the ceiling's unit follows the backend (SPEC.md §5) -------------

CLI_BACKENDS = ("claude-cli", "codex", "gemini-cli")


def _ceiling(backend: str, cost_usd: float | None):
    return bounds.ItemCeiling(
        backend=backend,
        cost_usd=cost_usd,
        wall_clock_s=bounds.MAX_ITEM_WALL_CLOCK_S,
    )


def _priced_script(prepare_usd: float, execute_usd: float):
    """The happy four-response script with dollars on PREPARE and EXECUTE."""
    return [
        text_response("note", cost_usd=prepare_usd),
        tool_call_response([("write_file", {"path": "out.txt", "content": "built\n"})]),
        text_response("wrote out.txt", cost_usd=execute_usd),
        text_response("summary", cost_usd=0.0),
    ]


# The production figure: item #3 of an open delegate run aborted twice on
# "$5.6359 spent > $5.0000 cap" — notional dollars from `claude -p`, on a
# subscription that was billed nothing for either attempt.
PROD_PREPARE_USD = 2.0
PROD_EXECUTE_USD = 3.6359
PROD_SPENT_USD = PROD_PREPARE_USD + PROD_EXECUTE_USD  # 5.6359


class _JumpingClock:
    """A live clock that leaps forward after its first read.

    ``run_item`` takes the item's wall-clock zero from its first read and every
    later elapsed measurement from a later one, so this is the smallest thing
    that can present a wedged item to the bound without a test sleeping.
    """

    def __init__(self, jump_s: int):
        self.jump_s = jump_s
        self.reads = 0

    def __call__(self) -> int:
        self.reads += 1
        return NOW + (0 if self.reads == 1 else self.jump_s)


def test_cli_backends_are_subscription_and_everything_else_is_metered():
    assert not any(bounds.is_metered(b) for b in CLI_BACKENDS)
    # Negative control: the check must not answer "subscription" to everything.
    # 'api' is §5's metered row, and an id the list does not know fails closed
    # on spend rather than losing its dollar cap silently.
    assert bounds.is_metered("api")
    assert bounds.is_metered("faux")
    assert bounds.is_metered(None)


def test_ceiling_is_dollars_on_the_metered_api(db):
    conn, _ = db
    _set_backend(conn, "api")
    for i, cost in enumerate([0.01, 0.02, 0.03, 0.04, 0.50]):
        _seed_done_item(conn, f"i_done{i:07d}", i, cost)

    ceiling = bounds.item_ceiling(conn, RUN_ID)
    # The metered path is untouched: 3× median, armed at five samples.
    assert ceiling.metered
    assert ceiling.cost_usd == pytest.approx(3 * 0.03)
    assert ceiling.wall_clock_s == bounds.MAX_ITEM_WALL_CLOCK_S


def test_ceiling_drops_dollars_on_a_subscription_backend(db):
    conn, _ = db
    for i, cost in enumerate([0.01, 0.02, 0.03, 0.04, 0.50]):
        _seed_done_item(conn, f"i_done{i:07d}", i, cost)
    for backend in CLI_BACKENDS:
        _set_backend(conn, backend, "delegate")
        ceiling = bounds.item_ceiling(conn, RUN_ID)
        # No threshold at all, rather than a large one: there is nothing left
        # for a notional figure to trip (§5).
        assert (ceiling.cost_usd, ceiling.metered) == (None, False)
        assert ceiling.wall_clock_s == bounds.MAX_ITEM_WALL_CLOCK_S


def test_currency_is_decided_by_backend_not_executor(db):
    conn, _ = db
    # A delegate executor over the metered API keeps its dollar cap...
    _set_backend(conn, "api", "delegate")
    assert bounds.item_ceiling(conn, RUN_ID).cost_usd == bounds.DEFAULT_ABS_ITEM_COST_USD
    # ...and the harness's own loop over a subscription CLI does not have one.
    _set_backend(conn, "claude-cli", "loop")
    assert bounds.item_ceiling(conn, RUN_ID).cost_usd is None


def test_subscription_ceiling_ignores_notional_dollars():
    ceiling = _ceiling("claude-cli", None)
    assert ceiling.trip_reason(spent_usd=PROD_SPENT_USD, elapsed_s=600) is None
    # Negative control: the ceiling is not simply switched off — it still
    # trips, in the unit §5 says it charges in.
    wedged = ceiling.trip_reason(
        spent_usd=PROD_SPENT_USD, elapsed_s=bounds.MAX_ITEM_WALL_CLOCK_S + 1
    )
    assert "wall-clock cap tripped" in wedged


def test_metered_ceiling_still_trips_on_the_same_dollars():
    ceiling = _ceiling("api", bounds.DEFAULT_ABS_ITEM_COST_USD)
    reason = ceiling.trip_reason(spent_usd=PROD_SPENT_USD, elapsed_s=600)
    assert reason is not None
    assert "$5.6359 spent > $5.0000 cap" in reason
    # Negative control: a cent under the cap is not a trip.
    assert ceiling.trip_reason(spent_usd=4.9999, elapsed_s=600) is None


def test_wall_clock_bound_is_a_backstop_not_a_tight_budget():
    assert bounds.MAX_ITEM_WALL_CLOCK_S == 4 * 60 * 60
    ceiling = _ceiling("claude-cli", None)
    # Negative control first: an item that ran for most of the bound is a slow
    # item, not a wedged one, and §5 leaves slow to stall detection (§3).
    assert ceiling.trip_reason(spent_usd=0.0, elapsed_s=bounds.MAX_ITEM_WALL_CLOCK_S) is None
    assert ceiling.trip_reason(spent_usd=0.0, elapsed_s=bounds.MAX_ITEM_WALL_CLOCK_S + 1)


def test_delegate_claude_cli_item_is_not_aborted_for_notional_dollars(repo, db):
    """The production regression, end to end: executor='delegate',
    backend='claude-cli', $5.6359 of notional cost on one item."""
    conn, path = db
    _set_backend(conn, "claude-cli", "delegate")
    _mk_item(conn)
    backend = FauxBackend(script=_priced_script(PROD_PREPARE_USD, PROD_EXECUTE_USD))

    state = loop.run_item(conn, path, ITEM, backend, repo, now=NOW)

    assert state == "done"
    assert len(backend.calls) == 4  # nothing aborted; all three steps ran
    assert not [e for e in read_events(path) if e["type"] == "blocked.raised"]


def test_same_spend_on_the_metered_api_still_aborts(repo, db):
    """Negative control for the test above: identical script and identical
    dollars, on the backend where the dollars are real."""
    conn, path = db
    _set_backend(conn, "api")
    _mk_item(conn)
    backend = FauxBackend(script=_priced_script(PROD_PREPARE_USD, PROD_EXECUTE_USD))

    state = loop.run_item(conn, path, ITEM, backend, repo, now=NOW)

    assert state == "blocked"
    (error,) = conn.execute(
        "SELECT error FROM attempt WHERE item_id = ?", (ITEM,)
    ).fetchone()
    assert "$5.6359 spent > $5.0000 cap" in error


# --- the abort is a park, not a retryable failure ------------------------------


def test_cost_cap_abort_parks_sticky_and_is_never_retried(repo, db):
    conn, path = db
    _set_backend(conn, "api")
    _mk_item(conn)
    backend = FauxBackend(script=_priced_script(PROD_PREPARE_USD, PROD_EXECUTE_USD))

    assert loop.run_item(conn, path, ITEM, backend, repo, now=NOW) == "blocked"

    state, kind, failures = conn.execute(
        "SELECT state, block_kind, consecutive_failures FROM item WHERE id = ?",
        (ITEM,),
    ).fetchone()
    assert (state, kind) == ("blocked", "sticky")
    # No attempt consumed on the way to a park a retry could never clear.
    assert failures == 0
    (attempts,) = conn.execute(
        "SELECT COUNT(*) FROM attempt WHERE item_id = ?", (ITEM,)
    ).fetchone()
    assert attempts == 1
    raised = [e for e in read_events(path) if e["type"] == "blocked.raised"]
    assert raised[-1]["data"]["block_kind"] == "sticky"
    assert "item cost cap tripped" in raised[-1]["data"]["reason"]
    # The production defect itself: the identical retry is refused at the door.
    with pytest.raises(loop.NotReady):
        loop.run_item(
            conn,
            path,
            ITEM,
            FauxBackend(script=_priced_script(PROD_PREPARE_USD, PROD_EXECUTE_USD)),
            repo,
            now=NOW + 10,
        )


def test_an_ordinary_failure_is_still_retried(repo, db):
    """Negative control for the sticky park: the §3 breaker still owns every
    failure a retry could plausibly fix. A failed verify is one of those."""
    conn, path = db
    _set_backend(conn, "api")
    _mk_item(conn, verify=("false",))
    backend = FauxBackend(script=[text_response("note"), text_response("did nothing")])

    assert loop.run_item(conn, path, ITEM, backend, repo, now=NOW) == "ready"

    state, kind, failures = conn.execute(
        "SELECT state, block_kind, consecutive_failures FROM item WHERE id = ?",
        (ITEM,),
    ).fetchone()
    assert (state, kind, failures) == ("ready", None, 1)


def test_wall_clock_cap_aborts_a_wedged_subscription_item(repo, db):
    conn, path = db
    _set_backend(conn, "claude-cli", "delegate")
    _mk_item(conn)
    backend = FauxBackend(script=_happy_script())
    clock = _JumpingClock(bounds.MAX_ITEM_WALL_CLOCK_S + 1)

    state = loop.run_item(conn, path, ITEM, backend, repo, now=NOW, clock=clock)

    assert state == "blocked"
    assert len(backend.calls) == 1  # aborted after PREPARE, like the cost cap
    (kind,) = conn.execute(
        "SELECT block_kind FROM item WHERE id = ?", (ITEM,)
    ).fetchone()
    (error,) = conn.execute(
        "SELECT error FROM attempt WHERE item_id = ?", (ITEM,)
    ).fetchone()
    assert kind == "sticky"
    assert "item wall-clock cap tripped" in error
    assert "claude-cli" in error
    assert not [e for e in read_events(path) if e["type"] == "verify.ran"]


def test_wall_clock_cap_leaves_a_normal_subscription_item_alone(repo, db):
    """Negative control: the same run, the same clock mechanism, a step
    boundary a minute later instead of four hours."""
    conn, path = db
    _set_backend(conn, "claude-cli", "delegate")
    _mk_item(conn)
    backend = FauxBackend(script=_happy_script())
    clock = _JumpingClock(60)

    state = loop.run_item(conn, path, ITEM, backend, repo, now=NOW, clock=clock)

    assert state == "done"
    assert clock.reads > 1  # the clock really was consulted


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


# --- the run ceiling: §5's second level, which alerts and never stops ---------
#
# The item cap above aborts an item. This one cannot stop anything: the
# arithmetic lives here, the single `ceiling.alert` write is
# `lifecycle.check_run_ceiling`, and these cases pin the unit rule and the
# multiple counter that decide when it fires.


def _ceiling_db(tmp_path, *, backend="faux", unit=None, value=None, started_at=NOW):
    """A run row with (or deliberately without) a ceiling on it."""
    conn = open_db(tmp_path / "ceiling-state")
    with conn:
        conn.execute(
            "INSERT INTO run (id, prompt, mode, goal, disposition, backend, model,"
            " preset, started_at, ceiling_unit, ceiling_value) VALUES (?, 'p',"
            " 'open', 'build the thing', 'create', ?, 'faux-1', 'full', ?, ?, ?)",
            (RUN_ID, backend, started_at, unit, value),
        )
    return conn


def _attempt(conn, seq: int, cost_usd: float | None):
    with conn:
        conn.execute(
            "INSERT INTO attempt (id, item_id, seq, started_at, cost_usd)"
            " VALUES (?, ?, ?, ?, ?)",
            (f"at_{seq}", ITEM, seq, NOW, cost_usd),
        )


def _growth_turn(conn, root, round_: int, cost_usd: float | None, *, grew: bool = False):
    """A `growth.turn` event (schema v23) the way `plan.consider_growth`
    writes one, without going through the whole loop: `bounds.run_spend_usd`
    reads the event stream directly and does not care who wrote to it."""
    append_event(
        conn,
        # The table write is what run_spend_usd reads, but append_event
        # writes the file too, so the root must be a real directory
        # (":memory:" here left a literal `:memory:/` dir in the checkout).
        events_path(root),
        RUN_ID,
        "growth.turn",
        data={
            "round": round_,
            "cost_usd": cost_usd,
            "model": "faux-1",
            "grew": grew,
            "reason": None if grew else "the planner declined",
        },
    )


def test_run_ceiling_unit_is_usd_on_a_metered_backend(tmp_path):
    """SPEC.md §5's table, read through the one authority on the currency."""
    assert bounds.ceiling_units_for("api") == ("usd",)
    # The accept case: a matching unit passes silently. Without it, a
    # check_ceiling_unit that refused everything would pass every refusal test.
    assert bounds.check_ceiling_unit("usd", "api") is None
    with pytest.raises(bounds.CeilingUnitMismatch):
        bounds.check_ceiling_unit("hours", "api")


def test_run_ceiling_unit_is_hours_or_iterations_on_a_subscription_backend():
    for backend in CLI_BACKENDS:
        assert bounds.ceiling_units_for(backend) == ("hours", "iterations")
        assert bounds.check_ceiling_unit("hours", backend) is None
        assert bounds.check_ceiling_unit("iterations", backend) is None


def test_ceiling_unit_mismatch_names_both_the_supplied_and_the_backend_unit():
    """The refusal has to be actionable: which unit was asked for, and which
    one this backend charges in. A bare 'invalid' leaves the operator to read
    §5's table to find out what to type instead."""
    with pytest.raises(bounds.CeilingUnitMismatch) as exc:
        bounds.check_ceiling_unit("usd", "claude-cli")
    message = str(exc.value)
    assert "'usd'" in message
    assert "'claude-cli'" in message
    assert "'hours'" in message and "'iterations'" in message


def test_an_unknown_ceiling_unit_is_refused_before_the_backend_is_consulted():
    """Not in SCHEMA.md §1's CHECK, so it cannot reach the column — and it is
    refused on both kinds of backend, never accepted by the one whose list it
    happens not to be in."""
    for backend in ("api", "claude-cli"):
        with pytest.raises(bounds.CeilingUnitMismatch) as exc:
            bounds.check_ceiling_unit("euros", backend)
        assert "euros" in str(exc.value)


def test_ceiling_multiple_counts_each_whole_multiple_reached():
    ceiling = bounds.RunCeiling(unit="usd", value=50.0)
    assert ceiling.multiple_reached(50.0) == 1
    assert ceiling.multiple_reached(99.99) == 1
    assert ceiling.multiple_reached(100.0) == 2
    # A jump of two multiples in one step reports the highest reached, not two
    # separate crossings: this run's recorded assumption.
    assert ceiling.multiple_reached(160.0) == 3


def test_no_ceiling_multiple_below_the_first_multiple():
    """The negative control for every alert below: nothing has been reached."""
    ceiling = bounds.RunCeiling(unit="hours", value=2.0)
    assert ceiling.multiple_reached(0.0) == 0
    assert ceiling.multiple_reached(1.999) == 0


def test_ceiling_multiple_is_not_lost_to_float_division():
    """0.3 / 0.1 is 2.9999999999999996 in binary floating point. Without the
    epsilon the third multiple of a 0.1 ceiling would never be announced."""
    ceiling = bounds.RunCeiling(unit="usd", value=0.1)
    assert ceiling.multiple_reached(0.1 + 0.1 + 0.1) == 3


def test_usd_ceiling_multiple_is_zero_when_every_recorded_cost_is_null(tmp_path):
    """SCHEMA.md §1 makes cost_usd nullable and `progress` renders NULL as
    UNMETERED. A run of NULLs has not spent zero — it has recorded nothing —
    so a dollar ceiling over it must stay silent rather than alert at $0."""
    conn = _ceiling_db(tmp_path, unit="usd", value=10.0)
    _mk_item(conn)
    _attempt(conn, 0, None)
    _attempt(conn, 1, None)
    try:
        assert bounds.run_spend_usd(conn, RUN_ID) is None
        ceiling = bounds.run_ceiling(conn, RUN_ID)
        assert ceiling.multiple_reached(bounds.ceiling_observed(
            conn, RUN_ID, "usd", now=NOW
        )) == 0
    finally:
        conn.close()


def test_growth_turn_cost_is_added_to_attempt_spend(tmp_path):
    """A billed growth round used to vanish from `bounds.run_spend_usd`
    entirely (schema v23, `plimsoll/plan.py::consider_growth`). It is now
    read back from the `growth.turn` event stream and summed alongside
    `attempt.cost_usd`, not kept apart in a second number."""
    conn = _ceiling_db(tmp_path, unit="usd", value=10.0)
    _mk_item(conn)
    _attempt(conn, 0, 1.25)
    try:
        _growth_turn(conn, tmp_path, 1, 0.30)
        assert bounds.run_spend_usd(conn, RUN_ID) == pytest.approx(1.55)
    finally:
        conn.close()


def test_growth_turn_cost_counts_even_with_no_attempts_at_all(tmp_path):
    """Not "nothing spent": a run can grow before any item ships an attempt,
    e.g. a preamble-adjacent growth round, and that spend must still surface."""
    conn = _ceiling_db(tmp_path, unit="usd", value=10.0)
    try:
        _growth_turn(conn, tmp_path, 1, 0.40)
        assert bounds.run_spend_usd(conn, RUN_ID) == pytest.approx(0.40)
    finally:
        conn.close()


def test_an_unmetered_growth_turn_does_not_turn_null_into_zero(tmp_path):
    """Negative control for the test above: `None` still means "nothing
    metered anywhere," not "zero, because a growth round happened."""
    conn = _ceiling_db(tmp_path, unit="usd", value=10.0)
    _mk_item(conn)
    _attempt(conn, 0, None)
    try:
        _growth_turn(conn, tmp_path, 1, None)
        assert bounds.run_spend_usd(conn, RUN_ID) is None
    finally:
        conn.close()


def test_the_dollar_ceiling_sees_growth_spend_too(tmp_path):
    """The whole point of schema v23: SPEC.md §5's ceiling used to be silent
    about growth-turn spend. `ceiling_observed` is the read `lifecycle`'s
    `check_run_ceiling` actually uses."""
    conn = _ceiling_db(tmp_path, unit="usd", value=1.0)
    _mk_item(conn)
    _attempt(conn, 0, 0.60)
    try:
        _growth_turn(conn, tmp_path, 1, 0.60)
        observed = bounds.ceiling_observed(conn, RUN_ID, "usd", now=NOW)
        assert observed == pytest.approx(1.20)
        ceiling = bounds.run_ceiling(conn, RUN_ID)
        assert ceiling.multiple_reached(observed) == 1
    finally:
        conn.close()


def test_ceiling_observed_counts_usd_hours_and_iterations_in_their_own_units(tmp_path):
    conn = _ceiling_db(tmp_path, unit="iterations", value=2.0, started_at=NOW)
    _mk_item(conn)
    _attempt(conn, 0, 1.25)
    _attempt(conn, 1, 2.75)
    try:
        assert bounds.ceiling_observed(conn, RUN_ID, "usd", now=NOW) == 4.0
        assert bounds.ceiling_observed(conn, RUN_ID, "iterations", now=NOW) == 2.0
        # Wall-clock reads the caller's live clock against the run row, which
        # is why `now` is a parameter and never the run's frozen timestamp.
        assert bounds.ceiling_observed(
            conn, RUN_ID, "hours", now=NOW + 5400
        ) == pytest.approx(1.5)
    finally:
        conn.close()


def test_no_default_run_ceiling_when_the_operator_named_neither_flag(tmp_path):
    """Both columns NULL is the whole of "no default": None, not $50, and not
    a ceiling of zero that every run is already past."""
    conn = _ceiling_db(tmp_path)
    try:
        assert bounds.run_ceiling(conn, RUN_ID) is None
    finally:
        conn.close()


def test_half_a_run_ceiling_is_no_ceiling_at_all_no_default(tmp_path):
    """A value with no unit cannot be counted in anything. The CLI refuses this
    pair outright; the reader must not invent a unit for a row that has one."""
    conn = _ceiling_db(tmp_path, value=10.0)
    try:
        assert bounds.run_ceiling(conn, RUN_ID) is None
    finally:
        conn.close()
