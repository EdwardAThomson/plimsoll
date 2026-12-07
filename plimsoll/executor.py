"""The Executor seam: who owns the tool loop at the EXECUTE boundary (SPEC.md §16).

``Backend.complete(messages, tools) -> Response`` asks *"give me the next
assistant turn, including tool calls I will execute."* A CLI delegate does not
answer that question — it executes the tools itself and reports what happened.
So the seam between "the harness drives the model" and "something else does"
sits one level above the transport: an ``Executor`` is handed an item, a
worktree and a step payload and returns the finished ``StepResult``, however
the tool loop inside was owned.

Two implementations:

- ``LoopExecutor``: the harness owns the loop via ``Turn`` over a
  ``Backend`` — the 1a path, wrapped verbatim. ``Turn``, ``Backend``,
  ``FauxBackend`` and ``LiveBackend`` are unchanged and remain the reference
  implementation; ``loop.run_step`` does not move.
- ``DelegateExecutor``: ``claude -p`` owns the loop on a subscription.

Everything above this seam — receipts, the item queue, sticky blocks, the
failure counter, per-item commits, the event stream, lifecycle — is
executor-agnostic and never learns which one ran.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol, runtime_checkable

from plimsoll import bounds, footprint, loop, routes, safety, step_tools, supervise
from plimsoll.loop import StepPayload, StepResult
from plimsoll.step import StepStop
from plimsoll.turn import Backend, Usage, backend_for_model

__all__ = [
    "API_KEY_ENV_VARS",
    "DelegateExecutor",
    "Executor",
    "LoopExecutor",
    "select_executor",
]

# What "an API key or OpenRouter route is configured" means (core-plan-1b
# 1b-5): the variables llm-backends' Anthropic adapter honors — canonical and
# legacy — plus the OpenRouter route. A key that is set but empty is not
# configured; nothing else (model names, base URLs) counts as a route.
#
# Derived from the route declarations rather than restated, so a route added
# with a new credential cannot be one the selector fails to notice. The order
# is `routes._SELECTION_ORDER`'s, which is the order preference is applied in.
API_KEY_ENV_VARS = tuple(
    key
    for route_id in ("api", "openrouter", "claude-cli", "codex-cli")
    for key in routes.ROUTES[route_id].key_env
)


def select_executor(env: Mapping[str, str]) -> str:
    """``'loop'`` when an API route is configured, ``'delegate'`` otherwise.

    The default executor is a fact about the environment: with a key, the
    harness can drive the loop itself and keeps every 1a guarantee; without
    one, ``claude -p`` on a subscription is the only route that can pay for
    tokens, so the delegate is the honest default rather than a guaranteed
    transport failure. Pure over ``env`` — callers pass ``os.environ`` (or a
    test mapping); this never reads the process environment itself.

    Now a projection of `routes.select`, which answers the finer question this
    one cannot: *which* route, not merely which side owns the loop. Kept
    because ``--executor`` is still an operator-facing flag and this is exactly
    what it means. `routes.select` is where the ordering lives, and where the
    OpenRouter case is answered honestly: before the registry, a box with only
    ``OPENROUTER_API_KEY`` set chose ``loop``, and the loop then built an
    *Anthropic* `LiveBackend` for which it had no credential.
    """
    return routes.select(env).executor_kind


@runtime_checkable
class Executor(Protocol):
    """One step of one item, executed to completion.

    ``item_id`` identifies the item the step belongs to — a delegate scopes
    its session per item (SPEC.md §16: per-*item* freshness survives
    delegation), so the boundary must carry it even though the harness-owned
    loop, fresh per step, has no use for it. ``worktree`` is the tree the
    step may touch; ``payload`` is everything the step's session will see.
    """

    def run_step(
        self, item_id: str, worktree: Path, payload: StepPayload
    ) -> StepResult:
        """Run one step; return its result. A step ends with an answer, never a crash."""
        ...


@dataclass(frozen=True)
class LoopExecutor:
    """The 1a path behind the seam: ``loop.run_step``, forwarded verbatim.

    Holds exactly what ``run_item`` used to pass to ``run_step`` directly —
    backend, model, per-step bounds, sleep — and adds no logic of its own, so
    a run through it is indistinguishable from a run before the seam existed
    (the ``test_executor_protocol.py`` byte-identity assertion).
    """

    backend: Backend
    model: str
    max_tool_calls: int = bounds.MAX_TOOL_CALLS_PER_STEP
    max_requeries: int = bounds.MAX_REQUERIES_PER_STEP
    max_transport_retries: int = bounds.MAX_TRANSPORT_RETRIES
    sleep: Callable[[float], None] = field(default=time.sleep)
    # §4 ladder rungs 3 and 4 (1b-14), LoopExecutor-only — the delegate owns
    # its own transport. ``rotate`` yields the next credential's backend (or
    # ``None``: exhausted); ``fallback`` yields the (backend, model) to fall
    # back to after repeated hard failure (or ``None``: no fallback
    # configured). Both default None: behaviour identical to before 1b-14.
    rotate: Callable[[], Backend | None] | None = None
    fallback: Callable[[], tuple[Backend, str] | None] | None = None
    # Per-step model overrides (`tiering.py`). Empty (the default) means
    # every step uses ``model``, byte-identically to before tiering existed.
    step_models: Mapping[str, str] = field(default_factory=dict)

    def model_for(self, step: str) -> str:
        """The model this step runs on: the tier if one is set, else the run's."""
        return self.step_models.get(step) or self.model

    def run_step(
        self, item_id: str, worktree: Path, payload: StepPayload
    ) -> StepResult:
        # item_id is part of the seam, not of this path: the harness-owned
        # loop is fresh per step and scopes nothing per item.
        # ``None`` where this step has no tier, so an untiered run asks the
        # backend for nothing and takes the pre-tiering path exactly:
        # `backend_for_model(b, None)` is `b`, and every test double that is a
        # `Backend` and nothing more keeps working.
        tier = self.step_models.get(payload.step)
        return loop.run_step(
            payload,
            # `Turn.model` is a record, not an instruction: the backend holds
            # the model it sends. A tier that changed only the former would be
            # a lie in the event stream, so the backend is rebound here.
            backend_for_model(self.backend, tier),
            worktree,
            model=tier or self.model,
            max_tool_calls=self.max_tool_calls,
            max_requeries=self.max_requeries,
            max_transport_retries=self.max_transport_retries,
            sleep=self.sleep,
            rotate=self.rotate,
            fallback=self.fallback,
        )


# A delegate step is a whole agent session, not one API turn: it plans, edits
# and runs tools before answering. This used to be 3600 and to be the
# "something is wedged" line, and on 2026-12-06 it killed two steps of run
# r_21c46b3f3730 that were not wedged at all. Whether a step is wedged is now
# read off its stream (`plimsoll/supervise.py`, which holds every threshold),
# and this is only the far wall-clock backstop behind that. The name is kept
# because `lifecycle.DELEGATE_CLAIM_TTL_S` and
# `progress.DELEGATE_HEARTBEAT_TTL_S` are derived from it: a claim must
# outlive the longest step that can still be legitimately running.
DELEGATE_STEP_TIMEOUT_S = supervise.STEP_BACKSTOP_S


@dataclass(frozen=True)
class DelegateExecutor:
    """``claude -p`` behind the seam: the delegate owns the tool loop (§16).

    One ``run_step`` is one ``claude -p`` invocation in the worktree — prompt
    on stdin, its output parsed *here*, never through
    ``llm_backends.claude_cli_interface``, whose ``_parse_json_result``
    returns a bare string and drops the ``usage`` and ``total_cost_usd`` this
    class exists to keep (SPEC.md §16: usage must be parsed, not inherited).

    **The output is a stream, read as it arrives** (2026-12-06;
    ``--output-format stream-json``, where it was ``json``). The single report
    the json format prints at exit is the stream's last ``result`` event, so
    nothing a finished step reported is lost by the change, and three things
    are gained that the blob could not give: what a step had spent when it was
    cut off, whether it is doing anything, and which tool call it is inside.
    `plimsoll/supervise.py` owns the reading and the judgement; what the
    stream actually carries is on record in
    ``notes/claude-stream-json-spike-2026-12-06.md``.

    **A step is supervised by liveness, not by a wall clock.** ``timeout`` is
    still a field and is now only the far backstop. `supervise.Limits` holds
    the lines that matter: when a quiet stream or one long tool call raises an
    alert (the step keeps running), and how long with no progress at all
    before the step is stopped. A stopped step returns a `StepResult` whose
    ``stopped`` says so and whose usage is what the stream had shown, marked
    partial.

    Session scoping, and why the seam carries ``item_id``: the *work phase*
    steps of one attempt share one delegate session (PREPARE's ``session_id`` is
    captured; EXECUTE passes ``--resume``), and PREPARE always starts fresh, so
    a new item, or a retry whose worktree was just reset to the last commit,
    never resumes a stale session. Per-*step* freshness is conceded for those
    two (§16); per-item freshness survives.

    **COMMIT is not one of them, and that is measured rather than tidy.** It
    starts a fresh session on every route and at every model tier, because
    re-establishing the accumulated transcript of an item's work cost more than
    everything else that step did put together: 37% of one run's entire bill
    for 1.8% of its output, and about half of that was the resume rather than
    the model. `step_tools.CONTINUES_SESSION` holds the declaration, the
    numbers and the argument, and both delegate routes read it there, so this
    is a fact about a step rather than a fact about this class. What COMMIT
    loses with the transcript it is handed as data instead: `loop._land_phase`
    puts EXECUTE's closing note in the carry, beside the diff stat and the
    verify outcome that were already there.

    Failure is an answer, never a crash: a non-zero exit, a stop, a missing
    binary or output with no result in it returns a ``StepResult`` that
    records the failure. The harness-side verify (which runs outside the
    delegate regardless, §16 P1) then judges what is on disk, and
    ``queue.record_failure`` moves the item through the state machine,
    parked by the breaker if it repeats. A non-zero exit still carries no
    usage, which `tests/test_delegate_executor.py` pins; a stop and a stream
    that ended without a result carry what was seen.

    **Whatever a step started is dead before it returns**, on every one of
    those endings (`supervise.reap_tree`), so nothing an agent left running
    is still writing to the tree when the verify reads it.
    """

    # Read by `loop.run_item` to decide what the step prompt says: an executor
    # that owns its own tool loop is told how to bound its commands and where
    # to keep its progress note (`payload.PinnedContext.owns_tool_loop`). Not
    # a dataclass field (no annotation), so it is a fact about the class.
    owns_tool_loop = True

    claude_bin: str = "claude"
    # Passed as ``--model``. Without it the delegate silently inherits whatever
    # the CLI is configured to (haiku on the box this was built on), so a run's
    # model was neither chosen nor recorded. An alias rather than a pinned id:
    # the CLI resolves it against whatever the subscription actually grants.
    model: str = "opus"
    timeout: float = DELEGATE_STEP_TIMEOUT_S
    # Per-step model overrides (`tiering.py`). Empty means every step uses
    # ``model``, which is the behaviour before tiering existed. The CLI takes
    # the model per invocation, so a delegate needs no rebinding: the tier is
    # simply a different ``--model`` on that step's argv.
    step_models: Mapping[str, str] = field(default_factory=dict)
    # item_id -> the delegate session to resume; mutated in place (a frozen
    # dataclass pins the binding, not the dict's contents).
    sessions: dict[str, str] = field(default_factory=dict)
    # The liveness thresholds. ``None`` is `supervise.Limits()` with
    # ``timeout`` as its backstop, which is what every run uses; a test hands
    # in small ones.
    limits: supervise.Limits | None = None
    # item_id -> who to tell when that item's step raises a liveness signal.
    # Mutated in place like ``sessions``, and for a related reason: the seam
    # (`Executor.run_step`) carries an item, a tree and a payload, and this
    # executor has no database connection to write an event with. The caller
    # that does (`loop._run_step`) registers a callable here for the length of
    # one step. Called on the thread that called ``run_step``.
    monitors: dict[str, Callable[[supervise.Liveness], None]] = field(
        default_factory=dict
    )

    def model_for(self, step: str) -> str:
        """The model this step runs on: the tier if one is set, else the run's."""
        return self.step_models.get(step) or self.model

    def _limits(self) -> supervise.Limits:
        if self.limits is not None:
            return self.limits
        return supervise.Limits(backstop_s=self.timeout)

    def run_step(
        self, item_id: str, worktree: Path, payload: StepPayload
    ) -> StepResult:
        if payload.step == "PREPARE":
            # Every attempt begins at PREPARE: resume only within an attempt,
            # never across attempts or items.
            self.sessions.pop(item_id, None)
        # A headless -p run has no user to grant tool permissions, and the
        # delegate owns the tool loop wholesale (§16) — so the permission
        # gate is conceded along with it. The walls that remain are the
        # worktree, delegate_env, and the harness-side verify. Without this
        # the delegate cannot edit a single file (found by smoke_delegate).
        argv = [
            self.claude_bin,
            "-p",
            "--output-format",
            "stream-json",
            "--permission-mode",
            "bypassPermissions",
            # Print mode refuses stream-json without it.
            "--verbose",
            # Two things the stream lacks without this, both measured in the
            # spike: a message's final token count (an ``assistant`` event
            # repeats the count from when the message began), and any sign of
            # life while one long message is being generated.
            "--include-partial-messages",
            "--model",
            self.model_for(payload.step),
        ]
        # The one thing the per-step tool table says that survives the crossing
        # into the CLI's vocabulary: a step declaring no tools gets none
        # (`step_tools.delegate_tool_argv`, which carries the whole argument).
        # This is a tool *set*, not a permission rule, so the bypass above does
        # not reach past it. Until this line the table two modules away was
        # consulted only by the harness-owned loop, and COMMIT (the step
        # `loop._land_phase` runs in the run root, after the receipt gate has
        # passed) arrived here holding every tool the CLI has.
        argv += step_tools.delegate_tool_argv(payload.step)
        # Asked, not assumed: the step decides whether the id this executor is
        # holding is one it may continue (`step_tools.session_to_resume`).
        # COMMIT's answer is no on every route, and it is the step whose resume
        # was the expensive one.
        session = step_tools.session_to_resume(
            payload.step, self.sessions.get(item_id)
        )
        if session is not None:
            argv += ["--resume", session]
        # The one place in this harness that forks a worker, and therefore the
        # only place with the root a footprint sampler needs. `sampler` is
        # created here rather than inside `run_supervised` so that what it saw
        # survives every way out of the call below, including a stop: a step
        # that ran for hours and was stopped is the most memory-hungry step a
        # run has, and discarding its footprint because it failed would leave
        # the distribution describing only the steps that were cheap enough to
        # finish. See `plimsoll/footprint.py` on why the root is `Popen.pid`
        # and not something found by scanning `/proc`.
        sampler = footprint.TreeSampler()
        try:
            done = supervise.run_supervised(
                argv,
                sampler=sampler,
                cwd=worktree,
                input=payload.render(),
                env=safety.delegate_env(),
                limits=self._limits(),
                on_liveness=self.monitors.get(item_id),
            )
        except OSError as exc:
            return self._failure(
                f"could not start {self.claude_bin!r}: {exc}", payload.step
            )
        watched = sampler.result
        state = done.state
        if done.stop is not None:
            return self._stopped(item_id, payload.step, done, watched)
        if done.returncode != 0:
            detail = (done.stderr or done.stdout).strip()
            return self._failure(
                f"exited {done.returncode}: {detail[:1000]}",
                payload.step,
                watched,
                reaped=done.reaped,
            )
        if not state.results:
            # No ``result`` event. Before calling that a failure, the one
            # other shape a report has ever had: a single JSON object that is
            # the whole of stdout, which is what ``--output-format json``
            # printed and what a CLI that ignored the stream flags would. A
            # one-line object is already taken by `StreamState.feed`; this is
            # the same object spread over several lines.
            try:
                report = json.loads(done.stdout)
            except json.JSONDecodeError as exc:
                if state.events == 0:
                    return self._failure(
                        f"output was not JSON ({exc}): {done.stdout[:1000]!r}",
                        payload.step,
                        watched,
                        reaped=done.reaped,
                    )
                # A stream that stopped without its result, from a process
                # that exited 0. Whatever it cost is on the stream.
                partial = state.usage_so_far()
                return self._failure(
                    f"the stream ended without a result event after"
                    f" {state.events} event(s), the last of type"
                    f" {state.last_type!r}",
                    payload.step,
                    watched,
                    usages=(partial,) if partial else (),
                    reaped=done.reaped,
                )
            if isinstance(report, dict) and isinstance(report.get("result"), str):
                state.results.append(report)
                session = report.get("session_id")
                if isinstance(session, str) and session:
                    state.session_id = session
            else:
                return self._failure(
                    f"JSON carries no 'result': {done.stdout[:1000]!r}",
                    payload.step,
                    watched,
                    reaped=done.reaped,
                )
        text = state.text
        if text is None:
            return self._failure(
                f"JSON carries no 'result': {done.stdout[:1000]!r}",
                payload.step,
                watched,
                reaped=done.reaped,
            )
        if state.session_id:
            self.sessions[item_id] = state.session_id
        usage = state.reported_usage()
        return StepResult(
            text=text,
            # num_turns is the closest available analogue to the harness's
            # tool-call count; the real per-step bounds are conceded (§16).
            tool_calls=state.turns,
            requeries=0,
            transport_retries=0,
            usages=(usage,) if usage else (),
            step=payload.step,
            model_requested=self.model_for(payload.step),
            footprint=watched,
            reaped=done.reaped,
        )

    def _stopped(
        self,
        item_id: str,
        step: str,
        done: supervise.Supervised,
        watched: footprint.Footprint | None,
    ) -> StepResult:
        """The result of a step the harness ended from outside.

        Three things differ from a failure, and each is something run
        ``r_21c46b3f3730`` lacked.

        It says it was stopped (``stopped``), so `attempt.step_done` can emit
        ``step.stopped`` and the item's move to ``verifying`` can stop
        claiming the step finished.

        It carries usage. What the CLI totalled, if the stop came after a
        ``result`` (a session that answered and then never exited); otherwise
        what the stream had shown message by message, marked partial. Nothing
        at all only when the step was stopped before its first reply, and
        that is recorded as NULL.

        It keeps the session. The id is on the stream's first line, so a
        stopped PREPARE's session is the one EXECUTE resumes
        (`step_tools.session_to_resume`), and the reading PREPARE did is not
        thrown away with the step. The spike resumed a session that had been
        SIGKILLed mid tool call and it answered with its full history
        (capture s7). Across *attempts* nothing is resumed, here or anywhere:
        PREPARE drops the id, and `docs/LATER.md` says what continuing would
        take.
        """
        stop = done.stop
        assert stop is not None
        state = done.state
        if state.session_id:
            self.sessions[item_id] = state.session_id
        usage = state.reported_usage() or state.usage_so_far()
        answered = state.text
        text = (
            f"delegate step stopped by the harness: {stop.reason}. This is the"
            " harness's account, not a note from the step: the session was"
            " ended from outside and did not finish."
        )
        if answered:
            # It had already answered and then would not exit. The answer is
            # the agent's and is passed on as such; the stop is still a stop.
            text = (
                f"{answered}\n\n[harness: this step answered and then its"
                f" process did not exit; it was stopped. {stop.reason}]"
            )
        return StepResult(
            text=text,
            tool_calls=state.turns or state.tool_calls,
            requeries=0,
            transport_retries=0,
            usages=(usage,) if usage else (),
            step=step,
            model_requested=self.model_for(step),
            footprint=watched,
            stopped=StepStop(
                kind=stop.kind,
                reason=stop.reason,
                quiet_s=int(stop.quiet_s),
                elapsed_s=int(stop.elapsed_s),
                tool=(
                    {"name": stop.tool.name, "input": stop.tool.summary}
                    if stop.tool
                    else None
                ),
            ),
            reaped=done.reaped,
        )

    @staticmethod
    def _usage(report: dict) -> Usage:
        """One CLI report's usage. The rule itself lives with the stream."""
        return supervise.usage_of_results([report])

    @staticmethod
    def _failure(
        reason: str,
        step: str = "",
        watched: footprint.Footprint | None = None,
        *,
        usages: tuple[Usage, ...] = (),
        reaped: int = 0,
    ) -> StepResult:
        """A failed step still reports what it cost while it was failing.

        Every arm that reaches here after the fork carries the footprint; the
        one that does not is the arm where the fork itself failed, and there
        was no tree to watch.
        """
        return StepResult(
            text=f"delegate step failed: {reason}",
            tool_calls=0,
            requeries=0,
            transport_retries=0,
            usages=usages,
            step=step,
            footprint=watched,
            reaped=reaped,
            # A fact beside the sentence in ``text`` (`step.StepResult.failed`):
            # this step produced no answer of its own.
            failed=True,
        )
