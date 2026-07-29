"""Response ladder rungs 2–4 (1b-14, SPEC.md §4).

Rung 1 (rate limit / transient 5xx → bounded backoff) is 1a #14's work and is
pinned in test_bounds.py; here are the rungs above it, ``LoopExecutor``-only —
the delegate owns its own transport (§16):

- context overflow → condense (preserving §4's pinned set, which travels
  inside ``messages[0]``, the rendered payload) and retry exactly once;
- auth failure → rotate credential; none left → the item parks ``blocked``
  with the reason;
- repeated hard failure on one model → fall back to another and **record
  it** — a cheaper model silently finishing the run explains a lot of
  otherwise confusing output, so the swap must be in the event stream.

Defaults are behaviour-preserving: with no ``rotate``/``fallback`` configured,
every one of these conditions propagates exactly as before the ladder existed.
"""

from __future__ import annotations

import sqlite3
import subprocess
from typing import Any

import pytest

from build_harness import live_backend, loop
from build_harness.db import open_db
from build_harness.events import events_path, read_events
from build_harness.executor import LoopExecutor
from build_harness.faux_backend import FauxBackend, text_response, tool_call_response
from build_harness.loop import PinnedContext, assemble_payload
from build_harness.turn import (
    AuthFailure,
    ContextOverflow,
    RateLimited,
    TransientBackendError,
)

RUN_ID = "r_1234567890ab"
ITEM = "i_aaaaaaaaaaaa"
NOW = 1_753_747_200


def _pinned() -> PinnedContext:
    return PinnedContext(
        goal="build the thing",
        item_id=ITEM,
        statement="do it",
        state="running",
        verify_commands=("true",),
        blocked=(),
    )


class FaultyBackend:
    """Wrap a ``FauxBackend``; raise a scripted exception at given call
    indices instead of consuming a scripted response. Records every history
    it was handed, so tests can inspect what a retry actually sent."""

    def __init__(self, inner: FauxBackend, faults: dict[int, Exception]):
        self.inner = inner
        self.faults = dict(faults)
        self.calls = 0
        self.histories: list[list[dict[str, Any]]] = []

    def complete(self, messages, tools=None):
        index = self.calls
        self.calls += 1
        self.histories.append([dict(m) for m in messages])
        exc = self.faults.pop(index, None)
        if exc is not None:
            raise exc
        return self.inner.complete(messages, tools)


class AlwaysRaises:
    """A backend that raises the same exception on every ``complete``."""

    def __init__(self, exc: Exception):
        self.exc = exc
        self.calls = 0

    def complete(self, messages, tools=None):
        self.calls += 1
        raise self.exc


# --- the condense itself (rung 2's mechanism) --------------------------------


def _history(rounds: int) -> list[dict[str, Any]]:
    """A payload message followed by ``rounds`` assistant/tool pairs."""
    messages: list[dict[str, Any]] = [{"role": "user", "content": "payload: pinned"}]
    for index in range(rounds):
        messages.append({"role": "assistant", "content": f"call {index}"})
        messages.append({"role": "tool", "tool_call_id": f"c{index}", "content": "ok"})
    return messages


def test_condense_preserves_payload_and_recent_tail():
    messages = _history(rounds=6)  # 13 messages
    condensed, dropped = loop._condense_messages(messages, keep_recent=4)
    assert dropped == 8
    # The pinned set travels inside messages[0]; it survives verbatim.
    assert condensed[0] is messages[0]
    assert "condensed" in condensed[1]["content"]
    assert "8 earlier message(s)" in condensed[1]["content"]
    assert condensed[2:] == messages[9:]


def test_condense_never_orphans_a_tool_result():
    # keep_recent=3 would cut at a tool result whose tool_calls message is
    # dropped — the cut walks back to the assistant message instead, so the
    # retried request stays well-formed.
    messages = _history(rounds=6)
    condensed, dropped = loop._condense_messages(messages, keep_recent=3)
    assert dropped == 8
    assert condensed[2]["role"] == "assistant"
    assert condensed[2:] == messages[9:]


def test_condense_with_nothing_to_drop_reports_zero():
    messages = _history(rounds=1)  # 3 messages, all within the keep window
    condensed, dropped = loop._condense_messages(messages, keep_recent=8)
    assert dropped == 0
    assert condensed == messages


# --- rung 2: overflow → condense, retry once ---------------------------------


def _long_step_script(rounds: int) -> list:
    """EXECUTE-shaped: ``rounds`` reads to grow the history, then the note."""
    return [
        tool_call_response([("read_file", {"path": "README.md"})])
        for _ in range(rounds)
    ] + [text_response("done")]


def test_overflow_condenses_once_and_the_retry_succeeds(tmp_path):
    (tmp_path / "README.md").write_text("hello\n", encoding="utf-8")
    payload = assemble_payload("EXECUTE", _pinned(), carry="go")
    # Five tool rounds put 11 messages in history; the 6th send overflows.
    backend = FaultyBackend(
        FauxBackend(script=_long_step_script(5)), faults={5: ContextOverflow("too long")}
    )

    result = loop.run_step(payload, backend, tmp_path, model="faux-1")

    assert result.text == "done"
    assert result.transport_retries == 0  # rung 2 is not rung 1's counter
    assert [(r.condition, r.model_before, r.model_after) for r in result.ladder] == [
        ("context overflow", "faux-1", "faux-1")
    ]
    retried = backend.histories[-1]
    # Payload preserved, marker spliced, tail kept: 1 + 1 + CONDENSE_KEEP_RECENT.
    assert "## Goal" in retried[0]["content"]
    assert "condensed" in retried[1]["content"]
    assert len(retried) == 2 + loop.bounds.CONDENSE_KEEP_RECENT


def test_a_second_overflow_propagates_after_exactly_one_condense(tmp_path):
    (tmp_path / "README.md").write_text("hello\n", encoding="utf-8")
    payload = assemble_payload("EXECUTE", _pinned(), carry="go")
    backend = FaultyBackend(
        FauxBackend(script=_long_step_script(5)),
        faults={5: ContextOverflow("too long"), 6: ContextOverflow("still too long")},
    )

    with pytest.raises(ContextOverflow):
        loop.run_step(payload, backend, tmp_path, model="faux-1")

    # The failing send was the condensed one — and it was condensed once, not
    # shrunk again into a second silent retry.
    final = backend.histories[-1]
    markers = [m for m in final if "condensed" in str(m.get("content", ""))]
    assert len(markers) == 1


def test_overflow_that_condensing_cannot_shrink_propagates(tmp_path):
    # First send: one payload message, nothing to drop — retrying the same
    # prompt would deterministically overflow again, so it must not retry.
    payload = assemble_payload("EXECUTE", _pinned(), carry="go")
    backend = FaultyBackend(FauxBackend(script=[]), faults={0: ContextOverflow("huge")})

    with pytest.raises(ContextOverflow):
        loop.run_step(payload, backend, tmp_path, model="faux-1")
    assert backend.calls == 1


# --- rung 3: auth failure → rotate, else blocked -----------------------------


def test_auth_failure_rotates_to_the_next_credential(tmp_path):
    payload = assemble_payload("EXECUTE", _pinned(), carry="go")
    primary = AlwaysRaises(AuthFailure("credential rejected"))
    replacement = FauxBackend(script=[text_response("ok on the new key")])
    spares = [replacement]

    result = loop.run_step(
        payload,
        primary,
        tmp_path,
        model="faux-1",
        rotate=lambda: spares.pop() if spares else None,
    )

    assert result.text == "ok on the new key"
    assert [(r.condition, r.action) for r in result.ladder] == [
        ("auth failure", "rotated credential, retrying")
    ]


def test_auth_failure_with_rotations_exhausted_propagates(tmp_path):
    payload = assemble_payload("EXECUTE", _pinned(), carry="go")
    primary = AlwaysRaises(AuthFailure("credential rejected"))

    with pytest.raises(AuthFailure):
        loop.run_step(payload, primary, tmp_path, model="faux-1", rotate=lambda: None)
    with pytest.raises(AuthFailure):  # and identically with no rotator at all
        loop.run_step(payload, primary, tmp_path, model="faux-1")


# --- rung 4: repeated hard failure → fall back, recorded ---------------------


def test_repeated_hard_failure_falls_back_and_records_the_model_swap(tmp_path):
    payload = assemble_payload("EXECUTE", _pinned(), carry="go")
    primary = AlwaysRaises(RuntimeError("provider melted"))
    spare = FauxBackend(script=[text_response("saved by the spare", model="faux-2")])

    result = loop.run_step(
        payload,
        primary,
        tmp_path,
        model="faux-1",
        fallback=lambda: (spare, "faux-2"),
    )

    assert result.text == "saved by the spare"
    # "Repeated": the primary was retried once before the fallback fired.
    assert primary.calls == 2
    assert [(r.condition, r.model_before, r.model_after) for r in result.ladder] == [
        ("repeated hard failure", "faux-1", "faux-2")
    ]


def test_a_single_hard_failure_retries_the_same_model_without_falling_back(tmp_path):
    payload = assemble_payload("EXECUTE", _pinned(), carry="go")
    backend = FaultyBackend(
        FauxBackend(script=[text_response("recovered")]),
        faults={0: RuntimeError("one-off blip")},
    )

    result = loop.run_step(
        payload,
        backend,
        tmp_path,
        model="faux-1",
        fallback=lambda: (FauxBackend(script=[]), "faux-2"),
    )

    assert result.text == "recovered"
    assert backend.calls == 2
    assert result.ladder == ()


def test_hard_failure_without_a_fallback_propagates_as_before(tmp_path):
    payload = assemble_payload("EXECUTE", _pinned(), carry="go")
    primary = AlwaysRaises(RuntimeError("provider melted"))

    with pytest.raises(RuntimeError):
        loop.run_step(payload, primary, tmp_path, model="faux-1")
    # No fallback means no silent same-model retry either — one call, as today.
    assert primary.calls == 1


def test_a_hard_failure_on_the_fallback_itself_propagates(tmp_path):
    payload = assemble_payload("EXECUTE", _pinned(), carry="go")
    primary = AlwaysRaises(RuntimeError("primary melted"))
    spare = AlwaysRaises(RuntimeError("spare melted too"))

    with pytest.raises(RuntimeError, match="spare melted"):
        loop.run_step(
            payload, primary, tmp_path, model="faux-1", fallback=lambda: (spare, "faux-2")
        )
    assert spare.calls == 1  # the ladder has no rung below the fallback


# --- defaults: a healthy or merely rate-limited run is unchanged -------------


class FlakyBackend:
    """Raise ``TransientBackendError`` for the first ``failures`` calls."""

    def __init__(self, inner: FauxBackend, failures: int):
        self.inner = inner
        self.failures = failures
        self.calls = 0

    def complete(self, messages, tools=None):
        self.calls += 1
        if self.calls <= self.failures:
            raise TransientBackendError("weather")
        return self.inner.complete(messages, tools)


def test_defaults_regression_ladder_stays_empty(tmp_path):
    payload = assemble_payload("EXECUTE", _pinned(), carry="go")

    healthy = loop.run_step(
        payload, FauxBackend(script=[text_response("fine")]), tmp_path, model="faux-1"
    )
    assert (healthy.text, healthy.transport_retries, healthy.ladder) == ("fine", 0, ())

    naps: list[float] = []
    limited = loop.run_step(
        payload,
        FlakyBackend(FauxBackend(script=[text_response("fine")]), failures=1),
        tmp_path,
        model="faux-1",
        sleep=naps.append,
    )
    # Rung 1 still counts into the bare int; it never becomes a record.
    assert (limited.transport_retries, limited.ladder) == (1, ())
    assert naps == [1.0]


# --- through run_item: the park and the event --------------------------------


def _git(root, *args):
    return subprocess.run(
        ["git", "-C", str(root), *args], capture_output=True, text=True, check=True
    ).stdout


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-q")
    _git(root, "config", "user.name", "ladder-test")
    _git(root, "config", "user.email", "ladder-test@example.invalid")
    _git(root, "config", "commit.gpgsign", "false")
    (root / "README.md").write_text("hello repo\n", encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "initial")
    return root


@pytest.fixture
def db(tmp_path):
    conn = open_db(tmp_path / "state")
    with conn:
        conn.execute(
            "INSERT INTO run (id, prompt, mode, goal, disposition, backend, model,"
            " started_at) VALUES (?, 'p', 'closed', 'build the thing', 'create',"
            " 'faux', 'faux-1', ?)",
            (RUN_ID, NOW),
        )
    yield conn, events_path(tmp_path / "state")
    conn.close()


def _mk_item(conn: sqlite3.Connection):
    with conn:
        conn.execute(
            "INSERT INTO item (id, run_id, ordinal, statement, kind, owner, state,"
            " consecutive_failures, frozen, created_at)"
            " VALUES (?, ?, 0, 'do the item', 'build', 'agent', 'ready', 0, 0, ?)",
            (ITEM, RUN_ID, NOW),
        )
        conn.execute(
            "INSERT INTO verify_cmd (id, item_id, command, timeout_s)"
            " VALUES (?, ?, 'true', 60)",
            (f"v_{ITEM}_0", ITEM),
        )
        conn.execute("UPDATE item SET frozen = 1")


def test_auth_exhausted_parks_the_item_blocked_with_the_reason(repo, db):
    conn, path = db
    _mk_item(conn)
    executor = LoopExecutor(
        backend=AlwaysRaises(AuthFailure("key revoked")), model="faux-1"
    )

    state = loop.run_item(
        conn, path, ITEM, FauxBackend(script=[]), repo, now=NOW, executor=executor
    )

    assert state == "blocked"
    kind, reason, failures = conn.execute(
        "SELECT block_kind, block_reason, consecutive_failures FROM item WHERE id = ?",
        (ITEM,),
    ).fetchone()
    assert kind == "sticky"
    assert reason == "auth failure: key revoked"
    assert failures == 0  # a rejected credential is not the item's failure
    outcome, error = conn.execute(
        "SELECT outcome, error FROM attempt WHERE item_id = ?", (ITEM,)
    ).fetchone()
    assert (outcome, error) == ("abandoned", "auth failure: key revoked")
    raised = [e for e in read_events(path) if e["type"] == "blocked.raised"]
    assert len(raised) == 1
    assert "auth failure" in raised[0]["data"]["reason"]


def test_fallback_lands_in_the_event_stream_via_run_item(repo, db):
    conn, path = db
    _mk_item(conn)
    primary = FaultyBackend(
        FauxBackend(script=[text_response("execute note"), text_response("commit note")]),
        faults={0: RuntimeError("melted"), 1: RuntimeError("melted again")},
    )
    spare = FauxBackend(script=[text_response("prepare note", model="faux-2")])
    executor = LoopExecutor(
        backend=primary, model="faux-1", fallback=lambda: (spare, "faux-2")
    )

    state = loop.run_item(
        conn, path, ITEM, FauxBackend(script=[]), repo, now=NOW, executor=executor
    )

    assert state == "done"
    retries = [e for e in read_events(path) if e["type"] == "transport.retry"]
    assert [
        (e["data"]["condition"], e["data"]["model_before"], e["data"]["model_after"])
        for e in retries
    ] == [("repeated hard failure", "faux-1", "faux-2")]
    # Rung 4 never touches rung 1's counter (§4: counted separately).
    (transport_retries,) = conn.execute(
        "SELECT transport_retries FROM attempt WHERE item_id = ?", (ITEM,)
    ).fetchone()
    assert transport_retries == 0


# --- the live adapter's mapping (thin, classify-only) ------------------------


class FakeProviderError(Exception):
    def __init__(self, message: str, status_code: int | None = None):
        super().__init__(message)
        if status_code is not None:
            self.status_code = status_code


@pytest.mark.parametrize(
    ("exc", "expected"),
    [
        (FakeProviderError("unauthorized", 401), AuthFailure),
        (FakeProviderError("forbidden", 403), AuthFailure),
        (FakeProviderError("slow down", 429), RateLimited),
        (FakeProviderError("payload too large", 413), ContextOverflow),
        (FakeProviderError("prompt is too long: 250000 tokens", 400), ContextOverflow),
        (FakeProviderError("input exceeds the context window", 400), ContextOverflow),
        (FakeProviderError("internal error", 500), TransientBackendError),
        (FakeProviderError("overloaded", 529), TransientBackendError),
    ],
)
def test_map_error_classifies_provider_errors(exc, expected):
    # Exact type, not isinstance: a 429 must be the nameable RateLimited
    # flavor, and a 5xx must be the plain transient class.
    assert type(live_backend._map_error(exc)) is expected


def test_map_error_leaves_unrecognized_errors_alone():
    assert live_backend._map_error(FakeProviderError("bad request", 404)) is None
    assert live_backend._map_error(ValueError("not a provider error")) is None


class _StubClient:
    """Quacks like ``client.messages.create`` and always raises."""

    def __init__(self, exc: Exception):
        self.exc = exc
        self.messages = self

    def create(self, **kwargs):
        raise self.exc


def test_live_complete_raises_mapped_types_and_reraises_the_rest():
    backend = live_backend.LiveBackend()
    backend._client = _StubClient(FakeProviderError("unauthorized", 401))
    with pytest.raises(AuthFailure):
        backend.complete([{"role": "user", "content": "hi"}])

    backend._client = _StubClient(ValueError("adapter bug"))
    with pytest.raises(ValueError):  # unmapped: propagates untouched (rung 4's class)
        backend.complete([{"role": "user", "content": "hi"}])
