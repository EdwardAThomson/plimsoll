"""Autonomy presets (core-plan-1b 1b-12, SPEC.md §1).

The two assertions the item's verify names, plus the wiring around them:

- **no preset enables auto-push** — spelled ``auto_remote_write`` in shipped
  code; the flag exists to stay False and be asserted on (§9);
- **dry executes nothing** — ``run_loop`` on a ``dry`` run emits
  ``run.started`` and a heartbeat (the run is real and observable), then
  returns ``'dry'`` with nothing reclaimed, promoted, claimed, or attempted,
  and the run row open.

Also under test: the bundles match §1's table verbatim, ``resolve`` is the
enforcement the missing schema CHECK would give (unknown name refused before
any state is touched), ``auto_continue`` off means one item per ``run_loop``
call, and the ``auto_grow`` / ``auto_decide`` gates refuse before side
effects while ``preset=None`` keeps every pre-preset caller byte-identical.
"""

from __future__ import annotations

import subprocess
from typing import Any

import pytest

from plimsoll import lifecycle
from plimsoll.db import open_db
from plimsoll.events import events_path, read_events
from plimsoll.faux_backend import FauxBackend, text_response, tool_call_response
from plimsoll.interpret import interpret
from plimsoll.plan import Checklist, ChecklistItem, VerifySpec, grow_frontier, load_checklist
from plimsoll.plan import item_id as plan_item_id
from plimsoll.presets import (
    DEFAULT_PRESET,
    PRESETS,
    AutonomyRefused,
    Preset,
    UnknownPreset,
    resolve,
)

RUN_ID = "r_presets00001"
NOW = 1_753_747_200
GENERATED_AT = "2026-07-29T00:00:00Z"

# SPEC.md §1's bundle table, restated independently: full is everything
# except auto-push; supervised is auto-exec only; review-gated is full minus
# auto-continue; dry is nothing.
SPEC_TABLE = {
    "full": Preset(
        auto_continue=True,
        auto_decide=True,
        auto_exec=True,
        auto_grow=True,
        auto_remote_write=False,
    ),
    "supervised": Preset(
        auto_continue=False,
        auto_decide=False,
        auto_exec=True,
        auto_grow=False,
        auto_remote_write=False,
    ),
    "review-gated": Preset(
        auto_continue=False,
        auto_decide=True,
        auto_exec=True,
        auto_grow=True,
        auto_remote_write=False,
    ),
    "dry": Preset(
        auto_continue=False,
        auto_decide=False,
        auto_exec=False,
        auto_grow=False,
        auto_remote_write=False,
    ),
}


class TestBundles:
    def test_no_preset_enables_auto_remote_write(self):
        """The verify's first required assertion, over PRESETS itself — a
        fifth bundle added later is scanned too, not just today's four."""
        assert PRESETS  # the iteration below must not pass vacuously
        for name, preset in PRESETS.items():
            assert preset.auto_remote_write is False, name

    def test_bundles_match_spec_table_exactly(self):
        assert PRESETS == SPEC_TABLE

    def test_resolve_known_and_unknown(self):
        assert resolve("dry") is PRESETS["dry"]
        with pytest.raises(UnknownPreset):
            resolve("semi")

    def test_default_matches_schema_default(self, tmp_path):
        """A run inserted without a preset lands on a name resolve accepts —
        the module default and the db default cannot drift apart."""
        conn = open_db(tmp_path)
        with conn:
            conn.execute(
                "INSERT INTO run (id, prompt, mode, goal, disposition, backend,"
                " model, started_at) VALUES (?, 'p', 'closed', 'g', 'create',"
                " 'faux', 'faux-1', ?)",
                (RUN_ID, NOW),
            )
        (stored,) = conn.execute(
            "SELECT preset FROM run WHERE id = ?", (RUN_ID,)
        ).fetchone()
        conn.close()
        assert stored == DEFAULT_PRESET
        assert resolve(stored) is PRESETS["full"]


# --- run_loop wiring --------------------------------------------------------


class _Untouchable:
    """A Backend a gated run must never reach."""

    def complete(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
    ) -> Any:
        raise AssertionError("a gated run called the backend")


def _git(root, *args):
    return subprocess.run(
        ["git", "-C", str(root), *args], capture_output=True, text=True, check=True
    ).stdout


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-q")
    _git(root, "config", "user.name", "presets-test")
    _git(root, "config", "user.email", "presets-test@example.invalid")
    _git(root, "config", "commit.gpgsign", "false")
    (root / "README.md").write_text("hello repo\n", encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "initial")
    return root


@pytest.fixture
def state(tmp_path):
    return tmp_path / "state"


def _mk_db(state, preset):
    conn = open_db(state)
    with conn:
        conn.execute(
            "INSERT INTO run (id, prompt, mode, goal, disposition, backend, model,"
            " preset, started_at) VALUES (?, 'p', 'closed', 'g', 'create', 'faux',"
            " 'faux-1', ?, ?)",
            (RUN_ID, preset, NOW),
        )
    return conn, events_path(state)


def _mk_items(conn, specs):
    """Pending, dep-free items, each writing its artifact. All rows land
    before the single freeze: a closed run takes no new items once any row is
    frozen (db trigger), and verify is immutable on frozen items."""
    with conn:
        for ordinal, (iid, artifact) in enumerate(specs):
            conn.execute(
                "INSERT INTO item (id, run_id, ordinal, statement, kind, owner,"
                " state, consecutive_failures, frozen, created_at)"
                " VALUES (?, ?, ?, ?, 'build', 'agent', 'pending', 0, 0, ?)",
                (iid, RUN_ID, ordinal, f"write {artifact}", NOW),
            )
            conn.execute(
                "INSERT INTO verify_cmd (id, item_id, command, timeout_s)"
                " VALUES (?, ?, ?, 60)",
                (f"v_{iid}", iid, f"test -f {artifact}"),
            )
        conn.execute("UPDATE item SET frozen = 1")


def _item_script(artifact):
    """PREPARE (note), EXECUTE (write + note), COMMIT (summary)."""
    return [
        text_response(f"plan: write {artifact}"),
        tool_call_response(
            [("write_file", {"path": artifact, "content": f"built {artifact}\n"})]
        ),
        text_response(f"wrote {artifact}"),
        text_response(f"summary: {artifact} added"),
    ]


def _audit_ok():
    """Run-end DOC AUDIT (1b-13): one emit_audit reply, found nothing."""
    return [tool_call_response([("emit_audit", {"findings": []})])]


def _states(conn):
    return dict(
        conn.execute("SELECT id, state FROM item WHERE run_id = ?", (RUN_ID,))
    )


class TestDryExecutesNothing:
    def test_dry_returns_before_touching_the_queue(self, state, tmp_path):
        """The verify's second required assertion. Two runnable items sit
        pending; a dry drive observes the run (run.started + one beat) and
        does nothing else — no promotion, no claim, no attempt, no backend
        call, and the run row stays open."""
        conn, path = _mk_db(state, "dry")
        _mk_items(conn, [("i_dry000000001", "out1.txt"), ("i_dry000000002", "out2.txt")])

        status = lifecycle.run_loop(
            conn,
            path,
            RUN_ID,
            _Untouchable(),
            tmp_path / "never-entered",
            now=NOW,
            control_root=state,
        )
        assert status == "dry"
        # pending, not ready: promote_ready never ran, let alone a claim.
        assert _states(conn) == {
            "i_dry000000001": "pending",
            "i_dry000000002": "pending",
        }
        assert conn.execute("SELECT COUNT(*) FROM attempt").fetchone() == (0,)
        assert [e["type"] for e in read_events(path)] == [
            "run.started",
            "loop.heartbeat",
        ]
        (ended_at,) = conn.execute(
            "SELECT ended_at FROM run WHERE id = ?", (RUN_ID,)
        ).fetchone()
        assert ended_at is None
        conn.close()

    def test_dry_is_repeatable_without_duplicating_run_started(
        self, state, tmp_path
    ):
        conn, path = _mk_db(state, "dry")
        root = tmp_path / "never-entered"
        for _ in range(2):
            assert (
                lifecycle.run_loop(
                    conn,
                    path,
                    RUN_ID,
                    _Untouchable(),
                    root,
                    now=NOW,
                    control_root=state,
                )
                == "dry"
            )
        types = [e["type"] for e in read_events(path)]
        assert types.count("run.started") == 1
        conn.close()


class TestOneItemPerGoAhead:
    @pytest.mark.parametrize("preset_name", ["supervised", "review-gated"])
    def test_pauses_at_the_boundary_then_finishes(
        self, state, repo, preset_name
    ):
        """auto_continue off: each run_loop call is one go-ahead. The first
        completes item 1 and pauses with item 2 unrun and the run open; the
        second completes item 2 and ends the run goal_verified — a finished
        run never pauses."""
        conn, path = _mk_db(state, preset_name)
        _mk_items(
            conn, [("i_gate00000001", "out1.txt"), ("i_gate00000002", "out2.txt")]
        )

        first = lifecycle.run_loop(
            conn,
            path,
            RUN_ID,
            FauxBackend(script=_item_script("out1.txt")),
            repo,
            now=NOW,
            control_root=state,
        )
        assert first == "paused"
        assert _states(conn) == {
            "i_gate00000001": "done",
            "i_gate00000002": "ready",
        }
        assert (repo / "out1.txt").exists() and not (repo / "out2.txt").exists()
        (ended_at,) = conn.execute(
            "SELECT ended_at FROM run WHERE id = ?", (RUN_ID,)
        ).fetchone()
        assert ended_at is None

        second = lifecycle.run_loop(
            conn,
            path,
            RUN_ID,
            FauxBackend(script=_item_script("out2.txt") + _audit_ok()),
            repo,
            now=NOW,
            control_root=state,
        )
        assert second == "goal_verified"
        assert (repo / "out2.txt").exists()
        conn.close()

    def test_full_runs_both_items_in_one_call(self, state, repo):
        """The default preset's behaviour is the pre-preset behaviour."""
        conn, path = _mk_db(state, "full")
        _mk_items(
            conn, [("i_full00000001", "out1.txt"), ("i_full00000002", "out2.txt")]
        )
        status = lifecycle.run_loop(
            conn,
            path,
            RUN_ID,
            FauxBackend(
                script=_item_script("out1.txt")
                + _item_script("out2.txt")
                + _audit_ok()
            ),
            repo,
            now=NOW,
            control_root=state,
        )
        assert status == "goal_verified"
        conn.close()


class TestUnknownPresetRefused:
    def test_refused_before_any_state_is_touched(self, state, tmp_path):
        """resolve at driver start IS the enforcement the missing schema
        CHECK would give: no run.started, no beat, nothing claimed."""
        conn, path = _mk_db(state, "semi")
        _mk_items(conn, [("i_bad000000001", "out1.txt")])
        with pytest.raises(UnknownPreset):
            lifecycle.run_loop(
                conn,
                path,
                RUN_ID,
                _Untouchable(),
                tmp_path / "never-entered",
                now=NOW,
                control_root=state,
            )
        assert not path.exists() or read_events(path) == []
        assert _states(conn) == {"i_bad000000001": "pending"}
        conn.close()


# --- the auto_grow gate -----------------------------------------------------


class TestGrowGate:
    def _seed_open_run(self, conn):
        with conn:
            conn.execute(
                "INSERT INTO run (id, prompt, mode, goal, disposition, backend,"
                " model, preset, started_at) VALUES (?, 'p', 'open', 'g',"
                " 'create', 'faux', 'faux-1', 'full', ?)",
                (RUN_ID, NOW),
            )
        seed = plan_item_id(RUN_ID, 0)
        load_checklist(
            conn,
            RUN_ID,
            Checklist(
                mode="open",
                items=(
                    ChecklistItem(
                        id=seed,
                        ordinal=0,
                        statement="probe a",
                        kind="inquiry",
                        owner="agent",
                        bears_on="starts the search",
                        deps=(),
                        verify=(VerifySpec(command="true"),),
                    ),
                ),
            ),
            created_at=NOW,
        )

    def _grow(self, conn, path, root, preset):
        return grow_frontier(
            conn,
            path,
            RUN_ID,
            [
                {
                    "statement": "probe b",
                    "kind": "inquiry",
                    "owner": "agent",
                    "bears_on": "narrows the search",
                    "verify": [{"command": "true"}],
                }
            ],
            root=root,
            generated_at=GENERATED_AT,
            created_at=NOW,
            preset=preset,
        )

    @pytest.mark.parametrize("preset_name", ["supervised", "dry"])
    def test_withheld_auto_grow_refuses_before_side_effects(
        self, tmp_path, preset_name
    ):
        conn = open_db(tmp_path)
        path = events_path(tmp_path)
        self._seed_open_run(conn)
        with pytest.raises(AutonomyRefused):
            self._grow(conn, path, tmp_path, PRESETS[preset_name])
        (count,) = conn.execute("SELECT COUNT(*) FROM item").fetchone()
        assert count == 1  # the frontier did not move
        conn.close()

    @pytest.mark.parametrize(
        "preset", [None, PRESETS["full"], PRESETS["review-gated"]]
    )
    def test_permitted_and_ungated_growth_proceed(self, tmp_path, preset):
        """None (every pre-preset caller) and any bundle granting auto_grow
        leave grow_frontier's behaviour untouched."""
        conn = open_db(tmp_path)
        path = events_path(tmp_path)
        self._seed_open_run(conn)
        result = self._grow(conn, path, tmp_path, preset)
        assert len(result.added) == 1
        conn.close()


# --- the auto_decide gate ---------------------------------------------------


def _spec_args(assumptions):
    return {
        "goal": "Build a CLI that syncs bookmarks between two browsers.",
        "mode": "closed",
        "mode_reason": "the end state is enumerable up front",
        # A criterion that fails against the empty tree these tests interpret
        # against. `true` was here until INTERPRET began refusing a command
        # whose exit status cannot be non-zero, which `true`'s cannot: the
        # gate under test is auto_decide, and a fixture that trips a different
        # refusal on the way to it tests the other one.
        "acceptance": [
            {"criterion": "the artifact exists", "command": "test -f out1.txt"}
        ],
        "scope": ["bookmark sync CLI"],
        "out_of_scope": ["a browser extension"],
        "environment": [],
        "assumptions": assumptions,
    }


AMBIGUITY = [
    {
        "ambiguity": "storage backend unspecified",
        "choice": "sqlite",
        "rejected": "flat json file",
        "reversal_cost": "cheap",
    }
]


def _interpret(root, args, preset):
    # INTERPRET now inserts its assumption rows (D8), so it needs a connection
    # and a run row for them to reference.
    conn = open_db(root)
    with conn:
        conn.execute(
            "INSERT INTO run (id, prompt, mode, goal, disposition, backend, model,"
            " started_at) VALUES (?, 'p', 'closed', 'g', 'create', 'faux',"
            " 'faux-1', ?)",
            (RUN_ID, NOW),
        )
    return interpret(
        "sync my bookmarks",
        [],
        FauxBackend(script=[tool_call_response([("emit_spec", args)])]),
        conn,
        run_id=RUN_ID,
        root=root,
        generated_at=GENERATED_AT,
        recorded_at=NOW,
        preset=preset,
    )


class TestDecideGate:
    def test_ambiguity_halts_instead_of_writing(self, tmp_path):
        """SPEC.md §1: auto_decide off means ambiguity is the operator's.
        Refused before a single file lands — no half-delivered SPEC.md."""
        with pytest.raises(AutonomyRefused):
            _interpret(tmp_path, _spec_args(AMBIGUITY), PRESETS["supervised"])
        assert not (tmp_path / "SPEC.md").exists()
        assert not (tmp_path / "ASSUMPTIONS.md").exists()

    def test_unambiguous_interpretation_proceeds(self, tmp_path):
        """Nothing to decide: the gate has nothing to withhold."""
        result = _interpret(tmp_path, _spec_args([]), PRESETS["supervised"])
        assert result.assumptions == ()
        assert (tmp_path / "SPEC.md").exists()

    def test_granted_and_ungated_paths_write_assumptions(self, tmp_path):
        for sub, preset in (("full", PRESETS["full"]), ("none", None)):
            root = tmp_path / sub
            root.mkdir()
            result = _interpret(root, _spec_args(AMBIGUITY), preset)
            assert len(result.assumptions) == 1
            assert (root / "ASSUMPTIONS.md").exists()
