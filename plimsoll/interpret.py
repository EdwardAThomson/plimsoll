"""INTERPRET — prompt → SPEC.md + ASSUMPTIONS.md (core-plan #8, SCHEMA.md §2).

One model turn against the seam (`turn.Turn`), one tool: the model must call
``emit_spec`` with structured arguments; the harness validates them and
renders the files. Every contract rule — the six ordered sections, a runnable
command on every ``## Acceptance`` entry, the provenance stamp SURVEY's
``parse_stamp`` accepts — is enforced here in code, not delegated to model
goodwill. A reply with no ``emit_spec`` call, or one whose arguments do not
validate, is a typed error, never a silent fallback.

Decisions scoped to this item:

- ``classify_decision`` is mechanical, derived from the SURVEY inventory
  (SPEC.md §1): a human-authored ``SPEC*`` document ⇒ **adopt** (build
  against it, never write it); other usable documents but no human spec ⇒
  **extend**; an empty inventory ⇒ **create**. The model states *mode*;
  the adopt/extend/create decision is derivable and therefore deterministic.
- An acceptance criterion the model cannot give a command becomes an
  ``assumption`` row (acknowledged gap) — it is never written to
  ``## Acceptance`` (§2). Zero commanded criteria is a hard error: a spec
  whose acceptance cannot fail is not a spec.
- ``Assumption`` mirrors the SCHEMA.md §1 ``assumption`` table columns
  (ambiguity, choice, rejected, reversal_cost). Each one is inserted here,
  and ASSUMPTIONS.md is a rendering of the table (``plimsoll.assumptions``),
  not of the tuple this step happens to be holding. That is §2's "the loop
  inserts rows, the harness renders", which until D8 held for FINDINGS.md
  alone.
- The irreconcilable prompt-vs-document conflict stop (SPEC.md §1) is run
  control, owned by the loop; INTERPRET records reconcilable conflicts as
  assumptions.
- Writes fail safe: an existing target file without a valid stamp is
  human-authored and is never overwritten, even on the extend/create paths.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from pathlib import Path, PurePath
from typing import Any

from plimsoll.events import events_path
from plimsoll.presets import AutonomyRefused, Preset
from plimsoll.survey import SurveyEntry, parse_stamp
from plimsoll.turn import Backend, Turn, Usage

GENERATED_BY = "plimsoll/0.1"

# SCHEMA.md §2: stamp, then these sections, in this order.
SPEC_SECTIONS = ("Goal", "Mode", "Acceptance", "Scope", "Out of scope", "Environment")

REVERSAL_COSTS = ("cheap", "moderate", "expensive")

EMIT_SPEC_TOOL: dict[str, Any] = {
    "name": "emit_spec",
    "description": (
        "Emit the derived run spec. Every acceptance criterion should carry a "
        "runnable command; a criterion that genuinely cannot be commanded is "
        "recorded as an acknowledged gap, not an acceptance entry. Ambiguities "
        "are decided, not asked: record each decision with the rejected "
        "alternative as an assumption."
    ),
    "input_schema": {
        "type": "object",
        "required": [
            "goal",
            "mode",
            "mode_reason",
            "acceptance",
            "scope",
            "out_of_scope",
            "environment",
        ],
        "properties": {
            "goal": {
                "type": "string",
                "description": "One paragraph. On an open run, the frozen goal, verbatim.",
            },
            "mode": {"type": "string", "enum": ["closed", "open"]},
            "mode_reason": {"type": "string"},
            "acceptance": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["criterion"],
                    "properties": {
                        "criterion": {"type": "string"},
                        "command": {
                            "type": "string",
                            "description": "Runnable check; omit only if none can exist.",
                        },
                    },
                },
            },
            "scope": {"type": "array", "items": {"type": "string"}},
            "out_of_scope": {"type": "array", "items": {"type": "string"}},
            "environment": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["fact", "probe"],
                    "properties": {
                        "fact": {"type": "string"},
                        "probe": {
                            "type": "string",
                            "description": "Command that re-derives the fact.",
                        },
                    },
                },
            },
            "assumptions": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["ambiguity", "choice", "rejected", "reversal_cost"],
                    "properties": {
                        "ambiguity": {"type": "string"},
                        "choice": {"type": "string"},
                        "rejected": {"type": "string"},
                        "reversal_cost": {"type": "string", "enum": list(REVERSAL_COSTS)},
                    },
                },
            },
        },
    },
}


class InterpretError(Exception):
    """Base for INTERPRET failures — always typed, never a silent fallback."""


class MissingToolCall(InterpretError):
    """The backend reply carried no ``emit_spec`` tool call."""


class MalformedSpecCall(InterpretError):
    """``emit_spec`` arguments do not satisfy the §2 contract."""


class NoFalsifiableAcceptance(InterpretError):
    """No acceptance criterion carries a command — the spec cannot fail."""


class RefusingHumanOverwrite(InterpretError):
    """Target file exists without a valid stamp ⇒ human-authored ⇒ read-only."""


@dataclass(frozen=True)
class Assumption:
    """One decided ambiguity — column-for-column the §1 ``assumption`` row."""

    ambiguity: str
    choice: str
    rejected: str
    reversal_cost: str  # "cheap" | "moderate" | "expensive"


@dataclass(frozen=True)
class AcceptanceEntry:
    criterion: str
    command: str


@dataclass(frozen=True)
class InterpretResult:
    mode: str  # "closed" | "open"
    mode_reason: str
    decision: str  # "adopt" | "extend" | "create"
    goal: str
    spec_path: Path | None  # None on adopt: the human spec stands, unwritten
    assumptions_path: Path
    acceptance: tuple[AcceptanceEntry, ...]
    assumptions: tuple[Assumption, ...]
    gaps: tuple[str, ...]  # criteria diverted to assumptions for lacking a command
    usage: Usage


def classify_decision(inventory: list[SurveyEntry]) -> str:
    """Mechanical adopt/extend/create from the SURVEY inventory (SPEC.md §1).

    A human-authored ``SPEC*`` document is sufficient documentation ⇒ adopt
    (read-only; derive only the checklist). Anything else in the inventory —
    including a *generated* prior-run spec, which is regenerable — is partial
    ⇒ extend. An empty inventory ⇒ create.
    """
    for entry in inventory:
        if entry.provenance == "human" and PurePath(entry.path).name.startswith("SPEC"):
            return "adopt"
    return "extend" if inventory else "create"


def render_stamp(run_id: str, generated_at: str, regenerable: bool = True) -> str:
    """The SCHEMA.md §2 provenance stamp; must round-trip ``survey.parse_stamp``.

    ``generated_at`` is passed in, never clocked here — determinism is what
    makes the faux-backend tests byte-stable.
    """
    return (
        "---\n"
        "harness:\n"
        f"  generated_by: {GENERATED_BY}\n"
        f"  run_id: {run_id}\n"
        f"  generated_at: {generated_at}\n"
        f"  regenerable: {'true' if regenerable else 'false'}\n"
        "---\n"
    )


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise MalformedSpecCall(message)


def _str_field(obj: dict[str, Any], key: str, where: str) -> str:
    value = obj.get(key)
    _require(isinstance(value, str) and value.strip() != "", f"{where}: missing or empty '{key}'")
    return value.strip()


def _str_list(args: dict[str, Any], key: str) -> tuple[str, ...]:
    value = args.get(key)
    _require(isinstance(value, list), f"'{key}' must be a list")
    return tuple(_str_field({"v": item}, "v", f"'{key}' entry") for item in value)


@dataclass(frozen=True)
class _SpecArgs:
    goal: str
    mode: str
    mode_reason: str
    acceptance: tuple[AcceptanceEntry, ...]
    gaps: tuple[str, ...]
    scope: tuple[str, ...]
    out_of_scope: tuple[str, ...]
    environment: tuple[tuple[str, str], ...]
    assumptions: tuple[Assumption, ...]


def _validate_args(args: dict[str, Any]) -> _SpecArgs:
    goal = _str_field(args, "goal", "emit_spec")
    mode = _str_field(args, "mode", "emit_spec")
    _require(mode in ("closed", "open"), f"mode must be 'closed' or 'open', got {mode!r}")
    mode_reason = _str_field(args, "mode_reason", "emit_spec")

    raw_acceptance = args.get("acceptance")
    _require(isinstance(raw_acceptance, list), "'acceptance' must be a list")
    commanded: list[AcceptanceEntry] = []
    gaps: list[str] = []
    for item in raw_acceptance:
        _require(isinstance(item, dict), "'acceptance' entries must be objects")
        criterion = _str_field(item, "criterion", "acceptance entry")
        command = item.get("command")
        if isinstance(command, str) and command.strip():
            commanded.append(AcceptanceEntry(criterion=criterion, command=command.strip()))
        else:
            gaps.append(criterion)
    if not commanded:
        raise NoFalsifiableAcceptance(
            "no acceptance criterion carries a runnable command; "
            "a spec whose acceptance cannot fail is not a spec"
        )

    environment = []
    raw_env = args.get("environment")
    _require(isinstance(raw_env, list), "'environment' must be a list")
    for item in raw_env:
        _require(isinstance(item, dict), "'environment' entries must be objects")
        environment.append(
            (
                _str_field(item, "fact", "environment entry"),
                _str_field(item, "probe", "environment entry"),
            )
        )

    assumptions = []
    for item in args.get("assumptions") or []:
        _require(isinstance(item, dict), "'assumptions' entries must be objects")
        cost = _str_field(item, "reversal_cost", "assumption")
        _require(
            cost in REVERSAL_COSTS,
            f"reversal_cost must be one of {REVERSAL_COSTS}, got {cost!r}",
        )
        ambiguity = _str_field(item, "ambiguity", "assumption")
        # The ambiguity is the `###` heading of its rendered block, and a
        # heading is one line. `assumptions.record_assumption` refuses a
        # multi-line one too; catching it here keeps the refusal where every
        # other malformed argument is caught, before SPEC.md is written, so a
        # bad call cannot leave half the §2 output behind.
        _require(
            "\n" not in ambiguity,
            "assumption ambiguity must be a single line (it is rendered as a"
            " heading); put the detail in 'choice'",
        )
        assumptions.append(
            Assumption(
                ambiguity=ambiguity,
                choice=_str_field(item, "choice", "assumption"),
                rejected=_str_field(item, "rejected", "assumption"),
                reversal_cost=cost,
            )
        )

    return _SpecArgs(
        goal=goal,
        mode=mode,
        mode_reason=mode_reason,
        acceptance=tuple(commanded),
        gaps=tuple(gaps),
        scope=_str_list(args, "scope"),
        out_of_scope=_str_list(args, "out_of_scope"),
        assumptions=tuple(assumptions),
        environment=tuple(environment),
    )


def _bullets(items: tuple[str, ...]) -> str:
    return "\n".join(f"- {item}" for item in items) if items else "- (none)"


def _render_spec_body(spec: _SpecArgs) -> str:
    acceptance = "\n".join(f"- {e.criterion} — `{e.command}`" for e in spec.acceptance)
    environment = (
        "\n".join(f"- {fact} — probe: `{probe}`" for fact, probe in spec.environment)
        if spec.environment
        else "- (none)"
    )
    return (
        f"## Goal\n\n{spec.goal}\n\n"
        f"## Mode\n\n{spec.mode} — {spec.mode_reason}\n\n"
        f"## Acceptance\n\n{acceptance}\n\n"
        f"## Scope\n\n{_bullets(spec.scope)}\n\n"
        f"## Out of scope\n\n{_bullets(spec.out_of_scope)}\n\n"
        f"## Environment\n\n{environment}\n"
    )


def read_spec_bullets(root: str | Path, heading: str) -> tuple[str, ...]:
    """The bullet lines under one ``SPEC.md`` heading, verbatim, minus markers.

    The reader half of ``_render_spec_body``. Growth (``plan.consider_growth``)
    is the first caller: mid-run it has the goal on the ``run`` row and nothing
    else, because ``acceptance`` and ``out_of_scope`` are rendered into
    ``SPEC.md`` and stored in no column. Reading the rendering back is the only
    route that needs no migration, and SPEC.md §2 makes it a safe one for a
    *read*: the file is the harness's own projection of what INTERPRET emitted.

    Tolerant by construction, because every way this can be absent is legal:
    an ``adopt`` run writes no SPEC.md at all, an operator's own SPEC.md has
    whatever headings they chose, and an older run's file predates a heading
    added later. All of those return ``()``: a growth prompt missing a
    boundary paragraph is worse than one that has it, and far better than a
    finished run that dies reading a file.

    ``- (none)`` is the renderer's own placeholder for an empty list and comes
    back as ``()`` rather than as a bullet saying "(none)".
    """
    path = Path(root) / "SPEC.md"
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return ()
    bullets: list[str] = []
    inside = False
    for line in text.splitlines():
        if line.startswith("## "):
            if inside:
                break
            inside = line[3:].strip().casefold() == heading.strip().casefold()
            continue
        if inside and line.startswith("- "):
            bullet = line[2:].strip()
            if bullet and bullet != "(none)":
                bullets.append(bullet)
    return tuple(bullets)


def _refuse_if_human(path: Path) -> None:
    """§2 fail-safe: an existing file without a valid stamp is read-only."""
    if path.exists() and parse_stamp(path.read_text(encoding="utf-8")) is None:
        raise RefusingHumanOverwrite(
            f"{path} exists without a valid provenance stamp — human-authored, read-only"
        )


def _write_stamped(path: Path, stamp: str, body: str) -> None:
    _refuse_if_human(path)
    path.write_text(stamp + "\n" + body, encoding="utf-8")


def _render_prompt(
    prompt: str, inventory: list[SurveyEntry], decision: str, environment: str = ""
) -> str:
    if inventory:
        lines = "\n".join(f"- {e.path} [{e.provenance}]" for e in inventory)
        inventory_block = f"Documents already present (SURVEY inventory):\n{lines}"
    else:
        inventory_block = "The target directory has no existing documentation."
    return (
        "You are the INTERPRET step of an autonomous build harness. Derive a "
        "run spec from the operator prompt below, then call emit_spec exactly "
        "once with the result. Classify the run: closed if the end state can "
        "be written down in advance, open if it cannot. Decide every "
        "ambiguity yourself — never ask — and record each decision with the "
        "rejected alternative as an assumption.\n\n"
        f"{inventory_block}\n\n"
        f"Documentation decision (mechanical, already made): {decision}.\n\n"
        + (f"{environment}\n\n" if environment else "")
        + f"Operator prompt:\n{prompt}"
    )


def interpret(
    prompt: str,
    inventory: list[SurveyEntry],
    backend: Backend,
    conn: sqlite3.Connection,
    *,
    run_id: str,
    root: Path,
    generated_at: str,
    recorded_at: int,
    model: str = "faux-1",
    preset: Preset | None = None,
    environment: str = "",
) -> InterpretResult:
    """Drive one turn, validate the ``emit_spec`` call, write the §2 files.

    On adopt, SPEC.md is the human's and is not written; ASSUMPTIONS.md is
    harness-owned output and is written (stamped) on every path.

    Each decided ambiguity becomes an ``assumption`` row before the file is
    written, and the file is then a rendering of the table (SCHEMA.md §2, D8).
    That is why this takes ``conn``: the rows are the record and ASSUMPTIONS.md
    is regenerable from them, so a resumed run re-renders from the database
    rather than from a tuple it no longer holds.

    ``preset`` gates ``auto_decide`` (SPEC.md §1: "ambiguity halts instead of
    writing to ASSUMPTIONS.md"): when the active preset withholds it and the
    turn produced any assumption, ``AutonomyRefused`` is raised before a
    single file is written — the ambiguity is the operator's to resolve. An
    unambiguous interpretation proceeds; there was nothing to decide.
    ``None`` (every pre-preset caller) means no gate.
    """
    root = Path(root)
    decision = classify_decision(inventory)

    turn = Turn(backend=backend, model=model, tools=[EMIT_SPEC_TOOL])
    turn.add_user(_render_prompt(prompt, inventory, decision, environment))
    response = turn.send()

    call = next((c for c in response.tool_calls if c.name == "emit_spec"), None)
    if call is None:
        raise MissingToolCall(
            "backend reply carried no emit_spec tool call "
            f"(finish_reason={response.finish_reason!r})"
        )
    spec = _validate_args(call.arguments)

    gap_assumptions = tuple(
        Assumption(
            ambiguity=f"acceptance criterion lacks a runnable command: {criterion}",
            choice="record as an acknowledged gap, not an ## Acceptance entry",
            rejected="writing an acceptance entry that cannot fail",
            reversal_cost="cheap",
        )
        for criterion in spec.gaps
    )
    assumptions = spec.assumptions + gap_assumptions
    if preset is not None and not preset.auto_decide and assumptions:
        raise AutonomyRefused(
            "the active preset withholds auto_decide and the interpretation"
            f" carries {len(assumptions)} undecided ambiguities; nothing was"
            " written"
        )

    stamp = render_stamp(run_id, generated_at, regenerable=True)
    spec_path: Path | None = None if decision == "adopt" else root / "SPEC.md"
    assumptions_path = root / "ASSUMPTIONS.md"
    # Check every target before writing any: a refused ASSUMPTIONS.md must not
    # leave a half-delivered SPEC.md behind.
    for target in (spec_path, assumptions_path):
        if target is not None:
            _refuse_if_human(target)
    if spec_path is not None:
        _write_stamped(spec_path, stamp, _render_spec_body(spec))
    # Imported here, not at module scope: `assumptions` imports the stamp
    # helpers from this module (as `findings` and `blocked` do), so a top-level
    # import in this direction closes the cycle.
    from plimsoll.assumptions import record_assumption, write_assumptions

    for assumption in assumptions:
        record_assumption(
            conn,
            events_path(root),
            run_id,
            ambiguity=assumption.ambiguity,
            choice=assumption.choice,
            rejected=assumption.rejected,
            reversal_cost=assumption.reversal_cost,
            root=root,
            generated_at=generated_at,
            recorded_at=recorded_at,
        )
    # Unconditional, and idempotent after the loop above: a run that decided
    # nothing still owes the operator a stamped ASSUMPTIONS.md saying so.
    write_assumptions(conn, run_id, root=root, generated_at=generated_at)

    return InterpretResult(
        mode=spec.mode,
        mode_reason=spec.mode_reason,
        decision=decision,
        goal=spec.goal,
        spec_path=spec_path,
        assumptions_path=assumptions_path,
        acceptance=spec.acceptance,
        assumptions=assumptions,
        gaps=spec.gaps,
        usage=response.usage,
    )
