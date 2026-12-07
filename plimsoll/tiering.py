"""Which model runs which call, and which calls are not for sale (SPEC.md §5).

The last live run spent $20.71 across seven items on one frontier model for
every call. Some of those calls are mechanical. This module lets the operator
move the mechanical ones down a tier and refuses to move the rest, and records
the decision on the run row so two runs stay comparable.

**The rule that decides what is tierable.** A call that authors a verify, a
negative control, an acceptance criterion or a checklist is deciding *what
counts as proof*. A cheaper model there does not buy a cheaper answer, it buys
a cheaper lie: the receipt still says the verify passed, and the verify is now
a weaker question. Every guarantee in this codebase is downstream of that
authorship, so none of those calls is tierable at any price and the refusal is
by construction rather than by advice.

What is left, and what each one actually is:

- ``PREPARE`` reads the worktree and writes a plain-text note for EXECUTE. It
  authors nothing that is committed, nothing that is verified and nothing that
  survives the step; if it is wrong, EXECUTE and then the verify catch it. This
  is the tierable step.
- ``COMMIT`` runs after the receipt gate has already passed, in a session with
  no tools at all (`step_tools.STEP_TOOLS`), and summarises a diff that is
  already staged. It cannot change what was proved; the harness makes the
  commit. This is the other tierable step.

And what is deliberately *not*:

- ``EXECUTE`` is the build. It is the one step whose output is committed, and a
  cheaper model here is the classic false economy: the failure is another
  attempt, which costs a whole session and moves the item toward its retry cap.
  Offered as a tier anyway would be offering the operator a saving that is
  usually a loss.
- ``INTERPRET`` authors the spec and the acceptance criteria.
- ``PLAN`` authors the checklist, every verify and every negative control.
- ``GROWTH`` authors new items, with their verifies, mid-run.

Those three are the proof-authoring calls, and `refuse_untierable` names them
with this reason when an operator asks.

**Recording.** ``run.model_tiers`` (schema v26) holds the policy as JSON, on
the run row for the reason `cmd_resume` gives for `executor`, `model` and
`verify_shell`: a setting a run does not record is a setting nobody can
identify afterwards, so two runs stop being comparable and a resumed run
silently changes regime. The policy is what was *asked for*; ``step.model``
events (also v26) carry what each step actually reported, which is the same
intent/observation split `attempt.model` and `attempt.model_served` already
make and for the same reason: a model silently resolving elsewhere must leave a
trace.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass

__all__ = [
    "TIERABLE_STEPS",
    "UNTIERABLE_CALLS",
    "ModelPlan",
    "UntierableCall",
    "parse_step_model_args",
]

# The steps an operator may point at a different model.
TIERABLE_STEPS = ("PREPARE", "COMMIT")

# Everything else this harness asks a model for, with why it is not for sale.
# The value is the message the refusal prints, so the reason travels with the
# refusal rather than living in a docstring the operator never reads.
UNTIERABLE_CALLS: dict[str, str] = {
    "EXECUTE": "EXECUTE is the step whose output is committed; a cheaper model"
    " here buys another attempt, not a saving",
    "REPAIR": "REPAIR edits the tree EXECUTE built and its output is committed"
    " too; it also continues EXECUTE's session, which is bound to that model",
    "INTERPRET": "INTERPRET authors the spec and the acceptance criteria, which"
    " decide what counts as proof for the whole run",
    "PLAN": "PLAN authors the checklist, every verify and every negative"
    " control, which decide what counts as proof for every item",
    "GROWTH": "growth authors new items and their verifies mid-run, on the same"
    " authority PLAN has",
}


class UntierableCall(Exception):
    """The operator asked to tier a call that decides what counts as proof."""


@dataclass(frozen=True)
class ModelPlan:
    """The run's model, plus the per-step overrides the operator set.

    ``base`` is ``run.model``, what every call uses unless named. ``steps``
    holds only the overrides, so an empty plan and a plan that names each step
    its own base are the same run and serialize differently, which is right:
    the second one was chosen and the first was not.
    """

    base: str
    steps: Mapping[str, str] = ()  # type: ignore[assignment]

    def __post_init__(self) -> None:
        object.__setattr__(self, "steps", dict(self.steps or {}))

    def for_step(self, step: str) -> str:
        """The model this step runs on."""
        return dict(self.steps).get(step) or self.base

    def as_mapping(self) -> dict[str, str]:
        """The overrides, for handing to an executor."""
        return dict(self.steps)

    def to_json(self) -> str | None:
        """The ``run.model_tiers`` column value, or ``None`` for no policy.

        ``None`` rather than ``'{}'``: a run whose operator set no tier has no
        policy, and a reader must be able to tell that from a run whose
        operator set one and it happened to be empty. Same reasoning as §5's
        "no ceiling is not a ceiling of infinity".
        """
        overrides = dict(self.steps)
        if not overrides:
            return None
        return json.dumps(overrides, sort_keys=True)

    @classmethod
    def from_json(cls, base: str, raw: str | None) -> ModelPlan:
        """Read a plan back off the run row; a damaged value is no policy.

        A column that will not parse is not a reason to refuse to resume a run:
        the honest reading is that this run has no recorded tiering, which is
        also what every run written before v26 has.
        """
        if not raw:
            return cls(base=base)
        try:
            parsed = json.loads(raw)
        except ValueError:
            return cls(base=base)
        if not isinstance(parsed, dict):
            return cls(base=base)
        return cls(
            base=base,
            steps={
                str(k): str(v)
                for k, v in parsed.items()
                if k in TIERABLE_STEPS and isinstance(v, str) and v
            },
        )


def refuse_untierable(step: str) -> None:
    """Raise unless ``step`` is one the operator may point elsewhere."""
    if step in TIERABLE_STEPS:
        return
    reason = UNTIERABLE_CALLS.get(step)
    if reason is None:
        raise UntierableCall(
            f"{step!r} is not a step of an item; the tierable steps are"
            f" {', '.join(TIERABLE_STEPS)}"
        )
    raise UntierableCall(
        f"{step} cannot be tiered: {reason}. The tierable steps are"
        f" {', '.join(TIERABLE_STEPS)}"
    )


def parse_step_model_args(values: list[str] | None) -> dict[str, str]:
    """``["COMMIT=claude-haiku-4-5"]`` into ``{"COMMIT": "claude-haiku-4-5"}``.

    Refuses an untierable step by name, with the reason, before the run root
    exists, with the same "nothing created, retype one flag" placement
    ``_ceiling_from_args`` gets, and for the same reason.
    """
    plan: dict[str, str] = {}
    for value in values or ():
        step, sep, model = value.partition("=")
        step, model = step.strip().upper(), model.strip()
        if not sep or not model:
            raise UntierableCall(
                f"--step-model wants STEP=MODEL, got {value!r}"
                f" (steps: {', '.join(TIERABLE_STEPS)})"
            )
        refuse_untierable(step)
        plan[step] = model
    return plan
