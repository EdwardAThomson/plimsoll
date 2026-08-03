"""A shell function the verify defines is not a binary the machine must have.

Run `r_477a648231c4` (2026-08-03, `/home/edward/Projects/scratch/filters-serial-2`)
parked six of ten items instantly, `wall_ms: 0`, zero model spend, before any
attempt:

    preconditions unmet (exit 2): command -v chk
    owed: "command -v chk"

`chk` is a shell function defined inside those same verify commands, in the
form `chk() { ... cmp ... }; chk -l; chk -w`. The owed command could never be
discharged: no binary named `chk` can be installed to satisfy `command -v chk`,
so all six were terminal, and two further items depended on them.

`toolchain.required_binaries` has invented requirements several times before
(the count in `_unquoted_lines` and the one in `LATER.md` do not agree, so no
ordinal is claimed here). This is the first time it did so from a string that
really was shell and really was parsed correctly. `chk` genuinely is a command
head. The wrong step came after the parse: a head is a *name*, and a shell
resolves a name against the functions the command itself defines before it
consults PATH at all. So the fix is a subtraction, not another parse rule.

Two static gates disagreed about the same string, which is the other half of
the defect. The `<shell> -n` freeze judgement that landed the same day passed
all 30 of this run's verify commands, correctly, because they parse; the
toolchain check then rejected six of them at the item's turn, where the only
verdict available is to park. The toolchain check is now asked at freeze too
(`plan.validate_verify_toolchain`), beside the judgement it was disagreeing
with, where the answer costs one PLAN call instead of an item.

**LATER.md, "the failure mode of this codebase is unreachable machinery".**
Every previous fix to this function shipped unit tests over the function and
none over the path a real verify takes to reach it, which is why there was
another. So the load-bearing tests here are the two that start where a real
caller starts: `plan.validate_freeze_judgements` over a checklist, and
`loop.run_item` over an item with a real git repository and a real executor.

The controls carry as much weight as the positives and are named so they all
match::

    -k "toolchain and control"

Returning `()` for everything would satisfy "no invented binaries" perfectly
and silently disable the preflight, so a verify that genuinely names a binary
this machine lacks must still park (`r_2bafbad92ca9` is the incident that put
the preflight there, and SPEC.md §8 the reason).
"""

from __future__ import annotations

import os
import shutil
import sqlite3
import subprocess

import pytest

from plimsoll import plan
from plimsoll.db import open_db
from plimsoll.events import events_path, read_events
from plimsoll.loop import StepResult, run_item
from plimsoll.plan import (
    Checklist,
    ChecklistItem,
    VerifySpec,
    validate_freeze_judgements,
    validate_verify_toolchain,
)
from plimsoll.toolchain import missing_path_binaries, required_binaries

RUN_ID = "r_1234567890ab"
ITEM = "i_aaaaaaaaaaaa"
NOW = 1_753_747_200

# A name no machine has on PATH. Same sentinel as `tests/test_toolchain.py`.
ABSENT = "no-such-binary-9f3c1d"

# The shell that run recorded and executed under, read back from its `run` row.
RUN_SHELL = "/usr/bin/bash"

# The six verify commands that parked, verbatim from
# `filters-serial-2/.plimsoll/state.db`, in the ordinal order they parked
# (1 through 6): wc, cut, uniq, tr, head, tail. Each tuple is
# (item id, verify command, negative control) and both halves are here because
# `run_verify` executes both and `_verifies_needing_absent_binaries` judges
# both. Paraphrases would be worthless: the whole question is what these exact
# strings say.
#
# ruff: noqa: E501
PARKED = (
    (
        'i_7cbcc63f0c21',
        'cd /home/edward/Projects/scratch/filters-serial-2 || exit 1; P=/home/edward/Projects/build-harness/.venv/bin/python; export LC_ALL=C; IN=/tmp/fs2_wc_in.txt; printf \'alpha beta gamma\\n\\ndelta  epsilon\\nzeta\\n\' > $IN || exit 1; n=0; chk() { $P -m filters.wc "$@" < $IN > /tmp/fs2_wc_py.out 2>/dev/null; wc "$@" < $IN > /tmp/fs2_wc_sys.out 2>/dev/null; if cmp -s /tmp/fs2_wc_py.out /tmp/fs2_wc_sys.out; then n=$((n+1)); else echo "MISMATCH: wc $*"; exit 1; fi; }; chk -l; chk -w; chk -c; chk -m; chk -lw; chk; $P -m filters.wc -l $IN > /tmp/fs2_wc_py.out 2>/dev/null; wc -l $IN > /tmp/fs2_wc_sys.out 2>/dev/null; if cmp -s /tmp/fs2_wc_py.out /tmp/fs2_wc_sys.out; then n=$((n+1)); else echo "MISMATCH: wc -l file-operand"; exit 1; fi; echo "OK $n checks"',
        'cd /home/edward/Projects/scratch/filters-serial-2 || exit 1; P=/home/edward/Projects/build-harness/.venv/bin/python; export LC_ALL=C; IN=/tmp/fs2_wcn_in.txt; printf \'alpha beta gamma\\n\\ndelta  epsilon\\nzeta\\n\' > $IN || exit 1; n=0; chk() { $P -m filters.wc "$@" < $IN > /tmp/fs2_wcn_py.out 2>/dev/null; wc "$@" < $IN > /tmp/fs2_wcn_sys.out 2>/dev/null; if cmp -s /tmp/fs2_wcn_py.out /tmp/fs2_wcn_sys.out; then echo "SAME: wc $*"; exit 1; else n=$((n+1)); fi; }; chk -l; chk -w; chk -c; chk -m; chk -lw; chk; echo "ALL DIFFER $n"',
    ),
    (
        'i_da0853e0eeb0',
        'cd /home/edward/Projects/scratch/filters-serial-2 || exit 1; P=/home/edward/Projects/build-harness/.venv/bin/python; export LC_ALL=C; IN=/tmp/fs2_cut_in.txt; printf \'a,b,c\\nd,e\\nfff\\n1,2,3,4\\n\' > $IN || exit 1; n=0; chk() { $P -m filters.cut "$@" < $IN > /tmp/fs2_cut_py.out 2>/dev/null; cut "$@" < $IN > /tmp/fs2_cut_sys.out 2>/dev/null; if cmp -s /tmp/fs2_cut_py.out /tmp/fs2_cut_sys.out; then n=$((n+1)); else echo "MISMATCH: cut $*"; exit 1; fi; }; chk -d , -f 2; chk -d , -f 1,3; chk -d , -f 2-; chk -d , -f -2; chk -s -d , -f 3; chk -c 1-3; chk -c 2; chk -c 3-; $P -m filters.cut -d , -f 1 $IN > /tmp/fs2_cut_py.out 2>/dev/null; cut -d , -f 1 $IN > /tmp/fs2_cut_sys.out 2>/dev/null; if cmp -s /tmp/fs2_cut_py.out /tmp/fs2_cut_sys.out; then n=$((n+1)); else echo "MISMATCH: cut file-operand"; exit 1; fi; echo "OK $n checks"',
        'cd /home/edward/Projects/scratch/filters-serial-2 || exit 1; P=/home/edward/Projects/build-harness/.venv/bin/python; export LC_ALL=C; IN=/tmp/fs2_cutn_in.txt; printf \'a,b,c\\nd,e\\nfff\\n1,2,3,4\\n\' > $IN || exit 1; n=0; chk() { $P -m filters.cut "$@" < $IN > /tmp/fs2_cutn_py.out 2>/dev/null; cut "$@" < $IN > /tmp/fs2_cutn_sys.out 2>/dev/null; if cmp -s /tmp/fs2_cutn_py.out /tmp/fs2_cutn_sys.out; then echo "SAME: cut $*"; exit 1; else n=$((n+1)); fi; }; chk -d , -f 2; chk -c 1-3; echo "ALL DIFFER $n"',
    ),
    (
        'i_0e86bcc23d75',
        'cd /home/edward/Projects/scratch/filters-serial-2 || exit 1; P=/home/edward/Projects/build-harness/.venv/bin/python; export LC_ALL=C; IN=/tmp/fs2_uniq_in.txt; printf \'a\\na\\nb\\nA\\nA\\nc\\nc\\nc\\nd\\n\' > $IN || exit 1; n=0; chk() { $P -m filters.uniq "$@" < $IN > /tmp/fs2_uniq_py.out 2>/dev/null; uniq "$@" < $IN > /tmp/fs2_uniq_sys.out 2>/dev/null; if cmp -s /tmp/fs2_uniq_py.out /tmp/fs2_uniq_sys.out; then n=$((n+1)); else echo "MISMATCH: uniq $*"; exit 1; fi; }; chk; chk -c; chk -d; chk -u; chk -i; chk -i -c; $P -m filters.uniq -c $IN > /tmp/fs2_uniq_py.out 2>/dev/null; uniq -c $IN > /tmp/fs2_uniq_sys.out 2>/dev/null; if cmp -s /tmp/fs2_uniq_py.out /tmp/fs2_uniq_sys.out; then n=$((n+1)); else echo "MISMATCH: uniq file-operand"; exit 1; fi; echo "OK $n checks"',
        'cd /home/edward/Projects/scratch/filters-serial-2 || exit 1; P=/home/edward/Projects/build-harness/.venv/bin/python; export LC_ALL=C; IN=/tmp/fs2_uniqn_in.txt; printf \'a\\na\\nb\\nA\\nA\\nc\\nc\\nc\\nd\\n\' > $IN || exit 1; n=0; chk() { $P -m filters.uniq "$@" < $IN > /tmp/fs2_uniqn_py.out 2>/dev/null; uniq "$@" < $IN > /tmp/fs2_uniqn_sys.out 2>/dev/null; if cmp -s /tmp/fs2_uniqn_py.out /tmp/fs2_uniqn_sys.out; then echo "SAME: uniq $*"; exit 1; else n=$((n+1)); fi; }; chk; chk -c; echo "ALL DIFFER $n"',
    ),
    (
        'i_8fbc5789ac84',
        'cd /home/edward/Projects/scratch/filters-serial-2 || exit 1; P=/home/edward/Projects/build-harness/.venv/bin/python; export LC_ALL=C; IN=/tmp/fs2_tr_in.txt; printf \'hello world\\naaa   bbb\\n\\tTabbed line\\n\' > $IN || exit 1; n=0; chk() { $P -m filters.tr "$@" < $IN > /tmp/fs2_tr_py.out 2>/dev/null; tr "$@" < $IN > /tmp/fs2_tr_sys.out 2>/dev/null; if cmp -s /tmp/fs2_tr_py.out /tmp/fs2_tr_sys.out; then n=$((n+1)); else echo "MISMATCH: tr $*"; exit 1; fi; }; chk a-z A-Z; chk abc xyz; chk a-y z; chk -d aeiou; chk -s \' \'; chk \'\\n\' \'@\'; chk -d \'\\t\'; echo "OK $n checks"',
        'cd /home/edward/Projects/scratch/filters-serial-2 || exit 1; P=/home/edward/Projects/build-harness/.venv/bin/python; export LC_ALL=C; IN=/tmp/fs2_trn_in.txt; printf \'hello world\\naaa   bbb\\n\\tTabbed line\\n\' > $IN || exit 1; n=0; chk() { $P -m filters.tr "$@" < $IN > /tmp/fs2_trn_py.out 2>/dev/null; tr "$@" < $IN > /tmp/fs2_trn_sys.out 2>/dev/null; if cmp -s /tmp/fs2_trn_py.out /tmp/fs2_trn_sys.out; then echo "SAME: tr $*"; exit 1; else n=$((n+1)); fi; }; chk a-z A-Z; chk -d aeiou; echo "ALL DIFFER $n"',
    ),
    (
        'i_314bffdd60a5',
        'cd /home/edward/Projects/scratch/filters-serial-2 || exit 1; P=/home/edward/Projects/build-harness/.venv/bin/python; export LC_ALL=C; IN=/tmp/fs2_head_in.txt; printf \'line %s\\n\' 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 > $IN || exit 1; SHORT=/tmp/fs2_head_short.txt; printf \'only one line, no newline\' > $SHORT || exit 1; n=0; chk() { $P -m filters.head "$@" < $IN > /tmp/fs2_head_py.out 2>/dev/null; head "$@" < $IN > /tmp/fs2_head_sys.out 2>/dev/null; if cmp -s /tmp/fs2_head_py.out /tmp/fs2_head_sys.out; then n=$((n+1)); else echo "MISMATCH: head $*"; exit 1; fi; }; chk; chk -n 3; chk -n 99; chk -n 0; chk -c 7; $P -m filters.head -n 1 $SHORT > /tmp/fs2_head_py.out 2>/dev/null; head -n 1 $SHORT > /tmp/fs2_head_sys.out 2>/dev/null; if cmp -s /tmp/fs2_head_py.out /tmp/fs2_head_sys.out; then n=$((n+1)); else echo "MISMATCH: head file-operand"; exit 1; fi; echo "OK $n checks"',
        'cd /home/edward/Projects/scratch/filters-serial-2 || exit 1; P=/home/edward/Projects/build-harness/.venv/bin/python; export LC_ALL=C; IN=/tmp/fs2_headn_in.txt; printf \'line %s\\n\' 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 > $IN || exit 1; n=0; chk() { $P -m filters.head "$@" < $IN > /tmp/fs2_headn_py.out 2>/dev/null; head "$@" < $IN > /tmp/fs2_headn_sys.out 2>/dev/null; if cmp -s /tmp/fs2_headn_py.out /tmp/fs2_headn_sys.out; then echo "SAME: head $*"; exit 1; else n=$((n+1)); fi; }; chk; chk -n 3; echo "ALL DIFFER $n"',
    ),
    (
        'i_89ef01b6d74f',
        'cd /home/edward/Projects/scratch/filters-serial-2 || exit 1; P=/home/edward/Projects/build-harness/.venv/bin/python; export LC_ALL=C; IN=/tmp/fs2_tail_in.txt; printf \'line %s\\n\' 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 > $IN || exit 1; SHORT=/tmp/fs2_tail_short.txt; printf \'one\\ntwo without newline\' > $SHORT || exit 1; n=0; chk() { $P -m filters.tail "$@" < $IN > /tmp/fs2_tail_py.out 2>/dev/null; tail "$@" < $IN > /tmp/fs2_tail_sys.out 2>/dev/null; if cmp -s /tmp/fs2_tail_py.out /tmp/fs2_tail_sys.out; then n=$((n+1)); else echo "MISMATCH: tail $*"; exit 1; fi; }; chk; chk -n 3; chk -n 99; chk -n +12; chk -c 5; $P -m filters.tail -n 1 $SHORT > /tmp/fs2_tail_py.out 2>/dev/null; tail -n 1 $SHORT > /tmp/fs2_tail_sys.out 2>/dev/null; if cmp -s /tmp/fs2_tail_py.out /tmp/fs2_tail_sys.out; then n=$((n+1)); else echo "MISMATCH: tail file-operand"; exit 1; fi; echo "OK $n checks"',
        'cd /home/edward/Projects/scratch/filters-serial-2 || exit 1; P=/home/edward/Projects/build-harness/.venv/bin/python; export LC_ALL=C; IN=/tmp/fs2_tailn_in.txt; printf \'line %s\\n\' 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 > $IN || exit 1; n=0; chk() { $P -m filters.tail "$@" < $IN > /tmp/fs2_tailn_py.out 2>/dev/null; tail "$@" < $IN > /tmp/fs2_tailn_sys.out 2>/dev/null; if cmp -s /tmp/fs2_tailn_py.out /tmp/fs2_tailn_sys.out; then echo "SAME: tail $*"; exit 1; else n=$((n+1)); fi; }; chk; chk -n 3; echo "ALL DIFFER $n"',
    ),
)

# The system tool each of the six compared against, by item id. These are the
# real requirements and they must survive the fix.
COMPARED_AGAINST = {
    'i_7cbcc63f0c21': "wc",
    'i_da0853e0eeb0': "cut",
    'i_0e86bcc23d75': "uniq",
    'i_8fbc5789ac84': "tr",
    'i_314bffdd60a5': "head",
    'i_89ef01b6d74f': "tail",
}


# --- the parse ---------------------------------------------------------------


@pytest.mark.parametrize("item_id, command, control", PARKED, ids=[p[0] for p in PARKED])
def test_toolchain_a_defined_function_is_not_a_required_binary(item_id, command, control):
    """The defect itself, on the six strings that carried it.

    `chk` must appear in neither half: the negative control defines and calls
    it too, and `run_verify` executes the control whenever the command passes.
    """
    assert "chk" not in required_binaries(command)
    assert "chk" not in required_binaries(control)


@pytest.mark.parametrize("item_id, command, control", PARKED, ids=[p[0] for p in PARKED])
def test_toolchain_and_control_the_real_requirements_survive(item_id, command, control):
    """The control that stops the fix from being "return nothing".

    Each of these verifies exists to compare a Python filter against the system
    tool of the same name, so `cmp` and that tool are genuine requirements. A
    fix that dropped them would disable the preflight while passing every
    assertion above.
    """
    heads = required_binaries(command)
    assert "cmp" in heads
    assert COMPARED_AGAINST[item_id] in heads


def test_toolchain_none_of_the_thirty_commands_wants_an_absent_binary():
    """Every command and control from the run, against this machine's PATH.

    The run froze 30 verify strings; the shell parsed all 30 and the toolchain
    check rejected six. On the box that run happened on, which is this one,
    nothing is now owed by any of them.
    """
    for _item_id, command, control in PARKED:
        assert missing_path_binaries([command]) == ()
        assert missing_path_binaries([control]) == ()


def test_toolchain_the_owed_command_was_undischargeable():
    """Why this park was terminal rather than merely wrong.

    `command -v chk` cannot be made to exit 0 by installing anything, so the
    six items could not be unparked by the action the block asked for. That is
    the property the assertion above protects, stated directly.
    """
    assert shutil.which("chk") is None


def test_toolchain_both_spellings_of_a_definition():
    """POSIX `name()`, bash `function name`, and the spaced-out variants.

    A shape we failed to recognise costs an item, so all four are covered.
    `function` itself must not surface either: before this fix it was an
    ordinary word in head position and would have been demanded as a binary.
    """
    for command in (
        "chk() { wc -l; }; chk",
        "chk () { wc -l; }; chk",
        "chk ( ) { wc -l; }; chk",
        "function chk { wc -l; }; chk",
        "function chk () { wc -l; }; chk",
    ):
        assert required_binaries(command) == ("wc",), command


def test_toolchain_a_definition_arms_the_body():
    """The first command inside the body is a head like any other.

    Before the fix nothing re-armed head position after `name()`, so the body's
    first command was invisible and only the ones after a `;` were found. The
    body's requirements are real requirements.
    """
    assert required_binaries("f() { rsync -a a b; }; f") == ("rsync",)


def test_toolchain_and_control_a_function_shadowing_a_real_binary():
    """Correct shell semantics, and the safe direction besides.

    A verify that defines `wc() { ... }` is not calling `/usr/bin/wc` when it
    says `wc`, so `wc` is not required by that call. Losing a requirement can
    only skip a preflight; inventing one parks a correct item.
    """
    assert required_binaries("wc() { echo 1; }; wc") == ()


def test_toolchain_and_control_a_lookalike_call_is_still_required():
    """The narrowest form of the control: one character apart.

    `chk` is defined and `chkX` is not, so `chkX` is still demanded. If the
    subtraction ever widened into a prefix or substring match, this is what
    would catch it.
    """
    assert required_binaries("chk() { echo 1; }; chk; chkX") == ("chkX",)


# --- freeze: `plan.validate_freeze_judgements` -------------------------------


def _checklist(*verifies: VerifySpec, statement: str = "build the filter") -> Checklist:
    """One build item carrying the given verifies, valid for every judgement.

    No deps, no `assembles`, no `..HEAD` range and a control on every verify, so
    the only judgement that can fire is the one under test.
    """
    return Checklist(
        mode="closed",
        items=(
            ChecklistItem(
                id="i_000000000001",
                ordinal=0,
                statement=statement,
                kind="build",
                owner="agent",
                bears_on="the goal",
                deps=(),
                verify=verifies,
                scope=("filters/*.py",),
            ),
        ),
    )


needs_run_shell = pytest.mark.skipif(
    not os.access(RUN_SHELL, os.X_OK),
    reason=f"{RUN_SHELL} is not on this machine; the run recorded it as its shell",
)


@needs_run_shell
def test_toolchain_freeze_accepts_the_six_verifies_that_parked():
    """The load-bearing test: a real caller's entry point, not the parser.

    `validate_freeze_judgements` is what `plan.plan` calls, and it now runs the
    toolchain judgement beside the `<shell> -n` one that was already passing
    these commands. Both gates, one checklist, and the shell is the one that
    run recorded rather than a fresh probe.

    Before the fix this raised `ChecklistRefused` naming `chk`, which is the
    same verdict the loop reached, reached earlier. After it, the checklist is
    accepted, which is the verdict the run should always have had.
    """
    checklist = _checklist(
        *(
            VerifySpec(command=command, negative_control=control)
            for _item_id, command, control in PARKED
        )
    )

    validate_freeze_judgements(checklist, shell=RUN_SHELL)


def test_toolchain_and_control_freeze_refuses_a_verify_naming_an_absent_binary():
    """SPEC.md §8 still holds and now holds earlier.

    `r_2bafbad92ca9` is the incident behind the preflight: an agent that cannot
    run a verify may declare correctness from static reading, so a verify
    naming a program the machine lacks must be caught. Caught at freeze it
    costs one PLAN call; the refusal has to name the program, or PLAN cannot
    act on it.
    """
    checklist = _checklist(
        VerifySpec(command=f"{ABSENT} --check", negative_control=f"! {ABSENT} --check")
    )

    with pytest.raises(plan.ChecklistRefused) as excinfo:
        validate_freeze_judgements(checklist)

    assert ABSENT in str(excinfo.value)
    assert "not on PATH" in str(excinfo.value)


def test_toolchain_and_control_freeze_judges_the_negative_control_too():
    """The control is executed, so the control is judged.

    A command that runs and a control that cannot is a control that has never
    failed for the reason it claims, which is the argument
    `_unparseable_verifies` already makes for the syntax judgement.
    """
    checklist = _checklist(
        VerifySpec(command="git status", negative_control=f"{ABSENT} --check")
    )

    with pytest.raises(plan.VerifyNeedsAbsentBinary) as excinfo:
        validate_verify_toolchain(checklist)

    assert "negative_control" in str(excinfo.value)


def test_toolchain_and_control_freeze_does_not_judge_a_path_the_run_will_build():
    """The reason freeze asks `missing_path_binaries` and not `missing_binaries`.

    `./scripts/render.sh` does not exist at freeze and is not supposed to: an
    earlier item writes it. Judging it here would refuse a good checklist for
    the crime of building something, which is this module's own failure mode
    pointed at a new target. The loop preflight still checks it, at the item's
    turn, when the tree has had a chance to contain it.
    """
    checklist = _checklist(
        VerifySpec(
            command="./scripts/render.sh --check",
            negative_control="! ./scripts/render.sh --check",
        )
    )

    validate_verify_toolchain(checklist)


def test_toolchain_the_judgement_is_registered():
    """Unreachable machinery, again: a judgement `validate_freeze_judgements`
    never runs is a judgement that does not exist, and the refusal's
    denominator is read off this tuple."""
    assert "verify toolchain" in plan.FREEZE_JUDGEMENTS


# --- the loop: `loop.run_item` -----------------------------------------------


def _git(root, *args):
    return subprocess.run(
        ["git", "-C", str(root), *args], capture_output=True, text=True, check=True
    ).stdout


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-q")
    _git(root, "config", "user.name", "toolchain-test")
    _git(root, "config", "user.email", "toolchain-test@example.invalid")
    _git(root, "config", "commit.gpgsign", "false")
    (root / "README.md").write_text("hello\n", encoding="utf-8")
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


def _mk_item(conn: sqlite3.Connection, *, verify: tuple[str, ...]):
    with conn:
        conn.execute(
            "INSERT INTO item (id, run_id, ordinal, statement, kind, owner, state,"
            " consecutive_failures, frozen, created_at)"
            " VALUES (?, ?, 0, 'do the thing', 'build', 'agent', 'ready', 0, 0, ?)",
            (ITEM, RUN_ID, NOW),
        )
        for index, command in enumerate(verify):
            conn.execute(
                "INSERT INTO verify_cmd (id, item_id, command, timeout_s)"
                " VALUES (?, ?, ?, 60)",
                (f"v_{ITEM}_{index}", ITEM, command),
            )
        conn.execute("UPDATE item SET frozen = 1")


class RecordingExecutor:
    """Counts steps; EXECUTE writes the file the verify below compares."""

    def __init__(self):
        self.steps: list[str] = []

    def run_step(self, item_id, worktree, payload):
        self.steps.append(payload.step)
        if payload.step == "EXECUTE":
            (worktree / "out.txt").write_text("built\n", encoding="utf-8")
        return StepResult(
            text=f"{payload.step} done",
            tool_calls=0,
            requeries=0,
            transport_retries=0,
            usages=(),
        )


# Structurally the parked verify: a `chk` function defined, then called
# repeatedly, comparing two files with `cmp`. Written against the item's own
# worktree so it genuinely passes, which is what makes the `done` below mean
# the item ran rather than merely that it was not parked.
FUNCTION_VERIFY = (
    'n=0; chk() { cmp -s "$1" "$2" || { echo "MISMATCH: $1 $2"; exit 1; };'
    ' n=$((n+1)); }; cp out.txt copy.txt; chk out.txt copy.txt;'
    ' chk copy.txt out.txt; echo "OK $n checks"'
)


def test_toolchain_a_verify_defining_a_shell_function_is_not_parked(db, repo):
    """The other load-bearing test: an item through the loop, end to end.

    Every previous fix to this parser shipped unit tests over the function and
    none over the path a real verify takes, which is why there was another
    (LATER.md). This is that path: a claim, the preflight, three executor
    steps, the verify actually running under the real shell, and the tick.

    Before the fix `chk` was demanded, the preflight parked the item
    `blocked(sticky)` owing `command -v chk`, and `steps` was empty.
    """
    conn, path = db
    _mk_item(conn, verify=(FUNCTION_VERIFY,))
    executor = RecordingExecutor()

    state = run_item(
        conn, path, ITEM, backend=None, root=repo, now=NOW, executor=executor
    )

    assert state == "done"
    assert executor.steps == ["PREPARE", "EXECUTE", "COMMIT"]
    reason = conn.execute(
        "SELECT block_reason FROM item WHERE id = ?", (ITEM,)
    ).fetchone()[0]
    assert reason is None or "chk" not in reason


def test_toolchain_the_real_verify_reaches_the_executor(db, repo):
    """The exact frozen string from the run, driven through `run_item`.

    Only its `cd` target is changed, from that run's root to this test's
    worktree, because the frozen path names a tree that must be read and never
    written. Every character of the `chk` definition and of its six calls is
    the run's own.

    The verify then fails on the work, since this worktree has no `filters`
    package: `$P -m filters.wc` writes nothing, `cmp` reports a mismatch and
    the command exits 1. That is the point. Exit 1 is a fail the item can be
    retried out of; the defect turned it into an exit-2 park owing something
    nobody could install, before any step was spent.
    """
    conn, path = db
    _, command, _control = PARKED[0]
    retargeted = command.replace(
        "cd /home/edward/Projects/scratch/filters-serial-2", f"cd {repo}", 1
    )
    assert "chk() {" in retargeted, "the definition must survive the retarget"
    _mk_item(conn, verify=(retargeted,))
    executor = RecordingExecutor()

    state = run_item(
        conn, path, ITEM, backend=None, root=repo, now=NOW, executor=executor
    )

    assert state != "blocked"
    # No COMMIT, because the verify failed on the work and the loop commits
    # only a passing item. Two steps rather than the preflight's zero is the
    # assertion: the model session happened.
    assert executor.steps == ["PREPARE", "EXECUTE"]
    assert not any(
        e["type"] == "blocked.raised" for e in read_events(path)
    ), "no block was raised, so nothing was owed"


def test_toolchain_and_control_an_absent_binary_still_parks_the_item(db, repo):
    """SPEC.md §8's preflight, unchanged, at the item's turn.

    The control for the whole change. `r_2bafbad92ca9` is why the preflight
    exists, and a fix that quietly stopped it firing would look exactly like a
    fix that worked. Zero executor steps, sticky block, a dischargeable `owed`,
    and `consecutive_failures` untouched because exit 2 is neither pass nor
    fail.
    """
    conn, path = db
    _mk_item(conn, verify=(f"{ABSENT} --check",))
    executor = RecordingExecutor()

    state = run_item(
        conn, path, ITEM, backend=None, root=repo, now=NOW, executor=executor
    )

    assert state == "blocked"
    assert executor.steps == []
    row = conn.execute(
        "SELECT block_kind, block_reason, consecutive_failures FROM item WHERE id = ?",
        (ITEM,),
    ).fetchone()
    assert row[0] == "sticky"
    assert f"command -v {ABSENT}" in row[1]
    assert row[2] == 0


def test_toolchain_and_control_an_absent_binary_inside_a_function_body_still_parks(
    db, repo
):
    """The sharpest control: the fix must subtract the *name*, not the body.

    A function body is ordinary shell and what it calls is genuinely called.
    Blanket-ignoring everything between `{` and `}` would pass every other test
    in this file and reopen `r_2bafbad92ca9` inside every function anyone
    writes.
    """
    conn, path = db
    _mk_item(conn, verify=(f"chk() {{ {ABSENT} --check; }}; chk",))
    executor = RecordingExecutor()

    state = run_item(
        conn, path, ITEM, backend=None, root=repo, now=NOW, executor=executor
    )

    assert state == "blocked"
    assert executor.steps == []
    reason = conn.execute(
        "SELECT block_reason FROM item WHERE id = ?", (ITEM,)
    ).fetchone()[0]
    assert f"command -v {ABSENT}" in reason
    assert "command -v chk" not in reason, "the function name is not what is owed"
