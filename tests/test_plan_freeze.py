"""PLAN and freeze (core-plan #9): five fatal validations + write-after-freeze.

One case per SCHEMA.md §2 validation — duplicate id, dangling dep, cycle,
agent item with no verify, ordinal violating topological order (plus the
bears_on rule) — driven through the source-agnostic ``validate_checklist``,
and the freeze invariant driven at the storage layer: after ``frozen=1`` on a
closed run, the *database* rejects inserts, deletes, and statement/ordinal/
verify changes. The happy path runs the whole ``plan()`` flow on the faux
backend: tool call → validated checklist → stamped checklist.yaml → rows →
frozen.
"""

from __future__ import annotations

import sqlite3

import pytest

from plimsoll.db import open_db
from plimsoll.faux_backend import FauxBackend, text_response, tool_call_response
from plimsoll.interpret import AcceptanceEntry, InterpretResult
from plimsoll.plan import (
    Checklist,
    ChecklistItem,
    DanglingDependency,
    DependencyCycle,
    DuplicateItemId,
    MalformedChecklistCall,
    MissingBearsOn,
    MissingToolCall,
    MissingVerifyCommand,
    OrdinalNotTopological,
    PlanResult,
    RefusingHumanOverwrite,
    VerifySpec,
    item_id,
    load_checklist,
    plan,
    validate_checklist,
)
from plimsoll.survey import parse_stamp
from plimsoll.turn import Usage

RUN_ID = "r_9f3c1a7b22de"
GENERATED_AT = "2026-07-29T00:00:00Z"
CREATED_AT = 1_753_747_200


def _item(
    id: str,
    ordinal: int,
    *,
    deps: tuple[str, ...] = (),
    owner: str = "agent",
    bears_on: str = "serves the goal",
    verify: tuple[VerifySpec, ...] = (VerifySpec(command="true"),),
) -> ChecklistItem:
    return ChecklistItem(
        id=id,
        ordinal=ordinal,
        statement=f"do thing {ordinal}",
        kind="build",
        owner=owner,
        bears_on=bears_on,
        deps=deps,
        verify=verify,
    )


# --- the five fatal validations, one case each ---


def test_duplicate_id_fatal():
    checklist = Checklist(mode="closed", items=(_item("i_a", 0), _item("i_a", 1)))
    with pytest.raises(DuplicateItemId):
        validate_checklist(checklist)


def test_dangling_dep_fatal():
    checklist = Checklist(
        mode="closed", items=(_item("i_a", 0), _item("i_b", 1, deps=("i_missing",)))
    )
    with pytest.raises(DanglingDependency):
        validate_checklist(checklist)


def test_cycle_fatal():
    checklist = Checklist(
        mode="closed",
        items=(
            _item("i_a", 0, deps=("i_b",)),
            _item("i_b", 1, deps=("i_a",)),
        ),
    )
    with pytest.raises(DependencyCycle):
        validate_checklist(checklist)


def test_agent_item_without_verify_fatal():
    checklist = Checklist(mode="closed", items=(_item("i_a", 0, verify=()),))
    with pytest.raises(MissingVerifyCommand):
        validate_checklist(checklist)


def test_human_item_without_verify_passes():
    checklist = Checklist(mode="closed", items=(_item("i_a", 0, owner="HUMAN", verify=()),))
    validate_checklist(checklist)


def test_ordinal_violating_topological_order_fatal():
    # A DAG (no cycle), but the dependent comes first in ordinal order.
    checklist = Checklist(
        mode="closed",
        items=(
            _item("i_a", 0, deps=("i_b",)),
            _item("i_b", 1),
        ),
    )
    with pytest.raises(OrdinalNotTopological):
        validate_checklist(checklist)


def test_open_run_empty_bears_on_fatal():
    checklist = Checklist(mode="open", items=(_item("i_a", 0, bears_on=""),))
    with pytest.raises(MissingBearsOn):
        validate_checklist(checklist)


def test_closed_run_empty_bears_on_passes():
    checklist = Checklist(mode="closed", items=(_item("i_a", 0, bears_on=""),))
    validate_checklist(checklist)


# --- write after freeze is rejected by the database ---


def _make_run(conn: sqlite3.Connection, run_id: str = RUN_ID, mode: str = "closed") -> None:
    conn.execute(
        "INSERT INTO run (id, prompt, mode, goal, disposition, backend, model,"
        " started_at) VALUES (?, 'p', ?, 'g', 'create', 'faux', 'faux-1', ?)",
        (run_id, mode, CREATED_AT),
    )


def _two_item_checklist(mode: str = "closed") -> Checklist:
    first = _item(item_id(RUN_ID, 0), 0)
    second = _item(item_id(RUN_ID, 1), 1, deps=(first.id,))
    return Checklist(mode=mode, items=(first, second))


@pytest.fixture
def frozen_conn(tmp_path):
    conn = open_db(tmp_path)
    _make_run(conn)
    load_checklist(conn, RUN_ID, _two_item_checklist(), created_at=CREATED_AT)
    yield conn
    conn.close()


def test_load_freezes_all_rows(frozen_conn):
    rows = frozen_conn.execute(
        "SELECT state, frozen FROM item WHERE run_id = ?", (RUN_ID,)
    ).fetchall()
    assert rows == [("pending", 1), ("pending", 1)]


def test_frozen_statement_update_rejected(frozen_conn):
    with pytest.raises(sqlite3.IntegrityError, match="frozen"):
        frozen_conn.execute(
            "UPDATE item SET statement = 'rewritten' WHERE run_id = ?", (RUN_ID,)
        )


def test_frozen_ordinal_update_rejected(frozen_conn):
    with pytest.raises(sqlite3.IntegrityError, match="frozen"):
        frozen_conn.execute(
            "UPDATE item SET ordinal = ordinal + 10 WHERE run_id = ?", (RUN_ID,)
        )


def test_frozen_item_delete_rejected(frozen_conn):
    with pytest.raises(sqlite3.IntegrityError, match="frozen"):
        frozen_conn.execute(
            "DELETE FROM item WHERE id = ?", (item_id(RUN_ID, 1),)
        )


def test_frozen_closed_run_insert_rejected(frozen_conn):
    with pytest.raises(sqlite3.IntegrityError, match="frozen"):
        frozen_conn.execute(
            "INSERT INTO item (id, run_id, ordinal, statement, kind, owner,"
            " state, consecutive_failures, frozen, created_at)"
            " VALUES ('i_intruder0000', ?, 99, 's', 'build', 'agent',"
            " 'pending', 0, 0, ?)",
            (RUN_ID, CREATED_AT),
        )


def test_frozen_verify_cmd_mutations_rejected(frozen_conn):
    (vc_id,) = frozen_conn.execute("SELECT id FROM verify_cmd LIMIT 1").fetchone()
    with pytest.raises(sqlite3.IntegrityError, match="frozen"):
        frozen_conn.execute("DELETE FROM verify_cmd WHERE id = ?", (vc_id,))
    with pytest.raises(sqlite3.IntegrityError, match="frozen"):
        frozen_conn.execute(
            "UPDATE verify_cmd SET command = 'true' WHERE id = ?", (vc_id,)
        )
    with pytest.raises(sqlite3.IntegrityError, match="frozen"):
        frozen_conn.execute(
            "INSERT INTO verify_cmd (id, item_id, command) VALUES ('v_x', ?, 'true')",
            (item_id(RUN_ID, 0),),
        )


def test_frozen_item_dep_mutations_rejected(frozen_conn):
    second = item_id(RUN_ID, 1)
    with pytest.raises(sqlite3.IntegrityError, match="frozen"):
        frozen_conn.execute("DELETE FROM item_dep WHERE item_id = ?", (second,))
    with pytest.raises(sqlite3.IntegrityError, match="frozen"):
        frozen_conn.execute(
            "INSERT INTO item_dep (item_id, depends_on) VALUES (?, ?)",
            (item_id(RUN_ID, 0), second),
        )


def test_frozen_state_machine_updates_still_allowed(frozen_conn):
    # The freeze locks statement/ordinal/verify/membership — not the run
    # itself: state transitions on frozen items are the loop's whole job.
    frozen_conn.execute(
        "UPDATE item SET state = 'ready' WHERE id = ?", (item_id(RUN_ID, 0),)
    )
    (state,) = frozen_conn.execute(
        "SELECT state FROM item WHERE id = ?", (item_id(RUN_ID, 0),)
    ).fetchone()
    assert state == "ready"


def test_open_run_may_add_items_after_freeze(tmp_path):
    # SCHEMA §1: "On an open run the goal is frozen and rows may be added."
    conn = open_db(tmp_path)
    _make_run(conn, mode="open")
    load_checklist(conn, RUN_ID, _two_item_checklist(mode="open"), created_at=CREATED_AT)
    conn.execute(
        "INSERT INTO item (id, run_id, ordinal, statement, kind, owner,"
        " bears_on, state, consecutive_failures, frozen, created_at)"
        " VALUES ('i_newinquiry00', ?, 2, 'chase the new lead', 'inquiry',"
        " 'agent', 'follows from finding', 'pending', 0, 0, ?)",
        (RUN_ID, CREATED_AT),
    )
    (count,) = conn.execute(
        "SELECT COUNT(*) FROM item WHERE run_id = ?", (RUN_ID,)
    ).fetchone()
    assert count == 3
    conn.close()


# --- plan() end to end on the faux backend ---


def _interpretation(mode: str = "closed") -> InterpretResult:
    return InterpretResult(
        mode=mode,
        mode_reason="end state can be written down in advance",
        decision="create",
        goal="a CLI that echoes its input",
        spec_path=None,
        assumptions_path=None,
        acceptance=(AcceptanceEntry(criterion="tests pass", command="python -m pytest -q"),),
        assumptions=(),
        gaps=(),
        usage=Usage(prompt_tokens=1, completion_tokens=1, cost_usd=0.0, model="faux-1"),
    )


GOOD_ITEMS = {
    "items": [
        {
            "statement": "scaffold the package",
            "kind": "build",
            "owner": "agent",
            "bears_on": "nothing runs without it",
            "deps": [],
            # A build item's verify needs a negative control since SPEC.md §3's
            # D13 amendment (2026-08-01), enforced at freeze by
            # `validate_negative_controls`, so the happy path has to carry one.
            # `python3` and not `python`, since the sixth freeze judgement
            # (`validate_verify_toolchain`) landed: this box has no `python` on
            # PATH, which is SPEC.md §8's own example of the hazard, so a
            # fixture saying `python` describes a checklist that freezes and
            # then parks every item at the preflight. The happy path has to be
            # a checklist that could actually run.
            "verify": [
                {
                    "command": "python3 -c 'import pkg'",
                    "negative_control": "python3 -c 'import pkg_absent'",
                }
            ],
        },
        {
            "statement": "echo command round-trips",
            "kind": "build",
            "owner": "agent",
            "bears_on": "the goal itself",
            "deps": [0],
            "verify": [
                {
                    "command": "python3 -m pytest tests/test_echo.py -q",
                    "negative_control": "python3 -m pytest tests/test_echo_broken.py -q",
                    "assertion_regex": r"(\d+) passed",
                }
            ],
        },
    ]
}


def _run_plan(tmp_path, script, mode: str = "closed") -> PlanResult:
    conn = open_db(tmp_path)
    _make_run(conn, mode=mode)
    try:
        return plan(
            "build an echo CLI",
            _interpretation(mode=mode),
            FauxBackend(script=script),
            conn,
            run_id=RUN_ID,
            root=tmp_path,
            generated_at=GENERATED_AT,
            created_at=CREATED_AT,
        )
    finally:
        conn.close()


def test_plan_happy_path_writes_stamped_yaml_and_frozen_rows(tmp_path):
    result = _run_plan(
        tmp_path, [tool_call_response([("emit_checklist", GOOD_ITEMS)])]
    )

    text = result.checklist_path.read_text(encoding="utf-8")
    stamp = parse_stamp(text)
    assert stamp is not None, "checklist.yaml must carry a parse_stamp-valid stamp"
    assert stamp["run_id"] == RUN_ID
    assert stamp["regenerable"] is False
    assert "mode: closed" in text
    assert f"id: {item_id(RUN_ID, 0)}" in text
    assert 'assertion_regex: "(\\\\d+) passed"' in text

    conn = sqlite3.connect(tmp_path / ".plimsoll" / "state.db")
    items = conn.execute(
        "SELECT id, ordinal, state, frozen FROM item ORDER BY ordinal"
    ).fetchall()
    assert items == [
        (item_id(RUN_ID, 0), 0, "pending", 1),
        (item_id(RUN_ID, 1), 1, "pending", 1),
    ]
    deps = conn.execute("SELECT item_id, depends_on FROM item_dep").fetchall()
    assert deps == [(item_id(RUN_ID, 1), item_id(RUN_ID, 0))]
    verifies = conn.execute(
        "SELECT item_id, command, timeout_s, negative_control FROM verify_cmd"
        " ORDER BY item_id"
    ).fetchall()
    assert len(verifies) == 2
    assert all(v[2] == 600 for v in verifies), "timeout_s falls through to DDL default"
    conn.close()

    assert result.checklist.mode == "closed"
    assert len(result.checklist.items) == 2
    assert result.usage.model == "faux-1"


def test_plan_without_tool_call_raises(tmp_path):
    with pytest.raises(MissingToolCall):
        _run_plan(tmp_path, [text_response("I would rather chat about it.")])


def test_plan_forward_dep_index_is_malformed(tmp_path):
    bad = {
        "items": [
            {
                "statement": "depends on the future",
                "kind": "build",
                "owner": "agent",
                "deps": [1],
                "verify": [{"command": "true"}],
            },
            {
                "statement": "the future",
                "kind": "build",
                "owner": "agent",
                "deps": [],
                "verify": [{"command": "true"}],
            },
        ]
    }
    with pytest.raises(MalformedChecklistCall):
        _run_plan(tmp_path, [tool_call_response([("emit_checklist", bad)])])


def test_plan_open_run_missing_bears_on_fatal(tmp_path):
    bad = {
        "items": [
            {
                "statement": "an item with no bearing",
                "kind": "inquiry",
                "owner": "agent",
                "deps": [],
                "verify": [{"command": "true"}],
            }
        ]
    }
    with pytest.raises(MissingBearsOn):
        _run_plan(tmp_path, [tool_call_response([("emit_checklist", bad)])], mode="open")


def test_plan_refuses_human_checklist_and_loads_nothing(tmp_path):
    (tmp_path / "checklist.yaml").write_text(
        "mode: closed  # hand-written, no stamp\n", encoding="utf-8"
    )
    with pytest.raises(RefusingHumanOverwrite):
        _run_plan(
            tmp_path, [tool_call_response([("emit_checklist", GOOD_ITEMS)])]
        )
    assert "hand-written" in (tmp_path / "checklist.yaml").read_text(encoding="utf-8")
    conn = sqlite3.connect(tmp_path / ".plimsoll" / "state.db")
    (count,) = conn.execute("SELECT COUNT(*) FROM item").fetchone()
    assert count == 0, "a refused write must leave no rows behind"
    conn.close()
