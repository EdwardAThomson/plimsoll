"""Frontier growth (core-plan #20): open runs only, the five §2 validations on
the merged set, the dead-end ledger read (and enforced) first, and rows that
land frozen with ``checklist.yaml`` re-rendered as the §2 projection."""

from __future__ import annotations

import sqlite3

import pytest

from build_harness.db import open_db
from build_harness.events import events_path
from build_harness.plan import (
    Checklist,
    ChecklistItem,
    ClosedRunGrowth,
    DanglingDependency,
    MalformedChecklistCall,
    MissingBearsOn,
    MissingVerifyCommand,
    PlanError,
    RuledOutStatement,
    VerifySpec,
    grow_frontier,
    item_id,
    load_checklist,
)
from build_harness.survey import parse_stamp

RUN_ID = "r_1234567890ab"
NOW = 1_753_747_200
GENERATED_AT = "2026-07-29T00:00:00Z"


def _mk_run(conn: sqlite3.Connection, mode: str = "open") -> None:
    with conn:
        conn.execute(
            "INSERT INTO run (id, prompt, mode, goal, disposition, backend, model,"
            " started_at) VALUES (?, 'p', ?, 'g', 'create', 'faux', 'faux-1', ?)",
            (RUN_ID, mode, NOW),
        )


def _seed_checklist(conn: sqlite3.Connection) -> str:
    """One frozen item; returns its id."""
    iid = item_id(RUN_ID, 0)
    checklist = Checklist(
        mode="open",
        items=(
            ChecklistItem(
                id=iid, ordinal=0, statement="probe a", kind="inquiry",
                owner="agent", bears_on="starts the search", deps=(),
                verify=(VerifySpec(command="true"),),
            ),
        ),
    )
    load_checklist(conn, RUN_ID, checklist, created_at=NOW)
    return iid


def _raw(statement: str = "probe b", **overrides) -> dict:
    raw = {
        "statement": statement,
        "kind": "inquiry",
        "owner": "agent",
        "bears_on": "narrows the search",
        "verify": [{"command": "true"}],
    }
    raw.update(overrides)
    return raw


def _rule_out(conn: sqlite3.Connection, claim: str) -> None:
    with conn:
        conn.execute(
            "INSERT INTO finding (id, run_id, status, claim, evidence, obtained_by,"
            " obstruction, recorded_at) VALUES ('f_000000000001', ?, 'ruled_out',"
            " ?, 'e', 'o', 'blocked', ?)",
            (RUN_ID, claim, NOW),
        )


@pytest.fixture
def env(tmp_path):
    conn = open_db(tmp_path)
    yield conn, events_path(tmp_path), tmp_path
    conn.close()


def _grow(conn, path, root, items):
    return grow_frontier(
        conn, path, RUN_ID, items,
        root=root, generated_at=GENERATED_AT, created_at=NOW,
    )


class TestGrowth:
    def test_rows_land_frozen_with_deps_and_verify(self, env):
        conn, path, root = env
        _mk_run(conn)
        seed = _seed_checklist(conn)

        result = _grow(conn, path, root, [_raw(deps=[seed])])
        (added,) = result.added
        assert added.ordinal == 1 and added.deps == (seed,)
        assert result.ledger == ()

        ordinal, bears_on, state, frozen = conn.execute(
            "SELECT ordinal, bears_on, state, frozen FROM item WHERE id = ?",
            (added.id,),
        ).fetchone()
        assert (ordinal, bears_on, state, frozen) == (1, "narrows the search", "pending", 1)
        assert conn.execute(
            "SELECT depends_on FROM item_dep WHERE item_id = ?", (added.id,)
        ).fetchall() == [(seed,)]
        assert conn.execute(
            "SELECT command FROM verify_cmd WHERE item_id = ?", (added.id,)
        ).fetchall() == [("true",)]

    def test_checklist_yaml_re_rendered_stamped(self, env):
        conn, path, root = env
        _mk_run(conn)
        _seed_checklist(conn)
        _grow(conn, path, root, [_raw("probe b")])
        text = (root / "checklist.yaml").read_text(encoding="utf-8")
        stamp = parse_stamp(text)
        assert stamp is not None and stamp["run_id"] == RUN_ID
        assert '"probe a"' in text and '"probe b"' in text

    def test_index_deps_resolve_to_new_siblings(self, env):
        conn, path, root = env
        _mk_run(conn)
        _seed_checklist(conn)
        result = _grow(conn, path, root, [_raw("probe b"), _raw("probe c", deps=[0])])
        assert result.added[1].deps == (result.added[0].id,)

    def test_closed_run_refused(self, env):
        conn, path, root = env
        _mk_run(conn, mode="closed")
        with pytest.raises(ClosedRunGrowth):
            _grow(conn, path, root, [_raw()])

    def test_unknown_run_refused(self, env):
        conn, path, root = env
        with pytest.raises(PlanError):
            _grow(conn, path, root, [_raw()])

    def test_ledger_read_first_and_enforced(self, env):
        conn, path, root = env
        _mk_run(conn)
        _seed_checklist(conn)
        _rule_out(conn, "route x works")
        with pytest.raises(RuledOutStatement):
            _grow(conn, path, root, [_raw("route x works")])
        # refusal precedes every side effect
        assert conn.execute("SELECT COUNT(*) FROM item").fetchone() == (1,)
        assert not (root / "checklist.yaml").exists()

    def test_ledger_returned_to_caller(self, env):
        conn, path, root = env
        _mk_run(conn)
        _seed_checklist(conn)
        _rule_out(conn, "route x works")
        result = _grow(conn, path, root, [_raw("route y instead")])
        assert result.ledger == ("route x works",)

    def test_missing_bears_on_refused(self, env):
        conn, path, root = env
        _mk_run(conn)
        _seed_checklist(conn)
        with pytest.raises(MissingBearsOn):
            _grow(conn, path, root, [_raw(bears_on="  ")])

    def test_agent_item_needs_verify(self, env):
        conn, path, root = env
        _mk_run(conn)
        _seed_checklist(conn)
        with pytest.raises(MissingVerifyCommand):
            _grow(conn, path, root, [_raw(verify=[])])

    def test_dangling_dep_refused(self, env):
        conn, path, root = env
        _mk_run(conn)
        _seed_checklist(conn)
        with pytest.raises(DanglingDependency):
            _grow(conn, path, root, [_raw(deps=["i_nonexistent0"])])
        assert conn.execute("SELECT COUNT(*) FROM item").fetchone() == (1,)

    def test_forward_index_dep_refused(self, env):
        conn, path, root = env
        _mk_run(conn)
        _seed_checklist(conn)
        with pytest.raises(MalformedChecklistCall):
            _grow(conn, path, root, [_raw(deps=[1]), _raw("probe c")])

    def test_empty_growth_refused(self, env):
        conn, path, root = env
        _mk_run(conn)
        _seed_checklist(conn)
        with pytest.raises(MalformedChecklistCall):
            _grow(conn, path, root, [])
