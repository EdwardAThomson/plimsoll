"""The shell a run's verifies are written for, checked with, and run under.

Run `r_d8fd827fa511` at `filters-serial` stopped with three items parked and one
landed. PLAN had written its differential checks the way the task invited, with
bash process substitution:

    diff <($PY -m filters.wc < /tmp/fs_wc_v.txt) <(/usr/bin/wc < /tmp/fs_wc_v.txt)

7 of that run's 20 frozen `verify_cmd` rows used `<(` or `>(`, 14 of 40 command
strings once negative controls are counted, across seven items. `/bin/sh` on
that box is dash, and both arms of `verify._run_shell` reached `/bin/sh`: the
sandbox arm ended `exec sh -c`, the degraded arm was `subprocess.run(shell=True)`.
Every receipt carried `sh: 1: Syntax error: "(" unexpected`. The work behind
three of those items was correct (`wc`, `cut` and `uniq` all matched the real
binaries under bash and their 33 tests passed), so the harness discarded three
good model sessions over a shell dialect, and PLAN had never been told which
shell it was writing for.

The fix is one binary named in four places and probed in one: `cli.cmd_run`
resolves it once, records it on the run row (schema v20), and discloses it;
`plan` reads it back to state it in the prompt and to parse every command and
control with `<shell> -n`; `verify.run_verify` reads the same row back to
execute them. The tests here are grouped by the seam each one holds:

- `TestResolution`: bash where there is one, `/bin/sh` otherwise, absolute.
- `TestTheRecord`: written to the run row, read back, never re-probed.
- `TestFreezeRefusesWhatTheShellCannotParse`: the defect, reconstructed as a
  checklist that must be refused under dash and accepted under bash, with the
  shell's own error quoted.
- `TestWhatMustNotBreak`: the control: a POSIX verify freezes under either
  shell, and every verify command this repository's own suite freezes still
  parses.
- `TestParseAndExecuteAgree`: the load-bearing one. The binary that parsed at
  freeze is the binary that executes, end to end through `run_verify`.
- `TestResume`: a machine that differs from the one that froze.
"""

from __future__ import annotations

import ast
import sqlite3
from pathlib import Path

import pytest

from plimsoll import cli
from plimsoll import plan as plan_mod
from plimsoll import verify as verify_mod
from plimsoll.db import open_db
from plimsoll.plan import (
    Checklist,
    ChecklistItem,
    ChecklistRefused,
    VerifyDoesNotParse,
    VerifySpec,
    validate_freeze_judgements,
    validate_verify_syntax,
)

REPO_ROOT = Path(__file__).resolve().parent.parent

RUN_ID = "r_shell0000001"
ITEM_ID = "i_shell0000001"
NOW = 1_753_747_200

DASH = "/bin/sh"
BASH = "/usr/bin/bash"

# The command from the run, near enough verbatim: two process substitutions fed
# to `diff`, which is the natural way to express a differential check and the
# thing dash cannot parse.
PROCESS_SUBSTITUTION = (
    "diff <(/usr/bin/python3 -m filters.wc < /tmp/fs_wc_v.txt)"
    " <(/usr/bin/wc < /tmp/fs_wc_v.txt)"
)
# The same shape as a negative control, which the run also had: 14 of its 40
# command strings were affected, not 7.
PROCESS_SUBSTITUTION_CONTROL = (
    "! diff <(/usr/bin/python3 -m filters.wc < /tmp/fs_wc_v.txt)"
    " <(/usr/bin/wc < /tmp/fs_wc_v.txt)"
)

# What the same check looks like written for POSIX sh: two temporary files
# instead of two file descriptors. This is the remedy the refusal names, so it
# has to actually parse under both shells or the advice is wrong.
POSIX_EQUIVALENT = (
    "/usr/bin/python3 -m filters.wc < /tmp/fs_wc_v.txt > /tmp/fs_a"
    " && /usr/bin/wc < /tmp/fs_wc_v.txt > /tmp/fs_b && diff /tmp/fs_a /tmp/fs_b"
)


def _bash_or_skip() -> str:
    """The real bash on this machine, or skip: this suite is about a *binary*.

    Nothing here is worth faking. A test that asserts "bash accepts process
    substitution" against a stub asserts something about the stub.
    """
    import shutil

    found = shutil.which("bash")
    if found is None:
        pytest.skip("no bash on this machine; the two-dialect cases need one")
    return found


def _checklist(
    *,
    command: str,
    negative_control: str | None = None,
    statement: str = "make the filter agree with the real wc",
) -> Checklist:
    return Checklist(
        items=(
            ChecklistItem(
                id=ITEM_ID,
                ordinal=0,
                statement=statement,
                kind="build",
                owner="agent",
                bears_on="the whole goal",
                deps=(),
                verify=(
                    VerifySpec(
                        command=command, negative_control=negative_control
                    ),
                ),
            ),
        ),
        mode="closed",
    )


@pytest.fixture
def conn(tmp_path):
    c = open_db(tmp_path)
    yield c
    c.close()


def _insert_run(conn, *, verify_shell: str | None) -> None:
    cli._insert_run_row(
        conn,
        run_id=RUN_ID,
        prompt="make the filters match the real binaries",
        executor_kind="loop",
        model="claude-opus-5",
        preset="full",
        now=NOW,
        verify_shell=verify_shell,
    )


# --- resolution ---------------------------------------------------------------


class TestResolution:
    def test_bash_is_preferred_where_there_is_one(self, monkeypatch):
        """The point of resolving at all: a box with bash need not be refused
        the syntax a model writes by default."""
        monkeypatch.setattr(
            verify_mod.shutil, "which", lambda name: "/opt/bin/bash" if name == "bash" else None
        )
        assert verify_mod.resolve_shell() == "/opt/bin/bash"

    def test_posix_sh_is_the_floor(self, monkeypatch):
        """No bash is a fact, not an error: the run proceeds under /bin/sh and
        PLAN is told so."""
        monkeypatch.setattr(verify_mod.shutil, "which", lambda name: None)
        assert verify_mod.resolve_shell() == verify_mod.POSIX_SHELL

    def test_the_answer_is_an_absolute_path(self):
        """A bare name would be resolved against PATH twice, once by the
        process that froze the checklist and once by the loop that runs it,
        and those are not the same PATH on a detached run."""
        assert Path(verify_mod.resolve_shell()).is_absolute()


# --- the record ---------------------------------------------------------------


class TestTheRecord:
    def test_the_run_row_carries_the_shell(self, conn):
        _insert_run(conn, verify_shell=BASH)
        (recorded,) = conn.execute(
            "SELECT verify_shell FROM run WHERE id = ?", (RUN_ID,)
        ).fetchone()
        assert recorded == BASH

    def test_read_back_is_the_recorded_value_not_a_fresh_probe(self, conn, monkeypatch):
        """The single load-bearing constraint, at its narrowest.

        The row says `/bin/sh`; the machine has bash. If anything downstream
        re-probed, this would answer bash and the freeze check would have been
        made against a binary the executor does not use.
        """
        _insert_run(conn, verify_shell=DASH)
        monkeypatch.setattr(verify_mod, "resolve_shell", lambda: "/usr/bin/bash")
        assert verify_mod.shell_for_run(conn, RUN_ID) == DASH

    def test_a_null_column_reads_back_as_posix_sh(self, conn):
        """Rows written before schema v20 recorded nothing, and `/bin/sh` is
        what they in fact executed under: `shell=True` and `exec sh -c` are
        both that and nothing else. Answering with a fresh probe would hand a
        frozen checklist a binary it was never checked against."""
        _insert_run(conn, verify_shell=None)
        assert verify_mod.shell_for_run(conn, RUN_ID) == verify_mod.POSIX_SHELL

    def test_an_unknown_run_reads_back_as_posix_sh(self, conn):
        assert verify_mod.shell_for_run(conn, "r_nosuchrun00") == verify_mod.POSIX_SHELL


# --- the defect ----------------------------------------------------------------


class TestFreezeRefusesWhatTheShellCannotParse:
    def test_process_substitution_is_refused_under_dash(self):
        """r_d8fd827fa511's checklist, at freeze, on r_d8fd827fa511's shell."""
        with pytest.raises(VerifyDoesNotParse) as exc:
            validate_verify_syntax(
                _checklist(command=PROCESS_SUBSTITUTION, negative_control="false"),
                shell=DASH,
            )
        assert PROCESS_SUBSTITUTION in str(exc.value)

    def test_the_refusal_names_the_item(self):
        """Seven items were affected on the real run. A refusal that says only
        "a verify does not parse" sends PLAN back to find out which."""
        with pytest.raises(VerifyDoesNotParse) as exc:
            validate_verify_syntax(
                _checklist(
                    command=PROCESS_SUBSTITUTION,
                    negative_control="false",
                    statement="make the filter agree with the real wc",
                ),
                shell=DASH,
            )
        message = str(exc.value)
        assert ITEM_ID in message
        assert "make the filter agree with the real wc" in message

    def test_the_refusal_quotes_the_shell_s_own_error(self):
        """Not a paraphrase and not a regex's opinion: the string that was in
        every one of that run's receipts, produced here by the same binary."""
        with pytest.raises(VerifyDoesNotParse) as exc:
            validate_verify_syntax(
                _checklist(command=PROCESS_SUBSTITUTION, negative_control="false"),
                shell=DASH,
            )
        assert 'Syntax error: "(" unexpected' in str(exc.value)

    def test_the_negative_control_is_checked_too(self):
        """14 of the run's 40 command strings, not 7: controls run through the
        same envelope and are as unparseable as the commands were."""
        with pytest.raises(VerifyDoesNotParse) as exc:
            validate_verify_syntax(
                _checklist(
                    command="test -f out.txt",
                    negative_control=PROCESS_SUBSTITUTION_CONTROL,
                ),
                shell=DASH,
            )
        message = str(exc.value)
        assert "negative_control" in message
        assert PROCESS_SUBSTITUTION_CONTROL in message

    def test_the_same_checklist_freezes_under_bash(self):
        """The other half of the fixture, and the reason this is a shell
        question rather than a syntax ban: nothing is wrong with the command,
        it was written for a shell the run did not use."""
        validate_verify_syntax(
            _checklist(command=PROCESS_SUBSTITUTION, negative_control="false"),
            shell=_bash_or_skip(),
        )

    def test_unbalanced_quotes_are_caught_for_free(self):
        """The argument for asking the shell rather than hunting for `<(`: the
        parse is exact, so every other syntax error is refused without anyone
        having thought of it."""
        with pytest.raises(VerifyDoesNotParse) as exc:
            validate_verify_syntax(
                _checklist(command='grep "unterminated out.txt', negative_control="false"),
                shell=DASH,
            )
        assert "Unterminated" in str(exc.value) or "unexpected" in str(exc.value)

    def test_it_is_one_of_the_freeze_judgements(self):
        """Beside the others, refusing once with everything listed, so a
        planner is not sent back a whole call per problem."""
        assert "verify shell syntax" in plan_mod.FREEZE_JUDGEMENTS
        with pytest.raises(ChecklistRefused) as exc:
            validate_freeze_judgements(
                _checklist(command=PROCESS_SUBSTITUTION, negative_control="false"),
                shell=DASH,
            )
        message = str(exc.value)
        assert f"of {len(plan_mod.FREEZE_JUDGEMENTS)} freeze checks failed" in message
        assert 'Syntax error: "(" unexpected' in message

    def test_the_refusal_reaches_plan_s_retry_feedback(self):
        """`plan_until_accepted` re-asks with `ChecklistRefused.problems`, so a
        judgement that raised without filling it would refuse silently."""
        with pytest.raises(ChecklistRefused) as exc:
            validate_freeze_judgements(
                _checklist(command=PROCESS_SUBSTITUTION, negative_control="false"),
                shell=DASH,
            )
        assert exc.value.problems
        assert any(ITEM_ID in problem for problem in exc.value.problems)

    def test_nothing_is_executed_by_the_check(self, tmp_path):
        """`-n` reads and does not run. It has to, because this is pointed at
        commands nothing has sanctioned yet, and a check that executed them would
        be running unreviewed model output at freeze."""
        marker = tmp_path / "should-not-exist"
        validate_verify_syntax(
            _checklist(command=f"touch {marker}", negative_control="false"),
            shell=DASH,
        )
        assert not marker.exists()


# --- what must not break -------------------------------------------------------


class TestWhatMustNotBreak:
    def test_shell_check_control_a_posix_verify_freezes_under_either_shell(self):
        """The control for this whole fix, and the thing that stops it being a
        checker that refuses everything.

        A verify written in POSIX sh, including the remedy the refusal message
        recommends, redirecting each side to a file instead of a process
        substitution, must freeze under dash *and* under bash. If it did not,
        the check would be refusing correct checklists, which costs a PLAN call
        per run and is a worse defect than the one being fixed.
        """
        checklist = _checklist(
            command=POSIX_EQUIVALENT, negative_control="! " + POSIX_EQUIVALENT
        )
        validate_verify_syntax(checklist, shell=DASH)
        validate_verify_syntax(checklist, shell=_bash_or_skip())

    def test_shell_check_control_the_ordinary_verify_shapes_still_freeze(self):
        """The shapes this repository's own checklists are made of."""
        for command in (
            "test -f out1.txt",
            "command -v git",
            "/usr/bin/python3 -m pytest -q tests/test_verify_shell.py",
            "git diff HEAD --stat | grep -q plimsoll",
            "grep -c 'def ' plimsoll/verify.py",
            "sh -c 'exit 0'",
            "test $(wc -l < out.txt) -eq 4",
            "python3 - <<'PY'\nprint('ok')\nPY",
        ):
            validate_verify_syntax(
                _checklist(command=command, negative_control="false"), shell=DASH
            )

    def test_shell_check_control_every_verify_the_suite_freezes_still_parses(self):
        """The existing suite's own verifies, harvested rather than retyped.

        Every `"command"` and `"negative_control"` string literal in a dict in
        this repository's tests and shipped modules is a command something here
        freezes or asserts on. All of them go under `/bin/sh -n`, which is the
        floor: if any failed, this change would be refusing checklists the
        project already relies on.

        A denominator, because a scan that silently found nothing would pass
        while asserting nothing, the failure mode `tests/test_safety.py`
        guards its own scan against. The scan finds 34 distinct commands
        today; the floor is set below that so ordinary churn does not fail
        this, and high enough that a scan that stopped working would.
        """
        commands = _harvest_verify_commands()
        assert len(commands) >= 25, f"scan found only {len(commands)} commands"
        unparseable = [
            (command, verify_mod.syntax_error(command, shell=DASH))
            for command in sorted(commands)
        ]
        assert [c for c, err in unparseable if err] == []

    def test_amend_judges_a_replacement_under_the_run_s_shell(self):
        """An amendment's control is deliberately judged in the verify
        envelope, so that it is judged by what will run it. That has to include
        the interpreter, or the one command an agent chooses in order to be
        judged by it is judged by a different parser."""
        import inspect

        from plimsoll import amend

        source = inspect.getsource(amend.amend_verify)
        assert "shell_for_run" in source


# --- parse and execute are the same binary --------------------------------------


class TestParseAndExecuteAgree:
    """Check with one shell and execute with another and the bug is rebuilt.

    So these drive `run_verify`, which reads the run row, rather than
    `_run_shell` with a hand-passed argument.
    """

    def _run(self, conn, tmp_path, command: str) -> tuple[int, str]:
        import subprocess

        from plimsoll import verify

        # `receipts.worktree_sha` hashes a real tree through a throwaway index,
        # so the receipt these write needs a repository under them.
        subprocess.run(["git", "-C", str(tmp_path), "init", "-q"], check=True)
        conn.execute(
            "INSERT INTO item (id, run_id, ordinal, statement, kind, owner,"
            " state, created_at) VALUES (?, ?, 0, 'x', 'build', 'agent',"
            " 'verifying', ?)",
            (ITEM_ID, RUN_ID, NOW),
        )
        conn.execute(
            "INSERT INTO verify_cmd (id, item_id, command, timeout_s)"
            " VALUES ('v_1', ?, ?, 60)",
            (ITEM_ID, command),
        )
        conn.execute(
            "INSERT INTO attempt (id, item_id, seq, started_at)"
            " VALUES ('a_1', ?, 1, ?)",
            (ITEM_ID, NOW),
        )
        conn.commit()
        _, exit_code, _ = verify.run_verify(
            conn,
            tmp_path / ".plimsoll" / "events.jsonl",
            RUN_ID,
            ITEM_ID,
            "a_1",
            tmp_path,
            now=NOW,
        )
        (output,) = conn.execute(
            "SELECT output_tail FROM receipt WHERE item_id = ?", (ITEM_ID,)
        ).fetchone()
        return exit_code, output or ""

    def test_a_bash_verify_runs_when_the_row_says_bash(self, conn, tmp_path):
        """The whole defect, from the other end. Pre-fix this exited non-zero
        with `Syntax error: "(" unexpected` however the run was configured,
        because both arms of `_run_shell` were `/bin/sh`."""
        _bash_or_skip()
        _insert_run(conn, verify_shell=_bash_or_skip())
        exit_code, _ = self._run(
            conn, tmp_path, "diff <(echo same) <(echo same)"
        )
        assert exit_code == 0

    def test_the_same_verify_fails_when_the_row_says_dash(self, conn, tmp_path):
        """And the receipt says why, in the shell's own words. This is the
        state r_d8fd827fa511 was actually in, reproduced."""
        _insert_run(conn, verify_shell=DASH)
        exit_code, output = self._run(
            conn, tmp_path, "diff <(echo same) <(echo same)"
        )
        assert exit_code != 0
        assert "unexpected" in output

    def test_a_missing_shell_is_exit_127_not_an_exception(self, conn, tmp_path):
        """A resume onto a machine without the recorded shell. `cmd_resume`
        refuses that before it can happen, but the loop's own rule is that a
        verify never raises: an exception here strands the item in `verifying`
        and kills an unattended run."""
        _insert_run(conn, verify_shell=str(tmp_path / "no-such-shell"))
        exit_code, output = self._run(conn, tmp_path, "true")
        assert exit_code == verify_mod.SHELL_NOT_FOUND
        assert "no-such-shell" in output


# --- resume ---------------------------------------------------------------------


class TestResume:
    def _row(self, verify_shell: str | None) -> sqlite3.Row:
        c = sqlite3.connect(":memory:")
        c.row_factory = sqlite3.Row
        c.execute("CREATE TABLE run (id TEXT, verify_shell TEXT)")
        c.execute("INSERT INTO run VALUES (?, ?)", (RUN_ID, verify_shell))
        return c.execute("SELECT * FROM run").fetchone()

    def test_a_shell_that_is_still_here_resumes(self):
        cli._require_recorded_shell(self._row(DASH))

    def test_a_null_shell_resumes(self):
        """A run frozen before schema v20. It used `/bin/sh`, which POSIX
        guarantees is there, and refusing it would break every pre-v20 resume
        for a column those runs could not have written."""
        cli._require_recorded_shell(self._row(None))

    def test_a_shell_that_is_gone_refuses_rather_than_downgrading(self, tmp_path):
        """Frozen where bash existed, resumed where it does not.

        Refused, because the only two alternatives are worse. Falling back to
        `/bin/sh` runs commands validated under bash through dash, which is
        r_d8fd827fa511 exactly. Re-planning is not available: the checklist is
        frozen, and reopening it is the one thing the freeze exists to prevent.
        So the run stops before any item claims a worker, and the message names
        the binary to install.
        """
        gone = str(tmp_path / "bash")
        with pytest.raises(cli.CliError) as exc:
            cli._require_recorded_shell(self._row(gone))
        message = str(exc.value)
        assert gone in message
        assert "resume" in message

    def test_the_refusal_is_reached_from_the_front_door(self):
        """`cmd_resume` has to call it. A guard nothing invokes is this
        project's signature failure (LATER.md, "unreachable machinery")."""
        import inspect

        assert "_require_recorded_shell" in inspect.getsource(cli.cmd_resume)


# --- the front door -------------------------------------------------------------


class TestTheFrontDoor:
    """`plimsoll run`, driven for real minus the network and the loop.

    Everything above is a unit. This project's characteristic failure is a
    mechanism that is correct, covered and reached by nothing (LATER.md,
    "unreachable machinery"), and a shell resolved by a function `cmd_run` does
    not call would be exactly that shape. So the three things the run start owes
    are asserted from argv: the row is written, the operator is told, and PLAN
    is told the same string.
    """

    PROMPT = "Build one text artifact, out1.txt, stating it was built."
    FRONT_DOOR_RUN = "r_shellfront1"

    def _spec_call(self) -> dict:
        return {
            "goal": "One text artifact exists: out1.txt.",
            "mode": "closed",
            "mode_reason": "the end state is one enumerable file",
            "acceptance": [
                {"criterion": "the artifact exists", "command": "test -f out1.txt"}
            ],
            "scope": ["one text file at the project root"],
            "out_of_scope": ["anything beyond that file"],
            "environment": [
                {"fact": "posix shell available", "probe": "sh -c 'exit 0'"}
            ],
            "assumptions": [],
        }

    def _checklist_call(self) -> dict:
        return {
            "items": [
                {
                    "statement": "write out1.txt",
                    "kind": "build",
                    "owner": "agent",
                    "bears_on": "the whole goal",
                    "deps": [],
                    "verify": [
                        {
                            "command": "test -f out1.txt",
                            "negative_control": "test ! -f out1.txt",
                        }
                    ],
                }
            ]
        }

    def _drive(self, tmp_path, monkeypatch, capsys):
        from plimsoll.faux_backend import FauxBackend, tool_call_response

        monkeypatch.setattr(cli, "run_loop", lambda *a, **k: "goal_verified")
        backend = FauxBackend(
            script=[
                tool_call_response([("emit_spec", self._spec_call())]),
                tool_call_response([("emit_checklist", self._checklist_call())]),
            ]
        )
        monkeypatch.setattr(
            "plimsoll.live_backend.LiveBackend", lambda **kw: backend
        )
        root = tmp_path / "project"
        root.mkdir(parents=True, exist_ok=True)
        code = cli.main(
            [
                "run",
                str(root),
                "--prompt",
                self.PROMPT,
                "--executor",
                "loop",
                "--run-id",
                self.FRONT_DOOR_RUN,
            ]
        )
        return code, root, backend, capsys.readouterr().out

    def test_the_run_records_discloses_and_states_one_shell(
        self, tmp_path, monkeypatch, capsys
    ):
        """One value, three destinations, and they must be the same value.

        Asserted together rather than as three tests on purpose: the failure
        this guards against is not "the row is empty" but "the row says one
        thing and PLAN was told another", and that is only visible when the
        three are compared to each other.
        """
        code, root, backend, out = self._drive(tmp_path, monkeypatch, capsys)
        assert code == 0

        expected = verify_mod.resolve_shell()
        conn = open_db(root)
        try:
            (recorded,) = conn.execute(
                "SELECT verify_shell FROM run WHERE id = ?", (self.FRONT_DOOR_RUN,)
            ).fetchone()
        finally:
            conn.close()
        assert recorded == expected

        assert f"verify shell: {expected}" in out

        plan_prompt = backend.calls[1]["messages"][0]["content"]
        assert f"The shell is {expected}." in plan_prompt
        assert f"`{expected} -n`" in plan_prompt


# --- PLAN is told ---------------------------------------------------------------


def test_plan_states_the_shell_to_the_model():
    """PLAN was never told which shell it was writing for, which is the half of
    the defect no freeze check fixes: refusing a checklist costs a re-plan, and
    telling the model first costs nothing."""
    from plimsoll.interpret import AcceptanceEntry, InterpretResult

    interpretation = InterpretResult(
        mode="closed",
        mode_reason="enumerable",
        decision="create",
        goal="make the filters match",
        spec_path=None,
        assumptions_path=Path("ASSUMPTIONS.md"),
        acceptance=(AcceptanceEntry("it matches", "test -f out.txt"),),
        assumptions=(),
        gaps=(),
        usage=None,
    )
    rendered = plan_mod._render_prompt(
        "make the filters match", interpretation, shell=BASH
    )
    assert BASH in rendered
    assert f"`{BASH} -n`" in rendered


def _harvest_verify_commands() -> set[str]:
    """Every literal verify command and control in the tests and the package.

    Read with `ast` rather than a regex: the values wanted are the string
    constants under a `"command"` or `"negative_control"` key of a dict
    literal, or passed as such a keyword argument. f-strings and names are
    skipped because their value is not in the source.

    This module is excluded, and it is the only exclusion. It deliberately
    holds commands that must NOT parse (that is the fixture), so harvesting
    itself would make the assertion below contradict the one above it.
    """
    wanted = {"command", "negative_control"}
    found: set[str] = set()
    for directory in ("tests", "plimsoll"):
        for path in sorted((REPO_ROOT / directory).glob("*.py")):
            if path.resolve() == Path(__file__).resolve():
                continue
            try:
                tree = ast.parse(path.read_text(encoding="utf-8"))
            except SyntaxError:  # pragma: no cover - a broken file is another test's
                continue
            for node in ast.walk(tree):
                if isinstance(node, ast.Dict):
                    for key, value in zip(node.keys, node.values, strict=False):
                        if (
                            isinstance(key, ast.Constant)
                            and key.value in wanted
                            and isinstance(value, ast.Constant)
                            and isinstance(value.value, str)
                            and value.value.strip()
                        ):
                            found.add(value.value)
                elif isinstance(node, ast.keyword) and node.arg in wanted:
                    value = node.value
                    if isinstance(value, ast.Constant) and isinstance(value.value, str):
                        if value.value.strip():
                            found.add(value.value)
    return found


def test_the_harvest_reaches_real_verifies_and_skips_this_file():
    """The scan above is only evidence if it reads what it claims to.

    Positively: a command the end-to-end closed run actually freezes. And
    negatively: nothing from this module, whose whole job is to hold commands
    that must not parse.
    """
    commands = _harvest_verify_commands()
    assert "test -f out1.txt" in commands
    assert PROCESS_SUBSTITUTION not in commands
    assert 'grep "unterminated out.txt' not in commands
