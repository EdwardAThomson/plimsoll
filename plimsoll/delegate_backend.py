"""A `Backend` over `claude -p`, for the two calls that need one (§16).

INTERPRET and PLAN validate a *tool call* — ``emit_spec`` and
``emit_checklist`` — so both need a `Backend`, not an `Executor`. §16 said
they "work fine over the CLI because they need ``str -> str``"; building the
entry point proved that wrong. Without this module the delegate path cannot
start a run at all: it can build items, but it cannot produce the spec and
checklist that give it items to build.

The CLI returns text, not structured tool calls, so this asks for the call's
arguments as a lone JSON object and synthesizes the `ToolCall`. That is
structured output over a text channel, weaker than a tool-calling API. What
makes it safe is `structured.synthesize`, which refuses a reply the tool's own
``input_schema`` does not admit before any `ToolCall` exists. It used to be the
call sites: LATER.md's note said the trick was "safe only because both call
sites already validate every field", which was true of the two that existed and
was a precondition nothing stated, so the third call site (``emit_growth``) and
every one after it inherited the trick without inheriting the obligation. That
argument now lives one level down, where a new call site cannot forget it. The
call sites still validate (they refuse a *plan* this refuses a *shape*), and
both refusals are cheap.

Deliberately narrow: one tool per call, no multi-turn tool loop. Anything
needing a real call → observe → repeat loop belongs in `DelegateExecutor`,
which hands the whole loop to Claude.
"""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from plimsoll import safety, structured
from plimsoll.turn import Response, Usage

# One INTERPRET or PLAN call: a single reply with no tool loop inside it. It
# shared `executor.DELEGATE_STEP_TIMEOUT_S` while that was an hour, and keeps
# the hour now that the other has become a four-hour backstop behind liveness
# supervision (`plimsoll/supervise.py`, 2026-12-06). Nothing supervises this
# call's stream, so for it the wall clock is still the only line there is, and
# raising it fourfold by inheritance would have been a change nobody chose.
DELEGATE_CALL_TIMEOUT_S = 3600.0

# Re-exported under their historical names: this module was the only home of
# the trick and its tests name these. `structured` is now the one implementation
# and every route without native tool calling shares it.
_REQUERY = structured.REQUERY
_extract_json = structured.extract_json
_render = structured.render_prompt


class DelegateBackendError(Exception):
    """The CLI failed, or its reply carried no usable ``emit_*`` call."""


@dataclass
class DelegateBackend:
    """`Backend` for single-tool structured emission via `claude -p`."""

    claude_bin: str = "claude"
    model: str = "opus"
    cwd: Path | None = None
    timeout: float = DELEGATE_CALL_TIMEOUT_S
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
        prompt = structured.render_prompt(messages, tool)
        report = self._ask(prompt)
        try:
            call = structured.synthesize(
                tool, str(report.get("result") or ""), call_id="delegate-1"
            )
        except structured.MalformedStructuredReply as first_exc:
            # 1b-9's rule, which the loop's step path has and this one did not:
            # a reply that yields nothing usable is an error, so requery once
            # naming the form, and if that fails too keep the raw on record.
            # A crash that discards the reply destroys the only artifact that
            # says whether the model refused, wrapped it in prose, or ran out
            # of room mid-object — three failures with the same traceback.
            first, first_report = str(report.get("result") or ""), report
            report = self._ask(prompt + structured.requery_suffix(first_exc))
            try:
                call = structured.synthesize(
                    tool, str(report.get("result") or ""), call_id="delegate-1"
                )
            except structured.MalformedStructuredReply as exc:
                path = self._record(tool["name"], first_report, report)
                raise DelegateBackendError(
                    f"no usable {tool['name']} arguments after one requery"
                    f" ({exc}; replies of {len(first)} and"
                    f" {len(str(report.get('result') or ''))} chars, both on"
                    f" record at {path})"
                ) from exc
            # The requery's tokens are real and the first attempt's were spent
            # whatever the reply was worth (§12 price honesty): report both.
            return Response(
                text="",
                tool_calls=(call,),
                finish_reason="tool_calls",
                usage=_add(_usage(first_report), _usage(report)),
            )
        return Response(
            text="",
            tool_calls=(call,),
            finish_reason="tool_calls",
            usage=_usage(report),
        )

    def _ask(self, prompt: str) -> dict[str, Any]:
        """One `claude -p` call, returning the parsed CLI report."""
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
                input=prompt,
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
            report: dict[str, Any] = json.loads(proc.stdout)
        except ValueError as exc:
            raise DelegateBackendError("CLI did not return a JSON report") from exc
        return report

    def _record(
        self, tool_name: str, first: dict[str, Any], second: dict[str, Any]
    ) -> Path:
        """Both unparseable replies to a file, with the CLI's own verdict.

        `subtype` and `is_error` are the CLI's account of how the turn ended —
        a reply cut off by a limit and a reply that was prose look identical
        in `result` alone.
        """
        root = Path(self.cwd) if self.cwd is not None else Path.cwd()
        target = root / ".plimsoll" / f"delegate-raw-{tool_name}.txt"
        target.parent.mkdir(parents=True, exist_ok=True)
        blocks = []
        for label, report in (("first", first), ("requery", second)):
            blocks.append(
                f"===== {label}: subtype={report.get('subtype')!r}"
                f" is_error={report.get('is_error')!r}"
                f" num_turns={report.get('num_turns')!r} =====\n"
                f"{report.get('result')}"
            )
        target.write_text("\n\n".join(blocks), encoding="utf-8")
        return target


def _add(first: Usage, second: Usage) -> Usage:
    """Sum two calls' usage, keeping NULL cost null rather than zero (1b-15)."""
    costs = [u.cost_usd for u in (first, second) if u.cost_usd is not None]
    return Usage(
        prompt_tokens=first.prompt_tokens + second.prompt_tokens,
        completion_tokens=first.completion_tokens + second.completion_tokens,
        cost_usd=sum(costs) if costs else None,
        model=second.model,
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
