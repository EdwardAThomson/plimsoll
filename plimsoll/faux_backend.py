"""Deterministic fake model for tool-use tests (SPEC.md section 10).

Scripted responses, no network, no key, no randomness, no clock reads.
Shapes mirror the section-12 seam (Response: text, tool_calls, finish_reason,
usage; Usage: prompt_tokens, completion_tokens, cost_usd, model) so the item-5
agent layer can adapt this backend without a rewrite.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


class FauxScriptExhausted(Exception):
    """Raised when the backend is called past the end of its script."""


@dataclass(frozen=True)
class FauxToolCall:
    id: str
    name: str
    arguments: dict[str, Any]


@dataclass(frozen=True)
class FauxUsage:
    prompt_tokens: int
    completion_tokens: int
    cost_usd: float | None
    model: str
    unpriced_model: bool = False


@dataclass(frozen=True)
class FauxResponse:
    text: str
    tool_calls: tuple[FauxToolCall, ...]
    finish_reason: str  # "stop" | "tool_calls"
    usage: FauxUsage


def _usage(
    model: str,
    prompt_tokens: int,
    completion_tokens: int,
    cost_usd: float | None,
    unpriced_model: bool,
) -> FauxUsage:
    return FauxUsage(
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        cost_usd=cost_usd,
        model=model,
        unpriced_model=unpriced_model,
    )


def text_response(
    text: str,
    *,
    model: str = "faux-1",
    prompt_tokens: int = 10,
    completion_tokens: int = 5,
    cost_usd: float | None = 0.0,
    unpriced_model: bool = False,
) -> FauxResponse:
    """Script a plain text reply (finish_reason "stop")."""
    return FauxResponse(
        text=text,
        tool_calls=(),
        finish_reason="stop",
        usage=_usage(model, prompt_tokens, completion_tokens, cost_usd, unpriced_model),
    )


def tool_call_response(
    calls: list[tuple[str, dict[str, Any]]],
    *,
    text: str = "",
    model: str = "faux-1",
    prompt_tokens: int = 10,
    completion_tokens: int = 5,
    cost_usd: float | None = 0.0,
    unpriced_model: bool = False,
) -> FauxResponse:
    """Script a tool-call reply from (name, arguments) pairs.

    Tool-call ids are derived from position, so identical scripts produce
    identical responses.
    """
    if not calls:
        raise ValueError(
            "tool_call_response needs at least one call; use text_response for a plain reply"
        )
    tool_calls = tuple(
        FauxToolCall(id=f"faux-call-{i}", name=name, arguments=arguments)
        for i, (name, arguments) in enumerate(calls)
    )
    return FauxResponse(
        text=text,
        tool_calls=tool_calls,
        finish_reason="tool_calls",
        usage=_usage(model, prompt_tokens, completion_tokens, cost_usd, unpriced_model),
    )


@dataclass
class FauxBackend:
    """Returns its scripted responses strictly in order and records each call.

    Calling past the end of the script raises FauxScriptExhausted — a loud
    deterministic failure, never a silent empty reply.
    """

    script: list[FauxResponse]
    model: str = "faux-1"
    calls: list[dict[str, Any]] = field(default_factory=list)

    def with_model(self, model: str) -> FauxBackend:
        """A view of this backend under another model name (`turn.backend_for_model`).

        Shares the script *and* the call log by reference, deliberately: a
        tiered run alternates between two views of one scripted backend, and a
        copy with its own log would restart the script at response one every
        time the tier changed. Determinism here is the whole value of this
        class, so the shared list is the correct object, not an oversight.
        """
        return FauxBackend(script=self.script, model=model, calls=self.calls)

    def complete(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
    ) -> FauxResponse:
        index = len(self.calls)
        if index >= len(self.script):
            raise FauxScriptExhausted(
                f"faux script has {len(self.script)} response(s); call #{index + 1} has no reply"
            )
        self.calls.append({"messages": messages, "tools": tools})
        return self.script[index]
