"""One step of one item: a fresh session, its bounds, and the §4 response ladder.

Split out of ``loop.py`` (SPEC.md §11, DIVERGENCES.md D15). ``run_step`` is the
whole of the harness-owned tool loop: it builds a ``Turn`` from nothing but the
payload's rendered text, dispatches the tool calls the step is allowed, and
returns a ``StepResult``. The ``Turn`` never escapes, so nothing a step reads
can outlive it.

Two kinds of bound meet here and they are not the same kind of thing. The
per-step caps (25 tool calls, 3 requeries) are budgets and end in an
autosubmit; the §4 ladder (``_send_on_ladder``) is weather — a rate limit, an
overflow, a rejected credential, a model that keeps failing — and none of its
rungs is an item attempt. What the ladder could not survive leaves this module
as an exception for ``run_item`` to record.

``plimsoll.executor``'s ``LoopExecutor`` wraps ``run_step`` verbatim (SPEC.md
§16) and reaches it, as every caller does, through ``plimsoll.loop``.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from plimsoll import bounds
from plimsoll.footprint import Footprint
from plimsoll.loop_errors import EmptyExtraction, UnknownTool
from plimsoll.payload import StepPayload
from plimsoll.step_tools import STEP_TOOLS, _dispatch_tool
from plimsoll.turn import (
    AuthFailure,
    Backend,
    ContextOverflow,
    ToolCall,
    TransientBackendError,
    Turn,
    Usage,
)


@dataclass(frozen=True)
class LadderRecord:
    """One §4 ladder action above rung 1, recorded per SCHEMA.md §3.

    Field names are ``transport.retry``'s own — ``run_item`` emits one event
    per record verbatim. Rung 1 stays a bare count (``transport_retries``):
    its backoffs never change what the model sees, while every record here
    marks a send whose history, credential or model was altered — the
    "cheaper model silently finishing the run" class the SPEC insists is
    recorded, not inferred.
    """

    condition: str
    action: str
    model_before: str
    model_after: str


@dataclass(frozen=True)
class StepStop:
    """A step the harness ended from outside, and why (`plimsoll/supervise.py`).

    Carried on the `StepResult` so the one method every result passes through
    (`attempt.ItemAttempt.step_done`) can say so in the record. Before this
    existed a step killed at its timeout was indistinguishable from one that
    finished: run ``r_21c46b3f3730`` ticked two items on steps that had been
    killed mid-work, under the reason ``EXECUTE finished``.

    ``kind`` is ``'no_progress'``, ``'tool_call'`` or ``'backstop'``;
    ``reason`` is the sentence an operator reads. ``tool`` is the call that was
    in flight, as ``{name, input}``, when there was one.
    """

    kind: str
    reason: str
    quiet_s: int = 0
    elapsed_s: int = 0
    tool: dict | None = None


@dataclass(frozen=True)
class StepResult:
    text: str
    tool_calls: int  # calls charged to the cap — garbage counts too (#14)
    requeries: int  # garbage calls and empty replies fed back as errors
    transport_retries: int  # backoffs survived — never item attempts (§4)
    usages: tuple[Usage, ...]
    ladder: tuple[LadderRecord, ...] = ()  # rungs 2–4 taken (1b-14)
    # Which step this was, carried on the result rather than remembered by the
    # caller. `attempt.step_done` needs it to emit `step.model` (schema v26),
    # and every executor already knows it: the payload names it. Putting it
    # here rather than adding a parameter to `step_done` means an executor
    # added later reports which step it ran without anyone having to wire a
    # second argument through, which is the failure mode LATER.md calls
    # "unreachable machinery" arriving at a new call site.
    # Defaults to "" so every existing construction of this type is unchanged;
    # a blank step means "not reported", never a step named "".
    step: str = ""
    # What the executor *asked* this step to run on, which under tiering is
    # not the run's model. Kept beside the step for the same reason: the
    # executor is the only object that knows, and `Usage.model` is the other
    # half of the pair (what answered). Blank falls back to the attempt's
    # configured model, which is what every pre-tiering run used.
    model_requested: str = ""
    # The peak of this step's own process subtree, when the route that ran it
    # sampled one (`plimsoll/footprint.py`). Carried here for the same reason
    # `step` is: `attempt.step_done` records it, every executor's result passes
    # through that one method, and a route that starts sampling later reports
    # it without anyone remembering to wire a second argument through.
    #
    # None means "not sampled", never "sampled and found nothing". The LOOP
    # and Codex routes fork no delegate session and truthfully have nothing to
    # report, and conflating that with a zero-byte worker is how a measured
    # reservation could quietly become a measurement of the wrong thing.
    footprint: Footprint | None = None
    # Set when the harness ended this step from outside. None is a step that
    # ran to its own end, whatever that end was. ``text`` is then the
    # harness's account of the stop, not anything the agent said, and
    # ``usages`` holds what the stream had shown, marked ``partial``.
    stopped: StepStop | None = None
    # How many processes the step had left running when it ended, which the
    # harness killed before returning this result (`supervise.reap_tree`).
    reaped: int = 0
    # True when the executor is reporting that the step did not run to an
    # answer of its own: the delegate could not be started, exited non-zero or
    # produced no result, and ``text`` is the executor's account of that. A
    # step ends with an answer, never a crash, so until this flag such a step
    # was told apart from a finished one only by the wording of ``text``. One
    # reader needs the difference as a fact: `repair.refusal`, which offers a
    # repair step only to work that finished. Nothing else changes: the verify
    # still judges what is on disk.
    failed: bool = False
    # True when the step hit one of its own per-step bounds (the tool-call cap
    # or the requery limit) and was autosubmitted: told the budget was gone
    # and asked for a final note. It ends with an answer, as every step does,
    # but the answer is "I ran out", and the work may be half written. Until
    # this flag that result was byte for byte a finished step's.
    # `attempt.ItemAttempt.work_finished` reads it, for the same reason it
    # reads ``failed`` and ``stopped``.
    autosubmitted: bool = False


# The user-role splice that stands in for a condensed span. A marker, not a
# summary: the condenser that could summarize needs the very call that just
# overflowed, so keep-recent is the only honest mechanical condense (§4).
_CONDENSE_MARKER = (
    "[context condensed after overflow: {dropped} earlier message(s) dropped;"
    " the step payload above and the most recent messages are intact]"
)


def _condense_messages(
    messages: list[dict[str, Any]], *, keep_recent: int = bounds.CONDENSE_KEEP_RECENT
) -> tuple[list[dict[str, Any]], int]:
    """Keep-recent condense preserving §4's pinned set; returns (new, dropped).

    ``messages[0]`` is the rendered step payload — the pinned set travels
    inside it, so preserving that one message preserves the exemption. The
    tail keeps the last ``keep_recent`` messages, extended backwards past any
    leading ``tool`` results so no kept result orphans its dropped
    ``tool_calls`` message. Dropping nothing returns the list unchanged with
    ``dropped == 0`` — the caller must treat that as "condensing cannot help".
    """
    cut = len(messages) - keep_recent
    while cut > 1 and messages[cut]["role"] == "tool":
        cut -= 1
    if cut <= 1:
        return messages, 0
    dropped = cut - 1
    marker = {"role": "user", "content": _CONDENSE_MARKER.format(dropped=dropped)}
    return [messages[0], marker, *messages[cut:]], dropped


def _send_on_ladder(
    turn: Turn,
    *,
    max_retries: int,
    sleep: Callable[[float], None],
    rotate: Callable[[], Backend | None] | None = None,
    fallback: Callable[[], tuple[Backend, str] | None] | None = None,
) -> tuple[Any, int, tuple[LadderRecord, ...]]:
    """``turn.send()`` surviving SPEC.md §4's response ladder, cheapest rung first.

    Returns ``(response, rung1_retries, ladder_records)``. Per rung:

    - transient / rate limit → bounded backoff (unchanged 1a behaviour); past
      ``max_retries`` the error re-raises — the caller's problem, but never
      an item attempt.
    - context overflow → condense the history once (pinned payload and recent
      tail kept) and retry; a second overflow, or one that condensing cannot
      shrink, propagates — deterministic failures must not loop.
    - auth failure → ``rotate()`` for the next credential's backend and retry;
      ``None`` (or no rotator) propagates for ``run_item`` to park the item.
    - any other error is a hard failure: with no ``fallback`` it propagates
      exactly as before this ladder existed; with one, the same model is
      retried once — "repeated" — and the second failure swaps in the
      fallback's (backend, model) and retries, recorded. A hard failure on
      the fallback itself propagates: the ladder has no further rung.

    Rungs 2–4 retry without sleeping: their conditions are deterministic, so
    the retry is justified by the changed state (condensed history, new
    credential, new model), never by waiting.
    """
    retries = 0
    records: list[LadderRecord] = []
    condensed = False
    hard_failures = 0
    fell_back = False
    while True:
        try:
            return turn.send(), retries, tuple(records)
        except TransientBackendError:
            if retries >= max_retries:
                raise
            sleep(min(2.0**retries, 30.0))
            retries += 1
        except ContextOverflow:
            if condensed:
                raise
            turn.messages, dropped = _condense_messages(turn.messages)
            if dropped == 0:
                raise
            condensed = True
            records.append(
                LadderRecord(
                    condition="context overflow",
                    action=f"condensed history ({dropped} message(s) dropped),"
                    " retrying once",
                    model_before=turn.model,
                    model_after=turn.model,
                )
            )
        except AuthFailure:
            replacement = rotate() if rotate is not None else None
            if replacement is None:
                raise
            turn.backend = replacement
            records.append(
                LadderRecord(
                    condition="auth failure",
                    action="rotated credential, retrying",
                    model_before=turn.model,
                    model_after=turn.model,
                )
            )
        except Exception as exc:
            if fallback is None or fell_back:
                raise
            hard_failures += 1
            if hard_failures < bounds.HARD_FAILURES_BEFORE_FALLBACK:
                continue  # one same-model retry first — then it is "repeated"
            swapped = fallback()
            if swapped is None:
                raise
            backend, model = swapped
            records.append(
                LadderRecord(
                    condition="repeated hard failure",
                    action=f"failover: fell back after {exc!r}",
                    model_before=turn.model,
                    model_after=model,
                )
            )
            turn.backend = backend
            turn.model = model
            fell_back = True


def _refuse_calls(turn: Turn, calls: tuple[ToolCall, ...], message: str) -> None:
    """Give undispatched calls an error result so the history stays well-formed."""
    for call in calls:
        turn.add_tool_result(call.id, message)


def _extracts_nothing(response: Any) -> bool:
    """SPEC.md §3 (1b-9): a reply the loop can do nothing with.

    Two faces of the same failure: a ``tool_calls`` finish carrying no calls
    would re-send with nothing appended — a silent burn loop — and a blank
    terminal reply would present as a completed step, which is Aider's empty
    patch wearing this loop's modality.
    """
    if response.finish_reason == "tool_calls":
        return not response.tool_calls
    return not (response.text or "").strip() and not response.tool_calls


def run_step(
    payload: StepPayload,
    backend: Backend,
    root: Path,
    *,
    model: str,
    max_tool_calls: int = bounds.MAX_TOOL_CALLS_PER_STEP,
    max_requeries: int = bounds.MAX_REQUERIES_PER_STEP,
    max_transport_retries: int = bounds.MAX_TRANSPORT_RETRIES,
    sleep: Callable[[float], None] = time.sleep,
    rotate: Callable[[], Backend | None] | None = None,
    fallback: Callable[[], tuple[Backend, str] | None] | None = None,
) -> StepResult:
    """One fresh session: payload in, final text out, bounds enforced (#14).

    The ``Turn`` is constructed here and never escapes, so nothing a step
    reads can outlive it. Tool availability comes from the step name alone.

    Two per-step bounds share one exit: on the 26th tool call, or the garbage
    call after the 3rd requery, the step **autosubmits** — undispatched calls
    get error results, the model is told the budget is gone and asked for its
    final note without tools, and that reply's text is returned regardless of
    its finish_reason. A step ends with an answer, never a crash, because
    "the model produced garbage" must not present as "the task failed".

    One exception to that rule (SPEC.md §3, 1b-9): a reply with zero
    extractable actions — a ``tool_calls`` finish with no calls, or a blank
    terminal reply — is requeried once naming the expected form (a one-shot
    flag gates this, though the requery still counts toward ``requeries``);
    a second empty raises ``EmptyExtraction`` carrying the truncated raw
    response, for the caller to record. Silence must never present as a
    completed step. Autosubmit's final reply is exempt: it is terminal by
    design — a budget-exhausted last word, not an extraction.
    """
    # `STEP_TOOLS` names every step a payload can be assembled for
    # (`payload.ALL_STEPS`), so a step added there and not here is a KeyError
    # on its first run rather than a session quietly holding no tools.
    tools = STEP_TOOLS[payload.step]
    allowed = frozenset(tool["name"] for tool in tools)
    turn = Turn(backend=backend, model=model, tools=list(tools) or None)
    turn.add_user(payload.render())
    tool_calls = requeries = transport_retries = 0
    ladder: list[LadderRecord] = []

    def send() -> Any:
        nonlocal transport_retries
        response, retries, records = _send_on_ladder(
            turn,
            max_retries=max_transport_retries,
            sleep=sleep,
            rotate=rotate,
            fallback=fallback,
        )
        transport_retries += retries
        ladder.extend(records)
        return response

    def finish(response: Any, *, autosubmitted: bool = False) -> StepResult:
        return StepResult(
            text=response.text,
            tool_calls=tool_calls,
            requeries=requeries,
            transport_retries=transport_retries,
            usages=tuple(turn.usages),
            ladder=tuple(ladder),
            step=payload.step,
            model_requested=model,
            autosubmitted=autosubmitted,
        )

    def autosubmit(reason: str) -> StepResult:
        turn.add_user(
            f"{reason}. No further tool calls will be dispatched. Reply now "
            "with your final plain-text note for the next step."
        )
        return finish(send(), autosubmitted=True)

    response = send()
    empty_requeried = False
    while True:
        if _extracts_nothing(response):
            if empty_requeried:
                raise EmptyExtraction(repr(response)[:500])
            empty_requeried = True
            requeries += 1
            turn.add_user(
                "error: your reply contained no extractable action — no tool"
                " calls and no text. Reply either with well-formed tool calls"
                " or with a non-empty plain-text note for the next step."
            )
            response = send()
            continue
        if response.finish_reason != "tool_calls":
            return finish(response)
        calls = response.tool_calls
        for index, call in enumerate(calls):
            if tool_calls >= max_tool_calls:
                _refuse_calls(
                    turn, calls[index:], "error: the step's tool budget is exhausted"
                )
                return autosubmit(
                    f"This step's tool budget ({max_tool_calls} calls) is exhausted"
                )
            tool_calls += 1
            try:
                result = _dispatch_tool(
                    Path(root),
                    allowed,
                    call,
                    write_scope=payload.pinned.part_scope or None,
                )
            except (UnknownTool, KeyError, TypeError) as exc:
                # Model garbage — unknown/disallowed tool or malformed
                # arguments. PathEscapesRoot is deliberately NOT here.
                garbage = f"error: bad tool call {call.name!r}: {exc!r}"
                if requeries >= max_requeries:
                    _refuse_calls(turn, calls[index:], garbage)
                    return autosubmit(
                        f"The requery limit ({max_requeries}) is exhausted"
                    )
                requeries += 1
                result = f"{garbage}; fix the call and retry"
            turn.add_tool_result(call.id, result)
        response = send()
