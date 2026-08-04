"""PLAN and freeze — checklist.yaml → item/verify_cmd/item_dep, frozen=1
(core-plan #9, SCHEMA.md §§1–2).

One model turn against the seam (`turn.Turn`), one tool: the model must call
``emit_checklist`` with structured arguments; the harness validates them,
renders ``checklist.yaml``, loads the rows, and freezes. From that moment
**SQLite is authoritative and the file is a rendering** (§2) — which is what
makes "the model cannot tick a box" true rather than aspirational.

Decisions scoped to this item:

- **Ids and ordinals are mechanical.** The model emits statements and
  dependencies *as indices into its own list* (earlier entries only); the
  harness assigns ``i_<12 hex>`` ids (derived from run_id + ordinal, so faux
  runs are byte-stable) and ``ordinal`` = list position. The model never
  invents an id, so it cannot collide, dangle, or cycle by construction —
  yet all five §2 fatal validations are still implemented and run on every
  checklist (defense in depth, and `validate_checklist` is source-agnostic
  so a hand-built checklist gets the same scrutiny).
- **The five validations are typed fatal errors**, one class each, quoted
  from SCHEMA.md §2: unique ids / resolving deps, no cycles, agent items
  carry a verify command, ``bears_on`` non-empty on open runs, ``ordinal``
  topological.
- **Three further checks, of a different character**, each with its own call
  and error type and all run together by ``validate_freeze_judgements``:
  ``validate_dependency_justification`` refuses a dependency edge whose two
  items declare no file in common unless the edge states a ``reason`` (schema
  v16); ``validate_verify_targets`` refuses a verify reading
  ``<baseline>..HEAD``, a range that cannot contain the item's own commit
  because the harness commits after the verify passes;
  ``validate_negative_controls`` enforces SPEC.md §3's D13 amendment, a
  control on every ``build`` item's verify. The five are structural, these are
  judgements about whether the checklist can do what it claims. They refuse
  **once, listing everything**: a planner that must re-plan three times to
  learn three things is a worse door than one told everything at once. All
  three are evidenced by run r_8d33e3b4185c, which chained six unrelated items
  into a total order (nine hours lost) and wrote item i_c140e5bbe4ac's verify
  against its own unmade commit (blocked after two correct attempts).
- **A refused checklist is re-asked, up to ``MAX_PLAN_ATTEMPTS`` times.**
  ``plan_until_accepted`` catches ``ChecklistRefused``, hands PLAN every
  problem it was refused for, and asks again; the freeze event records how
  many attempts the frozen checklist took. Refusing at freeze is only cheap
  if something re-plans, and until this existed nothing did: the refusal
  reached ``cmd_run`` as a traceback and the run died with INTERPRET already
  paid for. Every attempt is pre-freeze, so the one-way freeze is untouched.
  A run refused on every attempt emits ``plan.refused`` (schema v17) and then
  raises: no checklist froze, so there is no ``plan.frozen`` to carry the
  history, and a preamble death that reached the stream not at all was a run
  whose only account of itself was a line on somebody's terminal.
- **YAML is hand-rendered** with JSON-quoted scalars (JSON strings are valid
  YAML) — no PyYAML dependency, consistent with the survey stamp parser.
  The stamp is ``interpret.render_stamp(regenerable=False)``, which
  ``survey.parse_stamp`` round-trips, so a later SURVEY classifies the file
  generated and the fail-safe overwrite rule keeps working.
- **Freeze is storage-enforced.** ``load_checklist`` inserts and freezes in
  one transaction; the schema-v3 triggers (db.py) make any later insert,
  delete, or statement/ordinal/verify change a database error, not an API
  courtesy.

``grow_frontier`` (core-plan #20) is the open-run counterpart: on an open run
rows may be added post-freeze (SCHEMA.md §1), but only through the same five
validations run on the merged set, with ``bears_on`` required and the
dead-end ledger (ruled-out findings) read first.
"""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from plimsoll import assembly, toolchain
from plimsoll import verify as verify_shell
from plimsoll.db import LIVE_VERIFY_SQL
from plimsoll.events import append_event, events_path
from plimsoll.interpret import (
    InterpretResult,
    RefusingHumanOverwrite,
    read_spec_bullets,
    render_stamp,
)
from plimsoll.presets import AutonomyRefused, Preset
from plimsoll.scope import in_scope
from plimsoll.survey import parse_stamp
from plimsoll.turn import Backend, Response, Turn, Usage

CHECKLIST_FILENAME = "checklist.yaml"

# PLAN calls per run, at most: the first, plus two after a refusal
# (``plan_until_accepted``). The bound is about what another call can add, not
# about model quality. Every retry carries the complete refusal
# (``ChecklistRefused.problems``, all of it, not the first line), and the three
# judgements were already stated at length in the first prompt, so a checklist
# refused twice on rules it has now been given three times is a planner not
# acting on instruction rather than one that got unlucky. Against that, each
# attempt is a whole model call on the longest prompt in the preamble: a
# refusal costs no work, which is the entire argument for refusing at freeze,
# but it is not free of money. Three is where those meet.
MAX_PLAN_ATTEMPTS = 3

ITEM_KINDS = ("build", "inquiry")
ITEM_OWNERS = ("agent", "HUMAN")

EMIT_CHECKLIST_TOOL: dict[str, Any] = {
    "name": "emit_checklist",
    "description": (
        "Emit the run checklist derived from the spec. Items are ordered: "
        "list an item only after everything it depends on, and give deps as "
        "zero-based indices of earlier items in this same list. Every "
        "agent-owned item needs at least one runnable verify command that "
        "would fail if the work were not done.\n\n"
        "DEPENDENCIES. An item depends on another only when it cannot be done "
        "or verified until that item's commit exists. Independent fixes in "
        "different files are not dependencies, however natural the reading "
        "order looks: chaining them makes one failure take "
        "out everything behind it, and one run lost nine hours that way when "
        "the first of six chained items blocked and five items that could all "
        "have run sat waiting on it. The checklist is refused at freeze if an "
        "edge joins two items whose declared scopes have no file in common. "
        "Where such a dependency is real (this item reads a document that one "
        "writes; its verify invokes a flag that one adds), give the edge as "
        "{depends_on: <index>, reason: '<why>'} and say so.\n\n"
        "PARALLELISM. Judge every inquiry item: does it actually need any "
        "other item's output, or is it only listed later out of habit? Set "
        "parallel=true on every inquiry item that does not. Investigations "
        "over separate sources, separate questions, or separate parts of one "
        "corpus are almost always independent, and running them one at a time "
        "wastes hours for no gain. Prefer parallel; serialise only where a "
        "real dependency exists, and if you serialise, the dep list is where "
        "you say so.\n"
        "A parallel item writes ONLY inside parts/<its own id>/ — it cannot "
        "see or touch a sibling's files while both run — so its verify must "
        "check its own directory and nothing else in the run root. It may "
        "read anything outside the run root freely.\n"
        "When you mark a group parallel, add a later item that depends on all "
        "of them and merges their directories into the deliverable. That "
        "triage item is ordinary work: not parallel, and it is where the run "
        "output is assembled.\n"
        "A BUILD ITEM MAY BE PARALLEL, and must then declare a scope. It does "
        "its work in a private checkout of the repository and its diff is "
        "applied to the real tree afterwards, one item at a time in checklist "
        "order, where its verify runs and its commit is made, so it writes "
        "wherever the work requires and there is no parts/ directory in it. "
        "The scope is what the run measures the item against, and an item "
        "that will not say what it touches cannot be marked parallel: that is "
        "refused here rather than downgraded. Two build items that will edit "
        "the same lines of the same file are the case this costs something "
        "for, because the second one's diff will not apply and it will redo "
        "its work; being wrong about it is not dangerous, only slow. So "
        "prefer parallel for build items whose scopes are disjoint, and "
        "serialise the ones that share a file, saying so in the dep reason.\n\n"
        "SHARED DOCUMENTS. If several items are each meant to add their own "
        "entry to ONE document (a ledger, a coverage table, a comparison "
        "matrix, a list of findings), do NOT put that document in their "
        "scopes. Every one of them would edit the same lines of the same "
        "file, which is the single largest source of conflict measured on "
        "this project's own runs: on one run 36 of 39 colliding pairs of "
        "items were one shared ledger, and three further runs show the same "
        "shape on three other documents. Instead give every contributing "
        "item assembles: ['THAT_DOCUMENT.md']. Each item then writes only "
        "parts/<its own id>/THAT_DOCUMENT.md, containing its own entry and "
        "nothing else, and the harness renders the whole document from every "
        "contributor's fragment in checklist order. An item that contributes "
        "nothing leaves no gap; a retry rewrites one fragment rather than "
        "adding a second entry. The harness puts nothing between fragments, "
        "so if the document needs a title or a table header, the "
        "lowest-ordinal contributor's fragment carries it. Do not also list "
        "the document in any item's scope: the checklist is refused at freeze "
        "if you do, because the render would overwrite what that item wrote."
    ),
    "input_schema": {
        "type": "object",
        "required": ["items"],
        "properties": {
            "items": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["statement", "kind", "owner", "verify"],
                    "properties": {
                        "statement": {
                            "type": "string",
                            "description": "One line, imperative.",
                        },
                        "kind": {"type": "string", "enum": list(ITEM_KINDS)},
                        "owner": {"type": "string", "enum": list(ITEM_OWNERS)},
                        "bears_on": {
                            "type": "string",
                            "description": (
                                "How this item serves the goal. Required on open runs."
                            ),
                        },
                        "deps": {
                            "type": "array",
                            "items": {
                                "anyOf": [
                                    {"type": "integer"},
                                    {
                                        "type": "object",
                                        "required": ["depends_on"],
                                        "properties": {
                                            "depends_on": {"type": "integer"},
                                            "reason": {
                                                "type": "string",
                                                "description": (
                                                    "Why this item cannot be done"
                                                    " or verified until that one's"
                                                    " commit exists. Required when"
                                                    " the two items declare no file"
                                                    " in common."
                                                ),
                                            },
                                        },
                                    },
                                ]
                            },
                            "description": (
                                "Zero-based indices of earlier items this one"
                                " depends on. A dependency means this item cannot"
                                " be done or verified until that item's commit"
                                " exists. Independent fixes in different files are"
                                " NOT dependencies. Use the object form"
                                " {depends_on: 2, reason: '...'} for a real"
                                " dependency between items that touch no file in"
                                " common."
                            ),
                        },
                        "parallel": {
                            "type": "boolean",
                            "description": (
                                "Inquiry items only. True when this item needs "
                                "no other item's output and can run beside its "
                                "siblings, writing only inside parts/<id>/. "
                                "Default false."
                            ),
                        },
                        "scope": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": (
                                "Optional glob patterns naming the files this "
                                "item may touch (a trailing '/' grants a "
                                "directory). Omit to leave the item unscoped. "
                                "Never name a document listed in any item's "
                                "'assembles'."
                            ),
                        },
                        "assembles": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": (
                                "Documents this item contributes ONE fragment "
                                "to, run-root-relative. The item writes only "
                                "parts/<its own id>/<document>; the harness "
                                "renders the whole document from every "
                                "contributing item's fragment, in checklist "
                                "order. Use this for any document several "
                                "items each add an entry to, instead of "
                                "putting it in their scopes."
                            ),
                        },
                        "verify": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "required": ["command"],
                                "properties": {
                                    "command": {
                                        "type": "string",
                                        "description": (
                                            "Runs BEFORE the item is committed,"
                                            " so it must assert on the working"
                                            " tree. A range ending at HEAD"
                                            " cannot contain this item's own"
                                            " commit and is refused."
                                        ),
                                    },
                                    "negative_control": {
                                        "type": "string",
                                        "description": (
                                            "Command that must exit non-zero. "
                                            "REQUIRED on build items (the "
                                            "checklist is refused at freeze "
                                            "without it); optional on inquiry "
                                            "items."
                                        ),
                                    },
                                    "assertion_regex": {
                                        "type": "string",
                                        "description": (
                                            "Extracts a count from stdout."
                                        ),
                                    },
                                },
                            },
                        },
                    },
                },
            },
        },
    },
}


class PlanError(Exception):
    """Base for PLAN failures — always typed, never a silent fallback."""


class MissingToolCall(PlanError):
    """The backend reply carried no ``emit_checklist`` tool call."""


class MalformedChecklistCall(PlanError):
    """``emit_checklist`` arguments do not satisfy the tool contract."""


class ChecklistValidationError(PlanError):
    """Base for the five §2 fatal validations."""


class DuplicateItemId(ChecklistValidationError):
    """Validation 1: every ``id`` unique."""


class DanglingDependency(ChecklistValidationError):
    """Validation 1: every ``deps`` entry resolves."""


class DependencyCycle(ChecklistValidationError):
    """Validation 2: no dependency cycles."""


class MissingVerifyCommand(ChecklistValidationError):
    """Validation 3: every ``agent`` item has at least one ``verify.command``."""


class MissingBearsOn(ChecklistValidationError):
    """Validation 4: ``bears_on`` non-empty on open runs."""


class OrdinalNotTopological(ChecklistValidationError):
    """Validation 5: ``ordinal`` is a topological order consistent with ``deps``."""


class UnjustifiedDependency(PlanError):
    """A dependency edge joins two items with no declared file in common.

    Deliberately **not** a ``ChecklistValidationError``. The five §2
    validations are structural facts about the graph, decidable and quoted
    from SCHEMA.md; this is a judgement about plausibility that can be wrong,
    carries an escape hatch (``reason``), and is raised from its own call
    (``validate_dependency_justification``) rather than from
    ``validate_checklist``. Anything catching ``ChecklistValidationError``
    means "this checklist is malformed" and should not start meaning "this
    checklist is implausible"; ``PlanError`` still catches both.
    """


class VerifyAssertsOwnCommit(PlanError):
    """A verify asks git for a commit the harness has not made yet.

    The loop runs `verify` before it stages and commits
    (``verify.run_verify``, then ``repo.stage_all``, then ``repo.commit_item``,
    in that order in ``loop.run_item``), so at verify time the item's own
    commit does not exist and cannot.
    A verify that greps ``<baseline>..HEAD`` for its own work asserts something
    that is false however correct the work is, and the freeze makes it
    permanent. Run r_8d33e3b4185c item i_c140e5bbe4ac did exactly that, did its
    work correctly, failed twice on the unsatisfiable assertion, and blocked.
    """


class MissingNegativeControl(PlanError):
    """A ``build`` item carries a verify with no negative control.

    SPEC.md §3, amendment of 2026-08-01 resolving divergence D13: "a negative
    control is **required on `build` items and optional on `inquiry` items**,
    and the requirement is enforced where the checklist is frozen rather than
    requested in a prompt". This is that enforcement. The amendment's own
    verdict on the alternative: optional everywhere "has had a full trial and
    failed it", since the column has been nullable since the schema was written
    and most ticks in this repository were earned without one.
    """


class VerifyDoesNotParse(PlanError):
    """A verify command the run's own shell cannot parse.

    Run ``r_d8fd827fa511`` wrote its differential checks the way the task
    invited, with bash process substitution::

        diff <($PY -m filters.wc < f) <(/usr/bin/wc < f)

    7 of its 20 frozen ``verify_cmd`` rows used ``<(`` or ``>(``, 14 of 40
    command strings once negative controls are counted, across seven items.
    ``/bin/sh`` on that box is dash, which cannot parse the construct, and both
    arms of ``verify._run_shell`` reached ``/bin/sh``. Every receipt carried
    ``sh: 1: Syntax error: "(" unexpected``. Three items parked; their modules
    were correct, matched the real binaries under bash, and their 33 tests
    passed. Three good model sessions were discarded over a shell dialect PLAN
    had never been told it was writing for.

    Checked by asking the shell (``verify.syntax_error``, i.e. ``<shell> -n``)
    rather than by looking for ``<(``. Two reasons, and the second is the
    stronger: the parse is exact, so unbalanced quotes and unterminated
    heredocs are refused for free; and ``toolchain.required_binaries`` is this
    package's standing record of what hand-rolled shell parsing costs, three
    defects so far, and this would have been the fourth.
    """


class VerifyNeedsAbsentBinary(PlanError):
    """A verify names a program this machine does not have on ``PATH``.

    The judgement itself is old: ``toolchain.missing_binaries`` has probed it
    since core-plan 1b-6, because a verify that cannot execute makes receipts
    unearnable and lets an agent declare correctness from static reading
    (SPEC.md §8; four of six benchmarked images had no ``python``). What is new
    is *when*. It ran at the item's turn, inside ``loop.run_item``, where the
    only available verdict is to park the item ``blocked(sticky)`` owing the
    probe. That is the right verdict for a binary somebody can install, and the
    wrong shape for a checklist that was never going to work: run
    ``r_477a648231c4`` parked six items one at a time, each for zero wall time
    and zero model spend, on a defect present in the frozen text of all eight.

    Asked here it costs one PLAN call, paid before any session burns, and the
    planner can rewrite the command rather than an operator installing
    something. It is deliberately the same probe and the same environment as
    the preflight, so the two cannot return different answers about one
    string; the preflight stays where it is, because a machine can lose a
    binary between freeze and an item's turn, and because a resumed run froze
    its checklist somewhere else.

    **Bare names only.** ``toolchain.missing_path_binaries`` is what this asks,
    not ``missing_binaries``: a name containing ``/`` is a claim about a file
    in the tree, and at freeze the tree does not yet contain what the run is
    about to build.
    """


class ChecklistRefused(PlanError):
    """Every freeze-time judgement the checklist failed, in one refusal.

    Three rules are checked here and none of them is structural: a dependency
    edge the declared scopes cannot justify, a verify that asserts on a commit
    that will not exist when it runs, and a build item whose verify cannot be
    shown to fail. Raising the first and stopping would send PLAN back for a
    whole call per problem, and a planner that has to re-plan three times to
    learn three things is a worse door than one told everything at once. Each
    rule keeps its own function and its own error type for direct use;
    ``plan()`` runs all three and raises this.
    """

    def __init__(self, message: str, problems: tuple[str, ...] = ()) -> None:
        super().__init__(message)
        self.problems = problems


class ClosedRunGrowth(PlanError):
    """Frontier growth is for open runs; a closed checklist is frozen whole.

    The db-level trigger is the backstop; this is the message. (SCHEMA.md §1:
    on an open run "the goal is frozen and rows may be added".)
    """


class RuledOutStatement(PlanError):
    """The new item's statement verbatim-matches a ruled-out claim.

    SCHEMA.md §1: the dead-end ledger is ``status='ruled_out'``, read before
    the frontier grows — "without it a long run rediscovers the same
    obstruction indefinitely".
    """


@dataclass(frozen=True)
class VerifySpec:
    """One ``verify_cmd`` row: command required, controls optional."""

    command: str
    negative_control: str | None = None
    assertion_regex: str | None = None


@dataclass(frozen=True)
class ChecklistItem:
    """One ``item`` row plus its deps and verifies, ids already assigned."""

    id: str
    ordinal: int
    statement: str
    kind: str  # "build" | "inquiry"
    owner: str  # "agent" | "HUMAN"
    bears_on: str
    deps: tuple[str, ...]
    verify: tuple[VerifySpec, ...]
    # Optional declared file scope (1b-4): glob patterns, empty = unscoped.
    scope: tuple[str, ...] = ()
    # Safe to run beside its siblings (schema v14). Inquiry only, enforced at
    # parse time rather than silently downgraded: a build item marked parallel
    # would run serially anyway, and a checklist that reads as parallel while
    # running serially is worse than one that never claimed to be.
    parallel: bool = False
    # Documents this item contributes one fragment to (schema v19,
    # PARALLEL-BUILD.md stage 4). The item writes only
    # `parts/<its id>/<document>`; the harness renders the whole document from
    # every contributor's fragment at the landing, in ordinal order. Declaring
    # is contributing: there is no second list of contributors to drift from
    # this one. See `plimsoll.assembly`.
    assembles: tuple[str, ...] = ()
    # Why an edge is an edge (schema v16): ``(depends_on, reason)`` pairs, one
    # per dep that carries a stated reason, the rest absent. ``deps`` stays a
    # flat tuple of ids because every reader of the graph (the promoter, the
    # queue, the cycle check) wants the edge and not the prose; only
    # ``validate_dependency_justification`` and the YAML rendering read this.
    dep_reasons: tuple[tuple[str, str], ...] = ()

    def reason_for(self, dep: str) -> str | None:
        """The stated reason for depending on ``dep``, or ``None`` if unstated."""
        for target, reason in self.dep_reasons:
            if target == dep:
                return reason
        return None


@dataclass(frozen=True)
class Checklist:
    mode: str  # "closed" | "open"
    items: tuple[ChecklistItem, ...]


@dataclass(frozen=True)
class PlanResult:
    checklist: Checklist
    checklist_path: Path
    usage: Usage


def item_id(run_id: str, ordinal: int) -> str:
    """Mechanical ``i_<12 hex>``: derived, deterministic, never model-chosen."""
    digest = hashlib.sha256(f"{run_id}:item:{ordinal}".encode()).hexdigest()
    return f"i_{digest[:12]}"


def verify_cmd_id(item: str, index: int) -> str:
    digest = hashlib.sha256(f"{item}:verify:{index}".encode()).hexdigest()
    return f"v_{digest[:12]}"


def validate_checklist(checklist: Checklist) -> None:
    """Run the five SCHEMA.md §2 fatal validations, in order, source-agnostic.

    Raises the matching typed error on the first violation. ``plan()`` builds
    checklists that cannot trip 1, 2, or 5 (ids and ordinals are mechanical),
    but a checklist constructed any other way gets the same scrutiny.
    """
    # 1. every id unique; every deps entry resolves
    ids: set[str] = set()
    for item in checklist.items:
        if item.id in ids:
            raise DuplicateItemId(f"duplicate item id {item.id!r}")
        ids.add(item.id)
    by_id = {item.id: item for item in checklist.items}
    for item in checklist.items:
        for dep in item.deps:
            if dep not in ids:
                raise DanglingDependency(
                    f"item {item.id!r} depends on unknown id {dep!r}"
                )

    # 2. no dependency cycles (iterative DFS, three-color)
    state: dict[str, int] = {}  # 0 unvisited implicit, 1 in-stack, 2 done
    for root_item in checklist.items:
        if state.get(root_item.id):
            continue
        stack: list[tuple[str, int]] = [(root_item.id, 0)]
        state[root_item.id] = 1
        while stack:
            node, next_dep = stack[-1]
            deps = by_id[node].deps
            if next_dep < len(deps):
                stack[-1] = (node, next_dep + 1)
                dep = deps[next_dep]
                mark = state.get(dep, 0)
                if mark == 1:
                    raise DependencyCycle(f"dependency cycle through {dep!r}")
                if mark == 0:
                    state[dep] = 1
                    stack.append((dep, 0))
            else:
                state[node] = 2
                stack.pop()

    # 3. every agent item has at least one verify.command
    for item in checklist.items:
        if item.owner == "agent" and not any(v.command.strip() for v in item.verify):
            raise MissingVerifyCommand(
                f"agent item {item.id!r} ({item.statement!r}) has no verify command"
            )

    # 4. bears_on non-empty on open runs
    if checklist.mode == "open":
        for item in checklist.items:
            if not item.bears_on.strip():
                raise MissingBearsOn(
                    f"item {item.id!r} has empty bears_on on an open run"
                )

    # 5. ordinal is a topological order consistent with deps
    for item in checklist.items:
        for dep in item.deps:
            if by_id[dep].ordinal >= item.ordinal:
                raise OrdinalNotTopological(
                    f"item {item.id!r} (ordinal {item.ordinal}) depends on "
                    f"{dep!r} (ordinal {by_id[dep].ordinal})"
                )


def _scopes_intersect(left: Iterable[str], right: Iterable[str]) -> bool:
    """True iff any pattern on one side covers any pattern on the other.

    Not string equality: ``plimsoll/`` (a directory grant) covers
    ``plimsoll/db.py``, and refusing that edge would be a false refusal of
    correct work. ``scope.in_scope`` is the one place that knows the matching
    rules (fnmatch, plus a trailing ``/`` as a literal prefix), so it is asked
    twice with the sides swapped rather than reimplemented here. Two patterns
    that are both globs (``plimsoll/*.py`` against ``plimsoll/p*.py``) do not
    match each other as literals and read as disjoint; that direction errs
    towards refusing, which the ``reason`` field answers in one sentence.
    """
    right = tuple(right)
    for pattern in left:
        for other in right:
            if in_scope(pattern, (other,)) or in_scope(other, (pattern,)):
                return True
    return False


def _informative_scopes(checklist: Checklist) -> dict[str, tuple[str, ...]]:
    """Each item's declared scope, minus the patterns every item declares.

    A pattern declared by all six items of run r_8d33e3b4185c (``tests/``)
    cannot distinguish one pair of items from another, so sharing it is not
    evidence of a dependency. Dropping it is what makes the rule see that
    checklist's chain for what it was. An item declaring nothing else is left
    with nothing, and is then treated exactly like an item that declared no
    scope at all: it told us which files it touches only in terms that were
    true of everything.
    """
    universal = set(universal_scope_patterns(checklist))
    return {
        item.id: tuple(p for p in item.scope if p not in universal)
        for item in checklist.items
    }


# The discard needs enough items to be uninformative *about*. With two scoped
# items, "every item declared it" and "both ends of this edge declared it" are
# the same sentence, so discarding would delete the only evidence the rule
# could ever have used: `[a.py, common.py]` against `[b.py, common.py]` would
# be refused for sharing `common.py`, which is a plain false refusal. From
# three up, a universal pattern is one that failed to distinguish any pair from
# any other, which is what uninformative means. Below the threshold every
# declared pattern counts as evidence.
MIN_ITEMS_FOR_UNIVERSAL_DISCARD = 3


def universal_scope_patterns(checklist: Checklist) -> tuple[str, ...]:
    """The patterns every item declares, in first-declared order (may be empty).

    Empty below ``MIN_ITEMS_FOR_UNIVERSAL_DISCARD`` scoped items, for the
    reason recorded there. One item declaring no scope also empties the
    intersection and nothing is discarded, which is the conservative direction:
    discarding less can only make the rule quieter, and a false refusal is the
    expensive mistake here.
    """
    scopes = [set(item.scope) for item in checklist.items]
    if sum(1 for s in scopes if s) < MIN_ITEMS_FOR_UNIVERSAL_DISCARD:
        return ()
    universal: set[str] = set.intersection(*scopes) if scopes else set()
    seen: list[str] = []
    for item in checklist.items:
        for pattern in item.scope:
            if pattern in universal and pattern not in seen:
                seen.append(pattern)
    return tuple(seen)


def validate_dependency_justification(checklist: Checklist) -> None:
    """Refuse dependency edges the checklist's own scopes say are fiction.

    The sixth check, and a different animal from the five in
    ``validate_checklist``: those are structural (SCHEMA.md §2, decidable,
    quoted from the document), this is a judgement about plausibility. Hence
    its own call and its own error type; ``plan()`` runs both, and
    ``grow_frontier`` deliberately runs only the five (see there for why).

    The rule, per edge: discard the patterns every item declares, then compare
    what is left. If **both** items still declare a scope and the remaining
    patterns do not intersect, the edge claims a dependency between two pieces
    of work that touch no file in common, and the checklist is refused with
    every offending edge and both scopes named, so the operator sees what PLAN
    claimed. Two silences are deliberate:

    - **an item with no declared scope says nothing**: scope is optional
      (SCHEMA.md §2) and absence is not evidence. This is also what keeps the
      closing-gate shape expressible: a final item that depends on everything
      and runs the whole suite legitimately declares little or no scope, and
      an item left with nothing after the discard counts as declaring none;
    - **a stated ``reason`` settles it** (schema v16). A real dependency
      between items with disjoint files exists (A writes the document B
      reads, A adds the flag B's test invokes), and the enforcement is
      deliberately weak, because the mechanical rule already catches the
      pathological case and the reason turns the rest into an audit trail.

    Freeze is the place for this. The checklist is frozen so that "4 of 6
    complete" keeps meaning something, and the price is that a bad edge is
    permanent once work starts; refusing here costs one more PLAN call and no
    work at all. Evidence: run r_8d33e3b4185c, whose four chain edges cost
    nine hours and five items that could all have run.
    """
    problems = _unjustified_dependencies(checklist)
    if problems:
        raise UnjustifiedDependency(_dependency_message(checklist, problems))


def _unjustified_dependencies(checklist: Checklist) -> tuple[str, ...]:
    """One line per edge the declared scopes cannot justify (see above)."""
    informative = _informative_scopes(checklist)
    by_id = {item.id: item for item in checklist.items}
    offences: list[str] = []
    for item in checklist.items:
        for dep in item.deps:
            parent = by_id.get(dep)
            if parent is None:
                continue  # dangling; validation 1 is where that is reported
            if not informative[item.id] or not informative[parent.id]:
                continue
            if item.reason_for(dep):
                continue
            if _scopes_intersect(informative[item.id], informative[parent.id]):
                continue
            offences.append(
                f"  {item.id} (ordinal {item.ordinal}, {item.statement!r})"
                f" depends on {parent.id} (ordinal {parent.ordinal},"
                f" {parent.statement!r})\n"
                f"    {item.id} scope: {', '.join(item.scope)}\n"
                f"    {parent.id} scope: {', '.join(parent.scope)}"
            )
    return tuple(offences)


def _dependency_message(checklist: Checklist, problems: tuple[str, ...]) -> str:
    discarded = universal_scope_patterns(checklist)
    plural = "edge" if len(problems) == 1 else "edges"
    return (
        f"{len(problems)} dependency {plural} unjustified: the two items"
        " declare no file in common and no reason is given.\n"
        + "\n".join(problems)
        + (
            "\n  (patterns every item declares carry no information and were"
            f" discarded: {', '.join(discarded)})"
            if discarded
            else ""
        )
        + "\nA dependency means the later item cannot be done or verified"
        " until the earlier one's commit exists. Independent fixes in"
        " different files are not dependencies, and chaining them makes one"
        " failure take out everything behind it (run r_8d33e3b4185c: one"
        " blocked item left five runnable ones pending and the run"
        " exhausted). Drop the edge, or give it a reason if it is real."
    )


# A revision range whose right end is the bare tip: `<baseline>..HEAD` or the
# symmetric `...HEAD`. `HEAD~1` and `HEAD^` are deliberately not matched: they
# name an ancestor that exists before the item runs, so a verify reading them
# is asking about history the item did not create, which is legitimate.
_HEAD_RANGE = re.compile(r"\.\.\.?HEAD(?![A-Za-z0-9_~^@{])")
# Directed at another repository, so not this worktree's pending commit. The
# real precedent is a verify that checks the *parent* repository has no new
# harness-authored commits, which is a good verify and must keep working.
_OTHER_REPO = re.compile(r"(^|\s)(-C\s|--git-dir[=\s]|--work-tree[=\s])")


def _verifies_asserting_own_commit(checklist: Checklist) -> tuple[str, ...]:
    """One line per verify that reads a range ending at this worktree's HEAD."""
    offences: list[str] = []
    for item in checklist.items:
        for v in item.verify:
            command = v.command
            if "git" not in command:
                continue
            if not _HEAD_RANGE.search(command):
                continue
            if _OTHER_REPO.search(command):
                continue
            offences.append(
                f"  {item.id} (ordinal {item.ordinal}, {item.statement!r})\n"
                f"    verify: {command}"
            )
    return tuple(offences)


def validate_verify_targets(checklist: Checklist) -> None:
    """Refuse a verify that asserts on a commit the harness has not made yet.

    The loop verifies, then stages, then commits: ``verify.run_verify``, then
    ``repo.stage_all``, then ``repo.commit_item``, in that order in
    ``loop.run_item``. The commit is mechanical and follows the tick, so at
    verify time no
    commit exists for the item being verified. A verify that reads
    ``<baseline>..HEAD`` in this worktree is therefore asking for a range that
    cannot contain the work it is checking, and because the checklist is
    frozen, the item can never be made to pass. Run r_8d33e3b4185c item
    i_c140e5bbe4ac grepped that range for its own commit message, did its work
    correctly, failed twice and blocked.

    Narrow on purpose, since verifies that read history are otherwise
    legitimate. Refused: a git command with a ``..HEAD`` (or ``...HEAD``)
    range against this worktree. Allowed, deliberately:

    - ``git -C <path> log ...`` / ``--git-dir`` / ``--work-tree``, which name
      another repository. The verify that checks the parent repository has
      gained no harness-authored commits is exactly this shape and is a real
      verify this project has used;
    - ``git diff HEAD``, ``git status``, ``git diff --stat``: at verify time
      the item's work is present and uncommitted, so comparing the tree
      against HEAD is the *right* way to see it;
    - ``..HEAD~1``, ``..HEAD^``, or any range not ending at the bare tip:
      those name history that already exists;
    - ``git log`` with no range at all, which reads committed history the item
      did not create.
    """
    problems = _verifies_asserting_own_commit(checklist)
    if problems:
        raise VerifyAssertsOwnCommit(_own_commit_message(problems))


def _own_commit_message(problems: tuple[str, ...]) -> str:
    plural = "verify" if len(problems) == 1 else "verifies"
    return (
        f"{len(problems)} {plural} assert on a commit that will not exist:\n"
        + "\n".join(problems)
        + "\nThe harness commits after the verify passes (run_verify, then"
        " stage_all, then commit_item), so at verify time the item's own"
        " commit has not been made and a <baseline>..HEAD range cannot contain"
        " it. Frozen, that item can never pass however correct the work is:"
        " run r_8d33e3b4185c item i_c140e5bbe4ac failed twice this way and"
        " blocked. Assert on the working tree instead (the files, the tests,"
        " git diff HEAD), which is where the item's work actually is when the"
        " verify runs."
    )


def _build_items_without_controls(checklist: Checklist) -> tuple[str, ...]:
    """One line per ``build`` item verify carrying no negative control."""
    offences: list[str] = []
    for item in checklist.items:
        if item.kind != "build":
            continue
        for v in item.verify:
            if v.negative_control and v.negative_control.strip():
                continue
            offences.append(
                f"  {item.id} (ordinal {item.ordinal}, {item.statement!r})\n"
                f"    verify with no negative_control: {v.command}"
            )
    return tuple(offences)


def validate_negative_controls(checklist: Checklist) -> None:
    """Enforce SPEC.md §3's D13 amendment: controls on build items, at freeze.

    The amendment, dated 2026-08-01, narrows §3 rule 3 rather than repealing
    it: "a negative control is **required on `build` items and optional on
    `inquiry` items**, and the requirement is enforced where the checklist is
    frozen rather than requested in a prompt". This is the enforcement it
    names. A build item's evidence is a test it wrote itself and a test that
    cannot fail is worth nothing; an inquiry item's evidence is a finding
    carrying a command, its output and its exit status, which is a different
    and sufficient kind of proof.

    Asked for in the prompt since PLAN existed, and that was tried: the
    amendment records that optional everywhere "has had a full trial and
    failed it", the column having been nullable since the schema was written
    while most ticks in this repository were earned without a control. Every
    verify on a build item needs one, not one verify per item: rule 3 is about
    each check being able to report failure, and an item with three verifies
    of which one has a control has two checks that have never been shown to go
    red.
    """
    problems = _build_items_without_controls(checklist)
    if problems:
        raise MissingNegativeControl(_control_message(problems))


def _control_message(problems: tuple[str, ...]) -> str:
    plural = "verify" if len(problems) == 1 else "verifies"
    return (
        f"{len(problems)} build-item {plural} carry no negative control:\n"
        + "\n".join(problems)
        + "\nSPEC.md §3 (amendment of 2026-08-01, divergence D13): a negative"
        " control is required on build items and optional on inquiry items,"
        " enforced where the checklist is frozen. A verify that has never"
        " failed is not evidence that it works. The cheap construction is to"
        " assert the negation of what the verify asserts, through the same"
        " machinery; the affordable implementation is usually to run the same"
        " command against the parent commit and require a non-zero exit."
    )


def _assembled_documents(checklist: Checklist) -> tuple[str, ...]:
    """Every document any item of this checklist declares assembled."""
    seen: list[str] = []
    for item in checklist.items:
        for document in item.assembles:
            if document not in seen:
                seen.append(document)
    return tuple(seen)


def _scoped_assembled_documents(checklist: Checklist) -> tuple[str, ...]:
    """Items claiming to write a document the checklist says is assembled.

    The fixrun's checklist in one line: *"Every one of the twelve declares
    ``DIVERGENCES.md``"* (PARALLEL-BUILD.md §3.D), and that instruction is what
    produced 36 of that run's 39 colliding pairs. Under stage 4 the same
    checklist would declare the document assembled *and* keep telling every
    item it may write it, which is a checklist saying two incompatible things:
    the harness renders the whole file at the landing, so an item's own copy of
    it is overwritten on the way past.

    Matched with `scope.in_scope`, the matcher the post-item scope diff uses,
    so a directory grant (``docs/``) covering an assembled document counts
    exactly as the literal name does. Applies to the contributor and the
    non-contributor alike: whether an item said it would contribute has no
    bearing on whether writing the assembled file works, and it does not.
    """
    assembled = _assembled_documents(checklist)
    if not assembled:
        return ()
    problems: list[str] = []
    for item in checklist.items:
        for document in assembled:
            if in_scope(document, item.scope):
                problems.append(
                    f"{item.id} (#{item.ordinal}) declares {document} in its"
                    f" scope, and the checklist declares {document} assembled"
                    f" from parts; write {assembly.fragment_relpath(item.id, document)}"
                    " instead"
                )
    return tuple(problems)


def _assembly_message(problems: tuple[str, ...]) -> str:
    plural = "item declares" if len(problems) == 1 else "items declare"
    return (
        f"{len(problems)} {plural} an assembled document in scope:\n"
        + "\n".join(problems)
        + "\nPARALLEL-BUILD.md stage 4: a document assembled from parts is"
        " written by the harness, whole, from one fragment per contributing"
        " item, at each contributor's landing. An item that also writes the"
        " document itself has its bytes overwritten by that render without a"
        " word, and if two items write it neither can land after the other."
        " Declare the document on the items that contribute to it"
        " (`assembles`), scope each of them to its own work, and let the"
        " harness assemble. If the document is genuinely one item's to own,"
        " drop the `assembles` declaration instead and keep it in scope."
    )


def _unparseable_verifies(
    checklist: Checklist, shell: str
) -> tuple[str, ...]:
    """One line per verify or control ``shell`` refuses to parse.

    Both halves, because both are executed: ``run_verify`` runs the negative
    control through the same envelope as the command whenever the command
    exits 0, and a control that cannot parse is a control that has never been
    shown to fail for the reason it claims. On run ``r_d8fd827fa511`` the
    controls were exactly as affected as the commands, 14 of 40 strings.

    Empty commands are skipped rather than refused: a missing command is
    validation 3's business (``MissingVerifyCommand``) and a missing control is
    ``validate_negative_controls``'s, and reporting one problem under three
    names helps nobody.
    """
    offences: list[str] = []
    for item in checklist.items:
        for v in item.verify:
            candidates = (("verify", v.command), ("negative_control", v.negative_control))
            for label, command in candidates:
                if not command or not command.strip():
                    continue
                complaint = verify_shell.syntax_error(command, shell=shell)
                if complaint is None:
                    continue
                offences.append(
                    f"  {item.id} (ordinal {item.ordinal}, {item.statement!r})\n"
                    f"    {label}: {command}\n"
                    f"    {shell} -n says: {complaint}"
                )
    return tuple(offences)


def _syntax_message(problems: tuple[str, ...], shell: str) -> str:
    plural = "command" if len(problems) == 1 else "commands"
    return (
        f"{len(problems)} verify {plural} do not parse under {shell}, which is"
        " the shell this run's verifies execute under:\n"
        + "\n".join(problems)
        + f"\nEach one was parsed with `{shell} -n`, which reads the command"
        " and executes nothing, and it is the same binary `verify.run_verify`"
        " will hand it to. A check under one shell and an execution under"
        " another would prove nothing. A frozen command that cannot parse can"
        " never run, so the item fails on the shell rather than on the work."
        " Run r_d8fd827fa511 froze 7 of 20 verify commands using bash process"
        " substitution (`diff <(a) <(b)`) where /bin/sh is dash; every receipt"
        ' carried `sh: 1: Syntax error: "(" unexpected`, and three items whose'
        " modules were correct and whose 33 tests passed were parked and their"
        f" sessions discarded. Write the command in the syntax {shell} accepts:"
        " where you would reach for process substitution, redirect each side to"
        " a temporary file and compare those."
    )


def validate_verify_syntax(checklist: Checklist, *, shell: str = verify_shell.POSIX_SHELL) -> None:
    """Refuse a verify or control the run's own shell cannot parse.

    The fifth freeze judgement, and the same animal as the other four: not a
    structural fact about the graph but a judgement about whether the checklist
    can do what it claims. It differs from them in being *exact*: the shell
    itself answers, so there is no rule of thumb to be wrong about.

    ``shell`` must be the run's recorded shell (``verify.shell_for_run``), and
    ``plan()`` passes it. The default is the floor, ``/bin/sh``, matching what
    every run frozen before schema v20 executed under; it is deliberately not a
    fresh ``resolve_shell()``, because a second probe is a second answer and
    this check is worth exactly as much as its agreement with the executor.
    """
    problems = _unparseable_verifies(checklist, shell)
    if problems:
        raise VerifyDoesNotParse(_syntax_message(problems, shell))


def _verifies_needing_absent_binaries(checklist: Checklist) -> tuple[str, ...]:
    """One line per verify or control naming a program ``PATH`` cannot find.

    Both halves for the reason ``_unparseable_verifies`` takes both: the
    control is executed through the same envelope whenever the command exits
    0, so a control naming an absent program is a control that can never fail
    for the reason it claims.

    One line per command rather than per name, with every absent name on it,
    because an absent interpreter appears in every verify an item has and a
    refusal that repeats it once per name buries the fact PLAN has to act on.
    """
    offences: list[str] = []
    for item in checklist.items:
        for v in item.verify:
            candidates = (("verify", v.command), ("negative_control", v.negative_control))
            for label, command in candidates:
                if not command or not command.strip():
                    continue
                absent = toolchain.missing_path_binaries([command])
                if not absent:
                    continue
                offences.append(
                    f"  {item.id} (ordinal {item.ordinal}, {item.statement!r})\n"
                    f"    {label}: {command}\n"
                    f"    not on PATH: {', '.join(absent)}"
                )
    return tuple(offences)


def _toolchain_message(problems: tuple[str, ...]) -> str:
    plural = "command" if len(problems) == 1 else "commands"
    return (
        f"{len(problems)} verify {plural} name a program this machine does not"
        " have on PATH:\n"
        + "\n".join(problems)
        + "\nEach name was taken from command position and looked up in the"
        " same environment the verify will run in (`safety.agent_env`), so"
        " this is the PATH the command gets and not the operator's. A verify"
        " that cannot execute cannot earn a receipt, and SPEC.md §8 makes it"
        " exit 2 and blocked rather than a pass, so the item would park owing"
        " an installation nobody asked for. Name a program that exists, or an"
        " absolute path to the one you mean: this repository's own Python is"
        " not on PATH at all and only `.venv/bin/python` resolves. Names"
        " containing `/` are not judged here, because a verify may legitimately"
        " point at a file an earlier item builds."
    )


def validate_verify_toolchain(checklist: Checklist) -> None:
    """Refuse a verify naming a program the machine does not have.

    The sixth freeze judgement and the second one that is a fact rather than a
    rule of thumb: ``shutil.which`` on the run's own PATH either finds the
    program or does not. What makes it a judgement and not a structural check
    is the step before it, ``toolchain.required_binaries``, which reads command
    position out of a shell string by hand and has been corrected repeatedly
    for inventing names that were never requirements. That parse fails open by
    design, so the worst this can do when it is unsure is stay silent.
    """
    problems = _verifies_needing_absent_binaries(checklist)
    if problems:
        raise VerifyNeedsAbsentBinary(_toolchain_message(problems))


# The freeze-time judgements, in the order `validate_freeze_judgements` runs
# them. Named rather than counted so the refusal's denominator cannot drift
# from the number of checks that exist.
FREEZE_JUDGEMENTS = (
    "dependency justification",
    "verify targets",
    "negative controls",
    "assembled documents",
    "verify shell syntax",
    "verify toolchain",
)


def validate_freeze_judgements(
    checklist: Checklist, *, shell: str = verify_shell.POSIX_SHELL
) -> None:
    """Run every freeze-time judgement and refuse once, listing all of them.

    The rules are independent and each can be run alone
    (``validate_dependency_justification``, ``validate_verify_targets``,
    ``validate_negative_controls``); this is what ``plan()`` calls, because
    stopping at the first would cost a whole PLAN call per problem. None of
    them is structural: SCHEMA.md §2's five are facts about the graph, these
    are judgements about whether the checklist can do what it claims.

    The fourth (PARALLEL-BUILD.md stage 4) is here for the reason the first is:
    a checklist that tells many items to write one shared document is refused
    before any work happens, and refusing at freeze costs one PLAN call where
    refusing at the landing costs an item's whole model session. What it cannot
    catch is an item that writes the document without declaring it, which is
    `assembly.direct_writes` at the landing: the belt to this brace, and the
    only one of the two that reaches the delegate path's own tool loop.

    The fifth is the only one that runs a subprocess, one ``<shell> -n`` per
    command and per control, and the only one that is exact rather than a rule
    of thumb: the shell answers for itself. It costs one PLAN call when it
    fires, paid before any session burns, against the three sessions run
    r_d8fd827fa511 spent and threw away.

    The sixth is the fifth's other half, and the two were split apart by run
    ``r_477a648231c4``: every one of its 30 commands parsed under bash and the
    fifth passed them all, correctly, and then the toolchain preflight rejected
    six of them at the item's turn. Two static gates disagreeing about one
    string is bad enough; only one of them was documented, and it was the other
    one that ended the run. They are now the same kind of thing, asked in the
    same place, with the same cost when they fire.
    """
    sections: list[str] = []
    problems: list[str] = []
    dependency = _unjustified_dependencies(checklist)
    if dependency:
        sections.append(_dependency_message(checklist, dependency))
        problems.extend(dependency)
    own_commit = _verifies_asserting_own_commit(checklist)
    if own_commit:
        sections.append(_own_commit_message(own_commit))
        problems.extend(own_commit)
    controls = _build_items_without_controls(checklist)
    if controls:
        sections.append(_control_message(controls))
        problems.extend(controls)
    assembled = _scoped_assembled_documents(checklist)
    if assembled:
        sections.append(_assembly_message(assembled))
        problems.extend(assembled)
    unparseable = _unparseable_verifies(checklist, shell)
    if unparseable:
        sections.append(_syntax_message(unparseable, shell))
        problems.extend(unparseable)
    absent = _verifies_needing_absent_binaries(checklist)
    if absent:
        sections.append(_toolchain_message(absent))
        problems.extend(absent)
    if not sections:
        return
    raise ChecklistRefused(
        "the checklist was refused at freeze, before any work, and PLAN can"
        f" be run again. {len(sections)} of {len(FREEZE_JUDGEMENTS)} freeze"
        " checks failed:\n\n" + "\n\n".join(sections),
        tuple(problems),
    )


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise MalformedChecklistCall(message)


def _str_field(obj: dict[str, Any], key: str, where: str) -> str:
    value = obj.get(key)
    _require(
        isinstance(value, str) and value.strip() != "",
        f"{where}: missing or empty '{key}'",
    )
    return value.strip()


def _parse_verifies(raw: dict[str, Any], where: str) -> tuple[VerifySpec, ...]:
    """Validate one raw item's ``verify`` list — shared by plan and growth."""
    verifies: list[VerifySpec] = []
    raw_verify = raw.get("verify") or []
    _require(isinstance(raw_verify, list), f"{where}: verify must be a list")
    for v_index, raw_v in enumerate(raw_verify):
        v_where = f"{where}.verify[{v_index}]"
        _require(isinstance(raw_v, dict), f"{v_where} must be an object")
        command = _str_field(raw_v, "command", v_where)
        negative_control = raw_v.get("negative_control")
        assertion_regex = raw_v.get("assertion_regex")
        for name, value in (
            ("negative_control", negative_control),
            ("assertion_regex", assertion_regex),
        ):
            _require(
                value is None or (isinstance(value, str) and value.strip() != ""),
                f"{v_where}: {name} must be a non-empty string when present",
            )
        verifies.append(
            VerifySpec(
                command=command,
                negative_control=(
                    negative_control.strip() if negative_control else None
                ),
                assertion_regex=(
                    assertion_regex.strip() if assertion_regex else None
                ),
            )
        )
    return tuple(verifies)


def _dep_entry(dep: Any, where: str) -> tuple[Any, str | None]:
    """Split one raw ``deps`` entry into its target and its optional reason.

    A dep is either the bare target (an index, or an existing item id in
    ``grow_frontier``) or ``{"depends_on": <target>, "reason": "..."}``,
    schema v16's escape hatch, keyed to match the ``item_dep`` columns. The
    target is returned unvalidated: what a legal target *is* differs between
    the freeze and frontier growth, and each caller already says so.
    """
    if not isinstance(dep, dict):
        return dep, None
    _require(
        "depends_on" in dep,
        f"{where}: a dep object needs 'depends_on', got {sorted(dep)!r}",
    )
    reason = dep.get("reason")
    _require(
        reason is None or (isinstance(reason, str) and reason.strip() != ""),
        f"{where}: dep reason must be a non-empty string when present",
    )
    return dep["depends_on"], (reason.strip() if reason else None)


def _parse_scope(raw: dict[str, Any], where: str) -> tuple[str, ...]:
    """Validate one raw item's optional ``scope`` list — shared by plan and growth."""
    raw_scope = raw.get("scope") or []
    _require(isinstance(raw_scope, list), f"{where}: scope must be a list")
    patterns: list[str] = []
    for s_index, pattern in enumerate(raw_scope):
        _require(
            isinstance(pattern, str) and pattern.strip() != "",
            f"{where}.scope[{s_index}] must be a non-empty string",
        )
        patterns.append(pattern.strip())
    _require(
        len(patterns) == len(set(patterns)), f"{where}: scope repeats a pattern"
    )
    return tuple(patterns)


def _parse_assembles(raw: dict[str, Any], where: str) -> tuple[str, ...]:
    """Validate one raw item's optional ``assembles`` list, for plan and growth.

    `assembly.normalise_document` owns what a usable document name is; an
    unusable one is turned into the same ``MalformedChecklistCall`` every other
    shape problem raises here, so PLAN gets it back in the one refusal rather
    than as a path escape at the first landing.
    """
    raw_list = raw.get("assembles") or []
    _require(isinstance(raw_list, list), f"{where}: assembles must be a list")
    documents: list[str] = []
    for index, entry in enumerate(raw_list):
        try:
            documents.append(
                assembly.normalise_document(entry, where=f"{where}.assembles[{index}]")
            )
        except assembly.UnusableDocument as exc:
            _require(False, str(exc))
    _require(
        len(documents) == len(set(documents)),
        f"{where}: assembles repeats a document",
    )
    return tuple(documents)


def _with_fragment_scope(
    scope: tuple[str, ...], assembles: tuple[str, ...], iid: str
) -> tuple[str, ...]:
    """Grant a contributor its own fragment directory. See `assembly`."""
    if not assembles or not scope:
        return scope
    pattern = assembly.fragment_scope_pattern(iid)
    return scope if pattern in scope else (*scope, pattern)


def _build_checklist(args: dict[str, Any], mode: str, run_id: str) -> Checklist:
    """Validate ``emit_checklist`` arguments and assign mechanical ids/ordinals.

    Deps arrive as indices into the same list and must point at *earlier*
    entries — the model never names an id, so the id-level failure modes are
    unreachable from here (and still checked in ``validate_checklist``).
    """
    raw_items = args.get("items")
    _require(isinstance(raw_items, list) and len(raw_items) > 0, "'items' must be a non-empty list")

    items: list[ChecklistItem] = []
    for position, raw in enumerate(raw_items):
        where = f"items[{position}]"
        _require(isinstance(raw, dict), f"{where} must be an object")
        statement = _str_field(raw, "statement", where)
        kind = _str_field(raw, "kind", where)
        _require(kind in ITEM_KINDS, f"{where}: kind must be one of {ITEM_KINDS}, got {kind!r}")
        owner = _str_field(raw, "owner", where)
        _require(
            owner in ITEM_OWNERS, f"{where}: owner must be one of {ITEM_OWNERS}, got {owner!r}"
        )
        bears_on = raw.get("bears_on") or ""
        _require(isinstance(bears_on, str), f"{where}: bears_on must be a string")

        parallel = raw.get("parallel", False)
        _require(
            isinstance(parallel, bool), f"{where}: parallel must be true or false"
        )
        item_scope = _parse_scope(raw, where)
        _require(
            not (parallel and kind == "build" and not item_scope),
            f"{where}: parallel is for inquiry items only, unless the build item"
            " says what it touches. A parallel build item does its work in its"
            " own checkout and lands its diff at a barrier, so it is not"
            " confined to parts/<id>/ and nothing about the run root bounds it;"
            " the declared scope is the whole of what the run can measure it"
            " against, and what makes its overreach reportable. Add scope, drop"
            " parallel, or make it an inquiry item.",
        )
        assembles = _parse_assembles(raw, where)
        item_scope = _with_fragment_scope(
            item_scope, assembles, item_id(run_id, position)
        )

        dep_ids: list[str] = []
        dep_reasons: list[tuple[str, str]] = []
        raw_deps = raw.get("deps") or []
        _require(isinstance(raw_deps, list), f"{where}: deps must be a list")
        for raw_dep in raw_deps:
            dep, reason = _dep_entry(raw_dep, where)
            _require(
                isinstance(dep, int) and not isinstance(dep, bool),
                f"{where}: deps entries must be integers (indices), got {dep!r}",
            )
            _require(
                0 <= dep < position,
                f"{where}: dep index {dep} must point at an earlier item",
            )
            dep_ids.append(item_id(run_id, dep))
            if reason:
                dep_reasons.append((item_id(run_id, dep), reason))
        _require(
            len(dep_ids) == len(set(dep_ids)), f"{where}: deps repeat an index"
        )

        verifies = _parse_verifies(raw, where)

        items.append(
            ChecklistItem(
                id=item_id(run_id, position),
                ordinal=position,
                statement=statement,
                kind=kind,
                owner=owner,
                bears_on=bears_on.strip(),
                deps=tuple(dep_ids),
                verify=tuple(verifies),
                scope=item_scope,
                parallel=parallel,
                dep_reasons=tuple(dep_reasons),
                assembles=assembles,
            )
        )

    return Checklist(mode=mode, items=tuple(items))


def _q(value: str) -> str:
    """JSON-quote a scalar — a JSON string is valid YAML, no PyYAML taken."""
    return json.dumps(value)


def render_checklist_yaml(checklist: Checklist) -> str:
    """The SCHEMA.md §2 ``checklist.yaml`` body (stamp excluded)."""
    lines = [f"mode: {checklist.mode}", "items:"]
    for item in checklist.items:
        deps = "[" + ", ".join(_q(d) for d in item.deps) + "]"
        lines += [
            f"  - id: {item.id}",
            f"    statement: {_q(item.statement)}",
            f"    kind: {item.kind}",
            f"    owner: {item.owner}",
            f"    bears_on: {_q(item.bears_on)}",
            f"    deps: {deps}",
        ]
        if item.dep_reasons:
            # A separate block rather than turning `deps` into a list of maps:
            # the SCHEMA.md §2 shape of `deps` stays exactly as documented, and
            # reasons are the rare case (rendered only when stated, like
            # parallel above).
            lines.append("    dep_reasons:")
            for target, reason in item.dep_reasons:
                lines += [
                    f"      - depends_on: {_q(target)}",
                    f"        reason: {_q(reason)}",
                ]
        if item.parallel:
            # Rendered only when true: checklist.yaml is what an operator reads
            # to see the plan, and "parallel: false" on every serial item would
            # bury the handful that are not.
            lines.append("    parallel: true")
        if item.scope:
            scope = "[" + ", ".join(_q(s) for s in item.scope) + "]"
            lines.append(f"    scope: {scope}")
        if item.assembles:
            # Rendered only when declared, like `parallel` and `dep_reasons`
            # above. The fragment path is not rendered beside it: it is
            # mechanical from the id on the line above, and the item's scope
            # already names the directory.
            assembles = "[" + ", ".join(_q(d) for d in item.assembles) + "]"
            lines.append(f"    assembles: {assembles}")
        lines.append("    verify:")
        for v in item.verify:
            lines.append(f"      - command: {_q(v.command)}")
            if v.negative_control is not None:
                lines.append(f"        negative_control: {_q(v.negative_control)}")
            if v.assertion_regex is not None:
                lines.append(f"        assertion_regex: {_q(v.assertion_regex)}")
        if not item.verify:
            lines[-1] = "    verify: []"
    return "\n".join(lines) + "\n"


def _write_stamped(path: Path, stamp: str, body: str) -> None:
    """§2 fail-safe: an existing file without a valid stamp is human ⇒ read-only."""
    if path.exists() and parse_stamp(path.read_text(encoding="utf-8")) is None:
        raise RefusingHumanOverwrite(
            f"{path} exists without a valid provenance stamp — human-authored, read-only"
        )
    path.write_text(stamp + "\n" + body, encoding="utf-8")


def load_checklist(
    conn: sqlite3.Connection,
    run_id: str,
    checklist: Checklist,
    *,
    created_at: int,
) -> None:
    """Insert ``item``/``verify_cmd``/``item_dep`` rows and freeze — one transaction.

    Rows land ``state='pending'``, ``frozen=0``; the final statement of the
    same transaction flips ``frozen=1``, after which the schema-v3 triggers
    make the checklist immutable. ``created_at`` is passed in, never clocked
    here.
    """
    with conn:
        for item in checklist.items:
            conn.execute(
                "INSERT INTO item (id, run_id, ordinal, statement, kind, owner,"
                " bears_on, state, consecutive_failures, frozen, parallel,"
                " created_at) VALUES (?, ?, ?, ?, ?, ?, ?, 'pending', 0, 0, ?, ?)",
                (
                    item.id,
                    run_id,
                    item.ordinal,
                    item.statement,
                    item.kind,
                    item.owner,
                    item.bears_on,
                    int(item.parallel),
                    created_at,
                ),
            )
        # verify_cmd/item_dep/item_scope after all items: deps reference
        # sibling rows.
        for item in checklist.items:
            for dep in item.deps:
                conn.execute(
                    "INSERT INTO item_dep (item_id, depends_on, reason)"
                    " VALUES (?, ?, ?)",
                    (item.id, dep, item.reason_for(dep)),
                )
            for pattern in item.scope:
                conn.execute(
                    "INSERT INTO item_scope (item_id, pattern) VALUES (?, ?)",
                    (item.id, pattern),
                )
            for document in item.assembles:
                conn.execute(
                    "INSERT INTO item_assembly (item_id, document) VALUES (?, ?)",
                    (item.id, document),
                )
            for v_index, v in enumerate(item.verify):
                conn.execute(
                    "INSERT INTO verify_cmd (id, item_id, command,"
                    " negative_control, assertion_regex) VALUES (?, ?, ?, ?, ?)",
                    (
                        verify_cmd_id(item.id, v_index),
                        item.id,
                        v.command,
                        v.negative_control,
                        v.assertion_regex,
                    ),
                )
        freeze_checklist(conn, run_id)


def freeze_checklist(conn: sqlite3.Connection, run_id: str) -> None:
    """Set ``frozen=1`` on all of the run's items (0→1 is the allowed direction)."""
    conn.execute("UPDATE item SET frozen = 1 WHERE run_id = ?", (run_id,))


def refusal_feedback(problems: Iterable[str]) -> str:
    """The block a re-asked PLAN is given: every refused thing, numbered.

    Built from ``ChecklistRefused.problems`` and not from the rendered message,
    because what PLAN must be told is the whole list. A planner sent back over
    one unjustified edge when three were refused re-plans three times, learns
    one thing per call, and pays for each of them: the aggregate refusal exists
    precisely so that cannot happen, and reconstructing the feedback from
    anything narrower than ``problems`` would give the saving straight back.

    The remedies are not repeated here. They are already in the prompt this
    block is appended to, at length, with the run ids that earned them; saying
    them twice in one call would spend context to tell the model what it has
    just read. What this adds is the part the prompt cannot contain: which
    items, in the checklist it just emitted, failed which check.
    """
    listed = tuple(problems)
    numbered = "\n".join(
        f"{index}. {problem.lstrip()}" for index, problem in enumerate(listed, start=1)
    )
    plural = "problem" if len(listed) == 1 else "problems"
    return (
        "YOUR PREVIOUS CHECKLIST WAS REFUSED AT FREEZE. Nothing was written:"
        " no checklist.yaml, no rows, no work started, so this costs a re-plan"
        " and nothing else. Plan the whole run again.\n\n"
        f"{len(listed)} {plural}, every one of which must be fixed; a"
        " checklist that fixes some of them is refused again:\n\n"
        f"{numbered}\n\n"
        "The rules these break are stated above; re-read them. Emit a complete"
        " checklist, not a patch: the items you keep must be re-emitted"
        " unchanged."
    )


def _render_prompt(
    prompt: str,
    interpretation: InterpretResult,
    environment: str = "",
    refusal: str = "",
    shell: str = verify_shell.POSIX_SHELL,
) -> str:
    acceptance = "\n".join(
        f"- {e.criterion} — verified by: {e.command}" for e in interpretation.acceptance
    )
    return (
        "You are the PLAN step of an autonomous build harness. Derive the "
        "run checklist from the spec below, then call emit_checklist exactly "
        "once. Order items so every dependency comes earlier in the list; "
        "give deps as zero-based indices of earlier items. Every agent item "
        "must carry at least one verify command that fails when the work is "
        "not done. The checklist will be frozen: plan the whole run now.\n\n"
        "Dependencies. A dependency means the later item cannot be done or "
        "verified until the earlier one's commit exists. That is the only "
        "thing an edge may mean here.\n"
        "- Independent fixes in different files are not dependencies. Five "
        "defects in five modules are five items that can all start at once, "
        "and listing them in an order does not make them ordered.\n"
        "- A chain of unrelated work is the expensive mistake, not a tidy "
        "one. The queue runs whatever is ready, so a chain means one item's "
        "failure takes out everything behind it: run r_8d33e3b4185c chained "
        "six items, its first blocked twenty-one minutes in, five items that "
        "could all have run stayed pending, and the run exhausted and did "
        "nothing for nine hours.\n"
        "- Declare `scope` per item. It is what the harness compares: an edge "
        "between two items whose declared scopes have no file in common is "
        "refused at freeze and the whole checklist comes back to be planned "
        "again.\n"
        "- Real dependencies between items that touch no file in common do "
        "exist: this item reads a document that one writes, or its verify "
        "invokes a flag that one adds. Give those as {depends_on: <index>, "
        "reason: '<why>'}. State the reason plainly; it is what an operator "
        "reads to audit the claim.\n\n"
        "Writing verify commands — the checklist is FROZEN, so a verify that "
        "is itself wrong permanently blocks an item that was built correctly, "
        "and nothing downstream can correct it. A run has already been lost "
        "this way to a hand-computed character count that was off by four.\n"
        "- Do NOT bake in constants you worked out in your head. Anything you "
        "computed mentally — character counts, byte sizes, checksums, totals, "
        "offsets — is a bet you will sometimes lose.\n"
        "- Derive expected values at runtime from the input instead, so the "
        "assertion cannot disagree with arithmetic: compare against "
        "len(text.splitlines()) rather than a literal 4.\n"
        "- Prefer round-trip, relational and invariant assertions: encode then "
        "decode; the sum of the parts equals the whole; empty input yields "
        "zero. These stay true without you having to be right about a number.\n"
        "- Where a literal is genuinely unavoidable, keep it trivially "
        "checkable by eye — two words in a two-word string, not 33 characters "
        "in a five-line one.\n"
        "- Assert the behaviour the spec states, not an internal structure you "
        "are imagining. Naming a module or function the implementation has not "
        "been told to create makes the verify a guess about someone else's "
        "design decision.\n"
        f"- The shell is {shell}. Every verify command and every negative "
        f"control is executed by {shell} and by nothing else, so write for "
        "that shell and no other. The harness parses each of them with "
        f"`{shell} -n` at freeze and refuses the whole checklist if one does "
        "not parse, which costs a re-plan you can avoid by writing for the "
        "shell you have been given here. This is not hypothetical: run "
        "r_d8fd827fa511 wrote its differential checks as `diff <(new) "
        "<(reference)`, bash process substitution, on a box whose /bin/sh is "
        "dash. 7 of its 20 verify commands used it, every receipt read `sh: 1: "
        'Syntax error: "(" unexpected`, and three items whose code was correct '
        "and whose 33 tests passed were parked and their work discarded. Where "
        "the shell above is not bash, avoid process substitution, `[[`, "
        "arrays, `local`, `echo -e` and `${var^^}`; redirect each side to a "
        "temporary file and compare the files instead.\n"
        "- Do NOT assert on the item's own commit. The harness runs the verify "
        "FIRST and commits only after it passes, so at verify time the item's "
        "work is in the working tree and no commit for it exists: a verify "
        "that greps `git log <baseline>..HEAD` for its own change asserts "
        "something that is false however correct the work is, and the freeze "
        "makes that permanent. Run r_8d33e3b4185c item i_c140e5bbe4ac did this, "
        "did its work correctly, failed twice and blocked. Assert on the files "
        "and the tests, which is where the work is when the verify runs. "
        "Reading history the item did not create is fine (another repository "
        "with `git -C`, or a range ending before HEAD).\n\n"
        "Negative controls — a verify that has never failed is not evidence "
        "that it works. A check can be green because it covered nothing: "
        "fractal shipped a harness where `die` inside a command substitution "
        "did not stop the script, so \"support sees NO management chunk\" "
        "passed on a request that had 500'd, indistinguishable in the output "
        "from the feature working. A completed run of this harness wrote 25 "
        "verifies and 1 carried a control, so 24 of its green ticks were never "
        "shown to be capable of going red.\n"
        "- Give every verify a `negative_control`: a command that MUST exit "
        "non-zero. It is what proves the check can report failure, and a pass "
        "means nothing without it. On `build` items this is REQUIRED and the "
        "checklist is refused at freeze without it (SPEC.md section 3, "
        "amendment of 2026-08-01); on `inquiry` items it stays optional, "
        "because a finding carries its command, its output and its exit "
        "status and that is a sufficient kind of proof.\n"
        "- The cheap construction is to assert the negation of what the verify "
        "asserts, through the same machinery — if the verify checks f(x) == "
        "g(x), the control checks f(x) != g(x). No extra fixture, no parallel "
        "broken implementation, and it exercises the identical path. Controls "
        "are nearly free written this way; write one for every verify rather "
        "than a chosen few.\n"
        "- It must fail by reaching the assertion and finding it false. A "
        "misspelled command also exits non-zero, and a control that fails "
        "because it could not run satisfies the requirement while proving "
        "nothing — the same error as a test that passes without asserting "
        "anything, pointing the other way.\n"
        "- Omit the field rather than invent a control you are unsure of. "
        "Absent means \"not yet built\" and is honest; a control that would "
        "exit non-zero for the wrong reason is worse than none.\n"
        "- Give `assertion_regex` wherever the command prints a count of "
        "checks. The harness halts an item whose verify silently covers less "
        "than it did last time — fractal's `npm test` ran 8 of 21 and stayed "
        "green — and without a regex that guard falls back to reading a pytest "
        "summary line, so it is blind on any other runner.\n\n"
        f"Mode: {interpretation.mode} — {interpretation.mode_reason}\n\n"
        f"Goal:\n{interpretation.goal}\n\n"
        f"Acceptance:\n{acceptance}\n\n"
        + (f"{environment}\n\n" if environment else "")
        + f"Operator prompt:\n{prompt}"
        # Last, so the refusal is the final thing read rather than a note
        # buried above the goal it is about.
        + (f"\n\n{refusal}" if refusal else "")
    )


def plan(
    prompt: str,
    interpretation: InterpretResult,
    backend: Backend,
    conn: sqlite3.Connection,
    *,
    run_id: str,
    root: Path,
    generated_at: str,
    created_at: int,
    model: str = "faux-1",
    environment: str = "",
    prior_refusals: tuple[tuple[str, ...], ...] = (),
) -> PlanResult:
    """Drive one turn, validate, render ``checklist.yaml``, load, freeze.

    Validation precedes every side effect: an invalid checklist writes no
    file and no rows. The write itself follows the stamped-write discipline —
    an existing unstamped ``checklist.yaml`` is human-authored and refused.

    ``prior_refusals`` is this run's freeze refusals so far, newest last, each
    one a ``ChecklistRefused.problems``. It does two jobs, and they are one
    fact: the most recent refusal becomes the feedback block in the prompt
    (``refusal_feedback``), and the whole history goes into ``plan.frozen`` so
    the stream says how many attempts the frozen checklist took and what the
    refused ones got wrong. Only the newest is sent to the model, because each
    attempt emits a whole new checklist and item ids are derived from run id
    and ordinal, so an older refusal names ids that now belong to different
    items and replaying it would be worse than saying nothing.

    ``plan_until_accepted`` is the caller that fills it; a caller that wants
    exactly one attempt calls this and gets today's behaviour.
    """
    root = Path(root)
    # Read off the run row, not probed: `cli.cmd_run` resolved it once and
    # recorded it (schema v20), and `verify.run_verify` will read the same row
    # back when the frozen commands execute. One recorded answer is what makes
    # the freeze check below worth anything. Parse under one shell, execute
    # under another, and run r_d8fd827fa511's defect is rebuilt with extra
    # steps. It is also what PLAN is told, so the model is writing for the
    # binary that will judge it.
    shell = verify_shell.shell_for_run(conn, run_id)

    turn = Turn(backend=backend, model=model, tools=[EMIT_CHECKLIST_TOOL])
    refusal = refusal_feedback(prior_refusals[-1]) if prior_refusals else ""
    turn.add_user(
        _render_prompt(prompt, interpretation, environment, refusal, shell=shell)
    )
    response = turn.send()

    call = next((c for c in response.tool_calls if c.name == "emit_checklist"), None)
    if call is None:
        raise MissingToolCall(
            "backend reply carried no emit_checklist tool call "
            f"(finish_reason={response.finish_reason!r})"
        )

    checklist = _build_checklist(call.arguments, interpretation.mode, run_id)
    validate_checklist(checklist)
    # The judgements, after the five structural ones and before any side
    # effect: a checklist refused here writes no file and no rows, so PLAN can
    # simply be run again (r_8d33e3b4185c). One refusal listing everything,
    # not three refusals costing a call each.
    validate_freeze_judgements(checklist, shell=shell)

    checklist_path = root / CHECKLIST_FILENAME
    stamp = render_stamp(run_id, generated_at, regenerable=False)
    _write_stamped(checklist_path, stamp, render_checklist_yaml(checklist))
    load_checklist(conn, run_id, checklist, created_at=created_at)
    # SCHEMA.md §3 registers `plan.frozen` with `item_count, commit_sha`,
    # "checklist loaded and frozen", and until now nothing emitted it: the one
    # plan-stage event in the registry was written by no code, so a reader of
    # the stream could not see PLAN at all. `commit_sha` is null and honestly
    # so: the preamble commit is made after PLAN returns
    # (cli._commit_preamble), and there is no sha to name yet.
    #
    # `attempts`/`refusals` ride on this event, and stay here: they describe
    # the freeze that happened, which is this event's subject. They once had
    # to ride here, because the event `type` CHECK is generated from
    # db.EVENT_TYPES and adding to it is a schema change; schema v17 made that
    # change, so a run whose every attempt was refused now emits
    # `plan.refused` from `plan_until_accepted` instead of writing nothing.
    # This event is still emitted only on a real freeze, so it never claims a
    # checklist froze that did not.
    append_event(
        conn,
        events_path(root),
        run_id,
        "plan.frozen",
        data={
            "item_count": len(checklist.items),
            "commit_sha": None,
            "attempts": len(prior_refusals) + 1,
            "refusals": [list(refused) for refused in prior_refusals],
        },
    )

    return PlanResult(
        checklist=checklist, checklist_path=checklist_path, usage=response.usage
    )


def plan_until_accepted(
    prompt: str,
    interpretation: InterpretResult,
    backend: Backend,
    conn: sqlite3.Connection,
    *,
    run_id: str,
    root: Path,
    generated_at: str,
    created_at: int,
    model: str = "faux-1",
    environment: str = "",
    attempts: int = MAX_PLAN_ATTEMPTS,
) -> PlanResult:
    """``plan()``, re-asked when freeze refuses, at most ``attempts`` times.

    The case for refusing at freeze rather than later is that no work has
    happened yet, so re-planning is free (``validate_freeze_judgements``). That
    argument only holds if something actually re-plans: with nothing catching
    ``ChecklistRefused``, a refusal was a traceback and a dead run, and on a
    detached run it killed the child mid-preamble with INTERPRET already paid
    for. This is the re-plan the refusal was promising.

    Every retry is a fresh ``plan()`` call and therefore a fresh ``Turn``: a
    new checklist emitted whole, not the refused one repaired in place. That is
    the same closed-payload discipline every other step uses, and it is what
    makes the refusal safe to act on, since a checklist assembled from a
    conversation would carry forward exactly the items that were refused.

    Nothing here weakens a judgement to make the retry easier: the same three
    checks run on every attempt, and the last refusal is re-raised unchanged
    for the caller to report. Nor is any of this the frozen-plan re-planning
    DESIGN-DEBT.md rules out: every attempt happens before the first row is
    written, so no freeze is ever reopened.

    **A terminal refusal is written to the event stream before it is raised**
    (``plan.refused``, schema v17). Every attempt refused means no checklist
    froze, so there is no ``plan.frozen`` to hang the history on, and until v17
    a run that died here left no stream at all: nothing before PLAN writes an
    event (``run.started`` belongs to ``lifecycle``, which is never reached,
    and ``interpret.completed`` is registered in SCHEMA.md §3 but emitted by
    no code), so ``.plimsoll/events.jsonl`` did not exist and the only account
    of why the run stopped was a message on a terminal that may since have
    been closed. SCHEMA.md §3 rule 1 is that every alerting
    condition has an event, and "the run did not start" is one, whether or not
    anything was listening at the moment it was written.

    Emitted here rather than in ``cli.cmd_run`` so it cannot be the caller's
    to remember. Every route into PLAN's retry passes through this frame; a
    refusal reported by only one of them is this project's signature failure
    (LATER.md, "unreachable machinery") pointed the other way.
    """
    if attempts < 1:
        raise ValueError(f"attempts must be at least 1; got {attempts}")
    history: list[tuple[str, ...]] = []
    for attempt in range(1, attempts + 1):
        try:
            return plan(
                prompt,
                interpretation,
                backend,
                conn,
                run_id=run_id,
                root=root,
                generated_at=generated_at,
                created_at=created_at,
                model=model,
                environment=environment,
                prior_refusals=tuple(history),
            )
        except ChecklistRefused as exc:
            if attempt == attempts:
                history.append(exc.problems)
                # `problems` is the last refusal, which is the one an operator
                # acts on; `refusals` is every attempt in order, because three
                # refusals that say the same thing and three that say different
                # things are different diagnoses of the same run. Both are
                # lists of the judgement text itself, not counts: a count says
                # a run died in PLAN and the text says what to fix.
                append_event(
                    conn,
                    events_path(root),
                    run_id,
                    "plan.refused",
                    data={
                        "attempts": attempt,
                        "problems": list(exc.problems),
                        "refusals": [list(refused) for refused in history],
                    },
                )
                raise
            history.append(exc.problems)
    # `attempts >= 1` and the loop either returns or raises on its last pass.
    raise AssertionError("plan_until_accepted fell out of its attempt loop")


# --- frontier growth (core-plan #20, open runs only) -------------------------


@dataclass(frozen=True)
class GrowthResult:
    """What growth added, and the dead-end ledger it consulted first."""

    added: tuple[ChecklistItem, ...]
    ledger: tuple[str, ...]


def _existing_checklist(conn: sqlite3.Connection, run_id: str, mode: str) -> Checklist:
    """Rebuild the run's checklist from the authoritative rows (SCHEMA.md §2)."""
    items: list[ChecklistItem] = []
    for iid, ordinal, statement, kind, owner, bears_on, parallel in conn.execute(
        "SELECT id, ordinal, statement, kind, owner, bears_on, parallel FROM item"
        " WHERE run_id = ? ORDER BY ordinal",
        (run_id,),
    ).fetchall():
        dep_rows = conn.execute(
            "SELECT depends_on, reason FROM item_dep WHERE item_id = ?", (iid,)
        ).fetchall()
        deps = tuple(dep for dep, _ in dep_rows)
        # Or a re-render after grow_frontier would drop the justification from
        # checklist.yaml while the row kept it, which is the reading operator's
        # only sight of it (same reason as `parallel` below).
        dep_reasons = tuple((dep, reason) for dep, reason in dep_rows if reason)
        # rowid order is insertion order; verify ids are hashes, so ORDER BY
        # id would scramble the authored sequence (same as loop._pinned).
        verify = tuple(
            VerifySpec(
                command=command,
                negative_control=negative_control,
                assertion_regex=assertion_regex,
            )
            for command, negative_control, assertion_regex in conn.execute(
                "SELECT command, negative_control, assertion_regex FROM verify_cmd"
                f" WHERE item_id = ? AND {LIVE_VERIFY_SQL} ORDER BY rowid",
                (iid, iid),
            )
        )
        scope = tuple(
            pattern
            for (pattern,) in conn.execute(
                "SELECT pattern FROM item_scope WHERE item_id = ? ORDER BY rowid",
                (iid,),
            )
        )
        items.append(
            ChecklistItem(
                id=iid,
                ordinal=ordinal,
                statement=statement,
                kind=kind,
                owner=owner,
                bears_on=bears_on or "",
                deps=deps,
                verify=verify,
                scope=scope,
                # Or a re-render after grow_frontier would silently drop the
                # declaration from checklist.yaml while the row kept it.
                parallel=bool(parallel),
                dep_reasons=dep_reasons,
                # Read back for the same reason, and for one more: the merged
                # checklist is what `validate_freeze_judgements` would see, so
                # a new item scoped to an existing item's assembled document
                # has to be visible as the conflict it is.
                assembles=assembly.documents_for(conn, iid),
            )
        )
    return Checklist(mode=mode, items=tuple(items))


def ruled_out_ledger(conn: sqlite3.Connection, run_id: str) -> tuple[str, ...]:
    """The dead-end ledger: every ruled-out claim, in recorded order."""
    return tuple(
        claim
        for (claim,) in conn.execute(
            "SELECT claim FROM finding WHERE run_id = ? AND status = 'ruled_out'"
            " ORDER BY recorded_at, id",
            (run_id,),
        )
    )


def grow_frontier(
    conn: sqlite3.Connection,
    path: Path,
    run_id: str,
    raw_items: list[dict[str, Any]],
    *,
    root: Path,
    generated_at: str,
    created_at: int,
    preset: Preset | None = None,
) -> GrowthResult:
    """Add items to an open run's frontier; the ledger is read first.

    ``raw_items`` take the ``emit_checklist`` item shape, except ``deps``
    entries may be existing item **ids** (strings) as well as zero-based
    indices of *earlier* entries in ``raw_items``. Refusals, in order:

    - the active preset withholds ``auto_grow`` (``AutonomyRefused``, SPEC.md
      §1 — "open runs cannot extend the frontier unaided"). ``preset=None``
      means no gate: every pre-preset caller keeps its exact behaviour;
    - the run is closed (``ClosedRunGrowth`` — the db trigger is the backstop,
      this is the doctrine);
    - a statement verbatim-matches a ruled-out claim (``RuledOutStatement`` —
      SCHEMA.md §1's dead-end ledger, read before the frontier grows);
    - the merged checklist fails any of the five §2 validations — including
      ``bears_on`` non-empty on every item ("items that cannot state it do
      not enter the frontier") — run on existing + new together, so growth
      gets the same scrutiny as the freeze.

    The five, and not ``validate_dependency_justification``: the reasoning is
    at the call site below, where the rule is deliberately not run.

    Validation precedes every side effect. New rows land ``state='pending'``
    and are frozen in the same transaction (on an open run frozen means the
    row's statement/ordinal/verify are immutable, not that the set is
    closed); ``checklist.yaml`` is re-rendered whole afterwards — SQLite is
    authoritative and the file is a rendering (§2). The returned ledger is
    what was consulted, so the caller can show it was fed forward.
    """
    root = Path(root)
    if preset is not None and not preset.auto_grow:
        raise AutonomyRefused(
            "the active preset withholds auto_grow; the frontier does not"
            " move without the operator"
        )
    row = conn.execute("SELECT mode FROM run WHERE id = ?", (run_id,)).fetchone()
    if row is None:
        raise PlanError(f"no run {run_id!r}")
    (mode,) = row
    if mode != "open":
        raise ClosedRunGrowth(
            f"run {run_id!r} is closed; its checklist froze whole at PLAN"
        )
    _require(
        isinstance(raw_items, list) and len(raw_items) > 0,
        "grow_frontier needs a non-empty list of items",
    )

    ledger = ruled_out_ledger(conn, run_id)
    ruled_out = set(ledger)
    existing = _existing_checklist(conn, run_id, mode)
    base = existing.items[-1].ordinal + 1 if existing.items else 0

    new_items: list[ChecklistItem] = []
    for position, raw in enumerate(raw_items):
        where = f"items[{position}]"
        _require(isinstance(raw, dict), f"{where} must be an object")
        statement = _str_field(raw, "statement", where)
        if statement in ruled_out:
            raise RuledOutStatement(
                f"{where}: {statement!r} is on the dead-end ledger (ruled out)"
            )
        kind = _str_field(raw, "kind", where)
        _require(kind in ITEM_KINDS, f"{where}: kind must be one of {ITEM_KINDS}, got {kind!r}")
        owner = _str_field(raw, "owner", where)
        _require(
            owner in ITEM_OWNERS, f"{where}: owner must be one of {ITEM_OWNERS}, got {owner!r}"
        )
        bears_on = raw.get("bears_on") or ""
        _require(isinstance(bears_on, str), f"{where}: bears_on must be a string")

        parallel = raw.get("parallel", False)
        _require(
            isinstance(parallel, bool), f"{where}: parallel must be true or false"
        )
        grown_scope = _parse_scope(raw, where)
        _require(
            not (parallel and kind == "build" and not grown_scope),
            f"{where}: parallel is for inquiry items only, unless the build item"
            " declares a scope",
        )
        grown_assembles = _parse_assembles(raw, where)
        grown_scope = _with_fragment_scope(
            grown_scope, grown_assembles, item_id(run_id, base + position)
        )

        dep_ids: list[str] = []
        dep_reasons: list[tuple[str, str]] = []
        raw_deps = raw.get("deps") or []
        _require(isinstance(raw_deps, list), f"{where}: deps must be a list")
        for raw_dep in raw_deps:
            dep, reason = _dep_entry(raw_dep, where)
            if isinstance(dep, int) and not isinstance(dep, bool):
                _require(
                    0 <= dep < position,
                    f"{where}: dep index {dep} must point at an earlier new item",
                )
                dep_ids.append(item_id(run_id, base + dep))
            else:
                _require(
                    isinstance(dep, str) and dep.strip() != "",
                    f"{where}: deps entries must be indices or existing item ids,"
                    f" got {dep!r}",
                )
                dep_ids.append(dep)
            if reason:
                dep_reasons.append((dep_ids[-1], reason))
        _require(len(dep_ids) == len(set(dep_ids)), f"{where}: deps repeat")

        new_items.append(
            ChecklistItem(
                id=item_id(run_id, base + position),
                ordinal=base + position,
                statement=statement,
                kind=kind,
                owner=owner,
                bears_on=bears_on.strip(),
                deps=tuple(dep_ids),
                verify=_parse_verifies(raw, where),
                scope=grown_scope,
                parallel=parallel,
                dep_reasons=tuple(dep_reasons),
                assembles=grown_assembles,
            )
        )

    merged = Checklist(mode=mode, items=existing.items + tuple(new_items))
    validate_checklist(merged)
    # The five, and not the sixth. `validate_dependency_justification` is a
    # freeze-time rule and the argument for it does not carry here. Its whole
    # cheapness is that at freeze no work has happened and PLAN can simply be
    # run again; growth happens mid-run, with committed items behind it, so a
    # refusal there discards a frontier extension that findings have already
    # paid for. And the harm it prevents is specific to the freeze: a total
    # order fixed up front over items that were never ordered, which is what
    # left five runnable items pending in r_8d33e3b4185c. Growth adds a few
    # items at a time and its edges are usually the honest disjoint-file case
    # the `reason` field exists for (a new item follows from what an earlier
    # inquiry established, sharing no file with it), so applying the rule here
    # would make the escape hatch compulsory on the normal path and prove
    # nothing. Reasons are still parsed, stored and rendered on this path: the
    # column is one column, and an operator reading checklist.yaml should not
    # find that half the graph can explain itself and half cannot.

    with conn:
        for item in new_items:
            conn.execute(
                "INSERT INTO item (id, run_id, ordinal, statement, kind, owner,"
                " bears_on, state, consecutive_failures, frozen, parallel,"
                " created_at) VALUES (?, ?, ?, ?, ?, ?, ?, 'pending', 0, 0, ?, ?)",
                (
                    item.id,
                    run_id,
                    item.ordinal,
                    item.statement,
                    item.kind,
                    item.owner,
                    item.bears_on,
                    int(item.parallel),
                    created_at,
                ),
            )
        # deps/verify/scope while the new rows are still frozen=0 — the
        # v3/v6 triggers forbid attaching any to a frozen item; freeze closes
        # the gap.
        for item in new_items:
            for dep in item.deps:
                conn.execute(
                    "INSERT INTO item_dep (item_id, depends_on, reason)"
                    " VALUES (?, ?, ?)",
                    (item.id, dep, item.reason_for(dep)),
                )
            for pattern in item.scope:
                conn.execute(
                    "INSERT INTO item_scope (item_id, pattern) VALUES (?, ?)",
                    (item.id, pattern),
                )
            for document in item.assembles:
                conn.execute(
                    "INSERT INTO item_assembly (item_id, document) VALUES (?, ?)",
                    (item.id, document),
                )
            for v_index, v in enumerate(item.verify):
                conn.execute(
                    "INSERT INTO verify_cmd (id, item_id, command,"
                    " negative_control, assertion_regex) VALUES (?, ?, ?, ?, ?)",
                    (
                        verify_cmd_id(item.id, v_index),
                        item.id,
                        v.command,
                        v.negative_control,
                        v.assertion_regex,
                    ),
                )
        freeze_checklist(conn, run_id)

    stamp = render_stamp(run_id, generated_at, regenerable=False)
    _write_stamped(root / CHECKLIST_FILENAME, stamp, render_checklist_yaml(merged))

    # The frontier moving is the one thing an open run does that a closed run
    # cannot, and until now it reached the stream not at all: rows appeared,
    # `checklist.yaml` was rewritten, and every reader that tells an operator
    # what a run is doing saw a total that had silently changed. SCHEMA.md §3
    # rule 1 is that every alerting condition has an event, and "the
    # denominator moved" is one: SPEC.md §1 freezes the checklist precisely so
    # that "22 of 24" keeps meaning something.
    #
    # It rides on `plan.frozen` rather than on a type of its own because the
    # `type` CHECK is generated from `db.EVENT_TYPES` and adding to it is a
    # schema migration. The fit is honest rather than convenient: this call
    # freezes what it added (`freeze_checklist` above), so "checklist loaded
    # and frozen" is exactly what happened, and the `growth` block is what
    # tells a reader which of the two freezes they are looking at. A growth
    # round is a whole PLAN-shaped decision, and the round number is read back
    # from these events, so this is also the counter that bounds growth.
    round_number = growth_rounds(conn, run_id) + 1
    append_event(
        conn,
        # `path`, not `events_path(root)`: the state dir and the worktree are
        # the same directory in production and deliberately different under
        # test, and this is the first thing in `grow_frontier` to need the
        # distinction. Until now the parameter was accepted and never read.
        path,
        run_id,
        "plan.frozen",
        data={
            "item_count": len(merged.items),
            "commit_sha": None,
            "growth": {
                "round": round_number,
                "added": [item.id for item in new_items],
                "statements": [item.statement for item in new_items],
                "ledger_size": len(ledger),
            },
        },
    )
    return GrowthResult(added=tuple(new_items), ledger=ledger)


def growth_rounds(conn: sqlite3.Connection, run_id: str) -> int:
    """How many times this run's frontier has already grown.

    Read back from the stream rather than counted in memory, for the reason
    ``lifecycle._emit_run_started_once`` and ``check_run_ceiling`` read theirs
    back: a resumed run is a new process and a counter it holds in a local
    starts again at zero, which would hand every resume a fresh growth budget.
    """
    return sum(
        1
        for (data,) in conn.execute(
            "SELECT data FROM event WHERE run_id = ? AND type = 'plan.frozen'",
            (run_id,),
        )
        if "growth" in json.loads(data)
    )


# --- growth, driven from the loop (SPEC.md §1's frontier) --------------------

# The backstop on an open run's growth, and the one bound here that is a
# number rather than a judgement.
#
# It is a backstop and not the design. SPEC.md §1 is explicit that an open run
# is "done when the goal verifies, or you stop it", and §5 that "an open run
# has no automatic end ... this is the mechanism that makes that safe to live
# with: it cannot spend quietly". The intended terminators are therefore the
# planner declining to grow, and the operator's `stop`. Both are honoured
# ahead of this.
#
# What this covers is the case neither of those catches: a planner that
# answers "what else does the goal need?" with more items every time it is
# asked, on a run nobody is reading. Three rounds over a frozen checklist is
# already a frontier several times the size PLAN thought the run needed, which
# is enough depth for a finding to open a question and for that question to
# open another, and few enough that an unattended run cannot quietly become a
# different run. It is deliberately NOT the stall detector: SPEC.md §3 says
# stall detection "does not end the run", and gating growth on it would make
# the detector a stopper. The stall signal is fed to the planner instead, as
# something to answer for.
MAX_GROWTH_ROUNDS = 3

EMIT_GROWTH_TOOL: dict[str, Any] = {
    "name": "emit_growth",
    "description": (
        "Extend this open run's frontier, or say the goal is reached. Call "
        "exactly once. Set goal_reached=true and give a reason when the "
        "established findings already answer the goal, or when nothing "
        "further can be established: that ends the run. Otherwise give the "
        "items the findings so far have opened up.\n\n"
        "Every item must carry bears_on, one line saying how it serves the "
        "frozen goal below. An item that cannot state it does not enter the "
        "frontier, and the whole growth is refused. Every agent item needs at "
        "least one verify command that would fail if the work had not "
        "happened; on an inquiry item the verify proves the investigation "
        "ran, never that its conclusion is true.\n\n"
        "deps may name an EXISTING item by its i_<hex> id, or an earlier item "
        "in this same list by its zero-based index. A dependency means this "
        "item cannot be done or verified until that one's commit exists; "
        "independent questions are not dependencies, and chaining them costs "
        "the run its parallelism.\n\n"
        "Do not re-propose anything on the ruled-out ledger below: a "
        "statement that matches one verbatim is refused and the round is "
        "spent. Do not restate an item the frontier already holds. Do not "
        "add work the spec put out of scope, however interesting."
    ),
    "input_schema": {
        "type": "object",
        "required": ["items"],
        "properties": {
            "goal_reached": {
                "type": "boolean",
                "description": (
                    "True when the goal is answered or nothing further can be"
                    " established. The run ends. Give items: [] with it."
                ),
            },
            "reason": {
                "type": "string",
                "description": (
                    "Why the goal is reached, or why these items are what the"
                    " findings so far have opened up. One or two sentences,"
                    " read by the operator."
                ),
            },
            "items": EMIT_CHECKLIST_TOOL["input_schema"]["properties"]["items"],
        },
    },
}


@dataclass(frozen=True)
class GrowthDecision:
    """What the growth boundary decided, and why. Exactly one of the two.

    ``added`` non-empty means the frontier moved and the run continues;
    ``declined`` is the sentence the operator reads when it did not. It is
    never ``None`` when nothing was added: "the frontier did not grow" without
    a reason is the silent outcome P6 rules out.
    """

    added: tuple[ChecklistItem, ...]
    declined: str | None
    round: int

    @property
    def grew(self) -> bool:
        return bool(self.added)


def _findings_by_status(
    conn: sqlite3.Connection, run_id: str, status: str
) -> tuple[tuple[str, str, str | None], ...]:
    return tuple(
        conn.execute(
            "SELECT claim, evidence, obstruction FROM finding"
            " WHERE run_id = ? AND status = ? ORDER BY recorded_at, id",
            (run_id, status),
        ).fetchall()
    )


def _active_stall(conn: sqlite3.Connection, run_id: str) -> dict | None:
    """The last ``stall.detected``, if nothing has been established since.

    A stall that a later finding answered is history rather than a signal, so
    it is not put in front of the planner as though it were current.
    """
    latest_stall: dict | None = None
    stall_seq = -1
    result_seq = -1
    for seq, type_, data in conn.execute(
        "SELECT seq, type, data FROM event WHERE run_id = ?"
        " AND type IN ('stall.detected', 'finding.recorded') ORDER BY seq",
        (run_id,),
    ):
        if type_ == "stall.detected":
            latest_stall, stall_seq = json.loads(data), seq
        else:
            result_seq = seq
    if latest_stall is None or stall_seq < result_seq:
        return None
    return latest_stall


def _frontier_lines(conn: sqlite3.Connection, run_id: str) -> str:
    rows = conn.execute(
        "SELECT id, ordinal, statement, state, bears_on FROM item"
        " WHERE run_id = ? ORDER BY ordinal",
        (run_id,),
    ).fetchall()
    return "\n".join(
        f"- #{ordinal} {iid} [{state}] {statement}"
        + (f"\n    bears on: {bears_on}" if bears_on else "")
        for iid, ordinal, statement, state, bears_on in rows
    )


def render_growth_prompt(
    conn: sqlite3.Connection,
    run_id: str,
    *,
    root: Path,
    round_number: int,
    max_rounds: int = MAX_GROWTH_ROUNDS,
) -> str:
    """The growth turn's prompt: goal, findings, ledger, frontier, boundary.

    SPEC.md §7 says an open run's currency is "what is established, each with
    the verification that carries it" and "what is ruled out, each with its
    obstruction", so that is what growth is given: the findings, not the tick
    count. The frozen goal is restated verbatim (§1: "an agent that cannot
    restate the goal cannot drift toward an easier one"), and the acceptance
    criteria come with it, because "the goal verifies" is the only thing that
    legitimately ends an open run.

    ``out_of_scope`` is read from SPEC.md and stated here as a boundary the
    planner must respect. It is NOT enforced mechanically, and that is a
    decision rather than an omission: the entries are free-text noun phrases
    ("a browser extension", "installing or repairing anything") with nothing
    constraining their form, so any mechanical match against an item statement
    would refuse honest items on a shared word and pass dishonest ones that
    avoided it. The traceability line SPEC.md §1 actually specifies is
    ``bears_on``, "a sub-problem that serves the frozen goal belongs on the
    frontier; one that does not is creep no matter how interesting", and that
    one *is* enforced on every grown item, by validation 4.
    """
    (goal,) = conn.execute("SELECT goal FROM run WHERE id = ?", (run_id,)).fetchone()
    established = _findings_by_status(conn, run_id, "established")
    ruled_out = _findings_by_status(conn, run_id, "ruled_out")
    acceptance = read_spec_bullets(root, "Acceptance")
    out_of_scope = read_spec_bullets(root, "Out of scope")
    stall = _active_stall(conn, run_id)

    established_block = (
        "\n".join(
            f"- {claim}\n    evidence: {evidence}" for claim, evidence, _ in established
        )
        or "- (nothing established yet)"
    )
    ruled_out_block = (
        "\n".join(
            f"- {claim}\n    obstruction: {obstruction or '(none recorded)'}"
            for claim, _, obstruction in ruled_out
        )
        or "- (nothing ruled out yet)"
    )
    acceptance_block = (
        "\n".join(f"- {line}" for line in acceptance) or "- (none recorded)"
    )
    out_of_scope_block = (
        "\n".join(f"- {line}" for line in out_of_scope) or "- (none recorded)"
    )

    stall_block = ""
    if stall:
        tried = "\n".join(f"  - {statement}" for statement in stall.get("tried", ()))
        stall_block = (
            "STALL SIGNAL. This run has completed"
            f" {stall.get('items_since_result', '?')} attempts since anything was"
            " established or ruled out. What was tried in the last window:\n"
            f"{tried or '  - (not recorded)'}\n"
            "More items of the same shape will not change that. Either propose"
            " a different angle and say in bears_on why it is different, or"
            " set goal_reached with the honest reason.\n\n"
        )

    return (
        "You are the GROWTH step of an autonomous build harness. This is an"
        " OPEN run: its goal is frozen and its checklist is not. Every item on"
        " the frontier is finished, so the run either extends the frontier"
        " from what it has established or it ends here. Call emit_growth"
        " exactly once.\n\n"
        f"This is growth round {round_number} of at most {max_rounds} for this"
        " run. After the last one the frontier stops moving whatever you"
        " propose, so do not save the important question for later.\n\n"
        f"THE FROZEN GOAL, verbatim:\n{goal}\n\n"
        f"The goal is verified when these pass:\n{acceptance_block}\n\n"
        "OUT OF SCOPE. The spec put these outside this run. Work that serves"
        " them does not belong on the frontier however interesting it is; it"
        f" belongs in LATER.md:\n{out_of_scope_block}\n\n"
        f"ESTABLISHED so far, each with what carries it:\n{established_block}\n\n"
        "RULED OUT, the dead-end ledger. A statement matching one of these"
        " verbatim is refused and this round is wasted; more usefully, an item"
        " that walks into the same obstruction by another route wastes the"
        f" run:\n{ruled_out_block}\n\n"
        f"{stall_block}"
        f"THE FRONTIER as it stands, all of it done:\n{_frontier_lines(conn, run_id)}\n\n"
        "Ask one question: what does the frozen goal still need that these"
        " findings have opened up? If the answer is nothing, say so with"
        " goal_reached=true and a reason. An open run that ends because it has"
        " its answer is a success, and inventing sub-problems to look busy is"
        " the failure this step is bounded against."
    )


def consider_growth(
    conn: sqlite3.Connection,
    path: str | Path,
    run_id: str,
    backend: Backend | None,
    *,
    root: Path,
    generated_at: str,
    created_at: int,
    model: str = "faux-1",
    preset: Preset | None = None,
    # Resolved here rather than as a default argument, so the module constant
    # is the single answer at call time: a default binds at def time and a
    # test (or an operator patching the module) would be silently overridden.
    max_rounds: int | None = None,
) -> GrowthDecision:
    """One growth boundary: ask whether the frontier should move, and move it.

    The caller is ``lifecycle.run_loop``, at the point where an open run has
    nothing ready and nothing left undone. On a closed run that point means
    the goal is reached; on an open one SPEC.md §1 says the run is "done when
    the goal verifies, or you stop it", and a checklist running out is
    neither. This is what turns that boundary into the question it should have
    been asking all along.

    Never raises for anything the planner does. Every refusal (a withheld
    preset, no backend to ask, the round cap, a reply with no tool call, a
    proposal the §2 validations refuse) comes back as a ``GrowthDecision``
    with ``declined`` set, because the alternative is a run that finished all
    its work and then died with a traceback over an extension it did not need.
    The loop then ends the run exactly as it did before this existed, and the
    reason rides on ``run.ended`` either way.
    """
    root = Path(root)
    max_rounds = MAX_GROWTH_ROUNDS if max_rounds is None else max_rounds
    rounds = growth_rounds(conn, run_id)
    if preset is not None and not preset.auto_grow:
        return GrowthDecision(
            (),
            "the active preset withholds auto_grow, so the frontier does not"
            " move without the operator (SPEC.md §1)",
            rounds,
        )
    if backend is None:
        # The delegate path used to arrive here: `run_loop`'s backend is None
        # when the delegate owns the tool loop, and growth is a harness-side
        # model call like PLAN. `cli` and `detached` now hand the driver a
        # planner backend on that path, so this is a last resort rather than
        # the normal case, and it says which one it is.
        return GrowthDecision(
            (),
            "no planner backend is configured, so growth cannot be asked for",
            rounds,
        )
    if rounds >= max_rounds:
        return GrowthDecision(
            (),
            f"the frontier has already grown {rounds} time(s), the cap for one"
            f" run (plan.MAX_GROWTH_ROUNDS = {max_rounds})",
            rounds,
        )

    if not _findings_by_status(conn, run_id, "established") and not _findings_by_status(
        conn, run_id, "ruled_out"
    ):
        # Nothing to grow from, so the question is not worth a model call.
        # SPEC.md §7 makes an open run's currency "what is established, each
        # with the verification that carries it" and "what is ruled out, each
        # with its obstruction", and growth is asked what those have opened
        # up. With neither, the only answer available is invented
        # sub-problems, which is the failure this whole step is bounded
        # against; it is also SPEC.md §3's stalled window ("nothing
        # established, no approach ruled out") arriving at the one boundary
        # where more items would cost most.
        return GrowthDecision(
            (),
            "nothing has been established or ruled out, so the frontier has"
            " nothing to grow from (SPEC.md §7)",
            rounds,
        )

    turn = Turn(backend=backend, model=model, tools=[EMIT_GROWTH_TOOL])
    turn.add_user(
        render_growth_prompt(
            conn, run_id, root=root, round_number=rounds + 1, max_rounds=max_rounds
        )
    )
    response = turn.send()
    decision = _decide_growth(
        conn,
        path,
        run_id,
        response,
        rounds,
        root=root,
        generated_at=generated_at,
        created_at=created_at,
        preset=preset,
    )
    # `growth.turn` (schema v23): the call above is real and billed the
    # moment `turn.send()` returned, whatever `_decide_growth` makes of the
    # reply, so the event fires here rather than inside it: every path
    # through `_decide_growth` spent the same money, and only some of them
    # also grew the frontier. Never emitted for the refusals earlier in this
    # function (a withheld preset, no backend, the round cap, nothing to grow
    # from): none of those reached `turn.send()`, so none of them cost
    # anything to record. `bounds.run_spend_usd` sums this alongside
    # `attempt.cost_usd` so SPEC.md §5's dollar ceiling can see it.
    append_event(
        conn,
        path,
        run_id,
        "growth.turn",
        data={
            # The round this turn attempted, not `decision.round`: a decline
            # leaves `growth_rounds` unchanged (`GrowthDecision.round == rounds`
            # in that branch) while a grow reports `rounds + 1`, and both are
            # the same round from the model's own point of view, since it was
            # asked "round `rounds + 1` of `max_rounds`" either way.
            "round": rounds + 1,
            "cost_usd": response.usage.cost_usd,
            "model": response.usage.model,
            "grew": decision.grew,
            "reason": decision.declined,
        },
    )
    return decision


def _decide_growth(
    conn: sqlite3.Connection,
    path: str | Path,
    run_id: str,
    response: Response,
    rounds: int,
    *,
    root: Path,
    generated_at: str,
    created_at: int,
    preset: Preset | None,
) -> GrowthDecision:
    """What one growth reply decides, once the model has already been paid for.

    Split out of ``consider_growth`` so every return path here shares one
    place the cost gets recorded, rather than repeating an event emission at
    each of the six ways this can end. Callers other than ``consider_growth``
    should not exist: this is not a public boundary, it is the part of one
    function that needed a single exit for the event above it to sit outside.
    """
    call = next((c for c in response.tool_calls if c.name == "emit_growth"), None)
    if call is None:
        return GrowthDecision(
            (),
            "the growth turn returned no emit_growth call"
            f" (finish_reason={response.finish_reason!r})",
            rounds,
        )

    args = call.arguments if isinstance(call.arguments, dict) else {}
    reason = str(args.get("reason") or "").strip()
    raw_items = args.get("items") or []
    if args.get("goal_reached") or not raw_items:
        return GrowthDecision(
            (),
            "the planner did not extend the frontier: " + (reason or "no reason given"),
            rounds,
        )
    if not isinstance(raw_items, list):
        return GrowthDecision((), "emit_growth items was not a list", rounds)

    # One refusal this layer owns rather than `grow_frontier`, because it is
    # about the boundary and not about the checklist. A statement the frontier
    # already holds is the shape a planner out of ideas produces, and
    # `grow_frontier` would happily add it: nothing in the five §2 validations
    # makes statements unique, so an open run could re-add a finished item,
    # run it again, and arrive back here with the same question and one more
    # round spent.
    held = {
        statement
        for (statement,) in conn.execute(
            "SELECT statement FROM item WHERE run_id = ?", (run_id,)
        )
    }
    repeats = [
        raw.get("statement")
        for raw in raw_items
        if isinstance(raw, dict) and raw.get("statement") in held
    ]
    if repeats:
        return GrowthDecision(
            (),
            "the growth restated items the frontier already holds: "
            + "; ".join(repr(statement) for statement in repeats),
            rounds,
        )

    try:
        result = grow_frontier(
            conn,
            path,
            run_id,
            raw_items,
            root=root,
            generated_at=generated_at,
            created_at=created_at,
            preset=preset,
        )
    except PlanError as exc:
        # Includes `RuledOutStatement` and all five §2 validations.
        # `grow_frontier` validates before any side effect, so nothing was
        # written and no round was recorded; the model call was paid for, and
        # asking the same planner the same question would get the same answer.
        return GrowthDecision(
            (), f"the proposed growth was refused: {type(exc).__name__}: {exc}", rounds
        )

    return GrowthDecision(result.added, None, rounds + 1)
