"""The one door in the frozen checklist, and everything it must still refuse.

The freeze (SPEC.md §1) is what makes "22 of 24 complete" mean anything: an
agent that can reword its own tests can always finish. It also made a *wrong*
test permanent, and two runs died on that. A closed run in July asserted a
hand-counted 33 against a true 29 and blocked with the code correct and the
test wrong. Run r_f6dca96683df on 2026-08-01 wrote a verify that counted agent
names from the wrong level of a directory tree, recorded a finding proving the
premise false one item earlier, and walked into it anyway.

So this file is lopsided on purpose. One test shows the door opens. The rest
show it stays shut: without evidence, on a ruled-out finding, on a finding
that names some other verify, on a second amendment, on a no-op amendment, and
at the storage layer even when the Python above it is bypassed entirely. A
door that opens for a determined agent is not a gate, it is a formality, and
the failure mode it invites (treating a hard verify as a wrong one) is far
more expensive than the one it fixes.
"""

from __future__ import annotations

import sqlite3

import pytest

from plimsoll import amend
from plimsoll.db import open_db
from plimsoll.events import events_path
from plimsoll.findings import record_finding

RUN_ID = "r_1234567890ab"
ITEM = "i_00000000000a"
VERIFY = "v_000000000001"
NOW = 1_753_747_200
GOOD = "test $(ls reviews | wc -l) -ge 10"
# The control for GOOD: the same shape against a threshold the tree cannot
# meet, so it fails for the reason a control is supposed to fail for. `false`
# would satisfy the gate too and prove nothing, which is the limit of what any
# mechanical check can see and is said out loud in `plimsoll/amend.py`.
CONTROL = "test $(ls reviews | wc -l) -ge 1000"


@pytest.fixture
def env(tmp_path):
    # `_prove` runs both commands in the run root before writing anything, so
    # the tree the fixture builds is now part of the fixture: ten reviews make
    # GOOD pass and CONTROL fail, which is the legitimate amendment's shape.
    reviews = tmp_path / "reviews"
    reviews.mkdir()
    for n in range(10):
        (reviews / f"{n}.md").write_text("x", encoding="utf-8")
    conn = open_db(tmp_path)
    with conn:
        conn.execute(
            "INSERT INTO run (id, prompt, mode, goal, disposition, backend, model,"
            " started_at) VALUES (?, 'p', 'open', 'g', 'create', 'faux', 'faux-1', ?)",
            (RUN_ID, NOW),
        )
        conn.execute(
            "INSERT INTO item (id, run_id, ordinal, statement, kind, owner, state,"
            " block_kind, block_reason, consecutive_failures, frozen, created_at)"
            " VALUES (?, ?, 0, 'write AXES.md', 'inquiry', 'agent', 'blocked',"
            " 'dependency', 'retry limit reached (2/2)', 2, 0, ?)",
            (ITEM, RUN_ID, NOW),
        )
        conn.execute(
            "INSERT INTO verify_cmd (id, item_id, command, timeout_s)"
            " VALUES (?, ?, 'test $(ls . | wc -l) -ge 10', 600)",
            (VERIFY, ITEM),
        )
        # Frozen last: PLAN's real order, and the triggers refuse inserts after.
        conn.execute("UPDATE item SET frozen = 1 WHERE id = ?", (ITEM,))
    yield conn, events_path(tmp_path), tmp_path
    conn.close()


def _finding(conn, path, root, *, names=VERIFY, status="established", **over):
    kwargs = dict(
        status=status,
        claim=f"the verify {names} counts the wrong directory level",
        evidence="ls . lists 7 structural entries, not the 23 agents",
        obtained_by="ls of the subject tree",
        root=root,
        generated_at="2026-08-01T00:00:00Z",
        recorded_at=NOW,
    )
    if status == "ruled_out":
        kwargs["obstruction"] = "no way to enumerate them from here"
    kwargs.update(over)
    return record_finding(conn, path, RUN_ID, **kwargs)


def _amend(conn, path, root, fid, *, command=GOOD, verify=VERIFY, control=CONTROL):
    return amend.amend_verify(
        conn,
        path,
        RUN_ID,
        root=root,
        verify_cmd_id=verify,
        command=command,
        justified_by=fid,
        negative_control=control,
        now=NOW,
    )


class TestTheDoorOpens:
    def test_an_evidenced_amendment_replaces_the_verify(self, env):
        conn, path, root = env
        fid = _finding(conn, path, root)
        new_id = _amend(conn, path, root, fid)

        row = conn.execute(
            "SELECT command, supersedes, justified_by FROM verify_cmd WHERE id = ?",
            (new_id,),
        ).fetchone()
        assert row == (GOOD, VERIFY, fid)

    def test_the_superseded_verify_is_kept(self, env):
        """Append-only: the old row and any receipt against it survive."""
        conn, path, root = env
        _amend(conn, path, root, _finding(conn, path, root))
        assert conn.execute(
            "SELECT COUNT(*) FROM verify_cmd WHERE item_id = ?", (ITEM,)
        ).fetchone()[0] == 2
        assert conn.execute(
            "SELECT command FROM verify_cmd WHERE id = ?", (VERIFY,)
        ).fetchone()[0] == "test $(ls . | wc -l) -ge 10"

    def test_the_item_is_now_gated_by_the_new_verify_only(self, env):
        """The point of the whole feature. An amended item still held by the
        test that was proved wrong would be a cosmetic correction."""
        conn, path, root = env
        new_id = _amend(conn, path, root, _finding(conn, path, root))
        live = amend.live_verifies(conn, ITEM)
        assert [v["id"] for v in live] == [new_id]
        assert [v["command"] for v in live] == [GOOD]

    def test_unparking_clears_the_failures_that_the_old_verify_caused(self, env):
        conn, path, root = env
        _amend(conn, path, root, _finding(conn, path, root))
        assert amend.unpark(conn, path, RUN_ID, ITEM, now=NOW) is True
        assert conn.execute(
            "SELECT state, consecutive_failures, block_reason FROM item WHERE id = ?",
            (ITEM,),
        ).fetchone() == ("ready", 0, None)

    def test_the_amendment_is_in_the_event_stream(self, env):
        conn, path, root = env
        fid = _finding(conn, path, root)
        new_id = _amend(conn, path, root, fid)
        import json

        (data,) = conn.execute(
            "SELECT data FROM event WHERE type = 'verify.amended'"
        ).fetchone()
        event = json.loads(data)
        assert event["supersedes"] == VERIFY
        assert event["justified_by"] == fid
        assert event["verify_cmd_id"] == new_id

    def test_a_chain_of_amendments_is_allowed(self, env):
        """A correction can itself be wrong; only the last link gates."""
        conn, path, root = env
        first = _amend(conn, path, root, _finding(conn, path, root))
        second_finding = _finding(conn, path, root, names=first)
        second = _amend(
            conn, path, root, second_finding, command="test -s AXES.md", verify=first
        )
        assert [v["id"] for v in amend.live_verifies(conn, ITEM)] == [second]


class TestTheDoorStaysShut:
    def test_an_unknown_finding_is_refused(self, env):
        conn, path, root = env
        with pytest.raises(amend.UnjustifiedAmendment):
            _amend(conn, path, root, "f_000000000000")
        assert len(amend.live_verifies(conn, ITEM)) == 1

    def test_a_ruled_out_finding_cannot_justify_an_amendment(self, env):
        """"I could not make this work" is not "this cannot work"."""
        conn, path, root = env
        fid = _finding(conn, path, root, status="ruled_out")
        with pytest.raises(amend.UnjustifiedAmendment, match="established"):
            _amend(conn, path, root, fid)

    def test_a_finding_that_names_another_verify_is_refused(self, env):
        """Without this the gate is a formality: any established finding
        would unlock any verify, and every run has established findings."""
        conn, path, root = env
        fid = _finding(conn, path, root, names="v_999999999999")
        with pytest.raises(amend.UnjustifiedAmendment, match="does not name"):
            _amend(conn, path, root, fid)

    def test_a_second_amendment_of_the_same_verify_is_refused(self, env):
        conn, path, root = env
        first = _amend(conn, path, root, _finding(conn, path, root))
        with pytest.raises(amend.AlreadyAmended, match=first):
            _amend(conn, path, root, _finding(conn, path, root), command="test -f x")

    def test_an_identical_replacement_is_refused(self, env):
        """An amendment that changes nothing spends the door for nothing, and
        is the shape a confused agent produces when it cannot see the bug."""
        conn, path, root = env
        with pytest.raises(amend.UselessAmendment, match="byte-identical"):
            _amend(
                conn,
                path,
                root,
                _finding(conn, path, root),
                command="test $(ls . | wc -l) -ge 10",
            )

    def test_an_empty_replacement_is_refused(self, env):
        conn, path, root = env
        with pytest.raises(amend.UselessAmendment):
            _amend(conn, path, root, _finding(conn, path, root), command="   ")

    def test_a_verify_from_another_run_is_refused(self, env):
        conn, path, root = env
        with pytest.raises(amend.UnknownVerify):
            _amend(conn, path, root, _finding(conn, path, root), verify="v_deadbeefdead")

    def test_a_refusal_leaves_the_checklist_untouched(self, env):
        conn, path, root = env
        before = conn.execute(
            "SELECT id, command FROM verify_cmd WHERE item_id = ?", (ITEM,)
        ).fetchall()
        with pytest.raises(amend.AmendError):
            _amend(conn, path, root, "f_000000000000")
        assert conn.execute(
            "SELECT id, command FROM verify_cmd WHERE item_id = ?", (ITEM,)
        ).fetchall() == before


class TestTheDoorCostsEvidence:
    """The price is a run, not a sentence (SPEC.md §3 rule 3, amended 2026-08-01).

    The finding gate above is a substring test on prose the same agent wrote,
    so on its own it charges a paragraph for a test replacement. §3 rule 3
    requires a negative control because "a verification that has never failed
    is not evidence", and until this class existed a replacement installed
    here shipped `negative_control = NULL` and was the one verify in the run
    exempt from the rule. Nothing executed anything at amendment time either,
    so a replacement that the shell could not even start would have been
    written into the frozen checklist and discovered one attempt later.
    """

    def test_an_amendment_with_no_negative_control_is_refused_control(self, env):
        """The control for the whole fix, and the pre-fix behaviour it names.

        Before this, exactly this call returned a new verify id: the row went
        in with a NULL control, the item was unparked, and neither command had
        been run. That is the door costing a sentence. It must now cost a run,
        so the refusal is typed, the checklist is untouched, and the item is
        still gated by the verify it arrived with.
        """
        conn, path, root = env
        fid = _finding(conn, path, root)
        with pytest.raises(amend.UncontrolledAmendment, match="never failed"):
            _amend(conn, path, root, fid, control=None)
        assert [v["id"] for v in amend.live_verifies(conn, ITEM)] == [VERIFY]
        assert conn.execute(
            "SELECT COUNT(*) FROM verify_cmd WHERE item_id = ?", (ITEM,)
        ).fetchone()[0] == 1

    def test_a_check_that_cannot_fail_is_refused(self, env):
        """The control is run, and passing is the one result it may not have."""
        conn, path, root = env
        with pytest.raises(amend.ControlDidNotFail, match="exited 0"):
            _amend(conn, path, root, _finding(conn, path, root), control="true")
        assert [v["id"] for v in amend.live_verifies(conn, ITEM)] == [VERIFY]

    def test_a_check_the_shell_could_not_run_is_refused(self, env):
        """127 is an exit, not a result. Without this the whole requirement is
        defeated by a typo: a misspelt control "fails" every time and proves
        nothing at all about the replacement."""
        conn, path, root = env
        with pytest.raises(amend.NothingRan, match="127"):
            _amend(
                conn,
                path,
                root,
                _finding(conn, path, root),
                control="plimsoll-no-such-binary-9f2c",
            )

    def test_a_check_identical_to_the_replacement_is_refused(self, env):
        """Running one command twice cannot separate "this test can fail" from
        "this tree is broken"."""
        conn, path, root = env
        with pytest.raises(amend.UncontrolledAmendment, match="byte-identical"):
            _amend(conn, path, root, _finding(conn, path, root), control=GOOD)

    def test_a_replacement_the_shell_could_not_run_is_refused(self, env):
        """The other direction. A replacement that cannot start would re-park
        the item on its next attempt, having spent the one door the freeze
        allows and left the checklist gated by nothing runnable."""
        conn, path, root = env
        with pytest.raises(amend.NothingRan, match="127"):
            _amend(
                conn,
                path,
                root,
                _finding(conn, path, root),
                command="plimsoll-no-such-binary-9f2c",
            )

    def test_a_replacement_that_fails_now_is_still_installed(self, env):
        """The ordering decision, asserted rather than left to the docstring.

        An item is at this door because it parked, and parked usually means
        the work is unfinished as well as the test wrong. Requiring exit 0
        here would refuse the honest correction written before the remaining
        work lands, and would select replacements for passing against the
        current tree, which is the failure the module is a defence against.
        `test -s AXES.md` exits 1 in this fixture and the amendment stands.
        """
        conn, path, root = env
        assert not (root / "AXES.md").exists()
        new_id = _amend(
            conn, path, root, _finding(conn, path, root), command="test -s AXES.md"
        )
        assert [v["id"] for v in amend.live_verifies(conn, ITEM)] == [new_id]

    def test_both_commands_are_really_executed(self, env):
        """Required-but-never-run is the shape of the defect this replaces, so
        the proof is a side effect on disk rather than an exit code we chose."""
        conn, path, root = env
        _amend(
            conn,
            path,
            root,
            _finding(conn, path, root),
            command="touch replacement-ran",
            control="touch check-ran; false",
        )
        assert (root / "check-ran").exists()
        assert (root / "replacement-ran").exists()

    def test_nothing_is_executed_before_the_finding_gate_answers(self, env):
        """A verify command is routinely a whole test suite. Every refusal the
        database can answer is answered first, so a request with no evidence
        never costs the wall clock."""
        conn, path, root = env
        with pytest.raises(amend.UnjustifiedAmendment):
            _amend(
                conn,
                path,
                root,
                "f_000000000000",
                command="touch replacement-ran",
                control="touch check-ran; false",
            )
        assert not (root / "check-ran").exists()
        assert not (root / "replacement-ran").exists()

    def test_the_exit_codes_reach_the_event_stream(self, env):
        """`verify_cmd` stores the control command; nothing stored that it was
        run or what it returned, and an operator reading the amendment later
        could not tell an executed door from the paragraph it replaced."""
        import json

        conn, path, root = env
        _amend(conn, path, root, _finding(conn, path, root))
        (data,) = conn.execute(
            "SELECT data FROM event WHERE type = 'verify.amended'"
        ).fetchone()
        event = json.loads(data)
        assert event["negative_control_exit"] != 0
        assert event["replacement_exit"] == 0

    def test_the_check_is_stored_on_the_replacement_row(self, env):
        """Amendment time is not the only time it matters: `check_gate` reads
        `negative_control` on every tick, and a NULL there exempts the row."""
        conn, path, root = env
        new_id = _amend(conn, path, root, _finding(conn, path, root))
        assert conn.execute(
            "SELECT negative_control FROM verify_cmd WHERE id = ?", (new_id,)
        ).fetchone()[0] == CONTROL


class TestTheStorageLayerAlso:
    """The evidential gate is Python; the structural one is the database.

    Two rules, deliberately in two places. A refusal needs to be legible, and
    only Python can say "that finding is ruled out, not established". But the
    freeze is what every reported number rests on, so the shape of an
    amendment is enforced where no caller can go around it.
    """

    def test_a_plain_insert_is_still_refused_on_a_frozen_item(self, env):
        conn, _, _ = env
        with pytest.raises(sqlite3.IntegrityError, match="frozen"):
            with conn:
                conn.execute(
                    "INSERT INTO verify_cmd (id, item_id, command) VALUES"
                    " ('v_sneaky00001', ?, 'true')",
                    (ITEM,),
                )

    def test_an_insert_that_supersedes_but_cites_nothing_is_refused(self, env):
        """Half the shape is not the shape. Without `justified_by` the row
        would carry no route back to the evidence that earned it."""
        conn, _, _ = env
        with pytest.raises(sqlite3.IntegrityError, match="frozen"):
            with conn:
                conn.execute(
                    "INSERT INTO verify_cmd (id, item_id, command, supersedes)"
                    " VALUES ('v_sneaky00002', ?, 'true', ?)",
                    (ITEM, VERIFY),
                )

    def test_an_update_of_a_verify_is_still_refused(self, env):
        """v13 rebuilt only the insert trigger. Editing in place would erase
        the record of what the test used to say."""
        conn, _, _ = env
        with pytest.raises(sqlite3.IntegrityError, match="immutable"):
            with conn:
                conn.execute(
                    "UPDATE verify_cmd SET command = 'true' WHERE id = ?", (VERIFY,)
                )

    def test_a_delete_of_a_verify_is_still_refused(self, env):
        conn, _, _ = env
        with pytest.raises(sqlite3.IntegrityError, match="immutable"):
            with conn:
                conn.execute("DELETE FROM verify_cmd WHERE id = ?", (VERIFY,))

    def test_an_unfrozen_checklist_still_takes_ordinary_verifies(self, env):
        """The negative control for the trigger rewrite: PLAN itself inserts
        verifies before freezing, and a trigger that refused those would break
        every run at the moment the checklist is written."""
        conn, _, _ = env
        with conn:
            conn.execute("UPDATE item SET frozen = 0 WHERE id = ?", (ITEM,))
            conn.execute(
                "INSERT INTO verify_cmd (id, item_id, command) VALUES"
                " ('v_planned0001', ?, 'test -f AXES.md')",
                (ITEM,),
            )
        assert conn.execute(
            "SELECT COUNT(*) FROM verify_cmd WHERE item_id = ?", (ITEM,)
        ).fetchone()[0] == 2


# --- the edge that makes it exist ---------------------------------------------
#
# `pause`/`resume`, `record_finding` and the toolchain parser were each built,
# tested and unreachable. A correction path only an import can call would have
# been the fourth, and would have failed in exactly the way it exists to fix:
# invisibly, on a run nobody was watching.


class TestReachable:
    def test_the_agent_is_told_the_door_exists(self):
        """In the step prompt, or no run will ever use it."""
        from plimsoll.loop import PinnedContext, assemble_payload

        text = assemble_payload(
            "EXECUTE",
            PinnedContext(
                goal="find out",
                item_id=ITEM,
                statement="write AXES.md",
                state="running",
                verify_commands=("test -s AXES.md",),
                blocked=(),
                mode="open",
                run_root="/runs/cmp",
            ),
        ).render()
        assert "plimsoll amend-verify /runs/cmp" in text
        assert "--justified-by" in text
        # And the guardrail, not just the command: the failure this invites is
        # an agent treating a hard verify as a wrong one.
        assert "A weaker check that passes is worse than a blocked item" in text

    def test_an_item_with_no_verifies_is_told_nothing(self):
        """Negative control on prompt weight: every token of pinned context is
        re-billed on every step of every item (SPEC.md §4)."""
        from plimsoll.loop import PinnedContext, assemble_payload

        text = assemble_payload(
            "EXECUTE",
            PinnedContext(
                goal="find out",
                item_id=ITEM,
                statement="think",
                state="running",
                verify_commands=(),
                blocked=(),
                mode="open",
                run_root="/runs/cmp",
            ),
        ).render()
        assert "amend-verify" not in text

    def test_the_cli_amends_and_unparks_in_one_call(self, env, capsys):
        from plimsoll.cli import main

        conn, path, root = env
        fid = _finding(conn, path, root)
        conn.commit()
        assert (
            main(
                [
                    "amend-verify",
                    str(root),
                    "--verify",
                    VERIFY,
                    "--command",
                    GOOD,
                    "--justified-by",
                    fid,
                    "--negative-control",
                    CONTROL,
                ]
            )
            == 0
        )
        out = capsys.readouterr().out
        assert "returned to ready" in out
        fresh = open_db(root)
        try:
            assert fresh.execute(
                "SELECT state, consecutive_failures FROM item WHERE id = ?", (ITEM,)
            ).fetchone() == ("ready", 0)
            assert [v["command"] for v in amend.live_verifies(fresh, ITEM)] == [GOOD]
        finally:
            fresh.close()

    def test_the_cli_refusal_is_the_library_sentence(self, env, capsys):
        """One copy of the rule. A second, drifting one in the CLI is how a
        refusal starts saying something the code no longer does."""
        from plimsoll.cli import main

        conn, path, root = env
        fid = _finding(conn, path, root, status="ruled_out")
        conn.commit()
        assert (
            main(
                [
                    "amend-verify",
                    str(root),
                    "--verify",
                    VERIFY,
                    "--command",
                    GOOD,
                    "--justified-by",
                    fid,
                    "--negative-control",
                    CONTROL,
                ]
            )
            == 1
        )
        assert "only an established finding" in capsys.readouterr().err


def test_the_agent_is_shown_the_verify_ids_it_is_asked_to_cite(env):
    """`amend-verify` requires the finding to name a v_... id, and until this
    landed nothing ever showed the agent one: the pinned context listed verify
    *commands* only.

    Run r_f6dca96683df proved the cost. It recorded a textbook demonstration
    that its own verify was unsatisfiable — ran the verify's own expression,
    printed 7 top-level stems against 23 real agent names — and cited the item
    id, because that was the only identifier it had ever been given. The gate
    then refused the very evidence it exists to accept. An instruction asking
    for something the agent cannot know is unreachable machinery one level in.
    """
    from plimsoll.loop import _pinned, assemble_payload

    conn, path, root = env
    pinned = _pinned(conn, RUN_ID, ITEM, root)
    assert pinned.verify_ids == (VERIFY,)
    text = assemble_payload("EXECUTE", pinned).render()
    assert f"[{VERIFY}]" in text
    # Still the command, not just the id: the id is for citing, the command is
    # what the agent has to satisfy.
    assert "test $(ls . | wc -l) -ge 10" in text
