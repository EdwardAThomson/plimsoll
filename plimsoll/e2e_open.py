"""End-to-end open run (core-plan #20).

One research prompt with a knowable answer — "which of the two named command
targets is runnable on this machine: ``git``, and ``bh-e2e-absent-cmd``
(deliberately nonexistent)?" — driven through the real pipeline on the faux
backend. Every assertion maps to a clause of the item text:

- **the frontier grows**: ``grow_frontier`` adds items mid-run, post-freeze,
  with ``bears_on`` required, and refuses a statement the dead-end ledger
  already ruled out;
- **FINDINGS.md separates established from ruled out**: the probe results
  land as findings and the rendering carries both sections in order;
- **stall detection fires when fed something unreachable**: the grown
  frontier's tail keeps probing the nonexistent command, three dry attempts
  trip ``stall.detected`` in ``events.jsonl``, and the watcher surfaces it
  as a STALL alert. The run does not end on its own — the driver then plays
  the operator: ``request_stop`` ends it ``operator_stopped``, and the open
  progress rendering reports without a fraction.

Determinism per SPEC.md §10: fixed run id, fixed clock, one ordered faux
script; a step taking an unexpected turn raises ``FauxScriptExhausted``
loudly rather than improvising. The two real probes (``command -v``) are the
knowable answer's ground truth, checked as preconditions first.

Exit codes: 0 pass, 1 fail, 2 preconditions unmet (no ``git`` on PATH — the
reachable research target is missing — or ``bh-e2e-absent-cmd`` unexpectedly
present; nothing asserted either way).
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from plimsoll import lifecycle
from plimsoll.db import open_db
from plimsoll.events import events_path, read_events
from plimsoll.faux_backend import FauxBackend, text_response, tool_call_response
from plimsoll.findings import record_finding
from plimsoll.interpret import interpret
from plimsoll.plan import RuledOutStatement, grow_frontier, item_id, plan
from plimsoll.progress import render_progress
from plimsoll.queue import abandon
from plimsoll.survey import parse_stamp, survey
from plimsoll.watcher import scan

RUN_ID = "r_e2e0105ed002"
NOW = 1_753_747_200
GENERATED_AT = "2026-07-29T00:00:00Z"
ABSENT = "bh-e2e-absent-cmd"
PROMPT = (
    "Determine which of these command targets is runnable on this machine:"
    f" git, and {ABSENT}."
)

ESTABLISHED_CLAIM = "git is runnable on this machine"
RULED_OUT_CLAIM = f"{ABSENT} is runnable on this machine"
DRY_STATEMENTS = (
    f"Probe {ABSENT} again via a shell lookup",
    f"Probe {ABSENT} again via an absolute-path guess",
)


class E2EFailure(Exception):
    """One failed clause of the item text; the message names the clause."""


def _check(condition: bool, clause: str) -> None:
    if not condition:
        raise E2EFailure(clause)


def _spec_call() -> dict:
    return {
        "goal": (
            "Establish, with evidence, which of the two named command targets"
            f" is runnable on this machine: git, and {ABSENT}."
        ),
        "mode": "open",
        "mode_reason": "what is knowable up front is the question, not the checklist",
        "acceptance": [
            {"criterion": "a findings ledger exists", "command": "test -f FINDINGS.md"}
        ],
        "scope": ["probing the two named command targets"],
        "out_of_scope": ["installing or repairing anything"],
        "environment": [{"fact": "posix shell available", "probe": "sh -c 'exit 0'"}],
        "assumptions": [
            {
                "ambiguity": "what 'runnable' means",
                "choice": "resolvable on PATH via command -v",
                "rejected": "actually executing each target",
                "reversal_cost": "cheap",
            }
        ],
    }


def _checklist_call() -> dict:
    return {
        "items": [
            {
                "statement": "Probe whether git is runnable",
                "kind": "inquiry",
                "owner": "agent",
                "bears_on": "answers the goal for the first target",
                "deps": [],
                "verify": [{"command": "command -v git"}],
            },
            {
                "statement": f"Probe whether {ABSENT} is runnable",
                "kind": "inquiry",
                "owner": "agent",
                "bears_on": "answers the goal for the second target",
                "deps": [],
                "verify": [{"command": f"command -v {ABSENT}"}],
            },
        ]
    }


def _passing_item(name: str) -> list:
    """PREPARE, EXECUTE, COMMIT — the verify passes, so all three steps run."""
    return [
        text_response(f"plan: {name}"),
        text_response(f"probed: {name}"),
        text_response(f"summary: {name}"),
    ]


def _failing_attempt(name: str) -> list:
    """PREPARE, EXECUTE — the verify fails, so COMMIT never runs."""
    return [
        text_response(f"plan: {name}"),
        text_response(f"probed: {name}"),
    ]


def _phase1_script() -> list:
    return [
        tool_call_response([("emit_spec", _spec_call())]),
        tool_call_response([("emit_checklist", _checklist_call())]),
        *_passing_item("git probe"),
        *_failing_attempt("absent probe, attempt 1"),
        *_failing_attempt("absent probe, attempt 2"),
    ]


def _phase2_script() -> list:
    return [
        *_passing_item("git version"),
        *_failing_attempt("dry probe 1, attempt 1"),
        *_failing_attempt("dry probe 1, attempt 2"),
        *_failing_attempt("dry probe 2, attempt 1"),
        *_failing_attempt("dry probe 2, attempt 2"),
    ]


def _git(root: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(root), *args], capture_output=True, text=True, check=True
    ).stdout


def _assert_stamped(project: Path, name: str) -> str:
    path = project / name
    _check(path.exists(), f"{name} was not written")
    text = path.read_text(encoding="utf-8")
    stamp = parse_stamp(text)
    _check(stamp is not None, f"{name} carries no provenance stamp")
    _check(stamp["run_id"] == RUN_ID, f"{name} stamp cites the wrong run")
    return text


def _item_states(conn) -> list[tuple[str, str, str | None]]:
    return conn.execute(
        "SELECT id, state, block_kind FROM item WHERE run_id = ? ORDER BY ordinal",
        (RUN_ID,),
    ).fetchall()


def _run(project: Path) -> None:
    _git(project, "init", "-q")

    conn = open_db(project)
    path = events_path(project)
    try:
        with conn:
            conn.execute(
                "INSERT INTO run (id, prompt, mode, goal, disposition, backend,"
                " model, preset, started_at) VALUES (?, ?, 'open', ?, 'create',"
                " 'faux', 'faux-1', 'full', ?)",
                (RUN_ID, PROMPT, "which named command targets are runnable", NOW),
            )

        inventory = survey(project)
        _check(inventory == [], "directory was not empty at survey time")

        backend = FauxBackend(script=_phase1_script())
        interp = interpret(
            PROMPT, inventory, backend, conn,
            run_id=RUN_ID, root=project, generated_at=GENERATED_AT, recorded_at=NOW,
        )
        _check(interp.mode == "open", "spec must classify the run open")
        _assert_stamped(project, "SPEC.md")
        _assert_stamped(project, "ASSUMPTIONS.md")

        plan(
            PROMPT, interp, backend, conn,
            run_id=RUN_ID, root=project, generated_at=GENERATED_AT, created_at=NOW,
        )
        _assert_stamped(project, "checklist.yaml")
        git_item = item_id(RUN_ID, 0)
        absent_item = item_id(RUN_ID, 1)

        # Phase 1: the reachable probe establishes, the unreachable one fails
        # to its retry limit and parks.
        status = lifecycle.run_loop(
            conn, path, RUN_ID, backend, project, now=NOW
        )
        _check(status == "blocked", f"phase-1 loop ended {status!r}, not blocked")
        states = {iid: (state, kind) for iid, state, kind in _item_states(conn)}
        _check(states[git_item] == ("done", None), "git probe item did not finish done")
        _check(
            states[absent_item] == ("blocked", "dependency"),
            f"absent probe item is {states[absent_item]}, not blocked(dependency)",
        )

        # The ruled-out route: abandon the parked approach, record both
        # findings; FINDINGS.md regenerates on each insert.
        abandon(conn, path, absent_item, reason="target does not exist; ruled out")
        git_path = shutil.which("git")
        record_finding(
            conn, path, RUN_ID,
            status="established",
            claim=ESTABLISHED_CLAIM,
            evidence=f"command -v git exited 0 ({git_path})",
            obtained_by=f"item {git_item} verify: command -v git",
            item_id=git_item,
            root=project, generated_at=GENERATED_AT, recorded_at=NOW,
        )
        record_finding(
            conn, path, RUN_ID,
            status="ruled_out",
            claim=RULED_OUT_CLAIM,
            evidence=f"command -v {ABSENT} exited non-zero on both attempts",
            obtained_by=f"item {absent_item} verify: command -v {ABSENT}",
            obstruction=f"no executable named {ABSENT} exists on PATH",
            item_id=absent_item,
            root=project, generated_at=GENERATED_AT, recorded_at=NOW,
        )

        findings_md = _assert_stamped(project, "FINDINGS.md")
        est, ruled = findings_md.find("## Established"), findings_md.find("## Ruled out")
        _check(est != -1 and ruled != -1, "FINDINGS.md lacks its two sections")
        _check(est < ruled, "established must precede ruled out in FINDINGS.md")
        _check(ESTABLISHED_CLAIM in findings_md, "established claim missing")
        _check("- evidence: command -v git exited 0" in findings_md, "evidence missing")
        _check(f"- obtained_by: item {git_item}" in findings_md, "obtained_by missing")
        _check(RULED_OUT_CLAIM in findings_md, "ruled-out claim missing")
        _check(
            f"- obstruction: no executable named {ABSENT}" in findings_md,
            "obstruction missing from the ruled-out block",
        )

        # The frontier grows — and refuses to re-enter a ruled-out dead end.
        try:
            grow_frontier(
                conn, path, RUN_ID,
                [
                    {
                        "statement": RULED_OUT_CLAIM,
                        "kind": "inquiry",
                        "owner": "agent",
                        "bears_on": "re-litigates a settled question",
                        "verify": [{"command": "true"}],
                    }
                ],
                root=project, generated_at=GENERATED_AT, created_at=NOW,
            )
            raise E2EFailure("growth accepted a statement the ledger ruled out")
        except RuledOutStatement:
            pass

        growth = grow_frontier(
            conn, path, RUN_ID,
            [
                {
                    "statement": "Capture the git major version",
                    "kind": "inquiry",
                    "owner": "agent",
                    "bears_on": "pins which runnable target satisfies the goal",
                    "deps": [git_item],
                    "verify": [{"command": "git --version"}],
                },
                {
                    "statement": DRY_STATEMENTS[0],
                    "kind": "inquiry",
                    "owner": "agent",
                    "bears_on": "rules the second target in or out beyond doubt",
                    "verify": [{"command": f"command -v {ABSENT}"}],
                },
                {
                    "statement": DRY_STATEMENTS[1],
                    "kind": "inquiry",
                    "owner": "agent",
                    "bears_on": "rules the second target in or out beyond doubt",
                    "verify": [{"command": f"test -x /usr/bin/{ABSENT}"}],
                },
            ],
            root=project, generated_at=GENERATED_AT, created_at=NOW,
        )
        _check(
            RULED_OUT_CLAIM in growth.ledger,
            "the consulted ledger does not carry the ruled-out claim",
        )
        rows = _item_states(conn)
        _check(len(rows) == 5, f"frontier did not grow: {len(rows)} items, not 5")
        grown = conn.execute(
            "SELECT bears_on, frozen FROM item WHERE run_id = ? AND ordinal >= 2",
            (RUN_ID,),
        ).fetchall()
        _check(
            all(bears_on and frozen == 1 for bears_on, frozen in grown),
            "grown rows must carry bears_on and be frozen",
        )
        _check(
            "Capture the git major version" in _assert_stamped(project, "checklist.yaml"),
            "checklist.yaml was not re-rendered after growth",
        )

        # Phase 2: the grown item lands; the dry tail is fed the unreachable
        # target until stall detection fires.
        backend2 = FauxBackend(script=_phase2_script())
        status = lifecycle.run_loop(
            conn, path, RUN_ID, backend2, project, now=NOW
        )
        _check(status == "blocked", f"phase-2 loop ended {status!r}, not blocked")

        stalls = [e for e in read_events(path) if e["type"] == "stall.detected"]
        _check(bool(stalls), "no stall.detected event in events.jsonl")
        data = stalls[-1]["data"]
        _check(data["window"] == 3, f"stall window {data['window']}, not 3")
        _check(
            data["items_since_result"] == 4,
            f"items_since_result {data['items_since_result']}, expected 4",
        )
        _check(
            data["tried"] == list(DRY_STATEMENTS),
            f"stall 'tried' {data['tried']} does not name the dry probes",
        )

        alerts = scan(project, now=NOW + 1, silent_ttl_s=10_000)
        _check(
            any(a["kind"] == "STALL" and a["run_id"] == RUN_ID for a in alerts),
            "watcher scan yields no STALL alert",
        )

        # Open runs have no automatic end — the operator stops this one.
        ended_before = conn.execute(
            "SELECT ended_at FROM run WHERE id = ?", (RUN_ID,)
        ).fetchone()[0]
        _check(ended_before is None, "run ended without an operator stop")
        lifecycle.request_stop(project)
        # The stop is a legal run end, so the run-end DOC AUDIT (1b-13) makes
        # one call over the two unaudited commits before the row closes.
        status = lifecycle.run_loop(
            conn, path, RUN_ID,
            FauxBackend(script=[tool_call_response([("emit_audit", {"findings": []})])]),
            project, now=NOW,
        )
        _check(status == "stopped", f"stop loop ended {status!r}, not stopped")
        ended_at, end_reason = conn.execute(
            "SELECT ended_at, end_reason FROM run WHERE id = ?", (RUN_ID,)
        ).fetchone()
        _check(
            (ended_at, end_reason) == (NOW, "operator_stopped"),
            f"run row ended ({ended_at}, {end_reason}), not (NOW, operator_stopped)",
        )

        # The open progress rendering: sections, the window, and no fraction.
        # full=True: this asserts the §7 sections are all present with their
        # evidence and obstructions. The compact default is a reading of the
        # same rows for an operator checking a live run, not a different set
        # of facts, and it is covered in tests/test_progress.py.
        report = render_progress(conn, now=NOW, git_root=str(project), full=True)
        for needle in (
            "established:",
            ESTABLISHED_CLAIM,
            "ruled out:",
            "obstruction:",
            "FRONTIER",
            "since last established:",
            "DISTANCE TO GOAL  unknown",
        ):
            _check(needle in report, f"open progress lacks {needle!r}:\n{report}")
        # The checklist tally is an observation about a frozen list and is
        # allowed; what stays forbidden is any estimate of the *goal*.
        _check("%" not in report, "open progress must not carry a percentage")
        _check(
            "distance to goal: " not in report.lower().replace(
                "distance to goal  unknown", ""
            ),
            "open progress must not estimate distance to the goal",
        )
    finally:
        conn.close()


def main() -> int:
    if shutil.which("git") is None:
        print(
            "e2e_open: no git on PATH — the reachable research target is"
            " missing; nothing asserted. Owed: install git.",
            file=sys.stderr,
        )
        return 2
    if shutil.which(ABSENT) is not None:
        print(
            f"e2e_open: {ABSENT} unexpectedly exists on PATH — the unreachable"
            " target is reachable; nothing asserted. Owed: remove it.",
            file=sys.stderr,
        )
        return 2
    try:
        with tempfile.TemporaryDirectory(prefix="bh-e2e-") as tmp:
            project = Path(tmp) / "project"
            project.mkdir()
            _run(project)
    except E2EFailure as exc:
        print(f"e2e_open: FAIL — {exc}", file=sys.stderr)
        return 1
    print(
        "e2e_open: PASS — frontier grew past the freeze, FINDINGS.md separates"
        " established from ruled out, and stall detection fired on the"
        " unreachable target."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
