"""Three more instruments that misled, all found watching run ``r_96187080b710``.

ROADMAP.md item 4's family, third batch. That run built ``evlog``, seven items,
36 minutes, and ended `goal_verified`. Every defect below is a reader being
told something the run did not do.

- **The conflict path extractor mis-parsed git's binary refusal.** A binary
  patch fails in two lines, and the first has no colon after ``error: ``. The
  old pattern used ``[^:]+`` for the path, ``[^:]`` matches a newline, so the
  capture ran off the end of its own line into the next one and stopped at
  that line's colon. What went into ``landing.files``, into the attempt error
  and into `progress.conflicting_paths` was an English sentence with a newline
  in the middle of it, and the *second* line, which named the file plainly,
  was swallowed into the first match and never seen. The one usable answer was
  destroyed by the failure to parse the unusable one.
- **The discard count counted events, not files.** ``i_6a848435049a`` reported
  "discarded 4 file(s)" and then named one file four times. ``before_verify``
  is captured once and `_verify_artifacts` runs after every verify command, so
  a ``.pyc`` each command recreates is absent-then-present on every call; the
  dedup held within a call and not across calls, and the comment at the site
  asserted the opposite as an invariant.
- **`passed_at_freeze` was written and rendered nowhere a detached run's
  operator looks.** Of 13 criteria, 12 failed at freeze and one passed: it
  globbed for non-stdlib imports in a tree that was empty and printed OK, so
  it asserted nothing about the work. `run.ended` recorded it and `cli`
  printed it in the *foreground*. The run was detached, which is the normal
  way to run, so a `goal_verified` with a vacuous criterion inside it was all
  an operator could see.

``-k "instrument and control"`` selects the controls, and they carry the
weight: a parser that answers nothing is honest and useless, a dedup that
collapses two real files is worse than the double count it replaced, and a
freeze line on every healthy run is wallpaper within a day.
"""

from __future__ import annotations

import subprocess
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from plimsoll import interpret, lifecycle, loop, repo
from plimsoll.db import open_db
from plimsoll.events import append_event, events_path
from plimsoll.loop import StepResult
from plimsoll.progress import render_progress

RUN_ID = "r_1234567890ab"
ITEM = "i_aaaaaaaaaaaa"
NOW = 1_753_747_200

# The file run ``r_96187080b710`` refused to land, and the bytes it refused
# over: committed bytecode, recompiled under the item while it worked.
LIVE_PYC = "tests/__pycache__/test_append_roundtrip.cpython-312-pytest-9.1.1.pyc"

# What git actually said, copied out of that run's `item.state_changed` event
# (``landing.detail``) rather than paraphrased. Both lines are about one file
# and only the second says so in a shape anything would recognise.
LIVE_BINARY_REFUSAL = (
    "error: the patch applies to"
    f" '{LIVE_PYC}'"
    " (ce12f5aa141114fd060a7b7dd8b69fee3f93b2c2), which does not match the"
    " current contents.\n"
    f"error: {LIVE_PYC}: patch does not apply"
)


def _git(root, *args) -> str:
    return subprocess.run(
        ["git", "-C", str(root), *args], capture_output=True, text=True, check=True
    ).stdout


@pytest.fixture
def repo_root(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-q")
    _git(root, "config", "user.name", "instrument-test")
    _git(root, "config", "user.email", "instrument-test@example.invalid")
    _git(root, "config", "commit.gpgsign", "false")
    (root / "README.md").write_text("hello repo\n", encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "initial")
    return root


# --- 1. the conflict path extractor -----------------------------------------


def _binary_conflict(root: Path, rel: str) -> repo.TransferConflict:
    """A real refused apply of a real binary patch, through `repo.transfer`.

    The landing shape exactly: two tree objects from `repo.content_tree` (the
    same function `loop.land_work` measures a landing with) and a working tree
    that has moved to a third state under them, which is what a sibling
    landing first or a verify recompiling does.
    """
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(bytes(range(256)) * 4)
    seed = repo.content_tree(root)
    target.write_bytes(bytes(range(255, -1, -1)) * 4)
    worked = repo.content_tree(root)
    # The run root moves under the item's work: a third set of bytes, so the
    # preimage the patch names is in neither tree on disk.
    target.write_bytes(bytes(range(128)) * 8)
    with pytest.raises(repo.TransferConflict) as caught:
        repo.transfer(root, root, seed, worked)
    return caught.value


def test_instrument_a_refused_binary_patch_names_the_file_and_not_a_sentence(
    repo_root,
):
    """The live defect, reconstructed against a real repository.

    Fails before the fix with the whole first line of git's complaint, its
    newline and the next line's ``error`` reported as one filename.
    """
    conflict = _binary_conflict(repo_root, LIVE_PYC)

    assert "the patch applies to" in str(conflict), (
        "the reconstruction must produce git's *binary* refusal, or it proves"
        " nothing about the shape that was mis-parsed"
    )
    assert conflict.paths == (LIVE_PYC,)


def test_instrument_the_recorded_refusal_from_r96187080b710_parses(repo_root):
    """The same assertion against git's bytes as that run recorded them.

    The reconstruction above proves the parser meets what this machine's git
    emits; this proves it meets what the run that found the defect emitted,
    which is the text that reached the operator.
    """
    assert repo._conflicting_paths(LIVE_BINARY_REFUSAL) == (LIVE_PYC,)
    assert all("\n" not in name for name in repo._conflicting_paths(
        LIVE_BINARY_REFUSAL
    ))


def test_instrument_a_refused_text_patch_still_names_its_file_control(repo_root):
    """The control the fix could most easily break: going quiet.

    A parser that answered ``()`` to everything would pass the honesty test
    below and destroy the instrument. The ordinary text conflict, which is the
    common case and the one that worked before, must still name its file.
    """
    target = repo_root / "src" / "widget.py"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("one\ntwo\nthree\n", encoding="utf-8")
    seed = repo.content_tree(repo_root)
    target.write_text("one\nTWO\nthree\n", encoding="utf-8")
    worked = repo.content_tree(repo_root)
    target.write_text("one\nsomething else entirely\nthree\n", encoding="utf-8")

    with pytest.raises(repo.TransferConflict) as caught:
        repo.transfer(repo_root, repo_root, seed, worked)

    assert "patch does not apply" in str(caught.value)
    assert caught.value.paths == ("src/widget.py",)


@pytest.mark.parametrize(
    "stderr",
    [
        # Not a shape any git writes: the point is what happens when git
        # writes something this parser has never seen, which it will, because
        # these strings are translated, they change between versions, and the
        # errno half of one of them comes from the C library.
        "error: the working tree was reorganised while the patch was in flight",
        "error: sha1 information is lacking or useless (widget.py).",
        'error: No valid patches in input (allow with "--allow-empty")',
        "error: corrupt patch at line 3",
    ],
)
def test_instrument_an_unknown_error_shape_is_never_called_a_path_control(stderr):
    """The honest degradation, stated: nothing, rather than a confident guess.

    ``()`` is what the caller already handles ("no file named by git"), and
    git's own words survive in ``landing.detail`` for the reader who needs
    them. What must never happen again is a sentence stored where a filename
    belongs.
    """
    assert repo._conflicting_paths(stderr) == ()


# --- 2. the discard count ----------------------------------------------------


@dataclass
class ScriptedExecutor:
    """Executor-protocol stand-in: applies ``writes`` during EXECUTE."""

    writes: dict[str, str] = field(default_factory=dict)

    def run_step(self, item_id: str, worktree: Path, payload) -> StepResult:
        if payload.step == "EXECUTE":
            for rel, content in self.writes.items():
                target = Path(worktree) / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(content, encoding="utf-8")
        return StepResult(
            text="ok", tool_calls=0, requeries=0, transport_retries=0, usages=()
        )


@pytest.fixture
def item_db(tmp_path):
    conn = open_db(tmp_path / "state")
    with conn:
        conn.execute(
            "INSERT INTO run (id, prompt, mode, goal, disposition, backend, model,"
            " started_at) VALUES (?, 'p', 'closed', 'build the thing', 'create',"
            " 'faux', 'faux-1', ?)",
            (RUN_ID, NOW),
        )
    yield conn
    conn.close()


def _drop(rel: str) -> str:
    """A verify command that recreates ``rel``, the way running a suite does."""
    return (
        "test -f todo/storage.py"
        f" && mkdir -p {Path(rel).parent}"
        f" && printf 'bytecode' > {rel}"
    )


def _run_item_with(conn, tmp_path, root, commands: tuple[str, ...]) -> str:
    with conn:
        conn.execute(
            "INSERT INTO item (id, run_id, ordinal, statement, kind, owner, state,"
            " consecutive_failures, frozen, parallel, created_at)"
            " VALUES (?, ?, 0, 'write the storage module', 'build', 'agent',"
            " 'ready', 0, 0, 0, ?)",
            (ITEM, RUN_ID, NOW),
        )
        for seq, command in enumerate(commands):
            conn.execute(
                "INSERT INTO verify_cmd (id, item_id, command, timeout_s)"
                f" VALUES ('v_{seq}', ?, ?, 60)",
                (ITEM, command),
            )
        conn.execute(
            "INSERT INTO item_scope (item_id, pattern) VALUES (?, 'todo/storage.py')",
            (ITEM,),
        )
        # Frozen after the checklist is written, as `plan` freezes it: the
        # trigger refuses a verify added to an already-frozen item.
        conn.execute("UPDATE item SET frozen = 1 WHERE id = ?", (ITEM,))
    return loop.run_item(
        conn,
        events_path(tmp_path / "state"),
        ITEM,
        backend=None,
        root=root,
        now=NOW,
        executor=ScriptedExecutor(writes={"todo/storage.py": "tasks = []\n"}),
    )


# Not bytecode, though `i_6a848435049a`'s droppings were. `repo.DERIVED_ARTEFACT
# _PATTERNS` now keeps `__pycache__/` out of every tree the harness hashes
# (`ensure_artifact_excludes`, 2026-08-05), so a `.pyc` never reaches
# `_verify_artifacts` at all and there is nothing left for it to count. The
# defect these two pin is the counting across repeated `tidy()` calls, which is
# indifferent to what the dropping is; a coverage file and a log are what the
# sweep is still for now that the fixed list covers the bytecode.
DROPPING = "todo/coverage.xml"
OTHER_DROPPING = "todo/pytest-output.log"


def test_instrument_one_dropping_recreated_by_every_verify_is_counted_once(
    item_db, repo_root, tmp_path, capsys
):
    """Two commands, one file, one report.

    Before the fix this said "discarded 2 file(s)" and named the same path
    twice, which is what ``i_6a848435049a`` did four times over. The sweeping
    itself is unchanged and still happens before every receipt's tree SHA;
    what is fixed is the sentence that describes it.
    """
    state = _run_item_with(item_db, tmp_path, repo_root, (_drop(DROPPING), _drop(DROPPING)))
    reported = [
        line
        for line in capsys.readouterr().err.splitlines()
        if "discarded" in line
    ]

    assert state == "done"
    assert len(reported) == 1
    assert "discarded 1 file(s)" in reported[0]
    assert reported[0].count(DROPPING) == 1


def test_instrument_two_distinct_droppings_are_both_still_named_control(
    item_db, repo_root, tmp_path, capsys
):
    """The over-fix this must not become.

    A dedup that keyed on anything coarser than the path, or a count that
    simply stopped counting the later calls, would report one file here and
    delete two. Both are swept and both are named.
    """
    state = _run_item_with(
        item_db, tmp_path, repo_root, (_drop(DROPPING), _drop(OTHER_DROPPING))
    )
    reported = [
        line
        for line in capsys.readouterr().err.splitlines()
        if "discarded" in line
    ]

    assert state == "done"
    assert len(reported) == 1
    assert "discarded 2 file(s)" in reported[0]
    assert DROPPING in reported[0] and OTHER_DROPPING in reported[0]
    assert not (repo_root / DROPPING).exists()
    assert not (repo_root / OTHER_DROPPING).exists()


# --- 3. a criterion that proved nothing, inside a verified ending ------------

# True of an empty tree and of every tree after it, which is the live shape:
# ``r_96187080b710``'s vacuous criterion globbed two directories for non-stdlib
# imports, found no files at all, and printed OK.
VACUOUS = "test -d ."
VACUOUS_TEXT = "The tree the run builds into exists."
EARNED = "test -f built.txt"
EARNED_TEXT = "The artefact the run was asked for is on disk."


def _ended_run(tmp_path, criteria: list[tuple[str, str]]):
    """A real ending: freeze baseline, criteria executed, `end_run` writes it.

    Nothing here is a fixture of what the ending *would* have said. The
    criteria are shell commands run in the verify envelope, the verdict is the
    one `lifecycle.goal_verdict` derives, and the payload rendered is the
    payload the run recorded about itself.
    """
    root = tmp_path / "project"
    root.mkdir()
    conn = open_db(root)
    with conn:
        conn.execute(
            "INSERT INTO run (id, prompt, mode, goal, disposition, backend,"
            " model, started_at, verify_shell) VALUES (?, 'p', 'closed',"
            " 'build the artefact', 'create', 'faux', 'faux-1', ?, '/bin/sh')",
            (RUN_ID, NOW),
        )
    append_event(
        conn,
        events_path(root),
        RUN_ID,
        "interpret.completed",
        data={
            "mode": "closed",
            "disposition": "create",
            "acceptance_count": len(criteria),
            "acceptance": [
                {"criterion": text, "command": command} for text, command in criteria
            ],
            "gaps": 0,
            "shell": "/bin/sh",
        },
    )
    interpret.freeze_baseline(conn, events_path(root), RUN_ID, root, now=NOW)
    # The work the run does between freeze and ending, which is what makes
    # `EARNED` fail at freeze and pass at the end.
    (root / "built.txt").write_text("built\n", encoding="utf-8")
    # `discount_vacuous` because `run_loop` does it (2026-08-05): a criterion
    # that passed at freeze and passes again here leaves the arithmetic on a
    # `create` run. Without this call the fixture would build a verdict no
    # ending produces any more, which is the one thing its docstring above
    # promises it is not. What it renders is unchanged in kind: the same
    # criterion, under the same verdict, saying additionally that it was left
    # out of the count. See tests/test_acceptance_verdict.py for the rule.
    verdict = lifecycle.discount_vacuous(
        conn,
        RUN_ID,
        interpret.run_acceptance(conn, events_path(root), RUN_ID, root, now=NOW),
    )
    lifecycle.end_run(
        conn,
        events_path(root),
        RUN_ID,
        end_reason=lifecycle.goal_verdict("closed", verdict),
        now=NOW + 60,
        detail={"acceptance": verdict.summary()},
    )
    return conn, root, verdict


def test_instrument_a_criterion_that_passed_at_freeze_is_rendered_under_progress(
    tmp_path,
):
    """The detached operator learns what the foreground one was told.

    `progress` is the whole of what a detached run says to a reader, and a
    verdict standing partly on a criterion that was true before any item ran
    is a qualified verdict. It is rendered under the verdict because it means
    nothing apart from it.
    """
    conn, root, verdict = _ended_run(
        tmp_path, [(VACUOUS_TEXT, VACUOUS), (EARNED_TEXT, EARNED)]
    )
    try:
        report = render_progress(conn, now=NOW + 120)
    finally:
        conn.close()

    vacuous_id = verdict.passed_at_freeze[0]
    assert len(verdict.passed_at_freeze) == 1, "the fixture must earn its premise"
    assert "goal_verified" in report
    assert "passed at freeze" in report
    assert vacuous_id in report
    assert "The tree the run builds into exists." in report
    # Under the verdict, not filed at the bottom under something else.
    lines = report.splitlines()
    assert lines.index(next(ln for ln in lines if vacuous_id in ln)) - lines.index(
        next(ln for ln in lines if "goal_verified" in ln)
    ) <= 3


def test_instrument_a_run_with_nothing_true_at_freeze_says_nothing_control(
    tmp_path,
):
    """The line must not appear on the healthy run.

    A qualification printed under every verdict is read as decoration and then
    the one verdict it qualifies is read as decoration too. This run's single
    criterion failed at freeze, correctly, and passed at the end, so there is
    nothing to say and nothing is said.
    """
    conn, root, verdict = _ended_run(tmp_path, [(EARNED_TEXT, EARNED)])
    try:
        report = render_progress(conn, now=NOW + 120)
    finally:
        conn.close()

    assert verdict.passed_at_freeze == ()
    assert "goal_verified" in report
    assert "freeze" not in report
