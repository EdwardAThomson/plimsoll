"""`plimsoll run` says at start when the sandbox is unavailable.

The degradation itself is old, deliberate and tested: `safety.sandbox_available`
gates the shell door, and a kernel that withholds unprivileged user namespaces
gets a plain shell (DIVERGENCES.md D11). What was missing is the operator being
told (review feedback, 2026-08-08). A run that silently downgrades its own
envelope is the quiet the out-of-band rule exists to forbid, so the notice
prints in the startup banner, before the first agent command runs.

Driven from `cli.main(["run", ...])` like `test_honest_endings`, and for the
same reason: a notice printed by a helper nothing invokes would be one more
piece of unreachable machinery.
"""

from __future__ import annotations

import pytest

from plimsoll import cli, safety
from plimsoll.faux_backend import FauxBackend, text_response, tool_call_response

RUN_ID = "r_5a11d0000001"

NOTICE = "sandbox: unavailable on this kernel"


def _spec_call() -> dict:
    return {
        "goal": "One text artifact exists: out1.txt.",
        "mode": "closed",
        "mode_reason": "the end state is one enumerable file",
        "acceptance": [
            {"criterion": "the artifact exists", "command": "test -f out1.txt"}
        ],
        "scope": ["one text file at the project root"],
        "out_of_scope": ["anything beyond that file"],
        "environment": [{"fact": "posix shell available", "probe": "sh -c 'exit 0'"}],
        "assumptions": [],
    }


def _checklist_call() -> dict:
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


def _script() -> list:
    return [
        tool_call_response([("emit_spec", _spec_call())]),
        tool_call_response([("emit_checklist", _checklist_call())]),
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
    """One real closed run from argv, network replaced, nothing else faked."""

    def _drive():
        backend = FauxBackend(script=_script())
        monkeypatch.setattr(
            "plimsoll.live_backend.LiveBackend", lambda **kw: backend
        )
        root = tmp_path / "project"
        root.mkdir(parents=True, exist_ok=True)
        return cli.main(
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

    return _drive


def test_an_unsandboxed_run_says_so_at_start(drive, capsys, monkeypatch):
    monkeypatch.setattr(safety, "sandbox_available", lambda: False)
    code = drive()
    out = capsys.readouterr().out
    assert NOTICE in out
    # In the banner, not buried after the run: the notice must appear before
    # the survey line, which is the first thing a started run prints.
    assert out.index(NOTICE) < out.index("survey:")
    assert code == 0


@pytest.mark.skipif(
    not safety.sandbox_available(),
    reason="kernel withholds unprivileged userns; the unsandboxed case is"
    " the other test",
)
def test_negative_control_a_sandboxed_run_stays_quiet(drive, capsys):
    """The notice must not become wallpaper: on a kernel with the sandbox,
    an unpatched run prints nothing about it."""
    code = drive()
    out = capsys.readouterr().out
    assert NOTICE not in out
    assert code == 0
