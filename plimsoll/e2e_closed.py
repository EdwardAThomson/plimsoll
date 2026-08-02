"""End-to-end closed run (core-plan #19).

One prompt, faux backend, empty directory — asserts the full pipeline
composes: SURVEY → INTERPRET (SPEC.md + ASSUMPTIONS.md) → PLAN (frozen
checklist.yaml + rows) → run loop (two items built, one commit each) →
``progress`` reporting 2/2. No new machinery: this module only assembles
parts that are individually unit-covered, and every assertion below maps to
a clause of the core-plan item text.

Determinism per SPEC.md §10: fixed run id, fixed clock, one ordered faux
script. A step taking an unexpected turn raises ``FauxScriptExhausted``
loudly rather than improvising.

Exit codes: 0 pass, 1 fail, 2 preconditions unmet (no ``git`` on PATH —
nothing asserted).
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

from plimsoll.db import open_db
from plimsoll.events import events_path
from plimsoll.faux_backend import FauxBackend, text_response, tool_call_response
from plimsoll.interpret import interpret
from plimsoll.lifecycle import run_loop
from plimsoll.plan import plan
from plimsoll.progress import render_progress
from plimsoll.survey import parse_stamp, survey

RUN_ID = "r_e2ec105ed001"
NOW = 1_753_747_200
GENERATED_AT = "2026-07-29T00:00:00Z"
PROMPT = "Build two text artifacts, out1.txt and out2.txt, each stating it was built."

_REPO_ROOT = Path(__file__).resolve().parent.parent


class E2EFailure(Exception):
    """One failed clause of the item text; the message names the clause."""


def _check(condition: bool, clause: str) -> None:
    if not condition:
        raise E2EFailure(clause)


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
        "assumptions": [
            {
                "ambiguity": "artifact contents unspecified",
                "choice": "a one-line 'built N' statement",
                "rejected": "empty files",
                "reversal_cost": "cheap",
            }
        ],
    }


def _checklist_call() -> dict:
    return {
        "items": [
            {
                "statement": "write out1.txt",
                "kind": "build",
                "owner": "agent",
                "bears_on": "half the goal",
                "deps": [],
                # The control asserts the negation through the same machinery,
                # which is the cheap construction SPEC.md §3 asks for. Required
                # on build items since the D13 amendment of 2026-08-01, and
                # enforced at freeze, so a driver without one no longer plans.
                "verify": [
                    {
                        "command": "test -f out1.txt",
                        "negative_control": "test ! -f out1.txt",
                    }
                ],
            },
            {
                "statement": "write out2.txt",
                "kind": "build",
                "owner": "agent",
                "bears_on": "the other half",
                "deps": [0],
                "verify": [
                    {
                        "command": "test -f out2.txt",
                        "negative_control": "test ! -f out2.txt",
                    }
                ],
            },
        ]
    }


def _item_script(n: int) -> list:
    """PREPARE (note), EXECUTE (write + note), COMMIT (summary): 4 responses."""
    return [
        text_response(f"plan: write out{n}.txt"),
        tool_call_response(
            [("write_file", {"path": f"out{n}.txt", "content": f"built {n}\n"})]
        ),
        text_response(f"wrote out{n}.txt"),
        text_response(f"summary: out{n}.txt added"),
    ]


def _script() -> list:
    return [
        tool_call_response([("emit_spec", _spec_call())]),
        tool_call_response([("emit_checklist", _checklist_call())]),
        *_item_script(1),
        *_item_script(2),
        # Run-end DOC AUDIT (1b-13): one cheap call over the two commits;
        # the record kept up, so it reports "ran, found nothing".
        tool_call_response([("emit_audit", {"findings": []})]),
    ]


def _git(root: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(root), *args], capture_output=True, text=True, check=True
    ).stdout


def _assert_stamped(project: Path, name: str) -> None:
    path = project / name
    _check(path.exists(), f"{name} was not written")
    stamp = parse_stamp(path.read_text(encoding="utf-8"))
    _check(stamp is not None, f"{name} carries no provenance stamp")
    _check(stamp["run_id"] == RUN_ID, f"{name} stamp cites the wrong run")


def _run(project: Path, make_executor: Callable[[FauxBackend], Any] | None = None) -> None:
    """Drive the scenario; ``make_executor`` lets a caller route the loop
    through an explicit ``Executor`` (SPEC.md §16) — ``None`` is the default
    path, and ``test_executor_protocol.py`` asserts the two are identical."""
    _git(project, "init", "-q")
    # No initial commit: commit_item creates the root commit, so the run's
    # two item commits are the only commits in the repository.

    backend = FauxBackend(script=_script())
    executor = None if make_executor is None else make_executor(backend)
    conn = open_db(project)
    try:
        with conn:
            conn.execute(
                "INSERT INTO run (id, prompt, mode, goal, disposition, backend,"
                " model, preset, started_at) VALUES (?, ?, 'closed', ?, 'create',"
                " 'faux', 'faux-1', 'full', ?)",
                (RUN_ID, PROMPT, "two text artifacts exist", NOW),
            )

        inventory = survey(project)
        _check(inventory == [], "directory was not empty at survey time")

        interp = interpret(
            PROMPT, inventory, backend, conn,
            run_id=RUN_ID, root=project, generated_at=GENERATED_AT, recorded_at=NOW,
        )
        _check(interp.decision == "create", "empty directory must decide 'create'")
        _check(interp.mode == "closed", "spec must classify the run closed")
        _assert_stamped(project, "SPEC.md")
        _assert_stamped(project, "ASSUMPTIONS.md")

        plan(
            PROMPT, interp, backend, conn,
            run_id=RUN_ID, root=project, generated_at=GENERATED_AT, created_at=NOW,
        )
        _assert_stamped(project, "checklist.yaml")
        items = conn.execute(
            "SELECT id, state, frozen FROM item WHERE run_id = ? ORDER BY ordinal",
            (RUN_ID,),
        ).fetchall()
        _check(len(items) == 2, f"expected two checklist rows, got {len(items)}")
        _check(all(frozen == 1 for _, _, frozen in items), "checklist rows are not frozen")

        status = run_loop(
            conn, events_path(project), RUN_ID, backend, project, now=NOW,
            executor=executor,
        )
        _check(status == "goal_verified", f"run loop ended {status!r}, not goal_verified")

        states = [
            state
            for (state,) in conn.execute(
                "SELECT state FROM item WHERE run_id = ? ORDER BY ordinal", (RUN_ID,)
            )
        ]
        _check(states == ["done", "done"], f"item states {states}, not both done")
        # The log the loop wrote for itself is a harness document like any
        # other (D7): stamped, and stamped by this run.
        _assert_stamped(project, "DEVLOG.md")
        for n in (1, 2):
            artifact = project / f"out{n}.txt"
            _check(artifact.exists(), f"out{n}.txt was not built")
            _check(
                artifact.read_text(encoding="utf-8") == f"built {n}\n",
                f"out{n}.txt content differs from the scripted write",
            )

        ended_at, end_reason = conn.execute(
            "SELECT ended_at, end_reason FROM run WHERE id = ?", (RUN_ID,)
        ).fetchone()
        _check(
            (ended_at, end_reason) == (NOW, "goal_verified"),
            f"run row ended ({ended_at}, {end_reason}), not (NOW, goal_verified)",
        )

        count = int(_git(project, "rev-list", "--count", "HEAD").strip())
        _check(count == 2, f"expected exactly two commits, found {count}")
        subjects = _git(project, "log", "--reverse", "--format=%s").splitlines()
        for subject, (item_id, _, _) in zip(subjects, items, strict=True):
            _check(
                subject.startswith(f"{item_id}: "),
                f"commit subject {subject!r} does not cite item {item_id}",
            )
        signatures = _git(project, "log", "--format=%G?").split()
        _check(
            signatures == ["N", "N"],
            f"commits must be unsigned, got signature states {signatures}",
        )

        report = render_progress(conn, git_root=str(project))
        _check(
            "done/total: 2/2" in report,
            f"in-process progress lacks 'done/total: 2/2':\n{report}",
        )
    finally:
        conn.close()

    # The item text names the ``progress`` command — assert the real CLI too.
    cli = subprocess.run(
        [sys.executable, "-m", "plimsoll.progress", str(project)],
        capture_output=True, text=True, cwd=_REPO_ROOT,
    )
    _check(cli.returncode == 0, f"progress CLI exited {cli.returncode}: {cli.stderr}")
    _check(
        "done/total: 2/2" in cli.stdout,
        f"progress CLI output lacks 'done/total: 2/2':\n{cli.stdout}",
    )


def main() -> int:
    if shutil.which("git") is None:
        print("e2e_closed: no git on PATH — nothing asserted.", file=sys.stderr)
        return 2
    try:
        with tempfile.TemporaryDirectory(prefix="bh-e2e-") as tmp:
            project = Path(tmp) / "project"
            project.mkdir()
            _run(project)
    except E2EFailure as exc:
        print(f"e2e_closed: FAIL — {exc}", file=sys.stderr)
        return 1
    print(
        "e2e_closed: PASS — spec, assumptions, frozen checklist, two items"
        " built, two unsigned commits, progress 2/2."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
