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

**How these criteria reach the verdict (2026-08-06).** INTERPRET now executes
the criteria it emits against the target directory and hands back what already
passes (`interpret._sharpen_acceptance`), so the six commands of
`r_82a8ccd47e77` no longer survive emission on a ``create`` run: the defect this
module is about is caught a step earlier and the interpretation is refused
outright. That is the fix working, and it does not make the discount dead
machinery. Two roads still reach a criterion that passes at freeze and passes
again at the end, and this module drives both:

- **The road INTERPRET cannot close.** The probe runs when the criteria are
  written; the freeze baseline runs three files later, after INTERPRET has
  written ``SPEC.md`` and ``ASSUMPTIONS.md`` and PLAN has written
  ``checklist.yaml``. A criterion that is false against the operator's tree and
  true against the harness's own output passes the probe and is caught at
  freeze. `FREEZE_PASSING` is six of those, and it is why the freeze baseline
  still earns its second execution of the same commands.
- **An interpretation that predates the probe.** A resumed run, or a database
  written before any of this existed, has criteria recorded the old way and
  nothing to re-judge them. `legacy_drive` is that run and carries
  `r_82a8ccd47e77`'s six commands verbatim.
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
# and their real text. The commands are stand-ins, as they always were in this
# module, and what they stand in for changed on 2026-08-06.
#
# They used to be commands that exit 0 against a tree with no work in it. That
# is now caught at emission and the interpretation is refused, so a criterion of
# that shape can no longer reach a verdict at all and a module asserting what
# the verdict does with one would be asserting about an unreachable state.
#
# What reaches the verdict today is the criterion the probe cannot see: false
# against the operator's directory when the model writes it, true at the freeze
# baseline because INTERPRET wrote `SPEC.md` and `ASSUMPTIONS.md` and PLAN wrote
# `checklist.yaml` in between, and true again at the end. Each of the six is one
# of those. `r_82a8ccd47e77`'s own commands are not lost: they are in
# `LEGACY_FREEZE_PASSING` below, on the run whose interpretation predates the
# probe, which is the other road to the same verdict.
AFTER_INTERPRET = (
    "test -f SPEC.md",
    "test -f ASSUMPTIONS.md",
    "test -f checklist.yaml",
    "test -s ASSUMPTIONS.md",
    "grep -q . SPEC.md",
    "test -r checklist.yaml",
)
CRITERION_TEXTS = (
    # a_f573cab31dd3: the pinned interpreter, which the operator provided.
    "The repository's pinned interpreter exists and has pygame importable, and"
    " no other virtual environment was created.",
    # a_170d8fe1c400: the start command, behind an echo.
    "The single documented start command boots the game, creates a real window"
    " surface and runs frames without error.",
    # a_8ddbb9e02e55: no wall-clock dependence in a suite that is not there.
    "No test depends on wall-clock time or frame timing: no use of time.sleep,"
    " time.time, time.monotonic or datetime.now in the test suite.",
    # a_7d07036a6234: no binary assets in an empty index.
    "No binary image or sound assets are present or committed anywhere in the"
    " repository outside .venv/.",
    # a_9cd20b9fa174: the sources compile, there being none.
    "The game sources compile cleanly under Python 3.12 (no syntax or"
    " indentation errors anywhere in the package or tests).",
    # a_eed3fba49be2: the one that says in its own text that it cannot check the
    # thing it is for.
    "A human can actually see a window and play with a keyboard on a real"
    " display. Not commandable in this environment: no X/Wayland display is"
    " available to the harness, so only the headless surface path is verified"
    " automatically.",
)
FREEZE_PASSING = [
    {"criterion": text, "command": command}
    for text, command in zip(CRITERION_TEXTS, AFTER_INTERPRET, strict=True)
]

# The same six criteria with `r_82a8ccd47e77`'s own commands, for the run whose
# interpretation predates the probe (`legacy_drive`). Two of the six are the
# real command's own shape rather than a simplification, because the shape is
# the finding:
#
# - a_8ddbb9e02e55 and a_7d07036a6234 are the real predicates with the pygame
#   file extensions cut down. A `! grep -r ... tests/` passes when `tests/`
#   does not exist yet, and a `test -z "$(git ls-files | grep ...)"` passes
#   against an empty index. Both still pass at the end, which is what makes
#   them vacuous rather than wrong.
# - a_170d8fe1c400 ends `; echo "exit=$?"`, verbatim from the run. That
#   criterion could not have failed at any moment of the run's life: the last
#   command in the pipeline is the echo.
LEGACY_COMMANDS = (
    "test -x /bin/sh",
    'sh -c "exit 3"; echo "exit=$?"',
    "! grep -rnE '(time\\.(sleep|monotonic)|datetime\\.now)' tests/",
    "test -z \"$(git ls-files | grep -iE '\\.(png|wav|ogg)$')\"",
    "test -z \"$(find . -name '*.syntaxerror')\"",
    "printf 'surface (960, 540)\\n'",
)
LEGACY_FREEZE_PASSING = [
    {"criterion": text, "command": command}
    for text, command in zip(CRITERION_TEXTS, LEGACY_COMMANDS, strict=True)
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

# A criterion true at the freeze baseline that the run then breaks. Passing at
# freeze does not make this one vacuous: the run had it, and lost it.
#
# The `test -f SPEC.md &&` half is what makes it survive emission rather than a
# decoration: without it the command exits 0 against the directory INTERPRET is
# pointed at and is handed straight back to its author. With it the criterion is
# false when written, true at freeze, and false at the end, which is the exact
# freeze-to-end pair this control is about. `&&` propagates the failure of its
# left side, so nothing here is swallowed.
BROKEN = {
    "criterion": "The artefact the run was asked for is absent.",
    "command": "test -f SPEC.md && test ! -f out1.txt",
}
LEGACY_BROKEN = {
    "criterion": BROKEN["criterion"],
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


@pytest.fixture
def legacy_drive(drive, monkeypatch):
    """The same run, interpreted by a harness that had no emission-time probe.

    A resumed run, or a database written before any of this existed, has its
    criteria recorded the old way: nothing executed them when they were written
    and nothing can go back and do it now. `_sharpen_acceptance` is the whole of
    what such a run did not have, so neutralising it is the whole of the
    simulation, and everything after it -- the freeze baseline, the verify
    envelope, the ending, the discount -- is the code under test, unmodified.

    Deliberately *only* that. `probes_the_tree` still measures and INTERPRET
    still records what it measured, because the tree really was empty and
    recording otherwise would be a fixture asserting a fact rather than the
    harness deriving one. The other half of "predates all this" -- a stream
    carrying no `probed` key at all -- is pinned directly against
    `lifecycle.discounts_vacuous` below, where the state can be built without
    pretending a live INTERPRET wrote it.
    """

    def _passthrough(spec, turn, **kwargs):
        return spec

    def _drive_legacy(acceptance, *, seed=None):
        monkeypatch.setattr("plimsoll.interpret._sharpen_acceptance", _passthrough)
        return drive(acceptance, seed=seed)

    return _drive_legacy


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
CODE_ONLY = {
    # Work, and no document of any kind, so SURVEY inventories nothing and
    # `classify_decision` says `create` against a tree that is not empty. The
    # case where the two mechanisms disagreed until 2026-08-06.
    "legacy.py": "VALUE = 1\n",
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


def _flat(report: str) -> str:
    """`progress` output with its hard wrapping undone.

    `progress` wraps prose at `WRAP_COLS`, so a substring assertion that spans a
    line break passes or fails on where the wrap happened to land rather than on
    what the rendering said. That is not the property any of these tests is
    about, and it makes an accurate rewording of a sentence look like a
    regression. Whitespace-normalised here so the assertion is about the claim.
    """
    return " ".join(report.split())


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

    Fails on the pre-`vacuous` harness, which records ``criteria: 22,
    passed: 22`` and reaches ``goal_verified`` with six of the 22 true before
    the run started. Here the same ending is made of sixteen, and the six are
    named rather than dropped.

    The six survive INTERPRET's probe and are caught at the freeze baseline, for
    the reason the module docstring gives. That is not a weaker reconstruction
    than the original commands: it is the shape that is still reachable, and it
    is why both mechanisms are in the tree.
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

    `BROKEN` passes at freeze, because nothing has been built, and fails at the
    ending, because the run built it. That is not a criterion
    attesting to nothing: it is the run breaking something that was true of the
    tree it was given, which is a real finding about real work. A rule keyed on
    "passed at freeze" alone would discount it and turn this run
    ``goal_verified`` on the strength of having hidden its own failure.

    One of the two safety controls that stand whatever else is reconciled here,
    and it is checked on both roads: this one and its `legacy_drive` sibling
    below.
    """
    code, root = drive([BROKEN] + EARNED)

    acceptance = _ending(root)
    assert acceptance["criteria"] == 17, "nothing was discounted"
    assert "vacuous" not in acceptance
    assert [f["criterion"] for f in acceptance["failed"]] == [BROKEN["criterion"]]
    assert _end_reason(root) == "goal_unverified"
    assert code == 1


# --- the seam: which mechanism catches what ---------------------------------


def test_both_mechanisms_are_load_bearing_and_this_is_where_they_divide(drive):
    """The probe passed all six of these, and the freeze baseline caught them.

    The reconciliation, stated as one assertion pair. If the emission-time probe
    made the verdict-time discount redundant, `interpret.completed` would carry
    a ``vacuous`` list here and the ending would carry none. It is the other way
    round: the six are false against the directory the operator handed over, so
    the probe passes them, and true at the freeze baseline three harness-written
    files later, so the baseline is the only thing in the harness that can see
    them.

    That is also the affirmative case for `freeze_baseline` still executing on a
    run whose criteria were already probed. It is not the same tree.
    """
    _, root = drive(FREEZE_PASSING + EARNED)

    (completed,) = [
        e["data"] for e in read_events(events_path(root))
        if e["type"] == "interpret.completed"
    ]
    assert completed["probed"] is True, "a create run against an empty directory"
    assert "vacuous" not in completed, "the probe found nothing: they were false then"
    assert completed["acceptance_count"] == 22, "all 22 survived emission"

    baseline = {
        e["data"]["criterion_id"]: e["data"]["exit_code"]
        for e in read_events(events_path(root))
        if e["type"] == "acceptance.baseline"
    }
    discounted = {e["criterion_id"] for e in _ending(root)["vacuous"]}
    assert len(discounted) == 6
    assert all(baseline[cid] == 0 for cid in discounted), "the baseline is the catcher"


def test_acceptance_verdict_control_an_interpretation_predating_the_probe(
    legacy_drive,
):
    """`r_82a8ccd47e77`'s own six commands, on the run that never met a probe.

    A resumed run, or a database written before the emission-time probe existed,
    carries criteria nothing re-judged. The verdict layer's contract is with the
    criteria as recorded, not with the INTERPRET that recorded them, so the
    discount is what protects such a run and it must still fire.

    This is the module's docstring reconstruction in full: the six real commands
    of `r_82a8ccd47e77`, including the one ending ``; echo "exit=$?"`` that could
    not have failed at any moment of that run's life, all counted at the time and
    all discounted now.
    """
    code, root = legacy_drive(LEGACY_FREEZE_PASSING + EARNED)

    assert _disposition(root) == "create"
    acceptance = _ending(root)
    assert acceptance["criteria"] == 16
    assert acceptance["passed"] == 16
    assert [e["criterion"] for e in acceptance["vacuous"]] == list(CRITERION_TEXTS)
    assert acceptance["verified"] is True
    assert _end_reason(root) == "goal_verified"
    assert code == 0


def test_acceptance_verdict_control_a_legacy_criterion_broken_after_freeze_counts(
    legacy_drive,
):
    """The second safety control, on the other road.

    ``test ! -f out1.txt`` verbatim, on a run whose interpretation predates the
    probe: it passed at freeze and failed at the end, and it is the failure it
    is. The discount removes evidence for the goal and never evidence against
    it, on every road that reaches it.
    """
    code, root = legacy_drive([LEGACY_BROKEN] + EARNED)

    acceptance = _ending(root)
    assert acceptance["criteria"] == 17, "nothing was discounted"
    assert "vacuous" not in acceptance
    assert [f["criterion"] for f in acceptance["failed"]] == [
        LEGACY_BROKEN["criterion"]
    ]
    assert _end_reason(root) == "goal_unverified"
    assert code == 1


def test_acceptance_verdict_control_a_stream_with_no_probed_key_still_discounts(
    tmp_path,
):
    """A database written before the measurement existed keeps its old rule.

    ``probed`` is absent from every `interpret.completed` written before
    2026-08-06, and absent means "this interpretation predates the measurement",
    which is a third answer and not a false. Read as false it would silently
    stop discounting on exactly the runs the discount was written for --
    `r_82a8ccd47e77` among them -- so the fallback is the disposition-only rule
    those runs ended under.

    Built at the level the question lives at: this is a statement about rows,
    and a fixture that drove `cli.main` to produce them would be pretending a
    live INTERPRET wrote a key it no longer omits.
    """
    from plimsoll.events import append_event
    from plimsoll.lifecycle import discounts_vacuous

    conn = open_db(tmp_path)
    try:
        with conn:
            conn.execute(
                "INSERT INTO run (id, prompt, mode, goal, disposition, backend,"
                " model, started_at) VALUES (?, 'p', 'closed', 'g', 'create',"
                " 'faux', 'faux-1', 0)",
                (RUN_ID,),
            )
        assert discounts_vacuous(conn, RUN_ID) is True, "no event at all: old rule"
        append_event(
            conn,
            events_path(tmp_path),
            RUN_ID,
            "interpret.completed",
            data={"mode": "closed", "disposition": "create", "acceptance_count": 3},
        )
        assert discounts_vacuous(conn, RUN_ID) is True, "no `probed` key: old rule"
    finally:
        conn.close()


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
    # The six all pass at the freeze baseline, against the seeded tree plus the
    # documents INTERPRET and PLAN have written by then, and all still pass at
    # the end.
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


def test_acceptance_verdict_control_a_create_run_against_code_keeps_its_criteria(
    drive, capsys
):
    """The third disposition where a freeze pass is ordinary, and it says
    ``create``.

    ``classify_decision`` reads documentation. A directory holding a package and
    no README, ROADMAP or docs/ classifies ``create``, and the criteria written
    for it may perfectly well be true of the code already sitting there.
    INTERPRET measures this and declines to probe such a run
    (`interpret.probes_the_tree`), on the argument that dropping those criteria
    would be the ``adopt`` defect reached by another road.

    The ending used to discount them anyway, keyed on the disposition alone: the
    mechanism that had measured the tree was overruled by the one that had not,
    and in the direction that loses evidence. So this fails against the harness
    that shipped the two mechanisms separately, and it is the whole of what the
    reconciliation changes about a verdict.

    ``test -f legacy.py`` is true of the seeded tree, at freeze and at the end,
    and it is counted. The two things an operator reads are checked with it: the
    freeze-time line that used to promise a discount half an hour before the
    verdict that would not deliver one, and `progress`, which used to say the
    criterion had left the count.
    """
    from plimsoll.progress import render_progress

    seeded = {
        "criterion": "The code the run was pointed at is still there.",
        "command": "test -f legacy.py",
    }
    code, root = drive([seeded] + EARNED, seed=CODE_ONLY)
    printed = _flat(capsys.readouterr().out)

    assert _disposition(root) == "create", "no document, so not adopt and not extend"
    (completed,) = [
        e["data"] for e in read_events(events_path(root))
        if e["type"] == "interpret.completed"
    ]
    assert completed["probed"] is False, "the tree held work: measured, not inferred"

    acceptance = _ending(root)
    assert acceptance["criteria"] == 17, "the whole verdict, not sixteen"
    assert acceptance["passed"] == 17
    assert "vacuous" not in acceptance
    # Still recorded, because which part of a verdict was already true is worth
    # knowing wherever it is not discounted.
    assert acceptance["passed_at_freeze"] == [
        e["data"]["criterion_id"]
        for e in read_events(events_path(root))
        if e["type"] == "acceptance.baseline" and e["data"]["exit_code"] == 0
    ]
    assert acceptance["verified"] is True
    assert _end_reason(root) == "goal_verified"
    assert code == 0

    # The freeze-time line still reports the count, and no longer predicts a
    # discount this run will not make half an hour later.
    assert "1 of 17 criteria already pass" in printed
    assert "will not count toward the verdict" not in printed

    conn = open_db(root)
    try:
        report = _flat(render_progress(conn, full=True))
    finally:
        conn.close()
    assert "1 of 17 acceptance criteria also passed at freeze" in report
    assert "are counted" in report
    assert "not counted" not in report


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
    flat = _flat(report)
    assert "6 of 22 acceptance criteria passed at freeze" in flat
    assert "are not counted: the verdict is the other 16" in flat
    assert "A human can actually see a window" in flat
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
    flat = _flat(report)
    assert "6 of 22 acceptance criteria also passed at freeze" in flat
    assert "are counted" in flat
    assert "not counted" not in flat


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
