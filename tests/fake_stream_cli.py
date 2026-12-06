"""A scriptable stand-in for ``claude -p --output-format stream-json``.

Not a test module (pytest collects ``test_*.py``): a helper two of them share.
`make` writes an executable that reads its prompt on stdin, logs the call, and
then plays a *plan*: a list of actions that print stream events, wait, write
files, or start processes. The events are shaped after the real CLI's, as
captured in ``notes/claude-stream-json-spike-2026-12-06.md``, and only the
fields `plimsoll.supervise.StreamState` reads are filled in.

Plans are chosen by the step named in the prompt (``PREPARE``, ``EXECUTE``,
``COMMIT``) and by how many times that step has been called, so one fake can
behave differently on a retry. A step with no plan prints a bare result.

Actions:

- ``["emit", obj]``: print one JSON line.
- ``["raw", text]``: print text as it is.
- ``["sleep", seconds]``.
- ``["busy", seconds]``: spin a core for that long, printing nothing.
- ``["write", relpath, text]``: write a file under the working directory.
- ``["note", text]``: append to the progress note the prompt names.
- ``["orphan", pidfile]``: start ``sleep 600`` in a session of its own, the
  way the CLI starts a tool command, and record its pid.
- ``["holder", pidfile]``: the same, but the child inherits this process's
  stdout and stderr, so the pipes stay open after the fake has exited.
- ``["exit", code]``.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

SID = "sid-stream-1"
MODEL = "claude-opus-5"

_RUNNER = r'''
import json, os, re, subprocess, sys, time

PLANS = json.loads({plans!r})
LOG = {log!r}

prompt = sys.stdin.read()
found = re.search(r"You are the (\w+) step", prompt)
step = found.group(1) if found else "EXECUTE"
calls = []
if os.path.exists(LOG):
    with open(LOG) as f:
        calls = [json.loads(line) for line in f]
nth = sum(1 for call in calls if call["step"] == step)
with open(LOG, "a") as f:
    f.write(json.dumps({{"argv": sys.argv[1:], "stdin": prompt, "step": step,
                        "cwd": os.getcwd(), "env": dict(os.environ)}}) + "\n")

plans = PLANS.get(step) or [[["emit", {default!r}]]]
plan = plans[min(nth, len(plans) - 1)]
for action in plan:
    kind = action[0]
    if kind == "emit":
        print(json.dumps(action[1]), flush=True)
    elif kind == "raw":
        sys.stdout.write(action[1]); sys.stdout.flush()
    elif kind == "sleep":
        time.sleep(action[1])
    elif kind == "busy":
        end = time.monotonic() + action[1]
        while time.monotonic() < end:
            pass
    elif kind == "write":
        with open(action[1], "w") as f:
            f.write(action[2])
    elif kind == "note":
        path = re.search(r"running note at `([^`]+)`", prompt).group(1)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "a") as f:
            f.write(action[1])
    elif kind == "orphan":
        child = subprocess.Popen(
            ["sleep", "600"], start_new_session=True,
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        with open(action[1], "w") as f:
            f.write(str(child.pid))
    elif kind == "holder":
        child = subprocess.Popen(
            ["sleep", "600"], start_new_session=True, stdin=subprocess.DEVNULL,
        )
        with open(action[1], "w") as f:
            f.write(str(child.pid))
    elif kind == "exit":
        sys.exit(action[1])
'''


def init(session: str = SID) -> dict:
    return {"type": "system", "subtype": "init", "session_id": session, "model": MODEL}


def usage(prompt: int, output: int) -> dict:
    """A ``usage`` object whose prompt side sums to ``prompt``."""
    return {
        "input_tokens": 2,
        "cache_creation_input_tokens": 0,
        "cache_read_input_tokens": prompt - 2,
        "output_tokens": output,
    }


def message_start(message_id: str, prompt: int, output: int = 1) -> dict:
    return {
        "type": "stream_event",
        "parent_tool_use_id": None,
        "session_id": SID,
        "event": {
            "type": "message_start",
            "message": {"id": message_id, "model": MODEL, "usage": usage(prompt, output)},
        },
    }


def message_delta(prompt: int, output: int) -> dict:
    return {
        "type": "stream_event",
        "parent_tool_use_id": None,
        "session_id": SID,
        "event": {"type": "message_delta", "usage": usage(prompt, output)},
    }


def message_stop() -> dict:
    return {
        "type": "stream_event",
        "parent_tool_use_id": None,
        "session_id": SID,
        "event": {"type": "message_stop"},
    }


def assistant(
    message_id: str,
    blocks: list[dict],
    prompt: int,
    output: int = 1,
    parent: str | None = None,
) -> dict:
    return {
        "type": "assistant",
        "parent_tool_use_id": parent,
        "session_id": SID,
        "message": {
            "id": message_id,
            "model": MODEL,
            "content": blocks,
            "usage": usage(prompt, output),
        },
    }


def tool_use(call_id: str, name: str = "Bash", **tool_input: object) -> dict:
    return {"type": "tool_use", "id": call_id, "name": name, "input": tool_input}


def tool_result(call_id: str, parent: str | None = None) -> dict:
    return {
        "type": "user",
        "parent_tool_use_id": parent,
        "session_id": SID,
        "message": {
            "role": "user",
            "content": [{"type": "tool_result", "tool_use_id": call_id, "content": "ok"}],
        },
    }


def result(
    text: str = "done",
    *,
    prompt: int = 150,
    output: int = 40,
    cost: float | None = 0.25,
    turns: int = 3,
    session: str = SID,
) -> dict:
    report = {
        "type": "result",
        "subtype": "success",
        "is_error": False,
        "result": text,
        "session_id": session,
        "num_turns": turns,
        "usage": usage(prompt, output),
        "modelUsage": {MODEL: {"outputTokens": output}},
    }
    if cost is not None:
        report["total_cost_usd"] = cost
    return report


def make(tmp_path: Path, plans: dict[str, list[list[list]]]) -> tuple[Path, Path]:
    """Write the fake; return (executable, call log)."""
    log = tmp_path / "stream-calls.jsonl"
    script = tmp_path / "fake-stream-claude"
    script.write_text(
        f"#!{sys.executable}\n"
        + _RUNNER.format(plans=json.dumps(plans), log=str(log), default=result()),
        encoding="utf-8",
    )
    script.chmod(0o755)
    return script, log


def calls(log: Path) -> list[dict]:
    if not log.exists():
        return []
    return [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
