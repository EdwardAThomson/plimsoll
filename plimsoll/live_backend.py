"""Live Anthropic backend behind the Turn seam (core-plan item 6, SPEC.md §12).

Transport is `~/Projects/llm-backends`' problem: this module reuses its shared
Anthropic client (`_get_anthropic_client` — key canon via ANTHROPIC_API_KEY /
legacy CLAUDE_API_KEY, retry and timeout hardening) rather than constructing
its own. What llm-backends verifiably does not do — tool schemas, multi-turn
messages, usage — is the harness's gap, so the request/response shaping here
is harness-local and llm-backends is never modified.

Tool schemas are Anthropic-native (`{name, description, input_schema}`); the
adapter passes them through unchanged. Seam messages (turn.py's shapes) are
converted to Anthropic content blocks: assistant `tool_calls` become
`tool_use` blocks, `role: "tool"` messages become `tool_result` user turns.

`finish_reason` maps to the seam's two values ("tool_calls" | "stop"); every
non-tool stop reason, including max_tokens, collapses to "stop" per the seam
contract. `cost_usd` is computed from a per-MTok price table because the API
reports tokens, not dollars — and a model absent from that table yields
``cost_usd=None`` with the ``unpriced_model`` marker set, never a silent zero
(core-plan 1b-15; the §12 hardcoded-price anti-pattern).

Imports of `llm_backends`/`anthropic` are lazy so this module (and the test
suite) imports cleanly on a machine without the SDK or an API key.
"""

from __future__ import annotations

from typing import Any

from plimsoll.turn import (
    AuthFailure,
    ContextOverflow,
    RateLimited,
    Response,
    ToolCall,
    TransientBackendError,
    Usage,
)

# USD per million tokens (input, output). Anthropic first-party rates.
PRICES_PER_MTOK: dict[str, tuple[float, float]] = {
    "claude-haiku-4-5": (1.00, 5.00),
    "claude-sonnet-4-6": (3.00, 15.00),
    "claude-sonnet-5": (3.00, 15.00),
    "claude-opus-4-6": (5.00, 25.00),
    "claude-opus-4-7": (5.00, 25.00),
    "claude-opus-4-8": (5.00, 25.00),
    "claude-opus-5": (5.00, 25.00),
    "claude-fable-5": (10.00, 50.00),
}

# A build loop is intelligence-sensitive; the cheap model was a smoke-test
# default that leaked into the real path. An unpriced model still yields a
# NULL cost and a pricing.unknown_model event (1b-15) rather than a silent
# zero, so this table is a convenience, not a source of truth.
DEFAULT_MODEL = "claude-opus-5"


def _map_error(exc: Exception) -> Exception | None:
    """Classify a provider error into the seam's §4 ladder types, or ``None``.

    Classification only, never retry — llm-backends' client carries its own
    retry hardening, and an adapter that retried on top of it would multiply
    both budgets. Without this mapping the ladder can never fire on the live
    path: the "control that silently does not exist" anti-pattern (§14).

    Anthropic errors carry ``status_code``; an overflow is a 413, or a 400
    whose message names the prompt/context as too long. Anything unrecognized
    returns ``None`` and propagates untouched — rung 4's hard-failure class.
    """
    status = getattr(exc, "status_code", None)
    if status in (401, 403):
        return AuthFailure(str(exc))
    if status == 429:
        return RateLimited(str(exc))
    message = str(exc).lower()
    if status == 413 or "prompt is too long" in message or "context window" in message:
        return ContextOverflow(str(exc))
    if isinstance(status, int) and status >= 500:
        return TransientBackendError(str(exc))
    return None


def _to_anthropic_messages(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Convert seam-shaped history (turn.py) into Anthropic message dicts."""
    out: list[dict[str, Any]] = []
    for msg in messages:
        role = msg["role"]
        if role == "assistant" and msg.get("tool_calls"):
            content: list[dict[str, Any]] = []
            if msg.get("content"):
                content.append({"type": "text", "text": msg["content"]})
            for call in msg["tool_calls"]:
                content.append(
                    {
                        "type": "tool_use",
                        "id": call["id"],
                        "name": call["name"],
                        "input": dict(call["arguments"]),
                    }
                )
            out.append({"role": "assistant", "content": content})
        elif role == "tool":
            out.append(
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "tool_result",
                            "tool_use_id": msg["tool_call_id"],
                            "content": msg["content"],
                        }
                    ],
                }
            )
        else:
            out.append({"role": role, "content": msg["content"]})
    return out


def _cost_usd(model: str, prompt_tokens: int, completion_tokens: int) -> float | None:
    """Per-MTok cost, or ``None`` for a model the table does not know.

    The table covering three models and defaulting the rest to $0 was the
    silent-zero anti-pattern 1b-15 exists to remove: a run on an unlisted
    model must surface as unmetered (NULL + event), never as free.
    """
    prices = PRICES_PER_MTOK.get(model)
    if prices is None:
        return None
    in_price, out_price = prices
    return prompt_tokens * in_price / 1_000_000 + completion_tokens * out_price / 1_000_000


def _response_from(raw: Any, model: str) -> Response:
    """Build a seam Response from an Anthropic Message object."""
    text_parts: list[str] = []
    tool_calls: list[ToolCall] = []
    for block in raw.content:
        if block.type == "text":
            text_parts.append(block.text)
        elif block.type == "tool_use":
            tool_calls.append(ToolCall(id=block.id, name=block.name, arguments=dict(block.input)))
    finish_reason = "tool_calls" if raw.stop_reason == "tool_use" else "stop"
    cost = _cost_usd(model, raw.usage.input_tokens, raw.usage.output_tokens)
    usage = Usage(
        prompt_tokens=raw.usage.input_tokens,
        completion_tokens=raw.usage.output_tokens,
        cost_usd=cost,
        model=model,
        # This backend meters, so a missed lookup is a price-table gap the
        # loop must announce (pricing.unknown_model), not ordinary unmetered.
        unpriced_model=cost is None,
    )
    return Response(
        text="".join(text_parts),
        tool_calls=tuple(tool_calls),
        finish_reason=finish_reason,
        usage=usage,
    )


class LiveBackend:
    """`Backend`-protocol adapter over llm-backends' Anthropic transport."""

    def __init__(self, model: str = DEFAULT_MODEL, max_tokens: int = 1024) -> None:
        self.model = model
        self.max_tokens = max_tokens
        self._client: Any = None

    def with_model(self, model: str) -> LiveBackend:
        """A copy of this backend bound to ``model`` (`turn.backend_for_model`).

        The constructed client is carried over rather than rebuilt: it is per
        credential, not per model, and rebuilding it per step would repeat
        llm-backends' construction (and its retry/timeout hardening) on every
        tiered step for no gain.
        """
        other = LiveBackend(model=model, max_tokens=self.max_tokens)
        other._client = self._client
        return other

    def _get_client(self) -> Any:
        if self._client is None:
            # llm-backends owns client construction: key canon (A6) plus the
            # retry/timeout hardening it applies in _construct_client.
            from llm_backends.multi_provider_llm import _get_anthropic_client

            self._client = _get_anthropic_client()
        return self._client

    def complete(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
    ) -> Response:
        kwargs: dict[str, Any] = {
            "model": self.model,
            "max_tokens": self.max_tokens,
            "messages": _to_anthropic_messages(messages),
        }
        if tools:
            kwargs["tools"] = tools
        try:
            raw = self._get_client().messages.create(**kwargs)
        except Exception as exc:
            mapped = _map_error(exc)
            if mapped is not None:
                raise mapped from exc
            raise
        return _response_from(raw, self.model)
