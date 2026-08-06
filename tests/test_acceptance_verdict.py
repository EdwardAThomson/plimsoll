"""A criterion that was already true at freeze does not count toward the verdict.

Run ``r_82a8ccd47e77`` (17 items, 1h09m, $61.72, a playable pygame RPG) ended
``goal_verified`` on ``passed: 22, failed: [], unrunnable: []``. Six of those 22
had passed at the acceptance freeze baseline, before any item did any work, and
on a ``create`` run the tree at that moment holds ``SPEC.md`` and nothing else.
The clearest of the six says so in its own text:

    A human can actually see a window and play with a keyboard on a real
    display. Not commandable in this environment: no X/Wayland display is
    available to the harness, so only the headless surface path is verified
    automatically.

    SDL_VIDEODRIVER=dummy ... python -c "import pygame; pygame.init();
    s=pygame.display.set_mode((960,540)); print('surface', s.get_size())"

The criterion states that it cannot check the thing. The command opens a dummy
surface and exits 0, which it would do just as happily against an empty
directory. `passed_at_freeze` named all six, `progress` printed all six, and the
verdict counted all six: a footnote under a number does not change the number.

So they leave the arithmetic. `lifecycle.discount_vacuous` takes them out of the
numerator, the denominator and `goal_verdict`; everything else about them stays
(executed, one ``acceptance.ran`` each, named in full under the summary's
``vacuous`` key, amendable by id).

**The bucket.** A new one, not the existing ``unrunnable``. That bucket means
"could not be attempted", which `goal_verdict` treats as a reason the goal is
*not* verified; these criteria ran perfectly and passed, and routing them there
would fail every ``create`` run that happens to have written a criterion true of
an empty tree. It would also make one word mean two things in the one payload an
operator reads first. Excluded outright, named separately.

**Why this cannot be disposition-blind.** On ``adopt`` and ``extend`` the run is
pointed at a tree that already holds work, so passing at freeze is the ordinary
case and frequently the point. Discounting there would empty the verdict of most
of its content and turn a genuinely verified run vacuous, which is a worse defect
than the one being fixed and in the same direction. The controls below are an
``adopt`` run and an ``extend`` run whose criteria all pass at freeze and are all
counted anyway.

`-k "acceptance and verdict and control"` reaches the negative controls: the
module carries "acceptance" and "verdict", and each control names itself.

Every test here starts at ``cli.main(["run", ...])``. Only the backend is
scripted; the queue, the git repository, the freeze baseline, the verify
envelope and the ending are all real, which is `test_honest_endings`'s rule for
this path and is the only way the disposition under test is the one the harness
actually derived rather than one a fixture asserted.
"""

from __future__ import annotations

import json

import pytest

from plimsoll import cli
from plimsoll.db import open_db
from plimsoll.events import events_path, read_events
from plimsoll.faux_backend import FauxBackend, text_response, tool_call_response

RUN_ID = "r_vac000000001"

# The six criteria of `r_82a8ccd47e77` that passed at freeze, by their real ids
# and their real text, with commands that stand in for the real ones and keep
# the property that matters: each exits 0 against a tree with no work in it.
# Two of the stand-ins are the real command's own shape rather than a
# simplification, because the shape is the finding:
#
# - a_8ddbb9e02e55 and a_7d07036a6234 are the real predicates with the pygame
#   file extensions cut down. A `! grep -r ... tests/` passes when `tests/`
#   does not exist yet, and a `test -z "$(git ls-files | grep ...)"` passes
#   against an empty index. Both still pass at the end, which is what makes
#   them vacuous rather than wrong.
# - a_170d8fe1c400 ends `; echo "exit=$?"`, verbatim from the run. That
#   criterion could not have failed at any moment of the run's life: the last
#   command in the pipeline is the echo. It is here as one of the six and not
#   as a separate finding, because the criterion-writing prompt is where that
#   one belongs.
FREEZE_PASSING = [
    {
        # a_f573cab31dd3: the pinned interpreter, which the operator provided.
        "criterion": (
            "The repository's pinned interpreter exists and has pygame"
            " importable, and no other virtual environment was created."
        ),
        "command": "test -x /bin/sh",
    },
    {
        # a_170d8fe1c400: the start command, behind an echo.
        "criterion": (
            "The single documented start command boots the game, creates a real"
            " window surface and runs frames without error."
        ),
        "command": 'sh -c "exit 3"; echo "exit=$?"',
    },
    {
        # a_8ddbb9e02e55: no wall-clock dependence in a suite that is not there.
        "criterion": (
            "No test depends on wall-clock time or frame timing: no use of"
            " time.sleep, time.time, time.monotonic or datetime.now in the"
            " test suite."
        ),
        "command": "! grep -rnE '(time\\.(sleep|monotonic)|datetime\\.now)' tests/",
    },
    {
        # a_7d07036a6234: no binary assets in an empty index.
        "criterion": (
            "No binary image or sound assets are present or committed anywhere"
            " in the repository outside .venv/."
        ),
        "command": "test -z \"$(git ls-files | grep -iE '\\.(png|wav|ogg)$')\"",
    },
    {
        # a_9cd20b9fa174: the sources compile, there being none.
        "criterion": (
            "The game sources compile cleanly under Python 3.12 (no syntax or"
            " indentation errors anywhere in the package or tests)."
        ),
        "command": "test -z \"$(find . -name '*.syntaxerror')\"",
    },
    {
        # a_eed3fba49be2: the one that says in its own text that it cannot check
        # the thing it is for.
        "criterion": (
            "A human can actually see a window and play with a keyboard on a"
            " real display. Not commandable in this environment: no X/Wayland"
            " display is available to the harness, so only the headless surface"
            " path is verified automatically."
        ),
        "command": "printf 'surface (960, 540)\\n'",
    },
]

# The other sixteen, cut to their one load-bearing property: each is false until
# the run's single item writes `out1.txt` and true afterwards. That is what the
# sixteen real ones were (a pytest suite that did not exist at freeze), and the
# verdict after this fix is made of these and nothing else.
EARNED = [
    {
        "criterion": f"The artefact the run was asked for exists ({n} of 16).",
        "command": "test -f out1.txt",
    }
    for n in range(1, 17)
]

# A criterion true of the unbuilt tree that the run then breaks. Passing at
# freeze does not make this one vacuous: the run had it, and lost it.
BROKEN = {
    "criterion": "The artefact the run was asked for is absent.",
    "command": "test ! -f out1.txt",
}


def _spec_call(acceptance: list[dict]) -> dict:
    return {
        "goal": "One text artifact exists: out1.txt.",
        "mode": "closed",
        "mode_reason": "the end state is one enumerable file",
        "acceptance": acceptance,
        "scope": ["one text file at the project root"],
        "out_of_scope": ["anything beyond that file"],
        "environment": [{"fact": "posix shell available", "probe": "sh -c 'exit 0'"}],
        "assumptions": [],
    }


def _script(acceptance: list[dict]) -> list:
    return [
        tool_call_response([("emit_spec", _spec_call(acceptance))]),
        tool_call_response(
            [
                (
                    "emit_checklist",
                    {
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
                    },
                )
            ]
        ),
        text_response("plan: write out1.txt"),
        tool_call_response(
            [("write_file", {"path": "out1.txt", "content": "built 1\n"})]
        ),
        text_response("wrote out1.txt"),
        text_response("summary: out1.txt added"),
        tool_call_response([("emit_audit", {"findings": []})]),
    ]


@pytest.fixture
def drive(tmp_path, monkeypatch):
    """`plimsoll run` from argv, with the disposition the harness derives.

    ``seed`` decides it, exactly as `interpret.classify_decision` does and
    without the test asserting it: nothing in the target is ``create``, a
    human-authored ``SPEC.md`` is ``adopt``, anything else is ``extend``. A
    fixture that wrote ``disposition`` into the run row by hand would be
    testing the branch rather than the rule that reaches it.
    """

    def _drive(acceptance: list[dict], *, seed: dict[str, str] | None = None):
        backend = FauxBackend(script=_script(acceptance))
        monkeypatch.setattr("plimsoll.live_backend.LiveBackend", lambda **kw: backend)
        root = tmp_path / "project"
        root.mkdir(parents=True, exist_ok=True)
        for name, content in (seed or {}).items():
            (root / name).write_text(content, encoding="utf-8")
        code = cli.main(
            [
                "run",
                str(root),
                "--prompt",
                "Build one text artifact, out1.txt, stating it was built.",
                "--executor",
                "loop",
                "--run-id",
                RUN_ID,
            ]
        )
        return code, root

    return _drive


HUMAN_SPEC = {
    # No harness stamp, so SURVEY reads it as human-authored: `adopt`.
    "SPEC.md": "# The thing\n\nIt already exists and this run extends it.\n",
    "legacy.py": "VALUE = 1\n",
}
PARTIAL_TREE = {
    # Present but not a SPEC: `extend`.
    "legacy.py": "VALUE = 1\n",
    "README.md": "the project so far\n",
}


def _ending(root) -> dict:
    (ended,) = [e for e in read_events(events_path(root)) if e["type"] == "run.ended"]
    return ended["data"]["acceptance"]


def _disposition(root) -> str:
    conn = open_db(root)
    try:
        return conn.execute(
            "SELECT disposition FROM run WHERE id = ?", (RUN_ID,)
        ).fetchone()[0]
    finally:
        conn.close()


def _end_reason(root) -> str:
    conn = open_db(root)
    try:
        return conn.execute(
            "SELECT end_reason FROM run WHERE id = ?", (RUN_ID,)
        ).fetchone()[0]
    finally:
        conn.close()


# --- the reconstruction -----------------------------------------------------


def test_the_six_criteria_that_passed_at_freeze_leave_the_verdict(drive):
    """`r_82a8ccd47e77`'s shape: 22 counted, six of them attesting to nothing.

    Fails on ``main``, which records ``criteria: 22, passed: 22`` and reaches
    ``goal_verified`` with six of the 22 true before the run started. Here the
    same ending is made of sixteen, and the six are named rather than dropped.
    """
    code, root = drive(FREEZE_PASSING + EARNED)

    assert _disposition(root) == "create"
    acceptance = _ending(root)
    assert acceptance["criteria"] == 16, "the denominator lost the six"
    assert acceptance["passed"] == 16
    assert acceptance["failed"] == []
    assert acceptance["unrunnable"] == [], "a pass is not an unrunnable"
    assert [e["criterion"] for e in acceptance["vacuous"]] == [
        c["criterion"] for c in FREEZE_PASSING
    ]
    assert all(e["criterion_id"] for e in acceptance["vacuous"]), (
        "named by the id amend-acceptance takes"
    )
    # The run still earned its ending, on the sixteen that were about its work.
    assert acceptance["verified"] is True
    assert _end_reason(root) == "goal_verified"
    assert code == 0


def test_a_discounted_criterion_is_still_executed_and_still_in_the_stream(drive):
    """Removed from the arithmetic, removed from nothing else.

    The commands still ran, at freeze and at the ending, and both executions
    are still in the stream. A fix that stopped executing them would lose the
    only evidence that they attest to nothing, and would lose the case below
    where one of them fails at the end.
    """
    _, root = drive(FREEZE_PASSING + EARNED)

    events = read_events(events_path(root))
    baseline = [e for e in events if e["type"] == "acceptance.baseline"]
    ending = [e for e in events if e["type"] == "acceptance.ran"]
    assert len(baseline) == 22 and len(ending) == 22
    discounted = {e["criterion_id"] for e in _ending(root)["vacuous"]}
    assert len(discounted) == 6
    assert discounted <= {e["data"]["criterion_id"] for e in ending}
    assert all(
        e["data"]["exit_code"] == 0
        for e in ending
        if e["data"]["criterion_id"] in discounted
    )


def test_a_create_run_whose_every_criterion_passed_at_freeze_is_not_a_success(drive):
    """Nothing left to judge is not a verdict of yes.

    The dangerous shape of this fix: strip every criterion out of the
    arithmetic and a run reaches an empty numerator over an empty denominator,
    which `all()` calls true. A closed run with no criteria at all falls back
    to ``mode`` and ends ``goal_verified`` (`goal_verdict`), and this must not
    reach that fallback, because this run *had* criteria and they were all
    about nothing.
    """
    code, root = drive(list(FREEZE_PASSING))

    acceptance = _ending(root)
    assert acceptance["criteria"] == 0
    assert acceptance["passed"] == 0
    assert len(acceptance["vacuous"]) == 6, "recorded, not forgotten"
    assert acceptance["verified"] is False
    assert _end_reason(root) == "goal_unverified"
    assert code == 1


def test_acceptance_verdict_control_a_criterion_broken_after_freeze_still_counts(
    drive,
):
    """The discount removes evidence for the goal and never evidence against it.

    ``test ! -f out1.txt`` passes at freeze, because nothing has been built,
    and fails at the ending, because the run built it. That is not a criterion
    attesting to nothing: it is the run breaking something that was true of the
    tree it was given, which is a real finding about real work. A rule keyed on
    "passed at freeze" alone would discount it and turn this run
    ``goal_verified`` on the strength of having hidden its own failure.
    """
    code, root = drive([BROKEN] + EARNED)

    acceptance = _ending(root)
    assert acceptance["criteria"] == 17, "nothing was discounted"
    assert "vacuous" not in acceptance
    assert [f["criterion"] for f in acceptance["failed"]] == [BROKEN["criterion"]]
    assert _end_reason(root) == "goal_unverified"
    assert code == 1


# --- the controls: the dispositions where this must not fire ----------------


@pytest.mark.parametrize(
    "seed,expected",
    [(HUMAN_SPEC, "adopt"), (PARTIAL_TREE, "extend")],
    ids=["adopt", "extend"],
)
def test_acceptance_verdict_control_an_existing_tree_keeps_its_criteria(
    drive, seed, expected
):
    """The control that decides whether this fix is safe.

    An ``adopt`` or ``extend`` run is pointed at a tree that already holds
    work. Its criteria describe an end state, some of it already true, and the
    run is responsible for it still being true at the end. Every criterion here
    passes at freeze and every one of them is counted: the verdict is 22 of 22
    and ``goal_verified``, exactly as before this change.

    This fails against any rule that keys on "passed at freeze" without asking
    the disposition. It is the load-bearing control, because the failure it
    guards against is the one that would strip a genuinely verified run of its
    verdict, and that failure looks like the fix working.
    """
    # `test -x /bin/sh` and its five siblings are all true of the seeded tree
    # before item 1, and all still true after.
    code, root = drive(FREEZE_PASSING + EARNED, seed=seed)

    assert _disposition(root) == expected
    acceptance = _ending(root)
    assert acceptance["criteria"] == 22, "the whole verdict, not the sixteen"
    assert acceptance["passed"] == 22
    assert "vacuous" not in acceptance, "nothing is discounted on this disposition"
    # The footnote is still recorded, because it is still worth knowing which
    # part of the verdict was true before the run started.
    assert len(acceptance["passed_at_freeze"]) == 6
    assert acceptance["verified"] is True
    assert _end_reason(root) == "goal_verified"
    assert code == 0


def test_acceptance_verdict_control_a_run_with_nothing_true_at_freeze_is_unchanged(
    drive,
):
    """The healthy ``create`` run says nothing new and counts everything.

    An implementation that discounted whatever it could not account for would
    pass every test above and fail here.
    """
    code, root = drive(list(EARNED))

    acceptance = _ending(root)
    assert acceptance["criteria"] == 16
    assert "vacuous" not in acceptance
    assert "passed_at_freeze" not in acceptance
    assert _end_reason(root) == "goal_verified"
    assert code == 0


# --- what the operator is told ----------------------------------------------


def test_progress_says_why_the_denominator_is_smaller(drive):
    """A count that dropped from 22 to 16 has to say where the six went.

    `progress` is the whole of what a detached run says to a reader, and a
    denominator that shrinks without explanation is worse than the footnote it
    replaces. Under the verdict, with the recorded total, and each of the six
    named.
    """
    from plimsoll.progress import render_progress

    _, root = drive(FREEZE_PASSING + EARNED)
    conn = open_db(root)
    try:
        report = render_progress(conn, full=True)
    finally:
        conn.close()

    assert "goal_verified" in report
    assert "6 of 22 acceptance criteria passed at freeze" in report
    assert "are not counted: the verdict is the other 16" in report
    assert "A human can actually see a window" in report
    for entry in _ending(root)["vacuous"]:
        assert entry["criterion_id"] in report


def test_progress_on_an_adopt_run_does_not_claim_a_discount(drive):
    """The same reader, the other disposition, and no false claim.

    The line must not tell an ``adopt`` operator that six criteria were left
    out of a verdict that was made of all 22 of them.
    """
    from plimsoll.progress import render_progress

    _, root = drive(FREEZE_PASSING + EARNED, seed=HUMAN_SPEC)
    conn = open_db(root)
    try:
        report = render_progress(conn, full=True)
    finally:
        conn.close()

    assert "goal_verified" in report
    assert "6 of 22 acceptance criteria also passed at freeze" in report
    assert "are counted" in report
    assert "not counted" not in report


def test_the_terminal_says_it_too(drive, capsys):
    """`cli` returns non-zero and says what emptied the verdict.

    The all-vacuous ending is the one an operator will not otherwise be able
    to read: `_report_unverified` used to answer a zero denominator with "no
    acceptance criteria were recorded for this run", which on this run is
    false and sends the reader to INTERPRET for a defect in the criteria's
    content rather than their absence.
    """
    code, _ = drive(list(FREEZE_PASSING))
    printed = capsys.readouterr().out

    assert code == 1
    assert "all 6 acceptance criteria passed at freeze" in printed
    assert "no acceptance criteria were recorded" not in printed
    assert "A human can actually see a window" in printed


def test_the_schema_notes_the_new_key():
    """SCHEMA.md carries the payload's shape, and ``vacuous`` is part of it."""
    from pathlib import Path

    schema = (Path(__file__).resolve().parent.parent / "docs/SCHEMA.md").read_text(
        encoding="utf-8"
    )
    assert "vacuous" in schema
    assert "r_82a8ccd47e77" in schema


def test_the_ending_payload_is_json_round_trippable(drive):
    """Whatever else changes, the ending stays a payload a reader can parse."""
    _, root = drive(FREEZE_PASSING + EARNED)

    (line,) = [
        line
        for line in events_path(root).read_text(encoding="utf-8").splitlines()
        if '"run.ended"' in line
    ]
    assert json.loads(line)["data"]["acceptance"]["criteria"] == 16
