"""Autonomy presets — named bundles over five independent flags (SPEC.md §1).

``[Plandex]``'s structure, adopted because it is cheap and right: the
behaviours are independent booleans, and a preset is nothing but a named
bundle of them. Designing autonomy as a binary means rebuilding it the first
time a single run wants supervision.

| flag                | when off                                            |
| ------------------- | --------------------------------------------------- |
| ``auto_continue``   | stop at each item boundary for a go-ahead           |
| ``auto_decide``     | ambiguity halts instead of writing to ASSUMPTIONS   |
| ``auto_exec``       | nothing executes — the run plans and writes only    |
| ``auto_grow``       | open runs cannot extend the frontier unaided        |
| ``auto_remote_write`` | §9's fifth flag: sending commits to a remote      |
|                     | without a human. **Off in every preset shipped** —  |
|                     | the harness has no remote-write path at all, so     |
|                     | this flag exists to stay False and be asserted on.  |

Enforcement is ``resolve`` at driver start: ``run.preset`` has no schema
CHECK (a CHECK would need a migration for no additional safety), so an
unknown name is refused here, before any run state is touched. Gates express
themselves purely through return values and typed refusals — the event-type
and ``end_reason`` CHECKs are closed lists, and a gate is not a run ending.
"""

from __future__ import annotations

from dataclasses import dataclass

DEFAULT_PRESET = "full"  # matches the run table's schema default (db.py)


class PresetError(Exception):
    """Base for preset failures — always typed, never a silent fallback."""


class UnknownPreset(PresetError):
    """``run.preset`` holds a name no shipped bundle answers to."""


class AutonomyRefused(PresetError):
    """An action the active preset withholds was asked for anyway.

    Raised before the action touches any state: the refusal is the whole
    effect, and the caller (or the operator behind it) decides what happens
    next.
    """


@dataclass(frozen=True)
class Preset:
    """One named autonomy bundle — five independent booleans, nothing else."""

    auto_continue: bool
    auto_decide: bool
    auto_exec: bool
    auto_grow: bool
    auto_remote_write: bool


# SPEC.md §1's table, verbatim. ``full`` is the default because the loop's
# purpose is to be left alone; ``dry`` is worth having for its own sake —
# reading the derived documents without a line of code being written is the
# cheapest way to find out whether the loop understood you.
PRESETS: dict[str, Preset] = {
    "full": Preset(
        auto_continue=True,
        auto_decide=True,
        auto_exec=True,
        auto_grow=True,
        auto_remote_write=False,
    ),
    "supervised": Preset(
        auto_continue=False,
        auto_decide=False,
        auto_exec=True,
        auto_grow=False,
        auto_remote_write=False,
    ),
    "review-gated": Preset(
        auto_continue=False,
        auto_decide=True,
        auto_exec=True,
        auto_grow=True,
        auto_remote_write=False,
    ),
    "dry": Preset(
        auto_continue=False,
        auto_decide=False,
        auto_exec=False,
        auto_grow=False,
        auto_remote_write=False,
    ),
}


def resolve(name: str) -> Preset:
    """The bundle for ``name``; ``UnknownPreset`` on anything else.

    Loud on purpose: a misspelled preset silently treated as ``full`` would
    hand a run every autonomy its operator meant to withhold.
    """
    try:
        return PRESETS[name]
    except KeyError:
        raise UnknownPreset(
            f"unknown preset {name!r}; expected one of {sorted(PRESETS)}"
        ) from None
