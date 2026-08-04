"""An open run grows its own frontier, from the loop a real run goes through.

`plan.grow_frontier` shipped complete: core-plan #20, the five SPEC.md §2
validations on the merged set, the dead-end ledger consulted first, an autonomy
gate, and `tests/test_grow_frontier.py` over all of it. Its callers were
`plimsoll/e2e_open.py` and those tests, and nothing else: not `run_loop`, not a
CLI subcommand, not a step tool. So on a real open run the checklist frozen at
PLAN was the checklist the run died with, and `plan.ruled_out_ledger` was a
second mechanism dead behind the first, since nothing that grows means nothing
to gate.

LATER.md, "The failure mode of this codebase is unreachable machinery":

    What is missing is a test that starts where a real caller starts -- the CLI
    argv, the rendered prompt, the run row -- and asserts the mechanism is
    reached.

So every test here starts at `lifecycle.run_loop` with a run row and a scripted
backend, never at `grow_frontier`. A unit test over the function is exactly
what this codebase already had.

The `-k "growth and control"` selector reaches the negative controls: the
module name carries "growth", and each control names itself.
"""

from __future__ import annotations

import inspect
import json
import subprocess

import pytest

from plimsoll import bounds, lifecycle, plan, presets, progress
from plimsoll.db import open_db
from plimsoll.events import events_path, read_events
from plimsoll.faux_backend import FauxBackend, text_response, tool_call_response
from plimsoll.findings import record_finding
from plimsoll.interpret import read_spec_bullets
from plimsoll.plan import item_id

RUN_ID = "r_0f0f0f0f0f0f"
NOW = 1_753_747_200
GENERATED_AT = "2026-07-29T00:00:00Z"

SEED = item_id(RUN_ID, 0)
GROWN = item_id(RUN_ID, 1)
CLAIM = "the first probe answered"
DEAD_END = "the second route does not exist"
OUT_OF_SCOPE = "installing or repairing anything"


# --- fixtures ---------------------------------------------------------------


def _git(root, *args):
    return subprocess.run(
        ["git", "-C", str(root), *args], capture_output=True, text=True, check=True
    ).stdout


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-q")
    _git(root, "config", "user.name", "growth-test")
    _git(root, "config", "user.email", "growth-test@example.invalid")
    _git(root, "config", "commit.gpgsign", "false")
    (root / "README.md").write_text("hello repo\n", encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "initial")
    return root


@pytest.fixture
def state(tmp_path):
    """State beside the worktree, so `git add -A` never sweeps harness state."""
    return tmp_path / "state"


def _open_run(state, mode: str = "open", preset: str = "full"):
    # These runs are built without INTERPRET, so they record no acceptance
    # criteria and there is nothing at the ending that could verify the goal.
    # Since schema v21 an open run in that state ends `goal_unverified`
    # (`lifecycle.goal_verdict`): SPEC.md §1 says an open run is done when the
    # goal verifies or you stop it, and running out of frontier is neither.
    # The closed control below still ends `goal_verified`, because a closed run
    # is done when every item ticks and every item ticked.
    conn = open_db(state)
    with conn:
        conn.execute(
            "INSERT INTO run (id, prompt, mode, goal, disposition, backend, model,"
            " preset, started_at) VALUES (?, 'p', ?, 'establish which of the two"
            " routes answers the question', 'create', 'faux', 'faux-1', ?, ?)",
            (RUN_ID, mode, preset, NOW),
        )
    return conn, events_path(state)


def _seed_item(conn, *, statement: str = "probe the first route"):
    """The one item PLAN froze, and the freeze after it: the v3/v6 triggers
    forbid attaching a verify to a frozen item, so rows land first and
    `frozen` is set last, exactly as `load_checklist` does it."""
    with conn:
        conn.execute(
            "INSERT INTO item (id, run_id, ordinal, statement, kind, owner,"
            " bears_on, state, consecutive_failures, frozen, created_at)"
            " VALUES (?, ?, 0, ?, 'inquiry', 'agent', 'answers the goal for the"
            " first route', 'ready', 0, 0, ?)",
            (SEED, RUN_ID, statement, NOW),
        )
        conn.execute(
            "INSERT INTO verify_cmd (id, item_id, command, timeout_s)"
            " VALUES ('v_seed_0', ?, 'test -f out1.txt', 60)",
            (SEED,),
        )
        conn.execute("UPDATE item SET frozen = 1 WHERE run_id = ?", (RUN_ID,))


def _record(conn, path, repo, *, status="established", claim=CLAIM, obstruction=None):
    record_finding(
        conn,
        path,
        RUN_ID,
        status=status,
        claim=claim,
        evidence="the probe exited 0",
        obtained_by=f"item {SEED} verify",
        obstruction=obstruction,
        item_id=SEED,
        root=repo,
        generated_at=GENERATED_AT,
        recorded_at=NOW,
    )


def _write_spec(repo):
    """SPEC.md as INTERPRET renders it: growth reads its boundary back out."""
    (repo / "SPEC.md").write_text(
        "<!-- plimsoll: run=r_0f0f0f0f0f0f generated=2026-07-29T00:00:00Z"
        " regenerable=true -->\n"
        "## Goal\n\nestablish which of the two routes answers the question\n\n"
        "## Mode\n\nopen - what is knowable up front is the question\n\n"
        "## Acceptance\n\n- a findings ledger exists - `test -f FINDINGS.md`\n\n"
        "## Scope\n\n- probing the two named routes\n\n"
        f"## Out of scope\n\n- {OUT_OF_SCOPE}\n\n"
        "## Environment\n\n- (none)\n",
        encoding="utf-8",
    )


# --- scripted backend pieces ------------------------------------------------


def _item_script(n: int) -> list:
    """PREPARE, EXECUTE, note, COMMIT summary: one item, four replies."""
    return [
        text_response(f"plan: write out{n}.txt"),
        tool_call_response(
            [("write_file", {"path": f"out{n}.txt", "content": f"probed {n}\n"})]
        ),
        text_response(f"wrote out{n}.txt"),
        text_response(f"summary: out{n}.txt added"),
    ]


def _grow_reply(statement: str, *, out: int = 2, deps: list | None = None) -> list:
    return [
        tool_call_response(
            [
                (
                    "emit_growth",
                    {
                        "reason": "the first result opens exactly this question",
                        "items": [
                            {
                                "statement": statement,
                                "kind": "inquiry",
                                "owner": "agent",
                                "bears_on": "narrows the goal from what was established",
                                "deps": deps if deps is not None else [SEED],
                                "verify": [{"command": f"test -f out{out}.txt"}],
                            }
                        ],
                    },
                )
            ]
        )
    ]


def _done_reply() -> list:
    return [
        tool_call_response(
            [
                (
                    "emit_growth",
                    {
                        "goal_reached": True,
                        "reason": "the established findings answer the goal",
                        "items": [],
                    },
                )
            ]
        )
    ]


def _audit_ok() -> list:
    return [tool_call_response([("emit_audit", {"findings": []})])]


# --- shared assertions ------------------------------------------------------


def _items(conn) -> list[tuple[str, str, str]]:
    return conn.execute(
        "SELECT id, statement, state FROM item WHERE run_id = ? ORDER BY ordinal",
        (RUN_ID,),
    ).fetchall()


def _growth_events(path) -> list[dict]:
    return [
        event["data"]["growth"]
        for event in read_events(path)
        if event["type"] == "plan.frozen" and "growth" in event["data"]
    ]


def _growth_turn_events(path) -> list[dict]:
    return [e["data"] for e in read_events(path) if e["type"] == "growth.turn"]


def _run_ended(path) -> dict:
    return [e for e in read_events(path) if e["type"] == "run.ended"][0]["data"]


def assert_frontier_grew(conn, path) -> None:
    """The load-bearing assertion, shared with its control below.

    Shared rather than restated so the control exercises the same checker the
    tests trust: a checker that could never report failure would satisfy every
    assertion in this file while proving nothing.
    """
    rows = _items(conn)
    assert len(rows) > 1, "the frontier did not grow"
    assert [state for _, _, state in rows] == ["done"] * len(rows), (
        "a grown item was added but never executed"
    )
    assert _growth_events(path), "growth left no record in the event stream"


# --- the defect, at the loop --------------------------------------------------


class TestGrowthFromTheLoop:
    def test_an_open_run_extends_its_frontier_and_executes_what_it_added(
        self, repo, state
    ):
        """The whole defect, at the seam a real run reaches it through.

        One frozen item, one established finding, and a planner that answers
        the growth boundary with the question that finding opened. Before this
        wiring existed, `run_loop` reached "nothing ready, everything done" on
        an open run and ended it `goal_verified` on the checklist PLAN froze:
        this run finished with one item and the second was never proposed,
        never mind executed.
        """
        conn, path = _open_run(state)
        _seed_item(conn)
        _write_spec(repo)
        _record(conn, path, repo)

        backend = FauxBackend(
            script=(
                _item_script(1)
                + _grow_reply("probe the second route")
                + _item_script(2)
                + _done_reply()
                + _audit_ok()
            )
        )
        status = lifecycle.run_loop(
            conn, path, RUN_ID, backend, repo, now=NOW, control_root=state
        )

        assert status == "goal_unverified"
        assert_frontier_grew(conn, path)
        rows = _items(conn)
        assert [iid for iid, _, _ in rows] == [SEED, GROWN]
        assert rows[1][1] == "probe the second route"
        # The grown item really ran: its verify was `test -f out2.txt` and the
        # step that satisfied it wrote the file.
        assert (repo / "out2.txt").exists()
        # ...and it depended on an existing item by id, which is the growth
        # dep form PLAN itself has no way to express.
        assert conn.execute(
            "SELECT depends_on FROM item_dep WHERE item_id = ?", (GROWN,)
        ).fetchall() == [(SEED,)]

    def test_the_frontier_did_not_grow_when_the_loop_never_asked_control(
        self, repo, state, monkeypatch
    ):
        """Control: the same checker, over the loop as it behaved pre-fix.

        `consider_growth` is stubbed to the answer the old `run_loop` gave by
        construction, which was to never ask at all. Everything else about the
        run is identical, and `assert_frontier_grew` must go red. A test that
        passed in both worlds would be evidence of nothing, which is the exact
        failure LATER.md names: a mechanism covered by tests that its real
        caller never reaches.
        """
        conn, path = _open_run(state)
        _seed_item(conn)
        _write_spec(repo)
        _record(conn, path, repo)
        monkeypatch.setattr(
            plan,
            "consider_growth",
            lambda *a, **k: plan.GrowthDecision((), "stubbed: never asked", 0),
        )

        backend = FauxBackend(script=_item_script(1) + _audit_ok())
        status = lifecycle.run_loop(
            conn, path, RUN_ID, backend, repo, now=NOW, control_root=state
        )

        assert status == "goal_unverified"
        with pytest.raises(AssertionError, match="the frontier did not grow"):
            assert_frontier_grew(conn, path)
        assert _run_ended(path)["growth"] == {
            "rounds": 0,
            "declined": "stubbed: never asked",
        }

    def test_growth_is_recorded_where_the_operator_reads(self, repo, state):
        """A moved denominator that nothing announces is the harm §1 freezes
        against. Three readers, because the operator may be at any one."""
        conn, path = _open_run(state)
        _seed_item(conn)
        _write_spec(repo)
        _record(conn, path, repo)
        lifecycle.run_loop(
            conn,
            path,
            RUN_ID,
            FauxBackend(
                script=(
                    _item_script(1)
                    + _grow_reply("probe the second route")
                    + _item_script(2)
                    + _done_reply()
                    + _audit_ok()
                )
            ),
            repo,
            now=NOW,
            control_root=state,
        )

        # 1. the event stream
        (growth,) = _growth_events(path)
        assert growth["round"] == 1
        assert growth["added"] == [GROWN]
        assert growth["statements"] == ["probe the second route"]

        # 2. `checklist.yaml`, re-rendered whole as SCHEMA.md §2's projection
        assert "probe the second route" in (repo / "checklist.yaml").read_text()

        # 3. `progress`, which must not report a total that silently moved
        report = progress.render_progress(conn, now=NOW)
        assert "frontier grown 1x: 1 at PLAN, 1 added since" in report
        assert progress.growth_so_far(conn, RUN_ID) == (1, 1)

    def test_the_run_ended_event_says_why_the_frontier_stopped(self, repo, state):
        conn, path = _open_run(state)
        _seed_item(conn)
        _write_spec(repo)
        _record(conn, path, repo)
        lifecycle.run_loop(
            conn,
            path,
            RUN_ID,
            FauxBackend(script=_item_script(1) + _done_reply() + _audit_ok()),
            repo,
            now=NOW,
            control_root=state,
        )
        ended = _run_ended(path)
        assert ended["end_reason"] == "goal_unverified"
        assert "the established findings answer the goal" in ended["growth"]["declined"]


# --- what must not happen ----------------------------------------------------


class TestBounds:
    def test_a_closed_run_is_never_asked_to_grow_control(self, repo, state):
        """Control: the same loop, the same boundary, a closed run.

        SPEC.md §1: a closed run's checklist is "full, frozen at PLAN" and it
        is done "when every item ticks". The freeze is the control, and growth
        must not reach it even as a question -- the script carries no growth
        reply at all, so a call would raise `FauxScriptExhausted` rather than
        pass quietly.
        """
        conn, path = _open_run(state, mode="closed")
        _seed_item(conn)
        _write_spec(repo)
        _record(conn, path, repo)

        status = lifecycle.run_loop(
            conn,
            path,
            RUN_ID,
            FauxBackend(script=_item_script(1) + _audit_ok()),
            repo,
            now=NOW,
            control_root=state,
        )
        assert status == "goal_verified"
        assert len(_items(conn)) == 1
        assert _growth_events(path) == []
        assert "growth" not in _run_ended(path)

    def test_an_open_run_that_keeps_growing_still_terminates(
        self, repo, state, monkeypatch
    ):
        """The cap, exercised through the loop with a planner that never stops.

        The cap is patched to 1 so the test spends two items rather than four;
        the mechanism under test is that some finite number ends it, not the
        number. The shipped value is asserted separately below.
        """
        monkeypatch.setattr(plan, "MAX_GROWTH_ROUNDS", 1)
        conn, path = _open_run(state)
        _seed_item(conn)
        _write_spec(repo)
        _record(conn, path, repo)

        # The planner is willing to grow forever: only one growth reply is
        # scripted, so if the cap did not hold, the second boundary would ask
        # again and the faux backend would raise rather than loop silently.
        backend = FauxBackend(
            script=(
                _item_script(1)
                + _grow_reply("probe the second route")
                + _item_script(2)
                + _audit_ok()
            )
        )
        status = lifecycle.run_loop(
            conn, path, RUN_ID, backend, repo, now=NOW, control_root=state
        )
        assert status == "goal_unverified"
        assert len(_items(conn)) == 2
        assert "already grown 1 time(s)" in _run_ended(path)["growth"]["declined"]

    def test_the_shipped_cap_is_finite_and_small(self):
        """The number the loop actually ships with, asserted where it is read.

        SPEC.md §5 says an open run has no automatic end and the ceiling is
        what makes that safe; this cap is a backstop under that, not a
        replacement for it, so it has to be small enough to bound an
        unattended run and large enough for a finding to open a question that
        opens another.
        """
        assert 1 <= plan.MAX_GROWTH_ROUNDS <= 5

    def test_a_preset_withholding_auto_grow_does_not_ask(self, repo, state):
        """SPEC.md §1's flag table: "open runs cannot extend the frontier
        unaided". `supervised` withholds `auto_grow`, and the script carries no
        growth reply, so asking at all would raise."""
        assert not presets.resolve("supervised").auto_grow
        conn, path = _open_run(state, preset="supervised")
        _seed_item(conn)
        _write_spec(repo)
        _record(conn, path, repo)

        status = lifecycle.run_loop(
            conn,
            path,
            RUN_ID,
            FauxBackend(script=_item_script(1) + _audit_ok()),
            repo,
            now=NOW,
            control_root=state,
        )
        assert status == "goal_unverified"
        assert len(_items(conn)) == 1
        assert "withholds auto_grow" in _run_ended(path)["growth"]["declined"]

    def test_a_run_with_no_findings_is_not_asked_what_to_grow(self, repo, state):
        """SPEC.md §7 makes findings an open run's currency, and growth is
        asked what they opened up. With none, the only available answer is
        invented sub-problems -- so the question is not asked, and no model
        call is spent on it."""
        conn, path = _open_run(state)
        _seed_item(conn)
        _write_spec(repo)

        status = lifecycle.run_loop(
            conn,
            path,
            RUN_ID,
            FauxBackend(script=_item_script(1) + _audit_ok()),
            repo,
            now=NOW,
            control_root=state,
        )
        assert status == "goal_unverified"
        assert "nothing to grow from" in _run_ended(path)["growth"]["declined"]

    def test_the_dead_end_ledger_refuses_a_re_proposal_from_the_loop(
        self, repo, state
    ):
        """The second mechanism that was dead behind the first.

        `plan.ruled_out_ledger` gates re-planning so a run cannot re-propose an
        approach it has ruled out. With nothing growing, nothing was gated.
        Here the planner proposes a ruled-out claim verbatim, the growth is
        refused with nothing written, and the run ends saying so.
        """
        conn, path = _open_run(state)
        _seed_item(conn)
        _write_spec(repo)
        _record(conn, path, repo)
        _record(
            conn,
            path,
            repo,
            status="ruled_out",
            claim=DEAD_END,
            obstruction="no such route exists",
        )

        status = lifecycle.run_loop(
            conn,
            path,
            RUN_ID,
            FauxBackend(
                script=_item_script(1) + _grow_reply(DEAD_END) + _audit_ok()
            ),
            repo,
            now=NOW,
            control_root=state,
        )
        assert status == "goal_unverified"
        assert len(_items(conn)) == 1, "a ruled-out statement entered the frontier"
        declined = _run_ended(path)["growth"]["declined"]
        assert "RuledOutStatement" in declined and DEAD_END in declined

    def test_a_restated_frontier_item_is_refused_from_the_loop(self, repo, state):
        """A planner out of ideas restates what the frontier already holds.

        Nothing in the five §2 validations makes statements unique, so
        `grow_frontier` would add it, the loop would run it again, and the run
        would arrive back at this boundary with the same question and one more
        round spent.
        """
        conn, path = _open_run(state)
        _seed_item(conn)
        _write_spec(repo)
        _record(conn, path, repo)

        status = lifecycle.run_loop(
            conn,
            path,
            RUN_ID,
            FauxBackend(
                script=(
                    _item_script(1)
                    + _grow_reply("probe the first route", deps=[])
                    + _audit_ok()
                )
            ),
            repo,
            now=NOW,
            control_root=state,
        )
        assert status == "goal_unverified"
        assert len(_items(conn)) == 1
        assert "already holds" in _run_ended(path)["growth"]["declined"]

    def test_a_growth_turn_without_a_tool_call_ends_the_run_rather_than_killing_it(
        self, repo, state
    ):
        """A run that finished all its work must not die over an extension it
        did not need. The reply is prose, the frontier does not move, and the
        run ends the way it would have ended anyway."""
        conn, path = _open_run(state)
        _seed_item(conn)
        _write_spec(repo)
        _record(conn, path, repo)

        status = lifecycle.run_loop(
            conn,
            path,
            RUN_ID,
            FauxBackend(
                script=(
                    _item_script(1)
                    + [text_response("I think we are finished here")]
                    + _audit_ok()
                )
            ),
            repo,
            now=NOW,
            control_root=state,
        )
        assert status == "goal_unverified"
        assert "no emit_growth call" in _run_ended(path)["growth"]["declined"]


# --- growth.turn metering (schema v23) ---------------------------------------


class TestGrowthTurnMetering:
    """`plan.consider_growth` calls a real, billed backend every round; until
    schema v23 that cost went nowhere, per ROADMAP item 6. `growth.turn` is
    the record, and it must fire for every path that reaches `turn.send()`
    (grown or declined) and never for the refusals that precede it (nothing
    was spent to record)."""

    def test_a_successful_grow_is_metered(self, repo, state):
        conn, path = _open_run(state)
        _seed_item(conn)
        _write_spec(repo)
        _record(conn, path, repo)

        status = lifecycle.run_loop(
            conn,
            path,
            RUN_ID,
            FauxBackend(
                script=_item_script(1)
                + _grow_reply("probe the second route")
                + _item_script(2)
                + _done_reply()
                + _audit_ok()
            ),
            repo,
            now=NOW,
            control_root=state,
        )
        assert status == "goal_unverified"  # no INTERPRET-recorded acceptance
        turns = _growth_turn_events(path)
        assert [t["grew"] for t in turns] == [True, False]
        assert turns[0]["round"] == 1
        assert turns[0]["reason"] is None
        assert turns[0]["model"] == "faux-1"
        # FauxBackend's default: `tool_call_response`'s `cost_usd=0.0`, not
        # None, so this is a metered $0 call, not an unmetered one: the
        # distinction `bounds.run_spend_usd` itself is built to preserve.
        assert turns[0]["cost_usd"] == 0.0

    def test_a_decline_after_the_call_is_still_metered(self, repo, state):
        """The restated-item refusal: the model was asked, answered, and paid
        for, even though `grow_frontier` never ran. Same shape covers the
        dead-end-ledger refusal and the no-tool-call refusal above: all three
        reach `turn.send()` before declining."""
        conn, path = _open_run(state)
        _seed_item(conn)
        _write_spec(repo)
        _record(conn, path, repo)

        status = lifecycle.run_loop(
            conn,
            path,
            RUN_ID,
            FauxBackend(
                script=_item_script(1)
                + _grow_reply("probe the first route", deps=[])
                + _audit_ok()
            ),
            repo,
            now=NOW,
            control_root=state,
        )
        assert status == "goal_unverified"
        turns = _growth_turn_events(path)
        assert len(turns) == 1
        assert turns[0]["grew"] is False
        assert "already holds" in turns[0]["reason"]

    def test_a_refusal_before_the_call_is_not_metered_preset_control(
        self, repo, state
    ):
        """Negative control: the preset gate fires before `turn.send()`, so no
        model call happened and `growth.turn` must not appear. A backend with
        no growth reply scripted would raise `FauxScriptExhausted` if this
        boundary called it anyway (the same guarantee the existing preset
        test above already leans on), checked here from the event side."""
        conn, path = _open_run(state, preset="supervised")
        _seed_item(conn)
        _write_spec(repo)
        _record(conn, path, repo)

        status = lifecycle.run_loop(
            conn,
            path,
            RUN_ID,
            FauxBackend(script=_item_script(1) + _audit_ok()),
            repo,
            now=NOW,
            control_root=state,
        )
        assert status == "goal_unverified"
        assert "withholds auto_grow" in _run_ended(path)["growth"]["declined"]
        assert _growth_turn_events(path) == []

    def test_a_refusal_before_the_call_is_not_metered_no_findings_control(
        self, repo, state
    ):
        """The other before-the-call refusal: nothing established or ruled
        out, so the question is not worth asking. Same negative control."""
        conn, path = _open_run(state)
        _seed_item(conn)
        _write_spec(repo)

        status = lifecycle.run_loop(
            conn,
            path,
            RUN_ID,
            FauxBackend(script=_item_script(1) + _audit_ok()),
            repo,
            now=NOW,
            control_root=state,
        )
        assert status == "goal_unverified"
        assert "nothing to grow from" in _run_ended(path)["growth"]["declined"]
        assert _growth_turn_events(path) == []

    def test_a_priced_growth_round_reaches_the_dollar_ceiling(self, repo, state):
        """End to end: a growth round's real cost, read back through
        `bounds.run_spend_usd`, the function SPEC.md §5's ceiling actually
        calls. This is the gap ROADMAP item 6 named directly."""
        conn, path = _open_run(state)
        _seed_item(conn)
        _write_spec(repo)
        _record(conn, path, repo)

        priced_grow = [
            tool_call_response(
                [
                    (
                        "emit_growth",
                        {
                            "reason": "the first result opens exactly this question",
                            "items": [
                                {
                                    "statement": "probe the second route",
                                    "kind": "inquiry",
                                    "owner": "agent",
                                    "bears_on": "narrows the goal",
                                    "deps": [SEED],
                                    "verify": [{"command": "test -f out2.txt"}],
                                }
                            ],
                        },
                    )
                ],
                cost_usd=0.42,
            )
        ]
        status = lifecycle.run_loop(
            conn,
            path,
            RUN_ID,
            FauxBackend(
                script=_item_script(1)
                + priced_grow
                + _item_script(2)
                + _done_reply()
                + _audit_ok()
            ),
            repo,
            now=NOW,
            control_root=state,
        )
        assert status == "goal_unverified"  # no INTERPRET-recorded acceptance
        assert bounds.run_spend_usd(conn, RUN_ID) >= 0.42


# --- what growth is given ----------------------------------------------------


class TestWhatGrowthIsGiven:
    def test_the_rendered_growth_prompt_carries_the_findings_and_the_boundary(
        self, repo, state
    ):
        """Asserted on the prompt the backend was actually sent, per LATER.md's
        recommendation: a mechanism reached only by a caller the test supplies
        itself is what this whole fix is repairing.

        SPEC.md §7 sets what an open run reports and therefore what growth is
        given: the frozen goal verbatim, what is established with its evidence,
        what is ruled out with its obstruction, and the frontier with each
        item's bears-on. The out-of-scope list from SPEC.md rides with it.
        """
        conn, path = _open_run(state)
        _seed_item(conn)
        _write_spec(repo)
        _record(conn, path, repo)
        _record(
            conn,
            path,
            repo,
            status="ruled_out",
            claim=DEAD_END,
            obstruction="no such route exists",
        )

        backend = FauxBackend(script=_item_script(1) + _done_reply() + _audit_ok())
        lifecycle.run_loop(
            conn, path, RUN_ID, backend, repo, now=NOW, control_root=state
        )

        # Call 5 is the growth turn: four item steps precede it.
        growth_call = backend.calls[4]
        assert [tool["name"] for tool in growth_call["tools"]] == ["emit_growth"]
        prompt = growth_call["messages"][0]["content"]
        assert "establish which of the two routes answers the question" in prompt
        assert CLAIM in prompt and "the probe exited 0" in prompt
        assert DEAD_END in prompt and "no such route exists" in prompt
        assert "answers the goal for the first route" in prompt
        assert "test -f FINDINGS.md" in prompt
        assert "growth round 1 of at most" in prompt

    def test_the_out_of_scope_list_reaches_the_growth_prompt(self, repo, state):
        """INTERPRET's `out_of_scope` had no consumer in the code at all.

        It is fed to growth as a stated boundary and deliberately not enforced
        mechanically: the entries are free-text noun phrases with nothing
        constraining their form, so a mechanical match would refuse honest
        items on a shared word and pass dishonest ones that avoided it. What
        SPEC.md §1 does specify mechanically is `bears_on` -- "items that
        cannot state it do not enter the frontier" -- and that is enforced on
        every grown item by validation 4.
        """
        conn, path = _open_run(state)
        _seed_item(conn)
        _write_spec(repo)
        _record(conn, path, repo)

        backend = FauxBackend(script=_item_script(1) + _done_reply() + _audit_ok())
        lifecycle.run_loop(
            conn, path, RUN_ID, backend, repo, now=NOW, control_root=state
        )
        prompt = backend.calls[4]["messages"][0]["content"]
        assert "OUT OF SCOPE" in prompt
        assert OUT_OF_SCOPE in prompt

    def test_an_item_that_cannot_state_how_it_bears_on_the_goal_is_refused(
        self, repo, state
    ):
        """The gate that IS mechanical, reached from the loop (validation 4)."""
        conn, path = _open_run(state)
        _seed_item(conn)
        _write_spec(repo)
        _record(conn, path, repo)

        naked = {
            "statement": "probe the second route",
            "kind": "inquiry",
            "owner": "agent",
            "verify": [{"command": "test -f out2.txt"}],
        }
        status = lifecycle.run_loop(
            conn,
            path,
            RUN_ID,
            FauxBackend(
                script=(
                    _item_script(1)
                    + [
                        tool_call_response(
                            [("emit_growth", {"reason": "r", "items": [naked]})]
                        )
                    ]
                    + _audit_ok()
                )
            ),
            repo,
            now=NOW,
            control_root=state,
        )
        assert status == "goal_unverified"
        assert len(_items(conn)) == 1
        assert "MissingBearsOn" in _run_ended(path)["growth"]["declined"]

    def test_spec_bullets_survive_every_legal_way_the_file_can_be_absent(
        self, tmp_path
    ):
        """An `adopt` run writes no SPEC.md; an operator's own has whatever
        headings they chose. Growth must not die reading it."""
        assert read_spec_bullets(tmp_path, "Out of scope") == ()
        (tmp_path / "SPEC.md").write_text(
            "## Goal\n\ng\n\n## Out of scope\n\n- (none)\n", encoding="utf-8"
        )
        assert read_spec_bullets(tmp_path, "Out of scope") == ()
        assert read_spec_bullets(tmp_path, "Acceptance") == ()
        (tmp_path / "SPEC.md").write_text(
            "## Out of scope\n\n- a browser extension\n- a second thing\n\n"
            "## Environment\n\n- not this one\n",
            encoding="utf-8",
        )
        assert read_spec_bullets(tmp_path, "Out of scope") == (
            "a browser extension",
            "a second thing",
        )

    def test_a_stall_reaches_the_growth_prompt_but_never_stops_the_run(
        self, repo, state
    ):
        """SPEC.md §3: stall detection "does not end the run". So growth is not
        gated on it -- the signal is put in front of the planner as something
        to answer for, and the planner still decides."""
        conn, path = _open_run(state)
        _seed_item(conn)
        _write_spec(repo)
        _record(conn, path, repo)
        # A stall detected after the last finding: current, not history.
        from plimsoll.events import append_event

        append_event(
            conn,
            path,
            RUN_ID,
            "stall.detected",
            data={"window": 3, "items_since_result": 4, "tried": ["probe again"]},
        )

        backend = FauxBackend(
            script=(
                _item_script(1)
                + _grow_reply("probe the second route")
                + _item_script(2)
                + _done_reply()
                + _audit_ok()
            )
        )
        status = lifecycle.run_loop(
            conn, path, RUN_ID, backend, repo, now=NOW, control_root=state
        )
        prompt = backend.calls[4]["messages"][0]["content"]
        assert "STALL SIGNAL" in prompt and "probe again" in prompt
        # ...and the run grew anyway: the detector reports, it does not stop.
        assert status == "goal_unverified"
        assert len(_items(conn)) == 2


# --- the wiring itself --------------------------------------------------------


def test_grow_frontier_is_reachable_from_the_run_driver():
    """The review-time question LATER.md says to ask, asserted.

    Not a substitute for the loop tests above, and cheap enough to keep: it
    fails the day someone deletes the call site while the unit tests over
    `grow_frontier` keep passing, which is precisely the state this branch
    found the code in.

    Schema v23 split `consider_growth` in two, so the call to `grow_frontier`
    now lives in `_decide_growth` rather than in `consider_growth` itself (see
    that function's own docstring for why: one exit point for the
    `growth.turn` cost event to sit outside of). The chain this test protects
    is `run_loop -> consider_growth -> _decide_growth -> grow_frontier`, so it
    now checks each link rather than the whole chain in one function's source.
    """
    source = inspect.getsource(lifecycle.run_loop)
    assert "plan.consider_growth" in source
    assert "consider_growth" in dir(plan)
    assert "_decide_growth" in inspect.getsource(plan.consider_growth)
    assert "grow_frontier" in inspect.getsource(plan._decide_growth)


def test_the_delegate_path_still_has_a_planner_to_ask(repo, state):
    """`run_loop`'s `backend` is None when the delegate owns the tool loop, so
    growth had nobody to ask on exactly the executor a long open run uses.
    `planner` is that seam; without one, the decline says so rather than
    crashing."""
    conn, path = _open_run(state)
    _seed_item(conn)
    _record(conn, path, repo)
    decision = plan.consider_growth(
        conn,
        path,
        RUN_ID,
        None,
        root=repo,
        generated_at=GENERATED_AT,
        created_at=NOW,
    )
    assert decision.added == ()
    assert "no planner backend" in decision.declined
    assert "planner" in inspect.signature(lifecycle.run_loop).parameters


def test_growth_rounds_are_counted_from_the_stream_not_from_memory(repo, state):
    """A resumed run is a new process. A round counter held in a local would
    hand every resume a fresh growth budget, which is the shape
    `_emit_run_started_once` and `check_run_ceiling` already read back."""
    conn, path = _open_run(state)
    _seed_item(conn)
    assert plan.growth_rounds(conn, RUN_ID) == 0
    with conn:
        conn.execute(
            "INSERT INTO event (run_id, seq, ts, type, data) VALUES"
            " (?, 900, '2026-07-29T00:00:00.000Z', 'plan.frozen', ?)",
            (RUN_ID, json.dumps({"item_count": 1, "commit_sha": None})),
        )
        conn.execute(
            "INSERT INTO event (run_id, seq, ts, type, data) VALUES"
            " (?, 901, '2026-07-29T00:00:00.000Z', 'plan.frozen', ?)",
            (RUN_ID, json.dumps({"item_count": 2, "growth": {"round": 1}})),
        )
    # PLAN's own freeze is not a growth round; the growth freeze is.
    assert plan.growth_rounds(conn, RUN_ID) == 1
