"""The Executor seam: who owns the tool loop at the EXECUTE boundary (SPEC.md §16).

``Backend.complete(messages, tools) -> Response`` asks *"give me the next
assistant turn, including tool calls I will execute."* A CLI delegate does not
answer that question — it executes the tools itself and reports what happened.
So the seam between "the harness drives the model" and "something else does"
sits one level above the transport: an ``Executor`` is handed an item, a
worktree and a step payload and returns the finished ``StepResult``, however
the tool loop inside was owned.

Two implementations are planned by ``core-plan-1b.md``:

- ``LoopExecutor`` (here): the harness owns the loop via ``Turn`` over a
  ``Backend`` — the 1a path, wrapped verbatim. ``Turn``, ``Backend``,
  ``FauxBackend`` and ``LiveBackend`` are unchanged and remain the reference
  implementation; ``loop.run_step`` does not move.
- ``DelegateExecutor`` (1b-2): ``claude -p`` owns the loop on a subscription.

Everything above this seam — receipts, the item queue, sticky blocks, the
failure counter, per-item commits, the event stream, lifecycle — is
executor-agnostic and never learns which one ran.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol, runtime_checkable

from build_harness import bounds, loop
from build_harness.loop import StepPayload, StepResult
from build_harness.turn import Backend

__all__ = ["Executor", "LoopExecutor"]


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

    def run_step(
        self, item_id: str, worktree: Path, payload: StepPayload
    ) -> StepResult:
        # item_id is part of the seam, not of this path: the harness-owned
        # loop is fresh per step and scopes nothing per item.
        return loop.run_step(
            payload,
            self.backend,
            worktree,
            model=self.model,
            max_tool_calls=self.max_tool_calls,
            max_requeries=self.max_requeries,
            max_transport_retries=self.max_transport_retries,
            sleep=self.sleep,
        )
