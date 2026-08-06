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

**The criteria are executed** (2026-08-03, ROADMAP.md item 3). Until then this
step produced a runnable command per acceptance criterion, wrote them into
SPEC.md for a human to read, and nothing anywhere ran them: the largest
instance of LATER.md's "unreachable machinery" left in the tree. Two halves
close it, and both live here because this module owns the shape:

- ``interpret.completed`` is emitted, carrying the criteria themselves. It was
  registered in SCHEMA.md §3 from the beginning and written by no code, which
  is the same failure one level down. It is now the durable record the ending
  reads back (``recorded_acceptance``), so the criteria survive a resume, a
  detach and an ``adopt`` run that writes no SPEC.md at all. Parsing the
  rendered file back would have covered none of those.
- ``run_acceptance`` executes them at the point a run would otherwise end, and
  ``lifecycle.run_loop`` lets the result choose between ``goal_verified`` and
  ``goal_unverified``. A criterion the run's shell cannot even parse is
  reported as unrunnable rather than failed, because pointing an operator at a
  check that never executed is the instrument-that-lies shape this project has
  now shipped five times.

A criterion whose command will not parse is caught here first, at the moment
the model emits it, and becomes an acknowledged gap exactly as an uncommanded
one does. That is the fifth freeze judgement's argument applied one step
earlier: nothing has been built yet, so the cost of noticing is nil, and run
r_d8fd827fa511 is what a command validated under one shell and executed under
another costs later.

**A criterion can be wrong** (2026-08-04, schema v24). Run ``r_43aca2c63ab3``
built all eight of its items, ran 114 of its own tests green, and was recorded
``goal_unverified`` by one criterion of sixteen whose command walked the
``ast`` for ``ImportFrom`` nodes only and then declared the four plain
``import rpg_core.quests``-style imports missing. Fifteen criteria passed; the
sixteenth printed the modules it had found and concluded they were absent. The
code was right and the check was wrong, and nothing anywhere could say so.

That is LATER.md's "A frozen verify that is wrong has no correction path" one
level up, and it arrived with none of the protections that section's
resolution built for verifies: no negative control, no correction path, no
gate, nothing. Three things close it, and the shape is deliberately the one
``amend-verify`` already established rather than a new one:

- ``criterion_id`` gives each criterion a derived, stable identity, so a
  correction and an execution can be statements about the same slot.
- ``recorded_acceptance`` folds ``acceptance.amended`` events over the base
  list. The store is still the event; corrections are appended, never edited
  in, which is ``finding.supersedes``'s pattern. Only the command is
  replaceable: the criterion's text is carried forward untouched, because an
  agent able to restate what it is being judged on can pass any run.
- ``recheck_acceptance`` asks the corrected criteria again on a run that has
  ended, and records the answer *beside* ``run.end_reason`` rather than in it.

``freeze_baseline`` is the prevention that ships alongside: the criteria are
executed once before any item does work, so a criterion that was already true
is visible as one. Its own docstring says plainly which defects that catches
and which (including the one above) it does not.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from dataclasses import dataclass
from pathlib import Path, PurePath
from typing import Any

from plimsoll import verify
from plimsoll.events import append_event, events_path
from plimsoll.presets import AutonomyRefused, Preset
from plimsoll.survey import SurveyEntry, parse_stamp
from plimsoll.turn import Backend, Turn, Usage

GENERATED_BY = "plimsoll/0.1"

# The same ceiling a frozen verify command gets by default (`verify_cmd
# .timeout_s`, schema §1). An acceptance criterion is the same kind of thing
# one level up, and a hang here would otherwise hold a finished run open for
# ever; `verify._run_shell` turns it into exit 124 rather than an exception.
ACCEPTANCE_TIMEOUT_S = 600

# The freeze baseline's ceiling, and deliberately far under the one above.
# That pass decides nothing: its whole output is "this criterion was already
# true before any work happened", and a criterion still running after a minute
# against an unbuilt tree has answered the interesting part of that question
# already. Sixteen criteria at ten minutes each is a preamble that could run
# for hours before the first item started, which is a real cost paid for a
# diagnostic; at one minute the worst case is minutes and the typical case is
# milliseconds. A criterion that exceeds it records exit 124 (`_run_shell`
# converts the hang), which is "did not settle", not "failed".
FREEZE_TIMEOUT_S = 60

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
    # Empty until the entry is read back out of the stream, where the id is
    # derived (`criterion_id`). Nothing INTERPRET emits carries one, because
    # the id names a *slot* in this run's criteria rather than anything the
    # model chose, exactly as `plan` derives a `v_...` for a verify the model
    # only gave a command for. Defaulted so every existing constructor call
    # (`_validate_args`, and six test modules) is unchanged.
    criterion_id: str = ""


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
    # Criteria whose command the run's own shell will not parse: (criterion,
    # command, the shell's complaint). Diverted to assumptions like `gaps`, and
    # kept apart from them because "no command exists" and "this command is not
    # a command" are different things to tell an operator.
    unparseable: tuple[tuple[str, str, str], ...] = ()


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
    unparseable: tuple[tuple[str, str, str], ...] = ()


def _validate_args(args: dict[str, Any], *, shell: str | None = None) -> _SpecArgs:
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
    # Asked of the run's own shell, and only when the caller could say which
    # one that is. `-n` reads the command and runs nothing, so this is exact
    # rather than a rule of thumb and safe to point at anything
    # (`verify.syntax_error`). A criterion the shell will not parse is not a
    # runnable command, so it goes where every other unrunnable criterion
    # goes; leaving it in `## Acceptance` would mean an ending judged on a
    # check that could never execute.
    unparseable: list[tuple[str, str, str]] = []
    if shell is not None:
        parses: list[AcceptanceEntry] = []
        for entry in commanded:
            complaint = verify.syntax_error(entry.command, shell=shell)
            if complaint is None:
                parses.append(entry)
            else:
                unparseable.append((entry.criterion, entry.command, complaint))
        commanded = parses
    if not commanded:
        raise NoFalsifiableAcceptance(
            "no acceptance criterion carries a runnable command; "
            "a spec whose acceptance cannot fail is not a spec"
            + (
                f" ({len(unparseable)} carried a command {shell} cannot parse)"
                if unparseable
                else ""
            )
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
        unparseable=tuple(unparseable),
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

    Last of all, ``interpret.completed``, carrying the acceptance criteria.
    That event is what the run's ending reads back to decide whether the goal
    verified (``run_acceptance``, ``lifecycle.goal_verdict``), so it is emitted
    only once every file is on disk and every assumption row is in: it says
    INTERPRET completed, and a call that then fails has not.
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
    # The run's own recorded shell (schema v20), never a fresh probe: the
    # criterion parsed here is the criterion `run_acceptance` executes, and two
    # probes are two answers. A run row without one reads back as `/bin/sh`,
    # which is what those runs execute under.
    shell = verify.shell_for_run(conn, run_id)
    spec = _validate_args(call.arguments, shell=shell)

    gap_assumptions = tuple(
        Assumption(
            ambiguity=f"acceptance criterion lacks a runnable command: {criterion}",
            choice="record as an acknowledged gap, not an ## Acceptance entry",
            rejected="writing an acceptance entry that cannot fail",
            reversal_cost="cheap",
        )
        for criterion in spec.gaps
    ) + tuple(
        Assumption(
            ambiguity=(
                f"acceptance criterion's command does not parse under {shell}:"
                f" {criterion}"
            ),
            choice=(
                "record as an acknowledged gap, not an ## Acceptance entry;"
                f" the shell said: {complaint}"
            ),
            rejected=(
                "keeping an acceptance entry whose command cannot run, and"
                " judging the run's ending on it"
            ),
            reversal_cost="cheap",
        )
        for criterion, _command, complaint in spec.unparseable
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

    # SCHEMA.md §3's `interpret.completed`, registered since the registry
    # existed and written by nothing until now. Its three documented fields are
    # mode, disposition and acceptance_count; `acceptance` is the fourth and
    # the load-bearing one, because it is what makes the criteria readable at
    # the end of the run without reparsing SPEC.md, which an `adopt` run never
    # writes and a human's own file need not resemble.
    #
    # Last, after every file is on disk and every assumption row is in: the
    # event says INTERPRET completed, so it must not be written by a call that
    # then fails.
    append_event(
        conn,
        events_path(root),
        run_id,
        "interpret.completed",
        data={
            "mode": spec.mode,
            "disposition": decision,
            "acceptance_count": len(spec.acceptance),
            "acceptance": [
                {"criterion": entry.criterion, "command": entry.command}
                for entry in spec.acceptance
            ],
            "gaps": len(spec.gaps) + len(spec.unparseable),
            "shell": shell,
        },
    )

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
        unparseable=spec.unparseable,
    )


# --- the acceptance criteria, executed --------------------------------------


@dataclass(frozen=True)
class AcceptanceRun:
    """One criterion's command, and what happened when the run ended.

    ``exit_code`` is ``None`` exactly when the command never executed, and
    ``complaint`` then carries the shell's own words. The two are kept apart
    all the way to the operator, because "this criterion failed" and "this
    criterion could not be attempted" are different diagnoses and a harness
    that reports the second as the first sends a reader to look at their own
    work for a defect in ours.
    """

    criterion: str
    command: str
    exit_code: int | None
    complaint: str | None = None
    criterion_id: str = ""

    @property
    def ran(self) -> bool:
        return self.exit_code is not None

    @property
    def passed(self) -> bool:
        return self.exit_code == 0


@dataclass(frozen=True)
class AcceptanceVerdict:
    """What the run's acceptance criteria said, and whether they said anything."""

    results: tuple[AcceptanceRun, ...]
    shell: str
    # Criteria that also passed at freeze, before any item had done work. Empty
    # on every run before schema v24 and on every run whose freeze pass found
    # nothing already true. See `freeze_baseline` for what it does and does not
    # prove.
    passed_at_freeze: tuple[str, ...] = ()
    # Criterion ids this verdict does not count, either way (2026-08-05). Set by
    # `lifecycle.discount_vacuous`, which owns the rule and is the only place
    # the run's disposition is read; empty here so that a verdict built by hand
    # counts everything, which is what every test that predates this expects.
    vacuous: tuple[str, ...] = ()

    @property
    def known(self) -> bool:
        """Were there any criteria to execute at all?

        False for every run frozen before schema v21, and for any run built
        without INTERPRET (the tests do this constantly). INTERPRET refuses an
        interpretation with no commanded criterion, so a real run started after
        v21 always has some.

        Deliberately about ``results`` and not ``counted``: "this run recorded
        no criteria" and "this run's criteria all turned out to attest to
        nothing" are different facts and are answered differently below. The
        first falls back to ``mode``; the second must not.
        """
        return bool(self.results)

    @property
    def counted(self) -> tuple[AcceptanceRun, ...]:
        """The criteria this verdict is made of, vacuous ones removed.

        Every result is still recorded, streamed and rendered. This is only
        which of them the numerator, the denominator and the verdict are built
        from.
        """
        return tuple(r for r in self.results if r.criterion_id not in self.vacuous)

    @property
    def judgeable(self) -> bool:
        """Is there anything left to judge?

        False when a run recorded criteria and every one of them dropped out.
        """
        return bool(self.counted)

    @property
    def verified(self) -> bool:
        """Every counted criterion executed and exited 0.

        Vacuously true with no criteria at all, which is why callers ask
        ``known`` first. A criterion that could not be attempted is not a pass:
        nothing was proved by it, and the point of this whole path is that an
        unproved goal is not a verified one.

        **Not vacuously true when every criterion was discounted.** That run
        had criteria, ran them, and is left with nothing that says anything
        about what it built; reporting success there would be the defect this
        whole mechanism exists to name, arrived at by a different road.
        """
        if self.known and not self.judgeable:
            return False
        return all(result.passed for result in self.counted)

    def summary(self) -> dict:
        """The `run.ended` payload's ``acceptance`` key.

        The counts an operator reads first, then the criteria that spoiled it,
        named in full. Passing criteria are counted and not listed: they are
        the boring case and the stream already has one ``acceptance.ran`` per
        criterion for anyone who wants them all.

        ``criteria`` and ``passed`` are the *counted* ones (2026-08-05), so a
        discounted criterion leaves both sides of the fraction rather than
        inflating them equally. It is named in full under ``vacuous``, which
        appears only when there is one, and the recorded total is therefore
        ``criteria + len(vacuous)`` rather than a fourth number to keep in step.
        """
        counted = self.counted
        failed = [r for r in counted if r.ran and not r.passed]
        unrunnable = [r for r in counted if not r.ran]
        vacuous = [r for r in self.results if r.criterion_id in self.vacuous]
        summary = {
            "criteria": len(counted),
            "passed": sum(1 for r in counted if r.passed),
            "verified": self.verified if self.known else None,
            "shell": self.shell,
            "failed": [
                {
                    "criterion": r.criterion,
                    "command": r.command,
                    "exit_code": r.exit_code,
                    # The id `plimsoll amend-acceptance --criterion` takes. A
                    # failing criterion is the only one anybody has cause to
                    # correct, and an operator told which criterion failed but
                    # not what to name it has been sent to grep the stream.
                    "criterion_id": r.criterion_id,
                }
                for r in failed
            ],
            "unrunnable": [
                {
                    "criterion": r.criterion,
                    "command": r.command,
                    "complaint": r.complaint,
                    "criterion_id": r.criterion_id,
                }
                for r in unrunnable
            ],
        }
        if vacuous:
            # Named in full, not counted by id: this is the bucket a reader
            # goes to when the denominator is smaller than the number of
            # criteria the run froze, and "which six" is the question they
            # have. `criterion_id` because `amend-acceptance` is what a reader
            # who thinks the criterion was worth keeping will want next.
            summary["vacuous"] = [
                {
                    "criterion": r.criterion,
                    "command": r.command,
                    "criterion_id": r.criterion_id,
                }
                for r in vacuous
            ]
        if self.passed_at_freeze:
            # Only when there is something to say. A key that is `[]` on every
            # healthy run is a key readers learn to skip.
            summary["passed_at_freeze"] = list(self.passed_at_freeze)
        return summary


def criterion_id(run_id: str, ordinal: int) -> str:
    """The id of the ``ordinal``-th criterion INTERPRET recorded for this run.

    Mechanical and derived, never model-chosen, exactly as ``plan`` mints a
    ``v_...`` for a verify the model supplied only a command for. It names a
    *slot* rather than a string, so a criterion keeps its identity when its
    command is corrected, which is what makes "this criterion was amended"
    and "this criterion failed" statements about the same thing.

    Derived rather than stored so that every run in every existing database
    already has one: the criteria were emitted as a bare list and nothing
    could go back and number them.
    """
    digest = hashlib.sha256(f"{run_id}:acceptance:{ordinal}".encode()).hexdigest()
    return f"a_{digest[:12]}"


def amended_criterion_id(run_id: str, seq: int) -> str:
    """The id of the ``seq``-th correction made to this run's criteria.

    A replacement gets a new id rather than inheriting the one it supersedes,
    which is ``amend.verify_id``'s rule and it is the same rule for the same
    reason: a second correction must name the heir, so a chain reads forwards
    and "which command was this receipt earned against" has one answer.
    """
    digest = hashlib.sha256(f"{run_id}:acceptance:amend:{seq}".encode()).hexdigest()
    return f"a_{digest[:12]}"


def _amendments(conn: sqlite3.Connection, run_id: str) -> list[dict]:
    """Every ``acceptance.amended`` payload for this run, oldest first."""
    return [
        json.loads(row[0])
        for row in conn.execute(
            "SELECT data FROM event WHERE run_id = ? AND type = 'acceptance.amended'"
            " ORDER BY seq",
            (run_id,),
        )
    ]


def superseded_criteria(conn: sqlite3.Connection, run_id: str) -> dict[str, str]:
    """Criterion ids a later amendment has replaced, mapped to their heir."""
    return {
        data["supersedes"]: data["criterion_id"]
        for data in _amendments(conn, run_id)
        if data.get("supersedes")
    }


def recorded_acceptance(
    conn: sqlite3.Connection, run_id: str
) -> tuple[AcceptanceEntry, ...]:
    """This run's acceptance criteria, read back from ``interpret.completed``.

    The event is the store. There is no column and no table, for the reason
    ``lifecycle._emit_run_started_once`` gives for the capacity pin: this is an
    observation of one moment in the run, it needs no index and nothing updates
    it. Reading state back out of the stream is how ``check_run_ceiling`` knows
    which multiples it has already alerted and how ``audit.commits_since_audit``
    finds its window, so it is the established shape here rather than a new one.

    Empty for a run that never went through INTERPRET, and for every run frozen
    before this event was emitted. That is a real answer and not a failure:
    those runs recorded no criteria, and the ending says so rather than
    inventing a verdict.

    **Corrections are folded in here** (schema v24), which is what makes this
    the one read path worth having: every caller that asks what the criteria
    are gets the corrected ones, and nothing downstream has to remember to
    ask a second question. ``interpret.completed`` is not edited and never
    could be: the event says what INTERPRET said, and that stays true. An
    ``acceptance.amended`` event says what was later established about one of
    them, and this replaces the entry it supersedes, in stream order, so a
    chain of corrections resolves to its last link. The pattern is
    ``finding.supersedes``: the superseded statement survives in full and the
    live view skips it.

    Only the *command* is replaced. The criterion's text is carried forward
    from the entry being superseded and is not a parameter of the amendment
    anywhere in this codebase, which is the line between correcting a wrong
    check and rewriting the goal it checks. An agent that could restate the
    criterion could pass any run by lowering what it asked for, and the freeze
    exists precisely so it cannot.
    """
    row = conn.execute(
        "SELECT data FROM event WHERE run_id = ? AND type = 'interpret.completed'"
        " ORDER BY seq DESC LIMIT 1",
        (run_id,),
    ).fetchone()
    if row is None:
        return ()
    recorded = json.loads(row[0]).get("acceptance") or []
    entries = [
        AcceptanceEntry(
            criterion=entry["criterion"],
            command=entry["command"],
            criterion_id=criterion_id(run_id, ordinal),
        )
        for ordinal, entry in enumerate(
            e for e in recorded if e.get("criterion") and e.get("command")
        )
    ]
    for data in _amendments(conn, run_id):
        for index, entry in enumerate(entries):
            if entry.criterion_id == data.get("supersedes"):
                entries[index] = AcceptanceEntry(
                    criterion=entry.criterion,
                    command=data["command"],
                    criterion_id=data["criterion_id"],
                )
                break
    return tuple(entries)


def _execute_criteria(
    conn: sqlite3.Connection,
    path: str | Path,
    run_id: str,
    root: str | Path,
    *,
    now: int,
    phase: str,
    timeout_s: int,
) -> AcceptanceVerdict:
    """Execute this run's live criteria once and record what each one did.

    Shared by the three moments a criterion is ever executed: the freeze
    baseline, the run's ending, and a recheck after a correction. One body,
    because three copies of the verify envelope is how a check comes to be run
    under different rules depending on who asked, and the whole point of
    reading these results against each other is that they are comparable.

    The shell is the run's recorded one and the command is parsed before it is
    executed, both through ``verify``: same binary, same envelope, same
    sandbox, and the same treatment of a hang (exit 124). A command that will
    not parse is recorded as not run, never as failed.
    """
    shell = verify.shell_for_run(conn, run_id)
    root = Path(root)
    event_type = "acceptance.baseline" if phase == "freeze" else "acceptance.ran"
    results: list[AcceptanceRun] = []
    for entry in recorded_acceptance(conn, run_id):
        complaint = verify.syntax_error(entry.command, shell=shell)
        if complaint is None:
            # `verify._run_shell` by name, as `amend` borrows it and for the
            # same reason: it is where the verify envelope lives, and a second
            # copy would judge the run's own goal in a weaker sandbox than the
            # one every item's verify was judged in.
            exit_code, output = verify._run_shell(
                entry.command, root, timeout_s, shell=shell
            )
        else:
            exit_code, output = None, complaint
        results.append(
            AcceptanceRun(
                criterion=entry.criterion,
                command=entry.command,
                exit_code=exit_code,
                complaint=complaint,
                criterion_id=entry.criterion_id,
            )
        )
        # Imported here for the reason `record_assumption` is: `receipts` is
        # further down the same stack and only this function needs it.
        from plimsoll.receipts import output_tail

        tail, truncated = output_tail(output)
        # No duration on the event, deliberately: `verify.ran` carries none
        # either (the receipt behind it is where an item's timings live), and
        # a wall-clock reading in the payload would make two identical runs
        # produce two different streams, which `test_executor_protocol`
        # compares byte for byte to prove the executor seam changes nothing.
        append_event(
            conn,
            path,
            run_id,
            event_type,
            data={
                "criterion": entry.criterion,
                "command": entry.command,
                "exit_code": exit_code,
                "ran": complaint is None,
                "shell": shell,
                "ran_at": now,
                "output_tail": tail,
                "output_truncated": truncated,
                # Which criterion this was, so a later correction and this
                # execution are statements about the same slot, and which of
                # the three moments it was, so an ending and a recheck of the
                # same run are never counted as one another.
                "criterion_id": entry.criterion_id,
                "phase": phase,
            },
        )
    return AcceptanceVerdict(results=tuple(results), shell=shell)


def passed_at_freeze(conn: sqlite3.Connection, run_id: str) -> tuple[str, ...]:
    """Criterion ids that already passed at freeze, before any item worked.

    Read back rather than carried, because the freeze pass and the ending are
    separated by the whole run and, on a detached run, by a process boundary.
    """
    return tuple(
        json.loads(row[0])["criterion_id"]
        for row in conn.execute(
            "SELECT data FROM event WHERE run_id = ? AND type = 'acceptance.baseline'"
            " ORDER BY seq",
            (run_id,),
        )
        if json.loads(row[0]).get("exit_code") == 0
    )


def freeze_baseline(
    conn: sqlite3.Connection,
    path: str | Path,
    run_id: str,
    root: str | Path,
    *,
    now: int,
) -> AcceptanceVerdict:
    """Execute the criteria once at freeze, before any item has done work.

    The cheap prevention, and its limits are worth stating precisely because
    they are narrow. On a ``create`` run the tree is empty when this runs, so
    a criterion that *passes* here has asserted nothing about the work the run
    is about to do, which is SPEC.md §3 rule 3's negative control ("a
    verification that has never failed is not evidence") asked one level up,
    of the run's own goal. It is recorded on the ending
    (``AcceptanceVerdict.passed_at_freeze``) and reaches the operator there.

    What it does **not** catch is the defect that motivated the correction
    path beside it. Run ``r_43aca2c63ab3``'s sixteenth criterion failed at
    freeze, correctly, because nothing was built; it then failed at the end,
    incorrectly, because its predicate was inverted. Freeze-to-end is
    fail-then-fail either way, and no reading of that pair distinguishes a
    wrong check from an unmet goal. This is prevention for a different defect
    (a criterion that cannot fail) that happens to be cheap enough to take.

    Never a refusal, and it must not become one. On an ``adopt`` or ``extend``
    run against an existing tree, passing at freeze is the ordinary case and
    frequently the point: the criteria describe an end state some of which
    already holds. Refusing there would stop exactly the runs the harness is
    best at.

    ``FREEZE_TIMEOUT_S``, not the ending's ten minutes. A criterion is often a
    whole test suite and this is a pass whose result decides nothing, so it is
    bounded to something an operator will not notice; a criterion that needs
    longer than a minute against an unbuilt tree records exit 124, which reads
    as "did not settle" and is the honest answer.
    """
    return _execute_criteria(
        conn,
        path,
        run_id,
        root,
        now=now,
        phase="freeze",
        timeout_s=FREEZE_TIMEOUT_S,
    )


def run_acceptance(
    conn: sqlite3.Connection,
    path: str | Path,
    run_id: str,
    root: str | Path,
    *,
    now: int,
) -> AcceptanceVerdict:
    """Execute this run's acceptance criteria and record what they did.

    Called once, by ``lifecycle.run_loop``, at the point the run would
    otherwise end: the queue is empty, every item ticked, and on an open run
    the frontier has declined to grow. Every criterion is attempted, including
    the ones after the first failure, because unlike an item's verify chain
    these are not steps in a sequence and an operator deciding what to do next
    wants the whole picture rather than the first thing to break.

    The criteria are the *live* ones (``recorded_acceptance`` folds in any
    correction), so a criterion amended while the run was still going is
    executed here in its corrected form and the ending it earns is honest
    without anything further being recorded. That is the whole of what an
    amendment does to a live run, and it is deliberately all of it: the run is
    still able to act on the correction, so the correction takes effect in the
    ordinary way rather than as an annotation.

    Cost: shell, not model. Each criterion is one ``<shell> -n`` and at most
    one execution of a command INTERPRET wrote as a check, which is the same
    class of thing as an item's verify and is measured in milliseconds unless
    the criterion itself is a whole test suite. Nothing here calls a backend.

    ``now`` is the recording timestamp, passed in and never clocked here.
    """
    verdict = _execute_criteria(
        conn,
        path,
        run_id,
        root,
        now=now,
        phase="ending",
        timeout_s=ACCEPTANCE_TIMEOUT_S,
    )
    return AcceptanceVerdict(
        results=verdict.results,
        shell=verdict.shell,
        passed_at_freeze=passed_at_freeze(conn, run_id),
    )


def recheck_acceptance(
    conn: sqlite3.Connection,
    path: str | Path,
    run_id: str,
    root: str | Path,
    *,
    now: int,
) -> AcceptanceVerdict:
    """Ask the corrected criteria again, on a run that has already ended.

    **The run row does not move.** ``run.end_reason`` still says what the run
    earned at the moment it stopped, and that remains a true statement about a
    moment that existed: those criteria, that tree, that verdict. A run that
    silently became ``goal_verified`` weeks later would be a worse record than
    one that stayed wrong, because nothing would then distinguish a goal that
    was met from a goal whose test was rewritten until it passed.

    This is ``amend.unpark``'s rule at the run level, and the precedent is
    exact: an amendment after the end is legal, the *transition* it would
    otherwise cause is refused, and the correction lands beside the original
    as a later, dated statement. What ``unpark`` refuses for an item's state,
    this refuses for the run's verdict.

    ``acceptance.rechecked`` carries the verdict the corrected criteria would
    have earned (``would_be``), which is the actionable number, alongside
    ``amendments``: how many criteria this run has had corrected, so that
    "16 of 16" read months later cannot be mistaken for what the run originally
    claimed. Per-criterion detail lands as ``acceptance.ran`` with
    ``phase: "recheck"``, so the two executions of the same criterion are
    comparable and are never counted as one another.
    """
    verdict = _execute_criteria(
        conn,
        path,
        run_id,
        root,
        now=now,
        phase="recheck",
        timeout_s=ACCEPTANCE_TIMEOUT_S,
    )
    # Imported here rather than at module scope: `lifecycle` imports this
    # module, so the reverse edge at import time would close a cycle. The
    # verdict rule is `goal_verdict`'s and is not restated here, because two
    # copies of it would be two answers to "what would this run have earned".
    # `discount_vacuous` is the same import for the same reason, and applies
    # here for the same reason again: a recheck that counted what the ending
    # discounted would answer that question differently from the ending.
    from plimsoll.lifecycle import discount_vacuous, goal_verdict

    verdict = discount_vacuous(conn, run_id, verdict)
    mode = conn.execute("SELECT mode FROM run WHERE id = ?", (run_id,)).fetchone()[0]
    append_event(
        conn,
        path,
        run_id,
        "acceptance.rechecked",
        data={
            **verdict.summary(),
            "would_be": goal_verdict(mode, verdict),
            "amendments": len(_amendments(conn, run_id)),
            "rechecked_at": now,
        },
    )
    return verdict
