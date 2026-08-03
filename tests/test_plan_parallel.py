"""PLAN decides parallelism, and the decision survives to the item row.

The mechanism landed first (`isolation`, schema v14) with nothing able to
author it, which is this codebase's signature failure: `pause`/`resume`,
`record_finding` and the toolchain parser were each built, tested and
unreachable. A `parallel` column no planner sets is the same bug with a
different name.

The contract is a *nudge*, not a permission. Investigations over separate
sources or separate questions are almost always independent, and the default
of listing them in a line costs hours for nothing. So the tool description
tells PLAN to judge each inquiry item and prefer parallel, and to add the
triage item that merges the parallel group's directories.

Two hard rules, enforced at parse time rather than by silent downgrade.
`parallel` on a build item is refused, because `isolation.is_parallel` would
quietly run it serially and a checklist that reads parallel while running
serially is worse than one that never claimed it. And the declaration has to
survive the round trip: the row, the YAML rendering, and the reload that
`grow_frontier` builds on.
"""

from __future__ import annotations

import pytest

from plimsoll import isolation, plan
from plimsoll.db import open_db

RUN_ID = "r_1234567890ab"
NOW = 1_753_747_200


def _item(statement, kind="inquiry", *, parallel=None, deps=None, verify="true"):
    raw = {
        "statement": statement,
        "kind": kind,
        "owner": "agent",
        "bears_on": "it serves the goal",
        "verify": [{"command": verify}],
    }
    if parallel is not None:
        raw["parallel"] = parallel
    if deps is not None:
        raw["deps"] = deps
    return raw


def _parse(items, mode="open"):
    return plan._build_checklist({"items": items}, mode, RUN_ID)


@pytest.fixture
def conn(tmp_path):
    connection = open_db(tmp_path)
    with connection:
        connection.execute(
            "INSERT INTO run (id, prompt, mode, goal, disposition, backend, model,"
            " started_at) VALUES (?, 'p', 'open', 'g', 'create', 'faux', 'faux-1', ?)",
            (RUN_ID, NOW),
        )
    yield connection
    connection.close()


class TestTheContract:
    def test_the_tool_tells_plan_to_prefer_parallel(self):
        """A schema field with no instruction behind it gets used by nobody.
        The description has to say which way to lean, not merely that the
        option exists."""
        text = plan.EMIT_CHECKLIST_TOOL["description"]
        assert "Prefer parallel" in text
        assert "parts/<its own id>/" in text
        # And the join, or a parallel group produces directories nothing reads.
        assert "depends on all of them" in text

    def test_the_field_is_declared(self):
        props = plan.EMIT_CHECKLIST_TOOL["input_schema"]["properties"]["items"][
            "items"
        ]["properties"]
        assert props["parallel"]["type"] == "boolean"


class TestParsing:
    def test_a_parallel_inquiry_item_is_accepted(self):
        checklist = _parse([_item("read the reviews", parallel=True)])
        assert checklist.items[0].parallel is True

    def test_omitting_it_is_serial(self):
        """The default has to be the safe one: every checklist authored before
        this existed omits the field entirely."""
        assert _parse([_item("do the thing")]).items[0].parallel is False

    def test_a_parallel_build_item_is_refused(self):
        """Not downgraded. `isolation.is_parallel` would run it serially, and
        a checklist that reads parallel while running serially is a lie the
        operator has no way to spot."""
        with pytest.raises(plan.PlanError, match="inquiry items only"):
            _parse([_item("write the module", kind="build", parallel=True)])

    def test_a_non_boolean_is_refused(self):
        with pytest.raises(plan.PlanError, match="true or false"):
            _parse([_item("read", parallel="yes")])

    def test_a_serial_build_item_is_still_fine(self):
        """Negative control: the refusal must be about the combination, not
        about build items, which are the common case."""
        assert _parse([_item("write it", kind="build")]).items[0].parallel is False


class TestRoundTrip:
    """What PLAN declared, read back by the harness that acts on it.

    ``test_the_harness_agrees_the_items_can_batch`` asks
    `isolation.parallel_batch` whether two items PLAN marked parallel really
    batch, and that call re-probes the machine: under about 2560 MiB available
    `capacity.affordable_workers` allows one worker and `parallel_batch`
    returns ``[]``, so the wire between PLAN and `isolation` reads as broken
    when what is actually short is memory. Pinned so the answer is about the
    column.
    """

    @pytest.fixture(autouse=True)
    def _pinned_machine(self, pinned_capacity):
        """`tests/conftest.py`; see the class docstring for why it is here."""

    def test_the_declaration_reaches_the_item_row(self, conn):
        checklist = _parse(
            [
                _item("read corpus A", parallel=True),
                _item("read corpus B", parallel=True),
                _item("merge both", deps=[0, 1]),
            ]
        )
        plan.load_checklist(conn, RUN_ID, checklist, created_at=NOW)

        rows = dict(
            conn.execute(
                "SELECT statement, parallel FROM item WHERE run_id = ? ORDER BY ordinal",
                (RUN_ID,),
            )
        )
        assert rows == {"read corpus A": 1, "read corpus B": 1, "merge both": 0}

    def test_the_harness_agrees_the_items_can_batch(self, conn):
        """The end of the wire: what PLAN declared is what `isolation` acts on.
        These two have agreed on nothing until now — the column was written by
        one and read by the other with no test spanning both."""
        checklist = _parse(
            [
                _item("read corpus A", parallel=True),
                _item("read corpus B", parallel=True),
                _item("merge both", deps=[0, 1]),
            ]
        )
        plan.load_checklist(conn, RUN_ID, checklist, created_at=NOW)
        with conn:
            conn.execute(
                "UPDATE item SET state = 'ready' WHERE ordinal IN (0, 1)"
            )
        assert len(isolation.parallel_batch(conn, RUN_ID)) == 2

    def test_the_triage_item_does_not_batch_with_them(self, conn):
        """It reads their directories, so it must not run while they write."""
        checklist = _parse(
            [
                _item("read corpus A", parallel=True),
                _item("merge it", deps=[0]),
            ]
        )
        plan.load_checklist(conn, RUN_ID, checklist, created_at=NOW)
        with conn:
            conn.execute("UPDATE item SET state = 'ready'")
        # Ordinal 0 is parallel but alone; the batch needs two, and the merge
        # item stops it regardless.
        assert isolation.parallel_batch(conn, RUN_ID) == []

    def test_it_renders_into_checklist_yaml(self):
        checklist = _parse(
            [_item("read A", parallel=True), _item("write it", kind="build")]
        )
        body = plan.render_checklist_yaml(checklist)
        assert body.count("parallel: true") == 1, "only the item that declared it"

    def test_it_survives_the_reload(self, conn):
        """`grow_frontier` rebuilds the checklist from rows and re-renders the
        YAML. Dropping the flag there would silently serialise a running open
        run's existing items."""
        checklist = _parse([_item("read A", parallel=True), _item("read B")])
        plan.load_checklist(conn, RUN_ID, checklist, created_at=NOW)
        reloaded = plan._existing_checklist(conn, RUN_ID, "open")
        assert [i.parallel for i in reloaded.items] == [True, False]
        assert "parallel: true" in plan.render_checklist_yaml(reloaded)
