"""Price-table honesty (core-plan-1b 1b-15, SPEC.md §12).

`live_backend.PRICES_PER_MTOK` covers a handful of models; a run on any other
used to report $0 — the hardcoded-price anti-pattern §12 calls out. The
contract now: usage comes from the response, cost from the backend, and a
model the backend cannot price yields ``cost_usd=None`` plus a
``pricing.unknown_model`` event — NULL in the attempt row, never a silent
zero. Purely unmetered paths (CLI/delegate) stay NULL with *no* event: only a
metering backend that missed its table announces a gap.
"""

from __future__ import annotations

import sqlite3
import subprocess
from types import SimpleNamespace

import pytest

from build_harness import loop
from build_harness.db import _MIGRATIONS, EVENT_TYPES, SCHEMA_VERSION, db_path, open_db
from build_harness.events import events_path, read_events
from build_harness.executor import DelegateExecutor
from build_harness.faux_backend import FauxBackend, text_response, tool_call_response
from build_harness.live_backend import PRICES_PER_MTOK, _response_from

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
    _git(root, "config", "user.name", "pricing-test")
    _git(root, "config", "user.email", "pricing-test@example.invalid")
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


def _mk_item(conn: sqlite3.Connection):
    with conn:
        conn.execute(
            "INSERT INTO item (id, run_id, ordinal, statement, kind, owner, state,"
            " consecutive_failures, frozen, created_at)"
            " VALUES (?, ?, 0, ?, 'build', 'agent', 'ready', 0, 0, ?)",
            (ITEM, RUN_ID, f"do {ITEM}", NOW),
        )
        conn.execute(
            "INSERT INTO verify_cmd (id, item_id, command, timeout_s)"
            " VALUES (?, ?, 'test -f out.txt', 60)",
            (f"v_{ITEM}_0", ITEM),
        )


def _raw_reply(input_tokens: int = 10, output_tokens: int = 2):
    return SimpleNamespace(
        content=[SimpleNamespace(type="text", text="hi")],
        stop_reason="end_turn",
        usage=SimpleNamespace(input_tokens=input_tokens, output_tokens=output_tokens),
    )


def _attempt_cost_row(conn):
    (cost,) = conn.execute(
        "SELECT cost_usd FROM attempt WHERE item_id = ?", (ITEM,)
    ).fetchone()
    return cost


def _pricing_events(path):
    return [e for e in read_events(path) if e["type"] == "pricing.unknown_model"]


# --- backend mapping: the price lookup itself ---------------------------------


def test_unknown_model_maps_to_none_and_marker_never_zero():
    response = _response_from(_raw_reply(), "claude-nova-9")
    assert response.usage.cost_usd is None
    assert response.usage.cost_usd != 0.0  # the verify's "never a silent zero"
    assert response.usage.unpriced_model is True


def test_known_model_math_is_unchanged():
    response = _response_from(_raw_reply(input_tokens=100, output_tokens=50), "claude-haiku-4-5")
    in_price, out_price = PRICES_PER_MTOK["claude-haiku-4-5"]
    assert response.usage.cost_usd == (100 * in_price + 50 * out_price) / 1_000_000
    assert response.usage.unpriced_model is False


# --- loop level: NULL in the attempt row, event in the stream ------------------


def _script(**usage_over):
    """The happy 4-step script with per-response usage overrides applied."""
    return [
        text_response("note", **usage_over),
        tool_call_response(
            [("write_file", {"path": "out.txt", "content": "built\n"})], **usage_over
        ),
        text_response("wrote out.txt", **usage_over),
        text_response("summary", **usage_over),
    ]


def test_unpriced_model_yields_null_cost_and_one_event_per_model(repo, db):
    conn, path = db
    _mk_item(conn)
    backend = FauxBackend(
        script=_script(model="claude-nova-9", cost_usd=None, unpriced_model=True)
    )
    state = loop.run_item(conn, path, ITEM, backend, repo, now=NOW)

    assert state == "done"
    assert _attempt_cost_row(conn) is None  # NULL, not 0.0
    events = _pricing_events(path)
    # 4 responses over 3 steps, one model: one event per step it appeared in,
    # never one per usage — EXECUTE's two responses collapse to one event.
    assert len(events) == 3
    assert all(e["data"]["model"] == "claude-nova-9" for e in events)
    execute_event = events[1]
    assert execute_event["data"]["prompt_tokens"] == 20  # two 10-token usages summed
    assert execute_event["data"]["completion_tokens"] == 10


def test_unmetered_cli_path_stays_null_with_no_event(repo, db):
    conn, path = db
    _mk_item(conn)
    # cost None but no marker: a backend that never meters (CLI/delegate).
    backend = FauxBackend(script=_script(cost_usd=None))
    state = loop.run_item(conn, path, ITEM, backend, repo, now=NOW)

    assert state == "done"
    assert _attempt_cost_row(conn) is None
    assert _pricing_events(path) == []


def test_mixed_priced_and_unpriced_usages_sum_the_known(repo, db):
    conn, path = db
    _mk_item(conn)
    # A rung-4-style mix: PREPARE metered, the rest unpriced. The attempt's
    # cost is the metered floor of real spend, not NULL and not the mix's sum.
    backend = FauxBackend(
        script=[
            text_response("note", cost_usd=0.02),
            tool_call_response(
                [("write_file", {"path": "out.txt", "content": "built\n"})],
                model="claude-nova-9",
                cost_usd=None,
                unpriced_model=True,
            ),
            text_response(
                "wrote out.txt", model="claude-nova-9", cost_usd=None, unpriced_model=True
            ),
            text_response(
                "summary", model="claude-nova-9", cost_usd=None, unpriced_model=True
            ),
        ]
    )
    state = loop.run_item(conn, path, ITEM, backend, repo, now=NOW)

    assert state == "done"
    assert _attempt_cost_row(conn) == pytest.approx(0.02)


def test_none_costs_do_not_trip_the_cost_cap(repo, db):
    conn, path = db
    # Five $0.01 samples arm a 3×median cap of $0.03; four unmetered steps
    # must not trip it — None counts zero toward a dollar cap (bounds.py's
    # IS NOT NULL rule), because unmetered spend cannot be metered.
    for i in range(5):
        with conn:
            conn.execute(
                "INSERT INTO item (id, run_id, ordinal, statement, kind, owner,"
                " state, consecutive_failures, frozen, created_at)"
                " VALUES (?, ?, ?, ?, 'build', 'agent', 'done', 0, 0, ?)",
                (f"i_done{i:07d}", RUN_ID, i + 1, f"did {i}", NOW),
            )
            conn.execute(
                "INSERT INTO attempt (id, item_id, seq, started_at, ended_at,"
                " outcome, cost_usd) VALUES (?, ?, 0, ?, ?, 'ok', 0.01)",
                (f"a_done{i:07d}", f"i_done{i:07d}", NOW - 100, NOW - 50),
            )
    _mk_item(conn)
    backend = FauxBackend(script=_script(cost_usd=None))
    state = loop.run_item(conn, path, ITEM, backend, repo, now=NOW)

    assert state == "done"
    outcome = conn.execute(
        "SELECT outcome FROM attempt WHERE item_id = ?", (ITEM,)
    ).fetchone()[0]
    assert outcome == "ok"


# --- delegate report mapping ---------------------------------------------------


def test_delegate_missing_cost_maps_to_none():
    usage = DelegateExecutor._usage({"usage": {"output_tokens": 5}})
    assert usage.cost_usd is None


def test_delegate_reported_zero_cost_is_kept():
    # An explicit figure from the delegate — even $0 — is reported, not absent.
    usage = DelegateExecutor._usage({"usage": {}, "total_cost_usd": 0.0})
    assert usage.cost_usd == 0.0


# --- schema v8: the event-table CHECK admits the new type ----------------------


def test_v7_db_rebuilt_to_admit_pricing_event(tmp_path):
    # A database created by pre-1b-15 code carries an event-table CHECK that
    # predates pricing.unknown_model; without the v8 rebuild its first
    # price-gap event dies on that CHECK. _MIGRATIONS[2] embeds the *current*
    # registry, so replaying migrations cannot reproduce the old table —
    # narrow the CHECK by hand to simulate it faithfully.
    path = db_path(tmp_path)
    path.parent.mkdir(parents=True)
    conn = sqlite3.connect(path)
    for version in range(1, 8):
        conn.executescript(_MIGRATIONS[version])
    old_types = ", ".join(f"'{t}'" for t in EVENT_TYPES if t != "pricing.unknown_model")
    conn.executescript(
        f"""
        DROP TABLE event;
        CREATE TABLE event (
          run_id  TEXT NOT NULL REFERENCES run(id),
          seq     INTEGER NOT NULL,
          ts      TEXT NOT NULL,
          type    TEXT NOT NULL CHECK (type IN ({old_types})),
          item_id TEXT,
          data    TEXT NOT NULL DEFAULT '{{}}',
          PRIMARY KEY (run_id, seq)
        );
        """
    )
    conn.execute(
        "INSERT INTO run (id, prompt, mode, goal, disposition, backend, model,"
        " started_at) VALUES (?, 'p', 'closed', 'g', 'create', 'faux', 'faux-1', 0)",
        (RUN_ID,),
    )
    conn.execute(
        "INSERT INTO event (run_id, seq, ts, type) VALUES"
        " (?, 0, '2026-07-29T00:00:00.000Z', 'loop.heartbeat')",
        (RUN_ID,),
    )
    with pytest.raises(sqlite3.IntegrityError):  # the old CHECK really rejects it
        conn.execute(
            "INSERT INTO event (run_id, seq, ts, type) VALUES"
            " (?, 1, '2026-07-29T00:00:00.000Z', 'pricing.unknown_model')",
            (RUN_ID,),
        )
    conn.execute("PRAGMA user_version = 7")
    conn.commit()
    conn.close()

    conn = open_db(tmp_path)
    assert conn.execute("PRAGMA user_version").fetchone() == (SCHEMA_VERSION,)
    # the pre-existing row survived the rebuild; the new type is now admitted.
    (count,) = conn.execute("SELECT COUNT(*) FROM event").fetchone()
    assert count == 1
    with conn:
        conn.execute(
            "INSERT INTO event (run_id, seq, ts, type) VALUES"
            " (?, 1, '2026-07-29T00:00:00.000Z', 'pricing.unknown_model')",
            (RUN_ID,),
        )
    conn.close()
