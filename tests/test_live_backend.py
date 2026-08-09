"""Core-plan item 6 unit tests: adapter shaping + the exit-2 contract.

No network, no key, no anthropic SDK objects — Anthropic replies are stood in
by SimpleNamespace. The one subprocess test runs scripts/smoke_live.sh in a
key-stripped environment and asserts the exit-2 "preconditions unmet" path,
keeping the contract executable in CI without a key.
"""

import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from plimsoll.live_backend import _response_from, _to_anthropic_messages

REPO_ROOT = Path(__file__).resolve().parent.parent


def _script_python() -> str:
    """The interpreter ``smoke_live.sh`` will land on, resolved its way.

    The script prefers ``<repo>/.venv/bin/python`` and otherwise falls back
    to ``python3`` on PATH, which the test below pins to this interpreter.
    """
    venv_py = REPO_ROOT / ".venv" / "bin" / "python"
    return str(venv_py) if os.access(venv_py, os.X_OK) else sys.executable


def test_smoke_script_exits_2_without_key():
    """The exit-2 contract, run under the interpreter running this suite.

    `smoke_live.sh` prefers ``<repo>/.venv/bin/python`` and falls back to
    whatever ``python3`` is on PATH. A git worktree has no ``.venv`` beside
    its ``scripts/``, so the fallback fires there and lands on the system
    interpreter, which has no ``llm_backends``: the script dies on the import
    with exit 1 and this test reads a missing dependency as a broken exit-code
    contract. It has failed that way in every worktree run this project has
    done.

    Putting this interpreter's directory at the front of PATH makes the
    fallback resolve to the same python the preferred path picks in a full
    checkout, so the script under test is the same script either way. It
    changes nothing where ``.venv`` exists, because that branch wins first,
    and it weakens nothing: the two assertions below are untouched, and a
    script that stopped exiting 2 without a key still fails here.
    """
    # Without the sibling project the script dies on its import with exit 1
    # before the key check runs, so there is no exit-2 contract to hold it
    # to: a missing optional dependency, not a broken script.
    if subprocess.run(
        [_script_python(), "-c", "import llm_backends"], capture_output=True
    ).returncode != 0:
        pytest.skip("llm_backends (the api route's unshipped sibling) is not importable")

    env = {k: v for k, v in os.environ.items() if k not in ("ANTHROPIC_API_KEY", "CLAUDE_API_KEY")}
    # Not ``.resolve()``: a venv's ``bin/python`` is a symlink to the system
    # interpreter, and following it lands on ``/usr/bin``, the very
    # interpreter this is routing around. What makes a python a venv's python
    # is the unresolved path it was invoked by, next to ``pyvenv.cfg``.
    env["PATH"] = os.pathsep.join([str(Path(sys.executable).parent), env.get("PATH", "")])
    result = subprocess.run(
        ["bash", str(REPO_ROOT / "scripts" / "smoke_live.sh")],
        capture_output=True,
        text=True,
        env=env,
        cwd=REPO_ROOT,
    )
    assert result.returncode == 2, (result.returncode, result.stdout, result.stderr)
    assert "ANTHROPIC_API_KEY" in result.stdout


def test_seam_history_converts_to_anthropic_blocks():
    history = [
        {"role": "user", "content": "what time is it?"},
        {
            "role": "assistant",
            "content": "checking",
            "tool_calls": [{"id": "tc1", "name": "get_time", "arguments": {"timezone": "UTC"}}],
        },
        {"role": "tool", "tool_call_id": "tc1", "content": "12:00"},
    ]
    converted = _to_anthropic_messages(history)
    assert converted[0] == {"role": "user", "content": "what time is it?"}
    assert converted[1]["role"] == "assistant"
    assert converted[1]["content"][0] == {"type": "text", "text": "checking"}
    assert converted[1]["content"][1] == {
        "type": "tool_use",
        "id": "tc1",
        "name": "get_time",
        "input": {"timezone": "UTC"},
    }
    assert converted[2] == {
        "role": "user",
        "content": [{"type": "tool_result", "tool_use_id": "tc1", "content": "12:00"}],
    }


def test_anthropic_reply_converts_to_seam_response():
    raw = SimpleNamespace(
        content=[
            SimpleNamespace(type="text", text="Let me check."),
            SimpleNamespace(
                type="tool_use", id="toolu_1", name="get_time", input={"timezone": "UTC"}
            ),
        ],
        stop_reason="tool_use",
        usage=SimpleNamespace(input_tokens=100, output_tokens=50),
    )
    response = _response_from(raw, "claude-haiku-4-5")
    assert response.finish_reason == "tool_calls"
    assert response.text == "Let me check."
    assert response.tool_calls[0].name == "get_time"
    assert response.tool_calls[0].arguments == {"timezone": "UTC"}
    assert response.usage.prompt_tokens == 100
    assert response.usage.completion_tokens == 50
    # $1/MTok in, $5/MTok out for haiku 4.5
    assert response.usage.cost_usd == (100 * 1.00 + 50 * 5.00) / 1_000_000


def test_non_tool_stop_maps_to_stop():
    raw = SimpleNamespace(
        content=[SimpleNamespace(type="text", text="hi")],
        stop_reason="end_turn",
        usage=SimpleNamespace(input_tokens=10, output_tokens=2),
    )
    response = _response_from(raw, "unknown-model")
    assert response.finish_reason == "stop"
    assert response.tool_calls == ()
    # unknown model -> no price row -> None, never a silent zero (1b-15)
    assert response.usage.cost_usd is None
