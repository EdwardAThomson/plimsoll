"""1b-16 hermetic coverage: the delegate e2e module without a real ``claude``.

The real verify is ``scripts/e2e_closed_delegate.sh`` against the actual CLI;
this file keeps CI honest when that CLI is absent. A fake ``claude`` — an
executable script injected via ``E2E_CLAUDE_BIN`` / the ``claude_bin``
argument — reads the step payload on stdin, actually creates the ``outN.txt``
file the statement names, and prints a canned ``--output-format json`` report
with nonzero usage, so the whole scenario (interpret/plan faux, loop
delegated, harness-side verify, commits, usage rows, ``executor: 'delegate'``
in the stream) runs end to end in-process.

The module's ``_run`` carries its own assertions (``E2EFailure`` names the
failed clause); these tests drive it and the ``main`` precondition paths.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from build_harness import e2e_closed_delegate

pytestmark = pytest.mark.skipif(
    shutil.which("git") is None, reason="git required"
)


def _fake_claude(tmp_path: Path) -> Path:
    """A stand-in delegate: writes the file its prompt names, reports usage."""
    body = (
        f"#!{sys.executable}\n"
        "import json, re, sys\n"
        "prompt = sys.stdin.read()\n"
        "for name in sorted(set(re.findall(r'out(\\d+)\\.txt', prompt))):\n"
        "    with open(f'out{name}.txt', 'w') as f:\n"
        "        f.write(f'built {name}\\n')\n"
        "report = {\n"
        "    'type': 'result', 'subtype': 'success', 'is_error': False,\n"
        "    'result': 'ok — step done', 'session_id': 'sid-e2e',\n"
        "    'num_turns': 3,\n"
        "    'usage': {'input_tokens': 120, 'cache_creation_input_tokens': 10,\n"
        "              'cache_read_input_tokens': 5, 'output_tokens': 42},\n"
        "    'modelUsage': {'claude-opus-5': {}},\n"
        "}\n"
        "print(json.dumps(report))\n"
    )
    script = tmp_path / "fake-claude"
    script.write_text(body, encoding="utf-8")
    script.chmod(0o755)
    return script


def _broken_claude(tmp_path: Path, stderr: str, exit_code: int = 1) -> Path:
    body = (
        f"#!{sys.executable}\n"
        "import sys\n"
        f"sys.stderr.write({stderr!r})\n"
        f"sys.exit({exit_code!r})\n"
    )
    script = tmp_path / "broken-claude"
    script.write_text(body, encoding="utf-8")
    script.chmod(0o755)
    return script


def test_full_scenario_on_fake_delegate(tmp_path):
    """The whole 1a-19 shape holds with the loop delegated: ``_run`` returns
    without raising, which is the module's entire assertion battery — status,
    artifacts, commits, usage rows, stream executor field, progress."""
    project = tmp_path / "project"
    project.mkdir()
    e2e_closed_delegate._run(project, str(_fake_claude(tmp_path)))
    # Spot-check the delegate actually produced the artifacts (not the faux
    # script: there is no scripted write_file in this module's backend).
    assert (project / "out1.txt").read_text() == "built 1\n"
    assert (project / "out2.txt").read_text() == "built 2\n"


def test_main_exits_2_when_binary_absent(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("E2E_CLAUDE_BIN", str(tmp_path / "no-such-claude"))
    assert e2e_closed_delegate.main() == 2
    out = capsys.readouterr().out
    assert "nothing asserted" in out
    assert "scripts/e2e_closed_delegate.sh" in out


def test_main_exits_2_when_unauthenticated(tmp_path, monkeypatch, capsys):
    """An auth-marker failure from the probe is preconditions-unmet, and the
    message names the discharging command."""
    script = _broken_claude(tmp_path, "Please run /login to authenticate.\n")
    monkeypatch.setenv("E2E_CLAUDE_BIN", str(script))
    assert e2e_closed_delegate.main() == 2
    out = capsys.readouterr().out
    assert "not authenticated" in out
    assert "scripts/e2e_closed_delegate.sh" in out


def test_main_exits_1_when_probe_breaks_without_auth_markers(
    tmp_path, monkeypatch, capsys
):
    """A claude that cannot answer at all is a failure, not an unmet
    precondition — exit 1, evidence on stderr."""
    script = _broken_claude(tmp_path, "segfault: something unrelated\n", exit_code=3)
    monkeypatch.setenv("E2E_CLAUDE_BIN", str(script))
    assert e2e_closed_delegate.main() == 1
    err = capsys.readouterr().err
    assert "auth probe exited 3" in err


def test_wrapper_script_resolves_and_propagates_exit_2(tmp_path):
    """The shell wrapper runs the module from any cwd and passes the exit
    code through unchanged (the verify contract's carrier)."""
    wrapper = Path(__file__).resolve().parent.parent / "scripts" / "e2e_closed_delegate.sh"
    env = {
        "PATH": "/usr/bin:/bin",
        "E2E_CLAUDE_BIN": str(tmp_path / "absent-claude"),
        "HOME": str(tmp_path),
    }
    proc = subprocess.run(
        ["bash", str(wrapper)],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 2, proc.stderr
