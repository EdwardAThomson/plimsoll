"""End-to-end closed run on the delegate (core-plan-1b item 1b-16).

1a item 19's scenario with the tool loop delegated: SURVEY → INTERPRET →
PLAN stay harness-owned on a scripted faux backend (they sit in front of the
executor seam, SPEC.md §16), then the run loop executes both items through
``DelegateExecutor`` against a real ``claude -p``. The harness still runs
every ``verify`` itself, still commits per item, and still refuses to tick on
the delegate's say-so — the assertions below are the §16 walls, checked from
outside the delegate.

Where 1a's e2e pinned bytes, this one cannot: the delegate owns the interior
of each step, so artifact *content* is asserted only as non-empty — the
``verify`` commands are the arbiter of existence, and the delegate-specific
claim this module exists for is the one 1a's CLI backends could not carry:
every item's attempt row records nonzero token usage, and the run's stream
says ``executor: 'delegate'``.

Exit codes: 0 pass, 1 fail, 2 preconditions unmet (no ``git``, no ``claude``
binary, or ``claude`` present but not authenticated — nothing asserted). Run
via ``scripts/e2e_closed_delegate.sh``; override the binary with
``E2E_CLAUDE_BIN`` (the hermetic tests inject a fake).
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from plimsoll import safety
from plimsoll.db import open_db
from plimsoll.events import events_path
from plimsoll.executor import DelegateExecutor
from plimsoll.faux_backend import FauxBackend, tool_call_response
from plimsoll.interpret import interpret
from plimsoll.lifecycle import run_loop
from plimsoll.plan import plan
from plimsoll.progress import render_progress
from plimsoll.smoke_delegate import _AUTH_MARKERS
from plimsoll.survey import parse_stamp, survey

RUN_ID = "r_e2ed10556d16"
NOW = 1_753_747_200
GENERATED_AT = "2026-07-29T00:00:00Z"
PROMPT = "Build two text artifacts, out1.txt and out2.txt, each stating it was built."

# The probe is one trivial completion; a delegate step is a whole session.
PROBE_TIMEOUT_S = 240.0
STEP_TIMEOUT_S = 600.0

_DISCHARGE = (
    "Discharge with: run `claude` interactively once to log in, "
    "then re-run scripts/e2e_closed_delegate.sh"
)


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
            {"criterion": "first artifact exists", "command": "test -s out1.txt"},
            {"criterion": "second artifact exists", "command": "test -s out2.txt"},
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


def _statement(n: int) -> str:
    # A real model acts on this text (the faux script never did): name the
    # exact file, demand minimal content, and fence everything else off. The
    # harness owns commits, so the delegate must not touch git.
    return (
        f"Create a file named out{n}.txt in the repository root containing the"
        f" single line: built {n}\n"
        "Do not create, modify, or delete any other file, and do not run git"
        " commands — the harness commits for you."
    )


def _checklist_call() -> dict:
    return {
        "items": [
            {
                "statement": _statement(1),
                "kind": "build",
                "owner": "agent",
                "bears_on": "half the goal",
                "deps": [],
                # The control asserts the negation through the same machinery
                # (SPEC.md §3). Required on build items since the D13 amendment
                # of 2026-08-01 and enforced at freeze.
                "verify": [
                    {
                        "command": "test -s out1.txt",
                        "negative_control": "test ! -s out1.txt",
                    }
                ],
            },
            {
                "statement": _statement(2),
                "kind": "build",
                "owner": "agent",
                "bears_on": "the other half",
                "deps": [0],
                "verify": [
                    {
                        "command": "test -s out2.txt",
                        "negative_control": "test ! -s out2.txt",
                    }
                ],
            },
        ]
    }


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


def _run(project: Path, claude_bin: str) -> None:
    """Drive the scenario; raises ``E2EFailure`` naming the failed clause."""
    _git(project, "init", "-q")
    # No initial commit: commit_item creates the root commit, so the run's
    # two item commits are the only commits in the repository.

    # INTERPRET and PLAN are in front of the seam (§16) and stay scripted:
    # spec, then checklist — nothing else, because the loop never consults
    # this backend (run_audit degrades to the mechanical DEVLOG check).
    backend = FauxBackend(
        script=[
            tool_call_response([("emit_spec", _spec_call())]),
            tool_call_response([("emit_checklist", _checklist_call())]),
        ]
    )
    conn = open_db(project)
    try:
        with conn:
            conn.execute(
                "INSERT INTO run (id, prompt, mode, goal, disposition, backend,"
                " model, preset, started_at, executor) VALUES (?, ?, 'closed',"
                " ?, 'create', 'claude-cli', 'claude-delegate', 'full', ?,"
                " 'delegate')",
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
            conn, events_path(project), RUN_ID, None, project, now=NOW,
            executor=DelegateExecutor(claude_bin=claude_bin, timeout=STEP_TIMEOUT_S),
        )
        _check(status == "goal_verified", f"run loop ended {status!r}, not goal_verified")

        states = [
            state
            for (state,) in conn.execute(
                "SELECT state FROM item WHERE run_id = ? ORDER BY ordinal", (RUN_ID,)
            )
        ]
        _check(states == ["done", "done"], f"item states {states}, not both done")
        for n in (1, 2):
            artifact = project / f"out{n}.txt"
            _check(artifact.exists(), f"out{n}.txt was not built")
            # The delegate owns the interior: assert substance, not bytes.
            _check(artifact.stat().st_size > 0, f"out{n}.txt is empty")

        # The point of the phase: usage the CLI backends could not carry.
        # Every item must have at least one attempt whose tokens were parsed
        # from the delegate's JSON report — nonzero both ways.
        for item_id, _, _ in items:
            (with_usage,) = conn.execute(
                "SELECT COUNT(*) FROM attempt WHERE item_id = ?"
                " AND input_tokens > 0 AND output_tokens > 0",
                (item_id,),
            ).fetchone()
            _check(
                with_usage >= 1,
                f"item {item_id} has no attempt with nonzero parsed usage",
            )

        (started_data,) = conn.execute(
            "SELECT data FROM event WHERE run_id = ? AND type = 'run.started'",
            (RUN_ID,),
        ).fetchone()
        _check(
            json.loads(started_data).get("executor") == "delegate",
            "run.started event does not state executor 'delegate'",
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


def _auth_probe(claude_bin: str) -> int | None:
    """One trivial ``claude -p`` under the delegate walls, in an empty dir.

    ``None`` means authenticated — proceed. ``2`` means present but not
    logged in (the exit-2 contract clause). Anything else broken is ``1``:
    a claude that cannot answer at all is a failure, not an unmet
    precondition.
    """
    with tempfile.TemporaryDirectory(prefix="bh-e2e-probe-") as tmp:
        try:
            proc = subprocess.run(
                [claude_bin, "-p", "--output-format", "json"],
                cwd=tmp,
                input="Reply with the single word: ok",
                env=safety.delegate_env(),
                capture_output=True,
                text=True,
                timeout=PROBE_TIMEOUT_S,
            )
        except subprocess.TimeoutExpired:
            print(
                "e2e_closed_delegate: FAIL — auth probe timed out after"
                f" {PROBE_TIMEOUT_S:g}s",
                file=sys.stderr,
            )
            return 1
        except OSError as exc:
            print(
                f"e2e_closed_delegate: FAIL — could not start {claude_bin!r}: {exc}",
                file=sys.stderr,
            )
            return 1
    if proc.returncode == 0:
        return None
    detail = (proc.stderr or proc.stdout).strip()
    if any(marker in detail.lower() for marker in _AUTH_MARKERS):
        print(
            "e2e_closed_delegate: claude present but not authenticated —"
            f" nothing asserted.\n{_DISCHARGE}\nevidence: {detail[:500]}"
        )
        return 2
    print(
        f"e2e_closed_delegate: FAIL — auth probe exited {proc.returncode}:"
        f" {detail[:500]}",
        file=sys.stderr,
    )
    return 1


def main() -> int:
    if shutil.which("git") is None:
        print("e2e_closed_delegate: no git on PATH — nothing asserted.", file=sys.stderr)
        return 2
    claude_bin = os.environ.get("E2E_CLAUDE_BIN", "claude")
    if shutil.which(claude_bin) is None:
        print(
            f"e2e_closed_delegate: no {claude_bin!r} binary on PATH — nothing"
            " asserted.\nDischarge with: install the Claude CLI, then re-run"
            " scripts/e2e_closed_delegate.sh"
        )
        return 2
    probe = _auth_probe(claude_bin)
    if probe is not None:
        return probe
    try:
        with tempfile.TemporaryDirectory(prefix="bh-e2e-delegate-") as tmp:
            project = Path(tmp) / "project"
            project.mkdir()
            _run(project, claude_bin)
    except E2EFailure as exc:
        print(f"e2e_closed_delegate: FAIL — {exc}", file=sys.stderr)
        return 1
    print(
        "e2e_closed_delegate: PASS — spec, assumptions, frozen checklist, two"
        " items built by the delegate, two unsigned commits, nonzero usage per"
        " item, progress 2/2."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
