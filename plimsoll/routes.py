"""What a route declares about itself, so the harness need not special-case it.

A *route* is one way of reaching a model: a transport, a credential, and a
billing relationship. Before this module the harness knew four separate facts
about each one and knew them in four different places:

- ``cli._BACKEND_ID`` mapped an executor kind onto the ``run.backend`` string;
- ``bounds.SUBSCRIPTION_BACKENDS`` held a hardcoded set of ids that do not
  charge in dollars, so ``bounds.check_ceiling_unit`` could refuse a USD
  ceiling on a CLI subscription;
- whether a transport can return real tool calls was written down nowhere and
  was implicit in which class ``cli.cmd_run`` happened to construct;
- the default model for a route was a module constant next to its class.

Four facts about one thing in four places is how the third one comes to be
forgotten. A `Route` states all four at once, and adding a route means adding
a row here rather than adding a branch to the ceiling check, the run-row
writer and the executor selector.

**The two seams stay two seams.** `turn.Backend` answers *"give me the next
assistant turn, including the tool calls I will execute"* and serves the three
harness-owned structured calls (INTERPRET's ``emit_spec``, PLAN's
``emit_checklist``, growth's ``emit_growth``). `executor.Executor` answers
*"run this whole step and tell me what happened"* and serves the item loop. A
route needs both, and they are not the same object even when one process
provides them: `DelegateBackend` and `DelegateExecutor` are both ``claude -p``
and they ask it for different things, one turn against a schema versus a whole
agent session. Collapsing them would mean either giving the structured calls a
tool loop they must not have (PLAN emitting a checklist is one turn by
construction; see LATER.md on why a resumable preamble is a separate problem),
or giving the item loop a single-turn channel it cannot work in. `Route` names
both halves and builds them separately.

Routes are data plus a lazy factory. Nothing here imports a backend at module
scope, so ``bounds`` can read the registry without dragging ``subprocess``,
``urllib`` or a vendor SDK into every process that opens the database.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

__all__ = [
    "ROUTES",
    "Route",
    "UnknownRoute",
    "build_backend",
    "build_executor",
    "get",
    "select",
]


class UnknownRoute(Exception):
    """A route id this build has no row for."""


@dataclass(frozen=True)
class Route:
    """Everything the harness has to know about one way of reaching a model.

    A new backend author implements two objects and fills in one of these; the
    fields are the whole of what the rest of the harness asks about a route.

    ``id`` is what lands in ``run.backend``. It is the answer to "who was
    billed", never "who owned the tool loop". ``run.executor`` is that, and
    `bounds` is explicit that reading the currency off the executor column
    would get both a delegate-over-metered-API run and a loop-over-CLI run
    wrong.

    ``executor_kind`` is ``'loop'`` when the harness drives the tool loop over
    a `turn.Backend` and ``'delegate'`` when a whole agent session is handed
    out. It is what goes in ``run.executor``, whose CHECK admits exactly those
    two values, and it is why a second CLI route needs no schema change: Codex
    is another delegate, not another kind of executor.

    ``native_tool_calls`` says whether the transport can return a tool call as
    a tool call. ``False`` means the route reaches its structured calls through
    `structured.synthesize`: one JSON object over a text channel, validated
    against the tool's schema before it becomes a `ToolCall`. This is a fact
    about the transport, so it is declared rather than inferred: a route that
    lied here would get a `ToolCall` built from an unvalidated dict, which is
    exactly the hole `structured` exists to close.

    ``metered`` says whether the cost the transport reports is money actually
    spent on this run. A CLI on a subscription reports a notional API
    equivalent and is not metered; an API key is. This is the single input to
    SPEC.md §5's currency question, so ``bounds.is_metered`` and
    ``bounds.ceiling_units_for`` read it here rather than keeping a list.

    ``key_env`` names the environment variables that configure this route. It
    is what ``select`` reads to choose a default, and (for the delegate routes)
    what `safety.delegate_env` must be able to strip: a subscription CLI that
    can see a metered key may quietly bill the key instead.

    ``default_model`` is used when the operator names none. ``description`` is
    what ``--help`` prints.
    """

    id: str
    executor_kind: str
    native_tool_calls: bool
    metered: bool
    key_env: tuple[str, ...]
    default_model: str
    description: str

    @property
    def ceiling_units(self) -> tuple[str, ...]:
        """SPEC.md §5's admissible ceiling units for this route.

        Duplicated nowhere: ``bounds.ceiling_units_for`` is the harness's
        entry point and it resolves through here, so a route cannot be added
        with a ceiling unit the ceiling check does not know about.
        """
        return ("usd",) if self.metered else ("hours", "iterations")


ROUTES: dict[str, Route] = {
    "api": Route(
        id="api",
        executor_kind="loop",
        native_tool_calls=True,
        metered=True,
        key_env=("ANTHROPIC_API_KEY", "CLAUDE_API_KEY"),
        default_model="claude-opus-5",
        description="Anthropic's API, harness-owned tool loop, billed per token",
    ),
    "openrouter": Route(
        id="openrouter",
        executor_kind="loop",
        native_tool_calls=True,
        metered=True,
        key_env=("OPENROUTER_API_KEY",),
        default_model="anthropic/claude-sonnet-4.5",
        description="OpenRouter's HTTP API over urllib, harness-owned tool loop,"
        " billed per token",
    ),
    "claude-cli": Route(
        id="claude-cli",
        executor_kind="delegate",
        native_tool_calls=False,
        metered=False,
        key_env=(),
        default_model="opus",
        description="`claude -p` on a subscription; the delegate owns the tool loop",
    ),
    "codex-cli": Route(
        id="codex-cli",
        executor_kind="delegate",
        native_tool_calls=False,
        metered=False,
        key_env=(),
        default_model="gpt-5.1-codex",
        description="`codex exec` on a subscription; the delegate owns the tool loop",
    ),
}

# Order matters: the first route whose credential is present wins. Anthropic
# first because it is the route every guarantee in this codebase was measured
# on; OpenRouter second, because a box with both keys set has an Anthropic
# route and does not need a reseller to reach it. Before this module existed,
# ``OPENROUTER_API_KEY`` selected the ``loop`` executor and the loop then built
# an *Anthropic* `LiveBackend`, so a box with only that key configured chose a
# transport it had no credential for. That is the concrete bug the registry
# fixes, and it is why selection is by route rather than by executor kind.
_SELECTION_ORDER = ("api", "openrouter", "claude-cli")


def get(route_id: str | None) -> Route | None:
    """The `Route` for an id, or ``None`` for one this build does not know.

    ``None`` rather than a raise, because the callers that ask are readers of
    old databases: a ``run.backend`` written by a future version, or by hand,
    must not make ``progress`` crash. Callers that are *choosing* a route use
    ``ROUTES[...]`` and get a ``KeyError``, which is the right shape there.
    """
    if route_id is None:
        return None
    return ROUTES.get(route_id)


def select(env: Mapping[str, str]) -> Route:
    """The default route for this environment (SPEC.md §16, core-plan 1b-5).

    Pure over ``env``: callers pass ``os.environ`` or a test mapping, and this
    never reads the process environment itself. A key that is set but empty is
    not configured. With no metered credential at all, a CLI subscription is
    the only route that can pay for tokens, so it is the honest default rather
    than a guaranteed transport failure.
    """
    for route_id in _SELECTION_ORDER:
        route = ROUTES[route_id]
        if any(env.get(key) for key in route.key_env):
            return route
    return ROUTES["claude-cli"]


def build_backend(route: Route, *, model: str, root: Path | None = None) -> Any:
    """The `turn.Backend` for the three structured calls on this route.

    Every route has one, including the delegate routes: INTERPRET, PLAN and
    growth validate a *tool call*, which §16 got wrong and LATER.md records.
    Imports are inside the branches so a machine with no vendor SDK, no CLI
    and no key still imports `plimsoll` cleanly.
    """
    if route.id == "api":
        from plimsoll.live_backend import LiveBackend

        return LiveBackend(model=model)
    if route.id == "openrouter":
        from plimsoll.openrouter_backend import OpenRouterBackend

        return OpenRouterBackend(model=model)
    if route.id == "claude-cli":
        from plimsoll.delegate_backend import DelegateBackend

        return DelegateBackend(model=model, cwd=root)
    if route.id == "codex-cli":
        from plimsoll.codex_backend import CodexBackend

        return CodexBackend(model=model, cwd=root)
    raise UnknownRoute(f"no backend factory for route {route.id!r}")


def build_executor(
    route: Route,
    *,
    model: str,
    step_models: Mapping[str, str] | None = None,
    backend: Any = None,
) -> Any:
    """The `executor.Executor` for the item loop on this route.

    ``None`` on an untiered ``loop`` route: ``loop.run_item`` builds the
    default `LoopExecutor` over the backend it was handed, which is the
    pre-seam path and is asserted byte-identical by
    ``tests/test_executor_protocol.py``. A tiered loop route needs the
    executor built here instead, because the per-step models have nowhere else
    to live. Only then, so a run with no tiering constructs nothing new
    and takes exactly the path it always took.
    """
    if route.executor_kind == "loop":
        if not step_models:
            return None
        from plimsoll.executor import LoopExecutor

        return LoopExecutor(
            backend=backend, model=model, step_models=dict(step_models)
        )
    if route.id == "claude-cli":
        from plimsoll.executor import DelegateExecutor

        return DelegateExecutor(model=model, step_models=dict(step_models or {}))
    if route.id == "codex-cli":
        from plimsoll.codex_backend import CodexExecutor

        return CodexExecutor(model=model, step_models=dict(step_models or {}))
    raise UnknownRoute(f"no executor factory for route {route.id!r}")


def route_for_executor_kind(kind: str) -> Route:
    """The route ``--executor loop|delegate`` used to mean, for compatibility.

    ``--executor`` predates routes and named two of the four. It still works
    and still means what it meant: ``loop`` is Anthropic's API, ``delegate`` is
    ``claude -p``. Anything else is now spelled ``--route``.
    """
    if kind == "loop":
        return ROUTES["api"]
    if kind == "delegate":
        return ROUTES["claude-cli"]
    raise UnknownRoute(f"unknown executor kind {kind!r}")


def default_route_id(env: Mapping[str, str] | None = None) -> str:
    """``select`` as an id, for argparse defaults and help text."""
    return select(os.environ if env is None else env).id
