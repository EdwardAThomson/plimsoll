"""OpenRouter behind the Turn seam: a metered HTTP route, over stdlib urllib.

The route the `Backend` seam exists for. `LiveBackend` reaches Anthropic
through ``~/Projects/llm-backends``' client and `DelegateBackend` reaches a
subscription through a subprocess; this one is neither, and it is the case that
proves the seam carries a *contract* rather than a habit: an HTTP request with
an API key, a JSON body, native tool calls, and dollars that are real.

**stdlib only, and that is a commitment.** ``pyproject.toml`` says
``dependencies = []``. So this is ``urllib.request`` and ``json``, with the
request built by hand. No ``requests``, no ``openai``, no SDK. The cost of that
is about sixty lines of message translation and error classification below; the
benefit is that a `plimsoll` checkout runs on a bare interpreter, which is what
makes the harness deployable into the repositories it is pointed at.

**Two vocabularies.** The seam's tool schemas are Anthropic-native
(``{name, description, input_schema}``) because that is what `interpret`,
`plan` and `step_tools` author. OpenRouter speaks the OpenAI chat completions
shape: tools are ``{"type": "function", "function": {name, description,
parameters}}``, an assistant tool call is a JSON *string* of arguments, and a
tool result is a ``role: "tool"`` message. Every translation is in this module
and none of it leaks: callers hold `turn.py`'s types on both sides, exactly as
they do with `LiveBackend`.

**Cost is reported, never computed.** ``usage: {"include": true}`` asks
OpenRouter for the charge it actually applied, which is the only honest number
on a route that resells many providers at prices this harness has no table for.
A reply that omits it yields ``cost_usd=None`` with ``unpriced_model`` set:
the 1b-15 marker that distinguishes "this backend never meters" from "this
backend meters and did not know this call", which `attempt.step_done` turns
into a ``pricing.unknown_model`` event. A hardcoded price table here would be
§12's named anti-pattern with an extra hop: OpenRouter's prices are per
provider per model and change without this file changing.

**The safety envelope is different and pretending otherwise would be worse
than saying so.** `safety.delegate_env` strips ``SSH_AUTH_SOCK`` and the
metered API keys from a *subprocess*, and `safety.sandboxed_argv` masks
``.env`` inside a *mount namespace*. Neither reaches an HTTP call, because
there is no child process to build an environment for. What holds instead:
this route runs under `LoopExecutor`, so every file an agent reads or writes
goes through `step_tools._dispatch_tool`, which refuses masked paths and path
escapes in-process, which is a stricter door than the delegate's, not a weaker
one. What is genuinely new is egress: the rendered step payload leaves the machine
to a third party that is not the model vendor, and the credential is in this
process by construction, since it is the credential. That is stated in the
report rather than papered over.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from collections.abc import Callable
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

__all__ = [
    "DEFAULT_MODEL",
    "ENDPOINT",
    "OpenRouterBackend",
    "OpenRouterError",
    "to_openai_messages",
    "to_openai_tools",
]

ENDPOINT = "https://openrouter.ai/api/v1/chat/completions"

# Named in full, provider-qualified, because OpenRouter routes an unqualified
# name to whichever provider it likes and the run row would then record a model
# id that does not say who served it.
DEFAULT_MODEL = "anthropic/claude-sonnet-4.5"

# The key env var, as `routes.ROUTES["openrouter"].key_env` declares it. Read
# lazily so importing this module never requires a credential.
KEY_ENV = "OPENROUTER_API_KEY"

DEFAULT_TIMEOUT_S = 300.0
DEFAULT_MAX_TOKENS = 4096


class OpenRouterError(Exception):
    """The route failed in a way SPEC.md §4's ladder has no rung for.

    Deliberately not a `TransientBackendError`: a malformed body, a missing
    credential or a reply with no choices does not heal by waiting, and rung 1
    would burn its whole retry budget re-sending it.
    """


def to_openai_tools(tools: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Anthropic-native tool schemas into OpenAI function definitions.

    ``input_schema`` becomes ``parameters``, unchanged: both are JSON Schema,
    so the translation is the key name and nothing else. Anything the harness
    did not author (a tool already in function shape) is passed through, so a
    caller that knows this route can speak to it directly.
    """
    out: list[dict[str, Any]] = []
    for tool in tools:
        if tool.get("type") == "function":
            out.append(tool)
            continue
        out.append(
            {
                "type": "function",
                "function": {
                    "name": tool["name"],
                    "description": tool.get("description", ""),
                    "parameters": tool.get("input_schema") or {"type": "object"},
                },
            }
        )
    return out


def to_openai_messages(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Seam-shaped history (turn.py) into OpenAI chat messages.

    Two shapes differ and both matter. An assistant turn's ``tool_calls``
    carry ``arguments`` as a **JSON string** here, not an object, and a
    ``role: "tool"`` message carries ``tool_call_id``. Getting either wrong
    produces a 400 that reads like a prompt problem.
    """
    out: list[dict[str, Any]] = []
    for msg in messages:
        role = msg["role"]
        if role == "assistant" and msg.get("tool_calls"):
            out.append(
                {
                    "role": "assistant",
                    "content": msg.get("content") or None,
                    "tool_calls": [
                        {
                            "id": call["id"],
                            "type": "function",
                            "function": {
                                "name": call["name"],
                                "arguments": json.dumps(call["arguments"]),
                            },
                        }
                        for call in msg["tool_calls"]
                    ],
                }
            )
        elif role == "tool":
            out.append(
                {
                    "role": "tool",
                    "tool_call_id": msg["tool_call_id"],
                    "content": msg["content"],
                }
            )
        else:
            out.append({"role": role, "content": msg["content"]})
    return out


def _map_status(status: int, body: str) -> Exception:
    """Classify an HTTP failure onto SPEC.md §4's ladder types.

    Classification only, never retry: `step._send_on_ladder` owns the backoff
    and a second budget here would multiply both. Unrecognized statuses become
    `OpenRouterError`, which is rung 4's hard-failure class: not transient,
    so it is never silently re-sent.
    """
    lowered = body.lower()
    if status in (401, 403):
        return AuthFailure(f"OpenRouter {status}: {body[:300]}")
    if status == 429:
        return RateLimited(f"OpenRouter 429: {body[:300]}")
    if status == 413 or (
        status == 400
        and ("context" in lowered or "too long" in lowered or "max_tokens" in lowered)
    ):
        return ContextOverflow(f"OpenRouter {status}: {body[:300]}")
    if status >= 500:
        return TransientBackendError(f"OpenRouter {status}: {body[:300]}")
    return OpenRouterError(f"OpenRouter {status}: {body[:300]}")


def _tool_calls_from(message: dict[str, Any]) -> tuple[ToolCall, ...]:
    """The reply's tool calls, with their argument strings parsed.

    A call whose ``arguments`` is not parseable JSON is a malformed reply and
    is refused, not half-parsed into an empty dict: an `emit_checklist` with
    no arguments would validate against a permissive schema and freeze a
    zero-item checklist, which is the silent version of a transport bug.
    """
    calls: list[ToolCall] = []
    for raw in message.get("tool_calls") or ():
        function = raw.get("function") or {}
        text = function.get("arguments")
        if isinstance(text, dict):
            arguments = text  # some providers already send an object
        else:
            try:
                arguments = json.loads(text or "{}")
            except ValueError as exc:
                raise OpenRouterError(
                    f"tool call {function.get('name')!r} carried unparseable"
                    f" arguments: {str(text)[:300]!r}"
                ) from exc
        if not isinstance(arguments, dict):
            raise OpenRouterError(
                f"tool call {function.get('name')!r} arguments were"
                f" {type(arguments).__name__}, not an object"
            )
        calls.append(
            ToolCall(
                id=str(raw.get("id") or f"openrouter-{len(calls)}"),
                name=str(function.get("name") or ""),
                arguments=arguments,
            )
        )
    return tuple(calls)


class OpenRouterBackend:
    """`Backend`-protocol adapter over OpenRouter's chat completions API.

    ``opener`` is the one seam a test drives: it takes a
    ``urllib.request.Request`` and returns the response body as bytes. The
    default performs the real call; every test in this package supplies a
    recorded fixture instead, and ``tests/test_backend_routes.py`` asserts the
    socket layer is never reached while they do.
    """

    def __init__(
        self,
        model: str = DEFAULT_MODEL,
        *,
        api_key: str | None = None,
        max_tokens: int = DEFAULT_MAX_TOKENS,
        timeout: float = DEFAULT_TIMEOUT_S,
        endpoint: str = ENDPOINT,
        opener: Callable[[urllib.request.Request, float], bytes] | None = None,
    ) -> None:
        self.model = model
        self.max_tokens = max_tokens
        self.timeout = timeout
        self.endpoint = endpoint
        self._api_key = api_key
        self._opener = opener or _urlopen

    def with_model(self, model: str) -> OpenRouterBackend:
        """A copy of this backend bound to ``model`` (`turn.backend_for_model`).

        Everything else (key, endpoint, opener, bounds) carries over, so a
        tiered step on this route reaches the same transport with a different
        model and a test's stub opener is not lost at the first tier.
        """
        return OpenRouterBackend(
            model,
            api_key=self._api_key,
            max_tokens=self.max_tokens,
            timeout=self.timeout,
            endpoint=self.endpoint,
            opener=self._opener,
        )

    def _key(self) -> str:
        if self._api_key:
            return self._api_key
        key = os.environ.get(KEY_ENV)
        if not key:
            # An `AuthFailure` rather than a bare error: SPEC.md §4 rung 3
            # already knows what to do with a credential that will not work,
            # and "there is no key" is the strongest form of that.
            raise AuthFailure(
                f"{KEY_ENV} is not set, so the openrouter route has no credential"
            )
        return key

    def complete(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
    ) -> Response:
        body: dict[str, Any] = {
            "model": self.model,
            "max_tokens": self.max_tokens,
            "messages": to_openai_messages(messages),
            # Ask for the charge that was actually applied. Without this the
            # reply carries token counts and no money, and this route meters.
            "usage": {"include": True},
        }
        if tools:
            body["tools"] = to_openai_tools(tools)
        request = urllib.request.Request(
            self.endpoint,
            data=json.dumps(body).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {self._key()}",
                "Content-Type": "application/json",
                # OpenRouter attributes calls by these; naming the harness is
                # honest and costs nothing.
                "X-Title": "plimsoll",
            },
            method="POST",
        )
        try:
            raw = self._opener(request, self.timeout)
        except urllib.error.HTTPError as exc:
            detail = ""
            try:
                detail = exc.read().decode("utf-8", "replace")
            except Exception:  # noqa: BLE001 - the status is the signal
                detail = str(exc)
            raise _map_status(exc.code, detail) from exc
        except urllib.error.URLError as exc:
            # DNS, refused connection, TLS: transient by nature, and rung 1's
            # bounded backoff is exactly the right response.
            raise TransientBackendError(f"OpenRouter unreachable: {exc.reason}") from exc
        except TimeoutError as exc:
            raise TransientBackendError(
                f"OpenRouter timed out after {self.timeout:g}s"
            ) from exc
        return self._response_from(raw)

    def _response_from(self, raw: bytes) -> Response:
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError) as exc:
            raise OpenRouterError("reply was not JSON") from exc
        if not isinstance(payload, dict):
            raise OpenRouterError("reply was not a JSON object")
        # OpenRouter reports upstream failures in a 200 body as often as by
        # status. An error object with no choices is a failure, not an empty
        # completion, and it is classified on the same ladder.
        error = payload.get("error")
        if error and not payload.get("choices"):
            status = int((error or {}).get("code") or 0)
            raise _map_status(status or 500, json.dumps(error))
        choices = payload.get("choices") or []
        if not choices:
            raise OpenRouterError(f"reply carried no choices: {raw[:300]!r}")
        message = choices[0].get("message") or {}
        tool_calls = _tool_calls_from(message)
        finish = choices[0].get("finish_reason")
        # The seam has two values. Every non-tool stop reason, ``length``
        # included, collapses to "stop" per the contract; a tool call present
        # with any stop reason is a tool-call turn, because a provider that
        # reports "stop" alongside tool_calls would otherwise have its calls
        # silently dropped by the loop.
        finish_reason = (
            "tool_calls" if tool_calls or finish == "tool_calls" else "stop"
        )
        usage = payload.get("usage") or {}
        cost = usage.get("cost")
        model = str(payload.get("model") or self.model)
        return Response(
            text=str(message.get("content") or ""),
            tool_calls=tool_calls,
            finish_reason=finish_reason,
            usage=Usage(
                prompt_tokens=int(usage.get("prompt_tokens") or 0),
                completion_tokens=int(usage.get("completion_tokens") or 0),
                cost_usd=float(cost) if cost is not None else None,
                model=model,
                # This route meters, so a reply with no cost is a metering gap
                # the loop must announce, never an unmetered subscription.
                unpriced_model=cost is None,
            ),
        )


def _urlopen(request: urllib.request.Request, timeout: float) -> bytes:
    """The one place this module touches the network."""
    with urllib.request.urlopen(request, timeout=timeout) as reply:  # noqa: S310
        return reply.read()
