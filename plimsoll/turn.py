"""Turn / Response / Usage seam — the agent layer above transport (SPEC.md §12).

Transport stays `~/Projects/llm-backends`' problem; this module owns what it
verifiably does not do: multi-turn message history, tool schemas, `tool_calls`,
`finish_reason`, and per-call usage. Deliberately no `llm_backends` import
here — the live adapter is core-plan item 6's deliverable, and §12's
two-implementation seam (faux + live behind one Protocol) is the point.

`Backend` is a structural Protocol, so `FauxBackend` conforms as-is. `Turn`
normalizes whatever Response-shaped object a backend returns into this
module's canonical frozen types, so callers never hold backend-private classes.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol


class TransientBackendError(Exception):
    """Rate limit / transient 5xx — the retryable class of SPEC.md §4's ladder.

    A backend (or its adapter) raises this for conditions where the correct
    response is "back off and retry, **not** an item attempt". ``loop.run_step``
    catches it around ``send()`` with bounded backoff; anything else a backend
    raises is a real failure and propagates. The live adapter maps provider
    rate-limit/5xx errors onto this; the faux backend never raises it.
    """


class RateLimited(TransientBackendError):
    """The 429 flavor, kept distinct so ``progress`` can name it (§4)."""


class ContextOverflow(Exception):
    """The prompt exceeds the model's window — §4 ladder rung 2.

    Deliberately NOT a ``TransientBackendError``: waiting cannot heal a
    deterministic overflow, so rung 1's backoff would burn its whole retry
    budget re-sending the same too-large prompt. The ladder's answer is to
    condense the history (preserving §4's pinned set) and retry exactly once.
    """


class AuthFailure(Exception):
    """The credential was rejected — §4 ladder rung 3.

    Also not transient: a 401/403 does not clear by waiting. The ladder's
    answer is to rotate to another credential; with none left, the item is
    parked ``blocked`` with the reason (SPEC.md §4), never silently retried.
    """


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]


@dataclass(frozen=True)
class Usage:
    prompt_tokens: int
    completion_tokens: int
    # None means the backend did not report a cost — an unmetered CLI path, or
    # a metering backend whose price table misses this model. Never invent a
    # number here: NULL is honest, 0.0 is a lie (SPEC.md §12, core-plan 1b-15).
    cost_usd: float | None
    model: str
    # Set only by a *metering* backend whose price lookup missed — the signal
    # that distinguishes "this backend never meters" (cost_usd None, normal)
    # from "this backend meters but does not know this model" (None + event).
    unpriced_model: bool = False


@dataclass(frozen=True)
class Response:
    text: str
    tool_calls: tuple[ToolCall, ...]
    finish_reason: str  # "stop" | "tool_calls"
    usage: Usage


class Backend(Protocol):
    def complete(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
    ) -> Any: ...


def _normalize(raw: Any) -> Response:
    """Coerce any Response-shaped backend reply into canonical seam types."""
    usage = raw.usage
    return Response(
        text=raw.text,
        tool_calls=tuple(
            ToolCall(id=call.id, name=call.name, arguments=dict(call.arguments))
            for call in raw.tool_calls
        ),
        finish_reason=raw.finish_reason,
        usage=Usage(
            prompt_tokens=usage.prompt_tokens,
            completion_tokens=usage.completion_tokens,
            cost_usd=usage.cost_usd,
            model=usage.model,
            # Backends predating the marker (any Usage-shaped reply) default
            # to False: absence of the field means "not a metering miss".
            unpriced_model=getattr(usage, "unpriced_model", False),
        ),
    )


def _serialize_tool_calls(tool_calls: tuple[ToolCall, ...]) -> list[dict[str, Any]]:
    return [
        # Copy arguments so the history message and the returned Response
        # never share a mutable dict.
        {"id": call.id, "name": call.name, "arguments": dict(call.arguments)}
        for call in tool_calls
    ]


@dataclass
class Turn:
    """One conversation with a backend: history, tool schemas, model, usage.

    `send()` completes over the current history and appends the assistant
    reply (tool calls serialized) so the next send — after
    `add_tool_result` — sees the full call → observe loop in `messages`.
    Usage from every send accumulates in `usages`; upstream cost aggregation
    is a sum, not a re-derivation.
    """

    backend: Backend
    model: str
    messages: list[dict[str, Any]] = field(default_factory=list)
    tools: list[dict[str, Any]] | None = None
    usages: list[Usage] = field(default_factory=list)

    def add_user(self, text: str) -> None:
        self.messages.append({"role": "user", "content": text})

    def add_tool_result(self, tool_call_id: str, content: str) -> None:
        self.messages.append(
            {"role": "tool", "tool_call_id": tool_call_id, "content": content}
        )

    def send(self) -> Response:
        # Snapshot: the backend must not observe history appended after the
        # call (FauxBackend records the list it was handed by reference).
        response = _normalize(self.backend.complete(list(self.messages), self.tools))
        assistant: dict[str, Any] = {"role": "assistant", "content": response.text}
        if response.tool_calls:
            assistant["tool_calls"] = _serialize_tool_calls(response.tool_calls)
        self.messages.append(assistant)
        self.usages.append(response.usage)
        return response
