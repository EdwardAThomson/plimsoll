"""A terminally refused checklist leaves a trace in the event stream.

Freeze refuses a checklist on three judgements and `plan_until_accepted`
re-asks PLAN up to `MAX_PLAN_ATTEMPTS` times. When a checklist is eventually
accepted the attempt history rides on `plan.frozen`. When every attempt is
refused, nothing froze — so there was no `plan.frozen` to hang it on, and the
run died with a message on stderr and **not one line written anywhere**. The
run row said started, `.plimsoll/events.jsonl` did not exist, and the only
account of why the run stopped was a terminal that may since have been closed.

That was the right call while `event.type`'s CHECK, generated from
`db.EVENT_TYPES`, admitted no such type: an invented one is a write that dies
on the database, and emitting `plan.frozen` for a freeze that did not happen
would be worse than silence. Schema v17 adds `plan.refused` instead.

Everything below drives `cli.main(argv)` rather than `plan_until_accepted`.
That is deliberate, and LATER.md's "unreachable machinery" section is why:
this project's characteristic failure is a mechanism that is correct,
unit-covered and reached by nothing, and an event the front door does not
produce would be exactly that shape again.
"""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from plimsoll import cli, plan
from plimsoll.db import _MIGRATIONS, EVENT_TYPES, SCHEMA_VERSION, db_path, open_db
from plimsoll.events import events_path, read_events
from plimsoll.faux_backend import FauxBackend, tool_call_response

RUN_ID = "r_refused00001"
NOW = 1_753_747_200
FROZEN_AT = datetime(2026, 8, 2, 0, 0, 0, tzinfo=UTC)
PROMPT = "Build two text artifacts, out1.txt and out2.txt, each stating it was built."


def _spec_call() -> dict:
    return {
        "goal": "Two text artifacts exist: out1.txt and out2.txt.",
        "mode": "closed",
        "mode_reason": "the end state is two enumerable files",
        "acceptance": [
            {"criterion": "first artifact exists", "command": "test -f out1.txt"},
            {"criterion": "second artifact exists", "command": "test -f out2.txt"},
        ],
        "scope": ["two text files at the project root"],
        "out_of_scope": ["anything beyond the two files"],
        "environment": [{"fact": "posix shell available", "probe": "sh -c 'exit 0'"}],
        "assumptions": [],
    }


# All three freeze judgements failed at once, so the recorded problems have
# something to be plural about: item 0's verify carries no negative control;
# item 1 depends on it with no file in common and no reason given, and its
# verify greps a commit range that cannot contain its own commit.
REFUSED_ITEMS = [
    {
        "statement": "write out1.txt",
        "kind": "build",
        "owner": "agent",
        "bears_on": "half the goal",
        "scope": ["out1.txt"],
        "deps": [],
        "verify": [{"command": "test -f out1.txt"}],
    },
    {
        "statement": "write out2.txt",
        "kind": "build",
        "owner": "agent",
        "bears_on": "the other half",
        "scope": ["out2.txt"],
        "deps": [0],
        "verify": [
            {
                "command": "git log HEAD~1..HEAD --grep=out2.txt",
                "negative_control": "! git log HEAD~1..HEAD --grep=out2.txt",
            }
        ],
    },
]

ACCEPTED_ITEMS = [
    {
        "statement": "write out1.txt",
        "kind": "build",
        "owner": "agent",
        "bears_on": "half the goal",
        "deps": [],
        "verify": [
            {"command": "test -f out1.txt", "negative_control": "test ! -f out1.txt"}
        ],
    },
    {
        "statement": "write out2.txt",
        "kind": "build",
        "owner": "agent",
        "bears_on": "the other half",
        "deps": [0],
        "verify": [
            {"command": "test -f out2.txt", "negative_control": "test ! -f out2.txt"}
        ],
    },
]


def _script(*checklists: list) -> list:
    """INTERPRET's one call, then one PLAN call per checklist scripted."""
    return [
        tool_call_response([("emit_spec", _spec_call())]),
        *(
            tool_call_response([("emit_checklist", {"items": items})])
            for items in checklists
        ),
    ]


class _FixedDatetime:
    @staticmethod
    def now(tz=None):  # noqa: ARG004 - signature match, value fixed
        return FROZEN_AT


@pytest.fixture
def cli_run(monkeypatch):
    """Drive `plimsoll run` for real, minus the network and the loop."""
    monkeypatch.setattr(cli, "datetime", _FixedDatetime)
    monkeypatch.setattr(cli, "time", SimpleNamespace(time=lambda: float(NOW)))
    monkeypatch.setattr(cli, "run_loop", lambda *a, **k: "goal_verified")

    def run(root, script, *extra):
        backend = FauxBackend(script=script)
        monkeypatch.setattr("plimsoll.live_backend.LiveBackend", lambda **kw: backend)
        root.mkdir(parents=True, exist_ok=True)
        code = cli.main(
            [
                "run",
                str(root),
                "--prompt",
                PROMPT,
                "--executor",
                "loop",
                "--run-id",
                RUN_ID,
                *extra,
            ]
        )
        return code, backend

    return run


def _events(root, type_: str) -> list[dict]:
    return [e for e in read_events(events_path(root)) if e["type"] == type_]


class TestTheRefusalReachesTheStream:
    def test_a_terminally_refused_run_writes_a_plan_refused_event(
        self, tmp_path, cli_run
    ):
        """The defect: three refusals, exit 1, and nothing written at all.

        `plan.refused` is the whole fix, so it is asserted first and by name.
        Before schema v17 this list was empty on every path.
        """
        root = tmp_path / "project"
        code, _ = cli_run(root, _script(*([REFUSED_ITEMS] * 3)))

        assert code == 1
        refused = _events(root, "plan.refused")
        assert len(refused) == 1, "one event for one dead run, not one per attempt"

    def test_the_refusal_event_carries_the_problems_and_the_attempt_count(
        self, tmp_path, cli_run
    ):
        """Enough to act on, which a count alone is not.

        SCHEMA.md §3 rule 3 — match on fields, never on whole strings — is why
        these are three keys rather than a rendered message: `attempts` says how
        much was paid, `problems` is the refusal an operator fixes, `refusals`
        is every attempt, so a planner that repeated itself is distinguishable
        from one that failed three different ways.
        """
        root = tmp_path / "project"
        cli_run(root, _script(*([REFUSED_ITEMS] * 3)))

        data = _events(root, "plan.refused")[0]["data"]
        assert data["attempts"] == plan.MAX_PLAN_ATTEMPTS == 3
        assert len(data["problems"]) == 3
        problems = "\n".join(data["problems"])
        assert "no negative_control" in problems
        assert "depends on" in problems
        assert "git log HEAD~1..HEAD --grep=out2.txt" in problems
        # Every attempt, in order, with the last of them being `problems`.
        assert len(data["refusals"]) == 3
        assert data["refusals"][-1] == data["problems"]
        # Named by id, so the entries PLAN was told to fix are identifiable
        # from the stream alone.
        assert plan.item_id(RUN_ID, 1) in problems

    def test_the_stream_stays_readable_and_gap_free_through_the_refusal(
        self, tmp_path, cli_run
    ):
        """An event written on a dying path must not damage the stream.

        `read_events` raises `CorruptStream` on a seq gap — including a gap at
        the head — so simply reading it is half the assertion.

        `plan.refused` is the last event and `run.started` is absent, which is
        the measure of how quiet this failure was: `run.started` is emitted by
        `lifecycle`, which a refused run never reaches. When this was written
        `plan.refused` was seq 0 and the whole stream, because
        `interpret.completed` was registered in SCHEMA.md §3 and written by no
        code, so INTERPRET left no event either and the file did not exist at
        all until PLAN gave up. INTERPRET now emits it (schema v21), carrying
        the acceptance criteria the ending reads back, so a refused run's
        stream is the interpretation that succeeded followed by the freeze that
        did not. Nothing about the refusal changed.
        """
        root = tmp_path / "project"
        cli_run(root, _script(*([REFUSED_ITEMS] * 3)))

        events = read_events(events_path(root))
        types = [e["type"] for e in events]
        assert [e["seq"] for e in events] == list(range(len(events)))
        assert types == ["interpret.completed", "plan.refused"]

    def test_the_refusal_event_replaces_no_freeze_claim(self, tmp_path, cli_run):
        """The reason a type was needed rather than reusing `plan.frozen`.

        A refused run froze nothing: no `checklist.yaml`, no item rows, and
        emitting `plan.frozen` to carry the history would have made the stream
        assert a freeze that never happened.
        """
        root = tmp_path / "project"
        cli_run(root, _script(*([REFUSED_ITEMS] * 3)))

        assert _events(root, "plan.frozen") == []
        assert not (root / "checklist.yaml").exists()
        conn = open_db(root)
        try:
            (items,) = conn.execute(
                "SELECT COUNT(*) FROM item WHERE run_id = ?", (RUN_ID,)
            ).fetchone()
        finally:
            conn.close()
        assert items == 0

    def test_an_accepted_checklist_writes_no_refusal_event_control(
        self, tmp_path, cli_run
    ):
        """The control: the negation of the above, through the same machinery.

        One refusal then an acceptable checklist. The run froze, so the stream
        must carry `plan.frozen` and no `plan.refused` — an emit that fired on
        every refusal rather than only the terminal one would land here, and an
        assertion that only ever looked for presence would never notice.
        """
        root = tmp_path / "project"
        code, _ = cli_run(root, _script(REFUSED_ITEMS, ACCEPTED_ITEMS))

        assert code == 0
        assert _events(root, "plan.refused") == []
        frozen = _events(root, "plan.frozen")
        assert len(frozen) == 1
        assert frozen[0]["data"]["attempts"] == 2


class TestTheSchemaAdmitsIt:
    def test_the_registry_and_the_current_version_carry_the_type(self):
        """`event.type`'s CHECK is generated from this tuple, so it is the gate."""
        assert "plan.refused" in EVENT_TYPES
        assert SCHEMA_VERSION >= 17

    def test_a_v16_database_is_rebuilt_to_admit_the_type(self, tmp_path):
        """The migration, against a database that really does reject the type.

        `_MIGRATIONS[2]` interpolates the *current* registry, so replaying the
        migrations cannot reproduce a pre-v17 event table — the CHECK is
        narrowed by hand here, the same way `test_pricing.py` simulates the
        pre-v8 one. An existing row must survive the rebuild: v17 drops and
        renames the table, and a migration that lost history would be a worse
        defect than the one it fixes.
        """
        path = db_path(tmp_path)
        path.parent.mkdir(parents=True)
        conn = sqlite3.connect(path)
        for version in range(1, 17):
            conn.executescript(_MIGRATIONS[version])
        old_types = ", ".join(f"'{t}'" for t in EVENT_TYPES if t != "plan.refused")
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
            " (?, 0, '2026-08-02T00:00:00.000Z', 'interpret.completed')",
            (RUN_ID,),
        )
        with pytest.raises(sqlite3.IntegrityError):  # the old CHECK really rejects it
            conn.execute(
                "INSERT INTO event (run_id, seq, ts, type) VALUES"
                " (?, 1, '2026-08-02T00:00:00.000Z', 'plan.refused')",
                (RUN_ID,),
            )
        conn.execute("PRAGMA user_version = 16")
        conn.commit()
        conn.close()

        conn = open_db(tmp_path)
        try:
            assert conn.execute("PRAGMA user_version").fetchone() == (SCHEMA_VERSION,)
            (count,) = conn.execute("SELECT COUNT(*) FROM event").fetchone()
            assert count == 1, "the pre-existing row survived the rebuild"
            with conn:
                conn.execute(
                    "INSERT INTO event (run_id, seq, ts, type) VALUES"
                    " (?, 1, '2026-08-02T00:00:00.000Z', 'plan.refused')",
                    (RUN_ID,),
                )
        finally:
            conn.close()

    def test_the_freeze_triggers_are_untouched_by_the_rebuild(self, tmp_path):
        """v17 rebuilds `event`; the freeze lives on other tables entirely.

        Asserted as a property of the schema rather than trusted: no trigger
        anywhere fires on `event`, so dropping and renaming it moves no rows
        through one, and every checklist trigger is still present afterwards.
        """
        conn = open_db(tmp_path)
        try:
            triggers = conn.execute(
                "SELECT name, tbl_name FROM sqlite_master WHERE type = 'trigger'"
            ).fetchall()
        finally:
            conn.close()
        assert triggers, "the freeze triggers exist at all"
        assert not [name for name, tbl in triggers if tbl == "event"]
        names = {name for name, _ in triggers}
        for expected in (
            "trg_item_frozen_no_update",
            "trg_item_dep_frozen_no_insert",
            "trg_verify_cmd_frozen_no_insert",
            "trg_item_scope_frozen_no_insert",
        ):
            assert expected in names
