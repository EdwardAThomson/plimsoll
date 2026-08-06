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

**A criterion can assert nothing** (2026-08-05). Three runs put the number on
it. ``r_96187080b710`` froze 13 criteria and 1 was already true before any work
started; ``r_4ee74497d0f8`` 18 and 2; ``r_82a8ccd47e77`` 22 and 6. All three
were ``create`` runs, so the tree those criteria passed against was empty, and
a criterion that holds of nothing has said nothing about the thing the run is
going to build. The shape is consistent and it is a shape, not a mood: a
criterion that **quantifies over a set is vacuously true when the set is
empty**. "no third-party imports anywhere", "the sources compile cleanly",
"no test depends on wall-clock time", "no binary assets are committed": each of
them globs a package that does not exist yet, finds nothing, reports success.
They are the criteria that read most rigorous and assert least.

``freeze_baseline`` already saw every one of them and reported. Reporting was
not enough, so three things change here and the split between them is worth
being honest about.

- ``unfalsifiable_reason`` is a static read of the *command*, and it needs no
  tree and no model call: a command whose last top-level stage is ``echo``,
  ``printf``, ``true`` or ``:``, reached by ``;``, a newline, ``||`` or a
  pipe, exits 0 whatever happened before it. ``r_82a8ccd47e77``'s "the start
  command boots the game" ended ``; echo "exit=$?"`` and could not fail on any
  tree, so this one is disposition-blind and applies on all three.
- The **empty-tree probe** executes the criteria at the moment the model emits
  them, one step earlier than the freeze baseline, and only when
  ``probes_the_tree`` says so: the run is ``create`` *and* ``_tree_is_unbuilt``
  says the target directory holds no work to be right about. Both conditions
  are load-bearing and the second is the one doing the work: ``adopt`` and
  ``extend`` require an inventory entry, an inventory entry is a file, and a
  tree with a file in it is not unbuilt. That is why this cannot fire on the
  runs where passing early is ordinary. The answer is recorded on
  ``interpret.completed`` as ``probed``, because the ending needs it and cannot
  re-measure: `lifecycle.discounts_vacuous` gates the verdict-time discount on
  the same fact, so the two mechanisms cannot disagree about one run.
- What a probe finds is not refused outright. It is handed back
  (``revise_acceptance``, one further turn, criteria only; the goal, mode and
  scope of the run are not up for revision by the step being told its checks
  are weak), and what is still vacuous after that becomes an acknowledged gap,
  exactly where an uncommanded criterion and an unparseable one already go. If
  nothing survives, ``VacuousAcceptance`` refuses the interpretation before a
  single file is written and before any checklist is frozen, which is the same
  judgement ``NoFalsifiableAcceptance`` makes about a spec with no commands at
  all.

The prompt asks for a criterion plus ``fails_today``, the reason it exits
non-zero right now. That field is required in the tool schema and optional in
``_validate_args``, deliberately: it is a question put to the model, not a
contract the harness can check, and every pre-existing caller and test emits
acceptance without it. Its value is that a model made to write down why a
criterion fails today has to look at today, and that when the probe disagrees
with what it wrote the disagreement can be quoted back verbatim.
"""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
from dataclasses import dataclass, replace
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

# One acceptance criterion, shared by `emit_spec` and `revise_acceptance` so
# the second call cannot be answered in a weaker shape than the first.
#
# `fails_today` is required *here*, where the model reads it, and not in
# `_validate_args`, which accepts an entry without it. That asymmetry is
# deliberate and is the honest description of what the field is: a question the
# harness puts to the model, whose answer it cannot verify and will not pretend
# to. Enforcing its presence would break every caller that predates it and
# would buy nothing, since any non-empty string satisfies a presence check. Its
# worth is that writing down why a criterion fails *today* is work that cannot
# be done without looking at today, and that when the probe below disagrees
# with the answer, the disagreement is quotable back to its author.
ACCEPTANCE_ITEM_SCHEMA: dict[str, Any] = {
    "type": "object",
    "required": ["criterion", "fails_today"],
    "properties": {
        "criterion": {"type": "string"},
        "command": {
            "type": "string",
            "description": (
                "Runnable check whose exit status is the entire verdict. Omit "
                "only if no honest command can exist; the criterion is then "
                "recorded as an acknowledged gap rather than something the run "
                "is judged on. A command that checks something weaker instead "
                "is worse than the admitted gap."
            ),
        },
        "fails_today": {
            "type": "string",
            "description": (
                "Why this command exits non-zero against the target directory "
                "as it stands right now, before any work. The harness executes "
                "every criterion before the checklist is frozen: one that "
                "already exits 0 is handed back to you once and then dropped."
            ),
        },
    },
}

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
                "items": ACCEPTANCE_ITEM_SCHEMA,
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
                            "description": (
                                "Command that re-derives the fact. This is"
                                " where a precondition already true before the"
                                " run started belongs, never in acceptance."
                            ),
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

# The second call, offered exactly once and only when a criterion was found to
# assert nothing. Its schema is the whole argument: **only the criteria are up
# for revision**. The goal, the mode, the scope and the out-of-scope are not
# arguments here and cannot be restated by a step that has just been told its
# checks are weak, which is `recorded_acceptance`'s rule ("an agent able to
# restate what it is being judged on can pass any run") applied to the one
# moment where the harness itself invites a rewrite.
#
# `environment` is the one addition allowed, because the commonest honest
# repair is not a sharper command at all: a criterion that was true before the
# run started is an environment fact filed in the wrong section, and the fix is
# to move it to the section that is for facts (`r_82a8ccd47e77`'s "the pinned
# interpreter exists and has pygame importable").
REVISE_ACCEPTANCE_TOOL: dict[str, Any] = {
    "name": "revise_acceptance",
    "description": (
        "Re-emit the acceptance list, whole, after the harness executed your "
        "criteria against the target directory and found some of them already "
        "true. Include the criteria that were fine, unchanged. The goal, mode, "
        "scope and out-of-scope you already gave are fixed and are not "
        "arguments here."
    ),
    "input_schema": {
        "type": "object",
        "required": ["acceptance"],
        "properties": {
            "acceptance": {"type": "array", "items": ACCEPTANCE_ITEM_SCHEMA},
            "environment": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["fact", "probe"],
                    "properties": {
                        "fact": {"type": "string"},
                        "probe": {"type": "string"},
                    },
                },
                "description": (
                    "Facts to add to the environment section: where a "
                    "criterion that was already true actually belonged."
                ),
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


class VacuousAcceptance(InterpretError):
    """Every commanded criterion already holds, so none of them can be evidence.

    The same judgement ``NoFalsifiableAcceptance`` makes, about the same
    defect one layer in: there a criterion had no command, here every command
    exits 0 against a tree with nothing in it. Both mean the run has no way to
    end unverified, and a run that cannot fail its own acceptance is a run
    whose acceptance is decoration.

    Raised only when *nothing* survives. A checklist with some real criteria
    and some vacuous ones is not refused: the vacuous ones become acknowledged
    gaps and the run proceeds on what is left, because refusing there would
    throw away good criteria to punish bad ones.
    """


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
    # The model's answer to "why does this exit non-zero today". Recorded, not
    # enforced, and empty on every entry emitted before the field existed and
    # on every one whose author declined to answer. It is carried on
    # `interpret.completed` so a later reader can set what was claimed against
    # what the probe measured.
    fails_today: str = ""


@dataclass(frozen=True)
class VacuousCriterion:
    """A criterion the harness established could not be evidence, and why.

    ``reason`` is written to be read by whoever has to act on it: it names the
    mechanism that caught the criterion and what it observed, never "rejected
    by policy". The two mechanisms are the static one
    (``unfalsifiable_reason``, the command's exit status cannot be non-zero)
    and the dynamic one (``_already_true``, the command exited 0 against a tree
    with no work in it), and they are told apart in the text.

    ``outcome`` says what happened after the harness said so, and the three
    values are three different statements about whoever wrote the criterion:

    - ``withdrawn``: it was handed back, and its author removed or replaced it.
      The ordinary and much the best case, and the one where the run may end up
      with a *sharper* criterion in its place rather than one criterion fewer.
    - ``unchanged``: it was handed back with the reason, and came back exactly
      as it was. The author was told and stood by it, so the harness dropped it.
    - ``dropped``: it was never handed back, because the revision turn produced
      nothing usable or because the criterion was introduced by that turn. The
      offer is made once.
    """

    criterion: str
    command: str
    reason: str
    outcome: str = "dropped"  # "withdrawn" | "unchanged" | "dropped"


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
    # Criteria diverted for asserting nothing. A third species of the same
    # genus as `gaps` and `unparseable`, kept apart from both for the same
    # reason they are kept apart from each other: "no command exists", "this
    # is not a command" and "this command cannot fail" send an operator to
    # three different places.
    vacuous: tuple[VacuousCriterion, ...] = ()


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
    vacuous: tuple[VacuousCriterion, ...] = ()


def _split_acceptance(
    raw_acceptance: Any, *, shell: str | None, where: str
) -> tuple[
    tuple[AcceptanceEntry, ...], tuple[str, ...], tuple[tuple[str, str, str], ...]
]:
    """One acceptance list → (commanded, gaps, unparseable).

    Factored out of ``_validate_args`` because ``revise_acceptance`` returns
    the same shape and must be read under exactly the same rules. A second
    copy of this would be a second definition of what counts as a runnable
    criterion, and the revision would then be judged more leniently than the
    draft it replaced, which is the wrong direction for a correction path.
    """
    _require(isinstance(raw_acceptance, list), f"'{where}' must be a list")
    commanded: list[AcceptanceEntry] = []
    gaps: list[str] = []
    for item in raw_acceptance:
        _require(isinstance(item, dict), f"'{where}' entries must be objects")
        criterion = _str_field(item, "criterion", f"{where} entry")
        command = item.get("command")
        fails_today = item.get("fails_today")
        if isinstance(command, str) and command.strip():
            commanded.append(
                AcceptanceEntry(
                    criterion=criterion,
                    command=command.strip(),
                    fails_today=(
                        fails_today.strip() if isinstance(fails_today, str) else ""
                    ),
                )
            )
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
    return tuple(commanded), tuple(gaps), tuple(unparseable)


def _validate_args(args: dict[str, Any], *, shell: str | None = None) -> _SpecArgs:
    goal = _str_field(args, "goal", "emit_spec")
    mode = _str_field(args, "mode", "emit_spec")
    _require(mode in ("closed", "open"), f"mode must be 'closed' or 'open', got {mode!r}")
    mode_reason = _str_field(args, "mode_reason", "emit_spec")

    commanded, gaps, unparseable = _split_acceptance(
        args.get("acceptance"), shell=shell, where="acceptance"
    )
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


# --- criteria that assert nothing -------------------------------------------

# What the ledger tells an operator about each dropped criterion, keyed by
# `VacuousCriterion.outcome`. The distinction is worth the three lines: a
# criterion its author withdrew when told is a different event from one its
# author was told about and kept.
VACUOUS_OUTCOMES = {
    "withdrawn": (
        "it was put back to INTERPRET with that reason and withdrawn or"
        " replaced; whatever replaced it is in ## Acceptance"
    ),
    "unchanged": (
        "it was put back to INTERPRET with that reason, came back unchanged,"
        " and is recorded as an acknowledged gap rather than an ## Acceptance"
        " entry"
    ),
    "dropped": (
        "it is recorded as an acknowledged gap rather than an ## Acceptance"
        " entry, and got no revision: the offer is made once per run"
    ),
}

# A trailing stage that exits 0 whatever preceded it. `:` is the shell's own
# no-op; `echo` and `printf` fail only on a broken pipe, which no criterion is
# written to detect.
_NO_OP_HEADS = frozenset({"echo", "printf", "true", ":"})

# The separators after which such a stage swallows the exit status of the whole
# command. `&&` is deliberately absent and its absence is the point: `check &&
# echo ok` still exits non-zero when `check` does, so it is a perfectly good
# command and `r_82a8ccd47e77`'s `compileall -q rpg tests && echo compileall-ok`
# must not be flagged. The four below all replace the preceding status with the
# no-op's own 0.
_STATUS_SWALLOWING = frozenset({"", ";", "\n", "||", "|"})

# Pruned when deciding whether a tree holds work. Dot-entries are skipped
# wholesale (`.git`, `.plimsoll`, `.venv`, a `.gitignore` the operator dropped
# in) because none of them is the thing an acceptance criterion is about, and
# these three are the same argument for entries that happen not to start with
# a dot.
_NOT_WORK = frozenset({"venv", "node_modules", "__pycache__"})


def _trailing_command(command: str) -> tuple[str, str]:
    """(the separator before the last top-level stage, that stage).

    Quote-, escape- and substitution-aware, because every command this is
    pointed at is a one-liner with a Python program inside double quotes and a
    naive ``split(';')`` would find separators inside the program. The scanner
    tracks quoting, backslash escapes and ``$(`` nesting, and reports only what
    the shell would treat as a separator.

    ``verify.syntax_error`` is the standing argument against hand-parsing shell
    and it still holds, which is why this answers one narrow question rather
    than trying to understand the command: which stage's exit status does the
    shell hand back. ``sh -n`` cannot answer that, so it is asked here, and the
    scanner is deliberately conservative -- an unrecognised shape reports no
    separator, which yields the whole command as its own trailing stage and
    flags nothing unless the whole command is itself a no-op.
    """
    separator = ""
    start = 0
    quote = ""
    depth = 0
    index = 0
    length = len(command)
    while index < length:
        char = command[index]
        if quote:
            if char == "\\" and quote == '"':
                index += 2
                continue
            if char == quote:
                quote = ""
            index += 1
            continue
        if char == "\\":
            index += 2
            continue
        if char in "'\"":
            quote = char
            index += 1
            continue
        if command.startswith("$(", index):
            depth += 1
            index += 2
            continue
        if char == "(":
            depth += 1
            index += 1
            continue
        if char == ")":
            depth = max(0, depth - 1)
            index += 1
            continue
        if depth == 0:
            pair = command[index : index + 2]
            if pair in ("&&", "||"):
                separator, index = pair, index + 2
                start = index
                continue
            if char in ";|\n":
                separator, index = char, index + 1
                start = index
                continue
        index += 1
    return separator, command[start:].strip()


def unfalsifiable_reason(command: str) -> str | None:
    """Why this command's exit status cannot be non-zero, or None.

    The static half, and the only half that runs on every disposition: it reads
    the command and never the tree, so what it says is true of an ``adopt`` run
    against a full repository exactly as it is of an empty directory. A command
    that cannot report failure is not a check anywhere.

    ``r_82a8ccd47e77`` is the worked example. Its "the single documented start
    command boots the game" criterion ended ``; echo "exit=$?"``, so the status
    the harness read was ``echo``'s. It passed at freeze against an empty tree,
    it passed at the end, and it would have passed with the interpreter
    deleted.

    Narrow on purpose. This does not attempt to decide whether a command *can*
    fail in general, which is undecidable and would be a worse thing to guess
    at than to skip; it recognises the one syntactic shape where the answer is
    visible without running anything.
    """
    separator, tail = _trailing_command(command)
    if not tail or separator not in _STATUS_SWALLOWING:
        return None
    words = tail.split()
    head = words[0]
    if head == "exit" and words[1:] == ["0"]:
        pass
    elif head not in _NO_OP_HEADS:
        return None
    if separator == "":
        return f"the whole command is `{tail}`, which exits 0 whatever the tree holds"
    if separator == "||":
        return (
            f"the command ends `|| {tail}`, which converts any failure of the"
            " check into exit 0"
        )
    if separator == "|":
        return (
            f"the command's exit status is its last pipeline stage, `{tail}`,"
            " which is 0 however the stages before it went"
        )
    return (
        f"the command's last statement is `{tail}`, so the exit status the"
        " harness reads is that statement's and not the check's: it is 0"
        " however the check went"
    )


def _tree_is_unbuilt(root: str | Path) -> bool:
    """Does this directory hold nothing an acceptance criterion could be about?

    The gate on the probe below, and the reason the probe cannot fire on the
    runs where an early pass is ordinary. ``adopt`` and ``extend`` are reached
    only through a non-empty SURVEY inventory, an inventory entry is a file at
    the root, and a directory with a file in it is not unbuilt. So this is a
    *measurement* standing where an assumption would otherwise be: rather than
    reasoning that a ``create`` run implies an empty tree, it looks.

    That matters because ``classify_decision`` reads documentation, not code.
    A directory holding a package and no README classifies ``create``, and the
    criteria written for it may perfectly well be true of the code already
    there. This returns False for it, the probe does not run, and nothing is
    refused.

    Dot-entries are not work: ``.git``, ``.plimsoll``, ``.venv`` and a
    ``.gitignore`` are all things a run has or is given rather than things it
    builds.
    """
    for _dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [
            name
            for name in dirnames
            if not name.startswith(".") and name not in _NOT_WORK
        ]
        if any(not name.startswith(".") for name in filenames):
            return False
    return True


def probes_the_tree(decision: str, root: str | Path) -> bool:
    """Are this run's criteria executed against the tree at the moment they are written?

    The one place the two conditions are conjoined, so that the answer can be
    *recorded* rather than re-derived. `_sharpen_acceptance` gates the probe on
    it, `interpret` writes it to ``interpret.completed`` as ``probed``, and
    `lifecycle.discounts_vacuous` reads it back at the ending. Three readers,
    one rule, and the middle one is what makes the third possible: by the time
    the run ends the tree is full of the run's own work, so "was there anything
    here to be right about" is a question only the emission moment can answer.

    Before this was recorded the two halves disagreed on exactly one case. A
    ``create`` run against a directory that already holds code (``classify_decision``
    reads documentation, so a package with no README classifies ``create``)
    returns False here and its criteria are deliberately not probed, on the
    argument that they may perfectly well be true of the code already there.
    The ending discounted them anyway, keyed on the disposition alone: the
    mechanism that had measured the tree was overruled by the one that had not.
    """
    return decision == "create" and _tree_is_unbuilt(root)


def _already_true(
    entries: tuple[AcceptanceEntry, ...], root: str | Path, *, shell: str
) -> dict[int, str]:
    """Execute each criterion against the tree as it stands; map index → reason.

    The dynamic half. Same envelope as every other execution of a criterion
    (``verify._run_shell``, the run's own shell, the same sandbox, a hang as
    exit 124), because a criterion judged here under weaker rules than at the
    ending would be judged twice by two different standards.

    ``FREEZE_TIMEOUT_S`` rather than the ending's ten minutes, for the reason
    that constant gives: this decides nothing about the work, and a criterion
    still running after a minute against a tree with nothing in it has already
    answered the interesting part of the question. A criterion that times out
    records 124 and is *not* vacuous, which is the safe direction: a check we
    could not complete is not evidence against the check.

    Only pass or not-pass is read. The output is deliberately not carried into
    the reason: what makes a criterion vacuous is that it exited 0, and pasting
    the output of a command that found nothing adds length without adding a
    fact.
    """
    already: dict[int, str] = {}
    for index, entry in enumerate(entries):
        exit_code, _output = verify._run_shell(
            entry.command, Path(root), FREEZE_TIMEOUT_S, shell=shell
        )
        if exit_code == 0:
            already[index] = (
                "the command exits 0 against the target directory as it stands,"
                " before this run has built anything, so passing it at the end"
                " cannot be evidence that the work happened"
            )
            if entry.fails_today:
                already[index] += (
                    f". It was emitted with fails_today={entry.fails_today!r},"
                    " which the tree contradicts"
                )
    return already


def _judge_criteria(
    entries: tuple[AcceptanceEntry, ...],
    root: str | Path,
    *,
    shell: str,
    probe: bool,
) -> dict[int, str]:
    """Every criterion in ``entries`` that asserts nothing, with the reason.

    Static first and unconditionally, dynamic second and only when ``probe``,
    so the cheap check never waits on the expensive one and a command that
    cannot fail is named as such rather than as one that happened to pass.
    """
    reasons = {
        index: reason
        for index, entry in enumerate(entries)
        if (reason := unfalsifiable_reason(entry.command)) is not None
    }
    if probe:
        survivors = tuple(e for i, e in enumerate(entries) if i not in reasons)
        offsets = [i for i in range(len(entries)) if i not in reasons]
        for offset, reason in _already_true(survivors, root, shell=shell).items():
            reasons[offsets[offset]] = reason
    return reasons


def _revision_prompt(
    entries: tuple[AcceptanceEntry, ...], reasons: dict[int, str]
) -> str:
    """What the model is told about its own criteria, and what to do about it."""
    listed = "\n".join(
        f"- {entries[index].criterion}\n"
        f"  command: {entries[index].command}\n"
        f"  problem: {reasons[index]}"
        for index in sorted(reasons)
    )
    return (
        "The harness read the acceptance criteria you just emitted, and"
        " executed them against the target directory where it could. These"
        " assert nothing about what this run is going to build, for the reason"
        " given against each:\n\n"
        f"{listed}\n\n"
        "Call revise_acceptance once with the whole acceptance list. For each"
        " criterion listed above, do exactly one of:\n"
        "- sharpen it, so its command exits non-zero now and can only exit 0"
        " once the work exists. A criterion that quantifies over a set ('no X"
        " anywhere', 'every Y is Z') is vacuously true of an empty set; the"
        " repair is to assert in the same command that the set is not empty,"
        " and then assert the property of it.\n"
        "- move it into environment as a fact with a probe, if it is a"
        " precondition that was already true before this run started.\n"
        "- drop its command, if no honest command exists. It is then recorded"
        " as an acknowledged gap and the run is not judged on it. That is a"
        " better record than a command that checks something weaker.\n"
        "Carry the criteria that were not listed through unchanged. Anything"
        " still asserting nothing after this call is dropped from the"
        " checklist."
    )


def _sharpen_acceptance(
    spec: _SpecArgs,
    turn: Turn,
    *,
    root: str | Path,
    shell: str,
    probe: bool,
    call_id: str,
) -> _SpecArgs:
    """Find the criteria that assert nothing, offer one revision, divert the rest.

    Runs before a single file is written and before any checklist is frozen,
    which is the whole reason it is here rather than beside ``freeze_baseline``:
    at freeze the item rows exist and a refusal has something to undo, and at
    the ending it is far too late for anything but a report.

    **What each disposition does.** ``create`` on a tree with no work in it
    gets both halves: the static read of every command and the execution of
    every command against the tree. ``adopt`` and ``extend`` get the static
    half only, because on those the tree already contains work and a criterion
    that passes today is the ordinary case and frequently the point. A
    ``create`` run against a tree that already holds code (documentation is
    what ``classify_decision`` reads, so this is possible) gets the static half
    only as well, by the same argument. That gate is ``probes_the_tree``, whose
    answer the caller passes in as ``probe`` and also records, and it is a
    measurement rather than an inference from the disposition.

    The revision turn is offered once and its failure is not fatal. A reply
    with no ``revise_acceptance`` call, or one whose arguments do not validate,
    leaves the original criteria standing and the vacuous ones diverted, which
    is strictly the behaviour without this function minus the criteria that
    could not have been evidence. A second model turn is not worth a dead run.
    """
    reasons = _judge_criteria(spec.acceptance, root, shell=shell, probe=probe)
    if not reasons:
        return spec

    entries, gaps, unparseable, environment = (
        spec.acceptance,
        spec.gaps,
        spec.unparseable,
        spec.environment,
    )
    caught = tuple(
        VacuousCriterion(
            criterion=spec.acceptance[index].criterion,
            command=spec.acceptance[index].command,
            reason=reason,
        )
        for index, reason in sorted(reasons.items())
    )
    turn.add_tool_result(
        call_id,
        json.dumps(
            {
                "acceptance_criteria": len(entries),
                "assert_nothing": [
                    {
                        "criterion": entries[index].criterion,
                        "command": entries[index].command,
                        "reason": reasons[index],
                    }
                    for index in sorted(reasons)
                ],
            }
        ),
    )
    turn.add_user(_revision_prompt(entries, reasons))
    turn.tools = [REVISE_ACCEPTANCE_TOOL]
    response = turn.send()
    call = next(
        (c for c in response.tool_calls if c.name == "revise_acceptance"), None
    )
    if call is not None:
        try:
            new_entries, new_gaps, new_unparseable = _split_acceptance(
                call.arguments.get("acceptance"),
                shell=shell,
                where="revise_acceptance acceptance",
            )
            added = tuple(
                (
                    _str_field(item, "fact", "revise_acceptance environment entry"),
                    _str_field(item, "probe", "revise_acceptance environment entry"),
                )
                for item in (call.arguments.get("environment") or [])
                if isinstance(item, dict)
            )
        except MalformedSpecCall:
            # The revision is a correction offered to a step that already
            # produced a valid spec. A malformed one is not worth losing that
            # spec over, so it is dropped and the original criteria stand,
            # minus what was already established to assert nothing.
            new_entries = None
        if new_entries is not None:
            entries = new_entries
            gaps = gaps + new_gaps
            unparseable = unparseable + new_unparseable
            environment = environment + added
            revision = _judge_criteria(entries, root, shell=shell, probe=probe)
            still = {entries[index].command for index in revision}
            handed_back = {item.command for item in caught}
            # Three outcomes, and they are worth telling apart because they are
            # three different statements about whoever wrote the criterion.
            caught = tuple(
                replace(
                    item,
                    outcome="unchanged" if item.command in still else "withdrawn",
                )
                for item in caught
            ) + tuple(
                # Introduced by the revision itself and never handed back,
                # because the offer is made once.
                VacuousCriterion(
                    criterion=entries[index].criterion,
                    command=entries[index].command,
                    reason=reason,
                )
                for index, reason in sorted(revision.items())
                if entries[index].command not in handed_back
            )
            reasons = revision

    vacuous = spec.vacuous + caught
    kept = tuple(entry for index, entry in enumerate(entries) if index not in reasons)
    if not kept and not reasons:
        # The revision answered by dropping every command, so every criterion
        # is now an acknowledged gap. That is the older refusal's case exactly
        # and it keeps the older refusal's name.
        raise NoFalsifiableAcceptance(
            "the revised acceptance list carries no runnable command; a spec"
            " whose acceptance cannot fail is not a spec"
        )
    if not kept:
        detail = "\n".join(
            f"- {item.criterion}\n  command: {item.command}\n  {item.reason}"
            for item in vacuous
        )
        raise VacuousAcceptance(
            f"none of this interpretation's {len(vacuous)} commanded acceptance"
            " criteria can be evidence that the run did its work: each of them"
            " already holds, or cannot report a failure, before anything has"
            " been built. Nothing was written and no checklist was frozen. The"
            f" criteria, in full:\n{detail}"
        )
    return replace(
        spec,
        acceptance=kept,
        gaps=gaps,
        unparseable=unparseable,
        environment=environment,
        vacuous=vacuous,
    )


def _total_usage(usages: list[Usage]) -> Usage:
    """One Usage for a step that may have taken more than one turn.

    Returned unchanged when there was only one, so the single-turn path (every
    run that emitted no vacuous criterion, and every existing test) reports
    byte-identically to what it always did.

    Cost sums over the turns that reported one and stays ``None`` when none did,
    which is SPEC.md §12's rule: an unmetered backend reports no number, and 0.0
    would be a lie about a call that cost something.
    """
    if len(usages) == 1:
        return usages[0]
    costs = [usage.cost_usd for usage in usages if usage.cost_usd is not None]
    return Usage(
        prompt_tokens=sum(usage.prompt_tokens for usage in usages),
        completion_tokens=sum(usage.completion_tokens for usage in usages),
        cost_usd=sum(costs) if costs else None,
        model=usages[-1].model,
        unpriced_model=any(usage.unpriced_model for usage in usages),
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


# The acceptance rules the model is given, and the weakest part of this
# change: nothing tests wording, and asserting that an instruction is present
# in a string is close to worthless as a test. It is here because the mechanism
# beside it works better when the model knows it exists, and because a rule the
# harness enforces silently is a rule the model has to be caught by rather than
# taught. Rules 1 and 4 are the ones `_sharpen_acceptance` can actually check.
ACCEPTANCE_RULES = (
    "Acceptance criteria are what the run is judged on when it ends, and they"
    " are executed, not read: each command's exit status is the whole verdict."
    " Five rules, and the harness enforces the first and the fourth.\n"
    "1. A criterion that already holds asserts nothing. Before this run does"
    " any work, every command you give is executed against the target"
    " directory as it now stands. One that already exits 0 there is handed"
    " back to you once and then dropped from the checklist, because passing it"
    " at the end could not be evidence that the work happened.\n"
    "2. Watch the criterion that quantifies over a set: 'no third-party import"
    " anywhere', 'every test has a control', 'nothing depends on wall-clock"
    " time'. Over a tree that does not exist yet, each of those is vacuously"
    " true: the glob matches nothing, so nothing violates it. They read as the"
    " most rigorous entries on the list and assert the least. The repair is to"
    " assert in the same command that the set is not empty, then assert the"
    " property of it.\n"
    "3. State, per criterion, why its command exits non-zero today"
    " (fails_today). If you cannot say why it fails now, it is not yet a"
    " criterion.\n"
    "4. Never end a command with echo, printf, ': ' or '|| true'. The exit"
    " status the harness reads is the last stage's, so a trailing no-op makes"
    " the check unable to fail. 'check && echo ok' is fine; 'check; echo ok'"
    " is not.\n"
    "5. A fact that was already true before the run started and will stay true"
    " is an environment fact with a probe, not an acceptance criterion. A"
    " criterion you cannot honestly command at all: omit its command, and it"
    " is recorded as an acknowledged gap. Both of those are better records"
    " than an acceptance entry whose command checks something weaker than what"
    " it claims."
)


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
        f"{ACCEPTANCE_RULES}\n\n"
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
    """Drive the turn, validate the ``emit_spec`` call, write the §2 files.

    One turn, and a second only when ``_sharpen_acceptance`` found a criterion
    that could not be evidence and offered its author one chance to repair it.
    ``usage`` on the result covers every turn taken, never the first alone.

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
    # Before anything is written and before any checklist is frozen: a
    # criterion that cannot be evidence is caught at the moment it is emitted,
    # where the cost of noticing is a shell command and nothing has been built
    # to lose. `_sharpen_acceptance` says what each disposition gets.
    #
    # Measured here and not inside, because the answer outlives the call: it
    # goes onto `interpret.completed` below and the ending reads it back
    # (`lifecycle.discounts_vacuous`). By then the tree is full of the run's own
    # work and this question can no longer be asked.
    probed = probes_the_tree(decision, root)
    spec = _sharpen_acceptance(
        spec, turn, root=root, shell=shell, probe=probed, call_id=call.id
    )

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
    ) + tuple(
        Assumption(
            ambiguity=(
                "acceptance criterion asserts nothing about this run's work:"
                f" {' '.join(item.criterion.split())}"
            ),
            choice=f"{VACUOUS_OUTCOMES[item.outcome]}. Why: {item.reason}",
            rejected=(
                "keeping an acceptance entry that already held before the run"
                " started, and reporting the run's goal as verified when it"
                " passed"
            ),
            reversal_cost="cheap",
        )
        for item in spec.vacuous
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
                # `fails_today` appears only where the model gave one, so a
                # stream from a backend that predates the field is byte for
                # byte the stream it was before. `recorded_acceptance` reads
                # `criterion` and `command` and is indifferent to the rest.
                (
                    {"criterion": entry.criterion, "command": entry.command}
                    if not entry.fails_today
                    else {
                        "criterion": entry.criterion,
                        "command": entry.command,
                        "fails_today": entry.fails_today,
                    }
                )
                for entry in spec.acceptance
            ],
            "gaps": len(spec.gaps) + len(spec.unparseable),
            "shell": shell,
            # Whether the criteria above were executed against the target
            # directory at the moment they were written, which is true exactly
            # when this is a `create` run and the directory held no work
            # (`probes_the_tree`).
            #
            # Written on **every** disposition and in **both** states, unlike
            # `vacuous` below, and the difference is the point: absent means
            # "this interpretation predates the measurement", which is a third
            # answer and not a false. `lifecycle.discounts_vacuous` depends on
            # telling those apart, because a run recorded before this existed
            # must keep the rule it ended under.
            "probed": probed,
            # Same rule as `passed_at_freeze` on the ending: present only when
            # there is something to say, because a key that is `[]` on every
            # healthy run is a key readers learn to skip. What is here is what
            # was dropped and why, so the count above and the criteria the
            # model first wrote can be reconciled months later.
            **(
                {
                    "vacuous": [
                        {
                            "criterion": item.criterion,
                            "command": item.command,
                            "reason": item.reason,
                            "outcome": item.outcome,
                        }
                        for item in spec.vacuous
                    ]
                }
                if spec.vacuous
                else {}
            ),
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
        # Every turn this step took, not the first one. A run that was asked
        # to sharpen its criteria paid for two calls, and a step that reported
        # one of them would be an instrument that lies about money.
        usage=_total_usage(turn.usages),
        unparseable=spec.unparseable,
        vacuous=spec.vacuous,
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

    **Still run on a probed ``create`` run, and this is the second execution.**
    ``_already_true`` executed the same criteria a step earlier, against the
    same tree, under this same ceiling, so on those runs a criterion is executed
    twice before any item starts. That is deliberate, for three reasons and not
    one:

    - **It is not the same tree.** Between the probe and here, INTERPRET writes
      ``SPEC.md`` and ``ASSUMPTIONS.md`` and PLAN writes ``checklist.yaml``. A
      criterion that was false when the model wrote it and is true now is true
      because the *harness* wrote a file, which is as empty a pass as any and
      the probe cannot see it. This is the only mechanism that can.
    - **The probe does not run on three of the four cases.** ``adopt``,
      ``extend``, and ``create`` against a tree that already holds code all
      reach here with no earlier execution at all, so skipping this on the
      fourth would leave the machinery standing for the majority and special
      case the minority.
    - **It is the record, not just a check.** ``acceptance.baseline`` is what
      `passed_at_freeze` reads, and that feeds the ending's discount, `progress`
      and the terminal. Dropping the pass would drop the rows three renderings
      stand on.

    The cost is bounded by this function's own ceiling either way: on a probed
    run every surviving criterion has already been measured to exit non-zero
    inside a minute against a tree with nothing in it, so the worst case is that
    minute twice, not a full suite twice.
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
