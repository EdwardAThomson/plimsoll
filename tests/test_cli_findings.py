"""`plimsoll finding`: the edge that was missing from the open-run feature.

`findings.record_finding` had a table under it, `FINDINGS.md` and the open
`progress` rendering over it, and `stall` reading the event it emits. Nothing
in production called it: the only caller was the e2e driver. So an open run
could not put a result anywhere the harness would look, and both readers said
so in the worst possible way. `progress` reported "established: nothing yet"
at a run that had established plenty, and `stall`, whose definition of a
result is a `finding.recorded` event, called every open run stalled.

The tests that matter are the two that follow a finding all the way out
again: into `progress.render_progress` (the operator's window) and into the
event stream (what `stall` counts). Each behaviour here is paired with a
refusal, so a command that accepted everything would fail this file rather
than pass it.
"""

from __future__ import annotations

import argparse
import json

import pytest

from plimsoll.cli import main
from plimsoll.db import open_db
from plimsoll.progress import render_progress

RUN_ID = "r_1234567890ab"
ITEM_ID = "i_00000000000a"
NOW = 1_753_747_200

CLAIM = "git is on PATH in the run environment"
EVIDENCE = "command -v git exited 0 (/usr/bin/git)"
OBTAINED_BY = "item #0 verify: command -v git"


def _mk_run(root, *, mode="open", ended=False):
    conn = open_db(root)
    try:
        with conn:
            conn.execute(
                "INSERT INTO run (id, prompt, mode, goal, disposition, backend,"
                " model, preset, executor, started_at, ended_at, end_reason)"
                " VALUES (?, 'p', ?, 'find out which targets run', 'create',"
                " 'claude-cli', 'opus', 'full', 'delegate', ?, ?, ?)",
                (
                    RUN_ID,
                    mode,
                    NOW,
                    NOW + 60 if ended else None,
                    "operator_stopped" if ended else None,
                ),
            )
    finally:
        conn.close()


def _mk_item(root, item_id=ITEM_ID, run_id=RUN_ID):
    conn = open_db(root)
    try:
        with conn:
            conn.execute(
                "INSERT INTO item (id, run_id, ordinal, statement, kind, owner,"
                " bears_on, state, created_at) VALUES (?, ?, 0, 'probe git',"
                " 'inquiry', 'agent', 'tells us whether git is usable',"
                " 'done', ?)",
                (item_id, run_id, NOW),
            )
    finally:
        conn.close()


def _findings(root):
    conn = open_db(root)
    try:
        return conn.execute(
            "SELECT id, status, claim, evidence, obtained_by, obstruction,"
            " item_id FROM finding ORDER BY recorded_at, id"
        ).fetchall()
    finally:
        conn.close()


def _events(root, type_):
    conn = open_db(root)
    try:
        return [
            (item_id, json.loads(data))
            for item_id, data in conn.execute(
                "SELECT item_id, data FROM event WHERE run_id = ? AND type = ?"
                " ORDER BY seq",
                (RUN_ID, type_),
            )
        ]
    finally:
        conn.close()


def _progress(root) -> str:
    conn = open_db(root)
    try:
        # git_root=None: this asserts on the finding lines, and probing a pid
        # file and a repo that do not exist here would only add noise.
        # full=True: these follow a finding all the way into the operator's
        # window, including its evidence and route, which the compact default
        # deliberately omits.
        return render_progress(conn, now=NOW + 3600, full=True)
    finally:
        conn.close()


def _established(root, **overrides):
    argv = [
        "finding",
        str(root),
        "--established",
        "--claim",
        CLAIM,
        "--evidence",
        EVIDENCE,
        "--obtained-by",
        OBTAINED_BY,
    ]
    for flag, value in overrides.items():
        argv += [f"--{flag.replace('_', '-')}", value]
    return main(argv)


# --- the finding lands --------------------------------------------------------


def test_an_established_finding_reaches_the_table_and_the_file(tmp_path):
    _mk_run(tmp_path)
    assert _established(tmp_path) == 0
    rows = _findings(tmp_path)
    assert len(rows) == 1
    fid, status, claim, evidence, obtained_by, obstruction, item_id = rows[0]
    assert (status, claim, evidence, obtained_by) == (
        "established",
        CLAIM,
        EVIDENCE,
        OBTAINED_BY,
    )
    assert obstruction is None and item_id is None
    assert fid.startswith("f_")

    # FINDINGS.md is a rendering of that row, regenerated on insert (SCHEMA.md
    # §2), and the run root is where the operator will look for it.
    text = (tmp_path / "FINDINGS.md").read_text(encoding="utf-8")
    assert CLAIM in text
    assert f"- evidence: {EVIDENCE}" in text
    assert text.index("## Established") < text.index("## Ruled out")


def test_a_ruled_out_finding_carries_its_obstruction(tmp_path):
    _mk_run(tmp_path)
    assert (
        main(
            [
                "finding",
                str(tmp_path),
                "--ruled-out",
                "--claim",
                "the vendored parser cannot be built here",
                "--evidence",
                "make exited 2 on both attempts",
                "--obtained-by",
                "item #2 verify: make parser",
                "--obstruction",
                "the build needs a toolchain this box does not have",
            ]
        )
        == 0
    )
    rows = _findings(tmp_path)
    assert len(rows) == 1
    assert rows[0][1] == "ruled_out"
    assert rows[0][5] == "the build needs a toolchain this box does not have"


def test_a_finding_can_name_the_item_it_came_out_of(tmp_path):
    _mk_run(tmp_path)
    _mk_item(tmp_path)
    assert _established(tmp_path, item=ITEM_ID) == 0
    assert _findings(tmp_path)[0][6] == ITEM_ID


# --- what reads it ------------------------------------------------------------


def test_a_recorded_finding_shows_up_in_progress(tmp_path):
    """The whole point: the operator's window can finally show a result.

    The before/after in one test is deliberate. "established: nothing yet" is
    what every real open run printed, and it is indistinguishable from a run
    that had done nothing, so the assertion that matters is that the line
    changes, not merely that some text is present.
    """
    _mk_run(tmp_path)
    before = _progress(tmp_path)
    assert "established: nothing yet" in before
    assert CLAIM not in before
    assert "nothing established yet" in before

    assert _established(tmp_path) == 0

    after = _progress(tmp_path)
    assert "established: nothing yet" not in after
    assert f"    - {CLAIM}" in after
    assert f"      evidence: {EVIDENCE}" in after
    assert f"      obtained by: {OBTAINED_BY}" in after
    # The §7 window arithmetic keys off recorded_at, so it too was dead before
    # anything could be recorded.
    assert "nothing established yet" not in after
    assert "since last established:" in after


def test_a_ruled_out_finding_renders_under_ruled_out_not_established(tmp_path):
    """The negative control for the rendering: the two sections stay separate.

    A recorder that ignored `--ruled-out` and stored everything as established
    would pass the test above and fail this one.
    """
    _mk_run(tmp_path)
    assert (
        main(
            [
                "finding",
                str(tmp_path),
                "--ruled-out",
                "--claim",
                "the socket path approach is a dead end",
                "--evidence",
                "connect() returned ECONNREFUSED on every attempt",
                "--obtained-by",
                "item #3 verify: probe the socket",
                "--obstruction",
                "nothing is listening and nothing may be started",
            ]
        )
        == 0
    )
    report = _progress(tmp_path)
    established, ruled = report.index("established:"), report.index("ruled out:")
    assert established < ruled
    assert "established: nothing yet" in report
    assert report.index("the socket path approach is a dead end") > ruled
    assert "    obstruction: nothing is listening" in report


def test_the_finding_recorded_event_is_emitted(tmp_path):
    """`stall` defines a result as this event and nothing else.

    With no path to `record_finding`, the event never appeared, so every open
    run looked permanently stalled no matter how much it had learned. The data
    shape is asserted too: `stall` reads the type, and the watcher reads the
    payload (SCHEMA.md §3).
    """
    _mk_run(tmp_path)
    _mk_item(tmp_path)
    assert _established(tmp_path, item=ITEM_ID) == 0
    events = _events(tmp_path, "finding.recorded")
    assert len(events) == 1
    item_id, data = events[0]
    assert item_id == ITEM_ID
    assert data == {"status": "established", "claim": CLAIM}


# --- refusals -----------------------------------------------------------------


def test_a_closed_run_accepts_findings_since_amendments_need_them(tmp_path):
    """This test asserted the opposite until 2026-08-01, and it was wrong.

    The refusal it encoded reasoned that "a closed run's progress rendering
    never reads the finding table, so a row stored here would go where nothing
    looks". `write_findings` regenerates FINDINGS.md on every insert whatever
    the mode, so it was always on disk; and `amend.amend_verify` now reads the
    table to decide whether a verify may be replaced. With the refusal in
    place, the correction path was unreachable on closed runs — the exact kind
    of run the July 33-against-29 incident and run r_b2c588921361 both died on.

    Full coverage of the closed-run path is in test_closed_run_amendment.py;
    this keeps the assertion here honest rather than deleted.
    """
    _mk_run(tmp_path, mode="closed")
    assert _established(tmp_path) == 0
    assert len(_findings(tmp_path)) == 1


def test_a_finished_run_accepts_findings_because_amendments_need_them(tmp_path):
    """It refused until 2026-08-02, and the refusal made the correction path
    unreachable on the runs that need it most.

    `amend-verify` is paid for with an established finding of the run whose
    verify is being replaced. A verify proved wrong after its run ended is
    proved wrong with evidence gathered after the end, so a refusal here left
    the reopened door with nothing able to unlock it. The July 33-against-29
    incident is exactly that shape: a closed run, blocked at the retry limit,
    the code right and the test wrong, and the proof only available once the
    run had stopped.
    """
    _mk_run(tmp_path, ended=True)
    assert _established(tmp_path) == 0
    assert len(_findings(tmp_path)) == 1


def test_a_finding_recorded_after_the_run_ended_says_so_in_the_file(tmp_path):
    """The condition on opening it: the run's history is corrected, not
    rewritten. A flat list would let the run appear to have known, while it was
    running, something nobody knew until after it stopped."""
    _mk_run(tmp_path, ended=True)
    assert _established(tmp_path) == 0
    text = (tmp_path / "FINDINGS.md").read_text(encoding="utf-8")
    assert "- recorded: after the run ended" in text


def test_a_finding_of_a_live_run_is_not_marked_as_a_later_correction(tmp_path):
    """Negative control on the marker. It is derived from `recorded_at`
    against `run.ended_at`, and a marker that appeared on every finding would
    say nothing at all."""
    _mk_run(tmp_path)
    assert _established(tmp_path) == 0
    text = (tmp_path / "FINDINGS.md").read_text(encoding="utf-8")
    assert "after the run ended" not in text


def _finding_help_text() -> str:
    """The `finding` subparser's own help and description, as argparse holds it.

    Private argparse attributes on purpose: the subparser object and the help
    line that lists it are reachable no other way, and reading them is the
    difference between checking the text a user sees and checking a copy of it
    kept in a test.
    """
    from plimsoll.cli import build_parser

    parser = build_parser()
    (sub,) = [
        action
        for action in parser._actions
        if isinstance(action, argparse._SubParsersAction)
    ]
    (listed,) = [
        choice for choice in sub._choices_actions if choice.dest == "finding"
    ]
    return f"{listed.help}\n{sub.choices['finding'].description}"


# Each run shape `plimsoll finding` accepts, paired with the words the help
# text has to use about it. The pairing is the whole point: delete a refusal
# without updating the prose and the right-hand side fails; soften the prose
# without checking the code and the left-hand side does. `--help` said "Open
# runs only" for a day after 5be7909 made it false, which is how the text a
# user reads becomes the last thing anybody checks.
ACCEPTED_RUNS = (
    ("live-open", {}, "open"),
    ("live-closed", {"mode": "closed"}, "closed run"),
    ("ended", {"ended": True}, "ended"),
)

# Sentences the help text must not contain, because none of them is true. The
# first is the one that actually went stale.
RESTRICTIONS_THAT_DO_NOT_EXIST = ("open runs only", "open-mode only", "open run only")


def test_the_finding_help_and_what_it_accepts_cannot_drift_apart_control(tmp_path):
    """The control for defect 3: the text and the behaviour, on one table.

    `--help` said "Open runs only" from 5be7909 (which let closed runs record
    findings, because `amend-verify` is paid for with one and wrong verifies
    park on closed runs) until this landed, and nothing could notice. A
    subcommand whose documented restriction does not exist is worse than an
    undocumented one: an agent reads it and does not try, which is how a
    correction path ends up built, tested and unused.

    Both directions are locked. Every run shape the command accepts is
    exercised here and must be named in the text, so deleting a refusal
    without updating the prose fails; and no sentence claiming a restriction
    may survive in the text, so softening the prose without checking the code
    fails too.
    """
    text = _finding_help_text()
    for name, shape, phrase in ACCEPTED_RUNS:
        root = tmp_path / name
        root.mkdir()
        _mk_run(root, **shape)
        assert _established(root) == 0, f"{name} run was refused"
        assert len(_findings(root)) == 1
        assert phrase in text, f"{name} runs are accepted but the help omits them"
    for stale in RESTRICTIONS_THAT_DO_NOT_EXIST:
        assert stale not in text.lower()


def test_without_a_state_database_it_fails_loudly(tmp_path, capsys):
    assert _established(tmp_path / "nowhere") == 1
    assert "no state database" in capsys.readouterr().err


def test_it_does_not_invent_a_run(tmp_path, capsys):
    """The negative control on run selection: an empty database is an error."""
    open_db(tmp_path).close()
    assert _established(tmp_path) == 1
    assert "no run" in capsys.readouterr().err


def test_an_empty_claim_is_refused_in_the_librarys_own_words(tmp_path, capsys):
    """Surfaced, not re-implemented: the message is `findings`' own.

    `--claim` is not an argparse-required flag precisely so this refusal comes
    from the one place that owns the rule (SCHEMA.md §1: a claim with no
    recorded route to its evidence is what the schema exists to refuse).
    """
    _mk_run(tmp_path)
    assert (
        main(
            [
                "finding",
                str(tmp_path),
                "--established",
                "--evidence",
                EVIDENCE,
                "--obtained-by",
                OBTAINED_BY,
            ]
        )
        == 1
    )
    assert "claim must be a non-empty string" in capsys.readouterr().err
    assert _findings(tmp_path) == []


@pytest.mark.parametrize("missing", ["evidence", "obtained-by"])
def test_a_claim_without_its_route_to_evidence_is_refused(tmp_path, capsys, missing):
    _mk_run(tmp_path)
    argv = ["finding", str(tmp_path), "--established", "--claim", CLAIM]
    if missing != "evidence":
        argv += ["--evidence", EVIDENCE]
    if missing != "obtained-by":
        argv += ["--obtained-by", OBTAINED_BY]
    assert main(argv) == 1
    assert "must be a non-empty string" in capsys.readouterr().err
    assert _findings(tmp_path) == []


def test_ruled_out_without_an_obstruction_is_refused(tmp_path, capsys):
    """A dead end with no stated obstruction is not a ledger entry."""
    _mk_run(tmp_path)
    assert (
        main(
            [
                "finding",
                str(tmp_path),
                "--ruled-out",
                "--claim",
                "the vendored parser cannot be built here",
                "--evidence",
                "make exited 2",
                "--obtained-by",
                "item #2 verify: make parser",
            ]
        )
        == 1
    )
    assert "requires an obstruction" in capsys.readouterr().err
    assert _findings(tmp_path) == []


def test_established_with_an_obstruction_is_refused(tmp_path, capsys):
    """The mirror image: an established claim carrying one is a category error."""
    _mk_run(tmp_path)
    assert _established(tmp_path, obstruction="none really") == 1
    assert "cannot carry an obstruction" in capsys.readouterr().err
    assert _findings(tmp_path) == []


def test_an_unlabelled_finding_is_refused(tmp_path):
    """Neither --established nor --ruled-out: argparse refuses, exit 2.

    Defaulting to established would silently promote a dead end into a result,
    which is the one mislabelling the ledger cannot survive.
    """
    _mk_run(tmp_path)
    with pytest.raises(SystemExit) as exc:
        main(
            [
                "finding",
                str(tmp_path),
                "--claim",
                CLAIM,
                "--evidence",
                EVIDENCE,
                "--obtained-by",
                OBTAINED_BY,
            ]
        )
    assert exc.value.code == 2
    assert _findings(tmp_path) == []


def test_an_item_from_another_run_is_refused(tmp_path, capsys):
    """A finding filed against work this run did not do is not this run's."""
    _mk_run(tmp_path)
    conn = open_db(tmp_path)
    try:
        with conn:
            conn.execute(
                "INSERT INTO run (id, prompt, mode, goal, disposition, backend,"
                " model, preset, executor, started_at) VALUES ('r_other', 'p',"
                " 'open', 'g', 'create', 'api', 'm', 'full', 'loop', ?)",
                (NOW - 600,),
            )
    finally:
        conn.close()
    _mk_item(tmp_path, item_id="i_00000000000b", run_id="r_other")

    assert _established(tmp_path, item="i_00000000000b") == 1
    assert "must name an item this run planned" in capsys.readouterr().err
    assert _findings(tmp_path) == []


def test_an_unknown_item_is_refused(tmp_path, capsys):
    _mk_run(tmp_path)
    assert _established(tmp_path, item="i_deadbeefdead") == 1
    assert "no item 'i_deadbeefdead'" in capsys.readouterr().err
    assert _findings(tmp_path) == []


def test_a_human_authored_findings_file_is_not_overwritten(tmp_path, capsys):
    """The §2 stamp discipline reaches the CLI too, as a refusal not a crash."""
    _mk_run(tmp_path)
    (tmp_path / "FINDINGS.md").write_text("# my notes\n", encoding="utf-8")
    assert _established(tmp_path) == 1
    assert "human-authored" in capsys.readouterr().err
    assert (tmp_path / "FINDINGS.md").read_text(encoding="utf-8") == "# my notes\n"


# --- corrections reach the flag, the file and the operator's window -----------
#
# The library refusals are covered in tests/test_finding_containment.py. What
# these add is the path an agent actually takes: a `--supersedes` flag that
# exists, carries an id through to the store, and changes what `progress`
# shows. The audit of 2026-07-30 could not correct itself because there was no
# flag to reach for; a correct library with no CLI edge is this repo's
# recurring failure, not a new one.


def test_a_correction_supersedes_the_finding_it_names(tmp_path):
    _mk_run(tmp_path)
    assert _established(tmp_path) == 0
    (old,) = [f[0] for f in _findings(tmp_path)]

    argv = [
        "finding",
        str(tmp_path),
        "--established",
        "--claim",
        "git is on PATH, but only via the session-scoped fnm shim",
        "--evidence",
        "command -v git -> /run/user/1000/fnm_multishells/git",
        "--obtained-by",
        "item #1 re-probe with a clean environment",
        "--supersedes",
        old,
    ]
    assert main(argv) == 0

    rows = _findings(tmp_path)
    assert len(rows) == 2, "the wrong claim is kept, not deleted"
    conn = open_db(tmp_path)
    try:
        # Selected by the relation, not by row order: both findings land in
        # the same second, so `ORDER BY recorded_at, id` is a tiebreak on the
        # hash and says nothing about which came first.
        assert conn.execute(
            "SELECT supersedes FROM finding WHERE supersedes IS NOT NULL"
        ).fetchall() == [(old,)]
    finally:
        conn.close()

    body = (tmp_path / "FINDINGS.md").read_text(encoding="utf-8")
    established, superseded = body.split("## Superseded")
    assert "fnm shim" in established and CLAIM not in established
    assert CLAIM in superseded

    window = _progress(tmp_path)
    assert "fnm shim" in window
    assert CLAIM not in window, "a corrected claim must not read as current"
    assert "superseded: 1" in window


def test_an_unknown_supersedes_id_is_refused(tmp_path, capsys):
    _mk_run(tmp_path)
    assert _established(tmp_path, supersedes="f_000000000000") == 1
    assert "no finding 'f_000000000000'" in capsys.readouterr().err
    assert _findings(tmp_path) == [], "refusal precedes the insert"


def test_an_ordinary_finding_needs_no_supersedes(tmp_path):
    """Negative control: the flag is optional, and a run that never corrects
    itself must render exactly as it did before the column existed."""
    _mk_run(tmp_path)
    assert _established(tmp_path) == 0
    window = _progress(tmp_path)
    assert CLAIM in window
    assert "superseded" not in window
