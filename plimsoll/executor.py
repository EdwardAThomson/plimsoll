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
import subprocess
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

from plimsoll import bounds, footprint, loop, routes, safety, step_tools
from plimsoll.loop import StepPayload, StepResult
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


# A delegate step is a whole agent session, not one API turn — it plans,
# edits and runs tools before answering. An hour is the "something is wedged"
# line, not a latency expectation.
DELEGATE_STEP_TIMEOUT_S = 3600.0


@dataclass(frozen=True)
class DelegateExecutor:
    """``claude -p`` behind the seam: the delegate owns the tool loop (§16).

    One ``run_step`` is one ``claude -p`` invocation in the worktree — prompt
    on stdin, ``--output-format json`` parsed *here*, never through
    ``llm_backends.claude_cli_interface``, whose ``_parse_json_result``
    returns a bare string and drops the ``usage`` and ``total_cost_usd`` this
    class exists to keep (SPEC.md §16: usage must be parsed, not inherited).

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

    Failure is an answer, never a crash: a non-zero exit, a timeout, a
    missing binary or unparseable JSON returns a ``StepResult`` that records
    the failure and carries no usage. The harness-side verify — which runs
    outside the delegate regardless (§16 P1) — then fails, and
    ``queue.record_failure`` moves the item through the state machine,
    parked by the breaker if it repeats.
    """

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

    def model_for(self, step: str) -> str:
        """The model this step runs on: the tier if one is set, else the run's."""
        return self.step_models.get(step) or self.model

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
            "json",
            "--permission-mode",
            "bypassPermissions",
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
        # created here rather than inside `run_watched` so that what it saw
        # survives every way out of the call below, including the timeout: a
        # step that ran for an hour and was killed is the most memory-hungry
        # step a run has, and discarding its footprint because it failed would
        # leave the distribution describing only the steps that were cheap
        # enough to finish. See `plimsoll/footprint.py` on why the root is
        # `Popen.pid` and not something found by scanning `/proc`.
        sampler = footprint.TreeSampler()
        try:
            proc = footprint.run_watched(
                argv,
                sampler=sampler,
                cwd=worktree,
                input=payload.render(),
                env=safety.delegate_env(),
                timeout=self.timeout,
            )
        except subprocess.TimeoutExpired:
            return self._failure(
                f"timed out after {self.timeout:g}s", payload.step, sampler.result
            )
        except OSError as exc:
            return self._failure(
                f"could not start {self.claude_bin!r}: {exc}", payload.step
            )
        watched = sampler.result
        if proc.returncode != 0:
            detail = (proc.stderr or proc.stdout).strip()
            return self._failure(
                f"exited {proc.returncode}: {detail[:1000]}", payload.step, watched
            )
        try:
            report = json.loads(proc.stdout)
        except json.JSONDecodeError as exc:
            return self._failure(
                f"output was not JSON ({exc}): {proc.stdout[:1000]!r}",
                payload.step,
                watched,
            )
        text = report.get("result") if isinstance(report, dict) else None
        if not isinstance(text, str):
            return self._failure(
                f"JSON carries no 'result': {proc.stdout[:1000]!r}",
                payload.step,
                watched,
            )
        session_id = report.get("session_id")
        if isinstance(session_id, str) and session_id:
            self.sessions[item_id] = session_id
        return StepResult(
            text=text,
            # num_turns is the closest available analogue to the harness's
            # tool-call count; the real per-step bounds are conceded (§16).
            tool_calls=int(report.get("num_turns") or 0),
            requeries=0,
            transport_retries=0,
            usages=(self._usage(report),),
            step=payload.step,
            model_requested=self.model_for(payload.step),
            footprint=watched,
        )

    @staticmethod
    def _usage(report: dict[str, Any]) -> Usage:
        raw = report.get("usage") or {}
        prompt = sum(
            int(raw.get(key) or 0)
            for key in (
                "input_tokens",
                "cache_creation_input_tokens",
                "cache_read_input_tokens",
            )
        )
        # ``modelUsage`` is keyed by model and often carries more than one:
        # the delegate bills internal work (titles, small subagents) to a
        # cheaper model alongside the one doing the task. Taking the first key
        # reports whichever the CLI happened to insert first — it reported
        # haiku for an opus run. Attribute the step to the model that produced
        # the most output.
        by_model: dict[str, Any] = report.get("modelUsage") or {}
        model = max(
            by_model,
            key=lambda name: int((by_model[name] or {}).get("outputTokens") or 0),
            default="claude-delegate",
        )
        # A report with no total_cost_usd is unmetered (subscription): the
        # attempt's cost stays NULL per SCHEMA.md, never a fabricated $0. An
        # explicit 0.0 from the delegate is a reported figure and is kept.
        raw_cost = report.get("total_cost_usd")
        return Usage(
            prompt_tokens=prompt,
            completion_tokens=int(raw.get("output_tokens") or 0),
            cost_usd=float(raw_cost) if raw_cost is not None else None,
            model=model,
        )

    @staticmethod
    def _failure(
        reason: str, step: str = "", watched: footprint.Footprint | None = None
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
            usages=(),
            step=step,
            footprint=watched,
        )
