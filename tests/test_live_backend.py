"""Core-plan item 6 unit tests: adapter shaping + the exit-2 contract.

No network, no key, no anthropic SDK objects — Anthropic replies are stood in
by SimpleNamespace. The one subprocess test runs scripts/smoke_live.sh in a
key-stripped environment and asserts the exit-2 "preconditions unmet" path,
keeping the contract executable in CI without a key.
"""

import os
import subprocess
from pathlib import Path
from types import SimpleNamespace

from build_harness.live_backend import _response_from, _to_anthropic_messages

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_smoke_script_exits_2_without_key():
    env = {k: v for k, v in os.environ.items() if k not in ("ANTHROPIC_API_KEY", "CLAUDE_API_KEY")}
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
