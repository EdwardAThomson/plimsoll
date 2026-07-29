"""A `Backend` over `claude -p`, for the two calls that need one (§16).

INTERPRET and PLAN validate a *tool call* — ``emit_spec`` and
``emit_checklist`` — so both need a `Backend`, not an `Executor`. §16 said
they "work fine over the CLI because they need ``str -> str``"; building the
entry point proved that wrong. Without this module the delegate path cannot
start a run at all: it can build items, but it cannot produce the spec and
checklist that give it items to build.

The CLI returns text, not structured tool calls, so this asks for the call's
arguments as a lone JSON object and synthesizes the `ToolCall`. That is
structured output over a text channel — weaker than a tool-calling API, and
adequate here because both call sites already validate every field and refuse
malformed arguments (`MalformedSpecCall`, `MalformedChecklistCall`). The
harness's own validation is what makes the weaker channel safe, not trust in
the reply.

Deliberately narrow: one tool per call, no multi-turn tool loop. Anything
needing a real call → observe → repeat loop belongs in `DelegateExecutor`,
which hands the whole loop to Claude.
"""

from __future__ import annotations

import json
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from build_harness import safety
from build_harness.executor import DELEGATE_STEP_TIMEOUT_S
from build_harness.turn import Response, ToolCall, Usage

_FENCE = re.compile(r"```(?:json)?\s*(.*?)```", re.DOTALL)


class DelegateBackendError(Exception):
    """The CLI failed, or its reply carried no usable JSON object."""


def _extract_json(text: str) -> dict[str, Any]:
    """Pull the arguments object out of a text reply.

    Tries the whole reply, then a fenced block, then the outermost braces —
    in that order, because a model told to emit bare JSON usually does, and
    the fallbacks exist for the times it wraps it anyway.
    """
    candidates = [text.strip()]
    fenced = _FENCE.search(text)
    if fenced:
        candidates.append(fenced.group(1).strip())
    start, end = text.find("{"), text.rfind("}")
    if start != -1 and end > start:
        candidates.append(text[start : end + 1])
    for candidate in candidates:
        if not candidate:
            continue
        try:
            parsed = json.loads(candidate)
        except ValueError:
            continue
        if isinstance(parsed, dict):
            return parsed
    raise DelegateBackendError("reply carried no JSON object")


def _render(messages: list[dict[str, Any]], tool: dict[str, Any]) -> str:
    """Flatten the seam's history into one prompt asking for the arguments."""
    body = "\n\n".join(
        str(m.get("content") or "") for m in messages if m.get("role") != "assistant"
    )
    schema = json.dumps(tool.get("input_schema") or {}, indent=2, sort_keys=True)
    return (
        f"{body}\n\n"
        f"---\n"
        f"Reply with a single JSON object and nothing else — no prose, no code\n"
        f"fence, no commentary. It is the arguments to `{tool['name']}`\n"
        f"({tool.get('description', '')}) and must satisfy this schema:\n\n"
        f"{schema}\n"
    )


@dataclass
class DelegateBackend:
    """`Backend` for single-tool structured emission via `claude -p`."""

    claude_bin: str = "claude"
    model: str = "opus"
    cwd: Path | None = None
    timeout: float = DELEGATE_STEP_TIMEOUT_S
    _last_usage: Usage | None = field(default=None, repr=False)

    def complete(
        self, messages: list[dict[str, Any]], tools: list[dict[str, Any]] | None
    ) -> Response:
        if not tools:
            raise DelegateBackendError("this backend emits tool calls only")
        if len(tools) != 1:
            # One tool per call is the whole contract; more would need the
            # model to choose, which is what DelegateExecutor is for.
            raise DelegateBackendError(f"expected exactly 1 tool, got {len(tools)}")
        tool = tools[0]
        argv = [
            self.claude_bin,
            "-p",
            "--output-format",
            "json",
            "--model",
            self.model,
        ]
        try:
            proc = subprocess.run(
                argv,
                cwd=self.cwd,
                input=_render(messages, tool),
                env=safety.delegate_env(),
                capture_output=True,
                text=True,
                timeout=self.timeout,
            )
        except subprocess.TimeoutExpired as exc:
            raise DelegateBackendError(f"timed out after {self.timeout:g}s") from exc
        if proc.returncode != 0:
            raise DelegateBackendError(
                f"{self.claude_bin} exited {proc.returncode}: {proc.stderr.strip()[:400]}"
            )
        try:
            report = json.loads(proc.stdout)
        except ValueError as exc:
            raise DelegateBackendError("CLI did not return a JSON report") from exc
        arguments = _extract_json(str(report.get("result") or ""))
        return Response(
            text="",
            tool_calls=(ToolCall(id="delegate-1", name=tool["name"], arguments=arguments),),
            finish_reason="tool_calls",
            usage=_usage(report),
        )


def _usage(report: dict[str, Any]) -> Usage:
    raw = report.get("usage") or {}
    prompt = sum(
        int(raw.get(key) or 0)
        for key in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")
    )
    by_model: dict[str, Any] = report.get("modelUsage") or {}
    # Same rule as DelegateExecutor._usage: modelUsage carries the cheap model
    # the CLI uses for internal work alongside the one doing the task.
    model = max(
        by_model,
        key=lambda name: int((by_model[name] or {}).get("outputTokens") or 0),
        default="claude-delegate",
    )
    raw_cost = report.get("total_cost_usd")
    return Usage(
        prompt_tokens=prompt,
        completion_tokens=int(raw.get("output_tokens") or 0),
        cost_usd=float(raw_cost) if raw_cost is not None else None,
        model=model,
    )
